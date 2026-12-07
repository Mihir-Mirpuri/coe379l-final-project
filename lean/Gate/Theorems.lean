import Gate.Trace

-- Shared assumptions for T1-T6: each step (email, tick, takeover) is atomic and steps on a
-- thread are serialised, and each (load, MC) pair has exactly one thread.

def Terminal (s : ThreadState) : Prop := s = .handToRep ∨ s = .blocked ∨ s = .closed

theorem validate_terminal (r : Request) (h : Terminal r.state) :
    validate r = ⟨.deny, some .R3, r.state⟩ := by
  obtain ⟨s, p, a, f⟩ := r
  simp only [Terminal] at h
  rcases h with rfl | rfl | rfl <;> cases a <;> rfl

theorem email_terminal (t : Thread) (env : Env) (a : Action) (h : Terminal t.state) :
    emailStep t env a = (t, []) := by
  obtain ⟨s, p, d, w⟩ := t
  simp only [Terminal] at h
  have hv := validate_terminal (requestFor ⟨s, p, d, w⟩ env a)
  rcases h with rfl | rfl | rfl <;> simp_all [emailStep, enterAwaiting, Terminal, requestFor]

theorem step_terminal (t : Thread) (e : Event) (h : Terminal t.state) : step t e = (t, []) := by
  cases e with
  | email env a => exact email_terminal t env a h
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
-- Assumes: the worker never moves a terminal thread back to awaiting_reply, and takeovers
-- (crash recovery, rep takeover, executor exceptions) leave terminal threads alone.
theorem terminal_stays (t : Thread) (es : List Event) (h : Terminal t.state) :
    (final t es).state = t.state ∧ sent t es = [] :=
  ⟨by rw [final_terminal t es h], sent_terminal t es h⟩

theorem enter_detailsSent (t : Thread) : (enterAwaiting t).detailsSent = t.detailsSent := by
  unfold enterAwaiting
  split <;> rfl

theorem email_sends (t : Thread) (env : Env) (a : Action) (m : Message)
    (h : m ∈ (emailStep t env a).2) :
    (validate (requestFor (enterAwaiting t) env a)).verdict = .allow ∧ m ∈ send a env := by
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
  | email env a =>
    simp only [step, emailStep]
    split
    next h =>
      have hp := (validate_allow_iff _).mp h
      cases a <;> simp_all [send, countKind, Permitted, Holds, requestFor, enter_detailsSent] <;>
        cases t.detailsSent <;> decide
    next => simp [countKind, enter_detailsSent]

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
  | email env a =>
    obtain ⟨hv, hm⟩ := email_sends t env a m h
    have hp := (validate_allow_iff _).mp hv
    cases a <;> simp_all [send, Permitted, Holds, requestFor]

-- T2: every message is sent only when the gate saw an active carrier and a sender that
-- matches the carrier (R2).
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

theorem step_covered (t : Thread) (e : Event) :
    countKind .covered (step t e).2 = 0 ∨
      (countKind .covered (step t e).2 = 1 ∧ (step t e).1.state = .closed) := by
  cases e with
  | tick => simp [step, countKind]
  | takeover => simp [step, countKind]
  | email env a =>
    simp only [step]
    have hn := next_allow (requestFor (enterAwaiting t) env a)
    simp only [emailStep]
    split
    next h =>
      cases a <;> simp_all [send, countKind, nextOnAllow, requestFor]
    next => simp [countKind]

-- T3a: after a covered message is sent, the thread sends nothing more.
-- Assumes: the same as terminal_stays; closed is terminal, so the thread never changes again.
theorem T3a (t : Thread) (e : Event) (es : List Event) (h : 0 < countKind .covered (step t e).2) :
    sent (step t e).1 es = [] := by
  rcases step_covered t e with h1 | ⟨_, h2⟩
  · omega
  · exact sent_terminal _ es (Or.inr (Or.inr h2))

-- T3: a thread sends the load covered notice at most once.
-- Assumes: the same as T3a.
theorem T3 (t : Thread) (es : List Event) : countKind .covered (sent t es) ≤ 1 := by
  induction es generalizing t with
  | nil => simp [sent, countKind]
  | cons e es ih =>
    have h := ih (step t e).1
    simp only [sent, countKind, List.countP_append] at *
    rcases step_covered t e with h1 | ⟨h1, h2⟩
    · simp only [countKind] at h1
      omega
    · rw [sent_terminal _ es (Or.inr (Or.inr h2))]
      simp only [countKind] at h1
      simp [h1]

-- T4: a thread in hand_to_rep sends nothing, whatever emails, proposals, ticks and takeovers
-- follow.
-- Assumes: the worker never moves a hand_to_rep thread back to awaiting_reply; only a
-- human rep acts on it.
theorem T4 (t : Thread) (es : List Event) (h : t.state = .handToRep) : sent t es = [] :=
  (terminal_stays t es (Or.inl h)).2

theorem step_rate (t : Thread) (e : Event) (m : Message) (h : m ∈ (step t e).2)
    (hk : m.kind = .rate) : m.rate = some m.env.targetRate := by
  cases e with
  | tick => simp [step] at h
  | takeover => simp [step] at h
  | email env a =>
    have hm := (email_sends t env a m h).2
    cases a <;> simp_all [send]

-- T5: every rate message carries the target rate of the load it was sent for.
-- This is a property of the executor model: the rate offer is built only from the load's
-- target rate, and the AI's proposed rate is not an input to it. Whether the real executor
-- does this is checked at runtime by test_send_rate_uses_target_rate.
theorem T5 (t : Thread) (es : List Event) (m : Message) (h : m ∈ sent t es)
    (hk : m.kind = .rate) : m.rate = some m.env.targetRate := by
  induction es generalizing t with
  | nil => simp [sent] at h
  | cons e es ih =>
    simp only [sent, List.mem_append] at h
    rcases h with h | h
    · exact step_rate t e m h hk
    · exact ih _ h

def WaitOk (t : Thread) : Prop := t.state = .awaitingReply → t.waited < 5

theorem email_waited (t : Thread) (env : Env) (a : Action) :
    (emailStep t env a).1.waited = (enterAwaiting t).waited := by
  simp only [emailStep]
  split <;> rfl

theorem email_waitOk (t : Thread) (env : Env) (a : Action) (h : WaitOk t) :
    WaitOk (emailStep t env a).1 := by
  obtain ⟨s, p, d, w⟩ := t
  cases s
  case handToRep | blocked | closed =>
    rw [email_terminal _ env a (by simp [Terminal])]
    exact h
  all_goals
    intro _
    rw [email_waited]
    simp_all [WaitOk, enterAwaiting]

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
  | email env a => exact email_waitOk t env a h
  | tick => exact tick_waitOk t h
  | takeover =>
    obtain ⟨s, p, d, w⟩ := t
    cases s <;> simp_all [step, takeoverStep, WaitOk]

theorem final_waitOk (t : Thread) (es : List Event) (h : WaitOk t) : WaitOk (final t es) := by
  induction es generalizing t with
  | nil => exact h
  | cons e es ih => exact ih _ (step_waitOk t e h)

-- T6: a thread never spends 5 or more ticks in awaiting_reply, whatever is proposed.
-- Assumes: one tick is one minute, emails take no time, and the timeout job runs every
-- minute. awaiting_since is set when the thread is created and whenever the worker moves it
-- into awaiting_reply; it is NOT reset by an email to a thread already in awaiting_reply.
theorem T6 (es : List Event) (h : (final newThread es).state = .awaitingReply) :
    (final newThread es).waited < 5 :=
  final_waitOk newThread es (by simp [WaitOk, newThread]) h

theorem final_append (t : Thread) (es fs : List Event) :
    final t (es ++ fs) = final (final t es) fs := by
  induction es generalizing t with
  | nil => rfl
  | cons e es ih => exact ih _

theorem ticks_leave (n : Nat) (t : Thread) (h1 : WaitOk t)
    (h2 : t.state = .awaitingReply → 5 ≤ t.waited + n) :
    (final t (List.replicate n .tick)).state ≠ .awaitingReply := by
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

-- T6b: five ticks after any run, the thread has left awaiting_reply.
-- Assumes: the same as T6.
theorem T6b (es : List Event) :
    (final newThread (es ++ List.replicate 5 .tick)).state ≠ .awaitingReply := by
  rw [final_append]
  apply ticks_leave 5 _ (final_waitOk newThread es (by simp [WaitOk, newThread]))
  omega
