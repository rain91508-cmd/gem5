# O3 Core Composition — Review Resolution Context

Glossary of terms sharpened during the o3_core_cl.py refactoring grilling session (2026-07-14). Covers FrontendCL, O3ControlCL, IEWCL composition into O3CoreCL.

## Language

### Top-level Composition

**O3CoreCL**:
The top-level O3 CPU component. Composes 3 sub-components: FrontendCL (BAC + Fetch + Decode), O3ControlCL (Rename + Commit + ROB), IEWCL (Dispatch + IQ + FUPool + LSQ + WriteBack + PhysRegFile + Scoreboard). Per ADR 0010 (2026-07-15), ScoreboardCL moved inside IEWCL as a peer of PhysRegFileCL — IEW now maintains register-busy state (via WriteBack) and exposes a scoreboard service to Rename via `sb_unset`/`sb_set`/`sb_query` CalleeIfcCL bundle ports at its boundary. Stateless beyond what sub-components own. Exposes primarily cache, TLB/MMU, and interrupt interfaces. See ADR 0001, ADR 0010.
_Avoid_: "O3CoreCL owns pipeline state", "top-level PC", "top-level arch reg file", "O3CoreCL has Scoreboard sub-component"

**FrontendCL**:
Composes BACCL (FTQ + BPredUnit), FetchCL, DecodeCL. I-Cache is NOT instantiated (Fetch goes directly to external I-Cache/memory via `icache_req`/`icache_resp`). Exposes `icache_req`/`icache_resp` (alias from Fetch), `decode_to_rename` (alias from Decode), `backward_ctrl` (CalleeIfcCL input — single BackwardCtrlBus). Derives `BACBackwardCtrlBus` internally from `BackwardCtrlBus` + Decode BPU correction; no external `bac_backward_ctrl` input. See ADR 0002, ADR 0003.
_Avoid_: "FrontendCL has I-Cache child", "bac_backward_ctrl external input", "CalleeIfcCL sink for outputs"

**O3ControlCL**:
Composes RenameCL, CommitCL, ROBCL. Owns the merged backward bus construction (`up_backward_bus` @update_once). Aliases: `cpu_trap` ← Commit, `rename_to_iew` ← Rename, `nonSpecInstReady` + 5 LSQ pass-throughs ← Commit. Fires merged bus to 3 consumers: Rename (via `call_rename_bc`), Frontend (via `backward_ctrl_out`), IEW (via new `iew_backward_ctrl`). No `trace_request` stub. See ADR 0009.
_Avoid_: "Type=None CallerIfcCL stubs", "trace_request at top level"

**IEWCL**:
Composes DispatchCL, IQCL (5 clusters), ReadOperandCL (5 variants), FUPoolCL, WriteBackCL, LSQParentCL, PhysRegFileCL, and (per ADR 0010) ScoreboardCL as a peer of PhysRegFileCL. Exposes single `backward_ctrl_in` CalleeIfcCL (takes BackwardCtrlBus) — internally decodes `bc_iew_squash`/`stalls_drain` from the bus. Single `nonSpecInstReady` CalleeIfcCL that internally fans out to IQ clusters + LSQ. Per ADR 0010, exposes 3 scoreboard-service CalleeIfcCL bundle ports at its boundary (`sb_unset`/`sb_set`/`sb_query`, aliased from `scoreboard.unset_req`/`set_req`/`query_req`) for Rename to query IEW's register-busy state. The WriteBack→Scoreboard `wb_set_req` path is internal IEW wiring (`s.write_back.sb_setReg //= s.scoreboard.wb_set_req`); the prior `wb_sb_setReg` external port is dropped. See ADR 0005, ADR 0006, ADR 0010.
_Avoid_: "IEW per-signal CalleeIfcCL for bc_iew_squash/stalls_drain", "scheduleNonSpec separate from nonSpecInstReady", "iew.wb_sb_setReg external port"

### Interface Patterns

**Alias pattern**:
Exposing a sub-component's CallerIfcCL/CalleeIfcCL at parent level via direct assignment `s.x = s.sub.x` (not `//=`). Caller-side aliases propagate Type from the sub-component. Callee-side aliases share the same method/rdy. Preferred over CalleeIfcCL sink + re-fire pattern for pass-through wiring. See ADR 0002.
_Avoid_: "CalleeIfcCL sink that discards inputs", "re-declared CallerIfcCL with Type=None"

**Single source multi-consumer bus**:
The merged `BackwardCtrlBus` is built once in `O3ControlCL.up_backward_bus` and fired to 3 CallerIfcCL outputs (`call_rename_bc`, `backward_ctrl_out`, `iew_backward_ctrl`). Each consumer extracts only the fields it needs. IEW's contribution flows separately to Commit via `call_backward_ctrl_in` (Commit only needs `bc_iew_has_stores_to_wb`). See ADR 0004.
_Avoid_: "per-consumer bus construction", "decode-then-fire pattern at top level"

**Bundle port (Scoreboard)**:
A CalleeIfcCL on ScoreboardCL that accepts a structured bundle (`RenameScoreboardUnsetReq` or `PhysRegId`) and internally dispatches to the per-slot `pending_unset[]`/`pending_wb_set[]` arrays. Coexists with per-slot CalleeIfcCL ports for backwards compat. Per ADR 0010, 3 of the 4 bundle ports (`unset_req`, `set_req`, `query_req`) are aliased to IEW's boundary as `sb_unset`/`sb_set`/`sb_query` for Rename to call; the fourth (`wb_set_req`) is internal IEW wiring from WriteBack. See ADR 0007, ADR 0010.
_Avoid_: "Scoreboard per-slot-only interface", "external adapter to dispatch bundles to per-slot", "iew.wb_sb_setReg external port"

### Backward Bus

**BackwardCtrlBus (with bc_bb_idx)**:
The single per-thread backward control bus. Fields cover: commit_info, stalls_drain, rename/IEW/ROB signals, free IQ/LQ/SQ/ROB entries, non-spec seqnum, strictly-ordered load info, and `bc_bb_idx` (per-thread BAC buffer index, default 0 — supersedes the separate `BACBackwardCtrlBus.bc_bb_idx` field). Frontend derives its `BACBackwardCtrlBus` internally from `BackwardCtrlBus` + Decode BPU correction. See ADR 0004.
_Avoid_: "two separate backward bus types at top level", "bac_backward_ctrl external input"

### External Interfaces (on new O3CoreCL)

**Cache interfaces**:
- I-side: `icache_req` (CallerIfcCL, alias from Frontend.Fetch), `icache_resp` (CalleeIfcCL, alias from Frontend.Fetch)
- D-side VA probe (VIPT speculative load): `lsq_dcache_va_probe_req`, `lsq_dcache_va_probe_pa`, `dcache_va_probe_resp`
- D-side PA load/store: `lsq_dcache_load_pa_req`, `lsq_dcache_store_pa_req`, `lsq_dcache_load_resp`, `lsq_dcache_store_resp`

**TLB/MMU interfaces**:
- `lsq_dtlb_req` (CallerIfcCL) → external DTLB
- `dtlb_resp` (CalleeIfcCL) ← external DTLB
- (No ITLB exposed — I-Cache skipped; Fetch's `icache_req` carries VA directly to external memory system, which handles translation in pyo3_cpu_cl.py)

**Invalidation interfaces (CalleeIfcCL inputs)**:
- `tlbi_inv` — TLBI broadcast (alias from IEW.LSQ)
- `snoop_inv` — cache snoop invalidation (alias from IEW.LSQ)

**Interrupt/trap/fault interfaces (CallerIfcCL outputs)**:
- `cpu_trap` — aliased from Commit via O3Control
- `wb_fault` — aliased from WriteBack via IEW
- `wb_csr_write` — aliased from WriteBack via IEW

**Architectural state queries**:
- `get_pc(tid)` method (not a port; direct API call) — aliased from Commit via O3Control
- (No arch reg queries — deferred per ADR 0009)

### Commit → LSQ Pass-through Ports

**5 LSQ pass-through CallerIfcCLs on CommitCL**:
`commit_stores`, `commit_loads`, `nonSpecInstReady`, `fence_complete`, `violation_ack`. Aliased through O3ControlCL, wired at O3CoreCL to IEW's matching CalleeIfcCL inputs. See ADR 0008.
_Avoid_: "IEW internally generates these signals", "Commit→LSQ signals routed via backward bus"
