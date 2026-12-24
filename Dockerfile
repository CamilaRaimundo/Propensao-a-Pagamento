# syntax=docker/dockerfile:1
#
# Imagem da API de score da Propensão a Pagamento.
#
# Construir a partir da raiz do repositório:
#
#   docker build --target execucao -t propensao-api .
#
# Decisões:
# * duas etapas: a de construção tem o uv, o git (a biblioteca comum e o MIS de Recuperação de Crédito
#   vêm do GitHub por tag) e compila; a final só tem o Python e o ambiente
#   pronto, sem gerenciador de pacote, git nem compilador. As duas usam o
#   mesmo Python 3.12.16 sobre Debian trixie, para o ambiente copiado rodar
#   igual na final;
# * imagens base fixadas por digest, que não muda por baixo como uma tag;
# * usuário sem privilégio, com UID fixo, e ambiente de propriedade do root:
#   o processo não consegue alterar o próprio código;
# * a imagem padrão (etapa `execucao`) não traz o modelo: ele é montado em
#   /modelo, só leitura, como no docker-compose;
# * a etapa `com-modelo` é a de nuvem: copia o modelo de um contexto de build
#   nomeado, só os dois arquivos, de propriedade do root. Nos dois casos a API
#   confere o hash do modelo contra o cartão antes de carregar:
#
#   docker build --target com-modelo \
#     --build-context modelo=modelos/atual -t propensao-api .

FROM ghcr.io/astral-sh/uv:0.13.9@sha256:d3b601f0c7b118bc1753febf7c41cc80981df678445e0254284eecf84db79a7d AS uv

FROM python:3.12.16-trixie@sha256:6a5147c10864953ec4f0bfb231392018cf6eef451f6226a1355f8009864d4a31 AS construcao
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_FROZEN=1
WORKDIR /app
COPY . .
RUN uv sync --no-dev --no-editable

FROM python:3.12.16-slim-trixie@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS execucao
# libgomp1 é o OpenMP que o LightGBM carrega: sem ele, a API nem importa. O
# upgrade traz a correção de segurança que o Debian já publicou e a imagem base
# ainda não tem. Sem versão presa de propósito: a versão antiga some do
# repositório quando sai a correção, e o build quebraria justo nesse dia. Quem
# confere o resultado é o Grype, no CI.
# hadolint ignore=DL3008
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && apt-get install -y --no-install-recommends libgomp1 \
 && rm -rf /var/lib/apt/lists/*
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
# "modelo" não é etapa deste arquivo: é o contexto de build nomeado que o
# comando passa (--build-context modelo=modelos/atual). O hadolint não
# conhece contexto nomeado e acusa DL3022 só nesta linha.
# hadolint ignore=DL3022
COPY --from=modelo --chown=root:root --chmod=0444 modelo.joblib cartao.json /modelo/
