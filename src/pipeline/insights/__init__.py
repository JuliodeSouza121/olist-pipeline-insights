"""Insights: transformam as métricas (números) em frases.

Camada INTERCAMBIÁVEL: o modo vem do MODO_INSIGHTS do .env. Todos os modos recebem
as mesmas métricas e devolvem a mesma estrutura (Insight), então o resto do
pipeline não muda quando o modo muda.

    regras  -> condições escritas em código (implementado)
    ollama  -> IA local, gratuita (futuro)
    claude  -> API da Anthropic (futuro, opcional)

Esta camada só LÊ os JSONs de dados/metricas/: nunca consulta o banco nem recalcula números.
"""
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from ..config import MODO_INSIGHTS, PASTA_INSIGHTS, PASTA_METRICAS
from ..formatos import nome_mes
from .modelo import ALTA, BAIXA, MEDIA, NEGATIVO, POSITIVO, Insight

MODOS_DISPONIVEIS = ["regras"]


def gerar_insights(atual: dict, anterior: dict | None = None, modo: str = MODO_INSIGHTS) -> list[Insight]:
    if modo == "regras":
        from .regras import gerar
        return gerar(atual, anterior)
    raise ValueError(f"Modo de insights '{modo}' ainda não implementado. Disponíveis: {MODOS_DISPONIVEIS}")


def mes_anterior(mes: str) -> str:
    """'2017-01' -> '2016-12'"""
    ano, numero_mes = map(int, mes.split("-"))
    return f"{ano - 1}-12" if numero_mes == 1 else f"{ano}-{numero_mes - 1:02d}"


def carregar_metricas(mes: str) -> dict | None:
    arquivo = PASTA_METRICAS / f"{mes}.json"
    return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else None


def salvar(mes: str, modo: str, insights: list[Insight]) -> Path:
    PASTA_INSIGHTS.mkdir(parents=True, exist_ok=True)
    arquivo = PASTA_INSIGHTS / f"{mes}.json"
    conteudo = {
        "mes": mes,
        "modo": modo,
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
        "insights": [asdict(i) for i in insights],
    }
    arquivo.write_text(json.dumps(conteudo, indent=2, ensure_ascii=False), encoding="utf-8")
    return arquivo


def formatar(mes: str, modo: str, insights: list[Insight]) -> str:
    rotulo = {ALTA: "ALTA ", MEDIA: "MÉDIA", BAIXA: "BAIXA"}
    simbolo = {POSITIVO: "(+)", NEGATIVO: "(-)"}
    linhas = [f"===== Insights de {nome_mes(mes)} (modo: {modo}) ====="]
    for insight in insights:
        linhas.append(f"[{rotulo[insight.prioridade]}] {simbolo.get(insight.sinal, '( )')} {insight.titulo}")
        linhas.append(f"                {insight.texto}")
    return "\n".join(linhas)
