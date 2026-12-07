import Gate.Validate

structure Env where
  loadStatus : Option LoadStatus
  carrierActive : Bool
  senderMatchesCarrier : Bool
  targetRate : Nat

inductive Event where
  | email (env : Env) (action : Action)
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
  | covered
deriving DecidableEq, Repr

structure Message where
  kind : Kind
  env : Env
  rate : Option Nat

def newThread : Thread := ⟨.awaitingReply, none, false, 0⟩

def enterAwaiting (t : Thread) : Thread :=
  match t.state with
  | .detailsSent | .rateSent | .rateReceived =>
    { t with state := .awaitingReply, prior := some t.state, waited := 0 }
  | _ => t

def requestFor (t : Thread) (env : Env) (a : Action) : Request :=
  ⟨t.state, t.prior, a, ⟨env.loadStatus, env.carrierActive, env.senderMatchesCarrier, t.detailsSent⟩⟩

def send (a : Action) (env : Env) : List Message :=
  match a with
  | .sendDetails => [⟨.details, env, none⟩]
  | .sendRate => [⟨.rate, env, some env.targetRate⟩]
  | .closeThread => [⟨.covered, env, none⟩]
  | _ => []

def emailStep (t : Thread) (env : Env) (a : Action) : Thread × List Message :=
  let t1 := enterAwaiting t
  let r := requestFor t1 env a
  let res := validate r
  if res.verdict = .allow then
    ({ t1 with state := res.nextState, detailsSent := t1.detailsSent || a == .sendDetails },
      send a env)
  else
    ({ t1 with state := res.nextState }, [])

def tickStep (t : Thread) : Thread :=
  if t.state = .awaitingReply then
    if t.waited + 1 < 5 then { t with waited := t.waited + 1 }
    else { t with state := .handToRep, waited := t.waited + 1 }
  else t

def takeoverStep (t : Thread) : Thread :=
  match t.state with
  | .handToRep | .blocked | .closed => t
  | _ => { t with state := .handToRep }

def step (t : Thread) : Event → Thread × List Message
  | .email env a => emailStep t env a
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
