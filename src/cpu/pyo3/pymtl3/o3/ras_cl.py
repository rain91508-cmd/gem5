"""RASCL — Return Address Stack (CL implementation).

Spec reference: BPredUnit Block Spec Section 3.8.4

Circular stack tracking call/return pairs with checkpoint-based
speculative update and rollback support.

Checkpoint storage uses StorageManager (storage_manager_cl.py) for
unified linked-list SRAM management.

Interface Contract
------------------
- push_req     : combinational; pushes return address, allocates checkpoint
- pop_req      : combinational; pops top entry, allocates checkpoint
- squash_to_req: buffered (@update_ff); bulk squash — restores RAS tos/used
                 from checkpoint, invalidates from bb_idx to tail
- commit_req   : buffered (@update_ff); releases checkpoint (no restore)
"""

from dataclasses import dataclass
from enum import (
    Enum,
    auto,
)

from pymtl3 import *


class RASOpType(Enum):
    """Operation type for deferred RAS requests."""

    NONE = auto()
    SQUASH_TO = auto()
    COMMIT = auto()


@dataclass
class RASChkptEntry:
    """Checkpoint entry for RAS predictor."""

    valid: bool = False
    tid: int = 0
    tos: int = 0
    used: int = 0
    pushed: bool = False
    poped: bool = False
    saved_tos_addr: int = 0


from .interfaces.bpu_ras_ifc import (
    RASCommitReq,
    RASPopReq,
    RASPopResp,
    RASPushReq,
    RASPushResp,
    RASSquashToReq,
)
from .storage_manager_cl import StorageManager, StorageManagerCfg


def _ckpt_entry():
    """Factory for a default checkpoint entry."""
    return RASChkptEntry()


@dataclass(frozen=True)
class RASCfg:
    depth: int = 32
    checkpoint_with_addr: bool = True
    num_threads: int = 1
    hist_depth: int = 64
    max_squash_per_cycle: int = 1
    max_stack_writes_per_cycle: int = 4


class RASCL(Component):
    """Return Address Stack — Cycle-Level implementation.

    Parameters
    ----------
    cfg_depth : int
        Number of stack entries per thread.
    cfg_checkpoint_with_addr : bool
        If True, pop checkpoints save the TOS address for squash restore.
    cfg_num_threads : int
        Number of hardware threads.
    cfg_hist_depth : int
        Depth of the checkpoint StorageManager (linked-list SRAM).
    """

    def construct(s, cfg: RASCfg = RASCfg()):
        s.cfg_checkpoint_with_addr = cfg.checkpoint_with_addr
        s._cfg_depth = cfg.depth
        s._cfg_num_threads = cfg.num_threads
        s._cfg_max_stack_writes = cfg.max_stack_writes_per_cycle
        s._cfg_max_squash = cfg.max_squash_per_cycle

        if cfg.depth & (cfg.depth - 1) != 0:
            raise ValueError(
                f"RAS depth must be a power of 2, got {cfg.depth}"
            )

        _max_commits_per_cycle = cfg.hist_depth + 4
        s._cfg_max_commits = _max_commits_per_cycle

        # Per-thread RAS stack (committed state — only written in @update_ff)
        s._state_stack = [[0] * cfg.depth] * cfg.num_threads

        # Registered state (only written in @update_ff)
        s._state_reg_tos = [0] * cfg.num_threads
        s._state_reg_used = [0] * cfg.num_threads

        # Next-state wires for tos/used — written by @update_once,
        # committed to _state_reg_* in @update_ff.  Read by callee methods
        # for same-cycle visibility.
        s._next_tos = [0] * cfg.num_threads
        s._next_used = [0] * cfg.num_threads

        # Next-state copies for stack (written by @update_once, committed by @update_ff)
        s._next_stack = [[0] * cfg.depth] * cfg.num_threads

        # Checkpoint SRAM (unified StorageManager)
        s.ckpt_sram = StorageManager(  # cl_check: allow=R30
            StorageManagerCfg(
                depth=cfg.hist_depth,
                num_threads=cfg.num_threads,
                support_squash_at_idx=True,
                max_allocs_per_cycle=8,
                max_inserts_per_cycle=1,
                max_squashes_per_cycle=1,
                max_releases_per_cycle=1,
                max_pops_per_cycle=1,
                max_clears_per_cycle=1,
                max_resets_per_cycle=1,
                max_write_entries_per_cycle=1,
                enable_peek_port=False,
                max_peek_advances=1,
                pair_tag="",
            ),
            cfg_entry_factory=_ckpt_entry,
        )

        # Buffered stack writes — written by _do_push, processed in @update_once
        s._pending_pw_tid = [0] * cfg.max_stack_writes_per_cycle
        s._pending_pw_idx = [0] * cfg.max_stack_writes_per_cycle
        s._pending_pw_val = [0] * cfg.max_stack_writes_per_cycle
        s._pending_pw_count = 0

        # Pending squash_to buffer — written by _squash_to_req_method, processed in @update_once
        s._pending_ps_type = [0] * cfg.max_squash_per_cycle
        s._pending_ps_req = [None] * cfg.max_squash_per_cycle
        s._pending_ps_count = 0
        s._pending_saved_tos = [0] * cfg.max_squash_per_cycle
        s._pending_saved_used = [0] * cfg.max_squash_per_cycle

        # Pending commit buffer — written by _commit_req_method, processed in @update_once
        s._pending_pc_type = [0] * _max_commits_per_cycle
        s._pending_pc_req = [None] * _max_commits_per_cycle
        s._pending_pc_count = 0

        # Pending push buffer — written by _do_push (R14a: exactly one writer)
        s._pending_push_tid = [0] * cfg.max_stack_writes_per_cycle
        s._pending_push_new_tos = [0] * cfg.max_stack_writes_per_cycle
        s._pending_push_new_used = [0] * cfg.max_stack_writes_per_cycle
        s._pending_push_count = 0

        # Pending pop buffer — written by _do_pop (R14a: exactly one writer)
        s._pending_pop_tid = [0] * cfg.max_stack_writes_per_cycle
        s._pending_pop_new_tos = [0] * cfg.max_stack_writes_per_cycle
        s._pending_pop_count = 0

        # ------------------------------------------------------------------
        # Forwarding ports to StorageManager interfaces via //= connections
        # ------------------------------------------------------------------
        s.ckpt_alloc = CallerIfcCL()
        s.ckpt_alloc //= s.ckpt_sram.alloc

        s.ckpt_get_by_index = CallerIfcCL()
        s.ckpt_get_by_index //= s.ckpt_sram.get_by_index

        s.ckpt_squash_to = CallerIfcCL()
        s.ckpt_squash_to //= s.ckpt_sram.squash_to

        s.ckpt_clear = CallerIfcCL()
        s.ckpt_clear //= s.ckpt_sram.clear

        s.ckpt_release_head = CallerIfcCL()
        s.ckpt_release_head //= s.ckpt_sram.release_head

        s.ckpt_depth = CallerIfcCL()
        s.ckpt_depth //= s.ckpt_sram.depth

        s.ckpt_head = CallerIfcCL()
        s.ckpt_head //= s.ckpt_sram.head

        s.ckpt_next_ptr = CallerIfcCL()
        s.ckpt_next_ptr //= s.ckpt_sram.next_ptr

        s.ckpt_is_empty = CallerIfcCL(Type=None)
        s.ckpt_is_empty //= s.ckpt_sram.is_empty

        # ------------------------------------------------------------------
        # Local helper wrappers for external constructors (satisfies R32)
        # ------------------------------------------------------------------

        def _make_chkpt_entry(
            valid, tid, tos, used, pushed, poped, saved_tos_addr
        ):
            return RASChkptEntry(
                valid=valid,
                tid=tid,
                tos=tos,
                used=used,
                pushed=pushed,
                poped=poped,
                saved_tos_addr=saved_tos_addr,
            )

        def _make_push_resp(bb_idx):
            return RASPushResp(ras_push_bb_idx=bb_idx)

        def _make_pop_resp(target, empty, bb_idx):
            return RASPopResp(
                ras_pop_target=target,
                ras_pop_empty=empty,
                ras_pop_bb_idx=bb_idx,
            )

        # ------------------------------------------------------------------
        # rdy guards for CalleeIfcCL ports (satisfies R20)
        # Must reference ALL pending variables written by the method.
        # ------------------------------------------------------------------

        def _push_rdy():
            """Push is ready when all push/pending buffers have capacity."""
            return (
                s._pending_pw_count < len(s._pending_pw_tid)
                and s._pending_pw_tid is not None
                and s._pending_pw_idx is not None
                and s._pending_pw_val is not None
                and s._pending_push_count < len(s._pending_push_tid)
                and s._pending_push_tid is not None
                and s._pending_push_new_tos is not None
                and s._pending_push_new_used is not None
            )

        def _pop_rdy():
            """Pop is ready when pop buffer has capacity."""
            return (
                s._pending_pop_count < len(s._pending_pop_tid)
                and s._pending_pop_new_tos is not None
            )

        def _squash_to_rdy():
            """Squash_to is ready when all squash buffers have capacity."""
            return (
                s._pending_ps_count < len(s._pending_ps_type)
                and s._pending_ps_req is not None
                and s._pending_saved_tos is not None
                and s._pending_saved_used is not None
            )

        def _commit_rdy():
            """Commit is ready when commit buffer has capacity."""
            return (
                s._pending_pc_count < len(s._pending_pc_type)
                and s._pending_pc_req is not None
            )

        # ------------------------------------------------------------------
        # CalleeIfcCL methods (inside construct per R34)
        # ------------------------------------------------------------------

        def _do_push(req):
            """Push a return address onto the RAS.

            1. Allocate checkpoint at ckpt_tail: save PRE-push tos, used, pushed=True
            2. Buffer stack write: stack[tos] = addr (committed in @update_ff)
            3. Buffer new tos/used for @update_once to apply
            4. Return RASPushResp with bb_idx
            """
            tid = req.ras_push_tid
            addr = req.ras_push_return_addr

            # Read from next-state wires for same-cycle visibility
            cur_tos = s._next_tos[tid]
            cur_used = s._next_used[tid]

            # Adjust for any pending pushes from this cycle (same-cycle
            # multiple pushes must see the previously buffered push).
            for i in range(s._cfg_max_stack_writes):
                if i >= s._pending_push_count:
                    break
                if s._pending_push_tid[i] == tid:
                    cur_tos = s._pending_push_new_tos[i]
                    cur_used = s._pending_push_new_used[i]

            # Pre-compute new tos/used
            new_tos = (cur_tos + 1) % cfg.depth
            new_used = cur_used + 1

            # Save PRE-push state in checkpoint via CallerIfcCL port (R26-safe)
            ckpt_data = _make_chkpt_entry(
                valid=True,
                tid=tid,
                tos=cur_tos,
                used=cur_used,
                pushed=True,
                poped=False,
                saved_tos_addr=0,
            )
            bb_idx = s.ckpt_alloc(tid, ckpt_data)

            # Buffer the stack write (committed in @update_ff via _next_stack)
            s._pending_pw_tid[s._pending_pw_count] = tid
            s._pending_pw_idx[s._pending_pw_count] = cur_tos
            s._pending_pw_val[s._pending_pw_count] = addr
            s._pending_pw_count += 1

            # Buffer push operation for @update_once to apply (R14a: single writer)
            s._pending_push_tid[s._pending_push_count] = tid
            s._pending_push_new_tos[s._pending_push_count] = new_tos
            s._pending_push_new_used[s._pending_push_count] = new_used
            s._pending_push_count += 1

            return _make_push_resp(bb_idx)

        def _do_pop(req):
            """Pop the top entry from the RAS.

            1. If empty, return empty=True
            2. Allocate checkpoint: save PRE-pop tos, used, poped=True, saved_tos_addr
            3. Pop: tos = (tos-1)%depth, used--, target = stack[tos]
            4. Return RASPopResp with target, empty, bb_idx
            """
            tid = req.ras_pop_tid

            # Read from next-state wires, adjusted for same-cycle ops
            cur_tos = s._next_tos[tid]
            cur_used = s._next_used[tid]

            # Adjust for any pending pushes from this cycle (same-cycle push then pop)
            for i in range(s._cfg_max_stack_writes):
                if i >= s._pending_push_count:
                    break
                if s._pending_push_tid[i] == tid:
                    cur_tos = (cur_tos + 1) % cfg.depth
                    cur_used += 1

            # Adjust for any pending pops already buffered this cycle
            for i in range(s._cfg_max_stack_writes):
                if i >= s._pending_pop_count:
                    break
                if s._pending_pop_tid[i] == tid:
                    cur_tos = s._pending_pop_new_tos[i]
                    cur_used -= 1

            if cur_used == 0:
                return _make_pop_resp(0, True, 0)

            # The address at the current TOS-1 is what we're about to pop
            pop_idx = (cur_tos - 1) % cfg.depth
            saved_addr = _read_stack(tid, pop_idx)

            # Save PRE-pop state in checkpoint via CallerIfcCL port (R26-safe)
            ckpt_data = _make_chkpt_entry(
                valid=True,
                tid=tid,
                tos=cur_tos,
                used=cur_used,
                pushed=False,
                poped=True,
                saved_tos_addr=saved_addr if cfg.checkpoint_with_addr else 0,
            )
            bb_idx = s.ckpt_alloc(tid, ckpt_data)

            # Buffer pop operation for @update_once to apply (R14a: single writer)
            s._pending_pop_tid[s._pending_pop_count] = tid
            s._pending_pop_new_tos[s._pending_pop_count] = pop_idx
            s._pending_pop_count += 1

            return _make_pop_resp(saved_addr, False, bb_idx)

        def _read_stack(tid, index):
            """Read stack value, checking pending writes first for same-cycle visibility."""
            for i in range(s._cfg_max_stack_writes - 1, -1, -1):
                if i >= s._pending_pw_count:
                    continue
                if (
                    s._pending_pw_tid[i] == tid
                    and s._pending_pw_idx[i] == index
                ):
                    return s._pending_pw_val[i]
            return s._state_stack[tid][index]

        def _squash_to_req_method(req):
            """Buffer a bulk squash_to request for @update_ff.

            StorageManager operation (squash_to) and checkpoint data read
            happen NOW during combinational phase.
            """
            if req.ras_squash_to_valid:
                slot = s._pending_ps_count
                assert slot < len(s._pending_ps_type), (
                    f"RASCL: pending squash buffer full "
                    f"(max={len(s._pending_ps_type)})"
                )
                tid = req.ras_squash_to_tid
                bb_idx = req.ras_squash_to_bb_idx

                # Read checkpoint data NOW (combinational) and save for @update_ff
                #
                # P3 INVALID-idx edge (plan-set 2026-08-21, user-grilled):
                # bb_idx == -1 means the hist anchor recorded INVALID — the
                # checkpoint SM was EMPTY when the anchor was allocated. Any
                # checkpoints present now are all younger than the anchor →
                # truncate the WHOLE SM via clear(tid) (pending op, applied in
                # the StorageManager @update_ff). NEVER a no-op.
                if bb_idx < 0:
                    # fv-strict R19/R26: route the StorageManager clear through
                    # a CallerIfcCL port (same idiom as ckpt_squash_to above).
                    # Same-cycle buffering into the SM's _pending_pc_* buffer
                    # is unchanged — no visibility shift.
                    s.ckpt_clear(tid)
                elif 0 <= bb_idx < s.ckpt_depth():
                    entry = s.ckpt_get_by_index(bb_idx)
                    if entry.valid:
                        s._pending_saved_tos[slot] = entry.tos
                        s._pending_saved_used[slot] = entry.used
                    else:
                        s._pending_saved_tos[slot] = s._next_tos[tid]
                        s._pending_saved_used[slot] = s._next_used[tid]
                    s.ckpt_squash_to(tid, bb_idx)
                else:
                    s._pending_saved_tos[slot] = s._next_tos[tid]
                    s._pending_saved_used[slot] = s._next_used[tid]

                s._pending_ps_type[slot] = RASOpType.SQUASH_TO
                s._pending_ps_req[slot] = req
                s._pending_ps_count = slot + 1

        def _do_squash_to(req):
            """Bulk squash: restore RAS state from saved checkpoint data.

            Called from @update_once (not a CalleeIfcCL method).
            Writes to _next_tos/_next_used.
            """
            tid = req.ras_squash_to_tid
            idx = -1
            for i in range(s._cfg_max_squash):
                if i >= s._pending_ps_count:
                    break
                if s._pending_ps_req[i] is req:
                    idx = i
                    break
            if idx >= 0:
                s._next_tos[tid] = s._pending_saved_tos[idx]
                s._next_used[tid] = s._pending_saved_used[idx]

        def _commit_req_method(req):
            """Buffer a commit request for @update_ff.

            StorageManager operation (release_head) buffered NOW during
            combinational phase.
            """
            if req.ras_commit_valid:
                assert s._pending_pc_count < len(s._pending_pc_type), (
                    f"RASCL: pending commit buffer full "
                    f"(max={len(s._pending_pc_type)})"
                )
                s.ckpt_release_head(req.ras_commit_tid)
                s._pending_pc_type[s._pending_pc_count] = RASOpType.COMMIT
                s._pending_pc_req[s._pending_pc_count] = req
                s._pending_pc_count += 1

        def _do_commit_impl(req):
            """Process a commit request: no-op in @update_ff.

            release_head already buffered in combinational _commit_req_method.
            """
            pass

        # --- Interface ports ---
        def _checkpoint_empty_req(tid: int) -> bool:
            return s.ckpt_is_empty(tid)

        s.checkpoint_empty_req = CalleeIfcCL(
            method=_checkpoint_empty_req,
            rdy=lambda: True,
            Type=None,
        )
        # fv-strict R26 (bpred_unit 1468): expose the checkpoint-list head as a
        # CalleeIfcCL so the parent reads it through an interface port instead
        # of calling s.ras.ckpt_head(...) directly.
        s.checkpoint_head_req = CalleeIfcCL(
            method=lambda tid: s.ckpt_head(tid),
            rdy=lambda: True,
            Type=None,
        )
        s.push_req = CalleeIfcCL(
            method=_do_push, rdy=_push_rdy, Type=RASPushReq
        )
        s.pop_req = CalleeIfcCL(method=_do_pop, rdy=_pop_rdy, Type=RASPopReq)
        s.squash_to_req = CalleeIfcCL(
            method=_squash_to_req_method,
            rdy=_squash_to_rdy,
            Type=RASSquashToReq,
        )
        s.commit_req = CalleeIfcCL(
            method=_commit_req_method,
            rdy=_commit_rdy,
            Type=RASCommitReq,
        )

        # ------------------------------------------------------------------
        # @update_once — dispatch logic (Layer 4)
        # ------------------------------------------------------------------

        @update_once
        def up_process():
            """Dispatch pending operations (Layer 4)."""
            # 1. Initialise _next_stack from committed state
            for tid in range(s._cfg_num_threads):
                for i in range(s._cfg_depth):
                    s._next_stack[tid][i] = s._state_stack[tid][i]

            # 2. Process buffered stack writes into _next_stack
            for i in range(s._cfg_max_stack_writes):
                if i >= s._pending_pw_count:
                    break
                s._next_stack[s._pending_pw_tid[i]][s._pending_pw_idx[i]] = (
                    s._pending_pw_val[i]
                )
            s._pending_pw_count = 0

            # 3. Apply pending pushes to _next_tos/_next_used
            for i in range(s._cfg_max_stack_writes):
                if i >= s._pending_push_count:
                    break
                tid = s._pending_push_tid[i]
                s._next_tos[tid] = s._pending_push_new_tos[i]
                s._next_used[tid] = s._pending_push_new_used[i]
            s._pending_push_count = 0

            # 4. Apply pending pops to _next_tos/_next_used
            for i in range(s._cfg_max_stack_writes):
                if i >= s._pending_pop_count:
                    break
                tid = s._pending_pop_tid[i]
                s._next_tos[tid] = s._pending_pop_new_tos[i]
                s._next_used[tid] -= 1
            s._pending_pop_count = 0

            # 5. Process pending squash_to
            for i in range(s._cfg_max_squash):
                if i >= s._pending_ps_count:
                    break
                _do_squash_to(s._pending_ps_req[i])
            s._pending_ps_count = 0

            # 6. Process pending commits (release checkpoints)
            for i in range(s._cfg_max_commits):
                if i >= s._pending_pc_count:
                    break
                _do_commit_impl(s._pending_pc_req[i])
            s._pending_pc_count = 0

        s.up_process = up_process

        # Constraint: @update_once (up_process) runs after callee methods
        # that buffer pending_ requests (push_req, pop_req, squash_to_req,
        # commit_req all store to _pending_* variables).
        s.add_constraints(
            M(s.push_req) < U(up_process),
            M(s.pop_req) < U(up_process),
            M(s.squash_to_req) < U(up_process),
            M(s.commit_req) < U(up_process),
            # PendingVarCheckPass: missing constraint (.rdy variants)
            M(s.push_req.rdy) < U(up_process),
            M(s.pop_req.rdy) < U(up_process),
            M(s.commit_req.rdy) < U(up_process),
            M(s.squash_to_req.rdy) < U(up_process),
            # PendingVarCheckPass: missing constraint (M<M ordering)
            M(s.push_req) < M(s.pop_req),
            M(s.push_req.rdy) < M(s.pop_req),
        )

        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_ras():
            """Commit next-state to registered state, or reset.

            Layer 5: no interface calls, no complex logic.
            """
            if s.reset:
                s._state_reg_tos = [0] * cfg.num_threads
                s._state_reg_used = [0] * cfg.num_threads
                s._next_tos = [0] * cfg.num_threads
                s._next_used = [0] * cfg.num_threads
                s._state_stack = [[0] * cfg.depth] * cfg.num_threads
                s._next_stack = [[0] * cfg.depth] * cfg.num_threads
                s._pending_pw_tid = [0] * cfg.max_stack_writes_per_cycle
                s._pending_pw_idx = [0] * cfg.max_stack_writes_per_cycle
                s._pending_pw_val = [0] * cfg.max_stack_writes_per_cycle
                s._pending_ps_type = [0] * cfg.max_squash_per_cycle
                s._pending_ps_req = [None] * cfg.max_squash_per_cycle
                s._pending_saved_tos = [0] * cfg.max_squash_per_cycle
                s._pending_saved_used = [0] * cfg.max_squash_per_cycle
                s._pending_pc_type = [0] * _max_commits_per_cycle
                s._pending_pc_req = [None] * _max_commits_per_cycle
                s._pending_push_tid = [0] * cfg.max_stack_writes_per_cycle
                s._pending_push_new_tos = [0] * cfg.max_stack_writes_per_cycle
                s._pending_push_new_used = [0] * cfg.max_stack_writes_per_cycle
                s._pending_pop_tid = [0] * cfg.max_stack_writes_per_cycle
                s._pending_pop_new_tos = [0] * cfg.max_stack_writes_per_cycle
                s._pending_pw_count = 0
                s._pending_push_count = 0
                s._pending_pop_count = 0
                s._pending_ps_count = 0
                s._pending_pc_count = 0
            else:
                # Commit _next_stack → _state_stack
                for tid in range(s._cfg_num_threads):
                    s._state_stack[tid] = list(s._next_stack[tid])
                # Commit next-state wires to registered state
                for tid in range(s._cfg_num_threads):
                    s._state_reg_tos[tid] = s._next_tos[tid]
                    s._state_reg_used[tid] = s._next_used[tid]

        s.up_ras = up_ras

        def _do_reset_ckpt_sram():
            s.ckpt_sram.reset_storage()

        s._do_reset_ckpt_sram = _do_reset_ckpt_sram

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid (debug/trace only: O(N) walk)."""
        count = 0
        curr = s.ckpt_head(tid)
        for _ in range(s.ckpt_sram._cfg_depth):
            if curr == StorageManager.INVALID:
                break
            count += 1
            curr = s.ckpt_next_ptr(curr)
        return count
