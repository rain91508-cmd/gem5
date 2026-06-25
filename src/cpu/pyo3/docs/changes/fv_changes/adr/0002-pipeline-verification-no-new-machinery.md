# ADR-0002: Pipeline Verification — No New Machinery Needed

**Date:** 2026-06-24
**Status:** Accepted

## Context

The gaps report identified "pipeline stage verification" (Gap 5) as a missing feature. The concern was: when RTL implements a pipeline with extra registers not present in the CL model, how does the formal prover handle the mismatch?

The RTL-designer skill describes pipeline derivation from CL models (Step 4f): CL `@update_ff` boundaries create natural pipeline registers, multi-cycle operations map to pipeline stages, and method calls map to inter-stage handshakes. The RTL may add pipeline registers (for timing closure, skid buffers, etc.) that have no CL counterpart.

## Decision

**No new pipeline verification machinery is needed.** The existing `prove_with_config()` already handles this correctly through its `common_keys` intersection:

```python
common_keys = (set(cl_next_state.keys()) & set(rtl_next_state.keys())
               & set(shared_state.keys()))
next_diff = Or(*[cl_next_state[k] != rtl_next_state[k] for k in common_keys])
```

Extra RTL pipeline registers are automatically excluded from the equivalence check because:
1. They are not in `shared_state` (the FVConfig only maps shared fields)
2. They are not in `cl_next_state` (the CL translator doesn't produce them)
3. Therefore they are not in `common_keys`

The proof only compares fields that both models produce. Pipeline registers are implementation details.

### Requirements (not new code, just configuration)

1. **FVConfig must correctly map shared state fields**: Only fields that exist in both CL and RTL should appear in `state_mappings`. Pipeline-only registers should be listed in `extra_rtl_state` for documentation but are not used in the proof.

2. **CL model must capture correct cycle timing**: The CL model is the golden reference for when state changes occur. The RTL must produce the same state values at the same cycles. Pipeline registers may add latency internally, but the externally visible state must match CL timing.

3. **`find_extra_rtl_state()` is sufficient for identification**: The existing function in `schema.py` already identifies RTL state not present in CL. This can be used to validate that the FVConfig's `extra_rtl_state` list is complete.

### What This Means for Pipeline Designs

- A 3-stage pipeline RTL with CL that has 1-cycle latency: the CL model's `@update_ff` captures the 1-cycle delay. The RTL's internal stage1/stage2 registers are extra state — excluded from the proof. Only the final output register (which matches CL's state) is compared.
- A pipelined design where CL already has per-stage state (e.g., `s.stage1_result`, `s.stage2_result`): these are shared state fields, mapped in FVConfig, and included in the proof normally.
- Skid buffers, forwarding registers, stall/flush tracking registers: all extra RTL state, excluded from the proof.

## Consequences

- **Positive**: Zero new code needed. The existing prover already handles this correctly.
- **Positive**: The approach is sound — we only compare what both models agree on, and pipeline registers are by definition RTL-only.
- **Positive**: The CL model remains the single source of truth for timing. If the RTL pipeline adds latency beyond what CL models, the proof will catch it (the shared state will diverge).
- **Negative**: The proof does not verify that pipeline registers themselves are correct (e.g., that a skid buffer correctly holds data during stall). This is acceptable because pipeline registers are simple (they just latch data) and their correctness is verified by the fact that the shared state matches — if a pipeline register corrupted data, the shared output state would diverge.
- **Negative**: If the CL model does NOT capture correct cycle timing (e.g., it produces output 1 cycle early), the proof will pass but the RTL will have wrong timing relative to the spec. This is a CL modeling issue, not a verification issue — the CL model must be correct first.

### Exception: Redundant RTL Flags (ADR-0008)

The "no new machinery" decision covers **pipeline registers** (informationally equivalent to CL state, just delayed) but does NOT cover **redundant flags** — RTL state that is a *function* of shared state (e.g., `s.valid_dirty == any(entries[i].valid)`). Redundant flags are excluded by `common_keys` (they have no CL counterpart), so their correctness is never checked by the base proof.

If a redundant flag drifts from its defining function (e.g., `valid_dirty` is `False` but some `entries[i].valid` is `True`), the base proof still passes — the flag is invisible to `common_keys`.

To close this gap, FVConfig supports a `redundant_state_invariants` field (ADR-0008) that declares the flag's defining function and verifies it as a proof GOAL (negated). This is a narrow exception to "no new machinery" — it adds a declarative config field, not new prover architecture. See ADR-0008 for the design.
