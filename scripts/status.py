#!/usr/bin/env python3
"""LIMA stack status: containers, access URLs, speech-to-text and LLM backends.

Run via `make status` (the Makefile exports .env) or directly:
    uv run python scripts/status.py [section ...]

Sections: containers, urls, stt, llm (default: all). `make llm-status` runs `llm`.

Stdlib only. Every probe has a short timeout and degrades to a one-line
"not reachable" so the report always completes.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT = 2.0

# The docker socket is root-only unless the caller is in the docker group
# (Omarchy default: no group); sudo is needed to talk to it. Mirrors the
# Makefile's SUDO detection, but never prompts (-n): `make status` asks for the
# password up front, and run directly the script says sudo is needed instead
# of stalling mid-report on a prompt.
DOCKER_SUDO = [] if os.access("/var/run/docker.sock", os.W_OK) else ["sudo", "-n"]


# --------------------------------------------------------------------------- env
def load_dotenv() -> None:
    """Populate os.environ from .env without overriding existing values."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


def env(key: str, default: str = "") -> str:
    return os.environ.get(key, default) or default


# ------------------------------------------------------------------------ http
def llm_headers() -> dict[str, str]:
    """Bearer header for the local LLM server, when LOCAL_LLM_API_KEY is set."""
    key = os.environ.get("LOCAL_LLM_API_KEY", "")
    return {"Authorization": f"Bearer {key}"} if key else {}


def get_json(url: str, timeout: float = TIMEOUT, headers: dict[str, str] | None = None):
    """GET url, return (status_code, parsed_json_or_None). Never raises."""
    try:
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(body)
            except json.JSONDecodeError:
                return resp.status, None
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception:  # noqa: BLE001 - connection refused, timeout, DNS
        return 0, None


def head_ok(url: str) -> bool:
    code, _ = get_json(url)
    return 200 <= code < 400


# ------------------------------------------------------------------------ out
# Minimal ANSI color, same palette as `make help`: bold section titles, cyan
# labels, green/yellow/red only on state words, dim for hints. Off when stdout
# is not a terminal or NO_COLOR is set; FORCE_COLOR turns it on regardless.
def _use_color() -> bool:
    if os.environ.get("FORCE_COLOR"):
        return True
    if os.environ.get("NO_COLOR") or os.environ.get("TERM") == "dumb":
        return False
    return sys.stdout.isatty()


COLOR = _use_color()


def paint(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m" if COLOR and text else text


def bold(t: str) -> str: return paint("1", t)
def dim(t: str) -> str: return paint("2", t)
def cyan(t: str) -> str: return paint("36", t)
def ok(t: str) -> str: return paint("32", t)
def warn(t: str) -> str: return paint("33", t)
def bad(t: str) -> str: return paint("31", t)


def header(title: str) -> None:
    print(f"\n{bold(title)}")
    print(dim("-" * len(title)))


def row(label: str, value: str) -> None:
    print(f"  {cyan(f'{label:<18}')} {value}")


def with_note(value: str, note: str) -> str:
    """`value  (note)` with the note dimmed — URLs stand out, hints recede."""
    return f"{value}  {dim(note)}"


def color_container_status(line: str) -> str:
    line = re.sub(r"\((healthy)\)", lambda m: "(" + ok(m.group(1)) + ")", line)
    line = re.sub(r"\((health: starting|starting)\)", lambda m: "(" + warn(m.group(1)) + ")", line)
    line = re.sub(r"\((unhealthy)\)", lambda m: "(" + bad(m.group(1)) + ")", line)
    line = re.sub(r"\b(Exited \(\d+\)|Restarting|Paused|Dead)", lambda m: bad(m.group(1)), line)
    return line


# ------------------------------------------------------------------- sections
def containers() -> set[str]:
    """Print the compose table; return the set of running service names."""
    header("Containers")
    cmd = DOCKER_SUDO + [
        "docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.dev.yml",
        "ps", "--format", "table {{.Service}}\t{{.Status}}\t{{.Ports}}",
    ]
    try:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=20)
    except Exception as exc:  # noqa: BLE001
        print(f"  docker compose ps failed: {exc}")
        return set()
    # A failed call prints nothing on stdout; say why rather than reporting
    # "no containers running" for a stack that may well be up.
    if proc.returncode != 0:
        if DOCKER_SUDO and "password is required" in proc.stderr:
            print("  " + warn("docker needs sudo: run `sudo -v`, then this again (or use `make status`)"))
        else:
            last = (proc.stderr.strip().splitlines() or [f"exit {proc.returncode}"])[-1]
            print("  " + warn(f"docker compose ps failed: {last}"))
        return set()
    out = proc.stdout
    # Compact the ports column: drop IPv6 duplicates and container-side ports.
    out = re.sub(r"\[::\][^,]*,?", "", out)
    out = re.sub(r"(\d+\.\d+\.\d+\.\d+):(\d+)->\d+/tcp", r"\1:\2", out)
    out = re.sub(r"\b\d+/(tcp|udp),? *", "", out)
    out = re.sub(r",\s*$", "", out, flags=re.M)
    lines = [l.rstrip() for l in out.splitlines() if l.strip()]
    if len(lines) <= 1:
        print("  " + warn("(no containers running — `make up` or `make dev-up`)"))
        return set()
    print("  " + dim(lines[0]))
    for line in lines[1:]:
        print("  " + color_container_status(line))
    return {l.split()[0] for l in lines[1:] if "Up" in l}


def urls(running: set[str]) -> None:
    header("Access URLs")
    n8n_port = env("N8N_PORT", "5678")
    caddy_port = env("CADDY_PORT", "8888")
    path = env("N8N_PATH", "/")
    if not path.startswith("/"):
        path = "/" + path
    if not path.endswith("/"):
        path += "/"
    proto, host = env("N8N_PROTOCOL", "http"), env("N8N_HOST", "localhost")
    public = f"{proto}://{host}"
    local = f"http://localhost:{caddy_port}"
    remote_host = host not in ("localhost", "127.0.0.1")

    # Public URLs only for what tailscale serve really proxies to the LIMA Caddy;
    # N8N_HOST/WEBHOOK_URL say where n8n *should* be reachable, not that it is.
    served = tailnet_urls_for(caddy_port)
    if served:
        tail = served[0].rstrip("/")
        row("n8n editor", f"{tail}{path}")
        row("", with_note(f"{local}{path}", "(local, via LIMA Caddy)"))
        row("recorder", f"{tail}/lima/recorder/")
        row("", with_note(f"{local}/lima/recorder/", "(local)"))
    else:
        row("n8n editor", f"{local}{path}")
        row("recorder", f"{local}/lima/recorder/")
        if remote_host:
            row("tailnet", warn(f"not served: {public}{path} won't answer yet"))
            row("", dim(f"serve it: tailscale serve --bg --https 443 http://localhost:{caddy_port}"))
    row("n8n direct", with_note(f"http://localhost:{n8n_port}/", "(no base path)"))
    webhook = env("WEBHOOK_URL", f"http://localhost:{n8n_port}/")
    hook = f"{webhook.rstrip('/')}/webhook/memo"
    if remote_host and not served and urllib.parse.urlsplit(webhook).hostname == host:
        row("memo webhook", with_note(hook, "(not served; see tailnet above)"))
    else:
        row("memo webhook", hook)

    if "n8n-mcp" in running:
        row("n8n-mcp", with_note(f"http://localhost:{env('MCP_PORT', '8042')}/mcp", "(Bearer MCP_AUTH_TOKEN)"))
    if "postgres-mcp" in running:
        row("postgres-mcp", f"http://localhost:{env('POSTGRES_MCP_PORT', '8700')}/sse")
    if "pgadmin" in running:
        row("pgAdmin", f"http://localhost:{env('PGADMIN_PORT', '5050')}/")

    ts = tailscale_serve_status()

    llm_port = env("LOCAL_LLM_PORT", "9292")
    llm_code, _ = get_json(f"http://localhost:{llm_port}/v1/models", headers=llm_headers())
    if 200 <= llm_code < 400:
        llm_note = dim("(dashboard + OpenAI API at /v1)")
    elif llm_code in (401, 403):
        llm_note = warn("(running, needs an API key — see LLM backend below)")
    else:
        llm_note = warn("(not running — see LLM backend below)")
    row("LLM backend", f"http://localhost:{llm_port}/  {llm_note}")
    for public in tailnet_urls_for(llm_port):
        row("", with_note(public, "(tailnet)"))

    if shutil.which("tailscale"):
        if ts and "No serve config" not in ts:
            lines = [l for l in ts.splitlines() if l.strip()]
            row("tailscale serve", with_note(lines[0], '(LIMA\'s "/" follows make up/down; other routes persist)'))
            for extra in lines[1:]:
                row("", dim(extra.strip()))
        else:
            row("tailscale serve", warn("not configured") + dim(" (docs/using-lima-on-your-phone.md)"))


def speech_to_text(running: set[str]) -> None:
    header("Speech-to-text")
    docker_port = env("WHISPER_PORT", "9000")
    if "whisper" in running:
        code, models = get_json(f"http://localhost:{docker_port}/v1/models")
        names = [m.get("id") for m in (models or {}).get("data", [])] if code == 200 else []
        row("docker whisper", f":{docker_port}  " + (", ".join(names) if names else bad(f"HTTP {code or 'unreachable'}")))
    else:
        row("docker whisper", warn("not running"))

    native_port = env("NATIVE_WHISPER_PORT", "9001")
    code, health = get_json(f"http://localhost:{native_port}/health")
    if code == 200 and isinstance(health, dict):
        loaded = ok("loaded") if health.get("model_loaded") else dim("idle (unloaded)")
        row("native whisper", f":{native_port}  {health.get('model', '?')} on {health.get('device', '?')}, {loaded}")
    else:
        row("native whisper", f":{native_port}  " + warn("not running") + dim(" (make whisper-native)"))


def llm() -> None:
    header("LLM backend")
    port = env("LOCAL_LLM_PORT", "9292")
    wanted = env("LLM_MODEL", "")
    base = f"http://localhost:{port}"

    unit = llm_unit_state()
    if unit:
        tint = ok if unit == "active" else warn if unit == "inactive" else bad
        row("unit", f"llama-swap.service  {tint(unit)}")
    auth = llm_headers()
    code, models = get_json(f"{base}/v1/models", headers=auth)
    if code in (401, 403):
        why = "LOCAL_LLM_API_KEY was rejected" if auth else "set LOCAL_LLM_API_KEY in .env"
        row("endpoint", f"{base}  " + warn("running, needs an API key") + dim(f" (HTTP {code}: {why})"))
        if wanted:
            row("LLM_MODEL", wanted)
        return
    if code != 200:
        row("endpoint", f"{base}  " + warn("not reachable") + dim(f" (HTTP {code or 'connection refused'})"))
        if wanted:
            row("LLM_MODEL", wanted)
        row("start", llm_start_hint(port))
        return
    names = [m.get("id", "?") for m in (models or {}).get("data", [])]
    row("endpoint", with_note(base, f"({len(names)} models)"))
    if wanted:
        mark = ok("✓ available") if wanted in names else bad("✗ NOT in model list")
        row("LLM_MODEL", f"{wanted}  {mark}")

    # llama-swap exposes /running; LM Studio / Ollama return 404 here.
    code, running = get_json(f"{base}/running", headers=auth)
    if code == 200 and isinstance(running, dict):
        loaded = running.get("running") or []
        if loaded:
            for m in loaded:
                state = ok(f"[{m.get('state')}]")
                row("loaded", f"{m.get('model')}  {state}  ttl {m.get('ttl', '?')}s")
        else:
            row("loaded", dim("none (VRAM released)"))
    row("models", ", ".join(names) if names else dim("(none)"))
    if code == 200:
        row("manage", dim("make llm-unload (free VRAM now)  ·  make llm-stop  ·  dashboard " + base))

    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5).stdout.strip()
            used, total, util = [x.strip() for x in out.split(",")]
            row("gpu", f"{int(used) / 1024:.1f} / {int(total) / 1024:.1f} GiB VRAM, {util}% util")
        except Exception:  # noqa: BLE001
            pass


def tailscale_serve_status() -> str:
    """`tailscale serve status` output, or "" when tailscale is absent/unconfigured."""
    if not shutil.which("tailscale"):
        return ""
    try:
        return subprocess.run(["tailscale", "serve", "status"], capture_output=True,
                              text=True, timeout=5).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def tailnet_urls_for(local_port: str) -> list[str]:
    """Public URLs (https://host[:port]/path) that `tailscale serve` proxies to this
    machine's <local_port>, from `tailscale serve status --json`: the routes that
    exist, not what .env says. Matches localhost, 127.0.0.1 and ::1 targets."""
    if not shutil.which("tailscale"):
        return []
    try:
        out = subprocess.run(["tailscale", "serve", "status", "--json"], capture_output=True,
                             text=True, timeout=5).stdout
        web = (json.loads(out or "{}") or {}).get("Web") or {}
    except Exception:  # noqa: BLE001
        return []
    found = []
    for hostport, conf in web.items():
        host, _, port = hostport.rpartition(":")
        base = f"https://{host}" if port == "443" else f"https://{hostport}"
        for path, handler in ((conf or {}).get("Handlers") or {}).items():
            target = urllib.parse.urlsplit((handler or {}).get("Proxy") or "")
            try:
                target_port = target.port
            except ValueError:
                continue
            if target.hostname in ("localhost", "127.0.0.1", "::1") and str(target_port) == str(local_port):
                found.append(base + path)
    return sorted(found)


def llm_unit_state() -> str:
    """`systemctl --user is-active llama-swap.service`, or "" when no such unit."""
    if not shutil.which("systemctl"):
        return ""
    try:
        units = subprocess.run(["systemctl", "--user", "list-unit-files", "llama-swap.service"],
                               capture_output=True, text=True, timeout=5).stdout
        if "llama-swap.service" not in units:
            return ""
        return subprocess.run(["systemctl", "--user", "is-active", "llama-swap.service"],
                              capture_output=True, text=True, timeout=5).stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return ""


def llm_start_hint(port: str) -> str:
    """Best-effort start instructions keyed on the conventional port."""
    if port == "9292":
        has_unit = False
        try:
            units = subprocess.run(["systemctl", "--user", "list-unit-files"],
                                   capture_output=True, text=True, timeout=5).stdout
            has_unit = "llama-swap.service" in units
        except Exception:  # noqa: BLE001
            pass
        if has_unit:
            return "make llm-start  (systemd user unit llama-swap.service)"
        return "llama-swap -config ~/.config/llama-swap/config.yaml -listen :9292 -watch-config"
    if port == "1234":
        return "open LM Studio → Developer → Start Server"
    if port == "11434":
        return "ollama serve"
    return "start your OpenAI-compatible server on this port (docs/customizing-your-ai.md)"


SECTIONS = ("containers", "urls", "stt", "llm")


def main() -> int:
    load_dotenv()
    wanted = sys.argv[1:] or list(SECTIONS)
    unknown = [w for w in wanted if w not in SECTIONS]
    if unknown:
        print(f"unknown section(s): {', '.join(unknown)}  (choose from: {', '.join(SECTIONS)})",
              file=sys.stderr)
        return 2
    running = containers() if any(w in wanted for w in ("containers", "urls", "stt")) else set()
    if "urls" in wanted:
        urls(running)
    if "stt" in wanted:
        speech_to_text(running)
    if "llm" in wanted:
        llm()
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
