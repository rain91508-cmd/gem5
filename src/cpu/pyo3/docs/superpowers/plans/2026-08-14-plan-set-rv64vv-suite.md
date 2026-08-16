# Plan-set: rv64vv suite — pass all 173 `rv64*-v-*` Sv39 VM variant tests

> **Status:** GRILLED + AUTHORIZED (2026-08-14) — **Option 1 (P3a yields) approved**.
> **PLAN-GAP (round 1):** implementer realized the fix ONCE — it works (delayed_commit
> clears, fault emits fc=12) but the fetch-fault NOP (`machInst=0`) is re-decoded by
> `dispatch_cl.py:466` (all-zeros → reserved C_addi4spn), executes, and the
> execute-path fc=2 OVERWRITES the ROB fc=12 → Commit traps fc=2 (not delegated) →
> terminate(841). Root cause: dispatch never propagates `ri_inst_fault` onto the
> inst object, so the `ReadOperandBaseCL` pre-exec-fault short-circuit
> (`inst.fault is not None`, read_operand_base_cl.py:446) never fires.
> **RE-GRILL (round 1):** user approved Option 1 (stamp `ri_inst_fault`) with the
> refinement that the **fault address = the inst's PC** (Spike mmu.cc:64 → mtval=virt;
> ROB DECISION 1 already falls back to `entry.pc` at rob_cl.py:2029-2031). So dispatch
> stamps `inst.fault` only; the addr is already `0x2a00` on the ROB. ReadOperand's
> `direct_complete` must carry `inst.pc` as the fault address (currently `actual_target=0`
> zeroes mtval at WB write_back_cl.py:812-817). **RE-GRILL CONFIRMED: PC-as-fault-addr
> (2026-08-14).**
> **PLAN-GAP (round 2, implementer):** the two-site fix (dispatch stamp + read_operand
> bundle addr) CRASHES: `ReadOperandIntCL.direct_complete` is UNWIRED — `iew_cl.py:545`
> connects only `ro_mem.direct_complete //= write_back.direct_complete`. The stamped
> `inst.fault=12` fires the short-circuit, which calls the unwired port → TypeError.
> The natural third site (wire `ro_int.direct_complete //= wb.direct_complete`) produces
> `UpblkCyclicError` — both ro_int + ro_mem call the single shared WB `direct_complete`
> callee, and the M<M constraints (write_back_cl.py:1041-1046) close a cycle.
> **RE-GRILL (round 3, ESCALATION — cap-2 exceeded):** user chose **wire
> `ro_int.direct_complete`** (closest to the analyzer's mechanism; WB already uses the
> per-cluster pattern ro_inst_issued_int/bypass_query_int). The implementer MUST also
> resolve the M<M UpblkCyclicError (a concrete constraint pattern, not a new mechanism)
> — via per-cluster direct_complete callee ports in WB (mirroring bypass_query_*), or an
> equivalent constraint-safe resolve. Spec `ReadOperand_Block_Spec.md` §3.2 requires the
> non-mem pre-exec-fault short-circuit → model wiring lags spec (flagged).
> **PLAN-GAP (round 3):** the wiring fix works (crash gone, block tests green,
> demand-paging happens, 2 traps delegate correctly) BUT two NEW mechanisms needed:
> **(Gap 1, `-v-`-specific):** after demand-paging maps the user page (A+D set,
> `pte=0x2001805f`), a U-mode fetch of 0x2a00 STILL faults → 3rd fault NOP → `handle_fault`
> assert → exit 0x41. Candidate: post-delegation S-mode fetch storm at the U-page
> producing stale fault NOPs that survive the trap-squash, and/or the PTE store not yet
> visible to the fetch walker.
> **(Gap 2, `-p-` regression):** the dispatch stamp (`inst.fault = ri_inst_fault`) fires on
> `rv64ui-p-add` too — a NORMAL `-p-` instruction carries a nonzero `ri_inst_fault`, the
> stamped NOP short-circuits, fetch livelocks at unloaded 0x800006c0. Root: `fd_inst_fault`
> is the correct "never-execute" discriminator (decode already uses it for true-NOP
> exclusion), but `ri_inst_fault` is broader and leaks onto normal instructions. A
> fault-source discriminator is needed — a NEW mechanism beyond round 3.
> **ESCALATION: past cap-2 — user grill needed on the two distinct design decisions.**
> **USER DECISIONS (2026-08-14):**
> **Gap 1 — fence-drain mechanism (user):** make `sfence.vma` wait until ALL dcache
> writes are visible to all walkers (dcache write → TB mem), THEN unblock the pipeline —
> so the store-forwarding probe is NOT needed for either walker (I-side or D-side). This
> is a sync-complete mechanism, not a probe. Feasibility to verify: does the demand-paging
> `handle_fault` path have an sfence.vma after the PTE store? Can the fence be made to
> wait for TB-memory writeback (a TB-side fence-completion handshake) so a post-fence
> fetch-walk sees the committed PTE? If the A/D-writeback case has no software sync, the
> probe may still be needed for that sub-case — analyzer must confirm.
> **Gap 2 — fd_inst_fault discriminator (user):** the dispatch stamp should key on
> `fd_inst_fault` (the fetch-fault source), NOT the broad `ri_inst_fault`. `fd_inst_fault`
> is already the decode-side discriminator for true-NOP exclusion (decode_cl.py:2005).
> Need to pin: is `ri_inst_fault == fd_inst_fault` (then why does p-add's normal inst have
> it — the `.get("fault", 0)` fallback picking a different field?) — and thread the
> correct discriminator so only genuine fetch-fault NOPs short-circuit.
> **Revision analyzer round 4 dispatched on `sa-rv64vv-bootstrap-pymtl3` to pin both
> mechanisms precisely (fence-drain feasibility for Gap 1; fd_inst_fault source for Gap 2).**
> **ANALYZER ROUND-4 FINDING (2026-08-14) — BOTH GAPS REDIRECT TO ONE ROOT CAUSE:**
> **Gap 1 (fence-drain):** VIABLE but NOT the fix — the fence ALREADY waits on the store
> drain (commit_cl.py:1171-1184 `not iew_has_stores`), and the walker reads the CORRECT
> PTE (A+D set, `pte=0x2001805f`, `walk_fault=0`). The "still faults" is the TB icache
> responder's `_is_addr_loaded(paddr)` heuristic (o3_core_bare_metal_tb_cl.py:245-250,
> 669-673): the demand-paged page PA 0x80060a00 is allocated in `s.pages` (by the
> handler's memcpy) but NOT in `loaded_ranges` (the ELF PT_LOAD ranges) → responder
> forces fault=12 → 3rd fault NOP → handle_fault assert → exit 0x41. Fence-drain is
> documented as already-satisfied; NOT a new handshake. The D-side `_dcache_fwd_probe`
> stays (A/D sub-case has its own flush_page but a younger walk can race with no fence —
> they coexist).
> **Gap 2 (fd_inst_fault discriminator):** `ri_inst_fault == fd_inst_fault` (direct
> pass-through, `.get("fault")` fallback is dead code). The p-add regression is NOT a
> normal instruction carrying a fault — it's the SPECULATIVE end-of-text fetch NOP at
> 0x800006c0 (past text end 0x800006bc, page allocated but outside the range) getting a
> GENUINE `ri_inst_fault=12` from the SAME `_is_addr_loaded` heuristic. The dispatch
> stamp is CORRECT; the INPUT is wrong.
> **THE ONE FIX (both gaps):** the TB icache responder's fetch-access-fault policy — treat
> a PA as fetchable when its 4 KiB page is **allocated in `s.pages`** (written by ELF load
> OR by the demand-paging memcpy), not merely when it falls inside `loaded_ranges`. Affected:
> `up_icache_resp` + `_is_addr_loaded` (o3_testbench/o3_core_bare_metal_tb_cl.py). Spec-gap:
> the "unloaded PA → fc=12" heuristic is undocumented (ADR 0039 documents the walker fault
> path but not this heuristic). **Re-grill pending user consensus on the ONE-fix redirect.**
> **RE-GRILL (2026-08-14):** user approved Option 1 (allocated-page policy) and asked:
> "is a fence.vma completion handshake also necessary, as this ensures writes to be
> visible to the walker?" **Answer: NO — already guaranteed by construction.** Verified
> ordering: TB `up_dcache_process` does `mem_write` (o3_core_bare_metal_tb_cl.py:335)
> BEFORE sending the store resp/ack (:343); the SQ pops its head and clears `storeInFlight`
> only after the resp (`_store_complete_method`, sq_store_cl.py:986-1015); `iew_has_stores`
> (gates fence release, commit_cl.py:1171-1184) is False only when `storesToWB==0 AND NOT
> storeInFlight AND NOT pending_store_complete AND NOT pending_commit_stores`
> (lsq_parent_cl.py:2245-2252). So `mem_write` happens-before resp happens-before SQ-pop
> happens-before `iew_has_stores` clears happens-before fence release. **The fence already
> waits for store→TB-memory visibility; a fence-completion handshake is redundant.** The
> ONE fix (allocated-page policy in `_is_addr_loaded`) stands alone.
> **IMPLEMENTER ROUND-4 (2026-08-15): SUCCESS + residual throughput gap.** Both targets
> PASS with enough cycles: `rv64ui-p-add` @2224, `rv64ui-v-add` @36669 (was FAIL 0x41 /
> TIMEOUT); all regressions green (si-dirty, si-icache-alias, ssvnapot, ui neighbors);
> block tests 100 passed + Dispatch/ReadOperand/WriteBack/ROB/Fetch all green. **BUT the
> `-v-` tests exceed the 20000-cycle budget:** the `evict`→`memcmp` kernel copy loop
> (physical 0x80002124-0x80002138, S-mode kernel-megapage VA `0xffffffffffe02124`) is a
> tight 4-instruction `beq a3,a4, loop_top` that **mispredicts EVERY iteration** (373
> `DEC_MISPRED` BTB-miss events, ~40-60 cyc/iter, ~18K cyc/memcmp). A real BTB predicts a
> loop branch after 2 iterations — this is a **bpred/BTB-training deficiency**, not
> inherent slowness (unlike lrsc's 1024 serialized SC iterations). Suspect: the
> sign-extended S-mode kernel-megapage PC (`0xffffffffffe0xxxx`) breaking BTB
> indexing/tag — would affect ALL S-mode/hypervisor fetch, a latent bpred bug.
> **ESCALATION (past cap-2):** two paths — (a) raise the `-v-` runner cap (matches lrsc
> precedent, fastest to all-pass, accepts the throughput cost), or (b) investigate the
> bpred/BTB sign-extended-PC indexing as a NEW mechanism (benefits all S-mode fetch,
> but a deeper new arc).
> **USER DECISION (2026-08-15): path (b) — fix the BTB sign-extended-PC bug.** The
> `-v-` evict→memcmp loop (S-mode kernel-megapage VA `0xffffffffffe02124`, physical
> `0x80002124`) mispredicts EVERY iteration (373 `DEC_MISPRED` BTB-miss, ~40-60 cyc/iter,
> ~18K cyc/memcmp) — a real BTB predicts a loop branch after 2 iterations. Strong suspect:
> the sign-extended S-mode kernel-megapage PC breaking BTB indexing/tag — would affect ALL
> S-mode/hypervisor fetch (a latent bpred bug). **New mechanism (past cap-2) — analyzer
> dispatched to pin the exact bpred/BTB defect.**
> **ANALYZER (2026-08-15): sign-extension is a RED HERRING — the BTB is NEVER trained
> for ANY address/mode.** The `bb_idx` (basic-block-history anchor) plumbing is dead
> end-to-end: `build_inst` never sets `fd_inst_bb_idx` (verified absent, per_thread_fetch_
> cl.py), the FTQ never propagates `bb_idx` to non-branch entries, Decode sends
> `dec_bpu_bb_idx=0` (decode_cl.py:1645 `getattr(...,0)`), the placeholder squash is
> dropped (hist_buf[0] invalid), and Commit never sends `bc_commit_bb_idx` (stays None).
> Evidence: a full v-add run has **0 BTB_UPDATE, 0 BTB_COMMIT, 0 BTB hits in 177K accesses**;
> both the S-mode loop (`beq` VA 0xffffffffffe02138) AND the M-mode `memset` loop (`bgeu`
> 0x80002070) mispredict every iteration. Index/tag math is IDENTICAL for VA/PA (set 14,
> full-int tag) — a correct install would hit under either. p-add has the same defect (0
> BTB_UPDATE) but passes because its branches are one-time, not loop-back edges.
> **Proposed mechanism:** restore the `bb_idx` flow so BTB-miss branches get a valid
> history anchor and the commit walk trains the BTB: (1) FTQ propagates the most recent
> branch's `bb_idx` to subsequent non-branch entries (FTQ_Block_Spec §1.1); (2)
> `build_inst` sets `fd_inst_bb_idx` from `pt_ftq_bb_idx` (already wired); (3) Decode →
> BAC `dec_bpu_bb_idx` carries a valid anchor → the type=2 placeholder squash inserts a
> hist_buf entry (BPredUnit_Block_Spec §3.6) instead of dropping; (4) ROB stores the
> branch's `bb_idx` and Commit emits `bc_commit_bb_idx` (BAC_Block_Spec §3.2) so the
> update walk targets a real bb_idx; (5) the existing `_do_update_step` → `btb_update_req`
> fires once the walk reaches a valid anchor.
> **IMPLEMENTER (2026-08-15) — PLAN GAP:** the 5-site mechanism as specified only carries
> the **anchor** (`-1`, INVALID in the cold-bootstrap `-v-` case), NOT the placeholder's
> allocated `new_bb_idx`. The commit walk targets `-1`, stops before training
> (`curr(0) != target(-1) && next==INVALID`), `BTB_UPDATE` never fires, and placeholders
> accumulate unreleased → p-add hist_buf-exhaustion regression. **Missing link:** the
> type=2 placeholder's allocated `new_bb_idx` (from `bpu_squash_resp`) must be written
> back into the branch's ROB entry so the commit walk targets it (Frontend_Block_Spec §3.3
> Case 4: "placeholder bb_idx reaches commit → `bc_bb_idx = new_bb_idx`"). The
> `bpu_squash_resp` response path is UNWIRED in the model.
> **USER QUESTION (2026-08-15): "why is training initiated by the ROB commit walk?"**
> **Answer:** it's the only architecturally-correct point — BTB training needs a branch
> whose outcome + target are *resolved* (non-speculative), which exists only at commit.
> The BAC fires `bpu_update_req` on Commit `doneSeqNum` (bac_cl.py:500-513); the walk
> traverses `hist_buf` up to the `bc_commit_bb_idx` boundary (bpred_unit_cl.py:943-1067),
> training each retired branch via `btb_update_req` (bpred_unit_cl.py:1205). Training
> earlier (decode/execute) would corrupt predictors with squashed-speculative state. This
> is standard O3 (gem5 BPredUnit::update from the commit path). It's also WHY the
> `bpu_squash_resp` path is needed: the placeholder's `new_bb_idx` must reach the ROB so
> the commit walk targets a REAL bb_idx, not the invalid anchor.
> **RE-GRILL (2026-08-15): user approved continuing the bpred arc — round-5 analyzer
> dispatched to pin the exact `bpu_squash_resp` → ROB writeback mechanism.**
> **ANALYZER ROUND-5 (2026-08-15):** the type=2 placeholder's `new_bb_idx` is produced by
> `StorageManager.insert_after()` but DISCARDED at the `hist_insert_after` boundary
> (`Type=None`); `BPUSquashResp` (bpu_squash_ifc.py:91-109) is never returned; the ROB has
> NO bb_idx storage; Commit never emits `bc_bb_idx`/`bc_commit_bb_idx` (o3_control_cl.py
> hardcodes them). **Mechanism:** `_buffer_squash` pre-allocates and returns
> `BPUSquashResp(valid,new_bb_idx)`; BAC stores `_last_valid_bb_idx`; Decode patches the
> branch's dr-entry bb_idx; thread `dr_inst_bb_idx → ri_inst_bb_idx → ROBEntry.bb_idx →
> robhi_bb_idx`; Commit emits `bc_bb_idx` + `bc_commit_bb_idx`; fix the type=2 req (add
> `dec_bpu_pc`, correct pc/target); make the placeholder BTB update unconditional per §3.6.
> Also flagged a compound bug: BAC sends `pc=target` (bac_cl.py:521,535) — spec P3b wants
> `pc=dec_bpu_pc, target=dec_bpu_next_pc`.
> **USER QUESTION (2026-08-15): "the squash is for instruction after the mispredicted
> branch, not the branch itself — as long as the branch commits it can be trained. Correct?"
> **Answer: YES, correct.** The squash discards YOUNGER instructions; the mispredicted
> branch itself commits. `_do_squash` type=1 marks the anchor entry `mispredict=True,
> actuallyTaken, target` and trains cPred `squashed=True` (bpred_unit_cl.py:1143-1156).
> **CLARIFIED (2nd user question — "what's the difference between options 1 and 2? the
> placeholder's bb_idx is resolved at decode, so no commit-time difference"):** correct —
> there is NO difference in WHICH entry is trained; the two options target DIFFERENT
> prediction halves, so they are COMPLEMENTARY, not alternatives:
> - **Option 1 (`cfg_update_btb_at_squash=True`)** moves the **BTB (target)** install to
>   the corrective squash (bpred_unit_cl.py:1016 `not cfg` skips the walk; :1199/:1257
>   install at squash).
> - **Option 2 (full §3.5.3)** is the **gshare counter (direction)**. The code
>   (gshare_cl.py:492-501): a `squashed=True` train does Step 1 (restore GHR) + Step 2
>   (replay direction into GHR) but **"Step 3: DO NOT update counter tables"**. So the
>   direction does NOT influence future predictions of that PC — the loop branch never
>   learns its taken direction. **Both are needed for the `-v-` always-taken loop.**
> **RE-GRILL (2026-08-15): user approved BOTH — `cfg_update_btb_at_squash=True` (BTB
> target at squash) AND the full §3.5.3 amendment (gshare counter at squash) — on top of
> the round-5 `bpu_squash_resp` → ROB writeback path.**
> **RE-GRILL CONFIRMED (2026-08-15, 2nd):** user chose **"Do both"** — the authorized
> mechanism is: (A) round-5 `bpu_squash_resp` → ROB writeback (pre-alloc + same-cycle
> resp; thread dr/ri/ROB/robhi bb_idx; Commit emits bc_bb_idx + bc_commit_bb_idx; fix
> the type=2 req pc/target); (B) `cfg_update_btb_at_squash=True` (BTB target at
> corrective squash); (C) §3.5.3 amendment (gshare counter updates on a squashed train).
> **Implementer dispatched with all three.**
> **RECREATE ATTEMPT 2 (2026-08-16) — PARTIAL:** the recreate implementer rebuilt rounds
> 4-5 (TB allocated-page policy + the 3-part bpred: 2076 block tests green, p-add @2221,
> regressions green) but **MISSED rounds 1-3** (P3a-yields, dispatch fault stamp,
> ReadOperand PC-as-fault-addr, per-cluster direct_complete wiring) → v-add TIMEOUTs
> deadlocked at the bootstrap sret 0x80000150 (confirmed: pristine canonical deadlocks at
> the SAME point — rounds 1-3 are what break that stall). **Rounds 1-3 documented below;
> implementer re-dispatched to add them on top of the current copy (rounds 4-5).**
> **R3b CONSTRAINT RESOLUTION (2026-08-16):** the naive per-cluster M<M edges
> (`M(dc_<c>) < M(bq_<c>)`) are the cycle — the five `bypass_query_<c>` ports SHARE one
> `_bypass_query_method` object, so an M<M edge fans out through the shared method to ALL
> clusters' up_process (complete-digraph SCC → UpblkCyclicError). Resolved with U-only
> edges (`M(dc_<c>) < U(up_process)`) — same-cycle insert visibility for WB's F3 scan
> suffices; direct_complete bundles (NoNeedFU / pre-exec-fault / predicate-false) carry no
> real dest data, so the value-bypass M<M ordering is not load-bearing.
> **FULL FIX SET (rounds 1-5) for the final merge:**
> R1 `per_thread_fetch_cl.py` P3a-yields (gate P3a on `_pending_status != Squashing`);
> R2 `dispatch_cl.py` `inst.fault = _ri_fault` when nonzero;
> R3a `read_operand_base_cl.py` direct_complete carries `FaultInfo{fc, fa=inst.pc}`;
> R3b `write_back_cl.py`+`iew_cl.py` per-cluster `direct_complete_{int,float,branch,
> vector,mem}` + wire all `ro_<c>.direct_complete`;
> R4 `o3_core_bare_metal_tb_cl.py` allocated-page fetch policy (`_is_addr_loaded`);
> R5 the 3-part bpred (A+B+C) above.
> **MERGED (2026-08-16):** all 21 files merged copy → canonical (byte-identical, verified
> on canonical by a sub-agent): v-add PASS @35316, p-add PASS @2221, si-dirty/icache-alias/
> ssvnapot PASS, block tests green (IEW 1 pre-existing). `run_all_rv64vv.sh` added
> (VV_CYCLES=60000 cap). Full 173-test sweep in flight. Spec docs updated: Fetch §1.4
> `fd_inst_bb_idx` carrier, BPredUnit §3.5.3 amendment. **Committing next.**
> **DECISION (2026-08-16): user chose COMMIT + RAISE CAP (option 1).** The bpred
> mechanism (Parts A+B+C) is correct + merged-able (BTB trained, all regressions green),
> but the mid-block-branch gap is DEFERRED as a TODO. **User observation:** "normally
> there should NOT be a mid-block branch — fetch or decode SHOULD insert a placeholder
> for it. Need further investigation." This is recorded as an open TODO (why don't
> mid-block branches like 0x8000205c bgeu / 0x80002964 jal ra / 0x80002078 jal x0 get a
> placeholder — are they meant to be FT-exits and the FTQ/Fetch block-boundary logic is
> missing their exit, or is a mid-block-branch placeholder mechanism genuinely absent?).
> The `-v-` runner gets per-test cycle-cap overrides (VV_CYCLES=60000, lrsc precedent).
> **Implementer report (2026-08-16):** 16 mechanism + 4 test files changed; v-add PASS
> @38631 (BTB_UPDATE 170, FT-exit memcmp loop mispredicts 365→1); all regressions + 648
> block tests green. **Phase 2 COMPLETE — moving to merge.**
> **INCIDENT (2026-08-16):** the main agent accidentally re-ran `make_pymtl3_copy.sh
> --force` on `sa-rv64vv-bootstrap-pymtl3`, DESTROYING the implementer's 16-file fix set
> (the copy is now pristine canonical). **Recovery:** the implementer's full transcript
> (5.3 MB, 150 Write/Edit calls) + the 4 test files (which survived, in o3-block-tests/)
> are intact. **Implementer re-dispatched** on the fresh copy to recreate the validated
> fix (same authorized mechanism A+B+C).
> **SPEC-GAP (grill trigger):** Fetch_Block_Spec §1.4 does NOT list `fd_inst_bb_idx` as a
> DynInst field, yet Decode_Block_Spec §3.3 uses `inst.bb_idx` — the Fetch→Decode bb_idx
> carrier is undocumented; no ADR covers ROB-side bb_idx storage (`o3_control_cl.py`
> defaults `bc_bb_idx=0`/`bc_commit_bb_idx=None` — the model's unwired placeholder).
> **Grill pending user consensus on the bb_idx-flow restoration mechanism.**
> **RE-GRILL (2026-08-15):** user approved restoring the `bb_idx` flow, and asked "why
> is this issue previously not causing issues? if the BTB is not trained, how is the
> program previously correctly executing on mispredict?" **Answer: the BTB is a PURE
> performance accelerator, not a correctness structure.** A BTB miss → predict
> not-taken/fall-through (`bpred_unit_cl.py:780` "no branch detected" → `target=pc+4`
> → line 849 "no target forces not-taken"). When a branch is actually taken, a
> mispredict-squash redirects fetch to the correct target — the committed architectural
> result is IDENTICAL, just slower (one squash per taken branch). `-p-` tests pass because
> their branches are one-time or fall-through; `-v-` exposes it because the evict→memcmp
> loop is the first tight back-edge loop (~100s of taken iterations). **Restoring bb_idx
> is a performance fix (predict the loop after 2 iterations), not correctness.** The dead
> bb_idx has been a latent ~40-60 cyc/taken-branch tax on ALL loop-heavy code (S-mode +
> hypervisor) — fixing it benefits everything, not just `-v-`.
> **Date:** 2026-08-14
> **Analyzers:** `sa-rv64vv-bootstrap-pymtl3` (2 parallel: A = bootstrap redirect /
> sret→S-mode sepc; B = Sv39 S-mode fetch-translation path). Both converged on the
> SAME root cause (mutual corroboration).
> **Problem:** ALL 173 `rv64*-v-*` riscv-tests TIMEOUT (det=1 seed=0) with the model
> never decoding one instruction — fetch livelocks at the user VA `0x2a00`.
> **Gold trace:** N/A — this Spike build traps on `csrwi mnstatus,8`/H absent; the
> passing `-p-` equivalents (rv64ui-p-add, rv64si-p-dirty, rv64ssvnapot-p-napot) are
> the reference.

---

## Cross-fix conflicts

- **Single shared-file concern:** `pymtl3/o3/per_thread_fetch_cl.py` is the ONLY
  model file either analyzer wants to change. The two mechanisms (P3a-gate vs
  P3a-clears-dc) are ALTERNATIVES for the SAME code site — the grill picks ONE;
  there is no merge-order conflict because there is only one fix to apply.
- **No other block touched:** the TB walker (`o3_core_bare_metal_tb_cl.py`) and the
  DTLB/LSQ path are CORRECT per both analyzers — no change needed there.

---

## Problem RVV — `delayed_commit` stuck True in the fetch FSM livelocks all `-v-`

### Root cause (both analyzers, cycle-accurate)

The `-v-` bootstrap `sret` (return-from-trap) commits at cyc≈5474 and triggers a
**trap-squash** that sets fetch to `Squashing` with `delayed_commit=True` (via
`do_squash`). In `PerThreadFetchCL._check_signals_and_update()`, **Priority 3a**
(`TrapPending → Running/FtqWait`, added 2026-08-07 for a TrapPending-exit deadlock)
fires on the **stale committed `_state_status == TrapPending`** in the SAME cycle,
consuming the `Squashing` transient. Only **Priority 6** (`Squashing → Running`,
line ~780) clears `_pending_delayed_commit`; P3a bypasses it. With `delayed_commit`
stuck `True`, the subsequent U-mode Sv39 **fetch page fault on the unmapped user
page** (`vaddr=0x2a00`, `pte=0x0`) is **deferred forever**
(`_process_cache_completion` faults only when `NOT delayed_commit`), no fault
DynInst ever emits, no instruction enters the pipeline → hard livelock.

### Why `-p-`/rv64si-p-dirty pass

Their `mret` returns to M-mode (satp ignored → bare fetch, no translation fault), so
the stuck `delayed_commit` is harmless. Only the `-v-` tests `sret` to **U-mode**
where Sv39 fetch-translation faults — exposing the bug.

### Corrected premises (both analyzers refuted)

- The redirect target **`0x2a00` is architecturally correct**: `vm_boot` writes
  `tf.epc = test_addr − DRAM_BASE = 0x2a00` (the user VA, not `0x80002a00`). NO
  high-bit-drop bug.
- The test body runs in **U-mode**, not S-mode (`pop_tf` doesn't restore SPP).
- The page-table mapping is a **2 MiB megapage** (PTE `0x200000cf`), not 1 GiB; the
  walker handles it correctly.
- The TB walker + page-table handling is CORRECT — the livelock is the **fetch FSM**,
  not the translation walk.

### Proposed mechanism (functional spec — grill picks ONE)

Invariant: **`delayed_commit` is asserted only during squash recovery and must be
cleared before fetch resumes normal operation at the trap-redirect PC.**

- **Option 1 — P3a yields to a same-cycle commit squash (state-table aligned,
  BOTH analyzers' primary; **GRILL-APPROVED 2026-08-14**):** in Priority 3a, do NOT
  fire when `_pending_status == FetchStatus.Squashing`. A same-cycle commit squash
  must override the `TrapPending` exit (Fetch_Block_Spec §6.3: `TrapPending | Commit
  squash | Squashing — New squash overrides`). Fetch stays `Squashing` one cycle,
  Priority 6 fires next cycle (`Squashing → Running`, clearing `delayed_commit`),
  the deferred fetch-page-fault emits → flows to Commit → fc=12 → delegated
  (medeleg bit 12) → stvec → `trap_entry` → `handle_fault` demand-maps user page 2
  → `pop_tf` retries → test body runs → tohost.
- ~~Option 2 — P3a directly clears `_pending_delayed_commit` on exit~~ **(NOT
  chosen — rejected at grill because it skips the intentional Squashing-transient
  invariant per_thread_fetch_cl.py:777 explicitly guards against, and bypasses the
  canonical Priority 6 dc-clear site.)**

### Affected block(s)/functions

- `pymtl3/o3/per_thread_fetch_cl.py` — `_check_signals_and_update()`, Priority 3a
  (~line 734-745). Single-model-file change.
- (No change to `o3_core_bare_metal_tb_cl.py` / `_sv39_walk_fetch` / DTLB/LSQ.)

### Repro recipe + validation test set

```
export PYO3_PYMTL3_COPY=/home/cp/gem5/src/cpu/pyo3/sa-rv64vv-bootstrap-pymtl3
export PYTHONDONTWRITEBYTECODE=1 PYMTL3_SEED=0 PYTHONHASHSEED=0 PYMTL3_DETERMINISTIC_SCHED=1
cd /home/cp/gem5/src/cpu/pyo3
timeout 60 python3 tools/sched_bisect/pyo3_run_one.py rv64ui-v-add --max-cycles 3000
# → TIMEOUT (fetch stuck at 0x2a00, dc=True); with fix → PASS well under 20K
```

Validation:
- **Target:** all 173 `rv64*-v-*` (start with `rv64ui-v-add`; then per-suite).
- **Regression:** `rv64ui-p-add`, `rv64si-p-dirty`, `rv64ssvnapot-p-napot` (the
  working Sv39/reference paths), the full `-p-` suites.
- **Block tests:** Fetch front-end — `test_per_thread_fetch_cl.py`,
  `test_fetch_cl.py`, `test_bac_cl.py` (the P3a site).

### Spec/ADR ref + flags

- **Spec:** `Fetch_Block_Spec.md` §2.11 priority chain (P2 commit-squash > P3/3a trap
  handling), §3.9 Fault Handling (deferred fault gated on `delayedCommit`), §6.3
  state table (`TrapPending | Commit squash | Squashing — New squash overrides`).
  `delayedCommit` purpose (§2.11 `doSquash()`): "prevent interrupts during recovery".
- **P3a history:** added 2026-08-07 plan-set
  (`docs/superpowers/plans/2026-08-07-plan-set-sd-fencei-deadlocks.md`) to fix a
  TrapPending-exit deadlock; did not address the P3a-vs-same-cycle-squash /
  `delayed_commit` interaction.
- **ADR 0039** (o3_execute, Accepted): the fetch-page-fault is the TB walker
  reporting an unmapped user page; the S-mode demand-paging handler is the intended
  consumer.
- **Spec gap (flag — grill trigger):** the spec's §2.11/§3.8 priority chain does not
  explicitly state that P3a must yield to a same-cycle commit squash OR clear
  `delayed_commit`. Only §6.3's "New squash overrides" implies it. **Hard decision:
  Option 1 (P3a-gating) vs Option 2 (P3a-clears-dc) is a real trade-off** — the grill
  must pick one for the implementer.

---

## Out of scope / deferred

- **H/Smrnimi ISA enablement for `mnstatus`:** the pyisa `_CSR_INFO` intentionally
  ABSENT mnstatus (matching Spike rv64gc) BUT the model's CSRFileCL accepts unknown
  CSRs silently (why rv64si-p-dirty PASSES its `csrwi mnstatus,8`). The `-v-`
  bootstrap also does `csrwi mnstatus,8`; since dirty passes, the model accepts it
  and this is NOT a blocker. Only if a `-v-` test later depends on mnstatus
  semantics would this need a grill decision. Flagged for awareness.
- **Vector extension (OP-V 0x57):** structurally unsupported; no `rv64uv-*` suites
  exist in this tree. Not part of `-v-`.
