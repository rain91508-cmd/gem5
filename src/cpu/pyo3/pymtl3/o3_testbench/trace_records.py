"""Canonical transaction-trace records (R-8b/4e, runable2 SS3).

One canonical form for the O3CoreCL boundary transaction trace,
shared by the Python testbench's sink and the compiled-core driver:
a record is (cycle, port, payload) with the payload flattened to a
list of ints in dataclass declaration order, recursively (nested
dataclasses inline, Optional as the inner words plus a trailing
present word, bool as 0/1).  The digest is sha256 over the canonical
serialization, one record per line; the differ reports the first
divergent record.  The final memory image folds into the same
stream: present pages in sorted address order as (page_addr,
page_bytes) records.

The flattening order is the dataclass declaration order, which is
also the translator's _flatten_arg order.  Both hosts record the
same Python objects through this one module (the Python TB directly,
the driver via the services objects it passes and receives), so the
canonical form needs only to be this module's single definition:
an absent Optional (None) is one 0 word, a present value flattens
as its own words.
"""

import dataclasses
import hashlib


def flatten(value, out):
    """Append the canonical int words for `value` to `out`."""
    if value is None:
        out.append(0)
        return out
    if isinstance(value, bool):
        out.append(1 if value else 0)
        return out
    if isinstance(value, int):
        out.append(value)
        return out
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        for f in dataclasses.fields(value):
            flatten(getattr(value, f.name), out)
        return out
    if isinstance(value, (list, tuple)):
        for item in value:
            flatten(item, out)
        return out
    if isinstance(value, (bytes, bytearray)):
        out.extend(bytes(value))
        return out
    raise TypeError(f"trace_records: cannot flatten {type(value)!r}")


def record(cycle, port, args):
    """Build one canonical record tuple (cycle, port, words)."""
    words = []
    for a in args:
        flatten(a, words)
    return (cycle, port, tuple(words))


def serialize(rec):
    cycle, port, words = rec
    return f"{cycle} {port} " + ",".join(str(w) for w in words) + "\n"


def digest(records):
    h = hashlib.sha256()
    for rec in records:
        h.update(serialize(rec).encode())
    return h.hexdigest()


def multiset_digest(records):
    """Per-cycle multiset digest (R-9 bar trace field, as ruled
    2026-12-13): records are grouped by cycle, the serialized
    records within each cycle are sorted, and the digest folds
    the cycles in ascending order.  Within-cycle emission order
    carries no semantics and is not compared; the final cycle
    count must be identical, and a cycle-count mismatch is by
    definition a true data-dependency scheduling mismatch
    between the two models."""
    by_cycle = {}
    for rec in records:
        by_cycle.setdefault(rec[0], []).append(serialize(rec))
    h = hashlib.sha256()
    for cycle in sorted(by_cycle):
        for line in sorted(by_cycle[cycle]):
            h.update(line.encode())
    return h.hexdigest()


def per_cycle_multiset_compare(a, b):
    """Compare two record lists under the ruled R-9 trace
    semantics.  Returns a dict: equal (bool), cycles_compared,
    mismatched_cycles (count), first_mismatch (None or
    (cycle, only_in_a, only_in_b) with serialized records)."""
    def group(records):
        g = {}
        for rec in records:
            g.setdefault(rec[0], []).append(serialize(rec))
        return g

    ga, gb = group(a), group(b)
    cycles = sorted(set(ga) | set(gb))
    mismatched = []
    first = None
    for cycle in cycles:
        la = sorted(ga.get(cycle, []))
        lb = sorted(gb.get(cycle, []))
        if la != lb:
            mismatched.append(cycle)
            if first is None:
                only_a = [x for x in la if x not in lb]
                only_b = [x for x in lb if x not in la]
                first = (cycle, only_a, only_b)
    return {
        "equal": not mismatched,
        "cycles_compared": len(cycles),
        "mismatched_cycles": len(mismatched),
        "first_mismatch": first,
    }


def memory_image_digest(pages):
    """Digest of the final memory image: present pages in sorted
    address order, (page_addr, page_bytes) into the same stream.
    `pages` maps page_number -> bytes-like page content."""
    h = hashlib.sha256()
    for page_num in sorted(pages):
        h.update(f"page {page_num << 12} ".encode())
        h.update(bytes(pages[page_num]))
        h.update(b"\n")
    return h.hexdigest()


def first_divergence(a, b):
    """First index where two record lists differ, or None."""
    for i, (ra, rb) in enumerate(zip(a, b)):
        if ra != rb:
            return i, ra, rb
    if len(a) != len(b):
        i = min(len(a), len(b))
        return i, (a[i] if i < len(a) else None), (
            b[i] if i < len(b) else None)
    return None
