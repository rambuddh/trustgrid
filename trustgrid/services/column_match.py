"""Pure column-matching helpers used by the bulk-tag wizard.  Lifted into
its own module so tests don't need Dash on the path."""
from __future__ import annotations

import re


def parse_fqn(fqn: str) -> tuple[str, str, str]:
    parts = (fqn or "").split(".")
    return (
        parts[0] if len(parts) > 0 else "",
        parts[1] if len(parts) > 1 else "",
        parts[2] if len(parts) > 2 else "",
    )


def match_columns(columns: list[dict], pattern: str, use_regex: bool) -> list[str]:
    names = [str(c.get("name", "")) for c in (columns or []) if c.get("name")]
    if not pattern:
        return []
    if use_regex:
        try:
            rx = re.compile(pattern, re.IGNORECASE)
        except re.error:
            return []
        return [n for n in names if rx.search(n)]
    target = pattern.strip().lower()
    return [n for n in names if n.lower() == target]


__all__ = ["parse_fqn", "match_columns"]
