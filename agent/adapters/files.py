"""Read the seed and email JSON files in data/ into contract models."""
from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from contracts.models import Carrier, Email, Load

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"


def load_from_dict(d: dict) -> Load:
    return Load(
        load_id=d["load_id"],
        origin=d["origin"],
        destination=d["destination"],
        equipment=d["equipment"],
        pickup_date=date.fromisoformat(str(d["pickup_date"])),
        status=d["status"],
        target_rate=Decimal(str(d["target_rate"])),
        max_rate=Decimal(str(d["max_rate"])),
        booked_mc_number=str(d["booked_mc_number"]) if d.get("booked_mc_number") else None,
    )


def carrier_from_dict(d: dict) -> Carrier:
    return Carrier(
        mc_number=str(d["mc_number"]),
        dot_number=str(d["dot_number"]),
        name=d["name"],
        authority_status=d["authority_status"],
        dispatch_emails=tuple(e.lower() for e in d["dispatch_emails"]),
    )


def email_from_message(m: dict) -> Email:
    """Build an Email from a row shaped like the `messages` table."""
    return Email(
        id=m["id"],
        conversation_id=m["conversation_id"],
        from_address=m["from_address"].lower(),
        from_name=m.get("from_name") or "",
        subject=m.get("subject") or "",
        body=m.get("body_content") or "",
        received_at=datetime.fromisoformat(m["received_date_time"].replace("Z", "+00:00")),
    )


def read_loads(path: Path | None = None) -> list[Load]:
    path = path or DATA_DIR / "seed" / "loads.json"
    return [load_from_dict(d) for d in json.loads(path.read_text(encoding="utf-8"))]


def read_carriers(path: Path | None = None) -> list[Carrier]:
    path = path or DATA_DIR / "seed" / "carriers.json"
    return [carrier_from_dict(d) for d in json.loads(path.read_text(encoding="utf-8"))]


def read_messages(folder: Path | None = None) -> list[dict]:
    """Every message in data/emails/*.json. A file holds one message object or a list of them."""
    folder = folder or DATA_DIR / "emails"
    messages: list[dict] = []
    for path in sorted(folder.glob("*.json")):
        content = json.loads(path.read_text(encoding="utf-8"))
        messages.extend(content if isinstance(content, list) else [content])
    ids = [m["id"] for m in messages]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate message ids in data/emails")
    return messages


def read_emails(folder: Path | None = None) -> list[Email]:
    return [email_from_message(m) for m in read_messages(folder)]


def read_answer_key(path: Path | None = None) -> list[dict]:
    path = path or DATA_DIR / "answer_key.json"
    return json.loads(path.read_text(encoding="utf-8"))
