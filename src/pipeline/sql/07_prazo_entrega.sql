-- Pergunta 7: tempo médio de entrega, pedidos no prazo e atrasados
-- Base: pedidos do mês com status 'delivered' E data de entrega preenchida.
-- No prazo = entregue até a data estimada (comparando só a data, sem a hora).
-- As datas são por PEDIDO, então a contagem é de pedidos (não de itens).
WITH entregues AS (
    SELECT
        date_diff('second', order_purchase_timestamp, order_delivered_customer_date) / 86400.0 AS dias_entrega,
        date_diff('day', order_estimated_delivery_date::DATE, order_delivered_customer_date::DATE) AS dias_apos_estimativa,
        order_delivered_customer_date::DATE <= order_estimated_delivery_date::DATE AS no_prazo
    FROM vw_pedidos_validos
    WHERE mes = $mes
      AND order_status = 'delivered'
      AND order_delivered_customer_date IS NOT NULL
)
SELECT
    count(*)                                AS pedidos_entregues,
    round(avg(dias_entrega), 1)::DOUBLE     AS media_dias_entrega,
    count(*) FILTER (WHERE no_prazo)        AS no_prazo,
    count(*) FILTER (WHERE NOT no_prazo)    AS atrasados,
    round(100.0 * count(*) FILTER (WHERE no_prazo) / nullif(count(*), 0), 1)::DOUBLE AS pct_no_prazo,
    round(avg(dias_apos_estimativa) FILTER (WHERE NOT no_prazo), 1)::DOUBLE      AS media_dias_atraso
FROM entregues
