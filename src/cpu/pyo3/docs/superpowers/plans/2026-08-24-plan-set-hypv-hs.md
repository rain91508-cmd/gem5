# Plan-set: hypervisor `_hs` tests — S-mode medeleg delegation for LSQ-detected translation faults

**Date:** 2026-08-24 (session `debug2`)
**Status:** Phase 1 complete (2 analyzers + 1 mechanism-consistency follow-up) →
user grill in progress (G1 resolved by consistency check; pending consensus) → Phase 2 implement
**Analyzers:** `sa-hypv-hs-load-pymtl3` / `sa-hypv-hs-store-pymtl3`
**Gold traces:** `spike-traces/hypervisor-p-2-stage_translation_implicit_load_error_hs.trace`,
`spike-traces/hypervisor-svadu-p-2-stage_translation_implicit_store_error_hs.trace` (Spike `rv64gch`)

## User grill direction (2026-08-24) — incorporated

The user pushed on the mechanism before authorizing the fix:
> "the ROB keeps tracking the oldest fault/trap, and when it reaches the ROB head, the
> fault/trap will be taken. this should be similar: the fault is recorded, and CSR update
> only occurs at ROB head fault taken. check if FU path also follow this mechanism"
> "amend ADR only after we're aligned on the root cause and fixes"

A follow-up mechanism-consistency analyzer confirmed:
- **BOTH paths use the SAME "record at ROB, apply at ROB-head via `trap_write`" mechanism.**
  The ROB's shared oldest-non-squashed fault slot (`rob_cl.py` ~1668-1707, selection by
  `target_seq < slot.seqnum` at 1691-1694, squash-release 1594-1598) covers BOTH FU and LSQ
  faults. LSQ faults do NOT use a separate per-entry field.
- **The divergence:** FU builds its dict from **Execute-time pre-reads** (`inst.medeleg_pre`/
  `stvec_pre`/`mstatus_pre`/`priv_mode`, stamped on EVERY instruction by
  `read_operand_base_cl.py:216-251`), with full medeleg delegation + `_redirect` (fu_pool_cl.py
  1089-1128). WB builds the LSQ dict from **completion-time committed CSR reads** (`s.csr_read`,
  write_back_cl.py:899-927) and does **no medeleg delegation**.
- **Fix direction (G1 resolved):** mirror the FUPool delegation branch in WB, using the **same
  Execute-time pre-reads** (not completion-time CSR reads). The pre-reads are already stamped on
  the mem-cluster inst; the natural carrier is the `inst` the mem cluster already processes,
  forwarded via the established `wb_rob_update_trap_updates` dict path (dicts are unbounded —
  adding keys is free).
- **RESOLVED (follow-up #4, user's serializing-CSR claim VERIFIED):** the user argued the snapshot
  is unnecessary — "if a CSR write affects following instructions it should be serializing (squash
  following) or renamed (fflags); so if the load reaches ROB head, no CSR it reads changed; reading
  at ROB head == reading at execute." **VERIFIED CORRECT:**
  - Every CSR op is `IsSerializeAfter` + `IsNonSpeculative` (decoder.isa:9139-9177), holds in the
    IQ until `nonSpecInstReady` at ROB head, commits, then **squashes + re-fetches all younger**
    (Commit `squashAfter`, commit_cl.py:1721-1733 + 801-827). A faulted `hlv.w` surviving to ROB
    head was re-executed AFTER the CSR write took effect → Execute-time pre-read == committed state
    at fault-take.
  - The residual divergence case (non-serializing, non-renamed CSR write landing between the load's
    surviving execution and its fault-take) is **architecturally unreachable** — the only CSR-write
    path is gated behind `IsSerializeAfter`+`IsNonSpeculative` for every CSR op, and fflags/fcsr
    (renamable) cannot change fault-handling CSRs.
  - **The bug is NOT a snapshot-consistency bug** — it is a **missing delegation branch in the
    wrong place**: the snapshot already exists (`inst.medeleg_pre`/`stvec_pre`,
    read_operand_base_cl.py:245-249) and the delegation logic exists in FUPool (fu_pool_cl.py
    1077-1141) but is **unreachable for LSQ-detected faults** (`hlv.w`'s fault rides
    `bundle.fault_info` with `fault_detect` NOT set → FUPool branch never runs; WB builds the dict
    with hardcoded `PRV_M=3`, write_back_cl.py:883-938).
  - **Fix SIMPLIFIED (per user):** add the medeleg delegation branch to the WB LSQ-fault dict
    builder, reading **completion-time committed CSR state** via the existing `csr_read` (medeleg
    0x302, stvec 0x105 — same call already used for mstatus): when `trap_prv != M && (medeleg >>
    fault_code) & 1`, write scause=0x142/sepc=0x141/stval=0x143 + S-mode mstatus SPP + `PRV: S` +
    `_redirect: stvec` (mirror fu_pool_cl.py:1089-1128). **No new bundle/dict fields, no interface
    change.** Makes the S-mode `check_fault` handler reachable → PASS.
- **NEW spec-gap flag (from follow-up):** ROB_Block_Spec §2.2/§1.7 has NO `trap_updates`/shared-
  fault-slot/`robhi_trap_updates` — it is a CL-only extension under ADR 0040 (`Status: Accepted,
  pending implementation`). Commit_Block_Spec §3.6 still lists `cpu_trap` (pre-ADR-0040); Commit
  currently calls BOTH `trap_write` AND the residual `cpu_trap` redirect (commit_cl.py:1409-1415).

---

## Problems (both FAIL exit=5 at det=1)

- **P-A `hypervisor-p-2-stage_translation_implicit_load_error_hs`** — exit=5 (test_num 2), ~1369/1493 cyc.
- **P-B `hypervisor-svadu-p-2-stage_translation_implicit_store_error_hs`** — exit=5 (test_num 2), ~1493/1495 cyc.

Both are `_hs` (S-mode/HS-privilege, trap **delegated via medeleg** to S-mode) variants of the
hypervisor two-stage-translation tests. The non-`_hs` siblings PASS (they trap from M-mode).

---

## Phase 1 analyzer findings (converged — SAME root cause, ONE site)

### Root cause
The guest-page-fault is **correctly computed and encoded** by the TB two-stage walker
(`fault_code` 0x15 load / 0x17 store, `fault_addr`=GVA, `fault_addr2`=faulting-PTE-GPA>>2,
`fault_inst`=0x3000/0x3020) and reaches the ROB. But the trap-taken **state update for LSQ-detected
translation faults is built in `write_back_cl.py` with a hard-coded M-mode dict**
(`MISCREG_PRV_KEY: 3`, `mcause@0x342`, no `scause@0x142`/`sepc@0x141`/`stval@0x143`/`htval`/`htinst`,
no `_redirect`) and **no `medeleg` delegation check**. The trap redirect to `stvec` happens (via
Commit's mode-aware logic), so execution lands in the test's `check_fault` handler at `stvec` — but
`scause` is never set to the expected 21/23, so `bne t0, 21 → fail` (gp=5 → exit=5).

The FUPool already implements the correct delegated-S-mode mechanism (for FUPool-computed faults),
but the LSQ store/load translation-fault path **bypasses FUPool entirely** (`bundle.fault_detect`
from the LSQ FaultInfo; FUPool result has `_any_trap=False`) and is routed to WB, which lacks it.

### Evidence (from analyzers)
- Store: `fc=0x17 cur_prv=1 medeleg=0x800000 addr=0x80000000 addr2=0x20001004 inst=0x3020 ->dict_prv=3`
  (bit 23 IS set, yet PRV_M dict). CL: `hsv.w` → `check_fault` `csrr t0, scause` reads **0** → `bne` → fail.
- Load: `fc=0x15 cur_prv=1 medeleg=0x200000 ->dict_prv=3` (bit 21 set, same). CL:
  `hlv.w` commits normally (t2=0) → `csrr scause`=0 → `bne` → fail.
- The non-`_hs` siblings pass: they trap from M-mode (`cur_prv=3`, `medeleg=0x0` → M-mode dict is correct).

### Affected block(s)
- **`pymtl3/o3/write_back_cl.py`** — LSQ-fault dict builder (`up_process`, ~lines 875-957):
  the `_trap_d is None and _bfi2.fault_valid` branch. THE missing site.
- (`pymtl3/o3/fu_pool_cl.py` lines 1061-1112 — the canonical delegated-S-mode pattern to mirror.)
- (`pymtl3/o3/read_operand_base_cl.py` lines 233-249 — already stamps `inst.medeleg_pre`/
  `inst.stvec_pre`/`inst.mtvec_pre`/`inst.mstatus_pre` on EVERY instruction.)

### Spec/ADR reference + flags
- Plan `2026-08-13-plan-set-syslevel-extensions.md` §Problem HYPERVISOR line 278: "`_hs` delegates
  causes 0x14-0x17 via medeleg → scause/stval+htval/htinst". The code only does this in FUPool.
- **ADR 0040** (`0040-csr-sfu-architecture.md`): Mechanism 1 (ECALL/EBREAK, line 125) HAS the
  `medeleg → S-mode` branch. **Mechanism 2 (fault-taken, line 134) specifies only the M-mode dict**
  (`priv=M`) and is **silent on delegation**. The FUPool implementation already does delegation for
  M2's fault-taken update (line 1073+). **Spec gap (mild):** ADR 0040 Mechanism 2 should be extended
  to state the delegated-S-mode variant for LSQ-sourced faults — the natural completion of what the
  plan + FUPool already do. **Grill item.**
- **Hard decision:** how do the Execute-time pre-reads reach the WB LSQ-fault branch (WB has no
  `inst` reference). **Grill item** (see Cross-fix conflicts).
- **HW note:** medeleg check + dual (M/S) trap-state dict is standard, combinational, RTL-friendly.
  No unbounded loops / polling.

---

## Proposed mechanism (unified — one fix, two tests)

**Invariant restored:** *every exception, regardless of source (FUPool-computed OR LSQ-detected
translation fault), taken from S/U privilege whose `medeleg` bit for the fault code is set, must be
taken in S-mode: `scause`=fc, `sepc`=fault PC, `stval`=fault_addr, `sstatus.SPP`=current_priv,
PRV stays S, redirect to `stvec` (mode-aware vectored), with hypervisor fc 0x14-0x17 also writing
`htval`/`htinst`.*

**Mechanism (one site in `write_back_cl.py` — SIMPLIFIED after follow-up #4), consistent with the
ROB record-at-execute/apply-at-head mechanism and the serializing-CSR invariant:**

1. In the WB LSQ-fault dict builder (`write_back_cl.py:883-938`), after computing `_trap_prv` and
   `_mst_m`, add the **medeleg delegation branch**:
   - Read completion-time committed `medeleg` (0x302) and `stvec` (0x105) via the SAME existing
     `s.csr_read` the block already uses for mstatus (line 914) — safe because serializing CSR
     writes guarantee a faulted load at the ROB head re-executed after any CSR write it depends on,
     so completion-time == Execute-time (user's invariant, verified).
2. If `_trap_prv != M (3)` AND `(medeleg >> fault_code) & 1` (fc 0x14-0x17 for these tests), build
   the **S-mode dict** mirroring FUPool's branch (fu_pool_cl.py:1089-1128):
   - `0x142` (scause) = `_mcause`
   - `0x141` (sepc) = fault PC (Commit fills mepc@0x341 for the M-mode path; S-mode uses sepc@0x141)
   - `0x143` (stval) = `_bfi2.fault_addr`
   - `0x643` (htval) = `_bfi2.fault_addr2`, `0x64A` (htinst) = `_bfi2.fault_inst`
   - sstatus SPP = current_priv (S-mode mstatus RMW mirroring the M-mode `_mst_m` build)
   - PRV stays S (do NOT set `MISCREG_PRV_KEY: 3`)
   - `"_redirect"` = mode-aware `stvec` (vectored `stvec & ~3 + 4*_mcause`, else `stvec & ~3`)
3. Else (non-delegated): keep the existing M-mode dict unchanged (all non-`_hs` tests,
   `rv64si-p-*`, `rv64mi-p-*` untouched).

The ROB already records + applies both paths via the SAME shared oldest-non-squashed fault slot
and `trap_write` at ROB-head (commit_cl.py:1372-1408) — **no ROB/Commit change needed, no new
bundle/dict fields, no interface change**.

---

## Fault/trap path audit (follow-up #5 — user requested alignment across ALL paths)

Full inventory of every fault/trap path's trap-dict source:

| # | Path | Dict built | CSR source | medeleg delegation |
|---|------|-----------|-----------|--------------------|
| 1 | FUPool return (SRET/MRET/MNRET) | FUPool `fu_pool_cl.py:997-1041` | Execute `inst.*_pre` | N/A (return) |
| 2 | FUPool fault (ECALL/EBREAK/WFI/illegal/CSR/TVM/TSR) | FUPool `fu_pool_cl.py:1042-1141` | Execute `inst.*_pre` | ✅ full (1089-1128) |
| 3 | LSQ store translation fault | **WB** `write_back_cl.py:883-938` | completion read, **hardcoded PRV_M** | ❌ |
| 4 | LSQ load translation fault | **WB** (same `_bfi2` branch) | same | ❌ |
| 5 | direct_complete pre-exec fault | **WB** (same branch) | same | ❌ |
| 8 | I-fetch fault (ROB insert) | **WB** (same branch) | same | ❌ |
| 6 | Interrupt | **none** — TB `cpu_trap` mutates CSR directly | committed (TB) | TB-owned |
| 7 | MCE noCapableFU | **none** — TB `cpu_trap` | hardcoded sentinel | not delegable (OK) |

**Verdict:** Paths 3/4/5/8 converge on the single WB `_bfi2` branch (`write_back_cl.py:883-938`) —
the ONLY dict-building path missing delegation + using a divergent source. Paths 1/2 are internally
consistent (Execute snapshot + full medeleg). Interrupt (6) + MCE (7) are TB-owned violations of
ADR 0040 "core owns trap state" — larger follow-on scope, not this fix.

**Attribution (follow-up #6):** paths 1/2 are the ADR 0040 trap/return compute inside the shared
BRANCH-cluster `fu_operand` method (`fu_pool_cl.py:1796`, gated by `_any_trap`, labeled "CSR SFU —
trap/return state update" at :920) — there is no fu_idx/CsrSFU gate. In effect paths 1/2 = **CSR SFU
paths** (FUPool-implemented, CSR-SFU-semantics); the alignment target is the delegation branch at
**`fu_pool_cl.py:1089-1128`** (the CSR SFU's path-2 medeleg logic).

**Data-availability note:** the bundle carries `wbinfo` but NOT `inst`, so the Execute-time `*_pre`
snapshots do NOT reach WB today. Per the serializing-CSR invariant (verified follow-up #4),
completion-time committed CSR read == Execute-time, so the WB fix does NOT need the snapshot
transport — it can use the existing completion-time read. This dissolves the audit's "blocker" for
the approved fix.

## ROB-head CSR-update generation (USER DIRECTED 2026-08-24 — full refactor)

The user directed the **FULL refactor**: move per-CSR trap-update dict GENERATION from BOTH WB
and FUPool into a **head-time generator** at the ROB-head fault-taken point in Commit. WB/FU/LSU
only forward the necessary fault info to the ROB for record; the generator builds the dict at
head from the recorded FaultInfo + `robhi_pc` + committed CSR state.

**Design (from the follow-up analyzer, authorized):**
- **Where:** a new `@update_once` generator in `commit_cl.py` at the §3.6 fault-taken point
  (the `_head_trap_updates` block ~1372-1415), reading committed CSR state via a **new
  Commit→CSRFile `csr_read` port**, writing the dict to `trap_write` (same-cycle CalleeIfcCL).
- **What the ROB records:** unchanged shape — the shared per-thread oldest-non-squashed fault
  slot + per-entry `fault` (FaultInfo already carries fault_code/addr/addr2/inst). Return-vs-
  exception discrimination via the existing `fault_code==0 ⇔ return` convention. **No new ROB
  fields.**
- **What WB/FU/LSU forward:** already forwarded — `FaultInfo` via `wb_rob_update_fault`
  (populated for ALL paths: FUPool faults, LSQ load/store, direct_complete, I-fetch).
- **Per-type handling:**
  - FUPool-computed faults (ecall/wfi/illegal/CSR/ma-fetch): the head generator re-derives the
    dict from `head.robhi_fault` + `robhi_pc` + committed `csr_read` (medeleg/stvec/mstatus/PRV),
    mirroring `fu_pool_cl.py:1042-1141` (incl. S-mode medeleg branch + `_redirect`). The FUPool's
    `inst.*_pre` dict compute is **deleted** (paths 1/2 exception dicts move to head).
  - Returns (SRET/MRET/MNRET): **stay at FUPool** (Mechanism 1, fc=0, redirect to mepc) — they are
    not faults, don't ride the fault slot, and moving them buys nothing. Applied at head unchanged.
  - LSQ/direct_complete/I-fetch faults: generate at head from slot FaultInfo + `robhi_pc` +
    `csr_read` — this FIXES the missing medeleg delegation + the sepc@0x141 gap.
- **sepc gap RESOLVED:** `robhi_pc` is the fault PC; the generator fills `0x141` (sepc) for the
  delegated-S case (and 0x341 mepc from the same `robhi_pc`).
- **Serializing-CSR invariant:** naturally satisfied — generation reads the same committed
  CSRFile `trap_write` writes into; a faulted instruction surviving to head re-executed after
  any serializing CSR write (verified G1), so committed == execute.
- **Squash-safe:** generation at head from the surviving slot means no speculative dict ever
  exists (strictly safer than today's FUPool/WB compute-for-wrong-path).
- **Interrupt (6)/MCE (7):** stay TB-owned, out of scope (already TODOs in status.md).

**Blocks that change:**
- `commit_cl.py` — new head-time generator + `csr_read` port; gate the residual `cpu_trap`
  fallback so it becomes a pure redirect-no-mutation when the generator runs.
- `write_back_cl.py` — delete the `_bfi2` dict builder (~883-1032) AND the FUPool-dict forwarding
  becomes just forwarding `fault_info`/`trap_updates` (returns still carry their Mechanism-1 dict).
- `fu_pool_cl.py` — delete the exception/fault dict compute (paths 1/2 exception side); KEEP the
  return (SRET/MRET) dict compute.
- `csr_file_cl.py` — wire `read` to Commit (verify port exists).
- `iew_cl.py` — wire the new Commit `csr_read` port.
- `rob_cl.py` — unchanged.

**Risk/regression surface:** the FUPool exception-dict deletion touches paths 1/2 heavily
exercised by `rv64si-p-*`/`rv64mi-p-*` — the head generator must mirror the mstatus RMW exactly
(UXL/SXL WARL preservation at CSRFile `trap_write` 0x300, `_redirect` key, `fault_code==0 ⇔
return` redirect). Gate the `cpu_trap` fallback so it doesn't double-apply.

## Cross-fix conflicts / implementation decisions (GRILL ITEMS)

Both problems share the SAME one-site fix — no conflict between P-A and P-B (one implementer).
The consistency follow-up **resolved G1** in favor of the Execute-time pre-reads (mirroring the FU
path), consistent with the shared ROB mechanism. One implementation decision remains (carrier), and
G2 (ADR amendment) is deferred until the user confirms alignment.

### G1 — How the delegation inputs reach the WB LSQ-fault branch (RESOLVED — no snapshot needed)
Four verification rounds resolved this. The user's serializing-CSR claim held: CSR writes are
`IsSerializeAfter`+`IsNonSpeculative`, squash+refetch younger at commit, so a faulted load at the
ROB head re-executed after any CSR write it depends on → **completion-time `csr_read` == Execute-time
pre-read by construction**. The residual divergence case is architecturally unreachable. **Decision:
no snapshot carry — read completion-time committed CSR state via the existing `csr_read`** (medeleg
0x302, stvec 0x105) in the WB LSQ-fault builder. No new bundle/dict fields, no interface change.

### G2 — ADR 0040 Mechanism 2 spec-gap (SPEC GAP — DEFERRED per user)
ADR 0040 Mechanism 2 (line 134) states the fault-taken dict is `priv=M` and is silent on medeleg
delegation, yet the hypervisor plan-set requires `_hs` delegation of fc 0x14-0x17 and the FUPool
already implements it. **User instruction: "amend ADR only after we're aligned on the root cause and
fixes."** Root cause + fix direction are now aligned (this doc). The ADR 0040 amendment + the
ROB_Block_Spec/Commit_Block_Spec gaps (recorded below) will be made after the fix is verified in
Phase 2, as part of the closing docs pass.

### G3 (NEW from follow-up) — documented CL-only extensions to reconcile
- ROB_Block_Spec §2.2/§1.7 has NO `trap_updates`/shared-fault-slot/`robhi_trap_updates` — a CL-only
  extension under ADR 0040 (Accepted, pending impl). Record for the closing docs pass.
- Commit_Block_Spec §3.6 still lists `cpu_trap`; Commit calls BOTH `trap_write` AND the residual
  `cpu_trap` redirect (commit_cl.py:1409-1415). Recorded as a follow-up (not part of this fix).

---

## Validation set (must all pass after fix)

- Targets: P-A + P-B (`_hs` load_error, `_hs` store_error).
- Sibling same-bug: the other `_hs` test (fix covers both).
- Passing non-`_hs` siblings (must NOT regress): `hypervisor-p-2-stage_translation`,
  `hypervisor-p-2-stage_translation_implicit_load_error`,
  `hypervisor-svadu-p-2-stage_translation_implicit_store_error`.
- S-mode/M-mode regressions: `rv64si-p-dirty` (delegated S-mode store-page-fault — currently passes;
  its medeleg bit is NOT set for its fc, so the new branch must leave it on the M path), `rv64si-p-{csr,ma_fetch,sbreak,scall,wfi,icache-alias}`, `rv64mi-p-{illegal,csr,ma_fetch,scall}`, `rv64ui-p-add`, `rv64mzicbo-p-zero`.
- Block tests: `write_back_cl`, `fu_pool_cl`, `commit_cl`, `csr_file_cl`, `lsq_parent_cl`,
  `sq_store_cl`, `dtlb_probe_cl`.

## Repro recipe (per analyzer)
```bash
cd /home/chenpeng/gem5/src/cpu/pyo3
export PYO3_PYMTL3_COPY=<copy> PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1
python3 _run_one_test_worker.py hypervisor-p-2-stage_translation_implicit_load_error_hs --max-cycles 20000   # (or store_error_hs)
```
