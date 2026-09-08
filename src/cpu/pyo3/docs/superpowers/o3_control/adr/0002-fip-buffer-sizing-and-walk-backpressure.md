# ADR 0002: FIP Buffer Sizing and Walk Back-pressure (Small FIFO + `cmt_fip_full`)

## Status: Accepted

The `freeingInProgress` (FIP) buffer in Commit holds physical registers awaiting return to the FreeList during squash recovery. Two design dimensions were unresolved across the CL specs:

1. **FIFO sizing**: Commit spec §2.3 specified `ROBSize × MaxDestRegs` (worst-case full-ROB walk, ~4.5 KB per thread for ROBSize=128). The gem5 reference §2.12 recommends a smaller streaming-drain FIFO with back-pressure (`2 × SquashWidth × MaxDestRegs`, ~288 bits) as the area-efficient default.
2. **Walk back-pressure**: ROB spec §1.4 stated "Rename must accept every beat" (no back-pressure). Rename spec §1.8 consumed `cmt_fip_full` (implying back-pressure). These were contradictory.
3. **FIP drain priority**: FreeList spec + gem5 ref + impl use strict priority (commit-time frees first, FIP drain fills leftover). Commit spec §3.10 mandated reserving `MaxDestRegs` slots for FIP. CONTEXT.md item 11 confirmed impl follows strict priority.

## Considered Options

- **Option A — Large FIFO, no back-pressure (rejected).** Size FIP FIFO to `ROBSize × MaxDestRegs`. ROB walk FSM is simplest (autonomous advance, deterministic latency). `cmt_fip_full` defined as defensive signal but never fires during walk. Matches ROB agent recommendation + gem5 block spec §2.8.1. Larger SRAM (~4.5 KB per thread).
- **Option B — Small FIFO + `cmt_fip_full` back-pressure (adopted).** Size FIP FIFO to `2 × SquashWidth × MaxDestRegs`. Add `cmt_fip_full` to Commit §1.5; ROB walk stalls when full. Matches Rename agent + gem5 ref §2.12 streaming-drain recommendation. Smaller SRAM, slightly more complex walk FSM (must hold `walk_ptr` and `rob_squash_walk_valid[]` stable across the stall cycle).
- **Option C — Large FIFO + `cmt_fip_full` defensive (rejected).** Size FIFO to `ROBSize × MaxDestRegs` AND define `cmt_fip_full` as a defensive signal for non-walk FIP writes. Combines both — slightly more wiring but most defensive. Rejected as over-engineered.

## Decision

Adopt **Option B (small FIFO + `cmt_fip_full` back-pressure)** + **strict priority FIP drain policy**.

- FIP buffer sized to `2 × SquashWidth × MaxDestRegs` (streaming-drain with back-pressure).
- `cmt_fip_full` (Commit → Rename) asserted when FIP FIFO cannot accept new entries; ROB walk stalls.
- ROB §1.4 "must accept every beat" qualified with "unless `cmt_fip_full` is asserted."
- FIP drain uses strict priority (commit-time frees first, FIP drain fills leftover). No `MaxDestRegs` reservation. FIP cannot starve because commit is bounded by `commitWidth × MaxDestRegs`/cycle.

## Consequences

### Positive
- Smaller SRAM (~16× reduction vs Option A for typical parameters).
- Matches gem5 ref §2.12 streaming-drain recommendation.
- Strict priority matches gem5 + FreeList spec + current impl.
- Forward-progress for FIP drain is guaranteed by bounded commit bandwidth (no complex reservation logic).

### Negative
- ROB walk FSM must support stall (hold `walk_ptr` and `rob_squash_walk_valid[]` stable across the stall cycle). Slightly more complex than Option A.
- Walk latency becomes variable (`ceil(num_squashed / SquashWidth)` + stall cycles). The deterministic latency assumption in ROB §4.1 must be qualified.
- Strict priority means FIP drain can be delayed under sustained commit pressure (but cannot starve).

### Risks
- The walk-stall FSM must correctly handle the abort-on-superseding-squash case while stalled (a new squash arriving during a stall must restart the walk at the new boundary).
  - **Addendum (2026-09-08, plan-set §Problem M-C):** the *re-emission premise* behind this risk — that restarting the walk at the new boundary re-produces the beats of the abandoned walk — is **falsified by ROB revision 6i**, which marks each walked entry `reclaimed=True` at beat **production** (free-once across ranges). A restarted walk therefore never re-emits entries already handed to FIP, so the FIP buffer must be **carried across the superseding squash, not cleared**: clearing at that point discards not-yet-drained entries and strands their `newPhysReg`s (Int free-list depletion → `rv64ua-v-lrsc` timeout). Sizing and `cmt_fip_full` backpressure are unaffected by the carry (Option B still suffices: the walk stalls before the next beat can overflow, so ring depth `2 × SquashWidth × MaxDestRegs` is unchanged); what changes is that the buffer now also survives squash re-initiation, which is exactly the streaming-drain behaviour ADR 0002 assumed. See [FreeList spec §6.4](../../../block_spec_cl/FreeList_Block_Spec.md) and [Commit spec §3.10](../../../block_spec_cl/Commit_Block_Spec.md).
- `cmt_fip_full` routing must reach both the ROB walk controller and the Rename walk consumer (or the Rename consumer relays it to the ROB). Routing decision TBD at RTL.

### Spec Changes Required
- **Commit §2.3**: Update `fip_fifo` depth from `ROBSize × MaxDestRegs` to `2 × SquashWidth × MaxDestRegs`.
- **Commit §1.5**: Add `cmt_fip_full` output row (Commit → Rename).
- **Commit §3.10**: Remove the imperative `MaxDestRegs` reservation (downgrade to advisory); state strict priority.
- **ROB §1.4**: Qualify "must accept every beat" with "unless `cmt_fip_full` is asserted."
- **ROB §4.1**: Qualify the deterministic walk latency with "+ stall cycles when `cmt_fip_full` asserted."
- **Rename §1.8**: Confirm `cmt_fip_full` consumption (already correct).
- **FreeList §8 constraint 8**: Update to reference the streaming-drain-with-back-pressure model as the recommended default; note strict priority.

### Resolved CONTEXT.md Gaps
- Item 11 (FIP min reservation): Resolved — strict priority adopted, no reservation needed.
