IMAGE ?= ccm:dev
RELEASE ?= ccm
NAMESPACE ?= case-management

.PHONY: help sync lint image deploy undeploy dev logs pods tutorial-up tutorial-down tutorial-test monitoring-up monitoring-down

help:
	@echo "Targets:"
	@echo "  sync      - uv sync the workspace"
	@echo "  lint      - ruff lint"
	@echo "  image     - build the container image ($(IMAGE))"
	@echo "  deploy    - helm upgrade --install to Kubernetes (needs OPENAI_API_KEY)"
	@echo "  undeploy  - helm uninstall"
	@echo "  dev       - run everything locally via 'dapr run -f dapr/dapr.yaml'"
	@echo "  pods      - kubectl get pods"
	@echo "  logs      - tail logs of the case-service"
	@echo "  tutorial-up   - run the Dapr-free baseline with Docker Compose"
	@echo "  tutorial-down - remove the disposable tutorial containers"
	@echo "  tutorial-test - run all tests, including the tutorial baseline"
	@echo "  monitoring-up   - run the chapter 3 stack with Prometheus and Grafana"
	@echo "  monitoring-down - remove the chapter 3 stack and its disposable state"
	@echo "  storage-reset CONTEXT=... - delete tutorial data and restore chapter 5's disposable baseline"

sync:
	uv sync

lint:
	uv run ruff check .

image:
	IMAGE=$(IMAGE) ./scripts/build-image.sh

deploy:
	IMAGE_REPO=$(firstword $(subst :, ,$(IMAGE))) IMAGE_TAG=$(lastword $(subst :, ,$(IMAGE))) \
	RELEASE=$(RELEASE) NAMESPACE=$(NAMESPACE) ./scripts/deploy.sh

undeploy:
	helm -n $(NAMESPACE) uninstall $(RELEASE)

dev:
	./scripts/dev.sh

pods:
	kubectl -n $(NAMESPACE) get pods

logs:
	kubectl -n $(NAMESPACE) logs -l app.kubernetes.io/component=case-service -c case-service -f

tutorial-up:
	docker compose -f compose.kubernetes.yaml up --build --wait

tutorial-down:
	docker compose -f compose.kubernetes.yaml down --volumes

tutorial-test:
	uv run pytest

monitoring-up:
	docker compose -f compose.kubernetes.yaml -f compose.monitoring.yaml up --build --wait

monitoring-down:
	docker compose -f compose.kubernetes.yaml -f compose.monitoring.yaml down --volumes

.PHONY: storage-reset
storage-reset:
	@test -n "$(CONTEXT)" || { echo 'Specify your local context: make storage-reset CONTEXT=orbstack'; exit 1; }
	sh scripts/tutorial-storage-reset.sh "$(CONTEXT)"
