"""
test_mmf.py — Ferramenta de diagnostico para o Memory-Mapped File.

Uso:
  python test_mmf.py           -> Le o MMF continuamente
  python test_mmf.py --write   -> Simula escrita (para testar a DLL sem MT5)
"""
import sys, time, mmap, struct, datetime

MMF_NAME = "Local\\QuantFairValueMMF"
MMF_SIZE = 96
# 12 doubles: [vies, fair_value, zscore, spread, di_rate, dias_uteis, timestamp,
#              score_total, score_compra, score_venda, num_diretrizes, candle_timestamp]
STRUCT_FMT = "12d"
STRUCT_SIZE = struct.calcsize(STRUCT_FMT)  # 96 bytes

def modo_leitura():
    print(f"[LEITOR] Conectando ao MMF '{MMF_NAME}'...")
    try:
        mm = mmap.mmap(-1, MMF_SIZE, tagname=MMF_NAME, access=mmap.ACCESS_READ)
    except Exception as e:
        print(f"[ERRO] Nao foi possivel abrir MMF: {e}")
        print("       Certifique-se de que o quant_engine.py esta rodando.")
        return
    print(f"[OK] Conectado! Struct size = {STRUCT_SIZE} bytes")
    print("-" * 100)
    try:
        while True:
            mm.seek(0)
            raw = mm.read(STRUCT_SIZE)
            (vies, fv, z, spread, di, du, ts,
             score_total, score_compra, score_venda,
             num_dir, candle_ts) = struct.unpack(STRUCT_FMT, raw)
            if ts > 0:
                dt = datetime.datetime.fromtimestamp(ts).strftime("%H:%M:%S.%f")[:-3]
            else:
                dt = "N/A"
            vstr = {1: "COMPRA", -1: "VENDA", 0: "NEUTRO"}.get(int(vies), "?")
            print(
                f"[{dt}] Vies={vstr:7s} | FV={fv:>10.2f} | Z={z:>+8.4f} | "
                f"Sp={spread:>+8.2f} | DI={di*100:>6.2f}% | DU={int(du)} | "
                f"Score={score_total:>+6.3f} C={score_compra:.0%} V={score_venda:.0%} "
                f"Dir={int(num_dir)}",
                end="\r"
            )
            time.sleep(0.1)
    except KeyboardInterrupt:
        print("\n[FIM] Leitor encerrado.")
    finally:
        mm.close()

def modo_escrita():
    print(f"[SIMULADOR] Criando MMF '{MMF_NAME}'...")
    mm = mmap.mmap(-1, MMF_SIZE, tagname=MMF_NAME, access=mmap.ACCESS_WRITE)
    print("[OK] MMF criado. Simulando dados com Score...")
    print("     (Use test_mmf.py em outro terminal para ler)")
    print("     Ctrl+C para parar.")
    import math
    t = 0
    try:
        while True:
            z = 2.5 * math.sin(t * 0.05)
            vies = 1.0 if z <= -2.0 else (-1.0 if z >= 2.0 else 0.0)
            fv = 130000.0 + 500 * math.sin(t * 0.02)
            spread = z * 50
            di = 0.105
            du = 22.0
            # Simular scores
            score_total = -z / 2.5  # Inversamente proporcional ao Z
            score_compra = max(0.0, score_total)
            score_venda = max(0.0, -score_total)
            num_dir = 6.0
            candle_ts = float(int(time.time() / 60) * 60)  # Arredonda para minuto
            mm.seek(0)
            mm.write(struct.pack(
                STRUCT_FMT,
                vies, fv, z, spread, di, du, time.time(),
                score_total, score_compra, score_venda, num_dir, candle_ts
            ))
            t += 1
            time.sleep(0.05)
    except KeyboardInterrupt:
        print("\n[FIM] Simulador encerrado.")
    finally:
        mm.close()

if __name__ == "__main__":
    if "--write" in sys.argv or "--simular" in sys.argv:
        modo_escrita()
    else:
        modo_leitura()
