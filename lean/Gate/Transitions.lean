import Gate.States

structure Facts where
  loadStatus : Option LoadStatus
  carrierActive : Bool
  senderMatchesCarrier : Bool
  detailsAlreadySent : Bool
  maxRate : Option Rate
deriving DecidableEq, Repr

structure Request where
  state : ThreadState
  prior : Option ThreadState
  action : Action
  proposedRate : Option Rate
  facts : Facts
deriving DecidableEq, Repr

def Active (t : ThreadState) : Prop := t = .detailsSent ∨ t = .rateSent ∨ t = .rateReceived

instance (t : ThreadState) : Decidable (Active t) := by unfold Active; infer_instance

inductive Step : ThreadState → Option ThreadState → Action → ThreadState → Prop
  | sendDetails : Step .needsOurReply none .sendDetails .detailsSent
  | sendRate (t : ThreadState) : Active t → Step .needsOurReply (some t) .sendRate .rateSent
  | recordRate (p : Option ThreadState) :
      p = none ∨ p = some .detailsSent ∨ p = some .rateSent ∨ p = some .rateReceived →
      Step .needsOurReply p .recordRate .rateReceived
  | closeThread (p : Option ThreadState) :
      p = none ∨ p = some .detailsSent ∨ p = some .rateSent ∨ p = some .rateReceived →
      Step .needsOurReply p .closeThread .closed
  | sendLoadUnavailable (p : Option ThreadState) :
      p = none ∨ p = some .detailsSent ∨ p = some .rateSent ∨ p = some .rateReceived →
      Step .needsOurReply p .sendLoadUnavailable .closed
  | handToRep (s : ThreadState) (p : Option ThreadState) :
      s ≠ .handToRep → s ≠ .blocked → s ≠ .closed → Step s p .handToRep .handToRep
  -- unrelated mail on a thread we had already answered: the thread goes back where it was
  | unrelatedBack (t : ThreadState) : Active t → Step .needsOurReply (some t) .unrelated t
  -- unrelated mail on a new thread: the thread is closed
  | unrelatedClose : Step .needsOurReply none .unrelated .closed
  -- any other prior state: nothing changes
  | unrelatedWait (t : ThreadState) : ¬ Active t → Step .needsOurReply (some t) .unrelated .needsOurReply
  | unrelatedStay (s : ThreadState) (p : Option ThreadState) : Active s → Step s p .unrelated s

def ValidTransition (s : ThreadState) (a : Action) (t : ThreadState) : Prop :=
  ∃ p, Step s p a t

def allowedPrior : Action → Option ThreadState → Bool
  | .sendDetails, none => true
  | .sendRate, some .detailsSent => true
  | .sendRate, some .rateSent => true
  | .sendRate, some .rateReceived => true
  | .recordRate, none => true
  | .recordRate, some .detailsSent => true
  | .recordRate, some .rateSent => true
  | .recordRate, some .rateReceived => true
  | .closeThread, none => true
  | .closeThread, some .detailsSent => true
  | .closeThread, some .rateSent => true
  | .closeThread, some .rateReceived => true
  | .sendLoadUnavailable, none => true
  | .sendLoadUnavailable, some .detailsSent => true
  | .sendLoadUnavailable, some .rateSent => true
  | .sendLoadUnavailable, some .rateReceived => true
  | .handToRep, _ => true
  | .unrelated, _ => true
  | _, _ => false

def unrelatedNext : ThreadState → Option ThreadState → ThreadState
  | .needsOurReply, some .detailsSent => .detailsSent
  | .needsOurReply, some .rateSent => .rateSent
  | .needsOurReply, some .rateReceived => .rateReceived
  | .needsOurReply, none => .closed
  | s, _ => s

def nextOnAllow (s : ThreadState) (p : Option ThreadState) : Action → ThreadState
  | .sendDetails => .detailsSent
  | .sendRate => .rateSent
  | .recordRate => .rateReceived
  | .closeThread => .closed
  | .sendLoadUnavailable => .closed
  | .handToRep => .handToRep
  | .unrelated => unrelatedNext s p

theorem allowedPrior_iff (a : Action) (p : Option ThreadState) :
    allowedPrior a p = true ↔ ∃ t, Step .needsOurReply p a t := by
  cases a <;> rcases p with _ | ⟨_ | _ | _ | _ | _ | _ | _⟩ <;> constructor
  all_goals first
    | (intro h; exact absurd h (by decide))
    | (intro _; exact ⟨_, .sendDetails⟩)
    | (intro _; exact ⟨_, .sendRate _ (by decide)⟩)
    | (intro _; exact ⟨_, .recordRate _ (by decide)⟩)
    | (intro _; exact ⟨_, .closeThread _ (by decide)⟩)
    | (intro _; exact ⟨_, .sendLoadUnavailable _ (by decide)⟩)
    | (intro _; exact ⟨_, .handToRep _ _ (by decide) (by decide) (by decide)⟩)
    | (intro _; exact ⟨_, .unrelatedBack _ (by decide)⟩)
    | (intro _; exact ⟨_, .unrelatedClose⟩)
    | (intro _; exact ⟨_, .unrelatedWait _ (by decide)⟩)
    | (rintro ⟨t, h⟩; cases h <;> first | rfl | simp_all [Active])

theorem step_next {s : ThreadState} {p : Option ThreadState} {a : Action} {t : ThreadState}
    (h : Step s p a t) : t = nextOnAllow s p a := by
  cases h with
  | unrelatedBack t h => rcases h with rfl | rfl | rfl <;> rfl
  | unrelatedWait t h => cases t <;> simp_all [Active, nextOnAllow, unrelatedNext]
  | unrelatedStay s p h => rcases h with rfl | rfl | rfl <;> rfl
  | _ => rfl

-- the spec gives at most one next state for each state, prior state and action
theorem step_unique {s : ThreadState} {p : Option ThreadState} {a : Action} {t t' : ThreadState}
    (h : Step s p a t) (h' : Step s p a t') : t = t' := by
  rw [step_next h, step_next h']

-- unrelated mail never moves a thread into hand_to_rep or blocked
theorem unrelated_never_escalates {s : ThreadState} {p : Option ThreadState} {t : ThreadState}
    (h : Step s p .unrelated t) : t ≠ .handToRep ∧ t ≠ .blocked := by
  cases h with
  | unrelatedBack t h => rcases h with rfl | rfl | rfl <;> simp
  | unrelatedClose => simp
  | unrelatedWait t h => simp
  | unrelatedStay s p h => rcases h with rfl | rfl | rfl <;> simp
