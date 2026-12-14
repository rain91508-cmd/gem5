"""tb_access_trace.py - the dynamic arm of the TB-access
census (runable3_pricing.md sections 2.2 + 3.3), checked
in beside tb_access_guard.py (the static arm).

Runs the bare-metal TB on one ELF under a Component
__getattribute__/__setattr__ patch. An access is logged when
ALL of these hold:
  - the object is a model component (an instance of a
    pymtl3 Component that lives under dut.core, incl. core);
  - the attribute name is state-shaped: starts with
    _state/_next/_pending/_cfg/_perf, or is 'get_perf';
  - the first non-framework stack frame above the access is
    TB/harness code (o3_testbench/ or this script's dir),
    not model code (o3/) and not pymtl3 framework code.
Output: one line per distinct (path, attr, rw) + counts,
then the RESULT-shaped line of the run.

The census result this instrument produced (six runs, both
goldens reproduced exactly): the only functional state
access family is the perf readout; the trap handler's
_state_csr reads never fired dynamically (Commit's own
csr_read covered every trap), so the manifest's single
entry rests on the static arm plus the R-8a fixture
differential. Re-run on any TB change the guard flags.

Usage: tb_access_trace.py <elf> [l2]
"""
import os
import sys
import time

H = os.path.expanduser("~")
sys.path.insert(0, os.path.join(H, "gem5/pymtl3_submodule"))
sys.path.insert(0, os.path.join(H, "gem5/src/cpu/pyo3/pymtl3"))
sys.path.insert(0, os.path.join(H, "gem5/src/cpu/pyo3/pymtl3/pyisa"))
sys.path.insert(0, os.path.join(H, "gem5/src/cpu/pyo3/pymtl3/pyisa/out"))
os.environ.setdefault("PYMTL3_DETERMINISTIC_SCHED", "1")

from pymtl3 import DefaultPassGroup  # noqa: E402
from pymtl3.dsl import Component  # noqa: E402
from o3_testbench.o3_core_bare_metal_tb_cl import (  # noqa: E402
    O3CoreBareMetalTbCL, read_elf_entry)

elf = sys.argv[1]
l2 = len(sys.argv) > 2 and sys.argv[2] == "l2"
kw = {}
if l2:
    kw = {"cfg_l2_enable": True, "cfg_cpred_l2_type": "gshare"}
entry = read_elf_entry(elf)
dut = O3CoreBareMetalTbCL(exit_addr=0x80001000, max_threads=1,
                          cfg_initial_pc=entry, **kw)
dut.apply(DefaultPassGroup())
dut.sim_reset()

# --- collect the model object set + paths -------------------------------
model_ids = {}
stack = [("core", dut.core)]
while stack:
    path, obj = stack.pop()
    model_ids[id(obj)] = path
    for name, v in list(vars(obj).items()):
        if isinstance(v, Component) and id(v) not in model_ids:
            stack.append((path + "." + name, v))

FRAMEWORK = os.path.join(H, "gem5/pymtl3_submodule") + os.sep
MODEL = os.path.join(H, "gem5/src/cpu/pyo3/pymtl3/o3") + os.sep
TB = os.path.join(H, "gem5/src/cpu/pyo3/pymtl3/o3_testbench") + os.sep
HARNESS = os.path.dirname(os.path.abspath(__file__)) + os.sep

WATCH_PREFIX = ("_state", "_next", "_pending", "_cfg", "_perf")
WATCH_EXACT = {"get_perf"}

log = {}


_site_cache = {}


def _caller_is_tb():
    site = sys._getframe(2)
    key = (site.f_code, site.f_lineno)
    hit = _site_cache.get(key)
    if hit is not None:
        return hit
    f = site
    while f is not None:
        fn = f.f_code.co_filename
        if fn.startswith(FRAMEWORK):
            f = f.f_back
            continue
        if fn.startswith(TB) or fn.startswith(HARNESS):
            out = (True, fn, f.f_lineno)
            _site_cache[key] = out
            return out
        out = (False, fn, f.f_lineno)
        _site_cache[key] = out
        return out
    out = (False, "?", 0)
    _site_cache[key] = out
    return out


orig_get = Component.__getattribute__
orig_set = Component.__setattr__


def traced_get(self, name):
    v = orig_get(self, name)
    if id(self) in model_ids and (
            name.startswith(WATCH_PREFIX) or name in WATCH_EXACT):
        ok, fn, ln = _caller_is_tb()
        if ok:
            key = (model_ids[id(self)], name, "r")
            if key not in log:
                log[key] = (os.path.basename(fn), ln, 0)
            log[key] = (log[key][0], log[key][1], log[key][2] + 1)
    return v


def traced_set(self, name, value):
    if id(self) in model_ids and (
            name.startswith(WATCH_PREFIX) or name in WATCH_EXACT):
        ok, fn, ln = _caller_is_tb()
        if ok:
            key = (model_ids[id(self)], name, "w")
            if key not in log:
                log[key] = (os.path.basename(fn), ln, 0)
            log[key] = (log[key][0], log[key][1], log[key][2] + 1)
    return orig_set(self, name, value)


Component.__getattribute__ = traced_get
Component.__setattr__ = traced_set

dut.wire_handlers()
dut.load_elf(elf)
t0 = time.time()
cycle = 0
while not dut.halted:
    dut.sim_tick()
    cycle += 1
    if cycle > 100000:
        print("TIMEOUT")
        break
wall = time.time() - t0
print(f"RUN exit_code={dut.exit_code} cycles={cycle} wall={wall:.1f}s "
      f"config={'l2-gshare' if l2 else 'default'}")
print(f"DISTINCT TB->MODEL INTERNAL ACCESSES: {len(log)}")
for (path, attr, rw), (fn, ln, n) in sorted(log.items()):
    print(f"  {rw} {path}.{attr}  x{n}  first at {fn}:{ln}")
