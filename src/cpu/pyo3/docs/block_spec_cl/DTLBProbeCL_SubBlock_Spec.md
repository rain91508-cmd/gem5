# DTLBProbeCL — DTLB Translation + VIPT Speculative L1 Probe Sub-Block Spec

> **Parent spec:** [LSQ_Block_Spec.md](LSQ_Block_Spec.md)
> **ADRs:** [ADR 0015 — VIPT speculative L1 load](../superpowers/o3_execute/adr/0015-vipt-speculative-l1-load.md)
> **CONTEXT.md:** [VIPT speculative L1 load](../superpowers/o3_execute/CONTEXT.md), [Physical-address dependency checking](../superpowers/o3_execute/CONTEXT.md)

The DTLBProbeCL is a sub-block of the LSQ responsible for DTLB translation and VIPT speculative L1 D-Cache probing. It manages in-flight translation state, sends DTLB requests with virtual addresses, sends speculative L1 probes (VA-indexed), and routes physical addresses back for tag comparison and re-issue.

---

## 1. Interfaces

### 1.1 LSQ Parent → DTLBProbe: Translation Request (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `translate_req` | `tag: int, vaddr: int, tid: int, is_load: bool, force_virt: bool = False` | Request DTLB translation + speculative L1 probe. `tag` = LQ index (loads) or LQSize+SQ index (stores). `force_virt` (ADR 0039) overrides the CSR-derived `VMContext.force_virt` so the TB walker keys on it for hlv/hsv. **Probe groups (2026-09-30, Q1-1/G7):** requests issue as per-consumer **probe groups** — the LQ VA-probe group is `DcacheReadPorts` (= 3) wide and the SQ VA-probe group is `storeAddrPorts` (= 2) wide (independent groups, LSQ_Block_Spec.md §1.6). The shared DTLB serves `min(DTLBPorts, count)/cycle` (`DTLBPorts` is a TRUE service width, upper bound = 5 = `LoadPorts + storeAddrPorts`); excess slots wait in place and retry. |

### 1.2 DTLBProbe → DTLB: DTLB Request (CallerIfcCL)

| Signal | Width | Description |
|--------|-------|-------------|
| `dtlb_req(tag, vaddr, tid, is_load)` | — | DTLB translation request (VA → PA). **ADR 0039:** the request carries a per-request self-contained VM context (`LSQToDTLBReq` extended with size/cur_priv/MPRV/MPP/SUM/MXR/v/force_virt/satp/vsatp/hgatp/hade_m/hade_h). |

### 1.3 DTLB → DTLBProbe: DTLB Response (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `dtlb_resp` | `tag: int, paddr: int, fault: FaultInfo, miss: bool` | DTLB response. `miss=True` → page walk in progress; `fault` is a **fault descriptor** (ADR 0039) — `fault.fault_code` (mcause 12/13/15 single-stage, 0x14–0x17 two-stage), `fault_addr` (mtval), `fault_addr2` (mtval2), `fault_inst` (htinst/mtinst). The bare `fault:int` is replaced; `fault_code!=0` → translation fault. The TB MMU must emit at most one `dtlb_resp` per cycle. |

### 1.4 DTLBProbe → D-Cache: Speculative L1 Probe (CallerIfcCL)

| Signal | Width | Description |
|--------|-------|-------------|
| `dcache_va_probe_req(tag, vaddr)` | — | Speculative L1 probe with VA (cycle N, no refill) |
| `dcache_va_probe_pa(tag, paddr)` | — | PA for L1 tag comparison (cycle N+1, if DTLB hit) |

### 1.5 D-Cache → DTLBProbe: L1 Probe Response (CalleeIfcCL)

| Method | Args | Description |
|--------|------|-------------|
| `dcache_va_probe_resp` | `tag: int, hit: bool, data: int` | L1 probe result. `hit=True` → data available; `hit=False` → L1 miss (no data). |

### 1.6 DTLBProbe → LSQ Parent: Translation Result (CallerIfcCL)

| Signal | Width | Description |
|--------|-------|-------------|
| `translate_result(tag, paddr, fault, l1_hit, l1_data)` | — | Translation + L1 probe result. If `l1_hit=True` → load data available (bypass L2). If `l1_hit=False` → parent sends `dcache_pa_req`. `fault` is a **fault descriptor** (ADR 0039); `fault.fault_code!=0` → translation fault. |

---

## 2. Internal State

| Variable | Type | Description |
|----------|------|-------------|
| `state_in_flight[tag]` | dict | In-flight translations: `{vaddr, tid, is_load, l1_probed, l1_hit, l1_data}` per tag |
| `state_pending_pa[tag]` | dict | PA awaiting L1 tag comparison: `{paddr, fault, miss}` per tag |
| `state_next_tag` | int | Round-robin tag allocation (if needed) |

---

## 3. Functionalities

### 3.1 `translate_req(tag, vaddr, tid, is_load)` — Translation + Speculative L1 Probe

1. Save in-flight entry: `state_in_flight[tag] = {vaddr, tid, is_load}`
2. Send DTLB request: `dtlb_req(tag, vaddr, tid, is_load)`
3. Send speculative L1 probe: `dcache_va_probe_req(tag, vaddr)`

### 3.2 `dtlb_resp(tag, paddr, fault, miss)` — DTLB Response

1. If `miss=True`: page walk in progress — keep entry in-flight, wait for re-response
2. If `fault!=0`: translation fault — send `translate_result(tag, paddr=0, fault, l1_hit=False, l1_data=0)` to parent
3. If `miss=False, fault=0`: translation complete
   - If L1 probe was sent (cycle N): send PA for tag comparison: `dcache_va_probe_pa(tag, paddr)`
   - Save PA: `state_pending_pa[tag] = {paddr}`

### 3.3 `dcache_va_probe_resp(tag, hit, data)` — L1 Probe Response

1. If `hit=True`: L1 hit! Send `translate_result(tag, paddr, fault=0, l1_hit=True, l1_data=data)` to parent
2. If `hit=False`: L1 miss. Send `translate_result(tag, paddr, fault=0, l1_hit=False, l1_data=0)` to parent (parent will send `dcache_pa_req`)

> **Registered single-slot result output + same-cycle arbitration (2026-08-14, round-3 fix):** `translate_result` is a **registered, single-slot** output — staged in `up_process` (`pending_result_*`), committed by `@update_ff`, fired by `up_fire_result` (one result per cycle). When a DTLB fault/miss-recovery result and an L1 probe result for **different** entries arrive in the same cycle, the **DTLB result takes the slot** (block order in `up_process`) and the **L1 result is deferred**, not dropped: it is latched in the entry (`l1_result_ready`) and staged by a drain pass at the top of `up_process` whenever the slot is free (held in the entry, `result_sent=False`). The slot is released at the cycle boundary by `up_clear`. Without this arbitration, the L1 path would overwrite the DTLB fault, silently dropping it (store page fault lost → ROB stall → TIMEOUT).

> **SUPERSEDED (2026-09-30, Q1-1/G9 — multi-slot result):** the registered single-slot output above is superseded by a **multi-slot `translate_result`** — ≥ `DTLBPorts` pending result slots/cycle (coupling constraint, LSQ_Block_Spec.md §1.6/§7). Per-slot arbitration semantics are preserved: when more results contend than slots, DTLB fault/miss-recovery results take slots before deferred L1 results (same block order as `up_process`); deferred L1 results stay latched (`l1_result_ready`) and drain when slots free — delay, never drop.

### 3.4 DTLB Miss Recovery

If DTLB misses (multi-cycle page walk):
1. L1 probe fails (no PA at cycle N+1 for tag comparison)
2. D-Cache returns `hit=False` (or no response — needs timeout)
3. When DTLB finally returns PA: send `translate_result(tag, paddr, fault=0, l1_hit=False, l1_data=0)` — parent re-issues via `dcache_pa_req`

---

## 4. Timing

| Scenario | Latency |
|----------|---------|
| DTLB hit + L1 hit | 1 cycle (DTLB_CYCLES, parallel access) |
| DTLB hit + L1 miss | 1 cycle + L2 latency (parent sends dcache_pa_req) |
| DTLB miss | DTLB_miss_latency + 1 cycle (re-issue) |

---

## 5. Simplifications (TODO)

- ~~Single DTLB port~~ **SUPERSEDED (2026-09-30, Q1-1/G7):** `DTLBPorts` is a TRUE per-cycle service width — the shared DTLB serves `min(DTLBPorts, count)` requests/cycle (three-way shared: LQ demand, SQ demand/re-translate, eager scans; LSQ_Block_Spec.md §1.6). Upper bound = `LoadPorts + storeAddrPorts` = 5. The `DTLBPorts=1` legacy default is superseded (LSQ_Block_Spec.md §7).
- DTLB miss modeled as multi-cycle latency (no page walk FSM)
- ~~No split/unaligned translation~~ — **IMPLEMENTED** (parent issues two translate_reqs, ADR 0005/0022)
- ~~No TLBI invalidation handling~~ — **IMPLEMENTED** (stale re-translation wired, ADR 0021 C3)
