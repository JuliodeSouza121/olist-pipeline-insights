"""Gera os insights de um mês a partir de dados/metricas/.

Uso:
    python -m src.pipeline.insights                # mês mais recente com métricas
    python -m src.pipeline.insights --mes 2017-11
"""
import argparse
import sys

from ..config import MODO_INSIGHTS, PASTA_METRICAS
from . import carregar_metricas, formatar, gerar_insights, mes_anterior, salvar


def main() -> None:
    parser = argparse.ArgumentParser(description="Gera insights a partir das métricas de um mês")
    parser.add_argument("--mes", help="mês (AAAA-MM); padrão: o mais recente com métricas calculadas")
    parser.add_argument("--modo", default=MODO_INSIGHTS, help=f"modo de insights (padrão do .env: {MODO_INSIGHTS})")
    args = parser.parse_args()

    disponiveis = sorted(arquivo.stem for arquivo in PASTA_METRICAS.glob("*.json"))
    mes = args.mes or (disponiveis[-1] if disponiveis else None)
    atual = carregar_metricas(mes) if mes else None
    if atual is None:
        sys.exit(f"Sem métricas para {mes or 'nenhum mês'}. Rode antes: python -m src.pipeline.metricas --mes AAAA-MM")

    anterior = carregar_metricas(mes_anterior(mes))
    if anterior is None:
        print(f"Aviso: sem métricas de {mes_anterior(mes)}; regras que comparam com o mês anterior foram puladas.\n")

    insights = gerar_insights(atual, anterior, args.modo)
    arquivo = salvar(mes, args.modo, insights)
    print(formatar(mes, args.modo, insights))
    print(f"\n{len(insights)} insights salvos em {arquivo}")


if __name__ == "__main__":
    main()
