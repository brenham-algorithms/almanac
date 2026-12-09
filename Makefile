.PHONY: lint mypy isort test integration

lint:
	black . --check

mypy:
	mypy .

isort:
	isort . --check-only --diff

test:
	pytest -v -s

integration:
	pytest -v -s -m integration
