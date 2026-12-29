.PHONY: up down seed run web venv deps build logs ps health clean rebuild eval eval-gate eval-multiturn eval-tools preflight reseed edge-e2e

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

# 후속 발화 세트 (docs/PHASE19_MULTITURN.md). 골든셋 기준선과 따로 비교한다.
eval-multiturn:
	PYTHONPATH=.:orchestrator $(PYTHON) -m orchestrator.eval.run_eval --mode after --gate \
		--golden orchestrator/eval/phase19_multiturn_set.jsonl --baseline orchestrator/eval/phase19_multiturn_baseline.json

# Phase 20의 Tool 세트 (docs/PHASE20_TOOLS_AND_INFO_LATENCY.md)
eval-tools:
	PYTHONPATH=.:orchestrator $(PYTHON) -m orchestrator.eval.run_eval --mode after --gate \
		--golden orchestrator/eval/phase20_tools_set.jsonl --baseline orchestrator/eval/phase20_tools_baseline.json

# v1.0.0 배포 검증 (docs/PHASE17_DEPLOY_VERIFICATION.md)
# 읽기만 한다. 경고도 실패로 보려면 make preflight ARGS=--strict
preflight:
	PYTHONPATH=. $(PYTHON) -m scripts.preflight_v1 $(ARGS)

# 인자가 없으면 계획만 보여 준다. 실제 적재: make reseed ARGS="--apply --smoke"
reseed:
	PYTHONPATH=. $(PYTHON) -m scripts.reseed_intents $(ARGS)

# Edge–Cloud E2E 시뮬레이터 (docs/PHASE18_EDGE_E2E.md). 인자가 없으면 서버 없이 --mock으로 돈다.
# 서버 대상: EDGE_KEY=... make edge-e2e ARGS="--base-url http://localhost:8000"
edge-e2e:
	@PYTHONPATH=. $(PYTHON) -m scripts.edge_e2e_sim $(or $(ARGS),--mock)
