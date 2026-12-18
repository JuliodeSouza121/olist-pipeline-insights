-- Pergunta 3: histórico de faturamento mensal, do início até o mês de referência
-- Faturamento = soma dos preços (sem frete). Variação = % em relação ao mês anterior.
WITH mensal AS (
    SELECT
        mes,
        sum(price)               AS faturamento,
        sum(freight_value)       AS frete,
        count(DISTINCT order_id) AS pedidos
    FROM vw_itens_validos
    WHERE mes <= $mes
    GROUP BY mes
)
SELECT
    mes,
    round(faturamento, 2)::DOUBLE           AS faturamento,
    round(frete, 2)::DOUBLE                 AS frete,
    pedidos,
    round(faturamento / pedidos, 2)::DOUBLE AS ticket_medio,
    round(100.0 * (faturamento / lag(faturamento) OVER (ORDER BY mes) - 1), 1)::DOUBLE AS variacao_pct
FROM mensal
ORDER BY mes
