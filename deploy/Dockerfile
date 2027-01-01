# Public view-only demo in one container: website, API, PostgreSQL and made-up data.
# Nothing can be changed by visitors, so the data is built into the image.
FROM node:22-slim AS web
WORKDIR /srv
ENV NEXT_TELEMETRY_DISABLED=1 API_URL=http://127.0.0.1:8000
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 LC_ALL=C.UTF-8
RUN apt-get update && apt-get install -y --no-install-recommends \
    postgresql postgresql-17-pgvector tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv
COPY --from=web /usr/local/bin/node /usr/local/bin/node
RUN useradd --create-home app && mkdir /srv/backend /srv/web /srv/state && chown app /srv/state
WORKDIR /srv/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev
COPY backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY backend/app ./app
COPY --from=web /srv/.next/standalone /srv/web
COPY --from=web /srv/.next/static /srv/web/.next/static
COPY deploy/build_demo.sh deploy/build_demo.py deploy/start.sh /srv/
USER app
RUN bash /srv/build_demo.sh
EXPOSE 10000
CMD ["bash", "/srv/start.sh"]
