"""Ingestão: lê cadastros e lotes, converte tipos, valida e grava no DuckDB.

Uso:
    python -m src.pipeline.ingestao                         # carrega os lotes novos
    python -m src.pipeline.ingestao --mes 2017-03           # recarrega um lote específico
    python -m src.pipeline.ingestao --recarregar-cadastros  # atualiza os cadastros
    python -m src.pipeline.ingestao --status                # mostra o que está no banco

Garantias:
- Lote com ERRO não entra no banco (o relatório fica em logs/validacao/AAAA-MM.json).
- Idempotente: recarregar um lote substitui os dados dele, nunca duplica.
- Transação: ou o lote entra inteiro, ou nada muda.
"""
import argparse
import json
import logging
import sys
import time
from dataclasses import asdict
from datetime import datetime

import pandas as pd

from .banco import conectar
from .config import PASTA_ENTRADA, PASTA_LOGS, ler_tabela_bruta
from .simulador import ARQUIVO_MANIFESTO, meses_liberados
from .validacao import AVISO, ERRO, tem_erro, validar_cadastro, validar_lote

log = logging.getLogger(__name__)

FORMATO_DATA = "%Y-%m-%d %H:%M:%S"
PASTA_RELATORIOS = PASTA_LOGS / "validacao"

# Tipos de cada tabela do lote e a tabela de destino no banco
TABELAS_LOTE = {
    "orders": {
        "destino": "fato_pedidos",
        "datas": ["order_purchase_timestamp", "order_approved_at", "order_delivered_carrier_date",
                  "order_delivered_customer_date", "order_estimated_delivery_date"],
    },
    "order_items": {
        "destino": "fato_itens",
        "inteiros": ["order_item_id"],
        "datas": ["shipping_limit_date"],
        "decimais": ["price", "freight_value"],
    },
    "order_payments": {
        "destino": "fato_pagamentos",
        "inteiros": ["payment_sequential", "payment_installments"],
        "decimais": ["payment_value"],
    },
    "order_reviews": {
        "destino": "fato_avaliacoes",
        "inteiros": ["review_score"],
        "datas": ["review_creation_date", "review_answer_timestamp"],
    },
}

CADASTROS = {
    "dim_clientes": {
        "arquivo": "olist_customers_dataset", "chave": "customer_id",
        "ceps": ["customer_zip_code_prefix"],
    },
    "dim_produtos": {
        "arquivo": "olist_products_dataset", "chave": "product_id",
        "inteiros": ["product_name_lenght", "product_description_lenght", "product_photos_qty",
                     "product_weight_g", "product_length_cm", "product_height_cm", "product_width_cm"],
    },
    "dim_vendedores": {
        "arquivo": "olist_sellers_dataset", "chave": "seller_id",
        "ceps": ["seller_zip_code_prefix"],
    },
    "dim_categorias": {
        "arquivo": "product_category_name_translation", "chave": "product_category_name",
    },
}


# ============================ Tratamento de tipos ============================

def converter(df: pd.DataFrame, nome: str, datas=(), inteiros=(), decimais=(), ceps=(), **_) -> tuple[pd.DataFrame, dict]:
    """Converte colunas de texto para o tipo certo.

    Devolve a tabela convertida e, por coluna, quantos valores NÃO converteram
    (tinham conteúdo antes e ficaram vazios depois): isso vira ERRO na validação.
    """
    df = df.copy()
    falhas = {}

    def registrar(coluna, original, convertido):
        falhas[f"{nome}.{coluna}"] = int((original.notna() & convertido.isna()).sum())

    for coluna in datas:
        convertido = pd.to_datetime(df[coluna], format=FORMATO_DATA, errors="coerce")
        registrar(coluna, df[coluna], convertido)
        df[coluna] = convertido

    for coluna in inteiros:
        numero = pd.to_numeric(df[coluna], errors="coerce")
        numero = numero.where(numero % 1 == 0)  # 1.5 não é inteiro: conta como falha
        registrar(coluna, df[coluna], numero)
        df[coluna] = numero.astype("Int64")

    for coluna in decimais:
        # Nos .xlsx os valores vieram como texto ('58.90'): to_numeric resolve
        numero = pd.to_numeric(df[coluna], errors="coerce").round(2)
        registrar(coluna, df[coluna], numero)
        df[coluna] = numero

    for coluna in ceps:
        # No .xlsx o CEP virou número e perdeu o zero à esquerda ('9790' ou '9790.0' -> '09790')
        df[coluna] = df[coluna].str.split(".").str[0].str.strip().str.zfill(5)

    return df, falhas


def inserir(con, tabela: str, df: pd.DataFrame) -> None:
    """Insere um DataFrame numa tabela, casando as colunas pelo nome."""
    con.register("df_temporario", df)
    con.execute(f"INSERT INTO {tabela} BY NAME SELECT * FROM df_temporario")
    con.unregister("df_temporario")


def imprimir_problemas(problemas) -> None:
    for p in problemas:
        exemplos = f" | ex.: {', '.join(p.exemplos)}" if p.exemplos else ""
        registrar = log.error if p.nivel == ERRO else log.warning
        registrar(f"      [{p.nivel}] {p.descricao}: {p.quantidade}{exemplos}")


# ================================ Cadastros ================================

def carregar_cadastros(con, forcar: bool = False) -> bool:
    if not forcar and con.execute("SELECT count(*) FROM dim_clientes").fetchone()[0] > 0:
        log.info("Cadastros: já carregados (use --recarregar-cadastros para atualizar)")
        return True

    inicio = time.perf_counter()
    preparados, todos_problemas = {}, []
    for tabela, spec in CADASTROS.items():
        df, falhas = converter(ler_tabela_bruta(spec["arquivo"]), tabela, **spec)
        problemas = validar_cadastro(tabela, df, spec["chave"], falhas)
        preparados[tabela] = df
        todos_problemas += problemas

    if tem_erro(todos_problemas):
        log.error("Cadastros: REJEITADOS")
        imprimir_problemas(todos_problemas)
        return False

    con.begin()
    try:
        for tabela, df in preparados.items():
            con.execute(f"DELETE FROM {tabela}")
            inserir(con, tabela, df)
        con.commit()
    except Exception:
        con.rollback()
        raise

    resumo = ", ".join(f"{t}={len(df)}" for t, df in preparados.items())
    log.info(f"Cadastros: carregados em {time.perf_counter() - inicio:.1f}s ({resumo})")
    imprimir_problemas(todos_problemas)
    return True


def ids_dos_cadastros(con) -> dict[str, set]:
    def ids(sql):
        return {linha[0] for linha in con.execute(sql).fetchall()}
    return {
        "clientes": ids("SELECT customer_id FROM dim_clientes"),
        "produtos": ids("SELECT product_id FROM dim_produtos"),
        "vendedores": ids("SELECT seller_id FROM dim_vendedores"),
    }


# ================================== Lotes ==================================

def salvar_relatorio(mes: str, situacao: str, problemas) -> None:
    PASTA_RELATORIOS.mkdir(parents=True, exist_ok=True)
    relatorio = {
        "lote": mes,
        "situacao": situacao,
        "verificado_em": datetime.now().isoformat(timespec="seconds"),
        "problemas": [asdict(p) for p in problemas],
    }
    (PASTA_RELATORIOS / f"{mes}.json").write_text(
        json.dumps(relatorio, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def carregar_lote(con, mes: str, ids_cadastro: dict[str, set]) -> bool:
    pasta = PASTA_ENTRADA / mes
    manifesto = json.loads((pasta / ARQUIVO_MANIFESTO).read_text(encoding="utf-8"))

    # 1. Ler e converter
    tabelas, falhas = {}, {}
    for nome, spec in TABELAS_LOTE.items():
        bruto = pd.read_csv(pasta / f"{nome}.csv", dtype=str, encoding="utf-8")
        tabelas[nome], falhas_tabela = converter(bruto, nome, **spec)
        falhas.update(falhas_tabela)

    # 2. Validar
    problemas = validar_lote(mes, tabelas, manifesto["linhas"], falhas, ids_cadastro)
    if tem_erro(problemas):
        salvar_relatorio(mes, "rejeitado", problemas)
        log.error(f"  {mes}: REJEITADO")
        imprimir_problemas([p for p in problemas if p.nivel == ERRO])
        return False

    # 3. Gravar numa transação: apaga o que houver desse lote e insere de novo
    con.begin()
    try:
        for nome, spec in TABELAS_LOTE.items():
            con.execute(f"DELETE FROM {spec['destino']} WHERE lote = ?", [mes])
            inserir(con, spec["destino"], tabelas[nome].assign(lote=mes))
        avisos = sum(1 for p in problemas if p.nivel == AVISO)
        con.execute("DELETE FROM controle_cargas WHERE lote = ?", [mes])
        con.execute(
            "INSERT INTO controle_cargas VALUES (?, ?, ?, ?)",
            [mes, datetime.now(), json.dumps(manifesto["linhas"]), avisos],
        )
        con.commit()
    except Exception:
        con.rollback()
        raise

    salvar_relatorio(mes, "carregado", problemas)
    linhas = ", ".join(f"{n}={len(t)}" for n, t in tabelas.items())
    log.info(f"  {mes}: carregado ({linhas}) | {avisos} aviso(s)")
    imprimir_problemas(problemas)
    return True


def lotes_pendentes(con) -> list[str]:
    carregados = {linha[0] for linha in con.execute("SELECT lote FROM controle_cargas").fetchall()}
    return [mes for mes in meses_liberados() if mes not in carregados]


def mostrar_status(con) -> None:
    print("Lotes no banco:")
    for lote, carregado_em, avisos in con.execute(
        "SELECT lote, carregado_em, avisos FROM controle_cargas ORDER BY lote"
    ).fetchall():
        print(f"  {lote}: carregado em {carregado_em:%d/%m/%Y %H:%M} | {avisos} aviso(s)")
    for tabela in ["fato_pedidos", "fato_itens", "fato_pagamentos", "fato_avaliacoes"]:
        print(f"  {tabela}: {con.execute(f'SELECT count(*) FROM {tabela}').fetchone()[0]} linhas")
    print(f"Lotes liberados e ainda não carregados: {lotes_pendentes(con) or 'nenhum'}")


# ================================== CLI ==================================

def main() -> None:
    parser = argparse.ArgumentParser(description="Carrega cadastros e lotes no DuckDB")
    parser.add_argument("--mes", help="recarrega um lote específico (AAAA-MM)")
    parser.add_argument("--recarregar-cadastros", action="store_true", help="relê os cadastros de dados/bruto")
    parser.add_argument("--status", action="store_true", help="mostra o que está no banco")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")  # rodando sozinho: só a mensagem

    con = conectar()
    try:
        if args.status:
            mostrar_status(con)
            return

        if not carregar_cadastros(con, forcar=args.recarregar_cadastros):
            sys.exit(1)

        if args.mes:
            if args.mes not in meses_liberados():
                sys.exit(f"Lote {args.mes} não existe em {PASTA_ENTRADA}")
            lotes = [args.mes]
        else:
            lotes = lotes_pendentes(con)

        if not lotes:
            log.info("Nenhum lote novo para carregar.")
            return

        log.info(f"Lotes a carregar: {len(lotes)}")
        ids_cadastro = ids_dos_cadastros(con)
        for mes in lotes:
            if not carregar_lote(con, mes, ids_cadastro):
                # Para no primeiro lote ruim: carregar os meses seguintes deixaria um "buraco" no histórico
                sys.exit(f"Carga interrompida em {mes}. Relatório: {PASTA_RELATORIOS / (mes + '.json')}")
    finally:
        con.close()


if __name__ == "__main__":
    main()
