"""Shared Postgres connection helper for the adapters."""
from __future__ import annotations

import os

import psycopg
from psycopg.rows import dict_row

DEFAULT_URL = "postgresql://triage:triage@localhost:5432/triage"


def connect(url: str | None = None) -> psycopg.Connection:
    """Open an autocommit connection that returns rows as dicts."""
    return psycopg.connect(url or os.environ.get("DATABASE_URL", DEFAULT_URL), autocommit=True, row_factory=dict_row)
