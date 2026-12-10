# Hardened multi-stage image for outside-in-api (FastAPI backend).
#
# IMPORTANT: Build from the REPOSITORY ROOT so both `agents/` and `api/` are in
# the Docker build context:
#   docker build -f api/Dockerfile \
#     --build-arg PIP_INDEX_URL="$PIP_INDEX_URL" \
#     --build-arg APP_VERSION="0.1.0" \
#     -t outside-in-api:0.1.0 .
#
# PIP_INDEX_URL is required and must never be hardcoded to public PyPI or an
# internal credentialed URL in source control.

FROM python:3.14-slim AS build
ARG PIP_INDEX_URL
WORKDIR /w
COPY agents/ /w/agents/
COPY api/requirements.txt /w/api/requirements.txt
RUN : "${PIP_INDEX_URL:?must be set to the configured package index}" \
    && PIP_INDEX_URL="$PIP_INDEX_URL" python -m pip install --no-cache-dir --index-url "$PIP_INDEX_URL" "pip>=26.0" \
    && PIP_INDEX_URL="$PIP_INDEX_URL" python -m pip install --no-cache-dir --index-url "$PIP_INDEX_URL" --prefix=/install -r /w/api/requirements.txt \
    && PIP_INDEX_URL="$PIP_INDEX_URL" python -m pip install --no-cache-dir --index-url "$PIP_INDEX_URL" --prefix=/install /w/agents

FROM python:3.14-slim
ARG APP_VERSION=0.1.0
ENV APP_VERSION=$APP_VERSION PYTHONUNBUFFERED=1
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=build /install /usr/local
RUN python -m pip uninstall -y pip && rm -rf /root/.cache/pip
WORKDIR /srv
COPY --chown=10001:10001 api/app ./app
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
