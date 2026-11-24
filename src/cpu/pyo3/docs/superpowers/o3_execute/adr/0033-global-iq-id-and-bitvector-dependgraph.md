# ADR 0033: Global IQ ID, Per-Entry Consumer Mask, and Counter-Based Wakeup

**Status:** Draft (all open questions resolved through grill session)
**Date:** 2026-07-17
**Author:** Grill session with Kimi
**Scope:** O3 Execute - IQ dependency tracking and cross-cluster wakeup
**Supersedes:**
- **ADR 0028 §3** (IQ entry lifecycle: "allocate at dispatch, deallocate at issue"). This ADR changes the lifecycle to "allocate at dispatch, deallocate at `fu_real_complete` (FU/LSQ → IQ)" so the producer's IQ entry survives until its `consumer_mask` is read for wakeup broadcast. Capacity cost is compensated by sizing the IQ appropriately.
- **ADR 0020** ("LSQ-owns-re-execution" — "once first-issue happens, the IQ releases the instList entry"). The release-at-first-issue rule is **narrowed to STA/STD only** (store-address / store-data uops with no phys-reg dest; they bypass WriteBack per ADR 0030). For all other instructions — including LDA (load address calc uop that produces a phys reg) — the IQ entry survives until `fu_real_complete` (fired by FU/LSQ — see §10) so its `consumer_mask` can be read for wakeup broadcast. ADR 0020's broader claim ("IQ releases the entry after first-issue") is superseded for everything except STA/STD.

## Problem

The per-cluster `dependGraph` is indexed by physical register flat index (`state_depend_graph[phys_reg_flat_index]`), stored as a Python list of consumer IQ entry indices. This design has two problems:

### 1. Not synthesizable (CL→RTL gap)

The `dependGraph` entries are `list[int]` — variable-length Python lists. Hardware cannot implement unbounded dynamic allocation. This CL model is intended for HW implementation, and the variable-length-list data structure cannot be introduced through RTL conversion; it must be properly modeled in CL with fixed-width, bounded storage.

### 2. Wrong indexing dimension

Physical registers live much longer than IQ entries (256+ registers vs. 64 IQ entries). Indexing dependGraph by physical register allocates `256 × unbounded_list` storage — far larger than necessary. The natural key for "who are this producer's consumers?" is the **producer's IQ entry**, not the phys reg.

## Proposed Design

### 1. Global IQ Entry ID

Each IQ entry across all clusters gets a unique global ID, encoded contiguously:

```
Cluster      Local Size    Global ID Range
---------    ----------    ---------------
Int          24            0..23
Mem          12            24..35
Branch       8             36..43
Float        12            44..55
Vector       8             56..63
```

Total: 64 global IQ entries. Global ID = `cluster_base + local_index`.

Global IDs are recycled: when an entry is deallocated (at `fu_real_complete`, after wakeup broadcast — see §10), its local index is freed. A new instruction dispatched to the same local index gets the same global ID. The producer's `consumer_mask` (see §3) is cleared at deallocation time, so no stale references exist.

### 2. Scoreboard Tracks Producer IQ Entry

The centralized ScoreboardCL currently tracks per-register readiness as a boolean. The new design extends each entry to a struct:

```
{ready: bool, producer_id: int}
```

- `ready=True`: register value is available; no producer needed
- `ready=False`: register is busy; `producer_id` identifies which global IQ entry will produce the value

**Read path (Dispatch → Scoreboard):**

```
get_producer(flat_index) -> (ready: bool, producer_id: int)   # CalleeIfcCL, combinational
```

Returns the `(ready, producer_id)` tuple. The `ready` bit is computed combinationally from `state_reg_scoreboard[flat]` with the same `sq_bypass`/`unset_bypass`/`pending_wb_set`/`pending_set_producer` bypass logic used by `query_req` (so a same-cycle `set_producer`/`setReg` is visible). Dispatch uses `ready` as the **guard** for `producer_id`:

- `ready=True` → skip `iq_set_dependency` (register is ready, no producer to wait for; the value is in PhysRegFile or will be bypassed via §10's `bypass_query`)
- `ready=False` → `producer_id` is meaningful (0..63, all valid; no sentinel collision — see "Sentinel rationale" below)

**Sentinel rationale (2026-07-19 grill session):** Global IQ ID 0 IS a valid producer (Int cluster, local_idx=0, base=0). Treating `producer_id == 0` as a "no producer" sentinel (the original code's approach in `dispatch_cl.py:684`) collides with this valid producer. Using `ready` as the guard eliminates the collision: any `producer_id` value 0..63 is valid when `ready=False`. The `state_producer_id` array is still initialized to 0 (cheap default), but Dispatch never consults `producer_id` when `ready=True`, so the initial 0 is never read as a "valid producer with global_id=0" — by the time Dispatch reads it, either `set_producer` has overwritten it with the actual producer's global_id (or 0 if the producer genuinely is IntIQ slot 0), or `ready=True` masks the stale value.

**Write path:**

- **Rename** (unsetReg): marks `ready=False`; does NOT set `producer_id`
- **Dispatch** (setProducer): after IQ allocation returns the local index, Dispatch computes the global ID and writes `producer_id` to the Scoreboard via a new `pending_set_producer` buffer. Goes through the same pending-buffer mechanism as unset/set — no conflict with Rename or WriteBack.
- **WriteBack** (setReg): marks `ready=True`; clears `producer_id`

**IQ allocation return value (G5 pattern, mirrors LSQ `insert_load`/`insert_store`):**

The current `iq_dispatch` CalleeIfcCL on per-cluster IQs is fire-and-forget (no return value — `int_iq_cl.py:124-143` just appends to `pending_inserts`). This must change. Because Dispatch may route multiple instructions to the **same** cluster in one cycle (rename_width=8, all could route to IntIQ), and each instruction needs a **distinct** `local_index`, the per-cluster `iq_dispatch` is changed from single-request to **batched**:

```
iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]   # CalleeIfcCL, returns local indices
```

A single CalleeIfcCL call per cluster per cycle. Dispatch groups its dispatch-width instructions by target cluster, then issues one batched call per non-empty cluster. The IQ parent passes each cluster's `iq_dispatch.method` (and `iq_dispatch.rdy`) as plain Python callables (G5 cross-hierarchy method passing) so Dispatch can call them directly and capture the returned index list without sibling-reference violations.

**Combinational allocation within the batch:** The method body scans `state_entries` for free slots in index order, returning up to `len(reqs)` distinct local indices. No state mutation in the method body — the entries are marked `valid=True` and initialized in `@update_ff`. The returned indices are stored in `pending_inserts` paired with their reqs; `@update_ff` consumes them in order. This mirrors the LSQ `insert_load`/`insert_store` G5 pattern (`lsq_parent_cl.py:282-351`) — combinational read of `state_lq_alloc[tid]`, return the idx, commit increment in `@update_ff` — extended to a batch.

**`rdy()` semantics:** `iq_dispatch.rdy()` returns True iff the cluster has at least `len(reqs)` free slots (counting both currently-valid entries AND `pending_inserts` not yet committed by `@update_ff`). If False, Dispatch FSM enters Blocked state for the affected thread(s) and retries next cycle with the same batch.

**Per-instruction global ID computation:** For each returned `local_index`, Dispatch computes `my_global_id = cluster_base + local_index` in the same `@update_once` and proceeds to §5 step 2 (producer dedup) and step 5 (setProducer on each dest).

**Amendment (U-167, RULED 2026-11-22) — dispatch is per-uop.** The batching ruled above is narrowed as follows, the original text standing as the history. Decode splits an instruction into uops, and dispatch treats each uop exactly like a single-uop instruction: a uop takes one dispatch port and one slot in its target cluster. The batch a cluster receives in a cycle is the set of uops actually sent that cycle, in program order, sized by the two limits — the total number of uops that may be dispatched in the cycle, and the target cluster's free slots counting pending inserts. All-or-nothing applies to that sent set only: an instruction's uops need not travel together, and a cycle's whole group need not stand or fall together. An instruction may therefore be partially dispatched — its earlier uops resident in the queue and issuable while its remaining uops are still held at dispatch and follow in later cycles — and the ready check is evaluated against the sent set. The partial fulfillment the CL already implemented is ratified at uop granularity, and the per-instruction retry it fell back to is superseded.

### 3. Per-Producer Consumer Mask (collapsed dependGraph)

The dependGraph is **not** a separate per-cluster structure. Instead, each producer IQ entry carries a `consumer_mask: 64-bit` bit-vector directly on the entry:

```
state_entries[local_idx].consumer_mask: int  # 64-bit bit-vector
```

Bit `k` set means: "the instruction at IQ entry with global ID `k` is a consumer of this producer."

**Storage:** 64 entries × 64 bits = 4096 bits = 4 Kbits total (across all clusters). Identical to a separate dependGraph structure, but eliminates the separate structure, eliminates `local_index_of(p)` ambiguity, and co-locates the mask with the producer's lifecycle.

**Amendment (2026-11-22) — the identifier and mask widths derive from the entry total.** The fixed counts and widths in the original design above are that configuration's evaluation, not the definition. The global identifier width is the index width of the sum of the five cluster entry counts, and each dependency mask carries one bit for every entry in that same sum. With the current cluster sizes the sum is seventy-two, so the identifier width evaluates to seven bits and the masks evaluate to seventy-two bits. If a cluster size changes, the sum changes and both widths are re-derived from it; there is no separate fixed-size entry space.

Dispatch directly updates the producer's `consumer_mask` (intra-cluster if same cluster, else routed via IQ parent). FU/LSQ fires `fu_real_complete` (see §10); the producing cluster reads the `consumer_mask` field from the producer's IQ entry and broadcasts the wakeup via the internal `_wb_wakeup` call.

### 4. Counter-Based Wakeup (no per-source-slot tracking)

Each consumer IQ entry stores a `pending_src_count` counter sized as `ceil(log2(MaxSrcRegs+1))` bits — wide enough to hold any value in `[0, MaxSrcRegs]` without truncation. For the current config (`MaxSrcRegs=4`), this is 3 bits (max value 7, holds 0..4):

```
state_entries[local_idx].pending_src_count: int  # 0..MaxSrcRegs, ceil(log2(MaxSrcRegs+1)) bits
```

- Initialized at Dispatch time to the number of **distinct producers** the consumer depends on (see §5 for dedup)
- On each producer's `fu_real_complete` (fired by FU/LSQ — see §10), the producer's `consumer_mask` is broadcast; each consumer with its bit set decrements `pending_src_count` by 1
- When `pending_src_count` reaches 0, all dependencies satisfied → entry is ready → enqueue to ready queue

This eliminates the need to track which source slot is satisfied by which producer. The dependGraph only records the membership relation "C is a consumer of P"; the counter handles multiplicity.

**Note on counter width:** A prior revision of this ADR specified a 2-bit counter (max 3), which would silently truncate when `MaxSrcRegs=4` distinct producers exist — risking speculative issue with an unready source. The width is now derived from `MaxSrcRegs` to guarantee no truncation.

### 5. Dispatch Insert (with producer deduplication)

`insert(inst, src_ready[])` buffers into `pending_inserts`, committed in `@update_ff`:

1. **Allocate IQ entry** → obtain `local_index` → compute `my_global_id = cluster_base + local_index`
2. **Compute distinct producers** for this consumer:
   ```
   distinct_producers = set()
   for src_slot, src_reg in enumerate(src_regs):
       if not src_ready_at_dispatch[src_slot]:
           producer_id = _resolve_producer(src_reg.flat, intra_batch_shadow)
           distinct_producers.add(producer_id)
   ```
3. **Initialize `pending_src_count`** = `len(distinct_producers)`
4. **For each producer `p` in `distinct_producers`**:
   - Set bit `my_global_id` in `p.consumer_mask`
   - This is a routed update: Dispatch routes to `p`'s cluster (via IQ parent if cross-cluster, direct if intra-cluster)
5. **For each dest reg** (after dedup across dests too):
   - `setProducer(dest_flat, my_global_id)` → buffered in Scoreboard's `pending_set_producer`
6. **Add to ready queue if `pending_src_count == 0`**

### 6. Producer Deduplication at Dispatch (correctness-critical)

An instruction with multiple source operands may have multiple sources produced by the **same producer** (e.g., producer P0 has two dest regs R0 and R1, consumer C has `src[0]=R0, src[1]=R1, src[2]=R2`).

If `pending_src_count` counts source slots (3), but the same producer P0 satisfies 2 slots, then:
- `consumer_mask[P0]` sets bit C once (idempotent)
- P0 completes → C decrements once (3 → 2)
- P1 completes → C decrements once (2 → 1)
- **C's counter never reaches 0. Deadlock.**

Therefore Dispatch MUST dedup producers across source slots before initializing `pending_src_count`. The `consumer_mask` bit for a (producer, consumer) pair is set exactly once regardless of how many source slots that producer satisfies.

### 7. Intra-Dispatch-Batch Dependency Resolution

When producer D and consumer C are dispatched in the **same cycle** (same Dispatch batch), D's `setProducer` is buffered (`@update_ff` commit) and not yet visible to C's `getProducer` within the same `@update_once`.

Dispatch maintains a per-batch shadow map to resolve this:

```
intra_batch_shadow: Dict[phys_reg_flat, global_id]
```

- Populated as each instruction is processed in program order: after D's IQ entry is allocated and `my_global_id` is computed, Dispatch records `intra_batch_shadow[D.dest_flat] = D.global_id` for each of D's dests
- `_resolve_producer(flat)` checks `intra_batch_shadow` first; if miss, falls back to `Scoreboard.getProducer(flat)`
- Cleared at end of each `@update_once` Dispatch cycle

### 8. Cross-Cycle Race Freedom

**Rename→Dispatch gap:** None. Rename is upstream of Dispatch in the O3 pipeline. Rename processes the instruction first (unsets dest regs, allocates new phys regs), then Dispatch sees it. By the time instruction C reaches Dispatch, all producers from prior cycles' Dispatch have committed their `setProducer` (via `@update_ff` of cycle N, visible to `@update_once` of cycle N+1). The only producer not yet committed is a producer in the SAME Dispatch batch, handled by the intra-batch shadow (§7).

**Dispatch→WriteBack gap:** Per cycle-N `@update_once` Dispatch commits `consumer_mask` updates and `setProducer` to pending buffers; cycle-N `@update_ff` commits to state; cycle-(N+1) `@update_once` WriteBack sees the committed state. No race window.

**Squash + stale `producer_id` on the NEW phys reg:** After squash, `setRegSquash` restores the OLD phys reg (ready=True, `producer_id` cleared per §2), but the NEW phys reg (the squashed instruction P's dest, `P.dest_flat`) is NOT explicitly cleared in the Scoreboard — its `producer_id` still points to P's (now stale) global IQ ID. The ROB returns `P.dest_flat` to the FreeList, but the Scoreboard entry is left as-is. When `P.dest_flat` is later re-allocated by Rename for a new instruction Q, `unsetReg(P.dest_flat)` sets `ready=False` but does NOT touch `producer_id` (per §2). The stale `producer_id` persists until Dispatch's `setProducer(P.dest_flat, Q.global_id)` overwrites it (1 cycle later). A consumer reading the Scoreboard during this 1-cycle window would get the wrong `producer_id`.

This is safe because Rename→Dispatch pipeline latency ensures no consumer of Q can read the Scoreboard before Q's `setProducer` is committed: a consumer C' of Q is renamed after Q (program order within a thread), arrives at Dispatch at least 1 cycle after Q's `setProducer` has been committed by `@update_ff`. By the time C' calls `getProducer(Q.dest_flat)` in Dispatch's `@update_once`, the stale value has been overwritten. This is the same argument as the general Rename→Dispatch gap above — squash does not introduce a new race, it only makes the stale window visible. No explicit Scoreboard cleanup on squash is needed.

### 9. IQ Entry Lifecycle

**Allocation (Dispatch):** IQ entry allocated, `valid=True`, `issued=False`, `consumer_mask=0`, `acked_mask=0`, `last_ack_mask=0`, `pending_src_count` initialized. `src_ready` and `all_srcs_ready` determined at insert time (same as current, with scoreboard bypass check per IQ spec §4.5).

**Issue (Select → ReadOperand):** Entry is issued to ReadOperand. Entry marked `issued=True` (new field). It does NOT participate in issue arbitration again. **Entry is NOT freed** — the local index (or global ID) is carried in the `inst` object (`inst.iq_local_id`) through the pipeline; the IQ entry survives to retain `consumer_mask` for wakeup broadcast.

**Completion (FU/LSQ fires `fu_real_complete`):** Instruction completes. FU/LSQ fires `fu_real_complete(cluster_id, iq_local_id)` to the IQ parent (see §10). The IQ parent routes to the producing cluster. The cluster reads `state_entries[iq_local_id].consumer_mask` and `acked_mask` from the producer's IQ entry.

**Wakeup broadcast:** The producing cluster broadcasts `consumer_mask & ~acked_mask` (64-bit) to all 5 cluster IQs via the internal `_wb_wakeup(wakeup_mask)` call routed through the IQ parent. Each cluster iterates its valid entries; if entry `j`'s global ID bit is set in the wakeup mask, decrement `pending_src_count`. If `pending_src_count` reaches 0, enqueue to ready queue.

Multiple producers completing in the same cycle each broadcast their own `consumer_mask & ~acked_mask`. Consumers decrement once per broadcast they appear in. No ORing across producers (each producer is a separate wakeup event).

**Deallocation:** After wakeup broadcast, the completing producer's IQ entry is deallocated (`valid=False`, `consumer_mask=0`, `acked_mask=0`, `last_ack_mask=0`). The local index is now free for reallocation.

#### Memory-Op Entry Lifecycle (STA / STD / LDA)

The general "deallocate at `fu_real_complete`" rule above assumes the instruction produces a phys reg and therefore reaches WriteBack (ADR 0030). Memory uops have three sub-cases:

- **STA (store-address uop):** computes `eff_addr` and fires it directly to LSQ via `fu_complete_lsq_store` (ADR 0030). STA has **no phys-reg dest** — it writes only to the LSQ. WriteBack is bypassed, so `fu_real_complete` never fires for STA. **STA's IQ entry is deallocated at issue** (after the issue → ReadOperand → FUPool handoff, when `consumer_mask` is provably zero). Because STA has no phys-reg dest, no consumer can ever depend on it via `consumer_mask` — the bit-vector is statically zero. Deallocating at issue is safe and avoids leaking entries.
- **STD (store-data uop):** delivers `data` to LSQ. Like STA, STD has **no phys-reg dest** and bypasses WriteBack. **STD's IQ entry is deallocated at issue** by the same reasoning.
- **LDA (load-address uop, used for loads):** computes `eff_addr`, fires it to LSQ via `fu_complete_lsq_load` (ADR 0030), AND **also** produces a phys reg (the loaded value, written via the normal `fu_complete` → WriteBack → PhysRegFile path when the LSQ's `lsq_execute_resp` arrives). LDA's `consumer_mask` may be non-zero (younger instructions depending on the loaded value). **LDA's IQ entry survives until the LSQ fires `fu_real_complete`** (the LSQ's `lsq_execute_resp` → WriteBack path is for PhysRegFile write; in parallel, the LSQ fires `fu_real_complete(cluster_id, iq_local_id)` directly to the IQ parent for deallocate + wakeup broadcast). The `LSQExecuteRespBundle` must therefore carry `iq_local_id` (and `cluster_id`) so the LSQ can fire `fu_real_complete` for LDA entries. See §10.

#### Squashed Instruction Completion (immediate `fu_real_complete` at issue)

Under pyisa ADR 0002's lazy squash, squashed instructions still issue from the IQ (as NOPs). With FU/LSQ-owned completion (§10), squashed instructions take a **fast deallocation path**: the FUPool detects `squashed=True` on the `IQIssueReq`, skips `compute()` entirely, and fires `fu_real_complete(cluster_id, iq_local_id)` **immediately at issue** (same cycle the instruction is selected and handed off to ReadOperand → FUPool), NOT after `op_latency`. This deallocate + wakeup-broadcast happens at cycle `issue` rather than `issue + op_latency`.

**`sb_setReg` is SUPPRESSED for squashed instructions.** Squashed instructions don't write their dest phys reg (the ROB's `setRegSquash` restores the OLD phys reg, per §8). Firing `sb_setReg` for a squashed instruction would erroneously mark the NEW (stale) phys reg as ready. Therefore the FUPool checks `squashed` and skips `sb_setReg` for squashed completions. (The OLD phys reg's ready state was already restored by `setRegSquash` from the Scoreboard's squash path at squash time, not from the FUPool.)

**Wakeup broadcast is NOT suppressed.** The squashed producer's `consumer_mask & ~acked_mask` is still broadcast (dependents still need their decrement). Squashed consumers (also squashed by the same squash event — squash is all-younger-in-thread) decrement their counters, eventually issue as NOPs, fire their own `fu_real_complete` immediately, and propagate the wakeup chain. This is critical for IQ capacity recovery under heavy squash: the chain of squashed producers + consumers drains through the IQ in `issue_rate` cycles per layer, not `issue_rate × op_latency`.

**WriteBack does NOT fire `wb_rob_update` for squashed completions.** Investigation (2026-07-19 grill session) confirmed the ROB learns squash from its own `rob_squash` walk (`rob_cl.py:1069-1070` sets `is_squashed=True` AND `can_commit=True` for entries younger than the squash seqnum), NOT from WriteBack. The ROB's WB-update consumer (`rob_cl.py:1102`) already guards with `if not entry.is_squashed:` — `wb_rob_update` is silently dropped for entries already marked squashed. The `WBToROBUpdate` bundle (`wb_rob_ifc.py`) carries no `wb_rob_update_squashed` field per-slot. WriteBack's correct behavior for squashed completions is to mark the WB slot processed (so `@update_ff` can clear it and decrement the in-flight count) and skip everything else: `rf_write`, `sb_setReg`, `wb_fault`, `wb_csr_write`, AND `wb_rob_update` are all skipped. WriteBack's `bypass_query` CAM is not populated for squashed completions (no value to bypass).

**NACKed + squashed interaction:** A consumer C that was NACKed (counter > 0, pinned in IQ, see §14) and then squashed stays pinned until the producer re-acks or real-completes. When C's counter reaches 0 again, C is selected for issue, marked `issued=True`, and since squashed, fires `fu_real_complete` immediately (skipping op_latency) — `sb_setReg` suppressed, wakeup-broadcast fired. The Q12 fast-deallocation path applies to NACKed + squashed consumers just as it does to non-NACKed squashed consumers.

**LDA-specific squashed path (Q13):** The Q12 fast path is owned by FUPool for non-mem instructions. For squashed LDAs (load-address uops), the fast path is owned by the **LSQ** instead — because per §9 "Memory-Op Entry Lifecycle" the LSQ owns `fu_real_complete` for all LDAs (squashed or not). The flow: FUPool receives the squashed LDA's `IQIssueReq`, skips `compute()` (no eff_addr calculation), but STILL calls `fu_complete_lsq_load(squashed=True)` to hand off to the LSQ (per LSQ spec §3.11 — `execute_load` accepts a `squashed` flag). The LSQ receives the call, sets `squashed=True` on the LQ entry, skips D-Cache/DTLB access, skips `execute_resp`'s PhysRegFile writeback path (no value to write), and fires `fu_real_complete` **immediately** (same cycle as `execute_load` receipt, parallel to FUPool's fast path for non-mem squashed). `sb_setReg` is SUPPRESSED (squashed → no dest phys reg write). `wb_rob_update` is NOT sent (ROB learns squash from its own `rob_squash` walk — see §9 squashed-completion note). Net: squashed LDA's IQ entry deallocates 1 cycle after issue (LSQ processing latency), vs. 0 cycles for non-mem squashed (FUPool fast path). This 1-cycle cost is unavoidable because LDA's `fu_real_complete` ownership is at the LSQ (per §9 Memory-Op Entry Lifecycle); the alternative (FUPool fires `fu_real_complete` for squashed LDAs, bypassing the LSQ) would break the "LSQ owns LDA deallocate" invariant.

### 10. WriteBack Interface (Architecture B: completion signal, IQ owns the read)

WriteBack receives completions from FUPool via a single `fu_complete` CallerIfcCL. The `FUCompleteBundle` / `WBInfo` sub-bundle is extended:

```
cluster_id: int   # which cluster (0=Int, 1=Float, 2=Branch, 3=Vector, 4=Mem)
iq_local_id: int  # local index within that cluster's IQ
```

Populated by ReadOperand at dispatch time from the `inst` object (which carries `inst.iq_local_id` and `inst.cluster_id` set at Dispatch).

**The same `cluster_id` + `iq_local_id` fields MUST also be carried on `LSQExecuteRespBundle`** (the LSQ → WriteBack completion path for LDA / load instructions). The LSQ already populates `LSQExecuteRespBundle` from the in-flight LQ entry at `lsq_execute_resp` time; the LQ entry must carry `iq_local_id` + `cluster_id` (set at Dispatch from `IQDispatchReq.iq_local_id` / `inst.cluster_id`, echoed through ReadOperand → FUPool `fu_complete_lsq_load` → LSQ `execute_load`). Without this, the LSQ cannot fire `fu_real_complete` for loads, and LDA IQ entries would leak (see §9 "Memory-Op Entry Lifecycle").

**FU/LSQ owns IQ deallocation + Scoreboard ready update (not WriteBack):**

The deallocation trigger and the Scoreboard ready-bit update are BOTH fired by FU/LSQ directly, NOT by WriteBack. This keeps the wiring intra-cluster (IQ is per-cluster, FU/LSQ is per-cluster) and avoids cross-cluster wires from a centralized WriteBack to per-cluster IQs:

```
fu_real_complete(cluster_id, iq_local_id)  # FU/LSQ → IQ parent → producing cluster (deallocate + wakeup broadcast)
sb_setReg(dest_phys_reg)                   # FU/LSQ → Scoreboard (mark dest reg ready)
```

Both fire at cycle N (the cycle FU/LSQ completes). WriteBack does NOT fire `wb_complete` (the IQ entry is already deallocated by `fu_real_complete`) and does NOT fire `sb_setReg` (the Scoreboard is already updated by FU/LSQ). WriteBack's role is narrowed to:
- PhysRegFile write (`rf_write`) — the actual value, committed at cycle N+1 (buffered through WriteBack's pending WB queue).
- ROB update (`wb_rob_update`).
- Fault forwarding (`wb_fault`).
- CSR write (`wb_csr_write`).

**Squashed completion special case (Q12 + Q13):** For squashed instructions, FUPool skips `compute()` and fires `fu_real_complete` at issue (cycle `issue`, not `issue + op_latency`) — see §9 "Squashed Instruction Completion." `sb_setReg` is SUPPRESSED for squashed completions (squashed instructions don't write their dest phys reg; the OLD phys reg was already restored by `setRegSquash` from the Scoreboard's squash path at squash time). FUPool must check the `squashed` flag on the `IQIssueReq` and gate `sb_setReg` on `not squashed`. WriteBack does NOT fire `wb_rob_update` for squashed completions (ROB learns squash from its own `rob_squash` walk — see §9 squashed-completion note); `rf_write`, `wb_fault`, `wb_csr_write` are all skipped. **LDA exception (Q13):** For squashed LDAs, the fast path is owned by the **LSQ**, not the FUPool (because per §9 Memory-Op Entry Lifecycle the LSQ owns `fu_real_complete` for all LDAs). FUPool still calls `fu_complete_lsq_load(squashed=True)` to hand off to the LSQ; the LSQ fires `fu_real_complete` immediately on receipt (same cycle), suppressing `sb_setReg` and `execute_resp`'s PhysRegFile path. See §9 "LDA-specific squashed path."

**Value-bypass hazard + resolution:** FU/LSQ fires `sb_setReg` at cycle N, so the Scoreboard ready bit is visible at N. The consumer issues at N+1 and reads the PhysRegFile at N+1. But WriteBack's `rf_write` (PhysRegFile write) fires at N+1 and is visible only at N+2. Without a bypass, the consumer at N+1 reads STALE PhysRegFile data. This is resolved by a **WriteBack→ReadOperand value-bypass path**: WriteBack exposes a bypass query interface (CAM by phys reg flat index over its `state_completion_buf` — the pending-write buffer); ReadOperand queries this interface before reading the PhysRegFile. If the producing instruction's completion is in WriteBack's pending buffer (processed at N+1, value available), ReadOperand uses the bypassed value. This is the standard hardware design pattern for O3 cores (pending-write bypass buffer at WriteBack, queried by ReadOperand). It is NOT the same as the "PhysRegFile SRAM value-bypass" rejected in CONTEXT.md — the bypass buffer is a small CAM at WriteBack, not a combinational path through the PhysRegFile SRAM macro. This bypass path is a prerequisite for ADR 0033's FU/LSQ-owned `sb_setReg` timing; if it is not implemented, `sb_setReg` must be delayed to N+1 (fired by WriteBack alongside `rf_write`, synchronized) — see "Alternatives" below.

The IQ parent routes `fu_real_complete` to the producing cluster. The cluster then handles the full wakeup sequence internally — no cross-block read, no transient mask in WriteBack:

1. Reads its OWN `state_entries[iq_local_id].consumer_mask` and `acked_mask` (for spec-wakeup producers; see §12)
2. Broadcasts `consumer_mask & ~acked_mask` to all 5 clusters (including itself) via an internal `_wb_wakeup(wakeup_mask)` call routed through the IQ parent
3. Each cluster decrements `pending_src_count` for entries whose bit is set
4. After broadcast, the producing cluster deallocates the producer's entry (`valid=False`, `consumer_mask=0`, `acked_mask=0`, `last_ack_mask=0`)

Benefits: single CalleeIfcCL from FU/LSQ; IQ owns its state; WriteBack doesn't need to know about `consumer_mask` or `acked_mask`; respects the "no cross-block mutation/read" constraint; intra-cluster wiring for IQ deallocate + Scoreboard ready.

**Alternative (if WriteBack→ReadOperand bypass is not implemented):** FU/LSQ fires `fu_real_complete` at N (IQ deallocate + wakeup, intra-cluster). WriteBack fires `sb_setReg` + `rf_write` at N+1 (synchronized, ready and value both visible at N+2). This requires cross-cluster WriteBack→Scoreboard wiring for `sb_setReg` but avoids the value-bypass hazard. The choice between these two alternatives depends on whether the WriteBack→ReadOperand bypass path is part of the baseline O3 model.

### 11. Interfaces

#### New on ScoreboardCL

```
setProducer(flat_index: int, producer_global_id: int)  # CalleeIfcCL, buffered (Dispatch → Scoreboard)
getProducer(flat_index: int) -> int                     # combinational query (Dispatch → Scoreboard)
```

Note: `sb_setReg` already exists on ScoreboardCL. Per Q10+Q11, the caller changes from WriteBack to FU/LSQ (FU/LSQ fires `sb_setReg` directly at completion cycle N, not through WriteBack at N+1). The interface itself is unchanged.

#### New on IQ parent (external — Dispatch and FU/LSQ callers)

```
iq_set_dependency(producer_global_id: int, consumer_global_id: int)  # CalleeIfcCL, buffered (Dispatch → IQ)
fu_real_complete(cluster_id: int, iq_local_id: int)                  # CalleeIfcCL, buffered (FU/LSQ → IQ; deallocate + wakeup broadcast)
fu_early_complete(cluster_id: int, iq_local_id: int)                 # CalleeIfcCL, buffered (FU/LSQ → IQ; speculative ack)
fu_nack(cluster_id: int, iq_local_id: int)                           # CalleeIfcCL, buffered (LSQ → IQ; undo speculative ack, loads only)
```

`wb_complete` is REMOVED — IQ deallocation is owned by FU/LSQ via `fu_real_complete` (see §10). WriteBack does NOT signal the IQ.

#### Internal to IQ parent (broadcasts to per-cluster IQs)

```
_wb_wakeup(wakeup_mask: int)  # internal method, called by producing cluster after reading consumer_mask
                              # broadcasts to all 5 cluster IQs' pending_wakeups
```

#### Per-cluster IQ internal update

`@update_ff`:
- Process `pending_dependency_sets`: for each (producer_id, consumer_id), if `producer_id` is in this cluster's range, set bit `consumer_id` in `state_entries[local_index_of(producer_id)].consumer_mask`
- Process `pending_wakeups`: for each `wakeup_mask`, iterate valid entries; if bit `entry.global_id` set, decrement `pending_src_count`; enqueue if zero

#### Modified on FUCompleteBundle / WBInfo / LSQExecuteRespBundle

```
cluster_id: int   # which cluster
iq_local_id: int  # local index within that cluster's IQ
```

Added to ALL THREE bundles: `FUCompleteBundle` (FUPool → WriteBack), `LSQExecuteRespBundle` (LSQ → WriteBack), and the FU/LSQ → IQ `fu_real_complete`/`fu_early_complete`/`fu_nack` argument bundles. The FU/LSQ fires `fu_real_complete` etc. with `(cluster_id, iq_local_id)` extracted from the same fields.

#### New on WriteBack (value-bypass path, prerequisite per Q11)

```
bypass_query(phys_reg_flat: int) -> (hit: bool, value: int)  # combinational query (ReadOperand → WriteBack)
```

WriteBack exposes a bypass query interface over its `state_completion_buf` (pending-write buffer). ReadOperand queries this interface before reading the PhysRegFile. If hit (the producing instruction's completion is in WriteBack's pending buffer), ReadOperand uses the bypassed value. Resolves the value-bypass hazard created by FU/LSQ firing `sb_setReg` at cycle N (1 cycle before WriteBack's `rf_write` commits). See §10 "Value-bypass hazard + resolution."

### 12. Speculative Wakeup (Early-Complete + NACK Bus)

To hide the wakeup-to-ReadOperand latency, producers may fire an **early-complete-ack** before actual value writeback. Loads speculate on cache hit; fixed-latency FUs fire early-complete at `max(issue, issue + op_latency - lead)` (reliable, no NACK) — the fire time is clamped at `issue` (Choice 2, Option B, ruled 2026-10-17).

**`lead` parameter (Q14):** `lead = ISS_LAT` for ALL producers — both loads and fixed-latency FUs. `ISS_LAT = 2` is the **merged** signal-fire → operand-read latency of the consumer, in cycles (ADR §20 G-58 (ISS_LAT merge)) — superseding the old issue→ReadOperand meaning of `ISS_LAT`. This aligns the consumer's ReadOperand phase (`early_ack + ISS_LAT`) with the pipeline: the ack's broadcast commits at `early_ack + 1` (`@update_ff`), the consumer selects/issues at `early_ack + 1`, and reads operands at `early_ack + 2 = early_ack + ISS_LAT` (IQ §6.1: wakeup signal at N → ReadOperand at N+2). **[AMENDED by ADR §20 G-61 (2026-10-18): the consumer's ReadOperand phase is now `early_ack + ISS_LAT + 1` (WAKE_LEAD = ISS_LAT + 1 = 3, +1 = NACK-guard); `lead` itself is unchanged — the early still fires at the same time (shift depth `LAT − ISS_LAT` unchanged), and the read lands one cycle past predicted arrival.]** For the merged pipeline (`ISS_LAT = 2`): early-ack fires at `max(issue, issue + op_latency - 2)` for fixed-latency FUs (clamped — see below), and at `issue + L1_LAT - 2` for L1 loads. Early-ack is enabled for ALL fixed-latency FUs, with the fire time clamped: `early_fire = max(issue, issue + op_latency - ISS_LAT)`. The unclamped form would fire before `issue` for `op_latency < ISS_LAT` (impossible — a producer cannot signal before it issues), so the clamp saturates at `issue`. `op_latency = 1`: early at `issue` (clamped), real-complete at `issue + 1` — preserves ADR 0033's old 1-cycle behavior. `op_latency = 2`: early at `issue` (no benefit, not impossible). Fixed-latency FUs never NACK. (The acked_mask overhead is acceptable because the state machine is shared with the load path anyway.)

#### Signal sources (IQ owns `consumer_mask` exclusively)

FU/LSQ signals carry only `(cluster_id, iq_local_id)`. IQ looks up `consumer_mask` and broadcasts:

```
fu_early_complete(cluster_id, iq_local_id)  # CalleeIfcCL, buffered
fu_nack(cluster_id, iq_local_id)            # CalleeIfcCL, buffered (loads only)
fu_real_complete(cluster_id, iq_local_id)   # CalleeIfcCL, buffered (deallocates IQ entry)
```

Both ack and NACK broadcasts are **buffered** (1-cycle delay) for timing. The early-ack-to-complete delay is increased to compensate.

#### Ack/NACK semantics

- **Early-complete-ack**: IQ reads producer's `consumer_mask`, broadcasts ack vector. All consumers with bit set decrement `pending_src_count`. Counter reaches 0 -> speculative issue.
- **NACK** (loads, miss detected): IQ reads producer's `consumer_mask` (**snapshot at ack time**, see constraint below), broadcasts NACK vector. All consumers with bit set **increment** `pending_src_count` (undo ack). `issued=True` consumers are dropped from ReadOperand, reset to not-issued.
- **Re-ack** (loads, miss resolved): IQ reads producer's **current** `consumer_mask` (includes new consumers added during NACK->re-ack period), broadcasts ack vector. NACKed consumers decrement again (net: -1+1-1 = -1, correct). New consumers decrement for the first time.

**Ack and NACK for the same producer are mutually exclusive per cycle.** LSQ/FU must not fire both in the same cycle. If miss is detected, NACK fires (not ack); if hit is confirmed, ack fires (not NACK).

**NACK mask = ack mask (snapshot).** The NACK uses the same `consumer_mask` that was broadcast with the original early-ack, even if the mask changed (new consumers added) during ack->NACK period. New consumers added during NACK->re-ack period are NOT NACKed (they were never acked). They receive their first ack at re-ack time.

**Re-ack mask = current mask.** The re-ack at miss resolution uses the producer's current `consumer_mask`, which includes both old (NACKed) consumers and new consumers. Old consumers: -1 (ack) +1 (NACK) -1 (re-ack) = -1 net. New consumers: -1 (re-ack). Both correct.

**No double-decrement for successful speculation — and re-broadcast on new consumers.** If the producer hits (no NACK), only early-ack fires. Real-complete **does** fire a final wakeup broadcast so that any consumers added between early-ack and real-complete (which were never acked) get their first decrement. To make this work without double-decrementing already-acked consumers, each producer IQ entry carries two extra mask fields:

```
state_entries[local_idx].acked_mask: int    # 64-bit; consumers that have already been acked
state_entries[local_idx].last_ack_mask: int # 64-bit; snapshot of the mask used for the most recent ack (used as the NACK mask)
```

**Semantics:**

- **Early-ack fires:** snapshot `last_ack_mask = current consumer_mask`. Broadcast `last_ack_mask` to consumers. For each consumer bit set: decrement `pending_src_count`, set the bit in `acked_mask`.
- **NACK fires (loads only, after miss detected):** broadcast `last_ack_mask` (the **same** mask used for the corresponding ack — NOT the current `consumer_mask`). For each consumer bit set: **increment** `pending_src_count` (undo ack), clear the bit in `acked_mask`. (NACK does not touch new consumers added after the ack — they were never acked, so there is nothing to undo.)
- **Re-ack fires (loads, after miss resolved):** snapshot new `last_ack_mask = current consumer_mask`. Broadcast it. For each consumer bit set:
  - If bit is set in `acked_mask`: this consumer was previously acked + NACKed. Net effect should be one decrement (the re-ack). Decrement `pending_src_count`, set the bit in `acked_mask` (idempotent).
  - If bit is clear in `acked_mask`: this consumer was added after the original ack, never acked. Decrement `pending_src_count` (first decrement for this consumer), set the bit in `acked_mask`.
- **Real-complete fires (always — both loads and fixed-latency FUs):** broadcast `current consumer_mask & ~acked_mask` (only consumers that were never acked). For each consumer bit set: decrement `pending_src_count`. Then deallocate the producer's IQ entry. For loads that hit (no NACK), `acked_mask` already covers all consumers present at ack time, so real-complete only re-broadcasts to consumers added between ack and real-complete. For fixed-latency FUs, when no early-ack fired for this producer (e.g. it had no consumers at ack time), `acked_mask` is all-zero, so real-complete broadcasts to everyone.

**NACK mask = corresponding ack mask (snapshot).** The NACK uses the `last_ack_mask` snapshot taken when the original ack fired, even if the producer's `consumer_mask` changed (new consumers added) during ack → NACK. New consumers added during NACK → re-ack are NOT NACKed (they were never acked). They receive their first ack at re-ack time.

**Re-ack mask = current mask.** The re-ack at miss resolution uses the producer's current `consumer_mask`, which includes both old (NACKed) consumers and new consumers. Old consumers: −1 (ack) +1 (NACK) −1 (re-ack) = −1 net. New consumers: −1 (re-ack). Both correct.

**Why this prevents the "new consumer after early-ack deadlock":** Without the real-complete re-broadcast, a consumer dispatched during the ack → real-complete window would never have its `pending_src_count` decremented (the early-ack already fired with a snapshot that didn't include it; real-complete was silent). The producer's IQ entry survives until real-complete (per §9 general lifecycle), so `consumer_mask` is still readable and `acked_mask` correctly excludes the new consumer — real-complete re-broadcasts to exactly that consumer, breaking the deadlock.

#### Timing guarantee (critical constraint)

**NACK must arrive at IQ and ReadOperand at or before the speculative consumer reaches ReadOperand.** This is enforced by FU/LSQ carefully timing the early-ack with `lead = ISS_LAT` (Q14):

- For L1 load with latency `L1_LAT` and `ISS_LAT` (merged signal-fire → operand-read latency, `= 2`):
  - Early-ack fires at `issue + L1_LAT - ISS_LAT` (speculative, before hit/miss known)
  - L1 resolves at `issue + L1_LAT`
  - If miss: NACK fires at `issue + L1_LAT`, buffered, arrives at IQ/ReadOperand at `issue + L1_LAT + 1`
  - Consumer reaches ReadOperand at `early_ack + ISS_LAT` = `issue + L1_LAT` (verified — see "Verified alignment" below; the `+ 1` in the prior revision double-counted the ack-buffer cycle under the merged `ISS_LAT` definition). **Consequence (flagged, not resolved here):** the NACK arrives at IQ at `issue + L1_LAT + 1`, one cycle AFTER the consumer's ReadOperand at `issue + L1_LAT`. The LoadUnit-owned NACK path (LoadUnit spec; ruled 2026-10-17) must close this gap — this ADR does not invent the closing mechanism. **[CLOSED by ADR §20 G-61 (2026-10-18): the gap closes at the :367 form — the load-path consumer ReadOperand is at `early + ISS_LAT + 1`, and the NACK gates the read combinationally in that cycle.]**
- For L2 load: same pattern with `L2_LAT` instead of `L1_LAT`
- For fixed-latency FUs (Q14, Choice 2 Option B): early-ack fires at `max(issue, issue + op_latency - ISS_LAT)` (clamped). No NACK possible (result is always correct). For `op_latency=1` ALU and `ISS_LAT=2`: early-ack at `issue` (clamped), real-complete at `issue + 1` — consumer decrements at `issue + 1` (buffered), issues at `issue + 1`, reaches ReadOperand at `early_ack + ISS_LAT = issue + 2`. Real-complete at `issue + 1` is one cycle before the consumer's ReadOperand at `issue + 2` — no value-bypass hazard from the early-ack itself (the hazard is resolved by the WriteBack→ReadOperand bypass_query per §10, independent of early-ack timing). For `op_latency=2` and `ISS_LAT=2`: early-ack at `issue`, real-complete at `issue + 2`, consumer ReadOperand at `early_ack + ISS_LAT = issue + 2` — the same cycle as real-complete. The value is available via the same-cycle bypass: FUPool's `fu_complete` lands in WriteBack's `pending_completion_inserts` in the same `@update_once` phase, and `bypass_query` scans those inserts (`write_back_cl.py`), ordered `M(fu_complete) < M(bypass_query)` — so the consumer reads the correct value, not stale PhysRegFile data.

**Verified alignment (FU clamp, `ISS_LAT = 2` — Choice 2, Option B, ruled 2026-10-17):** Two forms in this ADR disagreed: §12's loose form (consumer ReadOperand at `early_ack + ISS_LAT`) vs the Timing-guarantee explicit form (ReadOperand at `early_ack + ISS_LAT + 1`). The loose form is CORRECT under the merged definition `ISS_LAT = 2 = signal-fire → operand-read` (ADR §20 G-58 (ISS_LAT merge)); the `+ 1` form was derived under the old definition (`ISS_LAT = 1 = issue → ReadOperand`), where the wakeup→issue cycle was counted separately, and it double-counts the ack-buffer cycle under the merged definition. **[AMENDED by ADR §20 G-61 (2026-10-18): the :367 form (`early_ack + ISS_LAT + 1`) is now the law (WAKE_LEAD = ISS_LAT + 1 = 3, +1 = NACK-guard); the FU-path "at or after real, never before" conclusion stands — the FU consumer's ReadOperand simply lands one cycle later.]** Verification chain: IQ §6.1 (wakeup signal at N → ReadOperand at N+2) + ReadOperand §1.1 (issue at N → operand read at N+1) + WriteBack `bypass_query` same-cycle pending-inserts scan with `M(fu_complete) < M(bypass_query)` ordering. General FU alignment under the clamp: consumer ReadOperand = `max(issue + 2, issue + op_latency)` = `max(issue + ISS_LAT, real)` — i.e. at or after real-complete, never before: `op_latency = 1` → ReadOperand at `real + 1`; `op_latency ≥ 2` → ReadOperand at `real` (same-cycle bypass covers the value). No stale read in any case. Fixed-latency FUs never NACK, so no NACK-vs-ReadOperand race exists on the FU path.

#### Two-stage speculation (L1 + L2) with shift register (Q15)

Loads perform **two sequential speculation stages**:

1. **L1 speculation** — early-ack fires at `issue + L1_LAT - ISS_LAT` (before L1 hit/miss known). NACK fires if VA probe returns L1 miss.
2. **L2 speculation** — only entered after L1 NACK. The L2 PA read is issued at `T_tlb` (when TLB returns PA). Early-ack fires at `T_tlb + L2_LAT - ISS_LAT` (before L2 hit/miss known). NACK fires if L2 miss detected.

Two-stage speculation is sound because `L2_LAT >= L1_LAT` (parameterized invariant — see params). L2 speculation's early-ack naturally arrives after L1's NACK resolves.

**Cancel logic:**
- **L1 hit (no NACK):** L2 access is cancelled (not issued to L2 PA read path), L2 shift register entry is invalidated. No L2 speculation stage.
- **L1 NACK (miss):** L2 access stays in flight, L2 shift register entry stays valid, L2 speculation fires as designed.
- **L2 hit (no NACK):** Real-complete fires normally.
- **L2 miss (NACK):** L2 NACK fires, undoing the L2 early-ack. Load waits for memory refill; real-complete fires when refill lands.

**Shift register implementation (latency-info pipeline):**

The early-ack timing is enforced by a **shift register** (one per speculation stage) — NOT a global cycle counter. This mirrors hardware implementation (no centralized cycle counter distributed to all entries).

- **L1 shift register** — depth = `L1_LAT - ISS_LAT`. Pushed at `T_issue` with `(cluster_id, iq_local_id, seqnum)`. Pops at `T_issue + L1_LAT - ISS_LAT` → fires `fu_early_complete`.
- **L2 shift register** — depth = `L2_LAT - ISS_LAT`. Pushed at `T_tlb` (TLB-returns-PA cycle, when L2 PA read is issued) with `(cluster_id, iq_local_id, seqnum)`. Pops at `T_tlb + L2_LAT - ISS_LAT` → fires `fu_early_complete`.
- **Shift register entry payload:** `(cluster_id, iq_local_id, seqnum)` — still NO mask. The IQ owns `consumer_mask` exclusively (single source of truth). Mask snapshot (`last_ack_mask`) is captured at IQ side on ack arrival, NOT at LSQ side. **Seqnum amendment (commit `c7b5e8759f`, D4 fix):** the payload is extended with the load's `seqnum` so a stale shift-register slot (one whose LQ entry already completed or was squashed) can be **suppressed by seqnum mismatch** at pop time — the IQ compares `producer_seqnum` against the IQ entry's `seqnum` and drops the early-complete if they differ (`int_iq_cl.py`/`mem_iq_cl.py` `_fu_early_complete_method`). This is a payload identity field, distinct from the consumer-mask exclusion: `consumer_mask` is still exclusively owned by the IQ, and the seqnum is carried alongside (not in place of) the mask ownership rule.
- **Cancel-at-completion (commit `c7b5e8759f`, D4 fix):** beyond Q16's cancel-on-squash, the shift-slot entry is **cancelled at load completion** — all 4 completion paths (split-fragment merge ×2, non-split D-Cache response, forward-hit) call `_cancel_shift_speculation(cluster_id, iq_local_id)` to invalidate the pending slot immediately before `lsq_execute_resp(...)`, so a load that already completed cannot fire a stale early-ack to its dependents. This generalizes Q16's force-ack-clear from the squash path to the normal-completion path. (The seqnum suppression is the defense-in-depth for any residual cancel/pop same-cycle race.)
- **Cancel-at-stall (2026-08-13, 5th cancel class — F-B6.2):** beyond the 4 completion-path cancels, `_cancel_shift_speculation` is ALSO called when a load **stalls inside `up_once_load_translated`** (`lq_core_cl.py:2231, 2334`) instead of completing — (i) the predicted-producer dependent-loads park (`pending_producers > 0` → `fsm='stalled'`, ADR 0024 D3) and (ii) the `fwd_waiting_data` dynamic-dependency park (ADR 0027 — forward_query found a store whose data is not yet ready). A load that parks before its shift-register slot pops would otherwise fire `fu_early_complete` at the natural pop time and wake the consumer to read stale data before the store data lands; cancel-at-stall makes the pop silent. These sites are ordered before the shift pops by the F1 constraints `U(up_once_load_translated) < U(up_once_l1_shift)` / `< U(up_once_l2_shift)` (`lq_core_cl.py:2598-2599`); the seqnum suppression remains the defense-in-depth for any same-cycle cancel/pop race.
- **Pending-buffer cancel-clear (2026-08-13 — F-B3.1):** `_cancel_shift_speculation` scans the COMMITTED `state_l1_spec_shift_reg` / `state_l2_spec_shift_reg`. The `push_l1_spec`/`push_l2_spec` CalleeIfcCL methods, however, buffer their push into `pending_push_l1/l2_spec` (P1 class L), which `up_clear` (`@update_ff`, +1 cycle — grill decision 2026-08-11) applies a cycle later. A load that stalls in the SAME cycle its speculation push is buffered would survive the committed-slot cancel (which sees only the committed shift register) and pop later, firing a stale early-ack. The cancel therefore ALSO invalidates a matching pending push (`lq_core_cl.py:421-434`) so `up_clear` skips the eventual apply — the cancel is idempotent across BOTH the committed shift register AND the pending push buffer.
- **Fire-and-release semantics:** A shift register slot releases immediately when its entry pops (it has fired its early-ack). Lifecycle tracking of the LQ entry (still speculative? NACKed? real-completed?) is owned by LQ entry state, NOT by the shift register.

This deviates from a "global cycle counter + per-entry `issue_cycle`" design (rejected — not HW-realistic). The shift register is the standard hardware latency-line pattern.

#### Force-early-complete on squash (Q16, lazy-squash interaction)

When a load is **squashed** mid-speculation, the lazy-squash principle (pyisa ADR 0002) requires the squashed instruction to **still complete** so its dependents' `pending_src_count` can be decremented — otherwise younger non-squashed dependents deadlock waiting for a producer that will never write back.

**Squash event triggers a force-early-complete** (bypass shift register — fires immediately):

```
T_squash arrives:
  If L1 ack already fired (shift reg already popped):
    - Do NOT fire NACK, even if VA probe later returns miss
    - Mark LQ entry "force_success" — VA probe / L2 miss results are ignored
  If L1 ack NOT yet fired (shift reg still has pending entry):
    - Fire fu_early_complete IMMEDIATELY (bypass shift register timing)
    - Mark the pending shift register entry "force_success" — pop is silent (no second fire)
    - VA probe / L2 access results are ignored (force_success flag)
  If L1 ack fired + L1 NACK fired (in L2 speculation):
    - Fire fu_early_complete IMMEDIATELY for the L2 stage (re-ack the squashed entry)
    - Cancel pending L2 shift register entry (silent pop)
```

**Re-ack semantics ("again" pattern):** Squash is an independent source of early-complete, distinct from L1/L2 speculation. It may fire **even if a previous ack+NACK pair has already occurred** — the IQ's `acked_mask` state machine is idempotent (setting an already-set bit is a no-op; `last_ack_mask` is re-snapshotted at the squash force-ack time for any future NACK, which will not arrive because force_success suppresses NACKs).

**Cascading lazy-squash completion:** Per lazy squash, a squashed instruction still needs its dependents to complete before it can issue (as a NOP) + fire its own `fu_real_complete`. The force-early-complete unblocks dependents so they can issue; dependents detect their own squash at ReadOperand (or pass through if not squashed) and cascade their own completions. This forms a producer→consumer completion wave that drains the squashed region of the IQ.

**FUPool side (no NACK, no speculation stages):** Squashed FU instructions also fire force-early-complete on squash (bypass the normal `max(issue, issue + op_latency - ISS_LAT)` (clamped) timing). Rationale: the sooner dependents unblock, the sooner the squashed-region IQ drain completes. FUPool's `pending_completion` queue tracks speculative-ack timing; squash iterates the queue and force-fires all squashed entries' early-acks immediately. FU computation is NOT cancelled (CL model simplification — let FU complete, discard result; `fu_real_complete` still fires for IQ dealloc per ADR §9 fast path).

#### When does an instruction send its own early-complete-ack?

**Only after it reaches FU/LSQ (i.e., after passing ReadOperand).** An instruction that is dropped at ReadOperand (due to NACK) never reaches FU/LSQ and never sends its own ack. This prevents multi-level chain deadlocks:

- L1 early-acks -> C1 issues speculatively -> C1 reaches ReadOperand
- If L1 NACKs: C1 dropped, C1 never reaches FU/LSQ, C1 never sends ack to C2. C2's counter was never decremented. No deadlock.
- If L1 doesn't NACK: C1 passes ReadOperand, reaches FU/LSQ, C1 sends its own early-ack to C2. C1 is now committed to execute (its ack is reliable in the sense that C1 won't be cancelled; C1's own result may still be delayed by its own cache miss).

An instruction that passes ReadOperand is **no longer speculative** - it is committed to executing. Its early-complete-ack to its consumers is reliable (won't be NACKed due to upstream speculation). It may still NACK its own consumers if its own execution speculates and fails (e.g., L1 miss on its own load).

### 13. Re-issue State Machine

Each consumer IQ entry has the following state transitions:

```
State A: Dispatched, pending_src_count=k, issued=False
  -> early-complete-ack from producer: pending_src_count--
  -> pending_src_count == 0: enqueue to ready queue, select, issue to ReadOperand
  -> issued=True (State B)

State B: issued=True, speculation pending (in ReadOperand)
  -> NACK from producer: pending_src_count++, issued=True
  -> ReadOperand drops the instruction silently
  -> issued=False, back to not-issued (State A', waiting for re-ack)
  -> Note: entry is pinned (see §14)

  Sub-path B1 (success - no NACK):
    -> Instruction passes ReadOperand, reaches FU/LSQ
    -> Executes (if not squashed), completes at issue + op_latency
       -> Fires fu_real_complete + sb_setReg (cycle N = issue + op_latency)
       -> Broadcasts own consumer_mask & ~acked_mask, deallocates IQ entry
    -> If squashed: FUPool skips compute, fires fu_real_complete IMMEDIATELY at
       issue (cycle N = issue, not issue + op_latency); sb_setReg SUPPRESSED;
       consumer_mask & ~acked_mask still broadcast; IQ entry deallocated.
       WriteBack marks slot processed but does NOT fire wb_rob_update, rf_write,
       sb_setReg, wb_fault, wb_csr_write (ROB learns squash from its own
       rob_squash walk — see §9 squashed-completion note).
       (See §9 "Squashed Instruction Completion" and §10 "Squashed completion
       special case.")

  Sub-path B2 (NACK, then re-ack):
    -> Re-ack from producer: pending_src_count--
    -> pending_src_count == 0 AND issued=False: re-enqueue, re-issue (non-speculative
       if all producers have real-completed; speculative if some producers are still pending)
```

**Re-issue trigger:** `pending_src_count` reaches 0 AND `issued == False` -> enqueue to ready queue. This handles both first-issue and re-issue after NACK.

### 14. NACKed Entry Pinning (stale-bit prevention)

A NACKed consumer's IQ entry is **pinned** (not deallocatable) until the producer re-acks or real-completes. This prevents global ID recycling and stale-bit hits on re-ack:

- NACK increments `pending_src_count` -> counter > 0 -> entry can't reach ready state -> can't issue -> can't complete -> can't deallocate
- The entry stays pinned until re-ack decrements the counter back to 0
- Lazy squash (pyisa ADR 0002) reinforces this: even squashed instructions must issue (as NOPs) and fire `fu_real_complete` before deallocating. A squashed+NACKed consumer can't issue until re-ack, so its global ID is naturally pinned.
- When re-ack finally arrives and the squashed consumer's counter reaches 0, it issues (as NOP) and fires `fu_real_complete` immediately at issue (per Q12 — see §9 "Squashed Instruction Completion"), bypassing the normal `issue + op_latency` delay. The fast path actually speeds up IQ drain after a long NACK window.

No explicit pinning logic is needed. The counter-based wakeup + lazy squash naturally prevent stale references.

### 15. Removed Interfaces and Code

- `pending_wakeup_dests` buffer and wakeup-application loop in each cluster IQ (lines 307-351 of `int_iq_cl.py`) — replaced by counter-based wakeup
- `state_depend_graph[phys_reg_flat_index]` list-of-consumers — replaced by `state_entries[local_idx].consumer_mask`
- `wb_wake_destreg(dest_regs, decr_wb_outstanding)` CalleeIfcCL (WriteBack → IQ) — replaced by `fu_real_complete(cluster_id, iq_local_id)` (FU/LSQ → IQ) + internal `_wb_wakeup`
- `wb_complete(cluster_id, iq_local_id)` CalleeIfcCL (WriteBack → IQ) — NEVER IMPLEMENTED, removed from design before implementation. IQ deallocation is owned by FU/LSQ via `fu_real_complete` (see §10). WriteBack does NOT signal the IQ.
- WriteBack's `sb_setReg` CallerIfcCL — moved to FU/LSQ (FU/LSQ fires `sb_setReg` directly at cycle N, not through WriteBack at N+1). WriteBack's `sb_setReg` CallerIfcCL is removed; the Scoreboard's `sb_setReg` CalleeIfcCL stays, just with a new caller.
- ADR 0028's "deallocate at issue" lifecycle — superseded by "deallocate at `fu_real_complete`" (FU/LSQ → IQ)
- Eager squash invalidation in per-cluster IQs (`int_iq_cl.py:436-474`) — removed per Dependencies section; replaced by issue-time squash detection (pyisa ADR 0002)

## Impact Analysis

### Files Changed

| File | Change |
|------|--------|
| `scoreboard_cl.py` | New `{ready, producer_id}` struct, `setProducer`/`getProducer` interfaces; `sb_setReg` caller changed from WriteBack to FU/LSQ |
| `int_iq_cl.py` | New `consumer_mask`, `acked_mask`, `last_ack_mask` fields on entry; `pending_src_count` (3-bit); `iq_set_dependency`, `fu_real_complete`/`fu_early_complete`/`fu_nack` CalleeIfcCL inputs, `_wb_wakeup` broadcast, `issued` flag; deallocation at `fu_real_complete`; STA/STD entries (no dest phys reg) deallocate at issue |
| `mem_iq_cl.py` | Same as int_iq_cl; plus LDA entry survives until LSQ fires `fu_real_complete` |
| `branch_iq_cl.py` | Same (shares IntIQCL base class) |
| `float_iq_cl.py` | Same |
| `vector_iq_cl.py` | Same |
| `iq_cl.py` | Route `iq_set_dependency` to producer's cluster; broadcast `_wb_wakeup` to all clusters; `iq_dispatch` returns list of local indices combinationally (G5 pattern, batched); accept `fu_real_complete`/`fu_early_complete`/`fu_nack` from FU/LSQ, route to producing cluster |
| `dispatch_cl.py` | Call `setProducer`, compute global ID, maintain `intra_batch_shadow`, dedup producers, route dependency sets; capture returned `iq_dispatch` local indices |
| `write_back_cl.py` | Narrowed: `rf_write` (PhysRegFile), `wb_rob_update`, `wb_fault`, `wb_csr_write` only. REMOVED: `sb_setReg` (moved to FU/LSQ), `wb_complete`/`wb_wake_destreg` (never fired). NEW: `bypass_query` CalleeIfcCL (combinational query over `state_completion_buf` for ReadOperand value-bypass) |
| `read_operand_cl.py` | Populate `cluster_id`, `iq_local_id` in bundle from `inst`; query WriteBack's `bypass_query` before reading PhysRegFile (value-bypass) |
| `fu_pool_cl.py` | Fire `fu_real_complete` + `sb_setReg` at completion (cycle N); fire `fu_early_complete` for speculative wakeup; forward `cluster_id`, `iq_local_id` through completion (including `fu_complete_lsq_load` so LSQ can echo them). **Q12:** For squashed non-mem instructions, skip `compute()`, fire `fu_real_complete` IMMEDIATELY at issue (cycle `issue`, not `issue + op_latency`), SUPPRESS `sb_setReg` (squashed → no dest phys reg write). **Q13:** For squashed LDAs, FUPool skips `compute()` but STILL calls `fu_complete_lsq_load(squashed=True)` to hand off to LSQ (LSQ owns `fu_real_complete` for LDAs — see §9 "LDA-specific squashed path"); FUPool does NOT fire `fu_real_complete` for squashed LDAs. |
| `lsq_parent_cl.py` | LQ entry carries `iq_local_id` + `cluster_id` (set at Dispatch, echoed through `execute_load`); `lsq_execute_resp` bundle includes these fields; LSQ fires `fu_real_complete` + `sb_setReg` at load completion; LSQ fires `fu_early_complete` (speculative) + `fu_nack` (on miss) for loads. **Q12 (squashed loads):** LSQ receives `execute_load(squashed=True)` for squashed LDAs (per LSQ spec §3.11), sets `squashed=True` on LQ entry, skips memory access, short-circuits to `execute_resp(squashed=True)` + `fu_or_lsq_done_idx` + `fu_real_complete` immediate + `sb_setReg` suppressed (parallel to FUPool's Q12 fast path for non-mem squashed instructions). |
| `fu_complete_ifc.py` | Add `cluster_id`, `iq_local_id` to `FUCompleteBundle` AND `LSQExecuteRespBundle` |
| `inst` object | New `iq_local_id`, `cluster_id` fields |
| All per-cluster IQs | Remove eager squash invalidation (per `Dependencies` section); implement issue-time squash detection per pyisa ADR 0002; squashed entries fire `fu_real_complete` immediately at issue (via FUPool for non-mem clusters, via LSQ for LDA in Mem cluster — see §9 "LDA-specific squashed path"; no `op_latency` delay) |

### Removed Code

- `pending_wakeup_dests` buffer and wakeup-application loop in each cluster IQ
- `state_depend_graph[phys_reg]` list-of-consumers
- `wb_wake_destreg(dest_regs, decr)` CalleeIfcCL

## Alternatives Considered

### A. Minimal fix: keep current phys-reg-indexed broadcast

The IQ parent already broadcasts `wb_wake_destreg` to all 5 clusters (line 149-153 of `iq_cl.py`). The dependGraph IS populated correctly across clusters. The current wakeup mechanism works. This ADR is not needed to fix the wakeup — it's needed for HW synthesizability (variable-length lists) and storage efficiency (256 × unbounded vs 64 × 64).

### B. Keep separate dependGraph structure, indexed by local IQ entry

Considered during grilling. A separate per-cluster `dependGraph[local_idx]` structure with 64-bit bit-vectors was the initial proposal. Rejected: the dependGraph only stores a membership relation that the counter design reduces to "is C a consumer of P?". Co-locating this bit on the producer's IQ entry (`consumer_mask`) collapses the structure, eliminates `local_index_of(p)` ambiguity, and uses identical storage with lower management complexity.

### C. Per-source-slot dependGraph (3 vectors per producer)

Considered for tracking which source slot is satisfied by which producer. Rejected: the counter approach (`pending_src_count`) makes per-slot tracking unnecessary. The dependGraph only needs to answer "is C a consumer of P?", and the counter handles multiplicity.

## Open Questions

1. **~~Mem IQ dual-uop (STA/STD)~~ (RESOLVED)**: STA/STD uops get separate global IDs and separate `consumer_mask` fields. As producers, stores have `consumer_mask = 0` (no phys-reg consumers - stores write to memory, not phys regs). As consumers, STA and STD each have their own `pending_src_count` tracking their respective source dependencies (STA: base+offset regs; STD: data reg). Memory dependencies (store-to-load forwarding) are handled by MemDepUnit/StoreSetCL, NOT by `consumer_mask`. No special handling needed for the dual-uop split.

2. **~~Deallocation timing for squashed instructions~~ (RESOLVED, refined by Q12)**: Squashed instructions are treated as NOPs per pyisa ADR 0002's lazy squash — they still issue from the IQ, still broadcast `consumer_mask & ~acked_mask`, still deallocate. They only skip: FU compute, LSQ activation, and phys reg writeback. Case A (squashed producer P, valid consumer C) is impossible because squash is all-younger-in-thread: if P is squashed, C (younger, same thread) is squashed too. Cases B and C work correctly: squashed producers broadcast their `consumer_mask` (dependents decrement), squashed consumers issue as NOPs and propagate wakeup to their own dependents. **Q12 refinement:** With FU/LSQ-owned completion (§10), squashed instructions take the fast deallocation path — FUPool skips `compute()` and fires `fu_real_complete` immediately at issue (cycle `issue`, not `issue + op_latency`), speeding up IQ capacity recovery under heavy squash. `sb_setReg` is SUPPRESSED for squashed completions (squashed instructions don't write their dest phys reg). WriteBack does NOT fire `wb_rob_update` for squashed completions (ROB learns squash from its own `rob_squash` walk — see §9 squashed-completion note); `rf_write` is skipped. See §9 "Squashed Instruction Completion" and §10 "Squashed completion special case."

3. **~~`pending_dependency_sets` capacity~~ (RESOLVED)**: Bounded by `dispatchWidth × MaxSrcRegs` per cycle. Buffer sized to this bound. Each dispatch inserts at most `MaxSrcRegs` dependency-set operations (one per distinct producer after dedup).

4. **~~Wakeup broadcast fanout cap~~ (RESOLVED)**: No per-producer fanout cap needed. Each consumer IQ entry checks only its OWN bit in the broadcast mask: `if broadcast_mask & (1 << my_global_id): counter -= 1`. This is O(1) per entry (single AND gate in HW), not O(64). The only bound is the number of simultaneous broadcasts per cycle, which is naturally bounded by the completion width (number of FUs + LSQ ports). The existing `IQ_MAX_WAKEUP_FANOUT` cap is removed - it was needed for the old list-walking design, not for the bit-vector design.

5. **~~Same-cycle dispatch + writeback of the same producer~~ (RESOLVED)**: Not a concern. Minimum pipeline latency: P dispatches at cycle N, issues at N+1 (1-cycle select), reaches FU at N+2 (1-cycle ReadOperand), completes at N+2+op_latency. For op_latency=1, WriteBack at N+3 minimum. By N+3, all of cycle N's `@update_ff` state (`setProducer`, `consumer_mask`) is long committed. The pipeline's natural latency ensures sufficient separation - no race window exists between dispatch and writeback of the same instruction.

## Dependencies

This ADR assumes the following prerequisite is in place:

### pyisa ADR 0002 — Lazy squash (issue-time detection)

ADR 0033 §14 ("NACKed Entry Pinning") relies on the lazy-squash invariant: **squashed instructions stay in the IQ and issue as NOPs**, firing `fu_real_complete` (immediately at issue per Q12+Q13 — see §9 "Squashed Instruction Completion") so their `consumer_mask & ~acked_mask` is broadcast before the entry is deallocated. Under lazy squash, a NACKed + squashed consumer's IQ entry is naturally pinned (counter > 0 prevents ready/issue/complete/deallocate), so no explicit pinning logic is needed.

**Current code state (gap):** The IQ CL model (`int_iq_cl.py:436-474`) currently implements **eager** squash invalidation — on `ic_squash`, the IQ walks its entries and directly invalidates any entry whose `seqnum > boundary`. The `state_squash_boundary[tid]` is also auto-cleared by scanning entries (`int_iq_cl.py:482-493`). This contradicts the lazy-squash invariant: under eager invalidation, a squashed producer's IQ entry is freed immediately, its `consumer_mask` is never broadcast, and its dependents' `pending_src_count` never decrements — deadlock. ADR 0033 §14's "no explicit pinning logic needed" claim is only valid after eager invalidation is removed.

**Required before ADR 0033 implementation:**

1. Remove eager squash invalidation from per-cluster IQs (`int_iq_cl.py`, `float_iq_cl.py`, `branch_iq_cl.py`, `vector_iq_cl.py`, `mem_iq_cl.py`) — the `for i in range(s.cfg_iq_size)` walk that sets `entry["valid"] = False` on squashed entries.
2. Remove the auto-clear-by-scanning logic for `state_squash_boundary[tid]`.
3. Implement pyisa ADR 0002's issue-time detection: on `select`, compare `inst.seqnum` against `state_squash_boundary[tid]`; if squashed, set `squashed=True` on `IQIssueReq` and let the entry flow through issue → ReadOperand → FUPool. FUPool checks `squashed=True`, skips `compute()`, and fires `fu_real_complete` **immediately at issue** (cycle `issue`, NOT `issue + op_latency`) — wakes dependents via `consumer_mask & ~acked_mask` broadcast → deallocate. `sb_setReg` is SUPPRESSED for squashed completions (squashed instructions don't write dest phys reg — see §9 "Squashed Instruction Completion", §10 "Squashed completion special case"). WriteBack still receives `wb_rob_update(squashed=True)` for ROB state; `rf_write`, `wb_fault`, `wb_csr_write` all skipped. This already exists in the IQ spec ("Lazy squash (issue-time detection)" — see `CONTEXT.md`), refined by ADR 0033 §9 to use the Q12 fast deallocation path.
4. Auto-clear `state_squash_boundary[tid]` only when the IQ is empty for that tid (matching the WriteBack pattern for its boundary), NOT by scanning entries.

Without these prerequisite changes, ADR 0033's §14 deadlock-avoidance argument is unsound.

---

## P3 Round-4 Amendment (2026-09-06) — Drain Invariant: Issue-Time Release for Squashed Loads

> **Status:** Supersedes the Q13/Q16 subsections above as implemented in commit
> `cpu: P3 round-4` (plan-set `2026-09-05-plan-set-seqnum-removal.md` P3). This
> amendment records the user-directed root fix for the wakeup stale-delivery
> defect found by verification (MEMIQ_WB_WAKEUP_SEQNUM_MISMATCH on rv64ui-p-lw).

### Problem (verified)

A squashed, never-issued load was EAGERLY squash-drained by the LSQ at squash
time (Q13 "LDA-specific squashed path": `force_complete` → `completed=True` +
`fu_real_complete` at squash time). Its IQ slot freed while its registration bit
still sat in an older squashed producer's `consumer_mask`. When that producer
later NOP-drained, it broadcast a mask whose only bits were dead registrations →
delivered to a recycled slot → assert. Root cause of the canonical failure:
round-2's dispatch-time LQ identity (`set_lq_identity`) silently broke the
squash walk's `cluster_id != 0` "issued proxy", so it fired for un-issued loads.

### Decision — Drain Invariant

**An IQ slot may be freed only by a `fu_real_complete` for an entry that has
ISSUED** (squashed entries as NOPs, dependency-ordered via `all_srcs_ready`).
free ⟹ issued ⟹ pending_src_count reached 0 ⟹ every registered producer's
wakeup already applied to this slot ⟹ no stale delivery.

1. **Q12-for-LDA (FUPool):** squashed LDAs join the Q12 fast path — FUPool
   fires `fu_real_complete(cluster_id, iq_local_id)` at the issue cycle (same
   `pending_fast_path_completes` buffer), with NO `fu_complete_lsq_load`, no
   `sb_setReg`, no WB bundle, no LQ/mem-pipeline interaction. (Feasibility: a
   squashed LDA's select needs only `all_srcs_ready`; eff-addr is never
   computed.)
2. **Q13 narrowed (LSQParent squash walk):** the eager squash-time fire gates on
   `lda_issued and not completed` (explicit `lda_issued` LQ flag set in
   `set_execute_fields`, reset at insert). LSQ ownership retains ONLY in-flight
   loads (issued, dcache transaction pending). Un-issued squashed loads are
   freed by their own NOP-issue (Q12-for-LDA). H3 guard: the squashed-bypass
   path fires `force_complete` only if the LQ entry's seqnum matches the
   execute-slot-carried seqnum.
3. **Q16 force-ack FIRE DELETED** (`force_ack_squashed_speculation`):
   liveness proven (all consumers of a squashed producer are squashed; oldest
   squashed op has only non-squashed producers → drain cascade terminates);
   force-ack was O(depth) acceleration, not liveness. The walk's
   SHIFT-REGISTER-CLEAR half is RETAINED, narrowed to the in-flight class
   (`lda_issued and not completed`): only those pushed into L1/L2 speculation
   shift registers need their slots cancelled. Un-issued loads never entered a
   shift register; completed loads' slots already popped naturally.
4. **Round-2 dispatch-time LQ identity DELETED** (set_lq_identity plumbing +
   `lsqii_cluster_id`/`lsqii_iq_local_id` fields): zero remaining readers after
   Q16 deletion. LQ identity (`cluster_id`/`iq_local_id`) is written only by
   `set_execute_fields` at execute processing, read by completion/cancel sites.
5. **Early-complete receiver seqnum check DELETED** in both
   `_fu_early_complete_method`s (proven dead: zero mismatches across the full
   validation set + schedule seeds). `producer_seqnum` kept as diagnostic
   payload.
6. **mem_iq §3d wakeup / §3g nack seqnum asserts DEMOTED** to int_iq-style
   `state_seqnum_mismatch_error` flag + skip (R_FV08; @update_ff may not call
   AssertionError). The `producer_mask` filter + seqnum compare remain the
   correctness mechanism; the flag surfaces stale delivery as diagnosis.

### ADR 0033 §1 mask-hygiene outcome

§1's "consumer_mask cleared at deallocation → no stale references" held ONLY
under the implicit precondition "a consumer's slot cannot free before consuming
all producer wakeups". The eager squash-time release paths (Q13 eager fire)
violated that precondition. Round-4 restores the precondition; no §1 text
change needed. The receiver-side `producer_mask` filter + seqnum compare are
documented as part of the design (HW-translatable backstop).

### Known deferred items (instrumented, separate grill)

- **H2 same-tick walk-vs-completion double broadcast** — **RESOLVED 2026-09-07
  (round 5, grill G1a/G2a/G3).** Root cause (analyzer round 5): the squash walk's
  gates were unsound — the LQ gate read the *committed* `state_lq` while a same-tick
  D-Cache completion wrote `completed=True` on the live `next_lq_A` (Flavor A); the
  SQ gate used `cluster_id != 0 && !completed`, but an AMO's mem-IQ slot is freed at
  LQ-completion while its SQ `completed` is set later at store-ack, so `!completed`
  mis-fired the walk on a recycled slot (Flavor B). Fix = single-owner release:
  (G1a) the squash walk moved to its own `@update_once` block constrained after
  **all** same-tick LDA completion writers — `lq_core.up_process` AND
  `lq_core.up_once_load_translated` (the forward-hit LDA completion site, which
  writes `completed=True` then fires `fu_real_complete`) — and reads the live
  `next_lq_A` completed flag, so a same-tick
  completion wins and the walk backs off; (G2a) an explicit per-SQ `wb_done` marker
  set at the SC-fail/SC-ack/AMO-completion release sites (reset at insert) replaces
  the SQ proxy — the walk fires only for `not wb_done`; (G3) the single-fire
  duplication check is now an unconditional `assert` in mem_iq/int_iq §3c (merged to
  canonical) — a second `fu_real_complete` for one local_idx in a tick is a model
  error. Proven: the assert never fires across lrsc (was 13 double-fires), the ISA
  spread, AMO, 9 block suites, and 3 schedule seeds. The receiver-side seqnum check
  and any per-tick dedupe are therefore unnecessary.
- Latent leaks noted (not fixed): predicated-false load path fires no
  `fu_real_complete` (#8, currently unreachable); squashed+fault_detect LDA
  fired nothing (#9 — closed by Q12-for-LDA).

### §9 Addendum (2026-09-07, plan-set Problem A) — Paired atomic: which half owns the shared mem-IQ slot

§9's LDA-lifecycle rule ("the LSQ owns `fu_real_complete` for all LDAs") and
the round-5 **G1a/G2a** single-owner release were written for a *single* LQ
entry. They do not say who owns the slot when **two** LSQ entries — the LQ
(LDA) half and the SQ (STA) half of one **paired** atomic — carry the *same*
mem-IQ identity `(cluster_id, iq_local_id)`. Round-1/round-3 analyzers
(plan-set `docs/superpowers/plans/2026-09-07-plan-set-vv-failures.md`,
Problem A, Crash-1 and Crash-2) proved that with no owner named, both halves
fire in one tick → `[MEMIQ_SINGLEFIRE]` (G3): at the squash walk (LQ-partition
gate + SQ-partition G2a gate), and again at the `up_process` invalidate
complements (LQ site + SQ site) for an atomic squashed between issue and
execute.

**Rule — exactly one owner per shared slot, by instruction type (no dedup
set, no new state):**

- **AMO (`is_atomic`): the LQ / LDA half owns the slot** — at *both* sites.
  The SQ-partition walk release branch and the `up_process` SQ-invalidate
  site are gated to skip `is_atomic`; only the LQ leg fires. FUPool fires an
  atomic's `fu_complete_lsq_load` and `fu_complete_lsq_store` with the same
  `wbinfo.cluster_id/iq_local_id`, so an in-flight AMO always has an LQ leg in
  fire-state whenever its SQ leg would have fired (no leak); if the LQ entry
  has been recycled (the P3 H3 `seqnum` guard), a SQ fire would have freed the
  *new* occupant, so suppressing is correct, not leaking.
- **SC (`is_sc`): the SQ side owns its slot** — SC is store-only (no LQ
  execute leg; FUPool fires only `fu_complete_lsq_store`), so the SQ-walk and
  SQ-invalidate fires stay gated on `is_sc`.
- Discriminator is the insert-time `is_sc` / `is_atomic` flag (mutually
  exclusive). LR, plain load/store and the non-atomic classes are unaffected.

This is a *site-ownership* clarification of §9, not a new mechanism: the
invariant G3 asserts (at most one `fu_real_complete` per slot per tick) is now
guaranteed at the **source** for paired atomics, as it already was for
walk-vs-completion under G1a/G2a.
