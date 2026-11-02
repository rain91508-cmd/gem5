# CacheCtrl Block (CacheCtrlCL) — Block Specification

> **Parent spec:** none (standalone coordinator; serves [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §1.13–1.15 and [PL2_Block_Spec.md](PL2_Block_Spec.md) §1.8–1.9)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md), [PL2_Block_Spec.md](PL2_Block_Spec.md), [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md)
> **gem5 reference:** `src/mem/cache/cache.cc` / `src/mem/cache/base.hh` (cache-maintenance packet path), `src/cpu/o3/lsq_unit.cc` (snoop/release path)
> **Implementation:** `pymtl3/o3/cache_ctrl_cl.py` (Next-State Pattern, 5-layer CL)
> **Interfaces:** `pymtl3/o3/interfaces/cache_ctrl_ifc.py` (frozen: `CacheCtrlCmd`, `CacheCtrlAck`, `EvictNotify`)
> **ADRs:** [ADR 0018 — cbo as store](../superpowers/o3_execute/adr/0018-cbo-as-store.md), ADR 0016/0021 (violation + ReExec — why the v1 `snoop_inv` is not a release consumer)

`CacheCtrlCL` is the centralized release/cbo coordinator of the D-side cache hierarchy. It sits between the cache blocks (L1D, PL2) and the release/cbo consumers. It owns two independent paths: the **release path** — every L1D line departure reported on `evict_notify` is forwarded, in order, on `release` toward the LSQ; and the **cmd path** — one `cache_ctrl_cmd` at a time is fanned out verbatim to both cache targets and completes with one aggregated `cache_ctrl_ack` after BOTH targets ack. The single most important behavioral contract: **every accepted `evict_notify` becomes exactly one ordered `release`, and every accepted `cache_ctrl_cmd` becomes one identical command at each target plus exactly one aggregate ack echoing the command's tag.**

**Self-contained: every rule needed to implement this block is stated here.** Sub-block inventory: the release queue, the command record, and the ack aggregation are specified inside this document (§2/§3); the cache-side reaction tables are cross-referenced only (L1D spec §3.6, PL2 spec §3.7); the release consumer (LSQv2) and the cbo trigger source are cross-referenced only (§10).

> **Architectural context (restated rulings):**
>
> - **Release edge is TB-sunk in v1 (normative; user ruling 2026-11-01):** the v1 LSQ has NO correct consumer for `release` — the v1 `snoop_inv` carries ADR 0016/0021 violation+ReExec semantics (the wrong signal), and RAR `released` marking is LSQv2-only (LSQv2 §3.2 E1). This round the TESTBENCH sinks `release`; the block still behaves exactly as the producer (I1: forward every accepted `evict_notify`, in order, registered, 1/cycle, rdy backpressure). Re-entry: LSQv2 cutover rewires `release` to LoadQueueRAR.
> - **Store-channel cbo stays dual-triggered at the caches (normative; user ruling 2026-11-01):** the `cbo_type` field of the LSQ store channel remains a dual trigger of the L1D/PL2 local reaction tables (L1D spec §3.6, PL2 spec §3.7). CacheCtrl is NOT a cbo trigger source this round beyond its own command port; cbo trigger sources beyond the cmd port are out of scope (§10).
> - **One command at a time (normative; user ruling 2026-11-01):** at most one command is dispatched to the targets at a time; the SAME command (identical `op`/`line_addr`/`tag`) is fanned to BOTH targets; the aggregated ack fires only when BOTH targets have acked, echoing the command's tag. A not-implemented icache target is reserved (§1.9).

## 0. Concepts and Invariants (normative)

### 0.1 Concept Table

| Concept | Definition |
|---------|------------|
| Line departure | Any L1D line leaving the arrays (PLRU eviction or cbo invalidation) — indistinguishable on `evict_notify` by design (L1D spec §1.15, I8). |
| `EvictNotify` | `{line_addr: int}` — 64B-aligned byte address of the departed line (`cache_ctrl_ifc.py`). Rides `evict_notify` (in) and `release` (out). |
| `CacheCtrlCmd` | `{op: int, line_addr: int, tag: int}` — one maintenance command; `op ∈ {INVAL=1, CLEAN=2, FLUSH=3}` (`CboType` numbering; `NONE`/`ZERO` invalid, asserted); `tag` is the 16-bit opaque ack key. |
| `CacheCtrlAck` | `{tag: int}` — completion; echoes `CacheCtrlCmd.tag` verbatim. |
| Aggregate ack | The single `cache_ctrl_ack{tag}` this block emits per command, after BOTH target acks (I4). |
| Command record | The one-entry in-flight command state (`state_cmd`, §2.2): the command being fanned out plus its per-target `sent_*`/`acked_*` flags. |
| Target set | The fan-out destinations of `cache_ctrl_cmd_l1d` / `cache_ctrl_cmd_pl2` (L1D and PL2). The icache target is reserved (§1.9). |

### 0.2 Invariants

- **I1 (release FIFO, exactly once)** — Every accepted `evict_notify` is forwarded on `release` exactly once, in accept order, at most one per cycle, registered (≥ accept + 1). *Check:* the `release` trace is a permutation of the `evict_notify` trace with identical order and no duplicates; delivery never precedes accept + 1.
- **I2 (one command at a time)** — At most one command is dispatched to the targets at a time; a second accepted command buffers at the intake until the in-flight one's aggregate ack retires. *Check:* the per-target command traces never contain two entries whose lifetimes overlap the dispatch→aggregate window.
- **I3 (fan-out identity)** — Both targets receive byte-identical `CacheCtrlCmd` (same `op`, `line_addr`, `tag`) for every command. *Check:* field equality between the `cache_ctrl_cmd_l1d` and `cache_ctrl_cmd_pl2` traces.
- **I4 (aggregate ack, tag echo)** — Exactly one `cache_ctrl_ack` per command; it fires only after BOTH targets have acked; its `tag` echoes the command's `tag`; an ack whose tag does not match the in-flight command, or an ack with no command in flight, is a protocol error (asserted). *Check:* the `cache_ctrl_ack` trace has exactly one entry per command with `tag` equal to the command's; the ack counters (`acked_l1d`, `acked_pl2`) are both set at fire time.
- **I5 (op domain)** — `op ∈ {INVAL=1, CLEAN=2, FLUSH=3}` and `line_addr` is 64B-aligned on every accepted command; asserted at intake. *Check:* intake assertion; illegal values raise.
- **I6 (reset)** — Reset drops all queued releases, buffered intake, and the in-flight command record; nothing stale is forwarded or acked after reset. *Check:* post-reset `release`/`cache_ctrl_ack` traces are empty until new traffic is accepted; all intake `rdy()`s assert after reset.

## 1. Interfaces and Signals

Notation:

- `AddrWidth = 64`, `CacheBlkSize = 64`, `TagWidth = 16` (ack key width)
- `ReleaseQueueDepth = 8` (default; §7)

All combinational signals are resolved within one CL cycle (`@update_once`). Registered signals are latched at the cycle boundary (`@update_ff`). Every `CalleeIfcCL` port buffers into `pending_*` (Layer 1); every `CallerIfcCL` call is issued from `@update_once` (Layers 2–4) only — never from `@update_ff`. The ack intake is REGISTERED (recv → `@update_ff` flag; §4.3) so no `M(recv) < U(...)` constraints exist on this block and the TB wiring cannot close a same-tick scheduling loop through the targets' ack producers.

### 1.1 L1D → CacheCtrl: `evict_notify` (CalleeIfcCL, `EvictNotify`, Registered intake)

One line departure per accept (L1D emits at most one per cycle; L1D spec §1.15). Buffered into `pending_evict` and enqueued to the release queue at the next edge (§3.1). `rdy()` = intake slot free AND release-queue room at the next edge (§3.5).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `line_addr` | `AddrWidth` | 64B-aligned byte address of the departed line (asserted). Voluntary (PLRU) and involuntary (cbo) departures are indistinguishable (L1D I8). |

> **Latency rationale:** registered intake (Layer 1) decouples the accept from the `release` edge; the FIFO absorbs bursts while `release` is backpressured without ever dropping a departure (I1).

### 1.2 CacheCtrl → LSQ (release consumer): `release` (CallerIfcCL, `EvictNotify`, Registered delivery)

The release feed — the producer side of the LSQv2 LoadQueueRAR `released` marking (LSQv2 §3.2 E1). **v1: the TESTBENCH sinks this port** (restated ruling above); the block behaves as the producer regardless. Issued from the release-queue drain `@update_once` (one call per cycle, guarded by `rdy()`), FIFO order.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `line_addr` | `AddrWidth` | The departed line, verbatim from the accepted `EvictNotify`. |

> **Latency rationale:** registered delivery (accept + 1 at the earliest): the notification certifies a completed departure already one cycle late at L1D (L1D spec §1.15), so the coordinator adds only its queue transit; the FIFO drain keeps ordering exact under backpressure.

### 1.3 Cbo trigger source / TB → CacheCtrl: `cache_ctrl_cmd` (CalleeIfcCL, `CacheCtrlCmd`, Registered intake)

The control-plane maintenance entry point (the cmd port; the store-channel `cbo_type` trigger is NOT routed here — restated ruling). One command accepted per cycle into `pending_ctrl_cmd`; the command record loads at the next edge (§3.2). Intake asserts I5 (`op` domain, `line_addr` alignment).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `op` | 2 | `INVAL=1`, `CLEAN=2`, `FLUSH=3`. `NONE`/`ZERO` invalid (asserted; I5). |
| `line_addr` | `AddrWidth` | 64B-aligned target line (asserted; I5). |
| `tag` | `TagWidth` = 16 | Opaque ack key; echoed verbatim on the aggregate `cache_ctrl_ack` and on both fan-out copies (I3/I4). |

> **Latency rationale:** registered intake; dispatch to the targets starts at accept + 1 (the command record loads at the edge), which keeps "one command at a time" bookkeeping in a single `@update_ff`-owned record.

### 1.4 CacheCtrl → L1D: `cache_ctrl_cmd_l1d` (CallerIfcCL, `CacheCtrlCmd`, Registered dispatch)

Fan-out copy of the in-flight command toward L1D (reactions: L1D spec §3.6). Issued from `up_once_cmd` once per command, per-target `rdy()`-guarded; the dispatch is independent of the PL2 copy (each channel stalls on its own backpressure).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `op` / `line_addr` / `tag` | as §1.3 | Byte-identical copy of the command (I3). |

> **Latency rationale:** registered dispatch (accept + 1 or later) — the record's `sent_l1d` flag is set on the issue edge so a stalled target cannot cause a double dispatch.

### 1.5 CacheCtrl → PL2: `cache_ctrl_cmd_pl2` (CallerIfcCL, `CacheCtrlCmd`, Registered dispatch)

Fan-out copy toward PL2 (reactions: PL2 spec §3.7). Identical contract to §1.4 with the `sent_pl2` flag.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `op` / `line_addr` / `tag` | as §1.3 | Byte-identical copy of the command (I3). |

> **Latency rationale:** as §1.4; independent per-target backpressure keeps one slow target from blocking the other's dispatch (the aggregate still waits for both, §3.3).

### 1.6 L1D → CacheCtrl: `cache_ctrl_ack_l1d` (CalleeIfcCL, `CacheCtrlAck`, Registered intake)

L1D's completion ack (L1D spec §1.14). Buffered into `pending_ack_l1d`; folded into `state_cmd.acked_l1d` at the next edge (registered intake, §4.3). An ack whose `tag` does not match the in-flight command's tag, or an ack with no command in flight, is a protocol error (asserted; I4).

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `tag` | `TagWidth` = 16 | Echo of the command's `tag`; asserted equal to the in-flight tag. |

> **Latency rationale:** registered intake deliberately avoids an `M(recv) < U(up_once_cmd)` constraint — such a constraint would close a scheduling loop through the target's ack producer in the TB wiring (the target's `M(cache_ctrl_cmd) < U(target)` chain), and the one-cycle fold is negligible against the targets' own reaction latency.

### 1.7 PL2 → CacheCtrl: `cache_ctrl_ack_pl2` (CalleeIfcCL, `CacheCtrlAck`, Registered intake)

PL2's completion ack (PL2 spec §1.9; may lag L1D's arbitrarily — writeback-gated). Identical contract to §1.6 with `pending_ack_pl2` / `acked_pl2`.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `tag` | `TagWidth` = 16 | Echo of the command's `tag`; asserted equal to the in-flight tag. |

> **Latency rationale:** as §1.6.

### 1.8 CacheCtrl → consumer: `cache_ctrl_ack` (CallerIfcCL, `CacheCtrlAck`, Registered delivery)

The aggregated completion — one per command (I4). Issued from `up_once_cmd` when BOTH registered ack flags are set and the consumer's `rdy()` allows; the command record retires at the issue edge.

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `tag` | `TagWidth` = 16 | The command's `tag` (echo). |

> **Latency rationale:** the aggregate cannot precede its slowest target ("ack ⇒ both done" stays exact); a backpressured consumer holds completion and therefore the next command (I2), never a re-ack.

### 1.9 Reserved — instruction-cache target (NOT implemented this round)

CacheCtrl is designed I+D capable (a future icache maintenance client may share the fan-out). This round is **D-side only**. The following port names are RESERVED and MUST NOT appear in the implementation until the instruction-side block spec instantiates them:

| Reserved port | Intended transport | Status |
|--------|-------|-------------|
| `cache_ctrl_cmd_icache` | CallerIfcCL (CacheCtrl → icache) | Reserved; same `CacheCtrlCmd` shape; a third `acked_icache` leg joins the aggregate (all targets must ack). |
| `cache_ctrl_ack_icache` | CalleeIfcCL (icache → CacheCtrl) | Reserved; ditto. |

### 1.10 Completeness sweep

Every wire/method on the block boundary appears exactly once above: 1.1–1.2 (release path), 1.3–1.8 (cmd path), 1.9 (reserved, unused in this configuration). There is no other external wire: the store-channel `cbo_type` trigger stays at the caches (restated ruling), and there is no TB-observation peek on this block (the caches own `peek_line` — L1D spec §1.16, PL2 spec §1.12).

## 2. Internal Data Structures

| Variable | Type | Description |
|----------|------|-------------|
| `pending_evict` | wire (Layer-1 slot) | One buffered `EvictNotify` (§1.1); written by `evict_notify.recv` only; consumed and cleared by `up_ff_commit`. |
| `state_release_data[ReleaseQueueDepth]` | FF array | Release FIFO entries `{line_addr}` (§2.1); written by `up_ff_commit` only. |
| `state_release_head` / `state_release_count` | FF / int | FIFO cursor and occupancy; `% ReleaseQueueDepth` indexing. |
| `pending_ctrl_cmd` | wire (Layer-1 slot) | One buffered `CacheCtrlCmd` (§1.3); written by `cache_ctrl_cmd.recv` only; consumed and cleared by `up_ff_commit`. |
| `state_cmd` | FF (single record) | The in-flight command record (§2.2); written by `up_ff_commit` only. |
| `pending_ack_l1d` / `pending_ack_pl2` | wire (Layer-1 slots) | One buffered `CacheCtrlAck` each (§1.6/§1.7); written by their `recv` only; consumed and cleared by `up_ff_commit`. |
| `next_release_pop_count` | wire | Staged FIFO pop of the current drain (0/1); the single writer is `up_once_drain` (R14b). |
| `next_cmd_st` | wire (record) | Per-tick command staging `{sent_l1d, sent_pl2, clear}`; the single writer is `up_once_cmd` (R14b). |

### 2.1 Release Queue (`state_release_data`, depth `ReleaseQueueDepth = 8` default)

| Field | Width | Description |
|-------|-------|-------------|
| `line_addr` | `AddrWidth` | The departed line; appended at the tail, drained at the head (FIFO — I1). |

> **SRAM sizing:** depth 8 (power of two; `%` indexing) — burst slack for 1/cycle departures against a slow `release` consumer. The intake admits only when `state_release_count < ReleaseQueueDepth` at accept time; the enqueue at the next edge can therefore never overflow (the staged pop commits first).
>
> **State mutation discipline:** all `state_*` variables are mutated **only** in `up_ff_commit` (Layer 5). CalleeIfcCL methods buffer into `pending_*` (Layer 1); `@update_once` (Layers 2–4) computes into `next_*` and may call `CallerIfcCL` outputs; no interface calls are permitted inside `@update_ff`.

### 2.2 Command Record (`state_cmd`)

| Field | Width | Description |
|-------|-------|-------------|
| `valid` | 1 | A command is in flight (I2 gate). |
| `op` | 2 | `INVAL=1`, `CLEAN=2`, `FLUSH=3` (asserted at intake). |
| `line_addr` | `AddrWidth` | Target line. |
| `tag` | 16 | Ack key; echoed on the aggregate (I4). |
| `sent_l1d` / `sent_pl2` | 1 | Per-target dispatch latches (§3.2) — set on the dispatch edge. |
| `acked_l1d` / `acked_pl2` | 1 | Registered per-target ack latches (§3.3) — set at the ack fold edge. |

## 3. Functionalities

### 3.1 `evict_notify` → `release` forwarding

1. Layer 1 — `evict_notify.recv` buffers one `EvictNotify` into `pending_evict` (asserts 64B alignment); `rdy()` = slot free AND `state_release_count < ReleaseQueueDepth` (§3.5).
2. Layer 5 — `up_ff_commit` (next edge): pops the staged drain first (head advance, count −1), then appends `pending_evict` at the tail (count +1) and clears the slot (last consumer clears).
3. Layer 2–4 — `up_once_drain` (every cycle): if `state_release_count > 0` and `release.rdy()`, issue `release{line_addr = head}` and stage one pop (`next_release_pop_count = 1`).
4. Throughput: 1 accept/cycle, 1 delivery/cycle, FIFO order preserved through arbitrary backpressure (I1). No request is dropped; no duplicate is emitted.

> Called by L1D's `up_once_drain` (L1D spec §3.7); the consumer in v1 is the TB (restated ruling).

### 3.2 `cache_ctrl_cmd` fan-out (one command at a time)

```text
# Layer 1 — cache_ctrl_cmd.recv (buffers only; R19/R20)
assert op in {INVAL, CLEAN, FLUSH} and line_addr 64B-aligned (I5);
buffer into pending_ctrl_cmd (rdy = slot free).

# Layer 5 — up_ff_commit (next edge): intake load
if state_cmd invalid and pending_ctrl_cmd set:
    state_cmd = {valid, op, line_addr, tag, all flags 0}; clear pending_ctrl_cmd.

# Layer 2-4 — up_once_cmd (dispatch; per-target rdy() guarded)
if not state_cmd.sent_l1d and cache_ctrl_cmd_l1d.rdy():
    call cache_ctrl_cmd_l1d{op, line_addr, tag}; stage next_cmd_st.sent_l1d.
if not state_cmd.sent_pl2 and cache_ctrl_cmd_pl2.rdy():
    call cache_ctrl_cmd_pl2{op, line_addr, tag}; stage next_cmd_st.sent_pl2.
```

1. The record loads at the accept + 1 edge; dispatch issues from `up_once_cmd` at that cycle or later, independently per target (a stalled target holds only its own copy — §1.4/§1.5).
2. Both copies are byte-identical (I3); each is sent exactly once (`sent_*` latches).
3. A second accepted command buffers in `pending_ctrl_cmd` and loads only after the in-flight record retires (I2; §3.3 step 3).

> Called by the cbo trigger source (TB this round). The targets apply their own reaction tables (L1D spec §3.6, PL2 spec §3.7) — CacheCtrl orchestrates, it does not react.

### 3.3 Ack aggregation

1. Layer 5 — `up_ff_commit` folds the registered acks: for each non-empty `pending_ack_*`, assert the tag equals the in-flight command's tag (I4) and set `state_cmd.acked_*`; clear the slot.
2. Layer 2–4 — `up_once_cmd`: when `acked_l1d and acked_pl2` and `cache_ctrl_ack.rdy()`, issue `cache_ctrl_ack{tag}` (exactly once) and stage `next_cmd_st.clear`.
3. Layer 5 — at the issue edge the record retires (`state_cmd` invalid); a buffered `pending_ctrl_cmd` may load at the same edge (pipelined handoff).
4. The aggregate fires only after BOTH acks (I4) — a late target holds the aggregate indefinitely; the tag always echoes the command's tag.

### 3.4 Intake validation (I5)

`cache_ctrl_cmd.recv` asserts `op ∈ {1, 2, 3}` and `line_addr & (CacheBlkSize-1) == 0`; `evict_notify.recv` asserts alignment. Invalid values raise `AssertionError` (protocol error, never silently dropped).

### 3.5 Backpressure handling

| Pressure point | Effect |
|----------------|--------|
| `release` not ready | The release queue holds; the FIFO drain retries each cycle (1/cycle). |
| Release queue full | `evict_notify.rdy()` deasserts; L1D holds in its own staging (L1D §3.8) — nothing is lost (I1). |
| `cache_ctrl_cmd_l1d` / `cache_ctrl_cmd_pl2` not ready | Only that target's dispatch is held; the other may already be sent (§3.2). |
| `cache_ctrl_ack` not ready | The aggregate is held; the record does not retire; the next command waits (I2). |
| Ack intake slots full | The corresponding `cache_ctrl_ack_*.rdy()` deasserts; the target holds its ack (L1D's ack queue, PL2's token). |

## 4. Timing

### 4.1 CL Layer Mapping

| Concern | Layer / site |
|---------|--------------|
| Intake buffering (`evict_notify`, `cache_ctrl_cmd`, `cache_ctrl_ack_*`) | Layer 1 — CalleeIfcCL methods, buffered into `pending_*` |
| Release-queue drain; command dispatch; aggregate-ack issue | `up_once_drain` / `up_once_cmd` (`@update_once`, Layers 2–4) |
| Queue commit (pops, enqueue), command-record load/flags/retire, ack fold | Layer 5 — `up_ff_commit` (`@update_ff`); runs **before** `@update_once` within a sim_tick |
| CallerIfcCL calls (`release`, `cache_ctrl_cmd_*`, `cache_ctrl_ack`) | Layers 2–4 only |

**No `M(recv) < U(...)` constraints** are declared: every intake is consumed by `@update_ff`, so no same-tick dataflow exists between `recv` and the `@update_once` blocks (and the TB wiring cannot close a scheduling loop — §1.6 rationale).

### 4.2 Operation Latency

| Operation | Latency | Notes |
|-----------|---------|-------|
| `evict_notify` accept → `release` issue | ≥ 1 cycle (queue transit) | Registered; exact order preserved. |
| `cache_ctrl_cmd` accept → per-target dispatch | ≥ 1 cycle (record load) | Then per-target `rdy()`; 1 cmd/cycle pipelined. |
| Dispatch → aggregate `cache_ctrl_ack` | ≥ 2 cycles (registered ack fold + issue) | Bounded below by the slowest target's own reaction latency (unbounded above — PL2 may gate on writeback). |
| Everything else | 1 cycle (buffered → `@update_ff`) | Standard CalleeIfcCL discipline. |

### 4.3 Per-Cycle Phase Ordering (within `tick()`)

`@update_ff` runs **before** `@update_once` in a sim_tick. Full cycle:

```text
tick N:
  @update_ff(up_ff_commit):
    1. release queue: staged pop commits (head/count), then pending_evict
       appends at the tail and clears
    2. command record: retire on staged clear (a pending_ctrl_cmd may load
       at the same edge); fold staged sent_* flags; fold the REGISTERED
       acks (pending_ack_* -> acked_*, with the I4 tag assertion)
  @update_once:
    up_once_cmd:   dispatch unsent copies (rdy-guarded); issue the
                   aggregate ack when both ack flags are set
    up_once_drain: issue release from the queue head (rdy-guarded)
```

Same-cycle hazard rules: (1) an ack received in cycle N is visible to `up_once_cmd` at N+1 (registered fold) — never same-cycle; (2) the release pop staged at N commits at the N+1 edge BEFORE the enqueue of a `pending_evict` accepted at N, so the queue depth check at accept is sufficient; (3) a command dispatched at N cannot aggregate before N+2 (ack fold is registered).

### 4.4 Critical Paths

1. **Fan-out path:** record read → two per-target rdy checks → two calls. Structural.
2. **Aggregation path:** two registered flags → one rdy check → one call. Structural.
3. **Release drain:** queue head → one rdy check → one call. Structural.

## 5. Major Data Flows

### 5.1 Eviction forwarding (PLRU eviction or cbo departure)

1. L1D departs a line and calls `evict_notify{X}` @N (L1D spec §3.7/§5.8); CacheCtrl buffers (§1.1).
2. @N+1 edge: enqueued at the release-queue tail. @N+1: `release{X}` issued if the consumer is ready (§3.1).
3. Backpressure: if `release.rdy()` is low, the queue holds `{X}` in order; the drain resumes when ready. Nothing is lost or reordered (I1).

### 5.2 cbo command fan-out + aggregate ack (both targets fast)

1. `cache_ctrl_cmd{op=INVAL, X, tag=T}` accepted @N (§1.3).
2. @N+1 edge: record loads. @N+1: `cache_ctrl_cmd_l1d{op,X,T}` and `cache_ctrl_cmd_pl2{op,X,T}` dispatched (I3).
3. L1D reacts (L1D spec §3.6) and acks `cache_ctrl_ack_l1d{T}` @N+2; PL2 reacts (PL2 spec §3.7) and acks `cache_ctrl_ack_pl2{T}` @N+k (≥ N+2; may include a writeback wait).
4. The fold edges set `acked_*`; the first cycle with both set and `cache_ctrl_ack.rdy()` fires `cache_ctrl_ack{T}` (I4); the record retires at the next edge.

### 5.3 Late-ack aggregation

As §5.2 with the PL2 ack lagging: L1D's `acked_l1d` sits set while `acked_pl2` is clear — no aggregate, no timeout, no re-dispatch (`sent_*` latched). The aggregate fires the cycle after the late ack folds.

### 5.4 Release backpressure with a burst

1. L1D departs lines A, B, C on consecutive cycles; `release` is not ready.
2. The queue absorbs all three (depth 8); `evict_notify.rdy()` deasserts only when the queue is full.
3. On readiness the drain emits A, B, C in order, one per cycle (I1).

### 5.5 Reset

1. Reset asserted: `up_ff_commit` clears the queue, the intake slots, and the command record (I6).
2. After reset all intake `rdy()`s assert; no stale `release`/`cache_ctrl_ack` is emitted; the next notify/command flows normally.

## 6. Control FSM — States, Transitions, and Actions

### 6.1 Command-record lifecycle (the only named sequencing)

The release path is a plain FIFO (no FSM). The command record is a two-phase single-shot (load → dispatch → aggregate → retire):

#### State Definitions

| State | Meaning |
|-------|---------|
| `IDLE` | `state_cmd.valid == 0`. `pending_ctrl_cmd` may buffer the next command. |
| `DISPATCH` | Record valid; some `sent_*` clear — per-target dispatch pending target readiness. |
| `AWAIT_ACK` | Both copies sent; waiting for `acked_l1d and acked_pl2` (registered). |
| `AGGREGATE` | Both ack flags set — issue `cache_ctrl_ack{tag}` when `rdy()`. |

#### Complete Transition Table

| Current state | Event / condition | Next state | Actions |
|---------------|-------------------|------------|---------|
| `IDLE` | `pending_ctrl_cmd` set (edge) | `DISPATCH` | Load record (flags 0); clear the intake slot. |
| `DISPATCH` | target `rdy()` | `DISPATCH`/`AWAIT_ACK` | Issue that target's copy; stage `sent_*`. |
| `DISPATCH`/`AWAIT_ACK` | registered ack folds | `AWAIT_ACK` | Assert tag (I4); set `acked_*`. |
| `AWAIT_ACK` | both acked and `cache_ctrl_ack.rdy()` | `AGGREGATE`→edge→`IDLE` | Issue `cache_ctrl_ack{tag}`; stage `clear`; retire at the edge (a buffered next command may load at the same edge). |

#### Transition Priority (Same-Cycle Arbitration)

1. Retire-on-clear beats flag folding of the old record (the fold has already happened — the aggregate cannot fire without both flags).
2. The intake load happens only when the record is (or becomes) invalid at the edge — never over an in-flight command (I2).

### 6.2 Reset and Initialization

| Structure | Reset value |
|-----------|-------------|
| `state_release_data[*]`, `state_release_head`, `state_release_count` | zeroed / 0 (queue empty) |
| `state_cmd` | invalid record (all fields 0) |
| `pending_evict`, `pending_ctrl_cmd`, `pending_ack_l1d`, `pending_ack_pl2` | empty (`None`) |
| `next_release_pop_count`, `next_cmd_st` | 0 / zeroed staging |

Reset is synchronous (`@update_ff` `s.reset` branch; R17). First cycle after reset: all `rdy()`s assert, no response is outstanding.

## 7. Design Parameters

| Parameter | Default / Typical | Description |
|-----------|-------------------|-------------|
| `ReleaseQueueDepth` | 8 | Release FIFO depth; power of two ≥ 2 (§7.1). Sizes the `evict_notify` burst slack. |
| `CacheBlkSize` | `O3Params.CacheBlkSize` = 64 | Alignment modulus of `line_addr` (I5). |
| `AddrWidth` | 64 | From `O3Params`. |
| `TagWidth` | 16 | `CacheCtrlCmd.tag` / `CacheCtrlAck.tag` width (frozen dataclasses). |

**Storage size:** release queue = `ReleaseQueueDepth × AddrWidth` bits (512 b at defaults) + one command record + two ack slots.

### 7.1 Validation Constraints (construct-time / config-sweep)

- `ReleaseQueueDepth` is a power of two ≥ 2 (constructor raises on violation).
- `CacheBlkSize` divides every accepted `line_addr` (intake assertion, I5).

## 8. CL Modeling Conventions

| Concern | Convention |
|---------|------------|
| Queue drain / dispatch / aggregation | Combinational (`@update_once`) — `up_once_drain`, `up_once_cmd`; every `CallerIfcCL` call `rdy()`-guarded |
| Buffers, queue, command record | State (`@update_ff`) — `@update_once` stages into `next_*`; `up_ff_commit` commits and clears |
| Callee ports (`evict_notify`, `cache_ctrl_cmd`, `cache_ctrl_ack_*`) | `CalleeIfcCL` — buffer into `pending_*` (Layer 1); `rdy()` checks slot/queue availability (R20); `@update_ff` consumes and clears |
| `@update_ff` ordering | Runs BEFORE `@update_once` in a sim_tick; no interface calls inside `@update_ff` (R16/R18) |
| Ack intake | Registered (recv → `@update_ff` fold) — NO `M(recv) < U(...)` constraints; avoids the TB scheduling loop (§1.6) |
| Bounded iteration | No loops on the common path; the queue uses `%`-indexed O(1) push/pop (R23/R24 clean) |
| Types | All messages are `@dataclass` (R28, frozen `cache_ctrl_ifc.py`); bit widths explicit (§1 Notation) |
| Naming | `state_*` committed, `pending_*` Layer-1 staging, `next_*` Layer 2–4 next-state (R_VAR) |

> **Scope statement:** CacheCtrl is a pure coordinator: it never touches cache arrays, never generates faults, and applies no maintenance reactions of its own (the reactions live at the caches, L1D §3.6 / PL2 §3.7). Its only `CallerIfcCL` outputs are the two fan-out copies, the aggregate ack, and `release`; the port census in §1 is complete.

## 9. Verification and Test-Plan Hooks

Block tests (`pymtl3/o3-block-tests/CacheCtrl/`) **stub both cache targets** (scripted `CacheCtrlCmd` recorders with scripted acks and per-target `cmd_rdy` backpressure) and sink `release`/`cache_ctrl_ack` with test-controlled `stall`. Suggested cases (implemented as CC-1x…CC-4x):

| Test | Covers | Assertions |
|------|--------|------------|
| CC-101 single forward | §5.1, I1 | `release` at accept + 1 with the same `line_addr`; nothing before. |
| CC-102 order | I1 | Multi-notify FIFO order preserved. |
| CC-103 drain rate | §3.1 | Exactly 1 release/cycle from a queued burst. |
| CC-104 backpressure | §3.5, I1 | Stalled `release`: queue holds without loss; full queue deasserts `evict_notify.rdy()`; drains in order. |
| CC-105 rdy recovery | §3.5 | Intake `rdy()` deasserts when full and recovers; held notifies not dropped. |
| CC-106 exactly once | I1 | No duplicates over quiescence. |
| CC-107 order under intermittent stalls | I1 | Global order preserved across stall/unstall cycles. |
| CC-108/206 validation | I5 | Unaligned `line_addr` / bad `op` assert. |
| CC-109/401/402 reset | I6 | Queued/in-flight work dropped; intake `rdy()`s assert; fresh traffic flows. |
| CC-201/202 fan-out | I3 | Both targets receive identical fields; verbatim across commands. |
| CC-203 slow target | §3.2 | Per-target dispatch held on backpressure; the fast target's ack alone does not complete. |
| CC-204 one at a time | I2 | Second command buffers until the first aggregate retires. |
| CC-301/302 aggregation | I4 | Aggregate only after BOTH acks; the late target holds it. |
| CC-303 tag echo | I4 | Aggregate tag == command tag (incl. 16-bit extremes). |
| CC-304/305 exactly once + ack backpressure | I4, §3.5 | One aggregate per command; a stalled consumer holds completion and the next command. |
| CC-306/307 protocol errors | I4 | Wrong-tag ack and unsolicited ack assert. |
| CC-403 path independence | §0 | Concurrent evict + cmd proceed on their own paths. |

## 10. Out of Scope and Open Questions

| Excluded | Reason / owner / re-entry trigger |
|----------|-----------------------------------|
| Icache fan-out wiring | Reserved ports only (§1.9). Re-entry: the instruction-side maintenance round; the aggregate then requires ALL targets to ack. |
| LSQv2 `release` consumer | v1 ruling: the TB sinks `release` (the v1 `snoop_inv` is the wrong signal — ADR 0016/0021; RAR `released` is LSQv2-only). Re-entry: LSQv2 cutover rewires `release` → LoadQueueRAR (LSQv2 §3.2 E1). |
| cbo trigger sources beyond the cmd port | The store-channel `cbo_type` stays dual-triggered at the caches (L1D §3.6 / PL2 §3.7). Re-entry: if Commit/fence-driven cbo orchestration lands, it drives `cache_ctrl_cmd` and nothing here changes. |
| Timeout / retry on unacked commands | None by design — "ack ⇒ done" is exact and the targets never drop an accepted command; a hang is a target bug surfaced by the block tests' timeout. |
| Peek (TB observation API) | Owned by the caches (`peek_line` — L1D §1.16, PL2 §1.12); CacheCtrl holds no line data. |

**Open questions:** none blocking — every excluded item carries its owner and re-entry trigger.

## 11. Cross-References and Status

### 11.1 Consistency with Top-Level / Sibling Specs

| Point | Reconciliation |
|-------|----------------|
| `cache_ctrl_ifc.py` dataclasses | Frozen contract shared verbatim with [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §1.13–1.15 and [PL2_Block_Spec.md](PL2_Block_Spec.md) §1.8–1.9. |
| L1D reactions | [L1DCache_Block_Spec.md](L1DCache_Block_Spec.md) §3.6: INVAL/FLUSH invalidate + `evict_notify`, CLEAN no-op; ack on the commit cycle. Matches §5.2's aggregate timing. |
| PL2 reactions | [PL2_Block_Spec.md](PL2_Block_Spec.md) §3.7: P8 table; ack when local effects complete AND any writeback ACCEPTED. The aggregate's ≥ slowest-target bound (§4.2) accommodates this. |
| Release semantics | LSQv2 §3.2 E1 (`released` marking) — the future consumer of §1.2. |
| params.py | `CacheBlkSize`, `AddrWidth` used verbatim. |

**Deviation from gem5** (CL architecture): gem5 routes cache maintenance as packets through the cache hierarchy with no centralized coordinator; CacheCtrl is the CL-centralized fan-out/aggregation point mandated by the 2026-11-01 ruling (design decision 7 of the L1D/PL2 specs: orchestration centralized, reactions local).

### 11.2 Assumed Decisions (grill-reversible, localized)

- **Registered ack intake (no `M(recv) < U(...)` constraints).** Alternative rejected: same-cycle ack consumption — closes a scheduling loop through the target's ack producer in the TB wiring; costs one cycle (§4.2). Reversible without interface change.
- **Independent per-target dispatch** (each fan-out copy `rdy()`-guarded on its own channel). Alternative rejected: both-or-none dispatch — couples the two targets' backpressure for no benefit. Reversible without interface change.
- **The intake buffers one command while one is in flight** (`cache_ctrl_cmd.rdy()` = slot free). Alternative rejected: strictly serialize acceptance — needless acceptance stalls; "one command at a time" governs DISPATCH, not intake (I2).
- **Release queue depth 8, power of two** with `%` indexing (§7.1).
- **The I4 tag assertion lives at the registered fold** (in `@update_ff`), not at `recv` — the in-flight tag is record state and the fold is the single ack consumer.

### 11.3 Delta vs v1

N/A — new block; no v1 CacheCtrl spec exists. (The cache-side port contract predates this spec: L1D §1.13–1.15 and PL2 §1.8–1.9 are unchanged by it.)
