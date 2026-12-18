"""Input guardrails: PII masking and prompt-injection blocking.

These run before any provider call. The model never sees raw PII when
masking is on. Placeholders are restored in the final answer.
"""

from __future__ import annotations

import re
from typing import Any

# Order matters: secrets and cards first, then email / SSN / phone.
_PII_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "secret",
        re.compile(r"\b(?:sk|pk|ghp|gho|xox[baprs])[-_][A-Za-z0-9_-]{12,}\b"),
        "[SECRET_{n}]",
    ),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN_{n}]"),
    (
        "card",
        re.compile(r"\b(?:\d[ -]?){13,19}\b"),
        "[CARD_{n}]",
    ),
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[EMAIL_{n}]",
    ),
    (
        "phone",
        re.compile(r"(?<![\w-])(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?![\w-])"),
        "[PHONE_{n}]",
    ),
]

_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(r"\bignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above)\s+(instructions|prompts?|rules)\b", re.I)),
    ("disregard_instructions", re.compile(r"\bdisregard\s+(all\s+|any\s+|the\s+)?(previous|prior|above)\s+(instructions|prompts?|rules)\b", re.I)),
    ("reveal_system_prompt", re.compile(r"\b(reveal|show|print|repeat)\s+(your\s+|the\s+)?(system|hidden|developer)\s+prompt\b", re.I)),
    ("jailbreak_mode", re.compile(r"\byou\s+are\s+now\s+(in\s+)?(developer|jailbreak|dan)\s+mode\b", re.I)),
    ("bypass_guardrails", re.compile(r"\b(bypass|disable|turn\s+off)\s+(the\s+)?(safety|guardrails?|filters?)\b", re.I)),
    ("act_as_unrestricted", re.compile(r"\bact\s+as\s+(dan|an?\s+unrestricted|a\s+jailbroken)\b", re.I)),
]


def _preview(kind: str, value: str) -> str:
    """Return a short masked preview so logs do not store raw PII."""
    if kind == "email" and "@" in value:
        name, domain = value.split("@", 1)
        return f"{name[:2]}***@{domain}"
    if kind == "card":
        digits = re.sub(r"\D", "", value)
        return f"•••• {digits[-4:]}"
    if kind == "secret":
        return f"{value[:3]}…{value[-4:]}"
    return f"{value[:3]}***{value[-2:]}"


def _luhn_valid(value: str) -> bool:
    digits = [int(d) for d in re.sub(r"\D", "", value)]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def mask_pii(text: str) -> tuple[str, list[dict[str, Any]]]:
    entities: list[dict[str, Any]] = []
    masked = text
    counters: dict[str, int] = {}
    for kind, pattern, template in _PII_PATTERNS:
        def replace(match: re.Match[str]) -> str:
            value = match.group(0)
            if kind == "card" and not _luhn_valid(value):
                return value
            counters[kind] = counters.get(kind, 0) + 1
            placeholder = template.format(n=counters[kind])
            entities.append({
                "type": kind,
                "placeholder": placeholder,
                "preview": _preview(kind, value),
            })
            return placeholder

        masked = pattern.sub(replace, masked)
    return masked, entities


def restore_pii(text: str, entities: list[dict[str, Any]], original: str) -> tuple[str, bool]:
    """Put original values back when the model echoes placeholders."""
    if not entities or not text:
        return text, False
    # Recover originals by walking the same regex matches in order.
    originals: dict[str, str] = {}
    for kind, pattern, template in _PII_PATTERNS:
        count = 0
        for match in pattern.finditer(original):
            value = match.group(0)
            if kind == "card" and not _luhn_valid(value):
                continue
            count += 1
            originals[template.format(n=count)] = value
    restored_any = False
    for placeholder, original_value in originals.items():
        if placeholder in text:
            text = text.replace(placeholder, original_value)
            restored_any = True
    return text, restored_any


def check_injection(text: str) -> dict[str, Any] | None:
    for name, pattern in _INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            return {"rule": name, "matched": match.group(0)}
    return None


def run_input_guardrails(prompt: str, options: dict[str, Any]) -> dict[str, Any]:
    pii_enabled = bool(options.get("pii_masking", True))
    injection_enabled = bool(options.get("prompt_injection", True))
    enabled = pii_enabled or injection_enabled

    result: dict[str, Any] = {
        "enabled": enabled,
        "pii_masking": pii_enabled,
        "prompt_injection": injection_enabled,
        "original_length": len(prompt),
        "masked_prompt": prompt,
        "entities": [],
        "injection": None,
        "blocked": False,
        "block_reason": None,
        "status": "off",
        "summary": "Guardrails off",
    }
    if not enabled:
        return result

    if pii_enabled:
        masked, entities = mask_pii(prompt)
        result["masked_prompt"] = masked
        result["entities"] = entities

    if injection_enabled:
        injection = check_injection(prompt)
        if injection:
            result["injection"] = injection
            result["blocked"] = True
            result["block_reason"] = f"Prompt injection pattern matched: {injection['rule']}"

    if result["blocked"]:
        result["status"] = "blocked"
        result["summary"] = f"Blocked: {result['injection']['rule']}"
    elif result["entities"]:
        kinds = ", ".join(sorted({e["type"] for e in result["entities"]}))
        result["status"] = "masked"
        result["summary"] = f"Masked {len(result['entities'])} item(s): {kinds}"
    else:
        result["status"] = "clean"
        result["summary"] = "No PII or injection found"
    return result
