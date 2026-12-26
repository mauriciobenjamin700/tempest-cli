.DEFAULT_GOAL := help
PACKAGE := tempest_cli

.PHONY: help install check lint fix fmt fmt-check type test audit docs docs-build docs-serve docs-deploy build smoke publish clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

install: ## Sync every dependency group
	uv sync --all-extras --group docs

check: ## Run the gate on itself (lint + fmt-check + type + test)
	uv run tempest-cli check

lint: ## ruff check
	uv run tempest-cli lint

fix: ## Every ruff autofix, then format
	uv run tempest-cli fix

fmt: ## ruff format (writes)
	uv run tempest-cli format

fmt-check: ## ruff format --check
	uv run tempest-cli fmt-check

type: ## mypy
	uv run tempest-cli type

test: ## pytest
	uv run tempest-cli test

docs: docs-build ## Alias of docs-build

docs-build: ## Build the bilingual docs site into ./site/ (strict)
	uv run --group docs mkdocs build --strict

docs-serve: ## Serve the docs locally
	uv run --group docs mkdocs serve

# Run from a clean checkout of origin/main. Builds once (strict, both locales)
# and pushes that directory to gh-pages, which Pages serves as "Deploy from a
# branch". DRY_RUN=1 skips the push.
docs-deploy: ## Build the docs (strict) and push the site to gh-pages. Usage: make docs-deploy [DRY_RUN=1]
	uv run --no-project python scripts/deploy_docs.py $(if $(DRY_RUN),--dry-run)

PIP_AUDIT_VERSION := 2.10.1
AUDIT_IGNORE :=
AUDIT_ARGS ?=

# Audits the committed resolution (`--locked`) with every extra. `--strict`
# fails when a package cannot be audited, so a lookup failure never reads as
# "no advisories". An ID in AUDIT_IGNORE needs its reason written here.
audit: ## Fail on any known advisory in the locked resolution (pip-audit)
	@req=$$(mktemp) && \
		uv export --locked --quiet --all-extras --no-dev --no-hashes --no-emit-project \
			--format requirements-txt -o "$$req" && \
		uvx pip-audit@$(PIP_AUDIT_VERSION) -r "$$req" --disable-pip --no-deps --strict \
			--progress-spinner off $(foreach id,$(AUDIT_IGNORE),--ignore-vuln $(id)) $(AUDIT_ARGS); \
		status=$$?; rm -f "$$req"; exit $$status

build: ## Build sdist + wheel
	uv build

smoke: ## Install the built wheel in a clean venv and import it
	@rm -rf /tmp/$(PACKAGE)-smoke dist
	uv build
	uv venv --python 3.11 /tmp/$(PACKAGE)-smoke
	uv pip install --python /tmp/$(PACKAGE)-smoke/bin/python --quiet "$$(ls dist/*.whl)"
	/tmp/$(PACKAGE)-smoke/bin/python -I -c "import sys, tempest_cli as m, tempest_cli.main; \
		assert m.__version__, 'no __version__'; \
		heavy = {'fastapi', 'sqlalchemy', 'alembic', 'starlette', 'pydantic'}; \
		loaded = {name.split('.')[0] for name in sys.modules}; \
		assert not (heavy & loaded), f'pulled a web framework: {sorted(heavy & loaded)}'; \
		print('Smoke OK · version =', m.__version__)"
	/tmp/$(PACKAGE)-smoke/bin/tempest-cli --version
	@rm -rf /tmp/$(PACKAGE)-smoke

# Run from a clean checkout of the pushed tag. The PyPI token is typed at the
# hidden prompt or piped on stdin, never exported: the script refuses to start
# with UV_PUBLISH_TOKEN in its environment. DRY_RUN=1 does everything except
# the upload and the GitHub Release, and needs no token.
publish: ## Check, build, upload to PyPI and create the GitHub Release. Usage: make publish VERSION=X.Y.Z [DRY_RUN=1]
	@test -n "$(VERSION)" || (echo 'Usage: make publish VERSION=X.Y.Z [DRY_RUN=1]'; exit 1)
	uv run --no-project python scripts/publish.py --version $(VERSION) $(if $(DRY_RUN),--dry-run)

clean: ## Remove build and cache artifacts
	rm -rf dist build site .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage
