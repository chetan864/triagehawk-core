"""Jira intake add-on: webhook deliveries (jira:issue_created / jira:issue_updated) or a REST
search export ({"issues": [...]}, or a list of issues).

Text is summary + description. REST v3 returns the description as ADF (a JSON document), so it
is turned into plain text (REQ-013). The reporter's display name may be the customer; their
email address is never copied (REQ-018). Jira's own priority is kept as source_priority (REQ-016).
"""
from __future__ import annotations

from .common import Stats, iso_date, record
from .filters import check_fields

ISSUE_EVENTS = {"jira:issue_created", "jira:issue_updated"}
_BLOCKS = {"paragraph", "heading", "listItem", "blockquote", "codeBlock", "tableRow", "rule", "panel"}


def adf_text(node) -> str:
    """Plain text from an Atlassian Document Format node (or a plain string)."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(adf_text(n) for n in node)
    if not isinstance(node, dict):
        return ""
    kind = node.get("type", "")
    attrs = node.get("attrs") or {}
    if kind == "text":
        return str(node.get("text", ""))
    if kind == "hardBreak":
        return "\n"
    if kind == "mention":
        return str(attrs.get("text", "@user"))
    if kind == "emoji":
        return str(attrs.get("text") or attrs.get("shortName", ""))
    if kind in ("inlineCard", "blockCard"):
        return str(attrs.get("url", ""))
    inner = adf_text(node.get("content", []))
    if kind == "listItem":
        inner = "- " + inner.strip()
    return inner.strip() + "\n" if kind in _BLOCKS else inner


def _name(v) -> str:
    if isinstance(v, dict):
        return str(v.get("name") or v.get("key") or v.get("value") or v.get("displayName") or "")
    if isinstance(v, list):
        return ", ".join(_name(x) for x in v if _name(x))
    return "" if v is None else str(v)


def _issues(data):
    if isinstance(data, list):
        yield from (i for i in data if isinstance(i, dict))
    elif isinstance(data, dict):
        if "webhookEvent" in data:
            if data.get("webhookEvent") in ISSUE_EVENTS and isinstance(data.get("issue"), dict):
                yield data["issue"]
            else:
                yield {"_not_issue": True}
        elif isinstance(data.get("issues"), list):
            yield from (i for i in data["issues"] if isinstance(i, dict))
        elif "fields" in data:
            yield data


def read(data, cfg: dict, stats: Stats, seen: set) -> list[dict]:
    out = []
    for issue in _issues(data):
        if issue.get("_not_issue"):
            stats.drop("not_a_message")
            continue
        f = issue.get("fields") or {}
        key = str(issue.get("key") or issue.get("id") or "")
        if not key:
            stats.drop("unreadable")
            continue
        if f"jira:{key}" in seen:
            stats.drop("duplicate")
            continue
        seen.add(f"jira:{key}")
        project = _name(f.get("project")) or key.split("-")[0]
        labels = [str(x) for x in (f.get("labels") or [])]
        why = check_fields(cfg, {"projects": project, "issue_types": _name(f.get("issuetype")),
                                 "statuses": _name(f.get("status")), "labels": labels})
        if why:
            stats.drop(why)
            continue
        summary = str(f.get("summary") or "").strip()
        desc = adf_text(f.get("description")).strip()
        text = f"{summary}. {desc}" if summary and desc else (summary or desc)
        if not text:
            stats.drop("empty")
            continue
        field = cfg.get("customer_field", "")
        customer = _name(f.get(field)) if field else ""
        if not customer:
            rep = f.get("reporter") or {}
            customer = str(rep.get("displayName", "")) if isinstance(rep, dict) else ""
        out.append(record("jira", key, text, customer, iso_date(f.get("created")), _name(f.get("priority"))))
        stats.kept += 1
    return out
