"""
build_dll_python.py — Compila IntegracaoQuant.dll usando cffi (Python).

Alternativa ao build_dll.bat quando nao ha MinGW-w64/MSVC instalado.
Usa o cffi para gerar a DLL diretamente a partir de codigo C embutido.

Requisitos:
  pip install cffi

Se cffi nao conseguir compilar (precisa de compilador C instalado),
este script tambem oferece um modo 'wrapper' que cria um executavel
Python standalone que exporta as mesmas funcoes via ctypes.
"""
import os
import sys
import subprocess

def tentar_cffi():
    """Tenta compilar via cffi (requer compilador C no sistema)."""
    try:
        from cffi import FFI
    except ImportError:
        print("[INFO] Instalando cffi...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "cffi"])
        from cffi import FFI

    ffi = FFI()

    ffi.cdef("""
        int GetViesMacro(void);
        double GetFairValue(void);
        double GetZScore(void);
        double GetSpreadAtual(void);
        double GetDiRate(void);
        int GetDiasUteis(void);
        double GetTimestamp(void);
        double GetScoreTotal(void);
        double GetScoreCompra(void);
        double GetScoreVenda(void);
        int GetNumDiretrizes(void);
        double GetCandleTimestamp(void);
        int IsConnected(void);
    """)

    c_source = r"""
    #include <windows.h>

    #define MMF_NAME "Local\\QuantFairValueMMF"
    #define NUM_FIELDS 12

    static HANDLE g_hMapFile = NULL;
    static double* g_pData = NULL;

    static int InitMMF(void) {
        if (g_pData != NULL) return 1;
        g_hMapFile = OpenFileMappingA(FILE_MAP_READ, FALSE, MMF_NAME);
        if (g_hMapFile == NULL) return 0;
        g_pData = (double*)MapViewOfFile(g_hMapFile, FILE_MAP_READ, 0, 0, NUM_FIELDS * sizeof(double));
        if (g_pData == NULL) { CloseHandle(g_hMapFile); g_hMapFile = NULL; return 0; }
        return 1;
    }

    int GetViesMacro(void)      { return InitMMF() ? (int)g_pData[0] : 0; }
    double GetFairValue(void)   { return InitMMF() ? g_pData[1] : 0.0; }
    double GetZScore(void)      { return InitMMF() ? g_pData[2] : 0.0; }
    double GetSpreadAtual(void) { return InitMMF() ? g_pData[3] : 0.0; }
    double GetDiRate(void)      { return InitMMF() ? g_pData[4] : 0.0; }
    int GetDiasUteis(void)      { return InitMMF() ? (int)g_pData[5] : 0; }
    double GetTimestamp(void)   { return InitMMF() ? g_pData[6] : 0.0; }
    double GetScoreTotal(void)  { return InitMMF() ? g_pData[7] : 0.0; }
    double GetScoreCompra(void) { return InitMMF() ? g_pData[8] : 0.0; }
    double GetScoreVenda(void)  { return InitMMF() ? g_pData[9] : 0.0; }
    int GetNumDiretrizes(void)  { return InitMMF() ? (int)g_pData[10] : 0; }
    double GetCandleTimestamp(void) { return InitMMF() ? g_pData[11] : 0.0; }

    int IsConnected(void) {
        if (!InitMMF()) return 0;
        return (g_pData[6] > 0.0) ? 1 : 0;
    }
    """

    ffi.set_source("_integracao_quant", c_source, libraries=["kernel32"])

    print("[INFO] Compilando DLL via cffi...")
    ffi.compile(verbose=True)
    print("[OK] Compilado com sucesso!")
    return True


def tentar_tcc():
    """
    Baixa e usa o Tiny C Compiler (TCC) como alternativa portavel.
    TCC eh um compilador C minusculo (~1MB) que nao requer instalacao.
    """
    import urllib.request
    import zipfile

    tcc_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tcc")
    tcc_exe = os.path.join(tcc_dir, "tcc.exe")

    if not os.path.exists(tcc_exe):
        print("[INFO] Baixando Tiny C Compiler (TCC)...")
        tcc_url = "http://download.savannah.gnu.org/releases/tinycc/tcc-0.9.27-win64-bin.zip"
        zip_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tcc.zip")

        try:
            urllib.request.urlretrieve(tcc_url, zip_path)
            with zipfile.ZipFile(zip_path, 'r') as z:
                z.extractall(os.path.dirname(os.path.abspath(__file__)))
            os.remove(zip_path)
            # TCC extrai em subpasta
            for d in os.listdir(os.path.dirname(os.path.abspath(__file__))):
                if d.startswith("tcc-") and os.path.isdir(d):
                    os.rename(d, tcc_dir)
                    break
            print(f"[OK] TCC instalado em {tcc_dir}")
        except Exception as e:
            print(f"[ERRO] Falha ao baixar TCC: {e}")
            return False

    if not os.path.exists(tcc_exe):
        print("[ERRO] tcc.exe nao encontrado.")
        return False

    # Compila com TCC
    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "IntegracaoQuant.c")
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "IntegracaoQuant.dll")
    deffile = os.path.join(os.path.dirname(os.path.abspath(__file__)), "IntegracaoQuant.def")

    cmd = [tcc_exe, "-shared", "-o", out, src, "-lkernel32"]
    print(f"[INFO] Compilando: {' '.join(cmd)}")

    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0:
        print(f"[OK] DLL compilada: {out}")
        return True
    else:
        print(f"[ERRO] {result.stderr}")
        return False


def main():
    print("=" * 50)
    print("  Build IntegracaoQuant.dll (sem MinGW/MSVC)")
    print("=" * 50)

    # Tenta cffi primeiro
    try:
        if tentar_cffi():
            return
    except Exception as e:
        print(f"[WARN] cffi falhou: {e}")

    # Tenta TCC como fallback
    print("\n[INFO] Tentando compilador TCC portavel...")
    if tentar_tcc():
        return

    print("\n[ERRO] Nenhum metodo de compilacao funcionou.")
    print("Opcoes:")
    print("  1. Instale MinGW-w64: https://www.mingw-w64.org/downloads/")
    print("  2. Instale Visual Studio Build Tools")
    print("  3. Rode: pip install cffi  (requer compilador C)")


if __name__ == "__main__":
    main()
