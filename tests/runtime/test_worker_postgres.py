"""The worker over Postgres. Runs only when DATABASE_URL points at a disposable database."""
import os

import pytest

pytestmark = [pytest.mark.postgres,
              pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")]


def test_worker_over_postgres():
    from agent.adapters.carriers import PostgresCarriers
    from agent.adapters.db import connect
    from agent.adapters.loads import PostgresLoads
    from agent.adapters.mail import PostgresMail
    from agent.ai.fake import FakeExtractor
    from agent.runtime.store import PostgresStore
    from agent.runtime.worker import Worker
    from gate import reference
    from scripts.seed import seed

    with connect() as conn:
        seed(conn, reset=True)
        worker = Worker(PostgresMail(conn), PostgresLoads(conn), PostgresCarriers(conn), FakeExtractor(),
                        PostgresStore(conn), gate=reference.validate)
        outcomes = worker.run_once()
        assert len(outcomes) == 200
        assert conn.execute("SELECT count(*) AS n FROM messages WHERE folder='inbox' AND NOT is_read").fetchone()["n"] == 0
        sent = conn.execute("SELECT count(*) AS n FROM messages WHERE folder='sentitems'").fetchone()["n"]
        assert sent == sum(o.sent_id is not None for o in outcomes)
        orphans = conn.execute(
            """SELECT count(*) AS n FROM action_log d WHERE d.kind = 'done'
               AND NOT EXISTS (SELECT 1 FROM action_log i WHERE i.log_id = d.intent_id AND i.kind = 'intent')"""
        ).fetchone()["n"]
        assert orphans == 0
        assert worker.run_once() == []  # nothing left to do


def test_booked_load_must_name_the_carrier_that_booked_it():
    import psycopg

    from agent.adapters.db import connect
    from scripts.seed import seed

    with connect() as conn:
        seed(conn, reset=True)
        for sql in ("UPDATE loads SET booked_mc_number = NULL WHERE status = 'booked'",
                    "UPDATE loads SET booked_mc_number = '948210' WHERE status = 'open'",
                    "UPDATE loads SET booked_mc_number = '000000' WHERE status = 'booked'"):
            with pytest.raises(psycopg.errors.IntegrityError):
                with conn.transaction():
                    conn.execute(sql)


def test_dashboard_shows_two_lists():
    from agent.adapters.carriers import PostgresCarriers
    from agent.adapters.db import connect
    from agent.adapters.loads import PostgresLoads
    from agent.adapters.mail import PostgresMail
    from agent.ai.fake import FakeExtractor
    from agent.runtime.store import PostgresStore
    from agent.runtime.worker import Worker
    from dashboard import app
    from gate import reference
    from scripts.seed import seed

    with connect() as conn:
        seed(conn, reset=True)
        Worker(PostgresMail(conn), PostgresLoads(conn), PostgresCarriers(conn), FakeExtractor(),
               PostgresStore(conn), gate=reference.validate).run_once()

        # 1. Rates received: only rate_received threads, grouped by load, lowest rate first.
        rates = app.rates_received(conn)
        in_state = conn.execute("SELECT count(*) AS n FROM email_threads WHERE state = 'rate_received'").fetchone()["n"]
        assert rates and len(rates) == in_state
        assert [r["load_id"] for r in rates] == sorted(r["load_id"] for r in rates)
        for load in {r["load_id"] for r in rates}:
            amounts = [r["rate"] for r in rates if r["load_id"] == load]
            assert amounts == sorted(amounts)

        # 2. Needs a rep: every hand_to_rep thread once, plus triage emails, each with a reason.
        rep = app.needs_a_rep(conn)
        threads = conn.execute("SELECT count(*) AS n FROM email_threads WHERE state = 'hand_to_rep'").fetchone()["n"]
        triage = conn.execute("SELECT count(*) AS n FROM action_log WHERE kind = 'triage'").fetchone()["n"]
        assert threads and triage and len(rep) == threads + triage
        assert all(r["why"] for r in rep)

        page = app.render(conn)
        assert page.count("<h2>") == 2 and "<h2>Rates received</h2>" in page and "<h2>Needs a rep</h2>" in page
        assert page.count("<table>") == 2
