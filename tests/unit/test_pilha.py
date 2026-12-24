"""A pilha do compose e a API falam a mesma língua.

Regra e painel que citam métrica com nome velho não dão erro: só ficam vazios.
Aqui o nome citado é conferido contra o que a API de fato publica.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from prometheus_client import generate_latest

from propensao.api.esquemas import PedidoDeScore
from propensao.api.observabilidade import criar_metricas
from propensao.api.problemas import TIPO_BASE, TITULOS
from tests.pilha.fumaca import CONTRATO

RAIZ = Path(__file__).resolve().parents[2]
PASTA = RAIZ / "observabilidade"


def _publicadas() -> set[str]:
    metricas = criar_metricas()
    metricas.requisicoes.labels("/v1/scores", "200").inc()
    metricas.latencia.labels("/v1/scores").observe(0.1)
    metricas.contratos_por_prioridade.labels("alta").inc()
    texto = generate_latest(metricas.registro).decode()
    return set(re.findall(r"^(propensao_\w+)", texto, flags=re.MULTILINE))


def _regras() -> list[dict[str, str]]:
    documento = yaml.safe_load((PASTA / "regras" / "slo-api.yml").read_text(encoding="utf-8"))
    return [regra for grupo in documento["groups"] for regra in grupo["rules"]]


def _expressoes_do_painel() -> list[str]:
    painel = json.loads(
        (PASTA / "grafana" / "paineis" / "propensao.json").read_text(encoding="utf-8")
    )
    return [alvo["expr"] for quadro in painel["panels"] for alvo in quadro["targets"]]


def test_toda_metrica_citada_existe_na_api() -> None:
    textos = [regra["expr"] for regra in _regras()] + _expressoes_do_painel()
    citadas = {nome for texto in textos for nome in re.findall(r"\bpropensao_\w+", texto)}
    assert citadas
    assert citadas <= _publicadas()


def test_toda_serie_gravada_que_o_painel_usa_tem_regra() -> None:
    gravadas = {regra["record"] for regra in _regras() if "record" in regra}
    usadas = {
        nome
        for texto in _expressoes_do_painel()
        for nome in re.findall(r"\bpropensao:[\w:]+", texto)
    }
    assert usadas
    assert usadas <= gravadas


def test_todo_alerta_aponta_para_secao_que_existe_no_runbook() -> None:
    texto = (RAIZ / "docs" / "operacao.md").read_text(encoding="utf-8").lower()
    titulos = {
        re.sub(r"[^a-z0-9 -]", "", linha.lstrip("# ").replace("ê", "e")).replace(" ", "-")
        for linha in texto.splitlines()
        if linha.startswith("#")
    }
    alertas = [regra for regra in _regras() if "alert" in regra]
    assert alertas
    for alerta in alertas:
        arquivo, ancora = alerta["annotations"]["runbook"].split("#")  # type: ignore[index]
        assert (RAIZ / arquivo).is_file()
        assert ancora in titulos


def test_todo_erro_da_api_tem_secao_na_documentacao() -> None:
    arquivo = RAIZ / TIPO_BASE.split("/blob/main/", 1)[1]
    secoes = re.findall(r"^## (\d{3})$", arquivo.read_text(encoding="utf-8"), flags=re.MULTILINE)
    assert [int(secao) for secao in secoes] == sorted(TITULOS)


def test_contrato_da_fumaca_e_valido() -> None:
    assert PedidoDeScore.model_validate({"contratos": [CONTRATO]})


def test_compose_so_abre_porta_local_e_nao_da_privilegio() -> None:
    compose = yaml.safe_load((RAIZ / "docker-compose.yml").read_text(encoding="utf-8"))
    for nome, servico in compose["services"].items():
        assert servico["read_only"] is True, nome
        assert servico["cap_drop"] == ["ALL"], nome
        assert "no-new-privileges:true" in servico["security_opt"], nome
        assert all(porta.startswith("127.0.0.1:") for porta in servico["ports"]), nome
        assert "mem_limit" in servico, nome
        if "build" not in servico:
            assert "@sha256:" in servico["image"], nome
