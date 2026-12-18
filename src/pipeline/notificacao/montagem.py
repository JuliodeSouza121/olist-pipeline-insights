"""Monta o e-mail do mês (HTML + texto puro) a partir dos JSONs de métricas e insights.

Não envia nada e não tem efeito colateral: por isso dá para testar e gerar prévias.

Regras de HTML para e-mail (Gmail/Outlook ignoram muito CSS moderno):
estilos direto em cada elemento, layout com <table>, nada de JavaScript.
"""
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from html import escape

from ..formatos import codigo_curto, decimal, local, moeda, moeda_curta, nome_mes, numero, pct, pct_simples, texto
from ..insights.modelo import ALTA, NEGATIVO, POSITIVO

COR = {
    "titulo": "#1F4E79",   # azul escuro (mesma paleta dos relatórios em Excel)
    "zebra": "#F2F6FA",
    "borda": "#D9E1EA",
    "suave": "#5F6B7A",
    POSITIVO: "#1E7B34",
    NEGATIVO: "#B3261E",
    "neutro": "#5F6B7A",
}


# ============================== Peças do HTML ==============================

def _cartao(rotulo: str, valor: str, detalhe: str = "", cor: str = COR["titulo"]) -> str:
    return (f'<td style="padding:12px;border:1px solid {COR["borda"]};width:25%;vertical-align:top">'
            f'<div style="font-size:12px;color:{COR["suave"]}">{escape(rotulo)}</div>'
            f'<div style="font-size:18px;font-weight:bold;color:{cor};margin:4px 0;white-space:nowrap">{escape(valor)}</div>'
            f'<div style="font-size:12px;color:{COR["suave"]}">{escape(detalhe)}</div></td>')


def _insight(insight: dict) -> str:
    cor = COR.get(insight["sinal"], COR["neutro"])
    return (f'<div style="border-left:4px solid {cor};padding:8px 12px;margin:8px 0;background:#FAFBFC">'
            f'<div style="font-weight:bold;color:{cor};font-size:14px">{escape(insight["titulo"])}</div>'
            f'<div style="font-size:13px;color:#333;margin-top:4px">{escape(insight["texto"])}</div></div>')


def _secao(titulo: str) -> str:
    return (f'<h2 style="font-size:16px;color:{COR["titulo"]};border-bottom:2px solid {COR["titulo"]};'
            f'padding-bottom:4px;margin:24px 0 8px">{escape(titulo)}</h2>')


def _tabela(linhas: list[dict], colunas: list[tuple]) -> str:
    """colunas = [(chave, cabeçalho, formatador, alinhar_à_direita), ...]"""
    if not linhas:
        return f'<p style="font-size:13px;color:{COR["suave"]}">Sem dados no mês.</p>'
    estilo_cab = f'background:{COR["titulo"]};color:#fff;padding:6px 8px;font-size:12px'
    cabecalho = "".join(f'<th style="{estilo_cab};text-align:{"right" if direita else "left"}">{escape(nome)}</th>'
                        for _, nome, _, direita in colunas)
    corpo = []
    for n, linha in enumerate(linhas):
        fundo = COR["zebra"] if n % 2 else "#FFFFFF"
        celulas = "".join(
            f'<td style="padding:6px 8px;font-size:13px;text-align:{"right" if direita else "left"};'
            f'border-bottom:1px solid {COR["borda"]}">{escape(formatar(linha[chave]))}</td>'
            for chave, _, formatar, direita in colunas)
        corpo.append(f'<tr style="background:{fundo}">{celulas}</tr>')
    return (f'<table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse">'
            f'<tr>{cabecalho}</tr>{"".join(corpo)}</table>')


def _historico(linhas: list[dict]) -> str:
    """Tabela do histórico com uma barra proporcional ao faturamento (funciona em qualquer cliente de e-mail)."""
    maximo = max(linha["faturamento"] for linha in linhas)
    corpo = []
    for n, linha in enumerate(linhas):
        largura = max(1, round(linha["faturamento"] / maximo * 100))
        variacao = linha["variacao_pct"]
        cor_var = COR[POSITIVO] if variacao and variacao > 0 else COR[NEGATIVO] if variacao and variacao < 0 else COR["suave"]
        fundo = COR["zebra"] if n % 2 else "#FFFFFF"
        corpo.append(
            f'<tr style="background:{fundo}">'
            f'<td style="padding:6px 8px;font-size:13px;width:70px">{escape(nome_mes(linha["mes"]))}</td>'
            f'<td style="padding:6px 8px"><div style="background:{COR["titulo"]};height:12px;width:{largura}%"></div></td>'
            f'<td style="padding:6px 8px;font-size:13px;text-align:right;width:110px">{escape(moeda_curta(linha["faturamento"]))}</td>'
            f'<td style="padding:6px 8px;font-size:13px;text-align:right;width:70px;color:{cor_var}">{escape(pct(variacao))}</td></tr>')
    return f'<table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse">{"".join(corpo)}</table>'


# ================================ E-mail ================================

def _mes_atual(metricas: dict) -> dict:
    return next(h for h in metricas["perguntas"]["historico_faturamento"] if h["mes"] == metricas["mes"])


def assunto(mes: str, insights: list[dict]) -> str:
    """O assunto traz o destaque principal: dá para saber do mês sem abrir o e-mail."""
    base = f"[Olist] Resumo de {nome_mes(mes)}"
    destaque = next((i for i in insights if i["prioridade"] == ALTA), insights[0] if insights else None)
    return f"{base}: {destaque['titulo']}" if destaque else base


def montar_html(metricas: dict, insights: list[dict], modo: str) -> str:
    mes = metricas["mes"]
    p = metricas["perguntas"]
    atual = _mes_atual(metricas)
    prazo = p["prazo_entrega"]
    destaques = [i for i in insights if i["prioridade"] == ALTA]
    outros = [i for i in insights if i["prioridade"] != ALTA]

    cor_var = COR[POSITIVO] if (atual["variacao_pct"] or 0) > 0 else COR[NEGATIVO] if (atual["variacao_pct"] or 0) < 0 else COR["titulo"]
    cartoes = "".join([
        _cartao("Faturamento", moeda_curta(atual["faturamento"]), f"{pct(atual['variacao_pct'])} vs mês anterior", cor_var),
        _cartao("Pedidos", numero(atual["pedidos"])),
        _cartao("Ticket médio", moeda(atual["ticket_medio"])),
        _cartao("Entregas no prazo", pct_simples(prazo.get("pct_no_prazo")),
                f"média de {decimal(prazo.get('media_dias_entrega'))} dias"),
    ])

    cidade = lambda linha: local(linha["cidade"], linha["uf"])
    partes = [
        _secao("Destaques"),
        "".join(_insight(i) for i in destaques) or
        f'<p style="font-size:13px;color:{COR["suave"]}">Nenhum alerta de prioridade alta neste mês.</p>',
    ]
    if outros:
        partes += [_secao("Outros pontos"), "".join(_insight(i) for i in outros)]
    partes += [
        _secao("Faturamento mês a mês (últimos 12 meses)"),
        _historico(p["historico_faturamento"][-12:]),
        _secao("Top 10 itens mais vendidos"),
        _tabela(p["top_itens"], [("product_id", "Produto", codigo_curto, False), ("categoria", "Categoria", texto, False),
                                 ("quantidade", "Qtd", numero, True), ("faturamento", "Faturamento", moeda, True)]),
        _secao("Top 10 vendedores"),
        _tabela([{**v, "local": cidade(v)} for v in p["top_vendedores"]],
                [("seller_id", "Vendedor", codigo_curto, False), ("local", "Cidade", str, False),
                 ("faturamento", "Faturamento", moeda, True), ("pedidos", "Pedidos", numero, True)]),
        _secao("Cidades que mais compram (faturamento)"),
        _tabela([{**c, "local": cidade(c)} for c in p["cidades_faturamento"]],
                [("local", "Cidade", str, False), ("faturamento", "Faturamento", moeda, True), ("pedidos", "Pedidos", numero, True)]),
        _secao("Clientes e pedidos por cidade"),
        _tabela(_clientes_e_pedidos(p), [("local", "Cidade", str, False), ("clientes", "Clientes", numero, True),
                                         ("pedidos", "Pedidos", numero, True)]),
        _secao("Itens por categoria (top 10)"),
        _tabela(p["categorias"][:10], [("categoria", "Categoria", texto, False), ("quantidade", "Itens", numero, True),
                                       ("pct_itens", "% dos itens", pct_simples, True)]),
    ]

    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8"><title>{escape(assunto(mes, insights))}</title></head>
<body style="margin:0;padding:0;background:#EEF2F6;font-family:Arial,Helvetica,sans-serif;color:#222">
<table width="100%" cellpadding="0" cellspacing="0" style="background:#EEF2F6"><tr><td align="center" style="padding:24px 8px">
<table width="640" cellpadding="0" cellspacing="0" style="background:#FFFFFF;max-width:640px">
  <tr><td style="background:{COR['titulo']};color:#FFFFFF;padding:20px 24px">
    <div style="font-size:12px;opacity:0.85">Pipeline de Insights · E-commerce Olist</div>
    <div style="font-size:24px;font-weight:bold;margin-top:4px">Resumo de {escape(nome_mes(mes))}</div>
  </td></tr>
  <tr><td style="padding:16px 24px 0">
    <table width="100%" cellpadding="0" cellspacing="6"><tr>{cartoes}</tr></table>
  </td></tr>
  <tr><td style="padding:0 24px 16px">{"".join(partes)}</td></tr>
  <tr><td style="padding:16px 24px;background:{COR['zebra']};font-size:11px;color:{COR['suave']}">
    Gerado automaticamente pelo pipeline (insights no modo <b>{escape(modo)}</b>). Os números são calculados por SQL;
    as frases apenas os interpretam.<br>
    Dados: Brazilian E-Commerce Public Dataset by Olist (Kaggle, CC BY-NC-SA 4.0), com chegada mensal simulada.
  </td></tr>
</table></td></tr></table>
</body></html>"""


def _clientes_e_pedidos(p: dict) -> list[dict]:
    """Junta as perguntas 5 e 6 numa tabela só (mesmas cidades, duas contagens)."""
    pedidos = {(c["cidade"], c["uf"]): c["pedidos"] for c in p["pedidos_por_cidade"]}
    return [{"local": local(c["cidade"], c["uf"]), "clientes": c["clientes"], "pedidos": pedidos.get((c["cidade"], c["uf"]))}
            for c in p["clientes_por_cidade"]]


def montar_texto(metricas: dict, insights: list[dict]) -> str:
    """Versão em texto puro: aparece em clientes de e-mail que não exibem HTML."""
    atual = _mes_atual(metricas)
    linhas = [
        f"Resumo de {nome_mes(metricas['mes'])} - E-commerce Olist",
        f"Faturamento: {moeda(atual['faturamento'])} ({pct(atual['variacao_pct'])} vs mês anterior) | "
        f"{numero(atual['pedidos'])} pedidos | ticket médio {moeda(atual['ticket_medio'])}",
        "",
    ]
    for insight in insights:
        marcador = {POSITIVO: "(+)", NEGATIVO: "(-)"}.get(insight["sinal"], "(=)")
        linhas += [f"{marcador} {insight['titulo']}", f"    {insight['texto']}"]
    linhas += ["", "Abra este e-mail num leitor com HTML para ver as tabelas completas."]
    return "\n".join(linhas)


def montar_alerta(resumo: dict, arquivo_log: str, remetente: str, destino: str) -> EmailMessage:
    """E-mail curto avisando que uma execução falhou: sem ele, uma falha às 8h passa despercebida."""
    processados = ", ".join(resumo.get("lotes_processados") or []) or "nenhum"
    mensagem = EmailMessage()
    mensagem["Subject"] = f"[Olist] FALHA no pipeline ({resumo['inicio'].replace('T', ' ')[:16]})"
    mensagem["From"] = remetente
    mensagem["To"] = destino
    mensagem["Date"] = formatdate(localtime=True)
    mensagem["Message-ID"] = make_msgid(domain="olist-pipeline.local")
    mensagem.set_content("\n".join([
        "A execução do pipeline falhou.",
        "",
        f"Erro: {resumo.get('erro')}",
        f"Início: {resumo['inicio']} | duração: {resumo.get('duracao_s')}s",
        f"Lotes concluídos antes da falha: {processados}",
        "",
        f"Detalhes no log: {arquivo_log}",
        "Situação dos lotes: python -m src.pipeline.orquestrador --status",
        "",
        "Corrigido o problema, a próxima execução retoma do lote que falhou.",
    ]))
    return mensagem


def montar_mensagem(metricas: dict, insights_doc: dict, remetente: str, destino: str) -> EmailMessage:
    insights = insights_doc["insights"]
    mensagem = EmailMessage()
    mensagem["Subject"] = assunto(metricas["mes"], insights)
    mensagem["From"] = remetente
    mensagem["To"] = destino
    mensagem["Date"] = formatdate(localtime=True)
    mensagem["Message-ID"] = make_msgid(domain="olist-pipeline.local")
    mensagem.set_content(montar_texto(metricas, insights))
    mensagem.add_alternative(montar_html(metricas, insights, insights_doc.get("modo", "regras")), subtype="html")
    return mensagem
