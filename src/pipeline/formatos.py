"""Formatação de números e textos no padrão brasileiro (usada no terminal, insights e e-mail)."""

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


def _br(texto_numero: str) -> str:
    """Troca o padrão americano (1,234.56) pelo brasileiro (1.234,56)."""
    return texto_numero.replace(",", "X").replace(".", ",").replace("X", ".")


def moeda(valor) -> str:
    """1234.5 -> 'R$ 1.234,50'"""
    return "-" if valor is None else "R$ " + _br(f"{valor:,.2f}")


def moeda_curta(valor) -> str:
    """1003862.14 -> 'R$ 1,0 milhão' | 18926.77 -> 'R$ 18,9 mil'"""
    if valor is None:
        return "-"
    if abs(valor) >= 1_000_000:
        milhoes = valor / 1_000_000
        return f"R$ {_br(f'{milhoes:.1f}')} {'milhão' if milhoes < 2 else 'milhões'}"
    if abs(valor) >= 1_000:
        return f"R$ {_br(f'{valor / 1_000:.1f}')} mil"
    return moeda(valor)


def numero(valor) -> str:
    """7421 -> '7.421'"""
    return "-" if valor is None else _br(f"{valor:,}")


def decimal(valor, casas: int = 1) -> str:
    """15.2 -> '15,2'"""
    return "-" if valor is None else _br(f"{valor:,.{casas}f}")


def pct(valor) -> str:
    """Variação com sinal: 52.1 -> '+52,1%'"""
    return "-" if valor is None else _br(f"{valor:+.1f}") + "%"


def pct_simples(valor) -> str:
    """Participação sem sinal: 87.6 -> '87,6%'"""
    return "-" if valor is None else _br(f"{valor:.1f}") + "%"


def texto(valor) -> str:
    """'cama_mesa_banho' -> 'cama mesa banho'"""
    return "-" if valor is None else str(valor).replace("_", " ")


def nome_mes(mes: str) -> str:
    """'2017-11' -> 'nov/2017'"""
    ano, numero_mes = mes.split("-")
    return f"{MESES[int(numero_mes) - 1]}/{ano}"


PREPOSICOES = {"de", "da", "do", "das", "dos", "e"}


def local(cidade: str, uf: str) -> str:
    """('rio de janeiro', 'RJ') -> 'Rio de Janeiro/RJ' (preposições ficam em minúsculo)"""
    palavras = str(cidade).split()
    nome = " ".join(p if i > 0 and p in PREPOSICOES else p.capitalize() for i, p in enumerate(palavras))
    return f"{nome}/{uf}"


def codigo_curto(codigo) -> str:
    """Códigos de 32 caracteres ficam ilegíveis: mostra só os 8 primeiros."""
    return str(codigo)[:8]
