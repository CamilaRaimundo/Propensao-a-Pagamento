# Modelo de ameaças da API de score

Feito pelas quatro perguntas de Shostack: o que estamos construindo, o que pode
dar errado, o que fazemos a respeito e se ficou bom. Categorias STRIDE, e
LINDDUN para privacidade.

## O que estamos construindo

```mermaid
flowchart LR
    C[Sistema da operação<br/>cliente da API] -- HTTPS + X-API-Key --> G[Gateway / proxy TLS]
    G --> A[API de score<br/>contêiner só leitura]
    A -- lê, só leitura --> M[(modelo.joblib<br/>+ cartao.json)]
    A -- /metrics, rede interna --> P[Prometheus]
    A -- OTLP --> O[Coletor de traces]
```

Fronteiras de confiança: entre o cliente e o gateway (internet ou rede da
empresa), e entre quem publica o modelo e a API (o arquivo do modelo é código,
porque o joblib usa pickle).

## O que pode dar errado, e o que foi feito

| STRIDE | Ameaça | Controle | Prova |
| --- | --- | --- | --- |
| Falsificação | chamar a API sem ser cliente | chave por cliente, servidor guarda só o SHA-256, comparação em tempo constante | `tests/api/test_api.py::TestAutenticacao` |
| Adulteração | trocar o `modelo.joblib` por um pickle malicioso | hash do arquivo conferido contra o cartão antes de carregar; volume só leitura; imagem sem root | `test_artefato_adulterado_nao_carrega` |
| Adulteração | mandar campo a mais para influenciar o score (mass assignment) | contrato com `extra="forbid"` e domínio fechado | `test_campo_fora_do_contrato_e_recusado` |
| Repúdio | não saber quem chamou e quando | log JSON com correlação e trace, por requisição | `test_cada_requisicao_vira_um_span_com_a_correlacao` |
| Divulgação | erro devolver detalhe interno ou ecoar dado enviado | Problem Details com mensagem genérica; validação não devolve o valor | `test_422_lista_o_campo_sem_ecoar_o_valor` |
| Divulgação | métrica vazar referência de contrato | rótulo só por rota modelo e prioridade | `test_referencia_de_contrato_nao_vai_para_metrica` |
| Negação de serviço | lote gigante ou chamadas em rajada | 500 contratos por lote, 1 MB por corpo, 60 chamadas por minuto por chave, limite de CPU e memória no contêiner | `TestLimiteDoCorpo`, `TestLimite` |
| Negação de serviço | caminho inventado criar série de métrica sem fim | rota desconhecida vira `outra` | `test_caminho_inventado_nao_cria_serie_nova` |
| Elevação | processo escrever no próprio código | ambiente de propriedade do root, usuário 10001, sem capacidades, sem nova escalada | job `conteiner` do CI |

## Privacidade (LINDDUN)

- **Identificação e vinculação:** o contrato da API não tem nome, documento nem
  telefone; a referência é opaca e não vai para log nem métrica.
- **Decisão automatizada:** o cartão do modelo proíbe concessão de crédito,
  desconto sem revisão humana e qualquer decisão sem direito de revisão
  (LGPD, art. 20). O score ordena a fila; uma pessoa decide.
- **Não conformidade:** o treino usa dado simulado; com dado real, o tratamento
  se apoia no exercício regular de direito de cobrança e exige RIPD.

## O que ficou de fora, de propósito

- TLS termina no gateway, não na API (a API escuta só na rede interna).
- O limite de requisições é por réplica, em memória. Com mais de uma réplica,
  ele iria para um armazenamento compartilhado (Redis ou Valkey).
- Não há OAuth: o cliente é sistema, não pessoa. Com mais clientes ou escopos,
  a chave daria lugar a client credentials com JWT de vida curta.

## Ficou bom?

Cada linha da tabela tem um teste que falha se o controle sumir. O CI ainda
roda Semgrep, Bandit, pip-audit, gitleaks, hadolint e Grype na imagem.
