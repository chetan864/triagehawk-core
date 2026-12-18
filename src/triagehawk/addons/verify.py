"""Signature checks for recorded webhook deliveries, and a helper for your own receiver.

Slack (REQ-006, REQ-007), from Slack's "Verifying requests from Slack":
    basestring = "v0:" + X-Slack-Request-Timestamp + ":" + raw body
    X-Slack-Signature == "v0=" + hex(HMAC-SHA256(signing secret, basestring))
    and the timestamp is within 5 minutes of when the request arrived (replay guard).

Jira and Confluence (REQ-011), from Atlassian's webhook docs:
    X-Hub-Signature == "sha256=" + hex(HMAC-SHA256(webhook secret, raw body))

Comparisons are constant-time. The raw body must be the bytes as received, before any JSON
parsing, so a recorded delivery keeps the body as a string.
"""
from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime


def header(headers: dict, name: str) -> str:
    low = name.lower()
    for k, v in (headers or {}).items():
        if str(k).lower() == low:
            return str(v)
    return ""


def _bytes(body) -> bytes:
    return body if isinstance(body, bytes) else str(body or "").encode("utf-8")


def slack_signature(secret: str, timestamp: str, body) -> str:
    base = b"v0:" + str(timestamp).encode() + b":" + _bytes(body)
    return "v0=" + hmac.new(secret.encode("utf-8"), base, hashlib.sha256).hexdigest()


def receive_time(value) -> float | None:
    """A delivery's recorded arrival time: epoch seconds, or an ISO 8601 time with a zone."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    try:
        return float(str(value))
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.timestamp() if dt.tzinfo else None


def verify_slack(headers: dict, body, secret: str, received_at, max_age: int = 300) -> str:
    """'' when the delivery is genuine and fresh, else the reason: bad_signature or stale."""
    sig, ts = header(headers, "X-Slack-Signature"), header(headers, "X-Slack-Request-Timestamp")
    if not secret or not sig or not ts:
        return "bad_signature"
    try:
        ts_n = int(ts)
    except ValueError:
        return "bad_signature"
    if not hmac.compare_digest(slack_signature(secret, ts, body), sig.strip()):
        return "bad_signature"
    got = receive_time(received_at)
    if got is None or abs(got - ts_n) > max_age:
        return "stale"
    return ""


def hub_signature(secret: str, body) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), _bytes(body), hashlib.sha256).hexdigest()


def verify_hub(headers: dict, body, secret: str) -> str:
    """Jira / Confluence X-Hub-Signature. Only sha256 is accepted."""
    sig = header(headers, "X-Hub-Signature").strip()
    if not secret or not sig.lower().startswith("sha256="):
        return "bad_signature"
    want = hub_signature(secret, body)
    return "" if hmac.compare_digest(want, "sha256=" + sig.split("=", 1)[1].lower()) else "bad_signature"


def slack_challenge(body) -> str | None:
    """For your own Slack receiver: the value to answer a url_verification request with, else None.
    Verify the signature first; this only reads the challenge."""
    try:
        data = json.loads(_bytes(body).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if isinstance(data, dict) and data.get("type") == "url_verification" and isinstance(data.get("challenge"), str):
        return data["challenge"][:200]
    return None
