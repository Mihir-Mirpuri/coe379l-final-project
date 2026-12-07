inductive ThreadState where
  | awaitingReply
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
  | handToRep
  | noAction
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
deriving DecidableEq, Repr

inductive Verdict where
  | allow
  | deny
deriving DecidableEq, Repr

def ThreadState.name : ThreadState → String
  | .awaitingReply => "awaiting_reply"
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
  | .handToRep => "hand_to_rep"
  | .noAction => "no_action"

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

def Verdict.name : Verdict → String
  | .allow => "allow"
  | .deny => "deny"

def ThreadState.ofName? : String → Option ThreadState
  | "awaiting_reply" => some .awaitingReply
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
  | "hand_to_rep" => some .handToRep
  | "no_action" => some .noAction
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
