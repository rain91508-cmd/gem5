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

from pymtl3 import *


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
from .storage_manager_cl import StorageManager


def _ckpt_entry():
    """Factory for a default checkpoint entry."""
    return RASChkptEntry()


class RASCL(Component):
    """Return Address Stack — Cycle-Level implementation.

    Parameters
    ----------
    depth : int
        Number of stack entries per thread.
    checkpoint_with_addr : bool
        If True, pop checkpoints save the TOS address for squash restore.
    num_threads : int
        Number of hardware threads.
    hist_depth : int
        Depth of the checkpoint StorageManager (linked-list SRAM).
    """

    def construct(
        s, depth, checkpoint_with_addr=True, num_threads=1, hist_depth=64,
        max_squash_per_cycle=1,
        max_stack_writes_per_cycle=4,
        max_commits_per_cycle=None,
    ):
        s.depth = depth
        s.checkpoint_with_addr = checkpoint_with_addr
        s.num_threads = num_threads

        if depth & (depth - 1) != 0:
            raise ValueError(
                f"RAS depth must be a power of 2, got {depth}"
            )

        if max_commits_per_cycle is None:
            max_commits_per_cycle = hist_depth + 4

        # Per-thread RAS state (committed state — only written in @update_ff)
        s.stack = [[0] * depth for _ in range(num_threads)]

        # Registered state (only written in @update_ff)
        s._reg_tos = [0] * num_threads
        s._reg_used = [0] * num_threads

        # Next-state wires (written by push/pop for same-cycle visibility,
        # committed to _reg_ in @update_ff)
        s.tos = [0] * num_threads
        s.used = [0] * num_threads

        # Next-state copies for stack (written by @update_once, committed by @update_ff)
        s._next_stack = [[0] * depth for _ in range(num_threads)]

        # Checkpoint SRAM (unified StorageManager)
        s.ckpt_sram = StorageManager(
            depth=hist_depth,
            num_threads=num_threads,
            entry_factory=_ckpt_entry,
            max_allocs_per_cycle=8,
        )

        # Deferred request buffers for @update_once processing (fixed-size arrays)
        s._ps_type = [""] * max_squash_per_cycle
        s._ps_req = [None] * max_squash_per_cycle
        s._ps_count = 0
        # Saved checkpoint data read during combinational phase
        s._saved_tos = [0] * max_squash_per_cycle
        s._saved_used = [0] * max_squash_per_cycle
        s._pc_type = [""] * max_commits_per_cycle
        s._pc_req = [None] * max_commits_per_cycle
        s._pc_count = 0

        # Buffered stack writes — processed in @update_once
        s._pw_tid = [0] * max_stack_writes_per_cycle
        s._pw_idx = [0] * max_stack_writes_per_cycle
        s._pw_val = [0] * max_stack_writes_per_cycle
        s._pw_count = 0

        # --- Interface ports ---
        s.push_req = CalleeIfcCL(
            method=s._do_push, rdy=lambda: True, Type=RASPushReq
        )
        s.pop_req = CalleeIfcCL(
            method=s._do_pop, rdy=lambda: True, Type=RASPopReq
        )
        s.squash_to_req = CalleeIfcCL(
            method=s._squash_to_req_method,
            rdy=lambda: True,
            Type=RASSquashToReq,
        )
        s.commit_req = CalleeIfcCL(
            method=s._commit_req_method,
            rdy=lambda: True,
            Type=RASCommitReq,
        )

        # ------------------------------------------------------------------
        # @update_once — dispatch logic (Layer 4)
        # ------------------------------------------------------------------

        @update_once
        def up_process():
            """Dispatch pending operations (Layer 4)."""
            # 1. Initialise _next_stack from committed state
            for tid in range(s.num_threads):
                for i in range(s.depth):
                    s._next_stack[tid][i] = s.stack[tid][i]

            # 2. Process buffered stack writes
            for i in range(s._pw_count):
                s._next_stack[s._pw_tid[i]][s._pw_idx[i]] = s._pw_val[i]
            s._pw_count = 0

            # 3. Process pending squash_to (writes to next-state wires tos/used)
            for i in range(s._ps_count):
                s._do_squash_to(s._ps_req[i])
            s._ps_count = 0

            # 4. Process pending commits (release checkpoints — no state write)
            for i in range(s._pc_count):
                s._do_commit_impl(s._pc_req[i])
            s._pc_count = 0

        s.up_process = up_process

        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_ras():
            """Commit next-state to registered state, or reset.

            Layer 5: no interface calls, no complex logic.
            """
            if s.reset:
                for tid in range(s.num_threads):
                    s._reg_tos[tid] = 0
                    s._reg_used[tid] = 0
                    s.tos[tid] = 0
                    s.used[tid] = 0
                    for i in range(s.depth):
                        s.stack[tid][i] = 0
                        s._next_stack[tid][i] = 0
                s._pw_count = 0
                s._ps_count = 0
                s._pc_count = 0
            else:
                # Commit _next_stack → stack
                for tid in range(s.num_threads):
                    for i in range(s.depth):
                        s.stack[tid][i] = s._next_stack[tid][i]
                # Commit next-state wires to registered state
                for tid in range(s.num_threads):
                    s._reg_tos[tid] = s.tos[tid]
                    s._reg_used[tid] = s.used[tid]

        s.up_ras = up_ras

        def _do_reset_ckpt_sram():
            s.ckpt_sram.reset_storage()

        s._do_reset_ckpt_sram = _do_reset_ckpt_sram

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid (debug/trace only: O(N) walk)."""
        count = 0
        curr = s.ckpt_sram.head(tid)
        for _ in range(s.ckpt_sram.depth()):
            if curr == StorageManager.INVALID:
                break
            count += 1
            curr = s.ckpt_sram.next_ptr(curr)
        return count

    # Push (combinational — @update_once semantics)

    def _do_push(s, req):
        """Push a return address onto the RAS.

        1. Allocate checkpoint at ckpt_tail: save PRE-push tos, used, pushed=True
        2. Buffer stack write: stack[tos] = addr (committed in @update_ff)
        3. Update next-state: tos = (tos+1)%depth, used++
        4. Return RASPushResp with bb_idx
        """
        tid = req.ras_push_tid
        addr = req.ras_push_return_addr

        # Read from next-state wires for same-cycle visibility
        cur_tos = s.tos[tid]
        cur_used = s.used[tid]

        # Save PRE-push state in checkpoint
        ckpt_data = RASChkptEntry(
            valid=True, tid=tid, tos=cur_tos, used=cur_used,
            pushed=True, poped=False, saved_tos_addr=0,
        )

        bb_idx = s.ckpt_sram.alloc(tid, ckpt_data)

        # Buffer the stack write (committed in @update_ff)
        assert s._pw_count < len(s._pw_tid), (
            f"RASCL: pending stack write buffer full "
            f"(max={len(s._pw_tid)})"
        )
        s._pw_tid[s._pw_count] = tid
        s._pw_idx[s._pw_count] = cur_tos
        s._pw_val[s._pw_count] = addr
        s._pw_count += 1

        # Update next-state wires
        s.tos[tid] = (cur_tos + 1) % s.depth
        s.used[tid] = cur_used + 1

        return RASPushResp(ras_push_bb_idx=bb_idx)

    # Pop (combinational — @update_once semantics)

    def _do_pop(s, req):
        """Pop the top entry from the RAS.

        1. If empty, return empty=True
        2. Allocate checkpoint: save PRE-pop tos, used, poped=True, saved_tos_addr
        3. Pop: tos = (tos-1)%depth, used--, target = stack[tos]
        4. Return RASPopResp with target, empty, bb_idx
        """
        tid = req.ras_pop_tid

        # Read from next-state wires for same-cycle visibility
        cur_tos = s.tos[tid]
        cur_used = s.used[tid]

        if cur_used == 0:
            return RASPopResp(
                ras_pop_target=0, ras_pop_empty=True, ras_pop_bb_idx=0
            )

        # The address at the current TOS-1 is what we're about to pop
        pop_idx = (cur_tos - 1) % s.depth
        saved_addr = s._read_stack(tid, pop_idx)

        # Save PRE-pop state in checkpoint
        ckpt_data = RASChkptEntry(
            valid=True, tid=tid, tos=cur_tos, used=cur_used,
            pushed=False, poped=True,
            saved_tos_addr=saved_addr if s.checkpoint_with_addr else 0,
        )

        bb_idx = s.ckpt_sram.alloc(tid, ckpt_data)

        # Pop: update next-state wires
        s.tos[tid] = pop_idx
        s.used[tid] = cur_used - 1
        target = saved_addr

        return RASPopResp(
            ras_pop_target=target,
            ras_pop_empty=False,
            ras_pop_bb_idx=bb_idx,
        )

    def _read_stack(s, tid, index):
        """Read stack value, checking pending writes first for same-cycle visibility.

        Checks _pending_stack_writes for the most recent write to (tid, index),
        falling back to s.stack[tid][index]. This handles push-then-pop in
        the same cycle.  Bounded by RAS depth (compile-time constant) for
        RTL convertibility.
        """
        # Scan in reverse to find the most recent write to this (tid, index)
        # Bounded iteration: iterate up to depth (max possible pending writes
        # equals RAS depth since each push/pop generates at most one pending write)
        max_pending = s._pw_count
        bound = min(max_pending, s.depth)
        for i in range(bound - 1, -1, -1):
            if s._pw_tid[i] == tid and s._pw_idx[i] == index:
                return s._pw_val[i]
        return s.stack[tid][index]

    # Squash-to (deferred — buffers for @update_ff processing)

    def _squash_to_req_method(s, req):
        """Buffer a bulk squash_to request for @update_ff.

        Spec reference: Frontend Block Spec Section 3.5.2.
        O(1) bulk squash — restores RAS tos/used from checkpoint.

        StorageManager operation (squash_to) and checkpoint data read
        happen NOW during combinational phase.
        """
        if req.ras_squash_to_valid:
            slot = s._ps_count
            assert slot < len(s._ps_type), (
                f"RASCL: pending squash buffer full "
                f"(max={len(s._ps_type)})"
            )
            tid = req.ras_squash_to_tid
            bb_idx = req.ras_squash_to_bb_idx

            # Read checkpoint data NOW (combinational) and save for @update_ff
            if 0 <= bb_idx < s.ckpt_sram.depth():
                entry = s.ckpt_sram.get_by_index(bb_idx)
                if entry.valid:
                    s._saved_tos[slot] = entry.tos
                    s._saved_used[slot] = entry.used
                else:
                    s._saved_tos[slot] = s.tos[tid]
                    s._saved_used[slot] = s.used[tid]
                # Buffer squash_to on StorageManager NOW (combinational)
                s.ckpt_sram.squash_to(tid, bb_idx)
            else:
                s._saved_tos[slot] = s.tos[tid]
                s._saved_used[slot] = s.used[tid]

            s._ps_type[slot] = "squash_to"
            s._ps_req[slot] = req
            s._ps_count = slot + 1

    def _do_squash_to(s, req):
        """Bulk squash: restore RAS state from saved checkpoint data.

        Spec reference: Frontend Block Spec Section 3.5.2.
        squash_to already buffered in combinational _squash_to_req_method.
        """
        tid = req.ras_squash_to_tid
        # Find the saved data by scanning for matching tid
        # The saved data is indexed by loop position in up_ras
        idx = -1
        for i in range(s._ps_count):
            if s._ps_req[i] is req:
                idx = i
                break
        if idx >= 0:
            s.tos[tid] = s._saved_tos[idx]
            s.used[tid] = s._saved_used[idx]

    # Commit (deferred — buffers for @update_ff processing)

    def _commit_req_method(s, req):
        """Buffer a commit request for @update_ff.

        StorageManager operation (release_head) buffered NOW during
        combinational phase.
        """
        if req.ras_commit_valid:
            assert s._pc_count < len(s._pc_type), (
                f"RASCL: pending commit buffer full "
                f"(max={len(s._pc_type)})"
            )
            # Buffer release_head on StorageManager NOW (combinational)
            s.ckpt_sram.release_head(req.ras_commit_tid)
            s._pc_type[s._pc_count] = "commit"
            s._pc_req[s._pc_count] = req
            s._pc_count += 1

    def _do_commit_impl(s, req):
        """Process a commit request: no-op in @update_ff.

        release_head already buffered in combinational _commit_req_method.
        """
        pass
