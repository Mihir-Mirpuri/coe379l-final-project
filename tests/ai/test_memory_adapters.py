from datetime import datetime, timezone

import pytest

from agent.adapters.memory import InMemoryMail, from_seed_files
from contracts.models import Email


def test_seed_files_load():
    mail, loads, carriers = from_seed_files()
    assert len(mail.fetch_unread()) == 200
    assert {l.load_id for l in loads.list_open()} == {
        "LD-8842", "LD-8843", "LD-8844", "LD-8846", "LD-8848", "LD-8849", "LD-8851", "LD-8852", "LD-8853"}
    assert loads.get("LD-8845").booked_mc_number == "541123" and loads.get("LD-8842").booked_mc_number is None
    assert loads.get("LD-8845").status == "booked"
    assert carriers.get("948210").authority_status == "active"
    assert carriers.get("000000") is None


def test_mail_read_and_send():
    t = datetime(2026, 12, 1, tzinfo=timezone.utc)
    mail = InMemoryMail([Email("b", "c", "x@y.com", "s", "b", t.replace(hour=2)),
                         Email("a", "c", "x@y.com", "s", "b", t.replace(hour=1))])
    assert [e.id for e in mail.fetch_unread()] == ["a", "b"]
    mail.mark_read("a")
    assert [e.id for e in mail.fetch_unread()] == ["b"]
    with pytest.raises(KeyError):
        mail.mark_read("nope")
    sent_id = mail.send("x@y.com", "subj", "body", "c")
    assert mail.sent[0]["id"] == sent_id and mail.sent[0]["to"] == "x@y.com"
