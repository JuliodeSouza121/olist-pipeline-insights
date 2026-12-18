"""Testes das garantias do orquestrador: novas tentativas e trava contra execução dupla."""
import os
import time

import pytest

from src.pipeline import orquestrador
from src.pipeline.orquestrador import ErroDefinitivo, JaEmExecucao, com_tentativas, trava


@pytest.fixture(autouse=True)
def sem_espera(monkeypatch):
    """Os testes não precisam esperar os 2s/4s entre tentativas."""
    monkeypatch.setattr(orquestrador.time, "sleep", lambda segundos: None)


class FalhaAte:
    """Função que falha nas N primeiras chamadas e depois funciona."""
    def __init__(self, falhas, erro=OSError("banco ocupado")):
        self.falhas, self.erro, self.chamadas = falhas, erro, 0

    def __call__(self):
        self.chamadas += 1
        if self.chamadas <= self.falhas:
            raise self.erro
        return "ok"


# ---------------- novas tentativas ----------------

def test_falha_passageira_e_repetida_ate_funcionar():
    funcao = FalhaAte(falhas=2)
    assert com_tentativas("teste", funcao) == "ok"
    assert funcao.chamadas == 3


def test_falha_definitiva_nao_e_repetida():
    funcao = FalhaAte(falhas=5, erro=ErroDefinitivo("lote inválido"))
    with pytest.raises(ErroDefinitivo):
        com_tentativas("teste", funcao)
    assert funcao.chamadas == 1


def test_desiste_depois_do_limite_de_tentativas():
    funcao = FalhaAte(falhas=10)
    with pytest.raises(OSError):
        com_tentativas("teste", funcao)
    assert funcao.chamadas == orquestrador.TENTATIVAS


# ---------------- trava ----------------

@pytest.fixture
def trava_temporaria(tmp_path, monkeypatch):
    """Usa uma pasta temporária, para não interferir numa execução real."""
    monkeypatch.setattr(orquestrador, "PASTA_ESTADO", tmp_path)
    monkeypatch.setattr(orquestrador, "ARQUIVO_TRAVA", tmp_path / "orquestrador.lock")
    return tmp_path / "orquestrador.lock"


def test_segunda_execucao_e_barrada(trava_temporaria):
    with trava():
        with pytest.raises(JaEmExecucao):
            with trava():
                pass


def test_trava_e_liberada_ao_terminar_mesmo_com_erro(trava_temporaria):
    with pytest.raises(RuntimeError):
        with trava():
            raise RuntimeError("falhou no meio")
    assert not trava_temporaria.exists()
    with trava():  # consegue travar de novo
        pass


RESUMO_FALHA = {"inicio": "2026-12-19T08:00:00", "status": "falha", "erro": "Lote 2017-06 rejeitado",
                "lotes_processados": [], "duracao_s": 0.4}


@pytest.fixture
def alertas(monkeypatch):
    """Captura os alertas em vez de mandar e-mail."""
    enviados = []
    monkeypatch.setattr(orquestrador, "ENVIAR_EMAIL", True)
    monkeypatch.setattr(orquestrador.envio, "enviar", enviados.append)
    return enviados


def test_falha_gera_alerta_por_email(alertas):
    orquestrador.alertar_falha(RESUMO_FALHA)
    assert len(alertas) == 1
    assert "FALHA" in alertas[0]["Subject"] and "Lote 2017-06 rejeitado" in alertas[0].get_content()


def test_sucesso_nao_gera_alerta(alertas):
    orquestrador.alertar_falha({**RESUMO_FALHA, "status": "sucesso"})
    assert alertas == []


def test_sem_envio_ligado_nao_gera_alerta(alertas, monkeypatch):
    monkeypatch.setattr(orquestrador, "ENVIAR_EMAIL", False)
    orquestrador.alertar_falha(RESUMO_FALHA)
    assert alertas == []


def test_erro_ao_alertar_nao_derruba_o_programa(monkeypatch):
    monkeypatch.setattr(orquestrador, "ENVIAR_EMAIL", True)
    def gmail_fora_do_ar(mensagem):
        raise OSError("sem internet")
    monkeypatch.setattr(orquestrador.envio, "enviar", gmail_fora_do_ar)
    orquestrador.alertar_falha(RESUMO_FALHA)  # não levanta exceção: só registra no log


def test_trava_esquecida_e_antiga_e_descartada(trava_temporaria):
    trava_temporaria.write_text("pid 999, execução que morreu", encoding="utf-8")
    duas_horas_atras = time.time() - 2 * 3600
    os.utime(trava_temporaria, (duas_horas_atras, duas_horas_atras))
    with trava():  # não fica bloqueado para sempre
        pass
