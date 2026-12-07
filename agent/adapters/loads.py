"""LoadAdapter over the mock Salesforce `loads` table."""
from __future__ import annotations

from typing import Optional

import psycopg

from agent.adapters.files import load_from_dict
from contracts.models import Load


class PostgresLoads:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def get(self, load_id: str) -> Optional[Load]:
        row = self.conn.execute("SELECT * FROM loads WHERE load_id = %s", (load_id,)).fetchone()
        return load_from_dict(row) if row else None

    def list_open(self) -> list[Load]:
        rows = self.conn.execute("SELECT * FROM loads WHERE status = 'open' ORDER BY load_id").fetchall()
        return [load_from_dict(r) for r in rows]
