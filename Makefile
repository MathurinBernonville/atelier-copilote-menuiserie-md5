BACKEND := backend
VENV := $(BACKEND)/.venv
PYTHON := .venv/bin/python
PORT ?= 8000
LOAD_ENV := set -a; if [ -f .env ]; then . ./.env; fi; set +a
GRAPH_TESTS := tests/test_quote_graph.py tests/test_graph_paths.py tests/test_question_entities.py tests/test_llm_understanding.py tests/test_graph_answer.py tests/test_referential_eval.py

.DEFAULT_GOAL := help
.PHONY: help install db run test test-graph eval

help:
	@echo "make install     crée backend/.venv et installe les dépendances"
	@echo "make db          reconstruit backend/copilote.db depuis data/raw"
	@echo "make run         lance le serveur avec backend/.env (PORT=8000 par défaut)"
	@echo "make test        lance tous les tests du backend"
	@echo "make test-graph  lance seulement les tests du GraphRAG, sans LLM"
	@echo "make eval        pose les 17 questions de test (LLM si backend/.env le permet)"

install:
	python3 -m venv $(VENV)
	$(VENV)/bin/pip install -r $(BACKEND)/requirements.txt

db:
	cd $(BACKEND) && $(PYTHON) -m etl.build_db

run:
	@cd $(BACKEND) && $(LOAD_ENV) && \
	  if [ -n "$$LLM_API_KEY" ]; then echo "LLM : activé ($$LLM_MODEL)"; else echo "LLM : désactivé (pas de LLM_API_KEY dans backend/.env), mode règles"; fi && \
	  echo "Interface : http://127.0.0.1:$(PORT)/" && \
	  .venv/bin/uvicorn app.main:app --reload --port $(PORT)

test:
	cd $(BACKEND) && env -u LLM_API_KEY $(PYTHON) -m pytest -q tests

test-graph:
	cd $(BACKEND) && env -u LLM_API_KEY $(PYTHON) -m pytest -q $(GRAPH_TESTS)

eval:
	@cd $(BACKEND) && $(LOAD_ENV) && $(PYTHON) -m evals.referential
