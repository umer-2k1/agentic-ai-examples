"""LiteLLM gateway: classifier routing, retries, fallback, cache, guardrails, cost.

Request flow in Gateway.handle():
  1. Input guardrails       apps/guardrails.py
  2. Rate limit             apps/rate_limit.py
  3. Query classifier       LLM judge through LiteLLM Router (heuristic fallback)
  4. Cache + smart router   LiteLLM Router(alias) with retries and fallback
  5. Cost & usage           LiteLLM's built-in pricing database and cost calculator
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import math
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import litellm
from litellm import Router
from litellm.caching.caching import Cache
from litellm.integrations.custom_logger import CustomLogger

from .config import env_status, iter_deployments, load_config, read_raw_config, write_raw_config
from .guardrails import restore_pii, run_input_guardrails
from .rate_limit import SlidingWindowLimiter
from .store import MetricsStore, now_iso

SIMULATED_BASE_URL = "http://127.0.0.1:9/v1"
SIMULATED_API_KEY = "sk-simulated-outage"
CLASSIFIER_CACHE_TTL = 300.0


def _monotonic_ms() -> float:
    return time.perf_counter() * 1000.0


def _safe_error(exc: BaseException) -> tuple[str, str, int | None]:
    """Return (type, short message, status code) without leaking secrets."""
    error_type = type(exc).__name__
    status = getattr(exc, "status_code", None)
    message = str(exc) or error_type
    for secret in (os.getenv("OPENCODE_API_KEY", ""), os.getenv("GROQ_API_KEY", "")):
        if secret:
            message = message.replace(secret, "***")
    message = " ".join(message.split())
    if len(message) > 190:
        message = message[:187] + "..."
    return error_type, message, int(status) if status else None


@dataclass
class RequestEvents:
    trace_id: str
    requested_alias: str
    started: float = field(default_factory=time.monotonic)
    events: list[dict[str, Any]] = field(default_factory=list)


class EventBus(CustomLogger):
    """Single LiteLLM callback logger feeding per-request attempt lists."""

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._active: dict[str, RequestEvents] = {}

    def begin(self, trace_id: str, requested_alias: str) -> RequestEvents:
        ctx = RequestEvents(trace_id=trace_id, requested_alias=requested_alias)
        with self._lock:
            self._active[trace_id] = ctx
        return ctx

    def finish(self, trace_id: str) -> RequestEvents | None:
        with self._lock:
            return self._active.pop(trace_id, None)

    def _trace_id(self, kwargs: dict[str, Any]) -> str | None:
        candidates: list[Any] = []
        params = kwargs.get("litellm_params") or {}
        if isinstance(params, dict):
            meta = params.get("metadata")
            if isinstance(meta, dict):
                candidates.append(meta.get("trace_id"))
        if isinstance(kwargs.get("metadata"), dict):
            candidates.append(kwargs["metadata"].get("trace_id"))
        std = kwargs.get("standard_logging_object")
        if isinstance(std, dict):
            meta = std.get("metadata")
            if isinstance(meta, dict):
                candidates.append(meta.get("trace_id"))
            candidates.append(std.get("trace_id"))
        for value in candidates:
            if isinstance(value, str) and value:
                return value
        return None

    def _record(self, kwargs: dict[str, Any], success: bool) -> None:
        trace_id = self._trace_id(kwargs)
        if not trace_id:
            return
        with self._lock:
            ctx = self._active.get(trace_id)
        if not ctx:
            return
        params = kwargs.get("litellm_params") or {}
        if not isinstance(params, dict):
            params = {}
        std = kwargs.get("standard_logging_object") or {}
        if not isinstance(std, dict):
            std = {}
        model_info = params.get("model_info") or {}
        if not isinstance(model_info, dict):
            model_info = {}

        exception = kwargs.get("exception")
        error_type, error_message, error_status = ("", "", None)
        if not success and exception is not None:
            error_type, error_message, error_status = _safe_error(exception)

        duration_ms = 0.0
        start_time = kwargs.get("start_time")
        end_time = kwargs.get("end_time")
        try:
            if start_time is not None and end_time is not None and hasattr(start_time, "timestamp") and hasattr(end_time, "timestamp"):
                duration_ms = max(0.0, (end_time - start_time).total_seconds() * 1000.0)
        except Exception:
            duration_ms = 0.0
        if duration_ms <= 0:
            try:
                duration_ms = float(kwargs.get("llm_api_duration_ms") or 0.0)
            except (TypeError, ValueError):
                duration_ms = 0.0

        event = {
            "success": success,
            "model": kwargs.get("model") or params.get("model") or std.get("model"),
            "provider": kwargs.get("custom_llm_provider")
            or params.get("custom_llm_provider")
            or std.get("custom_llm_provider"),
            "model_id": kwargs.get("model_id") or std.get("model_id") or model_info.get("id"),
            "model_group": kwargs.get("model_group")
            or std.get("model_group")
            or params.get("model_group"),
            "api_base": kwargs.get("api_base") or params.get("api_base"),
            "error_type": error_type,
            "error": error_message,
            "error_status": error_status,
            "at": time.monotonic(),
            "ms": round(duration_ms, 1),
        }
        with self._lock:
            ctx.events.append(event)

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        self._record(kwargs, True)

    async def async_log_failure_event(self, kwargs, response_obj, start_time, end_time):
        self._record(kwargs, False)

    def log_success_event(self, kwargs, response_obj, start_time, end_time):
        self._record(kwargs, True)

    def log_failure_event(self, kwargs, response_obj, start_time, end_time):
        self._record(kwargs, False)


EVENT_BUS = EventBus()
litellm.callbacks = [EVENT_BUS]
litellm.drop_params = True


def _usage_dict(response: Any) -> dict[str, int]:
    usage = getattr(response, "usage", None)
    if usage is None and isinstance(response, dict):
        usage = response.get("usage")
    if usage is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    if hasattr(usage, "model_dump"):
        usage = usage.model_dump()
    elif isinstance(usage, dict):
        usage = dict(usage)
    else:
        usage = {
            "prompt_tokens": getattr(usage, "prompt_tokens", 0),
            "completion_tokens": getattr(usage, "completion_tokens", 0),
            "total_tokens": getattr(usage, "total_tokens", 0),
        }
    prompt = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    completion = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
    total = int(usage.get("total_tokens") or prompt + completion)
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total}


def _response_content(response: Any) -> str:
    try:
        choices = response.choices
        if not choices:
            return ""
        message = choices[0].message
        content = getattr(message, "content", None)
        if content is None and isinstance(message, dict):
            content = message.get("content")
        if content is None and isinstance(choices[0], dict):
            content = choices[0].get("message", {}).get("content")
        if isinstance(content, list):
            return " ".join(
                part.get("text", "") if isinstance(part, dict) else str(part) for part in content
            )
        return content or ""
    except Exception:
        return ""


def _hidden(response: Any) -> dict[str, Any]:
    hidden = getattr(response, "_hidden_params", None)
    return hidden if isinstance(hidden, dict) else {}


def _fmt_usd(value: float) -> str:
    value = float(value or 0.0)
    if value == 0:
        return "$0.000000"
    if value >= 0.01:
        return f"${value:.4f}"
    return f"${value:.6f}"


class Gateway:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.store = MetricsStore()
        self.limiter = SlidingWindowLimiter(20)
        self.config: dict[str, Any] = {}
        self.raw_config: str = ""
        self.router: Router | None = None
        self.sandbox_routers: dict[tuple[str, ...], Router] = {}
        self.deployments: list[dict[str, Any]] = []
        self.alias_deployments: dict[str, list[dict[str, Any]]] = {}
        self.deploy_by_id: dict[str, dict[str, Any]] = {}
        self.tasks: dict[str, Any] = {}
        self.config_loaded_at: str | None = None
        self._cache_savings: dict[str, float] = {}
        self._cache_lock = threading.Lock()
        self._classifier_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self.reload()

    # ------------------------------------------------------------------
    # Config loading + LiteLLM Router construction
    # ------------------------------------------------------------------
    def reload(self) -> dict[str, Any]:
        with self.lock:
            cfg = load_config()
            raw = read_raw_config()
            self.config = cfg
            self.raw_config = raw
            self.tasks = cfg.get("tasks") or {}
            self.deployments = list(iter_deployments(cfg))
            self.alias_deployments = {}
            self.deploy_by_id = {}
            for dep in self.deployments:
                self.alias_deployments.setdefault(dep["alias"], []).append(dep)
                self.deploy_by_id[dep["id"]] = dep

            self._setup_cache(cfg)
            router_settings = cfg.get("router_settings") or {}
            self.router = Router(**self._router_kwargs(cfg, router_settings))
            self.sandbox_routers = {}
            with self._cache_lock:
                self._classifier_cache.clear()
            self.limiter.set_limit(int((cfg.get("rate_limit") or {}).get("requests_per_minute", 20)))
            self.config_loaded_at = now_iso()
            return self._models_payload()

    def _setup_cache(self, cfg: dict[str, Any]) -> None:
        cache_cfg = cfg.get("cache") or {}
        if not cache_cfg.get("enabled", True):
            litellm.cache = None
            return
        ttl = int(cache_cfg.get("ttl_seconds", 300))
        cache_type = cache_cfg.get("type", "local")
        if cache_type not in ("local", "in-memory", "memory"):
            cache_type = "local"
        try:
            litellm.cache = Cache(type=cache_type, ttl=ttl)
        except TypeError:
            litellm.cache = Cache(type=cache_type)

    def _router_kwargs(self, cfg: dict[str, Any], router_settings: dict[str, Any]) -> dict[str, Any]:
        model_list = copy.deepcopy(cfg.get("model_list") or [])
        fallbacks = router_settings.get("fallbacks") or []
        kwargs: dict[str, Any] = {
            "model_list": model_list,
            "routing_strategy": router_settings.get("routing_strategy", "simple-shuffle"),
            "num_retries": int(router_settings.get("num_retries", 2)),
            "retry_after": router_settings.get("retry_after", 0),
            "allowed_fails": router_settings.get("allowed_fails", 1),
            "cooldown_time": router_settings.get("cooldown_time", 20),
            "timeout": router_settings.get("timeout", 45),
            "fallbacks": fallbacks,
            "set_verbose": False,
        }
        cache_cfg = cfg.get("cache") or {}
        if cache_cfg.get("enabled", True):
            kwargs["cache_responses"] = True
            kwargs["cache_kwargs"] = {"ttl": int(cache_cfg.get("ttl_seconds", 300))}
        return kwargs

    def _get_router(self, failed_providers: list[str]) -> Router:
        if not failed_providers:
            return self.router
        key = tuple(sorted({p.lower() for p in failed_providers}))
        with self.lock:
            router = self.sandbox_routers.get(key)
            if router is not None:
                return router
            cfg = copy.deepcopy(self.config)
            model_list = []
            for item in cfg.get("model_list") or []:
                info = item.get("model_info") or {}
                params = item.get("litellm_params") or {}
                provider = str(info.get("provider", "")).lower()
                if provider in key:
                    params["api_base"] = SIMULATED_BASE_URL
                    params["api_key"] = SIMULATED_API_KEY
                model_list.append(item)
            cfg["model_list"] = model_list
            router_settings = cfg.get("router_settings") or {}
            kwargs = self._router_kwargs(cfg, router_settings)
            kwargs["cache_responses"] = False
            router = Router(**kwargs)
            self.sandbox_routers[key] = router
            return router

    def write_config(self, raw: str) -> dict[str, Any]:
        with self.lock:
            write_raw_config(raw)
            return self.reload()

    def reload_from_disk(self) -> dict[str, Any]:
        return self.reload()

    # ------------------------------------------------------------------
    # Model metadata + LiteLLM built-in pricing
    # ------------------------------------------------------------------
    def pricing_for(self, underlying_model: str, provider: str = "") -> dict[str, Any]:
        """Read pricing live from LiteLLM's built-in pricing database."""
        model_cost = getattr(litellm, "model_cost", {}) or {}
        bare = underlying_model.split("/", 1)[1] if "/" in underlying_model else underlying_model
        candidates = [
            underlying_model,
            bare,
            f"groq/{bare}" if provider == "Groq" else "",
            bare.split("/")[-1],
        ]
        for key in candidates:
            if not key:
                continue
            row = model_cost.get(key)
            if isinstance(row, dict) and row.get("input_cost_per_token") is not None:
                try:
                    input_rate = float(row.get("input_cost_per_token") or 0) * 1_000_000
                    output_rate = float(row.get("output_cost_per_token") or 0) * 1_000_000
                except (TypeError, ValueError):
                    continue
                return {
                    "available": True,
                    "input_per_million": round(input_rate, 4),
                    "output_per_million": round(output_rate, 4),
                    "source": "LiteLLM built-in pricing database",
                    "matched_key": key,
                }
        return {
            "available": False,
            "input_per_million": None,
            "output_per_million": None,
            "source": "Not in LiteLLM built-in pricing database",
            "matched_key": None,
        }

    def _api_host(self, dep: dict[str, Any]) -> str:
        if dep.get("provider") == "Groq":
            return "api.groq.com"
        base = os.getenv("OPENCODE_BASE_URL", "")
        host = urlparse(base).hostname if base else None
        return host or "opencode.ai"

    def _deployment_public(self, dep: dict[str, Any]) -> dict[str, Any]:
        return {
            **dep,
            "pricing": self.pricing_for(dep["model"], dep["provider"]),
            "api_host": self._api_host(dep),
        }

    def _models_payload(self) -> dict[str, Any]:
        cfg = self.config
        aliases = [
            {"alias": alias, "deployments": [self._deployment_public(d) for d in deps]}
            for alias, deps in self.alias_deployments.items()
        ]
        flat = [self._deployment_public(d) for d in self.deployments]
        router_settings = cfg.get("router_settings") or {}
        return {
            "aliases": aliases,
            "deployments": flat,
            "tasks": self.tasks,
            "classifier": cfg.get("classifier") or {},
            "router": {
                "routing_strategy": router_settings.get("routing_strategy", "simple-shuffle"),
                "num_retries": router_settings.get("num_retries", 2),
                "retry_after": router_settings.get("retry_after", 0),
                "allowed_fails": router_settings.get("allowed_fails", 1),
                "cooldown_time": router_settings.get("cooldown_time", 20),
                "timeout": router_settings.get("timeout", 45),
                "fallbacks": router_settings.get("fallbacks") or [],
            },
            "rate_limit": cfg.get("rate_limit") or {},
            "cache": cfg.get("cache") or {},
            "guardrails": cfg.get("guardrails") or {},
            "providers": sorted({d["provider"] for d in flat}),
            "config_loaded_at": self.config_loaded_at,
        }

    def models_payload(self) -> dict[str, Any]:
        with self.lock:
            return self._models_payload()

    # ------------------------------------------------------------------
    # Query classifier (LLM as judge) + keyword fallback
    # ------------------------------------------------------------------
    def _heuristic_task(self, prompt: str) -> tuple[str, str, float, str]:
        text = prompt.lower()
        if any(k in text for k in ("generate an image", "generate a picture", "draw ", "draw me", "logo", "illustration", "poster", "image of", "picture of")):
            return "image_generation", "medium", 0.72, "Keyword match: image or visual request."
        if any(k in text for k in ("summarize", "summarise", "summary", "tl;dr", "key points", "condense", "extract key")):
            return "summarization", "low", 0.76, "Keyword match: summary or extraction request."
        if any(k in text for k in ("write a report", "write an email", "draft ", "cover letter", "proposal", "essay", "letter to", "document", "documentation")):
            return "document_generation", "medium", 0.70, "Keyword match: document or writing request."
        if any(k in text for k in ("```", "def ", "class ", "function ", "python", "javascript", "typescript", "sql", "regex", "code", "bug", "decorator")):
            return "coding", "medium", 0.80, "Keyword match: code or technical implementation."
        if any(k in text for k in ("compare", "contrast", "analyze", "analyse", "prove", "trade-off", "tradeoff", "architecture", "root cause", "step-by-step", "why ")):
            return "reasoning", "medium", 0.75, "Keyword match: analysis or multi-step reasoning."
        return "fast_answer", "low", 0.65, "No specialist keyword found; fast answer."

    def _allowed_task_routes(self) -> list[dict[str, Any]]:
        rows = []
        for task_key, task_cfg in self.tasks.items():
            alias = task_cfg.get("alias")
            if alias in self.alias_deployments:
                rows.append({
                    "task": task_key,
                    "alias": alias,
                    "label": task_cfg.get("label", task_key),
                    "hint": task_cfg.get("hint", ""),
                })
        return rows

    def _classifier_system_prompt(self) -> str:
        rows = self._allowed_task_routes()
        lines = [
            "You are the query classifier and router for an LLM gateway.",
            "Classify the user's query and pick exactly one route from this table:",
        ]
        for row in rows:
            lines.append(f"- task: {row['task']} | route: {row['alias']} | {row['label']}: {row['hint']}")
        lines += [
            "Rules:",
            "1. Pick the single best task and its matching route.",
            "2. Use fast_answer for greetings, quick facts, date/time questions, simple calculations and short direct answers.",
            "3. Use reasoning for analysis, comparisons, trade-offs, planning and proofs.",
            "4. Use coding for any code, debugging, SQL, regex or technical config.",
            "5. Use document_generation for emails, reports, proposals, letters and essays.",
            "6. Use summarization for summaries, extraction, TL;DR and key points.",
            "7. Use image_generation for drawing, logos, illustrations or image requests.",
            'Return ONLY JSON: {"task":"...","route":"...","complexity":"low|medium|high","confidence":0.0,"reason":"short reason"}',
        ]
        return "\n".join(lines)

    def _parse_classifier_output(self, raw: str) -> dict[str, Any] | None:
        text = (raw or "").strip()
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        match = re.search(r"\{[\s\S]*\}", text)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except Exception:
            return None
        if not isinstance(data, dict):
            return None
        return data

    def _normalize_task(self, value: Any) -> str | None:
        text = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
        synonyms = {
            "fast": "fast_answer", "general": "fast_answer", "quick": "fast_answer",
            "simple": "fast_answer", "qa": "fast_answer", "chat": "fast_answer",
            "reason": "reasoning", "analysis": "reasoning",
            "code": "coding", "programming": "coding", "debugging": "coding",
            "document": "document_generation", "writing": "document_generation",
            "write": "document_generation", "email": "document_generation",
            "summary": "summarization", "summarize": "summarization", "summarise": "summarization",
            "image": "image_generation", "image_gen": "image_generation", "visual": "image_generation",
        }
        if text in self.tasks:
            return text
        mapped = synonyms.get(text)
        if mapped in self.tasks:
            return mapped
        return None

    def _task_for_alias(self, alias: str) -> str | None:
        for task_key, cfg in self.tasks.items():
            if cfg.get("alias") == alias:
                return task_key
        return None

    def _alias_for_task(self, task_key: str, fallback: str = "fast") -> str:
        cfg = self.tasks.get(task_key) or {}
        alias = cfg.get("alias", fallback)
        return alias if alias in self.alias_deployments else fallback

    def _task_label(self, task_key: str) -> str:
        cfg = self.tasks.get(task_key) or {}
        return cfg.get("label", task_key or "Unknown")

    def _heuristic_classifier(self, prompt: str, note: str = "") -> dict[str, Any]:
        task_key, complexity, confidence, reason = self._heuristic_task(prompt)
        alias = self._alias_for_task(task_key)
        return {
            "enabled": True,
            "method": "heuristic-fallback",
            "cached": False,
            "task": task_key,
            "task_label": self._task_label(task_key),
            "route": alias,
            "complexity": complexity,
            "confidence": confidence,
            "reason": (f"{note} {reason}".strip() if note else reason),
            "model": None,
            "provider": None,
            "deployment_id": None,
            "fallback_used": False,
            "tokens": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "cost_usd": 0.0,
            "pricing_available": False,
            "ms": 0.0,
        }

    async def _classify(
        self,
        prompt: str,
        router: Router,
        simulated_outages: list[str],
        request_id: str,
    ) -> dict[str, Any]:
        cfg = self.config.get("classifier") or {}
        started = _monotonic_ms()
        if not cfg.get("enabled", True):
            result = self._heuristic_classifier(prompt)
            result["enabled"] = False
            result["method"] = "disabled"
            result["reason"] = "Classifier disabled in config; heuristic fallback used."
            return result

        cache_key = hashlib.sha256(prompt.encode()).hexdigest()
        now = time.monotonic()
        with self._cache_lock:
            cached_row = self._classifier_cache.get(cache_key)
            if cached_row and now - cached_row[0] < CLASSIFIER_CACHE_TTL:
                cached = copy.deepcopy(cached_row[1])
                cached["method"] = "llm-judge-cache"
                cached["cached"] = True
                cached["tokens"] = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
                cached["cost_usd"] = 0.0
                cached["ms"] = round(_monotonic_ms() - started, 1)
                return cached

        classifier_alias = cfg.get("alias", "groq")
        if classifier_alias not in self.alias_deployments:
            classifier_alias = "fast" if "fast" in self.alias_deployments else next(iter(self.alias_deployments), "fast")
        max_tokens = max(40, min(400, int(cfg.get("max_tokens", 160))))
        temperature = float(cfg.get("temperature", 0.0) or 0.0)
        classify_id = f"classify_{request_id}"
        EVENT_BUS.begin(classify_id, classifier_alias)
        response = None
        error: BaseException | None = None
        try:
            response = await router.acompletion(
                model=classifier_alias,
                messages=[
                    {"role": "system", "content": self._classifier_system_prompt()},
                    {"role": "user", "content": prompt},
                ],
                max_tokens=max_tokens,
                temperature=temperature,
                metadata={"trace_id": classify_id, "source": "litellm-lab-classifier"},
                cache={"no-cache": True, "no-store": True},
            )
        except Exception as exc:  # noqa: BLE001
            error = exc
        ctx = EVENT_BUS.finish(classify_id)
        attempts = self._build_attempts(ctx, simulated_outages)
        ms = round(_monotonic_ms() - started, 1)

        if error is not None or response is None:
            note = f"LLM judge unavailable ({type(error).__name__ if error else 'no response'})."
            result = self._heuristic_classifier(prompt, note=note)
            result["ms"] = ms
            return result

        raw_text = _response_content(response)
        parsed = self._parse_classifier_output(raw_text)
        route_info = self._route_from_attempts(attempts, response, classifier_alias)
        usage = _usage_dict(response)
        cost = self._calculate_cost(response, usage, route_info, False)

        allowed_aliases = {row["alias"] for row in self._allowed_task_routes()}
        task_key = self._normalize_task((parsed or {}).get("task"))
        route_alias = str((parsed or {}).get("route") or "").strip().lower()
        if route_alias not in allowed_aliases:
            route_alias = ""
        if not task_key and route_alias:
            task_key = self._task_for_alias(route_alias)
        if task_key and not route_alias:
            route_alias = self._alias_for_task(task_key)
        if not task_key or not route_alias:
            note = "LLM judge returned invalid JSON." if not parsed else "LLM judge returned an unknown task or route."
            result = self._heuristic_classifier(prompt, note=note)
            result["ms"] = ms
            result["tokens"] = usage
            result["cost_usd"] = cost["usd"]
            result["pricing_available"] = cost["pricing_available"]
            result["model"] = route_info.get("display_name")
            result["provider"] = route_info.get("provider")
            result["deployment_id"] = route_info.get("deployment_id")
            return result

        complexity = str((parsed or {}).get("complexity") or "medium").strip().lower()
        if complexity not in ("low", "medium", "high"):
            complexity = "medium"
        try:
            confidence = float((parsed or {}).get("confidence", 0.75))
        except (TypeError, ValueError):
            confidence = 0.75
        confidence = max(0.0, min(1.0, confidence))
        reason_text = " ".join(str((parsed or {}).get("reason") or "").split())[:160] or "LLM judge selected this route."

        fallback_used = any(a.get("fallback") for a in attempts)
        result = {
            "enabled": True,
            "method": "llm-judge",
            "cached": False,
            "task": task_key,
            "task_label": self._task_label(task_key),
            "route": route_alias,
            "complexity": complexity,
            "confidence": round(confidence, 2),
            "reason": reason_text,
            "model": route_info.get("display_name"),
            "provider": route_info.get("provider"),
            "deployment_id": route_info.get("deployment_id"),
            "fallback_used": fallback_used,
            "tokens": usage,
            "cost_usd": cost["usd"],
            "pricing_available": cost["pricing_available"],
            "pricing_source": cost["pricing_source"],
            "ms": ms,
        }
        with self._cache_lock:
            self._classifier_cache[cache_key] = (time.monotonic(), copy.deepcopy(result))
        return result

    # ------------------------------------------------------------------
    # Resolve callback events to deployment metadata
    # ------------------------------------------------------------------
    def _match_deployment(self, event: dict[str, Any], requested_alias: str) -> dict[str, Any] | None:
        model_id = event.get("model_id")
        if model_id and model_id in self.deploy_by_id:
            return self.deploy_by_id[model_id]
        event_model = str(event.get("model") or "")
        if not event_model:
            return None
        event_provider = str(event.get("provider") or "").lower()
        event_bare = event_model.split("/")[-1]

        def provider_ok(dep: dict[str, Any]) -> bool:
            if not event_provider:
                return True
            return ("groq" in event_provider) == (dep["provider"] == "Groq")

        groups = [self.alias_deployments.get(requested_alias, []), self.deployments]
        for group in groups:
            for dep in group:
                if not provider_ok(dep):
                    continue
                underlying = dep["model"]
                bare = underlying.split("/", 1)[1] if "/" in underlying else underlying
                if event_model in (underlying, bare):
                    return dep
        for group in groups:
            for dep in group:
                if not provider_ok(dep):
                    continue
                underlying = dep["model"]
                bare = underlying.split("/", 1)[1] if "/" in underlying else underlying
                if event_bare == bare.split("/")[-1]:
                    return dep
        return None

    def _build_attempts(self, ctx: RequestEvents | None, simulated: list[str]) -> list[dict[str, Any]]:
        if not ctx or not ctx.events:
            return []
        events = sorted(ctx.events, key=lambda e: e.get("at", 0))
        attempts: list[dict[str, Any]] = []
        asked_alias = ctx.requested_alias
        asked_ids = {d["id"] for d in self.alias_deployments.get(asked_alias, [])}
        for index, event in enumerate(events, start=1):
            dep = self._match_deployment(event, asked_alias)
            ok = bool(event.get("success"))
            fallback = bool(dep and dep["id"] not in asked_ids and ok)
            provider = (dep or {}).get("provider") or ("Groq" if "groq" in str(event.get("provider", "")).lower() else "OpenCode")
            display = (dep or {}).get("display_name") or event.get("model") or "unknown"
            model = (dep or {}).get("model") or event.get("model") or "unknown"
            deployment_id = (dep or {}).get("id") or event.get("model_id") or f"{provider}-{model}"
            ms = float(event.get("ms") or 0.0)
            simulated_flag = any(
                p.lower() in {provider.lower(), str((dep or {}).get("provider", "")).lower()} for p in simulated
            )
            attempts.append({
                "index": index,
                "alias": asked_alias,
                "deployment_id": deployment_id,
                "display_name": display,
                "provider": provider,
                "model": model,
                "status": "ok" if ok else "error",
                "error_type": event.get("error_type") or None,
                "error": event.get("error") or None,
                "error_status": event.get("error_status"),
                "ms": round(ms, 1),
                "fallback": fallback,
                "retry": index > 1 and not fallback,
                "simulated": simulated_flag,
            })
        return attempts

    def _route_from_attempts(
        self, attempts: list[dict[str, Any]], response: Any, requested_alias: str
    ) -> dict[str, Any]:
        final_dep = None
        for attempt in reversed(attempts):
            if attempt["status"] == "ok":
                final_dep = self.deploy_by_id.get(attempt["deployment_id"])
                break
        if final_dep is None and response is not None:
            event = {
                "model": getattr(response, "model", None),
                "provider": _hidden(response).get("custom_llm_provider"),
            }
            if event["model"]:
                final_dep = self._match_deployment(event, requested_alias)
        if final_dep is None:
            deps = self.alias_deployments.get(requested_alias) or self.deployments
            final_dep = deps[0] if deps else {
                "alias": requested_alias, "id": requested_alias, "display_name": requested_alias,
                "provider": "unknown", "model": requested_alias, "role": "", "weight": 1,
            }
        return {
            "alias": final_dep["alias"],
            "deployment_id": final_dep["id"],
            "display_name": final_dep["display_name"],
            "provider": final_dep["provider"],
            "model": final_dep["model"],
            "role": final_dep.get("role", ""),
            "weight": final_dep.get("weight", 1),
            "api_host": self._api_host(final_dep),
        }

    # ------------------------------------------------------------------
    # Cost calculation (LiteLLM built-in pricing only)
    # ------------------------------------------------------------------
    def _calculate_cost(
        self,
        response: Any,
        usage: dict[str, int],
        route: dict[str, Any],
        cache_hit: bool,
    ) -> dict[str, Any]:
        pricing = self.pricing_for(route.get("model", ""), route.get("provider", ""))
        rates_available = bool(pricing.get("available"))
        prompt_tokens = int(usage.get("prompt_tokens") or 0)
        completion_tokens = int(usage.get("completion_tokens") or 0)

        if rates_available:
            input_rate = float(pricing["input_per_million"] or 0)
            output_rate = float(pricing["output_per_million"] or 0)
            input_usd = prompt_tokens * input_rate / 1_000_000
            output_usd = completion_tokens * output_rate / 1_000_000
        else:
            input_rate = None
            output_rate = None
            input_usd = 0.0
            output_usd = 0.0

        litellm_cost: float | None = None
        if cache_hit:
            litellm_cost = 0.0
        else:
            raw_cost = _hidden(response).get("response_cost")
            if raw_cost is not None:
                try:
                    litellm_cost = float(raw_cost)
                except (TypeError, ValueError):
                    litellm_cost = None
            if litellm_cost is None or litellm_cost <= 0:
                try:
                    computed = litellm.completion_cost(completion_response=response)
                    if computed is not None:
                        litellm_cost = float(computed)
                except Exception:
                    litellm_cost = None
        pricing_available = rates_available or bool(litellm_cost and litellm_cost > 0)
        if cache_hit:
            usd = 0.0
            input_usd = 0.0
            output_usd = 0.0
        elif litellm_cost is not None and litellm_cost > 0:
            usd = litellm_cost
        elif rates_available:
            usd = input_usd + output_usd
        else:
            usd = 0.0
        return {
            "usd": round(float(usd), 8),
            "input_usd": round(input_usd, 8),
            "output_usd": round(output_usd, 8),
            "input_per_million": input_rate,
            "output_per_million": output_rate,
            "pricing_source": pricing["source"] if rates_available else ("LiteLLM built-in pricing database" if pricing_available else "Not in LiteLLM built-in pricing database"),
            "pricing_available": pricing_available,
            "saved_usd": 0.0,
        }

    # ------------------------------------------------------------------
    # Request pipeline
    # ------------------------------------------------------------------
    async def handle(self, body: dict[str, Any], client_id: str) -> tuple[dict[str, Any], int]:
        started = _monotonic_ms()
        request_id = f"req_{uuid.uuid4().hex[:12]}"
        prompt = str(body.get("prompt") or "").strip()
        route_override = str(body.get("route") or body.get("alias") or "auto").strip().lower()
        try:
            max_tokens = int(body.get("max_tokens") or 512)
        except (TypeError, ValueError):
            max_tokens = 512
        max_tokens = max(8, min(1200, max_tokens))
        try:
            temperature = float(body.get("temperature") if body.get("temperature") is not None else 0.2)
        except (TypeError, ValueError):
            temperature = 0.2
        temperature = max(0.0, min(1.5, temperature))
        cache_enabled = bool(body.get("cache", True))
        guardrail_in = body.get("guardrails") if isinstance(body.get("guardrails"), dict) else {}
        guardrail_defaults = self.config.get("guardrails") or {}
        guardrail_options = {
            "pii_masking": bool(guardrail_in.get("pii_masking", guardrail_defaults.get("pii_masking", True))),
            "prompt_injection": bool(guardrail_in.get("prompt_injection", guardrail_defaults.get("prompt_injection", True))),
        }
        simulated_outages = body.get("simulate_outages") or []
        if not isinstance(simulated_outages, list):
            simulated_outages = []
        simulated_outages = [str(p) for p in simulated_outages]

        def finish(trace: dict[str, Any], http_status: int = 200) -> tuple[dict[str, Any], int]:
            trace["total_ms"] = round(_monotonic_ms() - started, 1)
            self.store.record(trace)
            return trace, http_status

        # 1. Guardrails ------------------------------------------------
        g_start = _monotonic_ms()
        guardrail = run_input_guardrails(prompt, guardrail_options)
        guardrail_ms = round(_monotonic_ms() - g_start, 2)
        masked_prompt = guardrail["masked_prompt"]

        rate_snapshot = self.limiter.snapshot(client_id)
        base_trace: dict[str, Any] = {
            "request_id": request_id,
            "created_at": now_iso(),
            "prompt_preview": " ".join(masked_prompt.split())[:140],
            "routing": {},
            "guardrail": {**guardrail, "restored_in_response": False},
            "classifier": {"enabled": bool((self.config.get("classifier") or {}).get("enabled", True)), "method": "skipped"},
            "cache": {"enabled": cache_enabled, "hit": False, "skipped": bool(simulated_outages)},
            "rate_limit": {**rate_snapshot, "blocked": False},
            "route": None,
            "attempts": [],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "cost": {
                "usd": 0.0, "answer_usd": 0.0, "classifier_usd": 0.0,
                "input_usd": 0.0, "output_usd": 0.0,
                "input_per_million": None, "output_per_million": None,
                "pricing_source": "not billed", "pricing_available": False, "saved_usd": 0.0,
            },
            "response": None,
            "error": None,
            "status": "ok",
        }

        # Guardrail block short-circuits before classifier and rate limit.
        if guardrail["blocked"]:
            trace = {
                **base_trace,
                "status": "blocked",
                "stages": self._stages(
                    guardrail=guardrail, guardrail_ms=guardrail_ms,
                    rate={**rate_snapshot, "blocked": False, "skipped": True},
                    classifier=base_trace["classifier"],
                    cache={"enabled": cache_enabled, "hit": False, "skipped": True},
                    router={"reached": False}, attempts=[], route=None,
                    cost=base_trace["cost"], usage=base_trace["usage"], status="blocked",
                ),
            }
            return finish(trace, 200)

        # 2. Rate limit ------------------------------------------------
        rate = self.limiter.check(client_id)
        rate_result = {**rate, "blocked": not rate["allowed"]}
        base_trace["rate_limit"] = rate_result
        if not rate["allowed"]:
            trace = {
                **base_trace,
                "status": "rate_limited",
                "error": f"Rate limit reached. Retry in {rate['reset_seconds']}s.",
                "stages": self._stages(
                    guardrail=guardrail, guardrail_ms=guardrail_ms,
                    rate=rate_result, classifier=base_trace["classifier"],
                    cache={"enabled": cache_enabled, "hit": False, "skipped": True},
                    router={"reached": False}, attempts=[], route=None,
                    cost=base_trace["cost"], usage=base_trace["usage"], status="rate_limited",
                ),
            }
            return finish(trace, 429)

        # 3. Query classifier (LLM judge; runs on every allowed query) --
        router = self._get_router(simulated_outages)
        classifier = await self._classify(masked_prompt, router, simulated_outages, request_id)
        classifier_cost_usd = float(classifier.get("cost_usd") or 0.0)
        base_trace["classifier"] = classifier

        # 4. Map classifier -> final alias (manual override still wins) -
        if route_override != "auto" and route_override in self.alias_deployments:
            alias = route_override
            reason = (
                f"Manual override chose alias '{alias}'. "
                f"The LLM classifier judged this as '{classifier.get('task_label', classifier.get('task'))}' "
                f"→ '{classifier.get('route')}', but the override takes priority."
            )
            mode = "manual"
        else:
            alias = classifier.get("route") if classifier.get("route") in self.alias_deployments else "fast"
            if alias not in self.alias_deployments:
                alias = next(iter(self.alias_deployments), "fast")
            confidence_pct = int(round(float(classifier.get("confidence") or 0.0) * 100))
            judge_model = classifier.get("model") or "heuristic"
            if classifier.get("method") == "heuristic-fallback":
                reason = (
                    f"Classifier fell back to keyword heuristic: task '{classifier.get('task_label')}' "
                    f"→ alias '{alias}'. {classifier.get('reason', '')}"
                ).strip()
            else:
                reason = (
                    f"Query classifier ({judge_model}, {confidence_pct}% confidence) judged this as "
                    f"'{classifier.get('task_label')}' ({classifier.get('complexity')} complexity) "
                    f"→ alias '{alias}'. {classifier.get('reason', '')}"
                ).strip()
            mode = "classifier"

        router_settings = self.config.get("router_settings") or {}
        routing = {
            "mode": mode,
            "task": classifier.get("task"),
            "task_label": classifier.get("task_label"),
            "alias": alias,
            "reason": reason,
            "strategy": router_settings.get("routing_strategy", "simple-shuffle"),
            "candidates": [
                {
                    "id": d["id"],
                    "display_name": d["display_name"],
                    "provider": d["provider"],
                    "weight": d["weight"],
                    "role": d["role"],
                }
                for d in self.alias_deployments.get(alias, [])
            ],
            "fallbacks": self._fallbacks_for(alias),
        }
        base_trace["routing"] = routing

        # 5. Cache + Router + providers --------------------------------
        no_cache = not cache_enabled or bool(simulated_outages)
        cache_key = hashlib.sha256(
            f"{alias}|{max_tokens}|{temperature}|{masked_prompt}".encode()
        ).hexdigest()
        EVENT_BUS.begin(request_id, alias)
        router_started = _monotonic_ms()
        response = None
        error: BaseException | None = None
        call_kwargs: dict[str, Any] = {
            "model": alias,
            "messages": [{"role": "user", "content": masked_prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature,
            "metadata": {"trace_id": request_id, "requested_alias": alias, "source": "litellm-lab"},
        }
        if no_cache:
            call_kwargs["cache"] = {"no-cache": True, "no-store": True}
        try:
            response = await router.acompletion(**call_kwargs)
        except Exception as exc:  # noqa: BLE001
            error = exc
        router_ms = round(_monotonic_ms() - router_started, 1)

        # LiteLLM may dispatch success/failure callbacks on background tasks.
        # Wait briefly so every retry and fallback attempt is in the trace.
        await asyncio.sleep(0.08)
        ctx = EVENT_BUS.finish(request_id)
        attempts = self._build_attempts(ctx, simulated_outages)

        # Error path: all deployments failed.
        if error is not None or response is None:
            if not attempts:
                _, msg, status_code = _safe_error(error or RuntimeError("request failed"))
                attempts = [{
                    "index": 1, "alias": alias, "deployment_id": None, "display_name": "gateway",
                    "provider": "unknown", "model": alias, "status": "error",
                    "error_type": type(error).__name__ if error else "Error",
                    "error": msg, "error_status": status_code, "ms": router_ms,
                    "fallback": False, "retry": False, "simulated": bool(simulated_outages),
                }]
            err_type, err_msg, _ = _safe_error(error or RuntimeError("All deployments failed"))
            error_cost = {
                **base_trace["cost"],
                "usd": round(classifier_cost_usd, 8),
                "classifier_usd": round(classifier_cost_usd, 8),
                "saved_usd": 0.0,
            }
            trace = {
                **base_trace,
                "status": "error",
                "attempts": attempts,
                "route": None,
                "error": f"All attempts failed ({err_type}: {err_msg})",
                "cost": error_cost,
                "stages": self._stages(
                    guardrail=guardrail, guardrail_ms=guardrail_ms, rate=rate_result,
                    classifier=classifier,
                    cache={"enabled": cache_enabled, "hit": False, "skipped": no_cache},
                    router={"reached": True, "error": err_type}, attempts=attempts, route=None,
                    cost=error_cost, usage=base_trace["usage"], status="error",
                    router_ms=router_ms, routing=routing,
                ),
            }
            return finish(trace, 502)

        hidden = _hidden(response)
        cache_hit = bool(hidden.get("cache_hit") or getattr(response, "_cache_hit", False))
        if cache_hit:
            route = self._route_from_attempts([], response, alias)
            visible_attempts: list[dict[str, Any]] = []
        else:
            route = self._route_from_attempts(attempts, response, alias)
            visible_attempts = attempts
            if not visible_attempts:
                visible_attempts = [{
                    "index": 1, "alias": alias, "deployment_id": route["deployment_id"],
                    "display_name": route["display_name"], "provider": route["provider"],
                    "model": route["model"], "status": "ok", "error_type": None, "error": None,
                    "error_status": None, "ms": router_ms, "fallback": False, "retry": False,
                    "simulated": False,
                }]

        usage = _usage_dict(response) if not cache_hit else {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        answer_cost = self._calculate_cost(response, usage, route, cache_hit)
        if not cache_hit:
            with self._cache_lock:
                self._cache_savings[cache_key] = answer_cost["usd"]
        saved_usd = 0.0
        if cache_hit:
            with self._cache_lock:
                saved_usd = float(self._cache_savings.get(cache_key) or 0.0)
        combined_cost = {
            **answer_cost,
            "answer_usd": round(answer_cost["usd"], 8),
            "classifier_usd": round(classifier_cost_usd, 8),
            "usd": round(answer_cost["usd"] + classifier_cost_usd, 8),
            "saved_usd": round(saved_usd, 8),
            "pricing_available": bool(answer_cost.get("pricing_available") or classifier.get("pricing_available")),
        }

        content = _response_content(response)
        restored_flag = False
        if guardrail.get("entities"):
            content, restored_flag = restore_pii(content, guardrail["entities"], prompt)
        guardrail["restored_in_response"] = restored_flag
        finish_reason = "stop"
        try:
            if getattr(response, "choices", None):
                finish_reason = getattr(response.choices[0], "finish_reason", None) or "stop"
        except Exception:
            pass

        trace = {
            **base_trace,
            "status": "ok",
            "guardrail": guardrail,
            "classifier": classifier,
            "cache": {"enabled": cache_enabled, "hit": cache_hit, "skipped": no_cache},
            "rate_limit": rate_result,
            "route": route,
            "attempts": visible_attempts,
            "usage": usage,
            "cost": combined_cost,
            "response": {
                "content": content.strip(),
                "model": getattr(response, "model", None) or route["model"],
                "finish_reason": finish_reason,
            },
        }
        trace["stages"] = self._stages(
            guardrail=guardrail, guardrail_ms=guardrail_ms, rate=rate_result,
            classifier=classifier,
            cache=trace["cache"], router={"reached": True}, attempts=visible_attempts,
            route=route, cost=combined_cost, usage=usage, status="ok",
            router_ms=router_ms, saved_usd=saved_usd, routing=routing,
        )
        return finish(trace, 200)

    def _fallbacks_for(self, alias: str) -> list[str]:
        settings = self.config.get("router_settings") or {}
        for entry in settings.get("fallbacks") or []:
            if isinstance(entry, dict) and alias in entry:
                value = entry[alias]
                return list(value) if isinstance(value, list) else [value]
        return []

    def _stages(
        self,
        *,
        guardrail: dict[str, Any],
        guardrail_ms: float,
        rate: dict[str, Any],
        classifier: dict[str, Any],
        cache: dict[str, Any],
        router: dict[str, Any],
        attempts: list[dict[str, Any]],
        route: dict[str, Any] | None,
        cost: dict[str, Any],
        usage: dict[str, int],
        status: str,
        router_ms: float = 0.0,
        saved_usd: float = 0.0,
        routing: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        stages: list[dict[str, Any]] = []

        # 1. Guardrails
        g_status = guardrail.get("status")
        stage1_status = {"blocked": "blocked", "masked": "masked", "off": "off"}.get(g_status, "ok")
        stages.append({
            "key": "guardrail",
            "label": "Guardrails",
            "status": stage1_status,
            "detail": guardrail.get("summary", ""),
            "ms": guardrail_ms,
        })

        # 2. Rate limit
        if rate.get("skipped"):
            stage2 = {"status": "off", "detail": "Skipped: request blocked before rate check", "ms": None}
        elif not rate.get("allowed", True) or rate.get("blocked"):
            stage2 = {"status": "blocked", "detail": f"HTTP 429 · {rate.get('used', 0)}/{rate.get('limit', 0)} used · retry in {math_ceil(rate.get('reset_seconds', 0))}s", "ms": None}
        else:
            stage2 = {"status": "ok", "detail": f"{rate.get('remaining', 0)}/{rate.get('limit', 0)} remaining · sliding 60s window", "ms": None}
        stages.append({"key": "rate_limit", "label": "Rate limit", **stage2})

        # 3. Query classifier
        method = classifier.get("method") or "skipped"
        if method == "skipped":
            detail = "Not reached"
            if guardrail.get("blocked"):
                detail = "Not reached: blocked by guardrail"
            elif status == "rate_limited":
                detail = "Not reached: blocked by rate limit"
            stage3 = {"status": "off", "detail": detail, "ms": None}
        elif method in ("llm-judge", "llm-judge-cache"):
            conf = int(round(float(classifier.get("confidence") or 0) * 100))
            model_name = classifier.get("model") or "LLM judge"
            if method == "llm-judge-cache":
                stage3 = {
                    "status": "hit",
                    "detail": f"Classifier cache hit ({model_name}) → task '{classifier.get('task_label')}' · route '{classifier.get('route')}' · {conf}% confidence",
                    "ms": classifier.get("ms"),
                }
            else:
                pct = f"({conf}% confidence)"
                stage3 = {
                    "status": "ok",
                    "detail": f"LLM judge {model_name} {pct} → task '{classifier.get('task_label')}' · route '{classifier.get('route')}' · {classifier.get('complexity')} complexity",
                    "ms": classifier.get("ms"),
                }
        else:
            stage3 = {
                "status": "warn",
                "detail": f"Heuristic fallback → task '{classifier.get('task_label')}' · route '{classifier.get('route')}' · {classifier.get('reason', '')}",
                "ms": classifier.get("ms"),
            }
        stages.append({"key": "classifier", "label": "Query classifier", **stage3})

        # 4. Cache
        if not cache.get("enabled"):
            stage4 = {"status": "off", "detail": "Response cache disabled for this call", "ms": None}
        elif cache.get("skipped"):
            stage4 = {"status": "skipped", "detail": "Skipped during outage simulation", "ms": None}
        elif cache.get("hit"):
            stage4 = {"status": "hit", "detail": f"Served from local cache · saved {_fmt_usd(saved_usd)}", "ms": None}
        else:
            ttl = int((self.config.get("cache") or {}).get("ttl_seconds", 300))
            stage4 = {"status": "ok", "detail": f"Cache miss · response stored locally for {ttl}s", "ms": None}
        stages.append({"key": "cache", "label": "Cache", **stage4})

        # 5. Smart router
        if not router.get("reached"):
            detail = "Not reached"
            if guardrail.get("blocked"):
                detail = "Not reached: blocked by guardrail"
            elif status == "rate_limited":
                detail = "Not reached: blocked by rate limit"
            stage5 = {"status": "off", "detail": detail, "ms": 0.0}
        elif router.get("error"):
            stage5 = {"status": "error", "detail": f"Alias '{routing.get('alias') if routing else '?'}' failed after {len(attempts)} attempt(s)", "ms": router_ms}
        else:
            alias_name = (routing or {}).get("alias") or (route or {}).get("alias") or "?"
            strategy = (routing or {}).get("strategy") or "simple-shuffle"
            if route:
                detail = f"Alias '{alias_name}' → {strategy} picked {route.get('display_name')} ({route.get('provider')})"
                if any(a.get("fallback") for a in attempts):
                    detail = f"Alias '{alias_name}' primary failed → fallback deployment {route.get('display_name')} ({route.get('provider')})"
                stage5 = {"status": "ok", "detail": detail, "ms": router_ms}
            else:
                stage5 = {"status": "off", "detail": "No route selected", "ms": router_ms}
        stages.append({"key": "router", "label": "Smart router", **stage5})

        # 6. Provider call
        if cache.get("hit") and status == "ok":
            stage6 = {"status": "skipped", "detail": "No answer provider call: served from cache", "ms": None}
        elif not router.get("reached"):
            stage6 = {"status": "off", "detail": "No provider call", "ms": None}
        elif status == "error":
            last_err = next((a.get("error") for a in reversed(attempts) if a.get("error")), "error")
            stage6 = {"status": "error", "detail": f"{len(attempts)} attempt(s) failed · {last_err}", "ms": None}
        else:
            failed = [a for a in attempts if a.get("status") == "error"]
            fell_back = any(a.get("fallback") for a in attempts)
            if failed and route:
                stage6 = {
                    "status": "warn",
                    "detail": f"{len(attempts)} attempts · {len(failed)} failed → {'fallback ' if fell_back else ''}{route.get('display_name')} ({route.get('provider')}) succeeded",
                    "ms": None,
                }
            elif route:
                stage6 = {"status": "ok", "detail": f"{route.get('provider')} · {route.get('display_name')} · 1 attempt", "ms": None}
            else:
                stage6 = {"status": "off", "detail": "No provider call", "ms": None}
        stages.append({"key": "provider", "label": "Provider call", **stage6})

        # 7. Cost & usage
        if status != "ok":
            stage7 = {"status": "off", "detail": "No billable answer tokens", "ms": None}
        elif cache.get("hit"):
            stage7 = {
                "status": "saved",
                "detail": f"$0 for cached answer · saved {_fmt_usd(saved_usd)} · classifier {_fmt_usd(cost.get('classifier_usd', 0))}",
                "ms": None,
            }
        else:
            prompt_t = int(usage.get("prompt_tokens") or 0)
            completion_t = int(usage.get("completion_tokens") or 0)
            available = cost.get("pricing_available", False)
            if available:
                detail = f"{_fmt_usd(cost.get('usd', 0))} total · answer {prompt_t} in + {completion_t} out tokens + classifier {_fmt_usd(cost.get('classifier_usd', 0))} · LiteLLM built-in pricing"
            else:
                detail = f"Pricing unavailable in LiteLLM database · {prompt_t} in + {completion_t} out tokens"
            stage7 = {"status": "ok" if available else "warn", "detail": detail, "ms": None}
        stages.append({"key": "cost", "label": "Cost & usage", **stage7})
        return stages

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------
    def reset_state(self) -> None:
        self.store.reset()
        self.limiter.reset()
        with self._cache_lock:
            self._cache_savings.clear()
            self._classifier_cache.clear()
        with self.lock:
            self._setup_cache(self.config)

    def rate_snapshot(self, client_id: str) -> dict[str, Any]:
        return self.limiter.snapshot(client_id)

    def reset_rate_window(self, client_id: str) -> None:
        self.limiter.reset(client_id)


def math_ceil(value: Any) -> int:
    try:
        return int(math.ceil(float(value or 0)))
    except Exception:
        return 0


gateway = Gateway()
