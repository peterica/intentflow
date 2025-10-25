.PHONY: up down seed run web venv deps

venv:
	python3 -m venv .venv && . .venv/bin/activate && pip install --upgrade pip

deps:
	. .venv/bin/activate && pip install -r orchestrator/requirements.txt

up:
	docker compose up -d

down:
	docker compose down

seed:
	python intents/importer.py

run:
	. .venv/bin/activate && uvicorn orchestrator.app:app --host 0.0.0.0 --port 8000 --reload

web:
	python -m http.server -d web 5500
