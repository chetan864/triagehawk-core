"""Slack intake add-on: Events API deliveries, or an export / conversations.history file.

Shapes read:
  * an Events API callback  {"type": "event_callback", "event_id", "team_id", "event": {...}}
  * {"channel": "C1", "channel_name": "acme-shared", "messages": [...]}   (history or export)
  * a plain list of messages (a channel's daily export file; give "channel" per message)

Kept: plain user messages. Skipped: url_verification, bot messages and housekeeping subtypes
(edits, deletes, joins) unless include_bots (REQ-009). Retries and repeats are kept once, by
event_id and by channel + ts (REQ-008). Markup becomes plain text (REQ-010).
"""
from __future__ import annotations

import re

from .common import Stats, epoch_date, record
from .filters import check_fields

SKIP_SUBTYPES = {"message_changed", "message_deleted", "channel_join", "channel_leave", "channel_topic",
                 "channel_purpose", "channel_name", "channel_archive", "pinned_item", "group_join"}


def plain(text: str) -> str:
    t = str(text or "")
    t = re.sub(r"<@([A-Z0-9]+)(?:\|([^>]+))?>", lambda m: "@" + (m.group(2) or "user"), t)
    t = re.sub(r"<#([A-Z0-9]+)(?:\|([^>]*))?>", lambda m: "#" + (m.group(2) or "channel"), t)
    t = re.sub(r"<!(here|channel|everyone)[^>]*>", r"@\1", t)
    t = re.sub(r"<!subteam\^[A-Z0-9]+(?:\|([^>]+))?>", lambda m: m.group(1) or "@team", t)
    t = re.sub(r"<((?:https?|mailto):[^|>]+)\|([^>]+)>", r"\2", t)
    t = re.sub(r"<((?:https?|mailto):[^>]+)>", r"\1", t)
    return t.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def _messages(data):
    """Yield (message, channel, channel_name, team, event_id) from any supported shape."""
    if isinstance(data, list):
        for m in data:
            if isinstance(m, dict):
                yield m, m.get("channel", ""), m.get("channel_name", ""), m.get("team", ""), ""
        return
    if not isinstance(data, dict):
        return
    if data.get("type") == "event_callback":
        ev = data.get("event")
        if isinstance(ev, dict):
            yield ev, ev.get("channel", ""), "", data.get("team_id", ""), str(data.get("event_id", ""))
        return
    if data.get("type") == "url_verification":
        yield {"type": "url_verification"}, "", "", "", ""
        return
    for m in data.get("messages", []) or []:
        if isinstance(m, dict):
            yield (m, m.get("channel", data.get("channel", "")), data.get("channel_name", ""),
                   m.get("team", data.get("team", "")), "")


def read(data, cfg: dict, stats: Stats, seen: set) -> list[dict]:
    out = []
    for msg, channel, channel_name, team, event_id in _messages(data):
        if msg.get("type") == "url_verification":
            stats.drop("not_a_message")
            continue
        if msg.get("type", "message") != "message":
            stats.drop("not_a_message")
            continue
        sub = msg.get("subtype", "")
        is_bot = bool(msg.get("bot_id")) or sub == "bot_message"
        if sub in SKIP_SUBTYPES or (is_bot and not cfg.get("include_bots")):
            stats.drop("bot" if is_bot else "not_a_message")
            continue
        ts = str(msg.get("ts", ""))
        keys = {f"ev:{event_id}"} if event_id else set()
        keys.add(f"msg:{channel}:{ts}")
        if keys & seen:
            stats.drop("duplicate")
            continue
        seen.update(keys)
        user = str(msg.get("user", "") or msg.get("username", ""))
        why = check_fields(cfg, {"channels": [channel, channel_name], "users": user, "teams": team})
        if why:
            stats.drop(why)
            continue
        text = plain(msg.get("text", ""))
        if not text.strip():
            stats.drop("empty")
            continue
        who = {"channel": channel_name or channel, "user": user, "team": team}[cfg.get("customer_from", "channel")]
        out.append(record("slack", f"{channel}:{ts}", text, who, epoch_date(ts)))
        stats.kept += 1
    return out
