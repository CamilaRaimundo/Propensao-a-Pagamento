"""Monitoramento de drift pelo PSI (Population Stability Index).

O modelo aprendeu com uma carteira. Se a carteira que chega muda (mais
contrato velho, outro produto), o score perde o sentido sem dar erro nenhum.
O PSI compara a distribuição de cada variável na produção com a do treino.

Faixas de leitura usadas pela área de crédito:

* abaixo de 0,10: estável;
* de 0,10 a 0,25: atenção, investigar;
* acima de 0,25: mudança relevante, retreinar ou revisar.
"""

from __future__ import annotations

from enum import StrEnum

import numpy as np
from numpy.typing import ArrayLike

# Proporção mínima por faixa. Sem ela, faixa vazia em um dos lados dá log de
# zero e o PSI vira infinito, que não informa nada.
PISO = 1e-4


class Situacao(StrEnum):
    estavel = "estável"
    atencao = "atenção"
    alerta = "alerta"


def classificar(valor: float) -> Situacao:
    if valor < 0.10:
        return Situacao.estavel
    if valor < 0.25:
        return Situacao.atencao
    return Situacao.alerta


def psi_numerico(referencia: ArrayLike, atual: ArrayLike, faixas: int = 10) -> float:
    """PSI de variável numérica, com faixas pelos quantis da referência."""
    ref = np.asarray(referencia, dtype=float)
    atu = np.asarray(atual, dtype=float)
    ref, atu = ref[~np.isnan(ref)], atu[~np.isnan(atu)]
    if len(ref) == 0 or len(atu) == 0:
        raise ValueError("as duas amostras precisam ter valor")
    cortes = np.unique(np.quantile(ref, np.linspace(0, 1, faixas + 1)))
    if len(cortes) < 2:
        return 0.0 if np.allclose(atu, cortes[0]) else float("inf")
    cortes[0], cortes[-1] = -np.inf, np.inf
    p = np.histogram(ref, cortes)[0] / len(ref)
    q = np.histogram(atu, cortes)[0] / len(atu)
    return _psi(p, q)


def psi_categorico(referencia: ArrayLike, atual: ArrayLike) -> float:
    """PSI de variável categórica. Categoria nova na produção conta como faixa."""
    ref = np.asarray(referencia, dtype=object)
    atu = np.asarray(atual, dtype=object)
    categorias = sorted(set(ref.tolist()) | set(atu.tolist()), key=str)
    p = np.array([(ref == c).mean() for c in categorias])
    q = np.array([(atu == c).mean() for c in categorias])
    return _psi(p, q)


def _psi(p: np.ndarray, q: np.ndarray) -> float:
    p = np.clip(p, PISO, None)
    q = np.clip(q, PISO, None)
    return float(np.sum((q - p) * np.log(q / p)))
