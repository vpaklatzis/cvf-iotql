"""Conservative text normalization for canonical native-KQL fixtures."""

from __future__ import annotations

import hashlib


def normalize_kql(query_text: str) -> str:
    """Normalize storage-only differences without parsing or rewriting KQL."""
    normalized_lines = [
        line.rstrip(" \t")
        for line in query_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]
    while normalized_lines and not normalized_lines[0]:
        normalized_lines.pop(0)
    while normalized_lines and not normalized_lines[-1]:
        normalized_lines.pop()
    if not normalized_lines:
        return ""
    return "\n".join(normalized_lines) + "\n"


def normalized_kql_sha256(query_text: str) -> str:
    """Return the lowercase SHA-256 of conservatively normalized KQL text."""
    return hashlib.sha256(normalize_kql(query_text).encode("utf-8")).hexdigest()
