"""Testes das definições de docs/perguntas.md, num banco em memória com casos preparados.

Cenário (mês 2017-01, mais um pedido em 2016-12 para o histórico):
- p1 e p2: a MESMA pessoa (u1), com dois customer_id diferentes, em Santa Maria/RS
- p3: outra pessoa em Santa Maria/DF (mesmo nome de cidade, outro estado)
- p4: pedido CANCELADO de R$ 999, que não pode entrar em nenhuma conta
- p1 entregue no prazo em 5 dias; p2 entregue 8 dias após a data estimada, em 14 dias
"""
import pytest

from src.pipeline.banco import conectar
from src.pipeline.metricas import calcular_metricas


@pytest.fixture(scope="module")
def perguntas():
    con = conectar(":memory:")
    con.execute("""
        INSERT INTO dim_clientes VALUES
            ('c1', 'u1', '97000', 'santa maria', 'RS'),
            ('c2', 'u1', '97000', 'santa maria', 'RS'),
            ('c3', 'u3', '72500', 'santa maria', 'DF');
        INSERT INTO dim_produtos (product_id, product_category_name) VALUES ('x', 'cama_mesa_banho'), ('y', NULL);
        INSERT INTO dim_vendedores VALUES ('s1', '01000', 'sao paulo', 'SP');

        INSERT INTO fato_pedidos VALUES
            ('2016-12', 'p0', 'c1', 'delivered', '2016-12-10', NULL, NULL, '2016-12-20', '2016-12-30'),
            ('2017-01', 'p1', 'c1', 'delivered', '2017-01-05', NULL, NULL, '2017-01-10', '2017-01-15'),
            ('2017-01', 'p2', 'c2', 'delivered', '2017-01-06', NULL, NULL, '2017-01-20', '2017-01-12'),
            ('2017-01', 'p3', 'c3', 'shipped',   '2017-01-07', NULL, NULL, NULL,         '2017-01-30'),
            ('2017-01', 'p4', 'c1', 'canceled',  '2017-01-08', NULL, NULL, NULL,         '2017-01-30');

        INSERT INTO fato_itens VALUES
            ('2016-12', 'p0', 1, 'x', 's1', NULL, 10.00, 1.00),
            ('2017-01', 'p1', 1, 'x', 's1', NULL, 100.00, 5.00),
            ('2017-01', 'p1', 2, 'y', 's1', NULL, 50.00, 5.00),
            ('2017-01', 'p2', 1, 'x', 's1', NULL, 30.00, 5.00),
            ('2017-01', 'p3', 1, 'x', 's1', NULL, 20.00, 5.00),
            ('2017-01', 'p4', 1, 'x', 's1', NULL, 999.00, 5.00);
    """)
    resultado = calcular_metricas(con, "2017-01")["perguntas"]
    con.close()
    return resultado


def por_cidade(linhas, uf, campo):
    return next(linha[campo] for linha in linhas if linha["cidade"] == "santa maria" and linha["uf"] == uf)


def test_pedido_cancelado_fica_fora_do_faturamento(perguntas):
    atual = perguntas["historico_faturamento"][-1]
    assert atual["faturamento"] == 200.00  # 100 + 50 + 30 + 20, sem os 999 do cancelado
    assert atual["pedidos"] == 3


def test_historico_calcula_variacao_contra_mes_anterior(perguntas):
    anterior, atual = perguntas["historico_faturamento"]
    assert anterior["mes"] == "2016-12" and anterior["variacao_pct"] is None
    assert atual["variacao_pct"] == 1900.0  # de 10 para 200


def test_cliente_e_contado_como_pessoa(perguntas):
    # c1 e c2 são a mesma pessoa (u1): 1 cliente, mas 2 pedidos
    assert por_cidade(perguntas["clientes_por_cidade"], "RS", "clientes") == 1
    assert por_cidade(perguntas["pedidos_por_cidade"], "RS", "pedidos") == 2


def test_mesma_cidade_em_estados_diferentes_fica_separada(perguntas):
    ufs = {linha["uf"] for linha in perguntas["clientes_por_cidade"] if linha["cidade"] == "santa maria"}
    assert ufs == {"RS", "DF"}


def test_top_itens_conta_itens_e_marca_sem_categoria(perguntas):
    top = {linha["product_id"]: linha for linha in perguntas["top_itens"]}
    assert top["x"]["quantidade"] == 3  # p1, p2, p3 (o do cancelado não conta)
    assert top["y"]["categoria"] == "sem_categoria"


def test_prazo_de_entrega(perguntas):
    prazo = perguntas["prazo_entrega"]
    assert prazo["pedidos_entregues"] == 2  # p3 ainda não foi entregue
    assert prazo["no_prazo"] == 1 and prazo["atrasados"] == 1
    assert prazo["media_dias_entrega"] == 9.5  # (5 + 14) / 2
    assert prazo["media_dias_atraso"] == 8.0  # entregue dia 20, estimado dia 12


def test_categorias_somam_100_por_cento(perguntas):
    assert sum(linha["pct_itens"] for linha in perguntas["categorias"]) == pytest.approx(100, abs=0.2)
