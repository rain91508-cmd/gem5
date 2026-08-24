# ANALYZER (Phase 1) — RECONCILED 6-part report: rv64mi-p-ma_fetch Int-IQ zombie deadlock

**Analyzer:** `sa-ma-fetch-timeout-pymtl3` (copy). **Status:** FINAL — prototype **validated** and
**reverted**; copy restored to clean baseline + inherited `MA_FETCH_ZOMBIE_DIAG` diagnostics, with
the bug reproduced (baseline deadlock confirmed post-revert). **Prepared for Phase-2 implementer.**

**Reanalysis directive honored:** user asked *"The ROB defines squash ranges which shall check the
IQ squashed entries and invalidate them. check again why this mechanism is not working correctly."*
This report answers that question directly (§1, §4) and bounds the empirically-validated C2b
prototype into a functional spec for the implementer.

> All cycle/seqnum evidence is from one deterministic run of the copy
> (`PYTHONHASHSEED=1 PYMTL3_DETERMINISTIC_SCHED=1 PYO3_PYMTL3_COPY=sa-ma-fetch-timeout-pymtl3`,
> rv64mi-p-ma_fetch, max-cycles 60000); structurally invariant across schedule seeds.

---

## 1. Root cause (conclusive)

**Blocking facts — combo, with the issued-skip as the true load-bearing element:**

1. The 24 Int-IQ zombie entries are **already `issued=True`** (selected once) and never delivered an
   architectural result, because the wrong-path redirect **dropped them in ReadOperand's in-transit
   buffer** (`ic_squash` marks `pending_fromiq`/`state_fromiq` squashed) after Select marked them
   issued but before FUPool ever computed — so **FUPool's `fu_real_complete` — the ONLY IQ-dealloc
   trigger (ADR 0033 §9) — never fires for them.**
2. Every squash enforcement point is keyed on **`seqnum > boundary/floor`** (ROB squash walk at
   boundary=1004; IEW `up_control` floors 1033/1054; FUPool `_ic_squash_method` marks only
   `boundary < seqnum <= max_seqnum` in-flight bundles) **or** on **re-selecting a not-yet-issued
   entry** (IQ SRE issue-time check `sre.state==SQUASHING and seqnum>boundary` → issue-as-NOP →
   Q12 fast `fu_real_complete`; `int_iq_cl.py` select skips `if not valid or issued`).
   The zombies are older-than-or-equal to every floor (seq 988 ≤ 1004; seqs 1008-1022 < 1033/1054)
   AND `issued=True`, so they fall outside **every** `seqnum > floor` and **every** `not issued`
   test.
3. The **user's ROB-invalidation model is the intended design but is not wired to the IQ slot**:
   the ROB squash walk (`rob_cl.py`, invalidate `seqnum > squashed_seqnum`) frees **ROB capacity**
   (sets `is_squashed/can_commit`), it does **not** dealloc the matching IQ entry; and the IQ's
   own SRE squash path (ADR 0034) is a **dynamic select-time check that can never fire for an
   entry already issued** (it never re-enters select).

**Conclusion: the real blocking facts are the issued-skip in the IQ select/SRE-squash path combined
with the dealloc-path being reachable only via `fu_real_complete`. A floor change alone does NOT
cure it** — even a floor lowered to `(committed, max_seqnum]` (plan-set Option 1) only makes
*not-yet-issued* entries issue as NOPs and fire Q12; the *already-issued* zombies still skip
select. The fix must give an already-`issued` entry a way to dealloc that is not gated on FU
completion of a compute it will never get and not floored at the redirect boundary.

---

## 2. Evidence (representative zombie lifecycle)

Representative seq **988** (`pc 0x276`, `valid=True, issued=True, was_squashed=False`) and seq
**1015** (`pc 0x292`, `issued=True, was_squashed=True`), trap boundary **1004**, redirect floors
**1033/1054**.

```
[FETCH_2MOD4]       pc=0x80000276 misa_c=1 -> decoded (no fault)     (valid RVC issued while misa.C still 1)
[FETCH_MISALIGN_FAULT] pc=0x80000276 misa_c=0 -> inject fault        (trap after csrci misa,4 commits)
[ROB SQUASH ENTRY]  cyc=828 boundary=1004 misaC=0  seq=988 pc=0x276 issued=True was_squashed=False ZOMBIE(2mod4)
[IEW_UP_CONTROL]    squash_seqnum(boundary)=1004 then 1033  (trap on j 0x276)
[INTIQ_RTC]         last fu_real_complete seq=1054        # after this, NO further IQ dealloc
[FUPOOL_IC_SQUASH]  completions stop at seq=953           # FUPool sees / completes only up to here
[ZOMBIE]            IntIQ issued-zombies=24
  idx=0 seq=988  pc=0x80000276 issued=True  ... sidx=23 seq=1022 pc=0x800002ae issued=True
ROB head pc=0x80000280 seq=1055 can_commit=False   (li gp,8 — blocked behind a 100%-full Int IQ)
```

**Does a FUPool record exist at squash?** **No.** FUPool's `_ic_squash_method` only sweeps bundles
it still holds in-flight (`boundary < seqnum <= max_seqnum`). The zombies never reached FUPool —
they were dropped in ReadOperand's in-transit buffer — so **there is no matching in-flight FUPool
record** at squash time, and FUPool therefore cannot fast-path-complete them. The sole IQ dealloc
trigger (`fu_real_complete`) that *would* reach an issued entry is FUPool's Q12, and it only fires
when a squashed entry is issued to FUPool — an event that never occurs for these issued-and-dropped
entries.

Gold (`spike-traces/rv64mi-p-ma_fetch.trace`): at `0x270` → `trap_instruction_address_misaligned,
epc 0x80000270, tval 0x80000276` → handler → PASS (`tohost=1`). So the CL **should** pass; it hangs
instead at 123 committed instructions (last committed `pc 0x8000027c` seq 1054).

---

## 3. Affected block(s)/functions

| Block | Function | Role in the bug |
|---|---|---|
| `int_iq_cl.py` | select / SRE issue-time squash (`int_iq_cl.py:783-850`, `:817`) | `if not valid or issued: continue` — **skips every issued entry**; the SRE check (`seqnum > boundary`) can only reach not-yet-issued entries. `_squash_method` is a no-op (`:678-679`). |
| `int_iq_cl.py` | `_fu_real_complete_method` (dealloc `:1313-1354`) | **Only dealloc trigger** (ADR 0033 §9); reached only by FU/LSQ-issued completion. Never fires for a dropped-issued entry. |
| `read_operand_base_cl.py` | `up_process` direct_complete / fu_operand handoff | The drop point: wrong-path in-transit entries are marked squashed by `ic_squash` and dropped **after** issued=True, before FUPool. |
| `iew_cl.py` | `up_control` squash fan-out (`:768-865`), `ic_squash_ro_*` buffer drop | Computes `max_sn` only from `seqnum > boundary` IQ entries; drops ReadOperand in-transit bundles. |
| `fu_pool_cl.py` | `_ic_squash_method` (`:1864-1988`) | Marks/squashes only `boundary < seqnum <= max_seqnum` **in-flight** bundles; no record for RO-dropped entries. |
| `commit_cl.py` / `rob_cl.py` | trap `squashAll` (`sq_seqnum=rob_head_seqnum-1`); ROB squash walk (`rob_cl.py`, invalidate `seqnum>squashed_seqnum`) | The user's "ROB invalidates squashed entries" — but it frees **ROB slots only**, never the IQ slot. |

---

## 4. RECONCILED mechanism (empirically validated — C2b)

### Which component class the validated prototype corresponds to

The taxonomy asked for: **C1** = boundary-floor change; **C2** = issued-entry invalidation on
squash (the user's "ROB checks IQ squashed entries and invalidates them"); **C3** = completion
guarantee (every issued entry that won't complete normally still fires `fu_real_complete`).

**The validated C2b prototype = C3 (completion-guarantee), implemented at the ReadOperand
completion site — NOT C2 and NOT C1.** Concretely, in `read_operand_base_cl.py` (env-gated
`C2B_PROTO`), at the `direct_complete(bundle)` site in `up_process` (the short-circuit that
bypasses FUPool for NoNeedFU / pre-exec fault / predicate-false issued entries), the prototype
additionally fired `completion_done(cluster_id, iq_local_id)` wired (`iew_cl.py`) into
`s.iq.fu_real_complete` — i.e. it triggered the ADR-0033 §9 sole dealloc for issued entries that
would otherwise **never** get a FUPool-owned completion. Net effect: the 24 issued zombies' Int-IQ
slots are freed through the standard dealloc path, the deadlock unblocks, and the ROB head
(`li gp,8`, seq 1071) retires.

### Relation to the user's model

- **The user's literal model (C2: "ROB shall check the IQ squashed entries and invalidate them")
  is NOT what C2b implements.** C2b does not touch the ROB→IQ invalidation path and does not
  invalidate entries at squash time. It guarantees **completion** so the existing dealloc fires,
  rather than the ROB invalidating the IQ slot.
- **Both restore the same invariant**, but they are different mechanisms: C3 makes the already-
  issued-but-dropped entry *complete* (so the sole dealloc trigger fires); C2 would *mark it free*
  at squash. The user's model is the more direct expression of the invariant ("no issued entry
  leaks an IQ slot as the ROB retires the matching wrong-path entry") but requires adding an
  ROB→IQ issued-entry invalidation path that ADR 0033/0034 do not currently define.

### Functional spec (invariant + approach) for the Phase-2 implementer

**Invariant to restore:** *Every IQ entry that is `issued=True` but will never receive a
FUPool/LSQ-owned `fu_real_complete` must still release its Int-IQ slot exactly once before the ROB
retires the matching (wrong-path) instruction. No issued entry leaks a slot because its
`fu_real_complete` is unreachable.*

**Approach (mechanism-level, not line-level):** Guarantee that the ADR-0033 §9 single dealloc
trigger is fired exactly once for every issued entry that completes (or is abandoned) through a
path that does not route back through FUPool's normal `fu_real_complete`. Concretely, the 
ReadOperand→IQ handoff that currently drops a squashed/abandoned in-transit issued entry must, in
that drop, fire the IQ's `fu_real_complete(cluster_id, iq_local_id)` (carried on the issue request),
so the entry deallocates + wakeup-broadcasts its (possibly empty) consumer_mask. This is a
**completion-guarantee**: instead of gating dealloc on FUPool re-compute, the completion is
synthesized at the point the issued entry leaves the Execute path. Required: the ReadOperand
completion/drop point; Optional: a floor change to also sweep late-arriving sub-boundary wrong-path
entries (defense-in-depth, not sufficient alone).

**Deliverable posture:** the copy does **not** retain the prototype (it is reverted); the Phase-2
implementer should build from this spec. If the implementer prefers to honor the user's literal
**C2** phrasing instead, the equivalent invariant is "the ROB squash walk that invalidates ROB
entries `seqnum > boundary` shall also invalidate/free the matching IQ entries that are
`issued=True` and never-completed," which requires a new ROB→IQ invalidation channel — that is the
ADR spec-gap flagged in §6.

### Validation that C2b is the minimal correct set

- `rv64mi-p-ma_fetch` **PASS** (deadlock broken; `# HALTED` after full completion, per C2b run).
- **No regression**: `jalr`/`bne`/`bge` (branch), `add`/`lui` (ALU), `fcvt` (FP) all PASS.
- **No block-test delta**: IQ block tests identical 119-fail/13-pass (pre-existing on clean
  canonical); FUPool block tests 50-pass/1-fail (single unrelated pyisa-integration test).
- `rv64mi-p-breakpoint` FAIL is **pre-existing and unrelated** (fails identically on baseline).

---

## 5. Repro + validation set (Phase-2 go/no-go)

**Repro (deterministic baseline deadlock — confirmed post-revert):**
```bash
cd /home/chenpeng/gem5
PYTHONHASHSEED=1 PYMTL3_DETERMINISTIC_SCHED=1 \
  PYO3_PYMTL3_COPY=/home/chenpeng/gem5/src/cpu/pyo3/sa-ma-fetch-timeout-pymtl3 \
  venv/bin/python3 src/cpu/pyo3/tools/sched_bisect/pyo3_run_one.py rv64mi-p-ma_fetch --max-cycles 60000
# baseline: hangs at 123 commits, last committed 0x8000027c (seq 1054). After fix: PASS (HALTED).
```

**Validation set:**
1. Target `rv64mi-p-ma_fetch` PASS at det=1 (seed default) — primary gate.
2. Full `rv64mi-p-*` suite + `rv64si-p-*` (16/17 → 17/17 for rv64mi) — no suite regression.
3. Branch regression: `rv64ui-p-jalr`, `rv64ui-p-bne`, `rv64ui-p-bge`; ALU `rv64ui-p-add`, `rv64ui-p-lui`; FP `rv64ud-p-fcvt`.
4. Block tests: `o3-block-tests/IQ/*` (must stay 119-fail/13-pass — no new failures) and `o3-block-tests/FUPool/*` (50-pass/1-fail).
5. Perm/seed sweep `PYMTL3_SCHED_PERM_SEED=0..39` + hashseeds 1..5 — confirm no schedule regression and no reintroduced hang.

---

## 6. Spec / ADR reference + flags

**Refs:** `block_spec_cl/IQ_Block_Spec.md`, `block_spec_cl/ReadOperand_Block_Spec.md`,
`FUPool_Block_Spec.md`, `O3_Execution_Spec.md`, `O3_Control_Spec.md`, `Fetch_Block_Spec.md §2.5`
(GRILL DECISION 3 — the documented misa.C IALIGN race); ADR `o3_execute/0033` (§9 IQ lifecycle
"deallocate at `fu_real_complete`"; §9/Q12 squashed fast-path; §10 FU/LSQ owns dealloc), ADR
`o3_execute/0034` (SRE lazy squash — dynamic select-time check; boundary floors), ADR
`o3_execute/0032` (`up_control` squash fan-out).

### FLAG — BUG FIX vs SPEC-GAP (report UP)

**This is a SPEC-GAP, not a plain code bug.** The design intent is unambiguous — the user's model
("ROB shall check the IQ squashed entries and invalidate them") states the correct invariant, and
ADR 0033 §9/Q12 *assumes* a squashed entry is re-selected at issue so the Q12 fast `fu_real_complete`
can free it. But ADR 0033 §9 and §13 (State B) define an issued entry as one that "does NOT
participate in issue arbitration again," and ADR 0034 defines the IQ squash check strictly as an
*issue-time* test. **No spec provision exists for an entry that is already `issued=True` when the
squash lands (dropped in ReadOperand before reaching FUPool)** — its `fu_real_complete` is
unreachable and there is no alternative dealloc path. The no-op `_squash_method` + issued-skip is
therefore not a deviation from a defined mechanism; the **mechanism for reclaiming an
issued-and-abandoned entry is simply absent from the spec.**

Two spec-resolving routes (route through grill):
- **Route A — completion-guarantee (matches validated C2b):** formally add to ADR 0033 the rule that
  the ReadOperand→IQ handoff must fire `fu_real_complete` for any issued entry it completes or drops,
  so ADR §9's single dealloc is closed. This is the validated, minimal, regression-free mechanism.
- **Route B — issued-entry invalidation (matches the user's literal model):** formally add to ADR
  0034 / ROB-squash spec an ROB→IQ invalidation channel that frees the matching `issued=True`
  never-completed IQ entries as the ROB squash walk retires them. Restores the user's invariant by
  invalidation rather than completion; a new dealloc path is needed.

**HARD DECISION for the user:** C3 (Route A — validated, minimal, no spec contradiction beyond
closing the Q12 gap) vs the user's C2 (Route B — matches the stated model but adds a new ROB→IQ
channel). Either fixes the deadlock; they differ in where the dealloc fires. Recommend **Route A
(C2b)** for minimality and because it reuses the ADR-0033 §9 trigger that already exists, but flag
that the user's C2 phrasing is the more direct statement of the invariant.

### Cross-fix note
This problem (IQ/FUPool/ReadOperand reclamation) is disjoint from `rv64si-p-dirty`
(LSQParent/Commit/DTLB) — implementable in parallel. Shared regression surface: `rv64mi-p-*` +
`rv64si-p-*`.