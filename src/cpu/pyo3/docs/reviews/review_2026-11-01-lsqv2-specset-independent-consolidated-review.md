# LSQv2 Spec-Set Review — Independent Consolidated Report (2026-11-01)

**Scope:** the complete LSQv2 spec set — 15 files in `src/cpu/pyo3/docs/block_spec_cl/`:
`LSQv2_Block_Spec.md` (901 ln) + 13 sub-block specs (LSQParentCL, LQSupport, VirtualLoadQueue,
LoadQueueRAR, LoadQueueRAW, LoadQueueReplay, VirtualStoreQueue, PhysicalStoreQueue, LoadUnit,
StoreUnit, MergeBuffer, VectorLSQ, StoreSetCL) + `LSQv2_TestbenchInjection_Spec.md`.
~5,000 lines total, every line read in this pass.

**Method / independence:** single-pass, whole-set read in the main agent. **No other reviewer's
report in `docs/reviews/` (or elsewhere) was read at any point** — the review folder was never
opened; all findings below derive from the 15 spec files themselves (plus, for ADR-status
conventions, the project's own `IMPORTANT.md` rule that a `PROPOSED`/`Accepted` ADR "may not be
implemented"). No code, no tests, no ADR bodies were used as evidence — the spec set is judged as
a document set, on its own claims.

**Review questions:** (1) consistency, (2) clarity, (3) self-containment, (4) logical coherence,
(5) duplicated specification / redundant functionality / merge candidates, (6) architecture
soundness and functional correctness.

---

## 1. Executive summary

**Verdict: the set is unusually rigorous and self-aware, but it is NOT yet a consistent,
implementable specification.** It is mid-migration (ADR 0044's ORB elimination is half-landed),
it openly carries one **unproven liveness proof** and one **unspecified correctness-critical
mechanism** (the commit gate), and it contains **five genuine cross-file contradictions** (a
deleted port still routed as live, two different record-free edges, a 4-vs-5 mutator mismatch, a
seqnum-vs-`rob_idx` retire-key contradiction, and residual "promotion fire" text). None of these
is a design flaw in the microarchitecture itself — the mechanisms chosen (cflow model, credit
metering, mark-and-drain squash, identity-lifetime holds, visibility-keyed RAW) are coherent and,
where argued, correctly argued. The defects are documentation-integration defects: strikes that
never landed in sibling files, supersessions applied in one file and missed in another, and two
"owed" items that are load-bearing.

Strengths worth recording before the defects:

- **Credit accounting is exemplary.** The five-mutator `free_credits` ledger (incl. the §20 G-1
  partial-run residual `psLsElem_latched − k` and the zero-participation allocation-free edge) is
  derived arithmetic with a conservation assert, negative controls, and an explicit rejection of
  every wrong alternative.
- **The identity/alias story is coherent end-to-end:** `tlb_hint`, `cflow_hint`, `entry_id`,
  `uop_id`, the ring-distance bound + liveness gate (VSQ §3.3b), and the §20 G-16/G-41/G-48 echo
  holds fit together; the lemmas (Lemma R/V) and the enumerated live-reference list make the
  no-alias property checkable.
- **Test obligations are the best part of the set** — 270+ rows, almost all with explicit negative
  controls ("a build that does X fails"), cross-file cross-asserts, and named mechanisms.
- **Retire-vs-free (R4), the AMO empty-forward-window proof, and the zero-participation vacuous
  completions** are argued to a standard rarely seen in specs.

---

## 2. Findings — Consistency (cross-file and internal contradictions)

Severity: **H** = must fix before implementation (two readings give different hardware);
**M** = should fix (stale text that misleads an implementer); **L** = editorial residue.

### H-1 ADR 0044 status: "PROPOSED" vs "landed" — the set contradicts itself on authority
- Block §header ("ADRs carried"): *"[0044] … (**PROPOSED** — ORB elimination by NSQ replay; …
  **landed 2026-11-01**)"*; Parent §header and §7: *"ADR 0044 (PROPOSED — …)"* / *"PROPOSED —
  landing 2026-11-01"*; yet VSQ/PSQ/StoreUnit/LRQ/RAW/LoadUnit/StoreSetCL/TB all treat its
  mechanisms as **live normative rule** (dated "2026-11-01 landing" / "RULED 2026-10-28…2026-11-01").
- Per the project's own ADR-supersession discipline, `PROPOSED`/`Accepted` means *design agreed,
  may not be implemented*; a spec set cannot simultaneously mark an ADR PROPOSED and make its
  rulings normative. **Fix: retitle ADR 0044 to Accepted/Implemented (or state a single
  authoritative status line) everywhere it is named — one status, one date.**

### H-2 The post-ORB-elimination liveness proof is owed and undischarged (acknowledged in-set)
- PSQ §0: *"The liveness obligation itself — the former §20 G-25 head-advance proof — is **NOT
  discharged** by this replacement: it transfers to the replay/search machinery undischarged …
  no replacement proof is claimed here."* Repeated at PSQ §3.5 (*"no deadlock is claimed here
  beyond the Q15 waiting composition"*), PSQ §3.6 deletion record, Block §0 ORB row, Block §7
  §20 G-25 bullet, VSQ §0 R1-AMENDED(d).
- The whole no-deadlock property of the store side (retire gate satisfiable, drain frontier
  monotone, PSQ-full → search/replay → progress, commit gate eventually clearing) therefore
  rests on machinery with **no proof obligation in the set**. For a design whose central claim is
  "monotone, no deadlock", this is the single largest architecture gap. **Fix: add a named proof
  obligation (victim-selection order + eligibility + monotone measure over the search/replay +
  commit-gate composition) at PSQ §3.6, and a `test_liveness`-class assertion at Block §7 — or
  explicitly scope the claim down until it lands.**

### H-3 The commit gate — correctness-critical, unspecified inside the set
- Parent §3.4: *"ROB commit is gated past the commit pointer `psq_cmt_ptr` … composes **by
  starvation, not by a new term** in the Commit §3.9 conjunction … the Commit/ROB-side statement
  of the gate is a **PARKED neighbor item**."* VSQ §3.2: *"The gate itself is a ROB/Commit
  mechanism … this file states only its effect on the walk, and the ROB and Commit specs are its
  home, **out of scope for this file**."* PSQ §2/§3.8 define the pointer; nothing defines **who
  delivers `psq_cmt_ptr` to the ROB/Commit blocks, on what interface, or as what term**.
- This gate is what keeps a store from committing (and its physical registers being reclaimed)
  before its cflows are PSQ-resident; the entire R1-amended program-order hold composes through
  it. **Fix: state the interface (a Block §3.1 status read? a W-row? a Commit §1.6 input?) and the
  gate predicate in one place in this set — even a one-paragraph "required interface of Commit/ROB"
  is better than "starvation".** At minimum add the requirement to §3.6/§1's external-surface text.

### H-4 PSQ's pre-STA cancel-return payment edge has no declared transport to the PSQ
- PSQ §3.7: a **not-yet-STA'd** uop's whole `nsLsElem` return *"PAYS on the VSQ's FREE/DEALLOC edge
  (the existing `free_store(tid, vsq_id)` row, **W-8b**) … the `nsLsElem_resv` record is read at
  that edge"* — i.e. the PSQ must observe the VSQ FREE/DEALLOC event. But Parent §3.2 order 8b's
  sole callee is **StoreSetCL's `free_store`** ("the callee itself is StoreSetCL §1.1's"), and
  W20 `uop_drained` runs **PSQ → VSQ** (the wrong direction). No W-row delivers the VSQ
  FREE/DEALLOC event **to the PSQ**. Either the PSQ is a second (undeclared) listener of 8b, or
  the pre-STA credit return is unwired. **Fix: declare the listener (extend 8b or add a row) or
  re-home the payment edge.**

### H-5 `kill_real_complete` is deleted in three files and live in the fourth
- ADR §20 (LoadUnit-owned kill) **deleted** `kill_real_complete`: LRQ §1.3/§3.5/§3.7 state it is
  DELETED and the compensation rides `kill_cflow` (W25) → LoadUnit → `fu_real_complete` (W23);
  Parent W23 carries the renamed row.
- MergeBuffer §3.3 and §8 item 12 still route live traffic to it: *"the LRQ's `kill_real_complete`
  otherwise — LRQ §3.7/§3.5 — scalar"* and *"one uop-level `kill_real_complete` (§20 G-34's path,
  LRQ §3.7) gated by `uop_early_fired`"*. An implementer building MB's kill path would wire a
  port three files say does not exist. **Fix: reword MB §3.3/§8 to the `kill_cflow`/`fu_real_complete`
  path.**

### M-1 The instruction-record ("IQ entry residence") free edge: two different rules
- VectorLSQ §2/§3.2 #4/§3.3 #3 **RULE** "last" = **time-last** (U-F19: residence ends when the
  last-**arriving** sibling edge lands; *"the former `uop_idx == uopNum − 1` test survives only as
  the name for the index-last sibling … does not by itself end the residence"*).
- StoreUnit §1.1 `execute_vec_store` row: the record *"frees at the instruction's **LAST** uop's
  accept (`uop_idx == uopNum − 1`, VectorLSQ §2)"* — the retired **index-last** test. LoadUnit
  §1.1/§3.1a #4 and TB §3 carry the same index-last/ambiguous wording. Two free edges = either a
  leaked residence or a premature one. **Fix: propagate U-F19's time-last wording to StoreUnit,
  LoadUnit, TB.**

### M-2 Stale `ls_insts[]` / `uops[]` references after SQ-Q19's elimination
- SQ-Q19 eliminated the LSQ-side record entirely (the record **is** the IQ entry; VectorLSQ §2
  declares only an iq-idx latch). Yet live text still names the deleted table:
  - LRQ §6 `test_enqueue_kinds.py` row: *"nothing here frees the VectorLSQ **`ls_insts[]`
    instruction record** … without that release the `ls_insts[]` slots leak"* (as a live concern).
  - VSQ §2 `uop_idx` row: *"the VectorLSQ uop record — which is **now the per-INSTRUCTION
    `ls_insts[rob_idx]`** … (VectorLSQ §0/§2)"*.
  - LoadUnit §3.1a #4 / StoreUnit §1.1 / TB §0-R5 & §3: same naming ("the `ls_insts[rob_idx]`
    record the cross-uop config lives in is per instruction and is freed only at the instruction's
    last sibling's accept").
- The surrounding sentences usually add "(SQ-Q19: eliminated — the live lifetime is the IQ
  entry's)", but the mechanism descriptions are written against a structure that no longer exists.
  **Fix: one sweep replacing "ls_insts[]" with "the IQ entry's residence" in all five files.**

### M-3 Four mutators vs five: Block/parent/TB lag ADR 0044's replay-free mutator
- PSQ §3.0: *"the list is **exhaustive at five**"* (…+ **replay-free** as mutator 5, ADR 0044 Q1).
- Block §0 `PSQCredits` row enumerates **four** mutators ("reserve_credits, the STA release, drain
  frees, the squash increment"); Block §2.6 speaks of *"the four-mutator invariant"*; TB §4 #4
  defines `credit_conservation_counter` as the **four-term** form
  (`reserved − STA-released − drained − cancelled = 0`) — which does not close on a stream that
  exercises replay-free. Parent §2's `state_psq_credits` row and TB §3 do mention "the replay-free
  return, ADR 0044's fifth mutator", so the set states both counts. **Fix: make it five everywhere
  and extend the TB conservation formula.**

### M-4 RAW: residual live text for the deleted promotion-time fire
- RAW §3.4 rationale: *"**two of the three fire sites are the PSQ's** (the promotion-time fire,
  §1.1, and the §3.9 deferred fire)"*; RAW §8 repeats it — while RAW §0/§1.1/§3.3 (and ADR 0044)
  rule site 2 **deleted** and the live census **two** sites. Within one file, two different fire
  censuses. (The §3.4 reasoning itself survives — the PSQ holds no `pc`/`rob_idx` — but its
  premise list must drop the promotion site.) Same minor residue: PSQ §3.9's "Why it must exist"
  paragraph duplicates one clause verbatim ("not at STA s1 … and not at STA s1 …").

### M-5 `NSQSize` is an undefined mandatory parameter
- Block §2.2/§2.4: `NSQSize` = *"parameter (re-derived) … no number is stated here; the
  re-derivation is owed"*; the old `NSQSize = MaxFlowNum` equality is struck (ADR 0044), and §2.6's
  machine-checkable constraint list now contains **no** NSQSize rule, while §2.6's
  `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` bundle bound was derived assuming the NSQ can
  hold the parked uops, and Parent §3.6 rule 4 says *"Re-derivation owed at Block §2.2; until it
  lands, no depth number in this file may be cited"*. A config parameter that admission logic
  depends on (`NSQ-slot-free` conjunct) cannot be left valueless in "the single source of every
  constant". **Fix: derive (even provisionally — e.g. ≥ `StoreInsertPorts·(uopNum_max)` parked
  uops plus margin) or state it as a to-be-measured knob with a hard floor.**

### M-6 Parent W-row census disagrees with itself (45 / 46 / 47 rows)
- Parent §1.2b preamble: *"the table holds **46 rows** … **W26–W33** … plus the six suffixed rows"*;
  the same preamble later says *"38 → 45 rows"* and *"45 → 46 rows with W33"* (2026-11-01);
  §6 `test_wrow_census.py` asserts *"the census and the table list the **SAME 47 rows** … plus
  **W26–W34**"*; §7 says *"the SAME 45 rows"*. W34 (`replay_free`) was added without updating the
  three counts. The file's own guard test asserts agreement — the prose it checks does not agree.
  **Fix: recount once (W1a–g + W2–W25 + W26–W34 + 6 suffixed = 47) and update all four sites.**

### M-7 `visibility` and `retire_ready` are provably equal, kept distinct "because consumers differ"
- Parent §3.4 `retire_ready` row (F1, RULED 2026-10-27): *"the two folds coincide extensionally —
  no entry's pass/hold verdict differs; the distinction is consumer identity and formula
  presentation, not pointer values. Both names stay."* Two published pointers with identical
  values is acknowledged redundancy; nothing in the set asserts they must stay equal (the "no-dedup
  warning" guards documentation, not the equality). **Fix (pick one): (a) derive one pointer from
  the other and assert equality in `test_frontier_monotone.py`; or (b) keep both but add the
  equality as a normative invariant so implementations cannot diverge.**

### M-8 The seqnum ban vs the VSQ retire key
- Block §3.1 (Q-6 §8.2): *"`youngest_seqnum` is its frozen pass-through echo … **never a functional
  match key**; the functional retire key is youngest `rob_idx`"*, and the seqnum-ban audit line
  lists functional keys (none of which is seqnum).
- VSQ §1.1 `retire_walk` row: *"`retire_pos` is an advisory assertion watermark … — the
  **authoritative key is `youngest_seqnum`** (semantically youngest `rob_idx`)"*; VSQ §3.2 #1b keys
  the walk *"per `youngest_seqnum`"*.
- Either the walk keys on `rob_idx` (with `seqnum` a pure echo) or the ban's scope needs an
  explicit carve-out for the frozen port's payload. As written the two normative statements
  disagree on what the retire walk matches on. **Fix: VSQ text should say the walk is rob-keyed
  (the `youngest_seqnum` value is interpreted as the youngest retired `rob_idx` for the watermark
  only) — or the ban gets a scoped exception.**

### L-level consistency residue (one line each)
- **L-1** Block §2.3 `P0Slots`: *"Value derived 2026-11-01 … **coordinator judgment — user may
  overrule**"* — a normative constant flagged as possibly-temporary; RAW struck text also keeps the
  older 5-term census formula beside the live 4-term one.
- **L-2** VSQ §3.2 #1b cites *"Block §2.1's `{1,2,4,8}` clamp"* — the clamp/power-of-two claim
  Block §2.1 itself struck (U-F17); the bound (`≤ uopNum_max = 8`) is right, the wording is stale.
- **L-3** StoreUnit §8 `[g-19b]` tombstone: *"the hit slots take #1b … the Nacked slots take #3's
  mark, **in the same `write_addr` call**"* — pre-M6 wording (one slot per call now; §3.2 #5's live
  text self-corrects, the tombstone does not).
- **L-4** LoadUnit §1.1 `execute_load` row: *"its Block §3.1 execute row must be re-declared in the
  same batch"* — done long ago (Block §3.1 now splits v1-baseline/v2-contract rows, C-E28).
- **L-5** Headings say "uop-granular" (LRQ §3.5, VLQ §3.4) where the boundary is
  instruction-granular (§20 G-38) and the marking per-uop-entry — the set resolves this only
  piecemeal; one sentence in Block §9 already states it correctly.
- **L-6** StoreSetCL §8 item 3 keeps *"the `mdp_wakeup` payload's `tid` argument has no more named a
  carrier than `ssid` did … still the register's"* — an honest but open seam (SQ-Q29 partly answers
  it: tid read off the LFST entry's owner field in step 3).

---

## 3. Findings — Clarity

1. **Amendment sediment is the set's biggest readability problem (C-level but pervasive).**
   Individual paragraphs run 50–150 lines and contain three generations of rule: the live rule, the
   superseded rule struck inline, and the rationale for both (e.g. Block §0 `is_before` row;
   PSQ §3.7; MB §3.5; LRQ §2 `scheduled` row). The *live* rule is frequently not extractable
   without parsing `~~strike~~` layers. The set already knows the cure — StoreSetCL §7.1 "Current
   rules (as they now stand)" and the §8 tombstone pattern are exactly right; **recommend applying
   that pattern everywhere: live rule first, history in a dated strike appendix.**
2. **"Cite, not restate" is declared and routinely violated.** C-H03/C16's cite-first rule is
   stated, but e.g. `sta_done`'s vacuity rationale is restated in full at Block §0 (3 rows), §2.6,
   §3.6, §6.2, §6.4a, PSQ §1.2/§3.4/§3.8, Parent §3.4 (5 rows), VSQ §0/§1.2/§3.2, LoadUnit §1.3,
   StoreUnit §3.2 — over a dozen full statements of one argument. The reader cannot tell which is
   normative when they diverge (and M-3 shows they do drift).
3. **Terminology debt is small but real:** `sq_idx`/`vsq_id`/`sq_phys_idx` one-key-three-names is
   well homed (Block §0 `sq_phys_idx` row) — good; but "uop-granular vs instruction-granular"
   squash wording (L-5), "check-complete" vs `raw_check_complete` vs `raw-check-complete`, and
   `LqIdxW`/`LQIdxW` history need one glossary line each in Block §0 (some exist; the squash one
   does not).
4. **Positive:** the vocabulary table (Block §0), the one-width-home table (Block §2), the
   authority-order statements, and the "canonical spelling" sweeps make the set navigable once
   the sediment problem is fixed.

---

## 4. Findings — Self-containment

1. **The claim vs the practice (L).** Block §13: *"a reader needs no v1 spec and no XiangShan
   source."* In practice LQSupport §0 makes *"bit-identical match semantics to XS"* a hard
   requirement and every file cites XS sections (`StoreSet.scala`, `GenRealFlowNum`,
   `LoadQueueReplay.scala` …). The *formulas* are restated (so the claim is roughly defensible),
   but fidelity claims ("XS parity", "XS verbatim") are unverifiable without XS. **Fix: soften the
   claim to "no v1 spec and no XS source is required to implement; XS citations are fidelity
   references only".**
2. **External, not-yet-authored dependencies (M).** Load-bearing surfaces live outside the 15:
   the **DTLBProbeCL E2 addendum** (epoch/tlb_hint/`atom_w`/`miss(tlb_hint_id)` encoding;
   g-P4's walk-drain signal name is "the addendum's" — TB §8 admits it is *"a separately-flagged,
   not-yet-authored artifact"*), **Commit/ROB** (commit gate, `squash_vsq_snap`/`squash_lq_snap`
   sidebands, trap `vstart`), **IQ** (W33 replay-notification mirror — Parent §8: *"the IQ-side
   row that mirrors this tuple is owed at the IQ landing"*), **Dispatch** (deferred IQ insertion vs
   dispatch atomicity — Parent §3.6: "PARKED neighbor consequence"), **ReadOperand** (operand
   supply; ADR §20 G-7 gives it "OWNER + BLOCKING BATCH"), **WriteBack** (`isSquashed`, the
   signal-only `create_vec_load` consumption). Each is declared, but the set's self-containment
   claim should name this dependency list explicitly.
3. **Declared open constants/assumptions (L–M).** MB §1.1: the cflow return-beat bound *"≤
   LoadPorts — **assumed — no in-set derivation located; architect to confirm/derive**"*;
   LoadUnit §3.8 timing constants (`L1_HIT_LAT` etc.) are "platform timing parameters valued by the
   implementation"; TB PAR-19 probes (frontier/credit samplers) are *"flagged, not taken"* against
   Block §3.1's status-read surface. All honest, all should be collected in one "open parameters"
   register.
4. **I8's PENDING status is honestly declared** (no test dirs exist yet), so the 272 named test rows
   are obligations, not evidence — fine as declared, but the §7 census prose ("272 rows … 216 carry
   a home cite") can be misread as verification.

---

## 5. Findings — Logical coherence

**Coherent (verified cross-file):** the cflow model (line-membership coalescing + bank-conflict
split law, with the `cflows-per-(uop,line) = max bank multiplicity` equality and the natural-
alignment invariant that makes `psLsElem ≤ nsLsElem` true — VEC-1's `EEW = 64` fix is correctly
derived); the credit pipeline (dispatch reserve → STA release → drain frees → cancel/replay
returns); the squash model (instruction-granular ROB-slot boundary + per-uop marks + mark-and-drain
+ echo holds); the five frontiers' division of labor (C_MA→st_addr_ready, C_ST/C_SMF→drain(+vis),
C_RAW→visibility, C_FF→data_ready, retire walk→retire_ready — BLK-01's split is consistently
applied in every consumer file checked); the AMO-DRAIN pre-own-reserve proof; the RAW
registration/release keyed on visibility with the last-blocking-store race pinned; the
`vstart` three-case; the zero-participation vacuous completions on both sides.

**Coherence gaps beyond §2's contradictions:**
- **The liveness chain has two unproven links** (H-2, H-3): progress of the replay/search +
  commit-gate composition. Everything else in the coherence story terminates in those two.
- **The five-frontier monotonicity obligation** (`test_frontier_monotone.py`, g-21) is the right
  shape but is a *test* obligation; the set contains the proof ingredients (VSQ §3.3b lemmas) yet
  never assembles them into the frontier-monotonicity proof it asks the test to check.
- **`sq_snap`'s liveness-gate exemption** (2026-10-26 consolidation: a frontier bound, not a stored
  entry id) is reasoned and applied uniformly (RAW, LRQ, StoreSet, LoadUnit) — internally
  coherent, but it is a second-order exception to the set's "gate on every stored id" law and
  should be stated as such in Block §0's predicate row (currently each file re-argues it).

---

## 6. Findings — Duplication, redundancy, merge candidates

1. **Redundant functionality (flagged by the set itself):** `visibility` ≡ `retire_ready`
   extensionally (M-7). Also `st_addr_ready` vs `visibility` differ by exactly one conjunct and the
   set guards against merging them — reasonable — but the *pair* (identical) vs the *triple*
   (one-conjunct-apart) deserves one normative diagram/relationship line in Block §0.
2. **Duplicated specification (restated rules that should be single-homed + cited):**
   - **Five frontier definitions** are stated in full three times: Block §0 rows (≈150 lines), PSQ
     §3.8 (the declared "definition home"), Parent §3.4 table. Recommend: PSQ §3.8 = definitions,
     Block §0 = gloss + one-line cites, Parent §3.4 = consumer/producer table only.
   - **The squash fan-out contract** exists twice in full: Block §6.6 and Parent §3.2 (both call
     themselves "the fan-out contract"). Keep Parent §3.2 (row-level) and reduce Block §6.6 to a
     summary + cite.
   - **`sta_done` / M1 vacuity rationale** — one home (PSQ §3.4) + cites (see Clarity #2).
   - **ORB-deletion parentheticals** ("the ~~ORB~~ leg struck with the array (ADR 0044)") appear in
     ~40 places; the deletion record (PSQ §3.6) is the right home; elsewhere one-word cites.
   - **W-payload restatements** (Parent W-rows vs callee rows: `write_addr`, `write_data`,
     `generation_alloc`, `squash_cancel` …) are *deliberate* ("the restatement is the check", for
     the W-row census tool) — acceptable, but the file should say once that this duplication is
     intentional and machine-checked, so future passes don't "fix" it.
3. **Merge candidates (concrete):** (a) Block §2.2 + §2.4 + §2.6's three partially-overlapping
   constraint lists → one table with per-tier columns; (b) the four "[g-19]/[g-19b]/[g-19c]" and
   W4a/W4b attribution stories (currently told in PSQ §1.3, StoreUnit §1.2, RAW §1.1, Parent W4a/b,
   Block §3.6 — five tellings of one reconciliation) → one home (Parent W4b row) + cites; (c) the
   `is_frag1` saga (M5 → G-31/C-C23) is re-argued in seven files — the Block §2.1 note is already
   the designated home; the others should cite it in one line.
4. **Test-row duplication** (Block §7 bullets mirroring sub-block §6 rows) is deliberate
   (Block-level obligations vs file-level tests) and mostly cross-referenced; the risk is drift —
   the §20 G-25/ORB rows show the pattern working (both deleted together), so keep it.

---

## 7. Architecture soundness & functional correctness

**Sound (with the §2 caveats):**
- *Cflow/vector pipeline:* STA/LDU coalescing, per-cflow `write_addr`, per-entry `elem_to_cflow`
  in the PSQ buffer, reverse-bank-map partial writes with first-arrival initialization — a clean,
  implementable datapath; the shape-on-port ruling (M4) removes the last record-read hazard.
- *Ordering/repair:* complete-then-nuke (R5) + visibility-keyed RAW registration + R1-amended
  store-side retire gate is a coherent alternative to load-parking; the "keystone" release-vs-
  detection race is pinned (RAW §3.2 #1 timing note).
- *Squash/identity:* mark-and-drain + echo holds + liveness gate is stronger than typical; the
  set explicitly rejects and explains every weaker alternative (generation tags, FREE-path clears,
  pair keys).
- *TLBI:* stale-on-entry + mark-driven re-arm + epoch-as-generation-tag (G-10/G-30) is internally
  consistent across LRQ/PSQ/LoadUnit/StoreUnit/TB.
- *MDP:* StoreSet's invariant #1 (LFST ⟺ dispatched-but-not-translated) with three clear edges and
  the M11 uniqueness fix is correct as stated.

**Unsound / unproven as it stands:**
1. H-2 (liveness proof owed) and H-3 (commit gate unspecified) — the two places where the
   architecture's central safety/liveness claims terminate outside the set.
2. H-4 (pre-STA credit return edge) — a functional-correctness hole in wiring as declared.
3. H-5 (MB kill compensation routing to a deleted port) — a functional break in the vector
   completion path.
4. M-3 (four-vs-five mutators) would let a conservation test pass while replay-free leaks/over-
   returns credit — the very class the conservation assert exists to catch.
5. Everything else checked (credit arithmetic, forward/RAW matching, SC/AMO packages, NC one-shot,
   fault clips, first-fault truncation, vstart resume) is functionally coherent on its own terms.

---

## 8. Consolidated defect register

| ID | Sev | Where | Defect | Fix |
|----|-----|-------|--------|-----|
| H-1 | High | Block/Parent headers, ADR 0044 | "PROPOSED" ADR is normative throughout | one status everywhere |
| H-2 | High | PSQ §0/§3.5/§3.6, Block §0/§7 | Post-0044 liveness proof owed, undischarged | add proof obligation + test |
| H-3 | High | Parent §3.4, VSQ §3.2 | Commit gate interface/predicate unspecified in-set | state the ROB/Commit interface |
| H-4 | High | PSQ §3.7 vs Parent 8b/W20 | Pre-STA cancel-return payment edge has no transport | declare listener/row |
| H-5 | High | MB §3.3/§8#12 vs LRQ/Parent | `kill_real_complete` routed though deleted | reword to `kill_cflow`→`fu_real_complete` |
| M-1 | Med | StoreUnit §1.1, LoadUnit, TB §3 vs VectorLSQ | index-last vs time-last record-free edge | propagate U-F19 |
| M-2 | Med | LRQ §6, VSQ §2, LoadUnit, StoreUnit, TB | live `ls_insts[]`/`uops[]` references after SQ-Q19 | naming sweep |
| M-3 | Med | Block §0/§2.6, TB §4#4 vs PSQ §3.0 | 4-mutator vs 5-mutator (replay-free) | make it five; extend TB formula |
| M-4 | Med | RAW §3.4/§8, PSQ §3.9 | live "promotion fire" residue (site census 3 vs 2) | strike residue |
| M-5 | Med | Block §2.2/§2.4/§2.6 | `NSQSize` value owed; admission depends on it | derive or floor it |
| M-6 | Med | Parent §1.2b/§6/§7 | W-row count 45/46/47 self-disagree | recount once |
| M-7 | Med | Parent §3.4 | `visibility`≡`retire_ready` kept without equality invariant | assert equality or derive |
| M-8 | Med | VSQ §1.1/§3.2 vs Block §3.1 | seqnum "authoritative key" vs seqnum ban | reword to rob-keyed |
| L-1..L-6 | Low | various | stale wording: P0Slots "may overrule"; `{1,2,4,8} clamp`; "same write_addr call"; "re-declare execute row"; "uop-granular" headings; `mdp_wakeup` tid carrier | editorial sweep |

---

## 9. Recommended actions (priority order)

1. Land a **conforming pass** for ADR 0044 across all 15 files (H-1, M-2, M-3, M-4) and fix H-5,
   M-1 — these are all text-integration work, no design decisions needed.
2. **Grill the two owed items** (H-2 liveness proof obligation, H-3 commit-gate interface) — these
   are the only findings that need design rulings rather than edits.
3. Resolve H-4 (credit-return edge) and M-5 (`NSQSize`), M-7 (equality invariant), M-8 (retire key).
4. Then do the clarity/merge pass (§6): frontiers single-home, squash contract single-home, M1
   rationale single-home, live-rule-first rewrites of the worst sediment paragraphs (Block §0
   `is_before`, PSQ §3.7, LRQ §2/§3.5), W-count fix.

**Bottom line:** the LSQv2 architecture (cflow LSQ with credit metering, VSQ-id frontiers,
mark-and-drain squash, visibility-keyed RAW, NSQ-replay replacing the ORB) is sound and, in its
core invariants, unusually well defended. The document set is not yet consistent enough to
implement from: one half-landed ADR, one missing proof, one unspecified gate, and five live
contradictions stand between this set and "implementation-ready". All five contradictions are
mechanical to fix; the two owed items need rulings.
