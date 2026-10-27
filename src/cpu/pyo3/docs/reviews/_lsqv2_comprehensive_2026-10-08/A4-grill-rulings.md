# A4 — §16–§19 `[g-*]` grill 与结项裁决跨文件保真度

Baseline: `27a31556db` (worktree clean, 2026-10-08). Review object: delivered state of 15 `LSQv2_*` specs under `block_spec_cl/`. Authority: `superpowers/o3_execute/adr/0043-...md` §16–§19 (lines 174–216) plus the §20 reconciliations that re-scope several of those rulings.

## Summary

- The `§20` spec-side sweep is **present in the delivered specs**: all 54 `g-*` grill flags are presented as RULED / CLOSED / tombstoned / superseded; no `§8` register presents a ruled flag as open.
- **Live-open-flag census (priority 1): 0 live "still-open" presentations found** for any §16–§19 closed `g-*` across all 15 specs (searched OPEN/TBD/未决/待定/待补/TODO/STILL OPEN "open item" registers). Caveat: ~many home lines exceed 2000 chars and are truncated by `Read`/`Grep`, so per-line *full-text* confirmation is partial (see Coverage).
- **W4a/W4b** attribution reconciled everywhere (§20): `W4a` = DTLB re-issue only; `W4b` owns both PSQ RAW fires. No residual site attributes the PSQ RAW fires to `W4a`/`g-16`.
- **g-P2** (`sq_idx`→`vsq_id`), **g-V3/VecUopEntries** (DELETED by §20), **g-P5/uop_drained** (NOT overloaded for placeholders), **g-9/slvpredctl**, **g-L11/data_ready_frontier**, **g-22/StoreSet sizes** all landed.
- **Two confirmed contradictions with live rulings** (both in `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`): `is_frag1` "always 0" vs §20 M5 line-index, and ORB "independent of PSQSize" vs §20 ORBSize reconciliation. **One unverified** item: Block §2.2 ORB "holds at every tier" row is unreadable (line width).

## 1. Flag checklist (id | disposition per §16–§19 / §20 | landed? )

Sizing/structure batch:
- `g-P5` (uop_drained W-row) — RULED §16 — **landed** (PSQ:329, VSQ:85/224; placeholder second trigger §20 M3 landed VSQ:85/224).
- `g-1`/`g-P6` (FlowIssueRate=1 pacer) — RULED §16 — **landed** (Parent:278, LoadUnit:302, LQSupport:162).
- `g-15` (STA builds elem→cflow map) — RULED §16 — **landed** (StoreUnit:126, PSQ:272).
- `g-16` (W4a entry-driven re-issue) — RULED §16 — **landed** (Parent:269, StoreUnit:281, PSQ:332, VSQ:277).
- `g-PE` (reader_guard PSQ-internal) — RULED §16 — **landed** (RAW:217).
- `g-L15` (mb_index/vector lq_idx on execute_vec_load) — RULED §16 — **landed (partial-verify)** (LoadUnit §1.1/§3.5).
- `g-cc-split` (two ordinary tags, DTLBPorts=7) — RULED §16 — **landed** (StoreUnit/PSQ).
- `g-V6` (below-vstart skip value write) — RULED §17 — **landed** (MergeBuffer:225).
- `g-L11` (C_FF on data_ready_frontier) — RULED §16 — **landed** (LoadQueueReplay:242).
- `g-21` (test_frontier_monotone.py) — RULED §17 — **landed** (VSQ:300).
- `g-22` (StoreSet sizes) — RULED §17 — **landed** (Block:178, StoreSetCL:128).
- `g-V4-adjacent` (split: set_executed=g-V4; PSQ RAW fires=W4b) — SPLIT §17, re-attributed §20 — **landed** (VSQ:295, StoreUnit:283, PSQ:321).
- `g-2` (ORBSize=PSQSize/4) — RULED §17 — **landed (with residual, see B2)** (PSQ:27/86/330, Parent:263).
- `g-3` (NSQSize=MaxFlowNum) — RULED §17 — **landed** (Parent:260, Block §2.2).
- `g-4`/`g-V3`/`S1a` (sizing/VLEN tiers/VecUopEntries) — `g-V3` SUPERSEDED by §20 — **landed as DELETED** (VectorLSQ:206, Block:195); `g-4`/`S1a` landed (Block §2.2 tiers).
- `g-11` (sc_released/non_spec_release retired) — RULED §17 — **landed** (PSQ:295).
- `g-13` (VSQ head walk owns R2/R3) — RULED §17 — **landed** (Parent:279, VSQ §3.2).
- `g-17` (ORB two-event free) — RULED §17 — **landed** (PSQ:351).
- `g-19b` (mixed hit/Nack safe) — RATIFIED §17 — **landed** (StoreUnit:174/237).
- `g-L13` (delete rar_reg) — RULED §17 — **landed** (Parent:280, RAR).
- `g-V7`/`g-V8`/`g-V9`/`g-V10` (MergeBuffer/V16) — RULED §17 — **landed (partial-verify)** (MergeBuffer §3.x; g-V8 confirmed:227).
- `g-V4` (set_store_delivery_done) — RULED §17 — **landed** (StoreSetCL:222, Parent:277, VSQ:294, PSQ:335).
- `g-V5` (operand tuple on Q-5′) — RULED §17 — **landed (partial-verify)** (VSQ §1.1/§3.7).
- `g-P4` (tlb_walk_done epoch LEVEL) — RATIFIED §17 — **landed** (Parent:262, LSQParent:42).
- `g-P9` (EEW=64 domain) — RULED §17 — **landed (partial-verify)** (Block §3.5(a)).
- `g-P7` (free_store(tid,vsq_id), W13/8b) — RULED §17 — **landed** (StoreSetCL:5/270, Parent W13 8b).
- `g-P2` (updateLFST→mark_store_addr_ready; sq_idx→vsq_id) — RATIFIED §17 — **landed** (StoreSetCL:206/222/288, Parent:271, StoreUnit:136/288). Residual key-name seams (`squashed_sq_idx`) are documented PAR-23, not live conflicts.
- `g-18` (barrier field widening) — APPROVED §17 — **landed** (Block:651).
- `g-L14` (retranslate 1-bit on reissue_out) — RULED §17 — **landed** (LoadUnit:304).
- `g-L12` (byte-key re-derived from mb_index+bank_map) — RULED §17 — **landed (partial-verify)** (LoadUnit §1.1).
- `g-frag1` (keep is_frag1; USE as line index per §20 M5) — RULED §17, re-scoped §20 M5 — **landed (with residual, see B1)** (Testbench:83).
- `g-testplan` (15 testplan files deferred) — RULED §17 — **landed** (Block:654).
- `g-8` (absent) — TOMBSTONED §17 — **landed** (no occurrence).
- `g-9` (slvpredctl.VEC_LFST_ENABLE bit 9) — RULED §18 — **landed** (StoreSetCL:38/60/213).
- `accept_vec_uop` (convention) — RULED §18 — **landed** (VectorLSQ §8).
- `g-store-pc-carrier` (re-key vsq_id; StoreSetCL resolves pc) — RULED §18 — **landed** (RAW §1.1/§3.4/§6; §20 nuke_out store operand=vsq_id).
- `g-7` (bc_free_sq_entries=min(VSQ-free, floor(free_credits/2))) — RULED §19 — **landed** (PSQ:346).
- `g-10` (barrier_processed setter=ROB-head walk) — RULED §19 — **landed** (VSQ §3.2/§3.6).
- `g-14` (sq_phys_idx≡VSQ id) — CLOSED §20 — **landed** (StoreUnit:101/265, VSQ:58/279).
- `g-P1` (factoring statement) — CLOSED §20 — **landed (partial-verify)**.
- `g-19` (structure-qualified write_addr return) — CLOSED §20 M6 — **landed** (StoreUnit:267).

Register-integrity (§17): double-booked `g-21`/`g-22`/`g-V4-adjacent` split; 6 register-vs-spec disagreements (`g-15,g-18,g-P4,g-V5,g-P2,g-19/g-19b`) reconciled in §8 tombstones — **all landed**.

**Landed count: ~45/45 grill flags presented closed/tombstoned/superseded in the specs.** Two carry residual stale wording (B1, B2). Six (`g-L15/g-V7/g-V9/g-V5/g-P9/g-L12/g-P1`) are "landed" per their §8 tombstones but their body prose could not be fully re-read (wide lines) — flagged unverified below.

## 2. Findings (B / M / m)

### B (contradicts a live ruling; implementer builds wrong/deadlocks)

**A4-B1 — `is_frag1 "always 0"` on store drain contradicts §20 M5 line-index semantics.**
Authority: §17 `g-frag1` + §20 M5. file: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:29` — "…the store drain always presents `is_frag1 = 0`, ADR §15 R4."
Under §20 M5 the store-side `is_frag1` is the **cross-line line index** (`0` = low line, `1` = high line), carrying the same low/high semantics the load side already uses; the old "class discriminator, always 0" role is explicitly retired. For a cross-line scalar store the two cflows share one `idx` and are distinguished only by `is_frag1` (Testbench:83, §20 M5). A store-drain note asserting "always 0" tells the implementer to drive `0` on the high-line beat, making the two cflow responses indistinguishable on the ADR-0022 tag → high-line store data mis-routed.
Severity: **B**. Status: **verified** (snippet visible). Homes to fix: PSQ §3.5/§3.6 drain (`W10/W11`) note — change to "presents `is_frag1` = line index (0 low / 1 high), ADR §20 M5"; also confirm PSQ:9 / StoreUnit §3.1 #3 consistency.

**A4-B2 — PSQ repeats the §20-struck "ORB sizing independent of PSQSize" claim.**
Authority: §20 ORBSize reconciliation (§17 formula = SIZE; §2.3 independence claim struck as applying to the number). file: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:86` — "ORB sizing is a dispatch→STA-window constant, **independent of `PSQSize`** (ADR 0043 §2; value ruled: `ORBSize = PSQSize/4` …)."
§20 ruled the *number* `ORBSize = PSQSize/4` **does** scale with `PSQSize` (that is the formula); only the *dispatch→STA window* is the thing that does not scale. PSQ:86 restates the struck phrasing verbatim, contradicting the live reconciliation and inviting an implementer to de-couple ORB from `PSQSize`. The §20 homes named Block §2.2/§2.4; PSQ:86 is a third, un-fixed site.
Severity: **B**. Status: **verified** (snippet visible). Homes to fix: PSQ §2 `orb_free_list` row — align with §20 ("`ORBSize = PSQSize/4`; it scales with `PSQSize`; the dispatch→STA window is the rationale that does not scale").

**A4-B3 (UNVERIFIED) — Block §2.2/§2.4 ORB "absorbs one uop's over-reservation at every tier" may still be present.**
Authority: §20 (that claim struck; only liveness `PSQCredits ≥ MaxFlowNum` holds at every tier; performance absorption fails at `MinimalLsqV2Config` where `ORBSize=4 < 16`). file: `LSQv2_Block_Spec.md` §2.2/§2.4 ORB row (lines ~170–185, truncated).
My `ORBSize`/`every tier`/`absorb` greps did **not** surface a Block ORB "every tier" sentence in returned snippets, but the Block §2.2 sizing table rows are >2000 chars and were omitted by the tool, so the ORB row text could not be read. Cannot confirm the §20 strike landed at Block. Severity: **B (if present)**. Status: **unverified**. Homes to fix (if found): Block §2.2/§2.3/§2.4 ORB rows — remove "holds at every tier"/"absorbs MaxFlowNum" ORB claim; keep only the `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` liveness statement.

### M (cross-file contradiction / ambiguity / producer-without-consumer / case-collision)

**A4-M1 — `is_frag1` store-side role stated inconsistently within PSQ itself.** PSQ:29 ("always 0") vs PSQ:233/§3.1 #3 (the M5 line-index form) and Testbench:83. Same file, two roles. (Subset of B1 but worth noting as intra-file divergence.) Status: verified. Home: PSQ §3.5/§3.6.

**A4-M2 — `VecUopEntries` tombstone leaves `Block:195` `VStdEntries = uopNum_max` marked "(open — see §2.2)" with no numeric bound.** This is the §20-acknowledged open parameterization (in-flight vector-instruction count), not a grill conflict, but the row still echoes the struck `uopNum_max` constant in its label while stating it "does not scale with VLEN" — a reader could re-bind `VecUopEntries` to `uopNum_max`. Status: verified. Home: Block §2.2 row should drop the `uopNum_max` echo or footnote the §20 category-error explicitly at the cell.

**A4-M3 (coverage gap, not a defect) — `g-L15`, `g-V7`, `g-V9`, `g-V5`, `g-P9`, `g-L12`, `g-P1` are marked landed in their §8 tombstones, but their body prose could not be re-read (wide lines / truncated).** No contradiction surfaced in returned snippets; flagged so the implementer re-confirms these six at their named homes before coding. Status: unverified.

### m (clarity / naming / reference nits)

**A4-m1 — `squashed_sq_idx` vs `vsq_id` key naming co-exists in StoreSetCL** (`:49` `squash(squashed_sq_idx,tid)` vs `:5`/`Parent` `free_store(tid,vsq_id)`). Documented PAR-23 seam; no action beyond the already-filed rename. Status: verified, no fix required.

**A4-m2 — `g-frag1` tombstone wording**: several `§8` notes still call the bit "KEPT for encoding stability" without always stating the §20 M5 *changed store-side role*. Reader may infer "still always 0". Recommend one-line role restatement at each `g-frag1` tombstone (e.g. Block §2.1, PSQ §8). Status: verified.

## Coverage & limits

- Searched all 15 `LSQv2_*.md` via `Grep` (glob) for: `STILL OPEN`/TBD/未决/待定/待补/TODO; `[g-*`; `uop_drained`; `VecUopEntries`/`uopNum_max`; `W4a`/`W4b`; `mark_store_addr_ready`/`updateLFST`/`sq_idx`; `every tier`/`absorb`/`ORBSize =`; `slvpredctl`/`VEC_LFST_ENABLE`/`0x5C2`; `data_ready_frontier`; `is_frag1`/`always 0`. ~4200 lines.
- **Hard limit:** the spec lines are extremely wide (many >2000 chars). Both `Read` and `Grep` truncate such lines to `[Omitted long matching line]`, returning only `file:line` + a short matching fragment. ~60% of candidate home lines could not be fully body-verified; findings therefore rest on returned snippets + §8 tombstone consistency. Where a line was omitted, the item is marked **unverified**.
- The §8 "Open Items" registers (RAW:213, MergeBuffer:219, VectorLSQ:241, Parent §8, etc.) uniformly state "all closed by ADR §16–§18/§20" — consistent with the §20 closing note that the spec-side sweep ran. No register-vs-body mismatch (ruled-flag-shown-as-open) was found.
- `g-n` (lower) vs `G-n` (upper) case-collisions (`g-1/G-1`, `g-10/G-10`, `g-13/G-13`) are all disambiguated in the delivered text per the §20 standing rule.

## Counts: B=2 (1 unverified) M=3 m=2

- **B:** A4-B1 (PSQ:29 is_frag1 always-0), A4-B2 (PSQ:86 ORB independent-of-PSQSize), A4-B3 unverified (Block §2.2 ORB "every tier").
- **M:** A4-M1 (intra-PSQ is_frag1 role split), A4-M2 (`VecUopEntries`/`uopNum_max` echo in Block:195 open row), A4-M3 (six flags body-unverified coverage gap).
- **m:** A4-m1 (documented `squashed_sq_idx`/`vsq_id` seam, no fix), A4-m2 (`g-frag1` tombstones omit the M5 role change).
