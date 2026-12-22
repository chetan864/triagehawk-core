"""0.7.1: large files. Indexed same-ask matching, capped same-ask lists, streamed CSV/JSONL intake."""
import copy
import json
import random
import time

import pytest

from triagehawk import intake, report, rules as rules_mod, triage
from triagehawk.intake import IntakeError, Request
from triagehawk.triage import group_same_asks, summary, triage_all, triage_one

R = rules_mod.load()
VOCAB = ("export excel csv report login sso okta slow dashboard dark mode api rate limit billing invoice gst "
         "slack alert jira sync pii mask audit pdf mobile crash airflow retry dbt test cost budget parity "
         "snowflake tokenhawk pipehawk parityhawk answerhawk bug broken please need urgent customer team weekly "
         "add fix improve new feature request error timeout data pipeline model gateway bank").split()


def _pairwise(items, threshold):
    """The old every-pair comparison, kept here as the reference."""
    words = [triage._words(t.text) for t in items]
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if triage._edge(items[i], items[j], words[i], words[j], threshold):
                parent[find(j)] = find(i)
    groups = {}
    for i in range(len(items)):
        groups.setdefault(find(i), []).append(items[i].id)
    return sorted(sorted(g) for g in groups.values())


def _groups(items):
    out = {}
    for t in items:
        out.setdefault(t.group, []).append(t.id)
    return sorted(sorted(g) for g in out.values())


@pytest.mark.parametrize("seed", range(6))
def test_indexed_matching_gives_the_same_groups_as_every_pair(seed):
    rnd = random.Random(seed)
    for _ in range(40):
        voc = rnd.sample(VOCAB, rnd.randint(5, len(VOCAB)))
        reqs = [Request(id=f"r{i}", text=" ".join(rnd.choice(voc) for _ in range(rnd.randint(0, 14))) or "ok",
                        customer=f"c{rnd.randint(1, 9)}") for i in range(rnd.randint(2, 90))]
        thr = rnd.choice([0.05, 0.2, 0.3, 0.45, 0.6, 0.9, 1.0])
        items = [triage_one(r, R) for r in reqs]
        ref = _pairwise(copy.deepcopy(items), thr)
        group_same_asks(items, thr)
        assert _groups(items) == ref


def test_big_group_lists_the_first_ids_and_counts_the_rest():
    reqs = [Request(id=f"r{i}", text="Please add export to Excel for the weekly cost report",
                    customer=f"c{i}") for i in range(300)]
    items = triage_all(reqs, R)
    t = next(x for x in items if x.id == "r5")
    assert t.group == "r0" and t.group_size == 300 and t.demand == 300
    assert len(t.same_as) == triage.SAME_AS_SHOWN and "r5" not in t.same_as
    assert t.same_as_more == 299 - triage.SAME_AS_SHOWN
    assert summary(items)["unique_asks"] == 1
    assert "and 249 more" in report.same_text(t)


def test_small_group_is_unchanged():
    reqs = [Request(id="a", text="Export to Excel for the cost report please"),
            Request(id="b", text="Please add export to Excel for the cost report"),
            Request(id="c", text="Dark mode for the dashboard")]
    items = {t.id: t for t in triage_all(reqs, R)}
    assert items["a"].same_as == ["b"] and items["b"].same_as == ["a"]
    assert items["a"].same_as_more == 0 and items["c"].same_as == [] and items["c"].group_size == 1


def test_ten_thousand_requests_finish_quickly():
    rnd = random.Random(1)
    topics = ["export to excel", "sso login", "slow dashboard", "dark mode", "api rate limit", "gst invoice",
              "slack alerts", "jira sync", "pii masking", "audit pdf"]
    reqs = [Request(id=f"r{i}", text=f"please add {rnd.choice(topics)} for team {rnd.randint(1, 500)} "
                                     f"{rnd.choice(topics)}", customer=f"c{rnd.randint(1, 900)}")
            for i in range(10_000)]
    t0 = time.monotonic()
    items = triage_all(reqs, R)
    assert time.monotonic() - t0 < 120  # the every-pair version took several minutes and gigabytes here
    assert all(len(t.same_as) <= triage.SAME_AS_SHOWN for t in items)


def test_jsonl_past_the_old_20_mb_limit_is_read(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "MAX_FILE_BYTES", 1000)  # stands in for 20 MB
    p = tmp_path / "big.jsonl"
    p.write_text("".join(json.dumps({"id": f"q{i}", "text": f"Airflow retry number {i} failed"}) + "\n"
                         for i in range(200)), encoding="utf-8")
    reqs = intake.load(str(p))
    assert len(reqs) == 200 and reqs[-1].line == 200


def test_big_json_says_to_use_jsonl(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "MAX_FILE_BYTES", 100)
    p = tmp_path / "big.json"
    p.write_text(json.dumps([{"text": "x" * 50}, {"text": "y" * 50}]), encoding="utf-8")
    with pytest.raises(IntakeError, match="JSONL"):
        intake.load(str(p))


def test_stream_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "MAX_STREAM_BYTES", 10)
    p = tmp_path / "r.csv"
    p.write_text("text\nAirflow DAG failed again today\n", encoding="utf-8")
    with pytest.raises(IntakeError, match="2 GB"):
        intake.load(str(p))


def test_csv_report_has_group_columns(tmp_path):
    reqs = [Request(id="a", text="Export to Excel for the cost report please"),
            Request(id="b", text="Please add export to Excel for the cost report")]
    items = triage_all(reqs, R)
    report.write_csv(str(tmp_path / "t.csv"), items)
    head = (tmp_path / "t.csv").read_text(encoding="utf-8").splitlines()[0]
    assert head.endswith("group,group_size")
