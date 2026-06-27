# LSQ CL Spec — Round 3 Review Response

> Response to: `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3e_3/LSQ_review.md` (round-3 review, dated 2026-06-26)
> CL spec under review: `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md` (~867 lines)
> Evidence base: gem5 C++ (`src/cpu/o3/lsq.hh`, `lsq.cc`, `lsq_unit.hh`, `lsq_unit.cc`, `iew.cc`); ADRs 0003/0004/0005/0006/0007/0009; parent `O3_Execution_Spec.md`; `CONTEXT.md` (`changes/o3_execute/CONTEXT.md`)

---

## Verdict

**Major revision needed — but the scope is narrower than the review's headline suggests.** The round-3 review is technically rigorous on the whole, and its single CRITICAL finding (DTLB continuation + store-data loss, issues 1.1/2.1) is genuine and correctly diagnosed. However, several medium/low findings are over-stated or rest on incorrect gem5 readings, and a number of the "no fix needed" sub-findings (3.2, 3.4, 4.3, 4.5) are themselves correct.

Issue-by-issue count:

- **VALID (fix required):** 1.1/2.1 (CRITICAL, single root cause), 1.2, 1.3, 2.2 (HIGH), 2.4, 2.5, 2.6, 3.6, 4.2, 4.4, 5.1, 5.2 — 12 findings.
- **PARTIALLY VALID:** 1.4, 1.5, 2.3, 3.3, 3.5, 4.1, 5.3 — 7 findings. The 1.5 snoop claim is based on a misreading of gem5; the spec is closer to gem5 than the review asserts.
- **INVALID / "no fix needed" (review agrees):** 2.7, 3.2, 3.4, 4.3, 4.5 — 5 findings. These are confirmations or non-issues.
- **Cross-block conflicts (parent-spec arbitration):** 3.1 (hierarchy wording vs ADR 0007) — also implicates `O3_Execution_Spec.md` §1.2 diagram and §1.4 LSQ role row.

The DTLB continuation fix (issues 1.1/2.1/2.4/2.6 — all the same root cause) is the only true blocker. Once that fix lands, the LSQ spec is implementable; the remaining findings are spec-quality improvements that should be batched into the same revision.

---

## Issue-by-Issue Analysis

### Issue 1.1 / 2.1 [CRITICAL] — DTLB translation continuation path missing; store data lost

**Validity: VALID (CRITICAL).** This is the single most important finding in the review and the only true blocker. Issues 1.1, 2.1, 2.4, and the `Translating→Idle`/`Translating→Executed` half of 2.6 are all manifestations of the same root cause and should be fixed together.

**C++ evidence:**
- `lsq.cc:809-822` — when `request->isTranslationComplete()` after `initiateTranslation()`, gem5 *immediately* continues into `read()` (loads) or `write()` (stores) **in the same call**. The translation-completion → memory-access handoff is synchronous within `executeLoad`/`executeStore`.
- `lsq.cc:811-813` — `inst->effAddr = request->getVaddr(); inst->effSize = size; inst->effAddrValid(true);` — the vaddr and size are written to the inst **before** the `read()`/`write()` call. They are not lost.
- For the async TLB-miss case, `LSQRequest::finish()` (e.g. `lsq.cc:844-849` for `SingleDataRequest::finish`) is the translation-completion callback; it triggers the subsequent `read()`/`write()` or `sendPacketToCache()` *within the response path*. The C++ callback structure makes the continuation implicit.

**Spec evidence of the gap (confirmed):**
- §3.3 lines 300-306: when `eff_addr_valid==0`, the spec issues `dtlb_req(vaddr, ...)`, sets `next_lq_fsm=Translating`, **clears `pending_exec_load=None`**, returns. The execute args (`vaddr`, `size`, `flags`) are not saved to `state_lq[lq_idx].{eff_vaddr,size,flags}` even though those fields exist (§2.1 lines 136/139/140).
- §3.4 lines 456-460: same pattern for stores; `data` (which lives only in the `pending_exec_store` tuple) is also lost.
- §6.1 line 801: `Translating→Idle` — after translation, the FSM returns to `Idle`, but `@update_once` has no trigger to re-evaluate (since `pending_exec_load=None`). The entry sits in `Idle` with `eff_addr_valid=1` but no D-Cache request is ever issued and no forwarding is attempted.
- §6.2 line 812: `Translating→Executed` claims "data captured at edge," but data capture actually happens in `@update_once` Stage B (line 464 `next_sq_data[sq_idx]=data`), which does not run after translation. The `@update_ff` only copies `next_*` to `state_*`; it does not itself source the data.

**HW-friendliness of the proposed fixes:** All three options proposed by the review (translation-complete FIFO, scan-`Translating`-entries, new `Translated` FSM state) are synthesizable. Option (c) — a new `Translated` (or `ReadyForAccess`) FSM state — is the most HW-friendly: it avoids a separate FIFO structure and avoids a full-CAM scan every cycle; the entry's own FSM state drives the resume, and only entries in `Translated` are scanned.

**Deviation from gem5:** This is a CL/RTL adaptation (gem5's C++ callback continuation does not map directly to a synchronous FSM). The deviation is justified; the spec simply needs to model the continuation explicitly rather than rely on a C++ callback idiom.

**Decision:** Purely internal → propose fix.

**Proposed spec change:**

1. **§3.3 Stage A (load):** before clearing `pending_exec_load`, save execute args to entry state:
   ```
   next_lq_eff_vaddr[lq_idx] = vaddr
   next_lq_size[lq_idx]      = size
   next_lq_flags[lq_idx]     = flags
   next_lq_fsm[lq_idx]       = Translating
   pending_exec_load = None
   ```
   (The entry already has `eff_vaddr`/`size`/`flags` fields per §2.1; they are simply not written today.)

2. **§3.4 Stage A (store):** same, plus save `data`:
   ```
   next_sq_eff_vaddr[sq_idx] = vaddr
   next_sq_size[sq_idx]      = size
   next_sq_flags[sq_idx]     = flags
   next_sq_data[sq_idx]      = data              # critical: data must be saved
   next_sq_fsm[sq_idx]       = Translating
   pending_exec_store = None
   ```

3. **§3.3 / §3.4 add a continuation block** (or extend `up_once_load`/`up_once_store`):
   ```
   # @update_once continuation: scan entries whose translation just completed
   for lq_idx in range(LQSize):
       if state_lq[lq_idx].fsm == Translated:        # new state, set by @update_ff
           # re-run Stage B (forward CAM) and Stage C (DCache req) using saved
           # state_lq[lq_idx].{eff_vaddr, size, flags, phys_addr}
           ... (existing Stage B/C code, reading entry state instead of pending_exec_load) ...
   ```
   Symmetric `Translated` scan for SQ runs Stage B (data capture + violation scan) from saved entry state.

4. **§6.1 LQ FSM:** replace `Translating→Idle` with `Translating→Translated` (DTLB resp committed at edge sets `eff_addr_valid=1` and FSM=`Translated`). Add `Translated→WaitingResp`/`Complete`/`Stalled` (Stage B/C runs from saved entry state). `Translated` is a transient state — entry resides there for exactly one `@update_once` cycle, then transitions out.

5. **§6.2 SQ FSM:** replace `Translating→Executed` with `Translating→Translated` → `Translated→Executed` (Stage B runs from saved entry state, captures data + scans violations).

6. **§3.1 / §3.2 insert path:** initialize `eff_vaddr=0`, `size=0`, `flags=0`, `phys_addr=0` (see issue 2.5 fix) so the entry is in a known state before the execute path writes them.

---

### Issue 1.2 [MEDIUM] — SQ entry missing `flags` field

**Validity: VALID.** Clear internal inconsistency.

**Spec evidence:**
- §2.1 line 140 (LQ): `flags | FlagsWidth | LLSC/strictly-ordered/release/masked/...`
- §2.2 lines 164-183 (SQ field table): no `flags` field present.
- §2.2 line 184: "CAM flag decode: `is_masked`, `strictly_ordered`, `cache_maintenance`, `is_release`, `is_data_prefetch`, `is_llsc` are combinational decodes of the entry's `flags` field" — references a `flags` field that does not exist in the SQ table.
- §3.5 writeback path uses `se.is_release`, `se.is_data_prefetch`, `se.is_sc` — only `is_atomic`/`is_sc`/`is_all_zeros` have backing fields (§2.2 line 177-178).

**Decision:** Purely internal → propose fix.

**Proposed spec change:** Add a `flags | FlagsWidth` row to §2.2 (between `size` and `data`, mirroring the LQ table order). This is also required by the issue 2.1 fix (store execute must save `flags` to `next_sq_flags[sq_idx]`). The §7 `FlagsWidth=12` parameter already exists; no parameter change needed.

Alternative (decode from `inst.flags` via DynInstPtr) is rejected: it would couple the SQ CAM to a DynInst field read combinationally on every CAM hit, which is worse for RTL than a per-entry registered `flags` field.

---

### Issue 1.3 [MEDIUM] — Data-prefetch stores never mark `completed`, blocking SQ head pop

**Validity: VALID.** The spec's batch-pop mechanism requires `completed=1` for head advancement, and the prefetch path does not set it.

**C++ evidence:**
- `lsq_unit.cc:842-845` — gem5's prefetch path: `if (storeWBIt->instruction()->isDataPrefetch()) { storeWBIt++; continue; }`. No `completeStore()` call.
- `lsq_unit.cc:1162-1184` — `completeStore()` is the only place that sets `store_idx->completed() = true` and pops the SQ head. Prefetch stores bypass it.
- `lsq_unit.cc:1176-1184` — head pop loop: `do { storeQueue.front().clear(); storeQueue.pop_front(); } while (storeQueue.front().completed() && !storeQueue.empty());` — only pops entries with `completed=1`.

In gem5, a prefetch store at the SQ head would indeed block the head pop (this is a known gem5 quirk that survives because prefetch "stores" are rare and the head eventually moves when an older regular store completes — but if the prefetch store is the oldest, the head sticks). The CL spec's batch-pop logic at §3.5 lines 607-608 faithfully inherits this behavior:

```python
while state_sq_count[tid] > 0 and state_sq[state_sq_head[tid]].completed:
    next_sq_valid[state_sq_head[tid]] = 0
    state_sq_head[tid] = (state_sq_head[tid] + 1) & (SQSize-1)
    state_sq_count[tid] -= 1
```

**Deviation from gem5:** The spec already deviates from gem5 in one way: it decrements `storesToWB` for prefetch (§3.5 line 571), whereas gem5 does not (no `--storesToWB` at `:843`). This deviation is a *fix* of the gem5 quirk. The complementary fix — setting `completed=1` — is the natural completion of the same idea.

**HW-friendliness:** Setting `completed=1` immediately (treating prefetch like a zero-size store) is the simplest HW path: no special "prefetch at head" handling, no leak. This matches the zero-size store handling at §3.5 line 564.

**Decision:** Purely internal → propose fix.

**Proposed spec change:** In §3.5 lines 569-572, add `next_sq_completed[state_storeWBIt] = 1` to the prefetch path, matching the zero-size store path at line 564:

```python
# --- Data-prefetch store: skip D-Cache send, just advance (:842-845) ---
if se.is_data_prefetch:
    next_sq_completed[state_storeWBIt] = 1     # NEW: match zero-size path
    next_storeWBIt[tid]  = (state_storeWBIt + 1) & (SQSize-1)
    next_storesToWB[tid] = state_storesToWB[tid] - 1
    continue
```

Add a one-line note: "Treats prefetch stores as immediately complete (matches zero-size store semantics); this is a deliberate deviation from gem5's `:843` path which does not call `completeStore()` and relies on the head-pop loop tolerating incomplete prefetch entries — the CL batch-pop requires `completed=1` for head advancement."

---

### Issue 1.4 [LOW] — LQ entry missing explicit `pc` field

**Validity: PARTIALLY VALID.** The review itself acknowledges "Not a bug in CL, but a note for RTL conversion."

**Analysis:** The LQ entry has `inst: DynInstPtr` (§2.1 line 135), and `inst.pc` provides the PC. The violation payload at §3.4 line 497 reads `violator.pc` directly from the DynInst. This works fine in CL. For RTL, a dedicated `pc` field on the LQ entry (and SQ entry) would avoid carrying a DynInst pointer into the violation CAM.

**Decision:** Purely internal → optional fix (defer to RTL conversion).

**Proposed spec change (optional):** Add `pc | PCWidth` to both LQ and SQ entry tables (§2.1, §2.2), populated at insert from `inst.pc`. Note that this is a forward-looking RTL-friendliness change, not a CL correctness fix. If deferred, add a one-line note in §2.1/§2.2: "PC is read from `inst.pc` in CL; RTL conversion should add a dedicated `pc` field."

---

### Issue 1.5 [LOW] — Snoop-driven ordering violation path under-specified

**Validity: PARTIALLY VALID — but the review's specific claim about `memDepViolator` is INCORRECT.**

**C++ evidence (correcting the review):**
- `lsq_unit.cc:442-523` (`checkSnoop`): when a snoop hits a load with `possibleLoadViolation()==true`, lines 496-502 do **not** set `memDepViolator`. They set `ld_inst->fault = std::make_shared<ReExec>()` and `request->setStateToFault()`. That is all.
- `memDepViolator` is set **only** in `checkViolations()` (`lsq_unit.cc:554-559, 580-586`), which is called from the store-execute and load-execute paths — never from `checkSnoop`.
- `grep memDepViolator` over `lsq_unit.cc` confirms: assignments at lines 420 (clear in `getMemDepViolator`), 559 (load-on-load in `checkViolations`), 586 (store-on-load in `checkViolations`), 1023 (clear on squash). No assignment in `checkSnoop`.

The review's assertion — "In gem5 (`lsq_unit.cc:488-496`), when a snoop hits a load that has `possibleLoadViolation == true`, it sets `memDepViolator` (triggers a violation/squash), not just `ReExec`" — is therefore **factually wrong**. The CL spec's §1.7 description ("Matching loads are marked `ReExec`; under TSO all younger loads are force-squashed") is *closer* to gem5's actual behavior than the review's proposed clarification.

**What is genuinely under-specified:** The spec does not explicitly state the *recovery path* for the `ReExec` fault. In gem5, the `ReExec` fault on the snooped load propagates to commit/IEW, which triggers a squash of the load and all younger instructions (under TSO, all younger loads; under weak memory, just the faulting load re-executes). The spec mentions `ReExec` but does not trace the fault-to-squash path. This is a documentation gap, not a correctness gap.

**Decision:** Purely internal → propose fix (clarification only, no behavior change).

**Proposed spec change:** Add a sentence to §1.7 and §3.7:

> "A snoop hit on a load with `possible_load_violation=1` sets a `ReExec` fault on that load (matching `lsq_unit.cc:496-502`). The fault propagates to Commit via the standard writeback path; Commit triggers a squash of the faulting load and (under TSO) all younger loads. This is *not* the same path as a store-on-load `violation` — no `memDepViolator` is set by `checkSnoop`; the `violation` CallerIfcCL is not raised by the snoop path itself. The load-on-load violation CAM (§3.7) may independently raise `violation` if a younger load executes and finds an older snoop-marked load overlapping (gated by `LSQCheckLoads`, `lsq_unit.cc:549-568`)."

---

### Issue 2.1 [CRITICAL] — (See Issue 1.1 — same root cause, same fix.)

No additional analysis. The review's "most serious issue" framing is the same as 1.1; the proposed fix in 1.1 covers both.

---

### Issue 2.2 [HIGH] — Violation scan incorrectly skips loads with `possible_load_violation=1`

**Validity: VALID (HIGH).** Clear correctness bug with concrete C++ counter-evidence.

**C++ evidence:**
- `lsq_unit.cc:537-542` (`checkViolations` skip condition):
  ```cpp
  while (loadIt != loadQueue.end()) {
      DynInstPtr ld_inst = loadIt->instruction();
      if (!ld_inst->effAddrValid() || ld_inst->strictlyOrdered()) {
          ++loadIt;
          continue;
      }
  ```
  The skip conditions are **only** `!effAddrValid()` or `strictlyOrdered()`. There is **no** `possibleLoadViolation` check. A load with `possibleLoadViolation=1` is still scanned for store-on-load violations.
- `lsq_unit.cc:576-594` — store-on-load branch: sets `memDepViolator = ld_inst` and returns `M5PanicFault`. No `possibleLoadViolation` guard.

**Spec evidence:**
- §3.4 line 481: `if le.valid and le.eff_addr_valid and not le.possible_load_violation:` — the `not le.possible_load_violation` guard incorrectly skips loads that have been snoop-marked. A younger load that was previously snoop-marked (because an older load overlapped a snoop) is still a valid violation victim if a store executes to the same address.

**HW-friendliness:** The fix (remove `not le.possible_load_violation`, add `not le.strictly_ordered`) is strictly simpler than the current code — one fewer predicate. No HW cost.

**Decision:** Purely internal → propose fix.

**Proposed spec change:** §3.4 line 481:

```python
# BEFORE:
if le.valid and le.eff_addr_valid and not le.possible_load_violation:
# AFTER:
if le.valid and le.eff_addr_valid and not le.strictly_ordered:
```

Add a note: "Matches gem5 `checkViolations` skip condition (`lsq_unit.cc:539`): strictly-ordered loads are excluded from violation scans; `possible_load_violation` is *not* an exclusion — a snoop-marked load is still a valid store-on-load violation victim."

---

### Issue 2.3 [MEDIUM] — Violation scan iterator direction / oldest-violator selection

**Validity: PARTIALLY VALID.** The review itself concludes "The iteration logic is functionally correct (picks oldest violator)." The actual issue is a terminology clarification, not a correctness bug.

**C++ evidence:**
- `lsq_unit.cc:580-581` — gem5's early-termination optimization: `if (memDepViolator && ld_inst->seqNum > memDepViolator->seqNum) break;`. This works because `loadIt` iterates forward (oldest to youngest in program order); once a younger violator is found after an older one, the oldest is already captured.
- The CL spec §3.4 lines 477-489 iterate forward (oldest to youngest) and pick `min(seqnum)`, which is functionally identical: the first match has the smallest seqnum; subsequent matches have larger seqnum; `min` stays at the first.

**Terminology issue:** §3.7 line 630 and §1.4 line 59 both say "Oldest-store-wins arbitration when multiple stores detect violations the same cycle." This refers to **multi-store arbitration** (when `StorePorts > 1` and multiple stores execute in the same cycle, each scanning younger loads). It does *not* refer to within-a-single-store load selection. The spec does not show the multi-store arbitration pseudocode — it is implicit. This is the actual gap.

**Decision:** Purely internal → propose fix (clarification + optional optimization).

**Proposed spec change:**

1. §3.7 line 630 — clarify: "**Oldest-store-wins** arbitration applies when multiple stores execute in the same cycle (multi-issue, `StorePorts > 1`); the store with the smallest `seqnum` wins the `violation` output, and other stores' violations in the same cycle are dropped (sticky+ack, ADR 0003). Within a single store's scan, the **oldest overlapping load** is selected as the victim (smallest `seqnum`), matching gem5's forward-iteration + min-seqnum behavior."

2. §3.4 lines 477-489 — optionally add the early-termination optimization (matches gem5 `:580-581`):
   ```python
   if violator is not None and le.seqnum > violator.seqnum:
       break    # younger than already-found violator; oldest is captured
   ```

---

### Issue 2.4 [MEDIUM] — Store execute FSM transition claims "data captured at edge" but capture is combinational

**Validity: VALID.** Same root cause as 1.1/2.1.

**Analysis:** §6.2 line 812 says `Translating→Executed` means "DTLB resp applied, data captured at edge." But:
- §3.4 line 464: `next_sq_data[sq_idx] = data` — this is in `@update_once` (Stage B), which only runs when `pending_exec_store` is consumed. After translation, `pending_exec_store=None`, so Stage B does not run, so `next_sq_data` is never set.
- `@update_ff` only copies `next_sq_data` to `state_sq_data` — it does not source the data itself.

The "data captured at edge" claim is therefore false for the translation path. The fix in 1.1 (introduce `Translated` state, run Stage B from saved entry state) resolves this: after translation, the entry transitions `Translating→Translated`, then Stage B runs from `state_sq_data` (saved in Stage A), and finally `Translated→Executed`.

**Decision:** Purely internal → propose fix (covered by 1.1 fix).

**Proposed spec change:** §6.2 line 812 — replace:
> `Translating`→`Executed` (DTLB resp applied, data captured at edge)

with:
> `Translating`→`Translated` (DTLB resp applied at edge, sets `eff_addr_valid=1`). `Translated`→`Executed` (Stage B runs from saved entry state: captures `data` via `next_sq_data`, runs violation scan, sets `canWB` for AMO/SC). `Translated` is a transient state — one `@update_once` cycle.

---

### Issue 2.5 [MEDIUM] — LQ/SQ insert pseudocode does not initialize all fields

**Validity: VALID.** Real correctness gap for entry reuse.

**Spec evidence:**
- §3.1 lines 257-269 (`up_ff_lq_insert`): initializes `valid`, `seqnum`, `eff_addr_valid=0`, `fsm=Idle`, `stalled=0`, advances tail/count. Does **not** initialize: `eff_vaddr`, `phys_addr`, `size`, `flags`, `inst`, `sqIt`, `stalling_store_seq`, `pending_resp`, `resp_data`, `possible_load_violation`, `has_stale_translation`, `split`.
- §6.3 reset values cover initial reset, but not entry reuse after `valid=0` and re-allocation.

**Why this matters:** When an entry is freed (`valid=0`) and re-allocated by a later insert, stale fields from the previous instruction persist. For most fields this is benign (overwritten at execute), but:
- `inst` and `sqIt` are available at insert time and should be set then (§2.1 line 148 says `sqIt = state_sq_tail[tid] at insert`).
- `possible_load_violation` and `has_stale_translation` are 1-bit sticky flags that must be cleared to avoid spurious snoop/violation behavior.
- `pending_resp` must be 0 to avoid spurious response handling.
- `stalling_store_seq` must be 0 to avoid spurious wakeup matches.
- `size`, `flags`, `eff_vaddr` should be 0 so that CAM scans (which check `eff_addr_valid`) don't read garbage if a scan happens before execute (shouldn't, but defensive).

The issue 2.1 fix also depends on `eff_vaddr`/`size`/`flags` being in a known state.

**Decision:** Purely internal → propose fix.

**Proposed spec change:** §3.1 `up_ff_lq_insert` — add initialization for all fields:

```python
def up_ff_lq_insert():
    for tid in range(num_threads):
        if pending_ins_load[tid] is not None:
            idx = state_lq_tail[tid]
            inst = pending_ins_load[tid]
            state_lq[idx].valid       = 1
            state_lq[idx].seqnum      = inst.seqnum
            state_lq[idx].inst        = inst                  # NEW
            state_lq[idx].eff_vaddr   = 0                     # NEW (set at execute)
            state_lq[idx].phys_addr   = 0                     # NEW (set by DTLB resp)
            state_lq[idx].eff_addr_valid = 0
            state_lq[idx].size        = 0                     # NEW (set at execute)
            state_lq[idx].flags       = 0                     # NEW (set at execute)
            state_lq[idx].fsm         = Idle
            state_lq[idx].stalled     = 0
            state_lq[idx].stalling_store_seq = 0              # NEW
            state_lq[idx].pending_resp = 0                    # NEW
            state_lq[idx].resp_data   = 0                     # NEW
            state_lq[idx].possible_load_violation = 0         # NEW
            state_lq[idx].has_stale_translation = 0           # NEW
            state_lq[idx].sqIt       = state_sq_tail[tid]     # NEW (§2.1 line 148)
            state_lq[idx].split      = 0                      # NEW (zero SplitState)
            state_lq_tail[tid]        = (idx + 1) & (LQSize-1)
            state_lq_count[tid]      += 1
            pending_ins_load[tid]     = None
```

Apply the symmetric expansion to §3.2 (store insert): initialize `is_atomic`, `is_sc`, `is_all_zeros` from insert flags (already mentioned in §3.2 prose), plus `lqIt = state_lq_tail[tid]`, `canWB=0`, `committed=0`, `completed=0`, `data=0`, `phys_addr=0`, `eff_vaddr=0`, `size=0`, `flags=0`, `has_stale_translation=0`, `split=0`.

---

### Issue 2.6 [MEDIUM] — FSM transitions incorrect; SQ FSM redundant with `committed` bit

**Validity: VALID (with two distinct sub-issues).**

**Sub-issue (a) — LQ `Translating→Idle` does not resume access:** Same root cause as 1.1/2.1. Fix is the `Translated` state introduced in 1.1.

**Sub-issue (b) — SQ FSM `Committed` state redundant with `committed` bit:** §2.2 has both a `committed | 1` field (line 175: "Packet has been sent to D-Cache") and an FSM `Committed` state (§6.2 line 810: "`canWB=1`, packet may be/has been sent"). §3.5 line 592 sets `next_sq_committed[state_storeWBIt] = 1` (the bit), but does **not** set `next_sq_fsm = Committed` (the state). The FSM stays in `Executed`. So the `Committed` FSM state is unreachable in the current pseudocode, and the `committed` bit is the actual signal used.

The review's proposal to "remove the FSM and track with explicit bits (`canWB`, `committed`, `completed`)" is one option. A less invasive option is to keep the FSM but make `Committed` reachable (set `next_sq_fsm = Committed` when the packet is sent, line 592) and clarify that `Committed` is the FSM reflection of the `committed` bit (the FSM is the read-side state for control; the bit is the write-side flag).

**HW-friendliness:** Both options are synthesizable. Keeping the FSM is slightly more HW-friendly because the FSM is the natural read-side state for the writeback walker (one 2-bit read instead of three 1-bit reads + decode). Removing the FSM requires the walker to decode `canWB && !committed` / `committed && !completed` / `completed` from three bits.

**Decision:** Purely internal → propose fix (keep FSM, make `Committed` reachable, fix `Translating` per 1.1).

**Proposed spec change:**

1. §3.5 line 592 — add FSM update alongside the `committed` bit:
   ```python
   next_sq_committed[state_storeWBIt] = 1
   next_sq_fsm[state_storeWBIt]       = Committed    # NEW: make Committed reachable
   ```

2. §6.2 — clarify: "The `Committed` FSM state is the read-side reflection of the `committed` bit (§2.2 line 175). The writeback walker reads `fsm == Committed` (or equivalently `committed && !completed`) to identify entries awaiting D-Cache completion. `Committed→freed` happens via the batch-pop in `up_ff_store_complete` (§3.5)."

3. §6.1 — fix `Translating` transition per issue 1.1.

4. §6.2 — fix `Translating` transition per issue 1.1.

---

### Issue 2.7 [LOW] — TSO `break` placement

**Validity: VALID (no fix needed — review agrees).**

The review's own analysis confirms the `break` at §3.5 line 596 (`if needsTSO: break`) is correct: it exits the loop after sending one store under TSO, which is the intended single-store-in-flight serialization. The `continue` in the blocked-store retry path (line 555) is also correct because it skips to the next `tid` iteration. No fix needed.

**Decision:** No change. Note in the spec that the TSO `break` exits the `for tid` loop after one store send (per-cycle TSO serialization across all threads).

---

### Issue 3.1 [HIGH] — LSQ described as "back-end of the IEW stage" — contradicts ADR 0007

**Validity: VALID — and a cross-block conflict with the parent spec.**

**Architectural evidence:**
- ADR 0007 lines 17-33: "IEW becomes the control plane... Datapath blocks are siblings, not children." The new hierarchy lists LSQ as a sibling of IEW.
- CONTEXT.md line 56-58: "IEW control/datapath split: IEW is the control plane... Datapath blocks are siblings: ReadOperand, FUPool, LSQ, WriteBack. Shared resources are siblings: Scoreboard, PhysRegFile. All inside O3 Execution block. _Avoid_: 'IEW owns IQ/FUPool/LSQ as children' (gem5 C++ ownership model — rejected for CL)."

**Spec evidence:**
- LSQ spec line 9: "The LSQ is the memory-access back-end of the IEW stage." — directly contradicts ADR 0007.
- LSQ spec line 5 (sibling list): includes `IQ_Block_Spec.md` and `MemDepUnit_Block_Spec.md` as siblings. Per ADR 0007, IQ and MemDepUnit are **inside IEW** (control plane), not LSQ's siblings. The actual LSQ siblings are ReadOperand, FUPool, WriteBack (datapath) and Scoreboard, PhysRegFile (shared).

**Parent-spec inconsistencies (cross-block conflict):**
- `O3_Execution_Spec.md` §1.2 lines 38-44 (block diagram): shows LSQ **inside** the IEW box.
- `O3_Execution_Spec.md` §1.4 line 96 (sub-block summary): "LSQ | Memory access back-end: load/store queue, **address computation**, D-Cache/DTLB interface" — claims LSQ does address computation, but per ADR 0006 / LSQ spec line 42, the LSQ does **not** compute the EA (FUPool owns Phase B compute). This is a separate parent-spec inconsistency that the round-3 review did not flag.

**Decision:** Cross-block conflict → flag for main-agent arbitration. The LSQ spec can fix its own line 9 and line 5 unilaterally, but the parent spec (`O3_Execution_Spec.md` §1.2 diagram and §1.4 LSQ row) must also be updated for consistency. The parent-spec fixes are out of scope for the LSQ spec revision.

**Proposed spec change (LSQ-internal part):**

1. Line 9 — replace:
   > "The LSQ is the memory-access back-end of the IEW stage."

   with:
   > "The LSQ is the Phase B2 memory-access datapath block, a sibling of IEW, FUPool, ReadOperand, and WriteBack within the O3 Execution subsystem (ADR 0007). IEW is the control plane (Dispatch + IQ + MemDepUnit + IEW Control); the LSQ is a datapath sibling, not a child of IEW."

2. Line 5 (sibling specs) — replace:
   > `IQ_Block_Spec.md`, `FUPool_Block_Spec.md`, `MemDepUnit_Block_Spec.md`, `PhysRegFile_Block_Spec.md`, `Scoreboard_Block_Spec.md`

   with:
   > `ReadOperand_Block_Spec.md`, `FUPool_Block_Spec.md`, `WriteBack_Block_Spec.md` (datapath siblings); `Scoreboard_Block_Spec.md`, `PhysRegFile_Block_Spec.md` (shared siblings); `IEW_Block_Spec.md` (control-plane sibling)

3. **Flag for main-agent arbitration:** `O3_Execution_Spec.md` §1.2 diagram (lines 38-44, LSQ inside IEW) and §1.4 line 96 (LSQ role row claims "address computation") must be updated to match ADR 0007 / ADR 0006. These are parent-spec fixes, not LSQ-spec fixes.

---

### Issue 3.2 [MEDIUM] — Sticky+ack handshake semantics

**Validity: INVALID (no issue — review itself concludes "No fix needed on this specific point").**

The review's analysis confirms the sticky+ack handshake is correctly implemented:
- `state_violation_valid[tid]` set in `@update_once` (staged via `next_*`), cleared by `violation_ack` in `@update_ff` (§2.3 line 199, §3.7 lines 637-645).
- Payload held stable while `state_violation_valid=1` (§2.3 lines 200-201).
- The review's own race analysis (cycle ordering in §4.4) concludes "no race" — `violation_ack` is buffered for one cycle, cleared in the next `@update_ff`, before the next `@update_once` runs.

**Decision:** No change. The review's "no fix needed on this specific point" is correct; the issue is a non-issue and should not have been raised as an issue.

---

### Issue 3.3 [MEDIUM] — Retry/block classification uses `state_cacheBlocked` instead of response-embedded NAK type

**Validity: PARTIALLY VALID.** The current approach works for the common case but is less faithful to ADR 0004's "failure-type field" concept.

**C++ evidence:**
- In gem5, the retry/block distinction is implicit in the response path: `recvTimingResp` (in `iew.cc`) handles the packet; if the cache is blocked, the LSQ sets `isStoreBlocked`/`cacheBlocked` and retries on `recvRetry`. The classification is *not* carried in the packet — it is inferred from the cache's `blocked` state at response time.
- ADR 0004 line 5: "one retry path with a failure-type field (`reschedule | replay | retry | block | defer`) that selects the re-entry point." The failure-type field is a CL/RTL construct, not a gem5 C++ construct.

**Spec evidence:**
- §3.3 lines 382-387: classification uses `state_cacheBlocked` (a registered state set by `@update_ff` from the `cache_blocked` input). This is one cycle behind the actual cache-blocked signal.

**Analysis:** The review's concern is that `state_cacheBlocked` might lag the actual cache state at the moment of NAK. In practice:
- `dcache_resp` arrives in step 4 (CalleeIfcCL) of cycle N.
- `state_cacheBlocked` is updated in step 1 (`@update_ff`) of cycle N+1 from the `cache_blocked` input sampled at cycle N.
- The classification in `up_ff_dcache_resp` (step 1 of cycle N+1) uses the cycle-N value of `cache_blocked`, which is the value at the time the NAK was generated. This is *correct* for the common case.

The edge case the review worries about — "if the cache becomes blocked between the response arrival and `@update_ff`" — is not actually a race: the cache-blocked signal is a registered output of the D-Cache, and the LSQ samples it at the same edge as the response. The classification is consistent with the D-Cache's view at the time of NAK.

However, the cleaner design (and the one more faithful to ADR 0004) is to have `dcache_resp` carry the failure type directly. This decouples the LSQ from the global `cache_blocked` signal and makes the failure-type explicit per-response.

**HW-friendliness:** Carrying a 2-bit `failure_type` field in `dcache_resp` is cheaper than reading the global `state_cacheBlocked` register combinationally in the classification path. It also matches ADR 0004's "failure-type field" concept directly.

**Decision:** Purely internal → propose fix (modest improvement, not a blocker).

**Proposed spec change:**

1. §1.5 `dcache_resp` — add a `failure_type` field:
   > `dcache_resp(seqnum, tid, data, fault, failure_type)` where `failure_type ∈ {None, Retry, Block}` (2 bits). `Retry` = port contention / transient NAK; `Block` = cache globally blocked.

2. §3.3 `dcache_resp` CalleeIfcCL and `up_ff_dcache_resp` — classify based on `failure_type` instead of `state_cacheBlocked`:
   ```python
   def dcache_resp(seqnum, tid, data, fault, failure_type):
       if failure_type == Retry:
           pending_dcache_retry.push((seqnum, tid))
       elif failure_type == Block:
           pending_dcache_block.push((seqnum, tid))     # NEW: separate block queue
       else:
           pending_dcache_resp.push((seqnum, tid, data, fault))

   def up_ff_dcache_resp():
       while pending_dcache_retry not empty:
           (seqnum, tid) = pending_dcache_retry.pop()
           pending_load_retry.push((seqnum, tid))
       while pending_dcache_block not empty:
           (seqnum, tid) = pending_dcache_block.pop()
           pending_load_block.push((seqnum, tid))
       ...
   ```

3. Note: this is a behavioral change to the `dcache_resp` interface — the D-Cache model must populate `failure_type`. Flag as a cross-block interface change for the D-Cache spec, but the LSQ side is internal.

---

### Issue 3.4 [MEDIUM] — Phase B2 placement: LSQ does not compute EA

**Validity: INVALID (no issue — review itself concludes "Correct, no fix needed").**

The review confirms the spec correctly delegates EA computation to FUPool (Phase B) and positions LSQ as Phase B2 (memory access). This matches ADR 0006 and CONTEXT.md line 53.

**Decision:** No change. (Note: `O3_Execution_Spec.md` §1.4 line 96 still says LSQ does "address computation" — this is a parent-spec inconsistency, flagged under issue 3.1 above.)

---

### Issue 3.5 [LOW] — Internal DynInstPtr use acceptable for CL

**Validity: PARTIALLY VALID (optional fix, same as 1.4).**

The review agrees internal DynInstPtr use is acceptable for CL. The optional fix (add `pc` field to LQ and SQ entries) is the same as issue 1.4.

**Decision:** Purely internal → optional fix (covered by 1.4).

---

### Issue 3.6 [LOW] — TLBI / stale-translation interface incomplete

**Validity: VALID.** The spec marks TLBI "in scope" (§1.8 line 117) but does not specify the interface or behavior.

**Spec evidence:**
- §2.1 line 147 / §2.2 line 179: `has_stale_translation` field exists.
- §3.3 line 441: mentions `startStaleTranslationFlush()`, `checkStaleTranslations()`, `TLBI_EXT_SYNC_COMP` — none of these appear in §1 interfaces.
- §1 has no `tlbi_inv` CalleeIfcCL input, no `tlbi_sync_comp` CallerIfcCL output.

**Analysis:** ADR 0005 line 18 includes TLBI/stale-translation in scope. The spec must therefore define the interface. The current state — field exists, behavior referenced, interface absent — is an under-specification that would block implementation.

**Decision:** Purely internal → propose fix (interface + brief pseudocode; mark complex parts as "minimal CL model" if full TLBI is too involved).

**Proposed spec change:**

1. §1 — add a new subsection §1.9 "TLBI / Stale-Translation Interface":
   ```
   | Method | Direction | Args | rdy() | Buffered to | Committed by |
   |--------|-----------|------|-------|-------------|--------------|
   | `tlbi_inv` | CalleeIfcCL (TLBI controller → LSQ) | `(tid, addr_or_range)` | always | `pending_tlbi_inv[tid]` | `@update_ff`: sets `has_stale_translation=1` on all LQ/SQ entries whose `phys_addr` falls in the invalidated range (or all entries if full flush). |
   | `tlbi_sync_comp` | CallerIfcCL (LSQ → TLBI controller) | `(tid)` | asserted in `@update_once` when all stale entries for `tid` have been re-translated or invalidated by squash | — | — |
   ```

2. §3.3 — add a brief "Stale-Translation Re-translation" paragraph:
   > "When `has_stale_translation=1` is set on an entry, the next `execute_load`/`execute_store` (or the next attempt to re-issue a stalled load) clears `eff_addr_valid` and re-issues `dtlb_req`. The entry remains in `Idle`/`Stalled` until re-translation completes. Commit is gated: a store whose `has_stale_translation=1` may not be freed by `commit_stores` until re-translation completes (§3.5 commit gate). When all entries for `tid` have `has_stale_translation=0`, the LSQ asserts `tlbi_sync_comp(tid)`."

3. **Flag for main-agent arbitration:** the TLBI controller block spec (not yet written) must define the `tlbi_inv`/`tlbi_sync_comp` peer interface. If the TLBI controller is out of scope for the baseline CL model, mark TLBI as "in scope for state tracking, out of scope for controller integration" and defer the interface to a future revision.

---

### Issue 4.1 [MEDIUM] — SQ Forwarding CAM range-mask logic

**Validity: PARTIALLY VALID.** The review itself concludes "No major fix needed" — the CAM is correctly described, but the circular-range mask logic could be more explicit.

**Spec evidence:**
- §2.4 lines 204-215: CAM described as combinational read of `state_sq` between `load.sqIt` and `state_storeWBIt`.
- §3.3 lines 315-317: "Iterate `sqi` from `load.sqIt` backward (`& (SQSize-1)` wrap) until reaching `state_storeWBIt` (exclusive)" — sequential iteration in pseudocode, but the spec notes "combinational" (§2.4 line 204).

**Analysis:** The pseudocode's sequential iteration is a functional description; the HW implementation is a parallel CAM with a valid-range mask. The mask logic for circular SQ (when `sqIt < storeWBIt` after wraparound) is the only non-obvious part. The spec should make this explicit.

**HW-friendliness:** The valid-range mask is a standard circular-queue CAM pattern: an entry `i` is in the search range iff `(i - storeWBIt) & (SQSize-1) < (sqIt - storeWBIt) & (SQSize-1)` (using modular subtraction). This is one comparator per entry.

**Decision:** Purely internal → propose fix (clarification).

**Proposed spec change:** §2.4 — add a row to the CAM attribute table:

> | Valid-range mask | Entry `i` is searched iff `(i - state_storeWBIt) & (SQSize-1) < (load.sqIt - state_storeWBIt) & (SQSize-1)` (modular subtraction handles circular wraparound). Implemented as one `SQIdxW`-bit comparator per entry. |

---

### Issue 4.2 [MEDIUM] — DTLB port contention not specified; `DTLBPorts` parameter missing

**Validity: VALID.** The spec references "DTLB port count (a separate parameter)" (§1.2 line 44) but does not list it in §7, and does not specify the arbitration when multiple execute requests need DTLB in the same cycle.

**Spec evidence:**
- §1.2 line 44: "DTLB port count (a separate parameter)" — not in §7.
- §7 Design Parameters (lines 840-866): lists `LoadPorts`, `StorePorts`, but no `DTLBPorts`.

**Decision:** Purely internal → propose fix.

**Proposed spec change:**

1. §7 — add row:
   > | `DTLBPorts` | 1 | DTLB translation ports per cycle (typically 1; may equal `LoadPorts + StorePorts` for a fully-parallel DTLB). |

2. §1.2 line 44 — replace "subject to DTLB port count (a separate parameter)" with:
   > "subject to `DTLBPorts` (§7). When more execute requests arrive in the same cycle than `DTLBPorts`, the excess remain in `pending_exec_load[p]`/`pending_exec_store[p]` for the next cycle (per-port "consumed" bit gates re-issue). DTLB port arbitration is round-robin by port index within `@update_once`."

3. §1.6 — add a note: "`dtlb_req.rdy()` is `dtlb_ports_free > 0`; the LSQ tracks `dtlb_ports_free` as a registered input from the DTLB (mirroring `load_ports_free`/`store_ports_free` in §1.5)."

---

### Issue 4.3 [LOW] — Batch-pop and multi-cycle squash are good

**Validity: INVALID (no issue — review agrees).**

The review confirms batch-pop (§3.5 lines 603-614) and multi-cycle squash walk (§3.8 lines 652-656) are HW-friendly designs. No fix needed.

**Decision:** No change.

---

### Issue 4.4 [LOW] — Per-load stall wakeup CAM scan not shown

**Validity: VALID.** The spec describes the wakeup condition (§3.6 line 626: "Wakeup on `storePostSend`/`completeStore` matching `stalling_store_seq`") but does not show the CAM scan in the pseudocode.

**Spec evidence:**
- §3.5 `up_once_writeback_stores` (lines 539-596): after a store is sent (line 591-595) or blocked-retry succeeds (line 548-555), there is no scan of LQ entries for `stalled[i] && stalling_store_seq[i] == se.seqnum`.
- §3.5 `up_ff_store_complete` (lines 603-614): after batch-pop, no scan for stalled loads to replay.

**C++ evidence:**
- `lsq_unit.cc:1070-1079` (`completeStore`'s stall-wakeup path — actually in `storePostSend`-adjacent code): `if (isStalled() && storeWBIt->instruction()->seqNum == stallingStoreIsn) { stalled = false; stallingStoreIsn = 0; iewStage->replayMemInst(loadQueue[stallingLoadIdx].instruction()); }`. Gem5 uses a single global `stallingLoadIdx`; the CL spec uses per-load `stalled[i]` + `stalling_store_seq[i]`, so the wakeup is a CAM scan over LQ entries.

**HW-friendliness:** The CAM scan is `LQSize` comparators (one per entry) comparing `stalling_store_seq[i] == se.seqnum` — small (32-entry LQ → 32 seqnum comparators), and only fires on store completion (not every cycle). HW-friendly.

**Decision:** Purely internal → propose fix.

**Proposed spec change:** §3.5 `up_once_writeback_stores` — after the store is sent (line 595) and after the blocked-retry success path (line 554), add:

```python
# Wakeup per-load stall CAM: clear stalled loads waiting on this store
for lq_idx in range(LQSize):
    if state_lq[lq_idx].stalled and \
       state_lq[lq_idx].stalling_store_seq == se.seqnum:
        next_lq_stalled[lq_idx]            = 0
        next_lq_stalling_store_seq[lq_idx] = 0
        replay_to_iq(state_lq[lq_idx].inst)         # CallerIfcCL → IQ
```

Symmetric scan in `up_ff_store_complete` (or in `up_once_*` reading the just-completed `seqnum`) for store completions that wake stalled loads.

---

### Issue 4.5 [LOW] — LQ CAM lookup by seqnum for `dcache_resp`

**Validity: INVALID (no issue — review agrees).**

The review confirms `cam_lookup_lq_by_seq` (§3.3 lines 400-405) is a correct, HW-friendly combinational CAM. No fix needed.

**Decision:** No change.

---

### Issue 5.1 [LOW] — Stray "TESTMARKER" text on line 7

**Validity: VALID.** Editing artifact.

**Spec evidence:** Line 7 ends with "WriteBack (Phase C result routing + in-flight tracking) TESTMARKER".

**Decision:** Purely internal → propose fix.

**Proposed spec change:** Delete " TESTMARKER" from line 7.

---

### Issue 5.2 [MEDIUM] — Excessive "Issue N" / "[C6]" / "[D2]" review-resolution annotations

**Validity: VALID.** The spec is cluttered with change-history annotations that belong in ADRs and review documents, not in the standalone spec.

**Spec evidence (sample):** Lines 7, 27, 29, 44, 127, 151, 194, 232, 233, 234, 362, 416, 505 contain annotations like "(Issue 14)", "(Issue 15)", "Blocker fix, Issue 1", "resolution [D2]", "[C6]".

**Decision:** Purely internal → propose fix.

**Proposed spec change:** Remove all parenthetical "Issue N" / "[C6]" / "[D2]" / "Blocker fix, Issue N" / "Issue N fix" annotations from the spec body. Keep the substantive content (the actual rule, not the change-history tag). Examples:
- Line 44: "Multi-issue buffering (Issue 14):" → "Multi-issue buffering:"
- Line 127: "Notation convention (Issue 15):" → "Notation convention:"
- Line 194: "**Invariant (Blocker fix, Issue 1):**" → "**Invariant:**"
- Line 232: "(Issue 8)" → remove
- Line 416: "Layer assignment (corrected, Issue 2):" → "Layer assignment:"

The ADRs and review documents preserve the history; the spec itself should read as a clean standalone document.

---

### Issue 5.3 [LOW] — Minor verbosity

**Validity: VALID (minor).**

**Spec evidence:**
- §2.1 lines 142-143: detailed area-cost analysis for per-load stall (originally from gem5 spec, not strictly needed in CL spec).
- §3.3 lines 417-421: Layer assignment table somewhat redundant with §1 paragraph 2 (lines 13-15).

**Decision:** Purely internal → optional fix (defer; low priority).

**Proposed spec change:** Trim the area-cost analysis in §2.1 to one sentence ("Per-load stall tracking is a HW-preferred deviation from gem5's global `stalled` flag; the area cost is `LQSize × (1 + SeqNumWidth)` bits vs a single `SeqNumWidth`-bit global register."). Leave the Layer assignment table as-is (it is a useful quick-reference even if slightly redundant).

---

## Cross-Block Conflicts

### Conflict C-LSQ-1: Hierarchy wording vs parent spec (issue 3.1)

**Conflict:** LSQ spec line 9 ("back-end of the IEW stage") and line 5 (sibling list including IQ/MemDepUnit) contradict ADR 0007 / CONTEXT.md. The parent spec `O3_Execution_Spec.md` §1.2 diagram (lines 38-44) also shows LSQ inside IEW, and §1.4 line 96 claims LSQ does "address computation" (contradicting ADR 0006).

**LSQ-spec fix (internal):** Update LSQ line 9 and line 5 per issue 3.1 above.

**Parent-spec fix (arbitration required):**
- `O3_Execution_Spec.md` §1.2 diagram: move LSQ out of the IEW box, make it a sibling alongside FUPool/ReadOperand/WriteBack.
- `O3_Execution_Spec.md` §1.4 line 96: change "address computation" to "Phase B2 memory access (EA computed by FUPool per ADR 0006)".

**Recommendation:** Main agent should arbitrate by updating the parent spec to match ADR 0007/0006. The LSQ spec should not be held up by the parent-spec fix; it can land its own line 9 / line 5 fix independently.

### Conflict C-LSQ-2: `dcache_resp` interface change (issue 3.3)

**Conflict:** The proposed fix for issue 3.3 adds a `failure_type` field to `dcache_resp`. This is an interface change that affects the D-Cache model (which must populate `failure_type`).

**LSQ-spec fix (internal):** Update §1.5 `dcache_resp` signature and §3.3 classification logic.

**D-Cache spec implication:** The D-Cache model must distinguish `Retry` (port contention) from `Block` (cache globally blocked) in its response. This is a behavioral requirement on the D-Cache, not just a wiring change.

**Recommendation:** Main agent should confirm whether the D-Cache CL model already distinguishes these failure modes. If not, this fix should be coordinated with the D-Cache spec. If the D-Cache cannot distinguish, the LSQ can fall back to the current `state_cacheBlocked`-based classification (which is correct for the common case, per the issue 3.3 analysis).

### Conflict C-LSQ-3: TLBI controller interface (issue 3.6)

**Conflict:** The proposed fix for issue 3.6 adds `tlbi_inv` (CalleeIfcCL) and `tlbi_sync_comp` (CallerIfcCL) interfaces. These require a peer TLBI controller block, which is not yet specified.

**Recommendation:** Main agent should decide whether the TLBI controller is in scope for the baseline CL model. If yes, a separate TLBI controller spec is needed and the `tlbi_inv`/`tlbi_sync_comp` interface must be coordinated. If no, mark TLII as "in scope for state tracking only; controller integration deferred" and remove the `tlbi_sync_comp` output (the LSQ just sets `has_stale_translation` and re-translates locally, without a sync barrier).

---

## Summary Table

| # | Severity | Validity | Decision | Fix Scope |
|---|----------|----------|----------|-----------|
| 1.1 / 2.1 | CRITICAL | VALID | Internal → fix | §3.3/§3.4/§6.1/§6.2: save execute args, add `Translated` state, add continuation block |
| 1.2 | MEDIUM | VALID | Internal → fix | §2.2: add `flags \| FlagsWidth` row |
| 1.3 | MEDIUM | VALID | Internal → fix | §3.5: add `next_sq_completed=1` to prefetch path |
| 1.4 | LOW | PARTIALLY VALID | Internal → optional | §2.1/§2.2: add `pc \| PCWidth` (defer to RTL) |
| 1.5 | LOW | PARTIALLY VALID (review's `memDepViolator` claim is wrong) | Internal → clarify | §1.7/§3.7: clarify ReExec fault → squash path |
| 2.2 | HIGH | VALID | Internal → fix | §3.4 line 481: remove `not le.possible_load_violation`, add `not le.strictly_ordered` |
| 2.3 | MEDIUM | PARTIALLY VALID (functionally correct) | Internal → clarify | §3.7/§3.4: clarify "oldest-store-wins" = multi-store arbitration; optional early-termination |
| 2.4 | MEDIUM | VALID (same root as 1.1) | Internal → fix (covered by 1.1) | §6.2: `Translating→Translated→Executed` |
| 2.5 | MEDIUM | VALID | Internal → fix | §3.1/§3.2: initialize all entry fields at insert |
| 2.6 | MEDIUM | VALID (two sub-issues) | Internal → fix | §6.1/§6.2: `Translated` state (a); §3.5 line 592 + §6.2: make `Committed` reachable (b) |
| 2.7 | LOW | VALID (no fix needed) | No change | — |
| 3.1 | HIGH | VALID | Cross-block → flag for arbitration | LSQ line 9/5 (internal); parent §1.2/§1.4 (arbitration) |
| 3.2 | MEDIUM | INVALID (review agrees no fix) | No change | — |
| 3.3 | MEDIUM | PARTIALLY VALID | Internal → fix + cross-block (D-Cache) | §1.5/§3.3: add `failure_type` to `dcache_resp` |
| 3.4 | MEDIUM | INVALID (review agrees correct) | No change | — |
| 3.5 | LOW | PARTIALLY VALID (same as 1.4) | Internal → optional | Covered by 1.4 |
| 3.6 | LOW | VALID | Internal → fix + cross-block (TLBI controller) | §1.9/§3.3: add `tlbi_inv`/`tlbi_sync_comp` interfaces |
| 4.1 | MEDIUM | PARTIALLY VALID (review says no major fix) | Internal → clarify | §2.4: add valid-range mask row |
| 4.2 | MEDIUM | VALID | Internal → fix | §7: add `DTLBPorts`; §1.2/§1.6: specify DTLB port arbitration |
| 4.3 | LOW | INVALID (review agrees good) | No change | — |
| 4.4 | LOW | VALID | Internal → fix | §3.5: add per-load stall wakeup CAM scan |
| 4.5 | LOW | INVALID (review agrees good) | No change | — |
| 5.1 | LOW | VALID | Internal → fix | Line 7: delete " TESTMARKER" |
| 5.2 | MEDIUM | VALID | Internal → fix | Throughout: remove "Issue N"/"[C6]"/"[D2]" annotations |
| 5.3 | LOW | VALID (minor) | Internal → optional | §2.1: trim area-cost analysis |

**Total findings:** 24 (counting 1.1/2.1 as one root-cause cluster).
- **Fix required (blocker):** 1 (issues 1.1/2.1/2.4/2.6a — DTLB continuation).
- **Fix required (non-blocker):** 11 (1.2, 1.3, 2.2, 2.5, 2.6b, 3.6, 4.2, 4.4, 5.1, 5.2, plus 1.5 clarification).
- **Optional / defer:** 4 (1.4, 2.3 optimization, 3.5, 5.3).
- **Cross-block arbitration:** 3 (3.1 parent-spec, 3.3 D-Cache interface, 3.6 TLBI controller).
- **No change (review agrees):** 5 (2.7, 3.2, 3.4, 4.3, 4.5).

---

## Positive Observations (confirmed)

The following design strengths noted by the review are confirmed by this response:

- 5-layer CL methodology consistently applied (CalleeIfcCL buffers → `@update_ff` mutates → `@update_once` calls out).
- Physical-address forwarding/violation comparison (deviation from gem5's vaddr comparison) is correctly mandated — safer under aliasing.
- Per-load stall tracking (`stalled[i]` + `stalling_store_seq[i]`) is a well-justified HW-friendly deviation; the only gap is the missing wakeup CAM (issue 4.4).
- Sticky+ack violation handshake (ADR 0003) correctly implemented (issue 3.2 confirms no race).
- Split/unaligned two-fragment support (ADR 0005) is scoped.
- Phase B2 placement (LSQ = memory access, EA from FUPool) is correct (issue 3.4 confirms).
- TSO `storeInFlight` serialization correctly modeled.
- Multi-port per-load/store execute buffers (`pending_exec_load[LoadPorts]`/`pending_exec_store[StorePorts]`) are a well-designed extension beyond gem5's single-port model.
- Zombie-discard response buffer (`pending_dcache_resp` FIFO with `dcache_resp_stall`) correctly handles squashed-load responses (matches `stats.ignoredResponses` at `lsq_unit.cc:1107`).

The spec is a strong foundation; the round-3 fixes (primarily the DTLB continuation mechanism) will make it implementable.
