"""Envio pelo Gmail (SMTP com SSL) e registro dos meses já processados.

A senha é uma SENHA DE APP do Google (não a senha da conta) e fica só no .env.
Nenhuma mensagem de erro ou log inclui a senha.
"""
import json
import os
import smtplib
import ssl
from datetime import datetime
from email.message import EmailMessage

from ..config import EMAIL_DESTINO, GMAIL_SENHA_APP, GMAIL_USUARIO, PASTA_ESTADO
from ..erros import ErroDefinitivo

SERVIDOR = "smtp.gmail.com"
PORTA = 465  # SMTP com SSL: a conexão é criptografada desde o início
TEMPO_LIMITE_S = 30

ARQUIVO_ENVIOS = PASTA_ESTADO / "envios.json"
ENVIADO = "enviado"   # o e-mail saiu
PREVIA = "previa"     # processado com o envio desligado: só a prévia foi gerada


# ================================ Envio ================================

def verificar_configuracao() -> None:
    faltando = [nome for nome, valor in [("GMAIL_USUARIO", GMAIL_USUARIO), ("GMAIL_SENHA_APP", GMAIL_SENHA_APP),
                                         ("EMAIL_DESTINO", EMAIL_DESTINO)] if not valor]
    if faltando:
        raise ErroDefinitivo(f"Configuração de e-mail incompleta no .env: {', '.join(faltando)}")
    # Senha de app do Google = sempre 16 letras (exibida como "abcd efgh ijkl mnop").
    # Conferir antes de conectar evita tentativas de login com a senha errada, que podem bloquear a conta.
    if not (len(GMAIL_SENHA_APP) == 16 and GMAIL_SENHA_APP.isalpha() and GMAIL_SENHA_APP.isascii()):
        raise ErroDefinitivo(
            f"GMAIL_SENHA_APP não parece uma senha de app do Google (tem {len(GMAIL_SENHA_APP)} caracteres; "
            "a senha de app tem 16 letras). Gere uma em https://myaccount.google.com/apppasswords "
            "e cole no .env (a senha normal da conta não funciona aqui).")


def _conectar() -> smtplib.SMTP_SSL:
    verificar_configuracao()
    smtp = smtplib.SMTP_SSL(SERVIDOR, PORTA, timeout=TEMPO_LIMITE_S, context=ssl.create_default_context())
    try:
        smtp.login(GMAIL_USUARIO, GMAIL_SENHA_APP)
    except smtplib.SMTPAuthenticationError as erro:
        smtp.close()
        # Definitivo: repetir não corrige a senha (e muitas tentativas podem bloquear a conta)
        raise ErroDefinitivo("O Gmail recusou o login. Confira GMAIL_USUARIO e GMAIL_SENHA_APP no .env "
                             "(precisa ser uma senha de app, não a senha normal da conta).") from erro
    return smtp


def testar_conexao() -> None:
    """Faz login e sai, sem enviar nada: valida a senha de app."""
    with _conectar():
        pass


def enviar(mensagem: EmailMessage) -> None:
    with _conectar() as smtp:
        smtp.send_message(mensagem)


# =========================== Registro de envios ===========================

def ler_registro() -> dict:
    return json.loads(ARQUIVO_ENVIOS.read_text(encoding="utf-8")) if ARQUIVO_ENVIOS.exists() else {}


def situacao(mes: str) -> str | None:
    """ENVIADO, PREVIA ou None (mês ainda não passou pela etapa de envio)."""
    return ler_registro().get(mes, {}).get("situacao")


def registrar(mes: str, situacao_envio: str, **detalhes) -> None:
    registro = ler_registro()
    registro[mes] = {"situacao": situacao_envio, "em": datetime.now().isoformat(timespec="seconds"), **detalhes}
    ARQUIVO_ENVIOS.parent.mkdir(parents=True, exist_ok=True)
    # Grava num temporário e troca: se o programa cair no meio, o registro antigo continua inteiro
    temporario = ARQUIVO_ENVIOS.with_suffix(".tmp")
    temporario.write_text(json.dumps(registro, indent=2, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    os.replace(temporario, ARQUIVO_ENVIOS)
