# Fix log — the final two flags (g-7, g-10) + one unflagged error (2026-10-06)

**Authority:** ADR 0043 **§19** (new — the two rulings), read with §15 R4 and §3.1 #1/#2/#3.
**Files edited (6):** `LSQv2_LSQParentCL_SubBlock_Spec.md`, `LSQv2_Block_Spec.md`,
`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`,
ADR 0043 (§19 + status line), `docs/status.md`, the gap register, CONTEXT.
**Hygiene:** all files LF-only (CRLF = 0, verified by counting CR bytes); every spec's §0–§9 heading
count is byte-identical to HEAD.

## The rulings

| Ruling | § | Change |
|---|---|---|
| **g-7** — `bc_free_sq_entries` publishes `min(VSQ-free, floor(free_credits / 2))` | parent §2 (flag), §3.4 (fill rule); Block §2.3; PSQ §1.2, §8 | The `/2` is the **scalar** store's credit cost (R4). Exact where it matters (scalar — which **stalls** on credit shortfall, the NSQ being vector-only) and merely loose for vectors (which **park in the NSQ**), so the over-publish is absorbed. Contract stated: `== 0 ⟺ rdy()` refuses one more scalar store. Explicitly marked an **early-indication** gate, not the authoritative one. |
| **g-10** — the `barrier_processed` setter is the parent's rob-keyed ROB-head walk | VSQ §1.1 (port row), VSQ §3.6 #1 (mechanism home); parent §2 + §8; Block §6.5 companion (1) | The placeholder's **carried `rob_idx` is the match key**, so the walk that already drives `commit_stores`/`set_can_wb` resolves it in program order — **no CAM, no `rob_idx → vsq_id` map, no new parent state**. |
| **(unflagged)** parent §3.1 #1 said scalar `nsLsElem = 1` | parent §3.1 #1 | **R4's doubling never reached the parent's admission text.** Block §6.4/§6.5 and PSQ §8 all say 2; the parent said 1. Corrected with provenance. No ruling needed — it was simply wrong. |

## Why g-7 needed a judgment rather than a derivation

The consumer (`Rename_Block_Spec.md:334`, `inst.isStore/atomic`) covers **scalar and vector** stores
with one number, but the credit cost is **type-dependent** (scalar exactly 2; vector up to
`MaxFlowNum`). No single number is exact for both. Two candidates were weighed:

- `floor(free_credits / 2)` — exact for scalar, loose for vector. **Ruled.**
- `floor(free_credits / MaxFlowNum)` — never over-publishes, but under-reports scalars badly.

The first is sound because the **§3.1 #1/#2 asymmetry** gives the loose case a home (the NSQ parks
credit-short vector stores), and because the count is not the authoritative gate.

## Not applied (deliberate)

| Item | Why |
|---|---|
| A re-scope of §3.1 #3's "over-capacity insert is a hard raise" | Considered as option C (publish raw credits + make the credit-shortfall NACK the normal path). Rejected: it amends a hard-raise rule for a throughput gain the NSQ already provides. |
| Renaming the placeholder/anchor `rob_idx` field | Not needed — the shared-`rob_idx` property (C-12) is what makes g-10's resolution free. |

## New inconsistencies

None. The two rulings' seams were checked against their consumers/producers: `bc_free_sq_entries`'s
producer (parent §3.4) and consumer (Rename §334, Dispatch §1.2) agree on the quantity; the
`set_barrier_processed` payload `(tid, vsq_id)` is unchanged from VSQ §1.1, so the VSQ side needed no
edit beyond naming the producer.

**With this pass the LSQv2 grill list is fully closed: zero open flags across the 15 specs.**
