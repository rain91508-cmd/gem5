#!/usr/bin/env python3
"""Run PendingVarCheckPass on the O3 model and print deduplicated violations
grouped by host component."""
import os
import sys
from collections import defaultdict

sys.path.insert(
    0, os.path.join(os.path.dirname(__file__), "src/cpu/pyo3/pymtl3")
)

from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL
from pymtl3.passes.PassGroups import DefaultPassGroup
from pymtl3.passes.sim.PendingVarCheckPass import PendingVarCheckPass

# Construct the O3 model
dut = O3CoreBareMetalTbCL(exit_addr=0x80001000)
dut.apply(DefaultPassGroup())

# Run the pass manually
violations = PendingVarCheckPass()(dut)

# Deduplicate by (kind, writer_name, reader_name, var_name)
seen = set()
unique = []
for v in violations:
    key = (v.kind, v.writer_name, v.reader_name, v.var_name)
    if key not in seen:
        seen.add(key)
        unique.append(v)

print(f"Total violations: {len(violations)}")
print(f"Unique (writer,reader,var) tuples: {len(unique)}")
print()

import inspect

from pymtl3.dsl.Connectable import CalleeIfcCL

# We need host info — re-run the pass's collection logic to get it.
# Reuse the pass internals by re-collecting.
from pymtl3.passes.sim.PendingVarCheckPass import (
    PendingVarCheckPass,
    _PendingVarVisitor,
)

# Collect host for each block and callee
all_uponce = dut.get_all_update_once()
blk_host = {}
for blk in all_uponce:
    try:
        name = blk.__name__
    except Exception:
        name = repr(blk)
    try:
        host = dut.get_update_block_host_component(blk)
    except Exception:
        host = None
    blk_host[blk] = host

all_callees = dut.get_all_object_filter(lambda x: isinstance(x, CalleeIfcCL))
callee_host = {}
callee_name = {}
for callee in all_callees:
    try:
        port = callee.method
        if port is None:
            continue
        method = getattr(port, "raw_method", None)
        if method is None:
            method = port.method
        if method is None:
            continue
        try:
            host = callee.get_parent_object()
        except Exception:
            host = None
        name = getattr(callee._dsl, "my_name", None) or getattr(
            method, "__name__", str(method)
        )
        callee_host[method] = host
        callee_name[method] = name
    except Exception:
        continue

# Also need block name -> host mapping by name
blk_name_to_host = {}
for blk, host in blk_host.items():
    try:
        n = blk.__name__
    except Exception:
        n = repr(blk)
    hname = type(host).__name__ if host is not None else "??"
    blk_name_to_host[n] = hname

# Callee name -> host name (may have multiple methods with same name in
# different hosts, so store as a set)
callee_name_to_hosts = defaultdict(set)
for method, host in callee_host.items():
    n = callee_name.get(method, "??")
    hname = type(host).__name__ if host is not None else "??"
    callee_name_to_hosts[n].add(hname)


def host_for(name):
    """Return host class name(s) for a writer/reader name."""
    if name in blk_name_to_host:
        return blk_name_to_host[name]
    if name in callee_name_to_hosts:
        hs = callee_name_to_hosts[name]
        if len(hs) == 1:
            return next(iter(hs))
        return "{" + ",".join(sorted(hs)) + "}"
    return "?"


# Group by host of the writer (primary location to add constraint)
by_host = defaultdict(list)
for v in unique:
    whost = host_for(v.writer_name)
    rhost = host_for(v.reader_name)
    by_host[whost].append((v, rhost))

# Print grouped by host
for whost in sorted(by_host):
    vs = by_host[whost]
    print(f"========== Host: {whost} ({len(vs)} violations) ==========")
    # Sub-group by kind
    by_kind = defaultdict(list)
    for v, rh in vs:
        by_kind[v.kind].append((v, rh))
    for kind in sorted(by_kind):
        kvs = by_kind[kind]
        print(f"  --- {kind} ({len(kvs)}) ---")
        for v, rh in kvs:
            print(
                f"    {v.writer_name} -> {v.reader_name}  (var: {v.var_name})  [reader host: {rh}]"
            )
            if v.suggestion:
                print(f"      {v.suggestion}")
        print()
    print()
