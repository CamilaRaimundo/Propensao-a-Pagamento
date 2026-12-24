"""A linha de comando da Propensão a Pagamento, de ponta a ponta."""

from __future__ import annotations

import json

from typer.testing import CliRunner

from propensao.cli import app

runner = CliRunner()


def test_treinar_grava_modelo_resultados_e_metricas(tmp_path, monkeypatch):
    metricas = tmp_path / "metricas"
    monkeypatch.setenv("PIPELINE_METRICAS_DIR", str(metricas))
    monkeypatch.chdir(tmp_path)
    saida = runner.invoke(
        app,
        [
            "treinar",
            "--contratos",
            "500",
            "--pasta-modelo",
            str(tmp_path / "modelo"),
            "--resultados",
            str(tmp_path / "resultados.json"),
        ],
    )
    assert saida.exit_code == 0, saida.output
    assert (tmp_path / "modelo" / "cartao.json").exists()
    dados = json.loads((tmp_path / "resultados.json").read_text(encoding="utf-8"))
    assert dados["modelo_escolhido"]
    assert 'tipo="linhas_treino"' in (metricas / "propensao_treinar.prom").read_text(
        encoding="utf-8"
    )


def test_chave_mostra_so_o_hash_para_o_servidor():
    saida = runner.invoke(app, ["chave"])
    assert saida.exit_code == 0
    assert "PROPENSAO_CHAVES_SHA256=" in saida.output
