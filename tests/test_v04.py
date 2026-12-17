"""0.4: charts, duration views, the conclusion chart and run history (DuckDB or sqlite)."""
import json
import re

import pytest

from triagehawk import charts, cli, dashboard, discover, plugins
from triagehawk.demo import SAMPLE, SAMPLE_MORE
from triagehawk.intake import Request
from triagehawk.rules import DEFAULT_RULES
from triagehawk.triage import triage_all

R = DEFAULT_RULES


def _items():
    reqs = [Request(id=i, text=t, customer=c, date=d, value=v) for i, _s, c, v, d, t in SAMPLE + SAMPLE_MORE]
    return triage_all(reqs, R)


def test_zone_rules():
    assert charts.zone(8, 1) == "do" and charts.zone(8, 8) == "plan"
    assert charts.zone(3, 1) == "quick" and charts.zone(3, 8) == "drop"


def test_donut_has_legend_and_escapes():
    out = charts.donut([("<b>x</b>", 3, "#000"), ("y", 1, "#fff")], "t")
    assert "<b>x</b>" not in out and "&lt;b&gt;x&lt;/b&gt;" in out and "<svg" in out


def test_donut_with_nothing_is_safe():
    assert "<svg" in charts.donut([], "t") or "why" in charts.donut([], "t")


def test_stacked_names_legend():
    out = charts.stacked([{"period": "2026-W01", "do": 2}], ["do"], "t", names={"do": "Do first"})
    assert "Do first" in out


def test_conclusion_counts_every_ask_once():
    road = discover.roadmap(_items())
    c = charts.conclusion(road)
    assert sum(z["count"] for z in c) == len(road)
    assert sorted(i for z in c for i in z["rows"]) == list(range(1, len(road) + 1))


def test_decision_chart_numbers_each_bubble():
    road = discover.roadmap(_items())
    svg = charts.decision(road)
    assert svg.count("class='dot") >= len(road) or svg.count("<circle") >= len(road)


def test_periods_windows_and_zero_fill():
    per = discover.periods(_items(), R)
    keys = [w["key"] for w in per["windows"]]
    assert keys[0] == "7d" and keys[-1] == "all"
    w7 = per["windows"][0]
    assert w7["grain"] == "day" and len(w7["series"]) == 7  # empty days shown too
    allw = per["windows"][-1]
    assert allw["requests"] == len(_items())


def test_periods_skip_windows_longer_than_the_file():
    reqs = [Request(id=str(i), text="Something is broken in TokenHawk", date=f"2026-11-0{i}") for i in range(1, 4)]
    per = discover.periods(triage_all(reqs, R), R)
    assert [w["key"] for w in per["windows"]] == ["7d", "all"]


def test_periods_with_no_dates_only_all_time():
    reqs = [Request(id="1", text="Something is broken in TokenHawk")]
    per = discover.periods(triage_all(reqs, R), R)
    assert [w["key"] for w in per["windows"]] == ["all"]


def test_dashboard_has_tabs_pies_and_conclusion_without_outside_js():
    items = _items()
    page = dashboard.render(items, discover.build(items, R), {"input": "x.csv"})
    assert "The conclusion" in page and "type='radio'" in page and "Priority split" in page
    # tabs and pies need no script; 0.5's Ask box is the only script, inline with a nonce
    assert "<script src" not in page.lower() and "default-src 'none'" in page and "connect-src 'none'" in page


def test_history_without_pro_says_so_and_still_writes_the_report(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(plugins, "load_pro", lambda: None)
    out = tmp_path / "demo"
    cli.main(["demo", "--out", str(out)])
    rc = cli.main(["run", str(out / "requests.csv"), "--out", str(tmp_path / "r"), "--history", str(tmp_path / "h.db")])
    assert rc == 4 and (tmp_path / "r" / "dashboard.html").is_file()
    assert "needs TriageHawk Pro" in capsys.readouterr().err
    assert cli.main(["history", "x.db"]) == 4
