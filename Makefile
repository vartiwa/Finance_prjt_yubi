.PHONY: install test demo sim run server docker-build docker-run

install:
	pip install -r requirements.txt

test:
	pytest -v

demo:
	python -m src.main --mode demo

sim:
	python -m src.main --mode sim --days 504

run:
	pytest -v && python -m src.main --mode all

server:
	python -m src.main --mode server --port 8000

docker-build:
	docker build -t aegis-pm:latest .

docker-run:
	docker run --rm -p 8000:8000 aegis-pm:latest
