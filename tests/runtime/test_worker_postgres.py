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
        assert len(outcomes) == 60
        assert conn.execute("SELECT count(*) AS n FROM messages WHERE folder='inbox' AND NOT is_read").fetchone()["n"] == 0
        sent = conn.execute("SELECT count(*) AS n FROM messages WHERE folder='sentitems'").fetchone()["n"]
        assert sent == sum(o.sent_id is not None for o in outcomes)
        orphans = conn.execute(
            """SELECT count(*) AS n FROM action_log d WHERE d.kind = 'done'
               AND NOT EXISTS (SELECT 1 FROM action_log i WHERE i.log_id = d.intent_id AND i.kind = 'intent')"""
        ).fetchone()["n"]
        assert orphans == 0
        assert worker.run_once() == []  # nothing left to do
