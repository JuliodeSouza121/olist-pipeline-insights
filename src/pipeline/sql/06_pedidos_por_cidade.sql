-- Pergunta 6: quantidade de pedidos por cidade no mês
SELECT
    customer_city            AS cidade,
    customer_state           AS uf,
    count(DISTINCT order_id) AS pedidos
FROM vw_pedidos_validos
WHERE mes = $mes
GROUP BY customer_city, customer_state
ORDER BY pedidos DESC, cidade
LIMIT 10
