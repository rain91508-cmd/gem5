# ADR 0011: Store-to-fetch coherence for self-modifying code (SMC)

**Status: Accepted (2026-08-13)** — **superseded in part by ADR-0052 D10 (2026-10-14).**

Items **1** (invalidate the fetch buffers on any committed store) and **3** (wire the I-Cache flush
interface from commit to fetch) are **WITHDRAWN** — ruled over-specification and, for item 3, never live: in
the configuration that runs the suite the bare-metal testbench answers `icache_req` from live memory and
leaves the flush port unwired, so the only effect of a retired store was to destroy the prefetch buffer's
entries along with their fetch-target identities, which is what breaks the PDB↔FTQ 1:1 model.

Item **2** stands and is what the model implements: `fence.i` is the coherence event. It reaches the front
end as serialize-after → `SquashAfterPending` → a commit squash, and that squash clears the assemble stages,
empties the prefetch chain (outstanding entries become `Discarded`: their responses free them and deliver
nothing) and re-arms the request cursor, while BAC's `_squash` drops every fetch target of the thread. The
Ziccid *eventuality* — a store visible to fetch with no `fence.i` — is satisfied by ADR-0052 D8: every fetch
target re-requests its bytes against live memory, so a spin that re-executes a modified address reads it
fresh. Evidence for both: `rv64uziccid-p-ziccid` and `rv64ui-p-fence_i` PASS with the per-store flush
entirely removed, and `fence_i`'s commit trace retires the modified instructions with the values only fresh
bytes produce (`a3=444`, then `a3=777`).

The original text is preserved below.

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
