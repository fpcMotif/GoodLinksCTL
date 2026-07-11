PYTHON ?= python3
CLI := PYTHONPATH="$(CURDIR)/src" $(PYTHON) -m goodlinksctl

.PHONY: all check test syntax lint type help-check version-check completions \
	completions-check schemas-check install uninstall

all: check

check: syntax lint type version-check help-check completions-check schemas-check test

test:
	PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$(CURDIR)/src" \
		$(PYTHON) -W error::ResourceWarning -m unittest discover -s tests -p 'test_*.py' -v

syntax:
	PYTHONPYCACHEPREFIX=/tmp/goodlinksctl-pycache $(PYTHON) -m compileall -q src bin/goodlinksctl scripts tests
	sh -n install.sh uninstall.sh

lint:
	uvx --from ruff ruff check src tests scripts bin/goodlinksctl
	uvx --from ruff ruff format --check src tests scripts bin/goodlinksctl

type:
	uvx --from mypy mypy --python-version 3.11 --check-untyped-defs \
		src/goodlinksctl scripts/live_smoke.py bin/goodlinksctl

version-check:
	@version="$$(tr -d '\r\n' < VERSION)"; \
	test "$$version" = "$$(PYTHONPATH="$(CURDIR)/src" $(PYTHON) -c 'import goodlinksctl; print(goodlinksctl.__version__)')"; \
	test "$$version" = "$$( $(PYTHON) -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])' )"

help-check:
	@set -e; \
	for path in \
		'' \
		'links' 'links list' 'links get' 'links current' 'links add' \
		'links update' 'links delete' 'links content' \
		'lists' 'lists list' 'lists query' \
		'tags' 'tags list' \
		'highlights' 'highlights list' 'highlights update' 'highlights export' \
		'auth' 'auth status' 'auth set' 'auth delete' \
		'setup' 'doctor' 'completions' 'schema' 'help' 'version'; do \
		$(CLI) help $$path >/dev/null; \
	done

completions:
	mkdir -p completions
	$(CLI) completions zsh > completions/_goodlinksctl
	$(CLI) completions bash > completions/goodlinksctl.bash
	$(CLI) completions fish > completions/goodlinksctl.fish

completions-check:
	@set -e; \
	tmp=$$(mktemp -d); \
	trap 'rm -rf "$$tmp"' 0 1 2 3 15; \
	$(CLI) completions zsh > "$$tmp/_goodlinksctl"; \
	$(CLI) completions bash > "$$tmp/goodlinksctl.bash"; \
	$(CLI) completions fish > "$$tmp/goodlinksctl.fish"; \
	diff -u completions/_goodlinksctl "$$tmp/_goodlinksctl"; \
	diff -u completions/goodlinksctl.bash "$$tmp/goodlinksctl.bash"; \
	diff -u completions/goodlinksctl.fish "$$tmp/goodlinksctl.fish"

schemas-check:
	@set -e; \
	tmp=$$(mktemp -d); \
	trap 'rm -rf "$$tmp"' 0 1 2 3 15; \
	for name in batch-result error highlight link; do \
		$(CLI) schema $$name > "$$tmp/$$name.schema.json"; \
		$(PYTHON) -c 'import json, sys; expected=json.load(open(sys.argv[1], encoding="utf-8")); actual=json.load(open(sys.argv[2], encoding="utf-8")); raise SystemExit(0 if expected == actual else 1)' \
			"schemas/$$name.schema.json" "$$tmp/$$name.schema.json"; \
	done

install:
	./install.sh

uninstall:
	./uninstall.sh
