.PHONY: up down seed run web venv deps build logs ps health clean rebuild models models-dummy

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

# 모델 다운로드
models:
	@echo "📦 모델 다운로드 중..."
	@bash scripts/download_models.sh

models-dummy:
	@echo "🧪 테스트용 더미 모델 생성 중..."
	@bash scripts/create_dummy_models.sh
