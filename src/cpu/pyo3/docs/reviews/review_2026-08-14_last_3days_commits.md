# Code Review — Last 3 Days of PyO3 CL Commits (2026-08-12 → 2026-08-14)

**Date:** 2026-08-14
**Reviewer:** Main agent synthesis of 4 parallel review sub-agents (pyo3-debug + pymtl3-modeling discipline)
**Scope:** 17 commits across 4 thematic groups
**Criteria:** (1) Spec/ADR/plan alignment, (2) Fix-claim verification, (3) pymtl3-modeling 5-layer alignment, (4) Constraint/data-dependency alignment, (5) Hardware-friendliness / new CAM structures

---

## 1. Commits Reviewed

| Group | # | Commit | Title | Verdict |
|-------|---|--------|-------|---------|
| **S** System | S1 | `dc816456cf` | hypervisor two-stage MMU + H CSRs (DECISION 1) | APPROVE-WITH-FINDINGS |
| | S2 | `9610128bb0` | Sv39 core<->MMU interface + TB walker (DECISION 1) | APPROVE-WITH-FINDINGS |
| | S3 | `c3acdbf405` | rv64mzicbo CBO core->cache interface (DECISION 2) | APPROVE |
| | S4 | `2e89f6fd70` | rv64ui-p runner adds simple/ld_st/st_ld + raised caps | APPROVE |
| **T** Trap/Priv | T1 | `8ce8f595ad` | rv64mi 16/17 + rv64si 5/7 — trap/privilege fixes | APPROVE-WITH-FINDINGS |
| | T2 | `16a4d2ec8a` | rv64mi-p-csr PASS — 7-fix cascade | APPROVE |
| | T3 | `9b9ca838c3` | rv64uz 62/63 — pyisa + f16 RNE + SMC coherence | APPROVE-WITH-FINDINGS |
| **B** Bug Fixes | B1 | `c5b6d01801` | SQ squash-walk ring termination (icache-alias) | APPROVE-WITH-FINDINGS |
| | B2 | `a4300c1878` | rvc deadlock — sq_head += 1 age-guard | APPROVE |
| | B3 | `975bf0dd03` | ma_data exit=245 — cancel must clear pending L1/L2 spec push | APPROVE-WITH-FINDINGS |
| | B4 | `ec99747948` | auipc tohost=3 — squashed-head drain never consumes non-squashed | APPROVE-WITH-FINDINGS |
| | B5 | `a7706c1d1c` | rv64ui TIMEOUT — iq_cl NoOp→Int + NOP elimination + illegal-op fault | APPROVE-WITH-FINDINGS |
| | B6 | `658e19ed4d` | block-test failures + ma_data (stale tests + 2 fixes) | APPROVE-WITH-FINDINGS |
| **F** FP Follow-ups | F1 | `e57d28ef38` | FP-ISA review follow-ups — F2.1/F3.3/F1.3 | APPROVE |
| | F2 | `7e013385ab` | fp.py F4.1/F4.2 docstrings | APPROVE |
| | F3 | `704298a34f` | clear cl_check --fv-strict violations across all CL models | APPROVE |
| | F4 | `d898572e90` | IEW fence_complete test — observe completed=True at 2 ticks | APPROVE |

**Overall:** 17/17 APPROVE (8 with findings — all documentation/process debt + 1 latent constraint non-determinism). 0 FAIL. 0 new CAM structures.

---

## 2. Prior-Review-Finding Closure (F1 closes 11 of 13 findings from 2026-08-11 FP review)

| Prior finding | Status | Evidence |
|---------------|--------|----------|
| F1.3 (execute() unbound flags) | **RESOLVED** | `fp.isa:87,125` `flags = 0` init; `isa_header.py` regenerated |
| F2.1 (CSRFile shared-slot race) | **RESOLVED** | 2nd `_pending_cmt_write` slot + `cmt_write` CalleeIfcCL + WB rdy guard (`csr_file_cl.py:302,503,507,659-662`; `write_back_cl.py:728-739`) |
| F2.2 (ReadOperand/Execution spec amendments) | **RESOLVED** | Both specs amended with D9 paragraphs |
| F3.1 (ADR 0033 §12 Q15 seqnum payload) | **RESOLVED** | ADR 0033 §12 amended in-ADR; LQCore §3.13 added |
| F3.2 (D4 plan-deferral approval) | **RESOLVED** | Recorded in `response_2026-08-11-fp-isa-support.md` + status.md |
| F3.3 (missing U<U cancel constraints) | **RESOLVED** | 4 constraints added at `lq_core_cl.py:2596-2599`; regression test added |
| F4.1 (_sqrt_bits host-float doc) | **RESOLVED** | `fp.py:1296-1300` docstring |
| F4.2 (_arith2_bits double-is-exact invariant) | **RESOLVED** | `fp.py:1200-1205` docstring |
| F2.4 (fflags_read_1 unused port doc) | **RESOLVED** | `iew_cl.py:414-419` NOTE comment |
| F1.2 (D3/F4 ADRs missing) | **RESOLVED** | ADRs 0036/0037/0038 written |
| F5.3 (sNaN-NV for float→float fcvt) | **OPEN (tracked)** | Response doc records as open issue |
| F2.5/F3.4 (BGE_DEBUG prints) | **OPEN (deferred)** | Workflow diagnostic; deferred cleanup |

---

## 3. Cross-Cutting Themes

### HF1. Spec/ADR amendment debt (5 NEW instances — pattern continues)

The 2026-08-11 FP review flagged 3 amendment debts (F2.2, F3.1, F1.2); F1 closed all 3. However, the recent batch introduces **5 new amendment debts**, all following the same pattern: each commit's plan-set explicitly says "no spec/ADR change required" or "spec gap acknowledged" but the amendments are deferred.

| Ref | Commit | Issue | Required Action |
|-----|--------|-------|-----------------|
| F-S2.1 | `9610128bb0` (S2) | `SQStoreCL_SubBlock_Spec §3.2` NOT amended for F2 (store translation fault path / `fault_info` entry field). ADR 0039 §Consequences explicitly lists F2; block spec wasn't updated. | Amend SQStore + LQCore spec §3.2 |
| F-B1.1 | `c5b6d01801` (B1) | `is_squashed` sticky marker NOT in `SQStoreCL_SubBlock_Spec.md` §2 schema nor §3.10 | Amend SQStore spec §2 + §3.10 |
| F-B3.1 | `975bf0dd03` (B3) | ADR 0033 §12 cancel-at-completion + pending-buffer cancel-clear undocumented (partially closed by F1's in-ADR amendment, but pending-buffer cancel-clear site is new) | Confirm ADR 0033 §12 covers pending-buffer cancel-clear; if not, amend |
| F-B4.1 | `ec99747948` (B4) | `Commit_Block_Spec §3.2` NOT amended for bulk squashed-head drain + `squashed_only` qualifier | Amend Commit spec §3.2 |
| F-B5.1 | `a7706c1d1c` (B5) | Part C true-NOP elimination (no ROB slot) — spec extension not in any spec/ADR; plan acknowledges "specified nowhere, forbidden nowhere" | Write ADR or amend Decode + ROB spec |

**Positive counter-example:** S3 (`c3acdbf405`) amended ADR 0018 **in-commit** (renumbering + INVAL + ZERO-only-write consequence) — the right way to keep spec and code in sync. Follow S3's pattern going forward.

### HF2. Latent constraint non-determinism masked by `PYMTL3_DETERMINISTIC_SCHED=1`

F1 closed the prior F3.3 (4 U<U constraints added). One new instance remains:

| Ref | Commit | Issue | Required Action |
|-----|--------|-------|-----------------|
| F-S2.2 | `9610128bb0` (S2) | F2 fault-fire same-cycle ordering: `up_process` writes `entry["fault_info"]` to `next_sq_A`; `up_once_waiting_data_to_executed` reads from `next_sq_W` (via `next_sq_T` shallow-copy). No `U(up_process) < U(up_once_waiting_data_to_executed)` constraint. Under `det=0` fault may fire 1 cycle late. Functionally safe (`execute_resp_notified` latch + scan repeats every cycle). | Add `U(up_process) < U(up_once_waiting_data_to_executed)` OR document 1-cycle-delayed fault fire as acceptable |

**Pre-existing (re-flagged by B6):** P7 cancel-at-stall sites lack `U<U` vs committed shift-register pop (B6 F-B6.1). The seqnum-mismatch suppression (D4) is the defense-in-depth; B3 added M<U for pending-buffer race but not U<U for committed shift-register cancel-vs-pop. Latent non-determinism under `det=0`.

### HF3. Defense-in-depth sticky markers (B1)

B1 introduces `is_squashed` as defense-in-depth behind `valid=False` (belt-and-suspenders against stale-path resurrection of `canWB` on reused SQ slots). Sound, but mirrors ADR 0034 D3 (sticky per-entry squashed flag) which ADR 0034 §7 explicitly eliminates. When SRE lands, `is_squashed` becomes dead defense-in-depth — track for removal.

### HF4. HW-friendliness of Python reflection on hot paths (2nd instance)

B5 Part B's `getattr(req.inst, "mnemonic", None) == "unknown"` is the 2nd instance of Python reflection in the CL path (1st: C1's `_fp_inst_reads_32bit` using `type(inst).__name__.endswith("_s")`). Both are CL-acceptable but require decode-time 1-bit signals at RTL conversion. Pattern is acceptable but should be documented.

### HF5. Test-only fix ripple from registered semantics (F3 → F4)

F3's fv-strict cleanup moved `fence_complete` from direct parent→child state mutation to registered CalleeIfcCL (child buffers `pending_fence_complete`, child's `up_clear` @update_ff applies `completed=True`). +1 cycle latency. This is a CORRECT 5-layer fix (was a violation). F4 fixed the stale `test_iew_cl.py` that asserted `completed=True` at 1 tick — should now observe at 2 ticks per `@update_ff` registered semantics (project_memory: "@update_ff writes are NOT visible in the same tick").

---

## 4. Per-Commit Detailed Review

### S1: `dc816456cf` — Hypervisor two-stage MMU + H CSRs
**Files:** csr_file_cl.py, decode_cl.py, dispatch_cl.py, dtlb_probe_cl.py, lq_core_cl.py, lsq_parent_cl.py, rename_cl.py, sq_store_cl.py, o3_core_bare_metal_tb_cl.py, riscv_isa.py. ~+400/-80.

- **Spec/ADR/plan — PASS**: ADR 0039 (Accepted 2026-08-14) followed; per-request `force_virt` overrides CSR-derived `VMContext.force_virt` (`dtlb_probe_cl.py:99-103, 228-233`); H CSRs registered at PRV_S (HS≡S) for vsatp/hgatp/hstatus/htval/htinst/henvcfg + vs* virtualized S-views, PRV_M for mtval2/mtinst/menvcfg (`riscv_isa.py:265-318`); FAULT_TYPE_*_GUEST_PAGE_FAULT (0x14/15/16/17) added; medeleg delegation for 0x14-0x17 writes stval/htval/htinst. **HADE bit position correction (bit 61, not 60)**: ADR 0039 §Request side already says "bit 61"; S1 brings code into alignment (`csr_file_cl.py:394-400`).
- **Fix-claim — PASS**: 5/5 hypervisor tests PASS per commit message. dtlb_resp serialization: `held=[]; fired=False` loop fires at most one response per cycle. force_virt threaded through decode (`decode_cl.py:380-401`) → rename → dispatch → LSQParent insert_load/insert_store → LQ/SQ entries → DTLB translate_req 5th arg (backward-compatible default).
- **5-layer — PASS**: `CSRFile.read_vm_context` is pure combinational CalleeIfcCL; `DTLBProbe.translate_req` adds `force_virt` to pending (Layer 1) → consumed in `up_process` (Layer 4) which overrides `ctx.force_virt` before firing `s.dtlb_req`. TB `up_tlb_resp` uses Python `held` list — TB-only.
- **Constraints — PASS**: No new `state_*` writes in DUT. `pending_translate_force_virt` follows existing `pending_translate_*` lifecycle.
- **HW — PASS**: No new CAM. H CSRs are direct dict entries (RTL: direct-mapped CSR file). `force_virt` is 1-bit field on existing interfaces. TB walker is Python functional (CL/FL only; RTL would use a real two-stage TLB per ADR 0039 §Alternatives). Bounded ≤10 PTE reads.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F1.1 | LOW | `VMContext` docstring says "hade_m/hade_h: bit 60" but code uses bit 61 (correctly). Stale docstring. | `types.py:147` vs `csr_file_cl.py:399-400` | Update docstring to "bit 61" |
| F1.2 | LOW | `force_virt` 4-arg/5-arg split at every LSQ translate_req call site (6 sites in `lsq_parent_cl.py`) duplicates each call to preserve block-test mock compatibility | `lsq_parent_cl.py:1538-1452, 1715-1802` | Track for cleanup once block tests accept default-arg signature |

### S2: `9610128bb0` — Sv39 core<->MMU interface + TB walker
**Files:** commit_cl.py, decode_cl.py, fetch_cl.py, iew_cl.py, o3_core_cl.py, per_thread_fetch_cl.py, rob_cl.py, write_back_cl.py, lq_core_cl.py, o3_core_bare_metal_tb_cl.py, 6 interface files. ~+850/-100.

- **Spec/ADR/plan — CONCERN**: ADR 0039 (Accepted) followed: per-request VM context on `LSQToDTLBReq`; `FaultInfo` replacing bare `fault:int` (`types.py:90-130`); I-side `FetchToICacheReq` extended with VM context minus MPRV/MPP (F5); `ICacheToFetchResp.icache_resp_fault_addr` added. F2 fix (store translation faults silently dropped): `LSQExecuteRespBundle.create_store_fault` factory; SQ `set_phys_addr` records `entry["fault_info"]` on fault; `up_once_waiting_data_to_executed` fires fault-carrying `lsq_execute_resp`. F3 fix (mtval always 0): `FaultInfo.fault_addr` propagated through `translate_result → set_phys_addr → LSQExecuteRespBundle → wb_rob_update_fault → cpu_trap_handler`. ❌ **SQStoreCL_SubBlock_Spec §3.2 NOT amended** for F2 — see HF1 F-S2.1. ⚠️ Drive-by `commit_cl.py` redirect-to-0 fix bundled (not in plan-set; needed because rv64si-p-icache-alias sets mepc=0).
- **Fix-claim — PASS**: `rv64ssvnapot-p-napot` PASS@1196, `rv64si-p-dirty` PASS@1831. F2 fix verified end-to-end: `as_fault_info()` normalizes legacy int faults; `fault_code_of()` extracts; SQ `create_store_fault` fires with `dest_count=0` (no ROB writeback slot). F3 fix verified: `write_back_cl.py:687-705` prefers `bundle.fault_info` over legacy `bundle.actual_target` when `fault_info.fault_valid`. I-side walker: `_sv39_walk_fetch` enforces X-perm + A-bit, U-page never fetchable from S-mode.
- **5-layer — PASS**: All new `pending_*` follow Layer 1 set → Layer 4 consume → Layer 5 commit. `lq_core_cl.py:pending_set_phys_addr_fault = FaultInfo()` (was `0`) — typed default, normalized via `as_fault_info` at Layer 1. `sq_store_cl.py:1366-1421` writes `entry["fault_info"]` to `next_sq_A` (Layer 4). `per_thread_fetch_cl.py` adds `_state_fault_pending_data_addr` / `_pending_fault_pending_data_addr` matching existing pattern.
- **Constraints — CONCERN**: F2 fault-fire same-cycle ordering — see HF2 F-S2.2. `up_process` writes `entry["fault_info"]` to `next_sq_A`; `up_once_waiting_data_to_executed` reads from `next_sq_W` (via `next_sq_T`). No `U(up_process) < U(up_once_waiting_data_to_executed)` constraint. Existing `M(fu_complete/lsq_execute_resp/direct_complete) < M(drain_complete)` (project_memory) cover the WriteBack consumer side.
- **HW — PASS**: No new CAM. `FaultInfo` is a dataclass carried on existing interfaces (RTL: ~64-bit fault descriptor bundle). `VMContext` is a wide CSR-shadow bundle. TB walker bounded (3 PTE reads per walk).

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F2.1 | MED | SQStoreCL_SubBlock_Spec §3.2 NOT amended for F2 (store translation fault path). ADR 0039 §Consequences explicitly lists F2; block spec wasn't updated. | `SQStoreCL_SubBlock_Spec.md:36, 204` | Amend §3.2 to document fault-descriptor path + `fault_info` entry field; mirror in LQCoreCL §3.2 |
| F2.2 | MED | F2 fault-fire same-cycle ordering: `up_process` writes `entry["fault_info"]`; `up_once_waiting_data_to_executed` reads it. No `U<U` constraint. Under `det=0` fault may fire 1 cycle late. Functionally safe (`execute_resp_notified` latch). | `sq_store_cl.py:1338-1421` (write), `1603` (copy A→T), `1705-1772` (read W←T, fire) | Add `U(up_process) < U(up_once_waiting_data_to_executed)` OR document 1-cycle-delayed fault fire as acceptable |
| F2.3 | LOW | Drive-by `commit_cl.py` return-from-trap redirect-to-0 fix bundled into Sv39 commit (not in plan-set) | `commit_cl.py:1115-1135` | Acceptable; note in plan-set for traceability |
| F2.4 | LOW | `fault_addr` fallback `_fault_addr = s._pending_pc` may mask real `fault_addr=0` from walker. Walker returns `fault_addr=0` only on bare/identity translation (no fault), so safe but subtle. | `per_thread_fetch_cl.py:1268-1269` | Add comment documenting the invariant |

### S3: `c3acdbf405` — rv64mzicbo CBO core->cache interface
**Files:** decode_cl.py, dispatch_cl.py, interfaces/lsq_dcache_ifc.py, o3_core_bare_metal_tb_cl.py, adr/0018-cbo-as-store.md. ~+110/-14.

- **All criteria — PASS**: ADR 0018 (Accepted) **correctly amended in-commit** (Context updated to include INVAL; Decision §cbo_type renumbered to `0=NONE/1=INVAL/2=CLEAN/3=FLUSH/4=ZERO`; added "Only CBO.ZERO causes a memory write" consequence). Plan-set DECISION 2 mechanism matched: decode derives size=64 + cbo_type; dispatch forwards `cache_maintenance=(cbo_type!=0)` + `cbo_type`; TB cache agent branches on `req.cbo_type` (ZERO → mem_write block-aligned 64B; INVAL/CLEAN/FLUSH → no-op + ack). `rv64mzicbo-p-zero` PASS@915. `_extract_cbo_type` and `_extract_mem_size` are pure combinational decoder helpers. No new `state_*`/`pending_*`/constraints. No new CAM — `cbo_type` is 3-bit field on existing `StoreToDCacheReq`.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F3.1 | LOW | `_extract_cbo_type` uses `_cbo_map = {0:1, 1:2, 2:3, 4:4}` dict literal on every call (runtime cost). Class-invariant result. | `decode_cl.py:305-307` | Could be module-level constant; CL cost negligible |
| F3.2 | INFO | ADR 0018 amended in-commit (correct process) — contrasts with S2's missing SQStoreCL spec amendment. Good precedent. | `0018-cbo-as-store.md` | No action; noted as positive example |

### S4: `2e89f6fd70` — rv64ui-p runner additions
**Files:** `docs/status.md`, `run_all_rv64ui_p.sh`. +12/-7.

- **All criteria — PASS**: Adds 3 leftover tests (`rv64ui-p-simple/ld_st/st_ld`) to runner `TESTS` array; adds `MA_DATA_CYCLES=10000` raised cap for `rv64ui-p-ma_data` (PASS@8203, was false-TIMEOUT at 5K) mirroring existing `FENCE_I_CYCLES` pattern. No code changes, no spec/ADR impact. `status.md` updated to 54/54 PASS. **No findings.**

### T1: `8ce8f595ad` — rv64mi 16/17 + rv64si 5/7 — trap/privilege fixes
**Files:** 17 files (+25K/-17K; bulk regenerated `decoder.py`). Key hand-written: `csr_file_cl.py`(+235), `fu_pool_cl.py`(+294), `read_operand_base_cl.py`(+84), `fetch_cl.py`(+29), `per_thread_fetch_cl.py`(+29), `decoder.isa`(+21), `phase_executor.py`(+15), `riscv_isa.py`(+46), `standard.isa`(+10).

- **Spec/ADR/plan — PASS**: MCONTROL breakpoints match plan-set Grill Dec 1 (tselect 0x7A0 / tdata1-3 0x7A1-3 / tinfo 0x7A4 read-only in `csr_file_cl.py:181-260` with WARL legalizer `_legalize_tdata1`; `_trigger_match_fault` (`fu_pool_cl.py:130-187`) matches execute/load/store triggers with m/s/u mode-enable; tcontrol 0x7A5 intentionally absent). misa.C WARL write-ignore matches Grill Dec 3 (`fu_pool_cl.py:1080-1102`). Instruction-fetch misalignment matches Grill Dec 3 (`FAULT_TYPE_MISALIGNED_FETCH=0x100` sentinel `riscv_isa.py:33-44`; `per_thread_fetch_cl.py:1006-1024` injects fault DynInst on `(pc & 0x3)==0x2 and misa.C==0`; Fetch_Block_Spec §2.5/§9 updated; sentinel routed as exception (fc>0→mtvec), mapped back to mcause=0 in TB). MRET trap-only matches Grill Dec 5 / ADR 0002 (`phase_executor.py:1314-1335` drops `branch_taken=True`, keeps `actual_target` + `fault_detect=True`; `fu_pool_cl.py:1120-1138` gates `branch_mispredict` on `not bundle.fault_detect`). sstatus/mstatus alias matches RISC-V priv §4.1.1. sepc 0x140→0x141 correctness fix. WFI no-op / sfence/hfence pure no-op. MISA_DEFAULT C-bit `0x...1129`→`0x...112D`.
- **Fix-claim — PASS**: All 7 sub-fixes present. 67 PASS / 2 expected-FAIL (dirty, icache-alias — Sv39 deferred) / 1 expected-TIMEOUT (illegal SSIP). MRET double-squash fix verified: `branch_taken` removed + mispredict gated on `not fault_detect` → single redirect path.
- **5-layer — PASS**: Trigger state (`_state_tselect`/`_state_triggers`) mutated ONLY in `@update_ff` (`up_csr_write:622-638`). `_write_method` buffers to `_pending_write` (Layer 1); `_read_method`/`_read_triggers_method` read committed state (Layer 1, combinational). Reset path matches construct init. `read_triggers` wired at `iew_cl.py:412-417`.
- **Constraints — CONCERN**: `csr_read` and `read_triggers` are pure combinational reads → no `M<U` constraint needed. `_stamp_trigger_metadata` reaches into CallerIfcCL internals (`getattr(s.csr_read,"method",None)`, `hasattr(_csr_m,"method")`) — convoluted defensive pattern for block-test mocks. Not a correctness bug (pure reads), but code smell.
- **HW — PASS**: No new CAM. MCONTROL 4-entry bounded scan (`TRIGGER_COUNT=4`) — HW-friendly as 4-entry comparator array. Snapshot stamped per-instruction (4-slot dict copy) — acceptable for CL; RTL would use 4-entry tag-CAM.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-T1.1 | LOW | `_stamp_trigger_metadata` reaches into CallerIfcCL internals — convoluted mock/wiring dispatch | `read_operand_base_cl.py:196-221` | Simplify to single `s.csr_read(...)` call with `method is not None` guard |
| F-T1.2 | LOW | Redundant `priv_mode` stamping — `_stamp_trigger_metadata` stamps all, then SYSTEM_PRIV/CSR blocks re-stamp | `read_operand_base_cl.py:214,316,366` | Harmless; consolidate |
| F-T1.3 | LOW | MCONTROL trigger fires on squashed bundles too (no `not bundle.squashed` guard) | `fu_pool_cl.py:1213-1233` | Squashed bundles don't reach commit → fault harmless. Add guard for clarity |

### T2: `16a4d2ec8a` — 7-fix CSR cascade
**Files:** 9 files (+393/-59). Key: `csr_file_cl.py`(+13), `fu_pool_cl.py`(+90), `decode_cl.py`(+30), `read_operand_base_cl.py`(+14), `riscv_isa.py`(+8).

- **All criteria — PASS**: All 7 sub-fixes verified:
  1. UXL/SXL WARL (`csr_file_cl.py:241-249` write-side masking `& ~0xA00000000 | cur & 0xA00000000`; reset `0xA00001800`).
  2. FS-trap (`read_operand_base_cl.py:376-378` reads `mstatus_fs`; `fu_pool_cl.py:716-738` injects illegal-instruction when `FS==OFF` for `IsFloating`).
  3. CSR serialize-after (`decode_cl.py:1287-1310` sets `fd_inst_serialize_after` for opcode 0x73 funct3 {1,2,3,5,6,7}; funct3=0 (mret/ecall) correctly excluded).
  4. Store-fault routing (`fu_pool_cl.py:1780-1813` routes faulted STA to `fu_complete` (WB) instead of `fu_complete_lsq_store`; either-or, never both).
  5. MRET true-NOP exclusion (`decode_cl.py:1925` adds `and not inst.fd_inst_is_return`).
  6. CSR read-only write trap (`fu_pool_cl.py:765-769` uses `is_write=getattr(req.inst,"csr_write_valid",False)`; `riscv_isa.py:209,265-271` marks 0xC00-0xC3F `read_only=True`, misa `read_only=False`).
  7. TB priv key (aligns with ADR 0038 `MISCREG_PRV_KEY=0x80000001`).
  `rv64mi-p-csr exit=1` PASS; siblings 6/6; FP 23/23; rv64ui 47/47. All CSR writes via `_pending_write` → `@update_ff`. FUPool fault injection modifies `result` object in `@update_once` (combinational). `decode_cl` serialize_after sets `fd_inst_*` (`next_*`, committed by `@update_ff`). No new CAM. **No findings.**

### T3: `9b9ca838c3` — rv64uz 62/63 — pyisa + f16 RNE + SMC coherence
**Files:** 14 files (+5.9K/-4.9K; bulk regenerated `isa_header.py`). Key: `commit_cl.py`(+20), `fetch_cl.py`(+67), `per_thread_fetch_cl.py`(+36), `backward_ctrl_ifc.py`(+16), `fp.py`(+253), `decoder.isa`(+98), `runtime.py`(+31), `operand_types.py`(+40).

- **Spec/ADR/plan — PASS**: SMC coherence matches ADR 0011 exactly: (1) Commit sets `icacheFlush` on any retiring store (`commit_cl.py:1308-1321`); (2) Fetch invalidates fetch/merge buffers + issues ICache flush (`fetch_cl.py:649-684`); (3) `flush_fetch_buffers` (`per_thread_fetch_cl.py:831-857`) invalidates both buffers + squashes I-cache linked buffer. ADR 0011's "conservative: any store → invalidate all" honored. fence.i excluded (handled via serialize-after squash). f16 RNE (`fp.py:float16_to_bits`) matches IEEE 754 RNE. pyisa unsigned masking (`operand_types.py:272-294,358-385`): `makeRead` masks all unsigned widths; `makePhasedRead` masks uw/uh/ub but NOT ud (signed-int contract for div/rem/fcvt). decoder.isa fixes (rol/ror precedence, `sext`→`rvSext` for bset/bclr/binv, pack `xlen//2` + 3-arg `bits()`, `min`/`max` expression fix, `add_uw` full-width).
- **Fix-claim — PASS**: 47/47 PASS on canonical (seed=0). `rv64uziccid-p-ziccid` terminates exit=1 @~9.5K (was TIMEOUT). fadd/fdiv bit-identical to Spike.
- **5-layer — PASS**: Commit sets `_next_bc_icache_flush` (Layer 4); O3ControlCL reads into `CommitInfo.icacheFlush`; Fetch reads `ci.icacheFlush` in Step 2, calls `_cfg_pt_control` (CalleeIfcCL) + buffers `icache_flush` req, dispatches in Step 7 with `rdy()` check. `flush_fetch_buffers` writes only `_pending_*`. `CommitInfo` dataclass `to_dict`/`from_dict` round-trip.
- **Constraints — PASS**: O3ControlCL reads `commit._next_bc_icache_flush[tid]` — follows existing `_next_bc_*` cross-component read pattern. `icache_flush` CallerIfcCL is fire-and-forget → no `M<U` needed. Fetch clears `_pending_icache_resp` in `@update_once` (consumer-clears-pending pattern).
- **HW — PASS**: SMC "any store → invalidate all" is conservative (ADR 0011 acknowledges; line-granularity is future optimization). f16 RNE rounding is HW-friendly (guard/sticky/mantissa adder). Unsigned masking is bit-AND. No new CAM.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-T3.1 | LOW | `flush_fetch_buffers` docstring says "Writes only to `_next_*`" but writes `_pending_*`-named vars | `per_thread_fetch_cl.py:851-856` | Fix docstring to say `_pending_*` (mirrors do_squash) |
| F-T3.2 | LOW | ud-masking complexity: each unsigned-64 consumer (clz/cpop/maxu/minu) must manually `& 0xFFFFFFFFFFFFFFFF` in `.isa` body | `decoder.isa:1246,1262,2183,2248` | Documented (PLAN-GAP REVISION 1/2); acceptable but fragile |

### B1: `c5b6d01801` — SQ squash-walk ring termination (icache-alias)
**Files:** 2 (`lsq_parent_cl.py`, `sq_store_cl.py`), +35/-3.

- **Spec/ADR/plan — CONCERN**: Plan-set `2026-08-13-plan-set-syslevel-extensions.md` records "IALIAS plan-gap resolved as GRILL DECISION 3 (fix now)". LSQParentCL spec §3.1 (squash walk) prior `break-on-head` is documented behavior; removing it changes documented walk semantics. SQStoreCL spec §2 schema lists `squashed` (lazy-squash flag, ADR 0024 C6) but new `is_squashed` sticky marker is NOT in schema — spec gap. ADR 0034 (SRE) Status: Draft — not implemented; `is_squashed` mirrors D3 which ADR 0034 §7 explicitly says it eliminates.
- **Fix-claim — PASS**: Drop `break-on-head` verified at `lsq_parent_cl.py:1198-1208`. Full-partition loop bounded by `cfg_sq_size // cfg_max_threads`. Sticky `is_squashed` added to entry schema (`sq_store_cl.py:153-159`); set in `up_clear` squash processing (`sq_store_cl.py:2656-2660`); checked in `up_once_writeback_stores` (`sq_store_cl.py:1878-1891`); cleared on insert reuse (`sq_store_cl.py:1254-1259`). rv64si 7/7, icache-alias PASS@1929, neighbors PASS.
- **5-layer — PASS**: `is_squashed` written by `up_clear` (@update_ff, Layer 5) — the only persistent-state mutation site. Read by `up_once_writeback_stores` (@update_once, Layer 2-4) — combinational read. Squash walk in `up_process` reads committed `state_sq` and calls `s.sq_squash_entry(idx)` + `s.fu_real_complete(...)` via CallerIfcCL — no direct child state write (matches project_memory rule).
- **Constraints — PASS**: No new same-cycle data dependencies. `is_squashed` set in `up_clear` is visible to `up_once_writeback_stores` next cycle (registered semantics).
- **HW — PASS**: No new CAM. Full-partition scan bounded by compile-time `cfg_sq_per_thread` (direct-indexed). `is_squashed` is 1-bit sticky register per SQ entry (`SQSize` bits).

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-B1.1 | MED | Spec gap: `is_squashed` field NOT in `SQStoreCL_SubBlock_Spec.md` §2 schema nor §3.10. Per IMPORTANT.md STOP rule, should have triggered spec amendment. | `sq_store_cl.py:153-159, 1878-1891, 2656-2660`; spec schema at `SQStoreCL_SubBlock_Spec.md:124` | Amend SQStore spec §2 schema + §3.10 to document `is_squashed` (distinct from ADR 0024 `squashed` lazy-issue flag) |
| F-B1.2 | LOW | `is_squashed` mirrors ADR 0034 D3 (sticky per-entry squashed flag) which ADR 0034 §7 explicitly eliminates. When SRE lands, becomes dead defense-in-depth. | `0034-squash-range-entry.md:42, 193` | Track for removal when ADR 0034 implemented |

### B2: `a4300c1878` — rvc deadlock: sq_head += 1 age-guard
**Files:** 1 (`lsq_parent_cl.py`), +11/-0.

- **All criteria — PASS**: Plan-set `2026-08-12-plan-set-timeout-characterization.md` G2 (RESOLVED — user approved). Age-guard scope confirmed: only same-cycle same-thread load+store, OLDER store keeps `+1`, YOUNGER store excluded, AMOs (same seqnum) excluded. Guard at `lsq_parent_cl.py:1270-1280`: `and s.pending_insert_store_seqnum < s.pending_insert_load_seqnum`. Younger store excluded (seqnum > load's → `<` is False → no `+1`). AMO same-seqnum excluded (`<` strict). Older store preserved. Pure @update_once (Layer 2-4); reads `pending_insert_*_seqnum` (Layer 1 callee writes). Existing `M(s.insert_load) < U(up_process)` and `M(s.insert_store) < U(up_process)` at `lsq_parent_cl.py:1970-1971` (ADR 0024 D1) guarantee both seqnums written before `up_process` reads. One `SeqNumWidth`-bit comparator. No new CAM. rvc PASS@877 (was TIMEOUT@20K/100K).

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-B2.1 | LOW | `pending_insert_*_seqnum` comparison relies on ADR 0024 D1 constraints being present — confirmed. No new constraint needed. | `lsq_parent_cl.py:1970-1971` | No action; documented for traceability |

### B3: `975bf0dd03` — ma_data: cancel must clear pending L1/L2 spec push
**Files:** 1 (`lq_core_cl.py`), +38/-0.

- **Spec/ADR/plan — CONCERN**: Plan-set `2026-08-12-plan-set-ma-data-l2-spec-race.md` G1 (RESOLVED). ADR 0033 §12 Q15 still says "payload: Only `(cluster_id, iq_local_id)` — NO mask." Cancel mechanism extended to pending buffer (Q15-adjacent), ADR 0033 §12 NOT amended for pending-buffer cancel-clear (F1 amended it for cancel-at-completion + seqnum payload, but pending-buffer cancel-clear is a new site — confirm coverage). LQCoreCL spec silent on L1/L2 shift speculation (prior F3.5 open).
- **Fix-claim — PASS**: Cancel-clear of pending L1/L2 spec push at `lq_core_cl.py:400-430` — clears `valid`, `cluster_id`, `iq_local_id`, `seqnum` for both L1 and L2 pending slots when matching. Constraint added: `M(s.push_l1_spec) < U(up_once_load_translated)` and `M(s.push_l2_spec) < U(up_once_load_translated)` at `lq_core_cl.py:2579-2586`. ma_data PASS@8203 (was FAIL@7309).
- **5-layer — PASS**: `_cancel_shift_speculation` runs in `up_once_load_translated` (Layer 4); writes to `pending_push_l1/l2_spec_*` (allowed in Layer 4). M<U constraint ensures Layer 1 push writes first, then Layer 4 cancel may clear. Layer 5 `up_clear` reads `valid=False` and skips. Inherits R15 waiver from D4 (established pattern).
- **Constraints — PASS**: New `M(push_l1_spec) < U(up_once_load_translated)` + `M(push_l2_spec) < U(up_once_load_translated)` ensure push lands before cancel scans pending buffer. **Resolves prior F3.3 for the pending-buffer race** (the new sub-case). NOT addressed: prior F3.3's committed shift-register cancel-vs-pop U<U (seqnum-mismatch suppression is defense-in-depth).
- **HW — PASS**: No new CAM. Pending-buffer slot is 1-entry per L1/L2; comparator on `(cluster_id, iq_local_id)`.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-B3.1 | MED | ADR 0033 §12 amendment debt (prior F3.1 partially closed by F1, but pending-buffer cancel-clear is a new site). Confirm ADR 0033 §12 covers pending-buffer cancel-clear; if not, amend. | `0033-global-iq-id-and-bitvector-dependgraph.md:392`; `lq_core_cl.py:289, 322, 400-430` | Confirm/amend ADR 0033 §12 |
| F-B3.2 | LOW | LQCoreCL spec silent on L1/L2 shift speculation (prior F3.5 — F1 added §3.13; verify coverage of pending-buffer cancel-clear) | `LQCoreCL_SubBlock_Spec.md` | Verify §3.13 (added by F1) covers pending-buffer cancel-clear |

### B4: `ec99747948` — auipc: squashed-head drain never consumes non-squashed
**Files:** 3 (`commit_cl.py`, `commit_rob_ifc.py`, `rob_cl.py`), +55/-9.

- **Spec/ADR/plan — CONCERN**: Plan-set `2026-08-12-plan-set-auipc-squashed-retire.md` G1 (RESOLVED — user chose Option B) — `squashed_only` qualifier. Commit_Block_Spec §3.2 ("retire in order, one committed instruction per cycle") was violated by bulk silent-retire; fix preserves optimization but adds guard. Spec NOT amended — `squashed_only` qualifier and bulk-drain optimization not in spec. Plan says "No spec/ADR change required" but the bulk-drain optimization is an undocumented spec extension.
- **Fix-claim — PASS**: `commit_rob_ifc.py`: `rob_retire_squashed_only` (CommitToROBReq, line 39) + `squashed_only` (ROBRetireReq, line 236) added with `to_dict`/`from_dict` round-trip. Default False. `commit_cl.py` Step 6 (`:962-981`): sets `rob_req.rob_retire_squashed_only = True` for squashed-head drain; reset to False in per-cycle clear. `rob_cl.py` BOTH retire loops break at first non-`is_squashed`: combinational `_rob_retire_method` (`:592-598`) + `up_rob_ff` step 7 (`:1703-1714`). auipc PASS under pytest-default + det=1 + PERM_SEED 0-9; 8 neighbors PASS.
- **5-layer — PASS**: Qualifier is a dataclass field passed via CalleeIfcCL — no new pending_*/state_* writes. Both retire loops in correct layers. Intra-`@update_ff` race (WB update sets `can_commit` and retire loop reads it in same `up_rob_ff` block) correctly identified as not constraint-fixable — matches pymtl3-modeling skill rule (intra-block sequential statement order IS deterministic).
- **Constraints — PASS**: No new constraints (correct: intra-@update_ff race — constraint cannot fix).
- **HW — PASS**: 1-bit qualifier on retire request + 1-bit `is_squashed` comparator per retire loop iteration. No new CAM.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-B4.1 | MED | Commit_Block_Spec §3.2 NOT amended to document bulk squashed-head drain optimization + `squashed_only` qualifier. Spec-vs-code gap. | `commit_cl.py:962-981`; `Commit_Block_Spec.md §3.2` | Amend Commit spec §3.2 |
| F-B4.2 | LOW | Plan-set says "No spec/ADR change required" but the bulk-drain optimization is an undocumented spec extension. | Plan-set `2026-08-12-plan-set-auipc-squashed-retire.md:117` | Reconsider — the optimization deviates from §3.2's "one per cycle" |

### B5: `a7706c1d1c` — rv64ui TIMEOUT: iq_cl NoOp→Int + NOP elimination + illegal-op fault
**Files:** 3 (`decode_cl.py`, `fu_pool_cl.py`, `iq_cl.py`), +109/-21.

- **Spec/ADR/plan — CONCERN**: Plan-set `2026-08-11-plan-set-iq-stall-regression.md` G1 (user override — two-part mechanism), G2 (approved), G3 (Option B — true-NOP elimination, no ROB slot). Part A spec: IQ_Block_Spec §5.1 line 512 ("Unmapped opClass → default route to IntIQ") — restored. Part B spec gap: FUPool_Block_Spec §1.5 (NoNeedFU `fu_idx=-1` → direct_complete) was never implemented; plan acknowledges Part B matches the *implemented* architecture, NOT FUPool §1.5. Part C spec gap: true-NOP elimination (no ROB slot) is a genuine spec extension (specified nowhere, forbidden nowhere) — NOT amended into any spec/ADR.
- **Fix-claim — PASS**: Part A: `cluster_id < 0 → P.Cluster_Int` before fanout indexing (`iq_cl.py:258-271`). Part B: illegal sentinel `mnemonic == 'unknown'` → fault_detect + fault_type=ILLEGAL_INSTRUCTION (`fu_pool_cl.py:969-972, 977-984`; constant `RiscvISA.FAULT_TYPE_ILLEGAL_INSTRUCTION` exists). Part C: true-NOP predicate (`IntAluOp/IntMultOp/IntDivOp` ∧ num_dests==0 ∧ fault==0 ∧ not serialize_after ∧ not is_branch) → `decoded_valid = not is_true_nop` (`decode_cl.py:1875-1907`). Legal fences (No_OpClass + compute) NOT faulted. Test-harness mocks NOT faulted (`_is_illegal = req.inst is not None and getattr(req.inst, "mnemonic", None) == "unknown"`). rv64ui-p-* 47/48 (pre-existing auipc default-schedule failure, fixed by B4).
- **5-layer — PASS**: Part A `_dispatch_method` (CalleeIfcCL Layer 1) — pure combinational normalization. Part B `_make_fu_operand_method` (CalleeIfcCL Layer 1) — sets bundle Wire fields, no state_* mutation. Part C `up_process` (@update_once Layer 2-4) — writes `decoded_valid[count]` (local Python var, not state_*).
- **Constraints — PASS**: No new same-cycle data dependencies. All three parts combinational.
- **HW — CONCERN**: Part A comparator + MUX. Part B `getattr(req.inst, "mnemonic", None) == "unknown"` is Python string compare — in RTL must be decode-time 1-bit `is_illegal` signal. Part C boolean predicate on decode fields. NOP elimination (no ROB slot) is realistic — real O3 cores drop NOPs at decode. No new CAM.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-B5.1 | MED | Part C (true-NOP elimination, no ROB slot) is a spec extension not amended into any spec/ADR. Plan acknowledges "specified nowhere, forbidden nowhere." | `decode_cl.py:1875-1907`; plan `2026-08-11-plan-set-iq-stall-regression.md:174-182` | Write ADR or amend Decode_Block_Spec + ROB_Block_Spec §3.6 |
| F-B5.2 | LOW | Part B discriminator uses Python `getattr` reflection on `mnemonic`. CL-acceptable; RTL needs decode-time 1-bit `is_illegal` signal. | `fu_pool_cl.py:969-972` | Document RTL-conversion note |
| F-B5.3 | LOW | FUPool_Block_Spec §1.5 NoNeedFU skip (pre-existing spec-vs-code gap) remains unimplemented; Part B's fault path is the defensive alternative. | `FUPool_Block_Spec.md §1.5` | Track as separate LOW |

### B6: `658e19ed4d` — block-test failures + ma_data
**Files:** 20 (most test files), +597/-256. Model: `lq_core_cl.py` (+15), `sq_store_cl.py` (+23).

- **Spec/ADR/plan — CONCERN**: Plan-set `2026-08-10-plan-set-block-test-failures.md` — D1 (tests-only for split), D3 (add ma_data to runner), D4 (update 3 block specs), D5 (P7 cancel-at-stall, user-approved 2026-08-11). P6 spec: `LSQ_Block_Spec.md §3.3` line 528 + 622 explicitly mandates `fwd_data = byte_select(state_sq[match].data, req_s - state_sq[match].phys_addr, size)` — P6 restores spec'd behavior. No spec gap. P7 spec gap: ADR 0033 §12 silent on L2 speculation entry when a load stalls before issuing L2 access. D4 spec amendments (BAC §3.2/T3, Fetch §3.11/§6.3, SQStore §3.10) verified touched.
- **Fix-claim — PASS**: P6 byte-select at 2 sites: `_forward_method` (`sq_store_cl.py:870-883`) and `up_process_forward` (`sq_store_cl.py:1564-1574`). Both compute `(entry["store_data"] >> ((_fwd_offset) * 8)) & ((1 << (size * 8)) - 1)` where `_fwd_offset = req_s - st_s`. Matches spec formula. P7 cancel-at-stall at 2 sites: `lq_core_cl.py:2227-2234` (pending_producers>0 branch) and `:2329-2336` (fwd_waiting_data branch). Both call `_cancel_shift_speculation(entry["cluster_id"], entry["iq_local_id"])`. Test-file updates match plan D1/D4. block tests 0 fails; rv64ui 51/51.
- **5-layer — PASS**: P6 `_forward_method` (Layer 1) + `up_process_forward` (Layer 2-4) — both pure combinational data return, no state_* mutation. P7 `up_once_load_translated` (Layer 4) calls `_cancel_shift_speculation` helper — inherits R15 waiver from D4 (established pattern).
- **Constraints — CONCERN**: P7 inherits prior F3.3 concern: `_cancel_shift_speculation` called from `up_once_load_translated` but NO `U(up_once_load_translated) < U(up_once_l1_shift)` / `< U(up_once_l2_shift)` constraint. Seqnum-mismatch suppression (D4) is defense-in-depth. B3 (later commit) added M<U for pending-buffer race but did NOT add U<U for committed shift-register cancel-vs-pop. Latent non-determinism under `det=0`.
- **HW — PASS**: P6 byte-select: shifter + mask, direct combinational. P7 cancel: pre-existing bounded scan. No new CAM.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-B6.1 | MED | P7 cancel-at-stall sites lack `U<U` constraints vs `up_once_l1/l2_shift` (prior F3.3 open). B3 added M<U for pending-buffer race but did not add U<U for committed shift-register cancel-vs-pop. Seqnum suppression is the only defense under `det=0`. | `lq_core_cl.py:2227-2234, 2329-2336`; contrast with Q16 constraints at `lq_core_cl.py:2225-2226` | Add `U(up_once_load_translated) < U(up_once_l1_shift)` and `< U(up_once_l2_shift)` to make cancel effective in all schedules |
| F-B6.2 | LOW | ADR 0033 §12 amendment debt for cancel-at-stall (prior F3.1 — F1 closed the in-ADR amendment for cancel-at-completion + seqnum; verify cancel-at-stall is also covered) | Plan `2026-08-10-plan-set-block-test-failures.md:368-370` | Verify ADR 0033 §12 amendment covers cancel-at-stall |

### F1: `e57d28ef38` — FP-ISA review follow-ups (F2.1/F3.3/F1.3)
**Files:** 16 files. Key: `csr_file_cl.py`, `iew_cl.py`, `write_back_cl.py`, `lq_core_cl.py`, `fp.isa`, `isa_header.py`, 3 ADRs (0036/0037/0038), ADR 0033 amendment, 3 block-spec amendments, 2 new test files.

- **Spec/ADR/plan — PASS**: F2.1 mechanism matches plan-set "Option b" (grill-approved): second `_pending_cmt_write` slot + `cmt_write` CalleeIfcCL consumed by SAME `up_csr_write` @update_ff. ADR 0011 (Accepted) extended in-line with dated comment (line 132). No new ADR needed. F3.3 matches ADR 0033 §12 (Status: Draft, grill-resolved): ADR 0033 §12 Q15 amended IN-ADR to document (a) seqnum payload field, (b) cancel-at-completion generalization of Q16. LQCore spec §3.13 added. F1.3 matches ADR 0012 (Accepted): `flags = 0` init in `fp.isa` execute() templates. F2.2 RESOLVED: `ReadOperand_Block_Spec.md` §1.7 + `O3_Execution_Spec.md` §4.1 amended. F1.2 RESOLVED: ADRs 0036/0037/0038 written.
- **Fix-claim — PASS**: All prior findings resolved (see §2 closure table). New test `TestTwoWriterSlots` (3 tests): fires `write()` + `cmt_write()` same cycle, asserts both committed after 1 tick; verifies rdy restore; verifies field-merge preserves frm. New test `test_lq_core_cl_f33_shift_cancel_ordering.py`: activates shift machinery (cfg_L1_HIT_LAT=3 → depth 2), forces same-cycle cancel/pop collision via D-Cache response, asserts no stale `fu_early_complete`. Documents it FAILS on canonical (no constraints), PASSES with constraints. Excellent coverage-gap regression test.
- **5-layer — PASS**: Layer 1 (CalleeIfcCL `cmt_write`) writes only `pending_cmt_write` (pending_*); reads `state_csr` for field-merge (allowed). Layer 5 (`up_csr_write` @update_ff) consumes BOTH `_pending_cmt_write` (line 659-662) and `_pending_write` (line 663+), clears each after applying. Reset path clears both (line 612). No new @update_ff block. WB rdy guard (`write_back_cl.py:728-739`): `if s.wb_csr_write.rdy.method is None or s.wb_csr_write.rdy()`. F3.3 constraints are same-cycle U<U (cancel writes valid bit before pop reads it) — matches skill's "constraints express SAME-CYCLE data dependencies only" rule. No cycle risk.
- **Constraints — PASS**: Prior F2.1 recommended `M(cmt_csr_write) < M(wb_csr_write)` — NOT added, correctly. With separate slots, no shared state to order. Prior F3.3 recommended `U(up_process) < U(up_once_l1_shift)` etc. — ALL 4 added verbatim (`lq_core_cl.py:2596-2599`):
  ```
  U(up_process) < U(up_once_l1_shift),
  U(up_process) < U(up_once_l2_shift),
  U(up_once_load_translated) < U(up_once_l1_shift),
  U(up_once_load_translated) < U(up_once_l2_shift),
  ```
  No keyspace collision: WB skips fcsr family (`if not _is_fcsr_family`); Commit only writes 0x003. Disjoint keys → no field-merge read-modify-write hazard across slots.
- **HW — PASS**: No new CAM. `_pending_cmt_write` is second scalar pending slot (direct-indexed, 1 entry) — HW-friendly (second register + write port). NOT associative search. Port count unchanged (2R+2W fflags SRAM unaffected). F1.3 fp.isa `flags=0` init: zero-cost in HW. F3.3 constraints: scheduling-only, no HW cost.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-F1.1 | INFO | ADR 0011 extension is in-code comment only, not a formal ADR amendment. Acceptable (relaxation, not hard-to-reverse decision). | `csr_file_cl.py:132` | Consider one-line ADR 0011 addendum for traceability |

### F2: `7e013385ab` — fp.py F4.1/F4.2 docstrings
**Files:** 1 (`fp.py`), +11 lines. Comment-only.

- **Spec/ADR/plan — PASS**: Documents the two load-bearing assumptions flagged in prior F4.1/F4.2. References ADR 0037 (Implemented) for exact-Fraction policy.
- **Fix-claim — PASS**: F4.1 documented at `fp.py:1296-1300` NOTE: "result bits go through host-double `math.sqrt`... NOT a bit-level algorithm... HW needs digit-recurrence/Newton-Raphson (ADR 0037)". F4.2 documented at `fp.py:1200-1205` LOAD-BEARING INVARIANT: "two-path design... relies on host double being exact for f32/f16... Do not change the format widths without re-examining this assumption".
- **5-layer — N/A** (comment-only).
- **Constraints — N/A** (pyisa layer).
- **HW — PASS** (documentation only).

**No findings.**

### F3: `704298a34f` — cl_check fv-strict cleanup
**Files:** 35 files (+2456/-1137). Key: `lsq_parent_cl.py` (-370 net), `lq_core_cl.py` (+450), `sq_store_cl.py` (+479), `iq_cl.py` (+289), `bpred_unit_cl.py` (+93), checker rules (r33, r_fv08), 4 new checker fixtures.

- **Spec/ADR/plan — PASS**: CL discipline fixes match 5-layer rule ("no direct cross-component state_* writes"): `lsq_parent_cl.py` converts 81 R15 violations → 13 write-classes routed through child CalleeIfcCL interfaces. CallerIfcCL pass-throughs (`//= `) replace manual CalleeIfcCL forwarder wrappers. IMPROVES spec alignment. fence_complete behavioral change (ADR 0029): moved from direct parent→child state mutation to registered CalleeIfcCL (child buffers `pending_fence_complete`, child's `up_clear` @update_ff applies `completed=True`). +1 cycle latency. CORRECT 5-layer fix (was a violation). Grill decision documented in-line ("ACCEPT +1 cycle (grill decision 2026-08-11)"). Checker rule fixes sound: r33 excludes string-literal dict-key subscripts; r_fv08 adds `any`/`all` to pure-builtins allowlist.
- **Fix-claim — PASS**: 178 errors + 59 warnings → 0 errors + 2 warnings (claim). 2 remaining are R33 amo_op string-token (user-declined). Spot-checked diffs confirm fixes: `csr_file_cl.py` `s._FP_FFLAGS` → module-level `FP_FFLAGS` (behavior identical); `commit_cl.py`/`write_back_cl.py` `range(head.robhi_num_dests)` → `range(s._cfg_max_dest_regs)` + `if _d >= head.robhi_num_dests: break` (behavior identical); `lsq_parent_cl.py` CalleeIfcCL forwarder methods → CallerIfcCL `//=` pass-throughs (behavior identical); `write_back_cl.py` `s.csr_read = CallerIfcCL()` annotated `# @export`. Block suites green per commit message.
- **5-layer — PASS**: fence_complete now textbook pending-buffer pattern: Layer 1 (`_fence_complete_method` CalleeIfcCL) writes `pending_fence_complete`/`pending_fence_complete_seqnum`; Layer 5 (`up_clear` @update_ff) consumes + applies `state_lq[f_idx]["completed"] = True` + clears pending. Reset clears pending. CallerIfcCL pass-throughs correctly expose child ports at parent level without intermediate state. No @update_ff calls external interfaces.
- **Constraints — PASS**: No new M<U/U<U constraints added or removed. fence_complete registered path needs no constraint (Layer 1 writes pending, Layer 5 consumes — implicit WR<RD). Pass-throughs add no same-cycle dependencies.
- **HW — PASS**: No new CAM. All changes: constant hoisting, loop bounding, CallerIfcCL pass-throughs, pending-buffer additions (scalar pending_* vars, not associative). fence_complete pending slot is 1 bool + 1 seqnum register.

| # | Sev | Finding | Evidence | Recommendation |
|---|-----|---------|----------|----------------|
| F-F3.1 | LOW | rv64ui ISA Testbench integration timeout (KNOWN REGRESSION, A/B-tested as P1-innocent). | Commit message | Track separately; verify it doesn't recur after these commits |
| F-F3.2 | INFO | bpred_unit_cl.py (+93) flagged as "plan-gap" — out of FP scope but touched. | `bpred_unit_cl.py` | Separate review for bpred plan-gap |

### F4: `d898572e90` — IEW fence_complete test fix
**Files:** 1 (`test_iew_cl.py`), +8/-2. Test-only.

- **All criteria — PASS**: Matches ADR 0029 (entry-clearing contract). 2-tick contract matches LSQParent sibling test (`TestADR0029FenceViaLsqEntries`) updated in F3. Docstring updated to reflect registered semantics. Test now observes `completed=True` at 2 ticks (was 1). Added `dut.sim_tick()` matches registered semantics: tick 1 buffers `pending_fence_complete` (CalleeIfcCL), tick 2 `up_clear` @update_ff applies `completed=True`. Per project_memory: "@update_ff writes are NOT visible in the same tick." Correct.

**No findings.**

---

## 5. New CAM Structures

| Commit | New storage? | Type | Size | Ports | CAM? |
|--------|--------------|------|------|-------|-----|
| S1 `dc816456cf` | No | H CSRs (direct dict entries); `force_virt` 1-bit field | — | — | NO |
| S2 `9610128bb0` | No | `FaultInfo` + `VMContext` dataclasses on existing interfaces | — | — | NO |
| S3 `c3acdbf405` | No | `cbo_type` 3-bit field on existing `StoreToDCacheReq` | — | — | NO |
| S4 `2e89f6fd70` | No | Runner script only | — | — | NO |
| T1 `8ce8f595ad` | No | MCONTROL 4-entry trigger array (pre-existing pattern) | 4 entries | — | NO (4-entry comparator array) |
| T2 `16a4d2ec8a` | No | — | — | — | NO |
| T3 `9b9ca838c3` | No | — | — | — | NO |
| B1 `c5b6d01801` | No (extends pre-existing) | 1-bit sticky `is_squashed` per SQ entry | `SQSize` bits | — | NO (direct-indexed entry schema field) |
| B2 `a4300c1878` | No | — | — | — | NO |
| B3 `975bf0dd03` | No | Pending-buffer slot clear (pre-existing 1-entry pending slot) | — | — | NO |
| B4 `ec99747948` | No | 1-bit qualifier on dataclass request | — | — | NO |
| B5 `a7706c1d1c` | No | Combinational discriminator + predicate | — | — | NO |
| B6 `658e19ed4d` | No | Shifter + mask (P6); pre-existing scan (P7) | — | — | NO |
| F1 `e57d28ef38` | Yes (minor) | 2nd scalar pending slot `_pending_cmt_write` (1 entry) | 1 entry | — | NO (direct-indexed scalar) |
| F2 `7e013385ab` | No | Comment-only | — | — | NO |
| F3 `704298a34f` | Yes (minor) | Scalar pending vars (`pending_fence_complete`, etc.) | cfg-bounded | — | NO (all scalar/cfg-bounded arrays) |
| F4 `d898572e90` | No | Test-only | — | — | NO |

**Total new CAM structures: 0.** All new storage is direct-indexed scalar pending slots, 1-bit sticky markers, or dataclass fields on existing interfaces.

---

## 6. Overall Verdict

All 17 commits are **functionally correct and approved** — they do what they claim, tests pass per plan-set docs, the 5-layer CL discipline is respected, and no new CAM structures were introduced.

### Strengths
- **F1 closes 11 of 13 prior-review findings** with correct CL discipline and strong regression tests (`TestTwoWriterSlots`, `test_lq_core_cl_f33_shift_cancel_ordering`). The F2.1 fix (separate `_pending_cmt_write` slot) is the cleaner of the two recommended options and eliminates the constraint need entirely.
- **S3 amended ADR 0018 in-commit** — the right way to keep spec and code in sync (positive counter-example to the amendment-debt pattern).
- **T2's 7-fix cascade** is clean across all 5 criteria with zero findings.
- **F3's fv-strict cleanup** IMPROVES CL layering (fence_complete registered path, child-interface routing) — converts 81 R15 violations to disciplined CalleeIfcCL routing.
- **T3's SMC coherence** matches ADR 0011 exactly with correct fence.i exclusion.

### Highest-priority follow-ups (before RTL conversion / broader workloads)
1. **Spec/ADR amendment debt paydown** (5 new instances — HF1): F-S2.1, F-B1.1, F-B3.1, F-B4.1, F-B5.1. Recommend a single doc-commit pass.
2. **Latent constraint non-determinism** (HF2): F-S2.2 (add `U(up_process) < U(up_once_waiting_data_to_executed)` OR document 1-cycle-delayed fault fire as acceptable); F-B6.1 (add `U(up_once_load_translated) < U(up_once_l1/l2_shift)` to close committed shift-register cancel-vs-pop).
3. **Open tracked items** (not blocking): F5.3 (sNaN-NV for float→float fcvt); BGE_DEBUG cleanup (deferred workflow diagnostic).

### Test status (per commit messages + status.md, not independently re-run)
- rv64mi-p-*: 16/17 PASS (1 illegal TIMEOUT = known SSIP gap)
- rv64si-p-*: 7/7 PASS
- rv64uz-*: 62/63 PASS
- rv64uf/ud-p-*: 23/23 PASS
- rv64ui-p-*: 54/54 PASS (incl. 3 leftovers + ma_data raised cap)
- rv64uc/um/ua-p-*: all green
- rv64mi/si trap/privilege: 67 PASS / 2 expected-FAIL (dirty, icache-alias — Sv39 deferred) / 1 expected-TIMEOUT (illegal SSIP)
- Hypervisor: 5/5 PASS
- rv64ssvnapot-p-napot: PASS@1196; rv64mzicbo-p-zero: PASS@915
- Block tests: 0 failures across all dirs
- Random-schedule sweep: 1100/1100 PASS per status.md
