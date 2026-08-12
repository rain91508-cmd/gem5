# 2026-08-11 Plan-set: rv64ui ISA TIMEOUT regression — iq_cl.py P2 fix

Arc: bisect + fix the rv64ui-p-* integration TIMEOUT introduced by the
cl_check cleanup commit `704298a34f` (P2 `iq_cl.py` rewrite). See
`2026-08-11-plan-set-fv-strict-clean.md` for the parent cleanup arc.

## Bisection result (2026-08-11, main agent + scan runners)

Full variant grid on `sa-rtbis-{a..k}-pymtl3` copies (`rv64ui-p-add` @20K cap,
det=1, seed=42; PASS ≈ 2002 cyc, TIMEOUT = stall):

| Copy | Composition | Result |
|------|-------------|--------|
| a | all @REG (`704298a34f`) | TIMEOUT (repro) |
| e | all @BASE (`658e19ed4d`) | PASS (2002) |
| f | P1 files {lq_core,lsq_parent,sq_store} @BASE | TIMEOUT → P1 innocent |
| b | P1+BIG4 @BASE, rest @REG | PASS → bpred∪P11 innocent |
| c | P1+bpred @BASE, BIG4+P11 @REG | TIMEOUT |
| d | P1+P11 @BASE, BIG4+bpred @REG | TIMEOUT → c∩d = BIG4 |
| h | **iq_cl.py @REG** only | **TIMEOUT ← sole culprit** |
| i | rob_cl.py @REG only | PASS (2014) |
| j | rename_map_cl.py @REG only | PASS (2014) |
| k | iew_cl.py @REG only | PASS (2002) |

**Conclusion: the regression is driven ALONE by `iq_cl.py` (P2).** No
interaction needed; rob/rename_map/iew each pass independently at REG.

## Problem IQ-STALL-1 — `_dispatch_method` drops the `-1 → Int` cluster normalization

### Root cause
The P2 rewrite changed `_dispatch_method` to bucket by
`cluster_id = P.get_cluster_for_opclass(op_class)` and route through
parent-level `iq_dispatch_fanout[cluster_id]`. For NoOp / No_OpClass
instructions (nops, `fence`) this returns **`-1`**. Python negative indexing
makes `iq_dispatch_fanout[-1]` alias `iq_dispatch_fanout[4]` = **MEM IQ**
(the fanout tuple is `(int, float, branch, vector, mem)`, `Cluster_Mem=4`).
Baseline routed `-1` → INT IQ via `_get_cluster_iq(-1)` → `else: return
s.int_iq`.

### Evidence (analyzer, on copy h = iq@REG + all-else@BASE)
- Routing `cluster_id < 0 → Cluster_Int` makes `rv64ui-p-add` **PASS in 2002
  cycles** (exact baseline); reverted copy TIMEOUTs. SCHEDHASH identical
  between h and e (`be649da42d9d`, nblk=90) → **data-routing bug, not a
  schedule-order bug** (Trap #13 ruled out).
- Stall point: last committed instr `add sp,ra,zero` @0x8000064c (seq 3025);
  next independent `li t2,32` @0x80000650 (seq 3026) never executes; ROB head
  stuck `seq=3026 rdy=False`; mispredict squash at bne (seq 3027) fires
  `ic_squash(3027)` but recovery never completes.
- Leak observed: mem IQ full (12/12) with issued-but-never-deallocated
  entries (the reset-vector `fence` @0x8000014c, pass/fail-path fences, nops);
  dispatch re-presents the same nop batch >1300×; `mem_iq.iq_dispatch(...) → []`.

### Affected block(s)/functions
Only `_dispatch_method` (the batched `iq_dispatch` CalleeIfcCL method) in
`src/cpu/pyo3/pymtl3/o3/iq_cl.py`. All other fanout index sites are safe
(audited): `fu_*_fanout[cluster_id]` receive `effective_cluster_id` (≥0);
`add_consumer/increment_src_count_fanout[...]` guarded by `cluster_id >= 0`.

### Proposed mechanism — REVISED (user direction 2026-08-11)
**User directed a two-part mechanism** (replaces the blanket `-1 → Int`
normalization): (A) NoOp → route directly to Int FU; (B) an op NOT supported
by any FU → decode error + raised as an exception, **handled at the FU**.

**(A) NoOp → Int FU.** In `_dispatch_method`, normalize `cluster_id < 0 →
P.Cluster_Int` BEFORE the small-CAM bucketing / `iq_dispatch_fanout` indexing
(copy line 248). Restores IQ_Block_Spec §5.1 ("Unmapped opClass → default
route to IntIQ") + dispatch_cl.py:808-818,990-997 precedent + the baseline
`_get_cluster_iq(-1)` → int_iq. `nop`→IntAluOp; `fence`/`fence.i`/`sfence.vma`
are `No_OpClass` with `compute` → complete benignly via Int-cluster compute
(matches baseline PASS). Also removes the `fanout[-1] == fanout[4]` negative-
index alias hazard.

**(B) Unsupported op → decode error + exception at the FU.** The decoder
never raises — an illegal encoding decodes to `Instruction('unknown')`
(`opClass="No_OpClass"`, category=None, **no `compute`**). Currently the
FUPool `_make_fu_operand_method` else-branch (fu_pool_cl.py:956-969) silently
completes it as a benign NOP. Mechanism: in that else-branch, discriminate the
illegal sentinel (`mnemonic == 'unknown'` / no `compute`) and set
`bundle.fault_detect=True; bundle.fault_type = FAULT_TYPE_ILLEGAL_INSTRUCTION
(=2)` → existing WriteBack→ROB→Commit trap path (mcause=2, mtvec redirect) —
already wired, no changes there. The benign `No_OpClass` ops with `compute`
(fence etc.) are untouched, so Part B cannot false-trap them. **Discriminator
must only fault the decoder's `unknown` sentinel** — NOT test-harness
`SimpleNamespace` mocks that also lack `compute`.

Invariant restored: every dispatched req's allocating cluster equals the
cluster stamped by dispatch (Part A), and no unrecognized instruction silently
mis-executes (Part B). No schedule change, no interface change, no new
constraint.

**Flags (from surface-mapping analyzer):**
1. **Spec-vs-code conflict (grill item):** FUPool_Block_Spec §1.5 (line 145)
   says the IQ should detect `opClass == No_OpClass` BEFORE getUnit and skip
   allocation entirely (NoNeedFU `fu_idx=-1` → direct_complete). **This was
   never implemented** in baseline or rewrite — the IQ always issues
   `fu_idx=0` and NoOps execute via cluster compute(). User's Part A (route to
   Int FU) matches the *implemented* architecture + IQ spec §5.1, NOT FUPool
   §1.5. Recommend: user's direction; the NoNeedFU skip would be a larger
   re-architecture (separate LOW).
2. **Part B is currently unreachable for rv64ui** (valid encodings only;
   `unimp` decodes as CSR → caught by existing legality trap). Part A is the
   actual TIMEOUT fix; Part B is defensive. Adjacent but distinct from the
   "LOW — Problem 1 CSR-trap follow-up" (CSR privilege/unknown-CSR vs.
   whole-instruction illegal).

### Repro recipe + validation test set
Repro (TIMEOUT before, PASS after):
```bash
cd /home/cp/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-rtbis-h-pymtl3
PYMTL3_SEED=42 PYMTL3_DETERMINISTIC_SCHED=1 \
  python3 tools/sched_bisect/pyo3_run_one.py rv64ui-p-add --max-cycles 20000
```
Validation (analyzer-verified passing with the diagnostic routing fix):
`rv64ui-p-add` (2002), `addi` (1134), `sub` (1986), `bne` (1691), `jalr`
(1170) — all exit=1; IQ block tests (`pytest pymtl3/o3-block-tests/IQ/`,
132 pass — regression protection; they don't exercise the NoOp path so not
primary). Full `test_riscv_tests_isa.py` rv64ui-p-* suite re-run after fix.

### Spec/ADR ref + flags
- **Spec:** `docs/block_spec_cl/IQ_Block_Spec.md` §5.1 line 512 — "Unmapped
  opClass → default route to IntIQ (R26 fix), not fatal error",
  `route_to_cluster` pseudocode `if c is None: c = Cluster_Int`. The P2
  rewrite violates this explicit spec sentence.
- **ADR:** ADR 0033 (global IQ ID / cluster routing) — the cluster-base
  scheme assumes the entry landed in the cluster stamped at dispatch; `-1`
  misrouting breaks that identity. ADR 0008 (cluster table) is the routing
  authority.
- **Flags:** code bug against a documented spec — **NOT a spec gap**, no
  hard decision, no HW-unfriendly mechanism. Fix is a one-line index
  normalization restoring baseline behavior. **No waiver needed.**

## Grill state (2026-08-11)

- Decision G1 (RESOLVED — user override): blanket `-1 → Cluster_Int` was
  REJECTED; user directed the two-part mechanism above (NoOp→Int; unsupported
  → decode error + exception at FU).
- Decision G2 (RESOLVED — user approved): the two-part mechanism as grounded
  by the surface analyzer — Part A in `iq_cl.py` `_dispatch_method`; Part B in
  `fu_pool_cl.py` `_make_fu_operand_method` else-branch. FUPool §1.5 NoNeedFU
  skip logged as a separate LOW (never implemented).
- Decision G3 (RESOLVED — user chose **Option B**): **true-NOP elimination
  after decode, no ROB slot.** Findings (analysis below):
  - **Current handling:** `add x0,x1,x2`/`nop`/`mv x0,x1` decode to
    `IntAluOp`; today they consume a ROB entry + rename srcs (no phys dest) +
    IntIQ entry + IntALU issue. `fd_inst_is_nop` is hardcoded `False`
    (decode_cl.py:1279); `is_nop` is never set.
  - **The NOP-bypass already exists in specs but is dead for RISC-V:**
    Dispatch §3.1 / Rename §3.7 / ROB §2.2 define NOP as `can_commit=1` +
    `executed=1` at insert, IQ-bypass, `recordProducer` no-op. FUPool §1.5
    NoNeedFU never implemented.
  - **True-NOP predicate (decidable in Decode):** `op_class in
    {IntAluOp,IntMultOp,IntDivOp} AND num_dests==0 AND fd_inst_fault is None
    AND not serialize_after AND not is_branch`. Sound (no fault potential,
    no PC effect, x0 dest already dropped at decode_cl.py:1189); excludes
    `jal x0`/`csrrw x0`/`beq x0,x0`/loads-into-x0; **cannot swallow illegal
    ops** (those are `No_OpClass`, not in whitelist).
  - **Orthogonal to Part A** (true NOPs are `IntAluOp`, never `No_OpClass`);
    **safe alongside Part B** (whitelist excludes `No_OpClass`).
  - **Two implementation options:**
    - **Option A (low-risk):** set `fd_inst_is_nop = is_true_nop`; existing
      NOP-bypass does the rest — no IQ, no phys-dest rename, `can_commit`+`
      executed` at insert, commit-through. Still consumes one ROB slot.
    - **Option B (user's literal "no ROB"):** drop the decode record
      (`dr_valid[i]=False`); Rename skips it; never renamed/ROB/dispatched.
      Verified robust in THIS model: ROB lookups are linear seqnum scans, not
      slot arithmetic; commit PC advances from head-entry pc+inst_size;
      `done_seqnum` uses "≤ N" semantics; squash-walk gap-tolerant; ckpt slot
      stored as tail_ptr. Costs: `bc_committed_pc` debug trace + Spike
      gold-trace diverge (debug only); ROB spec §3.6 `ckpt_slot_index`
      sentence becomes false; future seqnum-distance keyed logic needs gap
      awareness. **Not a test gate** (ISA Testbench gates only on tohost/
      exit_code).
  - **Flags:** (a) "No ROB entry" NOP elimination is a genuine spec extension
    (specified nowhere, forbidden nowhere) — user's wording goes beyond the
    specced NOP-bypass; (b) **hard decision** — Option A (ROB slot, zero other
    resources, spec'd, ~2-line predicate) vs Option B (no ROB slot, robust but
    touches implicit gap-tolerant invariants); analyzer recommends A first; (c)
    pre-existing Part A/B collision flagged: legal fences and illegal
    encodings SHARE `No_OpClass`, so Part B must disambiguate (fence→Int FU
    path; truly illegal→fault) — the NOP eliminator must NOT be the
    disambiguator.

## Authorized implementation (2026-08-11, grill consensus)

The implementer(s) will realize, in this order, on the shared copy:

1. **Part A — NoOp/No_OpClass → Int cluster** (`iq_cl.py` `_dispatch_method`,
   copy line ~248): normalize `cluster_id < 0 → P.Cluster_Int` BEFORE the
   small-CAM bucketing / `iq_dispatch_fanout` indexing. Restores IQ_Block_Spec
   §5.1 + dispatch_cl.py:818/997 + baseline. Removes the `fanout[-1]`→MEM alias
   hazard. Fences/fence.i/sfence.vma (No_OpClass, have compute) complete via
   Int-cluster compute (baseline PASS).
2. **Part B — unsupported-op → decode error + exception at the FU**
   (`fu_pool_cl.py` `_make_fu_operand_method` else-branch, lines 956-969):
   discriminate the illegal sentinel (`mnemonic == 'unknown'` / no `compute`)
   and set `fault_detect=True; fault_type=FAULT_TYPE_ILLEGAL_INSTRUCTION(2)` →
   existing WriteBack→ROB→Commit trap path (mcause=2, mtvec). **Must
   disambiguate legal fences (No_OpClass, have compute → execute benignly via
   the Int-FU/NoNeedFU path) from truly-illegal encodings (no compute →
   fault)** — do NOT fault a legal `fence`. Discriminator faults ONLY the
   decoder's `unknown` sentinel, never test-harness mocks.
3. **Part C — true-NOP elimination at decode (Option B, no ROB slot)**
   (`decode_cl.py`): set `is_true_nop` on the predicate `op_class in
   {IntAluOp,IntMultOp,IntDivOp} AND num_dests==0 AND fd_inst_fault is None
   AND not serialize_after AND not is_branch`; drop the record
   (`dr_valid[i]=False`) so it is never renamed / ROB-inserted / dispatched.
   ROB/commit/rename verified gap-tolerant (seqnum-scan lookups, head-pc
   commit, ≤N done_seqnum, squash-walk gap-tolerant, ckpt slot = tail_ptr).
   No test-gate impact (Testbench gates on tohost/exit_code only).
   **Orthogonal to Part A** (true NOPs are IntAluOp, never No_OpClass);
   **cannot swallow illegal ops** (whitelist excludes No_OpClass).

**Validation set:** rv64ui-p-add (2002), addi (1134), sub (1986), bne (1691),
jalr (1170) all exit=1; IQ block tests (`pytest pymtl3/o3-block-tests/IQ/`,
132); then the full rv64ui-p-* ISA Testbench suite (re-run after merge).

## Merge progress (2026-08-11)

- Grill complete (G1 override, G2 + G3 approved).
- Implementer realized Parts A/B/C on `sa-rtbis-h-pymtl3`, verified (repro
  TIMEOUT→PASS@1845; neighbors PASS; IQ 132; full ISA suite 48 pass).
- Merged to canonical (iq_cl surgical Edit preserving pre-commit formatting
  fix; fu_pool/decode copy), verified byte-correct, canonical imports.
- Verification sub-agent on canonical: `rv64ui-p-add` **PASS@1857** (was
  TIMEOUT@20000); addi/sub/bne/jalr PASS; rv64ui-p-* 47/48 (one pre-existing
  auipc default-schedule failure, passes det=1); changed-file block tests all
  PASS (IQ 132 / Decode 105 / Rename 84 / FUPool 51 / Dispatch 47 / WriteBack
  89 / ROB 59 / Commit 65); broad regression green (LQCore 116 / LSQParent 265
  / SQStore 117 / BPredUnit 93).
- **COMMITTED `a7706c1d1c`** (3 files, 109+/21-).
- Two PRE-EXISTING failures surfaced + logged in status.md (not caused by this
  fix): `rv64ui-p-auipc` tohost=3 under pytest default schedule (passes det=1;
  pre-fix it HUNG) and IEW `test_fence_complete_clears_lq_sq_fence_entries`.
