"""Relatório de drift entre a referência do treino e um lote novo."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from propensao.application.dataset import CATEGORICAS, NUMERICAS
from propensao.domain.drift import Situacao, classificar, psi_categorico, psi_numerico

TAMANHO_DA_REFERENCIA = 5000


def referencia_de(base: pd.DataFrame, scores: np.ndarray, semente: int) -> dict[str, Any]:
    """Amostra do treino guardada no cartão do modelo para comparar depois.

    Guarda só as variáveis do modelo, sem identificador de contrato.
    """
    amostra = base.assign(score=scores).sample(
        min(len(base), TAMANHO_DA_REFERENCIA), random_state=semente
    )
    return {
        "numericas": {c: amostra[c].round(4).tolist() for c in (*NUMERICAS, "score")},
        "categoricas": {c: amostra[c].astype(str).tolist() for c in CATEGORICAS},
    }


@dataclass(frozen=True)
class LinhaDeDrift:
    variavel: str
    psi: float
    situacao: Situacao


def relatorio(
    referencia: Mapping[str, Any], atual: pd.DataFrame, scores: np.ndarray
) -> list[LinhaDeDrift]:
    linhas = []
    atual = atual.assign(score=scores)
    for coluna, valores in referencia["numericas"].items():
        valor = psi_numerico(valores, atual[coluna].to_numpy(dtype=float))
        linhas.append(LinhaDeDrift(coluna, valor, classificar(valor)))
    for coluna, valores in referencia["categoricas"].items():
        valor = psi_categorico(valores, atual[coluna].astype(str).to_numpy())
        linhas.append(LinhaDeDrift(coluna, valor, classificar(valor)))
    return sorted(linhas, key=lambda linha: -linha.psi)
