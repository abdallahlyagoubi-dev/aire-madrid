.PHONY: setup ingest download build analyze publish app test lint all clean

PY ?= python
INBOX ?= data/inbox

setup:            ## install the package and dev tools
	$(PY) -m pip install -e ".[dev]"

ingest:           ## ingest daily CSVs you downloaded into data/inbox
	aire ingest --from-dir $(INBOX)

download:         ## download from datos.madrid.es and ingest
	aire ingest --download

build:            ## dbt seeds + models + data tests
	aire build

analyze:          ## trends, Madrid Central study, forecast backtest -> reports/
	aire analyze

publish:          ## export marts to data/published for the dashboard
	aire publish

app:              ## run the dashboard
	streamlit run app/streamlit_app.py

test:             ## unit + end-to-end tests
	$(PY) -m pytest -q

lint:
	ruff check src tests app

all: ingest build analyze publish

clean:
	rm -rf data/raw data/bronze data/warehouse.duckdb warehouse/target warehouse/logs
