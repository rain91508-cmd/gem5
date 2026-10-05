"""Record WHICH intra-cycle schedule a run used (#57/#67).

Why this exists: `PYO3_SCHED_MODE=nondet` deliberately leaves pymtl3's
deterministic base order unset so the run takes the set/dict-iteration path --
that is the point, it reaches the order family a permuted-pinned sweep provably
cannot (13 perm seeds gave one cycle family on rv64ui-p-add; the unpinned order
gave a second, 24% faster, in ~1 of 10 processes). But a shard that explores an
order it cannot name can raise an alarm with no follow-up: the row says "this
test failed", and nothing says what ran. This module gives every row its
schedule identity, so a nondet failure is at least comparable against a pinned
pass of the same test, and a repeat draw can be recognised as the same order.

Set SCHED_ORDER_RECORD=1 in the environment; the callers emit

    SCHED_ORDER hash=<12 hex> nblk=<n> mode=<pinned|nondet>

which the batch drivers fold into their one-line-per-test result.

The hash covers the ORDER, not the blocks: it is the sha1 of the newline-joined
host-qualified names in schedule order, so any reordering changes it. Generated
SCC wrappers are included via their own __name__, which pymtl3 sets to
"SCC<n>__member,member,..." -- that is where the interesting freedom lives,
because unconstrained @update_once blocks are FUSED into those wrappers and a
host-qualified top-level dump would show the same list for two different runs.
"""

import hashlib
import os


def order_signature(dut):
    """(hash, nblocks) for the schedule `dut` is about to run under."""
    hostmap = {}
    for comp in dut._dsl.all_components:
        for blk in getattr(comp._dsl, "upblks", set()):
            hostmap[blk] = comp
        for blk in getattr(comp._dsl, "update_ff", set()):
            hostmap[blk] = comp
    names = []
    for blk in dut._sched.update_schedule:
        host = hostmap.get(blk, dut)
        try:
            full = host._dsl.full_name
        except AttributeError:
            full = getattr(host, "_name", repr(host))
        names.append(f"{full}::{getattr(blk, '__name__', None) or repr(blk)}")
    digest = hashlib.sha1("\n".join(names).encode()).hexdigest()[:12]
    return digest, len(names), names


def maybe_record(dut, stream=None):
    """Emit the SCHED_ORDER line when SCHED_ORDER_RECORD=1. Never raises."""
    if os.environ.get("SCHED_ORDER_RECORD") != "1":
        return None
    try:
        digest, nblk, _ = order_signature(dut)
    except Exception as exc:  # a diagnostic must never break the run it records
        digest, nblk = f"ERR:{type(exc).__name__}", -1
    mode = (
        "pinned"
        if os.environ.get("PYMTL3_DETERMINISTIC_SCHED")
        else "nondet"
    )
    line = f"SCHED_ORDER hash={digest} nblk={nblk} mode={mode}"
    print(line, file=stream) if stream else print(line)
    return digest
