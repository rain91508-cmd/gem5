# 2026-08-12 Plan-set: FP-ISA-review follow-up fixes (F2.1, F3.3, F1.3)

**Source:** `docs/reviews/review_2026-08-11-fp-isa-support.md` (21 findings
verified; response in `docs/reviews/response_2026-08-11-fp-isa-support.md`).
User approved D4 implementation (F3.2) 2026-08-12. Phase 1 analyzers completed
2026-08-12 on shared per-problem copies.

## GRILL CONSENSUS (2026-08-12, user-approved)

| Decision | Verdict |
|----------|---------|
| F2.1 | **Option (b)** — separate `_pending_cmt_write` slot (ADR 0011 extension). |
| F3.3 | **Add the 4 U<U constraints** AND **add a block test that activates the L1/L2 shift machinery** (covers the default-config coverage gap so the latent race becomes testable). |
| F1.3 | **Implement the template fix** — `flags = 0` in both fp.isa execute() templates + regen. |
| BGE_DEBUG | **Keep as-is** — established diagnostic pattern the workflow depends on. |

## Cross-fix conflict summary

| File | F2.1 | F3.3 | F1.3 | Resolution |
|------|------|------|------|------------|
| `o3/csr_file_cl.py` | **MECH** (cmt slot) | | | F2.1 owns |
| `o3/iew_cl.py` | **MECH** (wiring) | | | F2.1 owns |
| `o3/commit_cl.py` | **MECH** (call site) | | | F2.1 owns |
| `o3/write_back_cl.py` | **MECH** (rdy guard) | | | F2.1 owns |
| `o3/lq_core_cl.py` | | **MECH** (constraints) | | F3.3 owns |
| `pyisa/riscv/isa/formats/fp.isa` | | | **MECH** (execute init) | F1.3 owns |
| `pyisa/riscv/isa/isa_header.py` | | | **MECH** (regen) | F1.3 owns |

No file conflicts. All three merge independently; F1.3's `isa_header.py` regen
is the only generated-file touch. **No serialization required.**

---

## F2.1 — CSRFile.write shared-single-slot race (WriteBack vs Commit)

### Analyzer report (sa-csrfile-race-pymtl3, complete)

**Root cause.** Two writers target the SAME `_pending_write` slot in CSRFileCL:
WriteBack's `wb_csr_write` (no rdy guard, `write_back_cl.py:721-726`) and
Commit's `cmt_csr_write` (rdy-guarded, `commit_cl.py:1368-1372`), both wired to
`csr_file.write` (`iew_cl.py:401, 434-444`). `_write_method`
(`csr_file_cl.py:208-223`) overwrites without a guard. No `M<U` constraint
orders the two writers. **BUT the collision is NOT reachable same-tid /
single-thread**: MaxThreads=1; CL commit retires exactly 1 inst/cycle
(`rob_retire_count = 1`, commit_cl.py:1286) despite `commitWidth=8` param; CSR
ops serialize; ROB `wb_rob_update` is `@update_ff`-buffered 1 cycle; CSRFile
`@update_ff` consumes the slot before Commit's `@update_once`. **Reachable only
cross-tid in any MT config** (tid0 non-fcsr CSR completion × tid1 fflags-dest
retire, same cycle, one write silently lost). The documented exclusion
(`iew_cl.py:428-433`) is per-tid commentary, not a mechanism.

**Spec gap (flagged UP):** ADR 0011 (2026-07-15) single-slot rationale ("CSR
ops serialize, one in flight") covers only the WB writer. ADR 0007/D9
(2026-08-10) added the Commit writer (`cmt_csr_write` → `CSRFile.write`) but
never arbitrated the two writers onto the one slot. Grill-gate decision needed.

### Proposed mechanism (recommended)

**Option (b) — separate `_pending_cmt_write` slot** (analyzer recommendation):
1. CSRFileCL gains a second pending slot `_pending_cmt_write` + a
   `cmt_write`/extended method for Commit's fflags write (or Commit routes to a
   distinct method that writes the second slot).
2. The existing `up_csr_write` `@update_ff` consumes BOTH slots (no new
   `@update_ff`, no new constraint — implicit WR<RD orders each method).
3. WB keeps its slot + adds a defensive rdy guard at its call site.
4. Document as an **ADR 0011 extension** (two-writer slot discipline for
   D9's commit-time fflags write). Correct for both single-tid and MT; matches
   the D9 2W-port fflags-SRAM discipline.

**Rejected: Option (a) — M<U ordering constraint + WB rdy guard.** Orders the
two writers but they still share one slot → MT loss becomes deterministic, not
fixed. A WB guard merely shifts the loss. Not sufficient.

**Severity assessment:** MED (latent, MT-only). Not reachable in the current
MaxThreads=1 config. Fix is cheap and makes the model correct for MT.

### Validation set
- New CSRFile block test: fire WB-write + Commit-write same cycle (two-writer
  shape) → BOTH land.
- CSRFile block tests (11 + new), WriteBack (89), Commit, IEW CSR integration.
- `rv64uf/ud-p-fcmp`, `rv64uf-p-move`, `rv64mi-p-csr` (CSR-heavy), `rv64ui`
  regression (worker, det=0 seeds).

---

## F3.3 — LQCore L1/L2 shift-register cancel sites lack `U<U` ordering

### Analyzer report (sa-lq-cancel-u-pymtl3, complete)

**Root cause.** Six `_cancel_shift_speculation` call sites WRITE
`state_l1/l2_spec_shift_reg` (clear `valid`) but neither enclosing block is
ordered vs the shift pops `up_once_l1_shift`/`up_once_l2_shift` (which READ
`slot[0]` and fire `fu_early_complete`). Under random schedule (det=0),
pop-before-cancel fires a stale early-ack. Seqnum suppression (D4) catches only
the recycled-index case; the D5-stall case (same index, same seqnum) wakes a
consumer to stale data. det=1 masks it by fixing a favorable order. Q16
force-ack-clear HAS explicit `U<U` constraints (`lq_core_cl.py:2528-2529`);
the six cancel sites do not.

**KEY EMPIRICAL FINDING:** the shift machinery is **inactive in the default
config** — L1 shift depth = `L1_HIT_LAT - ISS_LAT = 0`, and the testbench
D-Cache never misses → L2 speculation never entered → **zero pops and zero
cancels** in ma_data/ldst/lbu across all seeds. The race is **latent even under
det=0** for the current test suite; it only activates with non-default
L1_HIT_LAT or L1-miss configs. Block-level probe confirms the defect is real
when activated: canonical fires stale `fu_early_complete` 12/12; constraint
set suppresses 5/5.

### Proposed mechanism (recommended)

Add to the existing `add_constraints` block (`lq_core_cl.py:2474`):
- `U(up_process) < U(up_once_l1_shift)`, `U(up_process) < U(up_once_l2_shift)`
- `U(up_once_load_translated) < U(up_once_l1_shift)`,
  `U(up_once_load_translated) < U(up_once_l2_shift)`
(minimal set is the two `up_once_load_translated` ones — `up_process <
up_once_load_translated` already exists transitively).

**Cycle check (validated):** load-path chain and shift chain are DISCONNECTED
in the LQCore DAG; no `UpblkCyclicError` for all four variants;
PendingVarCheckPass strict mode passes. LQCore 116/116, LSQParent 265/265,
worker runs green.

**Severity assessment:** LOW (latent — inactive in default config). Pure
hardening of the ADR 0033 §12 "pop is silent" contract. The coverage gap
(default tests never activate the machinery) is a separate follow-up.

### Validation set
- LQCore block tests (116), LSQParent (265), Testbench construction.
- Worker: rv64ui-p-ma_data/ldst/lbu, rv64uf/ud-p-ldst (det=0 seeds).
- Strict PVCP pass on LQCoreCL.
- **NEW coverage-gap test (grill-authorized):** add a block test that
  activates the L1/L2 shift machinery (e.g. `cfg_L1_HIT_LAT=3`/`L2_HIT_LAT=2`
  so L1 shift depth > 0 and the pop cycle collides with a completion/stall
  cancel), and assert the pop is silent (no stale `fu_early_complete`). This
  turns the latent race into a regression test. The analyzer's probe
  (block-level, 12/12 RACE on canonical / 5/5 NO_RACE with constraints) is the
  template.

---

## F1.3 — generated FP compare `execute()` references unbound `flags`

### Analyzer report (sa-exec-flags-pymtl3, complete)

**Root cause.** Generator-template bug: the `execute()` methods in `fp.isa`
templates (`FloatDeclare` and `FloatPhasedDeclare`) splice the `.isa` body
(`%(code)s`) with NO `flags = 0` init, while the sibling `compute()` template
injects `flags = 0` (fp.isa:134). The 9 compare bodies (Fle/Flt/Feq × s/d/h,
decoder.isa:2689-2838) legitimately use `flags |= 0x10` as their first touch —
safe in compute(), **UnboundLocalError in execute()**. Reproduced:
`Fle_s.execute(mock_xc)` → UnboundLocalError (compute() returns
`FpuCompareResult(result_0=0, flags=16)`). Clean bodies (fadd/fmul/fdiv/etc.)
use full assignment `flags = int(_r.flags)` — unaffected.

**Reachability.** LIVE on the simple-pipeline path (`use_phased` defaults
False → `riscv_executor_pyisa.py:313` calls `execute()`); LATENT for the CL
path (fu_pool_cl.py:702 uses `compute()`). No current test drives an FP compare
through simple-pipeline, but the bug is a live trap.

### Proposed mechanism (recommended)

Add `flags = 0` to the `execute()` in BOTH fp.isa templates (before
`%(code)s`), then regen `isa_header.py`. Mirrors compute()'s init; covers all
current + future FP bodies; touches only `.isa` generator source (never `out/`).
**Rejected: patch the 9 decoder.isa compare bodies** — fixes the symptom but
re-leaves the trap for future `|=` bodies.

**Severity assessment:** LOW-MED (real bug, live path, 2-line durable fix, zero
CL risk). Not YAGNI — the simple-pipeline harness is a live consumer; ADR
0012's "execute() dead for CL" framing does not extend to it.

### Validation set
- Regen idempotent; repro returns None, Rd correct for all 9 compares.
- Simple-pipeline rv64uf/ud-p-fcmp via execute() path passes.
- CL regression: rv64uf-p-* (11) + rv64ud-p-* (12) still PASS (Testbench).

---

## BGE_DEBUG cleanup (F2.5/F3.4) — OPEN DECISION

70 occurrences / 18 files (decode 10, rename 14, fu_pool 13, write_back 9,
dispatch 6, commit 6, lq_core 6, + 12 more), all env-gated `BGE_DEBUG`, plus a
`BGE_DBG` variant (write_back_cl:733). **The skill's own debugging workflow
depends on the `BGE_DEBUG` pattern** (analyzers add env-gated prints; the
F3.3 analyzer just used it). Stripping 70 occurrences would remove the
diagnostic infrastructure the workflow relies on. Options:
- **Keep as-is** (recommended) — established diagnostic pattern, env-gated
  (zero runtime cost when unset).
- **Consolidate behind a single `s._cfg_debug`** — clean but touches 18 files.
- **Strip all** — removes the workflow's diagnostic tool; not recommended.
