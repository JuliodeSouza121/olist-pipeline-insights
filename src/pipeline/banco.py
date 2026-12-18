"""Banco DuckDB: conexão e criação das tabelas.

DuckDB é um banco analítico que roda dentro do Python, gravado num único arquivo
(dados/banco/olist.duckdb). Não precisa de servidor, e aceita SQL completo.
"""
import duckdb

from .config import PASTA_BANCO

ARQUIVO_BANCO = PASTA_BANCO / "olist.duckdb"

SCHEMA = """
-- ============ Cadastros (dimensões): carregados de dados/bruto ============
CREATE TABLE IF NOT EXISTS dim_clientes (
    customer_id              VARCHAR,
    customer_unique_id       VARCHAR,     -- a PESSOA (customer_id é um por pedido)
    customer_zip_code_prefix VARCHAR(5),  -- texto, para não perder o zero à esquerda
    customer_city            VARCHAR,
    customer_state           VARCHAR(2)
);

CREATE TABLE IF NOT EXISTS dim_produtos (
    product_id                 VARCHAR,
    product_category_name      VARCHAR,
    product_name_lenght        INTEGER,  -- "lenght" com erro de digitação, como na origem
    product_description_lenght INTEGER,
    product_photos_qty         INTEGER,
    product_weight_g           INTEGER,
    product_length_cm          INTEGER,
    product_height_cm          INTEGER,
    product_width_cm           INTEGER
);

CREATE TABLE IF NOT EXISTS dim_vendedores (
    seller_id              VARCHAR,
    seller_zip_code_prefix VARCHAR(5),
    seller_city            VARCHAR,
    seller_state           VARCHAR(2)
);

CREATE TABLE IF NOT EXISTS dim_categorias (
    product_category_name         VARCHAR,
    product_category_name_english VARCHAR
);

-- ============ Fatos: carregados lote a lote (coluna "lote" = AAAA-MM) ============
CREATE TABLE IF NOT EXISTS fato_pedidos (
    lote                          VARCHAR(7),
    order_id                      VARCHAR,
    customer_id                   VARCHAR,
    order_status                  VARCHAR,
    order_purchase_timestamp      TIMESTAMP,
    order_approved_at             TIMESTAMP,
    order_delivered_carrier_date  TIMESTAMP,
    order_delivered_customer_date TIMESTAMP,
    order_estimated_delivery_date TIMESTAMP
);

CREATE TABLE IF NOT EXISTS fato_itens (
    lote                VARCHAR(7),
    order_id            VARCHAR,
    order_item_id       INTEGER,
    product_id          VARCHAR,
    seller_id           VARCHAR,
    shipping_limit_date TIMESTAMP,
    price               DECIMAL(10, 2),
    freight_value       DECIMAL(10, 2)
);

CREATE TABLE IF NOT EXISTS fato_pagamentos (
    lote                 VARCHAR(7),
    order_id             VARCHAR,
    payment_sequential   INTEGER,
    payment_type         VARCHAR,
    payment_installments INTEGER,
    payment_value        DECIMAL(10, 2)
);

CREATE TABLE IF NOT EXISTS fato_avaliacoes (
    lote                    VARCHAR(7),
    review_id               VARCHAR,
    order_id                VARCHAR,
    review_score            INTEGER,
    review_comment_title    VARCHAR,
    review_comment_message  VARCHAR,
    review_creation_date    TIMESTAMP,
    review_answer_timestamp TIMESTAMP
);

-- ============ Controle: quais lotes já foram carregados ============
CREATE TABLE IF NOT EXISTS controle_cargas (
    lote         VARCHAR(7),
    carregado_em TIMESTAMP,
    linhas       VARCHAR,  -- JSON com a contagem por tabela
    avisos       INTEGER
);

-- ============ Views: as regras gerais de docs/perguntas.md, num lugar só ============

-- Pedido válido = todos os status, exceto cancelado e indisponível.
-- Mês de referência = mês da data da compra. Já traz a PESSOA e a cidade/UF do cliente.
CREATE OR REPLACE VIEW vw_pedidos_validos AS
SELECT
    p.*,
    strftime(p.order_purchase_timestamp, '%Y-%m') AS mes,
    c.customer_unique_id,
    c.customer_city,
    c.customer_state
FROM fato_pedidos p
LEFT JOIN dim_clientes c USING (customer_id)
WHERE p.order_status NOT IN ('canceled', 'unavailable');

-- Itens apenas de pedidos válidos, já com mês, cidade/UF do cliente e categoria.
CREATE OR REPLACE VIEW vw_itens_validos AS
SELECT
    i.order_id,
    i.order_item_id,
    i.product_id,
    i.seller_id,
    i.price,
    i.freight_value,
    pv.mes,
    pv.customer_unique_id,
    pv.customer_city,
    pv.customer_state,
    coalesce(pr.product_category_name, 'sem_categoria') AS categoria
FROM fato_itens i
JOIN vw_pedidos_validos pv USING (order_id)
LEFT JOIN dim_produtos pr USING (product_id);
"""


def conectar(caminho: str = str(ARQUIVO_BANCO)) -> duckdb.DuckDBPyConnection:
    """Abre o banco (cria o arquivo se não existir) e garante tabelas e views.

    caminho=":memory:" cria um banco temporário em memória (usado nos testes).
    """
    con = duckdb.connect(caminho)
    con.execute(SCHEMA)
    return con
