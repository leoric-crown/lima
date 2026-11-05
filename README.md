# LIMA - Local Intelligent Memo Assistant

> Local-first, privacy-focused voice memo to knowledge workflow

**What is LIMA?** A voice-to-knowledge pipeline that runs entirely on your machine. Record voice memos, get AI-powered transcription and insight extraction, all without sending data to the cloud.

**Why local-first?**
- **Privacy**: Your voice recordings never leave your machine
- **No subscriptions**: No API costs, no monthly fees
- **Works offline**: Once set up, no internet required
- **You own your data**: Plain markdown files, open formats

---

## Quick Start

### Prerequisites

- **Docker** ([Desktop](https://docker.com) for personal use, [Engine](https://docs.docker.com/engine/install/) for Linux/corporate)
- **Local LLM**: any OpenAI-compatible server. [llama-swap](https://github.com/mostlygeek/llama-swap) + [llama.cpp](https://github.com/ggml-org/llama.cpp) is recommended on NVIDIA/Linux ([measured](docs/benchmarks.md)); [LM Studio](https://lmstudio.ai/) is the friendliest path on macOS; [Ollama](https://ollama.ai/) works with caveats for agent workflows
- **uv**: [astral.sh/uv](https://astral.sh/uv/) - Python package manager for LIMA's scripts
- **make**: Usually pre-installed (see [Getting Started](docs/getting-started.md) if missing)

> **Corporate laptops:** Docker Desktop requires a [paid license](https://www.docker.com/pricing/) for larger organizations. See [Getting Started](docs/getting-started.md) for alternatives.

### 1. Clone and Setup

```bash
git clone https://github.com/leoric-crown/lima.git
cd lima
make setup
```

The interactive wizard will:
- Generate `.env` with secure credentials
- Build and start Docker services
- Wait for n8n to be ready
- Guide you through creating an n8n API key
- Configure your LLM endpoint (llama-swap, LM Studio, Ollama, ...)
- Import the Voice Memo workflows

### 2. Activate and Record

1. Start your local LLM server (`make llm-start` for llama-swap; LM Studio: Developer → Start Server)
2. In n8n (http://localhost:5678), open **Voice Memo Processor 0.3.1 (Speaches)** and **Publish** it (n8n 2.x replaced the Active toggle with Save/Publish — a workflow runs its published version)
3. Open http://localhost:8888/lima/recorder/
4. Click the microphone, speak, click again to process

**Check your output:**
```bash
cat data/notes/*.md
```

---

## How It Works

```
🎤 Voice Recording
      ↓
🗣️ Transcription (Whisper)
      ↓
🤖 AI Analysis (Local LLM)
      ↓
📝 Markdown Note
```

The workflow:
1. Transcribes audio via local Whisper (speech-to-text)
2. Extracts title, summary, key points, action items via local LLM
3. Generates Obsidian-compatible markdown with YAML frontmatter
4. Saves to `data/notes/` and archives audio to `data/audio-archive/`

---

## The Extraction Model

The "AI Analysis" step is a plain OpenAI-compatible chat call, so any local model
with tool calling works. The seeded workflows default to `qwen3-coder-30b`. For
the extraction step itself, this repo also contains a complete distillation
pipeline that trains a **4B-parameter student** to do the job in a quarter of
the memory:

| Deployed Q4_K_M, same held-out eval, blind judge | hallucinated items / memo | action-item recall | VRAM |
|---|---|---|---|
| qwen3-coder-30b (local teacher) | 0.78 | 0.94 | 19.6 GB |
| qwen3-4b (base, untuned) | 2.09 | 0.99 | 5.2 GB |
| **lima-extractor-4b-opus** (QLoRA, Claude Opus labels) | **0.67** | 0.98 | **5.2 GB** |

The student is Qwen3-4B fine-tuned with QLoRA (~9 minutes on one RTX 4090) on
~430 transcript→note pairs labeled by a frontier teacher. Grounding is scored
by a judge from a different model family against a reference extracted blind
from each transcript, never from the model outputs. The weights are not
published; the full recipe, corpus, eval harness, and every measured number are
in [`finetune/README.md`](finetune/README.md) and
[`docs/benchmarks.md`](docs/benchmarks.md).

---

## Service URLs

| Service | URL | Purpose |
|---------|-----|---------|
| **Voice Recorder** | http://localhost:8888/lima/recorder/ | Browser-based recording |
| n8n | http://localhost:5678 | Workflow editor |
| Whisper | http://localhost:9000 | Transcription API |

---

## Common Commands

```bash
make help            # List all commands
make setup           # Interactive first-time setup
make up              # Start services
make down            # Stop services
make status          # Check health
make seed            # Import workflows (safe to re-run)

docker compose logs -f         # View all logs
docker compose logs n8n -f     # View n8n logs
docker compose logs whisper -f # View Whisper (Speaches) logs

make whisper-native        # Start Whisper (CUDA/MLX Native) server in background
make whisper-native-stop   # Stop Whisper (CUDA/MLX Native) server
make whisper-native-logs   # Stream Whisper (CUDA/MLX Native) server logs
make whisper-native-status # Check Whisper (CUDA/MLX Native) server status

make llm-start             # Start local LLM (llama-swap); models load on first request
make llm-status            # Unit state, endpoint, loaded models, VRAM
make llm-unload            # Free GPU VRAM now (e.g. before gaming)
make llm-stop              # Stop llama-swap

lms log stream --source server # View LM Studio Server logs
```

---

## Documentation

| Guide | Description |
|-------|-------------|
| **[Getting Started](docs/getting-started.md)** | Detailed setup walkthrough |
| [Customizing Your AI](docs/customizing-your-ai.md) | LLM configuration, context windows, prompts |
| [Using on Your Phone](docs/using-lima-on-your-phone.md) | Remote access via Tailscale |
| [Where Is My Data?](docs/where-is-my-data.md) | File locations, Obsidian, backups |
| [Recipes](docs/recipes.md) | Use case examples |
| [Troubleshooting](docs/troubleshooting.md) | Common issues |
| [Audio Processing](docs/audio-processing-guide.md) | Long recordings, ffmpeg |
| [Native Whisper](docs/native-whisper.md) | GPU acceleration |
| [Benchmarks](docs/benchmarks.md) | Measured LLM serving-layer and Whisper model comparisons |

### For Developers

| Resource | Description |
|----------|-------------|
| [MCP Setup](docs/MCP_SETUP.md) | AI-assisted workflow development |
| [Fine-tuning](finetune/README.md) | Distilling the extraction step into a 4B model: corpus, QLoRA, blind eval |
| [BACKLOG](BACKLOG.md) | Ideas and future directions |

---

## What's Next?

> **Safe to tinker:** If you break a workflow, rename it (to keep your work) or delete it, then run `make seed` to reimport the defaults. Experiment freely!

The [BACKLOG](BACKLOG.md) is full of ideas waiting to be explored:
- Conversational memory query (ask your notes questions)
- Context-aware routing (auto-categorize memos)
- Multi-speaker diarization
- And more...

---

## Stack

- **PostgreSQL 17** with pgvector
- **n8n** workflow automation (custom image with ffmpeg)
- **Whisper** (Speaches) for transcription
- **Caddy** reverse proxy
- **llama-swap + llama.cpp** (or LM Studio, Ollama, any OpenAI-compatible server) for local LLM inference
- **lima-extractor-4b**: optional QLoRA fine-tune of Qwen3-4B for the extraction step ([finetune/](finetune/README.md))
