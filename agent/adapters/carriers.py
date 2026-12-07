"""CarrierAdapter over the mock FMCSA `carriers` table."""
from __future__ import annotations

from typing import Optional

import psycopg

from agent.adapters.files import carrier_from_dict
from contracts.models import Carrier


class PostgresCarriers:
    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def get(self, mc_number: str) -> Optional[Carrier]:
        row = self.conn.execute("SELECT * FROM carriers WHERE mc_number = %s", (mc_number,)).fetchone()
        return carrier_from_dict(row) if row else None
