"""
ibov_loader.py — Carregador de composição da carteira teórica do IBOV.

Faz download diário da carteira teórica do Ibovespa publicada pela B3
e gera o dicionário de pesos normalizado para cálculo do índice sintético.
"""

import csv
import os
import json
import logging
import datetime

import pandas as pd
import requests

logger = logging.getLogger("QuantEngine.IbovLoader")


# URL da B3 para composição da carteira teórica do Ibovespa (CSV)
B3_IBOV_URL = (
    "https://sistemaswebb3-listados.b3.com.br/indexProxy/indexCall/GetPortfolioDay/"
    "eyJsYW5ndWFnZSI6InB0LWJyIiwicGFnZU51bWJlciI6MSwicGFnZVNpemUiOjEyMCwiaW5kZXgi"
    "OiJJQk9WIiwic2VnbWVudCI6IjEifQ=="
)


def carregar_pesos_csv(csv_path: str) -> dict:
    """
    Carrega pesos do IBOV a partir de um arquivo CSV local.

    O CSV deve ter colunas: ticker, weight

    Args:
        csv_path: Caminho para o arquivo CSV.

    Returns:
        Dicionário {ticker: peso} normalizado.
    """
    pesos = {}
    try:
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                ticker = row["ticker"].strip().upper()
                weight = float(row["weight"].strip())
                pesos[ticker] = weight

        # Normaliza os pesos para que somem exatamente 1.0
        total = sum(pesos.values())
        if total > 0:
            pesos = {k: v / total for k, v in pesos.items()}

        logger.info(f"Carregados {len(pesos)} ativos do CSV: {csv_path}")
    except FileNotFoundError:
        logger.error(f"Arquivo CSV de pesos não encontrado: {csv_path}")
    except Exception as e:
        logger.error(f"Erro ao carregar CSV de pesos: {e}")

    return pesos


def baixar_carteira_b3() -> dict:
    """
    Tenta baixar a composição atualizada da carteira teórica do IBOV
    diretamente da API da B3.

    Returns:
        Dicionário {ticker: peso} normalizado, ou dict vazio se falhar.
    """
    pesos = {}
    try:
        logger.info("Baixando carteira teórica do IBOV da B3...")
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "application/json"
        }
        resp = requests.get(B3_IBOV_URL, headers=headers, timeout=15)
        resp.raise_for_status()
        data = resp.json()

        results = data.get("results", [])
        for item in results:
            ticker = item.get("cod", "").strip().upper()
            # O campo 'part' vem como string com vírgula decimal (ex: "12,520")
            part_str = item.get("part", "0").replace(".", "").replace(",", ".")
            weight = float(part_str) / 100.0
            if ticker:
                pesos[ticker] = weight

        # Normaliza
        total = sum(pesos.values())
        if total > 0:
            pesos = {k: v / total for k, v in pesos.items()}

        logger.info(f"Baixados {len(pesos)} ativos da carteira teórica B3.")
    except Exception as e:
        logger.warning(f"Falha ao baixar carteira da B3: {e}")

    return pesos


def salvar_pesos_csv(pesos: dict, csv_path: str):
    """
    Persiste os pesos do IBOV em CSV local como cache/fallback.
    """
    try:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["ticker", "weight"])
            for ticker, weight in sorted(pesos.items(), key=lambda x: -x[1]):
                writer.writerow([ticker, f"{weight:.5f}"])
        logger.info(f"Pesos salvos em {csv_path}")
    except Exception as e:
        logger.error(f"Erro ao salvar CSV de pesos: {e}")


def atualizar_pesos(csv_path: str, forcar: bool = False) -> dict:
    """
    Fluxo principal de atualização de pesos:
    1. Tenta baixar da B3
    2. Se falhar, usa cache CSV local
    3. Salva resultado atualizado no CSV

    Args:
        csv_path: Caminho do CSV local.
        forcar: Se True, força download mesmo que CSV esteja atualizado.

    Returns:
        Dicionário {ticker: peso} normalizado.
    """
    # Verifica se o CSV já foi atualizado hoje
    if not forcar and os.path.exists(csv_path):
        mtime = datetime.datetime.fromtimestamp(os.path.getmtime(csv_path))
        hoje = datetime.datetime.now().date()
        if mtime.date() == hoje:
            logger.info("CSV de pesos já atualizado hoje. Usando cache.")
            return carregar_pesos_csv(csv_path)

    # Tenta download da B3
    pesos = baixar_carteira_b3()

    if pesos and len(pesos) >= 50:
        # Download bem-sucedido, atualiza cache
        salvar_pesos_csv(pesos, csv_path)
        return pesos
    else:
        # Fallback: usa CSV local
        logger.warning("Usando fallback CSV local para pesos do IBOV.")
        return carregar_pesos_csv(csv_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    pesos = atualizar_pesos("ibov_weights.csv", forcar=True)
    print(f"\nTotal de ativos: {len(pesos)}")
    print(f"Soma dos pesos: {sum(pesos.values()):.6f}")
    print("\nTop 10:")
    for i, (ticker, peso) in enumerate(sorted(pesos.items(), key=lambda x: -x[1])[:10]):
        print(f"  {i+1:2d}. {ticker:8s} -> {peso:.5f} ({peso*100:.3f}%)")
