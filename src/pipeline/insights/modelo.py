"""O formato de um insight: igual para qualquer modo (regras, Ollama ou Claude)."""
from dataclasses import dataclass, field

POSITIVO = "positivo"
NEGATIVO = "negativo"
NEUTRO = "neutro"

ALTA, MEDIA, BAIXA = 1, 2, 3  # prioridade: o e-mail destaca os de prioridade ALTA


@dataclass
class Insight:
    pergunta: str      # chave da pergunta de origem (ex.: "historico_faturamento")
    titulo: str        # frase curta, que se entende sozinha
    texto: str         # explicação com os números
    sinal: str         # POSITIVO, NEGATIVO ou NEUTRO
    prioridade: int    # ALTA, MEDIA ou BAIXA
    evidencias: dict = field(default_factory=dict)  # números usados: de onde veio a frase
