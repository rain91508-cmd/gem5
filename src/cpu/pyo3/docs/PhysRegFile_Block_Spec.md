# PhysRegFile — Physical Register File Block Specification

## 1. Block Overview

The PhysRegFile stores actual data values for all renameable physical registers
(integer, floating-point, vector, vector-element, predicate, matrix, and
condition-code). It provides read ports for execution units and write ports for
the writeback stage. It does **not** store miscellaneous (control/status)
register data — misc registers live in a separate CSR register file accessible
via the ThreadContext (see Section 5.3 and Section 8.1).

In an SMT configuration, the PhysRegFile is **shared across all hardware
threads**. Each thread has its own rename map and free-list partition, but the
underlying SRAM arrays and physical register IDs are unified. The total
physical register count must accommodate all threads' architected registers
plus a shared free pool.

In gem5, the PhysRegFile is implemented in
[regfile.hh](file:///home/cp/gem5/src/cpu/o3/regfile.hh) and
[regfile.cc](file:///home/cp/gem5/src/cpu/o3/regfile.cc). It composes multiple
`RegFile` instances (one per renameable register class) and a set of
`PhysRegId` vectors for identity tracking.

---

## 2. Detailed Functionality

### 2.1 Register Classes

The PhysRegFile maintains **seven** sub-files, one per renameable register
class, plus a `PhysRegId`-only vector for the non-renameable misc class:

| Class | gem5 Enum | Sub-File | Data Width | Notes |
|-------|-----------|----------|------------|-------|
| Integer | `IntRegClass` | `intRegFile` | `RegVal` (arch-width, e.g. 64b) | Scalar GPRs |
| Floating-point | `FloatRegClass` | `floatRegFile` | `RegVal` (arch-width, e.g. 64b) | Scalar FPRs |
| Vector | `VecRegClass` | `vectorRegFile` | `VecRegBytes` (ISA-specific, e.g. 2048b for SVE) | Wide — see Section 2.3 |
| Vector-element | `VecElemClass` | `vectorElemRegFile` | `RegVal` (element-width) | Per-lane scalar view of vector regs |
| Predicate | `VecPredRegClass` | `vecPredRegFile` | `VecPredRegBytes` (ISA-specific) | Wide — see Section 2.3 |
| Matrix | `MatRegClass` | `matRegFile` | `MatRegBytes` (ISA-specific) | Wide — see Section 2.3 |
| Condition-code | `CCRegClass` | `ccRegFile` | `RegVal` (arch-width) | Scalar CC regs |
| Miscellaneous | `MiscRegClass` | **none** (PhysRegId-only) | N/A | No data in PhysRegFile; see Section 2.4 |

Each sub-file is a flat array of `NumPhysRegs[class]` entries, each
`DataWidth[class]` bits wide.

### 2.2 Vector-Element Register File Sizing

The vector-element sub-file has a derived size:
```
NumPhysVecElemRegs = NumPhysVecRegs × (NumArchVecElemRegs / NumArchVecRegs)
```
In gem5 ([regfile.cc:62-65](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L62-L65)),
the VecElemClass reg file is sized to `numPhysicalVecRegs * (elemsPerVec)`,
where `elemsPerVec = regClasses.at(VecElemClass)->numRegs() /
regClasses.at(VecRegClass)->numRegs()`. Each vector register has
`elemsPerVec` element lanes, each addressable as a separate scalar register.

The sizing formula assumes a fixed ratio between architectural vector-element
and vector registers. If the ISA permits variable-length vectors (e.g., SVE
with runtime VL), `elemsPerVec` must be set to the **maximum** supported
value so that all possible element lanes have a physical register entry.

### 2.3 Wide Register Support

Vector, predicate, and matrix registers may exceed `RegVal` width (typically
64 bits). In gem5:

- **Scalar classes** (Int, Float, VecElem, CC): `getReg()` returns `RegVal`
  directly ([regfile.hh:173-203](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L173-L203)).
- **Wide classes** (VecReg, VecPredReg, MatReg): `getReg(phys_reg, void*)`
  copies via `memcpy` into a caller-provided buffer
  ([regfile.hh:218-234](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L218-234));
  `getWritableReg()` returns a raw pointer into the internal storage
  ([regfile.hh:244-260](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L244-260)).

For hardware, wide register transfers use one of:
1. **Wide data bus** (`WIDE_REGISTER_MODE = WIDE_BUS`): `MaxDataWidth`-bit bus
   sized to the widest register class. Simplest control logic but largest bus
   width. Preferred when the widest register class is ≤ 4× the scalar width.
2. **Multi-beat transfer** (`WIDE_REGISTER_MODE = MULTI_BEAT`): `DataWidth`-wide
   bus with beat count = `ceil(WidestRegBits / DataWidth)` and a `rf_wide_beat`
   counter. Most area-efficient; preferred when the widest register class
   significantly exceeds scalar width (e.g., SVE 2048b vectors on a 64b bus).
3. **Separate wide port** (`WIDE_REGISTER_MODE = DEDICATED_PORT`): Dedicated
   wide-register read/write ports with index-based addressing into the vector
   SRAM. Reduces contention on scalar ports but adds port area.

Selection guidance: use `WIDE_BUS` for designs where `MaxDataWidth ≤ 256b`;
use `MULTI_BEAT` for wider registers where bus routing area dominates; use
`DEDICATED_PORT` when wide and scalar accesses are known to issue in the same
cycle frequently.

The `getWritableReg()` method in gem5 returns a raw pointer into the SRAM
storage for in-place wide register modification. In hardware, this maps to a
read-modify-write sequence on the wide register SRAM: read the full register,
modify the relevant bytes/lanes, and write back. There is no direct "pointer"
access in hardware; the SRAM port must perform the full transaction.

### 2.4 MiscRegClass Special Handling

Misc registers (`MiscRegClass`) are **non-renameable** — they use a fixed
architectural-to-physical mapping
([rename_map.hh:237-241](file:///home/cp/gem5/src/cpu/o3/rename_map.hh#L237-241))
and are not allocated from the free list. Critically, the PhysRegFile contains
**no `RegFile` instance** for misc registers
([regfile.hh:102-103](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L102-103):
only `std::vector<PhysRegId> miscRegIds` — no `RegFile miscRegFile`).

Misc register data lives in the ThreadContext (CSR file) and is:
- **Read** via `ThreadContext::readMiscReg()` at execute time
- **Written** via `ThreadContext::setMiscReg()` only at commit time through
  `updateMiscRegs()` ([commit.cc:1025](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1025))

The PhysRegFile provides `getMiscRegId(RegIndex)` to look up the `PhysRegId`
for a given misc register index
([regfile.hh:168-170](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L168-L170)).
This returns a pointer into the `miscRegIds` vector using the fixed mapping:
architectural misc register index `i` maps to `miscRegIds[i]`. In hardware,
this is a simple constant-offset lookup into the `PhysRegId` table — no
content-addressable search is needed.

For the hardware implementation of misc register data storage, see
Section 5.3 (CSR Register File) and Section 8.1 (gem5 deviation).

### 2.5 Register File Initialization

On construction, the PhysRegFile:

1. Allocates `RegFile` instances for each renameable class with the specified
   physical register count.
2. Creates `PhysRegId` entries for every register across all classes, each
   carrying:
   - `classValue()`: register class enum
   - `index()`: index within the class sub-file
   - `flatIndex()`: monotonically increasing flat index across all classes
   (Int → Float → Vec → VecElem → VecPred → Mat → CC → Misc)
3. After construction, the CPU calls `initFreeList()`
   ([regfile.cc:144-194](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L144-L194))
   to populate the `UnifiedFreeList` with all `PhysRegId` entries from
   renameable classes (all except Misc). Note: `initFreeList()` is a separate
   public method, not part of the constructor.

The `initFreeList()` method uses the `IdRange` type alias
(`std::pair<PhysIds::iterator, PhysIds::iterator>`,
[regfile.hh:71-72](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L71-L72))
to pass iterator ranges for each class's `PhysRegId` vector to the
`UnifiedFreeList::addRegs()` method. In hardware, this corresponds to
sequential population of the free list from each class's `PhysRegId` pool
during reset.

The `totalNumRegs` counter includes misc register IDs
([regfile.cc:79-83](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L79-L83)):
```
totalNumRegs = NumPhysIntRegs + NumPhysFloatRegs + NumPhysVecRegs
             + NumPhysVecElemRegs + NumPhysVecPredRegs + NumPhysMatRegs
             + NumPhysCCRegs + NumMiscRegs
```
This flat index space is used by the Scoreboard to track readiness across all
register classes (including Misc) in a single bit vector. However, **no data
SRAM exists for Misc registers** — the Misc portion of the flat index space
maps to the separate CSR file, not to any PhysRegFile SRAM.

After reset, **SRAM contents are undefined**. The free list is populated with
all physical register IDs, but no initial data values are written. Architected
register state is loaded separately by the thread initialization sequence
before any instruction issues. A hardware implementation must ensure that the
Scoreboard marks all registers as "not ready" until their initial values are
written via the writeback path.

The flat index assignment order is:
```
[IntRegs 0..N_int-1] [FloatRegs 0..N_float-1] [VecRegs 0..N_vec-1]
[VecElemRegs 0..N_vecelem-1] [VecPredRegs 0..N_vecpred-1]
[MatRegs 0..N_mat-1] [CCRegs 0..N_cc-1] [MiscRegs 0..N_misc-1]
```

---

## 3. Interfaces

The PhysRegFile has two external interface groups, as defined in the top-level
spec Section 3.3.11.

### 3.1 Execute → PhysRegFile (Read Request)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_read_req_valid[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × 1 | Execute → PhysRegFile | Per-source-operand read request valid |
| `rf_read_phys_reg[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × PhysRegIdWidth | Execute → PhysRegFile | Physical register to read per source operand |
| `rf_read_reg_class[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × RegClassWidth | Execute → PhysRegFile | Register class per source operand (for sub-file dispatch) |
| `rf_read_ready` | 1 | PhysRegFile → Execute | Read port ready (backpressure) |

`PhysRegIdWidth` decomposes as:
- `phys_reg_class`: `RegClassWidth` bits (register class selector)
- `phys_reg_index`: `log2(MaxPhysRegsPerClass)` bits (index within class)

`rf_read_reg_class` is carried explicitly for sub-file dispatch. It is
redundant with the class field embedded in `rf_read_phys_reg` but is provided
as a separate signal to avoid decoding latency on the critical read path.

`rf_read_ready` indicates whether the register file can accept all requested
reads in the current cycle. When deasserted, the IQ must not issue instructions
whose source operands cannot be serviced. Under the design invariant that the
IQ never issues more source-operand reads than available read ports, this
signal is always asserted; it is included for correctness in implementations
that decouple issue width from port count.

See top-level spec Section 3.4.17.

### 3.2 PhysRegFile → Execute (Read Data Response)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_read_data[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × DataWidth | PhysRegFile → Execute | Read data for each accepted source operand |

For wide registers (Vec, VecPred, Mat), `DataWidth` may be extended to
`MaxDataWidth`, or a multi-beat protocol is used (see Section 2.3 and
Section 3.5).

### 3.3 Writeback → PhysRegFile (Write Request)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_write_req_valid[WritebackWidth]` | WritebackWidth × 1 | Writeback → PhysRegFile | Per-writeback-slot write request valid |
| `rf_write_phys_reg[WritebackWidth]` | WritebackWidth × PhysRegIdWidth | Writeback → PhysRegFile | Destination physical register per slot |
| `rf_write_data[WritebackWidth]` | WritebackWidth × DataWidth | Writeback → PhysRegFile | Data to write per slot |
| `rf_write_reg_class[WritebackWidth]` | WritebackWidth × RegClassWidth | Writeback → PhysRegFile | Register class per slot (for sub-file dispatch) |

`rf_write_reg_class` is redundant with the class field embedded in
`rf_write_phys_reg` but is provided as a separate signal to avoid decoding
latency on the write dispatch path.

**gem5 mapping:**
- `cpu->getReg(phys_reg)` → `rf_read_req` + `rf_read_data`
  ([regfile.hh:173](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L173))
- `cpu->setReg(phys_reg, val)` → `rf_write_req`
  ([regfile.hh:263](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L263))

### 3.4 Writeback → PhysRegFile (Wide Register Write)

For wide registers that use multi-beat transfer:

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_write_wide_valid` | 1 | Writeback → PhysRegFile | Wide write in progress (one wide write at a time) |
| `rf_write_wide_beat` | log2(WideBeats) | Writeback → PhysRegFile | Beat index (0 to WideBeats-1) |
| `rf_write_wide_data` | DataWidth | Writeback → PhysRegFile | Beat data |
| `rf_write_wide_last` | 1 | Writeback → PhysRegFile | Last beat indicator |

Only used when `WIDE_REGISTER_MODE = MULTI_BEAT`.

### 3.5 PhysRegFile → Execute (Wide Register Read Response)

For wide registers that use multi-beat transfer:

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_read_wide_valid` | 1 | PhysRegFile → Execute | Wide read response in progress |
| `rf_read_wide_beat` | log2(WideBeats) | PhysRegFile → Execute | Beat index (0 to WideBeats-1) |
| `rf_read_wide_data` | DataWidth | PhysRegFile → Execute | Beat data |
| `rf_read_wide_last` | 1 | PhysRegFile → Execute | Last beat indicator |

Only used when `WIDE_REGISTER_MODE = MULTI_BEAT`. The read response follows
the same beat-counting protocol as the write path (Section 3.4). The
PhysRegFile sends `WideBeats` consecutive beats for a single wide register
read, with `rf_read_wide_last` asserted on the final beat. The execute unit
must buffer all beats before the full wide operand is available.

---

## 4. Timing

### 4.1 Read Latency

The read latency is controlled by the `RF_READ_LATENCY` design parameter:

- **`RF_READ_LATENCY = 0` (combinational)**: The execute stage asserts
  `rf_read_req_valid` and `rf_read_phys_reg` in the same cycle that it
  receives `rf_read_data`. This matches gem5's synchronous `getReg()` call
  pattern where the read is a direct array access with no pipeline delay.

- **`RF_READ_LATENCY = 1` (registered)**: Request in cycle N, data available
  in cycle N+1. This adds one cycle of issue-to-execute latency but eases
  SRAM access time constraints. The IQ must account for this additional
  latency in its wakeup/select timing.

### 4.2 Write Latency

Writes are **single-cycle**: `rf_write_req_valid` is asserted in cycle N and
the data is committed to the SRAM by the end of cycle N. The written value is
available for forwarding/bypass in cycle N+1 (or cycle N if bypass paths are
combinational).

### 4.3 Port Arbitration Timing

Multiple execution units may request reads in the same cycle. The PhysRegFile
must arbitrate among:
- **Read ports**: Up to `MaxWidth × MaxSrcRegs` simultaneous read requests
  (each issued instruction may read up to `MaxSrcRegs` source operands).
- **Write ports**: Up to `WritebackWidth` simultaneous write requests (one
  per completing instruction).

Arbitration is purely structural (port-limited), not temporal. Requests that
exceed available ports are **stalled** by the IQ's issue logic — the IQ must
not issue more instructions than the register file can service. This is a
structural hazard constraint enforced by the IQ select logic.

### 4.4 Same-Cycle Write-Then-Read Bypass

When a write and a read target the same physical register in the same cycle,
the **bypass MUX selects the write data over the SRAM read data**:

```
if (rf_write_req_valid[w] &&
    rf_write_phys_reg[w] == rf_read_phys_reg[s]) {
    rf_read_data[s] = rf_write_data[w];   // bypass: write data wins
} else {
    rf_read_data[s] = regfile_read;        // SRAM read
}
```

This rule applies regardless of `RF_READ_LATENCY`:
- **`RF_READ_LATENCY = 0`**: The bypass is a combinational MUX. The write
  data from cycle N is selected over the SRAM read (which reflects cycle N-1
  state) when both target the same register.
- **`RF_READ_LATENCY = 1`**: The bypass must be registered alongside the
  read data. The write data from cycle N is forwarded to the read response
  in cycle N+1, overriding the registered SRAM output.

Multiple write ports may match the same read; in that case, the **highest-
priority writeback slot** (determined by a fixed priority encoding, typically
lowest slot index wins) supplies the bypass data.

### 4.5 Multi-Beat Transfer Arbitration

When `WIDE_REGISTER_MODE = MULTI_BEAT`, a wide register write occupies the
write port of its sub-file for `WideBeats` consecutive cycles. During this
period:

- **Normal (scalar) writes to the same sub-file are stalled**. The writeback
  stage must buffer pending scalar writes to that sub-file until the multi-beat
  transfer completes.
- **Normal writes to other sub-files proceed unimpeded**. Only the sub-file
  undergoing the multi-beat transfer is locked.
- **At most one multi-beat transfer per sub-file** is in progress at any time.
  The writeback stage must not initiate a second multi-beat write to the same
  sub-file until the first completes.

For wide reads, the same locking applies: the read port of the sub-file is
occupied for `WideBeats` cycles. The IQ must not issue another instruction
that reads from the same sub-file during a multi-beat read transfer.

---

## 5. Data Structure

### 5.1 Per-Class Register File SRAMs

Each renameable register class has a dedicated SRAM array:

```
┌─────────────────────────────────────────────────────┐
│                  PhysRegFile                         │
│                                                      │
│  ┌──────────────────────────────┐                    │
│  │ IntRegFile                   │                    │
│  │ [NumPhysIntRegs × IntDataW]  │ ← RegVal width    │
│  └──────────────────────────────┘                    │
│  ┌──────────────────────────────┐                    │
│  │ FloatRegFile                 │                    │
│  │ [NumPhysFloatRegs × FltDataW]│ ← RegVal width    │
│  └──────────────────────────────┘                    │
│  ┌──────────────────────────────┐                    │
│  │ VecRegFile                   │                    │
│  │ [NumPhysVecRegs × VecDataW]  │ ← VecRegBytes     │
│  └──────────────────────────────┘                    │
│  ┌──────────────────────────────┐                    │
│  │ VecElemRegFile               │                    │
│  │ [NumPhysVecElemRegs × ElemDW]│ ← RegVal width    │
│  └──────────────────────────────┘                    │
│  ┌──────────────────────────────┐                    │
│  │ VecPredRegFile               │                    │
│  │ [NumPhysVecPredRegs × VPDW]  │ ← VecPredRegBytes │
│  └──────────────────────────────┘                    │
│  ┌──────────────────────────────┐                    │
│  │ MatRegFile                   │                    │
│  │ [NumPhysMatRegs × MatDataW]  │ ← MatRegBytes     │
│  └──────────────────────────────┘                    │
│  ┌──────────────────────────────┐                    │
│  │ CCRegFile                    │                    │
│  │ [NumPhysCCRegs × CCDataW]    │ ← RegVal width    │
│  └──────────────────────────────┘                    │
│                                                      │
│  miscRegIds: PhysRegId[NumMiscRegs]  (no data SRAM)  │
└──────────────────────────────────────────────────────┘
```

### 5.2 Internal Storage Layout

Each `RegFile` instance (gem5 [cpu/regfile.hh:41-105](file:///home/cp/gem5/src/cpu/regfile.hh#L41-L105))
uses a flat byte array:
- `data`: `std::vector<uint8_t>` of size `numRegs × regBytes`
- Address of register `idx`: `data.data() + (idx << regShift)`
- `regShift = ceilLog2(regBytes)` enables power-of-2 aligned access

For hardware, each sub-file maps to a synchronous SRAM:
- Depth: `NumPhysRegs[class]`
- Width: `DataWidth[class]` bits
- Read ports: `ReadPorts[class]`
- Write ports: `WritePorts[class]`

### 5.3 CSR Register File (Separate)

Misc register data does **not** reside in the PhysRegFile. A separate CSR
register file holds this data (see Section 8.1 for the gem5 deviation). The
CSR file is:
- Depth: `NumMiscRegs` (ISA-defined, e.g., 256–1024)
- Width: `DataWidth` (arch-width, e.g., 64 bits)
- Written only at commit time (non-speculative)
- Read by execution units for CSR-reading instructions

### 5.4 Flat Index Offset Table

The flat index space is partitioned across register classes. The offset table
below defines the starting flat index for each class, enabling the Scoreboard
to map a `PhysRegId.flatIndex()` to a single bit position:

| Class | Offset | Count | Flat Index Range |
|-------|--------|-------|------------------|
| IntReg | 0 | `NumPhysIntRegs` | `[0, NumPhysIntRegs - 1]` |
| FloatReg | `NumPhysIntRegs` | `NumPhysFloatRegs` | `[NumPhysIntRegs, NumPhysIntRegs + NumPhysFloatRegs - 1]` |
| VecReg | `NumPhysIntRegs + NumPhysFloatRegs` | `NumPhysVecRegs` | `[offset, offset + NumPhysVecRegs - 1]` |
| VecElemReg | `+ NumPhysVecRegs` | `NumPhysVecElemRegs` | `[offset, offset + NumPhysVecElemRegs - 1]` |
| VecPredReg | `+ NumPhysVecElemRegs` | `NumPhysVecPredRegs` | `[offset, offset + NumPhysVecPredRegs - 1]` |
| MatReg | `+ NumPhysVecPredRegs` | `NumPhysMatRegs` | `[offset, offset + NumPhysMatRegs - 1]` |
| CCReg | `+ NumPhysMatRegs` | `NumPhysCCRegs` | `[offset, offset + NumPhysCCRegs - 1]` |
| MiscReg | `+ NumPhysCCRegs` | `NumMiscRegs` | `[offset, offset + NumMiscRegs - 1]` |

The Scoreboard uses `totalNumRegs` as its bit-vector length. Each bit
corresponds to one flat index; bit `flatIndex` is set when the register is
ready (written) and clear when it is pending.

### 5.5 Scoreboard Interaction

The PhysRegFile has an **implicit** relationship with the Scoreboard via the
flat index. The Scoreboard tracks register readiness using the same flat index
space (Section 5.4). When the writeback stage writes a register, it sets the
corresponding Scoreboard bit; when an instruction issues, it checks the
Scoreboard bits for its source operands.

The PhysRegFile itself does not drive the Scoreboard directly. The writeback
stage is responsible for asserting the Scoreboard's write-enable signal
concurrently with `rf_write_req_valid`. Similarly, the IQ checks the
Scoreboard before asserting `rf_read_req_valid`. The PhysRegFile is a pure
data storage element with no readiness tracking logic.

---

## 6. Port Model

### 6.1 Read Ports Per Class

Each register class sub-file requires read ports to service concurrent source
operand reads from issued instructions.

| Class | ReadPorts | Rationale |
|-------|-----------|-----------|
| Int | `IssueWidth × MaxIntSrcPerInst` | Typical: 2 read ports per int ALU × IssueWidth |
| Float | `IssueWidth × MaxFltSrcPerInst` | Typical: 2 read ports per FP unit × IssueWidth |
| Vec | `IssueWidth × MaxVecSrcPerInst` | Fewer vector issue slots; 1–2 ports typical |
| VecElem | Shares Vec ports or separate `IssueWidth × 1` | Element access is scalar-width |
| VecPred | `IssueWidth × 1` | Predicate reads are typically 1 per instruction |
| Mat | `IssueWidth × 1` | Matrix ops are rare, low port pressure |
| CC | `IssueWidth × 1` | Condition-code reads are infrequent |

**Total read ports across all classes**: sum of per-class read ports. The
total number of source-operand read requests per cycle is bounded by
`MaxWidth × MaxSrcRegs` (see Section 3.1). In a typical 4-wide machine:
8–12 int, 4–8 float, 2–4 vector, 2–4 CC.

### 6.2 Write Ports Per Class

| Class | WritePorts | Rationale |
|-------|------------|-----------|
| Int | `WritebackWidth` | Up to `WritebackWidth` int results per cycle |
| Float | `WritebackWidth` | Up to `WritebackWidth` FP results per cycle |
| Vec | `WritebackWidth` | Typically 1–2 vector writeback ports |
| VecElem | Shares Vec or separate `WritebackWidth` | Element writes are scalar-width |
| VecPred | `WritebackWidth` | 1–2 predicate writeback ports |
| Mat | `WritebackWidth` | 1 matrix writeback port |
| CC | `WritebackWidth` | 1–2 CC writeback ports |

**Total write ports across all classes**: sum of per-class write ports. The
total number of write requests per cycle is bounded by `WritebackWidth`.

### 6.3 Banking Strategy

For area and timing optimization, large register files (especially int and
float) may be banked:

- **Bank by even/odd register index**: 2 banks, each with half the ports.
  Concurrent accesses to different banks proceed in parallel; same-bank
  conflicts stall one request. Bank selection is `phys_reg_index[0]`.
- **Bank by register class**: inherently already banked — each class is a
  separate SRAM. This is the primary banking dimension.
- **Multi-ported SRAM via replication**: duplicate the SRAM array for each
  read port (area cost) or use time-multiplexed access (cycle cost).

Recommended: separate per-class SRAMs (already natural) with 2-bank
even/odd partitioning for the high-pressure int and float files.

For multi-banked designs, the IQ issue logic must account for bank conflicts:
two source operands mapping to the same bank cannot be read in the same cycle.
The IQ must either serialize their issue or provide dual read ports per bank.
The bank conflict check can be performed by comparing `phys_reg_index[0]` of
all source operands for the same class.

### 6.4 Forwarding Bypass Paths

To avoid register file read latency for back-to-back dependent instructions,
the writeback result is forwarded (bypassed) directly to the execution unit's
source operand input:

```
Writeback ──┬──→ PhysRegFile (write port)
            │
            └──→ Bypass MUX ──→ Execute source operand input
                    ↑
              PhysRegFile read port ──┘ (fallback if no bypass match)
```

The bypass comparator checks:
```
if (rf_write_req_valid &&
    rf_write_phys_reg == rf_read_phys_reg[slot]) {
    rf_read_data[slot] = rf_write_data;  // bypass
} else {
    rf_read_data[slot] = regfile_read;    // SRAM read
}
```

When multiple writeback slots match the same read operand, the bypass MUX
applies a fixed priority (lowest writeback slot index wins). See Section 4.4
for the formal same-cycle write-then-read timing rule.

This is a **combinational** path within the execute stage. The bypass MUX adds
to the critical path (writeback data → bypass → execute ALU input) and may
require timing-driven pipelining.

---

## 7. Design Parameters

| Parameter | Description | Typical Value | Derived From |
|-----------|-------------|---------------|--------------|
| `NumPhysIntRegs` | Physical integer registers | 256–512 | Top-level spec `NumPhysRegs` per class |
| `NumPhysFloatRegs` | Physical floating-point registers | 256–512 | Top-level spec `NumPhysRegs` per class |
| `NumPhysVecRegs` | Physical vector registers | 128–256 | Top-level spec `NumPhysRegs` per class |
| `NumPhysVecElemRegs` | Physical vector-element registers | `NumPhysVecRegs × ElemsPerVec` | Derived (Section 2.2) |
| `NumPhysVecPredRegs` | Physical predicate registers | 128–256 | Top-level spec `NumPhysRegs` per class |
| `NumPhysMatRegs` | Physical matrix registers | 64–128 | Top-level spec `NumPhysRegs` per class |
| `NumPhysCCRegs` | Physical condition-code registers | 128–256 | Top-level spec `NumPhysRegs` per class |
| `NumMiscRegs` | Miscellaneous (CSR) registers (ISA-defined) | 256–1024 | ISA-specific; no data in PhysRegFile |
| `IntDataWidth` | Integer register data width | 64 | Arch-width `RegVal` |
| `FltDataWidth` | Float register data width | 64 | Arch-width `RegVal` |
| `VecDataWidth` | Vector register data width | 512–2048 | ISA-specific `VecRegBytes × 8` |
| `VecElemDataWidth` | Vector element data width | 64 | Arch-width `RegVal` |
| `VecPredDataWidth` | Predicate register data width | 256–512 | ISA-specific `VecPredRegBytes × 8` |
| `MatDataWidth` | Matrix register data width | 512–4096 | ISA-specific `MatRegBytes × 8` |
| `CCDataWidth` | Condition-code register data width | 64 | Arch-width `RegVal` |
| `MaxDataWidth` | Max across all classes | max of above | For wide bus sizing |
| `ReadPorts[class]` | Read ports per class sub-file | 2–8 per class | Section 6.1 |
| `WritePorts[class]` | Write ports per class sub-file | 1–4 per class | Section 6.2 |
| `PhysRegIdWidth` | Physical register ID width | `RegClassWidth + log2(MaxPhysRegsPerClass)` | Top-level spec Section 3.4.17 |
| `RegClassWidth` | Register class selector width | `ceil(log2(NumRegClasses))` = 3–4 bits | 8 classes |
| `MaxWidth` | Issue width (max simultaneous instructions) | 4–8 | Top-level spec |
| `MaxSrcRegs` | Max source operands per instruction | 3–4 | ISA-specific |
| `WritebackWidth` | Max simultaneous writes | 2–4 | Top-level spec |
| `RF_READ_LATENCY` | Read latency in cycles | 0 or 1 | Design choice (Section 4.1) |
| `WIDE_REGISTER_MODE` | Wide register transfer mode | `MULTI_BEAT`, `WIDE_BUS`, or `DEDICATED_PORT` | Design choice (Section 2.3) |
| `WideBeats` | Beats per wide register (if multi-beat) | `ceil(MaxDataWidth / DataWidth)` | Derived |

---

## 8. gem5 Deviations

### 8.1 Separate CSR File for Misc Registers

**gem5 approach:** Misc register data lives in the `ThreadContext`, which is a
software abstraction accessible via `readMiscReg()`/`setMiscReg()` methods.
The `PhysRegFile` has `PhysRegId` entries for misc registers (for scoreboard
tracking) but no data storage
([regfile.hh:102-103](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L102-103)).

**HW deviation:** A hardware implementation must provide a dedicated CSR
register file (SRAM array) separate from the PhysRegFile:
- **Write path**: Commit → CSR file via `cmt_csr_write_valid` /
  `cmt_csr_write_idx` / `cmt_csr_write_data` (only at commit time; see
  top-level spec Section 3.3.25)
- **Read path**: Execute → CSR file via `csr_read_valid` / `csr_read_idx` /
  `csr_read_data` (for CSR-reading instructions)
- The CSR file is architecturally committed state — **not** subject to
  speculative rollback

### 8.2 Wide Register Multi-Beat Protocol

**gem5 approach:** Wide registers (Vec, VecPred, Mat) are accessed via
`memcpy` or pointer dereference — no width abstraction needed in software.

**HW deviation:** When `WIDE_REGISTER_MODE = MULTI_BEAT`, wide register
transfers use a beat-counting protocol over the `DataWidth` bus:
- The writeback stage asserts `rf_write_wide_valid` and sends
  `WideBeats` consecutive beats via `rf_write_wide_data` + `rf_write_wide_beat`
- The PhysRegFile reassembles beats into the full wide register entry
- `rf_write_wide_last` signals the final beat
- Reads use the reverse protocol (PhysRegFile sends beats to Execute;
  see Section 3.5)
- The register file write port is locked for the duration of the multi-beat
  transfer

This is a structural hazard: no other write to the same sub-file can proceed
during a multi-beat transfer (see Section 4.5 for arbitration details).

### 8.3 gem5's Flat Index Scheme

**gem5 approach:** Each `PhysRegId` carries a `flatIndex` that uniquely
identifies it across all register classes. Flat indices are assigned
sequentially: Int[0..N-1], Float[0..M-1], Vec[0..P-1], etc.
([regfile.cc:86-140](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L86-L140)).

**HW deviation:** The flat index is derivable from `(class, index)` via a
simple offset table (Section 5.4) and need not be a separate physical wire.
The `PhysRegIdWidth` signal carries `phys_reg_class` + `phys_reg_index`; the
flat index can be computed locally in the PhysRegFile for SRAM addressing if
a unified address space is desired, or each sub-file can be addressed
independently via the class selector.

### 8.4 gem5's `setReg(InvalidRegClass)` No-Op

**gem5 behavior:** `setReg(PhysRegIdPtr, RegVal)` silently ignores writes
to `InvalidRegClass`
([regfile.hh:269-270](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L269-270));
however, the `setReg(PhysRegIdPtr, const void*)` overload does **not**
handle `InvalidRegClass` and would panic if called with that class.
A hardware implementation should gate `rf_write_req_valid` at the source
(writeback stage) so that invalid-class writes are never asserted, rather
than relying on a no-op path inside the PhysRegFile.

---

## References

- gem5 `PhysRegFile` class: [regfile.hh](file:///home/cp/gem5/src/cpu/o3/regfile.hh),
  [regfile.cc](file:///home/cp/gem5/src/cpu/o3/regfile.cc)
- gem5 base `RegFile` class: [cpu/regfile.hh](file:///home/cp/gem5/src/cpu/regfile.hh)
- gem5 `RegClass` / `PhysRegId`: [reg_class.hh](file:///home/cp/gem5/src/cpu/reg_class.hh)
- Top-level spec Section 2.1: Block hierarchy (PhysRegFile position in pipeline)
- Top-level spec Section 2.15: PhysRegFile overview
- Top-level spec Section 3.3.11: IEW/Execute → PhysRegFile interface
- Top-level spec Section 3.3.25: Commit ↔ ThreadContext (CSR File) interface
- Top-level spec Section 3.4.17: PhysRegIdWidth compound type expansion
- Top-level spec Section 5.4: Register file port arbitration
- Top-level spec Section 5.7: Design parameter summary
