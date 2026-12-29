.PHONY: up down seed run web venv deps build logs ps health clean rebuild eval eval-gate preflight reseed

# Python 환경
venv:
	python3 -m venv .venv && . .venv/bin/activate && pip install --upgrade pip

deps:
	. .venv/bin/activate && pip install -r orchestrator/requirements.txt

# Docker 명령어
up:
	docker compose up -d

down:
	docker compose down

build:
	docker compose build

rebuild:
	docker compose build --no-cache

logs:
	docker compose logs -f orchestrator

ps:
	docker compose ps

health:
	@echo "Checking Orchestrator health..."
	@curl -s http://localhost:8000/health | jq .
	@echo "\nChecking Weaviate health..."
	@curl -s http://localhost:8080/v1/.well-known/ready | jq .

clean:
	docker compose down -v
	docker rmi intentflow-dev-orchestrator || true

# 애플리케이션
seed:
	python intents/importer.py

run:
	. .venv/bin/activate && uvicorn orchestrator.app:app --host 0.0.0.0 --port 8000 --reload

web:
	python -m http.server -d web 5500

# 오프라인 평가 (docs/PHASE3_EVAL_REPORT.md) - 네트워크·모델·유료 API 불필요
PYTHON ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)

eval:
	PYTHONPATH=.:orchestrator $(PYTHON) -m orchestrator.eval.run_eval --mode both

# 기준선보다 낮아진 지표가 있으면 exit 1
eval-gate:
	PYTHONPATH=.:orchestrator $(PYTHON) -m orchestrator.eval.run_eval --mode after --gate --baseline orchestrator/eval/baseline.json

# v1.0.0 배포 검증 (docs/PHASE17_DEPLOY_VERIFICATION.md)
# 읽기만 한다. 경고도 실패로 보려면 make preflight ARGS=--strict
preflight:
	PYTHONPATH=. $(PYTHON) -m scripts.preflight_v1 $(ARGS)

# 인자가 없으면 계획만 보여 준다. 실제 적재: make reseed ARGS="--apply --smoke"
reseed:
	PYTHONPATH=. $(PYTHON) -m scripts.reseed_intents $(ARGS)
