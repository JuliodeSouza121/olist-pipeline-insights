"""Insights por regras: condições escritas em código transformam números em frases (sem IA).

Cada regra é uma função que recebe as métricas do mês (e do mês anterior, se houver)
e devolve zero ou mais insights. Regras que comparam meses são puladas quando não
existe o mês anterior.

Os limites abaixo são DECISÕES DE NEGÓCIO: ajuste aqui, e não dentro das regras.
"""
from collections import Counter

from ..formatos import codigo_curto, decimal, local, moeda, moeda_curta, nome_mes, numero, pct, pct_simples, texto
from .modelo import ALTA, BAIXA, MEDIA, NEGATIVO, NEUTRO, POSITIVO, Insight

# ============================ Limites (ajustáveis) ============================
VARIACAO_FATURAMENTO_PCT = 10.0  # variação de faturamento que merece destaque
VARIACAO_TICKET_PCT = 5.0        # variação de ticket médio que merece destaque
ITENS_PARA_DOMINAR_TOP10 = 4     # itens da mesma categoria no top 10 para "dominar"
META_NO_PRAZO_PCT = 90.0         # abaixo disso, as entregas viram alerta
VARIACAO_NO_PRAZO_PP = 3.0       # mudança em pontos percentuais que merece destaque
VARIACAO_PARTICIPACAO_PP = 1.0   # ganho/perda de participação de categoria (pontos percentuais)
MIN_ITENS_CATEGORIA = 50         # categorias menores que isso oscilam demais para comparar
TICKET_VENDEDOR_MULTIPLO = 3.0   # vendedor com ticket N vezes maior que a média da loja
MIN_PEDIDOS_VENDEDOR = 5         # abaixo disso, ticket alto é caso isolado, não padrão


# ============================== Auxiliares ==============================

def _historico(metricas: dict) -> tuple[dict, dict | None, list[dict]]:
    """Devolve (linha do mês, linha do mês anterior ou None, histórico completo)."""
    historico = metricas["perguntas"]["historico_faturamento"]
    posicao = next(i for i, linha in enumerate(historico) if linha["mes"] == metricas["mes"])
    anterior = historico[posicao - 1] if posicao > 0 else None
    return historico[posicao], anterior, historico[: posicao + 1]


def _capitalizar(valor: str) -> str:
    frase = texto(valor)
    return frase[:1].upper() + frase[1:]


# ================================ Regras ================================

def regra_faturamento(atual: dict, anterior: dict | None) -> list[Insight]:
    """Pergunta 3: variação do faturamento e recorde da série."""
    mes, mes_ant, historico = _historico(atual)
    evidencias = {k: mes[k] for k in ("faturamento", "pedidos", "ticket_medio", "variacao_pct")}
    corpo = (f"{moeda(mes['faturamento'])} em {nome_mes(mes['mes'])}, com {numero(mes['pedidos'])} pedidos "
             f"e ticket médio de {moeda(mes['ticket_medio'])}.")

    if mes_ant is None:
        return [Insight("historico_faturamento", f"Faturamento de {moeda_curta(mes['faturamento'])} no mês",
                        corpo, NEUTRO, BAIXA, evidencias)]

    evidencias["faturamento_anterior"] = mes_ant["faturamento"]
    corpo += f" Em {nome_mes(mes_ant['mes'])} foram {moeda(mes_ant['faturamento'])}."
    recorde = mes["faturamento"] == max(linha["faturamento"] for linha in historico)
    if recorde:
        corpo += f" É o maior faturamento desde o início da série ({nome_mes(historico[0]['mes'])})."
        evidencias["recorde"] = True

    variacao = mes["variacao_pct"]
    if variacao >= VARIACAO_FATURAMENTO_PCT:
        titulo, sinal, prioridade = f"Faturamento cresceu {pct_simples(variacao)} em relação a {nome_mes(mes_ant['mes'])}", POSITIVO, ALTA
    elif variacao <= -VARIACAO_FATURAMENTO_PCT:
        titulo, sinal, prioridade = f"Faturamento caiu {pct_simples(-variacao)} em relação a {nome_mes(mes_ant['mes'])}", NEGATIVO, ALTA
    elif recorde:
        # Variação pequena, mas é o maior valor da série: a notícia é o recorde
        titulo, sinal, prioridade = f"Recorde de faturamento: {moeda_curta(mes['faturamento'])} ({pct(variacao)} vs {nome_mes(mes_ant['mes'])})", POSITIVO, ALTA
    else:
        titulo, sinal, prioridade = f"Faturamento estável ({pct(variacao)} vs {nome_mes(mes_ant['mes'])})", NEUTRO, BAIXA

    if recorde:
        prioridade = ALTA
    return [Insight("historico_faturamento", titulo, corpo, sinal, prioridade, evidencias)]


def regra_ticket_medio(atual: dict, anterior: dict | None) -> list[Insight]:
    """Pergunta 3: o valor médio por pedido mudou?"""
    mes, mes_ant, _ = _historico(atual)
    if mes_ant is None:
        return []
    variacao = (mes["ticket_medio"] / mes_ant["ticket_medio"] - 1) * 100
    if abs(variacao) < VARIACAO_TICKET_PCT:
        return []
    direcao, sinal = ("subiu", POSITIVO) if variacao > 0 else ("caiu", NEGATIVO)
    return [Insight(
        "historico_faturamento",
        f"Ticket médio {direcao} {pct_simples(abs(variacao))}",
        f"Cada pedido rendeu em média {moeda(mes['ticket_medio'])}, contra {moeda(mes_ant['ticket_medio'])} "
        f"em {nome_mes(mes_ant['mes'])}.",
        sinal, MEDIA,
        {"ticket_medio": mes["ticket_medio"], "ticket_anterior": mes_ant["ticket_medio"], "variacao_pct": round(variacao, 1)},
    )]


def regra_top_itens(atual: dict, anterior: dict | None) -> list[Insight]:
    """Pergunta 1: uma categoria domina o ranking de itens?"""
    top = atual["perguntas"]["top_itens"]
    if not top:
        return []
    lider = top[0]
    categoria, quantidade = Counter(item["categoria"] for item in top).most_common(1)[0]
    sobre_lider = (f"O item mais vendido ({codigo_curto(lider['product_id'])}, {texto(lider['categoria'])}) "
                   f"teve {numero(lider['quantidade'])} unidades vendidas.")
    evidencias = {"categoria": categoria, "itens_no_top": quantidade, "lider": lider}

    if quantidade >= ITENS_PARA_DOMINAR_TOP10:
        return [Insight("top_itens", f"{_capitalizar(categoria)} domina o ranking: {quantidade} dos {len(top)} itens mais vendidos",
                        sobre_lider, NEUTRO, MEDIA, evidencias)]
    return [Insight("top_itens", f"Item mais vendido: {numero(lider['quantidade'])} unidades de {texto(lider['categoria'])}",
                    sobre_lider, NEUTRO, BAIXA, evidencias)]


def regra_categoria_lider(atual: dict, anterior: dict | None) -> list[Insight]:
    """Pergunta 8: qual a categoria mais vendida, e ela mudou?"""
    categorias = atual["perguntas"]["categorias"]
    if not categorias:
        return []
    lider = categorias[0]
    corpo = f"{pct_simples(lider['pct_itens'])} dos itens vendidos no mês ({numero(lider['quantidade'])} itens)."
    evidencias = {"lider": lider["categoria"], "pct_itens": lider["pct_itens"]}

    lider_anterior = anterior["perguntas"]["categorias"][0]["categoria"] if anterior and anterior["perguntas"]["categorias"] else None
    if lider_anterior and lider_anterior != lider["categoria"]:
        evidencias["lider_anterior"] = lider_anterior
        return [Insight("categorias", f"{_capitalizar(lider['categoria'])} passou {texto(lider_anterior)} e virou a categoria nº 1",
                        corpo, NEUTRO, MEDIA, evidencias)]
    verbo = "segue como" if lider_anterior else "é"
    return [Insight("categorias", f"{_capitalizar(lider['categoria'])} {verbo} a categoria mais vendida",
                    corpo, NEUTRO, BAIXA, evidencias)]


def regra_participacao_categorias(atual: dict, anterior: dict | None) -> list[Insight]:
    """Pergunta 8: quem ganhou ou perdeu ESPAÇO no total de itens (imune à sazonalidade)."""
    if not anterior:
        return []
    agora = {c["categoria"]: c for c in atual["perguntas"]["categorias"]}
    antes = {c["categoria"]: c for c in anterior["perguntas"]["categorias"]}
    variacoes = []
    for categoria in agora.keys() | antes.keys():
        qtd = max(agora.get(categoria, {}).get("quantidade", 0), antes.get(categoria, {}).get("quantidade", 0))
        if qtd < MIN_ITENS_CATEGORIA:
            continue
        pct_agora = agora.get(categoria, {}).get("pct_itens", 0.0)
        pct_antes = antes.get(categoria, {}).get("pct_itens", 0.0)
        variacoes.append((round(pct_agora - pct_antes, 1), categoria, pct_antes, pct_agora))
    if not variacoes:
        return []

    insights = []
    ganho, perda = max(variacoes), min(variacoes)
    mes_ant = nome_mes(anterior["mes"])
    if ganho[0] >= VARIACAO_PARTICIPACAO_PP:
        delta, categoria, antes_pct, agora_pct = ganho
        insights.append(Insight(
            "categorias", f"{_capitalizar(categoria)} ganhou espaço: de {pct_simples(antes_pct)} para {pct_simples(agora_pct)} dos itens",
            f"Ganho de {decimal(delta)} ponto(s) percentual(is) de participação em relação a {mes_ant}.",
            POSITIVO, MEDIA, {"categoria": categoria, "pct_anterior": antes_pct, "pct_atual": agora_pct},
        ))
    if perda[0] <= -VARIACAO_PARTICIPACAO_PP:
        delta, categoria, antes_pct, agora_pct = perda
        insights.append(Insight(
            "categorias", f"{_capitalizar(categoria)} perdeu espaço: de {pct_simples(antes_pct)} para {pct_simples(agora_pct)} dos itens",
            f"Queda de {decimal(-delta)} ponto(s) percentual(is) de participação em relação a {mes_ant}.",
            NEGATIVO, MEDIA, {"categoria": categoria, "pct_anterior": antes_pct, "pct_atual": agora_pct},
        ))
    return insights


def regra_cidades(atual: dict, anterior: dict | None) -> list[Insight]:
    """Pergunta 2: concentração do faturamento e cidades novas no top 10."""
    cidades = atual["perguntas"]["cidades_faturamento"]
    if not cidades:
        return []
    total = _historico(atual)[0]["faturamento"]
    lider = cidades[0]
    participacao = lider["faturamento"] / total * 100
    corpo = f"{moeda(lider['faturamento'])} em {numero(lider['pedidos'])} pedidos."
    if len(cidades) > 1:
        corpo += f" Em 2º lugar: {local(cidades[1]['cidade'], cidades[1]['uf'])}, com {moeda(cidades[1]['faturamento'])}."
    insights = [Insight("cidades_faturamento",
                        f"{local(lider['cidade'], lider['uf'])} concentra {pct_simples(participacao)} do faturamento",
                        corpo, NEUTRO, BAIXA, {"cidade": lider["cidade"], "uf": lider["uf"], "participacao_pct": round(participacao, 1)})]

    if anterior:
        antes = {(c["cidade"], c["uf"]) for c in anterior["perguntas"]["cidades_faturamento"]}
        novas = [c for c in cidades if (c["cidade"], c["uf"]) not in antes]
        if novas:
            nomes = ", ".join(local(c["cidade"], c["uf"]) for c in novas)
            insights.append(Insight("cidades_faturamento", f"Novidade no top 10 de cidades: {nomes}",
                                    f"Não estavam entre as 10 que mais faturaram em {nome_mes(anterior['mes'])}.",
                                    POSITIVO, BAIXA, {"novas": [local(c["cidade"], c["uf"]) for c in novas]}))
    return insights


def regra_vendedores(atual: dict, anterior: dict | None) -> list[Insight]:
    """Pergunta 4: concentração nos maiores vendedores e vendedor com ticket fora da curva."""
    vendedores = atual["perguntas"]["top_vendedores"]
    if not vendedores:
        return []
    mes = _historico(atual)[0]
    lider = vendedores[0]
    soma = sum(v["faturamento"] for v in vendedores)
    insights = [Insight(
        "top_vendedores",
        f"Os {len(vendedores)} maiores vendedores somam {pct_simples(soma / mes['faturamento'] * 100)} do faturamento",
        f"Líder: vendedor {codigo_curto(lider['seller_id'])} ({local(lider['cidade'], lider['uf'])}), "
        f"com {moeda(lider['faturamento'])} em {numero(lider['pedidos'])} pedidos.",
        NEUTRO, BAIXA, {"participacao_pct": round(soma / mes["faturamento"] * 100, 1), "lider": lider["seller_id"]},
    )]

    # Só vendedores com pedidos suficientes: 1 pedido caro não é padrão, é caso isolado
    candidatos = [v for v in vendedores if v["pedidos"] >= MIN_PEDIDOS_VENDEDOR]
    if not candidatos:
        return insights
    destaque = max(candidatos, key=lambda v: v["faturamento"] / v["pedidos"])
    ticket = destaque["faturamento"] / destaque["pedidos"]
    multiplo = ticket / mes["ticket_medio"]
    if multiplo >= TICKET_VENDEDOR_MULTIPLO:
        insights.append(Insight(
            "top_vendedores",
            f"Vendedor {codigo_curto(destaque['seller_id'])} vende com ticket {decimal(multiplo)}x maior que a média",
            f"Faturou {moeda_curta(destaque['faturamento'])} com apenas {numero(destaque['pedidos'])} pedidos "
            f"({local(destaque['cidade'], destaque['uf'])}): ticket de {moeda(ticket)}, contra {moeda(mes['ticket_medio'])} da loja.",
            NEUTRO, MEDIA, {"seller_id": destaque["seller_id"], "ticket": round(ticket, 2), "multiplo": round(multiplo, 1)},
        ))
    return insights


def regra_prazo_entrega(atual: dict, anterior: dict | None) -> list[Insight]:
    """Pergunta 7: entregas no prazo, contra a meta e contra o mês anterior."""
    prazo = atual["perguntas"]["prazo_entrega"]
    if not prazo or not prazo.get("pedidos_entregues"):
        return []
    no_prazo = prazo["pct_no_prazo"]
    corpo = (f"{numero(prazo['no_prazo'])} de {numero(prazo['pedidos_entregues'])} pedidos chegaram até a data prometida, "
             f"em média {decimal(prazo['media_dias_entrega'])} dias após a compra.")
    if prazo.get("media_dias_atraso") is not None:
        corpo += f" Os {numero(prazo['atrasados'])} atrasados chegaram, em média, {decimal(prazo['media_dias_atraso'])} dias depois do previsto."
    evidencias = {"pct_no_prazo": no_prazo, "meta_pct": META_NO_PRAZO_PCT}

    antes = anterior["perguntas"]["prazo_entrega"].get("pct_no_prazo") if anterior and anterior["perguntas"]["prazo_entrega"] else None
    delta = None if antes is None else no_prazo - antes
    if antes is not None:
        evidencias["pct_no_prazo_anterior"] = antes

    if delta is not None and delta <= -VARIACAO_NO_PRAZO_PP:
        titulo, sinal, prioridade = f"Entregas no prazo caíram de {pct_simples(antes)} para {pct_simples(no_prazo)}", NEGATIVO, ALTA
    elif no_prazo < META_NO_PRAZO_PCT:
        titulo, sinal, prioridade = f"Só {pct_simples(no_prazo)} dos pedidos chegaram no prazo (meta: {pct_simples(META_NO_PRAZO_PCT)})", NEGATIVO, ALTA
    elif delta is not None and delta >= VARIACAO_NO_PRAZO_PP:
        titulo, sinal, prioridade = f"Entregas no prazo melhoraram: de {pct_simples(antes)} para {pct_simples(no_prazo)}", POSITIVO, MEDIA
    else:
        titulo, sinal, prioridade = f"{pct_simples(no_prazo)} dos pedidos chegaram no prazo", POSITIVO, BAIXA
    return [Insight("prazo_entrega", titulo, corpo, sinal, prioridade, evidencias)]


# Ordem em que as regras rodam (e desempate dentro da mesma prioridade)
REGRAS = [
    regra_faturamento,
    regra_prazo_entrega,
    regra_ticket_medio,
    regra_categoria_lider,
    regra_participacao_categorias,
    regra_top_itens,
    regra_vendedores,
    regra_cidades,
]


def gerar(atual: dict, anterior: dict | None) -> list[Insight]:
    insights = [insight for regra in REGRAS for insight in regra(atual, anterior)]
    return sorted(insights, key=lambda i: i.prioridade)  # sorted é estável: mantém a ordem das REGRAS
