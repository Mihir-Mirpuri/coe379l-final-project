"""Load the schema, seed loads and carriers, and the labeled inbox into Postgres.

Usage:  python scripts/seed.py [--reset]
Reads DATABASE_URL (default postgresql://triage:triage@localhost:5432/triage).
--reset drops every table first, so the database matches the files exactly.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from psycopg.types.json import Jsonb  # noqa: E402

from agent.adapters import db, files  # noqa: E402

SCHEMA = files.REPO_ROOT / "contracts" / "db" / "schema.sql"
TABLES = ["action_log", "emails", "email_threads", "messages", "carriers", "loads"]


def seed(conn, reset: bool = False) -> dict:
    if reset:
        for table in TABLES:
            conn.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    conn.execute(SCHEMA.read_text(encoding="utf-8"))

    loads = files.read_loads()
    carriers = files.read_carriers()
    messages = files.read_messages()

    with conn.transaction():
        for c in carriers:  # before loads: loads.booked_mc_number refers to carriers
            conn.execute(
                """INSERT INTO carriers VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (mc_number) DO UPDATE SET authority_status = EXCLUDED.authority_status,
                       dispatch_emails = EXCLUDED.dispatch_emails""",
                (c.mc_number, c.dot_number, c.name, c.authority_status, list(c.dispatch_emails)),
            )
        for l in loads:
            conn.execute(
                """INSERT INTO loads (load_id, origin, destination, equipment, pickup_date, status,
                                      target_rate, max_rate, booked_mc_number)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (load_id) DO UPDATE SET status = EXCLUDED.status,
                       target_rate = EXCLUDED.target_rate, max_rate = EXCLUDED.max_rate,
                       booked_mc_number = EXCLUDED.booked_mc_number""",
                (l.load_id, l.origin, l.destination, l.equipment, l.pickup_date, l.status,
                 l.target_rate, l.max_rate, l.booked_mc_number),
            )
        for m in messages:
            conn.execute(
                """INSERT INTO messages (id, conversation_id, folder, subject, body_content, from_name,
                                         from_address, to_recipients, received_date_time, is_read)
                   VALUES (%s, %s, 'inbox', %s, %s, %s, %s, %s, %s, false)
                   ON CONFLICT (id) DO NOTHING""",
                (m["id"], m["conversation_id"], m.get("subject"), m.get("body_content"), m.get("from_name"),
                 m["from_address"].lower(), Jsonb(m.get("to_recipients", ["loads@brokerage.com"])),
                 m["received_date_time"]),
            )
    return {"loads": len(loads), "carriers": len(carriers), "messages": len(messages)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reset", action="store_true", help="drop all tables before seeding")
    args = parser.parse_args()
    with db.connect() as conn:
        counts = seed(conn, reset=args.reset)
    print(f"Seeded {counts['loads']} loads, {counts['carriers']} carriers, {counts['messages']} inbox emails.")


if __name__ == "__main__":
    main()
