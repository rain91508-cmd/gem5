# Handover Prompt: Move SREs to ROB + Route All SREs to IQ Without Gating

**Date:** 2026-08-03
**Branch:** `pycpu` (ahead of `mygithub/pycpu` by 12 commits)
**Status:** Migration implemented in a working snapshot (`sa-sre-rob-pymtl3/`); canonical `pymtl3/o3/` still has the OLD counter-based SRE in IQ. Two concrete gaps remain before merging back to canonical.

---

## Goal (one sentence)
Migrate the Squash Range Engine (SRE) ownership from the IQ to the ROB, and change IQ SRE routing so that **every** SRE is forwarded to the IQ unconditionally (no per-SRE filtering/gating), with the IQ only subscribing to the SRE it was tagged with (per-instruction `sre_id`).

---

## What is an SRE (context)
- **SRE = Squash Range Entry.** One SRE is allocated per mispeculating instruction that can cause a squash (branch, jump, load that misses and later faults, etc.).
- Old model: SRE lived in `iq_cl.py`. It carried a **counter** (number of in-flight instructions inside the squash range). When the counter hit 0, the SRE drained. IQ maintained the counter via `sre_decrement` callbacks from each cluster (`int_iq_cl.py`, `float_iq_cl.py`, `mem_iq_cl.py`, `branch_iq_cl.py`, `vector_iq_cl.py`) whenever an entry was deallocated.
- This counter model was brittle and spread SRE bookkeeping across 6 files. ADR 0034 replaces the counter with **seqnum-based drain detection** owned by the ROB.

## Key design decisions (ADR 0034)
1. **SRE ownership moves to ROB.** ROB holds the canonical SRE list `s._state_sre_list[tid][sid] = {state, oldest, youngest, boundary}`. `state`: 0=IDLE, 1=DISPATCHING, 2=SQUASHING. **No counter field.**
2. **Drain detection = seqnum comparison, not counting.** When `committed_seqnum[tid] >= sre.youngest`, the SRE is fully drained (ADR 0034 §2). `committed_seqnum` is updated at retire in `rob_cl.py` (line ~1630-1642).
3. **SRE allocation happens at ROB insert** (called from `rename_cl.py` via `rob_insert` → `RenameROBInsertResp`). The ROB assigns `sre_id` and returns it to rename/dispatch so each dispatched instruction carries the `sre_id` it belongs to.
4. **IQ no longer filters which SREs it receives.** `iq_cl.py` queries `rob_sre_query()` **every cycle** (always-ready CallerIfcCL, no gating) and broadcasts the full SRE list to all clusters. Each cluster only acts on the SRE matching its entries' `sre_id` tag.
5. **Counter machinery deleted.** Remove `sre_decrement`, `_state_pending_sre_decrement_reqs`, the `up_sre_decrement` @update_once block, and the zombie-flush (`stall_cycles > 200`) safety net from every IQ cluster.
6. **Squashed-bypass removed.** Per-ADR 0034 §4, since SREs now live in the ROB, the IQ cluster no longer needs a shadow copy / `set_sre_shadow` / `up_distribute_sre_shadow` / squashed-bypass logic. `set_sre_shadow` is kept as a no-op for backward compat.
7. **SRE query interface:** `rob_cl.py` exposes `rob_sre_query` (CalleeIfcCL, always ready). `iq_cl.py` holds `s.rob_sre_query = CallerIfcCL()` and calls `s.rob_sre_query()` at the top of `up_distribute_sre_shadow` (scheduled `M(s.rob_sre_query) < U(s.up_distribute_sre_shadow)`).

---

## References (read these first)
- **Plan + decisions:** `src/cpu/pyo3/docs/reviews/sre-rob-migration-plan.md` (Steps 0-5, open questions, the 6 "what was removed" items).
- **ADR 0034:** `src/cpu/pyo3/docs/superpowers/o3_execute/adr/0034-squash-range-entry.md` (counter removal rationale, drain detection, IDLE/SQUASHING transitions, replay-phase ordering).
- **Head vs mygithub review:** `src/cpu/pyo3/docs/reviews/head-vs-mygithub-pycpu-review.md` (broader context of the `pycpu` branch).
- **Interface definition:** `sa-sre-rob-pymtl3/o3/interfaces/rename_rob_ifc.py` — `RenameROBInsertResp` already has `sre_id: List[int]` field (line ~125).
- **Working snapshot (do NOT edit canonical `pymtl3/o3/` directly — edit here, then copy back):** `src/cpu/pyo3/sa-sre-rob-pymtl3/o3/`

---

## Current status (what is DONE in `sa-sre-rob-pymtl3/`)

| File | Status |
|------|--------|
| `o3/rob_cl.py` | ✅ SRE list, `rob_sre_query`, allocation at insert, `committed_seqnum` drain detection, DISPATCHING→SQUASHING transition, SQUASHING→IDLE drain. Done. |
| `o3/iq_cl.py` | ✅ `rob_sre_query` CallerIfcCL wired; `up_distribute_sre_shadow` now queries ROB unconditionally (no filtering). Counter `_apply_squash_to_sres` logic removed. |
| `o3/rename_cl.py` | ✅ `RenameROBInsertResp` import + `rob_insert` call; response type carries `sre_id`. **BUT `resp.sre_id` is never populated** (see Gap A). |
| `o3/dispatch_cl.py` | ✅ Receives `inserted_resp`. **BUT never reads `sre_id` to tag dispatched insts** (see Gap A). |
| `o3/int_iq_cl.py` | ❌ Still has old counter machinery (`_state_pending_sre_decrement_reqs`, `up_sre_decrement`, `sre_decrement`), zombie flush, and squashed-bypass shadow (see Gap B). |
| `o3/float_iq_cl.py`, `mem_iq_cl.py`, `branch_iq_cl.py`, `vector_iq_cl.py` | ❌ Same old counter/shadow remnants as int_iq (verify each; Gap B applies to all 5 clusters). |
| `o3/o3_control_cl.py` / `iew_cl.py` | ✅ No `rob_sre_query` wiring needed there (query is IQ→ROB only). Confirmed clean. |

`cl_checker` on the snapshot (`sa-sre-rob-pymtl3/`): **39 errors, 8 warnings** — but these are **pre-existing fv-strict patterns** (R26 cross-component direct calls like `s.int_iq.wb_nack(...)`, R_FV02 non-const `range()` bounds, R_FV04 ListComp), NOT introduced by this migration. Do not "fix" them as part of this task.

---

## Remaining work (two concrete gaps + merge)

### Gap A — per-instruction `sre_id` tagging is not wired end-to-end
- `RenameROBInsertResp.sre_id` exists in the interface but `rename_cl.py` never sets it (grep for `sre_id` in rename_cl.py returns nothing).
- `dispatch_cl.py` never reads `inserted_resp.sre_id` to attach it to each renamed instruction's metadata.
- **Fix:** In `rename_cl.py`, after `rob_insert`, populate `rob_insert_resp.sre_id[inst_idx]` (the `sre_id` the ROB assigned). In `dispatch_cl.py`, copy `inserted_resp.sre_id[inst_idx]` into the dispatched instruction's per-inst field that clusters read when deciding which SRE to apply. Verify the cluster `up_process` reads the inst's `sre_id` and matches against the queried SRE list.

### Gap B — counter machinery + zombie flush still in IQ clusters
For ALL of `int_iq_cl.py`, `float_iq_cl.py`, `mem_iq_cl.py`, `branch_iq_cl.py`, `vector_iq_cl.py`:
- Delete `s._state_pending_sre_decrement_reqs*` and `s._state_next_pending_sre_decrement_reqs*` state.
- Delete `s.sre_decrement = CallerIfcCL(...)` port.
- Delete the `up_sre_decrement` @update_once method and its scheduling.
- Delete the zombie-flush block `if stall_cycles > 200: ...` (no longer needed — ROB owns drain).
- Delete/neutralize the squashed-bypass logic; make `set_sre_shadow` a no-op (parent `up_distribute_sre_shadow` still calls it but it should do nothing).
- Keep `up_process` reading SRE state only for the entry's own `sre_id` (the ROB query is now the single source of truth).

### Gap C — merge snapshot → canonical
- Once Gaps A & B are done and `sa-sre-rob-pymtl3/o3/` is behaviorally verified, copy the modified files back into `src/cpu/pyo3/pymtl3/o3/` (canonical). Confirm canonical no longer imports/gates `sre_decrement` anywhere.
- Remove `sa-sre-rob-pymtl3/` (or keep as a labeled snapshot — decide with user).
- Run the riscv block tests / `rv64ui-p` suite to confirm no regression (see `run_all_rv64ui_p.sh`).

---

## How to verify
1. `cd src/cpu/pyo3/sa-sre-rob-pymtl3 && python3 -m cl_checker o3/rob_cl.py o3/iq_cl.py` — expect only the pre-existing fv-strict errors (no NEW ones from your edits).
2. Run a squash-heavy test (e.g. `rv64ui-p-branch`, `rv64ui-p-jal`, `rv64ui-p-sh`) and confirm correct recovery / no infinite stall (the old zombie flush was the safety net — confirm the ROB drain detection replaces it).
3. Grep canonical `pymtl3/o3/` for `sre_decrement|_state_pending_sre_decrement_reqs|stall_cycles > 200` → must be empty after merge.

---

## Gotchas / things NOT to do
- Do NOT reintroduce a counter in the ROB — ADR 0034 explicitly rejects it.
- Do NOT gate `rob_sre_query` behind readiness of the IQ — it is always-ready by design (ROB read, no back-pressure).
- Do NOT "fix" the R26/R_FV02/R_FV04 cl_checker errors — they are pre-existing and out of scope.
- The `sa-sre-rob-pymtl3/` directory is a **working copy**, not yet tracked in git for the merge. Treat `pymtl3/o3/` as the source of truth to ship.
