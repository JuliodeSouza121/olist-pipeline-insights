"""E-mail de um mês: prévia, envio manual ou teste da senha.

Uso:
    python -m src.pipeline.notificacao --mes 2017-05                 # só gera a prévia HTML
    python -m src.pipeline.notificacao --testar-conexao              # testa a senha de app (não envia nada)
    python -m src.pipeline.notificacao --mes 2017-05 --enviar        # envia de verdade
    python -m src.pipeline.notificacao --mes 2017-05 --enviar --forcar  # reenvia um mês já enviado
"""
import argparse
import smtplib
import sys

from ..config import EMAIL_DESTINO, PASTA_INSIGHTS
from ..erros import ErroDefinitivo
from . import envio, preparar


def main() -> None:
    parser = argparse.ArgumentParser(description="Prévia, envio ou teste do e-mail mensal")
    parser.add_argument("--mes", help="mês (AAAA-MM); padrão: o mais recente com insights")
    parser.add_argument("--enviar", action="store_true", help="envia de verdade (padrão: só prévia)")
    parser.add_argument("--forcar", action="store_true", help="com --enviar: reenvia mesmo se já foi enviado")
    parser.add_argument("--testar-conexao", action="store_true", help="faz login no Gmail e sai, sem enviar")
    args = parser.parse_args()

    try:
        if args.testar_conexao:
            envio.testar_conexao()
            print("Login no Gmail OK: a senha de app funciona.")
            return

        disponiveis = sorted(arquivo.stem for arquivo in PASTA_INSIGHTS.glob("*.json"))
        mes = args.mes or (disponiveis[-1] if disponiveis else None)
        if mes is None:
            sys.exit("Nenhum mês com insights. Rode antes o orquestrador.")

        mensagem, previa = preparar(mes)
        print(f"Assunto: {mensagem['Subject']}")
        print(f"Prévia:  {previa}")

        if args.enviar:
            if envio.situacao(mes) == envio.ENVIADO and not args.forcar:
                sys.exit(f"O e-mail de {mes} já foi enviado. Use --forcar para reenviar.")
            envio.enviar(mensagem)
            envio.registrar(mes, envio.ENVIADO, destino=EMAIL_DESTINO, message_id=mensagem["Message-ID"])
            print(f"Enviado para {EMAIL_DESTINO}.")
    except ErroDefinitivo as erro:
        sys.exit(f"Erro: {erro}")
    except (smtplib.SMTPException, OSError) as erro:
        sys.exit(f"Erro de comunicação com o Gmail ({type(erro).__name__}: {erro}). "
                 "Confira a internet e a senha de app no .env e tente de novo.")


if __name__ == "__main__":
    main()
