"""Contrato de entrada e saída da API.

Validação por lista de permissões: cada campo tem tipo, domínio e faixa, e
campo que não está no contrato é recusado (`extra="forbid"`). O cliente não
manda nada que o modelo não precise, e por isso o contrato não tem nome,
documento nem telefone: o identificador é uma referência opaca do cliente.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_CONTRATOS_POR_CHAMADA = 500

Produto = Literal["cartao", "credito pessoal", "varejo", "veiculo", "consignado"]
Faixa = Literal["1-30", "31-60", "61-90", "90+"]
Canal = Literal["voz", "WhatsApp", "SMS", "e-mail", "digital", "nenhum"]


class Contrato(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    referencia: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    produto: Produto
    faixa_de_atraso: Faixa
    canal_mais_usado: Canal
    dias_de_atraso_no_corte: float = Field(ge=0, le=5000)
    saldo: float = Field(ge=0, le=10_000_000)
    acionamentos_30d: float = Field(ge=0, le=500)
    acionamentos_90d: float = Field(ge=0, le=1500)
    cpc_90d: float = Field(ge=0, le=1500)
    promessas_90d: float = Field(ge=0, le=1500)
    dias_desde_ultimo_contato: float = Field(ge=0, le=999)
    acordos_antes: float = Field(ge=0, le=100)
    pagamentos_90d: float = Field(ge=0, le=500)
    dias_desde_ultimo_pagamento: float = Field(ge=0, le=999)
    parcelas_em_aberto: float = Field(ge=0, le=120)


class PedidoDeScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    contratos: list[Contrato] = Field(min_length=1, max_length=MAX_CONTRATOS_POR_CHAMADA)


class Motivo(BaseModel):
    variavel: str
    efeito: Literal["aumenta", "reduz"]


class Score(BaseModel):
    referencia: str
    probabilidade: float
    prioridade: Literal["alta", "media", "baixa"]
    motivos: list[Motivo]


class RespostaDeScore(BaseModel):
    modelo: str
    versao: str
    scores: list[Score]
