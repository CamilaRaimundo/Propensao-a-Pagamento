"""Treino, comparação e escolha dos modelos.

Três candidatos, em pé de igualdade, avaliados no mesmo período de teste:

1. **Regra da operação**: taxa histórica de pagamento por faixa de atraso e
   por ter acordo em aberto. É o que uma área de cobrança monta numa planilha,
   e é a referência que o modelo precisa superar para valer a manutenção.
2. **Regressão logística**: linear, explicável pelo coeficiente.
3. **LightGBM**: árvores em gradiente, pega interação e não linearidade.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from propensao.application.dataset import ALVO, CATEGORICAS, NUMERICAS, VARIAVEIS, Divisao
from propensao.domain.metricas import Avaliacao, avaliar, intervalo_da_diferenca_de_auc
from propensao.domain.selecao import Escolha, escolher

SEMENTE = 20261016


class Modelo(Protocol):
    def prever(self, x: pd.DataFrame) -> np.ndarray: ...


@dataclass
class RegraDaOperacao:
    """Taxa de pagamento por (faixa, acordo em aberto), aprendida no treino."""

    taxas: dict[tuple[str, bool], float] = field(default_factory=dict)
    taxa_geral: float = 0.0

    def ajustar(self, x: pd.DataFrame, y: pd.Series) -> RegraDaOperacao:
        tabela = (
            pd.DataFrame(
                {
                    "faixa": x["faixa_de_atraso"].astype(str).to_numpy(),
                    "em_aberto": (x["parcelas_em_aberto"] > 0).to_numpy(),
                    "y": y.to_numpy(),
                }
            )
            .groupby(["faixa", "em_aberto"])["y"]
            .mean()
        )
        self.taxas = {
            (str(faixa), bool(aberto)): float(taxa)
            for faixa, aberto, taxa in zip(
                tabela.index.get_level_values(0),
                tabela.index.get_level_values(1),
                tabela.to_numpy(),
                strict=True,
            )
        }
        self.taxa_geral = float(y.mean())
        return self

    def prever(self, x: pd.DataFrame) -> np.ndarray:
        chaves = zip(x["faixa_de_atraso"], x["parcelas_em_aberto"] > 0, strict=True)
        return np.array([self.taxas.get(k, self.taxa_geral) for k in chaves])


@dataclass
class Logistica:
    pipeline: Pipeline

    @classmethod
    def ajustar(cls, x: pd.DataFrame, y: pd.Series) -> Logistica:
        # O pré-processamento é ajustado só no treino, dentro do pipeline.
        # Padronizar a base inteira antes de dividir vaza a média do teste.
        preparo = ColumnTransformer(
            [
                ("num", StandardScaler(), list(NUMERICAS)),
                ("cat", OneHotEncoder(handle_unknown="ignore"), list(CATEGORICAS)),
            ]
        )
        pipeline = Pipeline(
            [("preparo", preparo), ("modelo", LogisticRegression(max_iter=2000, C=1.0))]
        )
        pipeline.fit(x[list(VARIAVEIS)], y)
        return cls(pipeline)

    def prever(self, x: pd.DataFrame) -> np.ndarray:
        return np.asarray(self.pipeline.predict_proba(x[list(VARIAVEIS)])[:, 1])


def _para_lightgbm(x: pd.DataFrame, categorias: Mapping[str, list[str]]) -> pd.DataFrame:
    saida = x[list(VARIAVEIS)].copy()
    for coluna in CATEGORICAS:
        saida[coluna] = pd.Categorical(saida[coluna], categories=categorias[coluna])
    return saida


@dataclass
class GradienteLightGBM:
    modelo: lgb.LGBMClassifier
    categorias: dict[str, list[str]]

    @classmethod
    def ajustar(
        cls, x: pd.DataFrame, y: pd.Series, x_val: pd.DataFrame, y_val: pd.Series
    ) -> GradienteLightGBM:
        categorias = {c: sorted(x[c].astype(str).unique()) for c in CATEGORICAS}
        modelo = lgb.LGBMClassifier(
            n_estimators=600,
            learning_rate=0.03,
            num_leaves=15,
            min_child_samples=80,
            subsample=0.8,
            subsample_freq=1,
            colsample_bytree=0.8,
            reg_lambda=1.0,
            random_state=SEMENTE,
            deterministic=True,
            force_row_wise=True,
            verbose=-1,
        )
        # Parada antecipada pela validação, que é um período posterior ao
        # treino: o número de árvores é escolhido sem tocar no teste.
        modelo.fit(
            _para_lightgbm(x, categorias),
            y,
            eval_X=(_para_lightgbm(x_val, categorias),),
            eval_y=(y_val,),
            eval_metric="auc",
            callbacks=[lgb.early_stopping(50, verbose=False)],
        )
        return cls(modelo, categorias)

    def prever(self, x: pd.DataFrame) -> np.ndarray:
        probabilidades = np.asarray(self.modelo.predict_proba(_para_lightgbm(x, self.categorias)))
        return probabilidades[:, 1]

    def contribuicoes(self, x: pd.DataFrame) -> pd.DataFrame:
        """Contribuição de cada variável para cada linha, em log-odds (SHAP do próprio LightGBM)."""
        valores = self.modelo.predict(_para_lightgbm(x, self.categorias), pred_contrib=True)
        return pd.DataFrame(np.asarray(valores)[:, :-1], columns=list(VARIAVEIS), index=x.index)


@dataclass(frozen=True)
class ResultadoDoTreino:
    modelos: dict[str, Modelo]
    validacao: dict[str, Avaliacao]
    teste: dict[str, Avaliacao]
    teste_sem_acordo_em_aberto: dict[str, Avaliacao]
    escolha: Escolha
    diferenca_para_regra: tuple[float, float, float]
    importancia: dict[str, float]
    taxa_por_corte_no_teste: dict[str, float]


def treinar(divisao: Divisao) -> ResultadoDoTreino:
    xt, yt = divisao.treino, divisao.treino[ALVO]
    xv, yv = divisao.validacao, divisao.validacao[ALVO]
    xs, ys = divisao.teste, divisao.teste[ALVO]

    modelos: dict[str, Modelo] = {
        "regra_da_operacao": RegraDaOperacao().ajustar(xt, yt),
        "logistica": Logistica.ajustar(xt, yt),
        "lightgbm": GradienteLightGBM.ajustar(xt, yt, xv, yv),
    }
    validacao = {nome: avaliar(yv, m.prever(xv)) for nome, m in modelos.items()}
    # A escolha é feita na validação. O teste só é olhado depois, uma vez,
    # para dizer quanto o modelo escolhido vale.
    escolha = escolher(validacao)
    teste = {nome: avaliar(ys, m.prever(xs)) for nome, m in modelos.items()}
    # O subgrupo que a média esconde: contrato sem acordo em andamento. É onde
    # a operação precisa decidir quem procurar para negociar do zero, e onde
    # a parcela a vencer não ajuda a prever nada.
    frios = xs["parcelas_em_aberto"] == 0
    teste_frio = {nome: avaliar(ys[frios], m.prever(xs[frios])) for nome, m in modelos.items()}
    diferenca = intervalo_da_diferenca_de_auc(
        ys, modelos[escolha.nome].prever(xs), modelos["regra_da_operacao"].prever(xs)
    )

    importancia: dict[str, float] = {}
    gbm = modelos["lightgbm"]
    if isinstance(gbm, GradienteLightGBM):
        amostra = xs.sample(min(len(xs), 5000), random_state=SEMENTE)
        media = gbm.contribuicoes(amostra).abs().mean()
        normalizada = (media / media.sum()).sort_values(ascending=False)
        importancia = {str(k): float(v) for k, v in normalizada.items()}

    taxa = divisao.teste.groupby("corte")[ALVO].mean()
    return ResultadoDoTreino(
        modelos=modelos,
        validacao=validacao,
        teste=teste,
        teste_sem_acordo_em_aberto=teste_frio,
        escolha=escolha,
        diferenca_para_regra=diferenca,
        importancia=importancia,
        taxa_por_corte_no_teste={
            str(pd.Timestamp(str(k)).date()): float(v) for k, v in taxa.items()
        },
    )
