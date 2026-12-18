"""Regras de qualidade de dados.

Dois níveis:
- ERRO:  o dado está quebrado; o lote NÃO é carregado.
- AVISO: o dado é estranho, mas aproveitável; o lote é carregado e o aviso registrado.

As funções aqui não leem arquivos nem tocam no banco: recebem tabelas e devolvem
problemas. Por isso dá para testá-las isoladamente (ver tests/test_validacao.py).
"""
from dataclasses import dataclass, field

import pandas as pd

ERRO = "ERRO"
AVISO = "AVISO"


@dataclass
class Problema:
    nivel: str        # ERRO ou AVISO
    regra: str        # identificador curto da regra
    descricao: str    # explicação para humanos
    quantidade: int   # quantas linhas violam a regra
    exemplos: list[str] = field(default_factory=list)  # até 3 exemplos, para investigar


def _checar(problemas, nivel, regra, descricao, violacoes: pd.Series, ids: pd.Series) -> None:
    """Registra um problema se alguma linha violar a regra (violacoes = máscara True/False)."""
    quantidade = int(violacoes.sum())
    if quantidade:
        exemplos = ids[violacoes].astype(str).head(3).tolist()
        problemas.append(Problema(nivel, regra, descricao, quantidade, exemplos))


def validar_lote(
    mes: str,
    tabelas: dict[str, pd.DataFrame],
    linhas_manifesto: dict[str, int],
    falhas_conversao: dict[str, int],
    ids_cadastro: dict[str, set],
) -> list[Problema]:
    """Aplica todas as regras a um lote já convertido para os tipos certos.

    tabelas:          orders, order_items, order_payments, order_reviews
    linhas_manifesto: contagem que o simulador declarou no _manifesto.json
    falhas_conversao: 'tabela.coluna' -> quantos valores não converteram (texto -> número/data)
    ids_cadastro:     'clientes'/'produtos'/'vendedores' -> ids existentes nos cadastros
    """
    problemas: list[Problema] = []
    pedidos = tabelas["orders"]
    itens = tabelas["order_items"]
    pagamentos = tabelas["order_payments"]
    avaliacoes = tabelas["order_reviews"]

    # ---------------- ERROS: bloqueiam a carga ----------------

    # 1. O lote chegou inteiro? (compara com o que o simulador declarou)
    for nome, esperado in linhas_manifesto.items():
        lido = len(tabelas[nome])
        if lido != esperado:
            problemas.append(Problema(
                ERRO, "contagem_manifesto",
                f"{nome}: manifesto declara {esperado} linhas, arquivo tem {lido}", abs(lido - esperado),
            ))

    # 2. Algum texto não virou número/data?
    for coluna, quantidade in falhas_conversao.items():
        if quantidade:
            problemas.append(Problema(
                ERRO, "conversao", f"{coluna}: valores que não puderam ser convertidos", quantidade,
            ))

    # 3. Pedido repetido
    _checar(problemas, ERRO, "pedido_duplicado", "order_id aparece mais de uma vez",
            pedidos["order_id"].duplicated(keep=False), pedidos["order_id"])

    # 4. Pedido de outro mês dentro do lote
    _checar(problemas, ERRO, "mes_errado", f"data da compra fora de {mes}",
            pedidos["order_purchase_timestamp"].dt.strftime("%Y-%m") != mes, pedidos["order_id"])

    # 5. Itens/pagamentos/avaliações apontando para pedido que não está no lote ("órfãos")
    ids_pedidos = set(pedidos["order_id"])
    for nome, tabela in [("order_items", itens), ("order_payments", pagamentos), ("order_reviews", avaliacoes)]:
        _checar(problemas, ERRO, "registro_orfao", f"{nome}: order_id sem pedido no lote",
                ~tabela["order_id"].isin(ids_pedidos), tabela["order_id"])

    # 6. Valores impossíveis
    _checar(problemas, ERRO, "preco_invalido", "preço zero ou negativo",
            itens["price"] <= 0, itens["order_id"])
    _checar(problemas, ERRO, "frete_negativo", "frete negativo",
            itens["freight_value"] < 0, itens["order_id"])
    _checar(problemas, ERRO, "pagamento_negativo", "valor de pagamento negativo",
            pagamentos["payment_value"] < 0, pagamentos["order_id"])
    _checar(problemas, ERRO, "nota_invalida", "nota de avaliação fora de 1 a 5",
            ~avaliacoes["review_score"].between(1, 5), avaliacoes["review_id"])

    # ---------------- AVISOS: carregam, mas ficam registrados ----------------

    # 7. Referências a cadastros que não existem
    _checar(problemas, AVISO, "cliente_sem_cadastro", "customer_id não está em dim_clientes",
            ~pedidos["customer_id"].isin(ids_cadastro["clientes"]), pedidos["order_id"])
    _checar(problemas, AVISO, "produto_sem_cadastro", "product_id não está em dim_produtos",
            ~itens["product_id"].isin(ids_cadastro["produtos"]), itens["order_id"])
    _checar(problemas, AVISO, "vendedor_sem_cadastro", "seller_id não está em dim_vendedores",
            ~itens["seller_id"].isin(ids_cadastro["vendedores"]), itens["order_id"])

    # 8. Inconsistências de entrega
    entregue = pedidos["order_status"] == "delivered"
    data_entrega = pedidos["order_delivered_customer_date"]
    _checar(problemas, AVISO, "entregue_sem_data", "status 'delivered' sem data de entrega",
            entregue & data_entrega.isna(), pedidos["order_id"])
    _checar(problemas, AVISO, "entrega_antes_da_compra", "data de entrega anterior à compra",
            data_entrega < pedidos["order_purchase_timestamp"], pedidos["order_id"])

    return problemas


def validar_cadastro(nome: str, tabela: pd.DataFrame, chave: str, falhas_conversao: dict[str, int]) -> list[Problema]:
    """Regras dos cadastros: chave única, conversões e CEP com 5 dígitos."""
    problemas: list[Problema] = []
    for coluna, quantidade in falhas_conversao.items():
        if quantidade:
            problemas.append(Problema(ERRO, "conversao", f"{coluna}: valores que não puderam ser convertidos", quantidade))

    _checar(problemas, ERRO, "chave_duplicada", f"{nome}: {chave} aparece mais de uma vez",
            tabela[chave].duplicated(keep=False), tabela[chave])

    for coluna in [c for c in tabela.columns if c.endswith("zip_code_prefix")]:
        _checar(problemas, AVISO, "cep_invalido", f"{nome}: {coluna} não tem 5 dígitos",
                ~tabela[coluna].str.fullmatch(r"\d{5}", na=False), tabela[chave])
    return problemas


def tem_erro(problemas: list[Problema]) -> bool:
    return any(p.nivel == ERRO for p in problemas)
