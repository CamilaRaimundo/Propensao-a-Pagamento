"""Experimento completo: base, treino, registro no MLflow e artefato.

O MLflow guarda cada execução com parâmetros, métricas e o cartão do modelo.
Fica num SQLite local (`mlruns/mlflow.db`), sem servidor, e qualquer pessoa abre com
`mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db`.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import mlflow
import pandas as pd

from mis_credito.application.pipeline import executar
from mis_credito.domain.carteira import ParametrosDaCarteira
from mis_credito.infrastructure.gerador import gerar
from propensao.application.dataset import (
    ALVO,
    VARIAVEIS,
    Eventos,
    cortes_mensais,
    dividir_por_tempo,
    montar_base,
)
from propensao.application.monitoramento import referencia_de
from propensao.application.treino import ResultadoDoTreino, treinar
from propensao.infrastructure.artefato import CartaoDoModelo, gravar
from shared.semente import Semente

VERSAO = "1.0.0"


@dataclass(frozen=True)
class Configuracao:
    contratos: int = 8_000
    meses: int = 12
    semente: int = 20261016
    # Cortes do mês 2 ao 11: treino até o 6º corte, validação no 7º e 8º,
    # teste no 9º e 10º. O mês 12 fica de fora porque não tem 30 dias de
    # futuro para formar o alvo.
    primeiro_corte: int = 2
    ultimo_corte: int = 11
    cortes_de_treino: int = 6
    cortes_de_validacao: int = 2


def montar(config: Configuracao) -> tuple[Eventos, pd.DataFrame]:
    parametros = ParametrosDaCarteira(contratos=config.contratos, meses=config.meses)
    base_p1 = gerar(parametros, Semente(config.semente), com_falhas=True)
    gold = executar(base_p1, Path(), gravar=False).gold
    eventos = Eventos.da_gold(gold)
    cortes = cortes_mensais(eventos, config.primeiro_corte, config.ultimo_corte)
    return eventos, montar_base(eventos, cortes)


def _hash_da_base(base: pd.DataFrame) -> str:
    conteudo = pd.util.hash_pandas_object(base[[*VARIAVEIS, ALVO]], index=False).to_numpy()
    return hashlib.sha256(conteudo.tobytes()).hexdigest()


def rodar(
    config: Configuracao, pasta_modelo: Path, pasta_mlruns: Path
) -> tuple[ResultadoDoTreino, CartaoDoModelo]:
    _, base = montar(config)
    return treinar_sobre_base(base, config, pasta_modelo, pasta_mlruns)


def base_da_gold(gold: Mapping[str, pd.DataFrame], config: Configuracao) -> pd.DataFrame:
    """Base de modelagem a partir de uma camada gold já gravada pelo MIS de Recuperação de Crédito.

    É o caminho do orquestrador (Orquestração com Dagster): o modelo treina sobre o mesmo dado que o
    painel mostra, e não sobre uma base gerada à parte.
    """
    eventos = Eventos.da_gold(gold)
    cortes = cortes_mensais(eventos, config.primeiro_corte, config.ultimo_corte)
    return montar_base(eventos, cortes)


def treinar_sobre_base(
    base: pd.DataFrame, config: Configuracao, pasta_modelo: Path, pasta_mlruns: Path
) -> tuple[ResultadoDoTreino, CartaoDoModelo]:
    cortes = sorted(base["corte"].unique())
    fim_treino = pd.Timestamp(cortes[config.cortes_de_treino - 1])
    fim_validacao = pd.Timestamp(cortes[config.cortes_de_treino + config.cortes_de_validacao - 1])
    divisao = dividir_por_tempo(base, fim_treino, fim_validacao)
    resultado = treinar(divisao)

    escolhido = resultado.modelos[resultado.escolha.nome]
    cartao = gravar(
        escolhido,
        {
            "nome": f"propensao-{resultado.escolha.nome}",
            "versao": VERSAO,
            "variaveis": list(VARIAVEIS),
            "metricas_teste": asdict(resultado.teste[resultado.escolha.nome]),
            "metricas_teste_sem_acordo": asdict(
                resultado.teste_sem_acordo_em_aberto[resultado.escolha.nome]
            ),
            "referencia_de_drift": referencia_de(
                divisao.treino, escolhido.prever(divisao.treino), config.semente
            ),
            "treinado_com": {
                **asdict(config),
                "hash_da_base": _hash_da_base(base),
                "linhas_treino": len(divisao.treino),
                "linhas_validacao": len(divisao.validacao),
                "linhas_teste": len(divisao.teste),
                "fim_treino": str(fim_treino.date()),
                "fim_validacao": str(fim_validacao.date()),
                "escolha": resultado.escolha.motivo,
            },
        },
        pasta_modelo,
    )
    _registrar(resultado, cartao, config, pasta_mlruns, pasta_modelo)
    return resultado, cartao


def _registrar(
    resultado: ResultadoDoTreino,
    cartao: CartaoDoModelo,
    config: Configuracao,
    pasta_mlruns: Path,
    pasta_modelo: Path,
) -> None:
    # SQLite e nao pasta: o armazenamento em pasta do MLflow foi aposentado
    # na versao 3. O banco e um arquivo local, sem servidor.
    pasta_mlruns.mkdir(parents=True, exist_ok=True)
    mlflow.set_tracking_uri(f"sqlite:///{(pasta_mlruns / 'mlflow.db').resolve().as_posix()}")
    nome = "propensao-pagamento"
    if mlflow.get_experiment_by_name(nome) is None:
        mlflow.create_experiment(
            nome, artifact_location=(pasta_mlruns / "artefatos").resolve().as_uri()
        )
    mlflow.set_experiment(nome)
    with mlflow.start_run(run_name=f"{cartao.nome}-{cartao.versao}"):
        mlflow.log_params(asdict(config))
        mlflow.log_param("modelo_escolhido", resultado.escolha.nome)
        for nome, avaliacao in resultado.teste.items():
            metricas: dict[str, Any] = asdict(avaliacao)
            mlflow.log_metrics({f"teste_{nome}_{k}": float(v) for k, v in metricas.items()})
        mlflow.log_metric("diferenca_auc_para_regra", resultado.diferenca_para_regra[0])
        mlflow.log_artifact(str(pasta_modelo / "cartao.json"))
        mlflow.set_tag("sha256_modelo", cartao.sha256)
