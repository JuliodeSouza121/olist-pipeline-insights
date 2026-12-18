-- Pergunta 8: quantidade de itens vendidos por categoria no mês (todas as categorias)
-- Produtos sem categoria aparecem como 'sem_categoria' (definido na vw_itens_validos).
SELECT
    categoria,
    count(*)                                                    AS quantidade,
    round(sum(price), 2)::DOUBLE                                AS faturamento,
    round(100.0 * count(*) / sum(count(*)) OVER (), 1)::DOUBLE  AS pct_itens
FROM vw_itens_validos
WHERE mes = $mes
GROUP BY categoria
ORDER BY quantidade DESC, categoria
