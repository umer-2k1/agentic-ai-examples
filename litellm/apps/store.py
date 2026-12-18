"""In-memory metrics, recent request history and per-session aggregates."""

from __future__ import annotations

import threading
from collections import deque
from datetime import datetime, timezone
from typing import Any

MAX_RECENT = 80


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class MetricsStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self.traces: deque[dict[str, Any]] = deque(maxlen=MAX_RECENT)
            self.by_id: dict[str, dict[str, Any]] = {}
            self.stats: dict[str, Any] = {
                "requests": 0,
                "ok": 0,
                "errors": 0,
                "blocked_by_guardrail": 0,
                "rate_limited": 0,
                "cache_hits": 0,
                "cache_saved_usd": 0.0,
                "classifier_calls": 0,
                "classifier_tokens": 0,
                "classifier_cost_usd": 0.0,
                "fallbacks": 0,
                "retries": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "total_cost_usd": 0.0,
                "total_latency_ms": 0.0,
            }
            self.models: dict[str, dict[str, Any]] = {}
            self.providers: dict[str, dict[str, Any]] = {}
            self.aliases: dict[str, dict[str, Any]] = {}

    def record(self, trace: dict[str, Any]) -> None:
        with self._lock:
            self.traces.appendleft(trace)
            self.by_id[trace["request_id"]] = trace

            stats = self.stats
            stats["requests"] += 1
            stats["total_latency_ms"] += trace.get("total_ms", 0.0)

            status = trace.get("status")
            cache = trace.get("cache") or {}
            guardrail = trace.get("guardrail") or {}
            rate = trace.get("rate_limit") or {}

            if status == "blocked":
                stats["blocked_by_guardrail"] += 1
            elif status == "rate_limited" or rate.get("blocked"):
                stats["rate_limited"] += 1
            elif status == "error":
                stats["errors"] += 1
            else:
                stats["ok"] += 1

            if guardrail.get("status") == "masked":
                pass  # entity count is visible in trace; counters below stay simple
            if cache.get("hit"):
                stats["cache_hits"] += 1
                saved = float((trace.get("cost") or {}).get("saved_usd") or 0.0)
                stats["cache_saved_usd"] += saved

            attempts = trace.get("attempts") or []
            failed_attempts = [a for a in attempts if a.get("status") == "error"]
            stats["retries"] += max(0, len(failed_attempts) - (1 if status == "error" else 0))
            if len({a.get("alias") for a in attempts}) > 1 or any(a.get("fallback") for a in attempts):
                stats["fallbacks"] += 1

            usage = trace.get("usage") or {}
            cost = trace.get("cost") or {}
            classifier = trace.get("classifier") or {}
            cls_tokens = classifier.get("tokens") or {}
            if status == "ok":
                stats["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
                stats["completion_tokens"] += int(usage.get("completion_tokens") or 0)
                stats["total_tokens"] += int(usage.get("total_tokens") or 0)
                stats["total_cost_usd"] += float(cost.get("usd") or 0.0)
                if classifier.get("method") in ("llm-judge", "llm-judge-cache"):
                    stats["classifier_calls"] += 1
                    stats["classifier_cost_usd"] += float(classifier.get("cost_usd") or 0.0)
                    stats["classifier_tokens"] += int(cls_tokens.get("total_tokens") or 0)
                    stats["prompt_tokens"] += int(cls_tokens.get("prompt_tokens") or 0)
                    stats["completion_tokens"] += int(cls_tokens.get("completion_tokens") or 0)
                    stats["total_tokens"] += int(cls_tokens.get("total_tokens") or 0)

            route = trace.get("route") or {}
            provider_name = route.get("provider")
            model_id = route.get("deployment_id") or route.get("display_name")
            alias = route.get("alias") or trace.get("routing", {}).get("alias")

            def bump(table: dict[str, dict[str, Any]], key: str | None, ok: bool) -> None:
                if not key:
                    return
                row = table.setdefault(key, {
                    "name": key,
                    "requests": 0,
                    "ok": 0,
                    "errors": 0,
                    "tokens": 0,
                    "cost_usd": 0.0,
                })
                row["requests"] += 1
                if ok:
                    row["ok"] += 1
                    row["tokens"] += int(usage.get("total_tokens") or 0)
                    row["cost_usd"] += float(cost.get("usd") or 0.0)
                else:
                    row["errors"] += 1

            ok_result = status == "ok"
            bump(self.models, model_id, ok_result)
            bump(self.providers, provider_name, ok_result)
            bump(self.aliases, alias, ok_result)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            stats = dict(self.stats)
            stats["cache_saved_usd"] = round(stats["cache_saved_usd"], 6)
            stats["classifier_cost_usd"] = round(stats["classifier_cost_usd"], 6)
            stats["total_cost_usd"] = round(stats["total_cost_usd"], 6)
            stats["total_latency_ms"] = round(stats["total_latency_ms"], 1)
            avg = stats["total_latency_ms"] / stats["requests"] if stats["requests"] else 0.0
            stats["avg_latency_ms"] = round(avg, 1)
            return {
                "stats": stats,
                "models": sorted(self.models.values(), key=lambda r: r["requests"], reverse=True),
                "providers": sorted(self.providers.values(), key=lambda r: r["requests"], reverse=True),
                "aliases": sorted(self.aliases.values(), key=lambda r: r["requests"], reverse=True),
                "recent": [
                    {
                        "request_id": t["request_id"],
                        "created_at": t.get("created_at"),
                        "prompt_preview": t.get("prompt_preview", ""),
                        "task": t.get("task"),
                        "status": t.get("status"),
                        "alias": (t.get("route") or {}).get("alias") or t.get("routing", {}).get("alias"),
                        "display_name": (t.get("route") or {}).get("display_name"),
                        "provider": (t.get("route") or {}).get("provider"),
                        "model": (t.get("route") or {}).get("model"),
                        "cache_hit": bool((t.get("cache") or {}).get("hit")),
                        "total_ms": round(t.get("total_ms", 0.0), 1),
                        "total_tokens": int((t.get("usage") or {}).get("total_tokens") or 0),
                        "cost_usd": float((t.get("cost") or {}).get("usd") or 0.0),
                        "attempts": len(t.get("attempts") or []),
                        "fallback_used": any(a.get("fallback") for a in (t.get("attempts") or [])),
                        "guardrail_status": (t.get("guardrail") or {}).get("status"),
                    }
                    for t in self.traces
                ],
            }

    def get(self, request_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self.by_id.get(request_id)
