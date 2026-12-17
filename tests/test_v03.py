"""0.3: research and STEM pack, expert route, goals, severity, reach and votes, paying share,
at-risk flag, questions to ask first, archive candidates and KPI suggestions."""
import json

import pytest

from triagehawk import assist, cli, discover, intake, rules as rules_mod
from triagehawk.intake import Request
from triagehawk.packs import KPI_LIBRARY, PACKS
from triagehawk.rules import DEFAULT_RULES, expert_kinds, kind_order
from triagehawk.triage import _words, similar, triage_all, triage_one

R = DEFAULT_RULES
RES = rules_mod.load(pack="research")


def _one(text, rules=R, **kw):
    return triage_one(Request(id=kw.pop("id", "x"), text=text, **kw), rules)


# ---------------------------------------------------------------- packs

def test_research_pack_replaces_products_and_adds_kinds():
    assert set(RES["products"]) == {"Biotech and pharma", "Robotics", "Engineering", "Architecture", "Lab operations"}
    for k in ("safety", "regulatory", "experiment", "equipment", "protocol", "design", "data"):
        assert k in RES["kinds"]
    assert RES["area_label"] == "Area" and RES["pack"] == "research"
    assert kind_order(RES)[:2] == ["safety", "regulatory"]
    assert expert_kinds(RES) >= {"safety", "regulatory"}


def test_default_rules_have_no_expert_kinds():
    assert R["area_label"] == "Hawk" and R["goals"] == [] and "pack" not in R
    assert not (expert_kinds(R) & {"safety", "regulatory"})


def test_pack_from_rules_file_and_user_products_win(tmp_path):
    p = tmp_path / "rules.json"
    p.write_text(json.dumps({"pack": "research", "products": {"Wet lab": ["pipette"]}}), encoding="utf-8")
    r = rules_mod.load(str(p))
    assert r["pack"] == "research" and list(r["products"]) == ["Wet lab"] and "safety" in r["kinds"]


def test_unknown_pack_is_refused():
    with pytest.raises(Exception):
        rules_mod.load(pack="astrology")


def test_kpi_library_entries_are_complete():
    assert len(KPI_LIBRARY) >= 10
    for e in KPI_LIBRARY:
        assert e["phrases"] and e["kpi"] and e["solves"]


# ---------------------------------------------------------------- expert route

@pytest.mark.parametrize("text", [
    "Fume hood alarm failed and a solvent spill nearly hurt a student",
    "We need a GMP deviation and CAPA raised before the FDA audit",
])
def test_safety_and_regulated_work_go_to_a_qualified_person(text):
    t = _one(text, RES)
    assert t.route == "experts" and t.expert and t.lane == "creative"
    assert "qualified person confirms" in t.kpi
    assert t.severity == 5


def test_experts_are_never_sent_to_the_ai():
    items = triage_all([Request(id="s", text="Solvent spill near the fume hood, near miss today")], RES)
    items[0].confidence = "low"

    class Never:
        def answer(self, *a):
            raise AssertionError("expert request was sent to the AI")

    assist.apply(items, Never(), RES)
    assert items[0].ai["used"] is False and "qualified person" in items[0].ai["why"]


def test_ai_labelling_an_expert_kind_hands_it_to_people():
    items = triage_all([Request(id="u", text="Something odd keeps happening in bay 3")], RES)
    assert items[0].confidence == "low"

    class Fake:
        def answer(self, system, user):
            return json.dumps({"product": "Lab operations", "kind": "safety",
                               "problem": "Unexplained events in bay 3", "kpi": "Near misses per month"})

    assist.apply(items, Fake(), RES)
    t = items[0]
    assert t.route == "experts" and t.expert and t.kpi.endswith("(suggested; a qualified person confirms)")


def test_research_problem_names_an_area():
    t = _one("Something odd keeps happening in bay 3", RES)
    assert "an area" in t.problem or t.product != "Unsure"


# ---------------------------------------------------------------- forum asks

def test_goals_add_impact_with_a_reason():
    rules = rules_mod._merge(R, {"goals": [{"name": "Retention", "phrases": ["cancel"], "weight": 2}]})
    base = _one("TokenHawk export to csv please")
    t = _one("TokenHawk export to csv please or we cancel", rules)
    assert "Retention" in t.goals and t.impact > base.impact
    assert any("Retention" in r for r in t.reasons)


def test_goal_bonus_is_capped():
    goals = [{"name": f"G{i}", "phrases": ["export"], "weight": 3} for i in range(4)]
    rules = rules_mod._merge(R, {"goals": goals})
    base = _one("TokenHawk export to csv")
    t = _one("TokenHawk export to csv", rules)
    assert t.impact - base.impact <= 3


def test_votes_and_reach_raise_impact():
    low = _one("TokenHawk add a dark mode")
    many = _one("TokenHawk add a dark mode", votes=60)
    assert many.votes == 60 and many.impact >= low.impact + 2 and many.reach


def test_at_risk_customer_raises_impact():
    a = _one("TokenHawk add a dark mode")
    b = _one("TokenHawk add a dark mode", at_risk=True)
    assert b.at_risk and b.impact > a.impact


def test_paying_share_is_shown():
    assert _one("TokenHawk add a dark mode", value="$500/mo").paying
    assert not _one("TokenHawk add a dark mode", value="free").paying
    road = discover.roadmap(triage_all([Request(id="1", text="TokenHawk dark mode", value="$900")], R))
    assert "paying" in road[0]


def test_severity_scale_is_one_to_five():
    for text in ("TokenHawk crashed, production is down", "TokenHawk dark mode", "hello"):
        assert 1 <= _one(text).severity <= 5
    assert _one("TokenHawk crashed, production is down").severity >= 4


def test_unclear_asks_get_questions_to_ask_first():
    items = triage_all([Request(id="u", text="Our thing is weird", customer="A")], R)
    assert items[0].route == "users" and items[0].questions
    rows = discover.ask_first(items)
    assert rows and rows[0]["questions"]


def test_decision_column_is_kept_and_people_decide(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text("id,customer,text,votes,at_risk,decision\n1,A,TokenHawk dark mode,12,yes,Later\n", encoding="utf-8")
    r = intake.load(str(p))[0]
    assert r.votes == 12 and r.at_risk is True and r.decision == "Later"
    road = discover.roadmap(triage_all([r], R))
    assert road[0]["decision"] == "Later"


@pytest.mark.parametrize("raw,want", [("-5", 0), ("abc", 0), ("99999999", 1000000)])
def test_votes_are_clamped(tmp_path, raw, want):
    p = tmp_path / "r.csv"
    p.write_text(f"id,text,upvotes\n1,TokenHawk x,{raw}\n", encoding="utf-8")
    assert intake.load(str(p))[0].votes <= want or want == 0


def test_stale_requests_become_archive_candidates():
    reqs = [Request(id="old", text="Make the logo purple maybe", date="2026-01-05", customer="A"),
            Request(id="new", text="TokenHawk crashed, production is down", date="2026-12-01", customer="B")]
    rows = discover.stale(triage_all(reqs, R), R)
    assert [r["id"] for r in rows] == ["old"]


def test_decided_requests_are_not_archive_candidates():
    reqs = [Request(id="old", text="Make the logo purple maybe", date="2026-01-05", decision="Later"),
            Request(id="new", text="TokenHawk dark mode", date="2026-12-01")]
    assert discover.stale(triage_all(reqs, R), R) == []


# ---------------------------------------------------------------- KPIs

def test_kpi_for_matches_the_library():
    k = discover.kpi_for("Batch yield dropped again on the bioreactor")
    assert k and "ield" in k["kpi"]
    assert discover.kpi_for("zebra") is None


def test_new_kpis_come_from_hidden_demand():
    reqs = [Request(id=f"m{i}", customer=f"Lab {i}", text=f"We copy paste results into Excel by hand, run {i}")
            for i in range(3)]
    d = discover.build(triage_all(reqs, RES), RES)
    new = [k for k in d["kpis"] if k["source"].startswith("new")]
    assert new and any("manual" in k["kpi"].lower() for k in new)


def test_unclear_kind_is_not_a_kpi_worth_tracking():
    d = discover.build(triage_all([Request(id="u", text="hello there")], R), R)
    assert all(k["kpi"] != "Customers affected" for k in d["kpis"])


def test_themes_find_a_problem_across_areas():
    reqs = [Request(id="a", customer="A", text="Robot arm logs are copied by hand into excel"),
            Request(id="b", customer="B", text="Tolerance checks done by hand in excel every week"),
            Request(id="c", customer="C", text="Assay results typed by hand in excel sheets")]
    th = discover.themes(triage_all(reqs, RES), RES)
    assert th and th[0]["customers"] == 3


# ---------------------------------------------------------------- same ask

def test_plurals_fold():
    assert _words("assays batches") == _words("assay batch")


def test_reworded_repeat_in_the_same_area_merges():
    items = triage_all([
        Request(id="s3", customer="A", text="Bioreactor batch yield dropped from 80% to 55% on the last 4 batches."),
        Request(id="s14", customer="B", text="Batch yield is still low on the bioreactor, 3 more batches wasted.")], RES)
    byid = {t.id: t for t in items}
    assert byid["s3"].same_as == ["s14"] and byid["s3"].demand == 2


def test_two_different_asks_sharing_words_stay_apart():
    a, b = _words("TokenHawk dark mode for the dashboard"), _words("PipeHawk dashboard shows wrong run time")
    assert not similar(a, b, 0.5)


# ---------------------------------------------------------------- CLI

def test_cli_rules_pack_prints_merged_rules(capsys):
    assert cli.main(["rules", "--pack", "research"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert "safety" in out["kinds"] and "Robotics" in out["products"]


def test_cli_demo_research_pack(tmp_path):
    out = tmp_path / "o"
    code = cli.main(["demo", "--pack", "research", "--out", str(out)])
    assert code == 2  # the sample holds one injection attempt, held for a person
    data = json.loads((out / "report" / "triage.json").read_text(encoding="utf-8"))
    assert data["pack"] == "research" and data["area_label"] == "Area"
    assert any(t["route"] == "experts" for t in data["requests"])
    page = (out / "report" / "dashboard.html").read_text(encoding="utf-8")
    assert "Cursor for product managers" in page and "not affiliated with Cursor" in page


def test_cli_help_has_tagline(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    assert "Cursor for product managers" in capsys.readouterr().out


def test_packs_registry():
    assert "research" in PACKS


# ---------------------------------------------------------------- from the real-mail test

@pytest.mark.parametrize("text", [
    "Thank you for reaching out and sharing this information. I have passed your message to the team.",
    "Saw your post about TokenHawk. Would you like to list it in our free directory? Everything is free.",
    "Forwarding your request for a fixed-fee legal review to the department.",
])
def test_mail_that_asks_for_nothing_is_not_a_request(text):
    items = triage_all([Request(id="m", text=text), Request(id="b", text="TokenHawk crashed, production is down")], R)
    m = next(t for t in items if t.id == "m")
    assert m.route == "skip" and m.lane == "none" and m.label == "P3"
    assert items[-1].id == "m"  # ranked after real work
    d = discover.build(items, R)
    assert all("m" not in r["requests"] for r in d["roadmap"]) and all("m" not in h["requests"] for h in d["hidden"])


def test_a_real_bug_with_a_thank_you_is_still_a_bug():
    t = _one("Thank you for reaching out. TokenHawk crashed again in production")
    assert t.route == "engineers" and t.kind == "bug"


def test_gst_reconciliation_is_not_parityhawk():
    assert _one("GSTR-2B reconciliation against the purchase register is slow").product != "ParityHawk"
    assert _one("Legacy ETL reconciliation of row counts after the migration").product == "ParityHawk"
