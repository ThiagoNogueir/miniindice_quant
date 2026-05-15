"""
test_dll.py — Testa a DLL compilada usando ctypes.

Verifica se a IntegracaoQuant.dll esta funcional e consegue
ler os dados do Memory-Mapped File corretamente.

Uso:
  1. Rode test_mmf.py --write em um terminal (simula dados)
  2. Rode test_dll.py em outro terminal (testa a DLL)
"""
import os, sys, time, ctypes, datetime

DLL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "IntegracaoQuant.dll")

def main():
    if not os.path.exists(DLL_PATH):
        print(f"[ERRO] DLL nao encontrada: {DLL_PATH}")
        print("       Execute build_dll.bat primeiro.")
        return

    print(f"[INFO] Carregando DLL: {DLL_PATH}")
    dll = ctypes.WinDLL(DLL_PATH)

    # Define tipos de retorno - campos originais
    dll.GetViesMacro.restype = ctypes.c_int
    dll.GetFairValue.restype = ctypes.c_double
    dll.GetZScore.restype = ctypes.c_double
    dll.GetSpreadAtual.restype = ctypes.c_double
    dll.GetDiRate.restype = ctypes.c_double
    dll.GetDiasUteis.restype = ctypes.c_int
    dll.GetTimestamp.restype = ctypes.c_double
    dll.IsConnected.restype = ctypes.c_int

    # Define tipos de retorno - campos de Score
    dll.GetScoreTotal.restype = ctypes.c_double
    dll.GetScoreCompra.restype = ctypes.c_double
    dll.GetScoreVenda.restype = ctypes.c_double
    dll.GetNumDiretrizes.restype = ctypes.c_int
    dll.GetCandleTimestamp.restype = ctypes.c_double

    print("[OK] DLL carregada com sucesso!")
    print("-" * 100)

    try:
        while True:
            vies = dll.GetViesMacro()
            fv = dll.GetFairValue()
            z = dll.GetZScore()
            sp = dll.GetSpreadAtual()
            di = dll.GetDiRate()
            du = dll.GetDiasUteis()
            ts = dll.GetTimestamp()
            conn = dll.IsConnected()

            # Novos campos de score
            score_total = dll.GetScoreTotal()
            score_compra = dll.GetScoreCompra()
            score_venda = dll.GetScoreVenda()
            num_dir = dll.GetNumDiretrizes()
            candle_ts = dll.GetCandleTimestamp()

            if ts > 0:
                dt = datetime.datetime.fromtimestamp(ts).strftime("%H:%M:%S")
            else:
                dt = "N/A"

            vstr = {1: "COMPRA", -1: "VENDA", 0: "NEUTRO"}.get(vies, "?")
            cstr = "SIM" if conn else "NAO"

            print(
                f"[{dt}] Conn={cstr} Vies={vstr:7s} FV={fv:>10.2f} "
                f"Z={z:>+8.4f} Sp={sp:>+8.2f} DI={di*100:.2f}% DU={du} | "
                f"Score={score_total:>+6.3f} C={score_compra:.0%} V={score_venda:.0%} "
                f"Dir={num_dir}",
                end="\r"
            )
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\n[FIM] Teste encerrado.")

if __name__ == "__main__":
    main()
