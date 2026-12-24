"""Montagem da base de modelagem no ponto do tempo.

Cada linha é um contrato numa data de corte. As variáveis usam **só** o que
aconteceu antes do corte, e o alvo é o que acontece nos 30 dias depois.

Essa é a regra que mais derruba modelo de cobrança na prática. O status final
do acordo ("pago", "quebrado"), por exemplo, está na base e prevê o pagamento
quase perfeitamente, porque foi escrito **depois** dele. Um modelo treinado
com essa coluna tem AUC lindo no notebook e não funciona no dia seguinte.
Aqui ela nunca entra, e um teste prova que cortar a base no corte não muda
nenhuma variável.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd

JANELA_DO_ALVO_DIAS = 30
SEM_HISTORICO_DIAS = 999

NUMERICAS: tuple[str, ...] = (
    "dias_de_atraso_no_corte",
    "saldo",
    "acionamentos_30d",
    "acionamentos_90d",
    "cpc_90d",
    "promessas_90d",
    "dias_desde_ultimo_contato",
    "acordos_antes",
    "pagamentos_90d",
    "dias_desde_ultimo_pagamento",
    "parcelas_em_aberto",
)
CATEGORICAS: tuple[str, ...] = ("produto", "faixa_de_atraso", "canal_mais_usado")
VARIAVEIS: tuple[str, ...] = NUMERICAS + CATEGORICAS
ALVO = "pagou_em_30d"


@dataclass(frozen=True)
class Eventos:
    """As quatro tabelas da gold do MIS de Recuperação de Crédito que o modelo usa, já com datas tipadas."""

    contratos: pd.DataFrame
    acionamentos: pd.DataFrame
    acordos: pd.DataFrame
    pagamentos: pd.DataFrame
    inicio: pd.Timestamp

    @classmethod
    def da_gold(cls, gold: Mapping[str, pd.DataFrame]) -> Eventos:
        acionamentos = gold["fato_acionamento"].assign(
            data_hora=lambda d: pd.to_datetime(d["data_hora"])
        )
        acordos = gold["fato_acordo"].assign(data_acordo=lambda d: pd.to_datetime(d["data_acordo"]))
        pagamentos = gold["fato_pagamento"].assign(
            data_pagamento=lambda d: pd.to_datetime(d["data_pagamento"])
        )
        return cls(
            contratos=gold["dim_contrato"][
                ["id_contrato", "produto", "faixa_de_atraso", "dias_de_atraso", "saldo"]
            ].copy(),
            acionamentos=acionamentos[["id_contrato", "data_hora", "canal", "resultado"]],
            acordos=acordos[["id_contrato", "data_acordo", "parcelas"]],
            pagamentos=pagamentos[["id_contrato", "data_pagamento"]],
            inicio=acionamentos["data_hora"].min().normalize(),
        )

    def ate(self, corte: pd.Timestamp) -> Eventos:
        """Os mesmos eventos, cortados no instante do corte. Usado pelo teste de vazamento."""
        return Eventos(
            contratos=self.contratos,
            acionamentos=self.acionamentos[self.acionamentos["data_hora"] < corte],
            acordos=self.acordos[self.acordos["data_acordo"] < corte],
            pagamentos=self.pagamentos[self.pagamentos["data_pagamento"] < corte],
            inicio=self.inicio,
        )


def _dias_desde(ultima: pd.Series, corte: pd.Timestamp) -> pd.Series:
    dias = pd.Series((corte - ultima).dt.days, index=ultima.index, dtype=float)
    return dias.fillna(SEM_HISTORICO_DIAS).clip(upper=SEM_HISTORICO_DIAS)


def _canal_mais_frequente(canais: pd.Series) -> str:
    # Empate resolvido pela ordem alfabética, para o resultado não depender
    # da ordem das linhas.
    contagem = canais.value_counts().sort_index()
    return str(contagem.index[int(np.argmax(contagem.to_numpy()))])


def variaveis_no_corte(eventos: Eventos, corte: pd.Timestamp) -> pd.DataFrame:
    """Uma linha por contrato, com as variáveis vistas no instante do corte."""
    base = eventos.contratos.set_index("id_contrato")
    dias_corridos = (corte - eventos.inicio).days
    saida = pd.DataFrame(index=base.index)
    saida["produto"] = base["produto"]
    saida["faixa_de_atraso"] = base["faixa_de_atraso"]
    saida["saldo"] = base["saldo"].astype(float)
    saida["dias_de_atraso_no_corte"] = (base["dias_de_atraso"] + dias_corridos).astype(float)

    ac = eventos.acionamentos[eventos.acionamentos["data_hora"] < corte]
    recentes_90 = ac[ac["data_hora"] >= corte - pd.Timedelta(days=90)]
    recentes_30 = ac[ac["data_hora"] >= corte - pd.Timedelta(days=30)]
    saida["acionamentos_30d"] = recentes_30.groupby("id_contrato").size()
    saida["acionamentos_90d"] = recentes_90.groupby("id_contrato").size()
    saida["cpc_90d"] = (
        recentes_90[recentes_90["resultado"].isin(["CPC", "promessa"])]
        .groupby("id_contrato")
        .size()
    )
    saida["promessas_90d"] = (
        recentes_90[recentes_90["resultado"] == "promessa"].groupby("id_contrato").size()
    )
    contatos = ac[ac["resultado"] != "sem contato"]
    saida["dias_desde_ultimo_contato"] = _dias_desde(
        contatos.groupby("id_contrato")["data_hora"].max().reindex(saida.index), corte
    )
    saida["canal_mais_usado"] = (
        recentes_90.groupby("id_contrato")["canal"]
        .agg(_canal_mais_frequente)
        .reindex(saida.index)
        .fillna("nenhum")
    )

    acordos = eventos.acordos[eventos.acordos["data_acordo"] < corte]
    pagamentos = eventos.pagamentos[eventos.pagamentos["data_pagamento"] < corte]
    saida["acordos_antes"] = acordos.groupby("id_contrato").size()
    saida["pagamentos_90d"] = (
        pagamentos[pagamentos["data_pagamento"] >= corte - pd.Timedelta(days=90)]
        .groupby("id_contrato")
        .size()
    )
    saida["dias_desde_ultimo_pagamento"] = _dias_desde(
        pagamentos.groupby("id_contrato")["data_pagamento"].max().reindex(saida.index), corte
    )
    # Parcelas que faltam no acordo mais recente, contando só o que foi pago
    # antes do corte. É o sinal mais forte do modelo, e é legítimo: no dia do
    # corte, a operação sabe quantas parcelas faltam.
    ultimo = (
        acordos.sort_values("data_acordo").groupby("id_contrato").tail(1).set_index("id_contrato")
    )
    pagas = (
        pagamentos.merge(ultimo[["data_acordo"]].reset_index(), on="id_contrato", how="inner")
        .query("data_pagamento >= data_acordo")
        .groupby("id_contrato")
        .size()
    )
    em_aberto = (ultimo["parcelas"] - pagas.reindex(ultimo.index).fillna(0)).clip(lower=0)
    saida["parcelas_em_aberto"] = em_aberto

    contagens = [
        "acionamentos_30d",
        "acionamentos_90d",
        "cpc_90d",
        "promessas_90d",
        "acordos_antes",
        "pagamentos_90d",
        "parcelas_em_aberto",
    ]
    saida[contagens] = saida[contagens].fillna(0).astype(float)
    return saida[list(VARIAVEIS)]


def alvo_no_corte(eventos: Eventos, corte: pd.Timestamp) -> pd.Series:
    fim = corte + pd.Timedelta(days=JANELA_DO_ALVO_DIAS)
    janela = eventos.pagamentos[
        (eventos.pagamentos["data_pagamento"] >= corte)
        & (eventos.pagamentos["data_pagamento"] < fim)
    ]
    pagaram = set(janela["id_contrato"])
    ids = eventos.contratos["id_contrato"]
    return pd.Series(ids.isin(pagaram).astype(int).to_numpy(), index=ids.to_numpy(), name=ALVO)


def montar_base(eventos: Eventos, cortes: Sequence[pd.Timestamp]) -> pd.DataFrame:
    partes = []
    for corte in cortes:
        x = variaveis_no_corte(eventos, corte)
        x[ALVO] = alvo_no_corte(eventos, corte).reindex(x.index).to_numpy()
        x["corte"] = corte
        partes.append(x.reset_index())
    return pd.concat(partes, ignore_index=True)


def cortes_mensais(eventos: Eventos, primeiro_mes: int, ultimo_mes: int) -> list[pd.Timestamp]:
    """Cortes no primeiro dia de cada mês, contando a partir do início da base."""
    return [eventos.inicio + pd.DateOffset(months=m) for m in range(primeiro_mes, ultimo_mes + 1)]


@dataclass(frozen=True)
class Divisao:
    treino: pd.DataFrame
    validacao: pd.DataFrame
    teste: pd.DataFrame


def dividir_por_tempo(
    base: pd.DataFrame, fim_treino: pd.Timestamp, fim_validacao: pd.Timestamp
) -> Divisao:
    """Divisão pelo tempo, nunca aleatória.

    Com divisão aleatória, o mesmo contrato aparece no treino e no teste em
    meses vizinhos, e o modelo é avaliado sobre o que ele já viu. O AUC sai
    otimista e não diz nada sobre o mês que vem.
    """
    treino = base[base["corte"] <= fim_treino]
    validacao = base[(base["corte"] > fim_treino) & (base["corte"] <= fim_validacao)]
    teste = base[base["corte"] > fim_validacao]
    if min(len(treino), len(validacao), len(teste)) == 0:
        raise ValueError("algum período da divisão ficou vazio")
    return Divisao(treino, validacao, teste)


def proporcao_positiva(base: pd.DataFrame) -> float:
    return float(np.mean(base[ALVO]))
