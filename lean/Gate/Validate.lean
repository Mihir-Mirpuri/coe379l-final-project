import Gate.Transitions

structure Result where
  verdict : Verdict
  rule : Option Rule
  nextState : ThreadState
deriving DecidableEq, Repr

def Holds : Rule → Request → Prop
  | .R1, r => r.facts.loadStatus = some .open
  | .R2, r => r.facts.carrierActive = true ∧ r.facts.senderMatchesCarrier = true
  | .R3, r => r.state ≠ .handToRep ∧ r.state ≠ .blocked ∧ r.state ≠ .closed
  | .R4, r => r.state = .needsOurReply ∧ ∃ t, Step r.state r.prior r.action t
  | .R5, r => r.facts.detailsAlreadySent = false
  | .R6, r => r.facts.loadStatus = some .booked ∨ r.facts.loadStatus = some .cancelled
  | .R7, r => ∃ p m, r.proposedRate = some p ∧ r.facts.maxRate = some m ∧ p.Pos ∧ p.Le m

def Permitted (r : Request) : Prop :=
  match r.action with
  | .sendDetails => Holds .R3 r ∧ Holds .R2 r ∧ Holds .R1 r ∧ Holds .R4 r ∧ Holds .R5 r
  | .sendRate => Holds .R3 r ∧ Holds .R2 r ∧ Holds .R1 r ∧ Holds .R4 r ∧ Holds .R7 r
  | .recordRate => Holds .R3 r ∧ Holds .R2 r ∧ Holds .R1 r ∧ Holds .R4 r
  | .closeThread => Holds .R3 r ∧ Holds .R2 r ∧ Holds .R4 r
  | .sendLoadUnavailable => Holds .R3 r ∧ Holds .R2 r ∧ Holds .R4 r ∧ Holds .R6 r
  | .handToRep => Holds .R3 r
  | .unrelated => Holds .R3 r

def rulesFor : Action → List Rule
  | .sendDetails => [.R3, .R2, .R1, .R4, .R5]
  | .sendRate => [.R3, .R2, .R1, .R4, .R7]
  | .recordRate => [.R3, .R2, .R1, .R4]
  | .closeThread => [.R3, .R2, .R4]
  | .sendLoadUnavailable => [.R3, .R2, .R4, .R6]
  | .handToRep => [.R3]
  | .unrelated => [.R3]

def Rule.rank : Rule → Nat
  | .R3 => 0
  | .R2 => 1
  | .R1 => 2
  | .R4 => 3
  | .R5 => 4
  | .R6 => 5
  | .R7 => 6

def rateOk : Option Rate → Option Rate → Bool
  | some p, some m => decide (p.Pos ∧ p.Le m)
  | _, _ => false

def check (r : Request) : Rule → Bool
  | .R1 => r.facts.loadStatus == some .open
  | .R2 => r.facts.carrierActive && r.facts.senderMatchesCarrier
  | .R3 => !(r.state == .handToRep || r.state == .blocked || r.state == .closed)
  | .R4 => r.state == .needsOurReply && allowedPrior r.action r.prior
  | .R5 => !r.facts.detailsAlreadySent
  | .R6 => r.facts.loadStatus == some .booked || r.facts.loadStatus == some .cancelled
  | .R7 => rateOk r.proposedRate r.facts.maxRate

def firstFail (r : Request) : List Rule → Option Rule
  | [] => none
  | x :: xs => if check r x then firstFail r xs else some x

def validate (r : Request) : Result :=
  match firstFail r (rulesFor r.action) with
  | none => ⟨.allow, none, nextOnAllow r.state r.prior r.action⟩
  | some .R2 => ⟨.deny, some .R2, .blocked⟩
  | some .R3 => ⟨.deny, some .R3, r.state⟩
  | some x => ⟨.deny, some x, .handToRep⟩

theorem check_R4 (r : Request) : check r .R4 = true ↔ Holds .R4 r := by
  obtain ⟨s, p, a, pr, f⟩ := r
  simp only [check, Holds, Bool.and_eq_true, beq_iff_eq]
  constructor
  · rintro ⟨rfl, h⟩
    exact ⟨rfl, (allowedPrior_iff a p).mp h⟩
  · rintro ⟨rfl, h⟩
    exact ⟨rfl, (allowedPrior_iff a p).mpr h⟩

theorem check_R7 (r : Request) : check r .R7 = true ↔ Holds .R7 r := by
  obtain ⟨s, p, a, pr, f⟩ := r
  simp only [check, Holds]
  rcases pr with _ | pr <;> rcases hm : f.maxRate with _ | m <;> simp [rateOk]

theorem check_iff (r : Request) (x : Rule) : check r x = true ↔ Holds x r := by
  cases x
  case R4 => exact check_R4 r
  case R7 => exact check_R7 r
  all_goals simp [check, Holds, and_assoc]

theorem firstFail_none (r : Request) (l : List Rule) :
    firstFail r l = none ↔ ∀ x ∈ l, Holds x r := by
  induction l with
  | nil => simp [firstFail]
  | cons x xs ih =>
    have := check_iff r x
    simp only [firstFail]
    split <;> simp_all

theorem firstFail_fails {r : Request} {l : List Rule} {x : Rule}
    (h : firstFail r l = some x) : check r x = false := by
  induction l with
  | nil => simp [firstFail] at h
  | cons y ys ih =>
    simp only [firstFail] at h
    split at h
    · exact ih h
    · simp_all

theorem firstFail_order {r : Request} {l : List Rule} {x y : Rule}
    (h : firstFail r l = some x) (hs : l.Pairwise (fun a b => a.rank < b.rank))
    (hy : y ∈ l) (hr : y.rank < x.rank) : Holds y r := by
  induction l with
  | nil => simp [firstFail] at h
  | cons z zs ih =>
    simp only [firstFail] at h
    rw [List.pairwise_cons] at hs
    rcases List.mem_cons.mp hy with rfl | hy
    · split at h
      · exact (check_iff r y).mp ‹_›
      · simp at h
        subst h
        omega
    · split at h
      · exact ih h hs.2 hy
      · simp at h
        subst h
        have := hs.1 y hy
        omega

theorem permitted_iff (r : Request) : Permitted r ↔ ∀ x ∈ rulesFor r.action, Holds x r := by
  unfold Permitted rulesFor
  cases r.action <;> simp

theorem verdict_allow (r : Request) :
    (validate r).verdict = .allow ↔ firstFail r (rulesFor r.action) = none := by
  unfold validate
  split <;> simp_all

theorem rule_some {r : Request} {x : Rule} (h : (validate r).rule = some x) :
    firstFail r (rulesFor r.action) = some x := by
  unfold validate at h
  split at h <;> simp_all

-- validate allows a request exactly when every rule for its action holds
theorem validate_allow_iff (r : Request) : (validate r).verdict = .allow ↔ Permitted r := by
  rw [verdict_allow, firstFail_none, permitted_iff]

-- a deny on R2 sends the thread to blocked
theorem deny_R2 (r : Request) (h : (validate r).rule = some .R2) :
    (validate r).nextState = .blocked := by
  unfold validate at *
  split <;> simp_all

-- a deny on R3 leaves the thread state unchanged
theorem deny_R3 (r : Request) (h : (validate r).rule = some .R3) :
    (validate r).nextState = r.state := by
  unfold validate at *
  split <;> simp_all

-- a deny on any rule other than R2 or R3 sends the thread to hand_to_rep
theorem deny_other (r : Request) (x : Rule) (h : (validate r).rule = some x)
    (h2 : x ≠ .R2) (h3 : x ≠ .R3) : (validate r).nextState = .handToRep := by
  unfold validate at *
  split <;> simp_all

-- the rule reported on a deny really fails
theorem deny_rule_fails (r : Request) (x : Rule) (h : (validate r).rule = some x) :
    ¬ Holds x r := by
  rw [← check_iff, firstFail_fails (rule_some h)]
  simp

-- each action's rules are listed in the spec's global order R3, R2, R1, R4, R5, R6, R7
theorem rulesFor_sorted (a : Action) : (rulesFor a).Pairwise (fun x y => x.rank < y.rank) := by
  cases a <;> decide

-- on a deny, every rule of the action that comes before the reported rule held
theorem deny_order (r : Request) (x y : Rule) (h : (validate r).rule = some x)
    (hy : y ∈ rulesFor r.action) (hr : y.rank < x.rank) : Holds y r :=
  firstFail_order (rule_some h) (rulesFor_sorted r.action) hy hr

theorem next_allow (r : Request) (h : (validate r).verdict = .allow) :
    (validate r).nextState = nextOnAllow r.state r.prior r.action := by
  unfold validate at *
  split <;> simp_all

theorem step_exists (r : Request) (h : Permitted r) : ∃ t, Step r.state r.prior r.action t := by
  obtain ⟨s, p, a, pr, f⟩ := r
  show ∃ t, Step s p a t
  cases a <;> simp only [Permitted, Holds] at h
  · exact h.2.2.2.1.2
  · exact h.2.2.2.1.2
  · exact h.2.2.2.2
  · exact h.2.2.2
  · exact h.2.2.1.2
  · exact ⟨_, .handToRep s p h.1 h.2.1 h.2.2⟩
  · cases s <;> simp at h
    · rcases p with _ | ⟨_ | _ | _ | _ | _ | _ | _⟩
      all_goals first
        | exact ⟨_, .unrelatedClose⟩
        | exact ⟨_, .unrelatedBack _ (by decide)⟩
        | exact ⟨_, .unrelatedWait _ (by decide)⟩
    all_goals exact ⟨_, .unrelatedStay _ _ (by decide)⟩

-- an allowed request moves the thread to the next state the spec gives
theorem allow_step (r : Request) (h : (validate r).verdict = .allow) :
    Step r.state r.prior r.action (validate r).nextState := by
  obtain ⟨t, ht⟩ := step_exists r ((validate_allow_iff r).mp h)
  rw [next_allow r h, ← step_next ht]
  exact ht

-- an allowed request moves the thread along a valid transition
theorem allow_valid (r : Request) (h : (validate r).verdict = .allow) :
    ValidTransition r.state r.action (validate r).nextState :=
  ⟨r.prior, allow_step r h⟩
