"""
dashboard_server.py - Dashboard Quantitativo Web (Multi-Timeframe)

Le dados do Motor Quant via MMF e MT5, computa scores multi-timeframe,
e serve um dashboard web em tempo real.

Uso:
  python dashboard_server.py
  Abra http://localhost:5555 no navegador

Modo demo (sem MT5):
  python dashboard_server.py --demo
"""
import os, sys, json, time, mmap, struct, math, datetime, threading
from collections import deque
from http.server import HTTPServer, BaseHTTPRequestHandler
import numpy as np

# Tenta importar MT5
try:
    import MetaTrader5 as mt5
    HAS_MT5 = True
except ImportError:
    HAS_MT5 = False

# Config
def carregar_config(path="config.json"):
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)

CFG = carregar_config()
TICKER_WIN = CFG["contracts"]["win_ticker"]
TICKER_DI  = CFG["contracts"]["di_ticker"]
TICKER_IBOV = CFG["contracts"]["ibov_ticker"]
Z_BUY  = CFG["engine"]["z_score_buy_threshold"]
Z_SELL = CFG["engine"]["z_score_sell_threshold"]
SCORE_CFG = CFG.get("scoring", {})
SCORE_WEIGHTS = SCORE_CFG.get("weights", {
    "zscore": 0.30, "vies_macro": 0.15, "momentum": 0.20,
    "volume": 0.10, "distancia_fv": 0.15, "tendencia_ema": 0.10
})
SCORE_TH_BUY  = SCORE_CFG.get("threshold_buy", 0.30)
SCORE_TH_SELL = SCORE_CFG.get("threshold_sell", -0.30)
MOM_TH = SCORE_CFG.get("momentum_threshold_pct", 0.10)
DIST_TH = SCORE_CFG.get("distancia_fv_threshold_pct", 0.30)
VOL_MULT = SCORE_CFG.get("volume_multiplier", 1.5)

MMF_NAME = CFG["mmf"]["name"]
MMF_SIZE = CFG["mmf"]["size"]
STRUCT_FMT = "12d"

# DI Futures contracts
DI_CONTRACTS = [
    "DI1F27", "DI1F28", "DI1F29", "DI1F30", "DI1F31",
    "DI1F32", "DI1F33", "DI1F34", "DI1F35", "DI1F36"
]

# IBOV components (carrega do CSV)
def load_ibov_tickers():
    csv_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ibov_weights.csv")
    tickers = {}
    if os.path.exists(csv_path):
        with open(csv_path, "r") as f:
            for line in f:
                parts = line.strip().split(",")
                if len(parts) >= 2:
                    try:
                        tickers[parts[0].strip()] = float(parts[1].strip())
                    except ValueError:
                        continue
    return tickers

# ─── Scoring Engine (leve, para multi-TF) ───
class TFScorer:
    """Score engine para um unico timeframe."""
    def __init__(self):
        self.closes = deque(maxlen=50)
        self.volumes = deque(maxlen=50)
        self.spreads = deque(maxlen=200)
        self.di_hist = deque(maxlen=10)

    def add_candle(self, close, volume):
        self.closes.append(close)
        self.volumes.append(volume)

    def add_spread(self, sp):
        self.spreads.append(sp)

    def compute(self, z, di, win, fv):
        closes = list(self.closes)
        volumes = list(self.volumes)
        w = SCORE_WEIGHTS
        s1 = self._score_z(z)
        s2 = self._score_di(di)
        s3 = self._score_mom(closes)
        s4 = self._score_vol(volumes, closes)
        s5 = self._score_dist(win, fv)
        s6 = self._score_ema(closes)
        total = (s1*w.get("zscore",0.3) + s2*w.get("vies_macro",0.15) +
                 s3*w.get("momentum",0.2) + s4*w.get("volume",0.1) +
                 s5*w.get("distancia_fv",0.15) + s6*w.get("tendencia_ema",0.1))
        scores_list = [s1,s2,s3,s4,s5,s6]
        pct_c = sum(1 for s in scores_list if s > 0.3) / 6
        pct_v = sum(1 for s in scores_list if s < -0.3) / 6
        if total > SCORE_TH_BUY: vies = 1
        elif total < SCORE_TH_SELL: vies = -1
        else: vies = 0
        return {
            "total": round(total, 4), "vies": vies,
            "pct_compra": round(pct_c, 2), "pct_venda": round(pct_v, 2),
            "diretrizes": {
                "zscore": round(s1, 3), "vies_macro": round(s2, 3),
                "momentum": round(s3, 3), "volume": round(s4, 3),
                "distancia_fv": round(s5, 3), "tendencia_ema": round(s6, 3)
            }
        }

    def _score_z(self, z):
        if z <= Z_BUY: return 1.0
        elif z >= Z_SELL: return -1.0
        mid = (Z_BUY + Z_SELL) / 2.0
        rng = (Z_SELL - Z_BUY) / 2.0
        return -((z - mid) / rng) if rng > 0 else 0.0

    def _score_di(self, di):
        self.di_hist.append(di)
        if len(self.di_hist) < 3: return 0.0
        d = list(self.di_hist)
        diff = d[-1] - d[0]
        if diff > 0.0001: return 1.0
        elif diff < -0.0001: return -1.0
        return 0.0

    def _score_mom(self, c):
        if len(c) < 6: return 0.0
        roc = (c[-1] - c[-5]) / c[-5] * 100
        if roc > MOM_TH: return min(1.0, roc / (MOM_TH * 3))
        elif roc < -MOM_TH: return max(-1.0, roc / (MOM_TH * 3))
        return 0.0

    def _score_vol(self, v, c):
        if len(v) < 5 or len(c) < 2: return 0.0
        va = list(v)
        avg = np.mean(va[:-1])
        if avg <= 0: return 0.0
        ratio = va[-1] / avg
        if ratio > VOL_MULT:
            if c[-1] > c[-2]: return min(1.0, (ratio-1)/2)
            elif c[-1] < c[-2]: return max(-1.0, -(ratio-1)/2)
        return 0.0

    def _score_dist(self, win, fv):
        if fv <= 0: return 0.0
        d = (win - fv) / fv * 100
        if d < -DIST_TH: return min(1.0, abs(d) / (DIST_TH * 3))
        elif d > DIST_TH: return max(-1.0, -d / (DIST_TH * 3))
        return 0.0

    def _score_ema(self, c):
        if len(c) < 21: return 0.0
        arr = np.array(c)
        e9 = self._ema(arr, 9)
        e21 = self._ema(arr, 21)
        if e9 > e21: return min(1.0, (e9-e21)/e21*1000)
        elif e9 < e21: return max(-1.0, -(e21-e9)/e21*1000)
        return 0.0

    def _ema(self, data, p):
        if len(data) < p: return data[-1]
        k = 2.0 / (p + 1)
        e = data[0]
        for v in data[1:]:
            e = v * k + e * (1 - k)
        return e


# ─── Dashboard Data Store ───
class DashboardStore:
    def __init__(self, demo_mode=False):
        self.demo = demo_mode
        self.lock = threading.Lock()
        self.mmf_data = {}
        self.tf_scorers = {tf: TFScorer() for tf in ["M1","M5","M15","H1"]}
        self.tf_scores = {}
        self.ibov_tickers = load_ibov_tickers()
        self.ibov_scores = []
        self.di_data = []
        self.history = {
            "timestamps": deque(maxlen=300),
            "fair_value": deque(maxlen=300),
            "win_price": deque(maxlen=300),
            "zscore": deque(maxlen=300),
            "score_total": deque(maxlen=300),
            "spread": deque(maxlen=300),
        }
        self.mt5_ok = False
        self._t = 0

    def init_mt5(self):
        if self.demo or not HAS_MT5:
            return False
        mc = CFG.get("mt5", {})
        kw = {}
        if mc.get("terminal_path"): kw["path"] = mc["terminal_path"]
        if mc.get("login"): kw["login"] = mc["login"]
        if mc.get("password"): kw["password"] = mc["password"]
        if mc.get("server"): kw["server"] = mc["server"]
        if mc.get("timeout"): kw["timeout"] = mc["timeout"]
        try:
            if mt5.initialize(**kw):
                self.mt5_ok = True
                for s in [TICKER_WIN, TICKER_DI, TICKER_IBOV]:
                    mt5.symbol_select(s, True)
                for s in list(self.ibov_tickers.keys()):
                    mt5.symbol_select(s, True)
                for s in DI_CONTRACTS:
                    mt5.symbol_select(s, True)
                return True
        except:
            pass
        return False

    def read_mmf(self):
        try:
            mm = mmap.mmap(-1, MMF_SIZE, tagname=MMF_NAME, access=mmap.ACCESS_READ)
            mm.seek(0)
            raw = mm.read(struct.calcsize(STRUCT_FMT))
            vals = struct.unpack(STRUCT_FMT, raw)
            mm.close()
            return {
                "vies": int(vals[0]), "fair_value": vals[1], "zscore": vals[2],
                "spread": vals[3], "di_rate": vals[4], "dias_uteis": int(vals[5]),
                "timestamp": vals[6], "score_total": vals[7],
                "score_compra": vals[8], "score_venda": vals[9],
                "num_diretrizes": int(vals[10]), "candle_ts": vals[11]
            }
        except:
            return None

    def gen_demo_data(self):
        self._t += 1
        t = self._t
        z = 2.5 * math.sin(t * 0.03)
        fv = 130000 + 500 * math.sin(t * 0.01)
        win = fv + z * 50 + 20 * math.sin(t * 0.07)
        di = 0.105 + 0.002 * math.sin(t * 0.005)
        sp = win - fv
        return {
            "vies": 1 if z <= -2 else (-1 if z >= 2 else 0),
            "fair_value": fv, "zscore": z, "spread": sp,
            "di_rate": di, "dias_uteis": 22, "timestamp": time.time(),
            "score_total": -z / 2.5 * 0.6, "score_compra": max(0, -z/5),
            "score_venda": max(0, z/5), "num_diretrizes": 6,
            "candle_ts": float(int(time.time()/60)*60),
            "win_price": win, "ibov": fv / 1.005
        }

    def update_mt5_timeframes(self, win_price, fv, di):
        if not self.mt5_ok and not self.demo:
            return
        TF_MAP = {"M1": 1, "M5": 5, "M15": 15, "H1": 16385} if not HAS_MT5 else {
            "M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5,
            "M15": mt5.TIMEFRAME_M15, "H1": mt5.TIMEFRAME_H1
        }
        for tf_name, tf_code in TF_MAP.items():
            scorer = self.tf_scorers[tf_name]
            if self.demo:
                # Gera candles demo
                base = 130000 + 200 * math.sin(self._t * 0.02)
                for i in range(25):
                    c = base + (i - 12) * 10 + 5 * math.sin(self._t * 0.1 + i)
                    v = 1000 + 500 * abs(math.sin(self._t * 0.05 + i))
                    scorer.add_candle(c, v)
            elif self.mt5_ok:
                try:
                    rates = mt5.copy_rates_from_pos(TICKER_WIN, tf_code, 0, 30)
                    if rates is not None and len(rates) > 0:
                        scorer.closes.clear()
                        scorer.volumes.clear()
                        for r in rates:
                            scorer.add_candle(r['close'], r['tick_volume'])
                except:
                    pass
            # Compute Z from spreads at this TF
            z_tf = self.mmf_data.get("zscore", 0)
            self.tf_scores[tf_name] = scorer.compute(z_tf, di, win_price, fv)

    def update_ibov_components(self):
        components = []
        tickers = list(self.ibov_tickers.items())  # TODOS os ativos
        if self.demo:
            for i, (tk, peso) in enumerate(tickers):
                ret = -50 + 100 * math.sin(self._t * 0.01 + i * 0.5)
                signs = ""
                for j in range(4):
                    v = math.sin(self._t * 0.02 + i * 0.3 + j * 1.1)
                    signs += "+" if v > 0.2 else ("-" if v < -0.2 else "·")
                components.append({
                    "ticker": tk, "peso": round(peso, 4),
                    "retorno": round(ret / 10, 2), "signs": signs
                })
        elif self.mt5_ok:
            TFS = [mt5.TIMEFRAME_M1, mt5.TIMEFRAME_M5, mt5.TIMEFRAME_M15, mt5.TIMEFRAME_H1]
            for tk, peso in tickers:
                signs = ""
                ret = 0.0
                for tf in TFS:
                    try:
                        rates = mt5.copy_rates_from_pos(tk, tf, 0, 5)
                        if rates is not None and len(rates) >= 2:
                            chg = (rates[-1]['close'] - rates[0]['close']) / rates[0]['close'] * 100
                            if tf == TFS[0]: ret = round(chg, 2)
                            signs += "+" if chg > 0.05 else ("-" if chg < -0.05 else "·")
                        else:
                            signs += "?"
                    except:
                        signs += "?"
                components.append({"ticker": tk, "peso": round(peso,4), "retorno": ret, "signs": signs})
        self.ibov_scores = components

    def update_di_contracts(self):
        """Coleta dados de todos os contratos DI futuros."""
        di_list = []
        if self.demo:
            for i, tk in enumerate(DI_CONTRACTS):
                cot = 13.5 + i * 0.15 + 0.1 * math.sin(self._t * 0.01 + i)
                chg1 = -0.04 + 0.08 * math.sin(self._t * 0.02 + i * 0.7)
                chg5 = chg1 * 1.5
                chg15 = chg1 * 2.0
                chg60 = chg1 * 3.0
                di_list.append({
                    "ticker": tk, "cotacao": round(cot, 3),
                    "chg_m1": round(chg1, 4), "chg_m5": round(chg5, 4),
                    "chg_m15": round(chg15, 4), "chg_h1": round(chg60, 4)
                })
        elif self.mt5_ok:
            TFS = [
                ("chg_m1", mt5.TIMEFRAME_M1), ("chg_m5", mt5.TIMEFRAME_M5),
                ("chg_m15", mt5.TIMEFRAME_M15), ("chg_h1", mt5.TIMEFRAME_H1)
            ]
            for tk in DI_CONTRACTS:
                row = {"ticker": tk, "cotacao": 0.0}
                try:
                    tick = mt5.symbol_info_tick(tk)
                    if tick:
                        row["cotacao"] = round(tick.last, 3)
                except:
                    pass
                for key, tf in TFS:
                    try:
                        rates = mt5.copy_rates_from_pos(tk, tf, 0, 5)
                        if rates is not None and len(rates) >= 2:
                            chg = (rates[-1]['close'] - rates[0]['close']) / rates[0]['close'] * 100
                            row[key] = round(chg, 4)
                        else:
                            row[key] = 0.0
                    except:
                        row[key] = 0.0
                di_list.append(row)
        self.di_data = di_list

    def update(self):
        with self.lock:
            if self.demo:
                data = self.gen_demo_data()
                self.mmf_data = data
                win_p = data["win_price"]
            else:
                data = self.read_mmf()
                if data:
                    self.mmf_data = data
                if self.mt5_ok:
                    try:
                        t = mt5.symbol_info_tick(TICKER_WIN)
                        win_p = t.last if t else 0
                        self.mmf_data["win_price"] = win_p
                        t2 = mt5.symbol_info_tick(TICKER_IBOV)
                        self.mmf_data["ibov"] = t2.last if t2 else 0
                    except:
                        win_p = 0
                else:
                    win_p = self.mmf_data.get("fair_value", 0) + self.mmf_data.get("spread", 0)
                    self.mmf_data["win_price"] = win_p
                    self.mmf_data["ibov"] = self.mmf_data.get("fair_value", 0) / 1.005

            fv = self.mmf_data.get("fair_value", 0)
            di = self.mmf_data.get("di_rate", 0)
            self.update_mt5_timeframes(win_p, fv, di)
            now = time.time()
            self.history["timestamps"].append(now)
            self.history["fair_value"].append(fv)
            self.history["win_price"].append(win_p)
            self.history["zscore"].append(self.mmf_data.get("zscore", 0))
            self.history["score_total"].append(self.mmf_data.get("score_total", 0))
            self.history["spread"].append(self.mmf_data.get("spread", 0))

    def update_slow(self):
        """Chamado a cada ~5s para dados pesados."""
        with self.lock:
            self.update_ibov_components()
            self.update_di_contracts()

    def to_json(self):
        with self.lock:
            vies = self.mmf_data.get("vies", 0)
            signal = {1: "COMPRA", -1: "VENDA", 0: "NEUTRO"}.get(vies, "?")
            return {
                "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
                "connected": self.mmf_data.get("timestamp", 0) > 0 or self.demo,
                "mt5_connected": self.mt5_ok,
                "demo_mode": self.demo,
                "market": {
                    "win_price": round(self.mmf_data.get("win_price", 0), 2),
                    "fair_value": round(self.mmf_data.get("fair_value", 0), 2),
                    "spread": round(self.mmf_data.get("spread", 0), 2),
                    "zscore": round(self.mmf_data.get("zscore", 0), 4),
                    "di_rate": round(self.mmf_data.get("di_rate", 0) * 100, 2),
                    "dias_uteis": self.mmf_data.get("dias_uteis", 0),
                    "ibov": round(self.mmf_data.get("ibov", 0), 2),
                },
                "score": {
                    "total": round(self.mmf_data.get("score_total", 0), 4),
                    "signal": signal, "vies": vies,
                    "pct_compra": round(self.mmf_data.get("score_compra", 0), 2),
                    "pct_venda": round(self.mmf_data.get("score_venda", 0), 2),
                    "num_diretrizes": self.mmf_data.get("num_diretrizes", 6),
                },
                "timeframes": self.tf_scores,
                "ibov_components": self.ibov_scores,
                "di_contracts": self.di_data,
                "history": {
                    "fair_value": list(self.history["fair_value"])[-60:],
                    "win_price": list(self.history["win_price"])[-60:],
                    "zscore": list(self.history["zscore"])[-60:],
                    "score_total": list(self.history["score_total"])[-60:],
                    "spread": list(self.history["spread"])[-60:],
                },
                "weights": SCORE_WEIGHTS,
                "ticker_win": TICKER_WIN,
            }


# ─── HTTP Server ───
store = None

class DashHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass  # Silencia logs HTTP

    def do_GET(self):
        if self.path == "/api/data":
            data = store.to_json()
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/" or self.path == "/index.html":
            html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard.html")
            if os.path.exists(html_path):
                with open(html_path, "r", encoding="utf-8") as f:
                    body = f.read().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404, "dashboard.html nao encontrado")
        else:
            self.send_error(404)


def data_loop(store, interval=1.0):
    tick = 0
    while True:
        store.update()
        tick += 1
        if tick % 5 == 0:
            store.update_slow()
        time.sleep(interval)


def main():
    global store
    demo = "--demo" in sys.argv
    port = 5555

    print("=" * 60)
    print("  QUANT DASHBOARD SERVER")
    print(f"  Modo: {'DEMO (dados simulados)' if demo else 'PRODUCAO (MMF + MT5)'}")
    print(f"  URL:  http://localhost:{port}")
    print("=" * 60)

    store = DashboardStore(demo_mode=demo)

    if not demo:
        if store.init_mt5():
            print("[OK] MT5 conectado")
        else:
            print("[WARN] MT5 nao disponivel - usando apenas MMF")

    # Thread de dados
    t = threading.Thread(target=data_loop, args=(store,), daemon=True)
    t.start()
    print("[OK] Thread de dados iniciada")

    # Servidor HTTP
    server = HTTPServer(("0.0.0.0", port), DashHandler)
    print(f"[OK] Servidor HTTP em http://localhost:{port}")
    print("     Ctrl+C para encerrar\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[FIM] Servidor encerrado.")
        server.server_close()


if __name__ == "__main__":
    main()
