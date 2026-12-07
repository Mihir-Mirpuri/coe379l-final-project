import Gate.Validate

structure Env where
  loadStatus : Option LoadStatus
  carrierActive : Bool
  senderMatchesCarrier : Bool
  maxRate : Option Rate

-- An email carries the facts the gate is given (env), the proposed action, and the rate the
-- agent would offer. The offer only matters for send_rate.
inductive Event where
  | email (env : Env) (action : Action) (offer : Option Rate)
  | tick
  | takeover

structure Thread where
  state : ThreadState
  prior : Option ThreadState
  detailsSent : Bool
  waited : Nat

inductive Kind where
  | details
  | rate
  | ack
  | unavailable
deriving DecidableEq, Repr

structure Message where
  kind : Kind
  env : Env
  rate : Option Rate

def newThread : Thread := ⟨.needsOurReply, none, false, 0⟩

def enterNeedsOurReply (t : Thread) : Thread :=
  match t.state with
  | .detailsSent | .rateSent | .rateReceived =>
    { t with state := .needsOurReply, prior := some t.state, waited := 0 }
  | _ => t

-- proposed_rate is passed to the gate only for send_rate, as the worker does
def requestFor (t : Thread) (env : Env) (a : Action) (offer : Option Rate) : Request :=
  ⟨t.state, t.prior, a, if a = .sendRate then offer else none,
    ⟨env.loadStatus, env.carrierActive, env.senderMatchesCarrier, t.detailsSent, env.maxRate⟩⟩

-- what the executor sends for an allowed action; a rate offer carries the rate the gate checked
def send (a : Action) (env : Env) (offer : Option Rate) : List Message :=
  match a with
  | .sendDetails => [⟨.details, env, none⟩]
  | .sendRate => [⟨.rate, env, offer⟩]
  | .recordRate => [⟨.ack, env, none⟩]
  | .sendLoadUnavailable => [⟨.unavailable, env, none⟩]
  | _ => []

def emailStep (t : Thread) (env : Env) (a : Action) (offer : Option Rate) : Thread × List Message :=
  let t1 := enterNeedsOurReply t
  let r := requestFor t1 env a offer
  let res := validate r
  if res.verdict = .allow then
    ({ t1 with state := res.nextState, detailsSent := t1.detailsSent || a == .sendDetails },
      send a env offer)
  else
    ({ t1 with state := res.nextState }, [])

def tickStep (t : Thread) : Thread :=
  if t.state = .needsOurReply then
    if t.waited + 1 < 5 then { t with waited := t.waited + 1 }
    else { t with state := .handToRep, waited := t.waited + 1 }
  else t

def takeoverStep (t : Thread) : Thread :=
  match t.state with
  | .handToRep | .blocked | .closed => t
  | _ => { t with state := .handToRep }

def step (t : Thread) : Event → Thread × List Message
  | .email env a offer => emailStep t env a offer
  | .tick => (tickStep t, [])
  | .takeover => (takeoverStep t, [])

def final (t : Thread) : List Event → Thread
  | [] => t
  | e :: es => final (step t e).1 es

def sent (t : Thread) : List Event → List Message
  | [] => []
  | e :: es => (step t e).2 ++ sent (step t e).1 es

def countKind (k : Kind) (ms : List Message) : Nat :=
  ms.countP (fun m => m.kind == k)
