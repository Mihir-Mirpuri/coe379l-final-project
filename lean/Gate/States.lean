inductive ThreadState where
  | needsOurReply
  | detailsSent
  | rateSent
  | rateReceived
  | handToRep
  | blocked
  | closed
deriving DecidableEq, Repr

inductive Action where
  | sendDetails
  | sendRate
  | recordRate
  | closeThread
  | sendLoadUnavailable
  | handToRep
  | unrelated
deriving DecidableEq, Repr

inductive LoadStatus where
  | «open»
  | booked
  | cancelled
deriving DecidableEq, Repr

inductive Rule where
  | R1
  | R2
  | R3
  | R4
  | R5
  | R6
  | R7
deriving DecidableEq, Repr

inductive Verdict where
  | allow
  | deny
deriving DecidableEq, Repr

-- A dollar amount written as a decimal: `mantissa / 10 ^ exponent`. 2400.50 is ⟨240050, 2⟩.
-- This is the shape of a JSON number, so the gate compares rates exactly, with no rounding.
structure Rate where
  mantissa : Int
  exponent : Nat
deriving DecidableEq, Repr

-- a / 10^ea > 0
def Rate.Pos (a : Rate) : Prop := 0 < a.mantissa

-- a.mantissa / 10^a.exponent ≤ b.mantissa / 10^b.exponent, with both sides multiplied by
-- 10^a.exponent * 10^b.exponent so that only whole numbers are compared
def Rate.Le (a b : Rate) : Prop :=
  a.mantissa * (10 : Int) ^ b.exponent ≤ b.mantissa * (10 : Int) ^ a.exponent

instance (a : Rate) : Decidable a.Pos := inferInstanceAs (Decidable (0 < a.mantissa))

instance (a b : Rate) : Decidable (a.Le b) :=
  inferInstanceAs (Decidable (a.mantissa * (10 : Int) ^ b.exponent ≤ b.mantissa * (10 : Int) ^ a.exponent))

def ThreadState.name : ThreadState → String
  | .needsOurReply => "needs_our_reply"
  | .detailsSent => "details_sent"
  | .rateSent => "rate_sent"
  | .rateReceived => "rate_received"
  | .handToRep => "hand_to_rep"
  | .blocked => "blocked"
  | .closed => "closed"

def Action.name : Action → String
  | .sendDetails => "send_details"
  | .sendRate => "send_rate"
  | .recordRate => "record_rate"
  | .closeThread => "close_thread"
  | .sendLoadUnavailable => "send_load_unavailable"
  | .handToRep => "hand_to_rep"
  | .unrelated => "unrelated_email_for_triage_agent"

def LoadStatus.name : LoadStatus → String
  | .open => "open"
  | .booked => "booked"
  | .cancelled => "cancelled"

def Rule.name : Rule → String
  | .R1 => "R1"
  | .R2 => "R2"
  | .R3 => "R3"
  | .R4 => "R4"
  | .R5 => "R5"
  | .R6 => "R6"
  | .R7 => "R7"

def Verdict.name : Verdict → String
  | .allow => "allow"
  | .deny => "deny"

def ThreadState.ofName? : String → Option ThreadState
  | "needs_our_reply" => some .needsOurReply
  | "details_sent" => some .detailsSent
  | "rate_sent" => some .rateSent
  | "rate_received" => some .rateReceived
  | "hand_to_rep" => some .handToRep
  | "blocked" => some .blocked
  | "closed" => some .closed
  | _ => none

def Action.ofName? : String → Option Action
  | "send_details" => some .sendDetails
  | "send_rate" => some .sendRate
  | "record_rate" => some .recordRate
  | "close_thread" => some .closeThread
  | "send_load_unavailable" => some .sendLoadUnavailable
  | "hand_to_rep" => some .handToRep
  | "unrelated_email_for_triage_agent" => some .unrelated
  | _ => none

def LoadStatus.ofName? : String → Option LoadStatus
  | "open" => some .open
  | "booked" => some .booked
  | "cancelled" => some .cancelled
  | _ => none

-- reading a thread state's name gives the same state back
theorem ThreadState.ofName_name (x : ThreadState) : ThreadState.ofName? x.name = some x := by
  cases x <;> rfl

-- reading an action's name gives the same action back
theorem Action.ofName_name (x : Action) : Action.ofName? x.name = some x := by
  cases x <;> rfl

-- reading a load status's name gives the same load status back
theorem LoadStatus.ofName_name (x : LoadStatus) : LoadStatus.ofName? x.name = some x := by
  cases x <;> rfl
