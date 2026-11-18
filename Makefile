.PHONY: help install test lint build release release-check clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-15s\033[0m %s\n", $$1, $$2}'

install: ## Install sheetmap and its development tools
	uv sync

test: ## Run the tests
	uv run python -m unittest discover -s tests -v

lint: ## Lint and check formatting
	uv run ruff check src tests scripts
	uv run ruff format --check src tests scripts

build: ## Build the sdist and wheel into dist/
	uv build --clear

release-check: ## Build a release for VERSION without tagging, e.g. make release-check VERSION=0.1.0
	@test -n "$(VERSION)" || (echo "Usage: make release-check VERSION=0.1.0" && exit 1)
	SETUPTOOLS_SCM_PRETEND_VERSION=$(VERSION) uv build --clear

release: ## Tag VERSION and push it, which publishes to PyPI, e.g. make release VERSION=0.1.0
	@python3 scripts/release.py "$(VERSION)"

clean: ## Remove build output
	rm -rf dist build src/*.egg-info
