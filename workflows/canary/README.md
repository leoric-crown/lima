# Canary: spike-tool-chain

A two-tool chain for checking that n8n's tool calling works end to end with
the local model: after an n8n upgrade, a new LLM backend, or a new model.
Not imported by `make seed`; import it by hand when you need it.

It exists because a multi-round tool chain is where serving layers differ. In
the July 2026 serving-layer spike, Ollama ran a thinking model through it with
speculative calculator calls on placeholder arguments (`unit_price * 17`),
while llama.cpp ran the same model cleanly. A single extraction call, like the
memo workflow's, doesn't exercise this.

## Run it

1. n8n: Workflows → Import from file → `spike-tool-chain.json`. The "Local
   model" credential reconnects by ID; pick the model to test in the
   *Local Model* node.
2. `https://<N8N_HOST>/` must be served (`make up` does it when N8N_HOST is this
   machine's tailnet name): the editor's chat panel posts to the test webhook,
   which n8n builds from `WEBHOOK_URL`. Without it the panel says "Failed to
   receive response" and no execution is created.
3. Open the chat panel and send:

   > Look up the unit price of item X with the lookup_price tool, then use the
   > calculator to compute the total for 17 units, then answer with just the
   > number.

## Pass

- Answer **2337.5** (`lookup_price` returns 137.5; 137.5 × 17).
- Execution log: `lookup_price` once, **then** `Calculator` once; 3 model
  calls (ask lookup, ask calculation, answer).

Record verbatim if it fails: a tool call narrated as text instead of run; a
parser or "Cannot use tools with stream" error; the second tool never
running; repeated calls or placeholder arguments.

## Results

| Date | n8n | Backend | Model | Result |
|---|---|---|---|---|
| 2026-07-02 | 1.123.5 | llama-swap + llama.cpp | Qwen3-8B / Qwen3-Coder-30B | Pass (2.25 s warm / ~11 s cold) |
| 2026-07-02 | 1.123.5 | Ollama 0.31.1 | qwen3:8b | Pass with fumbling: repeated both tool calls, ~30 s |
| 2026-12-06 | 2.46.6 | llama-swap + llama.cpp b13039 | Qwen4-35B-A3B (thinking, Default effort) | Pass: 3 model calls, 7.3 s, ~290 tokens |
