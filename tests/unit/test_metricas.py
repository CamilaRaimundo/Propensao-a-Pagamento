"""Métricas conferidas contra valores calculados à mão."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from propensao.domain.metricas import (
    Avaliacao,
    auc,
    avaliar,
    brier,
    captura_no_topo,
    ece,
    gini,
    intervalo_da_diferenca_de_auc,
    ks,
)
from propensao.domain.selecao import NenhumCandidatoValido, escolher

Y = [0, 0, 1, 1]
P = [0.1, 0.4, 0.35, 0.8]


def test_auc_a_mao():
    # Pares (positivo, negativo): (0.35>0.1) (0.35<0.4) (0.8>0.1) (0.8>0.4) -> 3 de 4.
    assert auc(Y, P) == pytest.approx(0.75)
    assert gini(Y, P) == pytest.approx(0.5)


def test_ks_a_mao():
    # Ordenando por score: 0.1(n) 0.35(p) 0.4(n) 0.8(p). Maior distância 0.5.
    assert ks(Y, P) == pytest.approx(0.5)


def test_brier_a_mao():
    esperado = np.mean([0.1**2, 0.4**2, 0.65**2, 0.2**2])
    assert brier(Y, P) == pytest.approx(esperado)


def test_captura_no_topo_a_mao():
    # Topo 50% = scores 0.8 e 0.4: um dos dois positivos.
    assert captura_no_topo(Y, P, 0.5) == pytest.approx(0.5)


def test_previsao_constante_e_calibrada_e_nao_ordena():
    rng = np.random.default_rng(1)
    y = rng.integers(0, 2, 2000)
    constante = np.full(2000, y.mean())
    assert ece(y, constante) == pytest.approx(0.0, abs=1e-9)
    assert auc(y, constante) == pytest.approx(0.5)


def test_rotulo_fora_de_zero_e_um_e_recusado():
    with pytest.raises(ValueError, match="rótulo"):
        auc([0, 2], [0.1, 0.2])


@given(st.lists(st.floats(0, 1), min_size=20, max_size=200))
def test_captura_cresce_com_a_fracao(scores):
    y = [1 if i % 3 == 0 else 0 for i in range(len(scores))]
    assert captura_no_topo(y, scores, 0.2) <= captura_no_topo(y, scores, 0.6) <= 1.0


def test_intervalo_da_diferenca_contem_zero_quando_os_modelos_sao_iguais():
    rng = np.random.default_rng(2)
    y = rng.integers(0, 2, 500)
    p = rng.random(500)
    pontual, baixo, alto = intervalo_da_diferenca_de_auc(y, p, p, repeticoes=50)
    assert pontual == 0.0
    assert baixo <= 0.0 <= alto


def _avaliacao(gini_: float, ece_: float) -> Avaliacao:
    return Avaliacao(
        auc=(gini_ + 1) / 2, gini=gini_, ks=0, brier=0, ece=ece_, captura_30=0.5, taxa_base=0.2
    )


class TestSelecao:
    def test_descarta_o_mais_ordenado_se_estiver_descalibrado(self):
        escolha = escolher({"a": _avaliacao(0.60, 0.010), "b": _avaliacao(0.70, 0.080)})
        assert escolha.nome == "a"
        assert "b" in escolha.motivo

    def test_entre_calibrados_fica_o_de_maior_gini(self):
        escolha = escolher({"a": _avaliacao(0.60, 0.010), "b": _avaliacao(0.65, 0.015)})
        assert escolha.nome == "b"

    def test_constante_perfeitamente_calibrada_nao_e_escolhida(self):
        escolha = escolher({"constante": _avaliacao(0.0, 0.0), "modelo": _avaliacao(0.4, 0.03)})
        assert escolha.nome == "modelo"

    def test_sem_candidato_que_ordene_levanta_erro(self):
        with pytest.raises(NenhumCandidatoValido):
            escolher({"a": _avaliacao(0.01, 0.0)})


def test_avaliar_devolve_lift_coerente():
    rng = np.random.default_rng(3)
    y = rng.integers(0, 2, 1000)
    a = avaliar(y, y * 0.5 + rng.random(1000) * 0.5)
    assert a.lift_30 == pytest.approx(a.captura_30 / 0.3)
