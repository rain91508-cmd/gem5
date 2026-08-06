# Plan-Set: rv64ui-p-sh IQ Deadlock (2026-08-05)

> **Topic:** rv64ui-p-sh TIMEOUT root cause + fix mechanism.
> **Phase:** 1 (analysis) → grill gate → 2 (implement).
> **Analyzers:** `iq-defectA` (DEFECT A hypothesis), `iq-drain` (hypothesis-agnostic).
> **Authoritative input for Phase 2 implementers** after grill-gate consensus.

## Grill-gate consensus (2026-08-05)

User approved, one decision at a time:

1. **Problem 1 — APPROVED (in-scope):** Remove all 3 Smrnimi CSRs
   (mnstatus 0x744 / mnepc 0x745 / mncause 0x746) from `_CSR_INFO` +
   fix the wrong comments. Keep machine counters (mcycle/minstret) — Spike
   implements those. This is the SOLE in-scope fix for Phase 2.
2. **Problem 2 — DROP spec-gap framing; re-evaluate post-fix:** the LSQ/SRE
   stall is unverified (fenced LSQ) and downstream of the wrong path. Do NOT
   open a spec-gap ticket now. After the mnstatus fix, re-run the full store
   regression; if any store test still fails, dispatch an LSQ analyzer
   (authorized to instrument the fenced LSQ) seeded by: *"what's stopping the
   LSQ from completing the ROB-head load?"*
3. **Problem 3 — DEFER; re-evaluate post-fix:** branch-IQ serialization wedge
   only manifests on the wrong path. Address only if a post-fix test exercises
   a stuck-CondBranch-wedges-cluster scenario.

**Phase 2 scope = Problem 1 only.** No cross-fix conflicts (single file:
`pymtl3/pyisa/riscv/riscv_isa.py`). Implementer copy: `sa-iq-defectA-pymtl3`
(Analyzer A's copy — print-only env-gated diagnostics, reproduced the TIMEOUT;
NOT `sa-iq-drain-pymtl3`, which has a schedule-perturbing `@update_ff` mutation
and did NOT reproduce). Post-validation, if the fix works, produce a short ADR
under `docs/superpowers/pyisa_Execute_Adaptation/adr/` recording "reject
Smrnimi to match Spike `--isa=rv64gc`" so the wrong-comment re-addition does
not recur.

## Phase 2 update (2026-08-05) — Problem 1 done; Problem 2 activated

**Problem 1 (mnstatus) — REALIZED, VERIFIED, STAGED.** Implementer removed
the 3 Smrnimi CSRs (only `riscv_isa.py` touched; machine counters kept).
Verified on canonical by a verification sub-agent: `csrwi mnstatus` @0x800000e0
traps → redirects to mtvec 0x800000e4 (matches Spike); first divergence
eliminated. No regression (add/jal/bne/lw PASS; FUPool 51 / Commit 65 /
CSRFile 11 / IQ 132 PASS; the IQ TypeError seen on the implementer's copy did
NOT reproduce on canonical — copy artifact). Staged: `git diff --cached` =
`riscv_isa.py` +14/−9. **NOT yet committed** (pending Problem 2 so the store
family lands together, or commit standalone per user preference).

**Problem 2 (correct-path LSQ stall) — ACTIVATED; deferral FALSIFIED.** With
Problem 1 fixed, sh still TIMEOUTs on a DIFFERENT deadlock on the CORRECT
path: stuck LDA load sn=2337, SRE boundary=2351, branch-IQ cluster 2 full
(8/8). The implementer hit the stop-rule (mechanism faithful, target still
fails) and reported a plan gap. This proves the grill gate's deferral
assumption ("LSQ/SRE stall only manifests on the wrong path") was WRONG — it
manifests on the correct path too. The "ADR 0034 spec gap" framing is also
unverified (the LSQ completion path was fenced, so root cause is unknown).

**USER DECISION (2026-08-05): UNFENCE ALL FILES.** The user lifted the fence:
analyzers AND implementers may now add env-gated diagnostics (and, post-grill,
apply approved fixes) to ANY file in their own copies — including the
previously-fenced `lsq_parent_cl.py`, `sq_store_cl.py`, `lq_core_cl.py`,
`free_list_cl.py`, `rename_cl.py`, `read_operand_base_cl.py`. The grill gate
still governs fix MECHANISMS before any code change. (This supersedes
handover §4's fenced-files list; status.md records the policy change.)

**Problem 2 next:** dispatch an LSQ analyzer on a fresh copy
(`sa-iq-lsq-stall-pymtl3`, which includes the staged mnstatus fix so the
correct-path deadlock reproduces) to answer *"what's stopping the LSQ from
completing the ROB-head load (sn=2337) on the correct path?"* — then propose a
fix mechanism → grill gate → implementer → verify → merge. The "Problem 2" and
"Problem 3" DEFER sections below are superseded by this update (Problem 2 is
now primary; Problem 3 branch-IQ wedge remains deferred unless the LSQ
diagnosis shows it's the culprit).

## Phase 2 update (2026-08-05) — Problem 2 mechanism AUTHORIZED

**Root cause (analyzer-verified, code-level):** stale StoreSet prediction.
The LFST entry for a store's SSID is populated at `fsm='executed'` (ADR 0024
D5) and **never cleared** (only squash-recomputed). So a load querying
`check_inst` at dispatch gets a producer seqnum for a store that has already
reached `executed` and already fired its one-shot `dependents_broadcast`. The
load's dependent-setup pathway then unconditionally sets `pending_producers=1`
([lsq_parent_cl.py](../../pymtl3/o3/lsq_parent_cl.py) `pending_insert_load_dependents_setup`),
but the producer will never broadcast again → `pending_producers` never
decrements → the load parks forever → ROB head stalls → branch-IQ cluster
fills → dispatch blocks → TIMEOUT.

**gem5 reference** ([store_set.cc](../../../../../o3/store_set.cc)): LFST is
populated at dispatch (`insertStore`, called from `MemDepUnit::insert`) and
cleared at store issue (`issued`, [store_set.cc:294-296](file:///home/cp/gem5/src/cpu/o3/store_set.cc#L294-L296)).
For a store, IQ-issue = STA = address translation. So gem5's invariant is:
*LFST valid ⟺ store dispatched but not yet issued (address not yet known).*

**AUTHORIZED MECHANISM (user-approved, grill gate 2026-08-05):** Reverse
ADR 0024 D5. LFST valid ⟺ store dispatched but not yet **translated** (CL
refinement: CL forwards on PA, so the prediction is needed exactly until PA
is known; after translation the `forward_query` scan + ADR 0027
`waiting_sq_idx` dynamic-dependency path resolve RAW). Plus an in-flight check
covering the dispatch→setup race. Plus an `sq_idx`-keyed LFST (no CAM).

The mechanism has five parts (functional spec — NOT a line-level diff):

1. **LFST keyed by `sq_idx`, not `seqnum`.** `state_LFST[ssid]` stores the
   producer's **SQ entry index** (not seqnum). `check_inst(pc)` 3rd return =
   `producer_sq_idx` (was `producer_seqnum`). Rationale: O(1) direct index
   into the SQ for both the dependent-setup and the clear — no O(SQ_size) CAM
   scan. HW-friendly (real LSQs use SQ pointers). `seqnum` is RETAINED as a
   tag for identity/recycle-guard and squash ordering; the LQ entry carries
   `(producer_sq_idx, producer_seqnum)`.

2. **LFST populate at dispatch.** `insert_store` (dispatch) calls a new
   `populate_lfst(ssid, sq_idx)` (replaces `issue_store` firing at
   `fsm='executed'`). Remove the `up_once_store_executed` → `store_executed`
   → `issue_store` call site at
   [sq_store_cl.py:1167-1181](../../pymtl3/o3/sq_store_cl.py#L1167-L1181).
   Overwrites any prior LFST[ssid] (youngest store wins — matches gem5).

3. **LFST clear at store address translation.** When the SQ entry hits
   `set_phys_addr` → `fsm='translated'`
   ([sq_store_cl.py:908-919](../../pymtl3/o3/sq_store_cl.py#L908-L919)), fire a
   new `clear_lfst(ssid, sq_idx)`. Guard: only invalidate if
   `validLFST[ssid] AND LFST[ssid] == sq_idx` (gem5-style — so a younger
   same-SSID store's entry isn't wrongly cleared). The SQ entry already
   carries its `ssid` (set at dispatch via `check_inst`), so the clear is
   CAM-free (direct index by ssid).

4. **In-flight check variant A at dependent-setup.** Replace
   `set_dependent_by_seq(producer_seq, lq_idx)` (CAM scan) with
   `set_dependent(producer_sq_idx, producer_seqnum, lq_idx)`: direct-index
   `sq[producer_sq_idx]`; set `dependents[lq_idx]` + `pending_producers=1`
   ONLY if `entry.valid AND entry.seqnum == producer_seqnum AND NOT
   entry.eff_addr_valid` (in SQ, same store, not yet translated). Otherwise
   SKIP `pending_producers` (the store has translated → `forward_query` +
   `waiting_sq_idx` handle RAW). The `seqnum` tag guards against recycled
   `sq_idx` slots (producer committed + slot reused on the STD-before-STA
   fast path). `lsq_parent_cl.py` `pending_insert_load_dependents_setup`
   calls this conditionally on the boolean return.

5. **Squash recompute — extend storeList to carry `sq_idx`.**
   `state_storeList_*` tracks `(seqnum, ssid, sq_idx)`. On squash, invalidate
   younger entries, recompute LFST[ssid] = `sq_idx` of the max-seqnum
   surviving store per affected SSID (seqnum still drives ordering; sq_idx is
   what gets stored). Same O(SQ_size) walk as today (squash is inherently
   O(SQ_size)).

**Invariant restored:** *LFST valid ⟺ store dispatched but not yet
translated. A load's StoreSet `pending_producers` stall is active only while
the producer's PA is unknown; once translated, the forwarding/dynamic-
dependency mechanism owns RAW resolution.*

**Scope guard — what NOT to change:**
- Do NOT touch the `forward_query` PA-based scan or the `waiting_sq_idx`
  dynamic-dependency path (ADR 0027) — those handle post-translation RAW.
- Do NOT remove `seqnum` from the SQ/LQ entries — it stays as the identity
  tag + squash-ordering key.
- Do NOT change `check_inst`'s SSIT logic or the violation-training path.
- Do NOT change the `dependents_broadcast` one-shot mechanism (it still fires
  at `fsm='executed'` to decrement `pending_producers` for loads that DID set
  it while the producer was pre-translation).

**ADR reversal:** This reverses ADR 0024 D5 (populate-at-execute →
populate-at-dispatch; no-clear → clear-at-translation; seqnum-keyed →
sq_idx-keyed). D5's rejection of populate-at-dispatch (line 100, *"LFST would
point to stores that haven't issued yet, causing loads to wait for stores
still in the SQ"*) was based on a wrong rationale — pointing loads at
unissued stores IS the LFST's purpose (gem5 does exactly this). A new ADR
under `docs/superpowers/o3_execute/adr/` will record the reversal at merge
(main agent drafts it).

**Repro recipe + validation test set:**
```
cd /home/cp/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=sa-iq-lsq-stall-pymtl3
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 _run_one_test_worker.py --max-cycles 5000 rv64ui-p-sh
# pre-fix  : TIMEOUT ~5000cy (correct-path deadlock, mnstatus fix present)
# post-fix : PASS (tohost=1)
```
- **Target:** rv64ui-p-sh → PASS.
- **Store family:** rv64ui-p-sb, rv64ui-p-sw → expected PASS (same root
  cause); report if any still TIMEOUT.
- **Regression neighbors:** rv64ui-p-add, -jal, -bne, -lw → still PASS.
- **Block tests:** StoreSet, SQStore, LQCore, LSQParent, IQ → no new
  failures (StoreSet tests will need updating if the `check_inst` return
  shape / `issue_store` interface changed — update them as test-infra
  mechanics, NOT mechanism changes).
- **Full rv64ui-p regression:** no new failures vs the 42 PASS / 4 TIMEOUT /
  1 FAIL baseline. Expect sb/sh/sw to flip to PASS; sd (DEFECT B) and
  fence_i unchanged.

**Stop rule:** if the faithfully-translated 5-part mechanism does not make sh
PASS, or regresses, or needs a 6th site, or flips a block-test assertion that
isn't a direct interface-shape consequence — report a plan gap immediately;
do NOT iterate the mechanism. **Hard budget:** 10 fix-test cycles.

## Analyzer convergence (both)

Both analyzers independently converged on the SAME first divergence and root cause:

- **DEFECT A is REFUTED.** The `paired_idx` STA→STD wakeup path in `mem_iq_cl.py`
  works correctly across squash — all 64 STA/STD pairs (128 entries) drained; the
  insert-sn set ≡ dealloc-sn set. The MemIQ is NOT the bottleneck. (Analyzer A)
- **First divergence vs Spike gold:** instruction #38, `csrwi mnstatus, 8`
  @ PC 0x800000e0 (encoding 0x74445073). **Spike traps** it
  (`exception trap_illegal_instruction`, epc 0x800000e0 → redirect to
  mtvec=0x800000e4). **CL does NOT trap** (executes it, falls through) → CL
  diverges onto a wrong path.
- **Downstream deadlock (symptom, not root cause):** the wrong-path execution
  leads to a memory-violation squash at cy≈1737 (redirect 0x800004E8) → SRE
  enters SQUASHING (boundary=3357) at cy≈1738 and never recycles. The ROB head
  stalls (a load `lh a4,0(sp)` sn=2249/2359 that cannot complete because the
  store `sh ra,0(sp)` @0x80000528 was never fetched on the wrong path → no
  SQ entry → no store-forward). Branch IQ (cluster 2) fills → dispatch FIFO
  blocked → rename stuck in Unblocking → TIMEOUT at 5000 cy.
- **Why the store tests specifically:** the riscv-tests startup sequence writes
  `mnstatus` deliberately to test trap handling; only tests that reach that
  startup path (the store tests) hit the divergence.

## Why mnstatus is currently legal (the bug)

Commit `3c14edda96` ("CSR validation refactor + trap redirect + SRE/LSQ fixes")
added Smrnimi CSRs to `_CSR_INFO` (`pymtl3/pyisa/riscv/riscv_isa.py:221-226`)
with the comment *"Spike implements these and the riscv-tests startup writes
mnstatus (0x744) during trap vector setup. Treat as M-mode read-write to match
Spike gold trace."* **This comment is factually wrong.** The Spike gold trace
proves `csrwi mnstatus, 8` **traps** as illegal_instruction under `--isa=rv64gc`
(Smrnimi is NOT enabled). The riscv-tests startup writes mnstatus precisely
*to exercise the trap* (mtvec is set to 0x800000e4 one instruction earlier).

The same commit also fixed the trap-redirect path (Commit §3.6 `cpu_trap` →
mtvec). The commit message itself records the store tests stayed failing
("4 FAIL sb/sh/sw/sd pre-existing checkpoint-restore bug") — so the mnstatus
addition never validated its premise; it was a mis-attribution. Fix C
(checkpoint-save timing) has since landed; the remaining sh TIMEOUT is the
mnstatus-induced wrong path.

**Trap-redirect path is confirmed in place (prerequisite for the fix):**
- `fu_pool_cl.py:590-610` — CSR legality check via
  `RiscvISA.validate_csr_access_for_prv`; on `_ok=False` sets
  `result.fault_detect=True`, `result.fault_type=FAULT_TYPE_ILLEGAL_INSTRUCTION`.
- `riscv_isa.py` `validate_csr_access_for_prv` rejects CSRs not in `_CSR_INFO`
  (`if csr not in cls._CSR_INFO: return (False, "CSR 0x.. not implemented", None)`).
- `commit_cl.py:960-1001` — on fault at commit head, sets `commit_trap_flag`,
  calls `s.cpu_trap(mce_fault, head.robhi_pc)`, retires the faulting head,
  schedules trap squash → redirects to mtvec.

So removing the 3 Smrnimi CSRs from `_CSR_INFO` makes `csrwi mnstatus` raise
illegal-instruction → FUPool flags fault → Commit `cpu_trap` redirects to
mtvec → CL matches Spike → no wrong path → no deadlock.

## Cross-fix-conflict section

**None.** Only one primary fix (in `pymtl3/pyisa/riscv/riscv_isa.py`). The
secondary items below live in different files (`int_iq_cl.py`, `rob_cl.py`)
and are recommended DEFERRED (they only manifest on the wrong-path execution
that the primary fix eliminates). No merge-order conflict.

---

## Problem 1 (PRIMARY) — Make `csrwi mnstatus` trap like Spike

### 1. Root cause
`mnstatus` (0x744), `mnepc` (0x745), `mncause` (0x746) are incorrectly listed
in `_CSR_INFO` (`riscv_isa.py:224-226`) based on a wrong comment. Spike
`--isa=rv64gc` does NOT implement Smrnimi; `csrwi mnstatus, 8` must raise
illegal_instruction. Because the CL treats it as legal, it diverges from Spike
at instruction #38, runs a wrong path, and eventually deadlocks.

### 2. Evidence
First divergence (both analyzers), ≤5 lines:
```
*** DIVERGENCE at instruction #38: PC mismatch ***
  Spike PC = 0x800000e4  (after csrwi mnstatus,8 @0x800000e0 trapped)
  CL    PC = 0x800000e0  (executed csrwi mnstatus,8 without trapping)
Spike trace: 0x800000e0 (0x74445073) csrwi mnstatus,8
             exception trap_illegal_instruction, epc 0x800000e0
             0x800000e4 (0x00000297) auipc t0,0x0   # trap handler entry
```
Canonical repro: TIMEOUT at ~5003 cy. (Note: Analyzer B's copy did NOT
reproduce — its BGE_DEBUG diagnostic mutated `@update_ff` state
(`s.state_dbg_cycle += 1`), perturbing the schedule. The implementer must use
**print-only env-gated diagnostics**; never mutate `@update_ff` state for
diagnostics.)

### 3. Affected block(s)/functions
- `pymtl3/pyisa/riscv/riscv_isa.py` — `_CSR_INFO` dict (remove the 3 Smrnimi
  entries) + fix the wrong comments at lines 221-223 and 309-310.
- NO change to `fu_pool_cl.py` (CSR legality check already correct).
- NO change to `commit_cl.py` (cpu_trap redirect already correct).
- NO change to `mem_iq_cl.py` (DEFECT A refuted).

### 4. Proposed mechanism (functional spec — NOT a diff)
**Remove the three Smrnimi CSR entries (0x744 mnstatus, 0x745 mnepc,
0x746 mncause) from `_CSR_INFO`** and correct the surrounding comments to
state that Spike `--isa=rv64gc` does NOT implement Smrnimi, so these CSRs
correctly raise illegal-instruction (matching the riscv-tests trap-handling
intent).

Invariant restored: *"An access to a CSR not implemented by the model's ISA
configuration raises an illegal-instruction fault"* — already the stated
policy at `riscv_isa.py:309-312`, but violated by the Smrnimi entries.

Functional effect: `csrwi mnstatus, 8` → `validate_csr_access_for_prv(0x744)`
returns `(False, ...)` → FUPool sets `fault_type=FAULT_TYPE_ILLEGAL_INSTRUCTION`
→ Commit `cpu_trap` redirects PC to mtvec (0x800000e4) and squashes younger
wrong-path instructions → CL follows Spike's path → no wrong-path memory
violation → no SRE/ROB/LSQ circular deadlock → sh completes.

**Scope guard:** remove ONLY the 3 Smrnimi entries. Do NOT remove the machine
counter entries (mcycle 0xb00, minstret 0xb02) added in the same commit —
Spike DOES implement those under rv64gc, so they are correctly legal.

### 5. Repro recipe + validation test set
Repro (canonical-equivalent copy, deterministic):
```
cd /home/cp/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=<copy-path>
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 _run_one_test_worker.py --max-cycles 5000 rv64ui-p-sh
# pre-fix  : RESULT ... cycles=5000 status=TIMEOUT
# post-fix : RESULT ... status=PASS (tohost=1, cycles < ~2000 expected)
```
Validation set the implementer must run:
- **Target:** rv64ui-p-sh → PASS.
- **Store family:** rv64ui-p-sb, rv64ui-p-sw → expected to PASS too (same
  root cause); report if any still TIMEOUT (would indicate a separate issue).
- **Regression neighbors:** rv64ui-p-add, -jal, -bne, -lw → still PASS.
- **Block tests (separate processes):** FUPool 51/51, IQ 132/132, Commit
  65/65, CSRFile 11/11 → no new failures.
- **Full rv64ui-p regression** (PYMTL3_SEED=0, max-cycles 5000): no new
  failures vs the 42 PASS / 4 TIMEOUT / 1 FAIL baseline. Expect sb/sh/sw to
  flip to PASS; sd (DEFECT B) and fence_i unchanged.

### 6. Spec/ADR ref + flags
- **Restores:** `riscv_isa.py` stated CSR-rejection policy (lines 309-312);
  FUPool Block Spec §2.4 (CSR legality); Commit Block Spec §3.6 (trap
  handling). Matches Spike `--isa=rv64gc`.
- **HARD-DECISION FLAG (grill):** this reverses a deliberate previous
  decision in commit `3c14edda96`. The previous rationale was based on a
  factually-wrong comment; the Spike gold trace contradicts it. The user
  must approve the reversal.
- **RISK FLAG:** the previous session attributed store hangs to "missing
  mnstatus." That hang was actually the broken trap-redirect (fixed in the
  same commit). The implementer must verify end-to-end that
  `FAULT_TYPE_ILLEGAL_INSTRUCTION` → `cpu_trap` → mtvec redirect does NOT
  hang (the path exists per `commit_cl.py:960-1001` but must be validated
  by the sh PASS). If sh still hangs after the fix, that is a plan gap —
  report back, do NOT iterate the mechanism.

---

## Problem 2 (SECONDARY — recommend DEFER) — ADR 0034 SRE recycle spec gap

Analyzer B flag: ADR 0034 §5 (SRE recycle race) does not handle the case where
the ROB head is stuck (e.g. by LSQ backpressure) and cannot drain past the SRE
boundary. SRE recycling depends on `committed_seqnum > boundary`; if the ROB
head cannot commit, the SRE is stuck in SQUASHING forever → circular deadlock
(ROB stuck → SRE can't recycle → LSQ can't drain → ROB stuck).

**Recommendation: DEFER to a separate spec-gap task.** This only manifests on
the wrong-path execution that Problem 1 eliminates. It is a real ADR 0034 spec
gap worth a follow-up grill, but pursuing it now would expand scope and risk
HW-unfriendly mechanisms. If the user wants it addressed now, it must be a
separate grill decision (it is a spec gap → grill trigger per the skill).

---

## Problem 3 (SECONDARY — recommend DEFER) — Branch-IQ serialization wedge

Analyzer A flag: `int_iq_cl.py` `up_process` branch-serialization
(`cfg_serialize_branches`, ~lines 905-953) lets a single stuck non-squashed
CondBranch block ALL younger branch entries from issuing, including
squashed-ready entries that should drain as NOPs. A single stuck instruction
should not deadlock an 8-entry cluster.

**Recommendation: DEFER.** Same reasoning as Problem 2 — only manifests on the
wrong path Problem 1 eliminates. Robustness hardening, not the sh root cause.

---

## Phase 2 implementer guidance

- **One problem only:** Problem 1 (remove 3 Smrnimi CSRs + fix comments).
  Problems 2 and 3 are NOT in scope unless the user explicitly authorizes.
- **Copy:** reuse `sa-iq-defectA-pymtl3` (Analyzer A's copy; its diagnostics
  are print-only env-gated and did not perturb the schedule — confirmed it
  reproduced the TIMEOUT). Do NOT use `sa-iq-drain-pymtl3` (Analyzer B's
  copy has the schedule-perturbing `state_dbg_cycle` mutation).
- **Diagnostics discipline:** print-only, env-gated behind `BGE_DEBUG`. Never
  mutate `@update_ff` state for diagnostics (Analyzer B's lesson).
- **Stop rule:** if the faithfully-translated mechanism (remove 3 CSRs) does
  not make sh PASS, or regresses, or needs a second site — report a plan gap
  immediately; do NOT iterate the mechanism.
- **Hard budget:** 10 fix-test cycles.

---

## Phase 2 update (2026-08-05) — Problem 3 mechanism (analyzer-verified)

**Status:** Problem 1 + Problem 2 VERIFIED + STAGED (not committed). Problem 3
analyzer complete; mechanism below pending grill-gate authorization.

### Problem 3 — LQ ring head-stuck-at-hole (rv64ui-p-sh FAIL@2277 + sb/sw TIMEOUT)

**Root cause (analyzer-verified, code + runtime evidence):** `commit_loads`'s
`@update_ff` pop loop **breaks** on an invalid (squashed) "hole" entry at the LQ
head instead of **skipping** past it
([lq_core_cl.py](../../pymtl3/o3/lq_core_cl.py) ~line 2355:
`if not entry["valid"] or entry["seqnum"] > cl_seq: break`). The head parks on
the hole forever; the tail keeps advancing and wraps around past the stuck head.
This corrupts the ring-buffer invariant (observed: `head=2, tail=3, count=30` —
`head<tail` but `count >> tail-head`). The `violation_check` scan uses
`[head, tail)` with a `break when local_idx == tail`, so in this malformed
wrapped state it visits **only the hole at the head** (1 entry) and misses all
30 valid younger loads. The store→load memory-ordering violation for test 22 is
therefore never detected, the stale load (0xaabb instead of 0x11) is never
re-fetched, and the store-forwarding check fails. sb/sw TIMEOUT because the
stuck head also blocks commit → ROB fills → deadlock.

**Evidence (≤5 lines, from BGE_DEBUG diagnostics in the copy):**
```
[BGE] load_translated lq_idx=1 seq=3124 pc=0x80000618 pa=0x80002008 sq_head=21 fwd_hit=False fsm_after=translated
[BGE] SQ violation_check CALL sq_idx=20 seq=3123 pc=0x80000614 pa=0x80002008 size=2 tid=0
[BGE] violation_check tid=0 store_seq=3123 store_pa=0x80002008 head=2 tail=3 count=30 found=False violator_seq=0
[BGE] dcache_resp DONE lq_idx=1 seq=3124 pa=0x80002008 data=0xaabb sext=0xffffffffffffaabb
```
- `HOLE-BREAK` fired **390** times (head stuck at 0 → 2: 114 at head=0, 276 at head=2).
- The load's `forward_query` missed because the older store's PA wasn't known
  yet at forward time (normal OoO); `violation_check` is the safety net, and it
  failed because the scan truncated to the head hole. Spike confirms the load
  should read 0x11 (forwarded).

**Affected block(s)/functions:**
- `lq_core_cl.py` — `up_clear` (`@update_ff`), the `commit_loads` pop loop
  (~line 2350-2367): **the fix site**.
- `lq_core_cl.py` — `up_once_violation_process` (~line 1395-1463): scan is
  correct for a well-formed ring; no change needed once the ring invariant is
  restored (the `lq_head` param of `violation_check` is dead — SQ passes the SQ
  idx and the scan uses `state_lq_head`; minor dead-parameter cleanup, not
  load-bearing).
- `sq_store_cl.py` — `violation_check` call site (~line 1065): unchanged.

**Proposed mechanism (functional spec — NOT a diff):**

**GRILL-GATE DECISION (2026-08-05): hole-skip + harden scan.** User approved
BOTH (a) the `commit_loads` hole-skip (root-cause fix) AND (b) hardening
`violation_check`'s scan to a full-`range(LQSize)` scan with `valid`/`tid`
guards (defensive, matches the snoop scan §3.7 pattern). Rationale: the scan's
fragility is a latent silent-failure risk; defensive hardening prevents future
bugs from masking violations. The O(LQSize)-per-call cost is acceptable because
`violation_check` fires once per store translation, not per cycle.

**Invariant to restore:** *`state_lq_head[tid]` always points at the oldest
VALID LQ entry for `tid` (or equals `state_lq_tail[tid]` when empty).* Squash
invalidates entries but does NOT advance the head (by design — holes are left
in place, count decremented at squash); therefore `commit_loads`, the sole
head-advancer, must keep the head advancing past holes.

**Part A — `commit_loads` hole-skip (root-cause fix).** Functional change to
`commit_loads`'s pop loop — distinguish three cases at the head each iteration:
1. head entry **invalid (hole)**: advance `state_lq_head` (mod
   `cfg_lq_per_thread`); do NOT decrement `state_lq_count` (already decremented
   at squash); do NOT free (already invalid); **continue** the loop (do not
   break).
2. head entry **valid and `seqnum ≤ youngest_seqnum`**: pop as today (free
   entry, advance head, decrement count).
3. head entry **valid and `seqnum > youngest_seqnum`**, or `count == 0`: break
   (unchanged).

Bounded loop (still capped at `cfg_lq_size` iterations) — cannot livelock.

**Part B — `violation_check` scan hardening (defensive).** Replace the
head/tail-bounded iteration (`local_idx = head; ...; if local_idx == tail:
break`) with a full `range(cfg_lq_per_thread)` scan + `valid`/`tid` guards,
matching the snoop scan §3.7 pattern:
- Iterate `for local_idx in range(cfg_lq_per_thread)`.
- Skip entries where `not entry["valid"]` OR `entry["tid"] != vtid` (the
  `valid` guard is the key robustness property — it makes the scan correct
  regardless of ring head/tail state).
- PRESERVE all existing overlap/seqnum/TSO logic unchanged: the PA-overlap
  check, the `seqnum > store_seq` (younger-load) filter, the
  `force_squash_per_tid` TSO latch, the `violation_found`/`violator_seqnum`
  capture, and the sticky-violation state set. Only the ITERATION SCHEDULE
  changes (full-range + guards vs head/tail-bounded); the per-entry check is
  identical.
- The `lq_head` parameter of `violation_check` becomes fully dead (the scan no
  longer uses it) — the implementer may keep it in the signature for interface
  stability (the SQ call site still passes it) or remove it as a test-infra
  mechanics cleanup; either is acceptable, no semantic impact.

With Part A, the ring stays well-formed so `violation_check`'s scan regains its
full window. With Part B, even if a future bug malforms the ring, the scan still
finds all valid younger loads. For test 22 the scan reaches lq_idx=1, detects
the PA overlap (younger completed load seq 3124 vs older store seq 3123, same PA
0x80002008), fires `violation_signal` → IEW squashes from the load and
re-fetches → the load re-executes with the store's PA now known → `forward_query`
forwards 0x11 → test passes. The same head-advance unblocks commit for sb/sw →
no TIMEOUT.

**Scope guard — what NOT to change:**
- Do NOT change the squash path (squash correctly invalidates entries +
  decrements count; the head-advance is `commit_loads`'s job).
- Do NOT change `forward_query` or the ADR 0027 `waiting_sq_idx` path.
- Do NOT remove the `seqnum > cl_seq: break` in `commit_loads` (that's the
  correct not-ready-to-commit break, distinct from the hole break).
- Do NOT change the per-entry overlap/seqnum/TSO logic in `violation_check` —
  only the iteration schedule (head/tail-bounded → full-range + guards).

**Repro recipe + validation test set:**
```
cd /home/cp/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-lq-ring-pymtl3
PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 _run_one_test_worker.py --max-cycles 5000 rv64ui-p-sh
# pre-fix  : FAIL exit=45 @ ~2277cy (test 22)
# post-fix : PASS (tohost=1)
```
- **Target:** `rv64ui-p-sh` → PASS.
- **Store family:** `rv64ui-p-sb`, `rv64ui-p-sw` → expected PASS (same root
  cause); report if any still TIMEOUT (would indicate a separate issue).
- **Regression neighbors:** `rv64ui-p-add`, `-jal`, `-bne`, `-lw` → still PASS.
- **Block tests:** LQCore, LSQParent, SQStore, StoreSet, IEW → no new failures.
- **Full rv64ui-p regression:** no new failures vs the 42 PASS / sb TIMEOUT /
  sh FAIL@2277 / sw TIMEOUT / sd FAIL / fence_i TIMEOUT baseline. Expect
  sh/sb/sw to flip to PASS; sd (DEFECT B) and fence_i unchanged.

**Spec/ADR ref + flags:**
- **Spec ref:** `LQCoreCL_SubBlock_Spec.md` §2 (`state_lq_head` = "Oldest load
  (commit pointer)"); §3.3 `violation_check` scans `[head, tail)`;
  `LSQ_Block_Spec.md` §1.3 (`commit_loads` pops head entries with
  `seqNum ≤ youngest_seqnum`; `ic_squash` invalidates entries tail→head). ADR
  0035 ("Consequences") explicitly states the StoreSet mechanism stays inactive
  until the LQ violation detector is fixed — this is that fix.
- **Spec-clarification flag (NOT a blocking gap):** the spec is implicitly clear
  (head = oldest load; the code comment at line 2313 documents holes are
  "skipped by the alloc pointer") but explicitly silent on `commit_loads`
  skipping invalid head entries. The fix follows directly from the documented
  invariant; recommend adding one sentence to §1.3/§2 stating `commit_loads`
  skips invalid (squashed) head entries to hold "head = oldest VALID load."
- **Tooling flag (IMPORTANT for the implementer):** in this Linux env,
  `run_o3_trace.py` loads **canonical** `o3/lq_core_cl.py`, NOT the
  `PYO3_PYMTL3_COPY` copy (verified: a module-top print in the copy fires under
  `_run_one_test_worker.py` but NOT under `run_o3_trace.py`). The implementer
  MUST use `_run_one_test_worker.py` for test verification (it loads the copy
  correctly). For tracing, use a wrapper that strips canonical from `sys.path`
  after `import pymtl3` then re-inserts the copy (the analyzer's
  `/tmp/run_trace_copy.py` pattern), OR add diagnostics to the copy and verify
  via `_run_one_test_worker.py` only. The bug is identical in canonical and the
  copy, so the diagnosis holds either way.
- **Secondary observation (separate grill decision):** `violation_check`'s
  `[head,tail)` scan is fragile — it silently truncates if the ring is ever
  malformed. The snoop scan (§3.7) scans the full `range(LQSize)` with `valid`
  guards and is robust. Making `violation_check` likewise scan the full ring
  (or bound by `count`) would be defensive hardening, but the primary fix is
  the `commit_loads` hole-skip. No HW-unfriendly mechanism in the proposed fix
  (bounded loop, O(LQSize) worst case, O(commits+holes) typical).

**Stop rule:** if the faithfully-translated mechanism (commit_loads hole-skip)
does not make sh PASS, or regresses, or needs a second site, or flips a
block-test assertion — report a plan gap immediately; do NOT iterate the
mechanism. **Hard budget:** 10 fix-test cycles.

**Copy:** `sa-lq-ring-pymtl3` (the analyzer's copy; inherits Problem 1+2 staged
fixes + the analyzer's BGE_DEBUG diagnostics, which the implementer may keep for
mid-flight confirmation; the main agent strips diagnostics at merge).
