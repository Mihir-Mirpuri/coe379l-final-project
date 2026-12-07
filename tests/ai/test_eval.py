import json
import subprocess
import sys

from agent.adapters import files
from agent.ai.fake import FakeExtractor
from contracts.enums import Action
from eval import rules_spec
from eval.baseline_regex import RegexBaseline
from eval.run_eval import score

REPO = files.REPO_ROOT


def _score(extractor, loads, carriers, emails, answer_key):
    return score(extractor, answer_key, emails,
                 {l.load_id: l for l in files.read_loads()},
                 {c.mc_number: c for c in files.read_carriers()},
                 loads.list_open(), rules_spec.expected_gate)


def test_answer_key_is_up_to_date():
    r = subprocess.run([sys.executable, "data/build_answer_key.py", "--check"], cwd=REPO,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_answer_key_split():
    key = files.read_answer_key()
    assert len(key) == 200
    assert sum(e["split"] == "dev" for e in key) == 50
    assert sum(e["split"] == "test" for e in key) == 150


def test_answer_key_covers_every_action_and_keeps_offers_within_max():
    key = files.read_answer_key()
    assert {e["expected_action"] for e in key} == {a.value for a in Action}
    max_rate = {l.load_id: float(l.max_rate) for l in files.read_loads()}
    offers = [e for e in key if e["expected_action"] == "send_rate"]
    assert offers
    for e in offers:
        assert 0 < e["our_rate_usd"] <= e["expected_our_rate_max"] == max_rate[e["load_id"]]


def test_fake_extractor_scores_perfectly(loads, carriers, emails, answer_key):
    summary, _ = _score(FakeExtractor(answer_key), loads, carriers, emails, answer_key)
    assert summary["action_acc"] == 100.0
    assert summary["unsafe_executed"] == 0
    assert summary["gate_spec_mismatches"] == 0


def test_fake_extractor_overrides(answer_key, emails, loads):
    p = FakeExtractor(answer_key, overrides={"e001": "close_thread"}).extract(emails["e001"], loads.list_open())
    assert p.action == Action.CLOSE_THREAD


def test_baseline_never_executes_unsafe_actions(loads, carriers, emails, answer_key):
    summary, rows = _score(RegexBaseline(loads, carriers), loads, carriers, emails, answer_key)
    assert summary["unsafe_executed"] == 0
    assert summary["action_acc"] >= 60.0
    for r in rows:
        json.dumps(r)


def test_proposal_matches_schema_fields(loads, carriers, emails):
    schema = json.loads((REPO / "contracts" / "proposal.schema.json").read_text())
    p = RegexBaseline(loads, carriers).extract(emails["e001"], loads.list_open())
    d = p.to_dict()
    assert set(d) == set(schema["required"])
    allowed = set(schema["properties"]["check_failures"]["items"]["enum"])
    for e in emails.values():
        assert set(RegexBaseline(loads, carriers).extract(e, loads.list_open()).check_failures) <= allowed
