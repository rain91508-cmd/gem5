# Plan-set: I-Cache linked-buffer CL-discipline double-buffering

Date: 2026-09-03
Author: main agent (per pyo3-debug two-phase workflow)
Status: **GRILL GATE PASSED (2026-09-04) — re-seed design AUTHORIZED. Phase 2 implement authorized.**

## Grill decision (2026-09-04, user)
Authorize the **re-seed design** (option ii): `@update_ff` commits `_next_icache_buf_*` →
`_state_icache_buf_*` AND re-seeds `_next_icache_buf_* = copy(_state_icache_buf_*)`, making
`_state_` the true persistence anchor. Implementer to realize on `sa-icache-dblbuf-pymtl3`;
verify behavioral equivalence (byte-identical exit + cycles before/after) + no regression.

## Phase-2 outcome (2026-09-04) — re-seed double-buffer IMPLEMENTED + VERIFIED (ready to merge)
Single file (`per_thread_fetch_cl.py`, 2520→2623): 95-site rename `_pending_icache_buf_*` →
`_next_icache_buf_*`; NEW `_state_icache_buf_*`; `@update_ff` commit (line 563) + re-seed (585);
reset branch resets both (496). No new constraints. **Behavioral equivalence VERIFIED via a
pristine-counterfactual protocol** (canonical code itself is bimodal under id()/layout — 2189↔2197
on p-fence_i det=1 even unmodified — so a naive copy-vs-canonical byte-compare is unachievable; the
implementer used x1=byte-identical-pristine-canonical vs x2=fixed, interleaved runs):
p-add 2455 ≡ 2455, p-fence_i 2189 ≡ 2189, p-sw 2418 ≡ 2418, v-fence_i 56932 ≡ 56932,
uc-v-rvc 84772 ≡ 84772, ziccid-v TIMEOUT@200K ≡ (pre-existing canonical failure, separate).
PERM_SEED 0-9 identical per seed. Block tests Fetch+FrontEnd+ICache 311 passed.
**FLAG (reported, not resolved):** standalone cl_checker reports 13 new R_VAR errors (the `_next_*`
are intentionally written in both callee and the `@update_ff` re-seed) + 1 R17 on the re-seed line
(canonical itself carries 3 R17). Not CI-gated / not in block tests. Resolution is a checker-rule or
`# cl_check: allow` policy call — belongs with the clarifying-addendum doc item.

## Cross-fix conflict summary
Single problem; one analyzer. No cross-fix conflict. Touches ONLY `per_thread_fetch_cl.py`
(the same file the P3-guard touched, but that fix is already committed + verified). No overlap
with any in-flight work.

---

## Problem: per_thread_fetch_cl.py I-Cache linked buffer violates the CL discipline

### Root cause (analyzer)
The I-Cache linked buffer is a **cross-cycle persistent queue with no registered
representation**. Its `_pending_icache_buf_*` arrays/scalars are mutated IN-PLACE during the
combinational phase by multiple producers, and are **never committed to a `_state_icache_buf_*`
form via `@update_ff`**. The `_pending_` prefix is misused to mean "live state mutated outside
@update_ff". The file's OWN header (lines 29-30) admits it: "modified in-place during
combinational phase (known violation; acknowledged incomplete refactoring)".

### Evidence (quoted ≤10 lines)
```
line 29-30 header: "I-cache linked buffer state is modified in-place during combinational
                    phase (known violation; acknowledged incomplete refactoring)"
construct 265-286: _pending_icache_buf_{vaddr,data,fault,fault_addr,state,next,txn_id}
                   + head/tail/count + _pending_icache_free_list_{head,next} + _pending_next_txn_id
@update_ff 445-465: RESET clears _pending_icache_buf_*   (treats them AS state)
@update_ff 474-506: COMMIT copies _fetch_buf/_fetch_queue -> _state_ but NOTHING for the icache
                   buffer (no _state_icache_buf_* at all)
mutators write in place: allocate/write_response/free_entry/pop_head/squash + direct array writes
Producers: tick_ifc (CalleeIfcCL) + parent up_dispatch @update_once direct call + squash_ifc/
                   control_ifc — NO ordering constraint between them
```

### Proposed mechanism (functional spec)
Mirror the file's EXISTING `_pending_fetch_buf`/`_state_fetch_buf` double-buffer convention
(fetch_cl.py:479-482, 500-506) onto the linked buffer:
- **`_state_icache_buf_*`** (NEW, registered): written ONLY in `@update_ff` (reset + commit). The
  persisted queue (the §2.6 "flops/SRAM").
- **`_next_icache_buf_*`** = rename of the current `_pending_icache_buf_*` (combinational working
  copy): every mutator/reader operates here unchanged → same-cycle visibility is PRESERVED.
- **`_pending_icache_buf_*`**: eliminated (the prefix was the misuse).
- **`@update_ff` commit**: extend `up_per_thread_fetch` else-branch — commit `_next_icache_buf_*`
  → `_state_icache_buf_*` alongside the existing fetch_buf commit; reset branch resets both.
- **Same-cycle readers**: preserved — `@update_ff` runs before combinational phase, so at the start
  of each cycle `_next_` equals the committed queue; all combinational methods read/write `_next_`.
- **No new scheduling constraints.**

### Flags (→ grill)
- **HARD-DECISION**: registered-anchor vs working-copy tension — (i) mirror-commit only
  (`_state = list(_next_)`, matches fetch_buf convention) vs (ii) **re-seed**
  (`_next = copy(_state_)` at the edge, making `_state_` the persistence anchor — recommended as the
  genuine discipline fix). Both behaviorally identical.
- **Spec-gap (minor)**: §2.6/ADR-0011 silent on the CL storage/scheduling discipline → a clarifying
  addendum that the buffer is registered is warranted (doc work, no behavior change). The separate
  "Allocated-but-never-dispatched orphan" gap is OUT OF SCOPE here.
- **Residual caveat**: don't split the parent's single `up_dispatch` @update_once into separate
  blocks without U<U edges (Trap #14/#16). A fully order-independent `pending_op_*` replay is
  rejected (adds a cycle of latency → not behaviorally identical).
- **HW-friendly**: `_state_icache_buf_*` models the §2.6 SRAM/flops; bounded scans preserved.

### Validation (behavioral equivalence — pure discipline change)
Run each BEFORE/AFTER, require byte-identical exit_code + cycles:
- `rv64ui-v-fence_i` (PASS ~57K, SMC/flush path), `rv64ui-p-fence_i` (~2183).
- `rv64uc-v-rvc`, `rv64uziccid-v-ziccid` (frontend RVC merge + store→fetch coherence).
- `rv64ui-p-add/sw`. Block tests: Fetch / PerThreadFetch / FrontEnd / ICache.
- Schedule-independence: det=1 + PERM_SEED sweep 0-9 + det=0×5 — all identical to canonical.
