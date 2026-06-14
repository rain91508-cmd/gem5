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
plus a shared free pool. The SRAM arrays are **thread-agnostic** — they are
indexed solely by `(reg_class, phys_reg_index)` with no thread-ID tagging.
Thread isolation is provided entirely by the per-thread rename maps, which
ensure that each thread's architected registers map to disjoint physical
register IDs. In gem5, this is reflected by the single shared `regFile`
instance ([cpu.hh:436](file:///home/cp/gem5/src/cpu/o3/cpu.hh#L436)) accessed
by all threads via their respective rename maps. Because the SRAM arrays are
shared with no thread-ID tagging, a multi-beat transfer initiated by one
thread locks the sub-file port for **all** threads (see Section 4.5 for SMT
interaction with multi-beat port locking).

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
| Integer | `IntRegClass` | `intRegFile` | `IntDataWidth` | Scalar GPRs |
| Floating-point | `FloatRegClass` | `floatRegFile` | `FltDataWidth` | Scalar FPRs |
| Vector | `VecRegClass` | `vectorRegFile` | `VecDataWidth` | Wide — see Section 2.3 |
| Vector-element | `VecElemClass` | `vectorElemRegFile` | `VecElemDataWidth` | Per-lane scalar view of vector regs; sizing per Section 2.2 |
| Predicate | `VecPredRegClass` | `vecPredRegFile` | `VecPredDataWidth` | Wide — see Section 2.3 |
| Matrix | `MatRegClass` | `matRegFile` | `MatDataWidth` | Wide — see Section 2.3 |
| Condition-code | `CCRegClass` | `ccRegFile` | `CCDataWidth` | Scalar CC regs; `NumPhysCCRegs` may be 0 for ISAs that encode condition codes within integer registers (e.g., RISC-V) |
| Miscellaneous | `MiscRegClass` | **none** (PhysRegId-only) | N/A | No data in PhysRegFile; see Section 2.4 |

Each sub-file is a flat array of `NumPhysRegs[class]` entries. Data width
parameters are defined in Section 7 (Design Parameters). When a class has
zero physical registers (e.g., `NumPhysCCRegs = 0` for RISC-V), the
corresponding sub-file and `PhysRegId` vector are empty — no SRAM is
instantiated and no flat index range is allocated for that class. The
Scoreboard bit-vector length is reduced accordingly.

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
and vector registers. The formula requires `NumArchVecElemRegs % NumArchVecRegs == 0`
as a precondition — the integer division `NumArchVecElemRegs / NumArchVecRegs`
must equal `elemsPerVec` (the number of element lanes per vector register). In
gem5, this is guaranteed by the ISA registration code, but a hardware implementer
should verify this assumption for their target ISA. If the ISA permits
variable-length vectors (e.g., SVE with runtime VL), `elemsPerVec` must be set
to the **maximum** supported value so that all possible element lanes have a
physical register entry.

**Impact on `PhysRegIdWidth`:** For ISAs with variable-length vectors, the
`phys_reg_index` field width for the VecElem class is determined by the
physical VecElem register count sized for the maximum `elemsPerVec`, not the
architectural element count. For example, with SVE supporting VL=128 to
VL=2048 and `elemsPerVec` ranging from 2 to 32, the physical VecElem register
count must be sized for VL=2048 (32 elements × `NumPhysVecRegs`), yielding a
significantly larger `phys_reg_index` width than the architectural element
count would suggest. This affects the `PhysRegIdWidth` calculation
(Section 7) and the VecElem sub-file SRAM depth.

### 2.3 Wide Register Support

#### 2.3.1 Wide Register Access Modes

Vector, predicate, and matrix registers may exceed `RegVal` width (typically
64 bits). In gem5:

- **Scalar classes** (Int, Float, VecElem, CC): `getReg()` returns `RegVal`
  directly ([regfile.hh:173-203](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L173-L203)).
  **Note:** The scalar `getReg()` overload panics on wide register classes
  (Vec, VecPred, Mat), `MiscRegClass`, and `InvalidRegClass` — it hits the
  `default` case in the switch ([regfile.hh:200-201](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L200-L201)).
  `MiscRegClass` also falls into the `default` case because misc register
  data does not reside in the PhysRegFile (see Section 2.4). In hardware,
  this means `rf_read_req_valid` must never be asserted for a wide-class or
  misc-class register on the scalar read path; wide reads must use the wide
  read interface (Section 4.7 for `MULTI_BEAT`, or `MaxDataWidth`-wide
  `rf_read_data` for `WIDE_BUS`/`DEDICATED_PORT`), and misc reads must use
  the CSR file interface (Section 5.3).
- **Wide classes** (VecReg, VecPredReg, MatReg): `getReg(phys_reg, void*)`
  copies via `memcpy` into a caller-provided buffer
  ([regfile.hh:218-234](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L218-234));
  `getWritableReg()` returns a raw pointer into the internal storage
  ([regfile.hh:244-260](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L244-L260)).
  **Note:** `getWritableReg()` supports **only** Vec, VecPred, and Mat
  classes — it panics on all other classes
  ([regfile.hh:257-258](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L257-L258)).
  In hardware, this means the read-modify-write path (Section 2.3,
  "Hardware equivalent of `getWritableReg()`") is only applicable to wide
  register classes.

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

#### 2.3.2 Mode Selection Decision Table

**WIDE_REGISTER_MODE decision table:**

| Condition | Recommended Mode | Rationale |
|-----------|-----------------|-----------|
| `MaxDataWidth ≤ 256b` | `WIDE_BUS` | Bus width manageable; simplest control logic |
| `MaxDataWidth > 256b` and wide ops ≤ 10% of dynamic mix | `MULTI_BEAT` | Area-efficient; throughput cost acceptable for infrequent wide ops |
| `MaxDataWidth > 256b` and wide ops > 10% of dynamic mix | `DEDICATED_PORT` | Avoids scalar port contention for frequent wide accesses |
| Wide and scalar ops frequently issue same cycle | `DEDICATED_PORT` | Eliminates port contention between wide and scalar paths |
| `WideBeats > 16` and back-to-back wide deps common | `WIDE_BUS` (if area allows) or `DEDICATED_PORT` | `MULTI_BEAT` latency too high for dependent chains; wide bypass only available in `WIDE_BUS`/`DEDICATED_PORT` |
| `VecDataWidth > 1024b` and `DataWidth < 64b` (e.g., SVE 2048b on 32b bus → 64 beats) | Sub-banked `MULTI_BEAT` or `DEDICATED_PORT` | 64+ beats per transfer severely degrades throughput; split the wide sub-file into multiple parallel sub-SRAMs, each servicing a slice of the vector, to reduce lock duration per sub-SRAM to `WideBeats / NumSubBanks` |

The 10% threshold is a design guideline, not a hard rule. The actual crossover
depends on the target frequency, SRAM area budget, and the criticality of
wide-register latency for the target workload.

#### 2.3.3 Byte Ordering and Multi-Beat Transfer Index

**Byte ordering:** All multi-beat transfers use **little-endian** byte
ordering — beat 0 carries the least-significant bytes (bits `[DataWidth-1:0]`
of the register), beat 1 carries the next chunk (`[2×DataWidth-1:DataWidth]`),
and so on. This matches gem5's `memcpy`-based wide register access
([regfile.hh:219-234](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L219-L234)),
which copies bytes in ascending address order. For big-endian ISAs (e.g., ARM
in BE mode), the writeback stage must reverse the per-beat byte order before
presenting data to the PhysRegFile, and the execute stage must reverse it on
read. Alternatively, a `rf_wide_endian` design parameter (`Little` default,
`Big`) may be added to configure the beat byte order at synthesis time.

Wide register topics are covered across multiple sections of this spec. For
reference: mode selection and data-transfer semantics (this section); multi-beat
write interface signals (Section 4.6); multi-beat read interface signals
(Section 4.7); same-cycle write-then-read bypass for wide registers
(Section 5.4); multi-beat transfer arbitration and sub-file locking
(Section 5.5); multi-beat squash handling (Section 5.5); multi-beat protocol overheads and buffer sizing (Section 5.6);
multi-beat interaction with registered read latency (Section 5.7); multi-beat
timing diagrams (Section 5.8); SRAM
addressing and byte-slice layout per mode (Section 7.3.3); gem5 deviation for
the multi-beat protocol (Section 9.2).

#### 2.3.4 Hardware Equivalent of `getWritableReg()`

The `getWritableReg()` method in gem5 returns a raw pointer into the SRAM
storage for in-place wide register modification. In hardware, this maps to a
read-modify-write sequence on the wide register SRAM: read the full register,
modify the relevant bytes/lanes, and write back. There is no direct "pointer"
access in hardware; the SRAM port must perform the full transaction.

**Hardware equivalent of `getWritableReg()`:** In gem5, this method is used
by instructions that modify a subset of a wide register (e.g., a vector lane
insert). In hardware, such instructions must use one of two approaches:
1. **Full-width writeback with byte-write strobes:** The FU reads the full
   register, modifies the target lanes, and writes back the complete value
   using the standard write port with byte-write strobes to mask unmodified
   bytes. This requires the FU to have access to the original register value.
2. **Read-modify-write via the register file:** If the FU does not have the
   full register value, the writeback stage must issue a read request for the
   full register, merge the modified lanes, and write back. This requires
   additional latency (see Section 7.3.3 for RMW cycle counts).

Approach 1 is preferred when the ISA guarantees that wide-register-modifying
instructions always have the original register value available (as in gem5's
pointer-based model). Approach 2 is a fallback for hardware pipelines where
the FU does not retain the original value.

**Default recommendation:** Approach 1 (full-width writeback with byte-write
strobes) is recommended as the default. In gem5, `getWritableReg()` returns a
raw pointer into the SRAM storage ([regfile.hh:244-260](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L244-L260)),
implying the FU always operates on the full register value. Hardware that
preserves this model — where the FU receives the full source register and
produces a full-width result — can use byte-write strobes to mask unmodified
bytes without a read-modify-write sequence. Approach 2 (RMW via the register
file) should be used only when the FU cannot retain the full register value.

#### 2.3.5 Method × Register Class Behavior Matrix

**Method × register class behavior matrix:** The following table summarizes
the behavior of each C++ access method for each register class, derived from
the switch statements in [regfile.hh:172-333](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L172-L333).
This is the authoritative reference for hardware implementers determining which
register-class and method combinations are valid, which panic, and which are
no-ops.

| Method \ Class | Int | Float | Vec | VecElem | VecPred | Mat | CC | Misc | Invalid |
|----------------|-----|-------|-----|---------|---------|-----|-----|------|---------|
| `getReg(PhysRegIdPtr)` (scalar) | ✓ | ✓ | **panic** | ✓ | **panic** | **panic** | ✓ | **panic** | **panic** |
| `getReg(PhysRegIdPtr, void*)` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | **panic** | **panic** |
| `getWritableReg()` | **panic** | **panic** | ✓ | **panic** | ✓ | ✓ | **panic** | **panic** | **panic** |
| `setReg(PhysRegIdPtr, RegVal)` (scalar) | ✓ | ✓ | **panic** | ✓ | **panic** | **panic** | ✓ | **panic** | no-op |
| `setReg(PhysRegIdPtr, const void*)` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | **panic** | **panic** |

**Hardware implications:**
- **Scalar read path** (`rf_read_req_valid` with scalar class): Valid for Int, Float, VecElem, CC only. Must never be asserted for Vec, VecPred, Mat, Misc, or Invalid classes.
- **Wide read path** (`rf_read_req_valid` with wide class + multi-beat or wide-bus response): Valid for Vec, VecPred, Mat only. The `void*` overload also handles scalar classes, but in hardware the scalar read path is preferred for scalar classes.
- **CSR read path** (`csr_read_valid`): Required for Misc class. The PhysRegFile has no data storage for misc registers.
- **Write path**: InvalidRegClass writes must be prevented at the source (writeback stage gates `rf_write_req_valid`). The scalar `setReg` silently ignores InvalidRegClass (no-op), but the `void*` overload panics — hardware must not rely on the no-op behavior.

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
Section 6.3 (CSR Register File) and Section 9.1 (gem5 deviation). For the
top-level spec's description of the CSR file and its interface, see top-level
spec Section 2.15 (PhysRegFile overview) and Section 3.3.25 (Commit ↔
ThreadContext CSR File interface — marked OUT OF SCOPE in the top-level spec
but defining the CSR write/read signal requirements).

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
before any instruction issues. The Scoreboard is initialized all-ready
(see Section 2.6); Rename marks destination registers as not-ready when
allocating them, which prevents the IQ from issuing instructions that depend
on unwritten registers.

The flat index assignment order is:
```
[IntRegs 0..N_int-1] [FloatRegs 0..N_float-1] [VecRegs 0..N_vec-1]
[VecElemRegs 0..N_vecelem-1] [VecPredRegs 0..N_vecpred-1]
[MatRegs 0..N_mat-1] [CCRegs 0..N_cc-1] [MiscRegs 0..N_misc-1]
```

### 2.6 Reset and Initialization Protocol

The PhysRegFile has a single global reset signal `rst_n` (active-low
asynchronous reset, deasserted synchronously). The reset protocol proceeds
in two phases:

**Phase 1: Hardware Reset (`rst_n` asserted)**

When `rst_n` is asserted:

1. All SRAM arrays enter an **undefined state** — no data values are cleared.
   For SRAMs with macro-level reset, the data may be cleared to zero; for
   standard SRAM compilers that do not support data reset, the contents are
   arbitrary and must not be read until written.
2. All output signals are driven to their reset values:
   - `rf_read_data[*]` → 0
   - `rf_read_data_valid` → 0
   - `rf_read_ready` → 1 (ready to accept reads)
   - `rf_read_wide_valid` → 0
   - `rf_write_wide_*` → 0
3. The PhysRegId vectors are initialized (flat index assignment per
   Section 2.5) — this is a hardwired mapping, not stateful logic.

**Phase 2: Post-Reset Initialization (`rst_n` deasserted)**

After `rst_n` is deasserted, the system performs the following initialization
sequence **before** any instruction execution begins:

1. **FreeList population:** The CPU initialization firmware writes all
   physical register IDs (for renameable classes) into the FreeList via the
   FreeList's write interface (see FreeList block spec). This corresponds to
   gem5's `initFreeList()` call ([regfile.cc:144-194](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L144-L194)).
   The FreeList write can use a sequential scan over the flat index space or
   per-class bulk writes.

2. **Scoreboard initialization:** The Scoreboard is initialized with all bits
   set to 1 ("ready"). This matches gem5's constructor initialization:
   `regScoreBoard(_numPhysicalRegs, true)`
   ([scoreboard.cc:40](file:///home/cp/gem5/src/cpu/o3/scoreboard.cc#L40)).
   Architectural registers mapped at reset have their initial values written by
   the thread initialization sequence before any instruction issues; free
   (unmapped) physical registers are not referenced by any instruction until
   allocated by Rename, at which point `unsetReg` marks them busy. A hardware
   implementation may alternatively initialize the Scoreboard to all-not-ready
   as a defensive measure against reads of undefined PhysRegFile data, but must
   ensure that all architectural register Scoreboard bits are set to ready by
   the thread initialization sequence before instruction fetch begins. The
   gem5-accurate behavior is all-ready (see Scoreboard block spec Section 2.7).

3. **Architected register state loading:** The thread initialization sequence
   writes initial architected register values (e.g., x0=0, stack pointer,
   program counter mapping) through the normal writeback path. Each write:
   - Writes data to the PhysRegFile via `rf_write_req_valid` /
     `rf_write_data`.
   - Sets the corresponding Scoreboard bit to 1 ("ready") via
     `wb_sb_set_req_valid`.
   - Does **not** update the FreeList (architected registers at startup are
     allocated, not free).

4. **Ready signal:** After initialization completes, the CPU asserts an
   internal `init_done` signal, which enables instruction fetch. The
   PhysRegFile does not participate in this gating — it is always ready to
   accept reads and writes once reset is deasserted.

**Timing constraint:** The initialization sequence must complete before the
first instruction issues. Reads from unwritten registers return undefined
data; Rename prevents such reads by marking destination registers as not-ready
when they are allocated, and the IQ will not issue instructions whose source
operands are not ready. This is a system-level guarantee, not enforced by the
PhysRegFile itself.

**SRAM initial state:** After Phase 1, SRAM contents are undefined. The
PhysRegFile does **not** provide a content-clear mechanism. All register
data must be explicitly written before it is read. The Scoreboard's all-ready
reset state (see Phase 2, item 2) relies on Rename to mark destination
registers as not-ready when they are allocated, preventing the IQ from
issuing instructions that read unwritten registers.

**Interaction with main pipeline reset:** The PhysRegFile's `rst_n` signal is
driven by the CPU's global reset. The two-phase reset protocol described
above must be coordinated with the pipeline-wide reset sequence:

1. **Global reset assertion:** The CPU's global reset drives `rst_n` low.
   All pipeline stages (Fetch, Decode, Rename, IQ, Execute, Writeback,
   Commit) enter their reset states simultaneously. The PhysRegFile enters
   Phase 1 (undefined SRAM state, outputs driven to reset values).

2. **Global reset deassertion:** When `rst_n` is deasserted, the pipeline
   stages begin their post-reset initialization in a defined order:
   - PhysRegFile is ready to accept reads and writes immediately (no
     initialization latency).
   - FreeList population occurs before Rename is enabled.
   - Scoreboard initialization (all-ready) occurs before the IQ is enabled.
   - Architected register state loading occurs before Fetch is enabled.
   - The CPU's `init_done` signal is asserted only after all blocks have
     completed their initialization, at which point Fetch begins.

3. **Squash during initialization:** If a squash event occurs during the
   post-reset initialization sequence (e.g., due to an interrupt), the
   PhysRegFile is unaffected — it simply accepts whatever writes are
   presented. The FreeList and Scoreboard must handle the squash
   coordination.

**Per-thread reset isolation:** When `rf_thread_reset_valid[tid]` is asserted
for a specific thread (e.g., during thread context switch), only that
thread's architected register state is affected. Other threads' in-flight
reads and writes proceed unimpeded — the PhysRegFile is thread-agnostic and
does not track which thread owns which physical register. The per-thread
reset is implemented by the pipeline control logic writing zero values to the
physical registers belonging to the reset thread's architected mapping, via
the normal writeback path. The FreeList and rename map handle the thread's
register reclamation; the PhysRegFile simply accepts the writes.

The PhysRegFile itself has no knowledge of the pipeline reset state machine.
It is a passive storage element that responds to reads and writes whenever
`rst_n` is deasserted. The pipeline control logic is responsible for ensuring
that no reads or writes are presented to the PhysRegFile before the
appropriate initialization steps have completed.

**Cross-block reset coordination with Scoreboard:** After a full PhysRegFile
reset, the Scoreboard must also be re-initialized. The Scoreboard's reset
(all-ready) must complete before the IQ is enabled, and both the PhysRegFile
and Scoreboard resets must complete before architected register state loading
begins. The recommended handshake protocol is:
1. PhysRegFile reset sweep completes → `rf_reset_done` asserted.
2. Scoreboard reset sweep completes → `sb_reset_done` asserted.
3. CPU control logic asserts `init_done` only after both `rf_reset_done` and
   `sb_reset_done` are asserted.
4. Architected register state loading begins after `init_done`, writing both
   the PhysRegFile (data) and the Scoreboard (readiness bits) via the normal
   writeback path.

**Note on `rf_reset_done` / `sb_reset_done`:** These are
implementation-internal control signals used for cross-block reset
coordination between the PhysRegFile and the Scoreboard. They are not part
of the formal block interface (Section 3) — they are consumed by the CPU's
global reset control logic. An implementation may use these signals, a
counter-based state machine, or any equivalent mechanism to track reset
completion.

---

## 3. Phased Execution Integration

The PyISA backend supports a **three-phase execution decomposition** model that
separates instruction execution into distinct read, compute, and write phases.
This model changes how the PhysRegFile is accessed during instruction execution.

### 3.0 Three-Phase Execution Overview

```
                    ┌─────────────────────┐
                    │  execute_phased()   │  ← Central dispatcher
                    │  phase_executor.py  │
                    └─────────┬───────────┘
                              │
         ┌────────────────────┼────────────────────┐
         ▼                    ▼                    ▼
   Phase A              Phase B               Phase C
   read_operands()      inst.compute()        write_results()
   xc → Operands        Operands → Result     xc ← Result
                              │
                    ┌─────────┴─────────┐
                    │  Phase B2 (LSU)    │
                    │  mem_access()      │
                    │  EA → read/write   │
                    └───────────────────┘
```

Each instruction class has:
- `inst.category` — a string identifying the operand/result signature
- `inst.execute(xc)` — monolithic execute (fallback)
- `inst.compute(operands)` — pure computation (generated, no xc dependency)

### 3.1 Phase A: Read Operands from PhysRegFile

**Location:** `phase_executor.py` → `_PHASE_A_DISPATCH` dict

Phase A reads register values from the ExecContext, which internally accesses
the PhysRegFile:

| Category | Source Registers Read | Phase A Reader Function |
|----------|----------------------|------------------------|
| `INT_ALU_RR` | 2 int src | `_read_int_alu_rr` |
| `INT_ALU_RI` | 1 int src + imm | `_read_int_alu_ri` |
| `LUI_AUIPC` | pc + imm | `_read_lui_auipc` |
| `BRANCH` | 2 int src + pc + npc + imm | `_read_branch` |
| `JUMP_JAL` | pc + npc + imm | `_read_jump_jal` |
| `JUMP_JALR` | 1 int src + npc + imm | `_read_jump_jalr` |
| `FPU_RR` | 2 float src | `_read_fpu_rr` |
| `FPU_RI` | 1 float src | `_read_fpu_ri` |
| `FPU_FMA` | 3 float src | `_read_fpu_fma` |
| `LSU_INT_LOAD` | 1 int src (base) | `_read_lsu_int_load` |
| `LSU_INT_STORE` | 2 int src (base+data) | `_read_lsu_int_store` |
| `LSU_FLOAT_LOAD` | 1 int src (base) | `_read_lsu_float_load` |
| `LSU_FLOAT_STORE` | 1 int + 1 float src | `_read_lsu_float_store` |

**Key rule:** Phase A functions MUST NOT have side effects. They only read
from the ExecContext (which reads from PhysRegFile via `get_int_reg()`,
`get_float_reg()`, etc.).

**Example Phase A reader:**
```python
def _read_int_alu_rr(inst, xc):
    src_val_1 = 0
    if inst.numSrcRegs > 1:
        src_val_1 = xc.get_int_reg(inst.get_src_reg_idx(1))
    return IntAluRROperands(
        src_val_0=xc.get_int_reg(inst.get_src_reg_idx(0)),
        src_val_1=src_val_1,
    )
```

### 3.2 Phase B: Compute (No PhysRegFile Access)

**Location:** Generated in each instruction class as `inst.compute(operands)`

The `compute()` method is pure — it operates only on the Operands dataclass
and returns a Result dataclass. It does **not** access the PhysRegFile:

```python
def compute(self, operands):
    # Pure: no xc dependency, no PhysRegFile access
    Rs1 = operands.src_val_0
    Rs2 = operands.src_val_1
    Rd = rvSext(Rs1 + Rs2)  # self.machInst.rv_type used via rvSext
    return IntAluRRResult(result_0=Rd)
```

### 3.3 Phase C: Write Results to PhysRegFile

**Location:** `phase_executor.py` → `_PHASE_C_DISPATCH` dict

Phase C writes the computed Result dataclass back to the ExecContext, which
internally writes to the PhysRegFile:

| Category | Destination Registers Written | Phase C Writer Function |
|----------|------------------------------|------------------------|
| `INT_ALU_RR`, `INT_ALU_RI`, `LUI_AUIPC` | 1 int dst | `_write_int_1d` |
| `BRANCH` | new_npc | `_write_branch` |
| `JUMP_JAL`, `JUMP_JALR` | link + new_npc | `_write_jump_jal`, `_write_jump_jalr` |
| `FPU_RR`, `FPU_RI`, `FPU_FMA` | 1 float dst | `_write_float_1d` |
| `LSU_INT_LOAD` | 1 int dst | `_write_lsu_int_load` |
| `LSU_FLOAT_LOAD` | 1 float dst | `_write_lsu_float_load` |
| `LSU_INT_STORE`, `LSU_FLOAT_STORE` | (none) | `_write_lsu_int_store`, `_write_lsu_float_store` |

**Key rule:** Phase C functions MUST NOT read from xc/PhysRegFile. They only
write.

**Example Phase C writer:**
```python
def _write_int_1d(inst, xc, result):
    xc.set_int_reg(inst.get_dest_reg_idx(0), result.result_0)
```

### 3.4 Dataclass Structures

**Location:** `phase_dataclasses.py`

#### 3.4.1 Operand Dataclasses (Phase A → Phase B)

Operand dataclasses carry source register values read from the PhysRegFile:

```
IntAluRROperands(src_val_0, src_val_1)      # 2 int sources
IntAluRIOperands(src_val_0, imm)            # 1 int source + immediate
LuiAuipcOperands(pc_val, imm)               # PC-relative
LsuIntLoadOperands(src_val_0)               # Base address
LsuIntStoreOperands(src_val_0, src_val_1)   # Base + store data
LsuFloatLoadOperands(src_val_0)             # Base address
LsuFloatStoreOperands(src_val_0, src_val_1) # Base + float store data
FpuRROperands(src_val_0, src_val_1)         # 2 float sources
FpuRIOperands(src_val_0)                    # 1 float source
FpuFMAOperands(src_val_0, src_val_1, src_val_2)  # 3 float sources (FMA)
FpuCompareOperands(src_val_0, src_val_1)    # 2 float sources
FpuFloatToIntOperands(src_val_0)            # 1 float source
FpuIntToFloatOperands(src_val_0)            # 1 int source
BranchOperands(src_val_0, src_val_1, pc_val, npc_val, imm)  # Branch condition
JumpJalOperands(pc_val, npc_val, imm)       # JAL
JumpJalrOperands(src_val_0, npc_val, imm)   # JALR
JumpCJOperands(pc_val, imm)                 # C.J
JumpCJROperands(src_val_0)                  # C.JR
```

#### 3.4.2 Result Dataclasses (Phase B → Phase C)

Result dataclasses carry computed values to be written to the PhysRegFile:

```
IntAluRRResult(result_0)                    # Integer ALU result
IntAluRIResult(result_0)                    # Integer ALU with imm result
LuiAuipcResult(result_0)                    # LUI/AUIPC result
LsuEaResult(eff_addr)                       # Phase B: Effective address only
LsuStoreComputeResult(eff_addr, store_data) # Phase B: EA + store data
LsuIntLoadResult(result_0)                  # Phase B2: Load data
LsuIntStoreResult()                         # Phase B2: Store complete (empty)
LsuFloatLoadResult(result_0)                # Phase B2: Float load data
LsuFloatStoreResult()                       # Phase B2: Float store complete
FpuRRResult(result_0)                       # FPU result
FpuRIResult(result_0)                       # FPU with imm result
FpuFMAResult(result_0)                      # FMA result
FpuCompareResult(result_0)                  # FPU compare result (int)
FpuFloatToIntResult(result_0)               # FCVT float→int result
FpuIntToFloatResult(result_0)               # FCVT int→float result
BranchResult(new_npc)                       # Branch target
JumpJalResult(result_0, new_npc)            # JAL: link + target
JumpJalrResult(result_0, new_npc)           # JALR: link + target
JumpCJResult(new_npc)                       # C.J target
JumpCJRResult(new_npc)                      # C.JR target
```

### 3.5 PhysRegFile Interface for Phased Execution

The phased execution model uses the standard PhysRegFile interface (Section 5)
but with specific timing and access patterns:

**Phase A (Read) → PhysRegFile:**
- Uses `rf_read_req_valid` / `rf_read_phys_reg` / `rf_read_reg_class`
- Maps to `xc.get_int_reg()` and `xc.get_float_reg()` calls
- All source operands for an instruction group are read in one cycle

**Phase C (Write) → PhysRegFile:**
- Uses `rf_write_req_valid` / `rf_write_phys_reg` / `rf_write_data`
- Maps to `xc.set_int_reg()` and `xc.set_float_reg()` calls
- Results are written after Phase B/B2 completes

**LSU Special Case (Phase B2):**
- LSU instructions have an additional `mem_access()` phase between B and C
- Phase B computes the effective address (no PhysRegFile access)
- Phase B2 performs memory access via `xc.mem_read()` / `xc.mem_write()`
- Phase C writes load results to PhysRegFile (stores have no Phase C write)

### 3.6 Compatible vs Incompatible Categories

**Phased-Compatible Categories** (use three-phase path):
`INT_ALU_RR`, `INT_ALU_RI`, `INT_ALU_CM_MV`, `LUI_AUIPC`, `BRANCH`, `JUMP_JAL`,
`JUMP_JALR`, `JUMP_CJ`, `JUMP_CJR`, `FPU_RR`, `FPU_RI`, `FPU_FMA`, `FPU_COMPARE`,
`FPU_FLOAT_TO_INT`, `FPU_INT_TO_FLOAT`, `LSU_INT_LOAD`, `LSU_INT_STORE`,
`LSU_FLOAT_LOAD`, `LSU_FLOAT_STORE`

**Phased-Incompatible Categories** (fallback to monolithic `execute()`):
`CSR`, `SYSTEM_PRIV`, `SYSTEM_FENCE`, `SYSTEM_FENCE_I`, `LSU_ATOMIC`, `LSU_LR_SC`,
`ZCMP_STACK`, `ZCMP_MV`, `PSEUDO_OP`, `SYSTEM_VSETVL`, `VEC_*`

These categories fall back to `inst.execute(xc)` because they:
- Access CSRs directly via `xc.read_csr()` / `xc.write_csr()`
- Call system functions like `xc.do_ecall()`, `xc.do_mret()`
- Perform atomic memory operations
- Have impure `compute()` methods that reference `xc` directly

### 3.7 Relationship to Existing PhysRegFile Spec

The phased execution model does not change the PhysRegFile hardware interface
defined in Section 5. It changes **how and when** the interface is used:

| Aspect | Monolithic Execute | Phased Execution |
|--------|-------------------|------------------|
| Read timing | Single `execute()` call | Explicit Phase A before compute |
| Write timing | Within `execute()` | Explicit Phase C after compute |
| Read/Write separation | Combined | Separated by compute phase |
| Dataclass flow | Internal to execute | Explicit Operands/Result objects |
| PhysRegFile interface | Same (`getReg`/`setReg`) | Same (`getReg`/`setReg`) |

The PhysRegFile remains a passive storage element with the same signal
interface; the phased execution model is implemented in the executor logic
that drives these signals.

---

## 4. Interface

The PhysRegFile has two external interface groups, as defined in the top-level
spec Section 3.3.11.

### 4.0 Top-Level Spec Synchronization Notes

The following inconsistencies previously existed between this block spec and the
top-level spec. All have been resolved; the top-level spec has been updated to
match this block spec.

**Signals added to top-level spec Section 3.3.11:** The following signals
are defined in this block spec and have been added to the top-level spec's
interface tables: `rf_read_data_valid`, `rf_write_byte_enable`,
`rf_write_wide_phys_reg`, `rf_write_wide_byte_enable`, `rf_ecc_corrected`,
`rf_ecc_uncorrectable`.

**Parameter range updated:** The top-level spec Section 5.7 previously listed
`RF_READ_LATENCY` as "0 or 1". It has been updated to reflect the range
"0, 1, or 2" to match this block spec (see Section 4.1), which accommodates
high-frequency designs where a single SRAM read cannot complete within one
clock cycle.

**Parameters added to top-level spec Section 5.7:** The top-level spec now
includes `RF_WRITE_LATENCY` (0 or 1; see Section 4.2), `rf_wide_endian`
(default `Little`; see Section 2.3), `CSR_READ_LATENCY` (0 or 1; see
Section 5.3), `RF_BACKPRESSURE_MODE` (default `SINGLE_BIT`; see Section 3.1),
and `RF_DEDUP_READS` (default `TRUE`; see Section 6.1) parameters that are
defined in this block spec.

**BIST interface:** The PhysRegFile also provides a BIST interface for
manufacturing test of its SRAM arrays. BIST interface signals are defined in
Section 10.3 (not repeated here). During BIST mode, all functional interface
signals are ignored.

### 4.1 Execute → PhysRegFile (Read Request)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_read_req_valid[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × 1 | Execute → PhysRegFile | Per-source-operand read request valid |
| `rf_read_phys_reg[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × PhysRegIdWidth | Execute → PhysRegFile | Physical register to read per source operand |
| `rf_read_reg_class[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × RegClassWidth | Execute → PhysRegFile | Register class per source operand (for sub-file dispatch) |
| `rf_read_ready` | 1 | PhysRegFile → Execute | Read port ready (backpressure, combinational) |

`PhysRegIdWidth` decomposes as:
- `phys_reg_class`: `RegClassWidth` bits (register class selector)
- `phys_reg_index`: `log2(MaxPhysRegsPerClass)` bits (index within class)

**Note on `phys_reg_flat_index`:** The top-level spec Section 3.4.17 includes
`phys_reg_flat_index` as a sub-field of `PhysRegIdWidth`, noting it "need not
be a separate wire." The block spec's `PhysRegIdWidth` decomposition above
does not include `phys_reg_flat_index` because it is a construction-time-only
value consumed by the Scoreboard and FreeList, not by the PhysRegFile's
read/write path (see Section 9.3 for the full explanation). The flat index
can be derived from `(phys_reg_class, phys_reg_index)` via the offset table
in Section 6.4.

**`PhysRegIdWidth` does not include a thread-ID field.** In SMT
configurations, thread isolation is provided entirely by the per-thread
rename maps, which ensure disjoint physical register ID allocation. SRAM
arrays are indexed solely by `(reg_class, phys_reg_index)` with no
thread-ID tagging. In gem5, `PhysRegId` carries no thread ID — the single
shared `regFile` instance is accessed identically by all threads via their
respective rename maps ([cpu.hh:436](file:///home/cp/gem5/src/cpu/o3/cpu.hh#L436)).

`rf_read_reg_class` is carried explicitly for sub-file dispatch. It is
redundant with the class field embedded in `rf_read_phys_reg` but is provided
as a separate signal to avoid decoding latency on the critical read path.
**Consistency requirement:** `rf_read_reg_class` and the class field embedded
in `rf_read_phys_reg` must always agree. A mismatch indicates a design error;
the PhysRegFile uses `rf_read_reg_class` for sub-file dispatch and does not
cross-check against the embedded class field. The IQ must ensure consistency
structurally.

`rf_read_ready` indicates whether the register file can accept all requested
reads in the current cycle. When deasserted, the IQ must not issue instructions
whose source operands cannot be serviced.

`rf_read_ready` is a **combinational** signal derived from the current cycle's
read request pattern and the per-class read port availability. It is asserted
when all valid read requests can be serviced by their respective sub-file read
ports in the current cycle. The IQ may use `rf_read_ready` as a combinational
input for same-cycle issue decisions — no additional latency is incurred
between presenting read requests and receiving the ready indication.

**Execute stage behavior when backpressured (`rf_read_ready` deasserted):**

When `rf_read_ready` is deasserted in cycle N:

1. **All read requests from cycle N are rejected.** The PhysRegFile does not
   latch rejected requests — the `rf_read_req_valid`, `rf_read_phys_reg`, and
   `rf_read_reg_class` signals are treated as combinational inputs that must
   be re-driven in the next cycle.
2. **`rf_read_data` is invalid in cycle N+1** (for `RF_READ_LATENCY = 1`) or
   in the same cycle (for `RF_READ_LATENCY = 0`). The execute stage must not
   consume `rf_read_data` when the corresponding request was rejected.
3. **The IQ must re-issue the rejected instructions** in a subsequent cycle
   when `rf_read_ready` is asserted. The IQ is responsible for holding the
   rejected instructions in their issue slots until the read can be serviced.
4. **No partial acceptance.** Under the single-bit `rf_read_ready` model, if
   any sub-file's read ports are oversubscribed, all read requests for that
   cycle are rejected. Under the per-class `rf_read_ready[c]` model, reads
   targeting sub-files with available ports may proceed while reads targeting
   oversubscribed sub-files are rejected.

The IQ must structurally prevent `rf_read_ready` from being deasserted in
common operation (see cross-block invariant below). Backpressure is a safety
net for uncommon port-oversubscription scenarios, not a normal operating mode.

**Backpressure granularity:** The single-bit `rf_read_ready` provides
coarse-grained backpressure — if any class sub-file's read ports are
oversubscribed, the entire read request is rejected. An alternative
implementation may use per-class backpressure signals
`rf_read_ready[NumRegClasses_renameable]` to allow the IQ to issue
instructions that only read from sub-files with available ports. The
per-class approach reduces unnecessary stalls but requires the IQ to track
per-class port availability. Under the single-bit model, a port overflow on
any one class penalizes all classes; this is acceptable because the IQ must
prevent port overflow structurally (see cross-block invariant below).

**Default recommendation:** Use the single-bit `rf_read_ready` model as the
default. Rationale: (1) the IQ must structurally prevent port overflow for
each class (see cross-block invariant), making backpressure a rare safety
net rather than a normal flow-control mechanism; (2) per-class
`rf_read_ready[c]` adds N signals and corresponding IQ tracking logic for a
scenario that should not occur in correctly-parameterized designs; (3) if
per-class backpressure is needed (e.g., a design with highly imbalanced
register-class port demands), it can be added as a parameterized option
without changing the single-bit default interface.

**When to use per-class backpressure:** Per-class `rf_read_ready[c]` is
warranted when the ratio of maximum to minimum per-class read port
utilization exceeds approximately 3:1 (e.g., a design with 8 integer read
ports but only 1–2 vector read ports, where integer port oversubscription
would unnecessarily stall vector reads under the single-bit model). For
designs where all classes have similar port utilization, the single-bit
model is sufficient.

**Cross-block invariant — read port count:** The IQ select logic must limit the
number of source-operand reads issued per cycle to the total available read
ports across all register class sub-files. In gem5, the IQ issues up to
`totalWidth` (= `issueWidth`) instructions per cycle
([inst_queue.cc:878](file:///home/cp/gem5/src/cpu/o3/inst_queue.cc#L878))
without explicitly checking register file read port count — gem5 assumes the
issue width never exceeds the available read ports. A hardware implementation
must enforce this by parameterizing the IQ select logic with a
`MaxReadPortsPerClass` constraint: the IQ must not issue more instructions
requiring reads from a given class sub-file than that sub-file's `ReadPorts`
value (see Section 7.1). If the IQ violates this constraint, `rf_read_ready`
is deasserted and the excess reads are dropped, producing undefined results.
This is a **fatal invariant violation** — the IQ must prevent it structurally.

See top-level spec Section 3.4.17.

**Wide register reads:** Wide register reads (Vec, VecPred, Mat classes when
`WIDE_REGISTER_MODE = MULTI_BEAT`) use the same `rf_read_req_valid` /
`rf_read_phys_reg` / `rf_read_reg_class` request interface as scalar reads.
The register class field in `rf_read_reg_class` (and embedded in
`rf_read_phys_reg`) distinguishes wide from scalar reads. The PhysRegFile
dispatches the read to the appropriate sub-file and, for wide classes in
`MULTI_BEAT` mode, responds with the multi-beat read protocol (Section 4.7)
instead of the scalar `rf_read_data` response. For `WIDE_BUS` and
`DEDICATED_PORT` modes, wide reads use the same `rf_read_data` response path
with `MaxDataWidth`-wide data.

### 4.2 PhysRegFile → Execute (Read Data Response)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_read_data[MaxWidth × MaxSrcRegs]` | (MaxWidth × MaxSrcRegs) × DataWidth | PhysRegFile → Execute | Read data for each accepted source operand |
| `rf_read_data_valid` | 1 | PhysRegFile → Execute | Read data valid (used when `RF_READ_LATENCY ≥ 1`; **omitted when `RF_READ_LATENCY = 0`**) |
| `rf_ecc_corrected` | 1 | PhysRegFile → Execute | Pulse: single-bit ECC error was corrected on the current read data (see Section 10.1) |
| `rf_ecc_uncorrectable` | 1 | PhysRegFile → Execute | Pulse: uncorrectable (double-bit) ECC error detected on the current read data (see Section 10.1) |

For wide registers (Vec, VecPred, Mat), `DataWidth` may be extended to
`MaxDataWidth`, or a multi-beat protocol is used (see Section 2.3 and
Section 4.5).

When `RF_READ_LATENCY = 0`, `rf_read_data_valid` is always asserted
combinationaly with `rf_read_req_valid` and is not needed as a separate
signal. In this configuration, `rf_read_data_valid` may be **physically
omitted** from the interface (tied to 1 internally) to reduce wire count,
or retained as a constant-1 output for interface uniformity across
`RF_READ_LATENCY` configurations. The recommended approach is to omit the
signal when `RF_READ_LATENCY = 0` and rely on the combinational
relationship between request and data. When `RF_READ_LATENCY ≥ 1`,
`rf_read_data_valid` is asserted in cycle `N + RF_READ_LATENCY` to indicate that the read data from the cycle-N
request is available on `rf_read_data`. The execute stage must not consume
`rf_read_data` unless `rf_read_data_valid` is asserted.

### 4.3 Writeback → PhysRegFile (Write Request)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_write_req_valid[WritebackWidth]` | WritebackWidth × 1 | Writeback → PhysRegFile | Per-writeback-slot write request valid |
| `rf_write_phys_reg[WritebackWidth]` | WritebackWidth × PhysRegIdWidth | Writeback → PhysRegFile | Destination physical register per slot |
| `rf_write_data[WritebackWidth]` | WritebackWidth × DataWidth | Writeback → PhysRegFile | Data to write per slot |
| `rf_write_reg_class[WritebackWidth]` | WritebackWidth × RegClassWidth | Writeback → PhysRegFile | Register class per slot (for sub-file dispatch) |
| `rf_write_byte_enable[WritebackWidth]` | WritebackWidth × MaxDataWidth/8 | Writeback → PhysRegFile | Per-byte write enable mask per slot |

`rf_write_byte_enable` selects which bytes within the destination register are
updated by the write. For full-register writes (the common case), all bits are
set to 1. For partial-register writes (e.g., a vector lane insert that modifies
only a subset of bytes), only the corresponding byte-enable bits are set. Bytes
with `rf_write_byte_enable` deasserted retain their previous value — the
PhysRegFile does not modify them. This avoids the need for a read-modify-write
sequence on the SRAM (see Section 7.3.3 for RMW discussion).

**Byte-enable width vs. data width:** `rf_write_byte_enable` is
`MaxDataWidth/8` bits wide per slot, matching the widest possible register.
For scalar register writes (Int, Float, VecElem, CC), only the lower
`DataWidth/8` bits are meaningful; the upper bits are ignored. For wide
register writes using `WIDE_BUS` mode, all `MaxDataWidth/8` bits are used.
For `MULTI_BEAT` mode, byte enables are carried on the wide write interface
(see Section 4.6).

**Wire overhead note:** The uniform `MaxDataWidth/8` byte-enable width
results in `WritebackWidth × (MaxDataWidth - DataWidth)/8` permanently
unused wires for scalar classes. For example, with `MaxDataWidth = 2048`,
`DataWidth = 64`, and `WritebackWidth = 4`, this is `4 × (2048-64)/8 = 992`
unused wires. An alternative design may use a per-slot `write_data_width`
signal or class-indexed byte-enable width to reduce routing, at the cost of
additional decode logic. The uniform-width approach is recommended for
interface simplicity; the wire overhead is acceptable when `MaxDataWidth` is
moderate (≤ 512b) or when the byte-enable bus is internally muxed before
routing to the SRAM macros. For `MaxDataWidth > 512b`, the wire overhead
becomes significant and implementers should consider either (1) a per-slot
`write_data_width` signal that selects the active byte-enable width from a
set of class-specific widths, or (2) class-indexed byte-enable width where
only the lower `DataWidth[class]/8` bits are valid for each class, with the
upper bits tied off internally.

**SRAM implementation requirement:** The byte-enable signal maps directly to
per-byte write strobes on the SRAM macro. If the target SRAM compiler does not
support per-byte write strobes, the writeback stage must perform a
read-modify-write sequence (see Section 7.3.3) and assert all byte-enable
bits on the write. In this case, `rf_write_byte_enable` can be tied to all-1s
at the PhysRegFile boundary.

`rf_write_reg_class` is redundant with the class field embedded in
`rf_write_phys_reg` but is provided as a separate signal to avoid decoding
latency on the write dispatch path. The same consistency requirement applies:
`rf_write_reg_class` and the embedded class field must agree; the PhysRegFile
uses `rf_write_reg_class` for sub-file dispatch without cross-checking.

**`rf_write_reg_class` is required**, not optional. While the register class
is derivable from the `phys_reg_class` field embedded in `rf_write_phys_reg`,
extracting it requires decoding the compound PhysRegId on the write path.
Providing `rf_write_reg_class` as a separate signal eliminates this decode
latency, enabling single-cycle sub-file dispatch. A hardware implementation
that can tolerate the decode latency may derive the class from
`rf_write_phys_reg` internally and omit `rf_write_reg_class` as a physical
wire, but the logical interface retains it for clarity and timing
predictability.

**gem5 mapping:**
- `cpu->getReg(phys_reg)` → `rf_read_req` + `rf_read_data`
  ([regfile.hh:173](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L173))
- `cpu->setReg(phys_reg, val)` → `rf_write_req`
  ([regfile.hh:263](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L263))

### 4.4 Pinned-Write Metadata Ownership

The PhysRegFile is a **pure data storage element** with no awareness of
pinned-write bookkeeping. The pinned-write counter
(`pinnedWritesToComplete`), which tracks how many destination register writes
remain for a multi-destination instruction, is maintained entirely by the
**IEW writeback logic**. The PhysRegFile:

- **Does not** maintain, increment, or decrement pinned-write counters.
- **Does not** gate `wb_sb_set_req_valid` — the IEW writeback stage does that.
- **Simply writes** whatever data is presented on `rf_write_req_valid` /
  `rf_write_data` for the register specified by `rf_write_phys_reg`.

The Scoreboard update (`wb_sb_set_req_valid`) is gated by
`pinnedWritesToComplete == 0` in the IEW writeback logic **before** it reaches
the Scoreboard. If a multi-destination instruction writes to the same
PhysRegFile entry multiple times (once per pinned write), the PhysRegFile must
accept all writes — the IEW logic is responsible for ensuring the final write
is correct and that the Scoreboard is updated only on the last write. See the
IEW block spec Section 2.4.1, the Scoreboard block spec Section 2.4, and
Section 6.5 for the PhysRegFile–Scoreboard interaction model.

### 4.5 Same-Register Double-Write Invariant

The PhysRegFile write port structure imposes a fundamental correctness
invariant: **no two writeback slots in the same cycle may target the same
physical register.** This applies to both scalar and wide register writes.

If two writeback slots assert `rf_write_req_valid` for the same
`rf_write_phys_reg` in the same cycle, the resulting SRAM write behavior is
undefined — the value actually stored depends on the internal SRAM write
conflict resolution, which is implementation-specific and may produce corrupted
data.

**Enforcement:** The invariant must be enforced by the **writeback stage**
before write requests are presented to the PhysRegFile. Acceptable
enforcement strategies include:

1. **IQ-level prevention:** The IQ select logic ensures that no two
   instructions issuing in the same issue group have overlapping destination
   registers. This requires destination-register comparison at issue time.
2. **Writeback-level detection:** The writeback stage compares destination
   registers across all valid writeback slots and defers conflicting writes
   to the next cycle (via the `instToCommit()` overflow mechanism; see
   IEW block spec Section 2.4.3).
3. **Pinned-write sequencing:** For multi-destination instructions, all
   writes to the same register class sub-file that target the same physical
   register are issued sequentially (not concurrently) by the writeback
   stage.

This invariant applies independently to each register class sub-file. Writes
to different sub-files (e.g., IntRegFile vs. FloatRegFile) targeting the same
index do not conflict because the sub-files are physically separate SRAM
arrays.

**Default recommendation:** Use IQ-level prevention (strategy 1) as the
primary enforcement mechanism, supplemented by writeback-level detection
(strategy 2) as a safety net. Rationale: (1) IQ-level prevention avoids any
writeback-stage buffering or stalling for conflicting writes, keeping the
write path simple and deterministic; (2) writeback-level detection catches
edge cases that the IQ logic may miss (e.g., pinned-write conflicts for
multi-destination instructions); (3) the combination provides
defense-in-depth without significant hardware overhead — the IQ already
performs destination-register comparison for wakeup logic, and the writeback
comparator is a small additional cost. Pinned-write sequencing (strategy 3)
is inherently handled by the writeback stage's sequential issue of pinned
writes and does not require separate logic.

### 4.6 Writeback → PhysRegFile (Wide Register Write)

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_write_wide_valid` | 1 | Writeback → PhysRegFile | Wide write in progress (one wide write at a time) |
| `rf_write_wide_phys_reg` | PhysRegIdWidth | Writeback → PhysRegFile | Destination physical register for the wide write (held stable across all beats) |
| `rf_write_wide_beat` | log2(WideBeats) | Writeback → PhysRegFile | Beat index (0 to WideBeats-1) |
| `rf_write_wide_data` | DataWidth | Writeback → PhysRegFile | Beat data |
| `rf_write_wide_byte_enable` | DataWidth/8 | Writeback → PhysRegFile | Per-byte write enable mask for current beat |
| `rf_write_wide_last` | 1 | Writeback → PhysRegFile | Last beat indicator |

Only used when `WIDE_REGISTER_MODE = MULTI_BEAT`. The `rf_write_wide_phys_reg`
signal provides the SRAM row address for the entire multi-beat transfer. It must
be held stable from the first beat (`rf_write_wide_beat = 0`) through the last
beat (`rf_write_wide_last = 1`); the PhysRegFile uses it in combination with
`rf_write_wide_beat` to compute the byte-slice sub-SRAM select (see
Section 7.3.3).

`rf_write_wide_byte_enable` provides per-byte write masking for each beat. For
full-register writes, all bits are set to 1 on every beat. For partial-register
writes (e.g., modifying a single vector lane), only the byte-enable bits
corresponding to the modified bytes in the current beat are set; unmodified
bytes retain their previous SRAM values. This avoids a read-modify-write
sequence on the wide SRAM (see Section 7.3.3).

**Multi-beat write handshake protocol:** The writeback stage initiates a
multi-beat write by asserting `rf_write_wide_valid` with `rf_write_wide_beat = 0`.
Subsequent beats are delivered on consecutive cycles with incrementing beat
indices. The PhysRegFile does not provide per-beat flow control — once
`rf_write_wide_valid` is asserted, the writeback stage must deliver all
`WideBeats` beats without interruption. If the writeback stage cannot provide
a beat in a given cycle (e.g., due to an upstream stall), it must deassert
`rf_write_wide_valid` and restart the transfer from beat 0 on the next attempt.
The partially-written register retains the beats already committed to SRAM;
the writeback stage must re-send all beats (including already-committed ones)
on restart. Alternatively, the writeback stage may buffer the full wide
register value and only initiate the multi-beat write when all beats are
available, avoiding restart scenarios entirely (recommended; see Section 5.6
for write buffer sizing).

**Sub-file lock behavior during restart:** When the writeback stage deasserts
`rf_write_wide_valid` mid-transfer (triggering a restart), the sub-file write
port lock is released on the next cycle. When the writeback stage re-initiates
the transfer from beat 0, the lock is re-acquired. No other write to the same
sub-file can occur between the aborted and restarted transfers because the
writeback stage owns the port — it will not issue another write to the same
sub-file until the multi-beat transfer completes or is aborted. Reads from the
same sub-file are not blocked by the write port lock (read and write ports are
independent; see Section 5.5). However, a read of the partially-written
register between the aborted and restarted writes would return corrupted data
(some beats from the old value, some from the new). This is safe because the
partially-written register's destination is either (a) a squashed instruction's
result, which will be reclaimed, or (b) an in-flight instruction whose
Scoreboard bit is still not-ready, preventing the IQ from issuing a read of
that register.

**SRAM data corruption after mid-transfer abort:** When a multi-beat write is
aborted and restarted, the SRAM data for the partially-written register is
**corrupted** — it contains a mix of old (unwritten) beats and new (already-
committed) beats. This corruption persists until the restart completes and
overwrites all beats with the correct value. The corruption is safe because
the Scoreboard bit for the destination register remains not-ready throughout
the abort-restart sequence, preventing any instruction from reading the
corrupted data. Hardware implementers must ensure that no path exists to read
the partially-written register between the abort and restart completion.

### 4.7 PhysRegFile → Execute (Wide Register Read Response)

For wide registers that use multi-beat transfer:

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_read_wide_valid` | 1 | PhysRegFile → Execute | Wide read response in progress |
| `rf_read_wide_beat` | log2(WideBeats) | PhysRegFile → Execute | Beat index (0 to WideBeats-1) |
| `rf_read_wide_data` | DataWidth | PhysRegFile → Execute | Beat data |
| `rf_read_wide_last` | 1 | PhysRegFile → Execute | Last beat indicator |

Only used when `WIDE_REGISTER_MODE = MULTI_BEAT`. The read response follows
the same beat-counting protocol as the write path (Section 4.6). The
PhysRegFile sends `WideBeats` consecutive beats for a single wide register
read, with `rf_read_wide_last` asserted on the final beat. The execute unit
must buffer all beats before the full wide operand is available.

**Multi-beat read handshake protocol:** The execute stage initiates a wide
read by asserting `rf_read_req_valid` with a wide-register class
`rf_read_reg_class`. The PhysRegFile responds by asserting
`rf_read_wide_valid` and delivering beats starting from beat 0. The execute
stage must accept all beats — there is no per-beat flow control from the
execute side. If the execute stage cannot accept a beat (e.g., its staging
buffer is full), the IQ must not issue the wide-register read until the
buffer is available. The PhysRegFile delivers beats on consecutive cycles
once the SRAM read completes (see Section 5.7 for SRAM latency interaction).

**Wide-read staging buffer flow control:** Since the execute unit must accept
all beats without per-beat flow control, the IQ must ensure the execute
unit's staging buffer (`WideBeats × DataWidth` bits) is available before
issuing a wide-register read. Two mechanisms are available:

1. **IQ-internal tracking (recommended):** The IQ tracks wide-read buffer
   occupancy internally. When a wide-register instruction is issued, the IQ
   marks the execute unit's wide staging buffer as occupied. The buffer is
   marked available when the execute unit consumes the full wide operand
   (signaled by the execute unit's internal wide-operand-valid → consumed
   transition). The IQ must not issue a second wide-register read to the same
   execute unit until the buffer is available. This approach requires no
   additional interface signals — the IQ infers buffer state from its own
   issue/complete tracking.

2. **Explicit buffer-status signal (alternative):** An `rf_read_wide_ready`
   signal from the execute unit to the IQ indicates whether the execute unit's
   wide staging buffer is available. The IQ checks this signal before issuing
   a wide-register read. This approach adds one signal per execute unit with
   wide-register capability but provides a direct hardware indication of
   buffer availability, which is useful when the IQ cannot easily track
   execute-unit-internal state (e.g., in a decoupled front-end/back-end
   design).

### 4.8 Optional Status Signals

The following optional status signals may be provided by the PhysRegFile for
use by the IQ and writeback stage in scheduling decisions. These signals are
not required for correct operation — the IQ can infer the same state from its
own tracking of issued reads and writes — but they simplify IQ logic by
providing direct hardware indications of PhysRegFile port state.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `rf_wide_locked[NumRegClasses_renameable]` | `NumRegClasses_renameable` | PhysRegFile → IQ / Writeback | Per-class sub-file port lock status: asserted when a wide-register sub-file's read or write port is locked due to an in-progress multi-beat transfer (see Section 5.5). The IQ uses this signal to gate wide-register issue decisions; the writeback stage uses it to avoid initiating a second multi-beat write to a locked sub-file. |

---

## 5. Timing

### 5.1 Read Latency

The read latency is controlled by the `RF_READ_LATENCY` design parameter:

- **`RF_READ_LATENCY = 0` (combinational)**: The execute stage asserts
  `rf_read_req_valid` and `rf_read_phys_reg` in the same cycle that it
  receives `rf_read_data`. This matches gem5's synchronous `getReg()` call
  pattern where the read is a direct array access with no pipeline delay.

- **`RF_READ_LATENCY = 1` (registered)**: Request in cycle N, data available
  in cycle N+1. This adds one cycle of issue-to-execute latency but eases
  SRAM access time constraints. The IQ must account for this additional
  latency in its wakeup/select timing.

- **`RF_READ_LATENCY = 2` (double-registered)**: Request in cycle N, data
  available in cycle N+2. Required for high-frequency designs where a single
  SRAM read cannot complete within one clock cycle (e.g., large SRAM arrays
  at aggressive clock targets). The IQ must account for two cycles of
  additional latency in its wakeup/select timing. The bypass path must also
  be pipelined across two stages: write data from cycle N is forwarded to
  the read response in cycle N+2, overriding the registered SRAM output.

- **`RF_READ_LATENCY ≥ 3`**: Not recommended. If SRAM access requires more
  than 2 cycles, the design should consider SRAM banking to reduce array
  size, or pipelining the register file access across multiple micro-architectural
  stages. Latencies ≥ 3 significantly degrade issue-to-execute throughput
  for dependent instruction chains.

For `RF_READ_LATENCY ≥ 1`, `rf_read_data_valid` is asserted in cycle
`N + RF_READ_LATENCY` to indicate that the read data from the cycle-N
request is available on `rf_read_data`. The execute stage must not consume
`rf_read_data` unless `rf_read_data_valid` is asserted.

### 5.2 Write Latency

Writes are **single-cycle** by default: `rf_write_req_valid` is asserted in
cycle N and the data is committed to the SRAM by the end of cycle N. The
written value is available for forwarding/bypass in cycle N+1 (or cycle N if
bypass paths are combinational).

**Registered write input stage (`RF_WRITE_LATENCY`):** For high-frequency
designs where the SRAM write path cannot meet timing in a single cycle, a
registered input stage may be inserted between the write request signals and
the SRAM write ports. This is controlled by the `RF_WRITE_LATENCY` parameter:

- **`RF_WRITE_LATENCY = 0` (default):** Write data is committed to the SRAM
  in the same cycle as the request. The Scoreboard is updated in cycle N+1
  (one cycle after the write request, to allow the SRAM write to complete).

- **`RF_WRITE_LATENCY = 1`:** Write data is registered at the SRAM input and
  committed in cycle N+1. The Scoreboard is updated in cycle N+2. This adds
  one cycle of write-to-wakeup latency for all dependent instructions. The
  bypass path must forward from the registered write data (cycle N+1), not
  from the request (cycle N).

`RF_WRITE_LATENCY` is independent of `RF_READ_LATENCY`. A design may have
`RF_READ_LATENCY = 1` and `RF_WRITE_LATENCY = 0`, or both set to 1. The
bypass logic must account for both parameters: when both are non-zero, the
bypass comparison uses the registered write data (available after
`RF_WRITE_LATENCY` cycles) and the registered read data (available after
`RF_READ_LATENCY` cycles).

### 5.3 Port Arbitration Timing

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

### 5.4 Same-Cycle Write-Then-Read Bypass

When a write and a read target the same physical register in the same cycle,
the **bypass MUX selects the write data over the SRAM read data**. This
section specifies the functional behavior of the bypass; the structural
details (comparator array, priority MUX, wiring area) are specified in
Section 7.4.1.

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

- **`RF_READ_LATENCY = 2`**: The bypass path must be pipelined across two
  stages. Write data from cycle N is captured in a first-stage pipeline
  register at cycle N+1, then forwarded to the second-stage read response
  at cycle N+2, overriding the double-registered SRAM output. The comparator
  array is replicated at each pipeline stage: stage 1 compares the
  first-stage registered write data against the first-stage registered read
  address, and stage 2 compares the second-stage registered write data
  against the second-stage registered read address. The final bypass MUX at
  the second-stage output selects between the double-registered SRAM read
  data and the forwarded write data.

Multiple write ports may match the same read; in that case, the **highest-
priority writeback slot** (determined by a fixed priority encoding, typically
lowest slot index wins) supplies the bypass data.

**Wide register bypass limitation:** When `WIDE_REGISTER_MODE = MULTI_BEAT`,
wide register bypass is **not supported** through the scalar forwarding
network. Back-to-back wide-register dependent instructions must wait for the
full multi-beat read latency (`RF_READ_LATENCY + WideBeats` cycles) without
bypass. This is because the scalar forwarding network carries `DataWidth`-wide
data, which is insufficient for wide registers that span multiple beats. A
separate wide forwarding path could be added but is typically not
cost-effective given the low frequency of back-to-back wide-register
dependencies. When `WIDE_REGISTER_MODE = WIDE_BUS` or `DEDICATED_PORT`, wide
register bypass is supported via `MaxDataWidth`-wide comparators and MUXes
(see Section 7.4.1 for the forwarding network structure and comparator
details).

### 5.5 Multi-Beat Transfer Arbitration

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

**SMT interaction:** A multi-beat transfer locks the sub-file port for **all**
threads, not just the issuing thread. Since the PhysRegFile is shared across
all hardware threads with no thread-ID tagging on SRAM arrays (Section 1), a
wide write initiated by thread A that locks the vector sub-file's write port
will stall scalar writes to the vector sub-file from any thread for the
duration of the transfer. Similarly, a multi-beat read locks the sub-file's
read port for all threads. This is the natural consequence of the unified
SRAM design — thread isolation is provided by rename maps, not by SRAM
partitioning. The IQ must account for multi-beat port lock duration when
scheduling wide-register accesses across threads.

**Sub-file lock acquisition and release protocol:**

| Event | Lock Acquisition | Lock Release |
|-------|-----------------|--------------|
| Multi-beat write | Cycle in which `rf_write_wide_valid` is first asserted with `rf_write_wide_beat = 0` | Cycle after `rf_write_wide_last` is asserted (lock held through the last beat's SRAM write) |
| Multi-beat read | Cycle in which `rf_read_req_valid` is asserted for a wide register | Cycle after the SRAM read completes: cycle N+1 for `RF_READ_LATENCY = 0`, cycle N+2 for `RF_READ_LATENCY = 1`, cycle N+3 for `RF_READ_LATENCY = 2` (beat delivery continues after lock release; see Section 5.7) |
| Squash during write | Lock already held | Cycle after `rf_write_wide_valid` is deasserted (next cycle after squash) |
| Squash during read | Lock already held | Cycle after `rf_read_wide_valid` is deasserted (next cycle after squash) |

The lock is per-sub-file, not per-port. A multi-beat write locks the
sub-file's write port; a multi-beat read locks the sub-file's read port.
Read and write ports are independent — a multi-beat read does not block
scalar writes to the same sub-file, and vice versa.

**Sub-file write port lock FSM (MULTI_BEAT mode only):**

```
                rf_write_wide_valid && rf_write_wide_beat == 0
   IDLE  ───────────────────────────────────────────────────▶  LOCKED
     ▲                                                          │
     │                                                          │
     │  rf_write_wide_last == 1 (lock held through last beat)   │
     └──────────────────────────────────────────────────────────┘
     (or: rf_write_wide_valid deasserted → lock released next cycle)
```

- **Lock acquisition:** Cycle in which `rf_write_wide_valid` is first
  asserted with `rf_write_wide_beat = 0`.
- **Lock release:** Cycle after `rf_write_wide_last` is asserted (or after
  `rf_write_wide_valid` deasserts due to squash/abort).

**Sub-file read port lock FSM (MULTI_BEAT mode only):**

```
                rf_read_req_valid && (reg_class is wide)
   IDLE  ───────────────────────────────────────────────────▶  LOCKED
     ▲                                                          │
     │                                                          │
     │  Cycle after SRAM read completes (RF_READ_LATENCY+1)     │
     └──────────────────────────────────────────────────────────┘
```

- **Lock acquisition:** Cycle in which `rf_read_req_valid` is asserted for
  a wide-register class.
- **Lock release:** `RF_READ_LATENCY + 1` cycles after acquisition (cycle
  N+1 for `RF_READ_LATENCY = 0`, N+2 for `RF_READ_LATENCY = 1`, N+3 for
  `RF_READ_LATENCY = 2`). The port is released after the SRAM read
  completes — beat delivery continues after lock release (Section 5.7).

**Optional lock status output:** An implementation may provide an
`rf_wide_locked[NumRegClasses_renameable]` status signal that asserts for one
cycle when a sub-file's read or write port becomes locked (on multi-beat
transfer initiation) and deasserts when the lock is released. This gives the
IQ a clean signal to gate issue decisions for wide-register accesses, rather
than requiring the IQ to infer lock state from prior-cycle `rf_write_wide_valid`
and `rf_read_wide_valid` assertions. This signal is formally defined in
Section 4.8 (Optional Status Signals); it is optional — the IQ can function
without it by tracking multi-beat transfers in its own issue arbitration logic.

For wide reads, the same locking applies: the read port of the sub-file is
occupied for `WideBeats` cycles. The IQ must not issue another instruction
that reads from the same sub-file during a multi-beat read transfer.

**Squash handling during multi-beat transfers:** When a squash signal arrives
while a multi-beat write is in progress, the writeback stage must:
1. Immediately deassert `rf_write_wide_valid` on the next cycle.
2. Discard any remaining beats — the partially-written register retains its
   previous value (the beats already committed to SRAM are not rolled back).
   Since the squashed instruction's destination register is no longer
   architecturally visible, the partial write is harmless: the register will
   either be reclaimed to the FreeList (and overwritten before next use) or
   overwritten by a later correct-path instruction.
3. Release the sub-file write port lock immediately.

When a squash signal arrives during a multi-beat read, the PhysRegFile:
1. Completes delivery of any beats already in the output pipeline (1–2 beats
   at most, due to SRAM output registration).
2. Deasserts `rf_read_wide_valid` on the next cycle.
3. Releases the sub-file read port lock immediately.

The execute unit must discard any partially-assembled wide register data
received before the squash. Since the squashed instruction will not consume
its source operands, the partial data is irrelevant.

In gem5, wide register reads/writes are atomic (`memcpy` or pointer
dereference), so there is no partial-transfer concept. The multi-beat squash
behavior is a hardware-only concern.

### 5.6 Multi-Beat Protocol Overheads

When `WIDE_REGISTER_MODE = MULTI_BEAT`, each wide register transfer carries
the following overheads beyond the raw data beats:

| Component | Cycles | Description |
|-----------|--------|-------------|
| Request assertion | 1 | `rf_read_req_valid` / `rf_write_wide_valid` + phys_reg assertion; overlaps with beat 0 for writes only (for reads, the request phase is separate from beat delivery — see read timing diagrams in Section 5.8) |
| Beat transfer | `WideBeats` | One beat per cycle over the `DataWidth` bus |
| **Total write latency** | **WideBeats** | First beat delivered in request cycle; data committed on each beat; request assertion overlaps with beat 0 |
| **Total read latency** | **RF_READ_LATENCY + WideBeats** | SRAM access (`RF_READ_LATENCY` cycles) + beat delivery (`WideBeats` cycles, starting one cycle after SRAM read completes) |

**Sub-file lock duration:** A multi-beat write locks its sub-file write port
for `WideBeats` cycles (cycles N through N+WideBeats-1). A multi-beat read
locks its sub-file read port for `RF_READ_LATENCY + 1` cycles (1 cycle for
`RF_READ_LATENCY = 0`, 2 cycles for `RF_READ_LATENCY = 1`, 3 cycles for
`RF_READ_LATENCY = 2`); the port is released after the SRAM read completes,
and beat delivery continues after lock release (see Section 5.7). The "+1" in
the lock duration formula accounts for the SRAM output registration pipeline
stage: even when `RF_READ_LATENCY = 0` (combinational SRAM read), the output
must be registered for one cycle before beat delivery begins, so the port
remains locked for one cycle. During the lock period, no other access (scalar
or wide) to the same sub-file port is permitted.

**Write buffer sizing:** The writeback stage must provide a staging buffer of
size `WideBeats × DataWidth` bits to hold the full wide register value while
it is streamed to the PhysRegFile beat-by-beat. Similarly, the execute stage
requires a read staging buffer of the same size to assemble incoming beats
before the full wide operand is available.

**Throughput cost:** For a vector-heavy workload on a 4-wide machine with
`WideBeats = 32` (e.g., 2048b vector on 64b bus), each wide read consumes
32 cycles of the sub-file read port. This represents a substantial throughput
reduction for that sub-file. Mitigations include (a) using `WIDE_BUS` mode
for a wider SRAM interface, (b) banking wide registers separately, or
(c) using `DEDICATED_PORT` mode with a dedicated wide port.

**Example:** ARM SVE with 2048-bit vectors (`VecDataWidth = 2048`) on a 64-bit
`DataWidth` bus → `WideBeats = 32`. A single vector write consumes the vector
sub-file write port for 32 cycles (first beat delivered in request cycle). With
`WritebackWidth = 2`, one writeback slot is effectively blocked for 32 cycles.

### 5.7 Multi-Beat Interaction with Registered Read Latency

When `RF_READ_LATENCY = 1` and `WIDE_REGISTER_MODE = MULTI_BEAT` are both
active, the read pipeline timing is:

```
Cycle N:       rf_read_req_valid asserted, phys_reg presented
Cycle N+1:     SRAM read completes internally
Cycle N+2:     rf_read_wide_valid asserted, beat 0 delivered
Cycle N+2..N+1+WideBeats:  Beats delivered (one per cycle)
Cycle N+1+WideBeats:       rf_read_wide_last asserted, full operand available
```

The `RF_READ_LATENCY` cycle (N→N+1) is the SRAM access latency; after that,
beat delivery takes `WideBeats` cycles (starting one cycle after the SRAM read
completes, due to output registration). The total read latency from request to
full data available is `RF_READ_LATENCY + WideBeats` cycles.

Key implications of this interaction:

1. **Issue scheduling:** The IQ must account for `RF_READ_LATENCY + WideBeats`
   cycles before the wide source operand is fully available at the execute
   unit. This is significantly longer than the scalar read latency (just
   `RF_READ_LATENCY`).
2. **Port occupancy overlap:** The SRAM read access (cycles N through N+1)
   does not overlap with beat delivery (starting cycle N+2). The read port is
   released after the SRAM access, not after the last beat. This means a new
   read request can be accepted in cycle N+2 even while the previous read's
   beats are still being delivered.
3. **Scoreboard timing:** The Scoreboard bit for the destination register of
   a wide-register-producing instruction must be set only after the final
   write beat completes. This is `WideBeats` cycles after the write request
   (the last beat is committed to SRAM at the end of cycle N+WideBeats-1,
   and the Scoreboard is updated in cycle N+WideBeats). If
   `RF_WRITE_LATENCY = 1`, add one cycle to the Scoreboard update timing
   (the write data is registered at the SRAM input, so the last beat is
   committed one cycle later; see Section 5.2).

**Beat-delivery pipeline structure for overlapping wide reads:** When the
read port is released before beat delivery completes (as described in point 2
above), the PhysRegFile must track in-flight beat deliveries while accepting
new read requests. The beat-delivery pipeline is structured as follows:

- **Per-sub-file beat-delivery shift register:** Each wide-register sub-file
  (Vec, VecPred, Mat) maintains a `WideBeats`-entry shift register that holds
  the SRAM read output. After the SRAM read completes, the full register data
  is loaded into the shift register. One beat is shifted out per cycle on
  `rf_read_wide_data`, with `rf_read_wide_beat` incremented each cycle. The
  shift register operates independently of the SRAM read port — once loaded,
  it drains without holding the port.

- **Maximum overlapping wide reads:** At most **one** wide read per sub-file
  can have its beats in delivery at any time. This is because the sub-file
  read port is locked during the SRAM access phase (`RF_READ_LATENCY + 1`
  cycles), and the port is released only after the SRAM data has been loaded
  into the shift register. A second wide read to the same sub-file can be
  accepted immediately after port release, but its beat delivery cannot begin
  until the first read's shift register has fully drained (i.e., after
  `WideBeats` cycles). Therefore, the maximum overlap is: one read in SRAM
  access + one read in beat delivery = 2 concurrent wide reads per sub-file.

- **Beat ordering guarantee:** Beats from different wide reads to the same
  sub-file are delivered **sequentially**, not interleaved. The first read's
  beats complete before the second read's beats begin. This is because there
  is only one `rf_read_wide_data` output bus per sub-file — it cannot carry
  beats from two different reads simultaneously.

### 5.8 Multi-Beat Transfer Timing Diagrams

#### 5.8.1 Multi-Beat Write Timing (RF_READ_LATENCY = 0)

```
                    ┌───────┐ ┌───────┐ ┌───────┐         ┌───────┐
rf_write_wide_valid │       │ │       │ │       │  ...    │       │
                    └───────┘ └───────┘ └───────┘         └───────┘
                    ┌───────┐ ┌───────┐ ┌───────┐         ┌───────┐
rf_write_wide_beat  │   0   │ │   1   │ │   2   │  ...    │ WideB-1│
                    └───────┘ └───────┘ └───────┘         └───────┘
                    ┌───────┐ ┌───────┐ ┌───────┐         ┌───────┐
rf_write_wide_data  │ Beat0 │ │ Beat1 │ │ Beat2 │  ...    │ BeatN │
                    └───────┘ └───────┘ └───────┘         └───────┘
                                                     ┌───────┐
rf_write_wide_last                                  │   1   │
                                                     └───────┘
                    ├─────────┤─────────┤─────────┤         ├─────────┤
                    Cycle N    N+1       N+2       ...      N+WideB-1

rf_write_wide_phys_reg: held stable across all beats (N through N+WideBeats-1)
Sub-file write port: locked from cycle N through N+WideBeats-1
SRAM commit: each beat written to its byte-slice sub-SRAM in the same cycle
```

**Total write latency:** `WideBeats` cycles (one beat per cycle, data
committed on each beat). The sub-file write port is released in cycle
`N + WideBeats`.

#### 5.8.2 Multi-Beat Read Timing (RF_READ_LATENCY = 0)

```
                    ┌───────┐
rf_read_req_valid   │       │
                    └───────┘
                    ┌───────┐
rf_read_phys_reg    │  PRF  │
                    └───────┘
                              ┌───────┐ ┌───────┐ ┌───────┐         ┌───────┐
rf_read_wide_valid           │       │ │       │ │       │  ...    │       │
                              └───────┘ └───────┘ └───────┘         └───────┘
                              ┌───────┐ ┌───────┐ ┌───────┐         ┌───────┐
rf_read_wide_beat             │   0   │ │   1   │ │   2   │  ...    │ WideB-1│
                              └───────┘ └───────┘ └───────┘         └───────┘
                              ┌───────┐ ┌───────┐ ┌───────┐         ┌───────┐
rf_read_wide_data             │ Beat0 │ │ Beat1 │ │ Beat2 │  ...    │ BeatN │
                              └───────┘ └───────┘ └───────┘         └───────┘
                                                               ┌───────┐
rf_read_wide_last                                            │   1   │
                                                               └───────┘
                    ├─────────┤─────────┤─────────┤─────────┤         ├─────────┤
                    Cycle N    N+1       N+2       N+3       ...      N+WideB

Sub-file read port: locked in cycle N; released in cycle N+1
  (SRAM access completes in cycle N for RF_READ_LATENCY = 0; port released
  after SRAM read; beat delivery continues after lock release; see Section 5.7)
Execute staging buffer: assembles beats 0..WideBeats-1; full operand
  available at end of cycle N+WideBeats
```

**Total read latency (RF_READ_LATENCY = 0):** `WideBeats` cycles
(WideBeats beat delivery; SRAM access is combinational for
RF_READ_LATENCY = 0, with one cycle of output registration before
first beat). Note: for `RF_READ_LATENCY = 0`, the `WideBeats` total
includes one cycle of output registration between the SRAM read
(combinational, cycle N) and first beat delivery (cycle N+1). This
registration delay is inherent in the SRAM output pipeline and is not
separately parameterized. The formula `RF_READ_LATENCY + WideBeats`
evaluates to `WideBeats` for `RF_READ_LATENCY = 0`, which is numerically
correct — the output registration is accounted for within the beat delivery
phase.

#### 5.8.3 Multi-Beat Read Timing (RF_READ_LATENCY = 1)

```
                    ┌───────┐
rf_read_req_valid   │       │
                    └───────┘
                    ┌───────┐
rf_read_phys_reg    │  PRF  │
                    └───────┘
                                         ┌───────┐ ┌───────┐         ┌───────┐
rf_read_wide_valid                      │       │ │       │  ...    │       │
                                         └───────┘ └───────┘         └───────┘
                                         ┌───────┐ ┌───────┐         ┌───────┐
rf_read_wide_beat                        │   0   │ │   1   │  ...    │ WideB-1│
                                         └───────┘ └───────┘         └───────┘
                                         ┌───────┐ ┌───────┐         ┌───────┐
rf_read_wide_data                        │ Beat0 │ │ Beat1 │  ...    │ BeatN │
                                         └───────┘ └───────┘         └───────┘
                                                                    ┌───────┐
rf_read_wide_last                                                  │   1   │
                                                                    └───────┘
                    ├─────────┤─────────┤─────────┤─────────┤         ├─────────┤
                    Cycle N    N+1       N+2       N+3       ...      N+1+WideB

Sub-file read port: locked from cycle N through N+1
  (1-cycle SRAM access latency; port released after SRAM read completes)
New read request can be accepted in cycle N+2 while beats are still
  being delivered from the previous read
```

**Total read latency (RF_READ_LATENCY = 1):** `1 + WideBeats` cycles
(1 SRAM access cycle + WideBeats beat delivery cycles).

#### 5.8.4 Multi-Beat Write with Same-Cycle Squash

```
                    ┌───────┐ ┌───────┐                           ┌───────┐
rf_write_wide_valid │       │ │       │                           │       │
                    └───────┘ └───────┘                           └───────┘
                    ┌───────┐ ┌───────┐
rf_write_wide_beat  │   0   │ │   1   │   (beats 2..WideBeats-1 cancelled)
                    └───────┘ └───────┘
                    ┌───────┐ ┌───────┐
rf_write_wide_data  │ Beat0 │ │ Beat1 │
                    └───────┘ └───────┘
                                         ┌───────┐
squash_valid                           │   1   │  (arrives in cycle N+1)
                                         └───────┘
                    ├─────────┤─────────┤─────────┤─────────┤
                    Cycle N    N+1       N+2       N+3

Sub-file write port: locked in N, N+1; released in N+2
Beats 0 and 1 are committed to SRAM (not rolled back)
Beats 2..WideBeats-1 are discarded
rf_write_wide_last: never asserted (transfer aborted)
```

---

## 6. Data Structure

### 6.1 Per-Class Register File SRAMs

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

### 6.2 Internal Storage Layout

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

### 6.3 CSR Register File (Separate)

Misc register data does **not** reside in the PhysRegFile. A separate CSR
register file holds this data (see Section 9.1 for the gem5 deviation). The
CSR file is:
- Depth: `NumMiscRegs` (ISA-defined, e.g., 256–1024)
- Width: `DataWidth` (arch-width, e.g., 64 bits)
- Written only at commit time (non-speculative)
- Read by execution units for CSR-reading instructions

**CSR File Interface — Write (Commit → CSR File):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `cmt_csr_write_valid` | 1 | Commit → CSR | CSR write request valid |
| `cmt_csr_write_idx` | `log2(NumMiscRegs)` | Commit → CSR | Architectural misc register index to write |
| `cmt_csr_write_data` | `DataWidth` | Commit → CSR | Data to write |

Writes occur only at commit time via `updateMiscRegs()`
([commit.cc:1025](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1025)). The
CSR file is non-speculative — no rollback is needed on squash. Only one CSR
write per cycle is supported (commit is single-threaded per cycle for misc
register updates). The write is committed to the CSR SRAM in the same cycle.

**CSR File Interface — Read (Execute → CSR File):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `csr_read_valid` | 1 | Execute → CSR | CSR read request valid |
| `csr_read_idx` | `log2(NumMiscRegs)` | Execute → CSR | Architectural misc register index to read |
| `csr_read_data` | `DataWidth` | CSR → Execute | Read data response |
| `csr_read_data_valid` | 1 | CSR → Execute | Read data valid (`CSR_READ_LATENCY` cycles after request; **omitted when `CSR_READ_LATENCY = 0`**) |

Reads occur at execute time via `ThreadContext::readMiscReg()`. The CSR read
latency is controlled by the `CSR_READ_LATENCY` design parameter (0 or 1;
default 1 for registered CSR SRAM output; see Section 7). When
`CSR_READ_LATENCY = 0`, the CSR SRAM read is combinational and
`csr_read_data` is available in the same cycle as the request; in this case,
`csr_read_data_valid` may be physically omitted (tied to 1 internally). When
`CSR_READ_LATENCY = 1`, `csr_read_data` is available one cycle after the
request and `csr_read_data_valid` is asserted in that cycle. The execute unit
must account for this latency when scheduling CSR-reading instructions. For
ISAs where misc register reads are rare (e.g., ARM system registers), the
read port may be shared with other CSR access mechanisms.

**ISA-specific considerations:** Some ISAs (e.g., ARM) have non-serializing
misc registers that can be read speculatively and need Scoreboard tracking.
For these registers, the Scoreboard must include the misc register flat index
range (see Section 6.4) and the CSR read must update the Scoreboard on
completion. For ISAs where all misc register reads are serializing (e.g.,
x86 `WRMSR`/`RDMSR`), Scoreboard tracking is not needed — the pipeline
serializes around the CSR access.

### 6.4 Flat Index Offset Table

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

### 6.5 Scoreboard Interaction

The PhysRegFile has an **implicit** relationship with the Scoreboard via the
flat index. The Scoreboard tracks register readiness using the same flat index
space (Section 6.4). When the writeback stage writes a register, it sets the
corresponding Scoreboard bit; when an instruction issues, it checks the
Scoreboard bits for its source operands.

The PhysRegFile itself does not drive the Scoreboard directly. The writeback
stage is responsible for asserting the Scoreboard's write-enable signal
concurrently with `rf_write_req_valid`. Similarly, the IQ checks the
Scoreboard before asserting `rf_read_req_valid`. The PhysRegFile is a pure
data storage element with no readiness tracking logic.

The PhysRegFile tracks no ownership metadata for its entries. Register
liveness (which physical registers are in-flight vs. committed) is the
responsibility of the FreeList; readiness is the responsibility of the
Scoreboard. The PhysRegFile is purely a bank of SRAM arrays keyed by
`(reg_class, reg_index)`.

For the Scoreboard update gating by pinned-write counters, see Section 4.4
and the Scoreboard block spec Section 2.4.

**`isAlwaysReady()` cross-reference:** The `PhysRegId` class has an
`isAlwaysReady()` method ([reg_class.hh:488-491](file:///home/cp/gem5/src/cpu/reg_class.hh#L488-L491))
that returns `true` for serializing (non-renameable) register classes. This
method is used by the Scoreboard to short-circuit readiness tracking —
`isAlwaysReady()` registers are always marked ready and never have their
Scoreboard bits cleared or set. The PhysRegFile itself does not use
`isAlwaysReady()` (it is a pure data storage element with no readiness
logic), but hardware implementers tracing the full data path should be aware
of this mechanism. See the Scoreboard block spec Section 2.3 for the
`isAlwaysReady()` short-circuit specification and the IQ block spec for its
use in dependency tracking.

---

## 7. Port Model

### 7.1 Read Ports Per Class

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
`MaxWidth × MaxSrcRegs` (see Section 4.1). In a typical 4-wide machine:
8–12 int, 4–8 float, 2–4 vector, 2–4 CC.

**Duplicate read port sharing:** If two source operands in the same issue
group target the same `(reg_class, phys_reg_index)` (e.g., `ADD x1, x1, x2`
where both source operands 1 and 2 read the same register), they may share
a single SRAM read port. The PhysRegFile performs one SRAM read and broadcasts
the result to both operand slots. This reduces effective port pressure for
common ISA patterns where instructions frequently reuse a source register.
The IQ's issue select logic should detect duplicate source-register reads and
count them as a single port request when checking per-class port limits.

### 7.2 Write Ports Per Class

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

### 7.3 Banking Strategy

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

**Vector register banking for parallel access:** Vector register sub-files
present a unique banking challenge because a single vector register may span
multiple SRAM rows (in `MULTI_BEAT` mode) or a single wide SRAM row (in
`WIDE_BUS` mode). For parallel vector access:

- **Lane-level banking (MULTI_BEAT):** Each byte-slice sub-SRAM (Section
  6.3.3) can be treated as an independent bank. Multiple execution units
  reading different lanes of the same vector register can access different
  byte-slice sub-SRAMs in parallel without conflict. However, two execution
  units reading the same lane (same byte-slice sub-SRAM) still contend.
  Lane-level banking is most effective when execution units operate on
  disjoint lane ranges (e.g., a vector ADD on lanes 0–3 and a vector
  MULTIPLY on lanes 4–7).

- **Register-level banking (WIDE_BUS):** In wide-bus mode, each vector
  register occupies one SRAM row. Banking by even/odd `phys_reg_index`
  allows parallel access to different vector registers. Two execution units
  accessing the same vector register contend on the read port — this must
  be resolved by the IQ's issue arbitration (Section 7.3.1).

- **Dedicated vector ports (DEDICATED_PORT):** Provides independent read
  access to the vector sub-file without contending with scalar ports. This
  is the most area-expensive option but eliminates vector/scalar port
  contention entirely.

For designs with multiple vector execution units, the recommended approach
is `MULTI_BEAT` mode with lane-level banking, which naturally supports
parallel lane access across different byte-slice sub-SRAMs.

For multi-banked designs, the IQ issue logic must account for bank conflicts:
two source operands mapping to the same bank cannot be read in the same cycle.
The IQ must either serialize their issue or provide dual read ports per bank.
The bank conflict check can be performed by comparing `phys_reg_index[0]` of
all source operands for the same class.

### 7.3.1 Read Port Arbitration

When the number of simultaneous read requests for a class sub-file exceeds
its `ReadPorts[class]` value, an arbitration scheme must select which reads
proceed. The recommended scheme is:

**Priority-based arbitration with age ordering:**

1. For each class sub-file, collect all valid read requests
   (`rf_read_req_valid` signals whose `rf_read_reg_class` matches this class).
2. Sort requests by instruction age (sequence number, youngest-first for
   latency-sensitive dependent chains, or oldest-first for fairness).
3. Grant the first `ReadPorts[class]` requests; deny the rest.
4. Denied requests are not dropped — the IQ must hold them and re-issue in
   the next cycle. The `rf_read_ready` signal (or per-class
   `rf_read_ready[c]`) indicates whether all requests were granted.

**Simpler alternative — round-robin:** For lower hardware cost, a
round-robin pointer advances each cycle, granting ports starting from the
pointer position. This provides fairness without age-tracking logic but may
not optimize for critical-path latency.

**Structural prevention (recommended):** The IQ issue logic should limit the
number of instructions it issues per cycle such that per-class read port
limits are never exceeded. This eliminates the need for runtime arbitration
entirely. The IQ's select logic must track per-class source-operand counts
for the selected issue group and ensure the sum does not exceed
`ReadPorts[class]` for any class.

### 7.3.2 Write Port Arbitration

Write port contention is less common than read port contention because
`WritebackWidth` is typically small (2–4) and each writeback slot targets a
single destination register class. If two writeback slots target the same
class sub-file and that sub-file has only one write port, the lower-priority
slot (higher index) must be deferred to the next cycle.

The recommended priority scheme for write port arbitration:
1. **Wide register writes** (multi-beat) have the lowest priority — they
   occupy the port for multiple cycles and should yield to scalar writes.
2. **Scalar writes** are prioritized by writeback slot index (slot 0 >
   slot 1 > ...).
3. **Deferred writes** from the previous cycle have the highest priority.

A deferred write is buffered in a single-entry holding register per
writeback slot. If the holding register is occupied and a new write arrives,
the new write overflows to the `instToCommit()` buffer (see IEW block spec
Section 2.4.3).

### 7.3.3 Exact SRAM Addressing for Wide Registers

For wide register classes (VecReg, VecPredReg, MatReg), the SRAM addressing
scheme depends on the chosen `WIDE_REGISTER_MODE`:

**`WIDE_BUS` mode:** The SRAM is a single monolithic array of dimensions:
- Depth: `NumPhysRegs[class]`
- Width: `DataWidth[class]` (e.g., 2048 bits for SVE vectors)
- Address: `phys_reg_index` directly indexes the SRAM row

The entire register is read/written in a single cycle. This requires
the SRAM column width to match the register data width — large for wide
ISAs but simplest in terms of control logic.

**`MULTI_BEAT` mode:** The SRAM is byte-sliced into `WideBeats` sub-SRAMs,
each of depth `NumPhysRegs[class]` and width `DataWidth`:
```
Byte-slice layout for VecRegFile with WideBeats = 32, DataWidth = 64:
  SRAM[0]: rows[0..N_vec-1][63:0]     ← beat 0, bytes 0-7
  SRAM[1]: rows[0..N_vec-1][127:64]   ← beat 1, bytes 8-15
  ...
  SRAM[31]: rows[0..N_vec-1][2047:1984] ← beat 31, bytes 248-255
```
Each sub-SRAM is addressed by `phys_reg_index`. The `rf_write_wide_beat`
signal selects which sub-SRAM receives the write data for a given beat.
All sub-SRAMs share the same read/write control logic, with only the
sub-SRAM select differing per beat.

**`DEDICATED_PORT` mode:** The wide SRAM has its own dedicated read/write
ports, separate from the scalar register file ports. The addressing is:
- Read: `wide_read_addr[N_bits]` → `wide_read_data[MaxDataWidth]`
- Write: `wide_write_addr[N_bits]` → `wide_write_data[MaxDataWidth]`
Indexed directly by `phys_reg_index` within the wide class.

**Banking for wide SRAMs:** For wide SRAMs using `MULTI_BEAT`, each byte-slice
sub-SRAM can be independently banked (even/odd `phys_reg_index[0]`), doubling
effective port count at the cost of doubling the number of sub-SRAMs. This is
area-expensive for wide registers (e.g., 32 sub-SRAMs × 2 banks = 64 SRAM
macros for SVE), so practical designs typically use a single monolithic wide
SRAM per class without further banking.

**Read-modify-write for partial updates:** When a writeback updates only a
subset of a wide register (e.g., a single vector lane), the PhysRegFile must
perform a read-modify-write (RMW) operation:
1. Read the full wide register from SRAM (`RF_READ_LATENCY + WideBeats` cycles)
2. Merge the new lane value into the read data
3. Write the modified data back to SRAM (`WideBeats` cycles)

In `MULTI_BEAT` mode, the RMW cycle count is:
- Read: `RF_READ_LATENCY + WideBeats` to deliver full register
- Merge: 0 additional cycles (combinational MUX or byte-enable logic; overlaps with the last read beat)
- Write: `WideBeats` to write modified register back (first beat in request cycle)
- Total: `RF_READ_LATENCY + 2×WideBeats` cycles

This RMW overhead is significant. For example, with `WideBeats = 32` and
`RF_READ_LATENCY = 1`, a partial update takes `1 + 2×32 = 65` cycles.
**Recommendation:** Hardware implementations should use SRAM macros with
per-byte write strobes (byte-write enables) to update only the modified
bytes in a single write pass, avoiding the full RMW sequence entirely. This
requires SRAM compiler support for per-byte write strobes but reduces partial
wide-register update latency from `RF_READ_LATENCY + 2×WideBeats` cycles
to `WideBeats` cycles (a single multi-beat write with the unmodified
beats masked off). If byte-write strobes are not available, the full RMW
sequence must be used.

**Assumption for byte-write strobe optimization:** The byte-write strobe
approach avoids the RMW read phase only if the writeback stage possesses the
full wide register value (with unmodified bytes preserved from the original
register). In gem5, `getWritableReg()` returns a pointer to the SRAM storage,
so the FU always operates on the full register value and the writeback stage
has the complete data. In hardware, this assumption holds when the FU
produces a full-width result (e.g., a vector ALU writing all lanes). If the
FU modifies only a subset of bytes and the writeback stage does not have the
full register value, the read phase of the RMW is still required to obtain
the unmodified bytes. In this case, the writeback stage must perform the
full RMW sequence regardless of byte-write strobe availability.

### 7.3.4 Wide-Issue Port Scaling

For wide-issue machines (IssueWidth ≥ 6), the total read port count can
exceed practical SRAM capabilities. The following table illustrates the
scaling challenge:

| IssueWidth | MaxSrcRegs | Total Read Ports | Int Read Ports (2 src/inst) | Writeback Ports | Total Ports (Int sub-file) |
|------------|------------|------------------|-----------------------------|-----------------|---------------------------|
| 4 | 2 | 8 | 8 | 4 | 12 |
| 6 | 2 | 12 | 12 | 4 | 16 |
| 8 | 2 | 16 | 16 | 4 | 20 |

A 6-wide machine with 2 source registers per instruction requires 12 read
ports for the integer sub-file alone. Combined with 4 writeback write ports,
the integer sub-file needs 16 total ports — well beyond the 2–4 read + 1–2
write ports typical of single-ported SRAM compilers. Strategies to manage
this scaling:

1. **Multi-ported SRAM via replication:** Duplicate the SRAM array for each
   read port. Area scales linearly with port count. For 8 read ports, the
   integer sub-file requires 8× SRAM replication. This is area-expensive but
   provides single-cycle read latency.

2. **Banking by even/odd index (Section 7.3):** Halves the per-bank port
   count. For a 6-wide machine, each even/odd bank needs 6 read ports
   instead of 12. Further banking (4-way by `phys_reg_index[1:0]`) reduces
   to 3 read ports per bank. Bank conflicts reduce effective throughput.

3. **Multi-cycle read (time-division multiplexing):** Spread register file
   reads across 2 cycles, reading half the source operands each cycle. This
   halves the required read ports but adds 1 cycle of issue-to-execute
   latency for all instructions. The IQ must schedule reads accordingly.
   For a 6-wide machine: 6 read ports per cycle over 2 cycles instead of
   12 ports in 1 cycle.

4. **Operand forwarding (bypass):** Eliminate read port demand for
   back-to-back dependent instructions by forwarding writeback data directly
   to the execute stage (see Section 5.4). This does not reduce the worst-
   case port requirement but reduces average port utilization.

5. **Mixed strategy (recommended for IssueWidth ≥ 6):** Combine banking
   (even/odd) with multi-cycle read for the high-pressure integer and float
   sub-files. Use single-cycle read for low-pressure sub-files (Vec, CC,
   Mat). This provides a balanced area/latency trade-off:
   - Int/Float: 2-bank even/odd, 2-cycle read → 3 read ports per bank
   - Vec/VecElem: single-cycle read, 2–4 read ports
   - CC/Mat: single-cycle read, 1–2 read ports

### 7.3.5 SRAM Compiler Constraints

Practical SRAM compiler constraints affect the register file design. The
following constraints should be considered when mapping the spec's port and
sizing requirements to available SRAM compiler configurations:

- **Multi-ported SRAM availability:** Most foundry SRAM compilers support
  1R1W (single-read, single-write) or 2R1W configurations natively. Higher
  port counts (e.g., 4R2W) require SRAM replication — duplicating the array
  for each additional read port. For the PhysRegFile, this means that
  sub-files requiring more than 2 read ports must use replicated SRAMs, with
  area scaling linearly with port count. The even/odd banking strategy
  (Section 7.3) halves the per-bank port requirement at the cost of bank
  conflict handling.

- **SRAM aspect ratio limits:** Foundry SRAM compilers impose maximum
  depth-to-width aspect ratio constraints (typically 4:1 to 16:1). A very
  deep, narrow SRAM (e.g., 1024 entries × 64 bits) may exceed the maximum
  aspect ratio, requiring the SRAM to be split into multiple smaller arrays
  with address decoding. Conversely, a very wide, shallow SRAM (e.g., 32
  entries × 2048 bits) may require column muxing or splitting into byte-slice
  sub-SRAMs (as in `MULTI_BEAT` mode, Section 7.3.3).

- **Power-of-2 depth requirements:** Most SRAM compilers require depth to be
  a power of 2. If `NumPhysRegs[class]` is not a power of 2, the SRAM depth
  must be rounded up to the next power of 2, wasting some entries. This
  affects the `PhysRegIdWidth` calculation — `phys_reg_index` width is
  determined by the rounded-up depth, not the logical register count.

- **Column mux requirements:** Some SRAM compilers require a minimum column
  multiplexing factor (e.g., 2-way or 4-way). This affects the minimum
  SRAM width — a 64-bit-wide SRAM with 4-way column mux has a 16-bit
  physical bit-line width, which may impact read latency.

- **Per-byte write strobe support:** Not all SRAM compilers support per-byte
  write strobes (required for the `rf_write_byte_enable` optimization in
  Section 4.3). If the target compiler does not support this feature, the
  writeback stage must perform a read-modify-write sequence (see Section
  7.3.3) and `rf_write_byte_enable` can be tied to all-1s at the PhysRegFile
  boundary.

### 7.4 Forwarding Bypass Paths

The bypass logic is described in Section 5.4 (Same-Cycle Write-Then-Read
Bypass), which is the canonical specification for bypass behavior. The
bypass MUX comparator logic, priority encoding, and `RF_READ_LATENCY`
interaction are all defined there.

The bypass path is a **combinational** path within the execute stage. It adds
to the critical path (writeback data → bypass → execute ALU input) and may
require timing-driven pipelining.

### 7.4.1 Forwarding Network Structure

The forwarding bypass network consists of a comparator array and a priority
MUX that selects between SRAM read data and writeback data for each source
operand:

**Comparator array:** For each source operand `s` (0 to
`MaxWidth × MaxSrcRegs - 1`) and each writeback slot `w` (0 to
`WritebackWidth - 1`), a comparator checks:

```
match[s][w] = rf_write_req_valid[w] &&
              rf_write_reg_class[w] == rf_read_reg_class[s] &&
              rf_write_phys_reg[w] == rf_read_phys_reg[s]
```

Total comparators: `(MaxWidth × MaxSrcRegs) × WritebackWidth`. For a 4-wide
machine with 3 source operands and 2 writeback slots: `12 × 2 = 24`
comparators. For an 8-wide machine: `24 × 4 = 96` comparators.

**Priority MUX:** For each source operand `s`, if any `match[s][w]` is true,
the bypass data from the highest-priority matching writeback slot (lowest `w`)
is selected over the SRAM read data:

```
bypass_hit[s] = OR(match[s][*])
bypass_data[s] = priority_select(rf_write_data, match[s][*])
rf_read_data[s] = bypass_hit[s] ? bypass_data[s] : sram_read_data[s]
```

**Timing path:** The critical path through the forwarding network is:
1. Writeback data valid → comparator match (1 XOR + 1 AND per comparator)
2. Priority encode across writeback slots (log2(WritebackWidth) MUX stages)
3. Final 2:1 MUX select (bypass vs. SRAM read)

For `RF_READ_LATENCY = 1`, the bypass comparison and MUX are registered
alongside the read data, adding one pipeline stage but removing the
combinational path from the critical path.

**Wide register bypass:** When `WIDE_REGISTER_MODE = WIDE_BUS`, the
forwarding network uses `MaxDataWidth`-wide comparators and MUXes. When
`WIDE_REGISTER_MODE = MULTI_BEAT`, wide register bypass is not supported
through the scalar forwarding network — the execute unit must wait for the
full multi-beat read to complete. A separate wide forwarding path could be
added but is typically not cost-effective given the low frequency of
back-to-back wide register dependencies.

**Bypass wiring area for WIDE_BUS mode:** In `WIDE_BUS` mode, the bypass
MUX tree routes `WritebackWidth × MaxDataWidth`-wide data to each of the
`MaxWidth × MaxSrcRegs` read slots. The total MUX routing width is
`(MaxWidth × MaxSrcRegs) × WritebackWidth × MaxDataWidth` bits. For an
8-wide machine with 3 source operands, 4 writeback slots, and 2048b vectors,
this is `24 × 4 × 2048 = 196,608` bits of MUX routing — a significant
physical design constraint. Mitigations include: (1) per-class partitioning
of the bypass network (only wide-class read slots carry wide MUXes), (2)
limiting `WIDE_BUS` mode to designs with `MaxDataWidth ≤ 512b`, or (3) using
`MULTI_BEAT` mode for very wide registers to avoid wide bypass paths entirely.

---

## 8. Design Parameters

| Parameter | Description | Typical Value | Derived From |
|-----------|-------------|---------------|--------------|
| `NumPhysIntRegs` | Physical integer registers | 256–512 | Top-level spec `NumPhysRegs` per class |
| `NumPhysFloatRegs` | Physical floating-point registers | 256–512 | Top-level spec `NumPhysRegs` per class |
| `NumPhysVecRegs` | Physical vector registers | 128–256 | Top-level spec `NumPhysRegs` per class |
| `NumPhysVecElemRegs` | Physical vector-element registers | `NumPhysVecRegs × ElemsPerVec` | Derived (Section 2.2) |
| `NumPhysVecPredRegs` | Physical predicate registers | 128–256 | Top-level spec `NumPhysRegs` per class |
| `NumPhysMatRegs` | Physical matrix registers | 64–128 | Top-level spec `NumPhysRegs` per class |
| `NumPhysCCRegs` | Physical condition-code registers | 0 or 128–256 | Top-level spec `NumPhysRegs` per class; may be 0 for ISAs that encode condition codes within integer registers (e.g., RISC-V) |
| `NumMiscRegs` | Miscellaneous (CSR) registers (ISA-defined) | 256–1024 | ISA-specific; no data in PhysRegFile |
| `IntDataWidth` | Integer register data width | 64 | Arch-width `RegVal` |
| `FltDataWidth` | Float register data width | 64 | Arch-width `RegVal` |
| `VecDataWidth` | Vector register data width | 512–2048 | ISA-specific `VecRegBytes × 8` |
| `VecElemDataWidth` | Vector element data width | 64 | Arch-width `RegVal` |
| `VecPredDataWidth` | Predicate register data width | 256–512 | ISA-specific `VecPredRegBytes × 8` |
| `MatDataWidth` | Matrix register data width | 512–4096 | ISA-specific `MatRegBytes × 8` |
| `CCDataWidth` | Condition-code register data width | 64 | Arch-width `RegVal` |
| `MaxDataWidth` | Max across all classes | max of above | For wide bus sizing |
| `ReadPorts[class]` | Read ports per class sub-file | 2–8 per class | Section 7.1; per-class instances: `ReadPorts_Int`, `ReadPorts_Float`, `ReadPorts_Vec`, `ReadPorts_VecElem`, `ReadPorts_VecPred`, `ReadPorts_Mat`, `ReadPorts_CC` |
| `WritePorts[class]` | Write ports per class sub-file | 1–4 per class | Section 7.2; per-class instances: `WritePorts_Int`, `WritePorts_Float`, `WritePorts_Vec`, `WritePorts_VecElem`, `WritePorts_VecPred`, `WritePorts_Mat`, `WritePorts_CC` |
| `NumWritePorts` | Total write ports (`WritebackWidth × MaxDestRegs`) | 2–8 | Derived; for symmetry with read-port count |
| `PhysRegIdWidth` | Physical register ID width | `RegClassWidth + log2(MaxPhysRegsPerClass)` | Top-level spec Section 3.4.17. **Note:** If SRAM depth is rounded up to a power of 2 per compiler requirements (Section 7.3.5), `phys_reg_index` width is determined by the rounded-up depth: `log2(ceil_pow2(MaxPhysRegsPerClass))`, not the logical register count. This may increase `PhysRegIdWidth` by 1 bit for classes where `NumPhysRegs[class]` is not a power of 2. |
| `RegClassWidth` | Register class selector width | `ceil(log2(NumRegClasses))` = 3–4 bits | 8 classes |
| `MaxWidth` | Issue width (max simultaneous instructions) | 4–8 | Top-level spec |
| `MaxSrcRegs` | Max source operands per instruction | 3–4 | ISA-specific |
| `WritebackWidth` | Max simultaneous writes | 2–4 | Top-level spec |
| `RF_READ_LATENCY` | Read latency in cycles | 0, 1, or 2 | Design choice (Section 5.1) |
| `RF_WRITE_LATENCY` | Write latency in cycles (0=same-cycle commit, 1=registered input) | 0 or 1 | Design choice (Section 5.2) |
| `CSR_READ_LATENCY` | CSR file read latency in cycles (0=combinational, 1=registered) | 0 or 1 | Design choice (Section 6.3); default: 1 |
| `WIDE_REGISTER_MODE` | Wide register transfer mode | `MULTI_BEAT`, `WIDE_BUS`, or `DEDICATED_PORT` | Design choice (Section 2.3); default: `WIDE_BUS` for `MaxDataWidth ≤ 256b`, `MULTI_BEAT` otherwise |
| `WideBeats` | Beats per wide register (if multi-beat) | `ceil(MaxDataWidth / DataWidth)` | Derived |
| `RF_RESET_BANDWIDTH` | Number of register entries zeroed per cycle during reset sweep | `WritebackWidth` | Default: `WritebackWidth` (one writeback slot's worth of sweep bandwidth per cycle); worst-case reset latency: `ceil(NumPhysRegs / RF_RESET_BANDWIDTH)` cycles (see Section 2.6). **Note:** When `RF_WRITE_LATENCY = 1`, the write data is registered at the SRAM input and committed one cycle later. The reset sweep must account for this — the sweep cannot advance to the next set of entries until the previous write is committed. The effective reset sweep rate becomes `RF_RESET_BANDWIDTH / (RF_WRITE_LATENCY + 1)` entries per cycle. |
| `MaxThreads` | Number of hardware threads sharing the PhysRegFile | 1–8 | Top-level spec; determines `rf_thread_reset_valid[tid]` width (`MaxThreads` bits) |
| `rf_wide_endian` | Byte ordering for multi-beat wide register transfers | `Little` | Default: `Little`; set to `Big` for big-endian ISAs (see Section 2.3) |
| `RF_BACKPRESSURE_MODE` | Read backpressure granularity | `SINGLE_BIT` | `SINGLE_BIT` (default) or `PER_CLASS`; see Section 4.1 for trade-offs |
| `RF_DEDUP_READS` | Duplicate source-operand read port sharing | `TRUE` | `TRUE` (default) or `FALSE`; when `TRUE`, two source operands reading the same physical register share one SRAM read port (Section 7.1); when `FALSE`, each source operand uses a separate port regardless of duplication |
| `WideReadLatency` | Total read latency for wide registers in `MULTI_BEAT` mode | `RF_READ_LATENCY + WideBeats` | Derived; for quick reference (see Sections 5.6–5.8) |
| `WideWriteLatency` | Total write latency for wide registers in `MULTI_BEAT` mode | `WideBeats` | Derived; for quick reference (see Sections 5.6–5.8) |

### 8.1 Design Defaults Summary

The following table consolidates all default design recommendations referenced
throughout this spec, providing a single-point reference for hardware
implementers:

| Design Choice | Default Recommendation | Rationale Reference |
|---------------|----------------------|---------------------|
| `RF_READ_LATENCY` | 1 (registered) | Eases SRAM access timing; `RF_READ_LATENCY = 2` only if single-cycle SRAM read cannot meet target frequency (Section 5.1) |
| `RF_WRITE_LATENCY` | 0 (same-cycle commit) | Default unless write path timing is critical (Section 5.2) |
| `WIDE_REGISTER_MODE` | `WIDE_BUS` when `MaxDataWidth ≤ 256b`; `MULTI_BEAT` otherwise | Decision table in Section 2.3 |
| `RF_BACKPRESSURE_MODE` | `SINGLE_BIT` | IQ must structurally prevent port overflow, making backpressure a rare safety net (Section 4.1) |
| Same-register double-write enforcement | IQ-level prevention (primary) + writeback-level detection (safety net) | Defense-in-depth without significant overhead (Section 4.5) |
| `getWritableReg()` hardware equivalent | Full-width writeback with byte-write strobes (Approach 1) | Matches gem5's pointer-based model where FU operates on full register value (Section 2.3) |
| Read port arbitration | Structural prevention via IQ issue logic | Eliminates runtime arbitration entirely (Section 7.3.1) |
| Banking strategy | Per-class sub-files (mandatory) + even/odd banking for Int/Float on IssueWidth ≥ 6 | Section 7.3 and Section 7.3.4 |
| Partial wide-register updates | Byte-write strobes preferred over RMW | Avoids `RF_READ_LATENCY + 2×WideBeats` cycle penalty (Section 7.3.3) |
| `rf_wide_endian` | `Little` | Matches gem5's `memcpy`-based ascending address order (Section 2.3) |
| `rf_read_data_valid` when `RF_READ_LATENCY = 0` | Physically omit (tie to 1 internally) | Reduces wire count; combinational relationship between request and data (Section 4.2) |

### 8.2 Hardware Resource Usage Estimates

The following estimates are for a 4-wide machine with SVE 512b vectors and
default configuration parameters (`NumPhysIntRegs=256`, `NumPhysFloatRegs=256`,
`NumPhysVecRegs=128`, `NumPhysVecPredRegs=32`, `NumPhysMatRegs=2`,
`NumPhysCCRegs=64`):

**Storage resources:**

| Sub-file | Entries | Width (bits) | Total (bits) | Notes |
|----------|---------|--------------|--------------|-------|
| `intRegFile` | 256 | 64 | 16,384 | 2 KB |
| `floatRegFile` | 256 | 64 | 16,384 | 2 KB |
| `vectorRegFile` | 128 | 512 | 65,536 | 8 KB (WIDE_BUS mode) |
| `vectorElemRegFile` | 128×8 = 1024 | 64 | 65,536 | 8 KB |
| `vecPredRegFile` | 32 | 256 | 8,192 | 1 KB |
| `matRegFile` | 2 | 512 | 1,024 | 128 B |
| `ccRegFile` | 64 | 64 | 4,096 | 512 B |
| **Total data SRAM** | — | — | **~177 KB** | Dominated by Vec/VecElem |

For wider vectors (SVE 2048b), multiply Vec/VecElem by 4×: ~370 KB total.

**Bypass network (4-wide, 3 src, 4 WB slots):**

| Resource | Count | Width (bits) | Total (bits) | Notes |
|----------|-------|--------------|--------------|-------|
| Comparators | 12 × 4 = 48 | PhysRegIdWidth | ~1,296 | One per (src, WB) pair |
| Bypass MUX (scalar) | 12 | 64 | 768 | Per-source 4:1 priority select |
| Bypass MUX (wide, WIDE_BUS) | 12 | 512 | 6,144 | Per-source 4:1 wide select |

**ECC overhead:** SECDED on 64-bit sub-files adds 7 bits per entry (10.9%
overhead). For wide sub-files in `MULTI_BEAT` mode, per-beat SECDED adds
7 bits per 64-bit beat.

---

## 9. gem5 Deviations

### 9.1 Separate CSR File for Misc Registers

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

### 9.2 Wide Register Multi-Beat Protocol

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

### 9.3 gem5's Flat Index Scheme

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

**Flat index is construction-time only:** The flat index is computed at
construction and never updated. The `flatIndex` field is consumed only by
the Scoreboard (readiness bit-vector index) and the FreeList (allocation
tracking). The PhysRegFile's `getReg()` and `setReg()` methods use
`classValue()` and `index()` only — the flat index is irrelevant to the
read/write path. In hardware, the `PhysRegIdWidth` signal bundle does not
need to carry the flat index as a separate wire; it can be computed on
demand from `(class, index)` via a small per-class offset lookup table.

### 9.4 `RegFile::clear()` Method

**gem5 behavior:** The base `RegFile` class has a `clear()` method
([cpu/regfile.hh:104](file:///home/cp/gem5/src/cpu/regfile.hh#L104)) that
zeros all data in the register file's byte array. This is a software
convenience method used for simulation state reset.

**HW deviation:** The PhysRegFile does **not** provide a content-clear
mechanism. After reset, SRAM contents are undefined (Section 2.6). The
`clear()` method has no hardware equivalent — zeroing all SRAM entries would
require a full sweep of every sub-file, which is impractical for large
register files. Instead, the hardware relies on the Scoreboard's all-ready
reset state and Rename's not-ready marking of destination registers to
prevent reads of unwritten SRAM entries (see Section 2.6, Phase 2).

### 9.5 gem5's `setReg(InvalidRegClass)` No-Op

**gem5 behavior:** `setReg(PhysRegIdPtr, RegVal)` silently ignores writes
to `InvalidRegClass`
([regfile.hh:269-270](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L269-L270));
however, the `setReg(PhysRegIdPtr, const void*)` overload does **not**
handle `InvalidRegClass` and would panic if called with that class
([regfile.hh:330-331](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L330-L331):
the `default` case hits `panic("Unrecognized register class type %d.", type)`).
This asymmetry in gem5 means that both scalar and wide write paths must be
protected at the source. A hardware implementation should gate
`rf_write_req_valid` at the source (writeback stage) so that invalid-class
writes are never asserted, rather than relying on a no-op path inside the
PhysRegFile.

**Interface-level behavior for InvalidRegClass:**

| Operation | Interface Behavior | Rationale |
|-----------|-------------------|-----------|
| Write | `rf_write_req_valid` must never be asserted for `InvalidRegClass`. The writeback stage gates this at the source. | No SRAM storage exists for InvalidRegClass; asserting the write would target an undefined sub-file. |
| Read | `rf_read_req_valid` must never be asserted for `InvalidRegClass`. The IQ must not issue instructions with InvalidRegClass source operands. | In gem5, `getReg()` with `InvalidRegClass` hits the `default` case and panics ([regfile.hh:200-202](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L200-L202)). Hardware should prevent this structurally. |
| Scoreboard | InvalidRegClass PhysRegIds exist in the flat index space but are always marked "ready" by the `isAlwaysReady()` short-circuit (see Scoreboard block spec). | No writeback ever targets InvalidRegClass, so the Scoreboard bit is never cleared. |

If a defensive hardware implementation chooses to handle InvalidRegClass
requests gracefully rather than preventing them structurally, the behavior
should be: writes are silently ignored (no SRAM access), reads return zero.

### 9.6 `totalNumRegs` as Design-Time Constant

**gem5 behavior:** The `totalNumRegs` member
([regfile.hh:141](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L141)) is
computed at construction and exposed via `totalNumPhysRegs()`
([regfile.hh:165](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L165)). It is
used to size the Scoreboard bit-vector and to report the total register count.

**HW deviation:** `totalNumRegs` is a **design-time constant**, not a runtime
register. It is derived entirely from the per-class physical register count
parameters (Section 7) and the `NumMiscRegs` ISA constant. Hardware does not
need to store or compute this value at runtime — it determines the Scoreboard
bit-vector width at design time. The flat index offset table (Section 5.4)
encodes the same information in a form more useful for hardware
implementation.

---

## 10. Reliability, Test, and Power

### 10.1 ECC and Parity Protection

The PhysRegFile SRAM arrays may be protected by error-detection and
error-correction codes. The choice of protection scheme depends on the
register class and the target reliability level:

- **Scalar sub-files** (Int, Float, VecElem, CC): Each `DataWidth`-wide entry
  can be protected with SECDED (Single-Error-Correct, Double-Error-Detect)
  ECC, adding `log2(DataWidth) + 2` overhead bits per entry. For 64-bit
  registers, this is a 7-bit ECC code (total 71 bits per entry). Parity
  (single-bit detection only) is a lower-overhead alternative at 1 bit per
  entry but cannot correct errors.

- **Wide sub-files** (Vec, VecPred, Mat): Each `DataWidth`-wide beat in the
  byte-slice SRAM can be independently protected with SECDED. In `MULTI_BEAT`
  mode, each beat carries its own ECC check bits, enabling per-beat error
  detection and correction without assembling the full wide register.

- **Error handling:** On a read, the PhysRegFile performs ECC decode. A
  single-bit error is corrected inline (the corrected data is returned on
  `rf_read_data` and a `rf_ecc_corrected` pulse is signaled to the CPU
  control logic). A double-bit error (uncorrectable) asserts
  `rf_ecc_uncorrectable`, which triggers a machine check or pipeline flush.
  Write paths compute and store ECC check bits alongside data.

- **ECC error handling during multi-beat transfers:** When an uncorrectable
  ECC error is detected during a multi-beat read transfer:
  1. The current beat's data is returned with the error indication — the
     PhysRegFile does not suppress the beat.
  2. `rf_ecc_uncorrectable` is asserted in the cycle where the error is
     detected (coincident with the errored beat on `rf_read_wide_data`).
  3. The multi-beat transfer continues to completion — the PhysRegFile
     delivers all remaining beats so the execute unit receives the full
     register (with corrupted data in the errored beat). Aborting the
     transfer mid-stream would leave the execute unit's staging buffer in
     an inconsistent state.
  4. The execute unit must discard the assembled wide register value and
     handle the error (typically via a machine check exception).
  5. The sub-file read port is released per the normal lock protocol
     (Section 4.5).

  For multi-beat writes, ECC is computed and stored per beat as it arrives.
  An ECC error on a write would indicate a failure in the write data path
  or the SRAM itself — this is detected on a subsequent read, not during
  the write. The write path does not perform ECC checking on incoming data
  (the data is assumed correct from the writeback stage).

gem5 does not model ECC in the register file — all data is assumed correct.
A hardware implementation must choose a protection scheme appropriate to the
target process node's SRAM soft-error rate.

### 10.2 Clock Gating and Power Optimization

The PhysRegFile is a significant power consumer due to its large SRAM area
and high port count. Power optimization strategies include:

- **Per-class clock gating:** Each register class sub-file can be independently
  clock-gated when no read or write requests target it in a given cycle. The
  `rf_read_reg_class` and `rf_write_reg_class` signals enable fine-grained
  clock gating at the sub-file level.

- **Read port clock gating:** Individual read ports can be gated when
  `rf_read_req_valid` is deasserted for that port, avoiding unnecessary
  SRAM sense-amplifier activation.

- **Write port clock gating:** Similarly, write ports are gated when
  `rf_write_req_valid` is deasserted.

- **Retention vs. active gating:** During idle periods (e.g., all threads
  stalled), the SRAM arrays can be placed in retention mode (reduced voltage)
  while preserving data. Full power-down with data loss is not permitted —
  the PhysRegFile holds architecturally visible state.

**Clock gating implementation details:**

- **Insertion point:** Clock gating cells (integrated clock-gating cells,
  or ICGs) should be inserted **before** the SRAM word-line decoder, not
  after. This ensures that the entire SRAM periphery (decoder, sense
  amplifiers, write drivers) is clock-gated when the sub-file is idle,
  maximizing power savings. The gating enable signal is derived
  combinationally from `rf_read_reg_class` and `rf_write_reg_class` — if
  neither signal indicates an access to this sub-file in the current cycle,
  the ICG disables the clock.

- **Enable latency:** The clock gating enable signal is combinationally
  derived from the current cycle's request signals, so there is no additional
  latency for enabling or disabling the clock. The ICG passes the clock
  through when enabled and blocks it when disabled, with the transition
  occurring within the same cycle. The SRAM access timing (Section 4.1) is
  unaffected by clock gating — the enable signal is valid before the clock
  edge.

- **Per-port gating:** For read port gating, each read port's
  `rf_read_req_valid[s]` signal serves as the ICG enable for that port's
  sense-amplifier and output register. For write port gating, each write
  port's `rf_write_req_valid[w]` signal serves as the ICG enable for that
  port's write driver. Per-port gating provides finer granularity than
  per-class gating — a sub-file with 4 read ports but only 2 active reads
  gates the unused 2 ports, saving sense-amplifier power.

gem5 does not model power gating. A hardware implementation should integrate
clock gating cells on all SRAM periphery and evaluate retention-mode
trade-offs for the target power envelope.

### 10.3 BIST and DFT

Built-In Self-Test (BIST) and Design-For-Test (DFT) structures are required
for manufacturing test of the PhysRegFile SRAM arrays:

- **MBIST controllers:** Each register class sub-file requires a dedicated
  MBIST controller that can perform march tests, checkerboard patterns, and
  bit-line stress tests. In `MULTI_BEAT` mode, each byte-slice sub-SRAM
  requires its own MBIST access port.

- **BIST multiplexing:** During BIST mode, the MBIST controller replaces the
  normal read/write address and data signals. A `bist_mode` signal
  (asserted by the CPU test controller) multiplexes between functional and
  test access. All functional interface signals are ignored during BIST mode.

**BIST interface signals:**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `bist_mode` | 1 | CPU Test Controller → PhysRegFile | BIST mode enable (active-high); multiplexes functional vs. test access |
| `bist_subfile_select` | `ceil(log2(NumRegClasses_renameable + 1))` | MBIST Controller → PhysRegFile | Selects which register class sub-file (and which byte-slice sub-SRAM in `MULTI_BEAT` mode) is under test; only one sub-file tested at a time |
| `bist_addr` | `max(log2(NumPhysRegs[class]))` | MBIST Controller → PhysRegFile | SRAM row address for BIST access |
| `bist_wdata` | `DataWidth` | MBIST Controller → PhysRegFile | Write data for BIST access |
| `bist_rdata` | `DataWidth` | PhysRegFile → MBIST Controller | Read data for BIST access |
| `bist_we` | 1 | MBIST Controller → PhysRegFile | Write enable for BIST access |
| `bist_re` | 1 | MBIST Controller → PhysRegFile | Read enable for BIST access |
| `bist_done` | 1 | PhysRegFile → CPU Test Controller | BIST sequence complete per sub-file |
| `bist_fail` | 1 | PhysRegFile → CPU Test Controller | BIST failure detected (per sub-file, OR-reduced) |

When `bist_mode` is asserted, all functional interface signals
(`rf_read_req_valid`, `rf_write_req_valid`, etc.) are ignored and the
PhysRegFile responds only to BIST signals. Each sub-file has its own BIST
access port; the `bist_subfile_select` signal selects which sub-file is
currently under test (only one sub-file is tested at a time). For
`MULTI_BEAT` mode, each byte-slice sub-SRAM is tested independently —
`bist_subfile_select` selects the register class sub-file, and the
`bist_addr` high-order bits select the byte-slice sub-SRAM within that
class. The `bist_done` and `bist_fail` signals are per-sub-file; an
external OR reduction produces a global pass/fail indication.

- **Scan chains:** The PhysRegFile's bypass MUX comparators, output
  registers, and control logic should be included in the design's scan chain
  for stuck-at fault coverage. The SRAM bit cells themselves are tested via
  MBIST, not scan.

- **Repair:** For yield improvement, redundant SRAM rows/columns can be
  included with fuse-programmed repair. This is a standard SRAM compiler
  option and is outside the scope of this spec.

gem5 does not model BIST or DFT. A hardware implementation must include MBIST
controllers and scan insertion per the foundry's SRAM compiler guidelines.

---

### 10.4 Function-to-Signal Mapping

The following table maps each gem5 C++ method to its corresponding hardware
signal interface, providing a direct translation reference for implementers:

| gem5 Function | Lines | Hardware Signal Mapping | Spec Section |
|---------------|-------|------------------------|--------------|
| `PhysRegFile` ctor | regfile.cc:52-141 | `rst_n` + `RF_RESET_BANDWIDTH` sweep; flat index assignment in PhysRegId table | 2.5, 2.6 |
| `~PhysRegFile` | regfile.hh:159 | (trivial — no HW equivalent) | — |
| `initFreeList` | regfile.cc:144-194 | FreeList population via FreeList block (post-reset) | 2.5 |
| `totalNumPhysRegs` | regfile.hh:165 | `totalNumRegs` (for scoreboard bit-vector length) | 5.4 |
| `getMiscRegId` | regfile.hh:168-170 | `miscRegIds` table lookup for CSR file index | 2.4, 5.3 |
| `getReg(PhysRegIdPtr)` | regfile.hh:172-203 | `rf_read_req_*` + `rf_read_data` (scalar path) | 3.1, 3.2 |
| `getReg(PhysRegIdPtr, void*)` | regfile.hh:205-242 | `rf_read_req_*` + `rf_read_data` (wide path) or `rf_read_wide_*` (MULTI_BEAT) | 3.1, 3.2, 3.7 |
| `getWritableReg` | regfile.hh:244-260 | RMW sequence or byte-write strobe on write port | 2.3, 6.3.3 |
| `setReg(PhysRegIdPtr, RegVal)` | regfile.hh:262-294 | `rf_write_req_*` + `rf_write_data` (scalar) | 3.3 |
| `setReg(PhysRegIdPtr, const void*)` | regfile.hh:296-333 | `rf_write_req_*` + `rf_write_data` (wide) or `rf_write_wide_*` (MULTI_BEAT) | 3.3, 3.6 |

---

## References

- gem5 `PhysRegFile` class: [regfile.hh](file:///home/cp/gem5/src/cpu/o3/regfile.hh),
  [regfile.cc](file:///home/cp/gem5/src/cpu/o3/regfile.cc)
- gem5 base `RegFile` class: [cpu/regfile.hh](file:///home/cp/gem5/src/cpu/regfile.hh)
- gem5 `RegClass` / `PhysRegId`: [reg_class.hh](file:///home/cp/gem5/src/cpu/reg_class.hh)
- Top-level spec Section 2.1: Block hierarchy (PhysRegFile position in pipeline)
- Top-level spec Section 2.15: PhysRegFile overview
- Top-level spec Section 3.3.11: IEW/Execute → PhysRegFile interface
- Top-level spec Section 3.3.25: Commit ↔ ThreadContext (CSR File) interface (OUT OF SCOPE)
- Top-level spec Section 3.4.17: PhysRegIdWidth compound type expansion
- Top-level spec Section 5.4: Register file port arbitration
- Top-level spec Section 5.7: Design parameter summary

---

## 11. Review Issue Resolutions

This section documents each review issue raised against the PhysRegFile block
spec, whether it was validated against the C++ O3 source code, and what change
was made.

### DS Review Issues

#### PRF-S1 (SIGNIFICANT): Read port requirements for wide-issue execute

**Issue:** A 6-wide machine with 2 source registers per instruction requires 12
read ports. Combined with writeback write ports, total port count may exceed
SRAM capabilities. Need banking, replication, or multi-cycle read strategies.

**C++ Validation:** In gem5's C++ code, the PhysRegFile is a simple flat array
with no port concept — `getReg()` and `setReg()` are direct array accesses
with no arbitration ([regfile.hh:173-203](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L173-L203)).
Port management is entirely a hardware concern. The existing spec had Section
6.1 (Read Ports Per Class) and Section 6.3 (Banking Strategy) but did not
address the specific wide-issue scaling scenario with concrete port counts.

**Validated:** Yes. The spec already discussed banking strategies but lacked
concrete wide-issue port scaling guidance.

**Change:** Added Section 6.3.4 (Wide-Issue Port Scaling) with a port count
scaling table for IssueWidth 4/6/8 and five strategies: SRAM replication,
even/odd banking, multi-cycle read, operand forwarding, and a recommended
mixed strategy for IssueWidth ≥ 6.

#### PRF-M1 (MINOR): Parameterized read latency for high-frequency designs

**Issue:** The scalar read timing assumes single-cycle SRAM read (RF_READ_LATENCY
= 0 or 1). For high-frequency designs where SRAM read takes 2 cycles, the spec
should define parameterized read latency.

**C++ Validation:** gem5's `getReg()` is a direct array access
([regfile.hh:173](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L173)) — no
pipeline delay. The `RF_READ_LATENCY` parameter was already defined but limited
to 0 or 1.

**Validated:** Yes. High-frequency designs may require 2-cycle SRAM reads.

**Change:** Extended `RF_READ_LATENCY` to support value 2 (double-registered)
in Section 4.1, with discussion of the bypass path implications. Added guidance
that `RF_READ_LATENCY ≥ 3` is not recommended. Updated the Design Parameters
table (Section 7) to reflect the extended range. Updated `rf_read_data_valid`
description in Section 3.2 to use `N + RF_READ_LATENCY` instead of `N+1`.

#### PRF-M2 (MINOR): rf_read_ready backpressure behavior not specified

**Issue:** The `rf_read_ready` backpressure signal is defined but Execute
stage's behavior when backpressured is not specified.

**C++ Validation:** No backpressure concept exists in gem5 — reads are
synchronous function calls. Backpressure is a hardware-only concern.

**Validated:** Yes. The spec defined the signal but not the consumer's behavior.

**Change:** Added explicit "Execute stage behavior when backpressured" section
in Section 3.1, specifying: (1) rejected requests are not latched, (2) read
data is invalid for rejected requests, (3) IQ must re-issue rejected
instructions, (4) no partial acceptance under single-bit model.

#### PRF-M3 (MINOR): CSR file cross-reference missing

**Issue:** The top-level spec mentions CSR file for misc register data
(Section 2.15). The PhysRegFile spec should cross-reference this.

**C++ Validation:** Confirmed — `miscRegIds` exists
([regfile.hh:102-103](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L102-L103))
but no `RegFile` for misc. The spec already discussed this in Section 2.4 and
Section 5.3 but lacked explicit cross-references to the top-level spec's CSR
sections.

**Validated:** Yes. Cross-references were incomplete.

**Change:** Added explicit cross-references to top-level spec Section 2.15
(PhysRegFile overview) and Section 3.3.25 (Commit ↔ ThreadContext CSR File
interface) in Section 2.4.

#### PRF-M4 (MINOR): rf_write_reg_class required vs optional

**Issue:** The `rf_write_reg_class` signal is included in the write interface
but the register class is derivable from the physical register ID itself.
Should clarify whether required or optional.

**C++ Validation:** In gem5, `setReg()` uses `phys_reg->classValue()` to
dispatch to the correct sub-file
([regfile.hh:265](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L265)). The
class is embedded in the PhysRegId. In hardware, extracting the class requires
decoding the compound PhysRegId.

**Validated:** Yes. The spec noted the redundancy but did not clarify the
required/optional status.

**Change:** Added explicit clarification in Section 3.3 that `rf_write_reg_class`
is required for single-cycle sub-file dispatch. Noted that implementations
tolerating decode latency may derive the class internally and omit the physical
wire, but the logical interface retains it.

### GLM Review Issues

#### PRF-S1 (SIGNIFICANT): Missing rf_write_byte_enable signal

**Issue:** For sub-register writes (e.g., writing a single vector element
within a wide vector register), PhysRegFile needs a byte-enable signal to
selectively update portions without read-modify-write. Must add
`rf_write_byte_enable[MaxDataWidth/8]` or equivalent.

**C++ Validation:** In gem5, `setReg(phys_reg, RegVal)` writes the full scalar
register ([regfile.hh:263-293](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L263-L293)).
For wide registers, `setReg(phys_reg, const void*)` uses `memcpy` to write the
full register ([regfile.hh:297-332](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L297-L332)).
`getWritableReg()` returns a raw pointer for in-place modification
([regfile.hh:244-260](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L244-L260)).
There is no partial write mechanism in gem5 — all writes are full-register.
However, the spec already discussed byte-write strobes in Section 2.3 and
Section 6.3.3 as a hardware optimization for partial updates, but did not
define an explicit byte-enable signal in the write interface.

**Validated:** Yes. The spec discussed byte-write strobes conceptually but did
not define the signal in the interface tables.

**Change:** Added `rf_write_byte_enable[WritebackWidth]` signal to Section 3.3
(write interface table) with full documentation of semantics, width vs. data
width interaction, and SRAM implementation requirements. Added
`rf_write_wide_byte_enable` signal to Section 3.6 (wide write interface table)
with per-beat byte-enable documentation.

#### PRF-M1 (MINOR): Multi-beat transfer arbitration and sub-file locking more explicit

**Issue:** The multi-beat transfer arbitration and sub-file locking (Section
4.5) could be more explicit about which beats hold the lock and when it is
released.

**C++ Validation:** No multi-beat concept in gem5 — wide registers are accessed
atomically via `memcpy` or pointer dereference. The locking protocol is a
hardware-only concern.

**Validated:** Yes. The spec described locking qualitatively but lacked precise
acquisition/release timing.

**Change:** Added explicit "Sub-file lock acquisition and release protocol"
table in Section 4.5, specifying lock acquisition and release timing for
multi-beat writes, reads, and squash scenarios. Clarified that locks are
per-port (read vs. write), not per-sub-file, and that multi-beat reads do not
block scalar writes to the same sub-file.

#### PRF-M2 (MINOR): PhysRegFile signals not in top-level spec interface section

**Issue:** The PhysRegFile's read/write interface signals are not listed in the
top-level spec's interface signal bundle section.

**C++ Validation:** Checked the top-level spec Section 3.3.11 — the PhysRegFile
interface signals ARE listed there, but some signals defined in this block spec
are missing from the top-level spec: `rf_read_data_valid`,
`rf_write_byte_enable`, `rf_write_wide_phys_reg`,
`rf_write_wide_byte_enable`.

**Validated:** Partially. The top-level spec does list PhysRegFile signals in
Section 3.3.11, but is missing some signals added by this update and one
pre-existing signal (`rf_read_data_valid`, `rf_write_wide_phys_reg`).

**Change:** Added a "Top-level spec signal consistency note" at the start of
Section 3, listing the signals that should be added to the top-level spec
Section 3.3.11 in a future update.

### Kimi Review Issues

#### Read port arbitration for multiple execution units needs detail

**Issue:** Read port arbitration for multiple execution units needs more detail.

**C++ Validation:** No port arbitration in gem5 — reads are direct array
accesses. The spec already had Section 6.3.1 (Read Port Arbitration) with
priority-based and round-robin schemes.

**Validated:** Partially. The spec already covered this, but the wide-issue
scaling scenario (addressed by DS PRF-S1) was the real gap.

**Change:** Addressed via the new Section 6.3.4 (Wide-Issue Port Scaling),
which provides concrete port counts and strategies for multi-EU arbitration
at wide issue widths.

#### Multi-beat transfer handshake signals should be explicitly defined

**Issue:** Multi-beat transfer handshake signals should be explicitly defined.

**C++ Validation:** No multi-beat concept in gem5. The spec already defined
multi-beat signals in Sections 3.6 and 3.7.

**Validated:** Partially. The signals were defined but the handshake protocol
(ready/valid flow control) was not explicit.

**Change:** Added explicit multi-beat write handshake protocol in Section 3.6
(no per-beat flow control, writeback must deliver all beats without
interruption, restart semantics on interruption). Added explicit multi-beat
read handshake protocol in Section 3.7 (execute must accept all beats, no
per-beat flow control from execute side).

#### Vector register banking for parallel access should be documented

**Issue:** Vector register banking for parallel access should be documented.

**C++ Validation:** No banking concept in gem5 — vector registers are flat
arrays. The spec had Section 6.3 (Banking Strategy) but did not specifically
address vector register parallel access.

**Validated:** Yes. Vector register banking for parallel access was not
documented.

**Change:** Added "Vector register banking for parallel access" subsection in
Section 6.3, covering lane-level banking (MULTI_BEAT), register-level banking
(WIDE_BUS), and dedicated vector ports (DEDICATED_PORT), with a recommendation
for multi-EU designs.

### Current Review Issues

#### PRF-S2 (SIGNIFICANT): Multi-beat write latency inconsistency — 1 + WideBeats vs WideBeats

**Issue:** Section 4.6 states "Total write latency | 1 + WideBeats" but the
timing diagram in Section 4.8.1 shows "Total write latency: WideBeats cycles"
with beats 0..WideBeats-1 delivered in cycles N..N+WideBeats-1. The
"1 + WideBeats" formula double-counts the first beat, which is delivered in
the same cycle as the write request.

**C++ Validation:** In gem5, wide register writes use `setReg(phys_reg, const
void*)` with `memcpy` ([regfile.hh:297-332](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L297-L332)),
which is atomic — no multi-beat concept. The timing diagram is the hardware
specification; the "1 + WideBeats" formula was an error in the overhead table
that treated the request phase as a separate cycle from beat 0.

**Validated:** Yes. The timing diagram is correct: `WideBeats` cycles. The
"1 + WideBeats" entries in Sections 4.6, 4.7, and 6.3.3 were incorrect.

**Change:** Fixed Section 4.6 table: "Total write latency" changed from
`1 + WideBeats` to `WideBeats` with updated description. Fixed Section 4.6
example: 33 cycles → 32 cycles. Fixed Section 4.7 scoreboard timing:
`1 + WideBeats` → `WideBeats` for `RF_READ_LATENCY = 0`. Fixed Section 6.3.3
RMW write latency and totals: write `1 + WideBeats` → `WideBeats`, total
`3 + RF_READ_LATENCY + 2×WideBeats` → `2 + RF_READ_LATENCY + 2×WideBeats`,
example 68 → 67 cycles, byte-strobe optimization `1 + WideBeats` → `WideBeats`.

#### PRF-S3 (SIGNIFICANT): Read port lock duration inconsistency in Section 4.8.2

**Issue:** Section 4.8.2 states "Sub-file read port: locked from cycle N+1
through N+WideBeats", but Sections 4.5 and 4.7 specify early release — the
read port is released after the SRAM read completes, not after the last beat.
For `RF_READ_LATENCY = 0`, the SRAM read completes in cycle N, so the port
should be released in cycle N+1, not locked through N+WideBeats.

**C++ Validation:** No port locking concept in gem5 — reads are direct array
accesses. The early-release behavior described in Sections 4.5 and 4.7 is the
intended hardware design: the SRAM read port is a scarce resource, and
releasing it after the SRAM access (not after beat delivery) allows higher
read throughput. Beat delivery uses a separate output pipeline register, not
the SRAM read port.

**Validated:** Yes. Sections 4.5 and 4.7 (early release) are correct. Section
4.8.2's "locked from cycle N+1 through N+WideBeats" was incorrect.

**Change:** Fixed Section 4.8.2 read port lock annotation: changed from
"locked from cycle N+1 through N+WideBeats" to "locked in cycle N; released
in cycle N+1" with explicit note that beat delivery continues after lock
release and cross-reference to Section 4.7.

#### PRF-M5 (MINOR): Backpressure model default not recommended

**Issue:** The spec describes both single-bit `rf_read_ready` and per-class
`rf_read_ready[c]` backpressure models but does not recommend a default,
leaving the implementer without guidance on which to choose.

**C++ Validation:** No backpressure concept in gem5 — reads are synchronous
function calls. Backpressure is a hardware-only concern.

**Validated:** Yes. A default recommendation is appropriate because the IQ
must structurally prevent port overflow, making backpressure a rare safety
net rather than a normal operating mode.

**Change:** Added "Default recommendation" paragraph in Section 3.1,
recommending the single-bit `rf_read_ready` model as the default with
rationale: (1) structural prevention makes backpressure rare, (2) per-class
signals add complexity for a scenario that should not occur, (3) per-class
can be added as a parameterized option if needed.

### Round 2 Review Issues (DS / GLM / Kimi)

#### PRF-R2-S1 (SIGNIFICANT): Multi-beat read latency formula off by 1

**Issue:** (DS, GLM-S3, Kimi) The total read latency formula was stated as
`1 + RF_READ_LATENCY + WideBeats` in Section 4.6 and the timing diagram
annotations in Sections 4.8.2 and 4.8.3, but the timing diagrams themselves
show a latency of `RF_READ_LATENCY + WideBeats`. The extra "+1" double-counts
the request cycle, which overlaps with the SRAM access for reads (just as it
overlaps with beat 0 for writes, as fixed in PRF-S2).

**C++ Validation:** In gem5, wide register reads use `getReg(phys_reg, void*)`
with `memcpy` ([regfile.hh:218-234](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L218-L234)),
which is atomic — no multi-beat concept. The timing diagrams are the
authoritative hardware specification; the formulas were inconsistent with
them. Cross-checking: Section 4.7 already had the correct formula
(`RF_READ_LATENCY + WideBeats`), confirming the error was in Section 4.6
and the timing diagram annotations.

**Validated:** Yes. The timing diagrams are correct; the formula and
annotations were off by 1.

**Change:** Fixed Section 4.6 table: "Total read latency" changed from
`1 + RF_READ_LATENCY + WideBeats` to `RF_READ_LATENCY + WideBeats` with
updated description. Fixed Section 4.8.2 annotation: `1 + WideBeats` →
`WideBeats` for RF_READ_LATENCY=0. Fixed Section 4.8.3 annotation:
`2 + WideBeats` → `1 + WideBeats` for RF_READ_LATENCY=1. Fixed Section 6.3.3
RMW read latency: `1 + RF_READ_LATENCY + WideBeats` →
`RF_READ_LATENCY + WideBeats`; total: `2 + RF_READ_LATENCY + 2×WideBeats` →
`1 + RF_READ_LATENCY + 2×WideBeats`; example: 67 → 66 cycles.

#### PRF-R2-S2 (SIGNIFICANT): Section 4.6 overhead table double-counting risk

**Issue:** (GLM-L1) The "Request phase | 1" row in the Section 4.6 overhead
table could be misinterpreted as an additional cycle on top of the beat
transfer, leading to incorrect `1 + WideBeats` calculations for writes. The
request phase overlaps with beat 0 for writes, making the row misleading.

**C++ Validation:** No multi-beat concept in gem5. The double-counting risk
is a spec clarity issue, not a C++ validation concern.

**Validated:** Yes. The table structure invited misinterpretation.

**Change:** Restructured the Section 4.6 overhead table: renamed "Overhead"
column to "Component", renamed "Request phase" to "Request assertion" with
explicit note that it overlaps with beat 0 for writes, bolded the total
latency rows to distinguish authoritative formulas from component breakdown.
Updated signal references from `rf_write_req_valid` to `rf_write_wide_valid`
for accuracy.

#### PRF-R2-S3 (SIGNIFICANT): Section 4.7 scoreboard timing incorrectly references RF_READ_LATENCY for writes

**Issue:** (GLM-L2) Section 4.7 point 3 states "for RF_READ_LATENCY = 1, add
one cycle for the registered SRAM write path." But `RF_READ_LATENCY` is a READ
latency parameter. Section 4.2 explicitly states "Writes are single-cycle."
The write path latency is independent of `RF_READ_LATENCY`.

**C++ Validation:** In gem5, `setReg()` is a direct array write
([regfile.hh:263-293](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L263-L293))
with no latency parameter. Read and write paths are independent. The spec
incorrectly conflated read latency pipelining with write path behavior.

**Validated:** Yes. `RF_READ_LATENCY` should not appear in write scoreboard
timing.

**Change:** Rewrote Section 4.7 point 3: removed `RF_READ_LATENCY`
reference from write scoreboard timing; stated that the Scoreboard is set
`WideBeats` cycles after the write request; added a note that if the SRAM
write path has a registered input stage (a separate design choice), one
cycle should be added.

#### PRF-R2-S4 (SIGNIFICANT): Section 4.7 timing pseudocode inconsistent with timing diagrams

**Issue:** (Kimi — timing notation inconsistency) Section 4.7's timing
pseudocode for RF_READ_LATENCY=1 showed beat 0 delivered in cycle N+1, but
the timing diagram in Section 4.8.3 shows beat 0 in cycle N+2. The
pseudocode also showed the last beat at N+WideBeats instead of
N+1+WideBeats.

**C++ Validation:** No multi-beat concept in gem5. The timing diagram in
Section 4.8.3 is the authoritative specification; the pseudocode was
inconsistent with it.

**Validated:** Yes. The pseudocode was off by 1 cycle relative to the
timing diagram.

**Change:** Fixed Section 4.7 timing pseudocode: beat 0 moved from N+1 to
N+2, last beat moved from N+WideBeats to N+1+WideBeats. Updated the
port occupancy overlap description: new read request accepted in N+2 (not
N+1). Added note about output registration causing the 1-cycle gap between
SRAM read completion and first beat delivery.

#### PRF-R2-M1 (MINOR): Sub-file lock duration for reads was wrong in Section 4.6

**Issue:** (GLM-S4, Kimi) Section 4.6 stated "A multi-beat read locks its
sub-file read port for WideBeats cycles," but Sections 4.5 and 4.7 specify
early release — the port is released after the SRAM read completes
(`RF_READ_LATENCY + 1` cycles), not after all beats are delivered.

**C++ Validation:** No port locking concept in gem5. The early-release
behavior in Sections 4.5 and 4.7 is the intended hardware design.

**Validated:** Yes. The lock duration paragraph was inconsistent with the
lock table and timing diagrams.

**Change:** Fixed Section 4.6 "Sub-file lock duration" paragraph: changed
read lock duration from `WideBeats` to `RF_READ_LATENCY + 1` cycles with
explicit per-value breakdown (1/2/3 cycles for RF_READ_LATENCY 0/1/2) and
cross-reference to Section 4.7. Added RF_READ_LATENCY=2 case to the
Section 4.5 lock table.

#### PRF-R2-M2 (MINOR): Missing signals in top-level spec Section 3.3.11 [RESOLVED]

**Issue:** (DS, GLM-S1, Kimi) The top-level spec Section 3.3.11 is missing
signals defined in this block spec: `rf_read_data_valid`,
`rf_write_byte_enable`, `rf_write_wide_phys_reg`,
`rf_write_wide_byte_enable`.

**Resolution:** The top-level spec has since been updated and now includes
all four signals in Section 3.3.11 (confirmed at top-level spec lines 1824,
1835, 1841, 1844). The Section 3.0 synchronization notes correctly state
this. No further change needed.

#### PRF-R2-M3 (MINOR): RF_READ_LATENCY range inconsistency with top-level spec [RESOLVED]

**Issue:** (DS, GLM-S2) The top-level spec Section 5.7 lists
`RF_READ_LATENCY` as "0 or 1", while this block spec supports 0, 1, or 2
(added by PRF-M1 for high-frequency designs).

**Resolution:** The top-level spec has since been updated to list
`RF_READ_LATENCY` as "0, 1, or 2" (confirmed at top-level spec line 3489).
Both specs are now consistent. The Section 3.0 synchronization notes
correctly state this.

#### PRF-R2-M4 (MINOR): No default recommendation for double-write enforcement

**Issue:** (GLM-L3) Section 3.5 lists three enforcement strategies for the
same-register double-write invariant but does not recommend a default.

**C++ Validation:** In gem5, `setReg()` is a direct array write with no
conflict detection — the invariant is assumed to hold. Hardware must enforce
it explicitly.

**Validated:** Yes. A default recommendation improves hardware-friendliness.

**Change:** Added "Default recommendation" paragraph in Section 3.5,
recommending IQ-level prevention (strategy 1) as primary, supplemented by
writeback-level detection (strategy 2) as a safety net, with rationale.

### Round 3 Review Issues (GLM / MM)

#### PRF-R3-M1 (MINOR): No write latency parameter

**Issue:** (GLM) Writes specified as single-cycle but registered input stage
is a "separate design choice." Should be formalized as a parameter.

**C++ Validation:** In gem5, `setReg()` is a direct array write
([regfile.hh:263-293](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L263-L293))
with no latency parameter. Read and write paths are independent. The
registered write input stage is a hardware-only concern.

**Validated:** Yes. Formalizing as a parameter improves clarity for
hardware implementations that need registered write inputs.

**Change:** Added `RF_WRITE_LATENCY` parameter (0 or 1) to Section 4.2,
with detailed description of behavior for each value, Scoreboard timing
implications, and bypass path interaction. Added `RF_WRITE_LATENCY` to the
Design Parameters table (Section 7). Updated Section 4.7 point 3 to
reference `RF_WRITE_LATENCY` instead of "separate design choice."

#### PRF-R3-M2 (MINOR): ECC error handling during multi-beat transfers undefined

**Issue:** (GLM) Uncorrectable error mid-transfer behavior undefined. The
spec discusses ECC in Section 9.1 but does not address what happens when an
uncorrectable ECC error is detected during a multi-beat read or write
transfer.

**C++ Validation:** gem5 does not model ECC — all data is assumed correct.
Error handling during multi-beat transfers is a hardware-only concern.

**Validated:** Yes. The spec should define behavior for this edge case to
ensure deterministic hardware behavior.

**Change:** Added "ECC error handling during multi-beat transfers" paragraph
to Section 9.1, specifying: (1) errored beat data is returned (not
suppressed), (2) `rf_ecc_uncorrectable` is asserted coincident with the
errored beat, (3) the multi-beat transfer continues to completion to avoid
leaving the execute unit's staging buffer in an inconsistent state, (4) the
execute unit discards the assembled value and handles the error, (5) the
sub-file read port is released per normal protocol. For writes, ECC is
computed and stored per beat; errors are detected on subsequent reads, not
during writes.

#### PRF-R3-M3 (MINOR): No formal BIST mode interface in signal tables

**Issue:** (GLM) The `bist_mode` signal is mentioned in Section 9.3 but not
included in the interface signal tables. A formal BIST interface definition
is needed for hardware implementation.

**C++ Validation:** gem5 does not model BIST or DFT. BIST interface signals
are a hardware-only concern.

**Validated:** Yes. The BIST interface should be formally defined in the
spec for DFT completeness.

**Change:** Added "BIST interface signals" table to Section 9.3, defining:
`bist_mode`, `bist_addr`, `bist_wdata`, `bist_rdata`, `bist_we`, `bist_re`,
`bist_done`, `bist_fail`. Added description of BIST mode behavior (functional
signals ignored, per-sub-file multiplexing, per-sub-file pass/fail
indication).

#### PRF-R3-M4 (MINOR): WIDE_REGISTER_MODE selection logic not explicit enough

**Issue:** (MM) The `WIDE_REGISTER_MODE` selection logic (when to use which
mode) could be more explicit. The spec provides prose guidance but lacks a
structured decision table.

**C++ Validation:** No wide register mode concept in gem5 — wide registers
are accessed atomically via `memcpy` or pointer dereference. Mode selection
is a hardware-only design choice.

**Validated:** Yes. A decision table provides clearer guidance for hardware
architects.

**Change:** Added "WIDE_REGISTER_MODE decision table" to Section 2.3, with
five condition/mode/rationale rows covering: small MaxDataWidth (WIDE_BUS),
infrequent wide ops (MULTI_BEAT), frequent wide ops (DEDICATED_PORT),
same-cycle wide+scalar contention (DEDICATED_PORT), and high WideBeats with
back-to-back deps (WIDE_BUS or DEDICATED_PORT). Added note about the 10%
dynamic mix threshold being a design guideline.

#### PRF-R3-M5 (MINOR): CSR file interface to Commit not fully described

**Issue:** (MM) The CSR file's interface to Commit is not fully described.
Section 5.3 mentions the CSR file but does not define its interface signals.

**C++ Validation:** Misc register data lives in the `ThreadContext`
([regfile.hh:102-103](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L102-L103)
shows no `RegFile` for misc). Writes go through `ThreadContext::setMiscReg()`
at commit time ([commit.cc:1025](file:///home/cp/gem5/src/cpu/o3/commit.cc#L1025)).
Reads go through `ThreadContext::readMiscReg()` at execute time. These map
to hardware CSR file interface signals.

**Validated:** Yes. The CSR file interface signals should be defined in the
spec for hardware implementation completeness.

**Change:** Added "CSR File Interface — Write (Commit → CSR File)" signal
table to Section 5.3, defining: `cmt_csr_write_valid`, `cmt_csr_write_idx`,
`cmt_csr_write_data`. Added "CSR File Interface — Read (Execute → CSR File)"
signal table, defining: `csr_read_valid`, `csr_read_idx`, `csr_read_data`,
`csr_read_data_valid`. Added description of write/read behavior, latency,
and ISA-specific considerations (serializing vs. non-serializing misc
registers, Scoreboard tracking).

#### PRF-R3-M6 (MINOR): PhysRegFile reset interaction with main pipeline reset not detailed

**Issue:** (MM) The interaction between PhysRegFile reset and the main
pipeline reset is not detailed. Section 2.6 describes the PhysRegFile's own
reset protocol but does not describe how it coordinates with the pipeline-wide
reset sequence.

**C++ Validation:** gem5's reset is handled by the simulation framework, not
by the PhysRegFile class. Pipeline reset coordination is a hardware-only
concern.

**Validated:** Yes. Cross-block reset coordination is needed for correct
hardware initialization sequencing.

**Change:** Added "Interaction with main pipeline reset" paragraph to
Section 2.6, describing: (1) global reset assertion drives `rst_n` low
simultaneously for all pipeline stages, (2) post-reset initialization
ordering (PhysRegFile ready immediately, FreeList before Rename, Scoreboard
before IQ, arch state before Fetch, `init_done` gates Fetch), (3) squash
during initialization is handled by FreeList/Scoreboard, PhysRegFile is
unaffected. Noted that the PhysRegFile is a passive storage element with no
knowledge of the pipeline reset state machine.

### Round 4 Review Issues (GLM / DS / MM)

#### PRF-R4-M1 (MINOR): rf_read_ready assertion semantics not specified

**Issue:** (GLM-R7) Section 3.1 defines `rf_read_ready` as indicating
"whether the register file can accept all requested reads in the current
cycle," but does not specify the timing relationship — is it combinational
from the current cycle's request pattern, or pre-computed from the previous
cycle's state? This affects whether the IQ can use `rf_read_ready` as a
combinational signal for same-cycle issue decisions.

**C++ Validation:** No backpressure concept exists in gem5 — reads are
synchronous function calls with no port arbitration. The `rf_read_ready`
signal is a hardware-only concept.

**Validated:** Yes. The timing semantics of `rf_read_ready` directly affect
IQ design — a combinational signal allows same-cycle issue decisions, while
a registered signal would add a 1-cycle delay.

**Change:** Added explicit paragraph in Section 3.1 specifying that
`rf_read_ready` is a **combinational** signal derived from the current
cycle's read request pattern and per-class read port availability, and that
the IQ may use it as a combinational input for same-cycle issue decisions.

#### PRF-R4-M2 (MINOR): rf_read_data_valid behavior for RF_READ_LATENCY = 0 ambiguous

**Issue:** (GLM-R6) Section 3.2 states that `rf_read_data_valid` "is always
asserted combinationally with `rf_read_req_valid`" for `RF_READ_LATENCY = 0`,
but does not specify whether the signal should be physically present (tied
high) or omitted entirely from the interface.

**C++ Validation:** No valid signal concept in gem5 — `getReg()` returns a
value directly. The valid signal is a hardware-only concern.

**Validated:** Yes. The ambiguity affects interface design — implementers
need to know whether to include the signal in the port list.

**Change:** Added clarification in Section 3.2 that `rf_read_data_valid` may
be **physically omitted** from the interface when `RF_READ_LATENCY = 0`
(tied to 1 internally), or retained as a constant-1 output for interface
uniformity. Recommended approach: omit the signal when
`RF_READ_LATENCY = 0` to reduce wire count.

#### PRF-R4-M3 (MINOR): ECC error signals not in interface signal tables

**Issue:** (GLM-R12) Section 9.1 mentions `rf_ecc_corrected` and
`rf_ecc_uncorrectable` signals but does not include them in any interface
signal table. Their widths and timing are undefined.

**C++ Validation:** gem5 does not model ECC — all data is assumed correct.
ECC signals are a hardware-only concern.

**Validated:** Yes. The signals are referenced in the spec but not formally
defined in the interface tables, making it unclear how they connect to other
blocks.

**Change:** Added `rf_ecc_corrected` (1 bit, pulse) and
`rf_ecc_uncorrectable` (1 bit, pulse) to the Section 3.2 read data response
signal table, with cross-references to Section 9.1 for error handling
semantics.

#### PRF-R4-M4 (MINOR): Wide register read request interface not documented in Section 3.1

**Issue:** (GLM-R8) Wide register reads are initiated via the same
`rf_read_req_valid` / `rf_read_phys_reg` / `rf_read_reg_class` signals as
scalar reads, with the register class distinguishing wide from scalar. This
is mentioned in Section 3.7 but not in Section 3.1 (the primary read request
interface section).

**C++ Validation:** In gem5, `getReg(PhysRegIdPtr, void*)` uses the same
function signature for both scalar and wide reads — the register class in
the `PhysRegId` determines the access path
([regfile.hh:206-242](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L206-L242)).

**Validated:** Yes. A cross-reference in Section 3.1 would prevent confusion
about how wide reads are initiated.

**Change:** Added "Wide register reads" paragraph in Section 3.1, explaining
that wide reads use the same request interface as scalar reads, with the
register class field distinguishing the access type, and describing the
response path differences for `MULTI_BEAT` vs. `WIDE_BUS`/`DEDICATED_PORT`
modes.

#### PRF-R4-M5 (MINOR): WIDE_REGISTER_MODE default value not specified

**Issue:** (GLM-R9) The `WIDE_REGISTER_MODE` decision table (Section 2.3)
provides guidance but does not specify a default value in the Design
Parameters table (Section 7).

**C++ Validation:** No mode concept in gem5 — wide registers are accessed
atomically via `memcpy` or pointer dereference. Mode selection is a
hardware-only design choice.

**Validated:** Yes. A default value helps implementers who don't need to
evaluate the full decision table.

**Change:** Updated the `WIDE_REGISTER_MODE` entry in the Design Parameters
table (Section 7) to include a default: `WIDE_BUS` for
`MaxDataWidth ≤ 256b`, `MULTI_BEAT` otherwise.

#### PRF-R4-M6 (MINOR): SMT interaction with per-class SRAM not explicitly stated

**Issue:** (GLM-R10) Section 1 states that the PhysRegFile is "shared
across all hardware threads" with "each thread has its own rename map and
free-list partition," but does not discuss whether per-class SRAM arrays
need any thread-ID tagging or partitioning.

**C++ Validation:** In gem5, `regFile` is a single shared instance
([cpu.hh:436](file:///home/cp/gem5/src/cpu/o3/cpu.hh#L436)) with no
thread-ID awareness. Thread isolation is provided entirely by the per-thread
rename maps, which ensure that each thread's architected registers map to
disjoint physical register IDs.

**Validated:** Yes. Without explicit statement, a hardware implementer might
unnecessarily add thread-ID tagging to the SRAM arrays.

**Change:** Added explicit note in Section 1 (Block Overview) that the SRAM
arrays are **thread-agnostic** — indexed solely by
`(reg_class, phys_reg_index)` with no thread-ID tagging. Thread isolation
is provided by the per-thread rename maps. Added C++ reference to the single
shared `regFile` instance.

### Round 5 Review Issues (DS / GLM / Kimi / MM)

#### PRF-R5-M1 (MINOR): NumPhysCCRegs may be 0 for some ISAs

**Issue:** (DS, GLM) The default parameter set in PyMTL3 has
`NumPhysCCRegs = 0`, which would make the CC sub-file empty. This is
likely a RISC-V-specific default (RISC-V encodes condition codes within
integer registers). The spec should note that `NumPhysCCRegs` may be 0.

**C++ Validation:** The `numPhysicalCCRegs` constructor parameter
([regfile.cc:57](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L57)) can be
0. When 0, the `ccRegFile` `RegFile` instance is constructed with size 0
and `ccRegIds` is an empty vector. The `totalNumRegs` computation
([regfile.cc:79-83](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L79-L83))
simply adds 0 for the CC class. The `initFreeList()` method skips the CC
loop when `numPhysicalCCRegs = 0` (the loop bound is 0). No SRAM is
instantiated for an empty class.

**Validated:** Yes. The spec should document this ISA-specific behavior.

**Change:** Added note in Section 2.1 (Register Classes table) that
`NumPhysCCRegs` may be 0 for ISAs that encode condition codes within
integer registers (e.g., RISC-V). Added paragraph explaining that when a
class has zero physical registers, no SRAM is instantiated and no flat
index range is allocated.

#### PRF-R5-M2 (MINOR): Scalar getReg() panics on wide classes

**Issue:** (MM) The scalar `getReg(PhysRegIdPtr)` overload panics on wide
register classes (Vec, VecPred, Mat) and `InvalidRegClass`. The spec
mentions that wide reads use `getReg(void*)` but does not explicitly state
that the scalar overload is invalid for wide classes.

**C++ Validation:** The scalar `getReg()` at
[regfile.hh:200-201](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L200-L201)
hits `default: panic("Unsupported register class type %d.", type)` for
Vec, VecPred, Mat, and InvalidRegClass. Only Int, Float, VecElem, and CC
are handled. This is a hard constraint — the scalar read path cannot be
used for wide registers.

**Validated:** Yes. Hardware implementers need to know that the scalar
read path must never be used for wide register classes.

**Change:** Added note in Section 2.3 (Wide Register Support) that the
scalar `getReg()` overload panics on wide classes, and that in hardware
`rf_read_req_valid` must never be asserted for a wide-class register on
the scalar read path.

#### PRF-R5-M3 (MINOR): getWritableReg() only supports wide classes

**Issue:** (MM) `getWritableReg()` supports only Vec, VecPred, and Mat
classes — it panics on all other classes. The spec mentions
`getWritableReg()` in the context of wide register modification but does
not explicitly state this class restriction.

**C++ Validation:** `getWritableReg()` at
[regfile.hh:257-258](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L257-L258)
hits `default: panic("Unrecognized register class type %d.", type)` for
all classes except Vec, VecPred, and Mat. This confirms the RMW path is
only applicable to wide register classes.

**Validated:** Yes. The class restriction should be documented for
hardware implementers.

**Change:** Added note in Section 2.3 that `getWritableReg()` supports
only Vec, VecPred, and Mat classes, and that the RMW path is only
applicable to wide register classes.

#### PRF-R5-M4 (MINOR): Flat index is construction-time only and unused by read/write path

**Issue:** (MM) The flat index is computed at construction and never
updated. `getReg()` and `setReg()` use `classValue()` and `index()` only
— the flat index is irrelevant to the read/write path. The spec should
make this explicit to avoid hardware implementers unnecessarily carrying
the flat index as a separate wire.

**C++ Validation:** The `getReg()` and `setReg()` methods dispatch on
`phys_reg->classValue()` and use `phys_reg->index()` for sub-file
addressing ([regfile.hh:175-176](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L175-L176),
[regfile.hh:265-266](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L265-266)).
The `flatIndex()` field is never accessed in the read/write path. It is
used only by the Scoreboard and FreeList.

**Validated:** Yes. Making this explicit prevents unnecessary hardware
complexity.

**Change:** Added "Flat index is construction-time only" paragraph in
Section 8.3, noting that the flat index is consumed only by the Scoreboard
and FreeList, and that the PhysRegIdWidth signal bundle does not need to
carry the flat index as a separate wire.

#### PRF-R5-M5 (MINOR): Sub-file lock FSM diagrams missing

**Issue:** (MM) The multi-beat transfer lock state is described in tables
and prose in Section 4.5 but not as explicit FSM diagrams, which would
improve clarity for hardware implementers.

**C++ Validation:** No port locking concept in gem5 — reads are direct
array accesses. The FSM diagrams are a hardware-only concern.

**Validated:** Yes. FSM diagrams provide a clearer specification of the
lock behavior than prose alone.

**Change:** Added "Sub-file write port lock FSM" and "Sub-file read port
lock FSM" diagrams in Section 4.5, with acquisition/release conditions
for each state transition.

#### PRF-R5-M6 (MINOR): Hardware resource usage estimates missing

**Issue:** (MM) The spec does not provide hardware resource usage estimates
(storage, bypass network, ECC overhead), which are important for hardware
implementers evaluating area budgets.

**C++ Validation:** The C++ source defines the data structure sizes
([regfile.hh:74-103](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L74-L103))
but has no area model. Resource estimates are hardware-only.

**Validated:** Yes. Resource estimates help hardware architects evaluate
design trade-offs.

**Change:** Added Section 7.1 (Hardware Resource Usage Estimates) with
storage, bypass network, and ECC overhead tables for a representative
4-wide machine configuration.

#### PRF-R5-M7 (MINOR): Function-to-signal mapping table missing

**Issue:** (MM) The spec does not provide a direct mapping from gem5 C++
functions to hardware signal interfaces, making it harder for implementers
to trace the C++ behavior to the hardware specification.

**C++ Validation:** The C++ functions are the source of truth for the
PhysRegFile's behavior; the hardware signals are derived from them.

**Validated:** Yes. A mapping table provides a useful cross-reference.

**Change:** Added Section 9.4 (Function-to-Signal Mapping) with a table
mapping each gem5 C++ method to its corresponding hardware signal
interface and spec section.

### Round 6 Review Issues (DS / GLM / Kimi)

#### PRF-R6-M1 (MINOR): rf_reset_done / sb_reset_done not in interface tables

**Issue:** (DS PRF-REV-M1, GLM GLM-PRF-M1) Section 2.6 describes a
cross-block reset coordination handshake using `rf_reset_done` and
`sb_reset_done` signals, but these signals are not listed in any interface
signal table.

**C++ Validation:** No reset handshake in gem5 — this is hardware-only.
The PhysRegFile class has no reset method; initialization is handled by
the constructor and `initFreeList()`.

**Validated:** Yes. The signals should be clarified as implementation-internal.

**Change:** Added a note in Section 2.6 clarifying that `rf_reset_done` and
`sb_reset_done` are implementation-internal control signals not part of the
formal block interface (Section 3), and that implementations may use
equivalent mechanisms (e.g., counter-based state machines).

#### PRF-R6-M2 (MINOR): RF_BACKPRESSURE_MODE parameter not formalized

**Issue:** (DS PRF-REV-M2, GLM GLM-PRF-M2) Section 3.1 describes both
single-bit and per-class `rf_read_ready` backpressure models but does not
parameterize the choice.

**C++ Validation:** No backpressure concept in gem5 — reads are synchronous
function calls with no port arbitration.

**Validated:** Yes. Formalizing as a parameter improves clarity.

**Change:** Added `RF_BACKPRESSURE_MODE` parameter (`SINGLE_BIT` default or
`PER_CLASS`) to the Design Parameters table (Section 7).

#### PRF-R6-M3 (MINOR): Wide register latency derived parameters not in Section 7

**Issue:** (DS PRF-REV-M3, GLM GLM-PRF-M3) The total read/write latency for
wide registers in `MULTI_BEAT` mode is distributed across Sections 4.6–4.8
but not consolidated in the Design Parameters table (Section 7).

**C++ Validation:** No multi-beat concept in gem5. The derived parameters are
hardware-only.

**Validated:** Yes. Consolidated derived parameters improve implementer
productivity.

**Change:** Added `WideReadLatency` (`RF_READ_LATENCY + WideBeats`) and
`WideWriteLatency` (`WideBeats`) derived parameters to the Design
Parameters table (Section 7).

#### PRF-R6-M4 (MINOR): BIST interface not cross-referenced from Section 3

**Issue:** (DS PRF-REV-M4, GLM GLM-PRF-M4) BIST interface signals are
defined in Section 9.3 but not mentioned in the main interface section
(Section 3).

**C++ Validation:** No BIST concept in gem5. BIST is a hardware-only concern.

**Validated:** Yes. Interface completeness requires a cross-reference.

**Change:** Added a BIST interface cross-reference note in Section 3
(after the parameter consistency notes, before Section 3.1), pointing to
Section 9.3 for the full BIST signal definitions.

#### PRF-R6-M5 (MINOR): SMT multi-beat port lock implication easy to miss

**Issue:** (DS PRF-REV-M5, GLM GLM-PRF-M5) The SMT thread-agnostic SRAM
design and its implication for multi-beat port locking (affects ALL threads)
is stated in Section 1 and Section 4.5 separately, but the connection is
easy to miss.

**C++ Validation:** Confirmed — `regFile` is a single shared instance at
[cpu.hh:436](file:///home/cp/gem5/src/cpu/o3/cpu.hh#L436).

**Validated:** Yes. A cross-reference improves discoverability.

**Change:** Added a cross-reference in Section 1 noting that multi-beat
transfers lock sub-file ports for all threads, with a pointer to Section 4.5.

#### PRF-R6-M6 (MINOR): setReg(void*) panic on InvalidRegClass not explicit in deviation

**Issue:** (GLM GLM-PRF-M6) Section 8.4 documents the `setReg(RegVal)`
no-op for `InvalidRegClass` but does not explicitly mention that
`setReg(PhysRegIdPtr, const void*)` would panic on `InvalidRegClass`
(hits `default: panic` at [regfile.hh:331](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L331)).

**C++ Validation:** The scalar `setReg` silently ignores `InvalidRegClass`
(line 269-270), but the wide `setReg` does not handle it and would panic
(line 330-331). This is a real asymmetry in gem5.

**Validated:** Yes. The spec already mentions this in prose but the C++
source reference and the implication for both write paths should be more
explicit.

**Change:** Added explicit C++ source reference
([regfile.hh:330-331](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L330-L331))
for the `setReg(void*)` panic on `InvalidRegClass` in Section 8.4, and
noted that both scalar and wide write paths must be protected at the source.

#### PRF-R6-M7 (MINOR): CSR cross-reference Section 3.3.25 marked OUT OF SCOPE

**Issue:** (DS PRF-REV-S3, GLM GLM-PRF-S3) The block spec §2.4
cross-references "top-level spec Section 3.3.25" for the Commit ↔
ThreadContext CSR File interface. The top-level spec Section 3.3.25 exists
but is marked OUT OF SCOPE. The cross-reference should note this.

**C++ Validation:** The CSR file write at commit time is confirmed by
`commit.cc:1025` (`updateMiscRegs()`). The read path via
`ThreadContext::readMiscReg()` is also confirmed. The top-level spec
Section 3.3.25 does define the CSR write/read signal requirements despite
being marked OUT OF SCOPE.

**Validated:** Yes. The cross-reference is valid but should note the
OUT OF SCOPE marking.

**Change:** Updated the cross-reference in Section 2.4 to note that
Section 3.3.25 is marked OUT OF SCOPE in the top-level spec but defines
the CSR write/read signal requirements.

### Round 7 Review Issues (DS / GLM / Kimi)

#### PRF-R7-M1 (MINOR): `getReg()` scalar overload also panics on MiscRegClass

**Issue:** (DS PRF-DS-1, GLM PRF-R2) Section 2.3 correctly notes the scalar
`getReg()` panics on wide register classes (Vec, VecPred, Mat) and
`InvalidRegClass`, but `MiscRegClass` also hits the `default` case at
[regfile.hh:200-201](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L200-L201).

**C++ Validation:** The scalar `getReg()` switch statement handles IntRegClass,
FloatRegClass, VecElemClass, and CCRegClass explicitly. All other classes
(VecRegClass, VecPredRegClass, MatRegClass, MiscRegClass, InvalidRegClass)
fall into the `default: panic(...)` case. MiscRegClass is not handled because
the PhysRegFile has no data storage for misc registers.

**Validated:** Yes. MiscRegClass should be explicitly listed in the panic-class
set.

**Change:** Updated Section 2.3 to list MiscRegClass alongside wide classes
and InvalidRegClass in the panic-class list, with explanation that misc
register reads must use the CSR file interface (Section 5.3).

#### PRF-R7-M2 (MINOR): Full method×class behavior matrix not provided

**Issue:** (DS PRF-DS-2, GLM PRF-R3) The spec documents individual panic/ignore
behaviors for specific methods and classes but does not provide a comprehensive
method×class behavior matrix for implementers.

**C++ Validation:** All five access methods (`getReg` scalar, `getReg` void*,
`getWritableReg`, `setReg` scalar, `setReg` void*) have switch statements at
[regfile.hh:172-333](file:///home/cp/gem5/src/cpu/o3/regfile.hh#L172-L333).
Each switch handles a specific set of classes; unhandled classes hit `default:
panic(...)`. The scalar `setReg` is the only method with a no-op path
(InvalidRegClass at line 269-270).

**Validated:** Yes. A comprehensive matrix provides a single-table reference
for all method×class combinations.

**Change:** Added "Method × register class behavior matrix" table in Section
2.3, covering all five C++ access methods × nine register classes (Int, Float,
Vec, VecElem, VecPred, Mat, CC, Misc, Invalid), with hardware implications
for each access path.

#### PRF-R7-M3 (MINOR): VecElem sizing formula precondition not stated

**Issue:** (DS PRF-DS-3, GLM PRF-R1) The formula `NumPhysVecElemRegs =
NumPhysVecRegs × (NumArchVecElemRegs / NumArchVecRegs)` uses integer division
that requires `NumArchVecElemRegs % NumArchVecRegs == 0`.

**C++ Validation:** The formula at [regfile.cc:62-65](file:///home/cp/gem5/src/cpu/o3/regfile.cc#L62-L65)
uses integer division of architectural register counts. In gem5, this is
guaranteed by the ISA registration code, but a hardware implementer should
verify this assumption for their target ISA.

**Validated:** Yes. The precondition should be stated explicitly.

**Change:** Added precondition note in Section 2.2 stating that the formula
requires `NumArchVecElemRegs % NumArchVecRegs == 0`.

#### PRF-R7-M4 (MINOR): `RegFile::clear()` deviation not mentioned

**Issue:** (DS PRF-DS-4, GLM PRF-R8) The base `RegFile` class has a `clear()`
method at [cpu/regfile.hh:104](file:///home/cp/gem5/src/cpu/regfile.hh#L104)
that zeros all data. The spec states "SRAM contents are undefined" after reset
but does not note this deviation from gem5.

**C++ Validation:** `clear()` is a software convenience method with no hardware
equivalent. The spec's "no content-clear mechanism" statement is correct.

**Validated:** Yes. The deviation should be explicitly documented.

**Change:** Added Section 8.4 documenting the `RegFile::clear()` deviation,
explaining that it is a software convenience with no hardware equivalent, and
that hardware relies on the Scoreboard/Rename mechanism to prevent reads of
unwritten SRAM entries.

#### PRF-R7-M5 (MINOR): `PhysRegId::isAlwaysReady()` not cross-referenced

**Issue:** (DS PRF-DS-5, GLM PRF-R9) The `isAlwaysReady()` method on
`PhysRegId`/`RegClass` is relevant to the Scoreboard interaction but not
mentioned in the PhysRegFile spec.

**C++ Validation:** The PhysRegFile itself does not use `isAlwaysReady()` — it
is a pure data storage element. The method is used by the Scoreboard for
readiness short-circuiting. A cross-reference helps implementers trace the
full data path.

**Validated:** Yes. A cross-reference improves traceability.

**Change:** Added `isAlwaysReady()` cross-reference paragraph in Section 5.5,
noting that the PhysRegFile does not use it but implementers should be aware
of the Scoreboard's short-circuit mechanism.

#### PRF-R7-S1 (SIGNIFICANT): No flow control for multi-beat read staging buffer

**Issue:** (DS PRF-DS-6, GLM PRF-R5) Section 3.7 states the IQ must not issue
a wide-register read until the execute unit's staging buffer is available, but
no mechanism is defined for the IQ to know buffer availability.

**C++ Validation:** No multi-beat or staging buffer concept in gem5 — wide
register reads are atomic `memcpy` operations. Flow control is a hardware-only
concern.

**Validated:** Yes. The spec should define at least one mechanism for staging
buffer flow control.

**Change:** Added "Wide-read staging buffer flow control" paragraph in Section
3.7, documenting two mechanisms: (1) IQ-internal tracking (recommended) — the
IQ infers buffer state from its own issue/complete tracking, requiring no
additional interface signals; (2) explicit `rf_read_wide_ready` signal
(alternative) — a direct hardware indication from the execute unit, useful
for decoupled designs.

#### PRF-R7-M6 (MINOR): `rf_read_data_valid` conditional omission not in table

**Issue:** (DS PRF-DS-8, GLM PRF-R4) Section 3.2 states `rf_read_data_valid`
"may be physically omitted" when `RF_READ_LATENCY = 0`, but the signal is
listed in the interface table without conditional notation.

**C++ Validation:** No valid signal concept in gem5 — `getReg()` returns a
value directly. The conditional omission is a hardware interface design choice.

**Validated:** Yes. Adding the conditional notation directly in the table
prevents confusion.

**Change:** Updated the `rf_read_data_valid` description in the Section 3.2
signal table to include "**omitted when `RF_READ_LATENCY = 0`**".

#### PRF-R7-M7 (MINOR): `phys_reg_flat_index` not cross-referenced in Section 3.1

**Issue:** (DS PRF-DS-11, GLM PRF-R18) The top-level spec Section 3.4.17
includes `phys_reg_flat_index` as a sub-field of `PhysRegIdWidth`, but the
block spec's `PhysRegIdWidth` decomposition does not include it.

**C++ Validation:** The flat index is construction-time only and consumed by
the Scoreboard and FreeList, not by the PhysRegFile read/write path
(Section 8.3). The top-level spec notes it "need not be a separate wire."

**Validated:** Yes. A cross-reference note prevents confusion for readers
referencing both documents.

**Change:** Added "Note on `phys_reg_flat_index`" paragraph in Section 3.1,
explaining that the flat index is not included in the wire interface and
cross-referencing Section 8.3 and Section 5.4.

#### PRF-R7-S2 (SIGNIFICANT): Multi-beat read port overlap mechanism not specified

**Issue:** (DS PRF-DS-12, GLM PRF-R10) Section 4.7 states the read port is
released before beat delivery completes, allowing a new read to be accepted
while beats are still being delivered, but the hardware mechanism for tracking
overlapping deliveries is not defined.

**C++ Validation:** No port locking or beat delivery concept in gem5. The
overlap mechanism is a hardware-only concern.

**Validated:** Yes. The spec should define the beat-delivery pipeline
structure.

**Change:** Added "Beat-delivery pipeline structure for overlapping wide reads"
paragraph in Section 4.7, describing: (1) per-sub-file beat-delivery shift
register that holds SRAM read output and drains independently of the read
port, (2) maximum overlap of 2 concurrent wide reads per sub-file (one in
SRAM access, one in beat delivery), (3) sequential beat ordering guarantee
(no interleaving between reads).

#### PRF-R7-M8 (MINOR): Wide register bypass limitation not in canonical bypass section

**Issue:** (DS PRF-DS-13, GLM PRF-R7) Section 6.4.1 states that wide register
bypass is not supported in `MULTI_BEAT` mode, but this limitation is not
mentioned in Section 4.4 (the canonical bypass specification).

**C++ Validation:** No bypass concept in gem5 — same-cycle write-then-read
happens naturally in software. The limitation is a hardware-only concern.

**Validated:** Yes. The limitation should be prominently noted in the
canonical bypass section.

**Change:** Added "Wide register bypass limitation" paragraph in Section 4.4,
noting that `MULTI_BEAT` mode does not support wide bypass through the scalar
forwarding network, and cross-referencing Section 6.4.1 for the forwarding
network structure.

#### PRF-R7-M9 (MINOR): Sub-file read port lock "+1" formula not clearly explained

**Issue:** (DS PRF-DS-15, GLM PRF-R13) Section 4.6 states the lock duration
is `RF_READ_LATENCY + 1` cycles, but the "+1" is not clearly explained,
especially for `RF_READ_LATENCY = 0` where the SRAM access is combinational.

**C++ Validation:** No port locking concept in gem5. The "+1" accounts for
the SRAM output registration pipeline stage.

**Validated:** Yes. The explanation should be explicit.

**Change:** Added explicit explanation in Section 4.6 that the "+1" accounts
for the SRAM output registration pipeline stage, which is present even when
`RF_READ_LATENCY = 0`.

#### PRF-R7-M10 (MODERATE): SRAM compiler constraints not discussed

**Issue:** (DS PRF-DS-16, GLM PRF-R11) The spec discusses SRAM addressing and
banking but does not address practical SRAM compiler constraints.

**C++ Validation:** No SRAM compiler concept in gem5 — register files are
software arrays. SRAM compiler constraints are hardware-only.

**Validated:** Yes. Practical guidance on SRAM compiler constraints is
valuable for implementers.

**Change:** Added Section 6.3.5 (SRAM Compiler Constraints) covering:
multi-ported SRAM availability and replication, aspect ratio limits, power-of-2
depth requirements, column mux requirements, and per-byte write strobe
support.

#### PRF-R7-M11 (MODERATE): Clock gating implementation details not specified

**Issue:** (DS PRF-DS-17, GLM PRF-R12) Section 9.2 describes per-class and
per-port clock gating but does not specify the gating cell insertion point,
enable latency, or per-port gating logic.

**C++ Validation:** No clock gating concept in gem5. Clock gating is a
hardware-only concern.

**Validated:** Yes. Implementation details help hardware designers.

**Change:** Added "Clock gating implementation details" paragraph in Section
9.2, specifying: (1) ICG insertion point before the SRAM word-line decoder,
(2) zero-latency enable derived combinationally from request signals,
(3) per-port gating using `rf_read_req_valid`/`rf_write_req_valid` as ICG
enables.

### Round 8 Review Issues (DS / GLM / Kimi)

#### PRF-R8-M1 (MODERATE): CSR read latency not parameterized

**Issue:** (DS-1, GLM-S1) The CSR read latency is stated as "typically 1
cycle" (Section 5.3) but not parameterized. For consistency with
`RF_READ_LATENCY`, a `CSR_READ_LATENCY` parameter should be added.

**C++ Validation:** Misc register reads use `ThreadContext::readMiscReg()`,
which is a direct function call with no latency concept. The CSR read latency
parameter is a hardware-only addition, analogous to `RF_READ_LATENCY`.

**Validated:** Yes. Parameterizing the CSR read latency allows hardware
implementations with combinational CSR SRAM access to avoid unnecessary
1-cycle latency.

**Change:** Added `CSR_READ_LATENCY` parameter (0 or 1, default 1) to the
Design Parameters table (Section 7). Updated Section 5.3 CSR read
description to reference the parameter, including behavior for each value
and conditional omission of `csr_read_data_valid` when `CSR_READ_LATENCY = 0`.
Updated `csr_read_data_valid` signal table entry to reference the parameter.

#### PRF-R8-M2 (MODERATE): RMW cycle count formula off by one

**Issue:** (DS-2) Section 6.3.3 gives the total RMW cycle count as
`1 + RF_READ_LATENCY + 2×WideBeats`. The merge is combinational and can
overlap with the last read beat, so the correct formula should be
`RF_READ_LATENCY + 2×WideBeats`.

**C++ Validation:** In gem5, wide register writes use `setReg(phys_reg, const
void*)` with `memcpy` — atomic, no multi-beat concept. The RMW cycle count
is a hardware-only concern. The merge operation (combining the new lane value
with the read data) is combinational and can be performed in the same cycle
as the last read beat, with the first write beat starting in the next cycle.

**Validated:** Yes. The merge is combinational and overlaps with the last
read beat, eliminating the "+1".

**Change:** Updated Section 6.3.3 RMW cycle count: merge changed from
"1 cycle" to "0 additional cycles (overlaps with last read beat)", total
changed from `1 + RF_READ_LATENCY + 2×WideBeats` to
`RF_READ_LATENCY + 2×WideBeats`, example updated from 66 to 65 cycles,
byte-strobe optimization latency updated from
`1 + RF_READ_LATENCY + 2×WideBeats` to `RF_READ_LATENCY + 2×WideBeats`.
Updated Section 7.1 Design Defaults Summary to match.

#### PRF-R8-M3 (MODERATE): RF_RESET_BANDWIDTH interaction with RF_WRITE_LATENCY not discussed

**Issue:** (DS-3, GLM-S5) Section 7 defines `RF_RESET_BANDWIDTH` for the
reset sweep but does not discuss the interaction with `RF_WRITE_LATENCY`.
When `RF_WRITE_LATENCY = 1`, the write data is registered at the SRAM input
and committed one cycle later. The reset sweep must account for this.

**C++ Validation:** No reset sweep concept in gem5 — the constructor
initializes data structures and `initFreeList()` populates the free list.
The reset sweep and its interaction with write latency are hardware-only
concerns.

**Validated:** Yes. The interaction affects the effective reset sweep rate.

**Change:** Added note to the `RF_RESET_BANDWIDTH` entry in the Design
Parameters table (Section 7): when `RF_WRITE_LATENCY = 1`, the effective
reset sweep rate becomes `RF_RESET_BANDWIDTH / (RF_WRITE_LATENCY + 1)`
entries per cycle.

#### PRF-R8-M4 (MINOR): Per-class port count naming not explicit

**Issue:** (DS-4, GLM-S2) The `ReadPorts[class]` and `WritePorts[class]`
entries in the Design Parameters table are generic. Per-class explicit names
(e.g., `ReadPorts_Int`, `ReadPorts_Float`) would support parameterized RTL
generation and automated consistency checks.

**C++ Validation:** No port concept in gem5 — reads and writes are direct
array accesses. Per-class port naming is a hardware-only concern.

**Validated:** Partially. The generic `ReadPorts[class]`/`WritePorts[class]`
entries exist but lack per-class naming for RTL parameterization.

**Change:** Added per-class instance names (`ReadPorts_Int`, `ReadPorts_Float`,
etc.) to the `ReadPorts[class]` and `WritePorts[class]` entries in the Design
Parameters table (Section 7).

#### PRF-R8-M5 (MINOR): Duplicate read port sharing not parameterized

**Issue:** (DS-5, GLM-S3) Section 6.1 describes duplicate read port sharing
but does not parameterize it. Some implementations may prefer the simpler
always-separate-ports model.

**C++ Validation:** No port concept in gem5 — reads are direct array accesses.
Duplicate read port sharing is a hardware-only optimization.

**Validated:** Yes. Parameterizing the choice allows implementations to
select the simpler model when desired.

**Change:** Added `RF_DEDUP_READS` parameter (`TRUE` default or `FALSE`) to
the Design Parameters table (Section 7), with description of behavior for
each value.

#### PRF-R8-M6 (MINOR): Multi-beat write restart SRAM corruption not explicitly stated

**Issue:** (DS-6, GLM-S4) Section 3.6 mentions that a read of a
partially-written register returns corrupted data, but does not explicitly
state that the SRAM data itself is corrupted (mix of old and new beats)
until the restart completes.

**C++ Validation:** No multi-beat concept in gem5 — wide register writes are
atomic via `memcpy`. The SRAM corruption is a hardware-only concern.

**Validated:** Partially. The spec mentions corrupted read data but does not
explicitly characterize the SRAM state.

**Change:** Added "SRAM data corruption after mid-transfer abort" paragraph
in Section 3.6, explicitly stating that the SRAM data is corrupted (mix of
old and new beats), that corruption persists until restart completes, and
that the Scoreboard not-ready bit prevents reads of the corrupted data.

#### PRF-R8-M7 (MINOR): Byte-enable wire overhead threshold for MaxDataWidth > 512b

**Issue:** (DS-7) Section 3.3 discusses byte-enable wire overhead and
recommends the uniform-width approach for "interface simplicity" but does not
provide a concrete threshold for when to switch to per-slot or class-indexed
byte-enable width.

**C++ Validation:** No byte-enable concept in gem5 — all writes are full-
register. The wire overhead threshold is a hardware-only concern.

**Validated:** Yes. A concrete threshold helps implementers decide.

**Change:** Added guidance in Section 3.3: for `MaxDataWidth > 512b`,
implementers should consider (1) per-slot `write_data_width` signal or
(2) class-indexed byte-enable width to reduce wire overhead.

#### PRF-R8-M8 (MINOR): Per-class backpressure threshold guidance missing

**Issue:** (DS-8) Section 3.1 recommends single-bit `rf_read_ready` as
default but does not provide guidance on when to switch to per-class
backpressure.

**C++ Validation:** No backpressure concept in gem5 — reads are synchronous
function calls. The threshold is a hardware-only design choice.

**Validated:** Yes. A concrete threshold helps implementers decide.

**Change:** Added "When to use per-class backpressure" paragraph in Section
3.1, recommending per-class `rf_read_ready[c]` when the ratio of maximum to
minimum per-class read port utilization exceeds approximately 3:1.

#### PRF-R8-M9 (MINOR): VecElem PhysRegIdWidth for variable-length vectors

**Issue:** (DS-9) Section 2.2 notes that `elemsPerVec` must be set to the
maximum for variable-length vectors, but does not discuss the impact on
`PhysRegIdWidth` — the `phys_reg_index` field width is determined by the
physical register count, not the logical count.

**C++ Validation:** The VecElem sizing formula at `regfile.cc:62-65` uses
`elemsPerVec` from the architectural register counts. For variable-length
ISAs, the maximum `elemsPerVec` determines the physical count, which affects
the index width. The C++ code does not constrain the index width — it uses
`unsigned` for all indices.

**Validated:** Yes. The impact on `PhysRegIdWidth` should be noted for
hardware implementers sizing the VecElem sub-file.

**Change:** Added "Impact on `PhysRegIdWidth`" paragraph in Section 2.2,
noting that for variable-length vectors, the `phys_reg_index` width for
VecElem is determined by the maximum `elemsPerVec`, with an SVE example.

### Round 9 Review Issues (DS / GLM / Kimi)

#### PRF-R9-M1 (MINOR): BIST sub-file select mechanism not specified

**Issue:** (Kimi gap #2) BIST interface signals are defined in Section 9.3
but the mechanism for selecting which sub-file (and which byte-slice sub-SRAM
in `MULTI_BEAT` mode) is under test is not specified. A `bist_subfile_select`
signal would complete the interface.

**C++ Validation:** No BIST concept in gem5. BIST sub-file selection is a
hardware-only concern.

**Validated:** Yes. The BIST interface is incomplete without a sub-file
select signal.

**Change:** Added `bist_subfile_select` signal to the BIST interface table
in Section 9.3, with width `ceil(log2(NumRegClasses_renameable + 1))` and
description covering both register class selection and byte-slice sub-SRAM
selection in `MULTI_BEAT` mode. Updated the BIST mode description paragraph
to reference `bist_subfile_select` instead of describing implicit
multiplexing by the MBIST controller.

#### PRF-R9-M2 (MINOR): Power-of-2 depth rounding impact on PhysRegIdWidth not reflected in Section 7

**Issue:** (Kimi gap #3) Section 6.3.5 notes that SRAM compilers may require
power-of-2 depth, and that this affects the `PhysRegIdWidth` calculation —
`phys_reg_index` width is determined by the rounded-up depth, not the logical
count. However, the `PhysRegIdWidth` formula in Section 7 does not account
for this rounding.

**C++ Validation:** The C++ code uses `unsigned` for all indices with no
width constraint — the PhysRegId index width is a hardware-only concern.
The C++ constructor at `regfile.cc:85-140` assigns flat indices
sequentially without power-of-2 alignment.

**Validated:** Yes. The PhysRegIdWidth formula should note the rounding
impact for hardware implementations using SRAM compilers with power-of-2
depth requirements.

**Change:** Added a note to the `PhysRegIdWidth` entry in the Design
Parameters table (Section 7): if SRAM depth is rounded up to a power of 2,
`phys_reg_index` width is determined by `log2(ceil_pow2(MaxPhysRegsPerClass))`,
which may increase `PhysRegIdWidth` by 1 bit for classes where
`NumPhysRegs[class]` is not a power of 2.

#### PRF-R9-M3 (MINOR): `rf_wide_locked` optional signal not in interface table

**Issue:** (Kimi gap #4) Section 4.5 mentions an optional
`rf_wide_locked[NumRegClasses_renameable]` status signal but does not
include it in any interface table. While optional, formalizing it in an
interface table would improve consistency.

**C++ Validation:** No port locking concept in gem5 — reads are direct
array accesses. The lock status signal is a hardware-only concern.

**Validated:** Yes. The signal should be formally defined in an interface
table for completeness.

**Change:** Added Section 3.8 (Optional Status Signals) with a formal
signal table defining `rf_wide_locked[NumRegClasses_renameable]`. Updated
the Section 4.5 optional lock status output paragraph to cross-reference
Section 3.8.

#### PRF-R9-M4 (MINOR): Bypass logic split across sections without forward reference

**Issue:** (GLM MIN-2) Bypass behavior is described in Section 4.4
(functional) and Section 6.4.1 (structural). A forward reference from
Section 4.4 to Section 6.4.1 for structural details would reduce the need
to read both sections in full.

**C++ Validation:** No bypass concept in gem5 — same-cycle write-then-read
happens naturally in software. The split is a spec organization concern.

**Validated:** Yes. A forward reference improves navigation.

**Change:** Added a forward reference paragraph at the beginning of
Section 4.4, noting that this section specifies functional behavior while
Section 6.4.1 specifies structural details (comparator array, priority MUX,
wiring area). Also expanded the wide register bypass limitation paragraph
to reference Section 6.4.1 for comparator details.

#### PRF-R9-M5 (MINOR): Section 2.3 organization — no subsection headings

**Issue:** (GLM MIN-1) Section 2.3 covers mode selection, byte ordering,
`getWritableReg()` HW equivalent, and the method × class matrix. At ~170
lines, it is the longest section and could benefit from being split into
titled subsections.

**C++ Validation:** Not a C++ validation concern — this is a spec
organization improvement.

**Validated:** Yes. Subsection headings improve navigation for this long
section.

**Change:** Added subsection headings to Section 2.3:
2.3.1 (Wide Register Access Modes), 2.3.2 (Mode Selection Decision Table),
2.3.3 (Byte Ordering and Multi-Beat Transfer Index), 2.3.4 (Hardware
Equivalent of `getWritableReg()`), 2.3.5 (Method × Register Class Behavior
Matrix).

#### PRF-R9-M6 (MINOR): Top-level spec synchronization notes scattered

**Issue:** (DS M3, Kimi editorial) Multiple "top-level spec missing signal"
and "top-level spec parameter inconsistency" notes are scattered throughout
Section 3. These could be consolidated into a single subsection for easier
maintenance.

**C++ Validation:** Not a C++ validation concern — this is a spec
organization improvement.

**Validated:** Yes. Consolidated notes are easier to maintain and track.

**Change:** Replaced the scattered "Top-level spec signal consistency note"
and "Top-level spec parameter consistency note" paragraphs at the start of
Section 3 with a consolidated Section 3.0 (Top-Level Spec Synchronization
Notes) that groups all top-level spec inconsistencies in one place:
missing signals, parameter range mismatch, and missing parameters. Added
`CSR_READ_LATENCY`, `RF_BACKPRESSURE_MODE`, and `RF_DEDUP_READS` to the
missing parameters list (they were not in the original scattered notes).
