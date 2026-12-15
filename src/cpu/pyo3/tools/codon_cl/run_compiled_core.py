#!/usr/bin/env python3
"""Compiled-core driver (R-8b/4d) + Python-core trace runner (R-9).

Runs a bare-metal ELF on O3CoreCL with the SAME BareMetalServices
agents (o3_testbench/bare_metal_services.py) in two hosts:

  --engine-dir DIR   the Codon-compiled core (engine.so + fields.json
                     from gen_engine.py): services plug into the
                     generated host-callback setters (requests in),
                     the generated response exports (responses out),
                     and the manifest backdoor exports (the trap
                     handler's CSR source).
  --python           the Python core in its testbench: the identical
                     services object, plugged into the Python ports.

Both modes drive the suite-default configuration (exit_addr
0x80001000, one thread, zero latencies) and the worker's loop
discipline (halted checked before each tick; cycles = ticks
executed; PASS iff exit_code == 1).  With --trace-out, the
transaction trace (trace_records.py canonical form) is written and
its digest printed, together with the final memory-image digest --
the R-9 comparison surface.  The backdoor participates only as the
CSR source; it is not part of the comparison.
"""

import argparse
import ctypes
import importlib
import json
import os
import struct
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_GEM5_PYO3 = os.path.abspath(os.path.join(_HERE, "..", ".."))
PYMTL3_DIR = os.path.join(_GEM5_PYO3, "pymtl3")
for p in (PYMTL3_DIR, os.path.join(PYMTL3_DIR, "pyisa"),
          os.path.join(PYMTL3_DIR, "pyisa", "out")):
    if p not in sys.path:
        sys.path.insert(0, p)
os.environ.setdefault("PYMTL3_DETERMINISTIC_SCHED", "1")

from o3_testbench.bare_metal_services import BareMetalServices  # noqa: E402
from o3_testbench.trace_records import (  # noqa: E402
    digest as trace_digest,
    memory_image_digest,
    multiset_digest as trace_multiset_digest,
    record,
)

EXIT_ADDR = 0x80001000
MAX_CYCLES_DEFAULT = 20000
W = ctypes.c_int64


# ----------------------------------------------------------------------
# Layout machinery (fields.json host_callbacks trees)
# ----------------------------------------------------------------------

def _load_class(module, qualname):
    obj = importlib.import_module(module)
    for part in qualname.split("."):
        obj = getattr(obj, part)
    return obj


def word_count(lay):
    k = lay["k"]
    if k in ("int", "bool", "float", "str"):
        return 1
    if k == "wide":
        return (lay["n"] + 63) // 64
    if k == "dc":
        return sum(word_count(fl) for _, fl in lay["fields"])
    if k == "opt":
        return word_count(lay["inner"]) + 1
    if k == "tuple":
        return sum(word_count(el) for el in lay["elems"])
    raise ValueError(f"layout kind {k!r}")


def flatten_layout(lay, value, out):
    k = lay["k"]
    if k == "int":
        out.append(int(value))
    elif k == "bool":
        out.append(1 if value else 0)
    elif k == "float":
        out.append(struct.unpack("<q", struct.pack("<d", value))[0])
    elif k == "str":
        raise ValueError("str leaf: no closed intern table in driver")
    elif k == "dc":
        for fname, fl in lay["fields"]:
            flatten_layout(fl, getattr(value, fname), out)
    elif k == "opt":
        if value is None:
            out.extend([0] * word_count(lay["inner"]))
            out.append(0)
        else:
            flatten_layout(lay["inner"], value, out)
            out.append(1)
    elif k == "tuple":
        for el, v in zip(lay["elems"], value):
            flatten_layout(el, v, out)
    elif k == "wide":
        n = lay["n"]
        v = int(value) & ((1 << n) - 1)
        for i in range((n + 63) // 64):
            out.append((v >> (64 * i)) & ((1 << 64) - 1))
    else:
        raise ValueError(f"layout kind {k!r}")
    return out


def parse_layout(lay, words, i):
    k = lay["k"]
    if k == "int":
        return words[i], i + 1
    if k == "bool":
        return words[i] != 0, i + 1
    if k == "float":
        return struct.unpack("<d", struct.pack("<q", words[i]))[0], i + 1
    if k == "str":
        raise ValueError("str leaf: no closed intern table in driver")
    if k == "dc":
        cls = _load_class(lay["module"], lay["qualname"])
        vals = {}
        for fname, fl in lay["fields"]:
            vals[fname], i = parse_layout(fl, words, i)
        return cls(**vals), i
    if k == "opt":
        v, i = parse_layout(lay["inner"], words, i)
        present = words[i] != 0
        return (v if present else None), i + 1
    if k == "tuple":
        vals = []
        for el in lay["elems"]:
            v, i = parse_layout(el, words, i)
            vals.append(v)
        return tuple(vals), i
    if k == "wide":
        n = lay["n"]
        v = 0
        for j in range((n + 63) // 64):
            v |= (words[i + j] & ((1 << 64) - 1)) << (64 * j)
        i += (n + 63) // 64
        if v >= (1 << (n - 1)):
            v -= 1 << n
        return v, i
    raise ValueError(f"layout kind {k!r}")


def layout_of_type(t):
    import dataclasses
    import typing

    if t is int:
        return {"k": "int"}
    if t is bool:
        return {"k": "bool"}
    if t is float:
        return {"k": "float"}
    if t is str:
        return {"k": "str"}
    from o3.interfaces.types import DeclaredInt
    if isinstance(t, DeclaredInt):
        # Route M declared width: the annotation marker
        # carries the width the model declared; the value
        # crosses as ceil(N/64) limbs (the "wide" kind).
        return {"k": "wide", "n": t.n}
    origin = typing.get_origin(t)
    if origin is typing.Union:
        args = [a for a in typing.get_args(t) if a is not type(None)]
        if len(args) == 1:
            return {"k": "opt", "inner": layout_of_type(args[0])}
        raise ValueError(f"union layout {t!r}")
    if origin is tuple:
        return {"k": "tuple",
                "elems": [layout_of_type(a)
                          for a in typing.get_args(t)]}
    if dataclasses.is_dataclass(t):
        return layout_of_dataclass(t)
    raise ValueError(f"layout for {t!r}")


def layout_of_dataclass(cls):
    """A layout tree for a response dataclass from its type hints
    (declaration order) -- the same shapes gen_engine emits for
    host-callback ports."""
    import dataclasses
    import typing

    hints = typing.get_type_hints(cls)
    return {
        "k": "dc",
        "name": cls.__name__,
        "module": cls.__module__,
        "qualname": cls.__qualname__,
        "fields": [[f.name, layout_of_type(hints[f.name])]
                   for f in dataclasses.fields(cls)],
    }


# ----------------------------------------------------------------------
# Response layouts (built from the interface dataclasses)
# ----------------------------------------------------------------------

def _resp_layouts():
    from o3.interfaces.fetch_icache_ifc import ICacheToFetchResp
    from o3.interfaces.lsq_dcache_ifc import (
        LoadDCacheResp,
        StoreDCacheResp,
        VAProbeResp,
    )
    from o3.interfaces.types import FaultInfo

    return {
        "icache_resp": layout_of_dataclass(ICacheToFetchResp),
        "lsq_dcache_load_resp": layout_of_dataclass(LoadDCacheResp),
        "lsq_dcache_store_resp": layout_of_dataclass(StoreDCacheResp),
        "dcache_va_probe_resp": layout_of_dataclass(VAProbeResp),
    }, layout_of_dataclass(FaultInfo)


RESP_LAYOUTS, FAULT_LAYOUT = _resp_layouts()
# dtlb_resp's positional arguments: (tag, paddr, fault, miss, epoch,
# hint) -- the generated export's own order.
DTLB_RESP_LAYOUTS = [{"k": "int"}, {"k": "int"}, FAULT_LAYOUT,
                     {"k": "bool"}, {"k": "int"}, {"k": "int"}]


# ----------------------------------------------------------------------
# Host callbacks (requests in)
# ----------------------------------------------------------------------

CB_TYPE_CACHE = {}


def _cb_type(nargs):
    if nargs not in CB_TYPE_CACHE:
        CB_TYPE_CACHE[nargs] = ctypes.CFUNCTYPE(
            None, *([W] * nargs), ctypes.POINTER(W))
    return CB_TYPE_CACHE[nargs]


RDY_TYPE = ctypes.CFUNCTYPE(None, ctypes.POINTER(W))


def _make_callback(entry, handler, pre=None):
    layouts = list(entry["args"]) + [
        lay for _, lay in entry["kw_args"]]
    ret_lay = entry.get("ret")
    ret_words = word_count(ret_lay) if ret_lay is not None else 0
    nargs = sum(word_count(l) for l in layouts)

    def cb(*a):
        if pre is not None:
            pre()
        words = list(a[:-1])
        out = a[-1]
        vals = []
        i = 0
        for lay in layouts:
            v, i = parse_layout(lay, words, i)
            vals.append(v)
        result = handler(*vals)
        if ret_lay is not None:
            if result is None:
                # The Python handler's None has no value form
                # across the ABI; the zero words are the encoding
                # (icache_req is the measured case: FetchCL calls
                # it in statement position and discards the value,
                # exactly as it discards Python's None).
                flat = [0] * ret_words
            else:
                flat = flatten_layout(ret_lay, result, [])
            for j in range(ret_words):
                out[j] = flat[j] if j < len(flat) else 0

    return _cb_type(nargs)(cb)


def _make_rdy_callback(fn, pre=None):
    def cb(out):
        if pre is not None:
            pre()
        out[0] = 1 if fn() else 0

    return RDY_TYPE(cb)


def _true_rdy(sv):
    return lambda: True


# The driver's binding set is EXACTLY the testbench's wire_handlers
# set; ports the TB leaves unbound stay unbound here (their
# placeholders raise, as in Python).
BINDINGS = {
    "cpu_trap": lambda sv: sv.cpu_trap,
    "wb_fault": lambda sv: sv.wb_fault,
    "lsq_dtlb_req": lambda sv: sv.dtlb_req,
    "icache_req": lambda sv: sv.icache_req,
    "lsq_dcache_load_pa_req": lambda sv: sv.dcache_load_pa,
    "lsq_dcache_store_pa_req": lambda sv: sv.dcache_store_pa,
    "lsq_dcache_va_probe_req": lambda sv: sv.va_probe_req,
    "lsq_dcache_va_probe_pa": lambda sv: sv.va_probe_pa,
    "lsq_dcache_va_probe_cancel": lambda sv: sv.va_probe_cancel,
}
RDY_BINDINGS = {
    "icache_req": lambda sv: sv.icache_req_rdy,
}


# ----------------------------------------------------------------------
# Response delivery (responses out) through the generated exports
# ----------------------------------------------------------------------

def _bind_export(eng, name, nargs, restype):
    fn = getattr(eng, name)
    fn.argtypes = [W] * nargs
    fn.restype = restype
    return fn


def _make_deliver(eng, h):
    f_icache = _bind_export(
        eng, "eng_icache_resp",
        1 + word_count(RESP_LAYOUTS["icache_resp"]), None)
    f_icache_rdy = _bind_export(eng, "eng_icache_resp_rdy", 1, W)
    f_load = _bind_export(
        eng, "eng_lsq_dcache_load_resp",
        1 + word_count(RESP_LAYOUTS["lsq_dcache_load_resp"]), None)
    f_load_rdy = _bind_export(eng, "eng_lsq_dcache_load_resp_rdy", 1, W)
    f_store = _bind_export(
        eng, "eng_lsq_dcache_store_resp",
        1 + word_count(RESP_LAYOUTS["lsq_dcache_store_resp"]), None)
    f_dtlb = _bind_export(
        eng, "eng_dtlb_resp",
        1 + sum(word_count(l) for l in DTLB_RESP_LAYOUTS), None)
    f_probe = _bind_export(
        eng, "eng_dcache_va_probe_resp",
        1 + word_count(RESP_LAYOUTS["dcache_va_probe_resp"]), None)
    # interrupt_in takes (h, count, elem0..elem{cap-1}); the suite
    # configuration has one thread (cap 1 in the generated export).
    f_int = _bind_export(eng, "eng_interrupt_in", 3, None)

    def deliver(name, args):
        if name == "icache_resp":
            if not f_icache_rdy(h):
                return False
            f_icache(h, *flatten_layout(RESP_LAYOUTS["icache_resp"],
                                        args[0], []))
            return True
        if name == "lsq_dcache_load_resp":
            if not f_load_rdy(h):
                return False
            f_load(h, *flatten_layout(
                RESP_LAYOUTS["lsq_dcache_load_resp"], args[0], []))
            return True
        if name == "lsq_dcache_store_resp":
            f_store(h, *flatten_layout(
                RESP_LAYOUTS["lsq_dcache_store_resp"], args[0], []))
            return True
        if name == "dtlb_resp":
            words = []
            for lay, v in zip(DTLB_RESP_LAYOUTS, args):
                flatten_layout(lay, v, words)
            f_dtlb(h, *words)
            return True
        if name == "dcache_va_probe_resp":
            f_probe(h, *flatten_layout(
                RESP_LAYOUTS["dcache_va_probe_resp"], args[0], []))
            return True
        if name == "interrupt_in":
            f_int(h, len(args[0]), *[1 if b else 0 for b in args[0]])
            return True
        raise KeyError(name)

    def rdy(name):
        if name == "icache_resp":
            return bool(f_icache_rdy(h))
        if name == "lsq_dcache_load_resp":
            return bool(f_load_rdy(h))
        return True

    return deliver, rdy


# ----------------------------------------------------------------------
# Runners
# ----------------------------------------------------------------------

class _FileSink(list):
    """A trace sink that also streams each record to its file on
    append, so a run that dies inside the engine (a Codon
    assertion aborts the process) still leaves the trace up to
    the failure point."""

    def __init__(self, path):
        super().__init__()
        self._f = open(path, "w")

    def append(self, rec):
        super().append(rec)
        from o3_testbench.trace_records import serialize

        self._f.write(serialize(rec))
        self._f.flush()


def _finish(sv, cycles, trace_out):
    if sv.trace_sink is not None:
        sv.trace_sink.append(record(cycles, "EXIT", (sv.exit_code,)))
    result = {
        "cycles": cycles,
        "exit_code": sv.exit_code,
        "verdict": "PASS" if sv.exit_code == 1 else "FAIL",
        "mem_digest": memory_image_digest(sv.pages),
    }
    if sv.trace_sink is not None:
        # trace_digest (exact sequence) is reported as a
        # diagnostic; the R-9 bar's trace field is the ruled
        # per-cycle multiset form (trace_multiset_digest) with
        # the final cycle count required identical.
        result["trace_digest"] = trace_digest(sv.trace_sink)
        result["trace_multiset_digest"] = trace_multiset_digest(
            sv.trace_sink)
        result["trace_records"] = len(sv.trace_sink)
        if trace_out and type(sv.trace_sink) is list:
            from o3_testbench.trace_records import serialize

            with open(trace_out, "w") as f:
                for rec in sv.trace_sink:
                    f.write(serialize(rec))
    return result


def _new_services():
    from o3.params import O3Params as P

    return BareMetalServices(
        exit_addr=EXIT_ADDR,
        max_threads=1,
        mem_latency=0,
        tlb_latency=0,
        max_cycles=MAX_CYCLES_DEFAULT,
        dtlb_ports=P.DTLBPorts,
    )


def _run_compiled(engine_dir, elf, max_cycles, trace_out):
    from o3_testbench.o3_core_bare_metal_tb_cl import read_elf_entry

    meta = json.load(open(os.path.join(engine_dir, "fields.json")))
    # The engine carries a DT_NEEDED for libstatic_isa.so (the
    # translator's extern seam) with no rpath for it; glibc fixes
    # the search path at process start, so re-exec once with
    # LD_LIBRARY_PATH pointing at the pyisa output directory.
    isa_dir = os.path.join(PYMTL3_DIR, "pyisa", "out", "riscv")
    ld = os.environ.get("LD_LIBRARY_PATH", "")
    if isa_dir not in ld.split(":") and \
            not os.environ.get("_R8_REEXEC"):
        os.environ["LD_LIBRARY_PATH"] = (
            isa_dir + (":" + ld if ld else ""))
        os.environ["_R8_REEXEC"] = "1"
        os.execvpe(sys.executable,
                   [sys.executable] + sys.argv,
                   os.environ)
    eng = ctypes.CDLL(os.path.join(engine_dir, "engine.so"))
    _bind_export(eng, "eng_create", 0, W)
    _bind_export(eng, "eng_reset", 1, None)
    # T2 (split tick): the driver ticks through the two
    # half-tick exports, never the monolithic eng_tick --
    # the agent phase has to run at the seam between
    # them (see the phase block below).
    f_tick_ff = _bind_export(eng, "eng_tick_ff", 1, None)
    f_tick_update = _bind_export(eng, "eng_tick_update", 1, None)
    h = eng.eng_create()
    # The suite configuration is the generation-time cfg: the
    # translator folds _cfg_* field assignments in the _init_state
    # replay to the elaborated (generation-time) values, so
    # eng_configure cannot move them -- the engine must be
    # generated with the suite entry baked (gen_engine --param
    # cfg.initial_pc=<entry>, the run_builds PARAMS mechanism).
    # Verify the baked entry against this ELF and fail loudly on
    # a mismatch rather than running at PC 0.
    entry_pc = read_elf_entry(elf)
    import re

    m = re.search(r"initial_pc=(\d+)", meta["params"].get("cfg", ""))
    baked_pc = int(m.group(1)) if m else 0
    assert baked_pc == entry_pc, (
        f"engine baked initial_pc={baked_pc:#x} != ELF entry "
        f"{entry_pc:#x}: regenerate with --param "
        f"cfg.initial_pc={entry_pc}")
    eng.eng_reset(h)

    sv = _new_services()
    deliver, rdy = _make_deliver(eng, h)
    sv.deliver = deliver
    sv.rdy = rdy
    # The trap handler's CSR source is the manifest backdoor.
    # Dict elimination F1 (Route D): _state_csr is now a list of
    # CSRState records, so the backdoor is the record-leaf ADDRESS
    # form (one eng_addr_* export per leaf in the manifest entry).
    # csr_source(tid, key) reproduces the dict key form's
    # (present, value) pair for the trap handler's six regulated
    # keys: the value is read through the key's leaf address, and
    # presence is the key's slot bit in the present_lo/present_hi
    # leaves (slot indices per csr_file_cl.CSR_STORAGE_KEYS).  An
    # unregulated key raises KeyError — extending the set is by
    # reviewed manifest entry, never by driver default.
    bd = meta["backdoor"][0]
    _bd_addr = {
        leaf: _bind_export(eng, sym, 2, W)
        for leaf, sym in bd["symbols"].items()
    }

    def _bd_leaf(tid, leaf):
        return ctypes.c_int64.from_address(
            _bd_addr[leaf](h, tid)).value

    _CSR_SOURCE_KEYS = {
        0x80000001: ("prv", 89),  # MISCREG_PRV_KEY
        0x302: ("medeleg", 3),
        0x105: ("stvec", 18),
        0x142: ("scause", 22),
        0x305: ("mtvec", 6),
        0x342: ("mcause", 13),
    }

    def csr_source(tid, key):
        leaf, slot = _CSR_SOURCE_KEYS[key]
        if slot < 64:
            present = (_bd_leaf(tid, "present_lo") >> slot) & 1
        else:
            present = (_bd_leaf(tid, "present_hi") >> (slot - 64)) & 1
        return (present == 1, _bd_leaf(tid, leaf))

    sv.csr_source = csr_source
    if trace_out:
        sv.trace_sink = _FileSink(trace_out)

    # --- Agent-phase scheduling (T2: split tick) ----------------
    # In the Python testbench the TB agent blocks sit at the START
    # of the tick's update schedule (positions 3-7 of 98, before
    # every core block), and the core's ff phase -- which consumes
    # delivered responses (PerThreadFetchCL.up_per_thread_fetch is
    # an update_ff block) -- closes the previous tick.  The agent
    # position therefore has to satisfy, jointly: after the
    # previous tick's ff closure; before every update block of
    # the current tick; NOT before the current tick's ff phase
    # (an ff-consumed response delivered there is consumed a
    # phase too early -- measured at R-8b: the cycle-0 icache
    # response's buffer slot is reused at cycle 2, where Python
    # reuses it at cycle 3); all five processes at that one
    # position, in TB order; and exactly once per cycle,
    # unconditionally.
    #
    # The R-8b driver approximated that position inside the
    # monolithic eng_tick: the phase ran lazily at the first
    # host interaction of each tick, with an end-of-tick
    # fallback for interaction-free ticks.  The approximation
    # is what diverged at cycle 2133 of rv64ui-p-add
    # (cycle2133_pricing): a wait-only tick gets zero phase
    # runs between its ff transitions and then two, and the
    # VA probe's stateful slot machine -- serviced a slot-step
    # early, before its PA exists -- fires hit=False twice;
    # the core faithfully retries the probe (+15 trace
    # records, +3 cycles).  No callback-triggered position
    # can guarantee the consumed-cycle requirement (the
    # response must be delivered before the consuming block
    # of its firing cycle), so the tick is split at the seam
    # instead: eng_tick_ff runs the SCHED_FF + SCHED_FLIP
    # loops, the phase runs here, eng_tick_update runs
    # SCHED_UPDATE.  Callbacks carry no pre-hook and there
    # is no fallback: the phase's position is structural,
    # not triggered.
    def run_phase():
        sv.process_dcache()
        sv.process_icache()
        sv.process_interrupt()
        sv.process_tlb()
        sv.process_va_probe()

    keepalive = []
    for entry in meta["host_callbacks"]:
        key = entry.get("alias") or entry["port"]
        if key not in BINDINGS:
            continue
        cb = _make_callback(entry, BINDINGS[key](sv))
        rdy_cb = _make_rdy_callback(
            RDY_BINDINGS.get(key, _true_rdy)(sv))
        keepalive += [cb, rdy_cb]
        _bind_export(eng, entry["setter"], 2, None)(
            h, ctypes.cast(cb, ctypes.c_void_p).value)
        _bind_export(eng, entry["rdy_setter"], 2, None)(
            h, ctypes.cast(rdy_cb, ctypes.c_void_p).value)

    sv.load_elf(elf)
    assert entry_pc == sv.elf_entry, (entry_pc, sv.elf_entry)
    cycles = -1
    for cycle in range(max_cycles):
        if sv.halted:
            cycles = cycle
            break
        sv.trace_cycle = cycle
        f_tick_ff(h)
        run_phase()
        f_tick_update(h)
        # The TB's update_ff (countdown/phase advance) closes
        # the tick, as in the Python schedule's ff phase.
        sv.tick_ff(False)
    assert cycles >= 0, "did not halt"
    result = _finish(sv, cycles, trace_out)
    return result


def _run_python(elf, max_cycles, trace_out):
    from pymtl3 import DefaultPassGroup

    from o3_testbench.o3_core_bare_metal_tb_cl import (
        O3CoreBareMetalTbCL,
        read_elf_entry,
    )

    entry = read_elf_entry(elf)
    dut = O3CoreBareMetalTbCL(
        exit_addr=EXIT_ADDR,
        max_threads=1,
        mem_latency=0,
        tlb_latency=0,
        max_cycles=max_cycles,
        cfg_initial_pc=entry,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.wire_handlers()
    dut.load_elf(elf)
    sv = dut._sv
    if trace_out:
        sv.trace_sink = _FileSink(trace_out)
    cycles = -1
    for cycle in range(max_cycles):
        if dut.halted:
            cycles = cycle
            break
        sv.trace_cycle = cycle
        dut.sim_tick()
    assert cycles >= 0, "did not halt"
    return _finish(sv, cycles, trace_out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine-dir")
    ap.add_argument("--python", action="store_true")
    ap.add_argument("--elf", required=True)
    ap.add_argument("--max-cycles", type=int,
                    default=MAX_CYCLES_DEFAULT)
    ap.add_argument("--trace-out")
    args = ap.parse_args()
    trace = args.trace_out
    if args.python:
        result = _run_python(args.elf, args.max_cycles, trace)
    else:
        assert args.engine_dir, "--engine-dir or --python required"
        result = _run_compiled(args.engine_dir, args.elf,
                               args.max_cycles, trace)
    print(json.dumps(result, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
