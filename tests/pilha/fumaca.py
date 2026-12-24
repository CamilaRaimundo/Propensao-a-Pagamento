"""Fumaça da pilha no ar: API, Prometheus e Grafana conversando de verdade.

    PROPENSAO_CHAVE=<chave> python tests/pilha/fumaca.py

Só biblioteca padrão, para rodar no CI sem ambiente do projeto. Cada passo
prova um contrato: quem não tem chave não entra, entrada ruim é recusada sem
eco, o limite por chave vale, a métrica chega ao Prometheus e o painel existe.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

API = "http://127.0.0.1:8000"
PROMETHEUS = "http://127.0.0.1:9090"
GRAFANA = "http://127.0.0.1:3000"
CONTRATO: dict[str, Any] = {
    "referencia": "fumaca-001",
    "produto": "cartao",
    "faixa_de_atraso": "31-60",
    "canal_mais_usado": "WhatsApp",
    "dias_de_atraso_no_corte": 45,
    "saldo": 1500,
    "acionamentos_30d": 4,
    "acionamentos_90d": 9,
    "cpc_90d": 2,
    "promessas_90d": 1,
    "dias_desde_ultimo_contato": 5,
    "acordos_antes": 1,
    "pagamentos_90d": 1,
    "dias_desde_ultimo_pagamento": 20,
    "parcelas_em_aberto": 3,
}


def chamar(url: str, corpo: Any = None, chave: str | None = None) -> tuple[int, bytes]:
    dados = None if corpo is None else json.dumps(corpo).encode()
    cabecalhos = {"Content-Type": "application/json"}
    if chave:
        cabecalhos["X-API-Key"] = chave
    pedido = urllib.request.Request(url, data=dados, headers=cabecalhos)
    try:
        with urllib.request.urlopen(pedido, timeout=15) as resposta:
            return resposta.status, resposta.read()
    except urllib.error.HTTPError as erro:
        return erro.code, erro.read()


def conferir(nome: str, passou: bool, detalhe: object = "") -> None:
    print(f"{'ok   ' if passou else 'FALHA'} {nome} {'' if passou else detalhe}".rstrip())
    if not passou:
        raise SystemExit(1)


def esperar(nome: str, condicao: Callable[[], bool], segundos: int = 90) -> None:
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        if condicao():
            conferir(nome, True)
            return
        time.sleep(2)
    conferir(nome, False, f"não aconteceu em {segundos} s")


def consultar(expressao: str) -> list[Any]:
    consulta = urllib.parse.urlencode({"query": expressao})
    situacao, corpo = chamar(f"{PROMETHEUS}/api/v1/query?{consulta}")
    return list(json.loads(corpo)["data"]["result"]) if situacao == 200 else []


def main() -> None:
    chave = os.environ["PROPENSAO_CHAVE"]
    scores = f"{API}/v1/scores"

    situacao, corpo = chamar(f"{API}/ready")
    conferir("modelo carregado e conferido", situacao == 200, corpo)
    situacao, _ = chamar(scores, {"contratos": [CONTRATO]})
    conferir("sem chave, 401", situacao == 401, situacao)
    situacao, _ = chamar(scores, {"contratos": [CONTRATO]}, "chave-errada")
    conferir("chave errada, 401", situacao == 401, situacao)

    situacao, corpo = chamar(scores, {"contratos": [CONTRATO]}, chave)
    conferir("score devolvido", situacao == 200, corpo)
    score = json.loads(corpo)["scores"][0]
    conferir("probabilidade entre 0 e 1", 0 <= score["probabilidade"] <= 1, score)
    conferir("três motivos por score", len(score["motivos"]) == 3, score)

    situacao, corpo = chamar(scores, {"contratos": [{**CONTRATO, "cpf": "nao-pode"}]}, chave)
    conferir("campo fora do contrato, 422", situacao == 422, situacao)
    conferir("a recusa não repete o valor enviado", b"nao-pode" not in corpo, corpo)
    situacao, _ = chamar(scores, {"contratos": [CONTRATO], "x": "a" * 1_100_000}, chave)
    conferir("corpo acima de 1 MB, 413", situacao == 413, situacao)
    conferir("documentação desligada", chamar(f"{API}/openapi.json")[0] == 404)

    vistos = {chamar(scores, {"contratos": [CONTRATO]}, chave)[0] for _ in range(70)}
    conferir("limite por chave, 429", vistos == {200, 429}, vistos)

    esperar("Prometheus lendo a API", lambda: bool(consultar('up{job="propensao-api"} == 1')))
    esperar(
        "métrica de negócio no Prometheus",
        lambda: bool(consultar("propensao_contratos_pontuados_total > 0")),
    )
    esperar("regra de SLO calculada", lambda: bool(consultar("propensao:latencia:p95_5m")))
    grupos = json.loads(chamar(f"{PROMETHEUS}/api/v1/rules")[1])["data"]["groups"]
    ruins = [r["name"] for g in grupos for r in g["rules"] if r["health"] == "err"]
    conferir("regras sem erro", bool(grupos) and not ruins, ruins)

    situacao, corpo = chamar(f"{GRAFANA}/api/dashboards/uid/propensao-api")
    conferir("painel publicado no Grafana", situacao == 200, corpo[:300])
    pedido = {
        "from": "now-5m",
        "to": "now",
        "queries": [
            {
                "refId": "A",
                "datasource": {"uid": "prometheus"},
                "expr": 'up{job="propensao-api"}',
                "instant": True,
            }
        ],
    }
    situacao, corpo = chamar(f"{GRAFANA}/api/ds/query", pedido)
    quadros = json.loads(corpo).get("results", {}).get("A", {}).get("frames", [])
    conferir("Grafana lendo o Prometheus", situacao == 200 and bool(quadros), corpo[:300])
    situacao, _ = chamar(f"{GRAFANA}/api/dashboards/db", {"dashboard": {"title": "x"}})
    conferir("visitante não altera painel", situacao in {401, 403}, situacao)


if __name__ == "__main__":
    main()
