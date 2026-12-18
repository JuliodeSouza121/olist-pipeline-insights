-- Pergunta 2: cidades que mais compram no mês (por faturamento)
-- Sempre cidade + UF: há nomes de cidade repetidos em estados diferentes.
SELECT
    customer_city                AS cidade,
    customer_state               AS uf,
    round(sum(price), 2)::DOUBLE AS faturamento,
    count(DISTINCT order_id)     AS pedidos
FROM vw_itens_validos
WHERE mes = $mes
GROUP BY customer_city, customer_state
ORDER BY faturamento DESC, cidade
LIMIT 10
