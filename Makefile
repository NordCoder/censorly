.PHONY: test test-go test-python test-web build-web
test: test-go test-python test-web
test-go:
	cd apps/server && go test ./... && go vet ./...
test-python:
	python -m pip install -e './apps/compiler[dev]'
	python -m pytest apps/compiler/tests
test-web:
	cd apps/web && npm install --no-audit --no-fund && npm test
build-web:
	cd apps/web && npm install --no-audit --no-fund && npm run build
