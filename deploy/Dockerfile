FROM python:3.11-slim AS api
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src/ src/
COPY models/manifest.json models/manifest.json
ARG EXTRAS=server
RUN pip install --no-cache-dir ".[${EXTRAS}]"
COPY apps/__init__.py apps/
COPY apps/api/*.py apps/api/
RUN mkdir -p apps/web
RUN python -m apps.api.schema

FROM node:22-slim AS web
WORKDIR /web
COPY apps/web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/index.html apps/web/tsconfig.json ./
COPY apps/web/src/ src/
COPY --from=api /app/apps/web/openapi.json .
RUN npm run build

FROM api AS local
COPY --from=web /web/dist apps/web/dist
COPY tests/fixtures/synthetic/ tests/fixtures/synthetic/
ENV PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
USER 10001:10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]
