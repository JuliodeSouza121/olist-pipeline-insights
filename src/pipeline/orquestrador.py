"""Orquestrador: liga as etapas do pipeline num comando só.

Para cada lote pendente, em ordem de mês:  ingestão -> métricas -> insights -> envio

Uso:
    python -m src.pipeline.orquestrador                         # processa os lotes pendentes
    python -m src.pipeline.orquestrador --simular               # libera o próximo mês e processa
    python -m src.pipeline.orquestrador --status                # situação de cada lote e últimas execuções
    python -m src.pipeline.orquestrador --reiniciar             # mostra o que seria apagado
    python -m src.pipeline.orquestrador --reiniciar --confirmar # apaga e recomeça a simulação

Garantias:
- Trava: só uma execução por vez (a segunda desiste com código de saída 2).
- Novas tentativas só para falhas passageiras (ex.: banco aberto em outro programa).
  Falha definitiva (ex.: lote com dado inválido) para na hora, sem repetir.
- Para no primeiro lote que falhar: processar os meses seguintes deixaria um buraco no histórico.
- Log em logs/pipeline.log e resumo de cada execução em logs/execucoes.jsonl.

Códigos de saída: 0 = ok (ou nada a fazer), 1 = falha, 2 = já havia outra execução.
"""
import argparse
import json
import logging
import os
import shutil
import sys
import time
from contextlib import contextmanager
from datetime import datetime

import duckdb

from . import simulador
from .banco import ARQUIVO_BANCO, conectar
from .config import (EMAIL_DESTINO, ENVIAR_EMAIL, MODO_INSIGHTS, PASTA_EMAILS, PASTA_ESTADO, PASTA_INSIGHTS,
                     PASTA_LOGS, PASTA_METRICAS, RAIZ)
from .erros import ErroDefinitivo
from .notificacao import envio, preparar
from .notificacao.montagem import montar_alerta
from .ingestao import PASTA_RELATORIOS, carregar_cadastros, carregar_lote, ids_dos_cadastros
from .insights import carregar_metricas, gerar_insights, mes_anterior
from .insights import salvar as salvar_insights
from .insights.modelo import ALTA
from .metricas import calcular_metricas
from .metricas import salvar as salvar_metricas

log = logging.getLogger("src.pipeline")  # "pai" dos loggers de todos os módulos do pipeline

TENTATIVAS = 3
ESPERA_INICIAL_S = 2      # 2s, depois 4s (dobra a cada tentativa)
TRAVA_EXPIRA_S = 3600     # trava mais velha que isso é de uma execução que morreu no meio

ARQUIVO_TRAVA = PASTA_ESTADO / "orquestrador.lock"
ARQUIVO_LOG = PASTA_LOGS / "pipeline.log"
ARQUIVO_EXECUCOES = PASTA_LOGS / "execucoes.jsonl"


class JaEmExecucao(Exception):
    """Outra execução do orquestrador está em andamento."""


# ================================ Logs ================================

def configurar_logs() -> None:
    """Terminal + arquivo, com data e hora. Os módulos (ingestão, simulador) herdam essa saída."""
    if log.handlers:
        return
    PASTA_LOGS.mkdir(parents=True, exist_ok=True)
    formato = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%Y-%m-%d %H:%M:%S")
    handlers = [logging.FileHandler(ARQUIVO_LOG, encoding="utf-8")]
    if sys.stdout is not None:  # no agendador (pythonw.exe) não há terminal: só o arquivo
        handlers.append(logging.StreamHandler(sys.stdout))
    for handler in handlers:
        handler.setFormatter(formato)
        log.addHandler(handler)
    log.setLevel(logging.INFO)


def registrar_execucao(resumo: dict) -> None:
    """Uma linha JSON por execução: fácil de ler por programa (e pela Fase 8)."""
    with ARQUIVO_EXECUCOES.open("a", encoding="utf-8") as arquivo:
        arquivo.write(json.dumps(resumo, ensure_ascii=False) + "\n")


# ================================ Trava ================================

@contextmanager
def trava():
    """Garante uma execução por vez, usando um arquivo que só um processo consegue criar."""
    PASTA_ESTADO.mkdir(parents=True, exist_ok=True)
    if ARQUIVO_TRAVA.exists():
        idade = time.time() - ARQUIVO_TRAVA.stat().st_mtime
        if idade < TRAVA_EXPIRA_S:
            raise JaEmExecucao(f"Outra execução está em andamento ({ARQUIVO_TRAVA.read_text(encoding='utf-8')}).")
        log.warning(f"Trava antiga ({idade / 60:.0f} min) descartada: a execução anterior foi interrompida.")
        ARQUIVO_TRAVA.unlink()

    try:
        # O_EXCL torna a criação atômica: se dois processos tentarem juntos, só um consegue
        descritor = os.open(ARQUIVO_TRAVA, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise JaEmExecucao("Outra execução acabou de começar.") from None
    with os.fdopen(descritor, "w", encoding="utf-8") as arquivo:
        arquivo.write(f"pid {os.getpid()}, desde {datetime.now():%d/%m/%Y %H:%M:%S}")

    try:
        yield
    finally:
        ARQUIVO_TRAVA.unlink(missing_ok=True)


# ============================ Novas tentativas ============================

def com_tentativas(descricao: str, funcao):
    """Executa funcao(); se falhar por motivo passageiro, espera e tenta de novo.

    Só é seguro porque as etapas são idempotentes: repetir não duplica nada.
    """
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            return funcao()
        except ErroDefinitivo:
            raise  # não adianta repetir
        except Exception as erro:
            if tentativa == TENTATIVAS:
                raise
            espera = ESPERA_INICIAL_S * 2 ** (tentativa - 1)
            log.warning(f"{descricao} falhou (tentativa {tentativa} de {TENTATIVAS}): {erro} | nova tentativa em {espera}s")
            time.sleep(espera)


# ================================ Etapas ================================

def etapa_ingestao(mes: str) -> None:
    def executar():
        con = conectar()
        try:
            if not carregar_cadastros(con):
                raise ErroDefinitivo("Cadastros rejeitados na validação.")
            if not carregar_lote(con, mes, ids_dos_cadastros(con)):
                raise ErroDefinitivo(f"Lote {mes} rejeitado na validação. Relatório: {PASTA_RELATORIOS / (mes + '.json')}")
        finally:
            con.close()
    com_tentativas(f"Ingestão de {mes}", executar)


def etapa_metricas(mes: str) -> None:
    def executar():
        con = conectar()
        try:
            metricas = calcular_metricas(con, mes)
        finally:
            con.close()  # fecha logo: o banco fica livre para outros programas
        salvar_metricas(metricas)
    com_tentativas(f"Métricas de {mes}", executar)


def etapa_insights(mes: str) -> None:
    anterior = carregar_metricas(mes_anterior(mes))
    if anterior is None:
        log.info(f"  sem métricas de {mes_anterior(mes)}: comparações com o mês anterior serão puladas")
    insights = gerar_insights(carregar_metricas(mes), anterior, MODO_INSIGHTS)
    salvar_insights(mes, MODO_INSIGHTS, insights)
    altas = sum(1 for i in insights if i.prioridade == ALTA)
    log.info(f"  {len(insights)} insights gerados ({altas} de prioridade alta)")


def etapa_envio(mes: str) -> None:
    mensagem, previa = preparar(mes)
    if not ENVIAR_EMAIL:
        envio.registrar(mes, envio.PREVIA)
        log.info(f"  envio desligado (ENVIAR_EMAIL=nao): prévia salva em {previa.relative_to(RAIZ)}")
        return
    if envio.situacao(mes) == envio.ENVIADO:
        log.info("  e-mail deste mês já foi enviado antes: não reenvia")
        return
    com_tentativas(f"Envio do e-mail de {mes}", lambda: envio.enviar(mensagem))
    envio.registrar(mes, envio.ENVIADO, destino=EMAIL_DESTINO, message_id=mensagem["Message-ID"])
    log.info(f"  e-mail enviado: {mensagem['Subject']}")


ETAPAS = [
    ("ingestão", etapa_ingestao),
    ("métricas", etapa_metricas),
    ("insights", etapa_insights),
    ("envio", etapa_envio),
]


def lotes_pendentes() -> list[str]:
    """Lote pendente = liberado, mas sem insights gerados ou sem passar pela etapa de envio."""
    return [mes for mes in simulador.meses_liberados()
            if not (PASTA_INSIGHTS / f"{mes}.json").exists() or envio.situacao(mes) is None]


# =============================== Execução ===============================

def executar_ciclo(simular: bool) -> dict:
    inicio = time.perf_counter()
    resumo = {"inicio": datetime.now().isoformat(timespec="seconds"), "simular": simular,
              "lotes_processados": [], "status": None, "erro": None}
    log.info("===== Início da execução =====")
    try:
        if simular:
            simulador.liberar(1)

        pendentes = lotes_pendentes()
        if not pendentes:
            log.info("Nenhum lote pendente. Nada a fazer.")
            resumo["status"] = "nada_a_fazer"
            return resumo

        log.info(f"Lotes pendentes: {', '.join(pendentes)}")
        for mes in pendentes:
            for nome, etapa in ETAPAS:
                inicio_etapa = time.perf_counter()
                log.info(f"[{mes}] {nome}")
                etapa(mes)
                log.info(f"[{mes}] {nome} concluída em {time.perf_counter() - inicio_etapa:.1f}s")
            resumo["lotes_processados"].append(mes)
        resumo["status"] = "sucesso"

    except ErroDefinitivo as erro:
        resumo.update(status="falha", erro=str(erro))
        log.error(f"Execução interrompida (falha definitiva, sem novas tentativas): {erro}")
    except Exception as erro:
        resumo.update(status="falha", erro=f"{type(erro).__name__}: {erro}")
        log.exception(f"Execução interrompida por erro inesperado: {erro}")  # inclui o rastro completo no log
    finally:
        resumo["duracao_s"] = round(time.perf_counter() - inicio, 1)
        registrar_execucao(resumo)
        log.info(f"===== Fim: {resumo['status']} em {resumo['duracao_s']}s =====")
    return resumo


def alertar_falha(resumo: dict) -> None:
    """Avisa por e-mail que a execução falhou (se o envio estiver ligado).

    Uma falha ao alertar só é registrada no log: ela não pode esconder a falha original.
    """
    if resumo["status"] != "falha" or not ENVIAR_EMAIL:
        return
    try:
        envio.enviar(montar_alerta(resumo, str(ARQUIVO_LOG), remetente=envio.GMAIL_USUARIO, destino=EMAIL_DESTINO))
        log.info("Alerta de falha enviado por e-mail.")
    except Exception as erro:
        log.error(f"Não foi possível enviar o alerta de falha: {erro}")


# ============================== Manutenção ==============================

def itens_para_reiniciar() -> list:
    """Tudo o que o pipeline GEROU. Nunca inclui dados/bruto/ nem o histórico de logs."""
    itens = [p for p in simulador.PASTA_ENTRADA.iterdir() if p.is_dir()]
    itens += [p for p in (ARQUIVO_BANCO, ARQUIVO_BANCO.with_name(ARQUIVO_BANCO.name + ".wal")) if p.exists()]
    for pasta, padrao in ((PASTA_METRICAS, "*.json"), (PASTA_INSIGHTS, "*.json"),
                          (PASTA_RELATORIOS, "*.json"), (PASTA_EMAILS, "*.html")):
        if pasta.exists():
            itens += sorted(pasta.glob(padrao))
    if envio.ARQUIVO_ENVIOS.exists():
        itens.append(envio.ARQUIVO_ENVIOS)
    return itens


def reiniciar(confirmar: bool) -> None:
    itens = itens_para_reiniciar()
    if not itens:
        log.info("Nada para apagar: o pipeline já está zerado.")
        return
    if not confirmar:
        print(f"Seriam apagados {len(itens)} itens gerados pelo pipeline (dados/bruto/ e logs/ ficam intactos):")
        for item in itens[:8]:
            print(f"  {item.relative_to(RAIZ)}")
        if len(itens) > 8:
            print(f"  ... e mais {len(itens) - 8}")
        print("Para apagar de verdade: --reiniciar --confirmar")
        return
    for item in itens:
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()
    log.info(f"Reinício: {len(itens)} itens apagados. A simulação recomeça em {simulador.PERIODO_INICIO}.")


def mostrar_status() -> None:
    carregados = set()
    if ARQUIVO_BANCO.exists():
        try:
            with duckdb.connect(str(ARQUIVO_BANCO), read_only=True) as con:
                carregados = {linha[0] for linha in con.execute("SELECT lote FROM controle_cargas").fetchall()}
        except duckdb.Error as erro:
            print(f"(não foi possível ler o banco agora: {erro})")

    marca = lambda feito: "ok" if feito else "--"
    print("Lote      ingestão  métricas  insights  e-mail")
    for mes in simulador.meses_liberados():
        print(f"{mes}   {marca(mes in carregados):8}  {marca((PASTA_METRICAS / f'{mes}.json').exists()):8}  "
              f"{marca((PASTA_INSIGHTS / f'{mes}.json').exists()):8}  {envio.situacao(mes) or '--'}")
    print(f"Próximo mês a liberar: {simulador.proximo_mes() or 'nenhum (simulação concluída)'}")
    print(f"Envio de e-mail: {'LIGADO, para ' + EMAIL_DESTINO if ENVIAR_EMAIL else 'desligado (só prévia)'}")
    print(f"Execução em andamento: {'sim' if ARQUIVO_TRAVA.exists() else 'não'}")

    if ARQUIVO_EXECUCOES.exists():
        print("\nÚltimas execuções:")
        for linha in ARQUIVO_EXECUCOES.read_text(encoding="utf-8").splitlines()[-5:]:
            e = json.loads(linha)
            lotes = ", ".join(e["lotes_processados"]) or "-"
            print(f"  {e['inicio']}  {e['status']:12}  {e['duracao_s']:>5}s  lotes: {lotes}" + (f"  | {e['erro']}" if e["erro"] else ""))


# ================================== CLI ==================================

def main() -> None:
    parser = argparse.ArgumentParser(description="Orquestra o pipeline: ingestão -> métricas -> insights -> envio")
    parser.add_argument("--simular", action="store_true", help="libera o próximo mês antes de processar")
    parser.add_argument("--status", action="store_true", help="mostra a situação de cada lote")
    parser.add_argument("--reiniciar", action="store_true", help="apaga tudo o que o pipeline gerou")
    parser.add_argument("--confirmar", action="store_true", help="confirma o --reiniciar")
    args = parser.parse_args()

    if args.status:
        mostrar_status()
        return

    configurar_logs()
    try:
        with trava():
            if args.reiniciar:
                reiniciar(args.confirmar)
                return
            resumo = executar_ciclo(args.simular)
            alertar_falha(resumo)
    except JaEmExecucao as aviso:
        log.warning(str(aviso))
        sys.exit(2)
    sys.exit(1 if resumo["status"] == "falha" else 0)


if __name__ == "__main__":
    main()
