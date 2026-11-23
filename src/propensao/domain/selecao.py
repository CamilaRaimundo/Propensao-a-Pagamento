"""Regra de escolha do modelo.

Escolher pelo maior AUC parece óbvio e é um erro quando a probabilidade vai
ser usada como número. A regra aqui: entre os candidatos cuja calibração
(ECE) está até o dobro da melhor, fica o de maior Gini.

A previsão constante, que sempre devolve a taxa média, tem ECE perto de zero
por construção e seria escolhida por um critério só de calibração, sem
ordenar nada. Por isso a regra exige Gini mínimo antes de olhar a calibração.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from propensao.domain.metricas import Avaliacao

GINI_MINIMO = 0.05
FOLGA_DE_CALIBRACAO = 2.0


class NenhumCandidatoValido(ValueError):
    """Nenhum candidato ordena melhor que o acaso."""


@dataclass(frozen=True)
class Escolha:
    nome: str
    motivo: str


def escolher(avaliacoes: Mapping[str, Avaliacao]) -> Escolha:
    validos = {nome: a for nome, a in avaliacoes.items() if a.gini >= GINI_MINIMO}
    if not validos:
        raise NenhumCandidatoValido("nenhum candidato passou do Gini mínimo")

    melhor_ece = min(a.ece for a in validos.values())
    teto = max(melhor_ece * FOLGA_DE_CALIBRACAO, 0.005)
    calibrados = {nome: a for nome, a in validos.items() if a.ece <= teto}
    nome = max(calibrados, key=lambda n: (calibrados[n].gini, n))
    descartados = sorted(set(validos) - set(calibrados))
    motivo = f"maior Gini entre os candidatos com ECE até {teto:.4f}"
    if descartados:
        motivo += f"; fora por calibração: {', '.join(descartados)}"
    return Escolha(nome=nome, motivo=motivo)
