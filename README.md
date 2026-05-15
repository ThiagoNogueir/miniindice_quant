# 📊 Mini Índice Quant — Motor Quantitativo de Arbitragem IBOV/WINFUT

Sistema quantitativo híbrido para análise de arbitragem entre IBOV e Mini Índice (WINFUT), com dashboard web em tempo real e scoring multi-timeframe baseado em 6 diretrizes independentes.

---

## 📋 Pré-requisitos

| Requisito          | Versão mínima | Observação                                    |
|--------------------|---------------|-----------------------------------------------|
| **Python**         | 3.10+         | Recomendado 3.11 ou superior                  |
| **MetaTrader 5**   | Terminal MT5  | Necessário apenas no modo produção            |
| **pip**            | 22+           | Gerenciador de pacotes do Python              |

> **Nota:** O modo **demo** não requer MetaTrader 5 instalado.

---

## 🚀 Como Iniciar

### 1. Clonar / acessar o projeto

```powershell
cd C:\Projetos\miniindice_quant
```

### 2. Criar ambiente virtual (recomendado)

```powershell
python -m venv venv
.\venv\Scripts\activate
```

### 3. Instalar dependências

```powershell
pip install -r requirements.txt
```

### 4. Iniciar o Dashboard (interface web)

#### Modo Demo (sem MT5 — dados simulados)

```powershell
python dashboard_server.py --demo
```

#### Modo Produção (com MT5 conectado)

```powershell
python dashboard_server.py
```

Após iniciar, abra no navegador:

```
http://localhost:5555
```

### 5. Iniciar o Motor Quantitativo (engine principal)

> ⚠️ Requer MetaTrader 5 conectado e configurado no `config.json`.

```powershell
python quant_engine.py
```

---

## 📁 Estrutura do Projeto

```
miniindice_quant/
├── dashboard_server.py    # Servidor HTTP do dashboard (porta 5555)
├── dashboard.html         # Interface web do dashboard
├── quant_engine.py        # Motor quantitativo principal (MMF + MT5)
├── config.json            # Configurações (tickers, thresholds, MT5)
├── requirements.txt       # Dependências Python
├── calendario_b3.py       # Cálculo de dias úteis B3
├── ibov_loader.py         # Carregador de pesos do IBOV
├── ibov_weights.csv       # Pesos dos ativos do IBOV
├── build_dll_python.py    # Build da DLL de integração
├── IntegracaoQuant.dll    # DLL compilada para integração externa
├── RoboQuantExec.ntsl     # Robô de execução para Profit Pro
├── test_dll.py            # Testes da DLL
└── test_mmf.py            # Testes da Memory Mapped File
```

---

## ⚙️ Configuração (`config.json`)

Edite o `config.json` antes de rodar em produção:

```jsonc
{
    "mt5": {
        "terminal_path": null,  // Caminho do terminal MT5 (opcional)
        "login": null,          // Login da conta MT5
        "password": null,       // Senha da conta
        "server": null          // Servidor da corretora
    },
    "contracts": {
        "win_ticker": "WINM26",           // Ticker do mini índice
        "di_ticker": "DI1F27",            // Contrato DI futuro
        "win_vencimento": "2026-06-17"    // Data de vencimento
    }
}
```

---

## 🧪 Execução Rápida (Teste)

Para testar o sistema inteiro sem MetaTrader 5, basta rodar:

```powershell
python dashboard_server.py --demo
```

O dashboard abrirá em `http://localhost:5555` com dados simulados, exibindo:
- **Fair Value** vs **WIN** em tempo real
- **Z-Score** do spread
- **Scoring multi-timeframe** (M1, M5, M15, H1)
- **Componentes do IBOV** com variação por timeframe
- **Contratos DI Futuro**

---

## 🛑 Como Encerrar

Pressione `Ctrl+C` no terminal onde o servidor está rodando.

---

## 📌 Comandos Resumidos

| Ação                        | Comando                              |
|-----------------------------|--------------------------------------|
| Instalar dependências       | `pip install -r requirements.txt`    |
| Dashboard (modo demo)       | `python dashboard_server.py --demo`  |
| Dashboard (produção)        | `python dashboard_server.py`         |
| Motor quantitativo          | `python quant_engine.py`             |
| Testar DLL                  | `python test_dll.py`                 |
| Testar MMF                  | `python test_mmf.py`                 |
