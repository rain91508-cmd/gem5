# ADR 0011: Store-to-fetch coherence for self-modifying code (SMC)

**Status: Accepted (2026-08-13)**

**Context:** `rv64uziccid-p-ziccid` (a self-modifying-code eventuality test, not a
CSR read) stores a new instruction into its own code and spins waiting for fetch
to observe it. The OoO model has no store-to-fetch coherence: the per-thread
fetch buffer is invalidated only on mispredict/trap squash (`bacResteer`), never
on a committed store or `fence.i` (which executes as a NOP in FUPool). Fetch
serves the stale instruction forever → infinite loop → TIMEOUT. The test is a
memory-coherence property the model does not model.

**Decision:** Implement store-to-fetch coherence so self-modifying code
terminates:
1. Invalidate the per-thread fetch buffer line on any committed store to that
   line (conservative: any store → invalidate all fetch/merge buffers).
2. Make `fence.i` a full fetch-barrier (invalidate all fetch/merge buffers) —
   it is the RISC-V instruction-fence for exactly this purpose.
3. Wire the icache-flush interface from commit/LSQ to fetch (`ICache_Block_Spec`
   §3.8 flush interface, currently unused).

**Why (rationale):** SMC is architecturally visible and the ziccid test is part
of the official riscv-tests suite; deferring leaves a permanently-hanging test
and a model divergence from every real RISC-V core (which must observe stores
to fetch per the eventuality semantics). `fence.i` already exists in the model
as a NOP — giving it its architectural meaning is the smallest correct step.

**Consequences / trade-offs:**
- Touches the redirect/fetch-invalidate critical path — regression risk on the
  full `rv64ui-p-*` suite.
- Conservative "any store → invalidate all" is not optimal for performance but
  is correct for the model's purposes; refinement to line-granularity is a later
  optimization, not a correctness requirement.
- The analyzer recommended DEFER; this ADR records the user's decision to
  implement (grill gate, 2026-08-13).

**Alternative considered (rejected):** Defer/exclude the test as "SMC coherence
out of scope" — rejected by user in favor of implementing.
