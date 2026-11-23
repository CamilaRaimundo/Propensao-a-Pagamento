"""Testes de método: vazamento, divisão temporal, reprodutibilidade e ganho
sobre a regra da operação. São os testes que dizem se o número do modelo
merece confiança."""

from __future__ import annotations

import pandas as pd
import pytest

from propensao.application.dataset import (
    ALVO,
    VARIAVEIS,
    cortes_mensais,
    dividir_por_tempo,
    variaveis_no_corte,
)
from propensao.application.experimento import Configuracao, montar

CONFIG_PEQUENA = Configuracao(contratos=1_500)


def test_variaveis_nao_enxergam_o_futuro(eventos):
    """Cortar todos os eventos no instante do corte não pode mudar nenhuma
    variável. Se mudar, alguma variável está usando dado posterior."""
    corte = cortes_mensais(eventos, 6, 6)[0]
    com_futuro = variaveis_no_corte(eventos, corte)
    sem_futuro = variaveis_no_corte(eventos.ate(corte), corte)
    pd.testing.assert_frame_equal(com_futuro, sem_futuro)


def test_status_final_do_acordo_nunca_entra(eventos_e_base):
    _, base = eventos_e_base
    assert "status" not in base.columns
    assert set(VARIAVEIS) <= set(base.columns)


def test_divisao_e_pelo_tempo_sem_sobreposicao(eventos_e_base):
    _, base = eventos_e_base
    cortes = sorted(base["corte"].unique())
    divisao = dividir_por_tempo(base, pd.Timestamp(cortes[5]), pd.Timestamp(cortes[7]))
    assert divisao.treino["corte"].max() < divisao.validacao["corte"].min()
    assert divisao.validacao["corte"].max() < divisao.teste["corte"].min()


def test_periodo_vazio_e_recusado(eventos_e_base):
    _, base = eventos_e_base
    fim = pd.Timestamp(base["corte"].max())
    with pytest.raises(ValueError, match="vazio"):
        dividir_por_tempo(base, fim, fim)


def test_alvo_e_binario_e_tem_os_dois_lados(eventos_e_base):
    _, base = eventos_e_base
    assert set(base[ALVO].unique()) == {0, 1}


def test_mesma_semente_mesma_base():
    _, a = montar(CONFIG_PEQUENA)
    _, b = montar(CONFIG_PEQUENA)
    pd.testing.assert_frame_equal(a, b)


def test_modelo_supera_a_regra_com_intervalo_acima_de_zero(experimento):
    resultado, _, _ = experimento
    _, baixo, _ = resultado.diferenca_para_regra
    assert baixo > 0


def test_resultado_negativo_fica_registrado(experimento):
    """O subgrupo sem acordo em aberto é bem mais difícil. O teste não exige
    que seja bom: exige que seja medido e que fique abaixo da média, que é a
    verdade que o número agregado esconde."""
    resultado, _, _ = experimento
    nome = resultado.escolha.nome
    assert resultado.teste_sem_acordo_em_aberto[nome].auc < resultado.teste[nome].auc


def test_importancia_soma_um(experimento):
    resultado, _, _ = experimento
    assert sum(resultado.importancia.values()) == pytest.approx(1.0)
