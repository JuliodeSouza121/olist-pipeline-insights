"""Testes das regras de insights, com métricas montadas sob medida para cada situação."""
from src.pipeline.insights import gerar_insights, mes_anterior
from src.pipeline.insights.modelo import ALTA, BAIXA, NEGATIVO, NEUTRO, POSITIVO


def historico(*faturamentos):
    """Histórico mensal a partir de jan/2017, com 10 pedidos por mês e variação calculada."""
    linhas, anterior = [], None
    for i, fat in enumerate(faturamentos):
        variacao = None if anterior is None else round((fat / anterior - 1) * 100, 1)
        linhas.append({"mes": f"2017-{i + 1:02d}", "faturamento": fat, "frete": 0.0, "pedidos": 10,
                       "ticket_medio": fat / 10, "variacao_pct": variacao})
        anterior = fat
    return linhas


def prazo(pct_no_prazo):
    return {"pedidos_entregues": 100, "media_dias_entrega": 10.0, "no_prazo": int(pct_no_prazo),
            "atrasados": 100 - int(pct_no_prazo), "pct_no_prazo": pct_no_prazo, "media_dias_atraso": 5.0}


def categorias(*pares):
    """categorias(('brinquedos', 60.0), ('telefonia', 40.0)) -> 1000 itens no total."""
    return [{"categoria": c, "quantidade": int(p * 10), "faturamento": 0.0, "pct_itens": p} for c, p in pares]


def metricas(hist, pct_prazo=95.0, cats=None):
    mes = hist[-1]["mes"]
    return {"mes": mes, "perguntas": {
        "historico_faturamento": hist,
        "top_itens": [{"product_id": "abc12345xyz", "categoria": "brinquedos", "quantidade": 5, "faturamento": 100.0}],
        "cidades_faturamento": [{"cidade": "sao paulo", "uf": "SP", "faturamento": hist[-1]["faturamento"] / 2, "pedidos": 5}],
        "top_vendedores": [{"seller_id": "s1", "cidade": "sao paulo", "uf": "SP", "faturamento": 100.0, "pedidos": 2, "itens": 2}],
        "clientes_por_cidade": [], "pedidos_por_cidade": [],
        "prazo_entrega": prazo(pct_prazo),
        "categorias": cats or categorias(("brinquedos", 60.0), ("telefonia", 40.0)),
    }}


def do_tipo(insights, pergunta):
    return [i for i in insights if i.pergunta == pergunta]


# ---------------- faturamento ----------------

def test_crescimento_relevante_e_positivo_e_alta_prioridade():
    [fat] = do_tipo(gerar_insights(metricas(historico(1000, 1500)), modo="regras"), "historico_faturamento")[:1]
    assert "cresceu 50,0%" in fat.titulo and fat.sinal == POSITIVO and fat.prioridade == ALTA


def test_queda_relevante_e_negativa():
    [fat] = do_tipo(gerar_insights(metricas(historico(1000, 800)), modo="regras"), "historico_faturamento")[:1]
    assert "caiu 20,0%" in fat.titulo and fat.sinal == NEGATIVO


def test_variacao_pequena_e_estavel_e_baixa_prioridade():
    [fat] = do_tipo(gerar_insights(metricas(historico(1000, 1200, 1150)), modo="regras"), "historico_faturamento")[:1]
    assert "estável" in fat.titulo and fat.sinal == NEUTRO and fat.prioridade == BAIXA


def test_recorde_e_mencionado_e_sobe_a_prioridade():
    # +7,4% sozinho seria "estável" (BAIXA); como é o maior valor da série, a notícia é o recorde
    [fat] = do_tipo(gerar_insights(metricas(historico(1000, 950, 1020)), modo="regras"), "historico_faturamento")[:1]
    assert fat.titulo.startswith("Recorde de faturamento") and fat.sinal == POSITIVO
    assert "maior faturamento" in fat.texto and fat.prioridade == ALTA


# ---------------- entregas ----------------

def test_entregas_abaixo_da_meta_viram_alerta():
    [entrega] = do_tipo(gerar_insights(metricas(historico(1000), pct_prazo=85.0), modo="regras"), "prazo_entrega")
    assert entrega.titulo.startswith("Só 85,0%") and entrega.sinal == NEGATIVO and entrega.prioridade == ALTA


def test_queda_nas_entregas_vs_mes_anterior_vira_alerta_mesmo_acima_da_meta():
    anterior = metricas(historico(1000), pct_prazo=98.0)
    atual = metricas(historico(1000, 1000), pct_prazo=93.0)
    [entrega] = do_tipo(gerar_insights(atual, anterior, modo="regras"), "prazo_entrega")
    assert "caíram de 98,0% para 93,0%" in entrega.titulo and entrega.prioridade == ALTA


# ---------------- categorias ----------------

def test_troca_de_categoria_lider_e_detectada():
    anterior = metricas(historico(1000), cats=categorias(("brinquedos", 60.0), ("telefonia", 40.0)))
    atual = metricas(historico(1000, 1000), cats=categorias(("telefonia", 55.0), ("brinquedos", 45.0)))
    titulos = [i.titulo for i in gerar_insights(atual, anterior, modo="regras")]
    assert "Telefonia passou brinquedos e virou a categoria nº 1" in titulos


def test_participacao_ignora_sazonalidade():
    # Todas as categorias dobram de volume (como numa Black Friday), mas a participação não muda:
    # não deve haver insight de "ganhou/perdeu espaço".
    anterior = metricas(historico(1000), cats=categorias(("brinquedos", 60.0), ("telefonia", 40.0)))
    atual = metricas(historico(1000, 2000), cats=[{**c, "quantidade": c["quantidade"] * 2} for c in anterior["perguntas"]["categorias"]])
    assert not any("espaço" in i.titulo for i in gerar_insights(atual, anterior, modo="regras"))


# ---------------- vendedores ----------------

def vendedor(seller_id, faturamento, pedidos):
    return {"seller_id": seller_id, "cidade": "goiania", "uf": "GO", "faturamento": faturamento, "pedidos": pedidos, "itens": pedidos}


def test_ticket_alto_com_um_pedido_so_nao_vira_insight():
    # Caso real de mai/2017: 1 pedido de R$ 6.499 dava "ticket 47x maior que a média"
    atual = metricas(historico(1000))  # ticket médio da loja: R$ 100
    atual["perguntas"]["top_vendedores"] = [vendedor("caro1", 6499.0, 1), vendedor("normal", 1000.0, 10)]
    assert not any("ticket" in i.titulo and "maior que a média" in i.titulo for i in gerar_insights(atual, modo="regras"))


def test_ticket_alto_com_pedidos_suficientes_vira_insight():
    atual = metricas(historico(1000))
    atual["perguntas"]["top_vendedores"] = [vendedor("caro5", 5000.0, 10)]  # ticket R$ 500 = 5x a média
    titulos = [i.titulo for i in gerar_insights(atual, modo="regras")]
    assert "Vendedor caro5 vende com ticket 5,0x maior que a média" in titulos


# ---------------- robustez ----------------

def test_sem_mes_anterior_nao_quebra_e_pula_comparacoes():
    insights = gerar_insights(metricas(historico(1000)), None, modo="regras")
    assert insights  # gerou alguma coisa
    assert not any("espaço" in i.titulo or "Novidade" in i.titulo for i in insights)


def test_insights_saem_ordenados_por_prioridade_e_com_evidencias():
    insights = gerar_insights(metricas(historico(1000, 1500), pct_prazo=80.0), modo="regras")
    assert [i.prioridade for i in insights] == sorted(i.prioridade for i in insights)
    assert all(i.evidencias for i in insights)


def test_mes_anterior_vira_o_ano():
    assert mes_anterior("2018-01") == "2017-12" and mes_anterior("2017-11") == "2017-10"
