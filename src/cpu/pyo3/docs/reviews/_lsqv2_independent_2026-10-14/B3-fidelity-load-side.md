# B3 — Load-Side Fidelity (VLQ / LRQ / RAR / RAW / forwarding)

**Unit:** B3 (independent) · **Scope:** ADR 0043 §4, §6a, §12 R3, §14 G-1/G-4, §20 G-10/G-11/G-14/G-16/G-20/G-30/G-33/G-34/G-36/G-37/G-41/G-44/G-48/G-49
**Target:** the 15 `LSQv2_*.md` under `src/cpu/pyo3/docs/block_spec_cl/`
**Method:** per-ruling · `Homes:`-driven · LIVE text only · row-level
**Date:** 2026-10-15

## Findings (severity-ranked)

```
[MINOR] §20 G-38 | LSQv2_VirtualLoadQueue_SubBlock_Spec.md:36 | `cancel_after(tid, boundary_rob_idx, boundary_pos, include)` spells the third field `include`, while every other load-side squash port (RAR §1.1, RAW §1.1, LRQ §1.1, MergeBuffer §1.1) spells it `include_inst` — a G-38 token divergence at the fan-out order-1 row.
[MINOR] §4 / I16 | LSQv2_LSQParentCL_SubBlock_Spec.md:57 | W3 names only the RAW query P1 I16 site and states the PSQ `forward_query` key without naming it as a guarded site, so A1-13's "every spec states two" site-count predicate has nothing to count at that row (Block §0 I16=2, LoadUnit §0=2, RAW §0=2 all pass).
[MINOR] §20 G-33 | LSQv2_MergeBuffer_SubBlock_Spec.md:67 | the declared `must` MergeBuffer §3 home carries zero `LQIdW` tokens — `entry_id` is compared by equality, not age, so Gate 4's `lq_idx ⇒ LQIdW` grep has no hit in a home the catalog requires.
[MINOR] §20 G-44 | LSQv2_MergeBuffer_SubBlock_Spec.md:99 | the declared `must` MergeBuffer home (§3.1 #3(iii)/§6/§8 #11) states no `head-authorization` and no NC-at-ROB-head rule; the `¬isCacheable` arm it names was re-scoped by G-43 onto the re-write comparison, leaving G-44's MergeBuffer obligation unstated.
[NIT]  §20 G-4 / G-38 | LSQv2_Block_Spec.md:649 | Block §7 says G-4's surviving carve-out (the LRQ kill filter's per-cflow identity) is "asserted on its own (LRQ §3.5)", but LRQ §3.5 keys on `uop.lq_idx` in the `lq_snap` range — uop-granular, G-38's form, not the pair form Block §7 names.
[NIT]  §20 G-14 | RAR:129 / RAW:129 | the FL-2 drain row is verbatim triplicated in LQSupport:128, RAR:129 and RAW:129; only LQSupport §1.1/§3 states the mechanism, the two copies are cross-reference boilerplate.
[NIT]  §20 G-38 | RAR:29/RAW:31 and RAR:44/RAW:46 | the duplicated W13 and `squash_cancel` rows differ only in the internal pointer (§3.3 vs §3.2) — correct per-queue, but a merge that does not rewrite the pointer mis-points one file.
```

## RAR / RAW duplication

**(a) Normative or boilerplate?**
Three of six pairs are normative, not boilerplate: `RAR:44/RAW:46` is the `squash_cancel` **port row** (the G-38 range form, the membership law, the G-42 mark-vs-free semantics) — the interface contract itself. `RAR:29/RAW:31` is the **W13 order-4 §0 bullet** (the same law, its rationale and its struck G-4 pair). `RAR:99/RAW:100` is the **§3 entry-freeing preamble** (G-42's logical-death-at-the-mark statement plus FL-2). `RAR:164/RAW:161` is a **§6 test obligation**. Two are pure boilerplate: `RAR:129/RAW:129` is the FL-2 drain row (verbatim triplicated with LQSupport:128 — the ruling's own home; the two copies are cross-reference furniture), and `RAR:185/RAW:206` is a **section heading** (byte-identical). So ~140 words (`RAR:129`) + 12 words (`RAR:185`) are boilerplate; ~525 words across the other four pairs are normative.

**(b) Deliberate divergences inside otherwise-identical blocks — a merge WOULD silently drop them: yes, three.**
1. `RAR:99` vs `RAW:100` — RAR carries the clause the merge would lose: "*§3.4's `match_mask` reads `allocated[i]`, so a marked registration can never match*" — RAR's **match site** is its own §3.4 query, and that clause is the mechanism instantiating G-42's "dead to every test" for RAR. RAW's counterpart has no inline clause (it names §3.3's P0 gate / P1 match / §3.1's fold at §3.2 #2 instead). RAW also has **four** free arms (`#1/#3/#4`); RAR has **three** (`#1/#3`) — because RAW #4 is the `sq_snap` liveness-gate release and RAR #4 lives at §3.3's gate paragraph, not as a numbered free arm. Merge on either text silently deletes RAR's match-site clause or RAW's fourth arm.
2. `RAR:164` vs `RAW:161` — the two rows share ~136 words of the G-38 squash test and then diverge into per-queue content on BOTH sides: RAR's "*in-flight queries of squashed cflows drop their responses (LoadUnit suppresses)*" (RAR's `resp[slot].violation` is a registered s2→s3 response with a G-37 staging deferral, so a squashed cflow's deferred response must be dropped) and RAW's "*revoke frees exactly the entries named by the `register` response's `alloc_id` (§1.2 — H17…)*" plus "*willRevoke masks a same-cycle revoke from P0*" (RAW's `resp[slot].alloc_id` is the H17 producer and its P0 has a willRevoke mask). Neither is expressible in the other's file — a merged row drops one mechanism.
3. `RAR:185/RAW:206` (the heading pair) hides a real structural divergence one row down: RAR states `[g-12]` at **both** §0's R4 bullet **and** §7's R4 row; RAW states it at **§7's table row only** (RAW §0 has no R4 bullet). A merged `[g-*]` table loses RAR's §0 half.
The remaining two pairs (`RAR:29/RAW:31`, `RAR:44/RAW:46`) diverge only in the internal section pointer — **§3.3 vs §3.2** — which is correct per-file (RAR's free law is §3.3, RAW's is §3.2) but is invisible in a merge.

**(c) Merge proposal.**
A shared **"load violation queue — common scaffolding"** section (home: `LSQv2_LQSupport` §3-bis, or a new §0-common block both files transclude) would contain exactly: (i) the W13 order-4 squash law in the G-38 range form (`boundary_rob_idx` + `include_inst`, `≥`/`>`) with the G-42 mark-vs-free semantics and the struck G-4 pair; (ii) the `squash_cancel` port row with payload `(tid, boundary_rob_idx, include_inst)`; (iii) the FL-2 per-drained-slot drain rule (moved; LQSupport:128 already is it — RAR/RAW/RAR:129/RAW:129 become one cross-ref); (iv) the shared `revoke` port (ids ≤ `LoadPorts`, producer = this structure's own `resp[slot]`); (v) the `lrq_idx` housing-entry law and the `uop_idx` payload-pass-through (G-38's demoted role); (vi) the common §7 delta table skeleton.
Per-queue deltas that MUST stay local — the merge is not free of them:

| Delta | RAR | RAW |
|---|---|---|
| age key space | `lq_idx` at `LQIdW` (VLQ) | `sq_snap`/`vsq_id` at `VSQIdW` (VSQ) |
| query driver + key | load s2 self-query, 16-bit hash | store `store_addr_writeback`, 24-bit `paddr[27:4]` + mask |
| FreeList / `num_w_delay` | non-prealloc, 1 | prealloc, 2 (+ the G-36 same-pass bypass) |
| response | `(alloc_id, violation)` | `(alloc_id, nacked)` (H17) |
| free-arm count | 3 (`#1/#3` + §3.3's gate) | 4 (incl. #4 stale-target release) |
| match-site death clause | §3.4 `match_mask` reads `allocated[i]` | §3.3 P0 `allocated[i]` gate / P1 / §3.1 fold |
| staging | `rar_p0`, `RarP0Slots ≥ LoadPorts`, `resp` staged | `nuke_pipe.p0[]`, `P0Slots`, `p0_occupied`/`p0_age` |
| squash response handling | in-flight queries drop responses | willRevoke masks same-cycle revoke |
| `[g-12]` statement | §0 R4 bullet + §7 row | §7 row only |
| free-law pointer | §3.3 | §3.2 |

**Is the RAR/RAW split justified? YES — by mechanism, not history.** They are different XS structures (§7.2 vs §7.3) and every load-bearing axis differs: different age space (VLQ vs VSQ), different query driver (load s2 vs three store fire sites), different CAM key width (16 vs 24 bit), different FreeList mode and `num_w_delay`, different response payloads, different detection latency (2-cycle vs P0–P3), opposite repair semantics (`flushAfter` preserves the querying load and squashes strictly younger; `raw_nuke` squashes from the violating load's own instruction inclusive). They share only the *scaffolding* (ports, FreeList, squash law, drain rule, `lrq_idx` housing) — which is exactly the mergeable part above. **Keep two files; merge the scaffolding, not the mechanisms.**

## Verified PRESENT-AND-CORRECT (no finding)

§4 (PSQ §3.3 uniform `{line PA, 64-bit bitmap}`, I16 at-P1/forward-CAM, no-merge, `C_SMF` wake on promote-or-drain) · §6a (VLQ per-uop at dispatch / LRQ per-cflow at generation, `LRQSize` untied) · §12 R3 (LRQ:40 generation birth edge, s3 `enqueue` = fate only, `free_count ≥ k`) · §20 LRQ `scheduled` (LRQ:86 set at birth, cleared at s3 fate, `pass_in_flight` companion) · §14 G-1 (PSQ §3.9 deferred fire, 13× "once per (cflow, epoch)", `tlb_miss` struck, `has_exception` vacuous) · §20 G-10/G-30 (LRQ:98/166 re-arm ON THE MARK, epoch-compare out of the wake condition; Parent W16/§2 bump-at-the-mark-before-latch, one quantity becomes two) · §20 G-11 (ii)+(iii)(iv)(v)+G-11a (LRQ:95 `tlb_hint_id := lrq_idx` with no table; PSQ §1.3/§2 `tlb_txn` 2^n, full ⇒ RETRY, alloc at issue) · §20 G-16 (PSQ:90 and LRQ:162 — held until matched-and-dropped, never recycled on kill) · §20 G-20 (LoadUnit §1.2/§3.1 stamp and echo, `ReqTagW` unchanged, G-16-extended) · §20 G-14 (Block §2.3/§2.6 + LQSupport §1.1/§2/§3, incl. the `LRQSize % free_width == 0` constraint on the same row) · §20 G-33 (Block §2, RAR, LRQ, VLQ, StoreSetCL's `VSQIdW` storage correction) · §20 G-34 (LRQ:40/89/71 `{cluster_id, iq_local_id}` + the queued-never-dropped rate) · §20 G-36 (RAW:112 P0 = CAM ∨ same-pass `register`; the `staNukeQueryReq` "no behavioural gap" claim RETRACTED at §5) · §20 G-37 (RAR:79/119/160 `rar_p0`, staged never dropped; the §110 self-declared CONTRADICTION struck and replaced) · §20 G-41 (LoadUnit §1.2/§2/§3.3/§4 s3 `cflow_hint` match against `pass.lrq_entry_id`; TB §4 echo) · §20 G-44 (Block §0 I11 amended at :23/:74; LoadUnit:90 `head-authorization`; TB §3) · §20 G-48 (VLQ:94 hold + LRQ:162 `lq_free_edge`; MergeBuffer §3.1 #1 demoted to defense-in-depth) · §20 G-49 (MergeBuffer:119–124 no-access stands / no-value-write STRUCK; §3.5 + `test_vstart_resume.py`).
