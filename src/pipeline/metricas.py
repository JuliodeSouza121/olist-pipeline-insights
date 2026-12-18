"""Métricas: responde às 8 perguntas de docs/perguntas.md com SQL.

Os números são calculados AQUI, por código. A etapa de insights (Fase 5) só lê o
resultado (dados/metricas/AAAA-MM.json) e nunca faz conta: esse JSON é o "contrato"
entre as fases.

Cada pergunta é um arquivo em src/pipeline/sql/, com o parâmetro $mes (AAAA-MM).

Uso:
    python -m src.pipeline.metricas                # mês mais recente carregado
    python -m src.pipeline.metricas --mes 2017-11  # um mês específico
"""
import argparse
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from .banco import conectar
from .config import PASTA_METRICAS
from .formatos import decimal, moeda, numero, pct, pct_simples, texto

PASTA_SQL = Path(__file__).parent / "sql"

# Perguntas cuja resposta é um resumo de uma linha só (e não uma lista)
RESPOSTA_UNICA = {"prazo_entrega"}


# ================================ Cálculo ================================

def consultas() -> dict[str, str]:
    """Lê os .sql em ordem: '07_prazo_entrega.sql' vira a chave 'prazo_entrega'."""
    return {
        arquivo.stem.split("_", 1)[1]: arquivo.read_text(encoding="utf-8")
        for arquivo in sorted(PASTA_SQL.glob("*.sql"))
    }


def _para_json(valor):
    """Converte tipos do banco que o JSON não entende."""
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    return valor


def executar(con, sql: str, mes: str) -> list[dict]:
    cursor = con.execute(sql, {"mes": mes})
    colunas = [descricao[0] for descricao in cursor.description]
    return [{c: _para_json(v) for c, v in zip(colunas, linha)} for linha in cursor.fetchall()]


def calcular_metricas(con, mes: str) -> dict:
    respostas = {}
    for chave, sql in consultas().items():
        linhas = executar(con, sql, mes)
        respostas[chave] = (linhas[0] if linhas else {}) if chave in RESPOSTA_UNICA else linhas
    return {
        "mes": mes,
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "perguntas": respostas,
    }


def salvar(metricas: dict) -> Path:
    PASTA_METRICAS.mkdir(parents=True, exist_ok=True)
    arquivo = PASTA_METRICAS / f"{metricas['mes']}.json"
    arquivo.write_text(json.dumps(metricas, indent=2, ensure_ascii=False), encoding="utf-8")
    return arquivo


def meses_carregados(con) -> list[str]:
    return [linha[0] for linha in con.execute("SELECT lote FROM controle_cargas ORDER BY lote").fetchall()]


# ============================== Exibição ==============================

def tabela(linhas: list[dict], colunas: list[tuple]) -> str:
    """Monta uma tabela de texto. colunas = [(chave, título, formatador), ...]"""
    celulas = [[fmt(linha[chave]) for chave, _, fmt in colunas] for linha in linhas]
    titulos = [titulo for _, titulo, _ in colunas]
    larguras = [max(len(t), *(len(c[i]) for c in celulas)) if celulas else len(t) for i, t in enumerate(titulos)]
    montar = lambda valores: "  ".join(v.ljust(l) for v, l in zip(valores, larguras))
    return "\n".join(["    " + montar(titulos)] + ["    " + montar(c) for c in celulas])


def formatar(metricas: dict) -> str:
    p = metricas["perguntas"]
    mes = metricas["mes"]
    atual = next((h for h in p["historico_faturamento"] if h["mes"] == mes), {})
    prazo = p["prazo_entrega"]
    curto = lambda v: str(v)[:8]  # códigos longos: mostra só o começo

    partes = [
        f"===== Métricas de {mes} =====",
        f"Faturamento {moeda(atual.get('faturamento'))} ({pct(atual.get('variacao_pct'))} vs mês anterior)"
        f" | {numero(atual.get('pedidos'))} pedidos | ticket médio {moeda(atual.get('ticket_medio'))}",
        "",
        "1. Top 10 itens mais vendidos",
        tabela(p["top_itens"], [("product_id", "produto", curto), ("categoria", "categoria", texto),
                                ("quantidade", "qtd", numero), ("faturamento", "faturamento", moeda)]),
        "",
        "2. Cidades que mais compram (faturamento)",
        tabela(p["cidades_faturamento"], [("cidade", "cidade", texto), ("uf", "UF", texto),
                                          ("faturamento", "faturamento", moeda), ("pedidos", "pedidos", numero)]),
        "",
        "3. Histórico de faturamento (últimos 12 meses)",
        tabela(p["historico_faturamento"][-12:], [("mes", "mês", texto), ("faturamento", "faturamento", moeda),
                                                  ("variacao_pct", "variação", pct), ("pedidos", "pedidos", numero)]),
        "",
        "4. Top 10 vendedores",
        tabela(p["top_vendedores"], [("seller_id", "vendedor", curto), ("cidade", "cidade", texto), ("uf", "UF", texto),
                                     ("faturamento", "faturamento", moeda), ("pedidos", "pedidos", numero)]),
        "",
        "5. Clientes por cidade",
        tabela(p["clientes_por_cidade"], [("cidade", "cidade", texto), ("uf", "UF", texto), ("clientes", "clientes", numero)]),
        "",
        "6. Pedidos por cidade",
        tabela(p["pedidos_por_cidade"], [("cidade", "cidade", texto), ("uf", "UF", texto), ("pedidos", "pedidos", numero)]),
        "",
        "7. Prazo de entrega",
        f"    {numero(prazo.get('pedidos_entregues'))} pedidos entregues | média de "
        f"{decimal(prazo.get('media_dias_entrega'))} dias da compra à entrega",
        f"    no prazo: {numero(prazo.get('no_prazo'))} ({pct_simples(prazo.get('pct_no_prazo'))})"
        f" | atrasados: {numero(prazo.get('atrasados'))}"
        f" (em média {decimal(prazo.get('media_dias_atraso'))} dias após a data estimada)",
        "",
        "8. Itens por categoria (top 10 de " + str(len(p["categorias"])) + ")",
        tabela(p["categorias"][:10], [("categoria", "categoria", texto), ("quantidade", "qtd", numero),
                                      ("pct_itens", "% itens", pct_simples)]),
    ]
    return "\n".join(partes)


# ================================== CLI ==================================

def main() -> None:
    parser = argparse.ArgumentParser(description="Calcula as métricas de um mês")
    parser.add_argument("--mes", help="mês de referência (AAAA-MM); padrão: o mais recente carregado")
    args = parser.parse_args()

    con = conectar()
    try:
        carregados = meses_carregados(con)
        if not carregados:
            sys.exit("Nenhum lote carregado. Rode antes: python -m src.pipeline.ingestao")
        mes = args.mes or carregados[-1]
        if mes not in carregados:
            sys.exit(f"O mês {mes} não está no banco. Carregados: {carregados[0]} a {carregados[-1]}")

        metricas = calcular_metricas(con, mes)
    finally:
        con.close()

    arquivo = salvar(metricas)
    print(formatar(metricas))
    print(f"\nJSON salvo em {arquivo}")


if __name__ == "__main__":
    main()
