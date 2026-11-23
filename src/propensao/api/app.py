"""Serviço de score de propensão.

    GET  /health         o processo está de pé
    GET  /ready          o modelo foi carregado e conferido
    POST /v1/scores      score de até 500 contratos por chamada

Configuração só por variável de ambiente (12-Factor):

    PROPENSAO_MODELO              pasta com modelo.joblib e cartao.json
    PROPENSAO_CHAVES_SHA256       hashes das chaves aceitas, separados por vírgula
    PROPENSAO_LIMITE_POR_MINUTO   chamadas por chave por minuto (padrão 60)
    PROPENSAO_DOCS                "1" liga a documentação interativa (desligada por padrão)
"""

# Sem `from __future__ import annotations` de propósito: o FastAPI lê as
# anotações em tempo de execução para montar a injeção de dependência, e com
# anotação adiada ele não acha a função `exigir_chave`, definida dentro de
# `criar_app`. A requisição válida passava a ser recusada com 422.

import logging
import os
import re
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated, Any

import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

from propensao.api.esquemas import Motivo, PedidoDeScore, RespostaDeScore, Score
from propensao.api.seguranca import Autenticador, LimiteDeRequisicoes
from propensao.application.dataset import VARIAVEIS
from propensao.application.treino import GradienteLightGBM
from propensao.infrastructure.artefato import CartaoDoModelo, carregar

_log = logging.getLogger("p5.api")

ID_DE_REQUISICAO = re.compile(r"^[A-Za-z0-9-]{8,64}$")
CABECALHOS_DE_SEGURANCA = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
}
# Corte de prioridade pela probabilidade. Alta é a fila do dia; baixa vai
# para canal automático, que custa menos.
CORTE_ALTA = 0.40
CORTE_MEDIA = 0.15


def _prioridade(p: float) -> str:
    if p >= CORTE_ALTA:
        return "alta"
    if p >= CORTE_MEDIA:
        return "media"
    return "baixa"


def criar_app(
    pasta_modelo: Path | None = None,
    hashes_de_chave: list[str] | None = None,
    limite_por_minuto: int | None = None,
    relogio: Callable[[], float] = time.monotonic,
) -> FastAPI:
    pasta = pasta_modelo or Path(os.environ.get("PROPENSAO_MODELO", "modelos/atual"))
    hashes = hashes_de_chave
    if hashes is None:
        hashes = os.environ.get("PROPENSAO_CHAVES_SHA256", "").split(",")
    limite = limite_por_minuto or int(os.environ.get("PROPENSAO_LIMITE_POR_MINUTO", "60"))
    docs = os.environ.get("PROPENSAO_DOCS") == "1"

    autenticador = Autenticador(hashes)
    limitador = LimiteDeRequisicoes(limite, relogio)
    modelo, cartao = carregar(pasta)

    app = FastAPI(
        title="Propensão a pagamento",
        version=cartao.versao,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.modelo = modelo
    app.state.cartao = cartao

    @app.middleware("http")
    async def proteger(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        recebido = request.headers.get("X-Request-ID", "")
        correlacao = recebido if ID_DE_REQUISICAO.match(recebido) else str(uuid.uuid4())
        inicio = time.perf_counter()
        try:
            resposta = await call_next(request)
        except Exception:
            # Detalhe só no log interno; o cliente recebe mensagem genérica.
            _log.exception("erro interno", extra={"correlacao": correlacao})
            resposta = JSONResponse({"erro": "erro interno"}, status_code=500)
        resposta.headers.update(CABECALHOS_DE_SEGURANCA)
        resposta.headers["X-Request-ID"] = correlacao
        # Log sem corpo e sem referência de contrato: só rota, status e tempo.
        _log.info(
            "requisicao",
            extra={
                "correlacao": correlacao,
                "rota": request.url.path,
                "status": resposta.status_code,
                "ms": round((time.perf_counter() - inicio) * 1000, 1),
            },
        )
        return resposta

    def exigir_chave(x_api_key: Annotated[str | None, Header()] = None) -> str:
        identidade = autenticador.identificar(x_api_key)
        if identidade is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "chave de API ausente ou inválida")
        if not limitador.permitir(identidade):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "limite de requisições atingido")
        return identidade

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/ready")
    def ready() -> dict[str, str]:
        atual: CartaoDoModelo = app.state.cartao
        return {"status": "pronto", "modelo": atual.nome, "versao": atual.versao}

    @app.post("/v1/scores", response_model=RespostaDeScore)
    def pontuar(
        pedido: PedidoDeScore, _identidade: Annotated[str, Depends(exigir_chave)]
    ) -> RespostaDeScore:
        linhas = pd.DataFrame([c.model_dump() for c in pedido.contratos])
        probabilidades = np.asarray(app.state.modelo.prever(linhas[list(VARIAVEIS)]))
        motivos = _motivos(app.state.modelo, linhas)
        atual: CartaoDoModelo = app.state.cartao
        return RespostaDeScore(
            modelo=atual.nome,
            versao=atual.versao,
            scores=[
                Score(
                    referencia=ref,
                    probabilidade=round(float(p), 4),
                    prioridade=_prioridade(float(p)),  # type: ignore[arg-type]
                    motivos=m,
                )
                for ref, p, m in zip(linhas["referencia"], probabilidades, motivos, strict=True)
            ],
        )

    return app


def _motivos(modelo: Any, linhas: pd.DataFrame) -> list[list[Motivo]]:
    """Os três fatores que mais pesaram em cada score, para o operador entender a fila."""
    if not isinstance(modelo, GradienteLightGBM):
        return [[] for _ in range(len(linhas))]
    contribuicoes = modelo.contribuicoes(linhas[list(VARIAVEIS)])
    saida = []
    for _, linha in contribuicoes.iterrows():
        maiores = linha.abs().sort_values(ascending=False).head(3).index
        saida.append(
            [
                Motivo(variavel=str(v), efeito="aumenta" if linha[v] > 0 else "reduz")
                for v in maiores
            ]
        )
    return saida
