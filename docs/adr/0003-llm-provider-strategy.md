# ADR-0003: Provider-agnostic LLM layer, local-first

- Status: accepted
- Date: 2026-12-05

## Context
Budget is $5 of OpenAI credit. A local GPU (RTX 4060, 8 GB VRAM) runs 7–8B models via Ollama.
Development needs hundreds of LLM runs; the final evaluation needs a reliable model.

## Decision
- All LLM calls go through one internal interface; a YAML config maps **each agent node to a model**
  (`openai:<model>` or `ollama:<model>`).
- Development and debugging run on Ollama (`qwen2.5:7b`, free).
- OpenAI (cheapest capable mini-tier model) is used for final evaluation runs and the demo.
- Every call's token usage and cost is written to Postgres; a **hard spend cap** blocks OpenAI calls
  once the configured limit (default $4) is reached.
- Embeddings run locally (`nomic-embed-text` via Ollama).

## Consequences
- The evaluation can compare local vs hosted models on accuracy, cost and latency.
- Small local models are weaker at strict JSON output: mitigated with small schemas, Ollama's
  JSON-schema mode and Pydantic validation with retry.
