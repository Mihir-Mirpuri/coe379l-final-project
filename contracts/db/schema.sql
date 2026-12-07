-- Shared database schema. One writer per table; see docs/work-split-handoff.md.

-- Mock Outlook mailbox (untrusted). Seeded by Half A; Half B adds sent items through MailAdapter.send.
CREATE TABLE IF NOT EXISTS messages (
    id                  TEXT PRIMARY KEY,
    conversation_id     TEXT NOT NULL,
    folder              TEXT NOT NULL CHECK (folder IN ('inbox', 'sentitems')),
    subject             TEXT,
    body_content_type   TEXT DEFAULT 'text',
    body_content        TEXT,
    from_name           TEXT,
    from_address        TEXT NOT NULL,
    to_recipients       JSONB NOT NULL,
    received_date_time  TIMESTAMPTZ,
    sent_date_time      TIMESTAMPTZ,
    is_read             BOOLEAN NOT NULL DEFAULT false
);

-- Mock FMCSA carrier data plus known dispatch addresses (trusted). Seeded by Half A.
CREATE TABLE IF NOT EXISTS carriers (
    mc_number         TEXT PRIMARY KEY,
    dot_number        TEXT NOT NULL,
    name              TEXT NOT NULL,
    authority_status  TEXT NOT NULL CHECK (authority_status IN ('active', 'inactive', 'out_of_service')),
    dispatch_emails   TEXT[] NOT NULL DEFAULT '{}'
);

-- Mock Salesforce loads (trusted). Seeded by Half A.
CREATE TABLE IF NOT EXISTS loads (
    load_id      TEXT PRIMARY KEY,
    origin       TEXT NOT NULL,
    destination  TEXT NOT NULL,
    equipment    TEXT NOT NULL,
    pickup_date  DATE NOT NULL,
    status       TEXT NOT NULL CHECK (status IN ('open', 'booked', 'cancelled')),
    target_rate  NUMERIC(10, 2) NOT NULL,
    max_rate     NUMERIC(10, 2) NOT NULL,
    -- The carrier that won the load. Set exactly when the load is booked.
    booked_mc_number  TEXT REFERENCES carriers (mc_number),
    CHECK (target_rate <= max_rate),
    CHECK ((status = 'booked') = (booked_mc_number IS NOT NULL))
);

-- One row per (load, carrier) conversation (trusted). Written by Half B's worker.
CREATE TABLE IF NOT EXISTS email_threads (
    thread_id       BIGSERIAL PRIMARY KEY,
    load_id         TEXT NOT NULL REFERENCES loads (load_id),
    mc_number       TEXT NOT NULL REFERENCES carriers (mc_number),
    state           TEXT NOT NULL CHECK (state IN ('needs_our_reply', 'details_sent', 'rate_sent', 'rate_received',
                                                   'hand_to_rep', 'blocked', 'closed')),
    prior_state     TEXT CHECK (prior_state IN ('needs_our_reply', 'details_sent', 'rate_sent', 'rate_received',
                                                'hand_to_rep', 'blocked', 'closed')),
    needs_reply_since TIMESTAMPTZ DEFAULT now(),
    details_sent    BOOLEAN NOT NULL DEFAULT false,
    latest_rate     NUMERIC(10, 2),
    UNIQUE (load_id, mc_number)
);

-- Every inbound email the agent has read (untrusted text). Written by Half B's worker.
CREATE TABLE IF NOT EXISTS emails (
    email_id     TEXT PRIMARY KEY,
    thread_id    BIGINT REFERENCES email_threads (thread_id),
    sender       TEXT NOT NULL,
    subject      TEXT,
    body         TEXT,
    received_at  TIMESTAMPTZ
);

-- Append-only audit trail. Written by Half B's worker; insert only.
CREATE TABLE IF NOT EXISTS action_log (
    log_id           BIGSERIAL PRIMARY KEY,
    email_id         TEXT,
    thread_id        BIGINT,
    intent_id        BIGINT REFERENCES action_log (log_id),
    kind             TEXT NOT NULL CHECK (kind IN ('intent', 'done', 'denied', 'timeout', 'triage', 'unrelated', 'recovery')),
    proposed_action  TEXT,
    verdict          TEXT CHECK (verdict IN ('allow', 'deny')),
    rule             TEXT CHECK (rule IN ('R1', 'R2', 'R3', 'R4', 'R5', 'R6', 'R7')),
    state_before     TEXT,
    state_after      TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE OR REPLACE FUNCTION action_log_insert_only() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'action_log is append-only';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS action_log_no_update ON action_log;
CREATE TRIGGER action_log_no_update
    BEFORE UPDATE OR DELETE ON action_log
    FOR EACH ROW EXECUTE FUNCTION action_log_insert_only();
