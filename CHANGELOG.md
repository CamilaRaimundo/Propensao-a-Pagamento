# Mudanças

O que mudou em cada publicação, da mais nova para a mais antiga.

## 24/12/2026

### Novo

- Pilha local com API, Prometheus e Grafana (`docker compose --profile observabilidade up`), com painel de SLO e alertas testados.
- O CI sobe a pilha, roda a fumaça de ponta a ponta e faz a varredura ativa do OWASP ZAP na API.
- [docs/erros.md](docs/erros.md): cada erro da API e o que fazer com ele.
- Segurança em esteira própria: segredos e autoria no histórico, OSV-Scanner e `pip-audit`, Semgrep e Bandit, e CodeQL, a cada mudança e toda semana.
- Teste dinâmico do site com o OWASP ZAP, toda semana.
- O site manda `Cross-Origin-Embedder-Policy`, o único aviso que restava na varredura do ZAP.
- Site com favicon em todos os formatos, imagem de compartilhamento, página 404, mapa do site, seção de método e limites e espaçamento revisto no celular.
- `AMBIENTES.md`: como a homologação (`develop`) vira produção (`main`).

### Mudou

- Logs, métricas e textos usam o nome do projeto, no lugar do código interno.

### Corrigido

- A imagem da API não subia: faltava o `libgomp1`, que o LightGBM carrega. Agora o CI sobe o contêiner e chama a API, e não só constrói a imagem.
- Imagem base atualizada, com as correções de segurança do Debian aplicadas no build.
- O campo `type` dos erros apontava para uma página que não existia mais.
- A API agora manda `Cross-Origin-Resource-Policy`, o único aviso que restava na varredura do ZAP.

## 05/12/2026

- Primeira publicação em repositório próprio.
