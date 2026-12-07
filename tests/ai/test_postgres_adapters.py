"""Runs only when DATABASE_URL points at a disposable Postgres (for example docker compose up)."""
import os

import pytest

pytestmark = [pytest.mark.postgres,
              pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]


@pytest.fixture()
def conn():
    from agent.adapters.db import connect
    from scripts.seed import seed
    with connect() as c:
        seed(c, reset=True)
        yield c


def test_postgres_adapters(conn):
    from agent.adapters.carriers import PostgresCarriers
    from agent.adapters.loads import PostgresLoads
    from agent.adapters.mail import PostgresMail

    mail, loads, carriers = PostgresMail(conn), PostgresLoads(conn), PostgresCarriers(conn)
    unread = mail.fetch_unread()
    assert len(unread) == 200
    mail.mark_read(unread[0].id)
    assert len(mail.fetch_unread()) == 199
    mail.send("dispatch@apexfreightllc.com", "s", "b", unread[0].conversation_id)
    assert loads.get("LD-8845").status == "booked"
    assert len(loads.list_open()) == 9
    assert loads.get("LD-8845").booked_mc_number == "541123"
    assert "dispatch@apexfreightllc.com" in carriers.get("948210").dispatch_emails


def test_action_log_is_append_only(conn):
    import psycopg
    conn.execute("INSERT INTO action_log (kind) VALUES ('triage')")
    with pytest.raises(psycopg.Error):
        conn.execute("DELETE FROM action_log")
