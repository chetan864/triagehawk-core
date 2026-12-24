"""Lego block 1, intake: read customer requests from CSV, JSON or JSONL.

Columns (only the text is required):
  id        your id for the request (made up as r1, r2 ... when missing)
  source    where it came from: mail, linkedin, call, chat, form ...
  customer  who asked (a name or company)
  text      the request itself (also read from: request, message, body, description)
  value     what the customer is worth to you, a number (yearly revenue) or a tier
            (free, pro, team, enterprise). Optional; raises impact.
  effort    your own size for the work: S, M, L or 1-8. Optional; overrides the guess.
  product   which Hawk it is for, if you already know. Optional; overrides the guess.
  date      when it came in. Optional; used for the weekly trend and stale requests.
  votes     upvotes from a feedback board (also read from: upvotes). Optional; raises reach.
  at_risk   yes when this customer may leave (also: churn_risk). Optional; raises impact.
  decision  your own call, e.g. build, later, no. Optional; shown, never changed.
"""
from __future__ import annotations

import csv
import io
import json
import os
from dataclasses import asdict, dataclass, field

MAX_FILE_BYTES = 20 * 1024 * 1024        # a JSON file is read whole, so it stays small
MAX_STREAM_BYTES = 2 * 1024 ** 3          # CSV and JSONL are read a line at a time
MAX_TEXT = 5000
TEXT_KEYS = ("text", "request", "message", "body", "description")


class IntakeError(Exception):
    pass


@dataclass
class Request:
    id: str
    text: str
    source: str = ""
    customer: str = ""
    value: str = ""
    effort: str = ""
    product: str = ""
    date: str = ""
    votes: int = 0
    at_risk: bool = False
    decision: str = ""
    truncated: bool = False
    extra: dict = field(default_factory=dict)
    row: int = 0          # its place among the requests read (1 = first)
    line: int = 0         # the line in the file where it ends (CSV and JSONL), 0 when not known

    def to_dict(self):
        return asdict(self)


def _norm_keys(row: dict) -> dict:
    # half an emoji (text cut in the middle by another program) can't be written to a file, so it becomes a "?"
    def whole(v):
        return v.encode("utf-8", "replace").decode("utf-8") if isinstance(v, str) else v
    return {whole(str(k)).strip().lower(): ("" if v is None else whole(v if isinstance(v, (str, int, float, bool)) else str(v)))
            for k, v in row.items() if k is not None}


def _encoding(path: str) -> str:
    """How the file was saved. Excel's plain "CSV" is Windows-1252 and its "Unicode Text" is UTF-16."""
    import codecs
    dec = codecs.getincrementaldecoder("utf-8")()
    with open(path, "rb") as f:
        block = f.read(1 << 20)
        if block[:2] in (b"\xff\xfe", b"\xfe\xff"):
            return "utf-16"
        try:
            while block:
                dec.decode(block)
                block = f.read(1 << 20)
            dec.decode(b"", True)
        except UnicodeDecodeError:
            import sys
            print("triagehawk: note: this file isn't UTF-8, so it was read as Windows-1252. If a letter looks wrong, save it as "
                  "'CSV UTF-8'", file=sys.stderr)
            return "cp1252"
    return "utf-8-sig"


def _from_row(row: dict, n: int) -> Request | None:
    row = _norm_keys(row)
    text = next((str(row[k]) for k in TEXT_KEYS if str(row.get(k, "")).strip()), "").strip()
    if not text:
        return None
    truncated = len(text) > MAX_TEXT
    known = {"id", "source", "customer", "value", "effort", "product", "date", "votes", "upvotes",
             "at_risk", "at risk", "churn_risk", "decision", *TEXT_KEYS}
    votes_raw = str(row.get("votes", row.get("upvotes", ""))).strip()
    try:
        votes = max(0, min(1_000_000, int(float(votes_raw)))) if votes_raw else 0
    except ValueError:
        votes = 0
    risk_raw = str(row.get("at_risk", row.get("at risk", row.get("churn_risk", "")))).strip().lower()
    return Request(
        id=str(row.get("id", "")).strip() or f"r{n}",
        text=text[:MAX_TEXT],
        source=str(row.get("source", "")).strip()[:40],
        customer=str(row.get("customer", "")).strip()[:120],
        value=str(row.get("value", "")).strip()[:40],
        effort=str(row.get("effort", "")).strip()[:10],
        product=str(row.get("product", "")).strip()[:40],
        date=str(row.get("date", "")).strip()[:40],
        votes=votes,
        at_risk=risk_raw in ("yes", "y", "true", "1", "high"),
        decision=str(row.get("decision", "")).strip()[:40],
        truncated=truncated,
        extra={k: str(v)[:200] for k, v in row.items() if k not in known},
    )


def _rows(fh, fmt: str):
    """(row, line) pairs from an open CSV or JSONL file, one at a time."""
    if fmt == "csv":
        head = fh.readline()
        fh.seek(0)
        reader = csv.DictReader(fh, delimiter="\t" if "\t" in head and "," not in head else ",")
        for r in reader:
            yield r, reader.line_num
    else:
        for i, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except (ValueError, RecursionError):
                raise IntakeError(f"line {i} is not valid JSON") from None
            if isinstance(obj, dict):
                yield obj, i


def _collect(pairs) -> list[Request]:
    out, seen = [], set()
    for n, (row, line) in enumerate(pairs, 1):
        req = _from_row(row, n)
        if req is None:
            continue
        base, k = req.id, 2
        while req.id in seen:  # keep ids unique so reports never mix two requests
            req.id, k = f"{base}-{k}", k + 1
        seen.add(req.id)
        req.row = len(out) + 1
        req.line = line
        out.append(req)
    return out


def parse(text: str, fmt: str) -> list[Request]:
    if fmt in ("csv", "jsonl"):
        return _collect(_rows(io.StringIO(text), fmt))
    if fmt != "json":
        raise IntakeError(f"unknown format {fmt!r}; use .csv, .json or .jsonl")
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as e:
        raise IntakeError(f"not valid JSON: {e}") from None
    if isinstance(data, dict):
        data = data.get("requests", [])
    if not isinstance(data, list):
        raise IntakeError("JSON must be a list of requests, or {\"requests\": [...]}")
    return _collect((r, 0) for r in data if isinstance(r, dict))


def load(path: str) -> list[Request]:
    if not os.path.isfile(path):
        raise IntakeError(f"file not found: {path}")
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    fmt = {"ndjson": "jsonl"}.get(ext, ext)
    size = os.path.getsize(path)
    if fmt in ("csv", "jsonl"):
        if size > MAX_STREAM_BYTES:
            raise IntakeError("file is larger than 2 GB; split it")
        with open(path, encoding=_encoding(path), errors="replace", newline="") as f:
            reqs = _collect(_rows(f, fmt))
    elif fmt == "json":
        if size > MAX_FILE_BYTES:
            raise IntakeError("JSON file is larger than 20 MB; save it as JSONL (one request per line) "
                              "to read up to 2 GB, or split it")
        with open(path, encoding=_encoding(path), errors="replace", newline="") as f:
            text = f.read()
        reqs = parse(text, fmt)
    else:
        raise IntakeError(f"unknown format {fmt!r}; use .csv, .json or .jsonl")
    if not reqs:
        raise IntakeError("no requests with text found")
    return reqs
