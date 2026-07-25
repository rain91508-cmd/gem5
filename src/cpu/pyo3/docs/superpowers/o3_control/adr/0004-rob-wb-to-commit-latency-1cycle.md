# ADR 0004: ROB WB→Commit Eligibility Latency = 1 Cycle (Pure Pending-Process Pattern)

## Status: Accepted

The gem5 *block* spec for the ROB specifies a two-phase SRAM schedule (Section 4.1) where WB updates applied in the first half-cycle are visible to Commit reads in the second half-cycle of the **same cycle** — a 0-cycle WB→commit eligibility latency. This requires SRAM port-time-multiplexing (write port 2 in first half-cycle, read port 1 in second half-cycle).

The CL implementation uses the **Pure Pending-Process Pattern** (per CONTEXT.md "State Update Patterns"): `@update_ff` directly applies pending WB operations to `state_*`. WB updates applied in cycle N's `@update_ff` are visible to Commit reads only in cycle N+1. This is a 1-cycle WB→commit eligibility latency.

CONTEXT.md "Key Design Decisions" already records: *"WB → commit eligibility latency: 1 cycle (not 0-cycle same-cycle as ROB spec Section 4.1 suggests). The ROB applies WB updates in `@update_ff`, so `can_commit` is visible to Commit reads in the next cycle. This matches Commit_Block_Spec 4.2 '1 cycle default' and is a conscious simplification from two-phase SRAM timing."*

However, the ROB spec §4.1 still advertises 0-cycle (two-phase SRAM), creating a spec-vs-impl contradiction.

## Considered Options

- **Option A — Align spec to 1-cycle (adopted).** Update ROB spec §4.1 to document the 1-cycle WB→commit latency as the chosen CL model (Pure Pending-Process Pattern). Matches the impl and Commit spec §4.2 "1 cycle default." Document the deviation from the gem5 block spec's two-phase SRAM as a conscious simplification.
- **Option B — Fix impl to 0-cycle (rejected).** Update the impl to use a two-phase SRAM schedule (WB writes in first half-cycle, Commit reads in second half-cycle). More complex RTL; requires SRAM port-time-multiplexing. Matches the original gem5 block spec design. Rejected because the Pure Pending-Process Pattern is the established CL convention and the 1-cycle latency is functionally correct (just 1 cycle slower).
- **Option C — Parameterize (rejected).** Make it a boolean parameter `CombinationalWbToCommit` (default false for 1-cycle; true for 0-cycle two-phase). Most flexible but adds spec complexity for a tradeoff that is not currently exercised.

## Decision

Adopt **Option A (align spec to 1-cycle).**

- ROB spec §4.1 documents the 1-cycle WB→commit latency as the chosen CL model.
- The deviation from the gem5 block spec's two-phase SRAM is documented as a conscious simplification matching the Pure Pending-Process Pattern.
- Commit spec §4.2 already says "1 cycle default" — no change needed there.

## Consequences

### Positive
- Spec and impl agree — no contradiction.
- Matches the established CL convention (Pure Pending-Process Pattern used by all CL blocks per CONTEXT.md).
- Simpler RTL (no SRAM port-time-multiplexing required).
- Matches Commit spec §4.2 as written.

### Negative
- 1-cycle slower WB→commit eligibility vs the two-phase SRAM optimization. For a typical O3 pipeline this is a minor throughput impact (WB results are rarely committed the same cycle they are written back; the commit head is usually older).
- Diverges from the gem5 block spec's two-phase SRAM design — implementers cross-reading the gem5 block spec must be aware of this.

### Risks
- None significant. The 1-cycle latency is functionally correct and matches the existing impl. The throughput impact is negligible for typical workloads.

### Spec Changes Required
- **ROB §4.1**: Replace the 0-cycle two-phase SRAM claim with: "WB→commit eligibility latency is 1 cycle (Pure Pending-Process Pattern: WB updates applied in `@update_ff` are visible to Commit reads in the next cycle). This is a conscious simplification from the gem5 block spec's two-phase SRAM (0-cycle) design; see CONTEXT.md 'State Update Patterns'."
- **ROB §4.2**: Update the two-phase schedule description to reflect the 1-cycle latency (the half-cycle write/read split is no longer same-cycle; it is across the cycle boundary).
- **Commit §4.2**: No change (already says "1 cycle default").
