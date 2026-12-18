-- Pergunta 4: top 10 vendedores do mês (por faturamento)
-- O dataset não tem nome de vendedor: identificamos pelo código + cidade/UF.
SELECT
    i.seller_id,
    v.seller_city                  AS cidade,
    v.seller_state                 AS uf,
    round(sum(i.price), 2)::DOUBLE AS faturamento,
    count(DISTINCT i.order_id)     AS pedidos,
    count(*)                       AS itens
FROM vw_itens_validos i
LEFT JOIN dim_vendedores v USING (seller_id)
WHERE i.mes = $mes
GROUP BY i.seller_id, v.seller_city, v.seller_state
ORDER BY faturamento DESC, i.seller_id
LIMIT 10
