"""Testes da montagem e do envio do e-mail. Nenhum e-mail real é enviado: o Gmail é simulado."""
import smtplib

import pytest

from src.pipeline.erros import ErroDefinitivo
from src.pipeline.notificacao import envio
from src.pipeline.notificacao.montagem import assunto, montar_html, montar_mensagem


def metricas():
    return {"mes": "2017-05", "perguntas": {
        "historico_faturamento": [
            {"mes": "2017-04", "faturamento": 1000.0, "frete": 0.0, "pedidos": 10, "ticket_medio": 100.0, "variacao_pct": None},
            {"mes": "2017-05", "faturamento": 1500.0, "frete": 0.0, "pedidos": 12, "ticket_medio": 125.0, "variacao_pct": 50.0},
        ],
        "top_itens": [{"product_id": "abcdef1234567890", "categoria": "cama_mesa_banho", "quantidade": 5, "faturamento": 250.0}],
        "cidades_faturamento": [{"cidade": "rio de janeiro", "uf": "RJ", "faturamento": 800.0, "pedidos": 6}],
        "top_vendedores": [{"seller_id": "s1", "cidade": "sao paulo", "uf": "SP", "faturamento": 600.0, "pedidos": 5, "itens": 5}],
        "clientes_por_cidade": [{"cidade": "rio de janeiro", "uf": "RJ", "clientes": 5}],
        "pedidos_por_cidade": [{"cidade": "rio de janeiro", "uf": "RJ", "pedidos": 6}],
        "prazo_entrega": {"pedidos_entregues": 10, "media_dias_entrega": 9.5, "no_prazo": 9, "atrasados": 1,
                          "pct_no_prazo": 90.0, "media_dias_atraso": 3.0},
        "categorias": [{"categoria": "cama_mesa_banho", "quantidade": 5, "faturamento": 250.0, "pct_itens": 100.0}],
    }}


def insight(titulo, prioridade=3, sinal="neutro", texto="detalhe"):
    return {"pergunta": "x", "titulo": titulo, "texto": texto, "sinal": sinal, "prioridade": prioridade, "evidencias": {}}


INSIGHTS = [insight("Faturamento cresceu 50,0%", 1, "positivo"), insight("Cama mesa banho segue líder")]


# ---------------- montagem ----------------

def test_assunto_traz_o_destaque_de_prioridade_alta():
    assert assunto("2017-05", INSIGHTS) == "[Olist] Resumo de mai/2017: Faturamento cresceu 50,0%"


def test_assunto_sem_prioridade_alta_usa_o_primeiro_insight():
    assert assunto("2017-05", [insight("Mês tranquilo")]).endswith(": Mês tranquilo")


def test_html_tem_resumo_destaques_e_tabelas():
    html = montar_html(metricas(), INSIGHTS, "regras")
    for trecho in ["Resumo de mai/2017", "Destaques", "Faturamento cresceu 50,0%", "Outros pontos",
                   "Rio de Janeiro/RJ", "R$ 800,00", "abcdef12", "cama mesa banho", "+50,0%"]:
        assert trecho in html, trecho


def test_texto_dos_insights_e_escapado_no_html():
    html = montar_html(metricas(), [insight("<script>alert(1)</script>", 1)], "regras")
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_mensagem_tem_versao_texto_e_html():
    mensagem = montar_mensagem(metricas(), {"modo": "regras", "insights": INSIGHTS}, "eu@gmail.com", "eu@gmail.com")
    assert "Faturamento cresceu 50,0%" in mensagem.get_body(("plain",)).get_content()
    assert "<!DOCTYPE html>" in mensagem.get_body(("html",)).get_content()
    assert mensagem["Message-ID"]


# ---------------- envio (Gmail simulado) ----------------

@pytest.fixture
def configurado(monkeypatch):
    monkeypatch.setattr(envio, "GMAIL_USUARIO", "eu@gmail.com")
    monkeypatch.setattr(envio, "GMAIL_SENHA_APP", "abcdefghijklmnop")  # formato de senha de app: 16 letras
    monkeypatch.setattr(envio, "EMAIL_DESTINO", "eu@gmail.com")


class GmailFalso:
    """Imita o smtplib.SMTP_SSL: guarda o que seria enviado em vez de enviar."""
    enviadas = []
    senha_correta = "abcdefghijklmnop"

    def __init__(self, *args, **kwargs):
        pass

    def login(self, usuario, senha):
        if senha != self.senha_correta:
            raise smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")

    def send_message(self, mensagem):
        GmailFalso.enviadas.append(mensagem)

    def close(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def test_envio_entrega_a_mensagem_ao_servidor(configurado, monkeypatch):
    monkeypatch.setattr(envio.smtplib, "SMTP_SSL", GmailFalso)
    GmailFalso.enviadas.clear()
    mensagem = montar_mensagem(metricas(), {"modo": "regras", "insights": INSIGHTS}, "eu@gmail.com", "eu@gmail.com")
    envio.enviar(mensagem)
    assert GmailFalso.enviadas == [mensagem]


def test_senha_recusada_e_erro_definitivo(configurado, monkeypatch):
    monkeypatch.setattr(envio.smtplib, "SMTP_SSL", GmailFalso)
    monkeypatch.setattr(envio, "GMAIL_SENHA_APP", "zzzzzzzzzzzzzzzz")  # formato certo, senha errada
    with pytest.raises(ErroDefinitivo, match="recusou o login"):
        envio.testar_conexao()


@pytest.mark.parametrize("senha", ["MinhaSenha@26", "abcd1234efgh5678", "abcdefghijklmno"])
def test_senha_fora_do_formato_de_app_e_barrada_antes_do_login(configurado, monkeypatch, senha):
    # Senha normal da conta, com números ou incompleta: barrada SEM tentar o login no Gmail
    conexoes = []
    monkeypatch.setattr(envio.smtplib, "SMTP_SSL", lambda *a, **k: conexoes.append(1))
    monkeypatch.setattr(envio, "GMAIL_SENHA_APP", senha)
    with pytest.raises(ErroDefinitivo, match="não parece uma senha de app"):
        envio.testar_conexao()
    assert conexoes == []  # nem chegou a conectar


def test_configuracao_incompleta_e_erro_definitivo(configurado, monkeypatch):
    monkeypatch.setattr(envio, "GMAIL_SENHA_APP", "")
    with pytest.raises(ErroDefinitivo, match="GMAIL_SENHA_APP"):
        envio.testar_conexao()


# ---------------- registro de envios ----------------

def test_registro_guarda_e_atualiza_a_situacao(tmp_path, monkeypatch):
    monkeypatch.setattr(envio, "ARQUIVO_ENVIOS", tmp_path / "envios.json")
    assert envio.situacao("2017-05") is None
    envio.registrar("2017-05", envio.PREVIA)
    assert envio.situacao("2017-05") == envio.PREVIA
    envio.registrar("2017-05", envio.ENVIADO, destino="eu@gmail.com")
    assert envio.situacao("2017-05") == envio.ENVIADO
    assert not (tmp_path / "envios.tmp").exists()  # o temporário foi trocado pelo definitivo
