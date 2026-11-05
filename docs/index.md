# LIMA Documentation

> **LIMA** (Local Intelligent Memo Assistant) transforms voice recordings into structured notes using AI that runs entirely on your machine.

## Start Here

New to LIMA? Follow these guides in order:

### 1. [Getting Started](getting-started.md)
Set up LIMA and process your first voice memo. Takes about 15 minutes.

### 2. [Customizing Your AI](customizing-your-ai.md)
Choose and configure your local LLM (llama-swap, LM Studio, or Ollama), adjust context windows, and tweak prompts.

---

## Optional Guides

### [Using LIMA on Your Phone](using-lima-on-your-phone.md)
Access LIMA remotely via Tailscale. Record voice memos from anywhere.

### [Native GPU Whisper](native-whisper.md)
Speed up transcription with native GPU acceleration (macOS Metal or NVIDIA CUDA).

### [Where Is My Data?](where-is-my-data.md)
Understand file locations, open your notes in Obsidian, and set up backups.

### [Recipes](recipes.md)
Practical use cases: meeting recaps, action item extraction, brainstorm capture.

### [Audio Processing Guide](audio-processing-guide.md)
Advanced ffmpeg patterns for chunking long recordings and format conversion.

### [Benchmarks](benchmarks.md)
Measured numbers on real hardware: LLM serving layers (llama-swap vs Ollama) and Whisper model sizing (VRAM, speed, accuracy).

---

## When Things Go Wrong

### [Troubleshooting](troubleshooting.md)
Common issues and how to fix them.

---

## For Developers

### [MCP Setup](MCP_SETUP.md)
Connect Claude Code or other AI assistants to LIMA for workflow development.

### [Fine-tuning the Extraction Model](../finetune/README.md)
How the 4B `lima-extractor` student was distilled from a frontier teacher: corpus recipe, QLoRA run, blind evaluation, and every measured number.

---

## What's Next?

Ready to go deeper? The [BACKLOG](../BACKLOG.md) is a playground of ideas waiting to be explored.

> "This backlog isn't a to-do list — it's a playground. Pick one thread and pull. See where it takes you."
