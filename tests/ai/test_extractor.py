"""Extractor tests with a fake Anthropic client: no network, no credentials."""
import json
from types import SimpleNamespace

import anthropic
import httpx2

from agent.ai.extractor import Extractor
from contracts.enums import Action


class FakeMessages:
    def __init__(self, reply=None, stop_reason="end_turn", error=None):
        self.reply, self.stop_reason, self.error = reply, stop_reason, error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        text = json.dumps(self.reply) if self.reply is not None else ""
        return SimpleNamespace(stop_reason=self.stop_reason,
                               content=[SimpleNamespace(type="text", text=text)])


def _client(**kw):
    messages = FakeMessages(**kw)
    return SimpleNamespace(beta=SimpleNamespace(messages=messages)), messages


def _answer(**over):
    a = {"load_id": "LD-8842", "mc_number": "948210", "rate_usd": None, "intent": "wants_details",
         "evidence": {"mc_number": "MC 948210", "rate": None}, "action": "send_details"}
    a.update(over)
    return a


def test_good_answer(loads, carriers, emails):
    client, messages = _client(reply=_answer())
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert p.action == Action.SEND_DETAILS and p.check_failures == []
    call = messages.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["fallbacks"] == "default"
    assert "<email>" in call["messages"][0]["content"]


def test_mc_and_load_are_normalized(loads, carriers, emails):
    client, _ = _client(reply=_answer(load_id="ld 8842", mc_number="MC# 948-210"))
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert (p.load_id, p.mc_number) == ("LD-8842", "948210")


def test_refusal_goes_to_rep(loads, carriers, emails):
    client, _ = _client(reply=None, stop_reason="refusal")
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert p.action == Action.HAND_TO_REP and p.check_failures == ["claude_refusal"]


def test_api_error_goes_to_rep(loads, carriers, emails):
    err = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com"))
    client, _ = _client(error=err)
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert p.action == Action.HAND_TO_REP and p.check_failures == ["claude_error"]


def test_hallucinated_mc_is_caught(loads, carriers, emails):
    client, _ = _client(reply=_answer(mc_number="774502", evidence={"mc_number": "MC 774502", "rate": None}))
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert p.action == Action.HAND_TO_REP and p.claude_action == Action.SEND_DETAILS
    assert "mc_not_in_email" in p.check_failures


def test_cache_avoids_second_call(loads, carriers, emails, tmp_path):
    client, messages = _client(reply=_answer())
    ex = Extractor(loads, carriers, client=client, cache_dir=tmp_path)
    ex.extract(emails["e001"], loads.list_open())
    ex.extract(emails["e001"], loads.list_open())
    assert len(messages.calls) == 1
