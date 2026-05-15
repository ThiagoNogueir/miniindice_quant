/*
 * IntegracaoQuant.c — Ponte de Baixa Latencia (substitui Delphi DLL)
 *
 * DLL 64-bit que le dados binarios do Memory-Mapped File criado pelo
 * Motor Quantitativo Python (quant_engine.py).
 *
 * Estrutura do MMF (96 bytes = 12 doubles, sem problemas de alinhamento):
 *   [0]  double  ViesMacro       (1.0=Compra, -1.0=Venda, 0.0=Neutro)
 *   [1]  double  FairValue
 *   [2]  double  ZScore
 *   [3]  double  SpreadAtual
 *   [4]  double  DiRate
 *   [5]  double  DiasUteis
 *   [6]  double  Timestamp
 *   [7]  double  ScoreTotal      (score composto -1.0 a +1.0)
 *   [8]  double  ScoreCompra     (% diretrizes favoraveis a compra)
 *   [9]  double  ScoreVenda      (% diretrizes favoraveis a venda)
 *   [10] double  NumDiretrizes   (qtd de diretrizes avaliadas)
 *   [11] double  CandleTimestamp (timestamp do ultimo candle M1)
 *
 * Compilar:
 *   gcc -shared -m64 -O2 -o IntegracaoQuant.dll IntegracaoQuant.c -lkernel32
 *   tcc -shared -o IntegracaoQuant.dll IntegracaoQuant.c -lkernel32
 *   cl /LD IntegracaoQuant.c /Fe:IntegracaoQuant.dll
 */

#include <windows.h>

#define MMF_NAME    "Local\\QuantFairValueMMF"
#define NUM_FIELDS  12

/* Lemos como array de 12 doubles (96 bytes) - sem problemas de alinhamento */
static HANDLE  g_hMapFile = NULL;
static double* g_pData = NULL;

static int InitMMF(void)
{
    if (g_pData != NULL)
        return 1;

    g_hMapFile = OpenFileMappingA(FILE_MAP_READ, FALSE, MMF_NAME);
    if (g_hMapFile == NULL)
        return 0;

    g_pData = (double*)MapViewOfFile(
        g_hMapFile, FILE_MAP_READ, 0, 0, NUM_FIELDS * sizeof(double)
    );

    if (g_pData == NULL) {
        CloseHandle(g_hMapFile);
        g_hMapFile = NULL;
        return 0;
    }
    return 1;
}

/* ═══════════════════════════════════════════════════════════════
   Funcoes exportadas (stdcall para Profit/NTSL)
   ═══════════════════════════════════════════════════════════════ */

/* --- Campos originais --- */

__declspec(dllexport) int __stdcall GetViesMacro(void)
{
    if (!InitMMF()) return 0;
    return (int)g_pData[0];
}

__declspec(dllexport) double __stdcall GetFairValue(void)
{
    if (!InitMMF()) return 0.0;
    return g_pData[1];
}

__declspec(dllexport) double __stdcall GetZScore(void)
{
    if (!InitMMF()) return 0.0;
    return g_pData[2];
}

__declspec(dllexport) double __stdcall GetSpreadAtual(void)
{
    if (!InitMMF()) return 0.0;
    return g_pData[3];
}

__declspec(dllexport) double __stdcall GetDiRate(void)
{
    if (!InitMMF()) return 0.0;
    return g_pData[4];
}

__declspec(dllexport) int __stdcall GetDiasUteis(void)
{
    if (!InitMMF()) return 0;
    return (int)g_pData[5];
}

__declspec(dllexport) double __stdcall GetTimestamp(void)
{
    if (!InitMMF()) return 0.0;
    return g_pData[6];
}

/* --- Novos campos de Score por Candle M1 --- */

__declspec(dllexport) double __stdcall GetScoreTotal(void)
{
    if (!InitMMF()) return 0.0;
    return g_pData[7];
}

__declspec(dllexport) double __stdcall GetScoreCompra(void)
{
    if (!InitMMF()) return 0.0;
    return g_pData[8];
}

__declspec(dllexport) double __stdcall GetScoreVenda(void)
{
    if (!InitMMF()) return 0.0;
    return g_pData[9];
}

__declspec(dllexport) int __stdcall GetNumDiretrizes(void)
{
    if (!InitMMF()) return 0;
    return (int)g_pData[10];
}

__declspec(dllexport) double __stdcall GetCandleTimestamp(void)
{
    if (!InitMMF()) return 0.0;
    return g_pData[11];
}

/* --- Conectividade --- */

__declspec(dllexport) int __stdcall IsConnected(void)
{
    if (!InitMMF()) return 0;
    /* Retorna 1 se o timestamp foi escrito (valor > 0) */
    return (g_pData[6] > 0.0) ? 1 : 0;
}

/* ═══════════════════════════════════════════════════════════════ */

static void CleanupMMF(void)
{
    if (g_pData != NULL) {
        UnmapViewOfFile(g_pData);
        g_pData = NULL;
    }
    if (g_hMapFile != NULL) {
        CloseHandle(g_hMapFile);
        g_hMapFile = NULL;
    }
}

BOOL WINAPI DllMain(HINSTANCE hinstDLL, DWORD fdwReason, LPVOID lpvReserved)
{
    switch (fdwReason) {
        case DLL_PROCESS_ATTACH:
            DisableThreadLibraryCalls(hinstDLL);
            break;
        case DLL_PROCESS_DETACH:
            CleanupMMF();
            break;
    }
    return TRUE;
}
