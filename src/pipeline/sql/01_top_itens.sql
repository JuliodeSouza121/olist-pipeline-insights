-- Pergunta 1: top 10 itens mais vendidos no mês
-- Quantidade = itens vendidos (linhas de fato_itens). O dataset não tem nome de produto.
SELECT
    product_id,
    categoria,
    count(*)                    AS quantidade,
    round(sum(price), 2)::DOUBLE AS faturamento
FROM vw_itens_validos
WHERE mes = $mes
GROUP BY product_id, categoria
ORDER BY quantidade DESC, faturamento DESC, product_id
LIMIT 10
