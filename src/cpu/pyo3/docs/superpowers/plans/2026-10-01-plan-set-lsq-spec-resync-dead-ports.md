# Plan-Set: LSQ spec re-sync + dead-port removal (2026-10-01)

Source: LSQ interface audit session (2026-10-01). Spec-reference: `LSQ_Block_Spec.md`
top-level §1 wins per its own layering ruling (§1.11 Q1-8). All code removals follow the
no-fallback/raise-loudly directive: fixtures are updated, nothing is kept for tests only.

Cross-fix conflict map (files touched by more than one item):

| File | Items |
|------|-------|
| `lsq_parent_cl.py` | 2 (ic_drain), 3 (squash_complete), 4 (ldstq_count), 5? (inst_list_idx) |
| `LSQ_Block_Spec.md` §1 | 1, 2, 3, 4, 5, 6, 7 |
| `LSQParentCL_SubBlock_Spec.md` | 2, 3, 4, 5, 8 |
| `iew_cl.py` | 2 (drain FSM) |
| `test_lsq_parent_cl.py` | 2, 3, 5? |
| `test_iew_cl.py` | 2 |

Merge order: all model-file edits batched into ONE build (det-sched tie-break is
`co_firstlineno`-sensitive — never gate an interim build), then re-gate.

---

## Item 1 — §1.2 signature drift (spec-only fix)

**Problem:** §1.2's STA row documents `predicated=False` on `execute_store_addr`; the code
(`lsq_parent_cl.py:615`) has no such parameter (only `execute_load` has it, GAP-R3-1).
The STD row `(sq_idx, data, tid, squashed=False)` omits the code's `inst_list_idx=0`
(or, per Item 5 ruling, the row is rewritten once `inst_list_idx` is removed).

**Mechanism:** rewrite the two §1.2 rows to the exact implemented signatures.
Resolution of Item 5 decides the STD row's final form.

## Item 2 — ic_drain removal (spec + code)

**Problem (drift 3):** the spec's §1.3 `ic_drain` row claims "@update_once stops issuing
new D-Cache/DTLB requests" and per-tid `drain_done[tid]` with an in-flight condition. The
code implements none of that (no request gating; aggregate `state_drain_done` from LQ+SQ
counts only). Root finding: the trigger `stalls_drain[tid]` on the master backward bus has
NO writer anywhere (only the `[False]*nt` resize at `o3_control_cl.py:312`); BAC v2's
internal drain state only ever resets; fetch's `StallFlags.drain` is a downstream latch of
the same dead bus field. The entire IEW drain FSM is production-unreachable.

**Mechanism (scope decision GRILL-1):**
- **Scope A (LSQ-only):** delete `lsq.ic_drain` + `pending_drain*`/`state_draining` +
  the `state_drain_done` term from IEW's `next_drained` conjunction; IEW keeps
  broadcasting to the other 9 receivers. Leaves 9 dead receivers in place.
- **Scope B (full FSM removal — RECOMMENDED):** delete in IEW: `pending_stalls_drain`,
  `state_ic_drain`, `next_drained`, `up_commit_drain`, `up_broadcast_drain`,
  `up_check_drained`, `s.drain_complete` (zero external callers), the 10 `ic_drain_*`
  output ports, and the `bc_ldstq_count`-adjacent bus decode. Delete in every receiver
  (dispatch, iq, fu_pool, read_operand_base [covers the 5 RO variants], write_back,
  lsq_parent): the `ic_drain` CalleeIfcCL + `pending_ic_drain_*`/`state_ic_drain` state
  + the accept-gating branches keyed on it. Delete fetch's `stalls_drain` consumption
  (`fetch_cl.py:731-734`, `_next_stalls_drain`, `pt_stalls_drain` threading,
  `per_thread_fetch_ifc.pt_stalls_drain`/`pt_new_stalls_drain` fields,
  `per_thread_fetch_cl` handling) and `BackwardCtrlBus.stalls_drain` (+ `from_dict`
  entry). Delete `dispatch.drain_complete` / `write_back.drain_complete` if IEW is their
  only consumer (verify `fu_drained()` separately — may have other consumers).
  Fixture updates: `test_iew_cl.py` (16 hits), `test_lsq_parent_cl.py` (11 hits),
  `test_read_operand_cl.py`, Fetch tests, `test_decode_cl.py:184` bus-attribute
  allowlist. Spec: delete §1.3 `ic_drain` row, §1.4 `drain_done` row,
  `LSQParentCL_SubBlock_Spec.md` §1.5/§3.5/§3.10 drain parts.

**Invariant restored:** no interface without a live producer AND consumer; spec describes
implemented behavior only.

## Item 3 — squash_complete removal (spec + code)

**Problem (drift 4):** spec §1.4 documents `squash_complete(tid)` → IEW Control ("IQ may
resume issue"). Zero consumers in the model tree; the only references are the port itself
(`lsq_parent_cl.py:417`, fire at :1884) and block tests (existence test :180, pulse test
:198, and a TlbiController harness stub `test_tlbi_controller_cl.py:219`).

**Mechanism:** delete the port + `pending_squash_complete` + the fire branch; delete spec
§1.4 row and sub-block spec §1.14; update the three test sites (delete the two LSQParent
tests; replace the TlbiController stub line).

## Item 4 — ldstq_count removal (spec + code)

**Problem (drift 5):** spec says routed via backward bus as `bc_ldstq_count` (Issue 13);
code exposes a plain method `_ldstq_count(tid)` (`lsq_parent_cl.py:1066-1072`) with zero
consumers and never populates any bus field.

**Mechanism:** delete the method + spec §1.4 row (and the sub-block spec §3.10 mention).
Contestable (GRILL-3): if the Fetch SMT `LSQCount` policy is planned, the alternative is
wiring `bc_ldstq_count` — new feature work, contrary to the directive.

## Item 5 — inst_list_idx (QUESTION ANSWERED; removal decision GRILL-2)

**Answer to "what does inst_list_idx do?":** Historically (pyisa ADR 0002 / spec §1.10
C5) it carried the IQ `instList` index so the LSQ could fire `fu_or_lsq_done_idx` at
completion to release the instList entry. ADR 0028 eliminated the instList (IQ entry
freed at issue; ADR 0033 §10 moved deallocation to `fu_real_complete(cluster_id,
iq_local_id)`). Today the argument is **write-only dead plumbing**: accepted in all three
execute signatures, buffered into pending slot dicts (`lsq_parent_cl.py:579/631/659`),
and never read — zero `["inst_list_idx"]`/`.get("inst_list_idx")` reads model-wide; the
old consumption sites carry "ADR 0028: inst_list_idx removed" comments
(`lsq_parent_cl.py:1484/1704`, `lq_core_cl.py:307`, `sq_store_cl.py:302`).

**Mechanism (GRILL-2):** full removal — drop the parameter from the three execute
signatures, the pending slot dicts, the `FUCompleteBundle.inst_list_idx` field
(`fu_complete_ifc.py`), the ReadOperand setter, and the two FUPool fire sites
(`fu_pool_cl.py:2293/2343`); update tests that pass `inst_list_idx=ILIDX`. Alternative:
keep + document as legacy (rejected by the no-dead-plumbing standard unless user rules
otherwise). Block tests pass it positionally in places — fixture sweep required.

## Item 6 — document bc_contribution (spec-only)

**Mechanism:** add a §1.4 subsection: `bc_contribution` CallerIfcCL(Type=BackwardCtrlBus),
fired every cycle from `up_bc_contribute` (@update_once); fills exactly
`bc_free_lq_entries[tid]` / `bc_free_sq_entries[tid]` / `bc_iew_has_stores_to_wb`
(aggregate replicated per-thread); consumers = Rename (`rename_cl.py:1543-1544`, dispatch
capacity) and Commit (`commit_cl.py:797`, fence.i release ordering); the fence.i constraints
`M(commit_stores) < U(up_bc_contribute)`, `M(store_complete) < U(up_bc_contribute)`; reads
last-cycle-committed `state_*` — correct for a backward bus.

## Item 7 — §1 updates for the ADR 0033 output family + minor fixes (spec-only)

**Mechanism:** add a §1 interface table (new §1.14 or extension of §1.4) for:
`fu_real_complete(cluster_id, iq_local_id)` → `iq.fu_real_complete_from_lsq` (LDA IQ-entry
deallocation + wakeup, fired at D-Cache response / split-merge / forward-hit / Q13
squashed-LDA / translation-fault sites); `sb_setReg(dest_phys_reg)` →
`scoreboard.wb_set_req_from_lsq` (cycle N); `fu_early_complete(cluster_id, iq_local_id,
seqnum=0)` → `iq.fu_early_complete_from_lsq` (ADR 0033 §12 speculative wakeup at L1 hit);
`fu_nack(cluster_id, iq_local_id)` → `iq.fu_nack` (L1-miss undo). Note the SQ-side bridges
(`sq_store_*_bridge`) required by pymtl3's 1-to-1 `//=`. Fix §1.6 tag formula (ADR 0022
bit-field `[is_sq:1][is_frag1:1][idx:N]`, `cfg_tag_n = ceil(log2(max(LQSize,SQSize)))`,
frag1 tag = `(1<<cfg_tag_n)|idx`) replacing `LQSize + SQ index`; fix §1.5's
"base + LQSize + SQSize" the same way; §1.9 `tlbi_inv(tid, addr=0)` — document the `addr`
arg as carried-but-unused under the ADR 0020 full-flush ruling (or remove — GRILL-4).

## Item 8 — LSQParentCL_SubBlock_Spec.md full re-sync

**Mechanism:** delete/banner the dead sections (§1.10 Done Index, §1.11-1.13
retry/block/unblocked, §1.14 squash_complete per Item 3, §1.21 ro_inst_executed,
§1.5/§3.5 drain per Item 2), rewrite §1.1/1.2/3.1/3.2/3.4 to implemented signatures
(ADR 0024 form, STA/STD split, boundary_pos), add the missing outputs
(fu_real_complete/sb_setReg/fu_early_complete/fu_nack/bc_contribution per Items 6-7),
reconcile §1.15/§3.7 TLBI sync with the G7 two-sub-block condition, fix §3.10 status list
(drop ldstq_count/drain_done per Items 2/4).

---

## Verification gate (all items, one batched build)

1. Full local block-test sweep (11 suites) — zero new failures; deleted tests counted as
   intentional removals, not regressions.
2. det=1 four-ELF gate (add / bne / sw / illegal + lrsc): cycles cycle-EXACT vs
   pre-batch canonical + full stream diff vs Spike where applicable.
3. N≥3 default-env halt runs (`# HALTED` required — large cycle budget).
4. `status.md` update + this plan-set's ruling column finalized post-grill.
