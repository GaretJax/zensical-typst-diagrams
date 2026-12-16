.DEFAULT_GOAL := help

UV ?= uv
RUN := $(UV) run --locked
CONFIG := zensical.toml
SERVE_ARGS ?=

.PHONY: help setup lint build test docs serve check clean

help:
	@printf '%s\n' \
	  'make setup  Install locked development dependencies' \
	  'make build  Build a wheel and source distribution' \
	  'make docs   Build the documentation site' \
	  'make serve  Preview the docs (SERVE_ARGS for Zensical options)' \
	  'make check  Lint and exercise the installed wheel, runtime and site' \
	  'make clean  Remove generated docs and distribution files'

setup:
	$(UV) sync --locked

lint:
	$(RUN) ruff check src tests ci
	$(RUN) ruff format --check src tests ci

build:
	$(UV) build --clear

test: build
	$(RUN) python -m unittest discover -s ci
	$(RUN) python ci/release.py artifacts
	UV="$(UV)" sh ci/check.sh

docs:
	$(RUN) zensical-typst-diagrams build -f $(CONFIG) --clean --strict

serve:
	$(RUN) zensical-typst-diagrams serve -f $(CONFIG) $(SERVE_ARGS)

check: lint test

clean:
	rm -rf dist .ruff_cache .cache .artifacts/docs
