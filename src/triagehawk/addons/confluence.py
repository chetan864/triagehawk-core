"""Confluence intake add-on: pages, blog posts and comments from a REST content export
({"results": [...]}, a list, or one content object) with  expand=body.storage,space,metadata.labels.

Text is the title plus the storage-format body with all HTML removed (REQ-014). Confluence
webhooks carry mostly IDs, not content, so an event without a body is counted as
"needs_export" (fetch the content with the REST API, then give that export here) and never guessed.
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser

from .common import Stats, iso_date, record
from .filters import check_fields

_BREAKS = {"p", "br", "li", "div", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style") or tag.startswith("ac:plain-text-body"):
            self.skip += 1
        if tag in _BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if (tag in ("script", "style") or tag.startswith("ac:plain-text-body")) and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_text(value: str) -> str:
    p = _Text()
    p.feed(str(value or ""))
    p.close()
    text = html.unescape("".join(p.parts))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", text)).strip()


def _contents(data):
    if isinstance(data, list):
        yield from (c for c in data if isinstance(c, dict))
    elif isinstance(data, dict):
        if "event" in data or "webhookEvent" in data:      # a webhook: IDs only
            obj = data.get("page") or data.get("comment") or data.get("blog") or data.get("content") or {}
            yield {"_webhook": True, **(obj if isinstance(obj, dict) else {})}
        elif isinstance(data.get("results"), list):
            yield from (c for c in data["results"] if isinstance(c, dict))
        elif "id" in data:
            yield data


def read(data, cfg: dict, stats: Stats, seen: set) -> list[dict]:
    out = []
    for c in _contents(data):
        body = ((c.get("body") or {}).get("storage") or {}).get("value") if isinstance(c.get("body"), dict) else None
        if body is None and c.get("_webhook"):
            stats.drop("needs_export")
            continue
        cid = str(c.get("id", ""))
        if not cid:
            stats.drop("unreadable")
            continue
        if f"confluence:{cid}" in seen:
            stats.drop("duplicate")
            continue
        seen.add(f"confluence:{cid}")
        space = c.get("space") or {}
        space_key = str(space.get("key", "")) if isinstance(space, dict) else str(space)
        labels = [str(l.get("name", "")) for l in
                  (((c.get("metadata") or {}).get("labels") or {}).get("results") or []) if isinstance(l, dict)]
        why = check_fields(cfg, {"spaces": space_key, "types": str(c.get("type", "")), "labels": labels})
        if why:
            stats.drop(why)
            continue
        title = str(c.get("title", "")).strip()
        text = html_text(body or "")
        text = f"{title}. {text}" if title and text and c.get("type") != "comment" else (text or title)
        if not text:
            stats.drop("empty")
            continue
        hist = c.get("history") or {}
        author = (hist.get("createdBy") or {}).get("displayName", "") if isinstance(hist, dict) else ""
        customer = author if cfg.get("customer_from") == "author" else space_key
        out.append(record("confluence", cid, text, customer, iso_date(hist.get("createdDate") if isinstance(hist, dict) else "")))
        stats.kept += 1
    return out
