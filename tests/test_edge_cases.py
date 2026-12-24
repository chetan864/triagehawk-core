"""One test per edge case found by Jhon Doe, our AI test agent (Dec 2026). All names and numbers are made up."""
import json

import pytest

from triagehawk import ask, cli, guard, intake, rules
from triagehawk.triage import triage_all


def ranked(texts):
    reqs = intake.parse(json.dumps([{"id": f"a{i}", "text": t} for i, t in enumerate(texts)]), "json")
    return triage_all(reqs, rules.load())


GOOD = ["no bug here just checking", "Nothing is broken", "Does not crash any more"]
BAD = ["We cannot log in since Monday", "App hangs for all our users", "Data loss after sync", "I could not export the report today"]


def test_praise_never_ranks_above_an_outage():
    items = ranked(GOOD + ["The crash is fixed now. Please add SSO."] + BAD)
    by = {t.text: t for t in items}
    assert all(by[t].kind == "bug" and by[t].label in ("P1", "P2") for t in BAD)
    assert all(by[t].route == "skip" for t in GOOD) and by["The crash is fixed now. Please add SSO."].kind == "feature"
    assert max(by[t].rank for t in BAD) < min(by[t].rank for t in GOOD)


@pytest.mark.parametrize("text", ["The export crashes every day", "It is not fixed: the export still fails", "Please get this crash fixed", "The report is not working",
                                  "No reply yet, and the import crashed again", "I am not sure why the export fails"])
def test_real_faults_still_count(text):
    assert ranked([text])[0].kind == "bug"


def run(tmp_path, data, name="r.csv", *extra):
    p = tmp_path / name
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    return cli.main(["run", str(p), "--out", str(tmp_path / "o"), *extra])


def everything(tmp_path):
    return "\n".join(f.read_text(encoding="utf-8") for f in (tmp_path / "o").rglob("*") if f.is_file())


@pytest.mark.parametrize("extra", [[], ["--show-pii"]])
def test_names_and_passwords_stay_out_of_reports(tmp_path, extra):
    rows = ["customer,text", "Asha Rao,Asha Rao called: export crashes for asha  rao", "B,Crash for patient Ravi Kumar MRN 12345678", "C,password: Hunter2 crash",
            "D,crash with token=ghp_abcdefghijklmnopqrstuvwx", "E,crash at postgres://u:pw/x9@h/db"]
    run(tmp_path, "\n".join(rows), "r.csv", *extra)
    text = everything(tmp_path)
    assert not any(s in text for s in ("Hunter2", "ghp_abc", "pw/x9"))
    assert extra or not any(s in text for s in ("Asha Rao", "asha  rao", "Ravi Kumar"))


def test_ordinary_words_are_not_secrets():
    for t in ("I forgot my password, please reset it", "Our token cost is too high", "The secret to good reports is speed", "patient Portal login fails"):
        assert guard.mask_pii(t)[0] == t


@pytest.mark.parametrize("enc", ["cp1252", "utf-16", "utf-8-sig"])
def test_files_saved_by_excel(tmp_path, enc):
    assert run(tmp_path, "id\ttext\n1\tCafé export crashes\n".encode(enc)) == 0
    assert intake.load(str(tmp_path / "r.csv"))[0].text == "Café export crashes"


def test_half_an_emoji(tmp_path):
    assert run(tmp_path, '[{"text": "export crash \\ud800"}, {"text": "other crash"}]', "r.json") == 0


@pytest.mark.parametrize("text,says", [('{"prducts": {}}', "did you mean products"), ('{"p1_score": "x"}', ""), ('{"kinds": 5}', "kinds must be"), ("[" * 100000, "not valid JSON")])
def test_mistakes_in_rules(tmp_path, capsys, text, says):
    r = tmp_path / "rules.json"
    r.write_text(text)
    code = run(tmp_path, "text\nexport crash\n", "r.csv", "--rules", str(r))
    err = capsys.readouterr().err
    assert says in err and "Traceback" not in err and (code == 4 or "ignored" in err)


def test_out_that_is_a_file(tmp_path, capsys):
    (tmp_path / "o").write_text("x")
    assert run(tmp_path, "text\nexport crash\n") == 4 and "Traceback" not in capsys.readouterr().err


def test_ask_about_a_request_whose_id_is_a_number(tmp_path):
    run(tmp_path, "id,text\n1,export crash\n2,login crash\n")
    d = ask.load(str(tmp_path / "o"))
    assert ask.answer(d, "1")["key"] == "1" and ask.answer(d, "what are the top 2 asks to build next?")["kind"] == "intent"
