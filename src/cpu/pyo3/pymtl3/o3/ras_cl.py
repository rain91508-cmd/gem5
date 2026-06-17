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

from pymtl3 import *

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
    return {
        "valid": False,
        "tid": 0,
        "tos": 0,
        "used": 0,
        "pushed": False,
        "poped": False,
        "saved_tos_addr": 0,
    }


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
        s, depth, checkpoint_with_addr=True, num_threads=1, hist_depth=64
    ):
        s.depth = depth
        s.checkpoint_with_addr = checkpoint_with_addr
        s.num_threads = num_threads

        # Per-thread RAS state
        s.stack = [[0] * depth for _ in range(num_threads)]

        # Registered state (only written in @update_ff)
        s._reg_tos = [0] * num_threads
        s._reg_used = [0] * num_threads

        # Next-state wires (written by push/pop for same-cycle visibility,
        # committed to _reg_ in @update_ff)
        s.tos = [0] * num_threads
        s.used = [0] * num_threads

        # Checkpoint SRAM (unified StorageManager)
        s.ckpt_sram = StorageManager(
            depth=hist_depth,
            num_threads=num_threads,
            entry_factory=_ckpt_entry,
            max_allocs_per_cycle=hist_depth,
        )

        # Deferred request buffers for @update_ff processing
        s._pending_squash_to = []
        s._pending_commits = []

        # Buffered stack writes — processed in @update_ff
        s._pending_stack_writes = []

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

        # @update_ff — sequential state updates (driven by sim_tick/sim_reset)

        @update_ff
        def up_ras():
            if s.reset:
                for tid in range(s.num_threads):
                    s._reg_tos[tid] = 0
                    s._reg_used[tid] = 0
                    s.tos[tid] = 0
                    s.used[tid] = 0
                    for i in range(s.depth):
                        s.stack[tid][i] = 0
                s._pending_stack_writes.clear()
                s._do_reset_ckpt_sram()
                s._pending_squash_to.clear()
                s._pending_commits.clear()
            else:
                # Commit pending StorageManager allocations before processing
                # operations that read from checkpoint SRAM.
                # This ensures that allocations from the combinational phase
                # (e.g., push/pop) are committed to SRAM before @update_ff
                # operations (squash_to, commit) try to read them.
                s.ckpt_sram._commit_pending_allocs()

                # 2. Process buffered stack writes
                for tid, idx, val in s._pending_stack_writes:
                    s.stack[tid][idx] = val
                s._pending_stack_writes.clear()

                # 3. Process pending squash_to BEFORE committing tos/used
                #    so that _reg_ reflects the post-squash state
                for req in s._pending_squash_to:
                    s._do_squash_to(req)
                s._pending_squash_to.clear()

                # 4. Commit next-state to registered state
                #    (after squash_to so _reg_ has the restored values)
                for tid in range(s.num_threads):
                    s._reg_tos[tid] = s.tos[tid]
                    s._reg_used[tid] = s.used[tid]

                # 5. Process pending commits (release checkpoints)
                for req in s._pending_commits:
                    s._do_commit_impl(req)
                s._pending_commits.clear()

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
        ckpt_data = _ckpt_entry()
        ckpt_data["valid"] = True
        ckpt_data["tid"] = tid
        ckpt_data["tos"] = cur_tos
        ckpt_data["used"] = cur_used
        ckpt_data["pushed"] = True
        ckpt_data["poped"] = False
        ckpt_data["saved_tos_addr"] = 0

        bb_idx = s.ckpt_sram.alloc(tid, ckpt_data)

        # Buffer the stack write (committed in @update_ff)
        s._pending_stack_writes.append((tid, cur_tos, addr))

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
        ckpt_data = _ckpt_entry()
        ckpt_data["valid"] = True
        ckpt_data["tid"] = tid
        ckpt_data["tos"] = cur_tos
        ckpt_data["used"] = cur_used
        ckpt_data["pushed"] = False
        ckpt_data["poped"] = True
        ckpt_data["saved_tos_addr"] = (
            saved_addr if s.checkpoint_with_addr else 0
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
        max_pending = len(s._pending_stack_writes)
        bound = min(max_pending, s.depth)
        for i in range(bound - 1, -1, -1):
            wt, wi, wv = s._pending_stack_writes[i]
            if wt == tid and wi == index:
                return wv
        return s.stack[tid][index]

    # Squash-to (deferred — buffers for @update_ff processing)

    def _squash_to_req_method(s, req):
        """Buffer a bulk squash_to request for @update_ff.

        Spec reference: Frontend Block Spec Section 3.5.2.
        O(1) bulk squash — restores RAS tos/used from checkpoint.
        """
        if req.ras_squash_to_valid:
            s._pending_squash_to.append(req)

    def _do_squash_to(s, req):
        """Bulk squash: restore RAS state from checkpoint, invalidate from bb_idx to tail.

        Spec reference: Frontend Block Spec Section 3.5.2.
        """
        tid = req.ras_squash_to_tid
        bb_idx = req.ras_squash_to_bb_idx
        if bb_idx < 0 or bb_idx >= s.ckpt_sram.depth():
            return
        entry = s.ckpt_sram.get_by_index(bb_idx)
        if entry["valid"]:
            s.tos[tid] = entry["tos"]
            s.used[tid] = entry["used"]
        s.ckpt_sram.squash_to(tid, bb_idx)

    # Commit (deferred — buffers for @update_ff processing)

    def _commit_req_method(s, req):
        """Buffer a commit request for @update_ff."""
        if req.ras_commit_valid:
            s._pending_commits.append(req)

    def _do_commit_impl(s, req):
        """Process a commit request: release checkpoint.

        1. Release the oldest checkpoint for this thread (release_head)
        """
        tid = req.ras_commit_tid

        # Release the oldest checkpoint for this thread
        s.ckpt_sram.release_head(tid)
