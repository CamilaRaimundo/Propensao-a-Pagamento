"""Linha de comando da Propensão a Pagamento.

python -m propensao treinar     monta a base, treina os três candidatos, escolhe e grava
p5 monitorar   compara um lote novo com a referência do treino (PSI)
p5 chave       gera uma chave de API e mostra o hash para configurar
"""

from __future__ import annotations

import secrets
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import pandas as pd
import typer
from rich.console import Console
from rich.table import Table

from propensao.api.seguranca import hash_da_chave
from propensao.application.dataset import montar_base
from propensao.application.experimento import Configuracao, montar, rodar
from propensao.application.monitoramento import relatorio
from propensao.infrastructure.artefato import carregar
from shared.execucao import atual, medir
from shared.registro import configurar
from shared.resultados import gravar_resultados

app = typer.Typer(
    help="Propensão a pagamento. Dados simulados.", no_args_is_help=True, add_completion=False
)
console = Console()

PASTA_MODELO = Path("modelos/atual")
PASTA_MLRUNS = Path("mlruns")


@app.callback()
def principal(verboso: Annotated[bool, typer.Option("--verboso", "-v")] = False) -> None:
    configurar("DEBUG" if verboso else "WARNING")


@app.command()
@medir("propensao", "treinar")
def treinar(
    contratos: Annotated[int, typer.Option(min=500, max=50_000)] = 8_000,
    semente: Annotated[int, typer.Option()] = 20261016,
    pasta_modelo: Annotated[Path, typer.Option()] = PASTA_MODELO,
    resultados: Annotated[Path, typer.Option()] = Path("resultados/resultados.json"),
) -> None:
    """Treina, compara com a regra da operação e grava modelo, cartão e resultados."""
    config = Configuracao(contratos=contratos, semente=semente)
    resultado, cartao = rodar(config, pasta_modelo, PASTA_MLRUNS)
    for tipo in ("linhas_treino", "linhas_validacao", "linhas_teste"):
        atual().contar(tipo, int(cartao.treinado_com[tipo]))

    tabela = Table(title="Período de teste (dados simulados)")
    for coluna in ("modelo", "AUC", "Gini", "ECE", "captura top 30%", "AUC sem acordo"):
        tabela.add_column(coluna)
    for nome, a in resultado.teste.items():
        frio = resultado.teste_sem_acordo_em_aberto[nome]
        tabela.add_row(
            nome,
            f"{a.auc:.3f}",
            f"{a.gini:.3f}",
            f"{a.ece:.4f}",
            f"{a.captura_30:.1%}",
            f"{frio.auc:.3f}",
        )
    console.print(tabela)
    console.print(f"escolhido: {resultado.escolha.nome} ({resultado.escolha.motivo})")

    pontual, baixo, alto = resultado.diferenca_para_regra
    gravar_resultados(
        {
            "projeto": "Propensao-a-Pagamento",
            "dados": "simulados (base do MIS de Recuperação de Crédito)",
            "modelo_escolhido": resultado.escolha.nome,
            "motivo_da_escolha": resultado.escolha.motivo,
            "teste": {n: asdict(a) for n, a in resultado.teste.items()},
            "teste_sem_acordo_em_aberto": {
                n: asdict(a) for n, a in resultado.teste_sem_acordo_em_aberto.items()
            },
            "diferenca_de_auc_para_a_regra": {
                "pontual": pontual,
                "ic95_baixo": baixo,
                "ic95_alto": alto,
            },
            "importancia_shap": resultado.importancia,
            "taxa_de_pagamento_por_corte_no_teste": resultado.taxa_por_corte_no_teste,
            "linhas": {
                k: cartao.treinado_com[k]
                for k in ("linhas_treino", "linhas_validacao", "linhas_teste")
            },
            "sha256_modelo": cartao.sha256,
        },
        resultados,
    )


@app.command()
@medir("propensao", "monitorar")
def monitorar(
    semente_do_lote: Annotated[int, typer.Option(help="Semente da carteira nova")] = 777,
    contratos: Annotated[int, typer.Option(min=500, max=50_000)] = 4_000,
    pasta_modelo: Annotated[Path, typer.Option()] = PASTA_MODELO,
) -> None:
    """Gera uma carteira nova e compara com a referência do treino."""
    modelo, cartao = carregar(pasta_modelo)
    eventos, _ = montar(Configuracao(contratos=contratos, semente=semente_do_lote))
    lote = montar_base(eventos, [eventos.inicio + pd.DateOffset(months=10)])
    linhas = relatorio(cartao.referencia_de_drift, lote, modelo.prever(lote))
    atual().contar("lidas", len(lote))
    atual().contar("variaveis_em_alerta", sum(linha.situacao.value == "alerta" for linha in linhas))
    tabela = Table(title="Drift contra o treino (PSI)")
    tabela.add_column("variável")
    tabela.add_column("PSI", justify="right")
    tabela.add_column("situação")
    for linha in linhas:
        tabela.add_row(linha.variavel, f"{linha.psi:.3f}", linha.situacao.value)
    console.print(tabela)


@app.command()
def chave() -> None:
    """Gera uma chave de API. A chave vai para o cliente; só o hash fica no servidor."""
    nova = secrets.token_urlsafe(32)
    console.print(f"chave (entregue ao cliente e não guarde): {nova}")
    console.print(f"PROPENSAO_CHAVES_SHA256={hash_da_chave(nova)}")
