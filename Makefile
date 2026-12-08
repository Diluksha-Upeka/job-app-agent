.PHONY: install dev test lint fix api ui cli graph docker clean

install:
	python -m pip install -e .

dev:
	python -m pip install -e ".[dev]"

test:
	pytest

lint:
	ruff check src api tests app.py

fix:
	ruff check --fix src api tests app.py

api:
	uvicorn api.main:app --reload --port 8000

ui:
	streamlit run app.py

graph:
	python -m job_agent.cli --graph

docker:
	docker compose up --build

clean:
	rm -rf .pytest_cache .ruff_cache **/__pycache__ data/*.sqlite*
