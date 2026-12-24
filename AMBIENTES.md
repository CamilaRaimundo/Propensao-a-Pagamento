# Homologação e produção

| Ambiente | Branch | Onde | Para quê |
| --- | --- | --- | --- |
| Homologação | `develop` | prévia na Vercel, com acesso restrito à autora | integrar e validar antes de publicar |
| Produção | `main` | [propensao-a-pagamento.vercel.app](https://propensao-a-pagamento.vercel.app) | o que está no ar e o que os outros repositórios instalam |

São as duas únicas branches, e nenhuma pode ser apagada nem ter o histórico
reescrito. A `main` só recebe pull request vindo da `develop`.

## O que barra uma promoção

O pull request só entra com tudo verde:

- **Qualidade:** estilo, formato, `mypy --strict` e testes com cobertura mínima.
- **Segurança:** segredo no histórico, autoria, OSV-Scanner, `pip-audit`,
  Semgrep, Bandit e CodeQL.
- **Esteira:** actionlint e zizmor sobre os próprios workflows.
- Os testes próprios deste repositório, descritos em
  [`ci.yml`](.github/workflows/ci.yml).

A esteira de segurança roda de novo toda segunda-feira, mesmo sem mudança.
Teste que falha é investigado e corrigido na causa; ele não é desligado nem
tem o limite afrouxado para passar.

## Publicar

A publicação sai sempre da `main`, depois do merge. A de homologação sai da
`develop`. Cada uma fica registrada em **Deployments**, no GitHub, com o
endereço e o commit.

Para desfazer, o caminho rápido é promover na Vercel a publicação anterior; o
definitivo é um `git revert` que passa pelo mesmo pull request.
