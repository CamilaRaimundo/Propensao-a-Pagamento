# syntax=docker/dockerfile:1
#
# Imagem da API de score do P5.
#
# Construir a partir da RAIZ do repositório, porque o projeto depende do
# pacote comum e do P1 no workspace:
#
#   docker build -f p5-propensao-pagamento/Dockerfile --target execucao -t propensao-api .
#
# Decisões:
# * duas etapas: a de construção tem o uv e compila; a final só tem o Python e
#   o ambiente pronto, sem gerenciador de pacote nem compilador;
# * imagens base fixadas por digest, que não muda por baixo como uma tag;
#   o Dependabot propõe a atualização;
# * usuário sem privilégio, com UID fixo, e ambiente de propriedade do root:
#   o processo não consegue alterar o próprio código;
# * a imagem padrão (etapa `execucao`) não traz o modelo: ele é montado em
#   /modelo, só leitura, como no docker-compose;
# * a etapa `com-modelo` é a de nuvem: copia o modelo de um contexto de build
#   nomeado, só os dois arquivos, de propriedade do root. Nos dois casos a API
#   confere o hash do modelo contra o cartão antes de carregar:
#
#   docker build -f p5-propensao-pagamento/Dockerfile --target com-modelo \
#     --build-context modelo=p5-propensao-pagamento/modelos/atual -t propensao-api .

FROM ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d AS uv

FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS construcao
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_FROZEN=1
WORKDIR /app
COPY . .
RUN uv sync --no-dev --no-editable --package propensao-pagamento

FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b AS execucao
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
COPY --from=construcao --chown=root:root /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    LOG_JSON=1 \
    PROPENSAO_MODELO=/modelo
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
ENTRYPOINT ["uvicorn", "--factory", "propensao.api.app:criar_app", \
            "--host", "0.0.0.0", "--port", "8000", \
            "--no-server-header", "--proxy-headers", "--timeout-graceful-shutdown", "20"]

FROM execucao AS com-modelo
COPY --from=modelo --chown=root:root --chmod=0444 modelo.joblib cartao.json /modelo/
