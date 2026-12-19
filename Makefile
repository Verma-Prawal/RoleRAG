.PHONY: install run test coverage eval ablation ragas lint check up down logs traffic docker-build

install:
	pip install -r requirements-dev.txt

run:
	uvicorn app.api:app --reload --port 8000

test:
	python -m pytest

coverage:
	python -m pytest --cov --cov-report=term --cov-report=html   # HTML report in htmlcov/index.html

eval:
	python -m eval.evaluate

ablation:
	python -m eval.ablation

ragas:
	python -m eval.run_ragas

lint:
	ruff check app tests eval

check: lint coverage eval   # everything CI runs, locally

# --- Docker: API + Prometheus + Grafana ---
docker-build:
	docker build -t rolerag:latest .

up:
	docker compose up -d --build
	@echo "API http://localhost:8000 | Prometheus http://localhost:9090 | Grafana http://localhost:3000 (admin/admin)"

down:
	docker compose down

logs:
	docker compose logs -f api

traffic:
	docker compose --profile loadgen run --rm loadgen
