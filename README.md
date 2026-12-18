# Pipeline de Insights — E-commerce Brasileiro (Olist)

**Um pipeline de dados orquestrado que, a cada mês de vendas que chega, valida os dados, calcula
indicadores, transforma os números em conclusões e envia um resumo por e-mail — sozinho.**

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/DuckDB-SQL-FFF000?logo=duckdb&logoColor=black)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![pytest](https://img.shields.io/badge/testes-56%20passando-2E7D32?logo=pytest&logoColor=white)

Feito com o [dataset público da Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
(~100 mil pedidos reais de 2016 a 2018). Como os dados são históricos, um simulador "entrega" um
mês por vez, imitando um sistema que recebe dados novos periodicamente.

## O resultado: o e-mail que chega todo mês

<img src="docs/img/email-exemplo.png" alt="E-mail com o resumo de maio de 2017: cartões de faturamento, pedidos, ticket médio e entregas no prazo, seguidos dos destaques e outros pontos do mês" width="560">

Os números vêm de SQL; as frases ("Faturamento cresceu 42,2%", "Entregas no prazo melhoraram")
vêm de regras de negócio que comparam o mês com o anterior e decidem o que merece destaque.

## Como funciona

```mermaid
flowchart LR
    A[Agendador do Windows<br/>todo dia, 08:00] --> B[Simulador<br/>libera o próximo mês]
    B --> C{Orquestrador}
    C --> D[Ingestão<br/>valida e carrega<br/>no DuckDB]
    D --> E[Métricas<br/>8 perguntas<br/>em SQL]
    E --> F[Insights<br/>regras de<br/>negócio]
    F --> G[Envio<br/>e-mail HTML<br/>via Gmail]
    C -. falhou .-> H[E-mail de alerta]
```

Cada etapa só conversa com a seguinte por arquivos (lote → banco → JSON de métricas → JSON de
insights → e-mail). Isso permite rodar, testar e inspecionar cada uma separadamente.

## Decisões de projeto

| Decisão | Por quê |
|---|---|
| **Insights por regras, não por IA** | Os números precisam estar certos sempre. Regras são explicáveis, testáveis e gratuitas. A camada é intercambiável (`MODO_INSIGHTS`), pronta para um modo com IA no futuro — que só interpretaria números já calculados, nunca os calcularia. |
| **Validação em dois níveis** | **ERRO** (preço negativo, pedido duplicado) bloqueia o lote inteiro; **AVISO** (pedido entregue sem data) carrega e registra. Dado ruim não contamina o banco, e problema pequeno não para o pipeline. |
| **Tudo idempotente** | Reprocessar um mês substitui, nunca duplica. É o que torna seguro repetir uma etapa que falhou. |
| **Falhas passageiras x definitivas** | Banco ocupado → tenta de novo (2s, 4s). Lote inválido ou senha errada → para na hora: repetir não resolve. |
| **Nunca enviar o mesmo mês duas vezes** | Um registro de envios separa os meses já enviados dos que só geraram prévia. |
| **Participação, não volume** | Categorias são comparadas pela fatia dos itens vendidos. Senão a Black Friday faria *todas* as categorias "crescerem". |
| **Agendador local, não nuvem** | O estado do pipeline (banco, lotes, registro de envios) e os dados ficam na máquina. Na nuvem, cada execução começaria do zero. |

## Algumas coisas que os dados mostraram

- **Nov/2017 (Black Friday):** faturamento +52,1% sobre outubro — o recorde da série — enquanto as
  entregas no prazo caíram de 95,8% para 87,6%. O pico de vendas cobrou seu preço na logística.
- **Um insight enganoso corrigido:** a primeira versão apontava um vendedor com "ticket 47x maior
  que a média". Era **um único pedido** de R$ 6.499. A regra passou a exigir no mínimo 5 pedidos —
  os testes não pegariam isso; só olhando o resultado final.
- **Dados reais têm problemas reais:** CEPs que perderam o zero à esquerda, valores gravados como
  texto, pedidos "entregues" sem data de entrega. Todos tratados e cobertos por testes.

## Fases do projeto

- [x] 0. Definição das 8 perguntas de negócio → [docs/perguntas.md](docs/perguntas.md)
- [x] 1. Estrutura do projeto e ambiente
- [x] 2. Simulador de lotes mensais
- [x] 3. Ingestão e validação de qualidade
- [x] 4. Cálculo de métricas
- [x] 5. Geração de insights por regras
- [x] 6. Orquestrador (trava, logs, novas tentativas)
- [x] 7. Envio por e-mail
- [x] 8. Agendamento automático e alerta de falha
- [ ] Próximo: modo de insights com IA local (Ollama), sobre as mesmas métricas

---

# Detalhes técnicos

## Uso rápido

```bash
python -m src.pipeline.orquestrador --simular   # chega um mês novo e o pipeline roda inteiro
python -m src.pipeline.orquestrador --status    # situação de cada lote e últimas execuções
```

## Como rodar

```bash
# 1. Ambiente virtual e dependências
python -m venv .venv
.venv\Scripts\activate          # Windows  (Linux/Mac: source .venv/bin/activate)
pip install -r requirements.txt

# 2. Configuração
copy .env.example .env          # e preencha os valores

# 3. Dados: baixe o dataset (link abaixo) e coloque os 9 arquivos em dados/bruto/ (.csv ou .xlsx)

# 4. Verificar o ambiente
python -m src.pipeline.config
```

### Simulador de lotes

O dataset é histórico (2016–2018), então a chegada de dados novos é simulada: cada execução
libera o próximo mês de pedidos em `dados/entrada/AAAA-MM/`, de jan/2017 a ago/2018.

```bash
python -m src.pipeline.simulador              # libera o próximo mês
python -m src.pipeline.simulador --meses 3    # libera os próximos 3 meses
python -m src.pipeline.simulador --status     # mostra o que já foi liberado
python -m src.pipeline.simulador --reiniciar  # apaga os lotes e recomeça
```

Cada lote traz pedidos, itens, pagamentos e avaliações do mês, mais um `_manifesto.json`
com a contagem de linhas. O manifesto é gravado por último e a pasta só ganha o nome final
quando está completa: assim o pipeline nunca lê um lote pela metade.

### Ingestão e validação

Carrega os cadastros (`dim_*`) e os lotes (`fato_*`) no DuckDB (`dados/banco/olist.duckdb`),
corrigindo tipos (CEP com zero à esquerda, valores em texto, datas) e validando a qualidade.

```bash
python -m src.pipeline.ingestao                         # carrega os lotes novos
python -m src.pipeline.ingestao --mes 2017-03           # recarrega um lote
python -m src.pipeline.ingestao --recarregar-cadastros  # atualiza os cadastros
python -m src.pipeline.ingestao --status                # o que está no banco
```

| Nível | Efeito | Exemplos |
|---|---|---|
| **ERRO** | lote **não** entra no banco | contagem ≠ manifesto, pedido duplicado, preço ≤ 0, valor que não converte, pedido de outro mês |
| **AVISO** | lote entra, problema fica registrado | pedido "entregue" sem data, produto sem cadastro |

Cada verificação gera um relatório em `logs/validacao/AAAA-MM.json`. A carga é **idempotente**
(recarregar um lote substitui, nunca duplica) e **transacional** (entra inteiro ou nada muda).

### Métricas

Responde às 8 perguntas de [docs/perguntas.md](docs/perguntas.md) com SQL — uma consulta por
pergunta em `src/pipeline/sql/`. As regras gerais (pedido válido, mês de referência, cliente
como pessoa) ficam nas views `vw_pedidos_validos` e `vw_itens_validos`, num lugar só.

```bash
python -m src.pipeline.metricas                # mês mais recente carregado
python -m src.pipeline.metricas --mes 2017-11  # um mês específico
```

O resultado vai para `dados/metricas/AAAA-MM.json`: é o **contrato** com a etapa de insights,
que só lê esse arquivo e nunca recalcula números.

### Insights

Transforma as métricas em frases priorizadas. A camada é **intercambiável**: o modo vem do
`MODO_INSIGHTS` do `.env` e todos os modos devolvem a mesma estrutura. Hoje roda o modo
`regras` — condições escritas em código, sem IA.

```bash
python -m src.pipeline.insights --mes 2017-11
```

```
[ALTA ] (+) Faturamento cresceu 52,1% em relação a out/2017
[ALTA ] (-) Entregas no prazo caíram de 95,8% para 87,6%
[MÉDIA] (-) Ticket médio caiu 6,8%
[MÉDIA] (+) Moveis decoracao ganhou espaço: de 7,1% para 9,0% dos itens
...
```

Cada insight traz título, texto, sinal (positivo/negativo/neutro), prioridade e as **evidências**
(os números que o originaram). Os limites — variação relevante, meta de entregas no prazo etc. —
são decisões de negócio e ficam como constantes no topo de `src/pipeline/insights/regras.py`.
As categorias são comparadas por **participação**, e não por volume, para não confundir
sazonalidade (como a Black Friday) com mudança de comportamento.

### Orquestrador

Liga as etapas num comando só: para cada lote pendente, em ordem, **ingestão → métricas → insights → envio**.

```bash
python -m src.pipeline.orquestrador                          # processa os lotes pendentes
python -m src.pipeline.orquestrador --simular                # libera o próximo mês e processa
python -m src.pipeline.orquestrador --status                 # situação e últimas execuções
python -m src.pipeline.orquestrador --reiniciar --confirmar  # apaga o que foi gerado e recomeça
```

| Garantia | Como |
|---|---|
| Uma execução por vez | arquivo de trava criado de forma atômica; trava esquecida expira em 1h |
| Falha passageira (ex.: banco aberto em outro programa) | até 3 tentativas, com espera de 2s e 4s |
| Falha definitiva (ex.: lote inválido) | para na hora, sem repetir, e registra o motivo |
| Histórico sem buracos | para no primeiro lote que falhar |
| Rastreabilidade | `logs/pipeline.log` (detalhado) e `logs/execucoes.jsonl` (uma linha por execução) |

Repetir uma etapa só é seguro porque **todas são idempotentes** (a ingestão é transacional e
substitui o lote; métricas e insights sobrescrevem o próprio JSON).

Códigos de saída — usados pelo agendador: `0` ok ou nada a fazer, `1` falha, `2` já havia outra execução.

```
16:17:13 | WARNING | Ingestão de 2017-04 falhou (tentativa 1 de 3): banco em uso por outro processo | nova tentativa em 2s
16:17:15 | WARNING | Ingestão de 2017-04 falhou (tentativa 2 de 3): banco em uso por outro processo | nova tentativa em 4s
16:17:20 | INFO    |   2017-04: carregado (orders=2404, order_items=2684, ...) | 0 aviso(s)
16:17:20 | INFO    | ===== Fim: sucesso em 6.8s =====
```

### E-mail

Última etapa do orquestrador: monta um e-mail HTML (resumo, destaques, histórico e tabelas)
e envia pelo Gmail. Com `ENVIAR_EMAIL=nao` (padrão), só gera a prévia em `dados/emails/AAAA-MM.html`.

Para ligar o envio:

1. Ative a verificação em duas etapas na conta Google e gere uma **senha de app** em
   <https://myaccount.google.com/apppasswords> (nunca use a senha normal da conta).
2. Preencha no `.env`: `GMAIL_USUARIO`, `GMAIL_SENHA_APP`, `EMAIL_DESTINO`.
3. Teste: `python -m src.pipeline.notificacao --testar-conexao` (faz login e sai, sem enviar).
4. Envie um mês na mão: `python -m src.pipeline.notificacao --mes 2017-05 --enviar`.
5. Ligue o envio automático: `ENVIAR_EMAIL=sim`.

Cada mês é registrado em `estado/envios.json` (`enviado` ou `previa`), para nunca enviar o mesmo
mês duas vezes. Ao ligar o envio, só os meses **novos** vão por e-mail. Senha recusada é falha
definitiva (sem novas tentativas: repetir não corrige a senha e pode bloquear a conta).

### Agendamento

O pipeline roda sozinho pelo **Agendador de Tarefas do Windows**: todo dia, no horário escolhido,
libera o próximo mês da simulação e passa pelas 4 etapas, sem abrir janela (`pythonw.exe`).

```powershell
.\scripts\agendar_tarefa.ps1                  # agenda todo dia às 08:00 (-Horario 07:30 para mudar)
.\scripts\agendar_tarefa.ps1 -Executar        # roda agora, para testar
.\scripts\agendar_tarefa.ps1 -Status          # próxima execução e resultado da última
.\scripts\agendar_tarefa.ps1 -Remover         # desfaz
```

| Situação | O que acontece |
|---|---|
| PC desligado no horário | roda assim que o PC for ligado (`StartWhenAvailable`) |
| Execução anterior ainda rodando | a nova é ignorada (agendador + trava do orquestrador) |
| Execução travada | o Windows encerra depois de 30 minutos |
| Falha | e-mail de alerta com o erro (se o envio estiver ligado) e detalhes em `logs/pipeline.log` |

**Por que não GitHub Actions?** Os dados ficam só na máquina (licença do dataset e `.gitignore`),
e o estado do pipeline (banco DuckDB, lotes, registro de envios) também. Na nuvem, cada execução
começaria do zero. O agendador local é a escolha que combina com um pipeline de estado local.

### Testes

```bash
python -m pytest
```

56 testes cobrem as regras de validação, os tratamentos de tipo, as definições das métricas
(pedido cancelado fora da conta, cliente contado como pessoa, cidade + UF, prazo de entrega),
as regras de insights, o orquestrador (trava, novas tentativas, alerta) e o e-mail — com um
Gmail simulado, sem enviar nada de verdade.

## Dados

[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
(Kaggle, licença CC BY-NC-SA 4.0). Os arquivos não são versionados neste repositório.

## Estrutura

```
dados/bruto/                dados originais do Kaggle (não versionados)
dados/entrada/              lotes mensais gerados pelo simulador
dados/banco/                banco DuckDB
dados/metricas/             respostas das 8 perguntas, por mês (JSON)
dados/insights/             insights de cada mês (JSON)
dados/emails/               prévia HTML de cada e-mail
src/pipeline/               simulador, ingestão, validação, métricas, orquestrador
src/pipeline/sql/           uma consulta SQL por pergunta
src/pipeline/insights/      regras de negócio que geram os insights
src/pipeline/notificacao/   montagem e envio do e-mail
scripts/                    agendamento no Windows
tests/                      testes automatizados
```
