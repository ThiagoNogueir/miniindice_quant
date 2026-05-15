@echo off
REM ================================================================
REM  build_dll.bat — Compila IntegracaoQuant.dll (64-bit)
REM
REM  Pre-requisitos:
REM    - MinGW-w64 instalado (https://www.mingw-w64.org/)
REM    - gcc (x86_64-w64-mingw32-gcc) no PATH
REM
REM  Alternativa MSVC:
REM    cl /LD IntegracaoQuant.c /Fe:IntegracaoQuant.dll /DEF:IntegracaoQuant.def
REM ================================================================

echo.
echo ============================================
echo   Compilando IntegracaoQuant.dll (64-bit)
echo ============================================
echo.

REM Tenta MinGW-w64 primeiro
where gcc >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    echo [INFO] Usando MinGW-w64 gcc...
    gcc -shared -m64 -O2 -o IntegracaoQuant.dll IntegracaoQuant.c IntegracaoQuant.def -lkernel32
    if %ERRORLEVEL% EQU 0 (
        echo [OK] IntegracaoQuant.dll compilada com sucesso!
        echo.
        echo Copie para o diretorio do Profit:
        echo   copy IntegracaoQuant.dll "C:\VeloSys_Client\Sistemas\"
    ) else (
        echo [ERRO] Falha na compilacao com gcc.
    )
    goto :end
)

REM Tenta MSVC
where cl >nul 2>&1
if %ERRORLEVEL% EQU 0 (
    echo [INFO] Usando MSVC cl...
    cl /LD /O2 IntegracaoQuant.c /Fe:IntegracaoQuant.dll /DEF:IntegracaoQuant.def kernel32.lib
    if %ERRORLEVEL% EQU 0 (
        echo [OK] IntegracaoQuant.dll compilada com sucesso!
    ) else (
        echo [ERRO] Falha na compilacao com MSVC.
    )
    goto :end
)

echo [ERRO] Nenhum compilador C encontrado!
echo Instale MinGW-w64: https://www.mingw-w64.org/downloads/
echo Ou use o Visual Studio Build Tools.

:end
echo.
pause
