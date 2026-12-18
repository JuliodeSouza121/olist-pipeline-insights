"""Simulador de chegada de dados: libera um mês de pedidos por vez em dados/entrada/.

Cada execução publica o próximo mês ainda não liberado, como se o sistema da loja
enviasse um lote novo. O simulador NÃO trata os dados: só filtra e copia, como um
sistema de origem faria. Limpeza e validação são da Fase 3.

Uso:
    python -m src.pipeline.simulador              # libera o próximo mês
    python -m src.pipeline.simulador --meses 3    # libera os próximos 3 meses
    python -m src.pipeline.simulador --status     # mostra o que já foi liberado
    python -m src.pipeline.simulador --reiniciar  # apaga os lotes liberados

Cada lote é uma pasta (ex.: dados/entrada/2017-01/) com um CSV por tabela e um
_manifesto.json. O manifesto é gravado por último: pasta com manifesto = lote completo.

Simplificação conhecida: o lote traz o pedido já com datas de entrega e avaliação,
que no mundo real só chegariam semanas depois.
"""
import argparse
import json
import logging
import shutil
import time
from datetime import datetime

import pandas as pd

from .config import PASTA_ENTRADA, PERIODO_FIM, PERIODO_INICIO, ler_tabela_bruta

log = logging.getLogger(__name__)

ARQUIVO_MANIFESTO = "_manifesto.json"

# Tabelas que chegam em cada lote (todas ligadas ao pedido pela coluna order_id).
# Os cadastros (clientes, produtos, vendedores, categorias) não entram no lote:
# são lidos direto de dados/bruto na Fase 3.
TABELAS_DO_LOTE = {
    "orders": "olist_orders_dataset",
    "order_items": "olist_order_items_dataset",
    "order_payments": "olist_order_payments_dataset",
    "order_reviews": "olist_order_reviews_dataset",
}


def meses_do_periodo() -> list[str]:
    """Todos os meses da simulação, no formato 'AAAA-MM'."""
    return [str(p) for p in pd.period_range(PERIODO_INICIO, PERIODO_FIM, freq="M")]


def meses_liberados() -> list[str]:
    """Meses que já têm lote completo (pasta com manifesto)."""
    return sorted(
        pasta.name
        for pasta in PASTA_ENTRADA.iterdir()
        if pasta.is_dir() and (pasta / ARQUIVO_MANIFESTO).exists()
    )


def proximo_mes() -> str | None:
    """Primeiro mês do período que ainda não foi liberado (None se todos já foram)."""
    liberados = set(meses_liberados())
    return next((mes for mes in meses_do_periodo() if mes not in liberados), None)


def carregar_origem() -> dict[str, pd.DataFrame]:
    """Lê as tabelas do lote uma única vez (os .xlsx são lentos)."""
    inicio = time.perf_counter()
    tabelas = {lote: ler_tabela_bruta(arquivo) for lote, arquivo in TABELAS_DO_LOTE.items()}
    log.info(f"Origem carregada em {time.perf_counter() - inicio:.1f}s")
    return tabelas


def liberar_mes(mes: str, origem: dict[str, pd.DataFrame]) -> dict:
    """Grava o lote de um mês e devolve o manifesto."""
    pedidos = origem["orders"]
    # A data vem como texto 'AAAA-MM-DD hh:mm:ss', então o mês são os 7 primeiros caracteres
    pedidos_do_mes = pedidos[pedidos["order_purchase_timestamp"].str[:7] == mes]
    ids_do_mes = set(pedidos_do_mes["order_id"])

    # 1. Grava tudo numa pasta temporária (se uma execução anterior falhou, descarta a sobra)
    pasta_tmp = PASTA_ENTRADA / f".{mes}.tmp"
    if pasta_tmp.exists():
        shutil.rmtree(pasta_tmp)
    pasta_tmp.mkdir()

    contagem = {}
    for nome, tabela in origem.items():
        recorte = tabela[tabela["order_id"].isin(ids_do_mes)]
        recorte.to_csv(pasta_tmp / f"{nome}.csv", index=False, encoding="utf-8")
        contagem[nome] = len(recorte)

    # 2. O manifesto é o ÚLTIMO arquivo: ele marca que o lote está completo
    manifesto = {
        "mes": mes,
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "linhas": contagem,
    }
    (pasta_tmp / ARQUIVO_MANIFESTO).write_text(
        json.dumps(manifesto, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # 3. Renomear é instantâneo: o lote "aparece" de uma vez, nunca pela metade
    pasta_tmp.rename(PASTA_ENTRADA / mes)
    return manifesto


def liberar(quantidade: int) -> None:
    pendentes = [m for m in meses_do_periodo() if m not in set(meses_liberados())]
    if not pendentes:
        log.info(f"Todos os meses de {PERIODO_INICIO} a {PERIODO_FIM} já foram liberados.")
        return

    origem = carregar_origem()
    for mes in pendentes[:quantidade]:
        manifesto = liberar_mes(mes, origem)
        linhas = ", ".join(f"{t}={n}" for t, n in manifesto["linhas"].items())
        log.info(f"  Lote {mes} liberado: {linhas}")


def mostrar_status() -> None:
    liberados = meses_liberados()
    total = len(meses_do_periodo())
    print(f"Lotes liberados: {len(liberados)} de {total}")
    for mes in liberados:
        manifesto = json.loads((PASTA_ENTRADA / mes / ARQUIVO_MANIFESTO).read_text(encoding="utf-8"))
        print(f"  {mes}: {manifesto['linhas']['orders']} pedidos (gerado em {manifesto['gerado_em']})")
    print(f"Próximo mês: {proximo_mes() or 'nenhum, simulação concluída'}")


def reiniciar() -> None:
    """Apaga os lotes (pastas AAAA-MM e temporárias). Não toca no .gitkeep."""
    apagados = 0
    for pasta in PASTA_ENTRADA.iterdir():
        if pasta.is_dir() and (pasta.name in meses_do_periodo() or pasta.name.endswith(".tmp")):
            shutil.rmtree(pasta)
            apagados += 1
    print(f"{apagados} lote(s) apagado(s). A simulação recomeça em {PERIODO_INICIO}.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Libera lotes mensais de pedidos em dados/entrada/")
    grupo = parser.add_mutually_exclusive_group()
    grupo.add_argument("--meses", type=int, default=1, help="quantos meses liberar (padrão: 1)")
    grupo.add_argument("--status", action="store_true", help="mostra os lotes já liberados")
    grupo.add_argument("--reiniciar", action="store_true", help="apaga os lotes liberados")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")  # rodando sozinho: só a mensagem

    if args.status:
        mostrar_status()
    elif args.reiniciar:
        reiniciar()
    else:
        liberar(args.meses)


if __name__ == "__main__":
    main()
