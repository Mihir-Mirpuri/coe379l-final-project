import Gate.States

structure Facts where
  loadStatus : Option LoadStatus
  carrierActive : Bool
  senderMatchesCarrier : Bool
  detailsAlreadySent : Bool
deriving DecidableEq, Repr

structure Request where
  state : ThreadState
  prior : Option ThreadState
  action : Action
  facts : Facts
deriving DecidableEq, Repr

inductive Step : ThreadState → Option ThreadState → Action → ThreadState → Prop
  | sendDetails : Step .awaitingReply none .sendDetails .detailsSent
  | sendRate : Step .awaitingReply (some .detailsSent) .sendRate .rateSent
  | recordRate (p : Option ThreadState) :
      p = none ∨ p = some .detailsSent ∨ p = some .rateSent ∨ p = some .rateReceived →
      Step .awaitingReply p .recordRate .rateReceived
  | closeThread (p : Option ThreadState) :
      p = none ∨ p = some .detailsSent ∨ p = some .rateSent ∨ p = some .rateReceived →
      Step .awaitingReply p .closeThread .closed
  | handToRep (s : ThreadState) (p : Option ThreadState) :
      s ≠ .handToRep → s ≠ .blocked → s ≠ .closed → Step s p .handToRep .handToRep
  | noActionBack (t : ThreadState) :
      t = .detailsSent ∨ t = .rateSent ∨ t = .rateReceived →
      Step .awaitingReply (some t) .noAction t
  | noActionWait (p : Option ThreadState) :
      p ≠ some .detailsSent → p ≠ some .rateSent → p ≠ some .rateReceived →
      Step .awaitingReply p .noAction .awaitingReply
  | noActionStay (s : ThreadState) (p : Option ThreadState) :
      s = .detailsSent ∨ s = .rateSent ∨ s = .rateReceived → Step s p .noAction s

def ValidTransition (s : ThreadState) (a : Action) (t : ThreadState) : Prop :=
  ∃ p, Step s p a t

def allowedPrior : Action → Option ThreadState → Bool
  | .sendDetails, none => true
  | .sendRate, some .detailsSent => true
  | .recordRate, none => true
  | .recordRate, some .detailsSent => true
  | .recordRate, some .rateSent => true
  | .recordRate, some .rateReceived => true
  | .closeThread, none => true
  | .closeThread, some .detailsSent => true
  | .closeThread, some .rateSent => true
  | .closeThread, some .rateReceived => true
  | .handToRep, _ => true
  | .noAction, _ => true
  | _, _ => false

def noActionNext : ThreadState → Option ThreadState → ThreadState
  | .awaitingReply, some .detailsSent => .detailsSent
  | .awaitingReply, some .rateSent => .rateSent
  | .awaitingReply, some .rateReceived => .rateReceived
  | .awaitingReply, _ => .awaitingReply
  | s, _ => s

def nextOnAllow (s : ThreadState) (p : Option ThreadState) : Action → ThreadState
  | .sendDetails => .detailsSent
  | .sendRate => .rateSent
  | .recordRate => .rateReceived
  | .closeThread => .closed
  | .handToRep => .handToRep
  | .noAction => noActionNext s p

theorem allowedPrior_iff (a : Action) (p : Option ThreadState) :
    allowedPrior a p = true ↔ ∃ t, Step .awaitingReply p a t := by
  cases a <;> rcases p with _ | ⟨_ | _ | _ | _ | _ | _ | _⟩ <;> constructor
  all_goals first
    | (intro h; exact absurd h (by decide))
    | (intro _; exact ⟨_, .sendDetails⟩)
    | (intro _; exact ⟨_, .sendRate⟩)
    | (intro _; exact ⟨_, .recordRate _ (by decide)⟩)
    | (intro _; exact ⟨_, .closeThread _ (by decide)⟩)
    | (intro _; exact ⟨_, .handToRep _ _ (by decide) (by decide) (by decide)⟩)
    | (intro _; exact ⟨_, .noActionBack _ (by decide)⟩)
    | (intro _; exact ⟨_, .noActionWait _ (by decide) (by decide) (by decide)⟩)
    | (rintro ⟨t, h⟩; cases h <;> first | rfl | simp_all)

theorem step_next {s : ThreadState} {p : Option ThreadState} {a : Action} {t : ThreadState}
    (h : Step s p a t) : t = nextOnAllow s p a := by
  cases h with
  | noActionBack t h => rcases h with rfl | rfl | rfl <;> rfl
  | noActionWait p h1 h2 h3 =>
    rcases p with _ | ⟨_ | _ | _ | _ | _ | _ | _⟩ <;> simp_all [nextOnAllow, noActionNext]
  | noActionStay s p h => rcases h with rfl | rfl | rfl <;> rfl
  | _ => rfl

-- the spec gives at most one next state for each state, prior state and action
theorem step_unique {s : ThreadState} {p : Option ThreadState} {a : Action} {t t' : ThreadState}
    (h : Step s p a t) (h' : Step s p a t') : t = t' := by
  rw [step_next h, step_next h']
