---
name: RTL-designer
description: Use when designing RTL microarchitecture, pipelined datapaths, FSMs, hazard resolution, or buffering strategies for digital hardware. Applies to ASIC/FPGA design tasks requiring systematic decomposition from spec to verified RTL. Also use when converting a PyMTL3 CL model (executable spec) to RTL.
---

# RTL Designer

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

Ask clarifying questions if specs are vague (e.g. "target NAND2 gate delay budget?", "pipeline depth?"). Default assumptions: medium budget (~20 NAND2 FO4 delays/stage) if unspecified, single clock domain unless noted.

### 2. High-Level Architecture

Decompose functionality into **datapath** and **control logic** using the principle *separate control from datapath*:
- **Datapath**: arithmetic units, memories, registers, buses
- **Control**: FSMs, counters, arbiters

List sub-blocks and their interfaces.

### 3. Datapath/Controller Partitioning

Assign each control function to an FSM and each data computation to pipeline stages or modules. For each operation, decide whether it is combinational (suitable for pipelining) or sequential (e.g. FIFOs). Document datapath (data flows between registers) and control paths (FSM logic).

### 4. Pipeline Derivation

Given the target NAND2 gate delay budget, derive pipeline stages through critical path analysis and stage splitting.

#### 4a. Set Delay Budget

Before analyzing paths, establish the per-stage delay budget in **NAND2 gate delays** (the standard technology-independent unit).

**Ask the user** for one of:
- **Target NAND2 FO4 delay budget** directly (if they know their technology node and frequency target)
- **Frequency tier** — then estimate the budget:
- **Frequency + technology node** — convert to FO4 budget (see conversion below)

| Frequency Tier | Typical Freq Range (65nm) | Max FO4 Delays/Stage | Notes |
|----------------|----------------------------|:--------------------:|-------|
| **High** | >500 MHz | 8–10 | Aggressive pipelining; deep pipelines expected |
| **Medium** | 200–500 MHz | ~20 | Moderate pipelining; typical for ASIC |
| **Low** | <200 MHz | ~30+ | Shallow or no pipelining needed |

**Frequency + tech node → FO4 budget conversion:**

Reference: at 65nm, 500 MHz ≈ 10 FO4 delays/stage (1 FO4 ≈ 200ps). Each half-shrink in technology reduces FO4 delay by ~0.8× (frequency improves by ~1.25×).

```
FO4_delay_at_tech = 200ps × 0.8^(half_shrinks_from_65nm)
Max_FO4_per_stage = Clock_Period / FO4_delay_at_tech

Example: 28nm, 1 GHz
  half_shrinks from 65nm: 65→45→28 = 2 (approximate)
  FO4_delay ≈ 200ps × 0.8² ≈ 128ps
  Clock_Period = 1000ps
  Max_FO4 = 1000/128 ≈ 8 → High frequency tier
```

**If max NAND2 delays exceed 30**, ask the user whether pipelining is needed — the combinational path may be too long for reliable single-cycle operation.

**Register overhead:** Every pipeline stage pays 2–3 NAND2 delays for register I/O — ~1 for clk-to-Q (reading the pipeline register at the start) and 1–2 for setup time (writing to the pipeline register at the end). The usable combinational logic budget per stage is therefore **T − 2 to T − 3**.

#### 4b. Estimate Operation Delays

Delays depend on **operand width** and **implementation choice**. Use NAND2 gate delays as the unit.

**Width-dependent delay formulas** (approximate, for N-bit operands):

| Operation | Slow (Small Area) | Fast (Large Area) | Notes |
|-----------|:-----------------:|:------------------:|-------|
| **clk-to-Q** | 1 | 1 | Pipeline register output delay (start of stage) |
| **Setup Time** | 1–2 | 1–2 | Data must be stable before next clock edge (end of stage) |
| **Add/Sub** | 2N (Ripple Carry) | 2·log₂N (Kogge-Stone / Carry Lookahead) | RCA: 2 gate delays/bit carry chain; KSA/CLA: parallel prefix, 2 delays/stage |
| **Multiply** | 2N (Array) | 2·log₂N + 1 (Wallace/Dadda tree) | Array: N rows × 2 delays/row; Tree: log₂N stages × 2 delays + final CPA |
| **Magnitude Compare (</>/≤/≥)** | 2N (Ripple) | 2·log₂N (Tree) | Same carry-chain structure as adder |
| **Equality (==)** | 1 + log₂N | 1 + log₂N | XNOR per bit (1 delay) + AND tree (log₂N levels) |
| **Shift (barrel)** | 2·log₂N | 2·log₂N | MUX-based; log₂N stages of 2:1 MUXes, ~2 delays each |
| **MUX 2:1** | 2 | 2 | 2 NAND levels |
| **MUX N:1** | 2·log₂N | 2·log₂N | Tree of 2:1 MUXes |
| **Bitwise AND/OR/XOR** | 1 | 1 | Single gate level; width affects area, not delay |
| **Reductive AND/OR/XOR** | log₂N | log₂N | N-bit to 1-bit reduction tree (e.g. detect any/all bits set) |

**Implementation choice affects delay estimation, not RTL code.** The synthesis tool selects the actual implementation. Our estimates determine whether a path is critical and needs pipelining.

**Critical-path-driven implementation selection:**

1. **First pass**: estimate all operators using **slow** implementations to find the critical path
2. **Identify the critical path** (longest delay path)
3. **Second pass**: for operators **on the critical path**, re-estimate using **fast** implementations (lower delay, more area)
4. **For operators NOT on the critical path**, keep **slow** estimates (higher delay is acceptable; saves area)
5. **Re-verify** the critical path with updated estimates — the critical path may shift to a different path
6. **Iterate** until the critical path stabilizes (typically 2–3 passes)

**Example: 32-bit ALU path estimation (budget T=8, high frequency)**

```
First pass (all slow estimates):
  clk_to_Q(1) + add_RCA(64) + setup(2) = 67 NAND2 delays
  clk_to_Q(1) + mul_Array(64) + setup(2) = 67 NAND2 delays ← tied critical

Second pass (fast estimates for critical path operators):
  clk_to_Q(1) + mul_Wallace(11) + setup(2) = 14 ← still exceeds T=8
  clk_to_Q(1) + add_KSA(10) + setup(2) = 13 ← new critical path

Third pass (both paths need pipelining at T=8):
  Multiply path: 2 stages needed (11 NAND2 combinational logic)
  Add path: 2 stages needed (10 NAND2 combinational logic)
  → Pipeline both paths; see Step 4d for splitting
```

**RAM Delay Estimation**

SRAM delay is **depth-dependent** — the address decoder, word-line driver, sense amplifier, and column MUX all scale with RAM size. Unlike logic operations, RAM is a black-box macro; the RTL designer cannot modify its internal structure after the size is determined.

| RAM Size | Approx. NAND2 Delay | Notes |
|----------|:--------------------:|-------|
| Small (≤32 entries, register file) | ~5 | Direct decode, small bit-lines |
| Medium (32–256 entries) | ~8 | Address decoder + sense amp + column MUX |
| Large (256+ entries) | ~log₂N | Multi-level decode, longer bit-lines; N = number of entries |

**If RAM delay exceeds the stage budget**, choose one of:

| Strategy | Throughput | Area | When to Use |
|----------|:----------:|:----:|-------------|
| **Multi-cycle RAM** (single-port, N cycles) | Low | Low | Throughput not critical; simplest implementation |
| **Multi-bank multi-cycle RAM** | Medium | Medium | Throughput important; each bank is smaller/faster |
| **Pipelined SRAM** | High | High | Rarely supported by ASIC technology — only use if user confirms availability |

#### 4c. Identify Critical Paths

1. **List all combinational operations** from the spec or CL model — every arithmetic op, comparison, MUX select, memory read
2. **Estimate delay per operation** using the width-dependent table above, applying critical-path-driven implementation selection
3. **Trace each data path** from input to output, summing delays along the way
4. **The longest path = critical path**. Its total delay determines the minimum clock period (before pipelining)

**Example:** A 32-bit ALU-MEM-WB path (budget T=8, high frequency):

| Path | Operations | Slow Est. | Fast Est. (if critical) |
|------|-----------|:---------:|:-----------------------:|
| clk→Add→setup | clk_to_Q(1) + add(10) + setup(2) | 1+64+2=67 | 1+10+2=13 |
| clk→Mul→setup | clk_to_Q(1) + mul(11) + setup(2) | 1+64+2=67 | 1+11+2=14 |
| clk→Shift→Mem→setup | clk_to_Q(1) + shift(10) + mem(3) + setup(2) | 1+10+3+2=16 | 16 |

Even with fast implementations, the multiply (14) and add (13) paths exceed T=8 — both need pipelining. The shift+mem path (16) also exceeds T=8.

#### 4d. Split into Stages

1. **Set target NAND2 delay budget T** (from Step 4a)
2. **Walk the critical path** accumulating delay per operation (including clk-to-Q at start and setup time at end)
3. **When accumulated delay approaches T**, insert a pipeline register at that boundary
4. **Continue** from the register until the path ends
5. **Verify** each stage's delay ≤ T

**Cuts requiring extra techniques:**

| Cut Location | Technique Needed | Notes |
|---|---|---|
| Mid-transaction (addr/data phase) | Request/response handshake | Split across stages with explicit protocol |
| Atomic operation (CAS, RMW) | Replay on conflict detection | Detect conflict and re-execute |
| Combinational feedback loop | Forwarding or stall | Resolve RAW/WAW/WAW hazard |
| Inside RAM access | **Cannot cut** | RAM is a black-box macro; use multi-cycle or banking instead |

**Example:** Splitting the multiply path (budget T=8):

```
Before: [clk_to_Q(1) → mul_Wallace_32(11) → setup(2)] = 14, exceeds T=8
After:  [clk_to_Q(1) + mul_part1(5)] | [mul_part2(6) + setup(2)]
        Stage 1: delay=6 ✓         Stage 2: delay=8 ✓
```

#### 4e. Balance Logic Across Stages

1. **Compute delay per stage** after initial splitting
2. **Identify the bottleneck** — the stage with the longest delay
3. **Move combinational logic** from the bottleneck to adjacent stages where possible
4. **Re-check balance** — aim for ≤10% delay variance across stages

**Rebalancing rules:**
- Move logic *forward* (to a later stage) if the later stage has slack — this adds latency but doesn't change correctness
- Move logic *backward* (to an earlier stage) only if the earlier stage has slack AND the logic doesn't depend on signals produced in that earlier stage
- If a stage cannot be balanced (e.g. a multiplier that can't be split), accept the imbalance and set T to accommodate it, or use multi-cycle execution for that operation

**Example:** Initial split has imbalance (budget T=8):

```
Stage 1: clk_to_Q(1) + decode(2) = 3      ← slack of 5
Stage 2: mul(11)                            ← BOTTLENECK (11 > T=8)
Stage 3: mem_read(3) + setup(2) = 5         ← slack of 3

Fix: Split mul into 2 cycles (multi-cycle execution):
Stage 2a: mul_cycle1(6) = 6 ✓
Stage 2b: mul_cycle2(5) + setup(2) = 7 ✓
Now all stages ≤ 8 ✓
```

#### 4f. Pipeline Derivation from CL Models

When the spec is a CL model, the pipeline structure is often already embedded in the code. Identify it by:

1. **Trace `@update_ff` boundaries** — each `@update_ff` that stores an intermediate result creates a natural pipeline register. E.g. `s.stage1_result` written in one `@update_ff` and consumed in the next cycle = a pipeline boundary
2. **Identify multi-cycle operations** — CL code that uses intermediate state variables to break a long computation across cycles (e.g. `s.partial_sum` computed in cycle N, used in cycle N+1) is already pipelined. Each cycle boundary = one pipeline stage
3. **Identify cycle-counted delays** — CL code that uses counters or waits N cycles before producing output (e.g. `s.wait_count` decremented each cycle, result produced when 0) maps to N pipeline stages in RTL
4. **Identify compute-then-delay patterns** — CL code that computes a result in one step then passes it through N `@update_ff` delay registers to match cycle timing. This is a **latency model**, not a true pipeline partition — the CL model captures correct cycle timing but does not partition the computation. The RTL designer must analyze the combinational delay and determine the actual pipeline partition using Steps 4b–4e
5. **Map method calls to inter-stage handshakes** — `CallerIfcCL` calls between CL components that take >1 cycle correspond to valid/ready handshake boundaries between pipeline stages
6. **Validate** each identified stage's delay using Steps 4b–4e to confirm it meets the budget from Step 4a

**Example: True pipeline CL pattern → RTL stages**

```python
# --- CL Model: 3-stage pipeline with per-stage computation ---
class AddPipelineCL(Component):
    def construct(s):
        # Per-stage registers (pipeline boundaries)
        s.stage1_result = 0    # Written by stage 1, read by stage 2
        s.stage2_result = 0    # Written by stage 2, read by stage 3
        s.output_valid  = False

        def start_method(a, b, c):
            # Stage 1: first addition
            s.stage1_result = a + b       # Partial computation
            s.output_valid  = False

        s.start = CalleeIfcCL(method=start_method)

        @update_ff
        def up_stage2():
            if s.reset:
                s.stage2_result = 0
                s.output_valid  = False
            else:
                # Stage 2: second addition (reads stage1, writes stage2)
                s.stage2_result = s.stage1_result + s.constant_c
                # Stage 3: output (reads stage2)
                s.output_valid  = True

# The CL model has 3 true pipeline stages:
# Stage 1: input + first add (start_method)
# Stage 2: second add (@update_ff reads stage1, writes stage2)
# Stage 3: output valid (@update_ff reads stage2)
# New inputs can be accepted every cycle → throughput = 1 result/cycle
# → Map to 3 RTL pipeline stages with valid/ready handshake
```

#### 4g. Pipeline Stage Template

| Stage | Purpose | Inputs | Outputs | Control | Notes |
|:-----:|---------|--------|---------|---------|-------|
| S1 | Initial fetch/buffering | upstream data, ready_in | data_reg, valid_out | `stall=S2.stall`, `flush=branch_taken` | Latch inputs |
| S2 | Core computation | data_reg, valid_in | result_bus, valid_out | `stall=S3.stall`, `flush=branch_taken` | ALU etc. |
| S3 | Secondary ops (mem/MAC) | result_bus, valid_in | final_data, valid_out | `stall=S4.stall`, `flush=branch_taken` | Memory access |
| S4 | Writeback/output | final_data, valid_in | output_reg, valid_out | `stall=0`, `flush=0` | Last stage |

#### 4h. Pipeline Handshake and Flow Control

Adopt valid/ready handshake: data transfers when both `valid` and `ready` are high. Pipeline stage boundaries identified in Step 4d require handshake signals between them.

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
| `@update_once` (interface logic) | `@update` or `@update_once` | Use `@update` when convergence is needed (signal written by one block, read by another that also writes it). Use `@update_once` when no convergence is needed (simple combinational logic). If convergence cannot be determined, use `@update` for safety. |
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

- **Transaction Tracking:** Assign each request a unique tag/ID; store context (address, data, size) in a replay queue. If the pipeline request data structure already has an ID, reuse it for tracking instead of assigning a separate tag.
- **Ordering:** FIFO reissue (oldest first) only if downstream cannot handle out-of-order processing. If requests already carry IDs and downstream supports out-of-order completion, FIFO order is unnecessary.
- **Reissue Logic:** On NACK/stall, keep request in queue and retry; on timeout, generate error or retry
- **Idempotency:** Only replay safe operations (reads or idempotent writes)
- **Flow Control:** Track credits/outstanding counts; decrement on send, replenish on ACK
- **Pipeline Entry Buffer:** A buffering structure at the pipeline entry that tracks all in-flight requests. This buffer can serve as a reorder buffer for in-order commit, simplify state tracking even when out-of-order is acceptable (avoids complex pipeline control logic), and initiate reissue on NACK. If the upstream already provides a replay interface, use it instead of implementing a separate entry buffer.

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
| Underestimating delay by ignoring register overhead | Subtract 2–3 NAND2 delays per stage for clk-to-Q + setup time |
| Using fast implementations for all operators | Only use fast implementations on the critical path; slow implementations save area on non-critical paths |
| Reading `s.reset` in `@update` block | Only read `s.reset` in `@update_ff` — handle reset there |
