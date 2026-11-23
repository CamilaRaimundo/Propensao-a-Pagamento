"""Métricas de avaliação de um modelo de propensão.

Cada uma responde uma pergunta diferente, e nenhuma sozinha basta:

* AUC e Gini: o modelo **ordena** bem quem paga acima de quem não paga?
* KS: qual a maior separação entre as duas distribuições de score?
* Brier e ECE: a probabilidade que o modelo dá **é** a probabilidade real?
  Importa quando o número é usado como número (previsão de caixa), e não só
  como ordem.
* Captura no topo: acionando só uma fração da carteira, quanto dos pagadores
  a operação alcança? É a métrica que o gestor entende.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray
from sklearn.metrics import roc_auc_score


def _vetores(y: ArrayLike, p: ArrayLike) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    rotulos = np.asarray(y, dtype=float)
    scores = np.asarray(p, dtype=float)
    if rotulos.shape != scores.shape or rotulos.ndim != 1:
        raise ValueError("rótulo e score precisam ser vetores do mesmo tamanho")
    if not np.isin(rotulos, (0.0, 1.0)).all():
        raise ValueError("rótulo precisa ser 0 ou 1")
    return rotulos, scores


def auc(y: ArrayLike, p: ArrayLike) -> float:
    rotulos, scores = _vetores(y, p)
    return float(roc_auc_score(rotulos, scores))


def gini(y: ArrayLike, p: ArrayLike) -> float:
    """Gini = 2 x AUC - 1. É a forma como a área de crédito fala de AUC."""
    return 2.0 * auc(y, p) - 1.0


def ks(y: ArrayLike, p: ArrayLike) -> float:
    """Maior distância entre as distribuições acumuladas dos dois grupos."""
    rotulos, scores = _vetores(y, p)
    ordem = np.argsort(scores)
    rotulos = rotulos[ordem]
    positivos = np.cumsum(rotulos) / rotulos.sum()
    negativos = np.cumsum(1 - rotulos) / (1 - rotulos).sum()
    return float(np.max(np.abs(positivos - negativos)))


def brier(y: ArrayLike, p: ArrayLike) -> float:
    rotulos, scores = _vetores(y, p)
    return float(np.mean((scores - rotulos) ** 2))


def ece(y: ArrayLike, p: ArrayLike, faixas: int = 10) -> float:
    """Erro de calibração esperado, com faixas de mesmo tamanho (quantis).

    Quantil e não largura fixa: com score concentrado em valores baixos, a
    faixa fixa deixaria quase todo mundo em uma ou duas faixas.
    """
    rotulos, scores = _vetores(y, p)
    cortes = np.unique(np.quantile(scores, np.linspace(0, 1, faixas + 1)))
    grupos = np.clip(np.searchsorted(cortes, scores, side="right") - 1, 0, len(cortes) - 2)
    erro = 0.0
    for grupo in np.unique(grupos):
        dentro = grupos == grupo
        erro += dentro.mean() * abs(scores[dentro].mean() - rotulos[dentro].mean())
    return float(erro)


def captura_no_topo(y: ArrayLike, p: ArrayLike, fracao: float) -> float:
    """Fração dos pagadores que está entre os `fracao` de maior score."""
    if not 0 < fracao <= 1:
        raise ValueError("fração precisa ficar entre 0 e 1")
    rotulos, scores = _vetores(y, p)
    if rotulos.sum() == 0:
        raise ValueError("não há nenhum positivo para capturar")
    quantidade = max(round(len(scores) * fracao), 1)
    # Ordenação estável com desempate pelo índice: o resultado não depende
    # da ordem em que as linhas chegaram quando há score repetido.
    topo = np.lexsort((np.arange(len(scores)), -scores))[:quantidade]
    return float(rotulos[topo].sum() / rotulos.sum())


@dataclass(frozen=True)
class Avaliacao:
    auc: float
    gini: float
    ks: float
    brier: float
    ece: float
    captura_30: float
    taxa_base: float

    @property
    def lift_30(self) -> float:
        """Quantas vezes o topo 30% captura mais que acionar ao acaso."""
        return self.captura_30 / 0.30


def avaliar(y: ArrayLike, p: ArrayLike) -> Avaliacao:
    rotulos, scores = _vetores(y, p)
    return Avaliacao(
        auc=auc(rotulos, scores),
        gini=gini(rotulos, scores),
        ks=ks(rotulos, scores),
        brier=brier(rotulos, scores),
        ece=ece(rotulos, scores),
        captura_30=captura_no_topo(rotulos, scores, 0.30),
        taxa_base=float(rotulos.mean()),
    )


def intervalo_da_diferenca_de_auc(
    y: ArrayLike,
    p_modelo: ArrayLike,
    p_referencia: ArrayLike,
    *,
    repeticoes: int = 300,
    semente: int = 20261016,
) -> tuple[float, float, float]:
    """Diferença de AUC (modelo menos referência) com intervalo de 95% por bootstrap.

    Comparar dois AUCs sem intervalo é comparar dois sorteios. O bootstrap
    reamostra as mesmas linhas para os dois modelos, então a variação que
    sobra é a da diferença, e não a de cada um separado.
    """
    rotulos, a = _vetores(y, p_modelo)
    _, b = _vetores(y, p_referencia)
    rng = np.random.default_rng(semente)
    diferencas = []
    n = len(rotulos)
    for _ in range(repeticoes):
        indice = rng.integers(0, n, size=n)
        amostra = rotulos[indice]
        if amostra.min() == amostra.max():
            continue
        diferencas.append(roc_auc_score(amostra, a[indice]) - roc_auc_score(amostra, b[indice]))
    valores = np.asarray(diferencas)
    pontual = auc(rotulos, a) - auc(rotulos, b)
    return float(pontual), float(np.quantile(valores, 0.025)), float(np.quantile(valores, 0.975))
