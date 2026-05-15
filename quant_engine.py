"""
quant_engine.py - Motor Quantitativo Hibrido de Arbitragem IBOV/WINFUT.

Formulas:
  FairValue = IBOV_spot * (1 + TaxaDI * t/252)
  Spread    = WIN_atual - FairValue
  Z         = (Spread - media) / desvio

Sistema de Scoring por Candle M1:
  Avalia 6 diretrizes independentes a cada candle de 1 minuto.
  Cada diretriz gera score de -1 a +1. Score composto = media ponderada.
  COMPRA (>+0.30), VENDA (<-0.30), NEUTRO (dentro).
"""
import os, sys, json, time, mmap, struct, signal, logging, datetime, threading
from collections import deque
from logging.handlers import RotatingFileHandler
import numpy as np
import MetaTrader5 as mt5
import schedule
from calendario_b3 import dias_uteis_ate
from ibov_loader import atualizar_pesos

def carregar_config(path="config.json"):
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), path)
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)

CFG = carregar_config()
TICKER_WIN = CFG["contracts"]["win_ticker"]
TICKER_DI = CFG["contracts"]["di_ticker"]
TICKER_IBOV = CFG["contracts"]["ibov_ticker"]
WIN_VENC = CFG["contracts"]["win_vencimento"]
WINDOW = CFG["engine"]["window_size"]
Z_BUY = CFG["engine"]["z_score_buy_threshold"]
Z_SELL = CFG["engine"]["z_score_sell_threshold"]
LOOP_S = CFG["engine"]["loop_interval_ms"] / 1000.0
MIN_SAMPLES = CFG["engine"]["min_samples_zscore"]
DI_FALLBACK = CFG["engine"]["di_rate_fallback"]
LOG_INTERVAL = CFG["engine"]["log_interval_seconds"]
MMF_NAME = CFG["mmf"]["name"]
MMF_SIZE = CFG["mmf"]["size"]
CSV_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), CFG["ibov_weights"]["csv_path"])

# Scoring config
SCORE_CFG = CFG.get("scoring", {})
SCORE_THRESHOLD_BUY  = SCORE_CFG.get("threshold_buy", 0.30)
SCORE_THRESHOLD_SELL = SCORE_CFG.get("threshold_sell", -0.30)
SCORE_WEIGHTS = SCORE_CFG.get("weights", {
    "zscore": 0.30,
    "vies_macro": 0.15,
    "momentum": 0.20,
    "volume": 0.10,
    "distancia_fv": 0.15,
    "tendencia_ema": 0.10
})
MOMENTUM_THRESHOLD = SCORE_CFG.get("momentum_threshold_pct", 0.10)
DIST_FV_THRESHOLD  = SCORE_CFG.get("distancia_fv_threshold_pct", 0.30)
VOLUME_MULT        = SCORE_CFG.get("volume_multiplier", 1.5)

# Logging
def setup_logging():
    lc = CFG["logging"]
    lg = logging.getLogger("QuantEngine")
    lg.setLevel(getattr(logging, lc["level"]))
    lp = os.path.join(os.path.dirname(os.path.abspath(__file__)), lc["file"])
    fh = RotatingFileHandler(lp, maxBytes=lc["max_bytes"], backupCount=lc["backup_count"], encoding="utf-8")
    ch = logging.StreamHandler(sys.stdout)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-8s | %(message)s", datefmt="%H:%M:%S")
    fh.setFormatter(fmt); ch.setFormatter(fmt)
    lg.addHandler(fh); lg.addHandler(ch)
    return lg

log = setup_logging()

# Estrutura MMF: 12 doubles (96 bytes)
# [vies, fair_value, zscore, spread, di_rate, dias_uteis, timestamp,
#  score_total, score_compra, score_venda, num_diretrizes, candle_timestamp]
STRUCT_FMT = "12d"
NUM_FIELDS = 12


class ScoringEngine:
    """Avalia 6 diretrizes independentes e gera score composto."""

    def __init__(self):
        # Historicos para calculos de candle M1
        self.candle_closes = deque(maxlen=30)   # Fechamentos M1 para momentum/EMA
        self.candle_volumes = deque(maxlen=30)   # Volumes M1
        self.di_history = deque(maxlen=10)        # Historico de DI para tendencia
        self.last_candle_time = 0                 # Timestamp do ultimo candle processado

    def score_zscore(self, z):
        """Diretriz 1: Z-Score do Fair Value."""
        if z <= Z_BUY:
            return 1.0   # Compra: WIN descontado
        elif z >= Z_SELL:
            return -1.0  # Venda: WIN esticado
        else:
            # Score proporcional linear entre os thresholds
            mid = (Z_BUY + Z_SELL) / 2.0
            rng = (Z_SELL - Z_BUY) / 2.0
            if rng > 0:
                return -((z - mid) / rng)  # Invertido: z alto = venda
            return 0.0

    def score_vies_macro(self, di_current):
        """Diretriz 2: Viés Macro - Tendência da taxa DI."""
        self.di_history.append(di_current)
        if len(self.di_history) < 3:
            return 0.0
        # DI subindo = carry positivo = favorece compra de futuros
        di_arr = list(self.di_history)
        diff = di_arr[-1] - di_arr[0]
        if diff > 0.0001:    # DI subindo
            return 1.0
        elif diff < -0.0001: # DI caindo
            return -1.0
        return 0.0

    def score_momentum(self, closes):
        """Diretriz 3: Momentum - Rate of Change 5 candles."""
        if len(closes) < 6:
            return 0.0
        roc = (closes[-1] - closes[-5]) / closes[-5] * 100.0
        threshold = MOMENTUM_THRESHOLD
        if roc > threshold:
            return min(1.0, roc / (threshold * 3))   # Escala gradual
        elif roc < -threshold:
            return max(-1.0, roc / (threshold * 3))
        return 0.0

    def score_volume(self, volumes, closes):
        """Diretriz 4: Volume Relativo com direção do preço."""
        if len(volumes) < 5 or len(closes) < 2:
            return 0.0
        vol_arr = list(volumes)
        vol_media = np.mean(vol_arr[:-1])
        vol_atual = vol_arr[-1]
        if vol_media <= 0:
            return 0.0
        vol_ratio = vol_atual / vol_media
        if vol_ratio > VOLUME_MULT:
            # Volume alto: direcao depende do preco
            if closes[-1] > closes[-2]:
                return min(1.0, (vol_ratio - 1.0) / 2.0)   # Compra
            elif closes[-1] < closes[-2]:
                return max(-1.0, -(vol_ratio - 1.0) / 2.0)  # Venda
        return 0.0

    def score_distancia_fv(self, win, fair_value):
        """Diretriz 5: Distância percentual do Fair Value."""
        if fair_value <= 0:
            return 0.0
        dist_pct = (win - fair_value) / fair_value * 100.0
        threshold = DIST_FV_THRESHOLD
        if dist_pct < -threshold:
            # WIN muito abaixo do FV = compra
            return min(1.0, abs(dist_pct) / (threshold * 3))
        elif dist_pct > threshold:
            # WIN muito acima do FV = venda
            return max(-1.0, -dist_pct / (threshold * 3))
        return 0.0

    def score_tendencia_ema(self, closes):
        """Diretriz 6: Tendência de curto prazo - EMA9 vs EMA21."""
        if len(closes) < 21:
            return 0.0
        arr = np.array(closes)
        ema9 = self._ema(arr, 9)
        ema21 = self._ema(arr, 21)
        if ema9 > ema21:
            diff_pct = (ema9 - ema21) / ema21 * 100
            return min(1.0, diff_pct * 10)   # Escala gradual
        elif ema9 < ema21:
            diff_pct = (ema21 - ema9) / ema21 * 100
            return max(-1.0, -diff_pct * 10)
        return 0.0

    def _ema(self, data, period):
        """Calcula EMA do último valor."""
        if len(data) < period:
            return data[-1]
        k = 2.0 / (period + 1)
        ema = data[0]
        for v in data[1:]:
            ema = v * k + ema * (1 - k)
        return ema

    def add_candle(self, close, volume):
        """Registra dados de um novo candle M1."""
        self.candle_closes.append(close)
        self.candle_volumes.append(volume)

    def compute(self, z, di, win, fair_value):
        """Calcula score composto de todas as 6 diretrizes."""
        closes = list(self.candle_closes)
        volumes = list(self.candle_volumes)

        # Calcular cada diretriz
        s1 = self.score_zscore(z)
        s2 = self.score_vies_macro(di)
        s3 = self.score_momentum(closes)
        s4 = self.score_volume(volumes, closes)
        s5 = self.score_distancia_fv(win, fair_value)
        s6 = self.score_tendencia_ema(closes)

        w = SCORE_WEIGHTS
        score_total = (
            s1 * w.get("zscore", 0.30) +
            s2 * w.get("vies_macro", 0.15) +
            s3 * w.get("momentum", 0.20) +
            s4 * w.get("volume", 0.10) +
            s5 * w.get("distancia_fv", 0.15) +
            s6 * w.get("tendencia_ema", 0.10)
        )

        # Scores para compra e venda (contabiliza quantas diretrizes apontam)
        scores = [s1, s2, s3, s4, s5, s6]
        score_compra = sum(1 for s in scores if s > 0.3) / len(scores)
        score_venda  = sum(1 for s in scores if s < -0.3) / len(scores)
        num_diretrizes = len(scores)

        # Classificacao final
        if score_total > SCORE_THRESHOLD_BUY:
            vies = 1
        elif score_total < SCORE_THRESHOLD_SELL:
            vies = -1
        else:
            vies = 0

        details = {
            "zscore": s1, "vies_macro": s2, "momentum": s3,
            "volume": s4, "distancia_fv": s5, "tendencia_ema": s6,
            "total": score_total, "vies": vies,
            "pct_compra": score_compra, "pct_venda": score_venda
        }

        return vies, score_total, score_compra, score_venda, num_diretrizes, details


class QuantEngine:
    def __init__(self):
        self.running = False
        self.weights = {}
        self.spreads = deque(maxlen=WINDOW)
        self.dias_uteis = 0
        self.mm = None
        self._last_log = 0
        self._last_candle_min = -1
        self.ticks = 0
        self.erros = 0
        self.scoring = ScoringEngine()

    def init_mt5(self):
        mc = CFG.get("mt5", {})
        kw = {}
        if mc.get("terminal_path"): kw["path"] = mc["terminal_path"]
        if mc.get("login"): kw["login"] = mc["login"]
        if mc.get("password"): kw["password"] = mc["password"]
        if mc.get("server"): kw["server"] = mc["server"]
        if mc.get("timeout"): kw["timeout"] = mc["timeout"]
        if not mt5.initialize(**kw):
            raise RuntimeError(f"MT5 init falhou: {mt5.last_error()}")
        log.info(f"MT5 conectado - build {mt5.version()}")
        for s in [TICKER_WIN, TICKER_DI, TICKER_IBOV] + list(self.weights.keys()):
            mt5.symbol_select(s, True)

    def load_weights(self):
        self.weights = atualizar_pesos(CSV_PATH)
        if not self.weights:
            raise RuntimeError("Sem pesos IBOV!")
        log.info(f"IBOV: {len(self.weights)} ativos carregados")

    def calc_du(self):
        self.dias_uteis = dias_uteis_ate(WIN_VENC, datetime.date.today().isoformat())
        log.info(f"DU ate {WIN_VENC}: {self.dias_uteis}")

    def alloc_mmf(self):
        self.mm = mmap.mmap(-1, MMF_SIZE, tagname=MMF_NAME, access=mmap.ACCESS_WRITE)
        log.info(f"MMF alocado: '{MMF_NAME}' ({MMF_SIZE}B)")

    def get_di(self):
        t = mt5.symbol_info_tick(TICKER_DI)
        if t and t.last > 0:
            return t.last / 100.0
        return DI_FALLBACK

    def get_ibov(self):
        t = mt5.symbol_info_tick(TICKER_IBOV)
        if t and t.last > 0:
            return t.last
        # Fallback sintetico
        v = 0.0
        for tk, w in self.weights.items():
            ti = mt5.symbol_info_tick(tk)
            if ti and ti.last > 0:
                v += ti.last * w
        return v

    def get_candle_m1(self):
        """Busca o candle M1 mais recente do WIN no MT5."""
        rates = mt5.copy_rates_from_pos(TICKER_WIN, mt5.TIMEFRAME_M1, 0, 1)
        if rates is not None and len(rates) > 0:
            return rates[0]  # (time, open, high, low, close, tick_volume, spread, real_volume)
        return None

    def is_new_candle(self):
        """Detecta se um novo candle M1 se formou."""
        candle = self.get_candle_m1()
        if candle is None:
            return False, None
        candle_min = candle['time']
        if candle_min != self._last_candle_min:
            self._last_candle_min = candle_min
            return True, candle
        return False, candle

    def write_mmf(self, vies, fv, z, spread, di, score_total, score_compra, score_venda, num_dir, candle_ts):
        try:
            self.mm.seek(0)
            self.mm.write(struct.pack(
                STRUCT_FMT,
                float(vies), fv, z, spread, di, float(self.dias_uteis), time.time(),
                score_total, score_compra, score_venda, float(num_dir), float(candle_ts)
            ))
        except Exception as e:
            log.error(f"MMF write error: {e}")

    def run_loop(self):
        log.info("=" * 60)
        log.info(f"  MOTOR QUANT INICIADO | WIN={TICKER_WIN} DI={TICKER_DI}")
        log.info(f"  Venc={WIN_VENC} DU={self.dias_uteis} Janela={WINDOW}")
        log.info(f"  Z-Thresholds: Compra<={Z_BUY} Venda>={Z_SELL}")
        log.info(f"  Score Thresholds: Compra>{SCORE_THRESHOLD_BUY} Venda<{SCORE_THRESHOLD_SELL}")
        log.info(f"  Diretrizes: {len(SCORE_WEIGHTS)} | Pesos: {SCORE_WEIGHTS}")
        log.info("=" * 60)

        while self.running:
            try:
                ibov = self.get_ibov()
                wt = mt5.symbol_info_tick(TICKER_WIN)
                if ibov <= 0 or not wt or wt.last <= 0:
                    self.erros += 1; time.sleep(LOOP_S); continue
                win = wt.last
                di = self.get_di()
                self.ticks += 1

                # Fair Value
                fv = ibov * (1.0 + di * (self.dias_uteis / 252.0))

                # Spread + Z-Score
                sp = win - fv
                self.spreads.append(sp)
                z = 0.0
                if len(self.spreads) > MIN_SAMPLES:
                    a = np.array(self.spreads)
                    mu, sigma = np.mean(a), np.std(a)
                    z = (sp - mu) / (sigma if sigma > 1e-10 else 1.0)

                # ── Detecção de Candle M1 + Score de Diretrizes ──
                new_candle, candle_data = self.is_new_candle()
                candle_ts = 0.0

                if new_candle and candle_data is not None:
                    # Registrar dados do candle
                    close_price = candle_data['close']
                    volume = candle_data['tick_volume']
                    candle_ts = float(candle_data['time'])
                    self.scoring.add_candle(close_price, volume)
                    log.debug(f"Novo candle M1: close={close_price:.2f} vol={volume}")
                elif candle_data is not None:
                    candle_ts = float(candle_data['time'])

                # Computar score composto (a cada tick, com dados atualizados)
                vies, score_total, score_compra, score_venda, num_dir, details = \
                    self.scoring.compute(z, di, win, fv)

                # Escreve MMF expandida
                self.write_mmf(vies, fv, z, sp, di, score_total, score_compra, score_venda, num_dir, candle_ts)

                # Log periodico
                now = time.time()
                if now - self._last_log >= LOG_INTERVAL:
                    self._last_log = now
                    vs = {1: "COMPRA", -1: "VENDA", 0: "NEUTRO"}[vies]
                    log.info(
                        f"IBOV={ibov:.2f} WIN={win:.2f} FV={fv:.2f} "
                        f"Sp={sp:+.2f} Z={z:+.4f} DI={di*100:.2f}% "
                        f"Score={score_total:+.4f} Vies={vs}"
                    )
                    log.info(
                        f"  Diretrizes: Z={details['zscore']:+.2f} "
                        f"Macro={details['vies_macro']:+.2f} "
                        f"Mom={details['momentum']:+.2f} "
                        f"Vol={details['volume']:+.2f} "
                        f"DistFV={details['distancia_fv']:+.2f} "
                        f"EMA={details['tendencia_ema']:+.2f} "
                        f"| Compra={details['pct_compra']:.0%} Venda={details['pct_venda']:.0%}"
                    )

                # Log detalhado a cada novo candle
                if new_candle:
                    vs = {1: "COMPRA", -1: "VENDA", 0: "NEUTRO"}[vies]
                    log.info(f">>> CANDLE M1 | Score={score_total:+.4f} => {vs} | "
                             f"Compra={score_compra:.0%} Venda={score_venda:.0%}")

                time.sleep(LOOP_S)
            except Exception as e:
                log.error(f"Loop error: {e}", exc_info=True)
                self.erros += 1; time.sleep(0.1)

    def schedule_tasks(self):
        def daily():
            log.info("Atualizacao diaria...")
            self.load_weights(); self.calc_du()
            for s in self.weights: mt5.symbol_select(s, True)
        ut = CFG["ibov_weights"].get("update_time", "08:30")
        schedule.every().day.at(ut).do(daily)
        def sched_loop():
            while self.running:
                schedule.run_pending(); time.sleep(1)
        threading.Thread(target=sched_loop, daemon=True).start()
        log.info(f"Scheduler: atualizacao diaria as {ut}")

    def start(self):
        log.info("Inicializando Motor Quantitativo...")
        self.load_weights()
        self.calc_du()
        self.init_mt5()
        self.alloc_mmf()
        self.running = True
        self.schedule_tasks()
        try:
            self.run_loop()
        except KeyboardInterrupt:
            log.info("Ctrl+C recebido")
        finally:
            self.shutdown()

    def shutdown(self):
        self.running = False
        log.info(f"Stats: {self.ticks} ticks, {self.erros} erros")
        if self.mm:
            try:
                self.mm.seek(0)
                self.mm.write(struct.pack(STRUCT_FMT, *([0.0] * NUM_FIELDS)))
                self.mm.close()
            except: pass
        try: mt5.shutdown()
        except: pass
        log.info("Motor encerrado.")

def main():
    eng = QuantEngine()
    signal.signal(signal.SIGINT, lambda s, f: setattr(eng, 'running', False))
    signal.signal(signal.SIGTERM, lambda s, f: setattr(eng, 'running', False))
    eng.start()

if __name__ == "__main__":
    main()
