"""Model providers for the opt-in AI assist. Python standard library only.

  ollama   - a local Ollama server (default http://localhost:11434)
  openai   - any OpenAI-compatible endpoint (vLLM, llama.cpp, LM Studio), or OpenAI itself
             (url https://api.openai.com/v1, model e.g. gpt-6.3-astra) with the customer's own
             key in api_key: "${OPENAI_API_KEY}" and allow_remote: true
  command  - your own program: gets {"system": ..., "user": ...} as JSON on stdin, prints the reply

Offline by default: an HTTP provider must point at this machine or a private network address
unless allow_remote is true, and a remote address must use https.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request


class ProviderError(Exception):
    pass


_PRIVATE_SUFFIXES = (".local", ".internal", ".lan", ".corp", ".intranet", ".localdomain")


def is_local_url(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if not host:
        return False
    if host == "localhost" or "." not in host or host.endswith(_PRIVATE_SUFFIXES):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def _env(value):
    """${VAR} is read from the environment so keys never sit in the config file."""
    if isinstance(value, str):
        return re.sub(r"\$\{([A-Z0-9_]+)\}", lambda m: os.environ.get(m.group(1), ""), value)
    return value


def _missing_vars(value) -> list:
    if not isinstance(value, str):
        return []
    return [v for v in re.findall(r"\$\{([A-Z0-9_]+)\}", value) if not os.environ.get(v)]


_KEY_LIKE = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+\S+)")


def _short_error(raw: bytes) -> str:
    """The server's own error message, cut short, with anything key-like removed."""
    text = raw.decode("utf-8", "replace")
    try:
        err = json.loads(text).get("error")
        text = err.get("message", "") if isinstance(err, dict) else str(err or text)
    except (ValueError, AttributeError):
        pass
    return _KEY_LIKE.sub("[hidden]", " ".join(text.split()))[:200]


class _HTTP:
    def __init__(self, cfg: dict, default_url: str):
        self.url = _env(cfg.get("url") or default_url).rstrip("/")
        self.model = _env(cfg.get("model", ""))
        self.key = _env(cfg.get("api_key", ""))
        self.timeout = float(cfg.get("timeout", 60))
        scheme = urllib.parse.urlparse(self.url).scheme
        if scheme not in ("http", "https"):
            raise ProviderError("url must start with http:// or https://")
        if not is_local_url(self.url):
            if not cfg.get("allow_remote"):
                raise ProviderError(f"{self.url} is not on this machine or network; set allow_remote: true "
                                    "only if sending customer requests off this network is approved")
            if scheme != "https":
                raise ProviderError("a remote model must use https")
        if not self.model:
            raise ProviderError("model is required")
        missing = _missing_vars(cfg.get("api_key", ""))
        if missing:
            raise ProviderError(f"api_key needs {', '.join(missing)}, which is not set in this shell "
                                f"(for example: export {missing[0]}=...)")

    def _post(self, url: str, body: dict) -> dict:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json",
                                              **({"Authorization": f"Bearer {self.key}"} if self.key else {})})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 - checked above
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            detail = _short_error(e.read() or b"")
            hint = " (check api_key)" if e.code in (401, 403) else ""
            raise ProviderError(f"model call failed: HTTP {e.code}{hint}: {detail}") from None
        except Exception as e:  # noqa: BLE001
            raise ProviderError(f"model call failed: {e}") from None


class Ollama(_HTTP):
    def __init__(self, cfg):
        super().__init__(cfg, "http://localhost:11434")

    def answer(self, system: str, user: str) -> str:
        data = self._post(f"{self.url}/api/chat", {
            "model": self.model, "stream": False, "options": {"temperature": 0},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        return str((data.get("message") or {}).get("content", ""))


class OpenAI(_HTTP):
    """Chat Completions. Works with OpenAI's own API (gpt-6.3-astra and others) and with
    OpenAI-compatible local servers. Newer OpenAI models may refuse a temperature setting, so a
    refusal that names temperature is retried once without it; "temperature": null leaves it out.
    "reasoning_effort" (low, medium, high, xhigh, max) is passed only when set."""

    def __init__(self, cfg):
        super().__init__(cfg, "http://localhost:8000/v1")
        self.temperature = cfg.get("temperature", 0)
        effort = cfg.get("reasoning_effort")
        if effort is not None and str(effort) not in ("none", "minimal", "low", "medium", "high", "xhigh", "max"):
            raise ProviderError("reasoning_effort must be low, medium, high, xhigh or max")
        self.effort = effort

    def answer(self, system: str, user: str) -> str:
        body = {"model": self.model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if self.temperature is not None:
            body["temperature"] = self.temperature
        if self.effort:
            body["reasoning_effort"] = str(self.effort)
        try:
            data = self._post(f"{self.url}/chat/completions", body)
        except ProviderError as e:
            if "temperature" not in body or "HTTP 400" not in str(e) or "temperature" not in str(e).lower():
                raise
            body.pop("temperature")
            self.temperature = None          # remember for the rest of the run
            data = self._post(f"{self.url}/chat/completions", body)
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ProviderError("unexpected reply shape from the model server") from None
        if isinstance(content, list):       # some servers return content parts
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        return str(content or "")


class Command:
    def __init__(self, cfg):
        cmd = cfg.get("command")
        if not isinstance(cmd, list) or not cmd or not all(isinstance(c, str) for c in cmd):
            raise ProviderError("command must be a list, e.g. [python, my_model.py]")
        self.cmd, self.timeout = cmd, float(cfg.get("timeout", 60))

    def answer(self, system: str, user: str) -> str:
        try:
            r = subprocess.run(self.cmd, input=json.dumps({"system": system, "user": user}),  # noqa: S603
                               capture_output=True, text=True, timeout=self.timeout, check=False)
        except Exception as e:  # noqa: BLE001
            raise ProviderError(f"command failed: {e}") from None
        if r.returncode != 0:
            raise ProviderError(f"command exited with {r.returncode}")
        return r.stdout


def make(cfg: dict):
    if not isinstance(cfg, dict):
        raise ProviderError("AI config must be a JSON object")
    kind = str(cfg.get("provider", "")).lower()
    if kind == "ollama":
        return Ollama(cfg)
    if kind == "openai":
        return OpenAI(cfg)
    if kind == "command":
        return Command(cfg)
    raise ProviderError("provider must be ollama, openai or command")


def load(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        raise ProviderError(f"AI config not found: {path}") from None
    except ValueError as e:
        raise ProviderError(f"AI config is not valid JSON: {e}") from None
    return make(cfg), cfg
