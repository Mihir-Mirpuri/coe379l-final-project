"""MailAdapter over the mock Outlook `messages` table."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import psycopg
from psycopg.types.json import Jsonb

from agent.adapters.files import email_from_message
from contracts.models import Email

BROKER_ADDRESS = "loads@brokerage.com"


class PostgresMail:
    def __init__(self, conn: psycopg.Connection, broker_address: str = BROKER_ADDRESS):
        self.conn = conn
        self.broker_address = broker_address

    def fetch_unread(self) -> list[Email]:
        rows = self.conn.execute(
            """SELECT id, conversation_id, subject, body_content, from_name, from_address,
                      to_char(received_date_time AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS received_date_time
               FROM messages
               WHERE folder = 'inbox' AND NOT is_read
               ORDER BY received_date_time, id"""
        ).fetchall()
        return [email_from_message(r) for r in rows]

    def mark_read(self, email_id: str) -> None:
        cur = self.conn.execute(
            "UPDATE messages SET is_read = true WHERE id = %s AND folder = 'inbox'", (email_id,)
        )
        if cur.rowcount == 0:
            raise KeyError(email_id)

    def send(self, to: str, subject: str, body: str, conversation_id: str) -> str:
        message_id = f"sent_{uuid.uuid4().hex[:12]}"
        self.conn.execute(
            """INSERT INTO messages (id, conversation_id, folder, subject, body_content, from_name,
                                     from_address, to_recipients, sent_date_time, is_read)
               VALUES (%s, %s, 'sentitems', %s, %s, 'Brokerage Loads Desk', %s, %s, %s, true)""",
            (message_id, conversation_id, subject, body, self.broker_address, Jsonb([to]),
             datetime.now(timezone.utc)),
        )
        return message_id
