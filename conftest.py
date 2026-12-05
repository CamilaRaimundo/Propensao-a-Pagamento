"""Configuração de teste que vale para todos os projetos do repositório."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _metricas_em_pasta_temporaria(tmp_path_factory, monkeypatch):
    # Os comandos gravam métricas de execução na pasta lida pelo coletor. Num
    # teste, essa pasta é temporária: nada sobra no repositório depois.
    monkeypatch.setenv("PIPELINE_METRICAS_DIR", str(tmp_path_factory.mktemp("metricas")))
