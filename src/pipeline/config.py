"""Configuração central: caminhos do projeto e variáveis do .env.

Todos os outros módulos importam daqui, em vez de montar caminhos por conta própria.
Rodar direto verifica o ambiente:  python -m src.pipeline.config
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Raiz do projeto = duas pastas acima deste arquivo (src/pipeline/config.py)
RAIZ = Path(__file__).resolve().parents[2]

PASTA_BRUTO = RAIZ / "dados" / "bruto"      # dados originais, nunca alterados
PASTA_ENTRADA = RAIZ / "dados" / "entrada"  # lotes mensais liberados pelo simulador
PASTA_BANCO = RAIZ / "dados" / "banco"      # banco DuckDB
PASTA_METRICAS = RAIZ / "dados" / "metricas"  # respostas das 8 perguntas, por mês (JSON)
PASTA_INSIGHTS = RAIZ / "dados" / "insights"  # frases geradas a partir das métricas (JSON)
PASTA_EMAILS = RAIZ / "dados" / "emails"      # prévias HTML dos e-mails
PASTA_LOGS = RAIZ / "logs"
PASTA_ESTADO = RAIZ / "estado"              # o que já foi processado

load_dotenv(RAIZ / ".env")

# Meses usados na simulação (fora disso os dados são incompletos, ver docs/perguntas.md)
PERIODO_INICIO = "2017-01"
PERIODO_FIM = "2018-08"

MODO_INSIGHTS = os.getenv("MODO_INSIGHTS", "regras")
GMAIL_USUARIO = os.getenv("GMAIL_USUARIO", "").strip()
# O Google mostra a senha de app em blocos ("abcd efgh ijkl mnop"): os espaços são removidos
GMAIL_SENHA_APP = os.getenv("GMAIL_SENHA_APP", "").replace(" ", "")
EMAIL_DESTINO = os.getenv("EMAIL_DESTINO", "").strip()
# Desligado por padrão: o pipeline só gera a prévia em dados/emails/ até você ligar
ENVIAR_EMAIL = os.getenv("ENVIAR_EMAIL", "nao").strip().lower() in {"sim", "s", "true", "1"}

# As 9 tabelas do dataset Olist (nome sem extensão).
# Cada uma pode estar em .csv (original do Kaggle) ou .xlsx (convertida no Excel).
TABELAS_ESPERADAS = [
    "olist_customers_dataset",
    "olist_geolocation_dataset",
    "olist_orders_dataset",
    "olist_order_items_dataset",
    "olist_order_payments_dataset",
    "olist_order_reviews_dataset",
    "olist_products_dataset",
    "olist_sellers_dataset",
    "product_category_name_translation",
]
EXTENSOES_ACEITAS = [".csv", ".xlsx"]


def localizar_tabela(nome: str) -> Path | None:
    """Devolve o arquivo da tabela em dados/bruto (.csv ou .xlsx), ou None se não existir."""
    for extensao in EXTENSOES_ACEITAS:
        arquivo = PASTA_BRUTO / f"{nome}{extensao}"
        if arquivo.exists():
            return arquivo
    return None


def ler_tabela_bruta(nome: str):
    """Lê uma tabela de dados/bruto como texto puro, sem interpretar tipos.

    utf-8-sig remove o BOM (marca invisível no início de alguns CSVs, como o de categorias).
    """
    import pandas as pd  # importado aqui para o config continuar leve

    arquivo = localizar_tabela(nome)
    if arquivo is None:
        raise FileNotFoundError(f"Tabela {nome} não encontrada em {PASTA_BRUTO}")
    if arquivo.suffix == ".xlsx":
        return pd.read_excel(arquivo, dtype=str)
    return pd.read_csv(arquivo, dtype=str, encoding="utf-8-sig")


def verificar_ambiente() -> bool:
    """Mostra o estado do ambiente e devolve True se está tudo pronto."""
    print(f"Python: {sys.version.split()[0]}")
    print(f"Raiz do projeto: {RAIZ}")
    print(f"Modo de insights: {MODO_INSIGHTS}")
    print(f".env encontrado: {'sim' if (RAIZ / '.env').exists() else 'não (copie o .env.example)'}")
    print(f"\nDados em {PASTA_BRUTO}:")

    tudo_ok = True
    for nome in TABELAS_ESPERADAS:
        arquivo = localizar_tabela(nome)
        if arquivo:
            print(f"  [ok]    {arquivo.name} ({arquivo.stat().st_size / 1e6:.1f} MB)")
        else:
            print(f"  [falta] {nome} (.csv ou .xlsx)")
            tudo_ok = False

    print("\nAmbiente pronto." if tudo_ok else "\nAmbiente incompleto: veja os itens [falta].")
    return tudo_ok


if __name__ == "__main__":
    sys.exit(0 if verificar_ambiente() else 1)
