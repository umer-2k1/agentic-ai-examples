# LiteLLM Lab

An interactive learning project for **LiteLLM** as a smart LLM gateway. Send a query and watch every stage: guardrails, rate limiting, an **LLM query classifier**, cache, LiteLLM Router load balancing, retries, fallback, and live cost tracking.

Use this folder as a hands-on lab. Edit `config.yaml`, run experiments in the UI, and read the small backend files to see how each LiteLLM feature works.

---

## Quick start

Uses the repository's existing `venv`. Keys live in the repository root `.env`:

```
OPENCODE_BASE_URL=https://opencode.ai/inference/go/openai/v1
OPENCODE_API_KEY=...
GROQ_API_KEY=...
```

Run the lab from the `litellm` folder:

```bash
../venv/bin/pip install -r requirements.txt
../venv/bin/uvicorn apps.api:app --reload --port 8010
```

Open **http://localhost:8010**

The root `.env` is loaded automatically. Keys stay on the server and are never returned by the API or written into traces.

---

## Request flow

```
User query
   │
   ▼
1. Input guardrails       apps/guardrails.py
   │  PII masking (email, phone, card, SSN, secrets) + injection block
   │  Masked placeholders are restored in the final answer.
   ▼
2. Rate limit             apps/rate_limit.py
   │  20 requests / 60s sliding window per browser client (HTTP 429 + Retry-After)
   ▼
3. Query classifier       LLM judge through LiteLLM Router
   │  Every allowed query is classified first.
   │  Judge returns JSON: task, route, complexity, confidence, reason.
   │  Invalid JSON or provider failure -> keyword heuristic fallback.
   ▼
4. Task → alias map       config.yaml tasks table
   │  fast_answer        -> fast      -> DeepSeek V4.1 Flash
   │  reasoning          -> reasoning -> Kimi K3.1 Pro
   │  coding             -> coding    -> GLM-5.3
   │  document_generation-> writing   -> Claude Haiku 5.5
   │  summarization      -> summary   -> Qwen3.8 Flash
   │  image_generation   -> image     -> Gemini 4 Argon (see note below)
   ▼
5. Cache                  LiteLLM local cache (TTL 300s)
   │  Repeated prompt -> CACHE HIT, zero answer cost, saved cost shown.
   │  Classifier results are also cached locally by masked prompt.
   ▼
6. LiteLLM Router         apps/gateway.py + config.yaml
   │  Alias -> deployment (simple-shuffle, weights 2:1 for balanced pool)
   │  2 retries per deployment, then configured fallback alias (groq).
   │  OpenCode uses LiteLLM's native opencode_go/ provider.
   ▼
7. Cost & usage           LiteLLM built-in pricing database
      litellm.model_cost + response_cost + completion_cost.
      OpenCode Go responses also report provider usage cost.
      No hardcoded rates. Missing models show "pricing unavailable".
```

---

## What is in the UI

| Area | What you can do |
|---|---|
| **Playground** | Send any query with routing mode, cache, PII mask, injection guard and simulated OpenCode outage toggles. |
| **Request journey** | Seven stages light up in order with details and timing. Router attempts show each retry and fallback. |
| **Live routing map** | Packet animates from the gateway hub to the selected deployment. Failed attempt paths turn red, fallback turns amber. |
| **Call inspector** | Shows the classifier verdict (model, task, confidence, complexity, reason), final route, candidates, fallback chain and cost breakdown. |
| **Experiments** | One-click labs for routing tour, cache, outage failover, PII/injection guardrails, weighted load balancing and rate-limit burst. |
| **Observability** | Requests, total cost, cache savings, tokens, fallback/retry count, guardrail blocks, provider/alias bars and per-model cost table. Click a recent row for its full JSON trace. |
| **Config & code** | Live `config.yaml` editor with save + hot reload. Change a model, weight, fallback, limit or cache setting and reload without restarting. |

### Quick experiments to try

1. **Smart routing tour** – four prompts classified into fast answer, coding, reasoning and document generation.
2. **Cache lab** – call the same prompt twice. Second call shows `CACHE HIT` and saved answer cost.
3. **Retry + fallback lab** – simulates an OpenCode outage by pointing OpenCode deployments at an unreachable local port inside a sandbox LiteLLM Router. LiteLLM retries twice, then falls back to Groq.
4. **Guardrail lab** – masks an email and card number before the classifier or answer model sees them, then restores them in the answer. Injection prompt is blocked before any provider call.
5. **Load balancing lab** – six calls to `balanced` (OpenCode weight 2, Groq weight 1), with real provider distribution.
6. **Rate limiting lab** – burst 22 requests; 20 pass, 2 get HTTP 429. The limiter runs before cache, so cached repeats still consume quota.

---

## Project layout

```
litellm/
├── config.yaml              model_list, routing weights, fallbacks, cache, limits, tasks, classifier
├── requirements.txt
├── .env.example             variable names only
├── apps/
│   ├── config.py            root .env loader + YAML validation/expansion
│   ├── guardrails.py        PII regex + masking/restore + injection patterns
│   ├── rate_limit.py        per-client sliding-window limiter
│   ├── gateway.py           main pipeline: classifier, LiteLLM Router, callbacks, cost, cache, simulation
│   ├── store.py             in-memory metrics and trace history
│   └── api.py               FastAPI JSON API + static UI
├── web/
│   ├── index.html           single-page dashboard
│   ├── styles.css           dark observability theme
│   └── app.js               frontend logic, animations, experiments
└── Docs/
    └── README.md            learning diary and design reasons
```

---

## API endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/health` | Gateway status, env variable presence, LiteLLM version |
| `GET` | `/api/models` | Aliases, deployments, task table, classifier, pricing |
| `POST` | `/api/chat` | Run the full gateway pipeline; returns the trace |
| `GET` | `/api/metrics` | Aggregated stats, bars, recent requests |
| `GET` | `/api/trace/{id}` | Full stored trace for one request |
| `GET` | `/api/config` | Raw `config.yaml` (only `${VAR}` placeholders) |
| `PUT` | `/api/config` | Validate, save and hot-reload router config |
| `POST` | `/api/config/reload` | Reload config from disk |
| `GET` | `/api/rate-limit` | Current client window |
| `POST` | `/api/rate-limit/reset` | Reset current client window |
| `POST` | `/api/reset` | Clear metrics, cache, rate windows and traces |

Example request:

```bash
curl -s http://localhost:8010/api/chat \
  -H 'Content-Type: application/json' \
  -H 'X-Client-Id: my-browser' \
  -d '{
    "prompt": "Write a Python debounce decorator.",
    "route": "auto",
    "cache": true,
    "guardrails": {"pii_masking": true, "prompt_injection": true},
    "simulate_outages": []
  }'
```

`route: "auto"` lets the LLM classifier choose the alias. Set `route` to `fast`, `reasoning`, `coding`, `writing`, `summary`, `image`, `balanced` or `groq` to override the final route manually. The classifier still runs and its verdict stays visible in the trace.

---

## Swap models with config

Edit `litellm/config.yaml` or use the **Config** tab in the UI, then click **Save & reload**.

Examples:

- Change `coding` to another model from LiteLLM's pricing database:
  ```yaml
  - model_name: coding
    litellm_params:
      model: opencode_go/glm-5.3-flash
      api_key: ${OPENCODE_API_KEY}
      reasoning_effort: low
    model_info:
      id: opencode-glm-flash
      display_name: GLM-5.3 Flash
      provider: OpenCode
      role: Coding
  ```
- Change the classifier judge:
  ```yaml
  classifier:
    alias: fast
  ```
- Change load balancing weights: edit `weight:` values in the two `balanced` deployments.
- Change retry/fallback behavior: edit `router_settings.num_retries` and `router_settings.fallbacks`.
- Change cache TTL or rate limit: edit `cache.ttl_seconds` or `rate_limit.requests_per_minute`.

Every task alias should also have a fallback entry in `router_settings.fallbacks` so provider failures fail over cleanly.

---

## Notes

- **Why `opencode_go/` models?** LiteLLM ships a native `opencode_go` provider and built-in pricing rows for these models. LiteLLM also selects the correct endpoint family per model (OpenAI-style for DeepSeek/GLM/Qwen, Anthropic-style for Claude), so `config.yaml` does not force a single `api_base`.
- **Vision/image note:** LiteLLM's model list for OpenCode Go outputs text. The `image_generation` task is wired so you can see the classifier and routing work; replace the `image` alias model with an image-capable deployment when you have one.
- **Pricing:** No rates are hardcoded in this project. The UI and traces read `litellm.model_cost`, LiteLLM `response_cost`, and `completion_cost`. OpenCode Go can also report provider usage cost in the response. If a model is missing from the database, the trace marks pricing as unavailable instead of inventing a number.
- **Simulated outage:** The sandbox Router changes OpenCode deployments to `http://127.0.0.1:9/v1` for that request. The retry and fallback attempts are real LiteLLM Router attempts.
- **Production path:** This lab uses in-memory cache, rate limiting and metrics so it runs with zero extra services. In production, LiteLLM Proxy supports Redis cache/rate limits, virtual keys, budgets and a self-hosted gateway.
