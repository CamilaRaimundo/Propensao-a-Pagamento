# Erros da API

Todo erro sai em `application/problem+json` (RFC 9457). O campo `type` aponta
para a seção desta página, `detail` diz o que houve e `instance` traz a
correlação da requisição, a mesma do cabeçalho `X-Request-ID` e do log.

```json
{
  "type": "https://github.com/CamilaRaimundo/Propensao-a-Pagamento/blob/main/docs/erros.md#422",
  "title": "Entrada fora do contrato",
  "status": 422,
  "detail": "a entrada não segue o contrato",
  "instance": "urn:requisicao:1f0c...",
  "erros": [{"campo": "contratos.0.saldo", "motivo": "greater_than_equal"}]
}
```

O valor recebido nunca volta na resposta, nem quando ele é a causa do erro.

## 400

Requisição inválida. Corrigir o pedido; repetir igual não resolve.

## 401

Chave ausente ou inválida. Mandar a chave no cabeçalho `X-API-Key`. A resposta
é a mesma nos dois casos, para não dizer a um estranho qual deles aconteceu.

## 404

A rota não existe. A documentação interativa fica desligada em produção.

## 405

A rota existe, mas não com esse método. O score é `POST /v1/scores`.

## 413

O corpo passa de 1 MB ou não declara o tamanho. Dividir em lotes de até 500
contratos.

## 415

Mandar `Content-Type: application/json`.

## 422

Campo faltando, fora da faixa ou que não está no contrato. `erros` lista até 20
campos com o motivo. Campo a mais também é recusado: assim um dado pessoal
enviado por engano não entra.

## 429

Limite de chamadas por chave em 60 segundos. Esperar o tempo de `Retry-After`.

## 500

Falha nossa. O detalhe fica só no log interno; informar o `instance` para
localizar a requisição. O passo a passo de quem opera está em
[operacao.md](operacao.md#erro-5xx).
