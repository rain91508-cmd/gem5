# Plan: Move SREs to ROB, Route All SREs to IQ (No Gating for Filtering)

**Date:** 2026-08-03
**ADR:** 0034 §2 ("SRE Lives in ROB"), §5 ("IQ Issue-Time Dynamic Check"), §6 ("SRE Shadow in IQ Clusters")
**User directive:** "move SREs to ROB, and route all SREs to IQ w/o gating for filtering"

## Problem Statement

The current SRE implementation lives in the IQ parent (`iq_cl.py`). It uses a
**counter-based drain detection**: each SRE has a `counter` field, incremented at
dispatch and decremented when IQ entries deallocate. When the counter reaches 0
during SQUASHING, the SRE recycles to IDLE.

This caused **DEFECT C** (beq TIMEOUT): the counter had an increment/decrement
mismatch (18 inc / 19 dec) that recycled an SRE prematurely, letting zombie
wrong-path entries escape squash detection. The workaround (zombie flush +
squashed bypass at `int_iq_cl.py:795`) violates **Trap #5** (squashed entries
must wait for `all_srcs_ready` before issuing as NOPs).

## Design (per ADR 0034 §2)

**SREs live in the ROB.** Drain detection uses the ROB's own `head_ptr`
advancement — no counter needed. When the ROB's committed seqnum passes
`sre.youngest`, all instructions from that SRE have left the ROB, so the SRE
transitions SQUASHING → IDLE.

**No gating for filtering:** The IQ parent queries the ROB's SRE list every
cycle (always-ready CalleeIfcCL) and distributes a read-only shadow `{state,
boundary}` to all cluster IQs. The cluster IQs do the issue-time dynamic check
(`seqnum > sre.boundary` if SRE is SQUASHING). There is no gating/rdy
back-pressure on this query path — it is a pure combinational read.

## Changes by File

### 1. `interfaces/rename_rob_ifc.py` — Extend `RenameROBInsertResp`

Add `sre_id: List[int]` (per-slot, `InsertWidth` entries) to
`RenameROBInsertResp`. The ROB assigns the SRE ID at insert time and returns
it. Update `to_dict` / `from_dict`.

### 2. `rob_cl.py` — Add SRE State Machine + Query

**State (construct):**
- `s._state_sre_list` — per-thread `[cfg_num_sres]` list of SRE dicts
  `{state, oldest, youngest, boundary}` (NO counter field).
- `s._state_dispatching_sre_id` — per-thread, current DISPATCHING SRE ID.
- `s._state_committed_seqnum` — per-thread, updated at retire (the seqnum of
  the last retired instruction). Used for drain detection.
- `s._next_*` mirrors for `up_rob`.
- Config: `cfg_num_sres=4` (passed from construct).

**`_rob_insert_method`:** For each ack'd slot, assign SRE ID:
- If no DISPATCHING SRE for `tid`, allocate an IDLE one (set DISPATCHING,
  `oldest=youngest=inst.seqnum`). If none IDLE, `rob_insert_ack[i]=False`
  (natural backpressure per ADR 0034 §2).
- Else update `youngest=inst.seqnum` on the DISPATCHING SRE.
- Store the assigned `sre_id` in `resp.sre_id[i]`.
- Buffer the allocation/youngest-update in pending (applied in `up_rob_ff`).

**`_rob_squash_method`:** Buffer the squash seqnum (already buffered as
`_pending_squash_req`). The SRE squash processing runs in `up_rob_ff`:
- Call `_apply_squash_to_sres(s._state_sre_list[tid], seqnum)`.
- Clear `dispatching_sre_id[tid]` if the DISPATCHING SRE went SQUASHING.

**`_rob_retire_method` / `up_rob_ff` retire path:** After retiring entries,
update `s._state_committed_seqnum[tid]` to the last retired seqnum. Then run
drain detection: for each SRE in SQUASHING state where
`committed_seqnum >= sre.youngest`, transition to IDLE (clear boundary,
oldest, youngest).

**New `rob_sre_query` CalleeIfcCL:** Always-ready, combinational read. Returns
a deep copy of `s._state_sre_list` (the shadow `{state, boundary}` per SRE per
thread). No pending buffer, no rdy gating.

**`up_rob`:** Copy `state_sre_list` → `next_sre_list`,
`dispatching_sre_id` → `next`, `committed_seqnum` → `next`.

**`up_rob_ff`:** Reset inits SRE state. Non-reset path: apply pending SRE
allocations, youngest updates, squash processing, and drain detection after
retire.

### 3. `interfaces/` — New `rob_sre_query_ifc.py` (or inline)

Define a small response dataclass `ROBSreQueryResp` carrying
`sre_list: List[List[dict]]` (per-thread, per-SRE `{state, boundary}`).

### 4. `iq_cl.py` — Remove SRE State, Replace Shadow Source with ROB Query

**Remove:**
- `state_sre_list`, `state_dispatching_sre_id`, `pending_sre_allocations`,
  `pending_sre_increments`, `pending_sre_decrements`,
  `pending_squash_updates`, `up_commit_sre`, `_make_sre`, `_make_sre_list`,
  `_apply_squash_to_sres` (module-level).
- `sre_decrement` CalleeIfcCL and its //= wiring.
- SRE ID assignment logic in `_dispatch_method` (sre_id now comes from the
  `IQDispatchReq` set by Dispatch, sourced from `RenameROBInsertResp`).

**Replace:**
- `_squash_method` (ic_squash): No longer buffers SRE squash updates. Just
  calls each cluster's `ic_squash` (kept as no-op for backward compat, or
  removed if clusters don't use it). The SRE squash processing now happens in
  the ROB.
- New: query the ROB's SRE list each cycle via a CallerIfcCL `s.rob_sre_query`
  wired to `s.rob.rob_sre_query`. In `up_distribute_sre_shadow`, call
  `s.rob_sre_query()` to get the shadow and distribute to clusters.

**`up_distribute_sre_shadow`:** Replace the working-copy + pending_squash
computation with a direct call to `s.rob_sre_query()`, then distribute the
resulting `{state, boundary}` shadow to all clusters via `set_sre_shadow`.

**Constraints:**
- `M(s.rob_sre_query) < U(s.up_distribute_sre_shadow)` — query runs before
  distribution.
- Keep `U(s.up_distribute_sre_shadow) < U(cluster.up_process)` for all
  clusters.

### 5. `int_iq_cl.py` — Remove Zombie Flush + Squashed Bypass

**Remove (Trap #5 violation):**
- `stall_cycles` and `sq` fields from entry init.
- The zombie detection block (`stall_cycles > 200 → sq=True`).
- The `_state_pending_sre_decrement_reqs` buffer and `up_sre_decrement` block.
- The `sre_decrement` CallerIfcCL.
- The squashed bypass: `if not entry_sq and not entry["all_srcs_ready"]:
  continue` must NOT bypass for squashed entries. Squashed entries MUST wait
  for `all_srcs_ready` (Trap #5).

**Keep:**
- The SRE dynamic issue-time check (`entry["sre_id"]` → shadow → SQUASHING +
  `seqnum > boundary` → `entry_sq=True`). This is the ADR 0034 §5 check.
- `set_sre_shadow` CalleeIfcCL and `pending_sre_shadow` / `state_sre_shadow`.

**Issue logic:** `if not entry_sq and not entry["all_srcs_ready"]: continue`
(now applies to squashed entries too — they wait for producers). Squashed
entries that become oldest + ready issue as NOPs (`_make_iq_issue_req(inst,
fu_idx, squashed=True)`).

### 6. `mem_iq_cl.py`, `branch_iq_cl.py`, `float_iq_cl.py`, `vector_iq_cl.py`

Same changes as `int_iq_cl.py`: remove `sre_decrement` CallerIfcCL and
`up_sre_decrement` block. Keep `set_sre_shadow` and the issue-time SRE check.
(These clusters don't have the zombie flush workaround — only `int_iq_cl.py`
does — so the change is just removing `sre_decrement`.)

### 7. `dispatch_cl.py` — Thread SRE ID from Rename to IQ

`Dispatch._build_iq_dispatch_req` must read `sre_id` from the
`RenameROBInsertResp` (stored by Rename in the per-inst metadata) and set it
on the `IQDispatchReq.sre_id` field. Rename must store the `sre_id` from
`rob_insert_resp` into its per-instruction tracking so Dispatch can read it.

### 8. `rename_cl.py` — Store SRE ID from ROB Insert Response

After `rob_insert_resp = s.rob_insert(rob_insert_req)`, for each ack'd slot
read `rob_insert_resp.sre_id[inst_idx]` and store it in the per-instruction
metadata that flows to Dispatch (e.g., in the rename bundle dict or a side
array keyed by seqnum).

### 9. `o3_control_cl.py` — Wire ROB SRE Query to IQ Parent

Add `s.iq.rob_sre_query //= s.rob.rob_sre_query` (or wire via IEW depending on
component hierarchy). The IQ parent's `rob_sre_query` CallerIfcCL connects to
the ROB's `rob_sre_query` CalleeIfcCL.

### 10. `iew_cl.py` — Remove `max_sn` IQ Scan (Optional Cleanup)

The `up_control` block currently scans all IQ clusters to compute `max_sn`
for WB's `ic_squash`. With SREs in the ROB, the ROB knows the youngest
seqnum per thread (`_state_youngest_seqnum`). This scan can be replaced by
reading the ROB's youngest seqnum, but this is an optional optimization —
leave as-is for now to minimize scope.

## Constraints / Trap Avoidance

- **Trap #5:** Squashed entries wait for `all_srcs_ready`. The zombie flush
  and squashed bypass are REMOVED. Squashed entries drain as NOPs only when
  their sources are ready (producers drain first, clearing `consumer_mask`).
- **Trap #14/#16 (constraint cycles):** The `rob_sre_query` CalleeIfcCL is
  always-ready (no rdy gating) and read-only. The IQ parent calls it in
  `up_distribute_sre_shadow` (@update_once). No cross-component writes from
  the query path — it returns a value. This avoids the constraint cycle that
  blocked the prior ADR 0034 attempt (which tried to write
  `s.iq.pending_done_seqnum` from IEW's `backward_ctrl_in`).
- **Trap #17:** The SRE shadow lives in the IQ parent's reader state
  (`pending_sre_shadow`), written by `set_sre_shadow` (called from
  `up_distribute_sre_shadow`), read by cluster `up_process`. Same pattern as
  today.

## Verification

1. Block-level: `IQ/test_int_iq_cl_adr0033.py` (SRE tests), `ROB` tests.
2. Integration: `rv64ui-p-beq` (10/10 seeds), `rv64ui-p-jal` (seeds 3,6,7,9),
   `rv64ui-p-add` (seed-31 regression), full `run_all_rv64ui_p.sh`.
3. Constraint checker: `run_pending_var_check.py` (0 violations).
