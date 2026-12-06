#!/usr/bin/env python3
"""Publish LIMA's Caddy at "/" on this machine's tailnet name, or remove that route.

    uv run python scripts/tailnet-serve.py on|off

`make up`/`dev-up`/`update` run `on`, `make down`/`dev-down` run `off`, so n8n,
its webhooks (WEBHOOK_URL) and the recorder are served over the tailnet only
while the stack runs.

Acts only when N8N_HOST is this machine's own tailnet name (`tailscale status`),
so a host with N8N_HOST=localhost is left alone. Touches only the "/" route,
and only when it proxies to LIMA's Caddy (localhost:CADDY_PORT): other routes on
the same name (another service's /v1, /local-ai, ...) and a "/" pointing
elsewhere are never changed. Never `tailscale serve reset` or `--https=443 off`:
those remove every route on the name.

LIMA_TAILSCALE_SERVE=off in .env turns this off. Problems print a hint and exit 0,
so they never fail `make up`/`down`.
"""

import json
import os
import shutil
import subprocess
import sys
import urllib.parse


def tailscale(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["tailscale", *args], capture_output=True, text=True, timeout=15)


def say(msg: str) -> None:
    print(f"tailnet: {msg}")


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("on", "off"):
        print("usage: tailnet-serve.py on|off", file=sys.stderr)
        return 2
    action = sys.argv[1]
    if os.environ.get("LIMA_TAILSCALE_SERVE", "auto").lower() in ("off", "0", "false", "no"):
        return 0
    if not shutil.which("tailscale"):
        return 0

    try:
        status = json.loads(tailscale("status", "--self", "--json").stdout or "{}")
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0
    me = ((status.get("Self") or {}).get("DNSName") or "").rstrip(".")
    host = os.environ.get("N8N_HOST", "")
    if not me or host != me:
        return 0  # N8N_HOST isn't this machine's tailnet name: not ours to serve

    port = os.environ.get("CADDY_PORT", "8888")
    target = f"http://localhost:{port}"
    try:
        serve = json.loads(tailscale("serve", "status", "--json").stdout or "{}") or {}
    except (ValueError, OSError, subprocess.SubprocessError):
        serve = {}
    root = (((serve.get("Web") or {}).get(f"{me}:443") or {}).get("Handlers") or {}).get("/") or {}
    proxy = urllib.parse.urlsplit(root.get("Proxy") or "")
    ours = proxy.hostname in ("localhost", "127.0.0.1", "::1") and str(proxy.port) == str(port)

    if action == "on":
        if ours:
            return 0
        if root:
            say(f'"/" on {me} already serves {root.get("Proxy") or "something else"}; leaving it')
            return 0
        result = tailscale("serve", "--bg", "--yes", "--https", "443", target)
        if result.returncode != 0:
            say(f"couldn't publish {target}: {(result.stderr or result.stdout).strip()}")
            say("let this user change Tailscale Serve: sudo tailscale set --operator=$USER")
            return 0
        say(f"https://{me}/ -> {target}")
        return 0

    if not ours:
        return 0
    result = tailscale("serve", "--yes", "--https=443", "--set-path", "/", "off")
    if result.returncode != 0:
        say(f"couldn't remove \"/\": {(result.stderr or result.stdout).strip()}")
        return 0
    say(f'removed "/" from https://{me} (other routes untouched)')
    return 0


if __name__ == "__main__":
    sys.exit(main())
