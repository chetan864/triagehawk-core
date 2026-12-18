"""OpenAI provider with gpt-6.3-astra settings, against a stand-in server on this machine.
No real OpenAI call is made."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from triagehawk import cli, providers


class _Server:
    def __init__(self, refuse_temperature=False, status=200, reply="ok"):
        self.seen, outer = [], self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
                if status != 200:
                    code, out = status, {"error": {"message": "Incorrect API key provided: sk-abcdefghijklmnop"}}
                elif refuse_temperature and "temperature" in body:
                    code, out = 400, {"error": {"message": "Unsupported parameter: 'temperature' is not "
                                                           "supported with this model."}}
                else:
                    code, out = 200, {"choices": [{"message": {"role": "assistant", "content": reply}}]}
                data = json.dumps(out).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_port}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()


def _cfg(url, **kw):
    return {"provider": "openai", "model": "gpt-6.3-astra", "url": url, "api_key": "${OPENAI_API_KEY}", **kw}


def test_sends_model_key_and_temperature(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123")
    s = _Server(reply="hello")
    try:
        assert providers.make(_cfg(s.url)).answer("sys", "user") == "hello"
        hit = s.seen[0]
        assert hit["path"] == "/v1/chat/completions"
        assert hit["auth"] == "Bearer sk-test-123"
        assert hit["body"]["model"] == "gpt-6.3-astra" and hit["body"]["temperature"] == 0
        assert "reasoning_effort" not in hit["body"]
    finally:
        s.close()


def test_retries_without_temperature_once(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123")
    s = _Server(refuse_temperature=True, reply="fine")
    try:
        p = providers.make(_cfg(s.url))
        assert p.answer("sys", "user") == "fine"
        assert len(s.seen) == 2 and "temperature" not in s.seen[1]["body"]
        assert p.answer("sys", "again") == "fine"           # remembered: no second refusal
        assert len(s.seen) == 3
    finally:
        s.close()


def test_temperature_null_and_reasoning_effort(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123")
    s = _Server()
    try:
        providers.make(_cfg(s.url, temperature=None, reasoning_effort="low")).answer("s", "u")
        body = s.seen[0]["body"]
        assert "temperature" not in body and body["reasoning_effort"] == "low"
    finally:
        s.close()
    with pytest.raises(providers.ProviderError, match="reasoning_effort"):
        providers.make(_cfg("http://127.0.0.1:1/v1", reasoning_effort="turbo"))


def test_missing_key_named(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(providers.ProviderError, match="OPENAI_API_KEY"):
        providers.make(_cfg("http://127.0.0.1:1/v1"))


def test_bad_key_error_hides_key(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123")
    s = _Server(status=401)
    try:
        with pytest.raises(providers.ProviderError) as e:
            providers.make(_cfg(s.url)).answer("s", "u")
        msg = str(e.value)
        assert "401" in msg and "check api_key" in msg and "sk-abcdefghijklmnop" not in msg
    finally:
        s.close()


def test_openai_cloud_still_needs_allow_remote_and_https(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123")
    with pytest.raises(providers.ProviderError, match="allow_remote"):
        providers.make(_cfg("https://api.openai.com/v1"))
    p = providers.make(_cfg("https://api.openai.com/v1", allow_remote=True))
    assert p.model == "gpt-6.3-astra"


def test_init_writes_openai_template(tmp_path):
    assert cli.main(["init", str(tmp_path)]) == 0
    cfg = json.loads((tmp_path / "ai-openai.json").read_text())
    assert cfg["model"] == "gpt-6.3-astra" and cfg["api_key"] == "${OPENAI_API_KEY}"
    assert "sk-" not in (tmp_path / "ai-openai.json").read_text()
    assert json.loads((tmp_path / "ai.json").read_text())["provider"] == "ollama"   # local stays the default


def test_ai_assist_through_openai_standin(monkeypatch, tmp_path):
    """A full run with --ai pointed at the stand-in: the model sees masked, fenced text only."""
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-123")
    s = _Server(reply=json.dumps({"product": "none", "kind": "feature", "problem": "Team cannot see AI spend",
                                  "kpi": "Monthly AI spend"}))
    try:
        reqs = tmp_path / "r.csv"
        reqs.write_text("id,text,customer\n1,something vague about stuff mail me at a.b@example.com,Acme\n")
        ai = tmp_path / "ai.json"
        ai.write_text(json.dumps(_cfg(s.url, temperature=None)))
        rc = cli.main(["run", str(reqs), "--ai", str(ai), "--out", str(tmp_path / "out")])
        assert rc in (0, 2)
        assert s.seen, "the stand-in model was not called"
        out = json.loads((tmp_path / "out" / "triage.json").read_text())
        assert "Monthly AI spend" in json.dumps(out)
        for hit in s.seen:
            assert "a.b@example.com" not in json.dumps(hit["body"])
    finally:
        s.close()
