.PHONY: test test-go check-go-format fmt-go test-python test-web build-web
test: test-go test-python test-web
check-go-format:
	cd apps/server && gofmt -d . && test -z "$(gofmt -l .)"
fmt-go:
	cd apps/server && gofmt -w .
test-go: check-go-format
	cd apps/server && go test ./... && go vet ./...
test-python:
	python -m pip install -e './apps/compiler[dev]'
	python -m pytest apps/compiler/tests
test-web:
	cd apps/web && npm install --no-audit --no-fund && npm test
build-web:
	cd apps/web && npm install --no-audit --no-fund && npm run build
