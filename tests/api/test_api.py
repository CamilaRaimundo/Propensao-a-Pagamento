"""A API de score: autenticação, limite, validação, cabeçalhos e o score."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from propensao.api.app import criar_app
from propensao.api.seguranca import Autenticador, LimiteDeRequisicoes, hash_da_chave

CHAVE = "chave-de-teste-com-tamanho-suficiente"


class Relogio:
    def __init__(self) -> None:
        self.agora = 0.0

    def __call__(self) -> float:
        return self.agora


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def cliente(pasta_modelo, relogio):
    app = criar_app(pasta_modelo, [hash_da_chave(CHAVE)], limite_por_minuto=3, relogio=relogio)
    return TestClient(app)


def _contrato(**mudancas: object) -> dict[str, object]:
    base = {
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


def _pontuar(cliente, contratos, chave=CHAVE):
    cabecalho = {"X-API-Key": chave} if chave else {}
    return cliente.post("/v1/scores", json={"contratos": contratos}, headers=cabecalho)


class TestAutenticacao:
    def test_sem_chave_recebe_401(self, cliente):
        assert _pontuar(cliente, [_contrato()], chave=None).status_code == 401

    def test_chave_errada_recebe_401(self, cliente):
        assert _pontuar(cliente, [_contrato()], chave="outra").status_code == 401

    def test_api_nao_sobe_sem_chave_configurada(self, pasta_modelo):
        with pytest.raises(ValueError, match="nenhuma chave"):
            criar_app(pasta_modelo, [""])

    def test_servidor_guarda_so_o_hash(self):
        autenticador = Autenticador([hash_da_chave(CHAVE)])
        assert autenticador.identificar(CHAVE) == hash_da_chave(CHAVE)
        assert autenticador.identificar(hash_da_chave(CHAVE)) is None


class TestLimite:
    def test_quarta_chamada_no_mesmo_minuto_recebe_429(self, cliente):
        for _ in range(3):
            assert _pontuar(cliente, [_contrato()]).status_code == 200
        assert _pontuar(cliente, [_contrato()]).status_code == 429

    def test_janela_libera_depois_de_um_minuto(self, cliente, relogio):
        for _ in range(3):
            _pontuar(cliente, [_contrato()])
        relogio.agora = 61
        assert _pontuar(cliente, [_contrato()]).status_code == 200

    def test_limite_precisa_ser_positivo(self):
        with pytest.raises(ValueError):
            LimiteDeRequisicoes(0)


class TestValidacao:
    def test_campo_fora_do_contrato_e_recusado(self, cliente):
        resposta = _pontuar(cliente, [_contrato(cpf="00000000000")])
        assert resposta.status_code == 422

    def test_produto_fora_do_dominio_e_recusado(self, cliente):
        assert _pontuar(cliente, [_contrato(produto="imovel")]).status_code == 422

    def test_valor_negativo_e_recusado(self, cliente):
        assert _pontuar(cliente, [_contrato(saldo=-1)]).status_code == 422

    def test_referencia_com_caractere_perigoso_e_recusada(self, cliente):
        assert _pontuar(cliente, [_contrato(referencia="<script>")]).status_code == 422

    def test_lote_acima_do_maximo_e_recusado(self, cliente):
        assert _pontuar(cliente, [_contrato()] * 501).status_code == 422


class TestScore:
    def test_devolve_probabilidade_prioridade_e_motivos(self, cliente):
        resposta = _pontuar(
            cliente, [_contrato(), _contrato(referencia="c-002", parcelas_em_aberto=0)]
        )
        assert resposta.status_code == 200
        scores = resposta.json()["scores"]
        assert [s["referencia"] for s in scores] == ["c-001", "c-002"]
        assert all(0 <= s["probabilidade"] <= 1 for s in scores)
        assert all(s["prioridade"] in {"alta", "media", "baixa"} for s in scores)

    def test_acordo_em_aberto_aumenta_a_probabilidade(self, cliente):
        resposta = _pontuar(
            cliente,
            [
                _contrato(),
                _contrato(
                    referencia="c-002",
                    parcelas_em_aberto=0,
                    pagamentos_90d=0,
                    dias_desde_ultimo_pagamento=999,
                ),
            ],
        )
        com, sem = (s["probabilidade"] for s in resposta.json()["scores"])
        assert com > sem


class TestOperacao:
    def test_health_e_ready(self, cliente):
        assert cliente.get("/health").json() == {"status": "ok"}
        assert cliente.get("/ready").json()["status"] == "pronto"

    def test_cabecalhos_de_seguranca(self, cliente):
        resposta = cliente.get("/health")
        assert resposta.headers["X-Content-Type-Options"] == "nosniff"
        assert resposta.headers["Cross-Origin-Resource-Policy"] == "same-origin"
        assert resposta.headers["X-Frame-Options"] == "DENY"
        assert "default-src 'none'" in resposta.headers["Content-Security-Policy"]

    def test_id_de_requisicao_valido_volta_e_invalido_e_trocado(self, cliente):
        assert (
            cliente.get("/health", headers={"X-Request-ID": "abc12345-xyz"}).headers["X-Request-ID"]
            == "abc12345-xyz"
        )
        trocado = cliente.get("/health", headers={"X-Request-ID": "<injetado>"}).headers[
            "X-Request-ID"
        ]
        assert trocado != "<injetado>"

    def test_documentacao_fica_desligada_por_padrao(self, cliente):
        assert cliente.get("/docs").status_code == 404
        assert cliente.get("/openapi.json").status_code == 404
