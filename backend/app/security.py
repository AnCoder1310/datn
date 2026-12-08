"""Credential redaction shared by application logs and standalone log hooks."""

import re

_REDACTED = "[SECRET]"
_SECRET_FIELD = (
    r"(?:[\w-]*[_-])?(?:api[ _-]?key|authorization|cookie|password|secret|"
    r"(?:access|refresh)[_-]?token|private[_-]?key|client[_-]?secret|service[_-]account[_-]json|"
    r"(?:database|redis)[_-]url|pii[_-]key)"
)
_FIELD = re.compile(
    rf"""(?ix)(?<![\w-])(["']?{_SECRET_FIELD}["']?\s*[:=]\s*)
    (?:bearer\s+[^\s,}}"']+|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,}}"']+)"""
)
_TOKEN = re.compile(
    r"(?i)(?<![\w-])(?:sk-[\w-]{8,}|(?:sk|lsv2|gsk)_[\w-]{8,}|"
    r"AIza[\w-]{30,}|AQ\.[\w-]{20,}|gh[pousr]_[\w]{20,}|github_pat_[\w]{20,}|"
    r"eyJ[\w-]{8,}\.[\w-]{4,}\.[\w-]{8,})(?![\w-])"
)
_BEARER = re.compile(r"(?i)\bBearer\s+[\w.~+/-]+=*")
_CLEAR_TEXT_CREDENTIAL_LINE = re.compile(
    r"(?im)(^\s*(?:set-cookie|cookie|authorization|password|mật khẩu)\s*(?::|=|là)\s*)[^\r\n]+",
)
_DSN = re.compile(r"""(?i)\b(?:postgres(?:ql)?(?:\+[\w-]+)?|rediss?|mysql(?:\+[\w-]+)?)://[^\s"'<>]+""")
_URL_AUTH = re.compile(r"""(?i)\b(https?://)[^\s"'<>/@]+:[^\s"'<>/@]+@""")
_PRIVATE_KEY = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.DOTALL,
)


def redact_credentials(text: str) -> str:
    text = _PRIVATE_KEY.sub(_REDACTED, text)
    text = _CLEAR_TEXT_CREDENTIAL_LINE.sub(r"\1[SECRET]", text)
    text = _FIELD.sub(r"\1[SECRET]", text)
    text = _TOKEN.sub(_REDACTED, text)
    text = _BEARER.sub("Bearer [SECRET]", text)
    text = _DSN.sub("[DATABASE_URL]", text)
    return _URL_AUTH.sub(r"\1[SECRET]@", text)


def redact_log_entry(value):
    if isinstance(value, dict):
        return {
            redact_credentials(key): _REDACTED if re.fullmatch(_SECRET_FIELD, key, re.IGNORECASE) else redact_log_entry(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_log_entry(item) for item in value]
    if isinstance(value, str):
        return redact_credentials(value)
    return value
