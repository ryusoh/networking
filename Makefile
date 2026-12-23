# Usage: make pull ID=<extension_id>
.PHONY: pull precommit precommit-fix precommit-docker fmt fmt-check lint docs-check depcheck lint-fix md-box-check md-latex-check install-dev test test-py type tm-repair sync-check thinking-check bot-pr-check mutate-js mutate-py prune-sync-caches

NODE_BIN = $(if $(wildcard ./node_modules/.bin/$(1)),./node_modules/.bin/$(1),npx --yes $(1))
PRETTIER_CACHE := --cache --cache-location node_modules/.cache/prettiercache

tm-repair:
	@./bin/tm-repair

pull:
	@./retriever/pull $(ID)

install-dev:
	@npm install

precommit: fmt-check lint thinking-check bot-pr-check type performance-test test test-py test-ebpf test-nas sync-check

precommit-fix: fmt lint-fix thinking-check bot-pr-check type performance-test test test-py test-ebpf test-nas sync-check

# Containerized precommit for hosts where privileged tests fail locally (e.g.
# macOS socket permissions). Builds `Dockerfile.precommit` and runs `make precommit`
# inside an Ubuntu container so raw-socket tests behave like CI. Starts Colima
# automatically if the Docker daemon is not reachable.
#
# C binaries are cleaned first inside the container: the bind-mounted repo may
# contain host-architecture artifacts (e.g. macOS ARM64) that `make` would
# otherwise skip rebuilding, causing "Exec format error" when the tests try to
# run them as Linux binaries.
#
# `.claude/commands/` is regenerated before `make precommit` so the sync-check
# gate passes without requiring the host to have write access to that directory.
#
# The anonymous volume at /app/node_modules keeps the image's Linux-built
# dependencies in place: the bind mount would otherwise shadow them with the
# host's node_modules, whose native binaries are macOS-only (e.g.
# @typescript/typescript-darwin-arm64 for `make type`).
PRECOMMIT_DOCKER_IMAGE ?= net-tools-precommit
precommit-docker:
	@if ! docker info >/dev/null 2>&1; then \
		echo "Docker daemon not reachable; starting Colima..."; \
		colima start || { echo "Failed to start Colima. Install with: brew install colima"; exit 1; }; \
	fi
	@echo "Building precommit Docker image..."
	@set -e; context=$$(mktemp -d); trap 'rm -rf "$$context"' EXIT; \
	cp Dockerfile.precommit requirements-dev.txt package.json package-lock.json "$$context/"; \
	docker build -t $(PRECOMMIT_DOCKER_IMAGE) -f "$$context/Dockerfile.precommit" "$$context"
	@echo "Running precommit in Docker..."
	@set -e; set --; \
	if test -f .git; then \
		common=$$(git rev-parse --path-format=absolute --git-common-dir); \
		set -- -v "$$common:$$common:ro"; \
	fi; \
	docker run --rm "$$@" -v "$$(pwd)":/app -v /app/node_modules \
		-e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0=/app \
		$(PRECOMMIT_DOCKER_IMAGE)

# Stream-of-consciousness gate (AGENTS.md non-negotiable #9): deterministic scan
# of all git-tracked sources (py/js/css/c/h/sh) for thinking-out-loud comments
# and abandoned test bodies. Detector: tools/check_thinking_comments.py
# (tests in tools/__tests__/, run by test-py).
thinking-check:
	@$(PY) tools/check_thinking_comments.py

# Bot PR hygiene gate (AGENTS.md non-negotiable #11): deterministic check that
# every bot-authored commit in origin/main..HEAD is real — no empty
# commits, no zero-content placeholder files, no deletions in test files (bot
# lanes are append-only in tests). Wording alone did not stop empty bot PRs
# (#75, #78) or churn commits; this fails the gate instead. Human commits are
# skipped. Detector: tools/check_bot_pr_hygiene.py (tests in tools/__tests__/,
# run by test-py). Check-only: precommit-fix runs the same check.
bot-pr-check:
	@$(PY) tools/check_bot_pr_hygiene.py

# .claude/commands/, .claude/rules/, and .claude/settings.json are generated from
# .agents/ (the canonical source) by tools/sync_commands.py. Fail if regeneration
# is not a no-op (content hash of the tree before vs after), so the generated
# copies can never silently go stale.
sync-check:
	@before=$$(find .claude/commands .claude/rules .claude/settings.json -type f 2>/dev/null | LC_ALL=C sort | xargs shasum | shasum | cut -d' ' -f1); \
	$(PY) tools/sync_commands.py >/dev/null; \
	after=$$(find .claude/commands .claude/rules .claude/settings.json -type f 2>/dev/null | LC_ALL=C sort | xargs shasum | shasum | cut -d' ' -f1); \
	if [ "$$before" = "$$after" ]; then \
		echo "sync-check: .claude/commands, .claude/rules, and .claude/settings.json are up to date"; \
	else \
		echo "sync-check FAIL: generated .claude/ files were stale and have been regenerated — commit the updated files (python3 tools/sync_commands.py)."; \
		exit 1; \
	fi
	@$(PY) tools/validate_harness.py

fmt:
	@$(call NODE_BIN,prettier) --write $(PRETTIER_CACHE) .

fmt-check:
	@$(call NODE_BIN,prettier) --check $(PRETTIER_CACHE) .

lint: docs-check depcheck md-box-check md-latex-check
	@$(call NODE_BIN,eslint) .
	@# Complexity ratchet: xenon fails if the average/worst cyclomatic-complexity
	@# rank regresses past these ceilings (current: average A, worst block C).
	$(PY) -m xenon --max-average A --max-modules C --max-absolute C nas_proxy retriever vps_kernel_proxy nas_tools bin

lint-fix:
	@$(call NODE_BIN,eslint) . --fix
	@$(PY) tools/check_md_boxes.py --fix
	@$(PY) tools/check_md_latex.py --fix

# Markdown Unicode box-drawing alignment gate (stdlib-only).
# Note: markdownlint-cli2 (MD060) is skipped because networking has no
# markdownlint dependency; Prettier via `make fmt-check` handles pipe tables.
md-box-check:
	@$(PY) tools/check_md_boxes.py

# Markdown LaTeX formatting gate (stdlib-only).
md-latex-check:
	@$(PY) tools/check_md_latex.py

# Documentation-structure gate (stdlib-only): two-tier docs layout, kebab-case
# prose names, portable repo-local links, and docs/README.md coverage when present.
docs-check:
	@$(PY) tools/doc_structure.py check

# Dependency-structure gate (JS): no circular deps; production source never
# imports tests. Rules: .dependency-cruiser.cjs
depcheck:
	$(call NODE_BIN,dependency-cruiser) adblock jest.setup.js --config .dependency-cruiser.cjs

# Mutation testing (NON-BLOCKING scaffold — deliberately NOT wired into
# precommit or CI gates; informational scores only).
# mutate-js: StrykerJS, incremental, scoped to adblock/picker.js
#   (config: stryker.config.mjs; cache: .stryker-tmp/, reports/).
# mutate-py: mutmut over the three test-py source packages
#   (config: [tool.mutmut] in pyproject.toml; cache: mutants/, .mutmut-cache/).
mutate-js:
	npx stryker run

mutate-py:
	$(PY) -m mutmut run

# JS strict-typing via JSDoc. Blocking: `make type` gates once the
# included first-party JS is clean.
type:
	@$(call NODE_BIN,tsc) -p jsconfig.json --noEmit

test:
	@$(call NODE_BIN,jest) --coverage

# Python unit tests + coverage (term-missing), mirroring the Jest coverage report.
# Coverage is scoped to the three importable packages (the source modules);
# nas_tools contributes C-binary integration tests but no Python source to cover.
# bin and tools are collected for their tests only (no coverage scope) — tools
# holds the thinking-check detector's suite.
# nas_tools' privileged tests (ICMP / eth0) self-skip when the host lacks the
# prerequisites — see the skipUnless guards in nas_tools/__tests__/test_tools.py.
# Whole-suite floor: measured 95.5% total; gate fails below 94%.
PY ?= python3
test-py:
	@echo "Building nas_tools binaries (needed by its tests)..."
	@$(MAKE) -C nas_tools all
	@echo "Running Python Tests (pytest + coverage)..."
	@$(PY) -m pytest nas_proxy retriever vps_kernel_proxy nas_tools bin tools \
		-p no:cacheprovider \
		--cov=nas_proxy --cov=retriever --cov=vps_kernel_proxy \
		--cov-report=term-missing \
		--cov-fail-under=94

test-ebpf:
	@echo "Running eBPF Kernel Tests (via Docker)..."
	-@docker run --rm -v $(shell pwd):/app ebpf-builder make -C vps_kernel_proxy test

test-nas:
	@echo "Running C-based NAS Tool Tests..."
	@make -C nas_proxy test

prune-sync-caches:
	@$(PY) tools/prune_sync_caches.py prune

build-nas-tools:
	@echo "Building C-based NAS tools..."
	@make -C nas_proxy all
	@echo "Building NAS Build Accelerators..."
	@gcc -O3 bin/ctx_cleaner.c -o bin/ctx_cleaner
	@gcc -O3 bin/ram_disk_accelerator.c -o bin/ram_disk_accelerator
	@gcc -O3 bin/parallel_pkg_pull.c -o bin/parallel_pkg_pull -lcurl
	@gcc -O3 bin/ccache_manager.c -o bin/ccache_manager
	@gcc -O3 bin/pkg_warrior.c -o bin/pkg_warrior -lcurl
	@gcc -O3 bin/dependency_sideloader.c -o bin/dependency_sideloader -lcurl
	@gcc -O3 bin/fs_overdrive.c -o bin/fs_overdrive
	@gcc -O3 bin/dist_build_client.c -o bin/dist_build_client

# Local sibling-site profiling. CI runs isolated tests without sibling repositories.
.PHONY: performance performance-run performance-check performance-test
performance:
	@node tools/performance/server.mjs

performance-run:
	@node tools/performance/profile.mjs
	@node tools/performance/server.mjs --export

performance-check:
	@node tools/performance/check.mjs

performance-test:
	@node --test tools/performance/*.test.mjs

.PHONY: performance-compare performance-gate
performance-compare:
	@node tools/performance/compare.mjs

performance-gate:
	@node tools/performance/compare.mjs --gate

.PHONY: performance-brief
performance-brief:
	@node tools/performance/compare.mjs --brief
