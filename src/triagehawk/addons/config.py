"""Add-ons config: one JSON file that switches each add-on on or off and holds its allow and
deny lists.  Everything is off unless the file says  "enabled": true  for it.

    {
      "slack":      {"enabled": true, "channels_allow": ["C0CUSTOMER*"], "include_bots": false,
                     "signing_secret": "${SLACK_SIGNING_SECRET}"},
      "jira":       {"enabled": true, "projects_allow": ["CS", "SUP"], "labels_deny": ["internal"],
                     "webhook_secret": "${JIRA_WEBHOOK_SECRET}"},
      "confluence": {"enabled": true, "spaces_allow": ["PM"], "labels_allow": ["customer-feedback"]},
      "sap":        {"enabled": true, "customers_deny": ["Test*"]},
      "ai_priority": {"enabled": false, "mode": "suggest", "max_step": 1, "sources_deny": ["sap"]}
    }

A typo must never quietly open a door, so an unknown add-on, key, type or mode is an error
(REQ-003), and a secret may only be written as ${ENV_VAR} (REQ-005).
"""
from __future__ import annotations

import json
import os
import re


class AddonError(Exception):
    pass


SOURCES = ("slack", "jira", "confluence", "sap")

_LIST = "list"
_COMMON = {"enabled": bool}
_DELIVERY = {"require_signature": bool}

SCHEMA: dict[str, dict] = {
    "slack": {**_COMMON, **_DELIVERY,
              "channels_allow": _LIST, "channels_deny": _LIST, "users_allow": _LIST, "users_deny": _LIST,
              "teams_allow": _LIST, "teams_deny": _LIST, "include_bots": bool, "signing_secret": str,
              "max_age_seconds": int, "customer_from": str},
    "jira": {**_COMMON, **_DELIVERY,
             "projects_allow": _LIST, "projects_deny": _LIST, "issue_types_allow": _LIST,
             "issue_types_deny": _LIST, "statuses_allow": _LIST, "statuses_deny": _LIST,
             "labels_allow": _LIST, "labels_deny": _LIST, "webhook_secret": str, "customer_field": str},
    "confluence": {**_COMMON, **_DELIVERY,
                   "spaces_allow": _LIST, "spaces_deny": _LIST, "labels_allow": _LIST, "labels_deny": _LIST,
                   "types_allow": _LIST, "types_deny": _LIST, "webhook_secret": str, "customer_from": str},
    "sap": {**_COMMON,
            "customers_allow": _LIST, "customers_deny": _LIST, "priorities_allow": _LIST,
            "priorities_deny": _LIST, "processing_types_allow": _LIST, "processing_types_deny": _LIST},
    "ai_priority": {**_COMMON, "mode": str, "max_step": int, "max_requests": int,
                    "sources_allow": _LIST, "sources_deny": _LIST, "areas_allow": _LIST, "areas_deny": _LIST},
}
TOP_LEVEL = {"log"}
SECRET_KEYS = {"signing_secret", "webhook_secret"}
CHOICES = {("slack", "customer_from"): ("channel", "user", "team"),
           ("confluence", "customer_from"): ("space", "author"),
           ("ai_priority", "mode"): ("suggest", "apply")}

DEFAULTS = {
    "slack": {"enabled": False, "require_signature": True, "include_bots": False, "max_age_seconds": 300,
              "customer_from": "channel"},
    "jira": {"enabled": False, "require_signature": True},
    "confluence": {"enabled": False, "require_signature": True, "customer_from": "space"},
    "sap": {"enabled": False},
    "ai_priority": {"enabled": False, "mode": "suggest", "max_step": 1, "max_requests": 50},
}

_ENV_ONLY = re.compile(r"^\$\{([A-Z0-9_]+)\}$")


def _check(name: str, block) -> dict:
    if not isinstance(block, dict):
        raise AddonError(f"'{name}' must be a JSON object")
    schema = SCHEMA[name]
    out = dict(DEFAULTS[name])
    for key, val in block.items():
        if key not in schema:
            raise AddonError(f"unknown setting '{name}.{key}'; allowed: {', '.join(sorted(schema))}")
        want = schema[key]
        if want is _LIST:
            if not isinstance(val, list) or not all(isinstance(v, str) for v in val):
                raise AddonError(f"'{name}.{key}' must be a list of strings")
            val = [v.strip() for v in val if v.strip()]
        elif want is bool:
            if not isinstance(val, bool):
                raise AddonError(f"'{name}.{key}' must be true or false")
        elif want is int:
            if isinstance(val, bool) or not isinstance(val, int):
                raise AddonError(f"'{name}.{key}' must be a whole number")
        elif not isinstance(val, str):
            raise AddonError(f"'{name}.{key}' must be text")
        choices = CHOICES.get((name, key))
        if choices and val not in choices:
            raise AddonError(f"'{name}.{key}' must be one of {', '.join(choices)}")
        if key in SECRET_KEYS and not _ENV_ONLY.match(val.strip()):
            raise AddonError(f"'{name}.{key}' must be written as ${{ENV_VAR}}, never the secret itself")
        out[key] = val
    if out.get("enabled"):          # a secret is read only for an add-on that is switched on
        for key in SECRET_KEYS & set(out):
            out[key] = _secret(name, key, out[key])
    if name == "ai_priority":
        if not 1 <= out["max_step"] <= 2:
            raise AddonError("'ai_priority.max_step' must be 1 or 2")
        if out["max_requests"] < 0:
            raise AddonError("'ai_priority.max_requests' must be 0 or more")
    if name == "slack" and not 1 <= out["max_age_seconds"] <= 3600:
        raise AddonError("'slack.max_age_seconds' must be between 1 and 3600")
    return out


def _secret(name: str, key: str, val: str) -> str:
    """A secret comes from the environment only, so it never sits in a file that may be shared."""
    m = _ENV_ONLY.match(val.strip())
    secret = os.environ.get(m.group(1), "")
    if not secret:
        raise AddonError(f"'{name}.{key}' needs {m.group(1)}, which is not set in this shell")
    return secret


def parse(data) -> dict:
    """Validate a config dict and fill in defaults. Unknown names are errors."""
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise AddonError("add-ons config must be a JSON object")
    for key in data:
        if key not in SCHEMA and key not in TOP_LEVEL:
            raise AddonError(f"unknown add-on '{key}'; known: {', '.join(list(SCHEMA) + sorted(TOP_LEVEL))}")
    cfg = {name: _check(name, data.get(name, {})) for name in SCHEMA}
    log = data.get("log", "")
    if not isinstance(log, str):
        raise AddonError("'log' must be a file path")
    cfg["log"] = log
    return cfg


def load(path: str | None) -> dict:
    if not path:
        return parse({})
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise AddonError(f"add-ons config not found: {path}") from None
    except ValueError as e:
        raise AddonError(f"add-ons config is not valid JSON: {e}") from None
    return parse(data)


def status(cfg: dict) -> str:
    """One line per add-on: on or off, and its lists (secrets never shown)."""
    lines = []
    for name in SCHEMA:
        block = cfg[name]
        state = "on" if block.get("enabled") else "off"
        bits = []
        for k, v in block.items():
            if k == "enabled":
                continue
            if k in SECRET_KEYS:
                bits.append(f"{k}: set")
                continue
            if isinstance(v, list):
                if v:
                    bits.append(f"{k}: {', '.join(v)}")
            else:
                bits.append(f"{k}: {v}")
        lines.append(f"{name:<12} {state:<4} " + "; ".join(bits))
    return "\n".join(lines)


EXAMPLE = {
    "slack": {"enabled": False, "channels_allow": ["C0CUSTOMER*"], "channels_deny": [], "users_deny": [],
              "include_bots": False, "signing_secret": "${SLACK_SIGNING_SECRET}"},
    "jira": {"enabled": False, "projects_allow": ["CS"], "labels_deny": ["internal"],
             "webhook_secret": "${JIRA_WEBHOOK_SECRET}"},
    "confluence": {"enabled": False, "spaces_allow": ["PM"], "labels_allow": ["customer-feedback"]},
    "sap": {"enabled": False, "customers_deny": ["Test*"]},
    "ai_priority": {"enabled": False, "mode": "suggest", "max_step": 1, "sources_deny": ["sap"]},
}
