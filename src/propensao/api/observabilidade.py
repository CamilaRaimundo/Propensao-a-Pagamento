"""Métricas e rastreamento da API.

Métricas no método RED, o que se mede em todo serviço:

* **R**ate: requisições por rota e status;
* **E**rrors: as mesmas, filtradas por status 4xx e 5xx;
* **D**uration: histograma de latência por rota.

Mais uma métrica de negócio: quantos contratos saíram em cada prioridade. Se
a fatia "alta" despencar de um dia para o outro, o modelo ou a carteira
mudou, mesmo com a API respondendo 200.

Cardinalidade controlada: o rótulo de rota é o modelo da rota (`/v1/scores`),
nunca o caminho com valor, e nenhum rótulo carrega referência de contrato.

O rastreamento usa OpenTelemetry. Cada requisição vira um span com o
`correlacao` como atributo, e o id do trace vai para o log. Sem coletor
configurado, os spans são descartados; com `OTEL_EXPORTER_OTLP_ENDPOINT`, vão
para o coletor por OTLP.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter
from prometheus_client import CollectorRegistry, Counter, Histogram

# Faixas de latência em segundos. O SLO de latência (docs/operacao.md) é
# p95 abaixo de 300 ms, então há faixas finas em volta desse valor.
FAIXAS_DE_LATENCIA = (0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1.0, 2.5)


@dataclass(frozen=True)
class Metricas:
    registro: CollectorRegistry
    requisicoes: Counter
    latencia: Histogram
    contratos_por_prioridade: Counter


def criar_metricas() -> Metricas:
    # Registro próprio por aplicação, e não o global: duas instâncias no
    # mesmo processo (como nos testes) não somam contagem uma na outra.
    registro = CollectorRegistry()
    return Metricas(
        registro=registro,
        requisicoes=Counter(
            "propensao_requisicoes",
            "Requisições recebidas, por rota e status.",
            ["rota", "status"],
            registry=registro,
        ),
        latencia=Histogram(
            "propensao_latencia_segundos",
            "Tempo de resposta por rota.",
            ["rota"],
            buckets=FAIXAS_DE_LATENCIA,
            registry=registro,
        ),
        contratos_por_prioridade=Counter(
            "propensao_contratos_pontuados",
            "Contratos pontuados, por prioridade devolvida.",
            ["prioridade"],
            registry=registro,
        ),
    )


def criar_rastreador(exportador: SpanExporter | None = None) -> trace.Tracer:
    """Rastreador da API. O exportador explícito existe para o teste.

    Fora do teste, só exporta quando o coletor está configurado por variável
    de ambiente, como manda o padrão do OpenTelemetry.
    """
    provedor = TracerProvider(resource=Resource.create({"service.name": "propensao-api"}))
    if exportador is None and os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        exportador = OTLPSpanExporter()
    if exportador is not None:
        provedor.add_span_processor(BatchSpanProcessor(exportador))
    return provedor.get_tracer("propensao.api")
