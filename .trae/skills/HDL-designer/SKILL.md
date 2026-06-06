---
name: HDL-designer
description: Use when designing RTL microarchitecture, pipelined datapaths, FSMs, hazard resolution, or buffering strategies for digital hardware. Applies to ASIC/FPGA design tasks requiring systematic decomposition from spec to verified RTL. Also use when converting a PyMTL3 CL model (executable spec) to RTL.
---

# HDL Designer

## Overview

A stepwise methodology for RTL microarchitecture design — from specification parsing through pipeline derivation, FSM design, hazard resolution, and verification. The spec can be a prose document or a PyMTL3 CL model (treated as an executable spec with cycle timing). Focuses on architecture and timing using PyMTL3, embedding best practices like "separate control from datapath" into every design step.

## When to Use

- Designing a pipelined datapath from a functional specification or CL model
- Converting a PyMTL3 CL model to RTL
- Deriving FSMs for control logic
- Resolving data hazards (RAW/WAR/WAW), structural hazards, or control hazards
- Choosing buffering strategies (skid buffers, FIFOs, replay queues)
- Planning verification hooks and timing closure
- Any ASIC/FPGA block design requiring systematic decomposition

## 7-Step Design Workflow

### 1. Specification Analysis

**If the input is a prose spec**, parse it to identify:
- **Inputs/outputs** and data widths
- **Performance targets**: clock rate, latency, throughput
- **Constraints**: power, area, interface protocols

**If the input is a PyMTL3 CL model**, extract the spec by analyzing:
- **Interfaces**: `CalleeIfcCL`/`CallerIfcCL` ports → identify all inputs/outputs and their data types
- **State**: Python instance variables (lists, dicts, ints) → identify storage requirements and data widths
- **Timing**: `@update_ff` blocks → identify sequential state transitions and cycle boundaries; `@update_once` blocks → identify combinational interface logic
- **Data flow**: method call patterns between `CallerIfcCL`/`CalleeIfcCL` → identify inter-module communication and dependencies
- **Performance**: infer from state machine structure (e.g. pipeline depth, throughput per cycle)

Ask clarifying questions if specs are vague (e.g. "target frequency?", "pipeline depth?"). Default assumptions: 200–500 MHz if unspecified, single clock domain unless noted.

### 2. High-Level Architecture

Decompose functionality into **datapath** and **control logic** using the principle *separate control from datapath*:
- **Datapath**: arithmetic units, memories, registers, buses
- **Control**: FSMs, counters, arbiters

List sub-blocks and their interfaces.

### 3. Datapath/Controller Partitioning

Assign each control function to an FSM and each data computation to pipeline stages or modules. For each operation, decide whether it is combinational (suitable for pipelining) or sequential (e.g. FIFOs). Document datapath (data flows between registers) and control paths (FSM logic).

### 4. Pipeline Derivation

Given the target clock period, identify **critical paths** and split them into stages:
- Each stage's logic delay must be below the clock period
- Balance logic across stages — avoid one overly slow stage
- Use registers as pipeline boundaries
- For each stage define *inputs, outputs, internal logic* and *handshake signals* (valid/ready, stall, flush)

**Pipeline Stage Template:**

| Stage | Purpose | Inputs | Outputs | Control | Notes |
|:-----:|---------|--------|---------|---------|-------|
| S1 | Initial fetch/buffering | upstream data, ready_in | data_reg, valid_out | `stall=S2.stall`, `flush=branch_taken` | Latch inputs |
| S2 | Core computation | data_reg, valid_in | result_bus, valid_out | `stall=S3.stall`, `flush=branch_taken` | ALU etc. |
| S3 | Secondary ops (mem/MAC) | result_bus, valid_in | final_data, valid_out | `stall=S4.stall`, `flush=branch_taken` | Memory access |
| S4 | Writeback/output | final_data, valid_in | output_reg, valid_out | `stall=0`, `flush=0` | Last stage |

### 5. FSM Derivation

Enumerate required FSMs. For each:
- List states (IDLE, BUSY, DONE, ERROR, etc.)
- Define transitions based on inputs
- Choose encoding: one-hot (fast decode, N flip-flops) vs binary (fewer registers, ⌈log₂N⌉ flip-flops)
- Default to **Moore** style (outputs depend only on state) for simpler timing
- Include reset state and error/timeout handling

**PyMTL3 FSM Template (3-block style):**

```python
class ControlFSMRTL(Component):
    def construct(s):
        # State constants
        s.IDLE = Bits3(0)
        s.BUSY = Bits3(1)
        s.DONE = Bits3(2)

        s.start = InPort(Bits1)
        s.done  = InPort(Bits1)
        s.valid_out = OutPort(Bits1)
        s.busy_out  = OutPort(Bits1)

        s.curr_state = Wire(Bits3)
        s.next_state = Wire(Bits3)

        # Block 1: State register (sequential)
        @update_ff
        def up_state():
            if s.reset:
                s.curr_state <<= s.IDLE
            else:
                s.curr_state <<= s.next_state

        # Block 2: Next-state logic (combinational)
        @update
        def up_next():
            s.next_state @= s.curr_state  # default: hold
            if s.curr_state == s.IDLE:
                if s.start:
                    s.next_state @= s.BUSY
            elif s.curr_state == s.BUSY:
                if s.done:
                    s.next_state @= s.DONE
            elif s.curr_state == s.DONE:
                s.next_state @= s.IDLE

        # Block 3: Output logic (Moore — combinational)
        @update
        def up_out():
            s.valid_out @= (s.curr_state == s.DONE)
            s.busy_out  @= (s.curr_state == s.BUSY)
```

### 6. Hazards, Forwarding, Buffering, Replay

**Data Hazards:**

| Hazard Type | Detection | Resolution |
|-------------|-----------|------------|
| RAW | Compare dest regs of later stages with current source regs | Forward/bypass or stall (load-use must stall) |
| WAR | Rare in in-order pipeline | Avoid by in-order execution; register renaming in OOO |
| WAW | Two in-flight writes to same reg | Stall second write (in-order) or rename physical registers |

**Structural Hazards:** Resource duplication (e.g. separate I/D memory) or arbitration with stall.

**Control Hazards:** Flush mis-fetched instructions on branch, or use branch prediction. Assert global flush signal on mispredict.

**Forwarding Network:** MUXes that select normal input or forwarded data from a later stage. Each register operand may need its own MUX.

### 7. RTL Generation & Verification Hooks

For each module/stage, specify:
- Signals: data, valid, ready, stall, flush, reset behavior
- Assertions for protocol correctness (handshake, no deadlock)
- Coverage points for FSM transitions and data validity
- Cycle-accurate simulation for each pipeline stage
- Static timing analysis (STA) with constraints; iterate pipeline balance if slack is negative

**Verification reference:** When a CL model exists as the executable spec, it can serve as a golden reference for cycle-accurate comparison against the RTL model. (Detailed verification methodology is outside this skill's scope.)

## CL-to-RTL Conversion

When the spec is a PyMTL3 CL model, the following systematic conversion is needed. The CL model is treated as an executable spec with cycle timing — the RTL must produce the same cycle-accurate behavior.

### Interface Mapping

| CL Interface | RTL Interface | Conversion |
|-------------|---------------|------------|
| `CalleeIfcCL(method=fn, rdy=rdy_fn)` | `RecvIfcRTL(BitsN)` | Method args → `.msg` input; `rdy()` → `.rdy` signal; method invocation → `val=1` |
| `CallerIfcCL(Type=BitsN)` | `SendIfcRTL(BitsN)` | Call site → assert `.val`; return value → read `.msg`; check `rdy()` → check `.rdy` |
| `CalleeIfcCL(Type=None)` | `RecvIfcRTL(BitsN)` | Python object args → BitStruct with fixed fields |
| `CallerIfcCL(Type=None)` | `SendIfcRTL(BitsN)` | Python object returns → BitStruct with fixed fields |

**Example: CL interface → RTL interface**

```python
# --- CL Model ---
class ProducerCL(Component):
    def construct(s):
        def produce_method():
            return s.data_out
        def produce_rdy():
            return s.data_out is not None
        s.produce = CalleeIfcCL(method=produce_method, rdy=produce_rdy)

# --- RTL Model ---
class ProducerRTL(Component):
    def construct(s, nbits=32):
        s.send = SendIfcRTL(mk_bits(nbits))  # .msg, .val, .rdy

        @update
        def up_send():
            s.send.val @= s.data_valid
            s.send.msg @= s.data_out

        @update
        def up_rdy():
            # ready comes from downstream — no explicit assignment needed
            pass
```

### Decorator and Assignment Migration

| CL Construct | RTL Construct | Notes |
|-------------|---------------|-------|
| `@update_once` (interface logic) | `@update` (combinational) | `@update_once` may execute multiple times/cycle; `@update` runs to convergence |
| `@update_ff` (state updates) | `@update_ff` (same) | Semantics preserved; only assignment operator changes |
| Python `=` (all assignments) | `<<=` (sequential) or `@=` (combinational) | State targets use `<<=`, combinational outputs use `@=` |
| `s.reset` in `@update_ff` | `s.reset` in `@update_ff` | Same — only `@update_ff` can read `s.reset` |
| `s.reset` in `@update_once` | **Forbidden** — use `@update` instead | `@update` cannot read `s.reset`; handle reset in `@update_ff` |

**Example: CL → RTL decorator/assignment conversion**

```python
# --- CL Model ---
class CounterCL(Component):
    def construct(s):
        s.count = 0                           # Python int
        s.get = CalleeIfcCL(method=lambda: s.count)
        @update_once
        def up_inc():
            if s.en: s.count = s.count + 1    # Python =
        @update_ff
        def up_reset():
            if s.reset: s.count = 0           # Python =

# --- RTL Model ---
class CounterRTL(Component):
    def construct(s, nbits=8):
        s.en    = InPort(Bits1)
        s.count = Wire(mk_bits(nbits))
        s.out   = OutPort(mk_bits(nbits))

        @update
        def up_comb():
            s.out @= s.count                  # @= combinational read

        @update_ff
        def up_seq():
            if s.reset:
                s.count <<= 0                  # <<= sequential
            elif s.en:
                s.count <<= s.count + 1        # <<= sequential
```

### Data Type Migration

| Python / CL Type | RTL Type | Notes |
|------------------|----------|-------|
| `int` | `BitsN` / `mk_bits(n)` | Determine bit width from value range |
| `bool` | `Bits1` | Direct mapping |
| `list[T]` (small, ≤8) | `[Wire(BitsN) for _ in range(N)]` | Register array — all entries accessible simultaneously |
| `list[T]` (large, >8) | SRAM with address-decoded access | See List→RAM section below |
| `dict[K,V]` (small) | CAM (Content-Addressable Memory) | Associative lookup; area-expensive |
| `dict[K,V]` (large) | Hash table + SRAM | Hash key → SRAM address; handle collisions |
| `None` / optional | `Bits1` valid flag + data `BitsN` | Separate valid signal alongside data |
| Python `@dataclass` | `@bitstruct` | Field-by-field mapping to Bits |
| Python `Enum` | `BitsN` with named constants | Encode as integer constants |

### List → RAM Conversion

**Decision: Register Array vs SRAM**

| Condition | Choice | Rationale |
|-----------|--------|-----------|
| ≤8 entries | Register array (`[Wire(BitsN)]`) | All entries accessible in parallel; low area overhead |
| >8 entries | SRAM | Dense storage; area-efficient for large structures |
| Need >1 read port per cycle | Register array or multi-port SRAM | Register array gives unlimited ports; SRAM needs duplication |

**Determining Read/Write Ports**

Count the number of **concurrent access sites** in the CL code within a single cycle:
1. Each `list[i]` read in `@update_once` or `@update_ff` → 1 read port
2. Each `list[i] = val` write in `@update_ff` → 1 write port
3. Sum across all update blocks that can execute in the same cycle

**Multi-Port RAM Strategies**

| Scenario | Strategy | Trade-off |
|----------|----------|-----------|
| 1 write + N reads (N≤2) | Single SRAM with N read ports | Direct mapping; most SRAM compilers support 1W2R |
| 1 write + N reads (N>2) | Duplicate SRAM N times (each with 1 read port) | Area × N but simple; all reads complete in 1 cycle |
| M writes + N reads | M-bank SRAM (bank = address bits modulo M) | Each bank takes 1 write; no bank conflict → 1 cycle; conflict → stall + arbitration |
| M writes + N reads (low perf) | Arbitration: M writers share 1 write port via round-robin | Minimal area; throughput reduced by M×; needs valid/ready handshake on each port |

**Example: CL list → RTL SRAM**

```python
# --- CL Model: ROB with 2 reads + 1 write per cycle ---
class ROBCL(Component):
    def construct(s, rob_size=64):
        s.entries = [None] * rob_size          # Python list

        def rob_read_method(idx):
            return s.entries[idx]               # read port 1
        def rob_read2_method(idx):
            return s.entries[idx]               # read port 2
        def rob_write_method(idx, val):
            s.entries[idx] = val                # write port 1

# --- RTL Model: 1W2R SRAM ---
class ROBRTL(Component):
    def construct(s, nbits=32, rob_size=64):
        addr_bits = max(1, (rob_size - 1).bit_length())

        # 1W2R SRAM interface
        s.wr_addr = InPort(mk_bits(addr_bits))
        s.wr_data = InPort(mk_bits(nbits))
        s.wr_en   = InPort(Bits1)

        s.rd0_addr = InPort(mk_bits(addr_bits))
        s.rd0_data = OutPort(mk_bits(nbits))

        s.rd1_addr = InPort(mk_bits(addr_bits))
        s.rd1_data = OutPort(mk_bits(nbits))

        # Internal storage
        s.mem = [Wire(mk_bits(nbits)) for _ in range(rob_size)]

        @update
        def up_read():
            s.rd0_data @= s.mem[s.rd0_addr]
            s.rd1_data @= s.mem[s.rd1_addr]

        @update_ff
        def up_write():
            if s.wr_en:
                s.mem[s.wr_addr] <<= s.wr_data
```

### Dict → Hardware Conversion

Python dicts provide associative lookup. In hardware, the implementation choice depends on size and access pattern.

**Decision Table:**

| Condition | Implementation | Pros | Cons |
|-----------|---------------|------|------|
| ≤16 entries, need associative lookup | CAM | Single-cycle key match | Large area, high power per bit |
| >16 entries, key is dense integer | Direct-indexed SRAM (key = address) | Simple, fast | Wastes space if key space is sparse |
| >16 entries, key is sparse/arbitrary | Hash table + SRAM | Area-efficient | Collision handling needed; multi-cycle if collision |
| Need multiple lookups/cycle | Duplicate CAM or banked hash table | Parallel access | Area multiplied |

**CAM alternatives to consider before choosing:**
1. **Can the dict key be converted to a dense integer index?** If yes → use direct-indexed SRAM (simplest, lowest area)
2. **Is the dict small and accessed infrequently?** If yes → linear search over register array (no CAM needed)
3. **Is the access pattern sequential (scan all entries)?** If yes → SRAM with sequential scan counter
4. **Only need exact-match check, not value retrieval?** If yes → Bloom filter (probabilistic, much smaller than CAM)

Always present these alternatives and ask the designer to decide based on area/power/performance trade-offs.

### FSM Conversion: CL → RTL

A CL FSM uses Python state variables in `@update_ff` and method-based interface in `@update_once`. Converting to RTL requires:

1. **State encoding**: Python `int`/`str` state → `BitsN` with named constants
2. **Interface conversion**: `CalleeIfcCL`/`CallerIfcCL` → `RecvIfcRTL`/`SendIfcRTL` (see Interface Mapping above)
3. **Decorator conversion**: `@update_once` → `@update`, `=` → `@=`/`<<=`
4. **rdy() → rdy signal**: Python `rdy()` function → combinational `@update` block computing `rdy`

**Example: CL FSM → RTL FSM**

```python
# --- CL Model ---
class ArbiterCL(Component):
    def construct(s):
        s.state = 'IDLE'          # Python string state
        s.pending = []            # Python list

        def grant_method(req):
            s.pending.append(req)

        def grant_rdy():
            return s.state == 'IDLE'

        s.grant = CalleeIfcCL(method=grant_method, rdy=grant_rdy)
        s.result = CallerIfcCL(Type=None)

        @update_once
        def up_interface():
            if s.state == 'IDLE' and s.pending:
                s.result(s.pending.pop(0))
                s.state = 'BUSY'

        @update_ff
        def up_state():
            if s.reset:
                s.state = 'IDLE'
                s.pending = []

# --- RTL Model ---
class ArbiterRTL(Component):
    def construct(s, nbits=32, queue_depth=4):
        addr_bits = max(1, (queue_depth - 1).bit_length())

        # State encoding
        s.STATE_IDLE = Bits2(0)
        s.STATE_BUSY = Bits2(1)

        # RTL interfaces
        s.recv = RecvIfcRTL(mk_bits(nbits))   # .msg, .val, .rdy
        s.send = SendIfcRTL(mk_bits(nbits))    # .msg, .val, .rdy

        # Internal state
        s.curr_state = Wire(Bits2)
        s.next_state = Wire(Bits2)
        s.head_ptr   = Wire(mk_bits(addr_bits))
        s.tail_ptr   = Wire(mk_bits(addr_bits))
        s.count      = Wire(mk_bits(addr_bits + 1))
        s.queue = [Wire(mk_bits(nbits)) for _ in range(queue_depth)]

        # Block 1: State register
        @update_ff
        def up_state():
            if s.reset:
                s.curr_state <<= s.STATE_IDLE
                s.head_ptr   <<= 0
                s.tail_ptr   <<= 0
                s.count      <<= 0
            else:
                s.curr_state <<= s.next_state
                # ... pointer/count updates

        # Block 2: Next-state + rdy logic (combinational)
        @update
        def up_next():
            s.next_state @= s.curr_state
            s.recv.rdy @= (s.curr_state == s.STATE_IDLE)
            if s.curr_state == s.STATE_IDLE:
                if s.count != 0:
                    s.next_state @= s.STATE_BUSY
            elif s.curr_state == s.STATE_BUSY:
                if s.count == 0:
                    s.next_state @= s.STATE_IDLE

        # Block 3: Output logic (combinational)
        @update
        def up_out():
            s.send.val @= (s.curr_state == s.STATE_BUSY) & (s.count != 0)
            s.send.msg @= s.queue[s.head_ptr]
```

## Pipeline Handshake and Flow Control

Adopt valid/ready handshake: data transfers when both `valid` and `ready` are high.

**PyMTL3 Pipeline Register with Stall/Flush:**

```python
class PipelineRegRTL(Component):
    def construct(s, nbits=32):
        s.in_       = InPort(mk_bits(nbits))
        s.valid_in  = InPort(Bits1)
        s.stall     = InPort(Bits1)
        s.flush     = InPort(Bits1)
        s.out       = OutPort(mk_bits(nbits))
        s.valid_out = OutPort(Bits1)

        @update_ff
        def up_reg():
            if s.reset:
                s.out       <<= 0
                s.valid_out <<= 0
            elif s.flush:
                s.out       <<= 0           # flush: insert bubble
                s.valid_out <<= 0
            elif ~s.stall:
                s.out       <<= s.in_       # no stall: latch new data
                s.valid_out <<= s.valid_in
            # stall: hold existing values (no assignment)
```

**Back-pressure propagation:** If any stage is not ready, it deasserts `ready`, stalling earlier stages. Combinatorial ready paths can become timing bottlenecks — use skid buffers to break the path.

**Stall/Flush convention:**
- **Stall** (ready=0) at stage _n_ → stage _n−1_ holds output, keeps valid high
- **Flush** at stage _n_ → clears that stage, stages ≥_n_ insert bubbles until valid returns

## Buffering Patterns

| Buffer Type | Depth | Latency | Throughput | When to Use |
|-------------|:-----:|:-------:|:----------:|-------------|
| **No Buffer** | 0 | 0 | Full | Fixed-rate pipeline (global valid) |
| **Skid Buffer** | 1 | 0 | Full | Break ready path for timing; minimal footprint |
| **Pipeline Skid** | 2 | 1 cycle | Full | High-speed pipelines needing timing decoupling |
| **FIFO** | N≥1 | N cycles | Full (if flow-controlled) | Burst absorption, clock-domain crossing |
| **Reorder Buffer** | N>>1 | N cycles (commit) | Full (OOO) | Out-of-order execution |
| **Replay Queue** | ∞ | unknown | Halved (retry) | Interfaces that can NACK or timeout |

## Replay Engine Design

For interfaces that can NACK/reject (memory controllers, NoC):

- **Transaction Tracking:** Assign each request a unique tag/ID; store context (address, data, size) in a replay queue
- **Ordering:** FIFO reissue (oldest first), or use a reorder buffer for out-of-order completion
- **Reissue Logic:** On NACK/stall, keep request in queue and retry; on timeout, generate error or retry
- **Idempotency:** Only replay safe operations (reads or idempotent writes)
- **Flow Control:** Track credits/outstanding counts; decrement on send, replenish on ACK

## Strategy Comparison

**Forwarding vs Stall vs Replay:**

| Strategy | Description | Pros | Cons |
|----------|-------------|------|------|
| **Forwarding** | Route results from late stage to early stage via MUX | No stall cycles; frees fetch stage | Extra MUXes and control logic |
| **Stall** | Hold pipeline (insert bubbles) until data written back | Simple; no extra logic | Reduces throughput |
| **Replay** | Reissue transactions on failure (NACK) | Handles unpredictable hazards | Complex tracker; performance penalty on retries |

## Verification Guidance

- **Assertions:** Handshake correctness, FSM never in invalid state, no stale data on bypass paths
- **Coverage:** FSM state transitions, interface protocols, hazard scenarios
- **Testing:** Unit tests per stage, end-to-end cycle-accurate simulation, inject hazards and branch mispredictions to test stall/flush
- **Timing:** STA after synthesis; track WNS per clock domain; iterate pipeline depth if slack negative; perform corner-case STA (PVT corners, multi-cycle paths, false paths)
- **Golden reference:** When a CL model exists as the executable spec, it can serve as a golden reference for cycle-accurate co-simulation against the RTL model

## Common Mistakes

| Mistake | Fix |
|---------|-----|
| Mixing control and datapath in one module | Separate into distinct sub-components |
| Unbalanced pipeline stages (one slow stage) | Profile critical paths; redistribute logic |
| Missing stall propagation (data lost) | Propagate back-pressure through all stages |
| Flush not clearing valid signals | Always clear both data and valid on flush |
| FSM without error/timeout state | Add ERROR state with recovery path |
| Mealy outputs causing timing issues | Default to Moore; only use Mealy when latency critical |
| Skid buffer omitted on long ready paths | Insert skid buffer where ready timing is critical |
| No assertions on handshake protocols | Add valid/ready deadlock checks at every boundary |
| Using `=` in RTL update blocks | Use `<<=` for sequential (`@update_ff`), `@=` for combinational (`@update`) |
| Python `list`/`dict` left as Python objects in RTL | Convert to `Wire` arrays, SRAM, or CAM — Python objects are not synthesizable |
| `CalleeIfcCL`/`CallerIfcCL` used in RTL model | Replace with `RecvIfcRTL`/`SendIfcRTL` and valid/ready handshake |
| Reading `s.reset` in `@update` block | Only read `s.reset` in `@update_ff` — handle reset there |
