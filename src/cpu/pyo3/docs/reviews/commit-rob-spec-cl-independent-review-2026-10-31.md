# Independent Review — Commit/ROB Block Specs and CL Implementation

**Date:** 2026-10-31
**Reviewer:** independent spec/CL review (main agent). Per task constraints this review is independent: no other report under `docs/reviews/` was read, and no sub-agents were used.
**Method:** full static read of every reviewed file end-to-end; no tests were executed; no code was modified.

## Scope

| Artifact | Path | Size |
|---|---|---|
| ROB block spec | `docs/block_spec_cl/ROB_Block_Spec.md` | 862 lines |
| Commit block spec | `docs/block_spec_cl/Commit_Block_Spec.md` | 737 lines |
| ROB CL | `pymtl3/o3/rob_cl.py` | 3181 lines |
| Commit CL | `pymtl3/o3/commit_cl.py` | 3926 lines |
| Supporting interfaces | `pymtl3/o3/interfaces/commit_rob_ifc.py`, `wb_rob_ifc.py`, `iew_commit_ifc.py`, `rename_rob_ifc.py` | read as needed |
| Wiring cross-checks | `o3_control_cl.py`, `lsq_parent_cl.py`, `decode_cl.py`, `rename_cl.py` (targeted greps only) | spot-checked |

The four primary artifacts were read completely; cross-block greps were used only to confirm or refute specific findings.

---

## 1. Executive summary

**Architecture verdict.** The commit/ROB design is architecturally sound and — in its P7 position-domain form — genuinely hardware-friendly *in intent*: slot-index identity keys (`rob_idx`) replace seqnum lookups, squash ranges are narrow `boundary_pos`/`youngest_pos` windows carried by a 4-deep SRE pool, the SRE cancel test is a direct 4:1 indexed lookup, commit arbitration reads no ages, and the free-on-complete discipline (reclaimed bit + can_commit gate + 6j retire gate + SRE drain) closes the classic squash double-free/reclaim holes. The spec is unusually honest about its own history (explicit SUPERSEDED/DELETED markers, OPEN gap labels).

**However**, the review found three high-severity findings — one major spec/CL divergence (ADR-0043 §20 G-38 emission implemented in neither side's spec'd form), one dead functional path (MCE `robhi_status==3` has no producer), and one real resource leak (every trap/interrupt take on an instruction with allocated destinations leaks those physical registers) — plus a cluster of spec self-consistency errata and several CL mechanisms that contradict the spec's own "no CAM / direct-index" claims.

**Finding index (severity in brackets):**

| ID | Area | One-line summary |
|----|------|------------------|
| F1 | Spec-CL | §20 G-38 `vsq_snap`/`lq_snap` emission + `rob_read_entry` port absent from CL; LSQ consumes a position bound instead |
| F2 | CL dead path | MCE head-time path gated on `robhi_status == 3` which nothing ever produces |
| F3 | CL leak | Faulted/interrupted head retire has no dest accounting → phys-reg leak on every trap take (G-49 / C1 acknowledged but the leak consequence is understated) |
| F4 | Spec-CL | `bc_thread_exiting` override documented as Commit-driven; Commit CL never drives it (dormant) |
| F5 | Spec-CL | `emptyROB` falling-edge arm unimplemented; `checkEmptyROB` arms one cycle later than spec; `has_stores_to_wb_prev` is dead state |
| F6 | Latent SMT | `up_rob` mirror-loop nesting bug; `_pending_free_walk` tuple arity mismatch; single-squash-per-cycle; selected-thread re-fetch TODO |
| F7 | Doc drift | rob_cl header claims a constraint `U(up_rob) < U(up_rob_ff)` that `add_constraints` does not contain |
| F8 | Low | `committedStores` term in the interrupt-take gate is vacuous (cleared at cycle top, read before any commit) |
| F9 | Spec scope | "seqnum is diagnostic" claim is contradicted by three functional seqnum uses that remain |
| S1-S11 | Spec | Internal spec consistency errata (pulse-vs-level, status=3 undefined, mod-ROBSize pseudocode, stale port table, ...) |
| G1-G10 | Spec | Self-containedness gaps (missing interface rows, unspecified behaviors) |

---

## 2. Spec quality review

### 2.1 Internal consistency (errata S1-S11)

**S1 — `rob_squash_done`: pulse or level? (medium).** ROB §3.5 states "`rob_squash_done[tid]` is a one-cycle registered pulse asserted on the ROBSquashing → Running transition cycle." But Commit §1.6 derives `bc_rob_squashing` from "`!rob_squash_done[tid]`", which only makes sense for a sticky *level*, and the CL exports `done_squashing_per_thread` (a level: True after the walk completes, True at reset) that Commit consumes exactly as a level (commit_cl.py, "Continue ROB squash" block, ~line 955: transition to Running when `rob_squash_done[tid]`). A one-cycle pulse would make `!rob_squash_done` assert in every idle cycle. Pick one semantics: level named `done_squashing` (recommended, matches CL) and fix ROB §3.5 + the §1.7 naming note.

**S2 — MCE encoding `robhi_status == 3` is defined nowhere (high, becomes F2).** Commit §3.2 step 7, §3.3 ("MCE head (`robhi_status == 3`)"), and §3.6 ("The MCE noCapableFU sentinel (0xFF / `robhi_status == 3`)") all consume status 3. ROB §2.2 defines the derived `status` encoding as exactly InROB(0) / CanCommit(1) / Squashed(2). No spec and no CL code ever produces 3 (`rob_cl.py` `_fill_head_inst`, lines 3017-3022, emits only 0/1/2). Either ROB §2.2 must define a fourth encoding (MCE) plus its producer, or Commit must route MCE exclusively through the WB-fault path.

**S3 — Insert `alloc_no` formula inconsistency (low).** ROB §1.1 says `rob_insert_alloc_no[i] = alloc_count + i`; §3.1's pseudocode says `resp.rob_alloc_no[i] = alloc_count - 1` (post-increment). These disagree whenever slot 0 of a bundle is not requested. The CL (correctly) assigns positions per *ack'd* slot via a running counter (`work_alloc`). State the rule as "the next value of the thread's running allocation counter, incremented per ack'd slot."

**S4 — Pseudocode modulus `mod ROBSize` vs `mod maxEntries` (medium).** ROB §3.2 retire (`(head_ptr + 1) mod ROBSize`), §3.5 squash-init (`squash_it = (tail_ptr - 1) mod ROBSize`), §3.6.2 walk start, and §2.1's `squash_it` init all use `mod ROBSize` on *per-thread* logical pointers. Under Partitioned/Threshold policies the per-thread pointer lives in `[0, maxEntries)` (§2.1 SMT addressing, §6.4); wrapping at ROBSize would let pointers escape the thread's partition. The CL wraps at `max_entries` everywhere (correct). Fix the pseudocode to `mod maxEntries[tid]`.

**S5 — "R5 applied at all four of its sites" (low).** ROB §3.6.2 claims R5 (same-cycle NEW-walk window) is applied at four sites. The CL applies it at exactly two (both inside the NEW-walk path: Phase-3 beat selection, rob_cl.py ~1395-1403; the NEW-walk `free_done` scan, ~1498-1508). The continue path relies on the committed SRE union — which is *correct* (the SRE transition commits one cycle after the request, so R5 is only needed on the request cycle). The spec's site count is wrong, and its own parenthetical ("the Phase-3 beat selection and both free_done scans") lists three sites, not four.

**S6 — §4.2 SRAM port schedule is stale w.r.t. HD-1 (medium).** The port table budgets "Read port 1: Commit head read — 1 entry/cycle", but the multi-normal-commit export (§1.7 `rob_head_batch_insts[commitWidth]`, plan-set 2026-09-26 HD-1) reads up to `commitWidth` contiguous entries per cycle on that same port. `rob_find`/`rob_peek` reads are also unbudgeted. A 2R/3W minimum is optimistic once the batch export is real; restate the port budget with the batch width, or state that the batch export is a multi-beat read over consecutive cycles.

**S7 — Direction typo (trivial).** Commit §1.2 lists `rob_clear_can_commit_seqnum` as "ROB → Commit"; Commit drives it.

**S8 — FIP-stall hold semantics worded dangerously (medium).** ROB §1.4: "when `cmt_fip_full` is asserted, the ROB holds `free_walk_ptr[tid]` and `rob_squash_walk_valid[]` stable across the stall cycle." Holding `rob_squash_walk_valid[]` stable would re-deliver the same beat and double-push FIP entries. The CL does the correct thing — emits *no* beats during the stall and holds the pointer (rob_cl.py, `fip_stall` guards at ~1378 and ~1634). Reword to "no beats are produced; the pointer is held."

**S9 — Signal-name collision in the abort rule (low).** ROB §3.6 "Abort generation" keys on "`rob_squash_req` && (replay/free walk in progress)" — but `rob_squash_req` is the Commit-to-ROB squash pulse, while the abort in the CL (and in spirit) keys on a *new walk request* (`rob_squash_walk_req`, Rename-to-ROB). §1.3 says Rename issues the walk request in the same cycle Commit asserts `rob_squash_req`, so they coincide today, but the naming invites a wrong RTL implementation. Use `rob_squash_walk_req` in the abort rule.

**S10 — `bc_rename_squash_rob_idx` offset-form wording (low).** Commit §1.6 calls it the "pre-offset form" while the CL drives the *offset* form (`slot - include`, commit_cl.py IEW-squash block) and reserves `bc_rename_squash_instr_rob_idx` for the raw (unoffset) form. The two adjacent rows' wording is ambiguous about which is offset; state both forms explicitly.

**S11 — History density (style).** Superseded material is retained in-body (§3.6.3 ledger rules, struck G-44 rows with later "SUPERSEDED 2026-10-17" corrections, P7/P8 re-key annotations inside tables). The do-not-implement markers are explicit and valuable, but three revision layers inline make the operative behavior hard to extract. Recommend moving superseded text to a history appendix, leaving one operative statement per behavior.

### 2.2 Self-containedness gaps (G1-G10)

**G1 — ROB §1.8 WB interface table is missing four signals its own §3.3 and §2.2 require (medium).** §3.3's P1 rule locates the entry by "`(wb_rob_update_tid[i], wb_rob_update_rob_idx[i])`" — neither `wb_rob_update_rob_idx` nor `wb_rob_update_tid` appears in the §1.8 table (only `seqnum`). Likewise `wb_rob_update_trap_updates` (ADR 0040 Mechanisms 1/2) and `wb_rob_update_fflags_val` (D9) are consumed per §2.2 but absent from §1.8. All four exist in the CL interface (`wb_rob_ifc.py`). Add the rows.

**G2 — `rob_squash_walk_phase[SquashWidth]` missing from ROB §1.4 (low).** §3.6.1 introduces "tagged `rob_squash_walk_phase = 0` ... Rename consumes the phase bit instead of classifying by range", and the CL drives phase 0/1 with -1 = no-beat — but the §1.4 signal table never declares it (width, encoding, the -1 sentinel).

**G3 — `ic_resolve` missing from Commit §1.1 (low).** The ADR-0048 resolve join (§3.7.1) consumes a branch-resolve payload delivered on `iew_to_commit` (`ic_resolve: BranchResolve`, present in `iew_commit_ifc.py`). The §1.1 table (squash/redirect signals only) has no row for it.

**G4 — WB update for a target not in the live window (low).** A completion arriving after the target retired (or after slot recycle) is silently dropped by the CL (the scan covers only the live window). Correct, but unspecified; state it in §3.3.

**G5 — Shared fault slot: age key unspecified, and it is a functional seqnum use (medium).** §2.2 defines the slot as holding "the oldest non-squashed faulted entry" without defining "oldest". The CL compares `wb_rob_update_seqnum[i] < _slot_seq` (rob_cl.py ~2588-2592) — a *functional* seqnum comparison in a design that declares seqnums diagnostic since P1. Either specify the age key as seqnum (and carve the exception out of the diagnostic claim) or re-key it to allocation positions.

**G6 — Insert-time fault stamping undocumented (medium).** ROB §2.2 says `fault` is "Written by: WB". The CL also stamps `fault` at insert from `ri_inst_fault` (fetch-translation fault, DECISION 1 2026-08-13; rob_cl.py `_fill_entry_from_inst`, ~3159-3175). This is functional behavior Commit relies on (trap on never-executed heads) — document the field's second writer and the `ri_inst_fault`/`ri_inst_fault_addr` payload in §1.1/§2.2.

**G7 — Sanctioned guard relaxation not recorded (medium).** Commit §3.6 specifies the trap guard as `inst_num == 0 && !iew_has_stores_to_wb[tid]`. The CL deliberately drops the stores term on the fault path (commit_cl.py, "The iew_has_stores guard from the spec is relaxed here..." ~2295-2302, to avoid an SQ-drain deadlock in bare-metal). A documented-in-code divergence is a spec gap: record it (or fix the SQ drain and restore the guard).

**G8 — Batch contract fallback (low).** When a ROB/harness fills only the scalar `rob_head_inst` (no batch arrays), Commit commits exactly one instruction (commit_cl.py "Contract fallback", ~2482-2490). Useful interop behavior; not in the spec.

**G9 — `committedStores` visibility window ambiguous (low).** §2.1 says "cleared at tick start"; the take gates read it before any same-cycle commit, so the term is vacuous there but meaningful in §3.9's conjunction evaluated at cycle end. State which cycle's value each consumer sees.

**G10 — Acknowledged OPENs (complete list, good hygiene):** G-49 trap-entry dest commit (§3.6), C1 interrupt dest accounting (§3.11), trap-latency table countdown mismatch (§4.2), drain interface unwired (Gap #3), `avoidQuiesceLiveLock` never set (§3.4), `bc_strictly_ordered_load` unpopulated (Gap #26), `canHandleInterrupts` hardcoded True (Gap #7), SRE-pool-size coupling note (ADR 0046 §3, rob_cl construct comment).

### 2.3 Logical coherence

The operative machinery is logically coherent:

- The **P7 position domain** is consistently applied at the CL: boundary = `alloc_no_of(slot) - prev` with the last-retired fallback; SRE union on positions; R5 same-cycle window; F2 half-range wrap invariant (assert in `_rob_sre_query`, rob_cl.py ~1817-1834); position monotonicity precondition argued at §3.6's end and preserved by count-based allocation.
- The **free-on-complete discipline** is closed: membership (SRE union union R5) x `can_commit` x `not reclaimed` gates the FIP push; the 6j retire gate makes the full-window `free_done` scan retirement-proof; the SRE drain (`last_retired >= youngest` to IDLE) provably coincides with the deleted ledger's release (ADR 0046 §1, gap_n = 0) and is load-bearing for walk liveness — correctly flagged as such.
- **Squash supersession** is coherent: monotonic boundary lowering on SQUASHING SREs (ADR 0034 §3.2), DISPATCHING-to-SQUASHING transition keyed on `youngest >= boundary`, abort re-initialization with new bounds, FIP carried across squashes with discard-site asserts (M-C).
- **Phase ordering** (continue walks to new squashes to commit to bus) is coherent, and the batch-truncation rule (never retire past a same-cycle squash boundary) prevents the FIP-free-of-committed-dest double-alloc.
- The one coherence wrinkle is the S2/F2 `status==3` hole (an encoding consumed by one spec, undefined in the other) and S1's pulse-vs-level contradiction.

**G-38 coherence caveat:** both specs present the `vsq_snap`/`lq_snap` per-entry frontiers + `rob_read_entry` anchor read + Commit emission as *implemented and load-bearing* (ROB §1.6/§1.7/§2.2 note; Commit §1.6 `squash_vsq_snap`/`squash_lq_snap` rows, §2.1 note, §3.7). See F1: none of it exists in the CL; the actual CL mechanism is a single position bound (`bc_rename_squash_pos`/`tail_pos`, consumed by the LSQ as `boundary_pos`). The specs' narrative and the CL's mechanism must be reconciled — as written, a reader cannot tell which is authoritative.

---

## 3. Hardware friendliness

### 3.1 CAM / associative structures

**No true CAM is required by the architecture** — this is the design's principal strength. `rob_idx` is the direct logical pointer (P1), positions are packed `(gen, idx)` counters with a half-range wrap rule (F2), the SRE pool is 4 deep with a direct indexed lookup, and arbitration is age-free. However, **the CL implements linear scans where the spec itself claims direct-index access**, which matters because the CL is the spec's executable reference:

1. **WB update lookup (highest impact).** ROB §3.3: "this is a **direct index computation** (decode `(tid, rob_idx)` → physical slot), **not a CAM**." The CL instead scans the live window per update — `for j in range(s._cfg_rob_size)` with an `entry.rob_idx == target_idx` compare (rob_cl.py up_rob_ff step 5, ~2517-2532) — i.e., O(count) per update, O(MaxWidth x ROBSize) per cycle worst case. The direct index + stored-identity check (the `rob_peek` pattern, rob_cl.py ~922-963) is available and O(1). The CL should match its own spec; as-is, an RTL team copying the reference would build the CAM the spec forbids.
2. **Reclaim-stamp application.** up_rob_ff step 1.5 (~2140-2164) scans the live window *per stamp* — O(SquashWidth x count) per cycle. Same direct-index fix applies (`_phys_index(tid, rob_idx)` + identity check).
3. **`free_done` full live-window scan** every walk cycle (new-walk ~1479-1509, continue ~1691-1713). The spec documents this ("a full live-window scan") and argues it retirement-proof — sound, but a pending-reclaim *counter* (incremented at walk beat production, decremented when a stamped entry retires) would make completion O(1) and remove the longest combinational path in the walk.
4. **`rob_find` window scan** — acceptable: rare corrective lookup; the spec correctly routes the branch-rate resolve join through `rob_peek` instead.
5. **`_in_sre_union`** — bounded 4-entry scan; fine. The F2 wrap assert adds one compare per SQUASHING SRE per query; checker-only, acceptable (or move behind an env/verify gate for synthesis).

### 3.2 Logic level balance between stages

- **Commit's `up_commit` is a single-cycle mega-phase** (~2,200-line `@update_once`): interrupt eligibility (4-5 CSR reads per thread via `csr_read`), squash-source priority chain, the commitWidth-wide batch loop with seven stop conditions, the bulk RenameMap call, LSQ `commit_stores`/`commit_loads` pops, FIP ring drain *and* push, and the full backward-bus assembly — all resolved "combinational within one CL cycle." Commit §4.1's phase table (phases 0-4) hints at pipeline stages but assigns **no stage boundaries and no registered cross-stage signals**. As RTL this cycle is unrealizable at frequency. The spec should define the stage split (e.g., stage A: walk-continue + interrupt capture + squash sources; stage B: head read + eligibility + arbitration; stage C: batch commit + RenameMap/FreeList/LSQ actions; stage D: bus assembly) and state which signals cross stages registered. Note two CL-internal orderings constrain any split: the P7 boundary-position derivation consumes the window export *refreshed earlier in the same cycle* (commit_cl.py ~878-897), and the batch truncation consumes the same-cycle IEW squash.
- **ROB insert ack path**: full-check (Dynamic: cross-thread sum) + SRE IDLE scan + per-slot virtual counts is combinational with Rename's driver; acceptable at InsertWidth <= 8, but it is the deepest forward-path combinational cone and should be called out.
- **Walk cycle**: Phase-2 + Phase-3 beat selection plus the `free_done` full-window scan in one cycle — the scan dominates; see 3.1(3).
- **Interrupt eligibility** reads `mip/mie/mstatus/mideleg/prv` (4-5 CSR reads per thread *every cycle*, `_compute_eligible_interrupt` ~3222+). Hardware should register the eligible-cause result and invalidate on CSR write; the spec should say so (today it reads as a per-cycle combinational CSR cluster).

### 3.3 Throughput / cycle latency

- **WB-to-commit eligibility: 1 cycle** (ADR 0004) — consistently modeled in spec and CL. Good.
- **Commit bandwidth**: commitWidth-wide batch, one thread per cycle, head-time actions one per cycle — matches §2.4/§4.2.
- **Recovery latency understated by the spec.** The SquashWidth-wide walk bus is *shared* between Phase 2 and Phase 3 in the CL (Phase 2 priority; Phase 3 gets leftover slots; beat budget capped at `beat_idx >= squash_width`, rob_cl.py ~1383). The spec's per-phase pseudocode implies SquashWidth beats *per phase* per cycle, and §4.1's `ceil(num_squashed / SquashWidth)` therefore understates recovery time whenever both phases produce beats in the same cycle. State the sharing policy (and its latency consequence) in §4.1.
- **`rob_read_head` is polled twice per cycle** in Commit's buffered-response path (once for the legacy response fill, once for the P7 window refresh, commit_cl.py ~878-897) — CL artifact; one read port in HW. Also note the acknowledged SMT TODO (head polled for `_state_selected_thread`, not the arbitrated thread; commit_cl.py ~1878 comment).
- **Trap latency**: the `trapLatency <= 1` fast path fires trap-squash at N+1; the countdown path fires at ~N+trapLatency+2. Spec §4.2's table (N+trapLatency / +1) matches neither; the spec already flags itself OPEN — close it with the actual cycle equation.
- **FIP**: depth `2 x SquashWidth x MaxDestRegs`, drain-then-push within a cycle, full `N_free` bandwidth during ROBSquashing, `cmt_fip_full` back-pressures only the walk — adequate and well-specified (ADR 0002 / M-C).
- **Port budget (S6)**: restate §4.2 with the HD-1 batch read width and the find/peek reads; the CL's actual per-cycle ROB access pattern is: 1 + commitWidth (head+batch) + SquashWidth (walk) + MaxWidth (WB) + InsertWidth (insert) + squash-invalidation writes + retire read-modify-write.

---

## 4. Functional correctness and CL/Spec conformance

### 4.1 Verified matches (strengths)

- Insert: per-slot ack with full + SRE-exhaustion back-pressure; SRE shared across the bundle; `rob_idx`/`alloc_no` returned combinationally and equal to the committed values (virtual-count/tail/alloc mirrors match up_rob_ff, rob_cl.py ~687-778 vs ~2629-2699).
- `youngest_seqnum` dual-writer arbitration: squash-time update wins over insert-time in the same cycle (rob_cl.py ~2681-2687 implements §3.5.1 exactly).
- WB update: discard-on-squash; write priority (walk > reclaim > ckpt > squash > WB > insert > retire > clear) matches §4.2 and the code order in up_rob_ff.
- Retire: `squashed_only` bulk drain with both stop conditions (non-squashed, squashed-but-not-reclaimed) mirrored in the combinational response and the committed state (`_rob_retire_method` vs step 7); `rob_retire_ack` semantics (m2) honored.
- Squash: initiation/invalidation walk/completion matches §3.5 including the thread-exiting override (ROB side), empty-ROB fast path, position-domain stop, shared-fault-slot release on squash and on retire.
- Recovery: 3-phase replay with B2 fix (start at head, ckpt mirrors diagnostic-only — the defect rationale is documented in-code at rob_cl.py ~1253-1273), skip-already-squashed, R5 same-cycle coverage, abort/re-init, empty-ROB M3 path.
- SRE lifecycle: allocation at first ack'd insert, youngest advance per ack'd slot, frozen-youngest after SQUASHING transition, drain on `last_retired >= youngest`, `dispatching_sre_id` clearing — matches ADR 0034 §2 as amended by ADR 0046.
- Commit: squash-source priority (trap > squashAfter > IEW), SRE cancel test as the functional guard with the seqnum checker + raise-on-disagreement (commit_cl.py ~1330-1400), boundary (slot, prev) transport on all three origins, tail-position fan-out (`bc_rename_squash_tail_pos`), batch stop conditions (R2.1 truncation, HD-2 fault-exclusive, HD-3 squashed, HD-4 BB-constant, non-spec candidate, `not can_commit`), bulk one-call RenameMap protocol with intra-call old-phys forwarding, `cmt_map_old_phys == new` skip, batch-tail aggregates (done_seqnum, PC advance with inst_size, commit_stores/commit_loads once with tail alloc_no — HD-8), FIP strict-priority drain with the two M-C conservation asserts, FIP carry across squashes (no clear).
- Interrupt path: core-owned eligibility (standard RISC-V mip/mie/delegation/priv gating with the specified cause priority), take-at-head with the specified gate, head-time trap dict via `csr_read` + `trap_write`, `_redirect` vectored mtvec/stvec, bit-63 sentinel handling, MCE 0xFF → mcause 0x13.
- Resolve join: `rob_peek` O(1) with identity + in-window + not-squashed self-check; owning-squash drop; stale-wrong-path classification via min SQUASHING boundary (counted, not gated); identity-bug raise preserved (§3.7.1 faithfully implemented).

### 4.2 Findings

**F1 [High, spec-CL divergence] — The §20 G-38 squash-range emission does not exist in the CL.**
ROB §1.6 declares the `rob_read_entry_*` arbitrary-index port and §1.7 the `rob_entry_vsq_snap`/`rob_entry_lq_snap` responses; ROB §2.2 declares the per-entry `vsq_snap`/`lq_snap` fields with a detailed write-edge/read-edge note; Commit §1.6 declares `squash_vsq_snap`/`squash_lq_snap` outputs and §3.7 shows the emission reading `rob_entry(anchor)`. A full grep of `pymtl3/o3/**` finds **zero** occurrences of `vsq_snap`, `lq_snap`, or `rob_read_entry`: `ROBEntry` has no such fields (its `__slots__`, rob_cl.py 79-134), the ROB has no `rob_read_entry` callee, Commit has no such caller or outputs. The CL instead fans out a single position bound — `bc_rename_squash_pos` (boundary) and `bc_rename_squash_tail_pos` (pre-squash tail, P2/D3) — which the LSQ parent consumes as `boundary_pos` (lsq_parent_cl.py ~993-1013, ~1965-2019). The position bound may be sufficient for the LSQ fan-out's actual needs, but then the specs describe a mechanism that was replaced and omit the one that exists. Consequences: (a) a reader implements G-38 in RTL and builds a port + entry fields nothing consumes; (b) the LSQ specs' cross-references ("the emission Commit §2/§3.7 carries") point at a non-existent payload. **Action:** either implement G-38 in the CL, or (more likely, given the position-bound fan-out works and is simpler) re-edit ROB §1.6/§1.7/§2.2 and Commit §1.6/§2.1/§3.7 to declare the G-38 form *not implemented* and document the position-bound emission as the operative mechanism (it is currently only implied via the P2/D3 `tail_pos` row and the LSQ spec).

**F2 [High, dead path] — The MCE head-time path is unreachable.**
Commit's step-7 branch keys on `head.robhi_status == 3` (commit_cl.py ~2110) and the batch stop checks it too (~2537), but nothing ever produces `robhi_status == 3`: ROB `_fill_head_inst` emits only 0/1/2 (rob_cl.py 3017-3022), and a full-tree grep finds no writer of 3. The noCapableFU fault therefore reaches Commit only as a WB-carried `fault` (if the FUPool emits one) — the dedicated status-3 head-time mechanism (and the spec's batch stop "MCE head (status==3)") is dead code. **Action:** define the encoding (ROB §2.2) and have decode/dispatch stamp `status = 3`-equivalent on the entry (or a dedicated `is_mce` field), or delete the branch and specify MCE purely as a WB fault with code 0xFF.

**F3 [High, resource leak] — Trap/interrupt head retire leaks the head's destination physical registers.**
Mechanism (all three head-time take paths — fault, interrupt, MCE-if-it-were-reachable): Commit retires the head with `rob_retire_count = 1` and *no RenameMap/FreeList accounting* (commit_cl.py: interrupt take ~2026-2032; fault path ~2446-2452), then the trap squash fires `trapLatency(+1)` cycles later. By then the head has left the ROB, so:
- the Phase-3 free walk never sees it (the live-window scans are bounded by `[head_ptr, head_ptr+count)`), and
- nothing commits the dest to the arch map either.
Net effect: every destination allocated (`allocated_new == 1`) by a trap-taking instruction is **neither freed nor committed — a permanent FreeList leak**. Frequency: one leak per faulting/interrupted instruction with `num_dests >= 1` (misaligned load/store faults, FP-interrupt boundaries, fetch-faulted instructions that still renamed dests — decode forwards `fd_inst_fault` instructions through rename with their decoded dest count, decode_cl.py ~2173+). The spec acknowledges the accounting hole twice — §3.6 G-49 note ("the current CL retires the faulting head with no RenameMap/FreeList accounting") and §3.11 OPEN ("its `newPhysReg` is neither committed nor reclaimed") — but frames it as a missing *semantic* (G-49 partial-result commit) rather than stating the operational consequence: unrestrained accumulation leads to free-list exhaustion and rename stall on fault-heavy workloads. Note the G-49 dest-commit fix (commit the dest via the §3.4 path, which frees `old_phys`) closes both the semantic gap and the leak in one mechanism. **Action:** implement G-49 (preferred), or add an explicit reclaim of the retired head's dests on the trap path; until then, document the leak in the spec's OPEN notes and bound it in testing.

**F4 [Medium, spec-CL] — `bc_thread_exiting` is never driven.**
ROB §1.6/§3.5 define the thread-exiting override as a Commit-driven input (carried on `ROBSquashReq.bc_thread_exiting`); the ROB CL implements it (rob_cl.py ~2401-2405); but Commit CL constructs `ROBSquashReq(tid, seqnum, rob_idx, boundary_prev)` without the field (commit_cl.py ~2906-2916) — it defaults False forever. Commit §3.4's scope note declares thread-exit out of scope, so this is *consistent* within Commit — but ROB spec presents the override as a live mechanism ("matches `rob.cc:325-328`"). Mark it dormant/not-implemented in ROB §1.6/§3.5, or wire it.

**F5 [Medium, spec-CL] — `emptyROB` four-way conjunction is only partially implemented.**
Spec §3.9 arms `checkEmptyROB` from two disjuncts: (a) `rob_entries_changed && rob_is_empty`, (b) the `iew_has_stores_to_wb` falling edge with `!committedStores`. The CL implements only (a) (commit_cl.py ~3343-3346); `has_stores_to_wb_prev` is written and committed (lines 664/813/3629) but **never read** — dead state. Additionally, the spec describes `checkEmptyROB` as a same-cycle combinational pulse ("cleared after evaluation; never persists"), while the CL arms it in one cycle and evaluates it the *next* (the bc_rob_empty block reads `_state_check_empty_rob`). The 1-cycle delay is benign for the latching consumers but is a timing-semantics divergence; and the missing falling-edge arm means the `bc_rob_empty` pulse can be missed when the last store's WB drains while the ROB is empty (the exact scenario the disjunct exists for). **Action:** implement the falling-edge arm (the state is already there), and align the spec's pulse timing with the implemented arm-then-evaluate-next-cycle behavior — or make it same-cycle.

**F6 [Medium, latent SMT] — MaxThreads > 1 hazards in the CL.**
(a) `up_rob`'s per-thread mirror block (rob_cl.py ~1882-1908) is nested inside `for _cs in range(P.MaxCheckpoints)` *after* the `for tid` loop has closed, so all the `_next_done_squashing`/`_next_squashed_seqnum`/`_next_*_walk_*`/`_next_entries_changed` mirrors use the stale loop variable `tid` (last thread only). Benign today because `_next_*` mirrors are write-only bookkeeping (up_rob_ff writes `_state_*` directly) and MaxThreads == 1, but it is a real defect that silently corrupts the 5-layer pattern if anything ever consumes the mirrors or SMT is enabled. (b) The no-walk else branch stores `_pending_free_walk` as an 8-tuple (rob_cl.py ~1757-1766) while every other site uses 9 (index 8 = `SQ_pos`) — currently unread, latent IndexError. (c) One squash request per cycle (first `squash_active` thread wins, commit_cl.py ~1560-1575) and the single-slot `_pending_iew` — fine for SMT=1, unstated for SMT>1. (d) The acknowledged selected-thread re-fetch TODO (~1878). Recommend fixing (a)/(b) now (trivial, no behavior change) and documenting (c)/(d) as SMT constraints.

**F7 [Low, doc drift]** — rob_cl.py's header (lines 17-21) claims "Constraint `U(up_rob) < U(up_rob_ff)` ensures 1-cycle latency", but `add_constraints` (2849-2856) contains only the `M(...) < U(up_rob)` group. commit_cl.py *does* declare `U(up_commit) < U(up_commit_ff)` (line 3689). Fix the comment or add the constraint.

**F8 [Low]** — The interrupt-take gate's `!committedStores[tid]` term (spec §3.11; commit_cl.py ~1962-1968) is vacuous: `_next_committed_stores` was cleared at cycle top and the take runs before any same-cycle commit. Only `iew_has_stores` actually guards. Harmless (conservative), but the spec should not list a term that cannot fire.

**F9 [Low, spec scoping]** — Three functional seqnum uses survive in a design that repeatedly declares seqnums "diagnostic": (1) the same-cycle batch truncation compare `head.robhi_seqnum > _batch_stop` (commit_cl.py ~2504-2510); (2) the shared fault slot's oldest-selection (G5); (3) the SRE-vs-seqnum checker verdict (`_sn_rej`, raise on disagreement). All are locally sound (same-cycle ordering, or checker-only), but the blanket "diagnostic since P1/P7" phrasing will mislead an implementer into dropping the fields. Scope the claim per-use.

**F10 [Low, acknowledged dead state]** — `bc_serialize_after_active` (tombstone), `tcSquash` (never set), `avoidQuiesceLiveLock` (never set), `drainPending`/`drainImminent` (unwired), `noSquashFromTC` (set, never consumed as a gate). All are acknowledged in the spec as gaps/tombstones — acceptable, but each is also a candidate for deletion to reduce state.

### 4.3 Conformance matrix (operative behaviors)

| Spec item | CL location | Status |
|---|---|---|
| ROB §1.1/§3.1 insert (+SRE assignment, P1/P7 resp fields) | `_rob_insert_method` + up_rob_ff step 6/6.5 | Match |
| ROB §1.2/§1.7 per-thread projections | `_rob_read_head_method` | Match (batch export per HD-1; port budget stale, S6) |
| ROB §1.3/§1.4 walk request/response | `_rob_squash_walk_method` | Match, except phase field undeclared (G2) and stall wording (S8) |
| ROB §1.5 ckpt save/restore metadata | pending reqs + up_rob_ff step 2 | Match (B2 respected; mirrors diagnostic-only) |
| ROB §1.6 read/retire/squash/find/peek/sre_query | corresponding callees | Match; `bc_thread_exiting` input dormant (F4); `rob_read_entry` **absent** (F1) |
| ROB §1.8 WB interface | `_rob_wb_update_method` / WBToROBUpdate | Functional match; 4 signal rows missing in spec (G1) |
| ROB §2.2 entry format | `ROBEntry` | Match except `vsq_snap`/`lq_snap` absent (F1) and insert-time `fault` writer undocumented (G6) |
| ROB §2.3 SMT policies | `_is_full`/`_free_entries`/`_phys_index`/`_make_max_entries` | Match; Dynamic RR rotation documented as unimplemented (spec agrees, CONTEXT item 1) |
| ROB §3.2 head read/retire | callee + step 7 | Match |
| ROB §3.3 WB update | step 5 | Functionally match; **mechanism diverges** (scan vs direct-index, §3.1(1)) |
| ROB §3.4 clear can_commit | step 8 | Match (Commit CL no longer sends it — Fix 11; spec Commit §3.5 note matches) |
| ROB §3.5 squash + override | steps 3-4 | Match; override input dormant (F4) |
| ROB §3.5.1 youngest update | step 3 + insert suppression | Match |
| ROB §3.6 3-phase walk + R5 + 6i/6j + abort + M3 | `_rob_squash_walk_method` | Match; R5 site count wrong in spec (S5); beat budget shared (§3.3) |
| ROB §3.7/§3.8 find / free-entry query | `_rob_find_method` / helpers | Match |
| ROB §6 FSM | up_rob_ff steps 3-4, 7 | Match |
| Commit §1.1 iew_to_commit | `_iew_from_method` + IEW block | Match; `ic_resolve` row missing (G3) |
| Commit §1.2 Commit↔ROB | split CallerIfcCL ports | Match; clear_can_commit unused by design (documented) |
| Commit §1.3/§1.4 RenameMap/FreeList | bulk rmap call + fl_req | Match (one-call-per-cycle ruling; HD-5 width fix in place) |
| Commit §1.5 FIP | `fip_write` + ring | Match (M-C carry; asserts at discard sites) |
| Commit §1.6 backward bus | `_next_bc_*` assembly | Match except G-38 emission absent (F1) and falling-edge arm (F5) |
| Commit §1.7 `iew_has_stores_to_wb` | `backward_ctrl_in` | Match (prev latch dead, F5) |
| Commit §1.9/§3.11 interrupts | capture + take | Match; dest accounting OPEN (F3) |
| Commit §3.2/§3.3 batch commit | batch loop | Match; MCE stop dead (F2) |
| Commit §3.4 normal commit actions | batch body | Match; HD-6 no-CSR-write honored; D9 mapped read honored |
| Commit §3.5 non-spec release | non-spec branch | Match (canonical gate restored; Fix 11 no-clear) |
| Commit §3.6 fault/trap | fault branch + head-time dict | Match; guard relaxation undocumented (G7); dest leak (F3) |
| Commit §3.7 squash initiation | squash sources + SRE cancel | Match |
| Commit §3.7.1 resolve join | `_br` block | Match |
| Commit §3.8 squashAfter | Phase 1 latch + Phase 2 | Match (P8 rob_idx latch included) |
| Commit §3.9 emptyROB | section 7 | Partial — falling-edge arm missing (F5) |
| Commit §3.10 FIP drain | section 6 | Match |
| Commit §3.12 drain | state only | Acknowledged gap |
| G-38 (both specs) | — | **Absent from CL** (F1) |

---

## 5. Recommendations (prioritized)

1. **Reconcile G-38 (F1).** Decide: implement the per-entry `vsq_snap`/`lq_snap` + `rob_read_entry` emission, or re-edit both specs to declare the position-bound emission (`bc_rename_squash_pos`/`tail_pos` -> LSQ `boundary_pos`) as the operative mechanism and mark G-38 not-implemented. Until then the specs describe an interface that does not exist.
2. **Close the trap dest leak (F3).** Implement G-49's trap-entry destination commit (commit the dest through §3.4's RenameMap path; the returned `old_phys` frees via the existing FreeList lane) — this simultaneously fixes the partial-result semantics and the leak. Update §3.6/§3.11 OPEN notes with the leak consequence.
3. **Fix or delete the MCE status-3 path (F2/S2).** Define the encoding and its producer, or route MCE solely via the WB fault (0xFF -> mcause 0x13 already works through the fault branch).
4. **Spec errata sweep (S1, S3-S10, G1-G4, G6-G9).** Small, mechanical edits; none change behavior. Highest value: S1 (pulse vs level), S4 (modulus), S6 (port budget vs HD-1), G1 (WB rows).
5. **Make the CL match its own no-CAM claims (§3.1).** Convert the WB lookup and reclaim-stamp application to direct-index + identity check; replace the `free_done` full scan with a pending-reclaim counter. These are CL-internal (no interface change) and remove the worst RTL-translation traps.
6. **Define Commit's pipeline stages (§3.2).** Turn §4.1's phase table into a real stage assignment with registered cross-stage signals; call out the two same-cycle dependencies that constrain the split.
7. **Hygiene (F5-F8).** Implement the falling-edge arm (state exists); fix the `up_rob` nesting and the 8-tuple; drive or mark-dormant `bc_thread_exiting`; fix the rob_cl header constraint comment.
8. **SMT posture (F6c-d).** State explicitly in both specs that the current CL is validated for MaxThreads == 1 and list the known SMT hazards (single squash slot, single `_pending_iew`, selected-thread re-fetch TODO, Dynamic RR rotation unimplemented).

## Appendix A — Files reviewed

- `src/cpu/pyo3/docs/block_spec_cl/ROB_Block_Spec.md` (full)
- `src/cpu/pyo3/docs/block_spec_cl/Commit_Block_Spec.md` (full)
- `src/cpu/pyo3/pymtl3/o3/rob_cl.py` (full)
- `src/cpu/pyo3/pymtl3/o3/commit_cl.py` (full)
- `src/cpu/pyo3/pymtl3/o3/interfaces/commit_rob_ifc.py`, `wb_rob_ifc.py`, `iew_commit_ifc.py` (relevant classes in full)
- Targeted greps: `o3_control_cl.py` (walk-request wiring, bc bus forwarding), `lsq_parent_cl.py` (squash boundary consumption), `decode_cl.py`/`rename_cl.py` (fetch-fault path), full-tree greps for `vsq_snap|lq_snap|rob_read_entry`, `bc_thread_exiting`, `robhi_status = 3`, `has_stores_to_wb_prev`.

## Appendix B — Method and limitations

- Static review only; no simulation was run and no test corpus was exercised. Findings F3's leak-rate impact and F5's miss scenario are argued from code paths, not measured; both carry "verify under fault/interrupt-heavy tests" actions.
- Line numbers are from the reviewed revisions and are approximate where marked (~).
- Independence: no document under `docs/reviews/` was opened; the spec references inside the two block specs (ADR/plan-set cross-references) were used as cited by the specs themselves.
