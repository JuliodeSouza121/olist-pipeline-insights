"""Erros compartilhados entre as etapas do pipeline."""


class ErroDefinitivo(Exception):
    """Falha que não adianta repetir: tentar de novo dá o mesmo resultado.

    Exemplos: lote com dado inválido, senha do e-mail recusada, configuração faltando.
    O orquestrador não faz novas tentativas para este tipo de erro.
    """
