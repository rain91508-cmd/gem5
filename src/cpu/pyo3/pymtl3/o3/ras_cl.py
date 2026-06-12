"""RASCL — Return Address Stack (CL implementation).

Spec reference: Frontend Block Spec v2.0, BPredUnit Section 3.8.4

Circular stack tracking call/return pairs with checkpoint-based
speculative update and rollback support.

Checkpoint storage uses StorageManager (storage_manager_cl.py) for
unified linked-list SRAM management.
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.bpu_ras_ifc import (
    RASCommitReq,
    RASPopReq,
    RASPopResp,
    RASPushReq,
    RASPushResp,
    RASSquashReq,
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
        s.tos = [0] * num_threads
        s.used = [0] * num_threads

        # Checkpoint SRAM (unified StorageManager)
        s.ckpt_sram = StorageManager(
            depth=hist_depth,
            num_threads=num_threads,
            entry_factory=_ckpt_entry,
        )

        # Deferred request buffers for @update_ff processing
        s._squash_buf = []
        s._commit_buf = []

        # --- Interface ports ---
        s.push_req = CalleeIfcCL(method=s._do_push, Type=RASPushReq)
        s.pop_req = CalleeIfcCL(method=s._do_pop, Type=RASPopReq)
        s.squash_req = CalleeIfcCL(method=s._do_squash, Type=RASSquashReq)
        s.commit_req = CalleeIfcCL(method=s._do_commit, Type=RASCommitReq)

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid."""
        return s.ckpt_sram.count[tid]

    # ------------------------------------------------------------------
    # Push (combinational — @update_once semantics)
    # ------------------------------------------------------------------

    def _do_push(s, req):
        """Push a return address onto the RAS.

        1. Allocate checkpoint at ckpt_tail: save PRE-push tos, used, pushed=True
        2. Push return address: stack[tos] = addr, tos = (tos+1)%depth, used++
        3. Return RASPushResp with hist_idx
        """
        tid = req.ras_push_tid
        addr = req.ras_push_return_addr

        # Save PRE-push state in checkpoint
        ckpt_data = _ckpt_entry()
        ckpt_data["valid"] = True
        ckpt_data["tid"] = tid
        ckpt_data["tos"] = s.tos[tid]
        ckpt_data["used"] = s.used[tid]
        ckpt_data["pushed"] = True
        ckpt_data["poped"] = False
        ckpt_data["saved_tos_addr"] = 0

        hist_idx = s.ckpt_sram.alloc(tid, ckpt_data)

        # Push the address
        s.stack[tid][s.tos[tid]] = addr
        s.tos[tid] = (s.tos[tid] + 1) % s.depth
        s.used[tid] += 1

        return RASPushResp(ras_push_hist_idx=hist_idx)

    # ------------------------------------------------------------------
    # Pop (combinational — @update_once semantics)
    # ------------------------------------------------------------------

    def _do_pop(s, req):
        """Pop the top entry from the RAS.

        1. If empty, return empty=True
        2. Allocate checkpoint: save PRE-pop tos, used, poped=True, saved_tos_addr
        3. Pop: tos = (tos-1)%depth, used--, target = stack[tos]
        4. Return RASPopResp with target, empty, hist_idx
        """
        tid = req.ras_pop_tid

        if s.used[tid] == 0:
            return RASPopResp(
                ras_pop_target=0, ras_pop_empty=True, ras_pop_hist_idx=0
            )

        # Save PRE-pop state in checkpoint
        pre_tos = s.tos[tid]
        pre_used = s.used[tid]
        # The address at the current TOS-1 is what we're about to pop
        pop_idx = (s.tos[tid] - 1) % s.depth
        saved_addr = s.stack[tid][pop_idx]

        ckpt_data = _ckpt_entry()
        ckpt_data["valid"] = True
        ckpt_data["tid"] = tid
        ckpt_data["tos"] = pre_tos
        ckpt_data["used"] = pre_used
        ckpt_data["pushed"] = False
        ckpt_data["poped"] = True
        ckpt_data["saved_tos_addr"] = (
            saved_addr if s.checkpoint_with_addr else 0
        )

        hist_idx = s.ckpt_sram.alloc(tid, ckpt_data)

        # Pop: decrement tos, decrement used, read target
        s.tos[tid] = pop_idx
        s.used[tid] -= 1
        target = s.stack[tid][pop_idx]

        return RASPopResp(
            ras_pop_target=target,
            ras_pop_empty=False,
            ras_pop_hist_idx=hist_idx,
        )

    # ------------------------------------------------------------------
    # Squash (deferred — buffers for @update_ff processing)
    # ------------------------------------------------------------------

    def _do_squash(s, req):
        """Buffer a squash request for @update_ff processing."""
        s._squash_buf.append(req)

    def _process_squash(s, req):
        """Process a squash request: restore RAS state from checkpoint.

        1. Restore tos[tid] and used[tid] from checkpoint (PRE-operation state)
        2. If checkpoint_with_addr and poped: restore stack[(tos-1)%depth]
           from saved_tos_addr
        3. Invalidate this checkpoint and all subsequent ones
        4. Set ckpt_tail = hist_idx, decrement ckpt_count by invalidated count
        """
        hist_idx = req.ras_squash_hist_idx
        tid = req.ras_squash_tid

        ckpt = s.ckpt_sram.get_by_index(hist_idx)
        if not ckpt["valid"]:
            return

        # Restore PRE-operation state
        s.tos[tid] = ckpt["tos"]
        s.used[tid] = ckpt["used"]

        # If this was a pop checkpoint with address, restore the address
        if s.checkpoint_with_addr and ckpt["poped"]:
            restore_idx = (s.tos[tid] - 1) % s.depth
            s.stack[tid][restore_idx] = ckpt["saved_tos_addr"]

        # Invalidate this checkpoint and all subsequent ones (from hist_idx to ckpt_tail)
        s.ckpt_sram.squash_to(tid, hist_idx)

    def _do_squash_to(s, hist_idx):
        """Bulk squash: restore RAS state from checkpoint, invalidate from hist_idx to tail.

        Spec reference: Frontend Block Spec v2.0 Section 3.5.2.
        O(1) for prediction restart — read checkpoint, restore tos/used,
        update tail pointer.
        """
        if hist_idx < 0 or hist_idx >= s.ckpt_sram.depth:
            return
        # Read checkpoint and restore RAS state
        ckpt = s.ckpt_sram.get_by_index(hist_idx)
        if ckpt["valid"]:
            tid = ckpt["tid"]
            s.tos[tid] = ckpt["tos"]
            s.used[tid] = ckpt["used"]
            # If this was a pop checkpoint with address, restore the address
            if s.checkpoint_with_addr and ckpt["poped"]:
                restore_idx = (s.tos[tid] - 1) % s.depth
                s.stack[tid][restore_idx] = ckpt["saved_tos_addr"]
            # Invalidate all entries from hist_idx to tail
            s.ckpt_sram.squash_to(tid, hist_idx)

    # ------------------------------------------------------------------
    # Commit (deferred — buffers for @update_ff processing)
    # ------------------------------------------------------------------

    def _do_commit(s, req):
        """Buffer a commit request for @update_ff processing."""
        s._commit_buf.append(req)

    def _process_commit(s, req):
        """Process a commit request: release checkpoint.

        1. Release the oldest checkpoint for this thread (release_head)
        """
        tid = req.ras_commit_tid

        # Release the oldest checkpoint for this thread
        s.ckpt_sram.release_head(tid)
