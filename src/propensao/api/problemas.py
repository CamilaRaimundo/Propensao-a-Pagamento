"""Erros no formato Problem Details (RFC 9457).

Todo erro sai com o mesmo formato (`type`, `title`, `status`, `detail`) e o
tipo de mídia `application/problem+json`, para o cliente tratar erro de um
jeito só.

Erro de validação lista o campo e o motivo, mas **nunca devolve o valor
recebido**: se alguém mandar um CPF num campo que não existe, a resposta não
ecoa o CPF de volta (nem para o log de quem fez a chamada).
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

TIPO_BASE = "https://github.com/CamilaRaimundo/Portfolio-Ciencia-de-Dados/blob/main/p5-propensao-pagamento/docs/erros.md"
MIDIA = "application/problem+json"

TITULOS = {
    400: "Requisição inválida",
    401: "Não autenticado",
    404: "Não encontrado",
    405: "Método não permitido",
    413: "Corpo grande demais",
    415: "Tipo de mídia não suportado",
    422: "Entrada fora do contrato",
    429: "Limite de requisições atingido",
    500: "Erro interno",
}


def problema(
    status: int, detalhe: str, correlacao: str | None = None, **extra: Any
) -> JSONResponse:
    corpo: dict[str, Any] = {
        "type": f"{TIPO_BASE}#{status}",
        "title": TITULOS.get(status, "Erro"),
        "status": status,
        "detail": detalhe,
        **extra,
    }
    if correlacao:
        corpo["instance"] = f"urn:requisicao:{correlacao}"
    cabecalhos = {"Retry-After": "60"} if status == 429 else None
    return JSONResponse(corpo, status_code=status, media_type=MIDIA, headers=cabecalhos)


def _correlacao(request: Request) -> str | None:
    valor = getattr(request.state, "correlacao", None)
    return str(valor) if valor else None


def registrar(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http(request: Request, erro: StarletteHTTPException) -> JSONResponse:
        return problema(erro.status_code, str(erro.detail), _correlacao(request))

    @app.exception_handler(RequestValidationError)
    async def validacao(request: Request, erro: RequestValidationError) -> JSONResponse:
        campos = [
            {
                "campo": ".".join(str(parte) for parte in item.get("loc", ())[1:]),
                "motivo": str(item.get("type", "invalido")),
            }
            for item in erro.errors()
        ]
        return problema(
            422, "a entrada não segue o contrato", _correlacao(request), erros=campos[:20]
        )
