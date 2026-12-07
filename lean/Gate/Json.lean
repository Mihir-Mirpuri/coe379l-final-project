import Lean.Data.Json
import Gate.Validate
open Lean

def hasExactKeys (j : Json) (ks : List String) : Bool :=
  match j with
  | .obj kvs => kvs.keys.all (fun k => ks.contains k) && ks.all (fun k => kvs.contains k)
  | _ => false

def readEnum (f : String → Option α) (j : Json) : Except String α := do
  match f (← j.getStr?) with
  | some x => pure x
  | none => throw "bad enum"

def readOptEnum (f : String → Option α) : Json → Except String (Option α)
  | .null => pure none
  | j => some <$> readEnum f j

-- A JSON number is read exactly as written (mantissa and decimal exponent), never as a float.
def readOptRate : Json → Except String (Option Rate)
  | .null => pure none
  | .num n => pure (some ⟨n.mantissa, n.exponent⟩)
  | _ => throw "bad number"

def readRequest (j : Json) : Except String Request := do
  unless hasExactKeys j ["thread_state", "prior_state", "action", "proposed_rate", "facts"] do throw "bad keys"
  let fj ← j.getObjVal? "facts"
  unless hasExactKeys fj
      ["load_status", "carrier_active", "sender_matches_carrier", "details_already_sent", "max_rate"] do
    throw "bad fact keys"
  let state ← readEnum ThreadState.ofName? (← j.getObjVal? "thread_state")
  let prior ← readOptEnum ThreadState.ofName? (← j.getObjVal? "prior_state")
  let action ← readEnum Action.ofName? (← j.getObjVal? "action")
  let loadStatus ← readOptEnum LoadStatus.ofName? (← fj.getObjVal? "load_status")
  let carrierActive ← (← fj.getObjVal? "carrier_active").getBool?
  let senderMatches ← (← fj.getObjVal? "sender_matches_carrier").getBool?
  let detailsSent ← (← fj.getObjVal? "details_already_sent").getBool?
  let maxRate ← readOptRate (← fj.getObjVal? "max_rate")
  let proposedRate ← readOptRate (← j.getObjVal? "proposed_rate")
  -- proposed_rate belongs to send_rate only; on any other action the request is malformed
  if proposedRate.isSome && action != .sendRate then throw "proposed_rate on an action that is not send_rate"
  pure ⟨state, prior, action, proposedRate, ⟨loadStatus, carrierActive, senderMatches, detailsSent, maxRate⟩⟩

def badInputState (j : Json) : ThreadState :=
  match (do readEnum ThreadState.ofName? (← j.getObjVal? "thread_state") : Except String ThreadState) with
  | .ok .handToRep => .handToRep
  | .ok .blocked => .blocked
  | .ok .closed => .closed
  | _ => .handToRep

def showResult (r : Result) : String :=
  let rule := match r.rule with
    | some x => s!"\"{x.name}\""
    | none => "null"
  s!"\{\"verdict\":\"{r.verdict.name}\",\"rule\":{rule},\"next_state\":\"{r.nextState.name}\"}"

def failClosed (s : ThreadState) : Result := ⟨.deny, none, s⟩

def runGate (input : String) : Result :=
  match Json.parse input with
  | .error _ => failClosed .handToRep
  | .ok j =>
    match readRequest j with
    | .ok r => validate r
    | .error _ => failClosed (badInputState j)
