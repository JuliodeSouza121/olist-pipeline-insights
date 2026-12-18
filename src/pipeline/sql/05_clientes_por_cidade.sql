-- Pergunta 5: quantidade de clientes por cidade (quem comprou no mês)
-- Cliente = PESSOA (customer_unique_id). O customer_id é um por pedido e inflaria a contagem.
SELECT
    customer_city                      AS cidade,
    customer_state                     AS uf,
    count(DISTINCT customer_unique_id) AS clientes
FROM vw_pedidos_validos
WHERE mes = $mes
GROUP BY customer_city, customer_state
ORDER BY clientes DESC, cidade
LIMIT 10
