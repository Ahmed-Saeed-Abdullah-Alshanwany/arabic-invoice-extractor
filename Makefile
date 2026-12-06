.PHONY: install lint test eval api ui samples

install:
	python -m pip install -r requirements.txt -r requirements-dev.txt

lint:
	ruff check .
	ruff format --check .

test:
	pytest

eval:
	python -m invoice_extractor.eval data/samples

samples:
	python scripts/generate_samples.py

api:
	uvicorn invoice_extractor.api:app --reload --port 8000

ui:
	streamlit run streamlit_app.py
