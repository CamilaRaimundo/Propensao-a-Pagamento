"""Erros no formato Problem Details, limite de corpo, métricas e trace."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from propensao.api.app import MAX_BYTES_DO_CORPO, criar_app
from propensao.api.seguranca import hash_da_chave

CHAVE = "chave-de-teste-com-tamanho-suficiente"


@pytest.fixture
def exportador():
    return InMemorySpanExporter()


@pytest.fixture
def cliente(pasta_modelo, exportador):
    provedor = TracerProvider()
    provedor.add_span_processor(SimpleSpanProcessor(exportador))
    app = criar_app(
        pasta_modelo,
        [hash_da_chave(CHAVE)],
        limite_por_minuto=100,
        rastreador=provedor.get_tracer("teste"),
    )
    return TestClient(app)


def _contrato(**mudancas: object) -> dict[str, object]:
    base: dict[str, object] = {
        "referencia": "c-001",
        "produto": "cartao",
        "faixa_de_atraso": "90+",
        "canal_mais_usado": "voz",
        "dias_de_atraso_no_corte": 400,
        "saldo": 3500,
        "acionamentos_30d": 2,
        "acionamentos_90d": 6,
        "cpc_90d": 1,
        "promessas_90d": 0,
        "dias_desde_ultimo_contato": 20,
        "acordos_antes": 1,
        "pagamentos_90d": 2,
        "dias_desde_ultimo_pagamento": 25,
        "parcelas_em_aberto": 3,
    }
    return {**base, **mudancas}


class TestProblemDetails:
    def test_401_sai_como_problem_json(self, cliente):
        resposta = cliente.post("/v1/scores", json={"contratos": [_contrato()]})
        assert resposta.status_code == 401
        assert resposta.headers["content-type"].startswith("application/problem+json")
        corpo = resposta.json()
        assert {"type", "title", "status", "detail", "instance"} <= set(corpo)
        assert corpo["status"] == 401

    def test_422_lista_o_campo_sem_ecoar_o_valor(self, cliente):
        cpf = "12345678909"
        resposta = cliente.post(
            "/v1/scores",
            json={"contratos": [_contrato(cpf=cpf)]},
            headers={"X-API-Key": CHAVE},
        )
        assert resposta.status_code == 422
        assert cpf not in resposta.text
        assert any(erro["campo"].endswith("cpf") for erro in resposta.json()["erros"])

    def test_429_diz_quando_tentar_de_novo(self, pasta_modelo):
        app = TestClient(criar_app(pasta_modelo, [hash_da_chave(CHAVE)], limite_por_minuto=1))
        app.post("/v1/scores", json={"contratos": [_contrato()]}, headers={"X-API-Key": CHAVE})
        resposta = app.post(
            "/v1/scores", json={"contratos": [_contrato()]}, headers={"X-API-Key": CHAVE}
        )
        assert resposta.status_code == 429
        assert resposta.headers["Retry-After"] == "60"


class TestLimiteDoCorpo:
    def test_corpo_acima_de_1mb_e_recusado_antes_de_ser_lido(self, cliente):
        enorme = b"{" + b" " * (MAX_BYTES_DO_CORPO + 10) + b"}"
        resposta = cliente.post(
            "/v1/scores",
            content=enorme,
            headers={"X-API-Key": CHAVE, "Content-Type": "application/json"},
        )
        assert resposta.status_code == 413
        assert resposta.json()["status"] == 413

    def test_get_sem_corpo_continua_funcionando(self, cliente):
        assert cliente.get("/health").status_code == 200


class TestMetricas:
    def test_metricas_red_e_de_negocio(self, cliente):
        cliente.post(
            "/v1/scores",
            json={"contratos": [_contrato(), _contrato(referencia="c-002")]},
            headers={"X-API-Key": CHAVE},
        )
        cliente.get("/health")
        texto = cliente.get("/metrics").text
        assert 'propensao_requisicoes_total{rota="/v1/scores",status="200"} 1.0' in texto
        assert "propensao_latencia_segundos_bucket" in texto
        assert "propensao_contratos_pontuados_total" in texto

    def test_caminho_inventado_nao_cria_serie_nova(self, cliente):
        for i in range(5):
            cliente.get(f"/varredura-{i}")
        texto = cliente.get("/metrics").text
        assert "varredura" not in texto
        assert 'rota="outra",status="404"} 5.0' in texto

    def test_referencia_de_contrato_nao_vai_para_metrica(self, cliente):
        cliente.post(
            "/v1/scores",
            json={"contratos": [_contrato(referencia="cliente-sigiloso")]},
            headers={"X-API-Key": CHAVE},
        )
        assert "cliente-sigiloso" not in cliente.get("/metrics").text


class TestTrace:
    def test_cada_requisicao_vira_um_span_com_a_correlacao(self, cliente, exportador):
        cliente.get("/health", headers={"X-Request-ID": "abc12345-xyz"})
        spans = exportador.get_finished_spans()
        assert spans
        ultimo = spans[-1]
        assert ultimo.name == "GET /health"
        assert ultimo.attributes["correlacao"] == "abc12345-xyz"
        assert ultimo.attributes["http.response.status_code"] == 200
