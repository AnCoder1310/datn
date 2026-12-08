.PHONY: run voice-ollama test lint format typecheck check clean

run:
	uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000

voice-ollama:
	OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1 OLLAMA_MODELS="$(CURDIR)/data/voice-models/ollama" ollama serve

test:
	pytest tests/ -v

lint:
	ruff check backend/ tests/

format:
	ruff format backend/ tests/

typecheck:
	mypy backend/

check: lint test

clean:
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type d -name .pytest_cache -exec rm -rf {} +
	find . -type d -name .ruff_cache -exec rm -rf {} +
