"""
calendario_b3.py — Calendário de dias úteis da B3 (Brasil, Bolsa, Balcão).

Gerencia o cálculo preciso de dias úteis entre datas usando a biblioteca
bizdays com o calendário oficial de feriados bancários brasileiros (ANBIMA).
"""

import datetime
from bizdays import Calendar

# ──────────────────────────────────────────────────────────────────────
# Feriados nacionais fixos + feriados de mercado (ANBIMA) 2024-2030
# Atualizar anualmente conforme publicação da ANBIMA
# ──────────────────────────────────────────────────────────────────────
FERIADOS_NACIONAIS = [
    # 2025
    "2025-01-01", "2025-03-03", "2025-03-04", "2025-04-18", "2025-04-21",
    "2025-05-01", "2025-06-19", "2025-09-07", "2025-10-12", "2025-11-02",
    "2025-11-15", "2025-11-20", "2025-12-24", "2025-12-25", "2025-12-31",
    # 2026
    "2026-01-01", "2026-02-16", "2026-02-17", "2026-04-03", "2026-04-21",
    "2026-05-01", "2026-06-04", "2026-09-07", "2026-10-12", "2026-11-02",
    "2026-11-15", "2026-11-20", "2026-12-24", "2026-12-25", "2026-12-31",
    # 2027
    "2027-01-01", "2027-02-08", "2027-02-09", "2027-03-26", "2027-04-21",
    "2027-05-01", "2027-05-27", "2027-09-07", "2027-10-12", "2027-11-02",
    "2027-11-15", "2027-11-20", "2027-12-24", "2027-12-25", "2027-12-31",
    # 2028
    "2028-01-01", "2028-02-28", "2028-02-29", "2028-04-14", "2028-04-21",
    "2028-05-01", "2028-06-08", "2028-09-07", "2028-10-12", "2028-11-02",
    "2028-11-15", "2028-11-20", "2028-12-24", "2028-12-25", "2028-12-31",
]


def criar_calendario_b3() -> Calendar:
    """
    Cria e retorna um Calendar de dias úteis com feriados ANBIMA/B3.
    """
    cal = Calendar(
        holidays=FERIADOS_NACIONAIS,
        weekdays=["Saturday", "Sunday"],
        name="B3"
    )
    return cal


def dias_uteis_ate(data_vencimento: str, data_referencia: str = None) -> int:
    """
    Calcula o número de dias úteis entre a data de referência e o vencimento.

    Args:
        data_vencimento: Data de vencimento no formato 'YYYY-MM-DD'.
        data_referencia: Data base (default: hoje).

    Returns:
        Número de dias úteis restantes.
    """
    cal = criar_calendario_b3()
    if data_referencia is None:
        data_referencia = datetime.date.today().isoformat()

    return cal.bizdays(data_referencia, data_vencimento)


def proximo_dia_util(data: str = None) -> str:
    """
    Retorna o próximo dia útil a partir de uma data.
    """
    cal = criar_calendario_b3()
    if data is None:
        data = datetime.date.today().isoformat()
    return cal.following(data).isoformat()


def eh_dia_util(data: str = None) -> bool:
    """
    Verifica se uma data é dia útil na B3.
    """
    cal = criar_calendario_b3()
    if data is None:
        data = datetime.date.today().isoformat()
    return cal.isbizday(data)


if __name__ == "__main__":
    # Testes rápidos
    venc = "2026-06-17"
    hoje = datetime.date.today().isoformat()
    du = dias_uteis_ate(venc, hoje)
    print(f"Dias úteis entre {hoje} e {venc}: {du}")
    print(f"Hoje é dia útil? {eh_dia_util(hoje)}")
    print(f"Próximo dia útil: {proximo_dia_util(hoje)}")
