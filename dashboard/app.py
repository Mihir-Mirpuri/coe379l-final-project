"""Read-only dashboard for reps: two lists.

    python -m dashboard.app            # http://localhost:8000
    DATABASE_URL=... python -m dashboard.app --port 8080

1. Rates received: threads in rate_received, grouped by load, lowest rate first.
2. Needs a rep: threads in hand_to_rep, plus triage emails that have no thread, with the reason.

It only runs SELECT queries; the worker (Half B) is the one writer of these tables. Unrelated
emails are not shown here; they are only in action_log.
"""
from __future__ import annotations

import argparse
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agent.adapters.db import connect

RATES_SQL = """
SELECT t.load_id, l.origin || ' to ' || l.destination AS lane, c.name AS carrier, t.mc_number,
       t.latest_rate AS rate
FROM email_threads t
JOIN loads l USING (load_id)
JOIN carriers c USING (mc_number)
WHERE t.state = 'rate_received'
ORDER BY t.load_id, t.latest_rate ASC NULLS LAST, t.mc_number
"""

# For each hand_to_rep thread: the log row that put it there, and the subject of the email
# that row was about (or, for a timeout, the latest email on the thread).
REP_THREADS_SQL = """
SELECT t.load_id, c.name AS carrier, t.mc_number,
       COALESCE(e.subject, last_email.subject) AS subject,
       a.kind, a.rule, a.proposed_action, a.created_at
FROM email_threads t
JOIN carriers c USING (mc_number)
LEFT JOIN LATERAL (
    SELECT * FROM action_log a
    WHERE a.thread_id = t.thread_id AND a.state_after = 'hand_to_rep' AND a.kind <> 'intent'
      AND a.state_before IS DISTINCT FROM 'hand_to_rep'  -- the row that moved it, not later denials
    ORDER BY a.log_id DESC LIMIT 1
) a ON true
LEFT JOIN emails e ON e.email_id = a.email_id
LEFT JOIN LATERAL (
    SELECT subject FROM emails WHERE thread_id = t.thread_id ORDER BY received_at DESC LIMIT 1
) last_email ON true
WHERE t.state = 'hand_to_rep'
ORDER BY a.created_at, t.thread_id
"""

# Emails with no real load or carrier: logged as triage, no thread.
TRIAGE_SQL = """
SELECT e.subject, e.sender, a.proposed_action, a.created_at
FROM action_log a JOIN emails e ON e.email_id = a.email_id
WHERE a.kind = 'triage'
ORDER BY a.log_id
"""

STYLE = """
body{font:14px/1.45 system-ui,sans-serif;margin:24px;color:#1f2328}
h1{font-size:20px}h2{font-size:16px;margin-top:28px}
table{border-collapse:collapse;width:100%}th,td{padding:4px 8px;border-bottom:1px solid #d0d7de;text-align:left}
th{background:#f6f8fa}td.num{text-align:right;font-variant-numeric:tabular-nums}
tr.group td{background:#f6f8fa;font-weight:600}
"""


def reason(kind, rule, proposed_action) -> str:
    """Why a thread is waiting for a rep, from the log row that sent it there."""
    if kind == "denied":
        return f"Gate denied {proposed_action} (rule {rule})" if rule else f"Gate denied {proposed_action}"
    if kind == "timeout":
        return "Timed out waiting for our reply"
    if kind == "recovery":
        return f"Interrupted while carrying out {proposed_action}; not resent"
    if kind == "done":
        return "Claude proposed hand_to_rep (or a pre-gate check changed the action to it)"
    return "Handed to a rep"


def _rows(header: list[str], rows: list[list], numeric: set[int] = frozenset()) -> str:
    head = "".join(f"<th>{html.escape(h)}</th>" for h in header)
    body = []
    for r in rows:
        if len(r) == 1:  # a group heading
            body.append(f'<tr class="group"><td colspan="{len(header)}">{html.escape(str(r[0]))}</td></tr>')
            continue
        cells = "".join(
            f'<td{" class=num" if i in numeric else ""}>{html.escape("" if v is None else str(v))}</td>'
            for i, v in enumerate(r))
        body.append(f"<tr>{cells}</tr>")
    return f"<table><tr>{head}</tr>{''.join(body)}</table>"


def rates_received(conn) -> list[dict]:
    return conn.execute(RATES_SQL).fetchall()


def needs_a_rep(conn) -> list[dict]:
    """Threads in hand_to_rep, then triage emails with no thread. One dict per row."""
    out = []
    for r in conn.execute(REP_THREADS_SQL).fetchall():
        out.append({"load_id": r["load_id"], "carrier": r["carrier"], "mc_number": r["mc_number"],
                    "subject": r["subject"], "why": reason(r["kind"], r["rule"], r["proposed_action"])})
    for r in conn.execute(TRIAGE_SQL).fetchall():
        out.append({"load_id": None, "carrier": r["sender"], "mc_number": None, "subject": r["subject"],
                    "why": f"No known load or carrier (proposed {r['proposed_action']})"})
    return out


def render(conn) -> str:
    rates, rep = rates_received(conn), needs_a_rep(conn)

    rate_rows, current = [], None
    for r in rates:
        if r["load_id"] != current:
            current = r["load_id"]
            rate_rows.append([f"{r['load_id']}: {r['lane']}"])
        rate = f"${r['rate']:,.2f}" if r["rate"] is not None else ""
        rate_rows.append([r["load_id"], r["lane"], r["carrier"], r["mc_number"], rate])
    rates_html = (_rows(["Load", "Lane", "Carrier", "MC", "Rate"], rate_rows, numeric={4})
                  if rates else "<p>No rates received yet.</p>")

    rep_rows = [[r["load_id"] or "-", r["carrier"], r["mc_number"] or "-", r["subject"], r["why"]] for r in rep]
    rep_html = (_rows(["Load", "Carrier", "MC", "Email subject", "Why it is here"], rep_rows)
                if rep else "<p>Nothing needs a rep.</p>")

    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Carrier email triage</title>"
        f"<meta http-equiv='refresh' content='10'><style>{STYLE}</style></head><body>"
        f"<h1>Carrier email triage</h1>"
        f"<h2>Rates received</h2>{rates_html}"
        f"<h2>Needs a rep</h2>{rep_html}"
        "</body></html>"
    )


class Handler(BaseHTTPRequestHandler):
    url: str | None = None

    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            self.send_error(404)
            return
        try:
            with connect(self.url) as conn:
                page = render(conn).encode()
            self.send_response(200)
        except Exception as e:  # show the database error instead of a blank page
            page = f"<p>Database error: {html.escape(str(e))}</p>".encode()
            self.send_response(500)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="Read-only triage dashboard")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--database-url")
    args = ap.parse_args(argv)
    Handler.url = args.database_url
    print(f"Dashboard on http://localhost:{args.port}")
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
