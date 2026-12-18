"""Testes das regras de validação: cada regra deve reagir ao problema que ela vigia.

Rodar: python -m pytest
"""
import pandas as pd

from src.pipeline.validacao import AVISO, ERRO, validar_lote

CADASTRO = {"clientes": {"c1", "c2"}, "produtos": {"x", "y"}, "vendedores": {"s1"}}


def lote_valido() -> dict[str, pd.DataFrame]:
    """Um lote pequeno e correto, que cada teste estraga de um jeito diferente."""
    return {
        "orders": pd.DataFrame({
            "order_id": ["p1", "p2"],
            "customer_id": ["c1", "c2"],
            "order_status": ["delivered", "shipped"],
            "order_purchase_timestamp": pd.to_datetime(["2017-01-05", "2017-01-20"]),
            "order_delivered_customer_date": pd.to_datetime(["2017-01-10", None]),
        }),
        "order_items": pd.DataFrame({
            "order_id": ["p1", "p2"], "product_id": ["x", "y"], "seller_id": ["s1", "s1"],
            "price": [10.0, 20.0], "freight_value": [5.0, 0.0],
        }),
        "order_payments": pd.DataFrame({"order_id": ["p1", "p2"], "payment_value": [15.0, 20.0]}),
        "order_reviews": pd.DataFrame({"review_id": ["r1"], "order_id": ["p1"], "review_score": [5]}),
    }


def validar(tabelas, manifesto=None, falhas=None):
    manifesto = manifesto or {nome: len(df) for nome, df in tabelas.items()}
    return validar_lote("2017-01", tabelas, manifesto, falhas or {}, CADASTRO)


def regras(problemas, nivel):
    return {p.regra for p in problemas if p.nivel == nivel}


# ---------------- lote bom ----------------

def test_lote_valido_nao_tem_problemas():
    assert validar(lote_valido()) == []


# ---------------- ERROS ----------------

def test_contagem_diferente_do_manifesto_e_erro():
    tabelas = lote_valido()
    manifesto = {nome: len(df) for nome, df in tabelas.items()} | {"orders": 3}
    assert "contagem_manifesto" in regras(validar(tabelas, manifesto=manifesto), ERRO)


def test_falha_de_conversao_e_erro():
    assert "conversao" in regras(validar(lote_valido(), falhas={"order_items.price": 2}), ERRO)


def test_pedido_duplicado_e_erro():
    tabelas = lote_valido()
    tabelas["orders"] = pd.concat([tabelas["orders"], tabelas["orders"].iloc[[0]]])
    assert "pedido_duplicado" in regras(validar(tabelas), ERRO)


def test_pedido_de_outro_mes_e_erro():
    tabelas = lote_valido()
    tabelas["orders"].loc[1, "order_purchase_timestamp"] = pd.Timestamp("2017-02-01")
    assert "mes_errado" in regras(validar(tabelas), ERRO)


def test_item_sem_pedido_e_erro():
    tabelas = lote_valido()
    tabelas["order_items"].loc[0, "order_id"] = "p9"
    assert "registro_orfao" in regras(validar(tabelas), ERRO)


def test_preco_negativo_e_erro():
    tabelas = lote_valido()
    tabelas["order_items"].loc[0, "price"] = -10.0
    assert "preco_invalido" in regras(validar(tabelas), ERRO)


def test_nota_fora_da_escala_e_erro():
    tabelas = lote_valido()
    tabelas["order_reviews"].loc[0, "review_score"] = 7
    assert "nota_invalida" in regras(validar(tabelas), ERRO)


# ---------------- AVISOS (não bloqueiam) ----------------

def test_entregue_sem_data_e_so_aviso():
    tabelas = lote_valido()
    tabelas["orders"].loc[1, "order_status"] = "delivered"  # p2 não tem data de entrega
    problemas = validar(tabelas)
    assert "entregue_sem_data" in regras(problemas, AVISO)
    assert regras(problemas, ERRO) == set()


def test_produto_sem_cadastro_e_so_aviso():
    tabelas = lote_valido()
    tabelas["order_items"].loc[0, "product_id"] = "produto_desconhecido"
    problemas = validar(tabelas)
    assert "produto_sem_cadastro" in regras(problemas, AVISO)
    assert regras(problemas, ERRO) == set()
