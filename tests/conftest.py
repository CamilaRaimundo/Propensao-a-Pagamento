"""Fixtures da Propensão a Pagamento.

O experimento pequeno (1.500 contratos) treina os três candidatos em poucos
segundos e serve aos testes de API e de artefato. Ele roda uma vez por sessão.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from propensao.application.dataset import Eventos, cortes_mensais, montar_base
from propensao.application.experimento import Configuracao, montar, rodar

CONFIG_PEQUENA = Configuracao(contratos=1_500)


@pytest.fixture(scope="session")
def eventos_e_base():
    return montar(CONFIG_PEQUENA)


@pytest.fixture(scope="session")
def eventos(eventos_e_base) -> Eventos:
    return eventos_e_base[0]


@pytest.fixture(scope="session")
def experimento(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("experimento")
    resultado, cartao = rodar(CONFIG_PEQUENA, pasta / "modelo", pasta / "mlruns")
    return resultado, cartao, pasta


@pytest.fixture(scope="session")
def pasta_modelo(experimento) -> Path:
    return experimento[2] / "modelo"


@pytest.fixture(scope="session")
def lote_de_teste(eventos):
    return montar_base(eventos, cortes_mensais(eventos, 10, 10))
