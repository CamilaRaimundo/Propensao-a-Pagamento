# Propensão a Pagamento

[![CI](https://github.com/CamilaRaimundo/Propensao-a-Pagamento/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/CamilaRaimundo/Propensao-a-Pagamento/actions/workflows/ci.yml)

Parte do [Portfólio de Ciência de Dados](https://github.com/CamilaRaimundo/Portfolio-Ciencia-de-Dados) de Camila Pereira Raimundo. Site do projeto: [propensao-a-pagamento.vercel.app](https://propensao-a-pagamento.vercel.app).

Modelo que prevê quais contratos de uma carteira de cobrança vão pagar nos
próximos 30 dias, para a operação acionar primeiro quem tem mais chance. Vai
do dado montado no ponto do tempo até uma API com autenticação, explicação de
cada score e monitoramento de drift.

> **Dados simulados.** A carteira vem do gerador do MIS de Recuperação de Crédito, com semente fixa. Os
> números abaixo valem para essa base e não descrevem nenhuma operação real.

![Ganho de 0,059 de AUC sobre a regra, com intervalo de 0,053 a 0,065.](docs/resultado.png)

## Por que este projeto existe

As vagas de cientista de dados pleno pedem três coisas que notebook nenhum
mostra: **validação no tempo**, **modelo comparado com a regra que já existe**
e **modelo em produção com monitoramento**. Este projeto faz as três, e mostra
também onde o modelo não funciona.

## O que está medido

Base com 8.000 contratos e 10 cortes mensais, semente 20261016. Os números
saem de `resultados/resultados.json`, gravado pelo comando `treinar`.

| Candidato | AUC | Gini | KS | ECE | Captura no top 30% |
| --- | ---: | ---: | ---: | ---: | ---: |
| Regra da operação | 0,872 | 0,745 | 0,706 | 0,0313 | 81,7% |
| Regressão logística | 0,918 | 0,836 | 0,785 | 0,0227 | 87,9% |
| **LightGBM (escolhido)** | **0,931** | **0,863** | **0,833** | **0,0090** | **89,0%** |

- Diferença de AUC para a regra: **+0,059**, com intervalo de 95% por
  bootstrap de **0,053 a 0,065**. O intervalo não encosta no zero, então o
  ganho não é sorte da amostra.
- Linhas: 48.000 de treino, 16.000 de validação e 16.000 de teste, divididas
  pelo tempo.

### O resultado que a média esconde

Separando os contratos **sem acordo em andamento** (taxa de pagamento de 4,5%),
o AUC do LightGBM cai para **0,608** e o da regra para **0,512**, quase o
acaso. A maior parte do desempenho geral vem de quem já tem parcela a vencer.
Para a operação, isso quer dizer: o modelo organiza bem a fila de quem já
negociou, e ajuda pouco a achar quem vai negociar do zero. Está escrito no
cartão do modelo, em "limites".

### O que mais pesa no score

Contribuição média absoluta (TreeSHAP do próprio LightGBM), normalizada:

| Variável | Peso |
| --- | ---: |
| Dias desde o último pagamento | 48,1% |
| Parcelas em aberto | 19,1% |
| Pagamentos nos últimos 90 dias | 13,0% |
| Dias desde o último contato | 3,8% |
| Dias de atraso no corte | 3,5% |

## Como funciona

```mermaid
flowchart LR
    G[gold do MIS de Recuperação de Crédito<br/>contratos, acionamentos,<br/>acordos, pagamentos] --> B[base no ponto do tempo<br/>1 linha = contrato x corte]
    B --> D[divisão pelo tempo<br/>treino, validação, teste]
    D --> C[3 candidatos]
    C --> E[escolha na validação<br/>Gini com ECE no limite]
    E --> A[artefato + cartão<br/>com SHA-256]
    A --> API[API FastAPI<br/>/v1/scores]
    A --> M[monitoramento<br/>PSI por variável]
    E --> ML[(MLflow<br/>SQLite local)]
```

## Cinco decisões do projeto

**1. Variável só com o passado.** Cada linha é um contrato numa data de corte,
e as variáveis usam só o que aconteceu antes dela. O status final do acordo
("pago", "quebrado") está na base e prevê o pagamento quase perfeitamente,
porque foi escrito depois dele. Ele nunca entra, e um teste prova que cortar
os eventos na data de corte não muda nenhuma variável.

**2. Divisão pelo tempo, não aleatória.** Treino nos seis primeiros cortes,
validação nos dois seguintes e teste nos dois últimos. A divisão aleatória
mistura o mesmo contrato em meses vizinhos dos dois lados e infla o AUC.

**3. O modelo precisa ganhar da regra.** A referência não é o acaso: é a taxa
histórica por faixa de atraso e acordo em aberto, que qualquer área de
cobrança monta numa planilha. Se o modelo não superar isso com intervalo de
confiança acima de zero, não vale o custo de manter.

**4. Calibração antes do ranking.** A probabilidade vira prioridade (alta a
partir de 40%, média a partir de 15%), então ela precisa significar o que diz.
A regra de escolha fica com o maior Gini entre os candidatos com ECE até o
dobro do melhor. Ela também exige Gini mínimo, porque a previsão constante é
perfeitamente calibrada e não ordena nada.

**5. Pickle não é confiável por padrão.** O joblib usa pickle, e carregar
pickle adulterado executa código. O artefato vai com um cartão que guarda o
SHA-256 do arquivo, e a API recusa subir se o hash não bater.

## Monitoramento de drift

O comando `monitorar` gera uma carteira nova, dez meses depois do início, e
compara cada variável com a amostra de referência guardada no cartão:

| Variável | PSI | Situação |
| --- | ---: | --- |
| Dias de atraso no corte | 4,097 | alerta |
| Score | 0,227 | atenção |
| Acordos antes | 0,152 | atenção |
| Demais 12 variáveis | até 0,086 | estável |

O alerta em dias de atraso é o comportamento certo, e mostra um
efeito comum: a carteira envelhece, então o número absoluto de dias cresce
sozinho, enquanto a faixa de atraso (PSI 0,003) fica estável. O próximo passo
seria trocar a variável absoluta por uma relativa ao corte ou retreinar com
cortes mais recentes. O score em "atenção" mostra que a mudança chega à
saída do modelo.

Faixas de leitura do PSI: abaixo de 0,10 estável, até 0,25 atenção, acima
disso alerta.

## A API

| Rota | O que faz |
| --- | --- |
| `GET /health` | o processo está de pé |
| `GET /ready` | o modelo foi carregado e o hash conferido |
| `POST /v1/scores` | score de até 500 contratos, com prioridade e os três fatores que mais pesaram |
| `GET /metrics` | métricas no formato Prometheus, só na rede interna |

Todo erro sai no formato **Problem Details** (RFC 9457, `application/problem+json`),
com `instance` apontando para a correlação da requisição. Erro de validação lista o
campo e o motivo, mas nunca devolve o valor enviado.

Exemplo de resposta para um contrato:

```json
{
  "referencia": "c-001",
  "probabilidade": 0.6812,
  "prioridade": "alta",
  "motivos": [
    {"variavel": "parcelas_em_aberto", "efeito": "aumenta"},
    {"variavel": "dias_desde_ultimo_pagamento", "efeito": "aumenta"},
    {"variavel": "pagamentos_90d", "efeito": "aumenta"}
  ]
}
```

## Operação e observabilidade

- **Métricas RED** (`propensao_requisicoes_total` por rota e status,
  `propensao_latencia_segundos` em histograma) e uma de **negócio**
  (`propensao_contratos_pontuados_total` por prioridade). Rota pelo modelo, nunca
  pelo caminho recebido, para quem varre a API não criar série nova de métrica.
- **Trace OpenTelemetry** por requisição, com a correlação como atributo e o
  `trace_id` no log JSON. Sem coletor, os spans são descartados; com
  `OTEL_EXPORTER_OTLP_ENDPOINT`, vão por OTLP.
- **SLO**: 99,5% sem 5xx e p95 até 300 ms, com alerta por taxa de queima do
  orçamento em duas janelas. Runbook, troca de modelo e rotação de chave em
  [docs/operacao.md](docs/operacao.md); modelo de ameaças em
  [docs/ameacas.md](docs/ameacas.md).
- **Contêiner**: imagem em duas etapas, base por digest, usuário 10001, ambiente
  do root, modelo montado só leitura; no compose, sistema de arquivos só leitura,
  sem capacidades, sem escalada de privilégio e com limite de memória e CPU. O CI
  roda hadolint, gera o SBOM CycloneDX e bloqueia vulnerabilidade alta com correção.
- **Treino e monitoramento** também são medidos: cada execução grava duração e
  contagens em arquivo `.prom` (ver [observabilidade](https://github.com/CamilaRaimundo/Portfolio-Ciencia-de-Dados/blob/main/observabilidade/README.md)).

## Como rodar

```bash
uv sync --all-groups

uv run python -m propensao treinar      # base, três candidatos, escolha, MLflow
uv run python -m propensao monitorar    # PSI de uma carteira nova
uv run python -m propensao chave        # gera chave de API e o hash para o servidor

# API: só o hash da chave fica no servidor
export PROPENSAO_CHAVES_SHA256=<hash mostrado pelo comando chave>
uv run uvicorn --factory propensao.api.app:criar_app --port 8000

# ou em contêiner endurecido (antes: cp .env.example .env e colar o hash da chave)
docker compose --profile api up -d --build

# API com Prometheus (localhost:9090) e painel no Grafana (localhost:3000)
docker compose --profile observabilidade up -d --build

# Execuções registradas
uv run mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db
```

## Como testar

```bash
uv run pytest
```

69 testes, em seis grupos:

| Grupo | O que prova |
| --- | --- |
| Métricas à mão | AUC, KS, Brier e captura conferidos contra conta feita no papel |
| Base e modelo | nenhuma variável enxerga o futuro; status final nunca entra; divisão sem sobreposição; o modelo supera a regra |
| API | 401 sem chave, 429 no limite, campo fora do contrato recusado, cabeçalhos de segurança, documentação desligada |
| Artefato e drift | modelo adulterado não carrega; cartão sem identificador de contrato; carteira mais velha dispara alerta |
| Operação | Problem Details sem eco do valor, 413 acima de 1 MB, métricas RED e de negócio sem dado de contrato, span por requisição, linha de comando de ponta a ponta |
| Pilha | toda métrica citada em alerta ou painel existe na API; alerta aponta para runbook que existe; todo erro da API está em [docs/erros.md](docs/erros.md); compose sem privilégio e só com porta local |

## Segurança e LGPD

- **Autenticação por chave de API.** O servidor guarda só o SHA-256, a
  comparação é em tempo constante e, sem chave configurada, a API não sobe.
- **Limite por chave**, em janela deslizante de 60 segundos.
- **Contrato fechado** (`extra="forbid"`): cada campo tem tipo e faixa, e o
  contrato não tem nome, documento nem telefone. O identificador é uma
  referência opaca do cliente.
- **Log sem corpo**: só rota, status, tempo e ID de correlação.
- **Cabeçalhos**: CSP, HSTS, `nosniff`, `DENY` e `no-store`. A documentação
  interativa fica desligada por padrão.
- **Uso proibido no cartão**: concessão de crédito, desconto individual sem
  revisão humana e qualquer decisão automatizada sem direito de revisão
  (LGPD, art. 20).
- **Equidade não medida**: a base não tem variável sensível, e o cartão diz
  isso em vez de afirmar que o modelo é justo.

## Limites

- Dados simulados: numa carteira real o desempenho será menor.
- O limite de requisições fica em memória, o que basta para uma réplica. Com
  várias, ele iria para um armazenamento compartilhado.
- O retreino é manual. Em produção, o alerta de PSI abriria uma tarefa de
  revisão, não um retreino automático.

## Autora

Camila Pereira Raimundo. [LinkedIn](https://www.linkedin.com/in/camila-pereira-raimundo)
