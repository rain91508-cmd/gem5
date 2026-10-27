# B5 — Memory Ordering / Squash / StoreSet Fidelity (independent)

**Unit owner:** main-agent (re-dispatched inline after the sub-agent rate-limit).
**Authority:** ADR 0043 §9–§11, §20 G-38–G-44, `nuke_out`/`mark_store_addr_ready` shrinks, plan-set cards 15 (V2-F3/F4); cross-cutting ADR 0035 §3 (LFST) and ADR 0042 (seqnum ban).
**Method:** per-ruling checklist — each ruling's `Homes:` taken from the A1–A4 catalogs (floor, not ceiling); for each home the live (unstruck) text was grepped and the containing row read; verdict ∈ {PRESENT-AND-CORRECT, PRESENT-BUT-WRONG-ROW, PRESENT-BUT-STALE, PARTIAL, ABSENT}.

## Per-ruling verdict table

| Ruling | Home(s) | Verdict | Deciding quote (file:line) |
|---|---|---|---|
| §9 StoreSet/MDP under cflows (per-uop LFST, CSR-gated) | StoreSetCL | PRESENT-AND-CORRECT | `StoreSetCL:18` "LFST update point = store DISPATCH … `alloc_store` writes `LFST[ssid] ← vsq_id`" |
| §9 vector MDP scope (per-cflow LFST rejected) | StoreSetCL §0 | PRESENT-AND-CORRECT | `StoreSetCL:168` "per-cflow LFST entries are **rejected** (LFST thrash)" |
| §10 AMO-DRAIN (AMO+LR+SC), RMW hook once | Block §6.3, StoreUnit §3.3, LoadUnit §3.9 | PRESENT-AND-CORRECT | `Block:537` "ordering is AMO-DRAIN (ADR 0043 §10)"; `LoadUnit:142` "AMO-DRAIN (§3.9) rides this cause" |
| §10 barrier placeholders VSQ-only + 6 companions | TestbenchInjection:92, Block §0 | PRESENT-AND-CORRECT | `TestbenchInjection:92` "ONE VSQ entry, no PSQ slot, no free-list credit" |
| §10 `translate_req.is_load` tri-state ld/st/atom_w; NC/MMIO atomic fault | LoadUnit/StoreUnit | PRESENT-AND-CORRECT | `Block:650` "NC/MMIO atomics fault (C-8)" |
| §11 TLBI stale-on-entry + epoch; violation class-pending bit | LoadQueueReplay §3.6, LoadUnit §3.10, ParentCL §20 | PRESENT-AND-CORRECT | `LoadQueueReplay:97` "`entries[i].stale` … TLBI stale-on-entry (ADR 0043 §11 / Q30)" |
| §11 addressed CBO = real PSQ entry; store admission = VSQ-free AND (credits ≥ nsLsElem OR NSQ slot) | Block §0/§6.2, PSQ, ParentCL §3.1 | PRESENT-AND-CORRECT | `Block:650` "addressed CBOs are real PSQ entries (whole-line bitmap, no data)" |
| §20 G-38 squash boundary = ROB slot; range form | ParentCL §1.2b rows 1–8b | PRESENT-AND-CORRECT | `ParentCL:151` "the boundary is a **ROB slot** … every row … takes the **range**" |
| §20 G-42 squash = MARK-AND-DRAIN (mark 1 cycle, physical free async) | ParentCL §1.2b, PSQ §3.7, VSQ | PRESENT-AND-CORRECT | `PSQ:286` "the physical free and its credit return are ASYNC per entry — §3.7's free-without-drain arm (ADR §20 G-42)" |
| §20 `nuke_out` store operand = `vsq_id`; `store_rob_idx`/`store_pc` dropped | StoreSetCL, RAW | PRESENT-AND-CORRECT | `RAW:67` "`nuke_out` is registered so the parent's violation arbitration (W9) sees stable inputs" |
| §20 `mark_store_addr_ready` SHRINKS to `(vsq_id)`; `ssid`/`storeSetHit` DELETED | StoreSetCL §3.3 | PRESENT-AND-CORRECT | `StoreSetCL:115` "The LFST table is **not** modified here … `ssid` is not needed for this" |
| V2-F3 `clear_lfst` unconditional | StoreSetCL §3.4 #2 | PRESENT-AND-CORRECT | `StoreSetCL:122` "**`clear_lfst` (normative, unconditional):** … **No gate of any kind**" |
| V2-F4 strict mode | StoreSetCL §3.5 | PRESENT-AND-CORRECT | `StoreSetCL:23` "strict load waits for **ALL** older stores' addresses" |
| ADR 0042 seqnum ban (functional key) | all LSQv2 | HONORED + 1 MINOR | `Block:314` "seqnum … never a functional match key"; equivocation at `VirtualStoreQueue:37`/`ParentCL:155` |

## Severity-ranked findings

**[MAJOR] B5-1 — ADR 0035 §3 "LFST clear at translation" supersession is not explicitly recorded.**
ADR 0035 (Status: **Accepted**) Decision 3 mandates *"LFST clear at store address translation"* — invariant `LFST valid ⟺ store dispatched but not yet translated`, cleared at `set_phys_addr`/`fsm='translated'` (`0035-lfst-reverse-0024-d5.md:54-55`). The LSQv2 `StoreSetCL` spec clears LFST **only** at squash (`§3.4 #2`) and `free_store` (`§3.4 #5`) and **never at translation**; `mark_store_addr_ready` (fired at `write_addr`/STA) explicitly does NOT touch LFST (`StoreSetCL:115`). The spec cites only "ADR 0035 addendum" (the V2-F3 fix, `StoreSetCL:22,122`), **not** an explicit supersession of ADR 0035 §3's clear-at-translation mandate. Under the ADR-supersession iron rule ADR 0043 implicitly wins, and the new behaviour is conservative-correct (LFST stays valid longer ⇒ loads wait longer ⇒ safe), but a reader cannot tell from the spec that ADR 0035 §3's *clear point* was deliberately relocated. **Fix:** add one sentence at `StoreSetCL §3.4` (or §0) stating ADR 0043's cflow model relocates the LFST clear from translation-time to squash/free-store-time, superseding ADR 0035 §3's clear point while keeping ADR 0035's dispatch-populate point.

**[MINOR] B5-2 — seqnum "authoritative key" wording equivocation.**
`VirtualStoreQueue:37` and `LSQParentCL:155` call `youngest_seqnum` "the authoritative key" while equating it to youngest `rob_idx`. The functional walk (`VirtualStoreQueue:123`) is actually rob-keyed ("Walk VSQ entries … while the entry's `rob_idx` is covered … (rob-keyed, per `youngest_seqnum`)"). The set-wide seqnum ban is otherwise honoured everywhere (`Block:313-314,653`; `MergeBuffer:66` "Functionally inert"; `VirtualLoadQueue:121` "diagnostic mirror … ignored functionally"). **Fix:** reword VSQ:37/ParentCL:155 to "the port carries `youngest_seqnum` as a diagnostic mirror of the head instruction's youngest `rob_idx`; the functional key is `rob_idx`."

**[NIT] B5-3 — `seqnum` still appears in the frozen `commit_loads`/`commit_stores` port signature.**
`Block:290` `(tid, youngest_seqnum, retire_pos)` is the v1-frozen commit interface. It is correctly labelled diagnostic and has no freeing effect on the load side (`VirtualLoadQueue:116-121`). No action beyond B5-2's rewording.

## Cross-cutting checks

- **Single squash fan-out authority:** ParentCL §1.2b rows 1–8b are the sole normative squash fan-out; 13 child specs receive via those rows. No child declares a competing squash protocol (verified via the §1.2b read + child §1.1 scan).
- **StoreSetCL vs LoadQueueRAW nuke path:** `StoreSetCL.squash` → `clear_lfst` (predictor state) is a *different mechanism* from `RAW.nuke_out` (memory-ordering violation → IEW squash). Not duplicated; both are correct and distinct (RAW:144 "Out of scope: … StoreSet internals").
- **seqnum functional-key sweep (independent re-run):** grep for `seqnum` across all 15 `LSQv2_*.md` shows every live hit is either (a) a `seqnum`-ban statement, (b) a diagnostic/pass-through port field (`youngest_seqnum`, MergeBuffer `alloc_slot` carrier, `g-V8`), or (c) the StoreSet `producer_sq_idx`/LoadUnit `ss_dep.sq_idx` consumer-side *names* (aliased to `vsq_id` at §0). **No live functional seqnum comparison or ordering key survives.** ADR 0042 is satisfied.
