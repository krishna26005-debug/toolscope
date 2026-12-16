"""Secret redaction applied to traces, logs, API/UI output."""
from __future__ import annotations

import os
import re
from typing import Any

_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),  # Google API key shape
    re.compile(r"(?i)(api[_-]?key|token|secret)(\"?\s*[:=]\s*\"?)([A-Za-z0-9_\-]{12,})"),
]
_SECRET_KEY = re.compile(r"(?i)(api[_-]?key|secret|password|authorization|bearer)")
_ENV_NAMES = ("GEMINI_API_KEY", "TOOLSCOPE_API_TOKEN", "GOOGLE_API_KEY")


def redact_text(text: str) -> str:
    for name in _ENV_NAMES:
        secret = os.environ.get(name)
        if secret and len(secret) >= 8:
            text = text.replace(secret, "[REDACTED]")
    text = _PATTERNS[0].sub("[REDACTED]", text)
    text = _PATTERNS[1].sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    return text


def redact(obj: Any) -> Any:
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, dict):
        return {k: ("[REDACTED]" if isinstance(v, str) and _SECRET_KEY.search(str(k)) else redact(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact(v) for v in obj]
    return obj
