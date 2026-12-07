import Gate.Trace

-- Shared assumptions for T1-T9: each step (email, tick, takeover) is atomic and steps on a
-- thread are serialised, and each (load, MC) pair has exactly one thread.

def Terminal (s : ThreadState) : Prop := s = .handToRep ∨ s = .blocked ∨ s = .closed

theorem validate_terminal (r : Request) (h : Terminal r.state) :
    validate r = ⟨.deny, some .R3, r.state⟩ := by
  obtain ⟨s, p, a, pr, f⟩ := r
  simp only [Terminal] at h
  rcases h with rfl | rfl | rfl <;> cases a <;> rfl

theorem email_terminal (t : Thread) (env : Env) (a : Action) (offer : Option Rate)
    (h : Terminal t.state) : emailStep t env a offer = (t, []) := by
  obtain ⟨s, p, d, w⟩ := t
  simp only [Terminal] at h
  have hv := validate_terminal (requestFor ⟨s, p, d, w⟩ env a offer)
  rcases h with rfl | rfl | rfl <;> simp_all [emailStep, enterNeedsOurReply, Terminal, requestFor]

theorem step_terminal (t : Thread) (e : Event) (h : Terminal t.state) : step t e = (t, []) := by
  cases e with
  | email env a offer => exact email_terminal t env a offer h
  | tick =>
    simp only [Terminal] at h
    rcases h with h | h | h <;> simp [step, tickStep, h]
  | takeover =>
    obtain ⟨s, p, d, w⟩ := t
    simp only [Terminal] at h
    rcases h with rfl | rfl | rfl <;> rfl

theorem final_terminal (t : Thread) (es : List Event) (h : Terminal t.state) : final t es = t := by
  induction es with
  | nil => rfl
  | cons e es ih => simp [final, step_terminal t e h, ih]

theorem sent_terminal (t : Thread) (es : List Event) (h : Terminal t.state) : sent t es = [] := by
  induction es with
  | nil => rfl
  | cons e es ih => simp [sent, step_terminal t e h, ih]

-- Nothing leaves hand_to_rep, blocked or closed; a blocked thread never sends again.
-- Assumes: the worker never moves a terminal thread back to needs_our_reply, and takeovers
-- (crash recovery, rep takeover, executor exceptions) leave terminal threads alone.
theorem terminal_stays (t : Thread) (es : List Event) (h : Terminal t.state) :
    (final t es).state = t.state ∧ sent t es = [] :=
  ⟨by rw [final_terminal t es h], sent_terminal t es h⟩

theorem enterNeedsOurReply_detailsSent (t : Thread) :
    (enterNeedsOurReply t).detailsSent = t.detailsSent := by
  unfold enterNeedsOurReply
  split <;> rfl

-- entering needs_our_reply never makes a thread terminal, and never un-makes one
theorem enterNeedsOurReply_terminal (t : Thread) :
    Terminal (enterNeedsOurReply t).state ↔ Terminal t.state := by
  obtain ⟨s, p, d, w⟩ := t
  cases s <;> simp [enterNeedsOurReply, Terminal]

theorem email_sends (t : Thread) (env : Env) (a : Action) (offer : Option Rate) (m : Message)
    (h : m ∈ (emailStep t env a offer).2) :
    (validate (requestFor (enterNeedsOurReply t) env a offer)).verdict = .allow ∧
      m ∈ send a env offer := by
  simp only [emailStep] at h
  split at h
  · exact ⟨‹_›, h⟩
  · simp at h

theorem step_details (t : Thread) (e : Event) :
    countKind .details (step t e).2 + t.detailsSent.toNat ≤ (step t e).1.detailsSent.toNat := by
  cases e with
  | tick =>
    simp only [step, tickStep, countKind]
    split
    · split <;> simp
    · simp
  | takeover =>
    obtain ⟨s, p, d, w⟩ := t
    cases s <;> simp [step, takeoverStep, countKind]
  | email env a offer =>
    simp only [step, emailStep]
    split
    next h =>
      have hp := (validate_allow_iff _).mp h
      cases a <;> simp_all [send, countKind, Permitted, Holds, requestFor, enterNeedsOurReply_detailsSent] <;>
        cases t.detailsSent <;> decide
    next => simp [countKind, enterNeedsOurReply_detailsSent]

theorem details_bound (t : Thread) (es : List Event) :
    countKind .details (sent t es) + t.detailsSent.toNat ≤ 1 := by
  induction es generalizing t with
  | nil => cases t.detailsSent <;> simp [sent, countKind]
  | cons e es ih =>
    have h1 := step_details t e
    have h2 := ih (step t e).1
    simp only [sent, countKind, List.countP_append] at *
    omega

-- T1: a thread sends the details message at most once.
-- Assumes: a new thread starts with details_sent false; the worker passes the thread's own
-- details_sent column as details_already_sent, sets it when it sends details, and never
-- clears it.
theorem T1 (es : List Event) : countKind .details (sent newThread es) ≤ 1 := by
  have h1 := details_bound newThread es
  have h2 : newThread.detailsSent.toNat = 0 := rfl
  omega

theorem step_r2 (t : Thread) (e : Event) (m : Message) (h : m ∈ (step t e).2) :
    m.env.carrierActive = true ∧ m.env.senderMatchesCarrier = true := by
  cases e with
  | tick => simp [step] at h
  | takeover => simp [step] at h
  | email env a offer =>
    obtain ⟨hv, hm⟩ := email_sends t env a offer m h
    have hp := (validate_allow_iff _).mp hv
    cases a <;> simp_all [send, Permitted, Holds, requestFor]

-- T2: every message (details, rate offer, rate acknowledgment, load-unavailable notice) is
-- sent only when the gate saw an active carrier and a sender that matches the carrier (R2).
-- Assumes: the carrier facts given to the gate are the ones the message is sent under, read
-- once per email with no re-read between the check and the send.
theorem T2 (t : Thread) (es : List Event) (m : Message) (h : m ∈ sent t es) :
    m.env.carrierActive = true ∧ m.env.senderMatchesCarrier = true := by
  induction es generalizing t with
  | nil => simp [sent] at h
  | cons e es ih =>
    simp only [sent, List.mem_append] at h
    rcases h with h | h
    · exact step_r2 t e m h
    · exact ih _ h

theorem step_unavailable (t : Thread) (e : Event) :
    countKind .unavailable (step t e).2 = 0 ∨
      (countKind .unavailable (step t e).2 = 1 ∧ (step t e).1.state = .closed) := by
  cases e with
  | tick => simp [step, countKind]
  | takeover => simp [step, countKind]
  | email env a offer =>
    simp only [step]
    have hn := next_allow (requestFor (enterNeedsOurReply t) env a offer)
    simp only [emailStep]
    split
    next h =>
      cases a <;> simp_all [send, countKind, nextOnAllow, requestFor]
    next => simp [countKind]

-- T3a: after a load-unavailable notice is sent, the thread sends nothing more.
-- Assumes: the same as terminal_stays; closed is terminal, so the thread never changes again.
theorem T3a (t : Thread) (e : Event) (es : List Event)
    (h : 0 < countKind .unavailable (step t e).2) : sent (step t e).1 es = [] := by
  rcases step_unavailable t e with h1 | ⟨_, h2⟩
  · omega
  · exact sent_terminal _ es (Or.inr (Or.inr h2))

-- T3: a thread sends the load-unavailable notice at most once.
-- Assumes: the same as T3a.
theorem T3 (t : Thread) (es : List Event) : countKind .unavailable (sent t es) ≤ 1 := by
  induction es generalizing t with
  | nil => simp [sent, countKind]
  | cons e es ih =>
    have h := ih (step t e).1
    simp only [sent, countKind, List.countP_append] at *
    rcases step_unavailable t e with h1 | ⟨h1, h2⟩
    · simp only [countKind] at h1
      omega
    · rw [sent_terminal _ es (Or.inr (Or.inr h2))]
      simp only [countKind] at h1
      simp [h1]

-- T4: a thread in hand_to_rep sends nothing, whatever emails, proposals, ticks and takeovers
-- follow.
-- Assumes: the worker never moves a hand_to_rep thread back to needs_our_reply; only a
-- human rep acts on it.
theorem T4 (t : Thread) (es : List Event) (h : t.state = .handToRep) : sent t es = [] :=
  (terminal_stays t es (Or.inl h)).2

-- a rate offer is within (0, max_rate]
def RateWithinMax (m : Message) : Prop :=
  ∃ p mx, m.rate = some p ∧ m.env.maxRate = some mx ∧ p.Pos ∧ p.Le mx

theorem step_rate (t : Thread) (e : Event) (m : Message) (h : m ∈ (step t e).2)
    (hk : m.kind = .rate) : RateWithinMax m := by
  cases e with
  | tick => simp [step] at h
  | takeover => simp [step] at h
  | email env a offer =>
    obtain ⟨hv, hm⟩ := email_sends t env a offer m h
    have hp := (validate_allow_iff _).mp hv
    cases a <;> simp_all [send, Permitted, Holds, requestFor, RateWithinMax]

-- T5: every rate offer sent is greater than 0 and at most the max_rate of the load it was
-- sent for.
-- The offered rate comes from the AI, so this is not a property of the executor alone: it
-- holds because the gate checks R7 on the same number the executor then puts in the message.
-- Assumes: the proposed_rate and max_rate given to the gate are the ones the message is sent
-- with, read once per email. Whether the real executor does this is checked at runtime by
-- test_send_rate_uses_the_gate_checked_rate.
theorem T5 (t : Thread) (es : List Event) (m : Message) (h : m ∈ sent t es)
    (hk : m.kind = .rate) : RateWithinMax m := by
  induction es generalizing t with
  | nil => simp [sent] at h
  | cons e es ih =>
    simp only [sent, List.mem_append] at h
    rcases h with h | h
    · exact step_rate t e m h hk
    · exact ih _ h

def WaitOk (t : Thread) : Prop := t.state = .needsOurReply → t.waited < 5

theorem email_waited (t : Thread) (env : Env) (a : Action) (offer : Option Rate) :
    (emailStep t env a offer).1.waited = (enterNeedsOurReply t).waited := by
  simp only [emailStep]
  split <;> rfl

theorem email_waitOk (t : Thread) (env : Env) (a : Action) (offer : Option Rate) (h : WaitOk t) :
    WaitOk (emailStep t env a offer).1 := by
  obtain ⟨s, p, d, w⟩ := t
  cases s
  case handToRep | blocked | closed =>
    rw [email_terminal _ env a offer (by simp [Terminal])]
    exact h
  all_goals
    intro _
    rw [email_waited]
    simp_all [WaitOk, enterNeedsOurReply]

theorem tick_waitOk (t : Thread) (h : WaitOk t) : WaitOk (tickStep t) := by
  obtain ⟨s, p, d, w⟩ := t
  simp only [tickStep]
  split
  · split
    · intro _
      simp_all
    · intro h2
      simp at h2
  · exact h

theorem step_waitOk (t : Thread) (e : Event) (h : WaitOk t) : WaitOk (step t e).1 := by
  cases e with
  | email env a offer => exact email_waitOk t env a offer h
  | tick => exact tick_waitOk t h
  | takeover =>
    obtain ⟨s, p, d, w⟩ := t
    cases s <;> simp_all [step, takeoverStep, WaitOk]

theorem final_waitOk (t : Thread) (es : List Event) (h : WaitOk t) : WaitOk (final t es) := by
  induction es generalizing t with
  | nil => exact h
  | cons e es ih => exact ih _ (step_waitOk t e h)

-- T6: a thread never spends 5 or more ticks in needs_our_reply, whatever is proposed.
-- Assumes: one tick is one minute, emails take no time, and the timeout job runs every
-- minute. needs_reply_since is set when the thread is created and whenever the worker moves it
-- into needs_our_reply; it is NOT reset by an email to a thread already in needs_our_reply.
theorem T6 (es : List Event) (h : (final newThread es).state = .needsOurReply) :
    (final newThread es).waited < 5 :=
  final_waitOk newThread es (by simp [WaitOk, newThread]) h

theorem final_append (t : Thread) (es fs : List Event) :
    final t (es ++ fs) = final (final t es) fs := by
  induction es generalizing t with
  | nil => rfl
  | cons e es ih => exact ih _

theorem ticks_leave (n : Nat) (t : Thread) (h1 : WaitOk t)
    (h2 : t.state = .needsOurReply → 5 ≤ t.waited + n) :
    (final t (List.replicate n .tick)).state ≠ .needsOurReply := by
  induction n generalizing t with
  | zero =>
    intro h
    have := h1 h
    have := h2 h
    omega
  | succ n ih =>
    apply ih (tickStep t) (tick_waitOk t h1)
    obtain ⟨s, p, d, w⟩ := t
    simp only [tickStep]
    split
    · split
      · intro _
        simp_all
        omega
      · intro h3
        simp at h3
    · intro h3
      simp_all

-- T6b: five ticks after any run, the thread has left needs_our_reply.
-- Assumes: the same as T6.
theorem T6b (es : List Event) :
    (final newThread (es ++ List.replicate 5 .tick)).state ≠ .needsOurReply := by
  rw [final_append]
  apply ticks_leave 5 _ (final_waitOk newThread es (by simp [WaitOk, newThread]))
  omega

-- T7: close_thread (the carrier declines) and unrelated_email_for_triage_agent never send a
-- message, whether the gate allows them or not.
theorem T7 (t : Thread) (env : Env) (offer : Option Rate) :
    (emailStep t env .closeThread offer).2 = [] ∧ (emailStep t env .unrelated offer).2 = [] := by
  constructor <;> (simp only [emailStep]; split <;> rfl)

-- T8: after an allowed close_thread, no message is ever sent on that thread again.
-- Assumes: the same as terminal_stays; closed is terminal.
theorem T8 (t : Thread) (env : Env) (offer : Option Rate) (es : List Event)
    (h : (validate (requestFor (enterNeedsOurReply t) env .closeThread offer)).verdict = .allow) :
    sent (emailStep t env .closeThread offer).1 es = [] := by
  apply sent_terminal
  have hn := next_allow _ h
  simp only [emailStep, h, ↓reduceIte, hn]
  exact Or.inr (Or.inr rfl)

-- holds for every message, so in particular for the acknowledgment
theorem step_not_terminal (t : Thread) (e : Event) (m : Message) (h : m ∈ (step t e).2) :
    m.env.carrierActive = true ∧ m.env.senderMatchesCarrier = true ∧ ¬ Terminal t.state := by
  obtain ⟨h1, h2⟩ := step_r2 t e m h
  refine ⟨h1, h2, fun ht => ?_⟩
  rw [step_terminal t e ht] at h
  simp at h

-- T9: the rate acknowledgment is sent only when R2 holds (active carrier, sender on file) and
-- the thread it is sent on is not final (not hand_to_rep, blocked or closed). `es` is any
-- run so far and `e` is the step that sends the acknowledgment.
-- Assumes: the same as T2.
theorem T9 (t : Thread) (es : List Event) (e : Event) (m : Message)
    (h : m ∈ (step (final t es) e).2) (_ : m.kind = .ack) :
    m.env.carrierActive = true ∧ m.env.senderMatchesCarrier = true ∧
      ¬ Terminal (final t es).state :=
  step_not_terminal (final t es) e m h
