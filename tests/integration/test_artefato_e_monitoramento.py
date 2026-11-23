from __future__ import annotations

import json
import shutil

import pytest

from propensao.application.monitoramento import relatorio
from propensao.domain.drift import Situacao
from propensao.infrastructure.artefato import ArtefatoAdulterado, carregar


def test_artefato_adulterado_nao_carrega(pasta_modelo, tmp_path):
    copia = tmp_path / "copia"
    shutil.copytree(pasta_modelo, copia)
    with (copia / "modelo.joblib").open("ab") as arquivo:
        arquivo.write(b"bytes a mais")
    with pytest.raises(ArtefatoAdulterado):
        carregar(copia)


def test_cartao_declara_uso_proibido_e_limites(pasta_modelo):
    cartao = json.loads((pasta_modelo / "cartao.json").read_text(encoding="utf-8"))
    assert any("crédito" in uso for uso in cartao["uso_proibido"])
    assert any("art. 20" in uso for uso in cartao["uso_proibido"])
    assert cartao["limites"]


def test_cartao_nao_guarda_identificador_de_contrato(pasta_modelo):
    texto = (pasta_modelo / "cartao.json").read_text(encoding="utf-8")
    assert "id_contrato" not in texto
    assert "CT0" not in texto


def test_lote_do_mesmo_processo_nao_dispara_alerta_nas_variaveis_estaveis(
    pasta_modelo, lote_de_teste
):
    modelo, cartao = carregar(pasta_modelo)
    linhas = {
        linha.variavel: linha
        for linha in relatorio(
            cartao.referencia_de_drift, lote_de_teste, modelo.prever(lote_de_teste)
        )
    }
    assert linhas["produto"].situacao is Situacao.estavel


def test_carteira_mais_velha_dispara_alerta(pasta_modelo, lote_de_teste):
    modelo, cartao = carregar(pasta_modelo)
    envelhecida = lote_de_teste.assign(
        dias_de_atraso_no_corte=lote_de_teste["dias_de_atraso_no_corte"] + 400
    )
    linhas = {
        linha.variavel: linha
        for linha in relatorio(cartao.referencia_de_drift, envelhecida, modelo.prever(envelhecida))
    }
    assert linhas["dias_de_atraso_no_corte"].situacao is Situacao.alerta


def test_experimento_fica_registrado_no_mlflow(experimento):
    _, cartao, pasta = experimento
    import mlflow

    mlflow.set_tracking_uri(f"sqlite:///{(pasta / 'mlruns' / 'mlflow.db').as_posix()}")
    execucoes = mlflow.search_runs(experiment_names=["propensao-pagamento"])
    assert len(execucoes) >= 1
    assert execucoes.iloc[0]["tags.sha256_modelo"] == cartao.sha256
