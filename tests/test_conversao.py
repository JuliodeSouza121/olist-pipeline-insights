"""Testes dos tratamentos dos arquivos convertidos para .xlsx (CEP e valores em texto)."""
import pandas as pd

from src.pipeline.ingestao import converter


def test_cep_recupera_zero_a_esquerda():
    df = pd.DataFrame({"cep": ["9790", "9790.0", "14409"]}, dtype=str)
    convertido, _ = converter(df, "t", ceps=["cep"])
    assert convertido["cep"].tolist() == ["09790", "09790", "14409"]


def test_valor_em_texto_vira_numero():
    df = pd.DataFrame({"price": ["58.90", "239.9"]}, dtype=str)
    convertido, falhas = converter(df, "t", decimais=["price"])
    assert convertido["price"].tolist() == [58.90, 239.90]
    assert falhas == {"t.price": 0}


def test_valor_invalido_e_contado_como_falha():
    df = pd.DataFrame({"price": ["58.90", "abc", None]}, dtype=str)
    _, falhas = converter(df, "t", decimais=["price"])
    assert falhas == {"t.price": 1}  # vazio não é falha, só o texto que não converte


def test_inteiro_com_casa_decimal_e_falha():
    df = pd.DataFrame({"qtd": ["1", "2.0", "1.5"]}, dtype=str)
    convertido, falhas = converter(df, "t", inteiros=["qtd"])
    assert falhas == {"t.qtd": 1}
    assert convertido["qtd"].tolist()[:2] == [1, 2]
