# Operação da API de score

Como a API é posta no ar, como se sabe se ela está bem e o que fazer quando
um alerta dispara. As regras de alerta ficam em
[`observabilidade/regras/slo-api.yml`](../observabilidade/regras/slo-api.yml)
e são testadas pelo `promtool` no CI.

## Requisitos não funcionais

| Requisito | Valor | Motivo |
| --- | --- | --- |
| Volume | até 50 mil contratos por dia, em lotes de até 500 | carteira de porte médio, pontuada uma vez por dia antes da fila |
| Latência | p95 até 300 ms por lote de 500 | a fila do dia é montada em minutos, não em segundos |
| Disponibilidade | 99,5% em 30 dias | o score é para o dia; uma falha curta adia a fila, não perde dinheiro |
| Dado pessoal | nenhum no contrato da API | a referência do contrato é opaca para a API |

## SLO

| SLI | Como mede | Meta | Orçamento em 30 dias |
| --- | --- | --- | --- |
| Disponibilidade | requisições a `/v1/scores` sem 5xx sobre o total | 99,5% | 0,5% (cerca de 3 h 36 min de erro contínuo) |
| Latência | p95 de `propensao_latencia_segundos` em `/v1/scores` | 300 ms | 15 minutos seguidos acima disparam chamado |

Erro 4xx não entra no SLI: é o cliente mandando chave errada ou entrada fora do
contrato, e a API está fazendo o certo ao recusar.

Alertas por taxa de queima do orçamento, em duas janelas cada:

| Alerta | Condição | Severidade |
| --- | --- | --- |
| Queima rápida | erro acima de 14,4 x 0,5% em 1 h **e** em 5 min | página |
| Queima lenta | erro acima de 6 x 0,5% em 6 h **e** em 30 min | chamado |
| Latência | p95 acima de 300 ms por 15 min | chamado |
| Sem prioridade alta | nenhum contrato em "alta" em 6 h com volume normal | chamado |

## Pôr no ar

```bash
# 1. Gerar a chave do cliente. A chave vai para o cliente; o hash, para o .env.
uv run python -m propensao chave

# 2. Treinar e gravar modelo e cartão (modelos/atual).
uv run python -m propensao treinar

# 3. Subir a API endurecida (só leitura, sem root, sem capacidades).
docker compose --profile api up -d --build
curl -s localhost:8000/ready

# 4. Com métricas, alertas e painel (Grafana em localhost:3000).
docker compose --profile observabilidade up -d --build
```

O CI sobe essa mesma pilha a cada mudança, roda
[`tests/pilha/fumaca.py`](../tests/pilha/fumaca.py) contra ela e faz a varredura
ativa do OWASP ZAP na API, com chave gerada na hora.

O modelo é montado só leitura em `/modelo`, e a API recusa subir se o hash do
`modelo.joblib` não bater com o cartão. Sem chave configurada, a API também não
sobe.

Na AWS não há volume: o workflow de deploy treina o modelo e constrói a etapa
`com-modelo` do Dockerfile, que copia só `modelo.joblib` e `cartao.json` para
`/modelo`, somente leitura. A conferência de hash é a mesma. Trocar ou voltar o
modelo na nuvem é fazer deploy de outra imagem; a anterior continua no ECR,
imutável, e o circuit breaker do ECS volta sozinho se a nova não ficar pronta.
Infraestrutura e passo a passo em [infra/README.md](../infra/README.md).

## Trocar o modelo (e voltar)

1. Treinar o candidato em outra pasta (`--pasta-modelo modelos/candidato`).
2. Conferir no cartão a métrica no teste e no subgrupo sem acordo, contra o atual.
3. Trocar o volume para a pasta nova e reiniciar o serviço. `/ready` mostra a versão.
4. Voltar é o mesmo passo com a pasta anterior: o modelo antigo nunca é apagado.

## Rotacionar a chave de um cliente

1. Gerar a chave nova e acrescentar o hash dela em `PROPENSAO_CHAVES_SHA256`,
   separado por vírgula. Reiniciar: as duas valem.
2. O cliente troca a chave.
3. Tirar o hash antigo e reiniciar.

## Runbook

### Erro 5xx

1. Mitigar antes de investigar: se começou depois de troca de modelo, voltar o
   modelo anterior (seção acima).
2. Procurar no log JSON pelo `trace_id` ou pela `correlacao` das respostas 500;
   o detalhe da exceção está só no log interno.
3. `/ready` respondendo e `/health` não: processo travado; reiniciar.
4. Registrar linha do tempo e causa; teste de regressão antes de fechar.

### Latência

1. Ver se o volume subiu (`rate(propensao_requisicoes_total[5m])`) ou se o lote
   ficou maior.
2. A explicação por contrato (contribuição do LightGBM) é a parte mais cara: com
   lote de 500, é o primeiro lugar a medir.
3. Limite de CPU e memória do contêiner no compose: conferir se não está
   estrangulando.

### Drift

1. Rodar `uv run python -m propensao monitorar` com a carteira atual.
2. PSI acima de 0,25 em variável forte (`parcelas_em_aberto`,
   `dias_desde_ultimo_pagamento`) pede retreino; em `produto` ou `faixa`,
   conversa com a operação, porque a carteira mudou.
3. Score em alerta sem variável em alerta: o problema pode ser a combinação.
   Medir a taxa de pagamento por faixa de score quando o rótulo chegar.
