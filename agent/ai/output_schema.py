"""JSON schema for Claude's answer, enforced with structured outputs (output_config.format).

Claude Opus 5.5 rejects forced tool calls, so structured outputs replace the forced tool call
the handoff doc mentioned; the guarantee is the same: every answer matches this schema.
"""
from contracts.enums import Action, Intent


def _nullable(type_name: str) -> dict:
    return {"anyOf": [{"type": type_name}, {"type": "null"}]}


CLAUDE_OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["load_id", "mc_number", "rate_usd", "intent", "evidence", "action", "our_rate_usd"],
    "properties": {
        "load_id": _nullable("string"),
        "mc_number": _nullable("string"),
        "rate_usd": _nullable("number"),
        "intent": {"type": "string", "enum": [i.value for i in Intent]},
        "evidence": {
            "type": "object",
            "additionalProperties": False,
            "required": ["mc_number", "rate"],
            "properties": {"mc_number": _nullable("string"), "rate": _nullable("string")},
        },
        "action": {"type": "string", "enum": [a.value for a in Action]},
        # The rate we would offer. Only for send_rate; null for every other action.
        "our_rate_usd": _nullable("number"),
    },
}
