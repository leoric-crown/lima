# LIMA - Local Intelligent Memo Assistant
#
# `make` / `make help` lists the targets below. A `## text` comment on a target
# line is its help text; a `##@ Name` line starts a section.

# Load .env file if it exists
-include .env
export

.DEFAULT_GOAL := help

# Docker talks to /var/run/docker.sock, root-only unless the caller is in the
# docker group (Omarchy default: no group). Auto-detect sudo; override with
# `make up SUDO=` (force off) or `make up SUDO=sudo`.
# sudo resets the environment, which costs nothing here: compose reads .env
# itself from this directory, and every variable it interpolates comes from
# .env or a compose default, none from this Makefile. What doesn't survive is a
# make command-line override of a compose variable (`make up N8N_PORT=1234`):
# put those in .env. (Env-prefix overrides never worked: see CLAUDE.md.)
ifeq ($(origin SUDO),undefined)
SUDO := $(shell [ -w /var/run/docker.sock ] 2>/dev/null || echo sudo)
endif

.PHONY: help dirs up down dev-up dev-down update status hooks pre-commit seed setup \
        whisper-native whisper-native-stop whisper-native-logs whisper-native-status \
        llm-start llm-stop llm-unload llm-status tailscale-serve-status

help:
	@awk 'BEGIN {FS = ":.*## "} \
		/^##@ / {printf "\n\033[1m%s\033[0m\n", substr($$0, 5)} \
		/^[a-zA-Z0-9_-]+:.*## / {printf "  \033[36m%-24s\033[0m %s\n", $$1, $$2}' \
		$(firstword $(MAKEFILE_LIST))
	@echo
	@echo "Config: .env (template: .env.example)   Logs: $(SUDO) docker compose logs -f [service]"
	@echo "Docs:   docs/index.md   First run: docs/getting-started.md   Stuck: docs/troubleshooting.md"

##@ Stack
up: dirs ## Start production stack (postgres, n8n, whisper, caddy); serve "/" on the tailnet
	$(SUDO) docker compose up -d
	@$(TAILNET_SERVE) on
	@$(MAKE) --no-print-directory tailscale-serve-status

down: ## Stop all services (prod + dev); remove LIMA's "/" tailnet route
	$(SUDO) docker compose -f docker-compose.yml -f docker-compose.dev.yml down
	@$(TAILNET_SERVE) off
	@$(MAKE) --no-print-directory tailscale-serve-status

update: dirs ## Rebuild n8n image, pull prod images, restart
	$(SUDO) docker compose build --pull n8n
	$(SUDO) docker compose pull --ignore-buildable
	$(SUDO) docker compose up -d
	@$(TAILNET_SERVE) on
	@$(MAKE) --no-print-directory tailscale-serve-status

status: ## Containers, access URLs, STT and LLM backend health
	@$(if $(SUDO),sudo -v,true)
	@uv run python scripts/status.py

##@ First-time setup
setup: ## Interactive wizard (build, configure, seed)
	@uv run python scripts/setup.py

seed: ## Import workflows & credentials (needs N8N_API_KEY; safe to re-run)
	@uv run python scripts/seed.py

##@ Speech-to-text: native GPU whisper (optional, faster than the Docker whisper)
# Runs on NATIVE_WHISPER_PORT (default 9001; Docker whisper uses 9000). Overrides go on
# the command line (make whisper-native WHISPER_MODEL=large-v3), not as env prefixes.
whisper-native: ## Start native whisper in the background
	@uv run python scripts/whisper-native.py start

whisper-native-stop: ## Stop native whisper
	@uv run python scripts/whisper-native.py stop

whisper-native-status: ## Is native whisper running, and on which port
	@uv run python scripts/whisper-native.py status

whisper-native-logs: ## Tail native whisper logs
	@uv run python scripts/whisper-native.py logs

##@ Local LLM: llama-swap (see docs/customizing-your-ai.md)
# Uses the systemd user unit if one is installed, otherwise prints the foreground
# command. Models load on first request and unload after their TTL.
LLM_PORT := $(or $(LOCAL_LLM_PORT),9292)
llm-start: ## Start llama-swap on LOCAL_LLM_PORT (default 9292); models load on first request
	@if systemctl --user list-unit-files 2>/dev/null | grep -q '^llama-swap.service'; then \
		systemctl --user start llama-swap.service; sleep 2; \
		if systemctl --user is-active --quiet llama-swap.service; then \
			echo "llama-swap started on :$(LLM_PORT) (models load on first request)"; \
		else \
			echo "llama-swap.service failed to start:"; \
			journalctl --user -u llama-swap.service -n 5 --no-pager -o cat | sed 's/^/  /'; \
			systemctl --user stop llama-swap.service; exit 1; \
		fi; \
	else \
		echo "No llama-swap.service user unit. Run in a terminal:"; \
		echo "  llama-swap -config ~/.config/llama-swap/config.yaml -listen :$(LLM_PORT) -watch-config"; \
	fi

llm-status: ## Unit state, endpoint, loaded models, VRAM
	@uv run python scripts/status.py llm

llm-stop: ## Stop llama-swap
	@if systemctl --user list-unit-files 2>/dev/null | grep -q '^llama-swap.service'; then \
		systemctl --user stop llama-swap.service && echo "llama-swap stopped"; \
	else \
		echo "No llama-swap.service user unit; stop the foreground llama-swap process instead."; \
	fi

# LOCAL_LLM_API_KEY (from .env) goes to curl on stdin (-K -), so the key never
# shows up in the process list the way a -H argument would.
llm-unload: ## Unload all models now (free VRAM, e.g. before gaming)
	@{ [ -z "$$LOCAL_LLM_API_KEY" ] || printf 'header = "Authorization: Bearer %s"\n' "$$LOCAL_LLM_API_KEY"; } \
		| curl -sf -K - -X POST http://localhost:$(LLM_PORT)/api/models/unload >/dev/null \
		&& echo "Unloaded all models on :$(LLM_PORT) (VRAM released)" \
		|| echo "Nothing unloaded: no llama-swap on :$(LLM_PORT), or it needs LOCAL_LLM_API_KEY (make llm-status)"

##@ Development
dev-up: dirs ## Start prod stack + n8n-mcp, postgres-mcp, pgAdmin
	$(SUDO) docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
	@$(TAILNET_SERVE) on
	@$(MAKE) --no-print-directory tailscale-serve-status

dev-down: ## Stop dev stack (same as down)
	$(SUDO) docker compose -f docker-compose.yml -f docker-compose.dev.yml down
	@$(TAILNET_SERVE) off
	@$(MAKE) --no-print-directory tailscale-serve-status

# Use an installed pre-commit if present, otherwise run it through uvx.
PRE_COMMIT := $(if $(shell command -v pre-commit 2>/dev/null),pre-commit,uvx pre-commit)
hooks: ## Install pre-commit git hooks
	$(PRE_COMMIT) install

pre-commit: ## Run pre-commit checks on all files
	$(PRE_COMMIT) run --all-files

# --- helpers (not listed in help) ---------------------------------------------

# Vault dirs the workflows write to; bind-mounted into n8n so they must exist first.
dirs:
	@uv run python -c "from pathlib import Path; [Path(p).mkdir(parents=True, exist_ok=True) for p in ['data/voice-memos/webhook', 'data/audio-archive', 'data/notes']]"

# up/dev-up/update publish LIMA's Caddy at "/" on this machine's tailnet name and
# down/dev-down remove that one route, when N8N_HOST is that name; other routes
# and a "/" pointing elsewhere are never touched. LIMA_TAILSCALE_SERVE=off in
# .env disables it. See scripts/tailnet-serve.py.
TAILNET_SERVE := uv run --quiet python scripts/tailnet-serve.py

# Reminder of what Tailscale Serve is publishing. Serve config lives in tailscaled:
# routes other than LIMA's "/" persist across up/down (and across reboots).
# Silent when tailscale is not installed or has no serve config.
tailscale-serve-status:
	@if command -v tailscale >/dev/null 2>&1; then \
		s=$$(tailscale serve status 2>/dev/null); \
		if [ -n "$$s" ] && ! printf '%s' "$$s" | grep -q "No serve config"; then \
			echo; echo "Tailscale Serve (now):"; \
			printf '%s\n' "$$s" | grep -v '^[[:space:]]*$$' | sed 's/^/  /'; \
		fi; \
	fi
