# Fase 0 — Perguntas que o e-mail deve responder

Cada pergunta vira uma **definição precisa**: de onde vem o dado, como é calculado e o que é
excluído. Sem isso, duas pessoas calculam "a mesma" métrica e chegam a números diferentes.

## Regras gerais (valem para todas as perguntas)

| Regra | Definição |
|---|---|
| **Mês de referência** | Data da compra (`order_purchase_timestamp`) |
| **Pedido válido** | Todos os status, **exceto** `canceled` e `unavailable` |
| **Faturamento** | Soma do preço dos itens (`order_items.price`). O frete (`freight_value`) é mostrado separado |
| **Cliente** | Pessoa = `customer_unique_id`. O `customer_id` é um por pedido e **não** representa a pessoa |
| **Cidade** | Sempre **cidade + UF** (163 nomes de cidade se repetem em estados diferentes) |
| **Período** | jan/2017 a ago/2018 (antes e depois disso os meses são incompletos ou faltam) |

## As perguntas

### 1. Top 10 itens mais vendidos no mês
- **Cálculo:** quantidade de itens vendidos (linhas de `order_items`) por `product_id`.
- **Exibição:** categoria + código curto do produto (o dataset não tem nome de produto), quantidade e faturamento.
- **Tabelas:** `order_items` + `orders` (mês e status) + `products` (categoria).

### 2. Cidades que mais compram no mês
- **Cálculo:** faturamento por cidade + UF do cliente, top 10.
- **Tabelas:** `order_items` + `orders` + `customers`.

### 3. Histórico de faturamento entre os meses
- **Cálculo:** faturamento mensal, de jan/2017 até o mês atual, com variação % em relação ao mês anterior.
- **Tabelas:** `order_items` + `orders`.

### 4. Top 10 vendedores do mês
- **Cálculo:** faturamento por `seller_id`.
- **Exibição:** código curto do vendedor + cidade/UF (o dataset não tem nome de vendedor), faturamento e nº de pedidos.
- **Tabelas:** `order_items` + `orders` + `sellers`.

### 5. Quantidade de clientes por cidade
- **Cálculo:** pessoas distintas (`customer_unique_id`) que compraram **no mês**, por cidade + UF, top 10.
- **Tabelas:** `orders` + `customers`.

### 6. Quantidade de pedidos por cidade
- **Cálculo:** pedidos distintos (`order_id`) no mês, por cidade + UF, top 10.
- **Tabelas:** `orders` + `customers`.

### 7. Prazo de entrega
- **Base:** pedidos do mês com status `delivered` e data de entrega preenchida.
- **Tempo médio de entrega:** dias entre a compra e a entrega ao cliente.
- **No prazo:** entregue até a data estimada (`order_estimated_delivery_date`). **Atrasado:** depois dela.
- **Observação:** as datas de entrega são **por pedido**, não por item — a contagem é de pedidos.
- **Tabelas:** `orders`.

### 8. Quantidade por categoria
- **Cálculo:** itens vendidos no mês por categoria (produtos sem categoria entram como "sem categoria").
- **Tabelas:** `order_items` + `orders` + `products`.

## Decisões que podem mudar

- **Pergunta 5** conta quem comprou **no mês**. Alternativa: a base acumulada de clientes até o mês.
- **Faturamento** sem frete. Alternativa: preço + frete, ou o valor pago (`order_payments`, que inclui juros de parcelamento).

## Tratamentos de dados (implementados na Fase 3, em `src/pipeline/ingestao.py`)

Os arquivos de clientes, itens, pagamentos e vendedores foram convertidos para `.xlsx`.
O conteúdo está completo, mas duas colunas mudaram de formato:

- **CEP** (`*_zip_code_prefix`): virou número e perdeu o zero à esquerda (`09790` → `9790`). Corrigir completando com zeros até 5 dígitos.
- **Valores** (`price`, `freight_value`, `payment_value`): ficaram como texto (`'58.90'`). Converter para número.
