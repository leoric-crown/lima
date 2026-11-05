# LIMA - Local Intelligent Memo Assistant

# Load .env file if it exists
-include .env
export

.PHONY: up down dev-up dev-down update status hooks pre-commit seed setup \
        whisper-native whisper-native-stop whisper-native-logs whisper-native-status \
        llm-start llm-stop llm-unload tailscale-serve-status

up:
	@uv run python -c "from pathlib import Path; [Path(p).mkdir(parents=True, exist_ok=True) for p in ['data/voice-memos/webhook', 'data/audio-archive', 'data/notes']]"
	docker compose up -d
	@$(MAKE) --no-print-directory tailscale-serve-status

down:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml down
	@$(MAKE) --no-print-directory tailscale-serve-status

dev-up:
	@uv run python -c "from pathlib import Path; [Path(p).mkdir(parents=True, exist_ok=True) for p in ['data/voice-memos/webhook', 'data/audio-archive', 'data/notes']]"
	docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
	@$(MAKE) --no-print-directory tailscale-serve-status

dev-down:
	docker compose -f docker-compose.yml -f docker-compose.dev.yml down
	@$(MAKE) --no-print-directory tailscale-serve-status

# Reminder of what Tailscale Serve is publishing. Serve config lives in tailscaled,
# so it persists across up/down (a mapping whose backend is down answers 502).
# Silent when tailscale is not installed or has no serve config.
tailscale-serve-status:
	@if command -v tailscale >/dev/null 2>&1; then \
		s=$$(tailscale serve status 2>/dev/null); \
		if [ -n "$$s" ] && ! printf '%s' "$$s" | grep -q "No serve config"; then \
			echo; echo "Tailscale Serve (persists across up/down):"; \
			printf '%s\n' "$$s" | grep -v '^[[:space:]]*$$' | sed 's/^/  /'; \
		fi; \
	fi

update:
	@uv run python -c "from pathlib import Path; [Path(p).mkdir(parents=True, exist_ok=True) for p in ['data/voice-memos/webhook', 'data/audio-archive', 'data/notes']]"
	docker compose build --pull n8n
	docker compose pull whisper
	docker compose up -d

status:
	@uv run python scripts/status.py

hooks:
	pre-commit install || uvx pre-commit install

pre-commit:
	pre-commit run --all-files || uvx pre-commit run --all-files

# seed: Import workflows & credentials (requires N8N_API_KEY)
seed:
	@uv run python scripts/seed.py

# setup: Interactive first-time setup (build, start, configure, seed)
setup:
	@uv run python scripts/setup.py

# Native GPU whisper server (optional, faster than Docker whisper)
# Runs on port 9001 by default (Docker whisper uses 9000)
whisper-native:
	@uv run python scripts/whisper-native.py start

whisper-native-stop:
	@uv run python scripts/whisper-native.py stop

whisper-native-status:
	@uv run python scripts/whisper-native.py status

whisper-native-logs:
	@uv run python scripts/whisper-native.py logs

# Local LLM backend (llama-swap, recommended — see docs/customizing-your-ai.md).
# Uses the systemd user unit if one is installed, otherwise prints the foreground
# command. Models load on first request and unload after their TTL; llm-unload
# frees VRAM immediately (e.g. before gaming).
LLM_PORT := $(or $(LOCAL_LLM_PORT),9292)
llm-start:
	@if systemctl --user list-unit-files 2>/dev/null | grep -q '^llama-swap.service'; then \
		systemctl --user start llama-swap.service && echo "llama-swap started on :$(LLM_PORT) (models load on first request)"; \
	else \
		echo "No llama-swap.service user unit. Run in a terminal:"; \
		echo "  llama-swap -config ~/.config/llama-swap/config.yaml -listen :$(LLM_PORT) -watch-config"; \
	fi

llm-stop:
	@if systemctl --user list-unit-files 2>/dev/null | grep -q '^llama-swap.service'; then \
		systemctl --user stop llama-swap.service && echo "llama-swap stopped"; \
	else \
		echo "No llama-swap.service user unit; stop the foreground llama-swap process instead."; \
	fi

llm-unload:
	@curl -sf -X POST http://localhost:$(LLM_PORT)/api/models/unload >/dev/null \
		&& echo "Unloaded all models on :$(LLM_PORT) (VRAM released)" \
		|| echo "Nothing to unload (no llama-swap on :$(LLM_PORT))"
