"""Gravação e leitura do modelo com conferência de integridade.

O modelo é gravado com joblib, que usa pickle. Carregar pickle de origem
desconhecida executa código arbitrário (é a primeira coisa que a OWASP fala
sobre desserialização insegura). Por isso o artefato vai junto com um cartão
que tem o SHA-256 do arquivo, e a leitura recusa qualquer arquivo cujo hash
não bata. Quem troca o modelo precisa trocar o cartão também, e o cartão é
versionado e revisado.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import joblib


class ArtefatoAdulterado(RuntimeError):
    """O hash do arquivo do modelo não bate com o do cartão."""


@dataclass(frozen=True)
class CartaoDoModelo:
    """Model card: o que o modelo é, para que serve e para que não serve."""

    nome: str
    versao: str
    sha256: str
    variaveis: list[str]
    metricas_teste: dict[str, float]
    metricas_teste_sem_acordo: dict[str, float]
    referencia_de_drift: dict[str, Any]
    treinado_com: dict[str, Any]
    uso_pretendido: str = (
        "Ordenar a fila de acionamento de uma operação de cobrança: quem tem mais "
        "chance de pagar nos próximos 30 dias é procurado primeiro."
    )
    uso_proibido: list[str] = field(
        default_factory=lambda: [
            "Concessão ou recusa de crédito.",
            "Definição de desconto individual sem revisão humana.",
            "Qualquer decisão automatizada sobre a pessoa sem direito de revisão (LGPD, art. 20).",
        ]
    )
    limites: list[str] = field(
        default_factory=lambda: [
            "Treinado com dados simulados do MIS de Recuperação de Crédito; o desempenho em carteira real será menor.",
            "O sinal mais forte é o acordo em andamento. Sem ele, o AUC cai para perto de 0,6.",
            "Não há variável sensível na base, então equidade entre grupos não foi medida.",
        ]
    )


def _hash(caminho: Path) -> str:
    digest = hashlib.sha256()
    with caminho.open("rb") as arquivo:
        for bloco in iter(lambda: arquivo.read(1 << 16), b""):
            digest.update(bloco)
    return digest.hexdigest()


def gravar(modelo: object, cartao_sem_hash: dict[str, Any], pasta: Path) -> CartaoDoModelo:
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "modelo.joblib"
    joblib.dump(modelo, arquivo)
    cartao = CartaoDoModelo(sha256=_hash(arquivo), **cartao_sem_hash)
    (pasta / "cartao.json").write_text(
        json.dumps(asdict(cartao), ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return cartao


def ler_cartao(pasta: Path) -> CartaoDoModelo:
    dados = json.loads((pasta / "cartao.json").read_text(encoding="utf-8"))
    return CartaoDoModelo(**dados)


def carregar(pasta: Path) -> tuple[Any, CartaoDoModelo]:
    """Carrega o modelo só depois de conferir o hash contra o cartão."""
    cartao = ler_cartao(pasta)
    arquivo = pasta / "modelo.joblib"
    if _hash(arquivo) != cartao.sha256:
        raise ArtefatoAdulterado(f"hash de {arquivo.name} não confere com o cartão")
    return joblib.load(arquivo), cartao
