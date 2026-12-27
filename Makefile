.PHONY: install seed index run-api run-ui ask test lint eval docker-build up down

install:        ## dev install (API + embeddings + UI + test tools)
	pip install -e ".[all]"

seed:           ## create the sample database
	t2sql seed

index:          ## index schema + few-shot examples into Qdrant
	t2sql index

run-api:        ## start the HTTP API on :8000
	t2sql serve

run-ui:         ## start the Streamlit UI (in-process mode unless API_URL is set)
	streamlit run ui/app.py

ask:            ## make ask Q="top 5 products by revenue"
	t2sql ask $(Q)

test:           ## offline unit + API tests (no API key or model download needed)
	python -m pytest

lint:
	ruff check .

eval:           ## execution-accuracy eval against real Groq (needs GROQ_API_KEY)
	python evals/run_eval.py --min-accuracy 0.8

docker-build:
	docker build -t t2sql:latest .

up:
	docker compose up --build -d

down:
	docker compose down
