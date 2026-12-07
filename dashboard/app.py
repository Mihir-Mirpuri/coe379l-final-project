"""Read-only dashboard over email_threads and action_log.

    python -m dashboard.app            # http://localhost:8000
    DATABASE_URL=... python -m dashboard.app --port 8080

It only runs SELECT queries; the worker (Half B) is the one writer of these tables.
"""
from __future__ import annotations

import argparse
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agent.adapters.db import connect

THREADS_SQL = """
SELECT t.thread_id, t.load_id, t.mc_number, c.name AS carrier, t.state, t.prior_state,
       t.details_sent, t.latest_rate, t.awaiting_since
FROM email_threads t LEFT JOIN carriers c USING (mc_number)
ORDER BY t.thread_id
"""
LOG_SQL = """
SELECT log_id, created_at, email_id, thread_id, kind, proposed_action, verdict, rule, state_before, state_after
FROM action_log ORDER BY log_id DESC LIMIT 100
"""
COUNTS_SQL = "SELECT state, count(*) AS n FROM email_threads GROUP BY state ORDER BY state"

STYLE = """
body{font:14px/1.45 system-ui,sans-serif;margin:24px;color:#1f2328}
h1{font-size:20px}h2{font-size:16px;margin-top:28px}
table{border-collapse:collapse;width:100%}th,td{padding:4px 8px;border-bottom:1px solid #d0d7de;text-align:left}
th{background:#f6f8fa}.deny{color:#b42318}.allow{color:#1a7f37}.pill{display:inline-block;margin-right:12px}
"""


def _table(rows: list[dict]) -> str:
    if not rows:
        return "<p>No rows yet.</p>"
    cols = list(rows[0])
    head = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
    body = []
    for r in rows:
        cells = []
        for c in cols:
            v = "" if r[c] is None else str(r[c])
            cls = f' class="{v}"' if c == "verdict" and v else ""
            cells.append(f"<td{cls}>{html.escape(v)}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f"<table><tr>{head}</tr>{''.join(body)}</table>"


def render(conn) -> str:
    counts = conn.execute(COUNTS_SQL).fetchall()
    threads = conn.execute(THREADS_SQL).fetchall()
    log = conn.execute(LOG_SQL).fetchall()
    pills = "".join(f'<span class="pill"><b>{html.escape(r["state"])}</b>: {r["n"]}</span>' for r in counts)
    return (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>Carrier email triage</title>"
        f"<meta http-equiv='refresh' content='10'><style>{STYLE}</style></head><body>"
        f"<h1>Carrier email triage</h1><p>{pills or 'No threads yet.'}</p>"
        f"<h2>Threads</h2>{_table(threads)}"
        f"<h2>Action log (latest 100)</h2>{_table(log)}"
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
