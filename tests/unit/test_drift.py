from __future__ import annotations

import math

import numpy as np
import pytest

from propensao.domain.drift import Situacao, classificar, psi_categorico, psi_numerico


def test_psi_categorico_a_mao():
    # Referência 50/50, atual 80/20:
    # (0.8-0.5)ln(0.8/0.5) + (0.2-0.5)ln(0.2/0.5)
    esperado = 0.3 * math.log(1.6) + (-0.3) * math.log(0.4)
    assert psi_categorico(["a", "b"] * 50, ["a"] * 80 + ["b"] * 20) == pytest.approx(esperado)


def test_mesma_distribuicao_da_psi_perto_de_zero():
    rng = np.random.default_rng(1)
    assert psi_numerico(rng.normal(size=5000), rng.normal(size=5000)) < 0.02


def test_deslocamento_grande_dispara_alerta():
    rng = np.random.default_rng(2)
    valor = psi_numerico(rng.normal(size=5000), rng.normal(loc=1.5, size=5000))
    assert classificar(valor) is Situacao.alerta


def test_categoria_nova_na_producao_aparece_no_psi():
    assert psi_categorico(["a"] * 100, ["a"] * 70 + ["nova"] * 30) > 0.25


def test_faixas_de_leitura():
    assert classificar(0.05) is Situacao.estavel
    assert classificar(0.15) is Situacao.atencao
    assert classificar(0.30) is Situacao.alerta


def test_amostra_vazia_e_recusada():
    with pytest.raises(ValueError):
        psi_numerico([], [1.0])
