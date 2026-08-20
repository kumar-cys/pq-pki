# Makefile for PQ-PKI system

.PHONY: build up down test load-test k8s-deploy k8s-delete logs clean

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

test:
	pip install oqs requests --quiet
	python tests/integration_test.py

load-test:
	pip install locust --quiet
	locust -f tests/locustfile.py --headless -u 1000 -r 50 -t 60s --host http://localhost

k8s-deploy:
	kubectl apply -f k8s/

k8s-delete:
	kubectl delete -f k8s/

logs:
	docker compose logs -f

clean:
	docker compose down -v --rmi all --remove-orphans
