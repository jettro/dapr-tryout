IMAGE ?= ccm:dev
RELEASE ?= ccm
NAMESPACE ?= case-management

.PHONY: help sync lint image deploy undeploy dev logs pods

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
