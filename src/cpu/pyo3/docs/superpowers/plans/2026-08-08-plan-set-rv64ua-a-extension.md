# Plan-set — rv64ua / A-extension: AMO + LR/SC + aq/rl (Problem 10)

Date: 2026-08-08
Status: **REVIEWED + REVISED (2026-08-08).** Reviewer report
(`2026-08-08-plan-set-rv64ua-a-extension-review.md`) validated against the code:
ERRORs 1-4 and MISSING 2-3 confirmed and incorporated; MISSING 1 partially refuted
(forwarding CAM skip already exists in the live `forward_query` path, sq_store_cl.py:533).
Hardware-optimization section of the review intentionally not incorporated.
Pending grill + Phase-1 analyzer dispatch (UA-A/UA-B/UA-C/UA-D). This document is
the authoritative mechanism spec for the Phase-2 implementers.

## Cross-fix conflict summary

Single problem (rv64ua end-to-end), one coherent mechanism spanning pyisa → decode →
rename → dispatch → mem-IQ → FUPool → LSQ → WriteBack. The mechanism touches pyisa
source (one SOURCE edit `amo.isa`/`decoder.isa` + ONE shared regen), the frontend
metadata path (decode/rename/dispatch), the Mem cluster (FUPool `_build_operands` +
completion firing), and the LSQ (RMW emulation, SC result, aq/rl barrier scans).
Dependencies: UA-B's metadata fixes are prerequisites for UA-A's routing (AMO must
reach the Mem cluster before FUPool sees `LSU_ATOMIC`); UA-C depends on UA-A (eff_addr
must reach the LSQ) and UA-B (LQ+SQ pair allocation). Implementers must merge in the
L1→L5 order below.

## Phase-1 root cause (validated by spec/code cross-reference)

All 19 `rv64ua-p-*` tests ERROR today. The validated failure chain:

| # | Layer | State |
|---|-------|-------|
| 1 | pyisa metadata | AMO/LR/SC decode with `opClass="IntAluOp"`, only `IsInteger=True`. No `IsLoad`/`IsStore`/`IsAtomic`/`IsSC`/`IsLR`; aq/rl bits (26/25) ignored (amo.isa/decoder.isa). |
| 2 | decode→rename flags | `_convert_to_decode_rename` (decode_cl.py:1018) never carries `dr_inst_is_load/is_store/is_atomic`; rename derives `is_load`/`is_store` from opClass ∈ {MemReadOp,MemWriteOp} (rename_cl.py:745-746) → **False for AMO** → no LQ/SQ free-list reservation (rename_cl.py:1591-1593). |
| 3 | dispatch | `if is_load / elif is_store` (dispatch_cl.py:818-847) → AMO gets **no LQ, no SQ** (contradicts ADR 0024 D3 LQ+SQ pair). `_extract_mem_size` (decode_cl.py:247-277) returns 0 for AMO opcode 0x2f. |
| 4 | cluster routing | `opClass="IntAluOp"` → INT cluster (params.py:361-364); AMO reaches `fu_operand_int` → `_build_operands` raises `Unhandled category in _build_operands: LSU_ATOMIC` (fu_pool_cl.py:988-991). |
| 5 | LSQ | `atomic_rmw`/`_mem_access_atomic` unreferenced in `o3/` — no RMW emulation; no SC dest-result path (SC `0/1` writeback missing); `is_release` never set in integration (lsq_parent_cl.py insert_store has no `is_release` arg); aq/rl have no ordering machinery. |

**Spike investigation (gold reference):** `MMU::amo` = probe → `load` → `store(f(lhs))` →
return old (mmu.h:195-202). LR = `load` with `.lr=true` → sets `load_reservation_address`
(mmu.cc:267-268). SC = reservation match → store → **always** `yield_load_reservation()`
→ `WRITE_RD(!have_reservation)` (mmu.h:277-288). **aq/rl are decode-only in Spike**
(disasm.cc:727 suffix array) — in-order single-hart execution trivially satisfies them.
The rv64ua suite uses NO aq/rl variants (verified in all 19 `.dump` files).

## Authorized design decisions

- **D1 — 2-entry merged AMO uop (approved); SC gets a persistent entry.** Mem-IQ
  allocates **AMO (combined, LDA-lifecycle) + STD** = 2 slots for an AMO (matches
  dispatch `_slot_cost=2`). The combined uop carries BOTH `lq_idx` and `sq_idx`;
  FUPool computes eff_addr ONCE and fires **both** `fu_complete_lsq_load` and
  `fu_complete_lsq_store` (ADR 0030, wired to `execute_load`/`execute_store_addr` in
  iew_cl.py:381-382). LR → 1 LDA entry. **SC → persistent SC entry (LDA-lifecycle,
  carries `dest_phys_reg`) + STD** (2 slots) — NOT a dealloc-at-issue STA, because the
  SC's dest (0/1) is written late (at SC writeback) and its IQ consumers must be
  woken then (see L4 "SC write dependency"). Rejected alternatives: LDA+STA+STD
  (3 slots, duplicate address computation); SC-as-plain-STA (dealloc-at-issue breaks
  the dest wakeup — consumers hang).
- **D2 — drop blanket non-spec for atomics.** Plain AMO/LR and aq/rl AMO →
  `non_spec=False`, fully speculative: LQ reads the old value early; SQ writeback is
  TSO-ordered at commit via the existing `commit_stores → canWB → writeback engine`
  path (lsq_parent_cl.py:736 mapping `non_spec = is_atomic` is removed).
  **SC KEEPS `non_spec=True` + `canWB=1` at execute** (spec §3.3) — architecturally
  required: the SC dest (0/1) is produced by the reservation check AT WRITEBACK,
  which must precede retirement, so `canWB`-at-commit would deadlock the SC.
- **D3 — Tier 2 aq/rl via the existing ADR 0029 fence-barrier scans.** No new SN
  sets/broadcasts. `aq` → LQ entry `is_acquire=True`; `rl` → SQ entry
  `is_release=True`. Extend `_is_load_barred`/`_is_store_barred`
  (lsq_parent_cl.py:901-927), which already gate younger loads/stores at the LSQ
  execute point (lsq_parent_cl.py:1337-1341, 1493-1524):
  - `is_load_barred` additionally matches older un-completed `is_acquire` LQ entries.
  - `is_store_barred` additionally matches older un-completed `is_release` SQ entries
    AND `is_acquire` LQ entries (gem5: acquire = read-barrier + write-barrier;
    atomics check load-barrier first via else-if — MemDepUnit spec §2.1).
  - **Barrier release is free**: the aq-AMO's LQ sets `completed=True` on its dcache
    response (existing load path); the rl-AMO's SQ sets `completed=True` on its store
    ack (existing path). No new completion signals — identical to `fence_complete`
    unblocking today.
  - The LQ dependency logic (`pending_producers`/`waiting_sq_idx`,
    lq_core_cl.py:149-210) is retained for StoreSet/dynamic dependencies but is NOT
    needed for aq/rl — the poll/skip pattern is proven (fence.i passes) and requires
    no younger-entry changes.
- **D4 — RMW at AMO LQ completion.** At the AMO **LQ completion** (lq_core_cl.py
  ~1008-1135), when `entry["is_atomic"]`, compute `new = f(old, rs2, amo_op, size)`
  (semantics must match pyisa `atomic_rmw`, runtime.py:1258; W-variants sign-extend)
  and route to the paired SQ's `store_data` via a new CallerIfcCL
  `set_amo_data(sq_idx, new_val)` wired LQCore → SQStore (mirrors the existing
  `set_reservation` wiring, lsq_parent_cl.py:157-160). Defensive
  `amo_data_ready` gate in `up_once_writeback_stores`
  (`if is_atomic and not amo_data_ready: continue`).
- **D5 — canWB:** AMO SQ keeps the existing `commit_stores` arming (commit ≥ LQ
  completion ⇒ RMW data always ready before writeback; verified: AMO retirement
  requires the LQ dest writeback). SC keeps spec §3.3 `canWB=1` at execute.
- **D6 — pyisa metadata (source + regen, Trap #1).** AMO → `opClass="MemReadOp"`,
  `IsLoad=IsStore=IsAtomic=True`; LR → `"MemReadOp"`, `IsLoad=True`, `IsLR=True`;
  SC → `"MemWriteOp"`, `IsStore=True`, `IsSC=True`; `IsAcquire`/`IsRelease` set
  per-instance from machInst bits 26/25. One shared regen.

## Work breakdown by layer

### L1 — pyisa (source + one regen; Trap #1 — never hand-edit `pyisa/out/`)
- `isa/formats/amo.isa` — `AtomicPhasedDeclare` + `LoadReserved`/`StoreCond` templates:
  emit `opClass`, `IsLoad`/`IsStore`/`IsAtomic`/`IsSC`/`IsLR`, and per-instance
  aq/rl flags from the two distinct bitfields (bitfields.isa:97-98):
  `self.IsAcquire = bool(bits(self.machInst, 26, 26))` and
  `self.IsRelease = bool(bits(self.machInst, 25, 25))`.
- `AtomicMemOp` format: mnemonic suffix `_aq`/`_rl`/`_aqrl` for trace fidelity vs
  Spike disasm.cc:727 (optional but recommended).
- Regen (`gen_riscv.py`) then pyupgrade/isort/black (pyproject line-length 79).

### L2 — decode / rename / dispatch metadata (UA-B)
- decode_cl.py:1018-1048: carry `dr_inst_is_load/is_store/is_atomic/is_sc` (+ new
  acquire/release) from the pyisa per-field decoders (Decode spec [REVIEW 2026-07-05]
  already mandates these F-fields).
- rename_cl.py:745-746,1591-1593: with `opClass=MemReadOp`/`MemWriteOp` the cluster
  routing + `is_load`/`is_store` derivation work as-is; rename must now reserve BOTH
  LQ and SQ for AMO (uses the carried `ri_inst_is_load`/`ri_inst_is_store` flags).
- dispatch_cl.py:818-847: the current `if is_load: ... elif is_store:` MUST become
  independent `if is_load: ... if is_store:` (or a dedicated `if is_atomic:` branch
  that calls BOTH `lsq_insert_load` and `lsq_insert_store`) — with AMO carrying both
  `is_load=True` and `is_store=True`, the `elif` allocates only the LQ and the entire
  mechanism fails (ERROR 1). Pass `is_acquire`/`is_release`/`is_lr`/`is_sc`/
  `is_atomic` + `mem_size`/`dest_phys_reg` (SC) into the insert calls.
- decode_cl.py `_extract_mem_size` (247-277): **ALL AMO/LR/SC share opcode 0x2f**
  (LR funct5=0x2, SC funct5=0x3, AMO funct5=0x0/0x4/0x8/0xC/0x10/0x14/0x18/0x1C;
  verified from test dumps `0x00b6b72f`/`0x1005272f` & 0x7f = 0x2f). Handle opcode
  0x2f uniformly: funct3 2→4B, 3→8B, for ALL of AMO/LR/SC. There are NO opcodes
  0x0f/0x1f (ERROR 2 — prior plan claim corrected). `_extract_is_signed`: AMO/LR are
  sign-extending.

### L3 — Mem-IQ + FUPool (UA-A)
- mem_iq_cl.py `_dispatch_method`/`_init_entry` (1158-1194): 4-way split —
  `is_store and is_load` → primary `AMO` (`MemUopType.AMO = 4` in
  `iq_issue_ifc.py:13-18`, where STA=1/STD=2/LDA=3; carries `lq_idx` + `sq_idx`,
  LDA lifecycle) + secondary `STD`; `is_store and is_sc` → primary `SC`
  (`MemUopType.SC = 5`, LDA lifecycle, carries `sq_idx` + `dest_phys_reg`) +
  secondary `STD`; `is_store` → STA+STD (unchanged, dealloc-at-issue); else → LDA
  (unchanged). Issue uop map (951-959); dealloc-at-issue exclusion (1105: exclude
  AMO and SC — persistent, LDA lifecycle); `paired_idx` propagation for
  AMO+STD / SC+STD. SC entry survives until the LSQ fires `fu_real_complete` at the
  SC result writeback (see L4 — required so consumers of the SC's `rd` are woken).
- fu_pool_cl.py `_build_operands` (773-991): add `LSU_ATOMIC` →
  `LsuAtomicOperands(src_val_0=od[0], src_val_1=od[1])`; `LSU_LR_SC` →
  `LsuLrScOperands` (same shape).
- fu_pool_cl.py completion (1429-1456): `elif uop_type == AMO:` → fire BOTH
  `fu_complete_lsq_load(lq_idx, eff_addr, tid, …)` and
  `fu_complete_lsq_store(sq_idx, eff_addr, tid, …)`. `elif uop_type == SC:` → fire
  `fu_complete_lsq_store(sq_idx, eff_addr, tid, …)` (like STA). Add AMO and SC to
  the fast-path exclusion (559-562) and `_mem_skip` sets (1333+) — both are
  persistent entries whose `fu_real_complete` is LSQ-owned (AMO at LQ completion,
  SC at result writeback); FUPool must NOT fire `fu_real_complete` for them at issue.
- phase_executor.py `_extract_lsu_atomic`/`_extract_lsu_lr_sc` (1144-1158): make
  `LsuEaResult`-tolerant (eff_addr-only via getattr, like `_extract_lsu_load`
  at 1127-1133) — currently crashes on `result.result_0` for the Phase-B result.

### L4 — LSQ: RMW, SC result, aq/rl barriers (UA-C)
- Entries: LQ `is_acquire` (lq_core_cl.py `_make_lq_entries`). SQ `is_release`
  **already exists** (sq_store_cl.py:89 — initialized, never set True); only
  `dest_phys_reg` + `amo_data_ready` need ADDING. The real work is wiring the parent
  `insert_store` to forward `is_release` (currently absent at lsq_parent_cl.py:686-697).
  `insert_load`/`insert_store` gain `is_acquire`/`is_release` (+ `dest_phys_reg` for SC).
- aq/rl: extend `_is_load_barred`/`_is_store_barred` (lsq_parent_cl.py:901-927) per
  D3. No other changes — the execute-skip (1337-1341, 1493-1524) and writeback engine
  do the rest.
- RMW + reservation clear: at LQ completion (lq_core_cl.py ~1008-1135) for
  `is_atomic`: compute `f(old, rs2, amo_op, size)`; fire `set_amo_data(sq_idx, new)`;
  set `amo_data_ready` on the SQ entry; gate in `up_once_writeback_stores`. ALSO clear
  the LR reservation (runtime.py:1318-1322 — `atomic_rmw` clears if the cache line
  matches; Spike `store` yields the reservation): call `clear_reservation(tid)` at
  AMO LQ completion (MISSING 2).
- Forwarding CAM skip: the AMO's own-SQ skip ALREADY EXISTS in the live LQ→SQ path
  `forward_query` (sq_store_cl.py:533 — H4/ADR 0024 D3, matches seqnum) plus the
  atomic-store no-forward stall (sq_store_cl.py:560); validated by the passing block
  test `TestAmoLqSqPair::test_amo_lq_skips_own_sq_goes_to_dcache`. The separate
  `up_process_forward` (sq_store_cl.py:976-1035) lacks the skip but its
  `pending_forward_result_*` output has NO consumers (dead/backward-compat — the live
  `forward_query` also sets `pending_forward` "for backward compat" at 590). UA-C must
  confirm `up_process_forward` is unreachable; add the skip there for defense-in-depth
  (cheap) if it stays.
- SC result + canWB: `up_once_store_translated` must set `canWB=True` (+
  `storesToWB+1`) for `is_sc` entries at execute (spec §3.3 Stage B) — currently
  canWB is ONLY armed by `commit_stores`, which would DEADLOCK the SC (its dest is
  produced at writeback, but commit waits for the dest). Then in
  `up_once_writeback_stores` (sq_store_cl.py:1343-1352): SC failure → no dcache
  write + fire the result; success → dcache write (rs2) + fire the result. The
  register write reuses the EXISTING async-completion path — fire
  `lsq_execute_resp(LSQExecuteRespBundle.create_load(seqnum, tid, result=0/1,
  fault=0, dest_phys_reg, is_sc=True))` (the interface already carries
  `is_sc`/`result`/`dest_count=1` — fu_complete_ifc.py:240-357, `create_load`
  docstring: "is_sc: True for SC result bit"). `to_fu_complete_bundle()` maps
  `result → result_data[0]`; WriteBack's generic `dest_count` loop
  (write_back_cl.py:642-660) writes rd via `rf_write` → ROB completes → SC retires.
  No WriteBack change and NO new bundle factory needed. **Clear the reservation on
  BOTH success AND failure** (Spike `store_conditional` always
  `yield_load_reservation()` — mmu.h:285; runtime.py clears on success only —
  runtime.py:1249-1253; match Spike = gold reference) — MISSING 2.
- **SC write dependency (IQ wakeup):** dispatch registers the SC's `rd` as a
  producer (`sb_set_producer(rd, SC_gid)` — dispatch_cl.py:1041-1048) and younger
  consumers get `iq_set_dependency(SC_gid, consumer_gid)` (dispatch_cl.py:1019-1023),
  because `Sc_w/Sc_d` have `numDestRegs=1`. Consumers wait on `pending_src_count`
  (ADR 0033 counter wakeup). The SC entry is PERSISTENT (L3) specifically so this
  gid/consumer_mask survives until the result is written. At the SC result fire point
  (the writeback point above), the LSQ must ALSO fire `fu_real_complete(cluster_id,
  iq_local_id)` (→ IQ `broadcast_wakeup` → consumers' `pending_src_count--`) and
  `sb_setReg(dest_phys_reg)` (scoreboard ready + bypass), mirroring exactly what
  LQCoreCL does for LDA at LQ completion (lq_core_cl.py:1028-1035). The SC entry
  carries `cluster_id`/`iq_local_id` (stamped by dispatch, captured from the
  `execute_store_addr` request like the LQ entry fields at lq_core_cl.py:218-219).
  Without this, consumers of the SC's `rd` would never be woken (STA/STD dealloc at
  issue and never fire a real completion — fu_pool_cl.py:760-769 Fix B) → deadlock.
- non_spec: `pending_insert_store_non_spec = is_atomic` (lsq_parent_cl.py:736) →
  `= is_sc or is_fence_store` (plain AMO/LR speculative; SC + fences keep the
  commit-gated path).

### L5 — harness / gold traces / regression (UA-D)
- Spike gold traces for the 19 tests (`spike-install/bin/spike --isa=rv64gc
  -l --log-commits --log=spike-traces/rv64ua-p-*.trace`); verify tohost
  symbol/exit_addr (rv64uc lesson: `load_elf` auto-detects tohost).
- Regression guard: rv64ui 50/50, rv64um 13/13, rv64uc 1/1 stay green; block tests
  LSQParent/LQCore/SQStore/IEW/FUPool/Dispatch/Rename stay green; constraint checker
  (PendingVarCheckPass, R14b/R17) 0 violations.

## Files touched (expected)

`amo.isa`, `decoder.isa`, regen `isa_header.py`; `phase_executor.py` (extractors);
`decode_cl.py`, `rename_cl.py`, `dispatch_cl.py`, `params.py` (opClass map, if
needed); `interfaces/iq_issue_ifc.py` (MemUopType.AMO), `mem_iq_cl.py`,
`fu_pool_cl.py`, `read_operand_mem_cl.py` (AMO uop route);
`lsq_parent_cl.py`, `lq_core_cl.py`, `sq_store_cl.py`,
`interfaces/fu_complete_ifc.py` (verify `is_sc` plumbing — `create_load(is_sc=True)`
already exists; no new factory needed);
`o3-block-tests/Testbench/conftest.py` (exit_addr); specs (LSQ
§1.13/§3.3/§3.9, FUPool §2.4, Decode §3.2); this plan-set; `status.md`/
`session_log.md`.

## Verification (post-merge, canonical)

- 19/19 `rv64ua-p-*` PASS: det=0, det=1, `PYMTL3_SCHED_PERM_SEED` 0-9
  (max-cycles 20000); diff vs Spike gold traces clean.
- Full regressions above; new block tests for (a) aq/rl barrier gating
  (`is_load_barred`/`is_store_barred` on acquire/release entries), (b) AMO RMW
  new-value (`set_amo_data`), (c) SC result writeback (success + failure),
  (d) 2-entry AMO dispatch (AMO+STD, both LQ and SQ allocated),
  (e) LR-reservation clearing on AMO and on SC success/failure (Spike semantics).

## Spec updates

- LSQ §1.13: atomics become speculative (`non_spec` retained only for SC + fences);
  aq/rl enforced via the §3.12 barrier scans.
- LSQ §3.9 / ADR 0024: one sentence — "single-core RMW is emulated by the LQ+SQ pair
  (write at TSO order); aq/rl are enforced via the §3.12 barrier scans (single-core
  effects are ordering-only, multi-core-ready)".
- FUPool §2.4: note the LSU_ATOMIC/LSU_LR_SC operand-dataclass branches (the spec
  abstracts operands as a raw Bits array; the code's `_build_operands` is the
  category→dataclass mapping).

## Merge order

L1 (pyisa source + regen) → L2 (decode/rename/dispatch) → L3 (mem-IQ + FUPool) →
L4 (LSQ) → L5 (harness). Single implementer per layer is preferred over parallel to
avoid the metadata/routing dependency; if parallelized, L1+L2 must land before
L3+L4 are validated. Copies named `sa-ua-<id>-pymtl3/` (rwx per main-agent dispatch
rules).

## Risks / open items (Phase-1 analyzers to pin down)

1. **SC result timing**: exact `lsq_execute_resp(result)` fire point (writeback-issue
   vs store-ack) must precede SC retirement to avoid a ROB deadlock.
2. **`f()` semantics**: exact `atomic_rmw` match (op table add/and/or/xor/swap/max/
   min/maxu/minu, W sign-extension, size). Cross-check runtime.py:1258.
3. **AMO uop lifecycle**: `fu_real_complete` fired by LSQ at LQ completion — confirm
   the paired STD lifecycle and `paired_idx` propagation for the AMO+STD pair
   (mem_iq_cl.py:135-145).
4. **aq/rl on LR/SC**: LR-aq = load-barrier only; SC-rl = store-barrier only — the
   extended scans handle this via entry flags (LQ `is_acquire`, SQ `is_release`).
5. **D2-SC decision (grill)**: SC keeps `non_spec` + `canWB`-at-execute (approved
   default, avoids retire deadlock) vs alternative "reservation check at execute +
   `canWB` at commit" (drops SC non-spec, needs `sc_reserved` latch, deviates from
   spec §3.3).
6. **Reservation-clearing semantics**: runtime.py `store_conditional` clears the
   reservation on success ONLY (runtime.py:1249-1253), but Spike always yields
   (mmu.h:285) and `atomic_rmw` clears on any cache-line match (runtime.py:1318-1322).
   The LSQ must match **Spike** (clear on SC failure too, and on AMO) — the gold
   reference. Verify against the `rv64ua-p-lrsc` test sequence.

