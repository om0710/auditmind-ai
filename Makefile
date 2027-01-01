.PHONY: db db-stop migrate api web test lint
ENV = set -a; . ./.env; set +a;
db:
	infrastructure/scripts/local_db.sh start
db-stop:
	infrastructure/scripts/local_db.sh stop
graph-db:
	$(ENV) infrastructure/scripts/local_neo4j.sh start
graph-db-stop:
	$(ENV) infrastructure/scripts/local_neo4j.sh stop
migrate:
	$(ENV) cd backend && uv run alembic upgrade head
api:
	$(ENV) cd backend && uv run uvicorn app.main:app --reload --port 8000 --no-proxy-headers
web:
	cd frontend && npm run dev
test:
	cd backend && uv run pytest -q
eval:
	cd backend && uv run python -m app.evaluation.benchmark && BENCHMARK=1 uv run pytest -q tests/test_benchmark_run.py
load:
	cd backend && uv run python -m app.evaluation.load
lint:
	cd backend && uv run ruff check .
	cd frontend && npm run typecheck
worker:
	$(ENV) cd backend && uv run python -m app.workers.documents
process:
	$(ENV) cd backend && uv run python -m app.workers.documents --once
investigator:
	$(ENV) cd backend && uv run python -m app.workers.investigations
types:
	$(ENV) cd backend && uv run python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > ../.local/openapi.json
	cd frontend && npx --yes openapi-typescript@7.13.0 ../.local/openapi.json -o types/openapi.ts
seed:
	$(ENV) cd backend && uv run python -m app.demo.seed
