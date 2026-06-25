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

### 7. RTL Generation & Verification

For each module/stage, specify:
- Signals: data, valid, ready, stall, flush, reset behavior
- Assertions for protocol correctness (handshake, no deadlock)
- Coverage points for FSM transitions and data validity
- Cycle-accurate simulation for each pipeline stage
- Static timing analysis (STA) with constraints; iterate pipeline balance if slack is negative

#### Verification Workflow (Primary: FV Config-Based)

The recommended verification flow uses an **FV config file** produced during
CL→RTL conversion. This file captures the CL↔RTL state/input mapping and
enables fully automated Z3 formal equivalence proof.

```
CL Model ──┬── cl_checker --fv-strict ──── Ensures Z3-convertible
           │
           ├── RTL Conversion ──────────── Produces:
           │   ├── RTL model (RTL model)
           │   ├── FV config file ──────── Captures CL↔RTL mapping
           │   └── Verilog (pymtl3_to_verilog.py)
           │
           └── Z3 Formal Proof ─────────── prove_with_config(config)
               └── PROVEN / COUNTEREXAMPLE
```

**Step 7a: Verify fv-strict compliance**

```bash
python -m cl_checker --fv-strict o3/btb_cl.py
```

The CL model must pass `--fv-strict` to ensure it's mechanically
translatable to Z3. Fix all violations before proceeding.

**Step 7b: Generate Verilog (synthesizability gate)**

```bash
python3 pymtl3_to_verilog.py o3_rtl.btb_rtl BTBRTL \
    -I src/cpu/pyo3/pymtl3 \
    --params "cfg_num_entries=4,cfg_assoc=2,..."
```

Fix all RTLIR errors before proceeding to formal verification.

**Step 7c: Generate FV config file**

During CL→RTL conversion, generate an FV config file that captures the
mapping between CL and RTL state. See "FV Config Generation" below.

**Step 7d: Run Z3 formal equivalence proof**

The prover checks two kinds of equivalence:
1. **State transition equivalence** — CL and RTL produce the same next-state
2. **Output equivalence** (per ADR-0006) — CL method returns and RTL output signals match, and module-driven `val`/`rdy` handshakes match

```python
from fv_cl_rtl.auto.fv_config import FVConfig
from fv_cl_rtl.auto.prover import prove_with_config

config = FVConfig.load('btb_fv_config.py')
result = prove_with_config(config)
# result.status == "proven" or "counterexample"
# result.num_goals == number of state + output goals checked
```

Or via CLI:
```bash
python -m fv_cl_rtl.auto.prover --config btb_fv_config.py -I src/cpu/pyo3/pymtl3
```

**What gets proven (BTB example — 12 goals):**
- State goals: each `entries[i][j].field` and `lru[i][j].way` next-state equivalence
- Output goals: 8 `access_resp_msg_*` fields, `access_resp_val`, `update_req_rdy`, `flush_req_rdy`

**What gets proven (StorageManager example — 17 goals):**
- State goals: `state_data`, `state_nxt_ptr`, `state_head`, `state_tail`, `state_count`, `state_free_head` next-state equivalence
- Output goals: 7 void-method `rdy` signals + 8 combinational read returns (`is_empty`, `head`, `tail`, `count`, `get_oldest`, `free_head`, `next_ptr`, `depth`)

**Step 7e: If Z3 times out or model is too complex**

Fall back to the legacy manual verification approach described in
[formal-equivalence-checking.md](formal-equivalence-checking.md).

#### FV Config Generation

The FV config file is produced as part of the CL→RTL conversion process.
It defines:

1. **Parameters**: Small concrete values for Z3 tractability
2. **State mappings**: How CL state variables map to RTL state variables
3. **Array specs**: 2D array dimensions and field layouts for Z3 flattening
4. **Input mappings**: How CL CalleeIfcCL methods map to RTL input signals
5. **Output mappings**: How CL method return values map to RTL output signals (per ADR-0006)
6. **Pending mappings**: How CL `_pending_*` buffer variables map to RTL inputs
7. **State invariants**: Module-specific constraints on the pre-state (e.g., LRU consistency)

```python
# btb_fv_config.py — product of CL→RTL conversion
CONFIG = {
    "cl_class_path": "o3.btb_cl.BTBCL",
    "rtl_class_path": "o3_rtl.btb_rtl.BTBRTL",
    "params": {"cfg_num_entries": 4, "cfg_assoc": 2, ...},
    "state_mappings": [
        {"cl_name": "entries", "rtl_name": "entries",
         "is_array": True, "array_spec": "entries"},
        {"cl_name": "lru", "rtl_name": "lru",
         "is_array": True, "array_spec": "lru"},
    ],
    "array_specs": [
        {"cl_name": "entries", "dim1": 2, "dim2": 2,
         "fields": ["valid", "tag", "target", ...],
         "field_widths": {"valid": 0, "tag": 4, "target": 8, ...}},
        {"cl_name": "lru", "dim1": 2, "dim2": 2,
         "fields": ["way"], "field_widths": {"way": 1}},
    ],
    "input_mappings": [...],
    "output_mappings": [
        # access_req returns BTBAccessResp (8 fields) + SendIfcRTL.val + RecvIfcRTL.rdy
        {
            "cl_method": "access_req",
            "return_fields": {
                "btb_access_hit":     "access_resp_msg_hit",
                "btb_access_target":  "access_resp_msg_target",
                # ... 6 more fields ...
            },
            "rtl_val": "access_resp_val",  # SendIfcRTL.val (module-driven) — GOAL
            "rtl_rdy": "access_req_rdy",   # RecvIfcRTL.rdy (module-driven) — GOAL
            "method_args": {               # req argument is a struct
                "req": {"btb_access_pc": "access_pc"},
            },
        },
        # update_req is void — only rdy is verified
        {
            "cl_method": "update_req",
            "return_fields": {},
            "rtl_rdy": "update_req_rdy",
            "method_args": {
                "req": {"btb_update_pc": "update_pc", ...},
            },
        },
        # flush_req is void — only rdy is verified
        {
            "cl_method": "flush_req",
            "return_fields": {},
            "rtl_rdy": "flush_req_rdy",
        },
    ],
}
```

**Rules for generating the FV config:**
- Use **small parameters** (e.g., 4 entries, 2 ways, 8-bit addr) for Z3 tractability
- Map every CL state variable to its RTL counterpart (same name if identical)
- For 2D arrays, specify `dim1`, `dim2`, `fields`, and `field_widths`
- Width 0 = Bool; other values = BitVec(width)
- Include all CalleeIfcCL methods in `input_mappings`
- Include all observable outputs (method returns, SendIfcRTL.val, RecvIfcRTL.rdy) in `output_mappings`

##### Output Mappings (ADR-0006)

`output_mappings` declares which CL method returns and RTL output signals
must be proven equivalent. Each entry is an `OutputMapping`:

| Field | Type | Purpose |
|-------|------|---------|
| `cl_method` | `str` | CL CalleeIfcCL method name (e.g., `"access_req"`) |
| `return_fields` | `Dict[str, str]` | CL return field → RTL signal name. Use `"_return"` for scalar (int/bool) returns |
| `rtl_val` | `Optional[str]` | SendIfcRTL `.val` output name (module-driven valid) — verified as a GOAL |
| `rtl_rdy` | `Optional[str]` | RecvIfcRTL `.rdy` output name (module-driven ready on input side) — verified as a GOAL |
| `method_args` | `Dict[str, Any]` | Method argument bindings (see below) |

**Proof structure — outputs are GOALS, not assumptions:**

Per ADR-0006, output and rdy equivalence is **negated and checked by the
solver** (`Or(next_diff, output_diff)`). Only `val` consistency (when the
module deasserts `val`, the response is irrelevant) remains an assumption.
Consumer-driven `send.rdy` is a **free Z3 input** — it is NOT mapped and
NOT verified, because the module does not drive it.

This means the prover actively tries to find a counterexample where CL and
RTL outputs diverge. If it cannot, the outputs are proven equivalent.

**Three categories of outputs:**

| Category | Example | What's Verified |
|----------|---------|-----------------|
| Combinational read (method return ↔ `@update` wire) | `access_req` return, `head(tid)`, `count(tid)` | Each `return_fields` entry as a goal |
| SendIfcRTL output handshake (module-driven `val`/`msg`) | `access_resp_val`, `access_resp_msg_*` | `rtl_val` + each `return_fields` entry |
| Status mirror (RTL output mirrors CL `rdy()`) | `alloc_out_valid` mirrors `recv.rdy` | `rtl_val` mirrors the rdy behavior |

**`method_args` — three forms:**

The `method_args` dict maps a CL method parameter name to one of:

1. **String** — a shared Z3 input variable name (scalar argument):
   ```python
   "method_args": {"idx": "write_idx"}  # idx is a runtime signal
   ```

2. **Dict** — a struct argument (parameter is a dataclass/BitStruct);
   each field maps to a shared input:
   ```python
   "method_args": {
       "req": {                          # req is a BTBAccessReq struct
           "btb_access_pc": "access_pc",
           "btb_update_target": "update_target",
       },
   }
   ```

3. **Int** — a constant integer value (parameter is fixed at proof time):
   ```python
   "method_args": {"tid": 0}  # cfg_num_threads=1 → tid always 0
   ```

   Use this when a parameter is degenerate (e.g., `tid` when
   `cfg_num_threads=1`). The prover creates a `BitVecVal` of the
   appropriate width (from `input_widths`).

**`cfg_entry_factory()` handling:**

When a CL helper calls `cfg_entry_factory()` (e.g., StorageManager's
`_make_fresh_entry()`), the translator treats it as producing a fresh
all-zero entry dict — matching RTL's `EntryType(0)` reset value. No
mapping is needed; the translator handles it automatically.

**When a method has no return value (void):**

Set `return_fields: {}` and provide only `rtl_rdy` (the module-driven
ready on the input side). The prover verifies that CL's `rdy()` and
RTL's `.rdy` agree.

**When a method returns a struct/dict:**

Map each field of interest in `return_fields`. For StorageManager's
`get_oldest(tid)` which returns an entry dict, map the `"data"` key:
```python
"return_fields": {"data": "get_oldest_data_0"},
```

## CL-to-RTL Conversion

When the spec is a PyMTL3 CL model, the following systematic conversion is needed. The CL model is treated as an executable spec with cycle timing — the RTL must produce the same cycle-accurate behavior.

### Shared Interface Definitions (the contract)

Before converting CL to RTL, define **shared BitStructs** that serve as the interface contract. These are used by:
- The RTL model (natively, as port types)
- The CL wrapper class (for co-simulation — converts CL dataclasses ↔ Bits)
- The Z3 prover (as the state encoding schema)

```python
# Shared BitStructs — defined once, used by RTL, CL wrapper, and Z3 prover
@bitstruct
class EntryBits:
    valid: Bits1
    tag:   Bits4
    target: Bits8
    # ...

@bitstruct
class AccessReqBits:
    req_valid: Bits1
    pc: Bits8
    # ...
```

Store these in a shared location (e.g., `o3_rtl/interfaces/btb_ifc_rtl.py`) so both CL and RTL can import them.

### CL Wrapper Class (for verification)

When the CL model uses Python dataclasses and `CalleeIfcCL` methods, but the RTL uses `Bits` types and `RecvIfcRTL`/`SendIfcRTL`, a **CL wrapper class** bridges the interface gap for co-simulation and formal verification tools (CrossHair, bounded exhaustive testing).

```python
class BTBCLWrapper:
    """Wraps BTBCL to expose Bits-typed methods matching BTBRTL."""

    def access(self, req: AccessReqBits) -> AccessRespBits:
        cl_req = BTBAccessReq(btb_access_pc=int(req.pc), ...)
        cl_resp = self.cl.access_req(cl_req)
        return AccessRespBits(hit=Bits1(int(cl_resp.btb_access_hit)), ...)

    def update(self, req: UpdateReqBits):
        cl_req = BTBUpdateReq(btb_update_pc=int(req.pc), ...)
        self.cl.update_req(cl_req)

    def flush(self):
        self.cl.flush_req()
```

**When a CL wrapper is needed:**

| Verification Method | CL Wrapper Needed? | Why |
|---------------------|:------------------:|-----|
| Z3 formal proof | No | Z3 encodes the transition function directly; doesn't run Python code |
| Co-simulation | Yes | Both models must accept identical Bits-typed inputs |
| CrossHair `diff_behavior` | Yes | CrossHair compares functions with matching signatures |
| Bounded exhaustive testing | Yes | Test harness drives both models with the same operations |

See [formal-equivalence-checking.md](formal-equivalence-checking.md) for details on the Z3 approach that does NOT require a wrapper.

### Interface Mapping

| CL Interface | RTL Interface | Conversion |
|-------------|---------------|------------|
| `CalleeIfcCL(method=fn, rdy=rdy_fn)` | `RecvIfcRTL(BitsN)` | Method args → `.msg` input; `rdy()` → `.rdy` signal; method invocation → `val=1` |
| `CallerIfcCL(Type=BitsN)` | `SendIfcRTL(BitsN)` | Call site → assert `.val`; return value → read `.msg`; check `rdy()` → check `.rdy` |
| `CalleeIfcCL(Type=None)` | `RecvIfcRTL(BitsN)` | Trace all call sites to determine actual argument type → BitStruct with fixed fields. If truly no data → handshake-only (`val`/`rdy`, no `msg`). |
| `CallerIfcCL(Type=None)` | `SendIfcRTL(BitsN)` | Trace all call sites to determine actual return type → BitStruct with fixed fields. If truly no data → handshake-only (`val`/`rdy`, no `msg`). |
| `@update_once` direct method (not CalleeIfcCL) | Per-instance output ports | **Flag as CL modeling violation if called externally** — cross-component calls should use `CalleeIfcCL`. For conversion: method parameters → address/index input ports; return values → output ports. For parameterized methods (e.g., `method(tid)`): use per-tid output ports for small MaxThreads, or single ports with tid input MUX for large MaxThreads. Always parameterize from the start. |

### Parameter-Driven Logic Specialization

When a parameter has a **degenerate case** (e.g., `max_threads=1`, `num_entries=1`, `width=0`), generate simplified logic for that case. This eliminates unnecessary arrays, MUXes, and control logic.

**Pattern:**

```python
class FTQRTL(Component):
    def construct(s, ftq_entries=8, max_threads=1):
        # --- Degenerate case: max_threads == 1 ---
        # No need for per-thread arrays, tid input, or MUX trees
        if max_threads == 1:
            s.head_reg    = Wire(FTQHeadEntryBits)
            s.ftq_status  = Wire(STATUS_BITS)
            s.count       = Wire(addr_bits)
            # No tid input port needed
        else:
            s.head_reg    = [Wire(FTQHeadEntryBits) for _ in range(max_threads)]
            s.ftq_status  = [Wire(STATUS_BITS) for _ in range(max_threads)]
            s.count       = [Wire(addr_bits) for _ in range(max_threads)]
            s.tid         = InPort(mk_bits(tid_bits))  # tid input only when >1

        # --- Usage: conditional access ---
        @update
        def up_head():
            if max_threads == 1:
                s.head_out @= s.head_reg      # Scalar access
            else:
                for t in range(max_threads):
                    if s.tid == mk_bits(tid_bits)(t):
                        s.head_out @= s.head_reg[t]  # MUX tree
```

**When to apply:**

| Parameter | Degenerate Case | Simplification |
|-----------|----------------|----------------|
| `max_threads` | `== 1` | Scalar state (no arrays), no tid input, no per-thread loops |
| `num_entries` | `== 1` | Single entry (no head/tail pointers), always full/empty |
| `width` / `nbits` | `== 0` | Data-less handshake, no payload |
| `num_ports` | `== 1` | No arbitration, no crossbar |

**Rule:** Check degenerate cases at `construct` time using Python `if`. PyMTL3 generates different hardware for each unique parameter combination. Document the expected parameter values in the module header.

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

### Split-Phase Operations

CL models may have operations that return an **immediate combinational response** based on current state, but defer the actual **state change** to `@update_ff`. In RTL, this maps to:

1. **Combinational response** — compute the response in `@update` based on current register values
2. **Deferred commit** — buffer the request (pending flag + data register), process it in `@update_ff` next cycle
3. **Priority arbitration** — if multiple deferred operations can arrive in the same cycle, define priority (e.g., squash > pop > insert). Higher-priority operations override lower-priority pending operations

**Pattern:**

```python
# --- CL Model ---
def pop_method(req):
    s._pending_pop = req          # buffer for @update_ff
    return Response(success=...)  # immediate combinational response

# --- RTL Model ---
@update
def up_response():
    # Combinational response based on current state
    s.pop_resp @= compute_response(s.current_state, s.pop_req.msg)

@update_ff
def up_commit():
    # Deferred state change
    if s.pending_pop:
        s.current_state <<= apply_pop(s.current_state, s.pending_pop_data)
```

**Key concern:** If a higher-priority operation (e.g., squash) arrives in the same cycle as a deferred commit, the squash must take priority. The deferred commit may need to be cancelled or its effects overridden.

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

### Multi-Phase Sequential Processing

CL models may have multiple sequential phases within a single `@update_ff` block, where earlier phases modify state that later phases read within the same cycle. In RTL, `@update_ff` assigns take effect at the next clock edge — you **cannot** read Phase 1's result in Phase 2 within the same cycle.

**Resolution strategies:**

| Condition | Strategy | Notes |
|-----------|----------|-------|
| All phases are combinational | **Combinational chaining** — convert all phases to a single `@update` block with dependency-ordered logic | The Python sequential ordering becomes combinational dependency ordering. Requires that all operations (comparisons, MUXes, etc.) are combinational. |
| Some phases require sequential state | **Multi-cycle FSM** — spread phases across 2+ cycles with an FSM | Adds latency but handles non-combinational operations. Define acceptable latency with user. |
| Phases have implicit priority | **Restructure to eliminate dependencies** — compute all phase effects independently, then merge with priority | Complex but preserves single-cycle operation. Requires careful analysis of priority ordering. |

**Combinational chaining pattern:**

```python
# --- CL Model: 4 phases in @update_ff, each reads prior phase's result ---
@update_ff
def up_process():
    # Phase 1: resolve SRAM bubble (modifies head_reg)
    # Phase 2: process insert (reads head_reg, modifies entries)
    # Phase 3: process pop (reads entries, modifies head_valid)
    # Phase 4: apply control signals (reads head_valid, modifies status)

# --- RTL Model: single @update block with combinational chaining ---
@update
def up_next_state():
    # All phases computed combinationally in dependency order
    # Phase 1 result feeds directly into Phase 2, etc.
    # Next-state wires computed from current state + inputs
    s.next_head_reg @= resolve_sram_bubble(s.current_state)
    s.next_entries  @= process_insert(s.next_head_reg, s.current_state)
    s.next_head_valid @= process_pop(s.next_entries, s.current_state)
    s.next_status   @= apply_control(s.next_head_valid, s.current_state)
```

### CL Modeling Violations (Must Fix Before RTL Conversion)

The following patterns are legal in CL but must be resolved **before** RTL conversion. Do not silently implement expensive hardware — flag to the user and ask for CL model fixes.

| Violation | Why It's a Problem | Fix in CL |
|-----------|-------------------|-----------|
| **Expensive O(N) operation on common-case path** | Any linear scan, compaction, or repacking that runs on every transaction (e.g., every pop, every insert) creates a large combinational path or requires multi-cycle FSM | Restructure algorithm to O(1) per operation: use lazy advancement, linked lists, or accept gaps |
| **Synchronous iteration over N elements** | `for_all_backward(tid, func)` blocks until all entries processed → models parallel scan; expensive for large N | Convert to explicit parallel scan (if N≤16) or explicit sequential iterator FSM (if N>16) |
| **Immediate state mutation outside `@update_ff`** | Methods that directly modify instance variables violate single-cycle update semantics | Buffer through pending registers; all state updates in one `@update_ff` |
| **Dynamic memory allocation** | Python lists/dicts that grow/shrink have no hardware equivalent | Pre-allocate fixed-size arrays; use valid flags to track occupancy |
| **Unbounded loops** | `while` loops with variable termination are not synthesizable | Convert to `for i in range(N)` with fixed N |
| **Recursive algorithms** | No hardware equivalent for recursion | Convert to iterative with explicit stack (if depth bounded) or restructure algorithm |
| **Callback / function pointers** | `for_all_entries(tid, func)` passes a function as parameter — no hardware equivalent | Inline per-caller or add explicit iterator interface |
| **Signal-indexed array access** | `array[signal]` where index is a runtime signal value is not directly synthesizable in PyMTL3 `@update` | Use MUX tree for small arrays; SRAM with address port for large arrays |
| **Non-power-of-2 circular buffer sizes** | `% N` requires hardware divider if not power of 2 | Use power-of-2 sizes (wrap via bitwise AND) or replace with comparator-based wrap |

**Rule:** If a CL pattern appears on the common-case path and is expensive in hardware, **flag it as a violation and ask the user to fix the CL model first**. RTL conversion should faithfully convert CL, not redesign algorithms.

**Examples of expensive common-case operations:**
- Circular buffer compaction/defragmentation on every pop
- Full array scan to find minimum/maximum on every cycle
- Dynamic priority reordering on every request
- String/pattern matching with variable-length inputs

### Immediate State Mutation

CL models may mutate sequential state **outside** `@update_ff` — e.g., a method that directly modifies instance variables without buffering. This violates the rule that **all sequential state updates must be in a single `@update_ff` method**.

**Flag to user** as a CL modeling violation. The fix is to convert the immediate mutation to a buffered operation:

```python
# --- CL Model (violation): immediate state mutation ---
def reset_method(tid):
    for entry in s.entries:
        if entry.valid and entry.tid == tid:
            entry.valid = False      # IMMEDIATE mutation!
    s.ftq_status[tid] = VALID        # IMMEDIATE mutation!

# --- RTL Model: buffered operation ---
s.pending_reset_val = InPort(Bits1)
s.pending_reset_tid = InPort(mk_bits(tid_bits))

@update_ff
def up_seq():
    if s.pending_reset_val:
        # Process reset in @update_ff (sequential)
        for i in range(N):
            if s.valid[i] & (s.entries[i].tag == s.pending_reset_tid):
                s.valid[i] <<= Bits1(0)
        s.ftq_status[s.pending_reset_tid] <<= STATUS_VALID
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
| `None` / optional | `Bits1` valid flag + data `BitsN` | Separate valid signal alongside data. See None-to-Valid pattern below. |
| Python `@dataclass` or `__slots__` class | `@bitstruct` | Field-by-field mapping to Bits. Both `@dataclass` and `__slots__` classes map identically. **Separate valid/enable flags out of the BitStruct** if stored in RAM and accessed every cycle — this saves SRAM width and enables parallel checking without reading the full entry. **Splitting a CL dataclass into multiple RTL bitstructs is allowed for hardware optimization** (e.g., tag vs data splitting), provided interface behavior is preserved. |
| Python `Enum` | `BitsN` with named constants | Encode as integer constants |

#### None-to-Valid Pattern

CL models use `None` as a sentinel for "no data." In RTL, this becomes a `valid` flag plus a data wire.

```python
# --- CL Model ---
s._pending_insert = None          # No pending insert
s._pending_insert = FTQInsertReq(...)  # Pending insert exists
# ... later in same @update_ff ...
s._pending_insert = None          # Cleared after consumption → TEMPORARY

# --- RTL Model ---
s.pending_insert_val  = Wire(Bits1)           # valid flag (wire)
s.pending_insert_msg  = Wire(FTQInsertReqBits)  # data (wire)

# In @update: drive combinationally from inputs
@update
def up_pending():
    s.pending_insert_val @= s.bac_to_ftq_val | s.insert_val
    if s.bac_to_ftq_val:
        s.pending_insert_msg @= s.bac_to_ftq_msg
    elif s.insert_val:
        s.pending_insert_msg @= s.insert_msg
```

**Key rule:** If a CL variable is set to `None` after being consumed in `@update_ff`, it maps to a **wire** (`@update` with `@=`), not a register (`@update_ff` with `<<=`). It is temporary state that does not persist across cycles. See Wire vs Register Inference below.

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

### Tag-Filtered Circular Buffer

CL models often use a shared circular buffer where entries carry a tag (e.g., thread ID) and operations filter by tag — linearly scanning all entries to find/count entries matching a specific tag. This pattern has no direct hardware equivalent.

**Decision Table:**

| Condition | Implementation | Trade-off |
|-----------|---------------|-----------|
| Small buffer (≤16 entries) | **Parallel comparator tree** — compare all entries' tag fields in one cycle | O(N) comparators, 1-cycle latency. Confirm with user if N > 16. |
| Need per-tag counts | **Per-tag count registers** — maintain `_count_per_tag[tag]` updated on insert/remove | O(1) lookup, but must stay consistent with buffer state |
| Large buffer (>16 entries) | **Sequential scan FSM** — multi-cycle counter that walks the buffer | Adds latency to every count/find operation |
| Tags known at design time | **Per-tag separate buffers** — each tag gets its own circular buffer | Eliminates filtering entirely, but wastes space if tags are uneven |

**Parallel comparator tree pattern:**

```python
# For each entry, compute tag match in parallel
s.tid_match = [Wire(Bits1) for _ in range(N)]

@update
def up_tid_match():
    for i in range(N):
        s.tid_match[i] @= s.valid[i] & (s.entries[i].tag == s.query_tag)

# Per-tag count: popcount over tid_match signals
@update
def up_tid_count():
    cnt = mk_bits(count_bits)(0)
    for i in range(N):
        cnt = cnt + zext(s.tid_match[i], count_bits)
    s.tid_count @= cnt
```

### Expensive Common-Case Operations

Any operation that is O(N) or requires global state repacking on the common-case path is expensive in hardware. Examples include circular buffer compaction, full-array scans, and dynamic reordering.

**Design principle:** Optimize for the common case, not the rare event.

**Critical distinction:** Expensive operations on **rare events** (error/recovery) can be eliminated or handled with multi-cycle FSMs. Expensive operations on **common-case paths** (every transaction) are a **CL modeling violation** — flag to user and ask for CL model restructuring.

**Decision Table:**

| Condition | Strategy | Notes |
|-----------|----------|-------|
| Rare event (error/recovery) | **Eliminate or defer** — mark entries invalid, skip via filter, or handle asynchronously | Simplest; invalid entries are skipped by parallel comparator tree |
| Common-case path (every transaction) | **Flag as CL modeling violation** — ask user to restructure CL | Do not implement expensive O(N) logic in RTL. Fix the algorithm in CL first. |
| Must maintain invariant | **Multi-cycle FSM** — state machine takes N cycles; stall during operation | Adds stall cycles; only use if invariant is a hard requirement |
| Small N (≤8) | **Single-cycle parallel logic** — priority encoder + shifter | Complex logic, doesn't scale; confirm with user |

**Example — Circular buffer compaction/defragmentation:**

CL models may compact a circular buffer after removing entries — collecting valid entries and repacking them contiguously. In hardware, compaction is a multi-step operation that cannot be atomic.

If compaction is eliminated, the head pointer advances past invalid entries using the parallel comparator tree (find-next-valid logic). This may cause the circular buffer to wrap around gaps, but the tag filter handles this transparently.

### SRAM Read Bubble

CL models may use a `_sram_read_pending` flag to model a 1-cycle SRAM read latency after a pop/remove operation. The head entry is invalid for 1 cycle while the SRAM re-reads.

**Pattern:**

```python
# After pop/remove:
s.head_valid[tid] <<= Bits1(0)                    # deassert valid
s.sram_read_pending[tid] <<= Bits1(1)             # set pending flag

# Next cycle, resolve the bubble:
if s.sram_read_pending[tid]:
    s.sram_read_pending[tid] <<= Bits1(0)
    # Read new head from SRAM/register file
    s.head_reg[tid] <<= read_head_for_tid(tid)
    s.head_valid[tid] <<= Bits1(1)
```

**Design choice:**
- If storage is a **register file** (combinational reads, no latency): preserve the bubble **only if CL cycle accuracy is required**. If the designer confirms cycle accuracy with CL is not needed, eliminate the artificial bubble.
- If storage is **SRAM** (has real 1-cycle read latency): **eliminate the artificial bubble** — the real SRAM already provides the latency. Do not double-bubble.
- If the buffer may grow from register file to SRAM in the future: preserve the bubble now to avoid redesign later.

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

### Callback / Iterator Pattern

CL models may use callback functions or function pointers (e.g., `for_all_entries(tid, func)`) — there is no hardware equivalent of passing a function as a parameter.

**Resolution strategies:**

| Condition | Strategy | Notes |
|-----------|----------|-------|
| Only one caller uses the callback | **Eliminate callback, inline per-caller** — implement the iteration + caller-specific logic as a dedicated operation | Simplest; removes the abstraction entirely |
| Multiple callers with different callbacks | **Iterator interface** — provide start/next/done handshake; caller reads one entry per cycle | General-purpose but multi-cycle; adds latency |
| No RTL caller needs the iteration | **Remove entirely** — if the iteration is only used in CL for testing/debugging, don't implement it in RTL | Reduces hardware complexity |

**Synchronous iteration decision tree:**

When CL iterates over N elements in a single cycle (e.g., `for_all_backward`), this models either a **parallel scan** or a **sequential loop**. Determine which:

1. **If N ≤ 16 and the loop body is simple comparison/MUX** → Implement as parallel comparator tree. Flag to user: "This generates O(N) comparators."
2. **If N > 16 or loop body is complex** → Flag as CL modeling violation. Ask user to convert to:
   - Explicit parallel scan (if one-cycle is required)
   - Explicit sequential iterator FSM (if multi-cycle is acceptable)
3. **If iteration order matters** (e.g., tail→head) → Preserve order in RTL. For parallel scan, add priority encoding. For sequential FSM, decrement counter.

**Example:**

```python
# --- CL Model: callback pattern ---
def for_all_backward(tid, func):
    for entry in s.entries:
        if entry.valid and entry.tid == tid:
            func(entry)  # callback!

# --- RTL Model: inline per-caller ---
# If only BPU's squashBpuHistories() uses this:
@update
def up_squash_bpu():
    for i in range(N):
        if s.valid[i] & (s.entries[i].tag == s.squash_tid):
            # BPU-specific logic inlined here
            s.bpu_hist_update(i)
```

### Resource Sharing vs Duplication

CL helper functions called from multiple code sites may need to be shared or duplicated in hardware. Sharing requires input MUXing and output distribution; duplication uses more area but is simpler and faster.

**Decision table:**

| Condition | Strategy | Notes |
|-----------|----------|-------|
| Small buffer (≤8 entries) | **Duplicate** — simpler, faster, negligible area cost | Logic is small enough that duplication is acceptable |
| Complex method with >3 call sites | **Confirm with user** — sharing may be warranted | Many call sites → significant area if duplicated; sharing saves area but adds MUX delay |
| Large buffer (>8 entries) | **Share with input MUXing** — MUX inputs from multiple control paths, share the logic, distribute output | Saves area; adds 1 MUX delay to critical path |

## PyMTL3 Verilog Translation

When converting PyMTL3 RTL to Verilog via `VerilogTranslationPass`, the following coding patterns were required to make a real-world design (FTQRTL) translatable.

### Coding Patterns Required in RTL Source

**1. Derived parameters must be constructor parameters with defaults**

PyMTL3's Verilog pass treats only constructor parameters and integer literals as compile-time constants. Variables computed inside `construct` are closure variables, which the pass may reject as non-constant (e.g., for slice bounds or array sizes).

```python
# WRONG — entry_addr_bits is a local variable, not a constant
class FTQRTL(Component):
    def construct(s, ftq_entries=8):
        entry_addr_bits = max(1, (ftq_entries - 1).bit_length())  # local var!
        s.addr = InPort(mk_bits(entry_addr_bits))
        # x[:entry_addr_bits] will fail: "slice bounds must be constant!"

# CORRECT — pass as parameter with default, compute only when default (0) is given
class FTQRTL(Component):
    def construct(s, ftq_entries=8, entry_addr_bits=0, count_bits=0):
        if entry_addr_bits == 0:
            entry_addr_bits = max(1, (ftq_entries - 1).bit_length())
        if count_bits == 0:
            count_bits = max(1, ftq_entries.bit_length())
        s.addr = InPort(mk_bits(entry_addr_bits))
        # x[:entry_addr_bits] now works — treated as constant
```

**2. Slice bounds must be constants (or integer closure variables)**

The Verilog pass requires slice bounds to be compile-time constants. `x[:N]`, `x[N:]`, and `x[N:M]` all require `N` and `M` to be constants — either integer literals, constructor parameters, or integer closure variables (with the `visit_Name` patch applied).

```python
# WRONG — n is a local variable computed at runtime
n = s.some_port + 1
s.out @= s.data[:n]             # n is not constant!

# CORRECT — use constructor parameters or literals
s.out @= s.data[:entry_addr_bits]   # entry_addr_bits is a constructor param
s.out @= s.data[4:8]                 # literal constants
s.out @= s.data[i]                   # single-bit select with loop variable is fine
```

**Note:** Loop variables like `i` in `for i in range(N)` are handled as `FreeVar` and work for **single-bit indexing** (`s.data[i]`) but not for **slice bounds** (`s.data[i:i+1]`). The slice bound must be a `bir.Number` (constant), not a `FreeVar`.

**3. BitStruct constructors must use positional or supported keyword args**

```python
# Both work if keyword support is patched:
s.pt @= Point(x=1, y=2)        # keyword
s.pt @= Point(1, 2)             # positional
```

**4. `mk_bits(N)` in update blocks**

`mk_bits` is used to create bit-width types at runtime. The RTLIR generator must recognize it as a valid function call.

```python
# This must be supported by the RTLIR generator
s.val @= mk_bits(8)(0xFF)
```

### Translation Command

After applying the above patterns and patches:

```python
from pymtl3 import *
from pymtl3.passes.backends.verilog import VerilogTranslationPass

dut = FTQRTL()
dut.elaborate()
dut.set_metadata(VerilogTranslationPass.enable, True)
dut.apply(VerilogTranslationPass())
# Generates: FTQRTL__<params>__pickled.v
```

Or use the convenience script:

```bash
python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL -I src/cpu/pyo3/pymtl3
```

## Software vs Hardware Optimization Differences

Patterns that save computation in software often do **not** save hardware area:

| Software Pattern | Hardware Reality |
|-----------------|------------------|
| Early termination (`break` from loop) | All parallel comparators still exist; early exit is just a control signal gating the result |
| Unrolled `for` loops | All iterations exist as parallel hardware; unrolling increases area |
| Conditional execution (`if` inside loop) | Becomes MUXes, not skipped execution; all paths are evaluated, result is selected |
| Dynamic array indexing (`arr[i]` where `i` is signal) | Requires MUX tree or SRAM; cannot directly index register array with signal in PyMTL3 `@update` |
| Recursive function calls | No hardware equivalent; must unroll to fixed-depth iteration or use explicit stack |

**Rule:** In parallel hardware, area is determined by the **worst-case path**, not the average case. Optimize for reducing the number of parallel elements, not for early exit.

## Wire vs Register Inference

CL variables map to RTL wires or registers based on their lifecycle:

| CL Pattern | RTL Mapping | Reason |
|-----------|-------------|--------|
| Variable set in `@update_ff`, read next cycle | **Register** (`@update_ff` with `<<=`) | Value must persist across cycles |
| Variable set to `None`/`0` after consumption in `@update_ff` | **Wire** (`@update` with `@=`) | Temporary value, does not persist |
| Variable used only within one `@update_once` block | **Wire** or **combinational output** | No state retention needed |
| Variable read by combinational interface methods | **Register** if updated in `@update_ff`; **Wire** if computed combinationally | Depends on update timing |

**Example:**
```python
# --- CL Model ---
s._pending_pop = req        # Set when pop arrives
# ... later in same @update_ff ...
s._pending_pop = None       # Cleared after consumption → WIRE in RTL

# --- RTL Model ---
s.pending_pop_val @= s.pop_head_val   # Wire, not register
```

## Simultaneous Operations

In RTL, combinational responses are computed from **current register state only**. Simultaneous incoming operations do **not** affect each other's responses in the same cycle. This matches CL deferred-commit semantics (`@update_ff`).

**Exception:** If the CL model has inter-phase dependencies within a single `@update_ff` block (Phase 2 reads state modified by Phase 1), the RTL must replicate that dependency structure through combinational chaining in `@update`.

## Single Next-State Block Rule

**All state updates must be in a single `@update_ff` block.** If a CL helper modifies state and is called from N places, the RTL must inline the helper's logic N times into the single next-state `@update` block, with each instance using the appropriate state snapshot (current state or next-state from a prior phase).

## Signal-Indexed Array Access

PyMTL3 does not support dynamic array indexing with signal values in `@update` blocks:

```python
# WRONG — not synthesizable
tid = s.some_input
s.out @= s.ftq_status[tid]   # tid is a signal, not a constant

# CORRECT — MUX tree for small arrays
for t in range(max_threads):
    if tid == mk_bits(tid_bits)(t):
        s.out @= s.ftq_status[t]

# CORRECT — SRAM for large arrays
s.rd_addr @= tid
s.out @= s.mem[s.rd_addr]
```

**Threshold:** Parallel comparison (MUX tree) is acceptable for up to 16 elements. Above 16, use SRAM or flag as CL modeling violation.

## Internal State Optimization

Internal state that is **not observable through any interface** may be optimized, merged, or eliminated during RTL conversion, provided the cycle-accurate behavior of all interfaces is preserved.

**Examples:**
- Remove `head_seqnum` register if seqnum can be derived from insert request directly
- Merge redundant pending registers if they serve the same purpose
- Eliminate fields that are never modified after initialization (e.g., `bpu_history_valid` if always True)

## Precompute Pattern (Avoiding MultiWriterError)

A common error during CL→RTL conversion is the **MultiWriterError**: both
`@update` and `@update_ff` blocks try to write the same signal. PyMTL3
forbids this — each signal must be written by exactly one update block.

The solution is the **Precompute Pattern**: compute combinational signals
in `@update`, then latch them into registers in `@update_ff`.

### Pattern

```python
class BTBRTL(Component):
    def construct(s):
        # Combinational hit signal (written by @update ONLY)
        s.access_hit = Wire(Bits1)
        s.access_hit_set = Wire(SetBits)
        s.access_hit_way = Wire(WayBits)

        # Registered pending signal (written by @update_ff ONLY)
        s.access_pending = Wire(Bits1)
        s.access_pending_set = Wire(SetBits)
        s.access_pending_way = Wire(WayBits)

        @update
        def up_access_resp():
            # Combinational: compute hit from current state
            s.access_hit @= Bits1(0)
            s.access_hit_set @= s.access_set_idx
            s.access_hit_way @= WayBits(0)

            for set_idx in range(s.num_sets):
                for way in range(s.assoc):
                    if is_hit:
                        s.access_hit @= Bits1(1)
                        s.access_hit_set @= SetBits(set_idx)
                        s.access_hit_way @= WayBits(way)

        @update_ff
        def up_state():
            if s.reset:
                s.access_pending <<= Bits1(0)
            else:
                # Latch combinational hit into register
                s.access_pending <<= s.access_hit
                s.access_pending_set <<= s.access_hit_set
                s.access_pending_way <<= s.access_hit_way

                # Use the PREVIOUS cycle's pending to update LRU
                if s.access_pending:
                    # ... LRU update using access_pending_* ...
```

### When to Apply

| Situation | Pattern |
|-----------|---------|
| Combinational read result needed next cycle | Precompute in `@update`, latch in `@update_ff` |
| Way selection for update (priority MUX) | Precompute `target_way` in `@update`, use in `@update_ff` |
| Hit detection for MRU update | Precompute `access_hit` in `@update`, latch to `access_pending` in `@update_ff` |
| Any signal written by both combinational and sequential logic | **Always split** into two signals |

### Rule

**Never write the same signal from both `@update` and `@update_ff`.**
If a value is computed combinationally but needed in the next cycle,
create a Wire (combinational) + a registered copy. The `@update_ff`
reads the Wire and latches it into the register.

## Grilling Checklist

Before declaring RTL conversion complete, verify:

1. [ ] **Field usage:** Is each state field modified after initialization? If not, can it be optimized away?
2. [ ] **Interface usage:** Is each defined interface actually called/connected? If not, flag as potentially dead.
3. [ ] **Parameter usage:** Is each method parameter used in the logic? If not, remove from RTL.
4. [ ] **Common-case path:** Are there expensive operations (compaction, parallel scan) on the common-case path? If yes, flag as CL modeling violation.
5. [ ] **Wire vs register:** Are temporary variables (set to None after use) implemented as wires, not registers?
6. [ ] **Signal indexing:** Are all array accesses indexed by constants or loop variables? If signal-indexed, use MUX tree or SRAM.
7. [ ] **Power-of-2 sizes:** Are circular buffer sizes power of 2? If not, flag divider cost.
8. [ ] **Double-bubble:** If using SRAM read bubble, is there also real SRAM latency? Don't double-bubble.
9. [ ] **MultiWriter check:** Is every signal written by exactly one update block (`@update` XOR `@update_ff`)? If a signal needs both, apply the Precompute Pattern.
10. [ ] **Verilog translation:** Does `pymtl3_to_verilog.py` succeed? Fix all RTLIR errors before proceeding to verification.
11. [ ] **No `If()` function:** Are all conditionals Python `if/elif/else` statements (not Z3-style `If()` function calls)?
12. [ ] **Priority MUX defaults:** Does every priority MUX assign a default value before the `if` overrides?
13. [ ] **Formal equivalence (if applicable):** Has the Z3 prover confirmed CL↔RTL equivalence? If RTL has extra pipeline state, use refinement mapping (abstraction function + coupling invariant). See [formal-equivalence-checking.md](formal-equivalence-checking.md).
14. [ ] **Pure helpers in @update_ff:** If using `--fv-strict`, helpers called from `@update_ff` must be pure (no writes to `s.*`, no interface calls, no dynamic alloc, no while/recursion). Pure helpers are auto-inlined by the Z3 translator. Impure helpers must be moved to `@update_once` or inlined manually.
15. [ ] **FV config generated:** Has an FV config file been generated during CL→RTL conversion? It must capture all state mappings, array specs, input mappings, **and output mappings**. See "FV Config Generation" in Step 7.
16. [ ] **Z3 proof passes:** Does `prove_with_config(config)` return `PROVEN`? If `COUNTEREXAMPLE`, fix the bug. If `UNKNOWN` (timeout), reduce parameters or use the legacy manual approach.
17. [ ] **Output mappings complete:** Does `output_mappings` include every observable output — method return values (combinational reads), SendIfcRTL `.val`/`.msg` (module-driven output handshake), and RecvIfcRTL `.rdy` (module-driven ready on input side)? Per ADR-0006, these are proof GOALS (negated and checked by the solver), not assumptions.
18. [ ] **`method_args` correct:** For methods taking runtime arguments, are `method_args` provided? Use a string (shared input name) for scalar args, a dict (field→input) for struct args, or an int (constant) for degenerate parameters (e.g., `tid: 0` when `cfg_num_threads=1`).
19. [ ] **Consumer-driven `send.rdy` NOT mapped:** Is `send.rdy` (downstream consumer ready) left as a free Z3 input? It must NOT appear in `output_mappings` — the module does not drive it, so it cannot be a proof goal.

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
| `@update_once` methods called externally | **CL modeling violation** — cross-component calls should use `CalleeIfcCL`/`CallerIfcCL`. Map to per-instance output ports in RTL. |
| Sequential state mutated outside `@update_ff` | **CL modeling violation** — all sequential state updates must be in a single `@update_ff` method. Convert to buffered operation (pending flag + processing in `@update_ff`). |
| Multi-phase `@update_ff` with inter-phase dependencies | Cannot read Phase 1's `<<=` result in Phase 2 within same cycle. Convert to combinational chaining in `@update` or use multi-cycle FSM. |
| Callback/function pointer in CL model | No hardware equivalent. Eliminate callback: inline per-caller, use iterator interface, or remove entirely. |
| Over-engineering for rare events (e.g., compaction) | Optimize for common case. Mark invalid entries and skip via tag filter instead of compacting. |
| Derived parameters computed inside `construct` | Pass as `construct` parameters with default values; compute only when default (e.g., `0`) is passed |
| Using `x[:N]` or `x[N:]` slice with variable `N` | Ensure `N` is a compile-time constant (constructor parameter or `bir.Number`); PyMTL3 Verilog pass only supports constant slice bounds |
| BitStruct constructor with keyword arguments | PyMTL3 L3 pass must support keyword args; if not, use positional args or patch `BehavioralRTLIRGenL3Pass` |
| `mk_bits(N)` used in update blocks | Ensure `mk_bits` is in `pymtl_functions` set of the RTLIR generator; patch `BehavioralRTLIRGenL1Pass` if needed |
| **MultiWriterError: same signal written by `@update` and `@update_ff`** | **Split into two signals**: a combinational signal (written by `@update` only) and a registered signal (written by `@update_ff` only). The `@update_ff` reads the combinational signal and latches it. See Precompute Pattern below. |
| **Using `If()` function in `@update`/`@update_ff`** | **PyMTL3 RTLIR does not support `If()` as a function call.** Use Python `if/elif/else` statements with `@=`/`<<=` assignments. `If()` is a Z3 construct, not a PyMTL3 RTL construct. |
| **Importing `BitStruct` from `pymtl3.datatypes`** | **The decorator is `@bitstruct` (lowercase), available via `from pymtl3 import *`.** Do not `from pymtl3.datatypes import BitStruct`. |
| **Not verifying Verilog translation before formal verification** | **Always run `pymtl3_to_verilog.py` first** to catch RTLIR issues. Formal verification on non-synthesizable RTL is meaningless. |
| **Priority MUX written as nested `if` without default** | **Always assign a default value first**, then override with `if` conditions in priority order. Without a default, unselected paths leave signals unwritten. |
| **Missing `output_mappings` in FV config** | **Per ADR-0006, output equivalence is a proof GOAL, not an assumption.** Every observable output — method return values, SendIfcRTL `.val`/`.msg`, RecvIfcRTL `.rdy` — must be listed in `output_mappings`. Without it, the prover only checks state transitions, not interface outputs. |
| **Mapping consumer-driven `send.rdy` in `output_mappings`** | **`send.rdy` is driven by the downstream consumer, NOT by the module.** It is a free Z3 input and must NOT appear in `output_mappings`. Only module-driven signals (`.val`, `.msg`, and the module's own `recv.rdy`) are proof goals. |
| **Missing `method_args` for parameterized methods** | **Methods like `head(tid)`, `count(tid)`, `get_by_index(idx)` take runtime arguments.** If `method_args` is omitted, the translator raises `Unresolved name: tid`. Provide a string (shared input), dict (struct fields), or int (constant for degenerate params). |
| **Sort mismatch: `BitVec + ArithRef`** | **`If(cond, 1, 0)` with Python ints produces a Z3 ArithRef (Int sort), not a BitVec.** Adding it to a BitVec state variable raises `sort mismatch`. The translator's `_coerce_arith_operands` handles this, but if you see the error, ensure the `visit_If` merge produces a BitVec sort for int-typed branches. |
