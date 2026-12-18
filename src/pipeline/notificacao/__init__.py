"""Notificação: transforma métricas e insights de um mês em e-mail e envia pelo Gmail.

    montagem.py -> monta o e-mail (HTML + texto), sem efeito colateral
    envio.py    -> fala com o Gmail e registra o que já foi enviado
"""
import json
from email.message import EmailMessage
from pathlib import Path

from ..config import EMAIL_DESTINO, GMAIL_USUARIO, PASTA_EMAILS, PASTA_INSIGHTS
from ..erros import ErroDefinitivo
from ..insights import carregar_metricas
from .montagem import montar_mensagem


def carregar_insights(mes: str) -> dict | None:
    arquivo = PASTA_INSIGHTS / f"{mes}.json"
    return json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists() else None


def preparar(mes: str) -> tuple[EmailMessage, Path]:
    """Monta o e-mail do mês e salva a prévia em dados/emails/AAAA-MM.html."""
    metricas, insights = carregar_metricas(mes), carregar_insights(mes)
    if metricas is None or insights is None:
        raise ErroDefinitivo(f"Faltam métricas ou insights de {mes} para montar o e-mail.")

    mensagem = montar_mensagem(metricas, insights, remetente=GMAIL_USUARIO or "pipeline@exemplo.local",
                               destino=EMAIL_DESTINO or "voce@exemplo.local")
    PASTA_EMAILS.mkdir(parents=True, exist_ok=True)
    previa = PASTA_EMAILS / f"{mes}.html"
    previa.write_text(mensagem.get_body(("html",)).get_content(), encoding="utf-8")
    return mensagem, previa
