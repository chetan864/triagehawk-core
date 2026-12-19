"""Retention and deletion: triagehawk purge (0.7)."""
import json
import os
import time

from triagehawk import cli, retention

HERE = os.path.dirname(__file__)
EX = os.path.join(HERE, "..", "examples", "addons")


def _age(path, days):
    t = time.time() - days * 86400
    for d, _, names in os.walk(path):
        for n in names:
            os.utime(os.path.join(d, n), (t, t))


def _intake(tmp_path, out):
    add = tmp_path / "addons.json"
    add.write_text(json.dumps({"sap": {"enabled": True}}))
    assert cli.main(["intake", "--addons", str(add), "--sap", os.path.join(EX, "sap-tickets.json"),
                     "--out", str(out)]) == 0
    return out


def test_purge_reports_and_intake_files_dry_run_then_yes(tmp_path, capsys):
    root = tmp_path / "work"
    req = _intake(tmp_path, root / "requests.jsonl")
    assert cli.main(["run", str(req), "--out", str(root / "old-report")]) == 0
    assert cli.main(["run", str(req), "--out", str(root / "new-report")]) == 0
    _age(root / "old-report", 200)
    os.utime(req, (time.time() - 200 * 86400,) * 2)
    (root / "my-requests.jsonl").write_text('{"id": "1", "text": "my own file"}\n')
    os.utime(root / "my-requests.jsonl", (0, 0))
    assert cli.main(["purge", str(root), "--older-than", "90"]) == 0
    out = capsys.readouterr().out
    assert "Would delete 1 report folder" in out and "1 intake requests file" in out and "Nothing was deleted" in out
    assert (root / "old-report" / "triage.json").exists() and req.exists()
    assert cli.main(["purge", str(root), "--older-than", "90", "--yes"]) == 0
    assert not (root / "old-report").exists() and not req.exists()
    assert (root / "new-report" / "triage.json").exists() and (root / "my-requests.jsonl").exists()


def test_purge_keeps_other_files_and_needs_a_period(tmp_path, monkeypatch, capsys):
    root = tmp_path / "work"
    req = _intake(tmp_path, tmp_path / "requests.jsonl")
    assert cli.main(["run", str(req), "--out", str(root / "r")]) == 0
    (root / "r" / "notes.txt").write_text("keep")
    _age(root, 400)
    assert cli.main(["purge", str(root)]) == 4
    monkeypatch.setenv("TRIAGEHAWK_RETENTION_DAYS", "365")
    assert cli.main(["purge", str(root), "--yes"]) == 0
    assert (root / "r" / "notes.txt").exists() and not (root / "r" / "triage.json").exists()


def test_addons_log_lines_trimmed_only_with_logs(tmp_path):
    root = tmp_path / "work"
    root.mkdir()
    log = root / "addons-log.jsonl"
    old = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 500 * 86400))
    new = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    log.write_text(json.dumps({"time": old, "event": "intake"}) + "\n" + json.dumps({"time": new, "event": "intake"}) + "\n")
    assert cli.main(["purge", str(root), "--older-than", "365", "--yes"]) == 0
    assert len(log.read_text().splitlines()) == 2
    assert cli.main(["purge", str(root), "--older-than", "365", "--logs"]) == 0
    assert len(log.read_text().splitlines()) == 2
    assert cli.main(["purge", str(root), "--older-than", "365", "--logs", "--yes"]) == 0
    assert [json.loads(x)["time"] for x in log.read_text().splitlines()] == [new]


def test_purge_never_follows_symlinks(tmp_path):
    req = _intake(tmp_path, tmp_path / "elsewhere" / "requests.jsonl")
    assert cli.main(["run", str(req), "--out", str(tmp_path / "elsewhere" / "rep")]) == 0
    _age(tmp_path / "elsewhere", 500)
    root = tmp_path / "work"
    root.mkdir()
    try:
        os.symlink(tmp_path / "elsewhere", root / "link", target_is_directory=True)
    except (OSError, NotImplementedError):
        return
    assert cli.main(["purge", str(root), "--older-than", "1", "--yes"]) == 0
    assert req.exists() and (tmp_path / "elsewhere" / "rep" / "triage.json").exists()


def test_only_triagehawk_reports_count(tmp_path):
    d = tmp_path / "x"
    d.mkdir()
    (d / "triage.json").write_text(json.dumps({"tool": "other"}))
    _age(tmp_path, 900)
    assert retention.old(str(tmp_path), 1) == []
