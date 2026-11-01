# L1DCacheCL + PL2CacheCL Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Do not skip steps; run the per-task verification commands and only proceed when they pass.

**Goal:** Implement two cycle-level PyMTL3 CL components — `L1DCacheCL` (read-only/write-through L1 D-cache) and `PL2CacheCL` (private write-back L2, D-side) — per the two FINAL block specs, with full block-test coverage:

- `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/L1DCache_Block_Spec.md` (L1DCacheCL)
- `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/PL2_Block_Spec.md` (PL2CacheCL)

Tests live in `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache` and `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests/PL2` (new suite dirs).

**Normative authority (binding):** The two block specs' **§0 (invariants + shared protocol rules P1–P8) and §1 (interfaces and signals) are normative**. This plan is an execution decomposition of those specs; it **may NOT contradict them**. If any step, sketch, or test in this plan is found to disagree with spec §0/§1, the spec wins and the plan item must be corrected before implementation. Field names, port names, widths, and behavioral rules are taken verbatim from the specs; where the two specs disagree with each other, see "Open questions / spec ambiguities" for the ruling used.

**Architecture:**

- **`L1DCacheCL`** — the cycle-level L1 data cache between the LSQ (LSQv2) and PL2. It serves the two-phase VIPT VA-probe path and the load/store PA-access path and is **write-through, never dirty**: the tag array holds `{valid, tag}` only (I1), store hits merge only the addressed bytes (I5), and lines are allocated **only** from `pl2_refill_push` (I3/I4). It owns **no** miss tracking — no MSHRs, no fill-request port; every cacheable access miss is forwarded to PL2 with `want_refill=True` and PL2 answers on the response channels and pushes the post-fill/post-merge line (P2/P3). A single-entry **staged refill** buffer makes an accepted push visible to same-cycle classification and is the merge target for the P4 same-cycle store race. All LSQ-bound responses transit one response FIFO (`ResponseBufferDepth = 3`, delivery = enqueue + 1). A dual-trigger local cbo reaction table (store-channel `cbo_type` + `cache_ctrl_cmd`, §3.6) invalidates lines and fires `evict_notify` on every departure (I8). 15 boundary ports: 7 frozen `lsq_dcache_*` (LSQv2 §3.1 census shape, ADR 0044), 5 `l1d_pl2_*`/`pl2_refill_push`, 3 `cache_ctrl_*`/`evict_notify` (§1 completeness sweep).
- **`PL2CacheCL`** — the private write-back L2 below L1D and above one split-transaction, id-matched CL memory port (`pl2_mem_req`/`pl2_mem_resp`). It is the **sole owner of D-side miss tracking and dirty state**: tag/data arrays with dirty bits, tree-PLRU, a coalescing MSHR table (per-waiter `idx`/`is_frag1`/`cflow_hint`/`want_refill`/`memory_type` + payload), a refill-push queue (upsert by `line_addr`), a writeback buffer, and NC/IO one-shot slots. Every cacheable access response is emitted through the fixed-depth `L2_HIT_LAT = 10` response pipeline (I7: hits exit at exactly accept + `L2_HIT_LAT`; misses at `max(fill_or_merge_complete + 1, accept + L2_HIT_LAT)`). It applies the P8 cbo reaction table from the same dual triggers, arbitrates the memory port (WB credit priority + round-robin fairness), and never pushes for NC/IO (I4).
- **Ownership split (push-refill / write-through):** L1D never generates memory traffic and never requests fills; PL2 never sees probes (P6) and never receives data from L1D evictions (P7 — clean drop + `evict_notify` only). The **only** mechanism that fills L1D is the post-fill/post-merge `PL2RefillPush` (P2/P3): every pushed line carries PL2's post-merge content as of the push call (L1D spec §11.2 assumed decision 7), which together with L1D's P4 staged-refill ordering closes the store-vs-refill race on both sides. Every store is forwarded L1D→PL2 unconditionally (P1) and completes only at PL2's `l1d_pl2_store_resp` (issued after merge, and — when `want_refill` — after the push has been ACCEPTED).

**Tech Stack:** Python 3.12, PyMTL3 v3.1+, pytest, project `cl_checker` (`python -m pymtl3.cl_checker <path>`; checklist rules R14/R14a/R14b/R16–R20/R23/R24/R26–R29/R_VAR encoded in `.trae/skills/pymtl3-modeling/CL_MODELING_CHECKLIST.md`).

---

## File Structure

All files are new. Names follow the specs' §1 citations (`L1DCache_Block_Spec.md` §1 preamble, `PL2_Block_Spec.md` §1 preamble).

| File | Responsibility |
|------|----------------|
| `src/cpu/pyo3/pymtl3/o3/interfaces/l1d_pl2_ifc.py` | L1D↔PL2 shared-contract dataclasses (both specs §1.1–1.12 / §1.8–1.12): `L1DPL2LoadReq{phys_addr, size, idx, is_frag1, memory_type, want_refill, cflow_hint}`, `L1DPL2LoadResp{idx, is_frag1, data, fault, cflow_hint}`, `L1DPL2StoreReq{phys_addr, size, data, cbo_type, idx, is_frag1, memory_type, want_refill}`, `L1DPL2StoreResp{idx, is_frag1, fault}`, `PL2RefillPush{line_addr, line_data}` |
| `src/cpu/pyo3/pymtl3/o3/interfaces/cache_ctrl_ifc.py` | Control-plane dataclasses (L1D spec §1.13–1.15, PL2 spec §1.8–1.9): `CacheCtrlCmd{op, line_addr, tag}`, `CacheCtrlAck{tag}`, `EvictNotify{line_addr}` |
| `src/cpu/pyo3/pymtl3/o3/l1dcache_cl.py` | `L1DCacheCL` component (Next-State Pattern, 5-layer CL) |
| `src/cpu/pyo3/pymtl3/o3/pl2_cache_cl.py` | `PL2CacheCL` component (Next-State Pattern, 5-layer CL) — the superseding module of legacy `pymtl3/pl2_cache.py` (PL2 spec §11.3; the legacy file is **NOT deleted this round** and its three importers `pymtl3/gem5_bridge.py`, `pymtl3/pyo3_cpu_cl.py`, `pymtl3/o3/o3_core_cl.py` are untouched — migration out of scope, PL2 spec §10). Also module-level memory-port dataclasses `PL2MemReq{paddr, size, is_write, data, id, memory_type}` / `PL2MemResp{id, data, error}` (PL2 spec §1.6–1.7 field lists; see Open question 5 — the specs name the ports `pl2_mem_req`/`pl2_mem_resp` but assign no dataclass home) |
| `src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache/conftest.py` | L1D block-test infra: DUT factory (`make_l1dcache()`), scripted PL2 responder stub (programmable latency, scripted `pl2_refill_push`, programmable faults), CacheCtrl command driver, LSQ request drivers and response sinks (mirror `o3-block-tests/ICache/conftest.py`) |
| `src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache/test_l1dcache_cl.py` | L1D main suite: the §5 data flows (load/store hit+miss, push races, NC/IO, probes) |
| `src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache/test_l1dcache_cbo_evict.py` | L1D cbo dual-trigger reactions, `evict_notify` completeness, backpressure, geometry/reset, invariant probes (extra test file split, allowed) |
| `src/cpu/pyo3/pymtl3/o3-block-tests/PL2/conftest.py` | PL2 block-test infra: DUT factory (`make_pl2()`), stub L1D requester speaking the §1.1–1.5 contract verbatim (`want_refill` discipline + `pl2_refill_push` rdy backpressure), scriptable memory stub (per-id latency, injectable `error`), CacheCtrl driver, response sinks |
| `src/cpu/pyo3/pymtl3/o3-block-tests/PL2/test_pl2_cache_cl.py` | PL2 main suite: the §5 data flows (miss→fill→push, coalescing, store paths, NC/IO one-shot, push backpressure) |
| `src/cpu/pyo3/pymtl3/o3-block-tests/PL2/test_pl2_mshr_wb.py` | PL2 MSHR/writerback/arbitration suite: dirty eviction writeback, P8 cbo reactions, mem-port fairness, fault propagation, backpressure, timing contract (extra test file split, allowed) |

Test commands (repo convention — **one pytest process per suite dir**):

```bash
cd src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache && python -m pytest -q -p no:pymtl3 -p no:hypothesis
cd src/cpu/pyo3/pymtl3/o3-block-tests/PL2 && python -m pytest -q -p no:pymtl3 -p no:hypothesis
```

Shared conventions the implementation must follow (from the specs and `.trae/skills/pymtl3-modeling/CL_MODELING_CHECKLIST.md`):

- 5-layer CL: CalleeIfcCL methods (Layer 1) buffer only into `pending_*` with `rdy()` checking slot availability (R19/R20); `@update_once` blocks (Layers 2–4) compute `next_*` and issue **all** CallerIfcCL calls; `@update_ff` (Layer 5) is the **sole** state mutator and never calls interfaces (R14/R16/R18). `@update_ff` runs before `@update_once` in a sim_tick and must NOT clear `pending_*` consumed by Layer 4 (last consumer clears).
- Naming: `state_*` committed, `pending_*` Layer-1 staging, `next_*` Layer 2–4 next-state, `cfg_*` config (R_VAR/R31); bounded `for i in range(N)` scans only (R23), small-N parallel scans need the checklist's explicit "Parallel scan: OK for small N" header comment; all messages are `@dataclass` with `to_dict`/`from_dict` (R28), widths masked via `o3/interfaces/types.py` helpers (`_u64` for addresses/64-bit data, `_uLine` for 512-bit `line_data`, `_u16` for ack tags).
- Reset: synchronous `@update_ff` `s.reset` branch assigning every `state_*` (R17) exactly per spec §6.3 reset tables.
- `O3Params` (`pymtl3/o3/params.py`) values are authoritative for all timing/width constants: `CacheBlkSize = 64`, `L1_HIT_LAT = DCACHE_HIT_CYCLES = 1`, `L2_HIT_LAT = 10` (with `L2_HIT_LAT ≥ L1_HIT_LAT` enforced at construct), `DcacheReadPorts = 3`, `DcacheWritePorts = 1`, `ResponseBufferDepth = 3`, `AddrWidth = 64`, `DataWidth = 64`, `SizeWidth = 4`, `FaultCodeWidth = 8`, `LQSize = SQSize = 32` (→ `LSQIdxWidth = 5`).

---

## Task 1: Create the L1D↔PL2 and CacheCtrl Interface Dataclasses

**Files:**
- Create: `src/cpu/pyo3/pymtl3/o3/interfaces/l1d_pl2_ifc.py`
- Create: `src/cpu/pyo3/pymtl3/o3/interfaces/cache_ctrl_ifc.py`

**Spec coverage:** L1D spec §1.8–1.15 (channel field tables), PL2 spec §1.1–1.5 / §1.8–1.9 (shared contract — "the names and fields below are normative for both blocks"), ADR 0044 (census field semantics, `cflow_hint` end-to-end).

- [ ] **Step 1: Write `l1d_pl2_ifc.py`.** Module docstring cites both specs' §1 as the shape authority and ADR 0044 for `cflow_hint`/`memory_type` semantics. Follow the `lsq_dcache_ifc.py` conventions exactly: `@dataclass` with keyword-defaulted fields, `to_dict()`/`from_dict()`, `_u64` masking on address/data fields. Field **names and order** follow PL2 spec §1.1 (identical field set in L1D spec §1.8 — row order differs, see Open question 1). **No new enums**: `MemoryType` and `CboType` are the frozen enums of `lsq_dcache_ifc.py` (ADR 0044); import and reuse them — do not redefine or renumber (fields carry the enum's int value, matching the existing `memory_type: int = 0` style).

```python
"""L1D ↔ PL2 interface dataclasses.

Shape authority: L1DCache_Block_Spec.md §1.8–1.12 and PL2_Block_Spec.md
§1.1–1.5 — the shared contract, normative for both blocks.  ADR 0044:
cflow_hint := lrq_idx (per-cflow attribution id, G-41), echoed by PL2's
MSHR waiter records; bank_map does NOT ride this channel (consumed at
L1D).  MemoryType / CboType are the frozen enums of lsq_dcache_ifc.py.
"""

from dataclasses import dataclass
from typing import Any, Dict

from .types import _u64, _uLine


@dataclass
class L1DPL2LoadReq:
    """L1D → PL2 forwarded load access (misses + NC/IO; hits never forwarded)."""

    phys_addr: int = 0      # AddrWidth; line-contained
    size: int = 4           # 1/2/4/8 bytes
    idx: int = 0            # LQ entry index (response matching, ADR 0022)
    is_frag1: bool = False  # second fragment of a split load
    memory_type: int = 0    # MemoryType (0=CACHEABLE, 1=NC, 2=IO)
    want_refill: bool = False  # True iff CACHEABLE and missed (P2/P5)
    cflow_hint: int = 0     # := lrq_idx (G-41); PL2 echoes via MSHR waiter

    def to_dict(self) -> Dict[str, Any]:
        return {
            "phys_addr": _u64(self.phys_addr),
            "size": self.size,
            "idx": self.idx,
            "is_frag1": bool(self.is_frag1),
            "memory_type": self.memory_type,
            "want_refill": bool(self.want_refill),
            "cflow_hint": self.cflow_hint,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "L1DPL2LoadReq":
        return cls(
            phys_addr=d.get("phys_addr", 0),
            size=d.get("size", 4),
            idx=d.get("idx", 0),
            is_frag1=d.get("is_frag1", False),
            memory_type=d.get("memory_type", 0),
            want_refill=d.get("want_refill", False),
            cflow_hint=d.get("cflow_hint", 0),
        )
```

- [ ] **Step 2: Add the remaining four dataclasses to the same file**, same conventions:

```python
@dataclass
class L1DPL2LoadResp:
    """PL2 → L1D load access response (spec §1.9 / §1.2)."""
    idx: int = 0
    is_frag1: bool = False
    data: int = 0       # size bytes at phys_addr mod 64, right-justified; 0 when fault != 0
    fault: int = 0      # 0 = none; 1 = memory access fault (PL2 spec §3.9)
    cflow_hint: int = 0  # echo of the request's cflow_hint (G-41)
    # to_dict: data via _u64; from_dict mirrors lsq_dcache_ifc.py

@dataclass
class L1DPL2StoreReq:
    """L1D → PL2 forwarded store — unconditional, hit or miss (P1); also
    store-channel cbo maintenance (ADR 0018)."""
    phys_addr: int = 0
    size: int = 4
    data: int = 0           # consumed only when cbo_type in {NONE, ZERO}
    cbo_type: int = 0       # CboType (0=NONE, 1=INVAL, 2=CLEAN, 3=FLUSH, 4=ZERO)
    idx: int = 0            # SQ entry index
    is_frag1: bool = False
    memory_type: int = 0    # MemoryType
    want_refill: bool = False  # True iff CACHEABLE store miss (P3); forced False for NC/IO

@dataclass
class L1DPL2StoreResp:
    """PL2 → L1D store completion (spec §1.11 / §1.4)."""
    idx: int = 0
    is_frag1: bool = False
    fault: int = 0

@dataclass
class PL2RefillPush:
    """PL2 → L1D refill push — the ONLY fill source (P2/I3); carries the
    complete post-fill/post-merge line (I3)."""
    line_addr: int = 0   # 64B-aligned byte address: phys_addr & ~(CacheBlkSize-1)
    line_data: int = 0   # 512-bit line as Python int; byte i = bits [8i+7:8i]
    # to_dict: line_addr via _u64, line_data via _uLine
```

- [ ] **Step 3: Write `cache_ctrl_ifc.py`.** Same conventions. `CacheCtrlCmd.op` uses the `CboType` numbering restricted to `INVAL=1, CLEAN=2, FLUSH=3` (`NONE`/`ZERO` invalid — asserted by the blocks); `tag` is a 16-bit opaque echo key (PL2 spec §1.8; L1D spec §1.13 leaves it "ack key" — see Open question 3).

```python
"""CacheCtrl ↔ cache-block control dataclasses.

Shape authority: L1DCache_Block_Spec.md §1.13–1.15 and
PL2_Block_Spec.md §1.8–1.9.  CacheCtrlCmd.op accepts INVAL/CLEAN/FLUSH
only (CboType numbering); CacheCtrlAck.tag echoes CacheCtrlCmd.tag
verbatim; EvictNotify is L1D-only (fires on every line departure, I8).
"""

from dataclasses import dataclass
from typing import Any, Dict

from .types import _u16, _u64


@dataclass
class CacheCtrlCmd:
    op: int = 1          # 1=INVAL, 2=CLEAN, 3=FLUSH (NONE/ZERO invalid, asserted)
    line_addr: int = 0   # 64B-aligned byte address of the target line
    tag: int = 0         # opaque ack key, echoed on CacheCtrlAck (16-bit)

    def to_dict(self) -> Dict[str, Any]:
        return {"op": self.op, "line_addr": _u64(self.line_addr), "tag": _u16(self.tag)}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CacheCtrlCmd":
        return cls(op=d.get("op", 1), line_addr=d.get("line_addr", 0), tag=d.get("tag", 0))


@dataclass
class CacheCtrlAck:
    tag: int = 0         # echo of CacheCtrlCmd.tag

    # to_dict/from_dict: tag via _u16


@dataclass
class EvictNotify:
    line_addr: int = 0   # 64B-aligned byte address of the departed line

    # to_dict/from_dict: line_addr via _u64
```

- [ ] **Step 4: Import sanity check**

```bash
cd src/cpu/pyo3/pymtl3 && python -c "from o3.interfaces.l1d_pl2_ifc import L1DPL2LoadReq, L1DPL2LoadResp, L1DPL2StoreReq, L1DPL2StoreResp, PL2RefillPush; from o3.interfaces.cache_ctrl_ifc import CacheCtrlCmd, CacheCtrlAck, EvictNotify; print('ok')"
```

Expected: `ok` (imports resolve against the real `o3.interfaces.types`).

**Acceptance criteria:** both files import cleanly; every dataclass field name/set matches the specs' §1 tables verbatim (L1D §1.8–1.15, PL2 §1.1–1.5/§1.8–§1.9); `to_dict`/`from_dict` round-trip every field; address/data fields masked with the `types.py` helpers; no new enum numbering introduced.

---

## Task 2: Implement `L1DCacheCL` Core — Arrays, PLRU, Staged Refill, VAProbe, Load/Store Hit Paths

**Files:**
- Create: `src/cpu/pyo3/pymtl3/o3/l1dcache_cl.py`

**Spec coverage:** L1D spec §1 (port census + all 15 port tables), §2 (internal data structures §2.1–2.8), §3.1–3.3 (load/store classification, two-phase probe), §4.1–4.3 (layer mapping + phase ordering), §6.1–6.3 (lifecycles + reset), §7 + §7.1 (parameters + construct-time validation), §8 (CL conventions).

- [ ] **Step 1: Module header + construct scaffolding.** Header comment states purpose, interface contract (each port, its rdy condition), and state invariants (I1–I10 one-liners with spec refs) — checklist §9. Constructor keyword config (`cfg_*` per R31) with defaults from `O3Params`: `cfg_l1d_size=32*1024`, `cfg_assoc=8`, `cfg_cache_line_width=P.CacheBlkSize` (64), `cfg_page_offset_width=12`, `cfg_read_ports=P.DcacheReadPorts` (3), `cfg_write_ports=P.DcacheWritePorts` (1), `cfg_resp_depth=P.ResponseBufferDepth` (3), `cfg_addr_width=P.AddrWidth`, `cfg_data_width=P.DataWidth`, `cfg_fault_width=P.FaultCodeWidth`. Derived: `NumSets = cfg_l1d_size // (cfg_assoc * cfg_cache_line_width)` (64), `BlockOffsetWidth = 6`, `IndexWidth = log2(NumSets)` (6), `TagWidth = AddrWidth - IndexWidth - BlockOffsetWidth` (52), `LineDataWidth = 512`.
- [ ] **Step 2: Construct-time validation (I2 + §7.1).** Raise `AssertionError`/`ValueError` on violation, exactly as specced:

```python
# §7.1 construct-time checks (T10 will exercise these)
assert P.L2_HIT_LAT >= P.L1_HIT_LAT                       # params invariant
assert s._cfg_num_sets * s._cfg_cache_line_width <= 4096  # I2: no-alias VIPT
#   equivalently: BlockOffsetWidth + IndexWidth <= PageOffsetWidth
assert s._cfg_l1d_size == s._cfg_num_sets * s._cfg_assoc * s._cfg_cache_line_width
assert (s._cfg_num_sets & (s._cfg_num_sets - 1)) == 0      # powers of two
assert (s._cfg_assoc & (s._cfg_assoc - 1)) == 0
assert s._cfg_resp_depth >= 1
```

- [ ] **Step 3: Declare the 15 ports** (§1 completeness sweep — no fill-request port (I3), no writeback port (I1/P7), no MSHR-status port):
  - CalleeIfcCL: `lsq_dcache_va_probe_req` (VAProbeReq), `lsq_dcache_va_probe_pa` (VAProbePA), `lsq_dcache_load_pa_req` (LoadToDCacheReq), `lsq_dcache_store_pa_req` (StoreToDCacheReq), `l1d_pl2_load_resp` (L1DPL2LoadResp), `l1d_pl2_store_resp` (L1DPL2StoreResp), `pl2_refill_push` (PL2RefillPush), `cache_ctrl_cmd` (CacheCtrlCmd).
  - CallerIfcCL: `lsq_dcache_va_probe_resp` (VAProbeResp), `lsq_dcache_load_resp` (LoadDCacheResp), `lsq_dcache_store_resp` (StoreDCacheResp), `l1d_pl2_load_req` (L1DPL2LoadReq), `l1d_pl2_store_req` (L1DPL2StoreReq), `cache_ctrl_ack` (CacheCtrlAck), `evict_notify` (EvictNotify).
  - Frozen dataclass imports come from `o3.interfaces.lsq_dcache_ifc` (unchanged file — ADR 0044 is already landed); new ones from Task 1 modules.
- [ ] **Step 4: Internal state (§2).** Implement as `state_*` arrays (fixed-size, valid-flag occupancy, R24):
  - `state_tag[num_sets][assoc]` = `{valid, tag}` — **no dirty bit (I1)**; `state_data[num_sets][assoc]` = 512-bit int per way; `state_plru[num_sets]` = `Assoc-1` bits/set (7 bits at 8-way).
  - Layer-1 buffers: `pending_refill` (1 entry, §2.3 fields `valid, line_addr, line_data, victim_way, evict_valid, evict_line_addr`), `pending_probe[cfg_read_ports]` (§2.4 `{valid, tag, index}`), `pending_load_req[cfg_read_ports]`, `pending_store_req[cfg_write_ports]`, `pending_pl2_load_resp`, `pending_pl2_store_resp`, `pending_ctrl_cmd` (1 each).
  - `pending_resp_fifo` (depth `cfg_resp_depth`, §2.5 entry `{chan: PROBE|LOAD|STORE, key, is_frag1, data, aux, fault, cflow_hint}`), `state_ctrl_commit` (§2.6 `{valid, tag, evict_valid, evict_line_addr}`), `state_evict` (`{valid, line_addr}`), and `next_*` staging written by the `@update_once` layer.
  - PLRU helpers `plru_walk(set)` / `plru_touch(set, way)` — tree-PLRU algorithm cited verbatim from `ICache_Block_Spec.md` §3.7 (L1D spec §2.2). Touched on load/store PA hits and refill allocation/refresh; **not** on probe hits (§11.2 assumed decision 2).
- [ ] **Step 5: Layer 1 intake methods** (R19/R20: buffer-only, `rdy()` = slot free; one writer per `pending_*` var, R14a). Load/store/probe `recv` write exactly one free slot (§2.7); `pl2_refill_push.recv` writes `pending_refill` with `rdy() == not pending_refill.valid` (§1.12). Intake asserts: line-containment + `size ∈ {1,2,4,8}` (§11.2 decision 8), `memory_type ∈ {0,1,2}`, probe key protocol errors (§1.1/§1.2: unmatched `VAProbePA` key = asserted violation).
- [ ] **Step 6: Load classification (`up_once_classify`, §3.1).** In the accept cycle (ordered after `up_once_stage_refill`, P4/I9): NC/IO → no array access, forward with `want_refill=False`; cacheable → tag compare over `state_tag[index][*]` valid ways **plus** staged-refill compare (`pending_refill.valid and pending_refill.line_addr == line_addr(paddr)` = staged hit). Hit → extract `size` bytes right-justified (staged hit reads `pending_refill.line_data` incl. same-cycle merged bytes), `next_plru_touch` (skip for staged hit), enqueue `{chan=LOAD, key=idx, is_frag1, data, fault=0, cflow_hint=req.cflow_hint}`; Miss → forward `l1d_pl2_load_req` with `want_refill=True`, **no allocation, no array write (I4)**. `bank_map` is consumed here (empty = scalar contiguous — the tested case) and does NOT ride the PL2 channel (§1.8).
- [ ] **Step 7: Store classification (§3.2 hit/miss half).** `cbo_type ∈ {NONE, ZERO}` → update-on-hit merge (I5): low `size` bytes of `data` at the offset into the hit way (`pending_refill.line_data` on a staged hit — P4 same-cycle merge); miss → no array write. Forward unconditionally (P1) in the accept cycle with `want_refill = (cbo_type in {NONE, ZERO}) and memory_type == CACHEABLE and not hit`. (The cbo reaction-table half is Task 3.)
- [ ] **Step 8: Two-phase VIPT probe (§3.3, P6).** Phase A stores `{tag, index = vaddr[BlockOffsetWidth +: IndexWidth]}` in `pending_probe`; Phase B matches the key (missing key = asserted protocol error), compares the `VAProbePA.paddr` tag against `state_tag[index][*]` **and** `pending_refill` (P4/P6 forwarding); enqueue `{chan=PROBE, key=tag, data, aux=hit}` where `data` = the 64-bit word containing the probed address — line bytes at offset `vaddr[BlockOffsetWidth-1:3] << 3` (§1.3, §11.2 decision 3) — `0` when `hit=False`. NC/IO needs no special casing (never in arrays → miss, P5/CG-1). Probe hits do not touch PLRU.
- [ ] **Step 9: Response FIFO + drain (§2.5, §4.3 Phase C).** All LSQ-bound responses transit the FIFO; delivery = enqueue + 1 cycle (hit/probe latency = `L1_HIT_LAT = 1`). Drain `@update_once`: up to `N_rd = 3` entries/cycle with at most 1 STORE and at most 1 PROBE entry; each call `rdy()`-guarded. Admission control (§3.8): an access is admitted (accept `rdy()` asserted) only if a response FIFO entry is reserved or available.
- [ ] **Step 10: Layer 5 commit (`up_ff_commit`).** Sole state mutator: commit PLRU touches, store merges, staged refill (Task 3), cbo/evict staging (Task 3); consume/clear `next_*`; full synchronous reset branch per §6.3 (all `state_tag[*][*].valid = 0`, `state_plru = 0`, every `pending_*` empty, `state_ctrl_commit`/`state_evict` invalid). Constraints: `M(recv) < U(up_once_stage_refill) < U(up_once_classify) < U(up_once_drain)` (§4.1); no interface calls in `@update_ff`.

**Acceptance criteria:** module imports; construct with default geometry succeeds and a 128-set geometry raises (I2); reset leaves all `rdy()`s asserted, all lookups missing; a directed manual-drive smoke (direct method calls + `sim_tick`) shows a load hit responding at accept + 1 with `fault=0` and no PL2 traffic; `python -m pymtl3.cl_checker src/cpu/pyo3/pymtl3/o3/l1dcache_cl.py` reports no R14/R16–R20/R23/R_VAR errors (R31 `cfg_` prefix warnings resolved).

```bash
cd src/cpu/pyo3/pymtl3 && python -m pymtl3.cl_checker pymtl3/o3/l1dcache_cl.py 2>/dev/null || python -m pymtl3.cl_checker o3/l1dcache_cl.py
```

---

## Task 3: Implement `L1DCacheCL` Forwarding / Refill / cbo / Eviction

**Files:**
- Modify: `src/cpu/pyo3/pymtl3/o3/l1dcache_cl.py`

**Spec coverage:** L1D spec §3.4 (refill accept/staged visibility/allocate+refresh), §3.5 (PL2 response relay), §3.6 (dual-trigger cbo reaction table), §3.7 (eviction + `evict_notify`), §3.8 (backpressure), §5.2–§5.8 (flows), §0.2 I5–I10, §6.2 (same-cycle arbitration priority).

- [ ] **Step 1: Miss relay + PL2 response relay (§3.5).** `l1d_pl2_load_resp.recv`/`l1d_pl2_store_resp.recv` buffer into `pending_pl2_*_resp` (`rdy()` = slot free **and** FIFO not full); `@update_once` pushes `{chan=LOAD/STORE, key=idx, is_frag1, data, fault, cflow_hint}` into the FIFO — `fault` verbatim (I7), `cflow_hint` = the PL2 echo on LOAD / `0` on STORE. Miss load resp data relayed verbatim; L1D never synthesizes a non-zero fault (I7: hit responses always `fault=0`).
- [ ] **Step 2: Staged refill (`up_once_stage_refill`, §3.4 — runs BEFORE `up_once_classify`).** (a) allocate-vs-refresh: matching valid way → `victim_way` = that way (refresh: data overwrite + PLRU touch, **no** `evict_notify`); else `victim_way = plru_walk(index)`, `evict_valid` = victim `valid`, `evict_line_addr` captured **before** the overwrite (§2.3). (b) same-cycle store merge (P4): any `pending_store_req` naming the line merges its bytes into `pending_refill.line_data` here, so the classify pass sees the merged content and the store classifies as a staged hit. (c) same-cycle cbo suppression (§3.4 (c)): a pending cbo (either trigger, §3.6) naming the line suppresses the refill commit — the cbo wins (§6.2 priority 1); the push was already accepted (acknowledged to PL2) and only its commit is dropped. Commit in `up_ff_commit`: tag/data write at `(index, victim_way)`, `plru_touch`, stage `state_evict` if a victim was dropped (clean drop, **zero** memory traffic, P7), clear `pending_refill`. One push accepted per cycle (pipelined commit).
- [ ] **Step 3: Dual-trigger cbo reaction table (§3.6 — store-channel `cbo_type` + `cache_ctrl_cmd` = ONE table).**

| `op` | L1D local reaction |
|------|--------------------|
| `INVAL` (1) | Invalidate the named line if present and valid (+ `evict_notify{line_addr}`); complete |
| `CLEAN` (2) | **No-op** (never dirty, I1); complete |
| `FLUSH` (3) | Invalidate if present and valid (+ `evict_notify`); complete |
| `ZERO` (4) | Ordinary store data — the P3 write-through path (no invalidation). Store-channel only; invalid as `CacheCtrlCmd.op` (asserted) |

  Trigger completion: `cache_ctrl_cmd` trigger → `cache_ctrl_ack{tag}` on the commit cycle (accept + 1); store-channel trigger → ordinary `lsq_dcache_store_resp` after PL2's completion (P1), **no** ack. `evict_notify` fires identically for both triggers (I8). The store-channel access — including cbo ops — is still forwarded to PL2 unconditionally (P1) with `want_refill=False` for maintenance ops; PL2 applies P8 from the same `cbo_type` (cross-ref only). `up_once_stage` computes `next_ctrl_commit = {valid, tag, evict_valid, evict_line_addr}`; `up_ff_commit` applies the invalidation; the next `@update_once` fires ack/evict from `state_ctrl_commit` (§3.6 steps 2–4). Throughput: one cbo per cycle (either trigger), pipelined.
- [ ] **Step 4: Eviction + `evict_notify` (§3.7, I8).** Fire from `state_evict` on the commit cycle of every departure (PLRU victim at refill allocation, cbo INVAL, cbo FLUSH) — exactly one `evict_notify{line_addr}` per departure (voluntary/involuntary indistinguishable, §1.15). No memory traffic of any kind ever leaves L1D (I1/P7 — interface census: no writeback port).
- [ ] **Step 5: Backpressure chain (§3.8).** `pending_load_req`/`pending_store_req`/`pending_probe` full → respective accept `rdy()` deasserts; `pending_refill` occupied → `pl2_refill_push.rdy()` deasserts; FIFO full → `l1d_pl2_*_resp.rdy()` deasserts **and** accept `rdy()`s deassert via admission control; LSQ resp ports not ready → FIFO holds, drain retries each cycle. No request is ever dropped (I10 credit counter in tests).
- [ ] **Step 6: Same-cycle hazard wiring (§4.3, §6.2).** Priority: cbo reaction > refill staging (incl. same-cycle store merge) > access classification > drain/notifications. Refill-staged content beats committed arrays (newer); suppressed push is acknowledged but not committed; an access classified against a line whose invalidation commits at the same edge may still report `hit=True` (§3.6 step 5).

**Acceptance criteria:** §5.2–§5.8 flows are reachable by manual drive (miss forwards with `want_refill=True` in the accept cycle; refill stages→commits in 1 cycle with staged visibility; store merge into staged line commits merged; cbo INVAL/FLUSH invalidate + notify + ack/resp completion; PLRU victim drop fires exactly one notify with zero memory traffic); cl_checker clean.

---

## Task 4: Implement `PL2CacheCL` Core — Arrays, MSHR Table + Coalescing, `L2_HIT_LAT` Response Pipeline

**Files:**
- Create: `src/cpu/pyo3/pymtl3/o3/pl2_cache_cl.py`

**Spec coverage:** PL2 spec §1 (all port tables 1.1–1.11 incl. reserved §1.10 fetch ports — names reserved, **not implemented**), §2.1–2.2 (arrays, MSHR entry format), §2.6 (accept state), §3.1–3.4 (load processing, MSHR alloc/coalesce, fetch/fill/install, response relay), §4.1–4.2 (layer mapping, response-pipeline decomposition), §6.1/§6.3 (MSHR FSM, reset), §7 + §7.1 (parameters + validation), §8 (CL conventions).

- [ ] **Step 1: Module header + construct.** Header states purpose, port contract with rdy conditions, and invariants I1–I8. Config (`cfg_*`): `cfg_pl2_size=512*1024`, `cfg_assoc=8`, `cfg_cache_line_width=P.CacheBlkSize`, `cfg_num_mshrs=16`, `cfg_max_waiters=8`, `cfg_num_wb_entries=8`, `cfg_num_nc_slots=4`, `cfg_push_queue_depth=8`, `cfg_addr_width=P.AddrWidth`, `cfg_fault_width=P.FaultCodeWidth`. Derived: `NumSets = 1024`, `IndexWidth = 10`, `TagWidth = 48`, `BlockOffsetWidth = 6`, `LineAddrWidth = 58`, `MemIdWidth = log2(NumMSHRs + NumWBEntries + NumNCSlots) = 5`, `LSQIdxWidth = 5` (`max(log2(LQSize), log2(SQSize))`). Geometry construction (§2.1): `line_addr = phys_addr & ~(CacheBlkSize-1)`, `index = line_addr[6 +: 10]`, `tag = line_addr[16 +: 48]`, `byte_off = phys_addr[0 +: 6]`.
- [ ] **Step 2: Construct-time validation (§7.1).** `L2_HIT_LAT >= L1_HIT_LAT`; `NumSets`, `Assoc`, `NumMSHRs`, `NumWBEntries`, `NumNCSlots`, `RefillPushQueueDepth` powers of two (≥ 2 for the tables); `MaxWaiters >= DcacheReadPorts + DcacheWritePorts`; `MemIdWidth >= log2(sum)`; `DcacheWritePorts == 1`; `CacheBlkSize == 64`.
- [ ] **Step 3: Ports (§1.1–1.11).** CalleeIfcCL: `l1d_pl2_load_req` (L1DPL2LoadReq), `l1d_pl2_store_req` (L1DPL2StoreReq), `pl2_mem_resp` (PL2MemResp), `cache_ctrl_cmd` (CacheCtrlCmd). CallerIfcCL: `l1d_pl2_load_resp`, `l1d_pl2_store_resp`, `pl2_refill_push`, `pl2_mem_req` (PL2MemReq), `cache_ctrl_ack` (CacheCtrlAck). `PL2MemReq`/`PL2MemResp` are module-level dataclasses here (Open question 5), field lists verbatim from §1.6–§1.7. Reserved `ifetch_pl2_req`/`ifetch_pl2_resp` (§1.10) are documented in the header comment only — **no** fetch machinery (R29: document-but-don't-declare).
- [ ] **Step 4: State (§2).** `state_valid/state_tag/state_data/state_dirty[num_sets][assoc]` (dirty bits are the ONLY dirty state in the D-side, I1), `state_plru[num_sets]`, `state_mshr[cfg_num_mshrs]` (§2.2 full field list incl. per-waiter `{idx, is_frag1, cflow_hint, want_refill, memory_type, is_load, phys_addr, size, data, cbo_type, resp_issued}`, `num_waiters ≤ MaxWaiters`), `state_wb_buf[cfg_num_wb_entries]` (§2.4), `state_nc_slot[cfg_num_nc_slots]` (§2.5), `state_push_q[cfg_push_queue_depth]` (§2.3, upsert CAM on `line_addr`), `state_resp_pipe[0..L2_HIT_LAT-1]` (§4.2 tokens, up to `DcacheReadPorts + DcacheWritePorts` per stage), `state_mem_id_alloc` (round-robin id cursor), `state_wb_err_sticky`, plus Layer-1 `pending_load_req[]`/`pending_store_req[]`/`pending_mem_resp`/`pending_ctrl_cmd` and `next_*` staging. Small-N parallel scans (MSHR CAM 16×, push upsert 8×, waiter insert 8×) get the checklist's "Parallel scan: OK for small N" header exception (PL2 spec §2.2/§8).
- [ ] **Step 5: Load path (§3.1).** S0 combinational classification in the accept cycle: decode; NC/IO → uncached-slot path (Task 5); cacheable → tag lookup **with same-cycle fill bypass** (§4.4 (a): a fill committed this cycle is visible); hit → extract `size` bytes (`line[byte_off +: size]`, little-endian, zero-extended) into a response-pipeline token, `plru_touch`, and if `want_refill` (L1D missed but PL2 hit) enqueue a refresh push (upsert; **not** gated on the response, §3.1 step 4); miss → MSHR allocation/coalescing (Step 6); on MSHR unavailability deassert intake `rdy()` (retry).
- [ ] **Step 6: MSHR allocation + coalescing (§3.2, I5).** CAM on `line_addr`. Same access class (`LOAD`/`STORE`; `ZERO` is class STORE, maintenance never coalesces) **and** `num_waiters < MaxWaiters` → coalesce: append waiter (`idx, is_frag1, cflow_hint, want_refill, memory_type`, plus `phys_addr/size/data/cbo_type` payload), `push_needed |= want_refill`. Else free MSHR (and no same-line predecessor blocking, §3.2 second bullet) → allocate: `wb_pending` = victim dirty at fill time, `state = ALLOCATED`, `waiters[0] = req`. A second MSHR for a line tracked by the OTHER class MAY be allocated but its memory request issues only after the first entry for that line completes (one outstanding memory transaction per line, I5). Same-line same-class waiter overflow → deassert intake `rdy()` (backpressure, retry). Assert at every coalesce: `same line ∧ same class`.
- [ ] **Step 7: Memory fetch / fill / install (§3.3, I6).** `ALLOCATED → MEM_ISSUED`: issue `pl2_mem_req{paddr=line_addr, size=64, is_write=False, data=0, id, memory_type=CACHEABLE}` (arbitration Task 5). Fill arrival (`pl2_mem_resp.id == mem_id`): `error` → set `fault`, skip install (§3.9); else latch `fill_data` (`FILL_DONE`). Victim = `plru_walk(index)`; valid+dirty victim → capture `{line_addr, line_data}` into the writeback buffer **BEFORE** the install overwrites the way (I6), clear `state_dirty` at capture; WB buffer full → hold in `FILL_DONE`. Install: tag/data write, `state_valid = 1`, `state_dirty = 1` iff any store waiter merged (byte-enabled merge in arrival order, later-wins on overlap), `plru_touch`. Push enqueue if `push_needed` (upsert `(line_addr, post-merge line)` — I3). MSHR frees when all `resp_issued` and `push_done` (when `push_needed`).
- [ ] **Step 8: Response relay + `L2_HIT_LAT` pipeline (§3.4, §4.2, I7).** Tokens enter at S0 (hit) or at fill/merge completion (miss) and exit one cycle later; normative issue cycle = `max(fill_or_merge_complete + 1, N + L2_HIT_LAT)`; hits exit at **exactly** `N + L2_HIT_LAT`. Load waiters: ≤ `DcacheReadPorts` load resps/cycle (FIFO within an entry; stragglers resume via `resp_issued`); response carries `data = extract(fill_data, phys_addr, size)` and the waiter's own `cflow_hint` echo (each coalesced waiter keeps its own — §2.2); **not** gated on push acceptance. Store waiters: gated on (a) merge commit and (b) `push_done` when `waiter.want_refill` (§3.4) — never earlier than `accept + L2_HIT_LAT`. Responses may arrive out of request order (matching by `idx`/`is_frag1`).

**Acceptance criteria:** module imports; construct validation raises on `L2_HIT_LAT < L1_HIT_LAT` and bad geometry; a manual-drive load miss allocates exactly one MSHR waiter with the right `idx/is_frag1/cflow_hint/want_refill` and a same-line same-class second request coalesces (assert fires on cross-class attempt); hit latency measured at exactly `L2_HIT_LAT` cycles; cl_checker clean.

---

## Task 5: Implement `PL2CacheCL` Store Path, Refill Push, Writeback, NC/IO, cbo, Mem-Port Arbitration

**Files:**
- Modify: `src/cpu/pyo3/pymtl3/o3/pl2_cache_cl.py`

**Spec coverage:** PL2 spec §2.3–2.5 (push queue, WB buffer, NC slots), §3.5 (store processing), §3.6 (refill-push management), §3.7 (cbo reactions, dual trigger), §3.8 (NC/IO one-shot), §3.9 (fault propagation), §3.10 (memory-port arbitration), §3.11 (5-layer decomposition + constraint list), §4.4–4.5 (same-cycle hazards, throughput bounds), §5.3–§5.8 (flows), §6.2 (WB/NC FSMs), §0.3 I3–I8.

- [ ] **Step 1: Store path (§3.5).** `cbo_type ∈ {INVAL, CLEAN, FLUSH}` → maintenance reaction (Step 4), `data` NOT consumed, completion = `l1d_pl2_store_resp` when the reaction completes (incl. writeback ACCEPTED for CLEAN/FLUSH). `cbo_type ∈ {NONE, ZERO}` + NC/IO → one-shot path (Step 3) with `is_write=True` (`ZERO` on NC/IO = access-sized zero-data write of the store payload). Cacheable `NONE`/`ZERO`: **hit** → byte-enabled merge at `byte_off`, `state_dirty = 1`, `plru_touch`, commit at N+1; resp at accept + `L2_HIT_LAT`; when `want_refill` ALSO enqueue post-merge refresh push and gate the response on its acceptance; **no push when `want_refill=False`** (refresh-push suppression policy, §3.4/§5.4). **Miss** → allocate-and-merge (P3): STORE-class MSHR (or coalesce as merge waiter), fetch → merge stores in arrival order → install dirty → push post-merge line when `want_refill` → complete after merge + push accept. Stores merge in program (single-slot accept) order; intake asserts `size ∈ {1,2,4,8}` + line-containment (§7.1).
- [ ] **Step 2: Refill-push management (§3.6, I3).** Enqueue: upsert by `line_addr` (replace `line_data`, occupancy unchanged — one pending push per distinct line, §2.3). Send: one push/cycle from `@update_once` when `pl2_refill_push.rdy()`; producers mark `push_done` on ACCEPT. Backpressure: queue holds; full queue stalls producers (MSHR in `PUSH_PENDING`, store completions stall at the pipeline exit) — never dropped except suppression. **Suppression (P8):** a cbo `INVAL`/`FLUSH` (either trigger) sets `suppress` on queued pushes for the line; suppressed entries are dropped instead of sent; an already-sent stale push is corrected by L1D's "later push refreshes" (P4); a fill completing AFTER the command re-installs and may push normally (§3.6 step 4, §11.2). Constraint wiring (§3.11): `U(up_once_intake) < U(up_once_fill) < U(up_once_push) < U(up_once_resp)` so push acceptance is visible to the store-completion gate in the same cycle.
- [ ] **Step 3: NC/IO one-shot (§3.8, I4).** Assert `want_refill == False` at intake (I4 check). Allocate uncached slot (`rdy()` backpressure when full). Issue exactly ONE `pl2_mem_req{paddr=phys_addr, size=size, is_write=(store), data=(store data low bytes | 0), id, memory_type=req.memory_type}` — no MSHR, no merge, no array write, no push. On `pl2_mem_resp`: reads extract `size` bytes (zero-extended) → `l1d_pl2_load_resp` echoing the slot's `cflow_hint`; writes → `l1d_pl2_store_resp`; `error=1` → `fault=1`; free slot. Exactly one response per request, **no retry/replay/second transaction** (G-44 one-shot discipline; LSQ-side enforcement, PL2 must not violate).
- [ ] **Step 4: cbo reaction engine (§3.7, P8 — dual triggers: store-channel `cbo_type` + `cache_ctrl_cmd`).** One idempotent table over `line_addr`:

| Op | Reaction | Completion |
|----|----------|------------|
| `INVAL` | Drop the line INCLUDING dirty data — **no writeback** (Zicbom-legal discard; must not "helpfully" write back); queued pushes for the line suppressed | ack / `store_resp` when the local drop is committed |
| `CLEAN` | Valid AND dirty → capture to writeback buffer, clear dirty, KEEP valid; else no memory traffic | ack / `store_resp` when the writeback is ACCEPTED on `pl2_mem_req` (immediate if none needed) |
| `FLUSH` | If valid AND dirty → writeback (as CLEAN); then `state_valid = 0`; queued pushes suppressed | as CLEAN + invalidate committed |
| `ZERO` / `NONE` | Regular store (§3.5) | as a store |

  Command on an absent/invalid line completes immediately (idempotent). `cache_ctrl_cmd` with `op ∈ {0, 4}` → assertion failure. In-flight MSHR interplay: the command acts on the current array copy; a later fill re-installs fresh data (§3.7, §11.2). `cache_ctrl_ack{tag}` fires when local effects are complete AND any required writeback is ACCEPTED (buffered — the ack does not wait for the memory response, §1.9). The store-channel trigger completes via `l1d_pl2_store_resp`.
- [ ] **Step 5: Writeback engine (§2.4, §6.2, I1/I6).** WB entry FSM `FREE → QUEUED (captured) → ISSUED (mem_id set) → FREE (resp)`; cbo-sourced entries carry `ack_tag/ack_needed` and emit the ack at ISSUED. Dirty victim at eviction → exactly one full-line (`size=64`, `is_write=True`) writeback; clean victim → dropped with no memory traffic (I1). Capture-before-overwrite ordering asserted (I6); a fill for line L is never issued while a WB for L is unanswered and a WB for L is never issued after a FILL for L (writeback-before-refill per line, I6). Writeback `error` → `state_wb_err_sticky` (debug flag) and continue (§3.9).
- [ ] **Step 6: Memory-port arbitration (§3.10).** One `pl2_mem_req` per cycle over three classes WB / FILL / NCIO: (1) WB priority whenever WB occupancy ≥ `WB_PRIO_THRESHOLD = NumWBEntries / 2` (credit-based — dirty-eviction floods can never deadlock fills); (2) otherwise round-robin with a ≥ 1-request-per-3-cycle-window guarantee per backlogged class (fairness); (3) per-line serialization (I5/I6); (4) `pl2_mem_resp` retires the matching entry by `id` regardless of class (out-of-order across ids legal; unmatched id = asserted hard error). One `pl2_mem_resp` intake per cycle (`rdy()` = buffer free).
- [ ] **Step 7: Fault propagation (§3.9).** Fill error → `fault=1` on **every** waiter response with `data = 0`, no install, MSHR frees (no push — `push_needed` cleared). NC/IO error → `fault=1` on the single response. Writeback error → sticky flag only. `fault` encoding: `0` none, `1` memory access fault (`FaultCodeWidth = 8`, future codes append).
- [ ] **Step 8: Layer 5 commit + reset (§3.11, §6.3).** `@update_ff` commits `next_mshr_* / next_wb_* / next_nc_* / next_push_* / next_array_* / state_resp_pipe` and is the sole mutator (R14); never clears Layer-4-owned `pending_*`; no interface calls inside. Reset table (§6.3): all valid bits 0, tags/data 0, dirty 0, PLRU 0, `state_resp_pipe[*]` 0, `state_mem_id_alloc` 0, `state_wb_err_sticky` 0, all `pending_*` empty; first post-reset cycle has all input `rdy()`s asserted and an all-invalid (miss) array.

**Acceptance criteria:** manual-drive §5.3–§5.8 flows work (store-miss fetch→merge→push post-merge line + completion after push accept; `want_refill=False` store hit pushes **nothing**; dirty eviction emits exactly one 64B writeback before the fill; INVAL drops dirty data with zero writeback and suppresses queued pushes; NC/IO emits exactly one access-sized mem request and one response); arbitration blocks a FILL for a line with an unanswered WB; cl_checker clean.

---

## Task 6: L1DCache Block Tests

**Files:**
- Create: `src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache/conftest.py`
- Create: `src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache/test_l1dcache_cl.py`
- Create: `src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache/test_l1dcache_cbo_evict.py`

**Spec coverage:** L1D spec §9 test table T1–T13 mapped 1:1 to §5 data flows and §0.2 invariants I1–I10; §3.8 backpressure; §7.1 validation.

- [ ] **Step 1: conftest.py** — mirror `o3-block-tests/ICache/conftest.py` (import real pymtl3 first; local `sys.path` + dummy `o3`/`o3.interfaces` package bootstrap). Provide:
  - `make_l1dcache(**cfg_kwargs)` — DUT factory: `L1DCacheCL(...)`, `apply(DefaultPassGroup())`, `sim_reset()`. Small geometry for most tests (e.g. `cfg_l1d_size=512, cfg_assoc=2` → 4 sets) to make eviction deterministic; default geometry for realistic smoke.
  - `StubPL2(Component)` — scripted responder: accepts `l1d_pl2_load_req`/`l1d_pl2_store_req` into a list, responds with programmable latency (default 10 = `L2_HIT_LAT`-style), programmable `fault`, and scriptable `pl2_refill_push` sends (`PL2RefillPush`) honoring `rdy()` backpressure; records all forwarded requests for `want_refill`/unconditional-forward assertions.
  - `CtrlDriver(Component)` — issues `CacheCtrlCmd` sequences; `EvictSink`/`AckSink`/`RespSink` capture-list sinks (as in the ICache precedent).
  - `InputSource(Component)` — scheduled driver for every DUT CalleeIfcCL input, with `U(src.up_drive) < U(dut.up_once_*)` constraints so injection precedes classification.
- [ ] **Step 2: `test_l1dcache_cl.py` — the §5 flow suite.** Named tests map to spec §9's table (test IDs `LD-1x`…`LD-6x`, `LD-11x`, `LD-12x`):

| Tests | Spec flow | Key assertions |
|-------|-----------|----------------|
| `LD-1x` load hit | §5.1, I10 | response at accept + 1; `fault=0`; `cflow_hint` stamped from req; PLRU touched; no PL2 traffic |
| `LD-2x` load miss relay + refill | §5.2, P2, I3/I4 | `l1d_pl2_load_req.want_refill=True` in the accept cycle; resp relayed verbatim (`fault`, `cflow_hint` echo, I7); push allocates; subsequent access hits; data byte-exact |
| `LD-3x` store hit write-through | §5.3, P1, I1/I5 | `l1d_pl2_store_req` fired **regardless of hit** in the accept cycle; exactly `size` bytes merged locally; `lsq_dcache_store_resp` **only after** `l1d_pl2_store_resp` (no early complete) |
| `LD-4x` store miss → post-merge allocate | §5.4, P3, I4/I5 | zero array writes at miss; push carries post-merge content (allocated line includes the store bytes) |
| `LD-5x` push + same-cycle store (P4 race) | §5.5, I9 | store classifies as staged hit; merged bytes present at commit; same-cycle load/probe sees staged (merged) data; `want_refill=False` on the forwarded store |
| `LD-6x` NC/IO never-cached | §5.6, P5, I6 | `want_refill==False` on the forwarded access; no array write; no push follows; later VA probe of the region fires and returns `hit=False` |
| `LD-11x` two-phase probe | §3.3, P6, §5.x probe | Phase A/B pairing; staged-refill forwarding; NC probe always `hit=False` (CG-1); probe-key mismatch asserted; probe hits don't touch PLRU |
| `LD-12x` fault pass-through | I7 | PL2 fault appears verbatim on `LoadDCacheResp.fault`/`StoreDCacheResp.fault`; every hit path carries `fault=0` |

- [ ] **Step 3: `test_l1dcache_cbo_evict.py` — cbo / eviction / backpressure / geometry / invariants** (IDs `LD-7x`…`LD-10x`, `LD-13x`):
  - `LD-7x` cbo dual triggers (§5.7, §3.6): drive **both** triggers — store-channel `cbo_type` on `lsq_dcache_store_pa_req` and `cache_ctrl_cmd`. INVAL/FLUSH: line invalid + exactly one `evict_notify` + completion via `cache_ctrl_ack{tag}` (cmd trigger) or `lsq_dcache_store_resp` after PL2 resp (store trigger, no ack); CLEAN: local no-op (completion only, no notify, no array change); ZERO: ordinary store data (P3 path). Also: suppressed same-cycle refill commit (cbo wins), and cbo on absent line completes with no notify.
  - `LD-8x` PLRU eviction (§5.8, P7, I8): refill allocation dropping a valid victim → victim dropped clean (zero memory traffic), exactly one `evict_notify{victim line_addr}` on the commit cycle; refresh push of an existing line emits **no** notify.
  - `LD-9x` backpressure (§3.8, I10): full FIFO deasserts `l1d_pl2_*_resp.rdy()` and accept `rdy()`s (admission control); occupied `pending_refill` deasserts `pl2_refill_push.rdy()`; not-ready LSQ resp ports stall the drain; accept-vs-respond credit counter proves no request lost.
  - `LD-10x` geometry checks (I2, §7.1): `NumSets × CacheBlkSize > 4096` raises at construct; `L2_HIT_LAT < L1_HIT_LAT` raises; default 32 KiB/8-way (64 sets, exactly at the 4 KiB limit) constructs.
  - `LD-13x` invariant probes (I1–I10): run the §0.2 "Check" clauses as runtime assertions over the suite — `stores_accepted == stores_forwarded_to_pl2` (I1); data/tag write-site census (I3: only refill commit writes tags; only refill commit + store update-on-hit write data); `want_refill == False` whenever `memory_type != CACHEABLE` (I6); `evict_notify` count == departure count (I8); accept/respond credits (I10).

- [ ] **Step 4: Run the suite and iterate until GREEN**

```bash
cd src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache && python -m pytest -q -p no:pymtl3 -p no:hypothesis
```

Expected: PASS (one pytest process, suite dir only). Split further test modules here if a file exceeds ~500 lines (same naming pattern `test_l1dcache_*.py`).

**Acceptance criteria:** every row of spec §9's T1–T13 table and every §5 flow is covered by a named test (coverage map in the closing checklist); the P4 same-cycle race, NC/IO exclusion, I2 construct check, both cbo triggers, and `evict_notify` on eviction/inval/flush are each exercised; suite green.

---

## Task 7: PL2 Block Tests

**Files:**
- Create: `src/cpu/pyo3/pymtl3/o3-block-tests/PL2/conftest.py`
- Create: `src/cpu/pyo3/pymtl3/o3-block-tests/PL2/test_pl2_cache_cl.py`
- Create: `src/cpu/pyo3/pymtl3/o3-block-tests/PL2/test_pl2_mshr_wb.py`

**Spec coverage:** PL2 spec §5 flows 5.1–5.8, §9 verification obligations 1–11 (each maps to an invariant I1–I8 / rule P3/P4/P8), §3.10 arbitration, §4.2 timing contract, §7.1 validation.

- [ ] **Step 1: conftest.py** — same dummy-`o3` bootstrap as the ICache precedent. Provide:
  - `make_pl2(**cfg_kwargs)` — DUT factory (small geometry where possible: e.g. `cfg_pl2_size=4096, cfg_assoc=2` for eviction tests, `cfg_num_mshrs=1..2` for MSHR-full tests); `apply(DefaultPassGroup())`, `sim_reset()`.
  - `StubL1D(Component)` — test-side requester speaking §1.1–1.5 verbatim: scripted load/store requests with correct `want_refill` discipline (`True` only on cacheable misses; `False` for NC/IO and L1D-hit stores), consumes `pl2_refill_push` under its own `rdy()` backpressure (test-controlled), records responses.
  - `StubMem(Component)` — scriptable memory on §1.6–§1.7: zero-latency FIFO or per-id scripted latency, backing store dict, injectable `error` per request class/id; asserts unmatched-id responses; traces `pl2_mem_req` for ordering/counter assertions.
  - `CtrlDriver`, `InputSource`, capture sinks as in Task 6.
- [ ] **Step 2: `test_pl2_cache_cl.py` — the §5 flow suite** (IDs `P2-1x`…`P2-4x`, `P2-7x`, `P2-8x`):

| Tests | Spec flow | Key assertions |
|-------|-----------|----------------|
| `P2-1x` load miss → fill → push → resp | §5.1 | one MSHR (LOAD class) from accept; exactly one `pl2_mem_req{size=64, is_write=0}`; push carries byte-exact post-fill line (I2/I3 field equality at enqueue); resp at `max(fill+1, N+L2_HIT_LAT)` with `cflow_hint` echo; MSHR frees after `resp_issued`+`push_done` |
| `P2-2x` coalesced misses | §5.2, I5 | load+load same line → one MSHR, two waiters (own `idx/is_frag1/cflow_hint/want_refill`), ONE push (`want_refill` dedup); store to a LOAD-MSHR line does NOT coalesce (second serialized MSHR); ≤ 1 unanswered mem request per `line_addr` (trace check) |
| `P2-3x` store miss → fetch → merge → push → complete | §5.3, P3/I3 | allocate-and-merge; pushed line includes the store (byte-exact post-merge); `l1d_pl2_store_resp` only after merge + push ACCEPT |
| `P2-4x` store hit, `want_refill=False` | §5.4 | merge commits (`dirty=1`); response at `N + L2_HIT_LAT`; **NO push issued** (suppression policy) |
| `P2-7x` NC/IO one-shot | §5.7, I4/P5 | exactly ONE access-sized mem request per access (counters), 0 pushes, 0 array writes, `want_refill==False` assertion at intake; NC and IO identical at the cache level; no MSHR allocated |
| `P2-8x` refill-push backpressure | §5.8 | held `pl2_refill_push.rdy()` stalls MSHR retirement (`PUSH_PENDING`) and store completions without loss; upsert absorbs repeats; one push/cycle drain on release; I7 floor still holds |

- [ ] **Step 3: `test_pl2_mshr_wb.py` — MSHR / writeback / cbo / arbitration / fault / timing** (IDs `P2-5x`, `P2-6x`, `P2-9x`…`P2-13x`):
  - `P2-5x` dirty eviction writeback (§5.5, I1/I6): dirty victim → capture before install, exactly one `is_write, size=64` request; clean victim → zero memory traffic; re-request of the victim line shows WB-before-FILL on the mem port; array write ordered after capture.
  - `P2-6x` cbo reactions + dual trigger (§5.6, §3.7, P8): drive **both** triggers. INVAL on a dirty line → data dropped with **no** writeback (legality check), queued pushes for the line suppressed; CLEAN → writeback + line stays valid + dirty cleared; FLUSH → writeback + invalid; idempotence (repeat ops = no-op); `cache_ctrl_ack.tag` echo fired only after writeback ACCEPT; command on absent line completes immediately; maintenance never consumes `data`, never allocates an MSHR, never pushes.
  - `P2-9x` `L2_HIT_LAT` timing contract (§4.2, I7): hit resp at exactly accept + `L2_HIT_LAT` (cycle-count assertion); fill resp at `max(fill+1, N+L2_HIT_LAT)`; store-with-`want_refill` resp additionally waits for push accept; construct-time `L2_HIT_LAT ≥ L1_HIT_LAT` failure test.
  - `P2-10x` mem-port arbitration (§3.10): WB-credit priority under a dirty-eviction flood (WB buffer never overflows; fills still issue within the fairness window — ≥ 1 per 3-cycle window per backlogged class); one request/cycle; per-line serialization (I5/I6).
  - `P2-11x` backpressure (§3.2/§2.5/§9.9): MSHR-full and MaxWaiters-overflow deassert intake `rdy()` and retry without loss; NC-slot-full likewise; `pl2_mem_resp` slot-busy `rdy()`.
  - `P2-12x` fault propagation (§3.9): `error=1` on fill → `fault=1` + `data=0` on **every** waiter resp (both channels), no install, no push; NC/IO error → `fault=1`; writeback error → `state_wb_err_sticky` set, flow continues.
  - `P2-13x` reset + validation (§6.3/§7.1): post-reset state table (all invalid, empty buffers, first cycle all `rdy()` asserted, first access misses); every §7.1 constraint's failure mode raises.

- [ ] **Step 4: Run the suite and iterate until GREEN**

```bash
cd src/cpu/pyo3/pymtl3/o3-block-tests/PL2 && python -m pytest -q -p no:pymtl3 -p no:hypothesis
```

Expected: PASS (one pytest process, suite dir only). Split additional `test_pl2_*.py` modules here if files grow past ~500 lines.

**Acceptance criteria:** every §5 flow 5.1–5.8 and every §9 obligation 1–11 has a named test (coverage map below); coalesce matrix (load+load coalesces, load+store serialized, NC never) asserted; INVAL dirty-drop legality + push suppression verified; suite green.

---

## Task 8: Checklist Sign-Off

**Files:**
- Modify: any of the four implementation/interface files and test files as needed

**Spec coverage:** `.trae/skills/pymtl3-modeling/CL_MODELING_CHECKLIST.md` (all sections + Additional Checker Rules); L1D spec §8 / PL2 spec §8 (CL conventions); L1D spec §9 / PL2 spec §9 (verification hooks).

- [ ] **Step 1: Run the CL static checker on every new module**

```bash
cd src/cpu/pyo3/pymtl3 && python -m pymtl3.cl_checker o3/l1dcache_cl.py o3/pl2_cache_cl.py o3/interfaces/l1d_pl2_ifc.py o3/interfaces/cache_ctrl_ifc.py
```

Expected: no errors. Fix any R14/R14a/R14b (single-writer discipline), R16/R18 (interface calls in `@update_ff`), R19/R20 (callee buffering / `rdy()` guards), R23 (bounded loops), R24 (fixed-size arrays), R26/R27 (Callee/CallerIfcCL with `rdy()`), R28 (`@dataclass` everywhere), R29 (no unused ports — the reserved ifetch ports are documented-in-header, not declared), R17 (reset completeness), R_VAR (`state_`/`pending_`/`next_` prefixes), R31 (`cfg_` prefix) violations. Document the intentional "Parallel scan: OK for small N" header exceptions (MSHR CAM / push upsert / waiter insert, PL2 spec §2.2/§8).
- [ ] **Step 2: Run both block-test suites (one process per suite dir)**

```bash
cd src/cpu/pyo3/pymtl3/o3-block-tests/L1DCache && python -m pytest -q -p no:pymtl3 -p no:hypothesis
cd src/cpu/pyo3/pymtl3/o3-block-tests/PL2 && python -m pytest -q -p no:pymtl3 -p no:hypothesis
```

Expected: PASS, both.
- [ ] **Step 3: Walk `CL_MODELING_CHECKLIST.md` end-to-end** and check every item: state-update discipline (single `@update_ff` mutator; `@update_ff` never clears Layer-4 `pending_*`), constraint discipline (same-cycle `M<U`/`U<U` only — no cross-cycle constraint anti-pattern), no `tick()` override, algorithmic-complexity items, data-structure items (fixed arrays, power-of-2 modulo), interface items, data-type items (explicit ranges/enums), reset items, dead-code items, documentation items (module headers with purpose/contract/invariants; "why" comments citing spec sections). Sign-off items 1–2 and 4 (checker, pytest, review) must be checked; item 3 (`linetrace=True`) is a smoke run of the suites with tracing enabled; item 5 (RTL-designer skill) is explicitly out of this round's scope (CL block round).
- [ ] **Step 4: `run_pyo3_checker.sh` applicability check (recorded, not run).** `run_pyo3_checker.sh` is **not** the static checker: it launches the full-stack gem5 run (`build/RISCV/gem5.debug configs/example/pyo3_with_checker.py` with the Checker CPU on hello-world). It requires TB wiring (`O3CoreBareMetalTbCL` / O3↔PL2 wiring), which both specs put out of scope this round (L1D §10, PL2 §10). Therefore it is **not applicable** to this round's sign-off; note this in the completion report and leave it for the TB-rewire milestone.
- [ ] **Step 5: Final consistency sweep against the specs.** Re-read L1D spec §0/§1 and PL2 spec §0/§1 and confirm the implementation's port census, field lists, and P1–P8 behaviors match verbatim (the specs win over the plan on any divergence). Confirm the legacy `pymtl3/pl2_cache.py` and its three importers are untouched.

**Acceptance criteria:** checker clean (or waivers documented per repo policy), both suites green, checklist fully reviewed with out-of-scope items annotated (RTL conversion review deferred), `run_pyo3_checker.sh` disposition recorded.

---

## Spec Coverage Checklist

| Spec section (L1D / PL2) | Plan task | Tests |
|--------------------------|-----------|-------|
| §1 interfaces: 7 LSQ ports (frozen census, ADR 0044) | T2 | LD-1x…LD-7x, LD-11x, LD-12x |
| §1 interfaces: 5 L1D↔PL2 ports (shared contract) | T1, T2, T4 | LD-2x…LD-5x, P2-1x…P2-4x |
| §1 interfaces: cache_ctrl / evict_notify | T1, T2, T3 | LD-7x, LD-8x |
| §1 interfaces: PL2 mem port (§1.6–1.7) + reserved §1.10 | T4 | P2-1x, P2-5x, P2-7x, P2-10x |
| §0.2 I1 write-through / I5 update-on-hit | T2, T3 | LD-3x, LD-13x |
| §0.2 I2 no-alias VIPT | T2 | LD-10x |
| §0.2 I3/I4 no-MSHR, push-only fills | T2, T3 | LD-2x, LD-4x |
| §0.2 I6 NC/IO exclusion (L1D) / I4 one-shot (PL2) | T3, T5 | LD-6x, P2-7x |
| §0.2 I7 fault pass-through (L1D) / §3.9 faults (PL2) | T3, T5 | LD-12x, P2-12x |
| §0.2 I8 evict_notify completeness | T3 | LD-8x, LD-13x |
| §0.2 I9 / P4 same-cycle ordering | T2, T3 | LD-5x |
| §0.2 I10 response completeness | T2, T3 | LD-1x, LD-9x, LD-13x |
| §0.3 P1 write-through / P3 post-merge push | T3, T5 | LD-3x, LD-4x, P2-3x |
| §0.3 P2 fill ownership / P6 probes invisible / P7 clean drop | T2, T3, T4 | LD-2x, LD-8x, P2-1x |
| §0.3 P8 PL2 cbo reactions | T5 | P2-6x |
| §3.4 refill staged / §3.6–3.7 cbo + eviction (L1D) | T3 | LD-5x, LD-7x, LD-8x |
| §3.1–3.4 load/MSHR/fill/relay (PL2) | T4 | P2-1x, P2-2x, P2-9x |
| §3.5–3.6 store path + push queue (PL2) | T5 | P2-3x, P2-4x, P2-8x |
| §3.8 NC/IO one-shot (PL2) | T5 | P2-7x |
| §3.10 mem-port arbitration | T5 | P2-10x, P2-5x |
| §4.2 `L2_HIT_LAT` contract / §4 timing | T4 | P2-9x |
| §5 data flows (all, both specs) | T6, T7 | LD-1x…LD-8x, P2-1x…P2-8x |
| §6 reset + FSMs | T2, T4, T5 | LD-10x (reset smoke), P2-13x |
| §7 parameters + validation | T2, T4 | LD-10x, P2-13x |
| §8 CL conventions / checklist | T2–T5, T8 | checker + sign-off |
| §9 verification obligations 1–11 (PL2) | T7 | P2-1x…P2-13x |

---

## Open questions / spec ambiguities

Nothing blocking: every item below carries a plan resolution that stays within both specs' §0/§1 behavior; implementers should confirm the typing/notation rulings at review. **No behavior is invented** — where the specs are silent or disagree on notation, the value semantics defined in the specs' prose (§0.1/§0.2) are used.

1. **`L1DPL2LoadReq` field order differs between the two specs.** L1D spec §1.8 lists `…, memory_type, cflow_hint, want_refill`; PL2 spec §1.1 lists `…, memory_type, want_refill, cflow_hint`. The field **sets are identical** and both specs claim the §1 contract is "shared verbatim". Resolution: PL2 §1.1 order (matches this plan's File Structure contract), all fields keyword-defaulted so either spec's call style compiles; semantics unchanged. (L1D spec §1 preamble / §11.1 deviation check applies.)
2. **`CacheCtrlCmd.op` width: 3 (L1D §1.13) vs 2 (PL2 §1.8).** Both agree on the values and their `CboType` numbering (`INVAL=1, CLEAN=2, FLUSH=3`; `NONE`/`ZERO` invalid, asserted). Resolution: Python `int` with an intake assert `op ∈ {1,2,3}` (the behavioral rule both specs state); the width column is a hardware-range note only.
3. **`CacheCtrlCmd.tag` width: unspecified "ack key" (L1D §1.13) vs 16 bits (PL2 §1.8).** Resolution: `tag: int` masked `_u16`, echoed verbatim on `CacheCtrlAck` (both specs agree on echo semantics).
4. **`line_addr` width on the shared control/refill ports: `AddrWidth` (L1D §1.12–§1.15, with `line_addr & (CacheBlkSize-1) == 0` asserted) vs `LineAddrWidth` (PL2 §1.5/§1.8) — while PL2's own definition of `line_addr` is `phys_addr & ~(CacheBlkSize-1)` (PL2 §0.1), which is a byte address.** Resolution: carry the **64B-aligned byte address** everywhere (the form both §0.1 concept tables define and L1D's intake assert requires); treat PL2's `LineAddrWidth` width column as the count of significant address bits, not a different encoding.
5. **Dataclass home for the memory port (`PL2MemReq`/`PL2MemResp`).** PL2 spec §1 preamble assigns §1.1–1.5 to `l1d_pl2_ifc.py` and `CacheCtrlCmd` to `cache_ctrl_ifc.py`, but names no home for the §1.6–1.7 memory-port dataclasses (the specs name only the ports `pl2_mem_req`/`pl2_mem_resp`). Field lists are unambiguous and match `PL2MemReq{paddr, size, is_write, data, id, memory_type}` / `PL2MemResp{id, data, error}` exactly. Resolution: define them as module-level dataclasses in `pl2_cache_cl.py` (keeping the File Structure's "exactly these new files" constraint); the PL2 test stub imports them from there. If a later round wants a `pl2_mem_ifc.py`, it is a pure move.
6. **PL2 §3.2 second-bullet wording: "no other-class MSHR on this line OR it may retire first".** "It may retire first" is not decidable at allocation time. The normative prose immediately below is implementable and takes precedence: a second (other-class) MSHR for a tracked line **may be allocated**, but its memory request issues only after the first entry for that line has completed (preserving I5 one-outstanding-transaction-per-line and I6 writeback-before-refill). Implement per that prose; do not attempt a retire-order prediction.
