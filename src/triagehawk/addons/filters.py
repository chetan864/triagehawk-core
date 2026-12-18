"""Allow and deny lists (REQ-002).

    deny always wins;  an empty allow list allows everything;  case is ignored;  * and ? work.

A field may hold one value (a channel) or several (Jira labels). With several values, any value
on the deny list denies the item, and any value on a non-empty allow list lets it in. An item
with no value for a field that has an allow list is not allowed: the admin asked for a list.
"""
from __future__ import annotations

from fnmatch import fnmatchcase


def _match(value: str, patterns: list[str]) -> bool:
    v = (value or "").strip().lower()
    return bool(v) and any(fnmatchcase(v, p.lower()) for p in patterns)


def check(values, allow: list[str], deny: list[str]) -> str:
    """'' when the item passes, 'denied' or 'not_allowed' when it does not."""
    if isinstance(values, str) or values is None:
        values = [values or ""]
    values = [str(v) for v in values if str(v or "").strip()]
    if deny and any(_match(v, deny) for v in values):
        return "denied"
    if allow and not any(_match(v, allow) for v in values):
        return "not_allowed"
    return ""


def check_fields(cfg: dict, fields: dict) -> str:
    """fields maps a list name (e.g. 'channels') to the item's value(s). The first failing field wins."""
    for name, values in fields.items():
        why = check(values, cfg.get(f"{name}_allow", []), cfg.get(f"{name}_deny", []))
        if why:
            return why
    return ""
