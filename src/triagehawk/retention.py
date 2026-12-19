"""Retention and deletion of report folders this tool wrote.

    triagehawk purge REPORTS --older-than 180          # lists what would be deleted; deletes nothing
    triagehawk purge REPORTS --older-than 180 --yes    # deletes it

Nothing is deleted unless you run purge with --yes. Only files TriageHawk itself writes are deleted
(alerts.json, dashboard.html, protected.enc, report.html, triage.csv, triage.json); anything else you put in a report folder is left where it is, and so is the folder.
The age of a report folder is the time its newest TriageHawk file was written.

Two more kinds of file are handled under the same folder:
  * requests files written by `triagehawk intake` (every line a Slack, Jira, Confluence or SAP request)
    are deleted whole when older than the period, like a report;
  * with --logs, lines of the add-ons log (addons-log.jsonl) older than the period are removed.
    That log holds counts and reasons only, never request text; it is otherwise append-only. Symbolic links are
never followed. Set TRIAGEHAWK_RETENTION_DAYS to use a default for --older-than (for a scheduled clean-up).
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

ENV = "TRIAGEHAWK_RETENTION_DAYS"
KNOWN = {'alerts.json', 'dashboard.html', 'protected.enc', 'report.html', 'triage.csv', 'triage.json'}


@dataclass
class Folder:
    path: str
    newest: float                      # epoch seconds of the newest file this tool wrote
    files: list = field(default_factory=list)    # files that purge deletes
    others: list = field(default_factory=list)   # files it leaves alone

    def age_days(self, now: float | None = None) -> float:
        return ((now or time.time()) - self.newest) / 86400


def _json(path: str):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def default_days() -> float | None:
    v = os.environ.get(ENV, "").strip()
    if not v:
        return None
    try:
        d = float(v)
    except ValueError:
        raise ValueError(f"{ENV} must be a number of days, not {v!r}")
    if d < 0:
        raise ValueError(f"{ENV} must be 0 or more days")
    return d


def is_report(folder: str, names) -> bool:
    """A TriageHawk report folder: its triage.json was written by TriageHawk."""
    if "triage.json" not in names:
        return False
    r = _json(os.path.join(folder, "triage.json"))
    return isinstance(r, dict) and r.get("tool") == "triagehawk"


def find(root: str) -> list[Folder]:
    """Every folder under root (root included) that holds a report this tool wrote."""
    if not os.path.isdir(root):
        raise FileNotFoundError(f"{root} is not a folder")
    out = []
    for d, dirs, names in os.walk(root, followlinks=False):
        dirs.sort()
        if not is_report(d, names):
            continue
        f = Folder(d, 0.0)
        for n in sorted(names):
            p = os.path.join(d, n)
            if os.path.islink(p) or not os.path.isfile(p):
                continue
            if n in KNOWN:
                f.files.append(p)
                f.newest = max(f.newest, os.path.getmtime(p))
            else:
                f.others.append(p)
        if f.files:
            out.append(f)
    return out


def old(root: str, days: float, now: float | None = None) -> list[Folder]:
    now = now or time.time()
    return [f for f in find(root) if f.age_days(now) >= days]


def delete(folders: list[Folder], root: str) -> int:
    """Delete the files listed in each folder, then any folder left empty (never root itself)."""
    n = 0
    root = os.path.abspath(root)
    for f in folders:
        for p in f.files:
            try:
                os.remove(p)
                n += 1
            except FileNotFoundError:
                pass
        d = os.path.abspath(f.path)
        while d != root and d.startswith(root + os.sep):
            try:
                os.rmdir(d)          # only succeeds when the folder is empty
            except OSError:
                break
            d = os.path.dirname(d)
    return n


INTAKE_SOURCES = ("slack", "jira", "confluence", "sap")
ADDONS_LOG = "addons-log.jsonl"


def _is_intake_file(path: str) -> bool:
    """A requests file `triagehawk intake` wrote: every line is a request from one of the add-ons."""
    n = 0
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                if not (isinstance(r, dict) and r.get("source") in INTAKE_SOURCES and "text" in r
                        and str(r.get("id", "")).startswith(str(r["source"]) + ":")):
                    return False
                n += 1
    except (OSError, ValueError, UnicodeDecodeError):
        return False
    return n > 0


def _walk_files(root: str, pick):
    for d, dirs, names in os.walk(root, followlinks=False):
        dirs.sort()
        for n in sorted(names):
            p = os.path.join(d, n)
            if not os.path.islink(p) and os.path.isfile(p) and pick(n, p):
                yield p


def old_intake_files(root: str, days: float, now: float | None = None) -> list[str]:
    now = now or time.time()
    return [p for p in _walk_files(root, lambda n, p: n.endswith(".jsonl") and n != ADDONS_LOG)
            if (now - os.path.getmtime(p)) / 86400 >= days and _is_intake_file(p)]


def trim_log(path: str, days: float, yes: bool, now: float | None = None) -> tuple[int, int]:
    """(lines older than days, lines kept) in an add-ons log. With yes, rewrite it without the old lines."""
    from datetime import datetime, timezone
    cutoff = (now or time.time()) - days * 86400
    keep, drop = [], 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                t = datetime.strptime(json.loads(line).get("time", ""), "%Y-%m-%dT%H:%M:%SZ")
                old_line = t.replace(tzinfo=timezone.utc).timestamp() < cutoff
            except (ValueError, AttributeError, TypeError):
                old_line = False          # a line without a readable time is kept
            if old_line:
                drop += 1
            else:
                keep.append(line if line.endswith("\n") else line + "\n")
    if yes and drop:
        import tempfile
        fd, tmp = tempfile.mkstemp(prefix=".purge-", suffix=".tmp", dir=os.path.dirname(os.path.abspath(path)))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.writelines(keep)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
    return drop, len(keep)


def run(root: str, days: float | None, yes: bool, logs: bool = False, out=print) -> int:
    """The purge command. Returns an exit code."""
    if days is None:
        days = default_days()
    if days is None:
        out(f"Say how old data must be to go: --older-than DAYS (or set {ENV}).")
        return 4
    if days < 0:
        out("--older-than must be 0 or more days.")
        return 4
    folders = old(root, days)
    files = old_intake_files(root, days)
    trims = []
    if logs:
        for p in _walk_files(root, lambda n, p: n == ADDONS_LOG):
            drop, kept = trim_log(p, days, False)
            if drop:
                trims.append((p, drop, kept))
    if not (folders or files or trims):
        out(f"Nothing to delete: no TriageHawk reports, intake files{' or log lines' if logs else ''} "
            f"older than {days:g} days in {root}.")
        return 0
    verb = "Deleting" if yes else "Would delete"
    if folders:
        out(f"{verb} {len(folders)} report folder(s) older than {days:g} days "
            f"({sum(len(f.files) for f in folders)} file(s)):")
        for f in folders[:50]:
            kept = f", {len(f.others)} other file(s) kept" if f.others else ""
            out(f"  {os.path.relpath(f.path, root)}  ({f.age_days():.0f} days old{kept})")
        if len(folders) > 50:
            out(f"  ... and {len(folders) - 50} more")
    if files:
        out(f"{verb} {len(files)} intake requests file(s) older than {days:g} days:")
        for p in files[:50]:
            out(f"  {os.path.relpath(p, root)}")
    for p, drop, kept in trims:
        out(f"{'Removing' if yes else 'Would remove'} {drop} add-ons log line(s) older than {days:g} days "
            f"from {os.path.relpath(p, root)} ({kept} kept)")
    if not yes:
        out("Nothing was deleted. Add --yes to delete them.")
        return 0
    n = delete(folders, root)
    for p in files:
        try:
            os.remove(p)
            n += 1
        except FileNotFoundError:
            pass
    for p, _, _ in trims:
        trim_log(p, days, True)
    out(f"Deleted {n} file(s)" + (f" and {sum(t[1] for t in trims)} log line(s)." if trims else "."))
    return 0
