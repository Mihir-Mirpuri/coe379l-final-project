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
    return SimpleNamespace(messages=messages), messages


def _answer(**over):
    a = {"load_id": "LD-8842", "mc_number": "948210", "rate_usd": None, "intent": "wants_details",
         "our_rate_usd": None, "evidence": {"mc_number": "MC 948210", "rate": None},
         "action": "send_details"}
    a.update(over)
    return a


def test_good_answer(loads, carriers, emails):
    client, messages = _client(reply=_answer())
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert p.action == Action.SEND_DETAILS and p.check_failures == []
    call = messages.calls[0]
    assert call["model"] == "claude-haiku-5-5"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert "fallbacks" not in call
    assert "<email>" in call["messages"][0]["content"]


def test_mc_and_load_are_normalized(loads, carriers, emails):
    client, _ = _client(reply=_answer(load_id="ld 8842", mc_number="MC# 948-210"))
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert (p.load_id, p.mc_number) == ("LD-8842", "948210")


def test_prompt_gives_claude_the_rates_and_all_seven_actions(loads, carriers, emails):
    client, messages = _client(reply=_answer())
    Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    call = messages.calls[0]
    sent = json.dumps(call["system"]) + call["messages"][0]["content"]
    for action in Action:
        assert action.value in sent
    assert "target_rate" in sent and "max_rate" in sent
    assert "our_rate_usd" in call["output_config"]["format"]["schema"]["required"]


def test_our_rate_is_kept_for_send_rate_and_not_clamped(loads, carriers, emails):
    # LD-8842 has max_rate 2400; an offer above it passes through for the gate (R7) to deny.
    client, _ = _client(reply=_answer(action="send_rate", intent="asks_our_rate", our_rate_usd=9999))
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert (p.action, p.our_rate_usd, p.check_failures) == (Action.SEND_RATE, 9999, [])


def test_send_rate_without_our_rate_goes_to_rep(loads, carriers, emails):
    client, _ = _client(reply=_answer(action="send_rate", intent="asks_our_rate", our_rate_usd=None))
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert p.action == Action.HAND_TO_REP and p.check_failures == ["our_rate_missing"]


def test_our_rate_is_dropped_for_other_actions(loads, carriers, emails):
    client, _ = _client(reply=_answer(our_rate_usd=2150))
    p = Extractor(loads, carriers, client=client).extract(emails["e001"], loads.list_open())
    assert p.action == Action.SEND_DETAILS and p.our_rate_usd is None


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
