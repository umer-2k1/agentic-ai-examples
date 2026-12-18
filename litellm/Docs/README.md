# LiteLLM Lab — learning notes

## Goal

Learn LiteLLM gateway behavior by seeing every request decision, not only the final answer.

## Design decisions (why)

### 1. Query classification runs first for every allowed query

A gateway should choose a model from the query intent, not from a fixed model name.
The lab uses an **LLM as a judge** (`classifier.alias` in `config.yaml`).
The judge returns strict JSON:

```json
{"task": "coding", "route": "coding", "complexity": "medium", "confidence": 0.99, "reason": "Code request"}
```

Rules:
- Every query that passes guardrails and rate limiting is classified.
- The classifier output is validated against the `tasks` table before routing.
- If the judge fails, returns bad JSON or an unknown route, a keyword heuristic classifies the query and the trace shows `heuristic-fallback`.
- Identical masked prompts reuse a cached classification for 5 minutes.
- Manual route override still lets the judge run, so the learning trace always shows the verdict.

### 2. Task -> alias mapping is explicit and editable

`config.yaml` owns the mapping from task category to LiteLLM Router alias.
Changing a model is a config edit, not a code edit.
Task categories cover fast answer, reasoning, coding, document generation, summarization and image generation.

### 3. Use LiteLLM's native OpenCode Go provider

LiteLLM 1.114.1 includes `opencode_go/` models with pricing rows and per-model endpoint selection.
We avoid forcing `api_base` because Claude uses the Anthropic-style path while DeepSeek/GLM/Qwen use the OpenAI-style path.
The provider chooses the correct route for each model.

### 4. Pricing comes from LiteLLM only

No rate table lives in this repo.
Costs come from:
- LiteLLM response cost (`response_cost`, including provider-reported OpenCode Go cost when present)
- LiteLLM `completion_cost`
- LiteLLM's built-in `model_cost` database for per-token rates

If a model is absent from the database, the trace says pricing is unavailable.

### 5. Real LiteLLM retries and fallback are visible

Retries, cooldown and fallbacks are configured in `router_settings`.
The outage lab builds a sandbox LiteLLM Router whose failed-provider deployments point to a closed local port, so LiteLLM itself performs the retry and fallback sequence.

### 6. In-memory state for a single-user lab

Cache, rate limiting, metrics and traces are in memory. This keeps setup simple.
Production LiteLLM Proxy can replace these with Redis, Postgres, virtual keys and budgets.

## Diagram

See [`diagrams/litellm-gateway.html`](diagrams/litellm-gateway.html) for the interactive diagram: click tasks, providers and feature tiles to watch a request route.
Static preview: [`diagrams/litellm-gateway.png`](diagrams/litellm-gateway.png).
Editable source: [`diagrams/litellm-gateway.excalidraw`](diagrams/litellm-gateway.excalidraw).
Vector version: [`diagrams/litellm-gateway.svg`](diagrams/litellm-gateway.svg).

