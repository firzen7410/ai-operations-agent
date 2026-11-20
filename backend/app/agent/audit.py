import json
import re
from typing import Any

MAX_RESULT_BYTES = 32_768
SECRET_KEY = re.compile(r"authorization|cookie|password|secret|(?:api|access|refresh|auth)[_ -]?(?:key|token)", re.I)
SECRET_VALUE = re.compile(
    r"(?i)\b(?:bearer|basic)\s+[\w.~/+=-]+"
    r"|\b(?:gsk_|sk-|ghp_)[a-z0-9_-]{8,}"
    r"|\b(?:[\w-]*api[_ -]?key|[\w-]*token|password|secret|authorization|cookie)"
    r"\s*[:=]\s*(?:(?:bearer|basic)\s+)?[^\s,;]+"
    r"|(?<=://)[^\s/@]+:[^\s/@]+(?=@)"
)
MASK = "[已遮罩]"


def redact(value: Any, secret: str = "") -> Any:
    if isinstance(value, str):
        if secret:
            value = value.replace(secret, MASK)
        return SECRET_VALUE.sub(MASK, value)
    if isinstance(value, dict):
        return {
            redact(key, secret): MASK if SECRET_KEY.search(key) else redact(content, secret)
            for key, content in value.items()
        }
    if isinstance(value, list):
        return [redact(item, secret) for item in value]
    return value


def audit_result(result: dict, secret: str) -> dict:
    safe = redact(result, secret)
    size = len(json.dumps(safe, ensure_ascii=False).encode("utf-8"))
    if size <= MAX_RESULT_BYTES:
        return safe
    return {"truncated": True, "original_bytes": size, "reason": "工具結果超出追蹤儲存上限。"}
