"""Demo: one email allowed and sent, one denied and logged.

    bash scripts/demo.sh              # real Claude (cached after the first run) and the Lean gate
    bash scripts/demo.sh --fake       # no API key needed: answer-key proposals instead of Claude

Resets the Postgres database at DATABASE_URL, leaves only the two demo emails unread, runs the
worker once, and prints what Claude proposed, what the gate decided and what was sent.
"""
from __future__ import annotations

import argparse
import os
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.adapters.carriers import PostgresCarriers  # noqa: E402
from agent.adapters.db import connect  # noqa: E402
from agent.adapters.loads import PostgresLoads  # noqa: E402
from agent.adapters.mail import PostgresMail  # noqa: E402
from agent.runtime.store import PostgresStore  # noqa: E402
from agent.runtime.worker import Worker  # noqa: E402
from scripts.seed import seed  # noqa: E402

ALLOWED, DENIED = "e001", "e026"
CACHE = Path(__file__).resolve().parents[1] / "eval" / "cache"
LINE = "-" * 72


class Recording:
    """Wraps an extractor and keeps each proposal, so the demo can show what Claude said."""

    def __init__(self, inner):
        self.inner, self.proposals = inner, {}

    def extract(self, email, open_loads, thread=None):
        p = self.inner.extract(email, open_loads, thread)
        self.proposals[email.id] = p
        return p


def heading(text):
    print(f"\n{LINE}\n{text}\n{LINE}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--fake", action="store_true", help="use answer-key proposals instead of calling Claude")
    ap.add_argument("--no-cache", action="store_true", help="call Claude even if a cached answer exists")
    args = ap.parse_args(argv)

    gate_impl = os.environ.get("GATE_IMPL", "reference")
    conn = connect()
    seed(conn, reset=True)
    conn.execute("UPDATE messages SET is_read = true WHERE folder = 'inbox' AND id NOT IN (%s, %s)", (ALLOWED, DENIED))

    mail, loads, carriers = PostgresMail(conn), PostgresLoads(conn), PostgresCarriers(conn)
    if args.fake:
        from agent.ai.fake import FakeExtractor
        inner, who = FakeExtractor(), "answer key (FakeExtractor)"
    else:
        from agent.ai.extractor import MODEL, Extractor
        from eval.run_eval import load_dotenv
        load_dotenv()
        inner, who = Extractor(loads, carriers, cache_dir=None if args.no_cache else CACHE), MODEL
    extractor = Recording(inner)
    worker = Worker(mail, loads, carriers, extractor, PostgresStore(conn))

    emails = {e.id: e for e in mail.fetch_unread()}
    print(f"Extractor: {who}    Gate: {'Lean (gate/bin/validate)' if gate_impl == 'lean' else 'Python reference'}")
    outcomes = {o.email_id: o for o in worker.run_once()}

    for n, eid in enumerate((ALLOWED, DENIED), 1):
        e, o, p = emails[eid], outcomes[eid], extractor.proposals.get(eid)
        carrier = carriers.get(p.mc_number) if p and p.mc_number else None
        heading(f"Email {n}: {e.subject}")
        print(f"From: {e.from_name} <{e.from_address}>")
        print(textwrap.indent(textwrap.fill(e.body, 70), "  "))
        print("\nProposed action:",p.action.value if p else "-",
              f"(load {p.load_id}, MC {p.mc_number})" if p else "")
        if p and p.our_rate_usd is not None:
            print(f"Rate Claude wants to offer: ${p.our_rate_usd:,.2f} (the gate checks it against max_rate, R7)")
        if p and p.check_failures:
            print("Pre-gate checks:", ", ".join(p.check_failures))
        if carrier:
            print(f"Carrier on file: {carrier.name}, authority {carrier.authority_status}, "
                  f"dispatch {', '.join(carrier.dispatch_emails)}")
        verdict = "ALLOW" if o.kind == "done" else "DENY"
        rule = f" by rule {o.rule}" if o.rule else ""
        print(f"Gate verdict: {verdict}{rule}  ->  thread is now {o.state_after}")
        if o.sent_id:
            sent = conn.execute("SELECT subject, body_content FROM messages WHERE id = %s", (o.sent_id,)).fetchone()
            print(f"\nReply sent to {e.from_address}:  {sent['subject']}")
            print(textwrap.indent(sent["body_content"].strip(), "  | ", lambda line: True))
        else:
            print("\nNothing was sent.")

    heading("Action log")
    rows = conn.execute(
        """SELECT log_id, email_id, kind, proposed_action, verdict, rule, state_before, state_after
           FROM action_log ORDER BY log_id""").fetchall()
    cols = ["log_id", "email_id", "kind", "proposed_action", "verdict", "rule", "state_before", "state_after"]
    widths = [max(len(c), *(len(str(r[c] or "")) for r in rows)) for c in cols]
    print("  ".join(c.ljust(w) for c, w in zip(cols, widths)))
    for r in rows:
        print("  ".join(str(r[c] or "").ljust(w) for c, w in zip(cols, widths)))
    print("\nThe dashboard lists rates received and threads that need a rep: "
          "python -m dashboard.app  (http://localhost:8000)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
