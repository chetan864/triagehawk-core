"""Model providers for the opt-in AI assist. Python standard library only.

  ollama   - a local Ollama server (default http://localhost:11434)
  openai   - any OpenAI-compatible endpoint (vLLM, llama.cpp, LM Studio, or a cloud API when
             allow_remote is true)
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

    def _post(self, url: str, body: dict) -> dict:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json",
                                              **({"Authorization": f"Bearer {self.key}"} if self.key else {})})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:  # noqa: S310 - checked above
                return json.loads(r.read().decode("utf-8", "replace"))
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
    def __init__(self, cfg):
        super().__init__(cfg, "http://localhost:8000/v1")

    def answer(self, system: str, user: str) -> str:
        data = self._post(f"{self.url}/chat/completions", {
            "model": self.model, "temperature": 0,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
        try:
            return str(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
            raise ProviderError("unexpected reply shape from the model server") from None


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
