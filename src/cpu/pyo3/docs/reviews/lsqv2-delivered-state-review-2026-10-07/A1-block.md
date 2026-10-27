# A1 — `docs/block_spec_cl/LSQv2_Block_Spec.md` (the normative core)

**Scope reviewed.** All 747 lines of `LSQv2_Block_Spec.md` (§0 concepts/invariants, §1 scope, §2 parameters, §3 interfaces, §4 sub-block map, §5 memoryType, §6 flows, §7 validation, §8 v1-delta/register, §9 CL conventions) against **ADR 0043 §1–§20 end to end** and against the three plan-sets (`2026-10-02-plan-set-lsq-v2.md`, `2026-10-02-plan-set-lsq-v2-spec-set.md`, `2026-10-03-plan-set-lsq-v2-refinement.md`). Where a ruling's mechanism home is a sibling, the sibling was grepped and the matching window read (PSQ, VSQ, LoadUnit, StoreUnit, MergeBuffer, VectorLSQ, parent, RAW, LRQ) to confirm whether the defect is Block-only or set-wide.

**Method.** Read the ADR §1–§20 in full and extracted ~130 normative requirements; read `LSQv2_Block_Spec.md` in full in line windows (`awk NR==n` / Read with offset); swept the file and the 14 siblings for: `STILL OPEN`, every `[g-*]`/`[GAP *]` token, `M1`–`M6`, `uop_drained`/`second trigger`, `has_mask`/`has_exec_context`, `VecUopEntries`, `sta_done` + its clear sites, `write_addr`/`write_data`/`reserve_credits`/`nuke_out`/`mdp_wakeup` signatures, every `§x.y` and `W<n>` citation, every relative `.md` link, the §7 sweep counts (re-measured with `grep -o | wc`), and recomputed **every** §2 constant at both sizing tiers. No test/build/python was run (documents-only review per the brief).

---

## 1. Verdict tally

| Verdict | Count |
|---|---|
| **APPLIED** | 68 |
| **PARTIAL** | 12 |
| **MISSING** | 3 |
| **CONTRADICTED** | 2 |
| **OVERCLAIM** | 5 |
| **N/A** (no Block-side site; mechanism homed elsewhere) | 17 |
| **Total requirement rows** | **107** |

Headline: **§2's arithmetic is correct at every tier; `VecUopEntries` is genuinely deleted; the §8 register presents no ruled flag as open.** The three serious defects are (i) ADR §20 **M3** has *no* Block-side text although Block §8 asserts it does, (ii) **`sta_done` is set and never cleared on the normal path**, which reopens M1's own hole on every VSQ-id reuse, (iii) the **`has_mask`** name survives in three live Block rows against MergeBuffer's deletion of it.

---

## 2. S1 findings (an implementer builds the wrong hardware)

### R-1 ADR §20 **M3** (the placeholder free edge) has NO Block-side text — MISSING, S1

- **Requirement (ADR §20 M3):** the VSQ FREE/DEALLOC step takes **two triggers** — `uop_drained` for drainable entries **and the RETIRE edge for an entry with no cflow link list**, whose free condition (link list drained ∧ freed ∧ ORB-empty) is vacuously satisfied. Homes named: `VSQ §3.2 #1a/§3.6 #4`, `PSQ §3.5`.
- **Home checked (Block's own claim):** `LSQv2_Block_Spec.md:716` asserts "**M2/M3/M6** are the other three of the six MECH items … their Block-side text is **the §0 `PSQCredits` row, §2.6's single-owner bullet and §8's §15 R1 row**".
- **What the text says:** none of those three carries M3. Set-wide in this file: `uop_drained` = **0 occurrences**, `second trigger` = **0**, `retire edge` = **0**. The §8 §20 table (`:718`–`:727`) has rows for M1, M4, M5, ORBSize, M2, M6, `ls_insts[]`, `elem_to_cflow` — **no M3 row**. The only occurrence of the token `M3` outside `:716` is nothing at all (`grep -c M3` = 1).
- **The flows state the pre-ruling single-trigger rule as live:** `:507` "the VSQ entry **frees** at its separate condition — whole cflow link list **drained ∧ freed** (and its ORB residency empty)"; `:535` "the entry **frees** only at whole-link-list **drained ∧ freed ∧ ORB-empty**"; `:539` companion (4) "a processed barrier retires with its `rob_idx` — **no pop exists**" — which is exactly the hole M3 exists to close, stated with no fix.
- **Consequence:** an implementer walking §6 (the normative end-to-end flows) builds a single-trigger FREE step; a FENCE / aq-load placeholder has no cflow link list, so no pop ever fires its free → `allocated` sticks, `vsq_free` never returns → **128 FENCEs wedge dispatch permanently** — ADR §20 M3's own failure mode.
- **Sibling status:** **VSQ is fully applied** (`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:9`, `:17`, `:48`, `:106`, `:129`, `:197`, `:209`, `:257`, `:292`, `:310`; PSQ:9). The defect is **Block-only**, and Block is the file §7/§8 point implementers at.
- **Suggested fix:** add an M3 row to §8's §20 table, restate the two-trigger FREE at §6.2 step 6 / §6.4a step 5 / §6.5 companion (4), and correct `:716`'s three-name mapping.

### R-2 `sta_done[vsq_id]` is SET at `write_addr` and CLEARED only by `redirect_clean` — the M1 hole recurs on VSQ-id reuse — MISSING, S1

- **Requirement (ADR §20 M1):** "`sta_done` … the PSQ sets `sta_done` on the VSQ entry at the `write_addr` edge … and both facts read **false until it is set**." The mechanism must make a **pre-STA** entry HOLD on *every* occupant of a VSQ id, not just the first.
- **Home checked:** `LSQv2_Block_Spec.md:45` (the `sta_done` row), `:244` (fact-production assert), `:570`/`:571` (the M1 test obligations); producer side `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:77`, `:130`, `:260`; clear site `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:220`.
- **What the text says:**
  - Block `:45` — "`sta_done[vsq_id]` is a **PSQ-owned** per-VSQ-entry fact, **set at the `write_addr` edge** … and **clear until then**." "Clear until then" describes the *initial* state only; nothing states a clear on FREE/dealloc or at the admission edge.
  - PSQ `:77` — "**SET** by this structure at the `write_addr` edge … It is one bit per in-flight uop here." No clear named.
  - PSQ `:122` (`reserve_credits`, the admission edge) — "this structure latches **the reservation in `nsLsElem_resv[vsq_id]`**" — the admission edge latches the *reservation*, **not** `sta_done`.
  - PSQ `:260` (intra-pass order) — "`sta_done` set … on the call that begins a uop's allocation"; no clear step.
  - The **only** clear in the whole set is PSQ `:220`: "clear `allocated/addrValid/dataValid/…`, free the entries, **and clear that uop's `nsLsElem_resv[vsq_id]` / `sta_nsLsElem[vsq_id]` / `sta_done[vsq_id]` records**" — i.e. the **cancel/redirect** path only. A set-wide sweep for `sta_done` ∩ {clear, reset, free, dealloc, admission, dispatch, reuse, recycle} returns only `PSQ:220`, `PSQ:9`, `parent:250`.
- **Consequence:** a store A occupies `vsq_id = k`, reaches STA (`sta_done[k]=1`), drains, frees; the VSQ recycles `k` to store B. B is born with `sta_done[k]=1`, so `cflow-resident` = `sta_done ∧ (zero cflows ⇒ vacuously TRUE)` = **TRUE** and `raw-check-complete` likewise → `visibility` and `retire_ready` **pass a pre-STA store**, a younger load releases its RAW registration and completes, and B's late `write_addr` finds nothing in flight to nuke — **exactly the "retired load reading stale memory, unrecoverable" failure M1 was ruled to close, on the second and every later occupant of every VSQ id.** `VSQSize = 128`, so the condition recurs every 128 stores.
- **Suggested fix:** state the clear explicitly — at the admission edge (`reserve_credits`, symmetric with the `nsLsElem_resv[vsq_id]` latch) or at FREE/deALLOC — in Block `§0 sta_done` row + `§2.6` fact-production bullet, and in PSQ §2/§3.0; add a §7 obligation driving two successive occupant uops of one VSQ id.

### R-3 `DTLBPorts = 7`'s census charges the entry-driven re-translation for the store side only — OVERCLAIM, S1

- **Requirement (ADR §15 R3):** "`DTLBPorts` raised to cover its 7 requesters … or **re-derived to cover every requester**"; the constraint is machine-checkable at `§2.6`.
- **Home checked:** `LSQv2_Block_Spec.md:212` (`DTLBPorts` row), `:248` (`DTLBPorts = LoadPorts + storeAddrPorts + VStoreAddrPorts + 1 = 7`), `:633` (§8's §15 R3 row); cross-read `LSQv2_LoadUnit_SubBlock_Spec.md:11`, `:49`–`:50`, `:69`, `:212`; `LSQv2_LSQParentCL_SubBlock_Spec.md:79`, `:85`.
- **What the text says (Block `:212`):** "the declared requesters … are `LoadPorts` (3) + `storeAddrPorts` (2) + `VStoreAddrPorts` (1) = **6** …, **plus** the **entry-driven re-translation** (1) that ADR 0043 §11 mandates … = 7. Note the count is **not** `VLoadPorts` + `LoadPorts`: … the load side's contribution is `LoadPorts` (the scalar load instances, **one of which also serves the vector cflow path**)."
- **Two independent problems:**
  1. **The `+1` is charged to the store side only.** ADR §11 puts stale marks on **LRQ (load cflows) / PSQ+ORB (store cflows)** and mandates **per-entry re-translation for both**. LoadUnit `:69` declares `translate_req`'s timing as "**s0; s1-stale re-issue (§3.10)**" and `:212` gives the LRQ-resident path its own `retranslate` transport — a **load-side entry-driven re-issue on the same wire**. Block `:248` says "The `+1` is **the** entry-driven re-translation requester" (singular) with no load-side attribution. An implementer counting requesters from `:248`'s own equation gets **8**, not 7.
  2. **Block contradicts itself on whether the Vector-LDU is a separate pipeline.** `:212` folds the vector path into `LoadPorts`; `:218` (`FlowIssueRate`) says "1 cflow/cycle **per pipeline** (the store-side Vector-STA pipeline **and the load-side Vector-LDU/coalesce pipeline** each pace at 1)" — calling it a *distinct* pipeline. LoadUnit `:11` reads "**`LoadPorts` independent scalar instances *plus* the Vector-LDU coalesce stage**", while LoadUnit `:38`/`:49` put the coalesce emit *inside* an instance's s0 arbitration. Both readings cannot hold, and the choice determines whether the census is 7 or 8.
- **Consequence:** either the DTLB request wire is sized one requester short (a legal cycle must stall or drop a translate), or an implementer serializes the vector path behind a scalar slot and silently halves vector throughput.
- **Suggested fix:** state in `§2.3`/`§2.6` explicitly **which** load-side paths are absorbed into the `LoadPorts` slots (new load, LRQ stale re-issue, coalesce emit) and that the store-side `+1` is the only non-pipeline requester; reconcile `:212` with `:218`; add the requester count to §7's config-sweep row.

---

## 3. S2 findings

### R-4 `has_mask` survives in three live Block rows against ADR §20's deletion — CONTRADICTED, S2
- **Requirement (ADR §20, `has_mask` ruling):** "`has_mask` and `has_exec_context` are **one field under two names** … **keep `has_exec_context`** and state the encoding: an unmasked instruction presents `vma_mask = all-ones`."
- **Home checked:** Block `:56` ("mask/has_mask via `vec_exec_context`"), `:175` (MergeBuffer row "per-element byte bitmap + mask/has_mask"), `:388` ("the MergeBuffer slot gains mask/has_mask"). `has_exec_context` = **0 occurrences in Block**; `has_mask` = 3.
- **Sibling state:** MergeBuffer **deletes** it — `LSQv2_MergeBuffer_SubBlock_Spec.md:12`, `:47`, `:69`, `:158` ("the separate `has_mask` field is **DELETED**", "assert `has_mask` is absent — **no field, no payload member, no writer**"). Block's §8 declares itself "the vocabulary authority for those edits" (`:660`).
- **Consequence:** an implementer building from the vocabulary authority adds a second field; MergeBuffer §6's `has_mask is absent` assertion then fails. The §8 §20 table has **no row for this ruling** despite three Block sites.
- **Suggested fix:** replace `mask/has_mask` with `has_exec_context` at `:56`/`:175`/`:388` and add a §8 §20 row.

### R-5 §6.4a step 1 states an admission conjunction missing the NSQ-head-priority term — PARTIAL, S2
- **Requirement (ADR §20, `NSQ HEAD PRIORITY`):** "vector-store admission gains `∧ (NSQ empty ∨ the head's promotion fits this cycle)`."
- **Home checked:** Block `:64` (I1 — **correct**, three conjuncts + the 2026-10-07 ruling spelled out), `:52` (NSQ row — **correct**, both forms), `:531` (§6.4a step 1 — **wrong**).
- **What the text says (`:531`):** "`nsLsElem` PSQCredits taken at the admission edge (**I1: `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`**)". Two conjuncts, labelled as I1's formula; I1 has three. The negation at `:52` ("stall ⇔ `VSQ-full ∨ ¬(NSQ-empty ∨ head-fits) ∨ …`") confirms step 1 is incomplete.
- **Consequence:** §6 is the flow an implementer walks; following step 1 admits a younger vector store against credits the parked head needs → indefinite head starvation, the exact defect §20 ruled away.
- **Suggested fix:** write the full three-conjunct conjunction at `:531`, or cite I1's formula verbatim rather than abbreviating it.

### R-6 ADR §20 M6's first-call credit-release consequence is absent from Block, and `§2.3` has no `write_addr` row — PARTIAL, S2
- **Requirement (ADR §20 M6):** `write_addr` is per-cflow, one slot per call, bound `≤ storeAddrPorts + VStoreAddrPorts`; **consequence (a)** "the credit release `nsLsElem − psLsElem` is re-homed — it fires **once, at the call that begins the uop's allocation**"; Homes: "PSQ §1.1/§3.1/§3.2, StoreUnit §3.1a/§3.2, **Block §2.3**".
- **Home checked:** Block `:39` (per-cflow + bound ✓), `:159` (bound ✓), `:244` (one call per cflow ✓), `:505` (one call per cflow ✓), `:557`/`:570` (✓), `:631`/`:725` (✓). **§2.3 (`:201`–`:219`) contains no `write_addr` and no `M6`** — the row §8:725 names as a home. Neither `:243` nor `:503` nor `:532` states *when* the release fires under the per-cflow form: `:64` "the over-reservation is released at STA", `:503` "release the credit over-reservation", `:532` "`free += nsLsElem − psLsElem`" — all the pre-M6, one-call-per-uop form.
- **Sibling state:** StoreUnit `:121`/`:132`/`:234` and PSQ `:124`/`:260` all carry "once, at the call that BEGINS the uop's allocation". Block is the odd one out.
- **Consequence:** under the per-cflow form a naive reading releases `nsLsElem − psLsElem` on **every** one of `psLsElem` calls (over-return), or invents a partial-release counter — both explicitly ruled out.
- **Suggested fix:** add the first-call anchor to `:243`/`:503`/`:532`, and either add a `write_addr` note to §2.3 or drop §2.3 from §8:725's home list.

### R-7 ADR §20's "ring-distance bound is CONSTRUCTED" ruling is absent from Block — PARTIAL, S2
- **Requirement (ADR §20, R4 ring-distance):** (i) enumerate what a live reference IS; (ii) state **Lemma R** and **Lemma V**; and — the ruling's own correction — "**the `< VSQSize/2` assertion remains an ASSERT with a named residual, not a theorem**", residual registered at VSQ §8's `[ring-distance-sizing]` as an architect sizing item; "the former '128 vs 64 headroom' derivation is **WITHDRAWN**".
- **Home checked:** Block `:82` (I19), `:507` (§6.2 step 6), `:575` (§7 R4-full obligation), `:637` (§8 §14 R4-AMENDMENT row), `:193` (§2.2 VSQSize tier note).
- **What the text says:** I19 states the bound, the hard assert, and "the alternative is a generation tag … an **architect choice, flagged, not decided here**". Set-wide in Block: `Lemma` = **0**, `pinning` = **0**, `ring-distance-sizing` = **0**, `cancel-then-survive` = **0**, `CONSTRUCTED` = **0**. §8:637 repeats the pre-§20 framing verbatim ("the generation-tag alternative flagged as an architect choice"), and §7:575 still frames the test as "either the bound holds … **or** the generation tag is present".
- **Sibling state:** VSQ carries the ruling (`:155`/`:157`/`:159` the bound + terminology pin; `:244`/`:319` the **Lemma pair**; `:176` the `ARCHITECT (flagged, not decided here)` residual for cancel-then-survive / predicted-store carriers) — but VSQ §8's register entry is what Block §7 should cross-reference, and Block's `[ring-distance-sizing]` token count is 0.
- **Consequence:** a reader of the normative core concludes the bound is still undecided and may either (a) treat `< VSQSize/2` as proved (the overclaim §20 retracted) or (b) re-open the generation-tag choice §20 left open only as a residual.
- **Suggested fix:** add to I19 the live-reference enumeration, Lemma R/V in summary form, the "assert-with-a-named-residual, not a theorem" status, and a cross-ref to VSQ §8's `[ring-distance-sizing]`.

### R-8 §8's §20 register maps **M3** to three Block sites that do not contain it — OVERCLAIM, S2
Covered in R-1 as to the mechanism; listed separately because it is a **register-integrity** defect of exactly the class §20's closing note says was swept: `:716` asserts a Block-side text site for M3 and none exists, and the §20 table (`:718`–`:727`) has no M3 row. An ADR-status-line claim ("the spec-side sweep has since run") is **false at this site**.

### R-9 `g-P10` — a flag id with **0 occurrences in ADR 0043**, claimed RULED and absent from Block's own register — OVERCLAIM, S2
- **Requirement (§7 sweep (f) discipline):** "every `[GAP …]`/`[g-*]` flag in this spec has either a tombstone (resolved, **with the resolving ruling named**) or an entry in the consolidated register … **the unregistered-id count is 0** and the pass condition is met."
- **Home checked:** Block `:393`, `:547`, `:711` each say "**RULED 2026-10-07, closing `[g-P10]`**" / "`[g-P10]` CLOSED".
- **What the text says:** `grep -c 'g-P10' docs/superpowers/o3_execute/adr/0043-…md` = **0** (and `P10` = 0 anywhere in the ADR). The id appears only in Block (`:393`, `:547`, `:711`) and the parent (`:42`, `:156`, `:275`) — nowhere else in the repo. And `:595`'s own register enumeration lists `g-1, g-2, g-3, g-4, g-9, g-10, S1a, g-5, g-6, g-12, g-15, g-18, g-21, g-22, g-V3, g-L15, g-frag1, g-testplan, g-R5-facts, g-20, g-13, g-7` — **`g-P10` is not in it**.
- **Consequence:** the resolver cannot be found, so a reader cannot verify the ruling (the store-side `stale_epoch` scoping is a real mechanism decision), and `:595`'s "**unregistered-id count is 0**" is false. A flag "CLOSED" against an absent authority is the same failure mode as "STILL OPEN" against a closed flag, inverted.
- **Suggested fix:** either name the ADR section that ruled it (and add it to ADR §19/§20 if none does) or restate the scoping as an unnamed 2026-10-07 decision and add `g-P10` to §7:595's enumeration.

### R-10 §7 sweep (c)'s site census is false as stated — OVERCLAIM, S2
- **Requirement (§7 sweep (c)):** "**zero live local `XIdxW = ceil(…)` definitions stand set-wide.** Enumerating every `XIdxW = ceil(…)` form in the 15 specs gives **exactly five sites**".
- **Home checked / re-measured:** `grep -o '[A-Za-z]*IdxW = ceil(log2' LSQv2_*.md` gives **six** sites outside the audit text itself — `Block:47` (`PsIdxW`, `OrbIdxW` — one line, two forms, so seven *forms*), `Block:135`, `RAW:37`, `RAR:35`, `PSQ:33`, `VSQ:30` — **plus `VLQ:27`** (`"no local \`...IdxW = ceil(log2(...))\` definition exists in this file"`), which the same enumeration returns and which the census **does not mention at all**.
- **Worse, `VSQ:30` is not what the census calls it.** The census says the two sibling sites are "§2 **citations** by their own opening words" — but `PSQ:33` opens "Widths **per Block §2**: …" while **`VSQ:30` opens "Widths: `VsIdxW = ceil(log2(VSQSize))`**" — a free-standing local definition with no §2 citation, which is precisely the defect class the pass condition ("no `XIdxW = ceil(…)` definition exists **outside §2**") exists to catch.
- **Consequence:** the acceptance test for L7 is reported as passing on a count that does not match the file and on a site it misclassifies; the next sweep inherits the stale census.
- **Suggested fix:** recount (six/seven sites, `VLQ:27` included), and either add a Block-§2 citation to `VSQ:30` or record it as the residual.

### R-11 §7 sweep (f)'s register is incomplete for `g-P10` — OVERCLAIM, S2
Folded with R-9 above; kept as a separate tally row because `:595`'s "unregistered-id count is 0" is a distinct self-attestation.

### R-12 `§6.4a` step 2 still states the record-free reason in the pre-§20 form — PARTIAL, S2
- **Requirement (ADR §20, `elem_to_cflow` reuses the PSQ/ORB entry's data buffer):** "there is **no uop-level map to house**".
- **Home checked:** `:532` (§6.4a step 2) — "The uop record frees when its **STA completion (cflows computed, `elem_to_cflow` built)** ∧ its STD trigger delivered" — the parenthetical names a map *build* as a record-held product, and then the struck reason immediately below says the map is per-entry. §2.6 `:246` and §8 `:727` are correct; step 2's live clause is not.
- **Consequence:** a reader of the flow concludes the STA-produced map still lives on the record it is freeing — the exact confusion §20's ruling removed.
- **Suggested fix:** drop "`elem_to_cflow` built" from `:532`'s conjunction or reword to "the per-entry element sets written into each cflow's buffer".

### R-13 §6.7 / §3.1 assert `tlbi_sync_comp` = zero stale across LRQ/PSQ/ORB with no producer named — PARTIAL, S2
- **Requirement (ADR §20, `stale_count`/`has_stale`):** "the PSQ declares the same pair … the parent's W16 aggregation reads both" — because the store-side half of the assertion "had **no producer**".
- **Home checked:** Block `:292` (`tlbi_sync_comp` row — "asserts at zero stale entries across LRQ/PSQ/ORB (§6.7)") and `:547` ("`tlbi_sync_comp` asserts at zero stale entries across LRQ/PSQ/ORB (**the parent aggregates**)"). `stale_count` = **0**, `has_stale` = **0** in Block; §8's §20 table has no row for the ruling.
- **Consequence:** the Block states the *assertion* but never the *producer pair* the ruling was created to add, so a reader can conclude the assertion is still one-sided — which is the pre-ruling state. Mild: PSQ §1.2 and parent W16 carry it.
- **Suggested fix:** one clause at `:547` naming the two exports, or a §8 §20 row.

### R-14 §8's §20 table omits a ruling that has a Block-side site (NSQ head priority) — PARTIAL, S2
ADR §20's `NSQ HEAD PRIORITY` rule is applied at Block `:52` and `:64` but has **no row** in §8's §20 register (`:718`–`:727`), unlike M1/M2/M4/M5/M6/`ORBSize`/`ls_insts[]`/`elem_to_cflow`. A reader using §8 as the ruling-to-site index cannot find it — the same "the fix lands where the ruling was named and stops before the referencing site" failure the brief names, run in reverse.

---

## 4. S3 findings (clarity / naming / citation / hygiene — one line each)

1. **`Block:716`** — "M2/M3/M6 are the other three of the six MECH items … their Block-side text is the §0 `PSQCredits` row, §2.6's single-owner bullet and §8's §15 R1 row" — false for M3 (see R-1).
2. **`Block:716`** — omits §6.2 step 4 / §6.4a step 5, which are where M6's `write_addr` per-cflow edge is actually stated in the flows.
3. **`Block:293`** — "`:269`'s rule is that a missing census row is the defect class"; **`Block:269` is a blank line** (verified `cat -A`), and no such rule exists there — the citation points at nothing (the rule it likely means is §3 preamble's authority order, not a line rule).
4. **`Block:593`** — "(the previously cited `Block:519` is **a blank line at HEAD**)" is now false: `Block:519` is a 950-char live sentence about the AMO RMW hook (verified).
5. **`Block:58`** — the predicate row claims "~71 uses set-wide, ~21 as `is_before`, ~37 as `is_not_before`"; re-measured `is_before` = 48 (27 excluding the `is_not_before` substring), `is_not_before` = 84, `is_after` = 34 → **166** — every stated count is off by ~2.3×.
6. **`Block:693`** — the `hasException` delta row claims "**2 tokens, both inside THIS delta row**" and "**PSQ 26, this file 19** … **VSQ 7** … **= 78 set-wide**"; measured: `hasException` = **1** (this row only), `has_exception` Block **20**, VSQ **10**, set-wide **82**.
7. **`Block:595`** — "`g-P10` is not listed; the unregistered-id count is 0" is therefore false (R-9).
8. **`Block:203`** — §2.3 has no `write_addr` row although §8:725 names §2.3 as an M6 home (R-6).
9. **`Block:385`** — §3.6's "plus the ADR 0043 additions" list names `amo_old_value` and `vec_exec_context` but omits `write_addr`, `write_data`, `reserve_credits`, `uop_drained`, `mark_store_addr_ready`, `generation_alloc` — the ADR-0043 free-internal interfaces a reader would look for here.
10. **`Block:381`/`:533`** reference the cflow chain via `link_head` but never name **`link_next`**, ADR §20's per-entry successor pointer — the chain has a head in Block and no successor.
11. **`Block:557`** (§7 census) and **`:631`/`:725`** state M6's bound; §6.2 step 4 (`:505`) says "one call per cflow" without the numeric bound — the bound and the flow disagree in completeness.
12. **`Block:531`** — writes a 2-conjunct formula labelled "(I1: …)" while I1 (`:64`) has three (R-5).
13. **`Block:300`/`:301`/`:588`** — citations to "**§8.1**"/"**§8.2**" with no file named. The v1 `LSQ_Block_Spec.md` has **no §8 at all** (headings run §1–§7); the only `§8.1`/`§8.2` in the LSQv2 plan-sets are the 2026-10-03 refinement plan's, and the matching Q-6 ids live there — an unresolvable citation as written.
14. **`Block:78`** — I15 cites "plan-set **§3.1a**", which exists only in `2026-10-03-plan-set-lsq-v2-refinement.md`, not in the `2026-10-02` plan-set the Block's header block cites — the file is not named.
15. **`LoadUnit:15`** — charges "**Block §6's scalar-load walk**" as needing editorial alignment "as a cutover-gate item", but Block §6.1 steps 3–5 (`:495`–`:497`) already read s1/s2/s3 exactly as LoadUnit adjudicated — one of the two cross-references is stale.
16. **`Block:216`** — `VStoreAddrPorts` glossed "vector STA uops **accepted**/cycle" while §3.5(a) uses it as the **execute**-port bound and §2.3's `DTLBPorts` uses it as an issue-rate requester; "accepted" is ambiguous between dispatch-accept and execute-issue.
17. **`Block:215`** — `VLoadPorts` is used for two different ports (the shared `accept_vec_uop` dispatch budget *and* §3.5(a)'s `execute_vec_load` bound); the row states only the first use.
18. **`Block:174`** — `NSQSize` cell says "which is what the admission conjunction needs (`credits < nsLsElem` ⇒ the NSQ must be able to take the uop)"; the predicate under §20's head-priority rule is `credits < nsLsElem ∧ ¬(NSQ-empty ∨ head-fits)` — the gloss states the pre-ruling form.
19. **`Block:693`** — the `hasException` row's counts drift from the file they measure (R-6 above); the same pattern appears at `:592`/`:593`/`:696`, three near-duplicate measured-status paragraphs maintained in two places (`:593` and `:696`) — a double-maintenance hazard.
20. **`Block:657`** — the §16/§17 census note lists 17 ids with "No Block-side text site"; `g-P10` and the §20 NSQ-head-priority ruling are not in it either, so the note is not exhaustive in the direction it claims.
21. **`Block:143`** — the L4 naming note says "Sub-block specs align on these in their **next pass**"; measured status is that all three spellings now appear **only in audit/delta text** (§7:593 says so itself), so "in their next pass" reads as an unperformed action that has in fact been performed.
22. **`Block:747`** — the §9 scope statement says "No LSQ sub-block calls another block's ports directly except through the parent", which does not resolve who fires `amo_old_value` (declared a LoadUnit §1.2 internal call at `:387`) for a StoreUnit callee.

---

## 5. Full requirement checklist

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| 1 | §1 decode→uop→flow→cflow; Vector-STA coalesces by **line membership** | APPLIED | Block:32, :33, :153 |
| 2 | §1 bank geometry: banks = `VLENB`, `bankaddr = log2(64/VLENB)`, one beat per cflow, bank-conflict split | APPLIED | Block:33, :151, :157, :159 |
| 3 | §1 B-6 operand set on the vector execute ports (ReadOperand Phase A) | APPLIED | Block:268, :350, :360–:367 |
| 4 | §1 replay re-translates from the LRQ entry's stored address; operand group never re-read | APPLIED | Block:377, :497 |
| 5 | §2 free-list PSQ; dispatch reserves `nsLsElem`; STA releases `nsLsElem − psLsElem`; one entry per cflow | APPLIED | Block:64, :243, :502 |
| 6 | §2 `ORBSize = PSQSize/4` is the SIZE; §2.3's independence is the RATIONALE (§20) | APPLIED | Block:172, :190, :199, :225, :237, :723 |
| 7 | §2 "absorb one uop's over-reservation" struck as a tier invariant (§20) | APPLIED | Block:172, :190, :199, :225, :237 |
| 8 | §2 masked-off/skipped flows allocate nothing | APPLIED | Block:64, :556 |
| 9 | §2 `VStdEntries`, `ls_insts[]` bound, `StoreInsertPorts` | APPLIED | Block:176, :177, :208 |
| 10 | §2a drain in VSQ program order; K = `DcacheWritePorts`; `storesInFlight` counts allocated entries | APPLIED | Block:211, :506 |
| 11 | §2a I4 at uop granularity | APPLIED | Block:67 |
| 12 | §3 age matrix over VSQ ids; PSQ entry carries `vsq_id`; VSQ holds link head | APPLIED | Block:40 |
| 13 | §3 linked entries / `link_head` explicit (§20 link-list ruling) | PARTIAL | Block:381, :533 (`link_head`); `link_next` **absent** |
| 14 | §4 uniform `{line PA, 64-bit bitmap}` forwarding key; coverage ⇒ `C_SMF` | APPLIED | Block:33, :419, :496 |
| 15 | §4 intra-uop guard **as amended by G-5 — match-site only** (forward CAM + RAW P1; registration eligibility dropped) | APPLIED | Block:79, :557, :709 |
| 16 | §5 ORB bidirectional swap incl. addr-ready evictions; visibility frontier; reader-guard | APPLIED | Block:51, :81 |
| 17 | §5 "ORB entries never translate" as amended (entry-driven re-issue is the sole path) | APPLIED | Block:51, :534 |
| 18 | §6 NSQ vector-only, VSQ-order promotion, backpressure = VSQ-full ∨ NSQ-full | APPLIED | Block:52 |
| 19 | §6 **NSQ head priority** (§20): `∧ (NSQ empty ∨ head's promotion fits)` | PARTIAL | Block:64, :52 ✓ — **:531 omits it**; §8 §20 table has no row |
| 20 | §6a VLQ = per-uop ledger, one entry per load uop | APPLIED | Block:166, :417 |
| 21 | §6a LRQ = per-cflow; allocate at **generation**; LRQ-full stalls at the source; no load NSQ/ORB | APPLIED | Block:75, :169, :496, :525 |
| 22 | §6a `LRQSize` independent Block §2 parameter (I12 tie superseded) | APPLIED | Block:169, :191, :249 |
| 23 | §6a load commit mirrors R1–R3; parked uops hold the VLQ entry | APPLIED | Block:498, :526 |
| 24 | §7 one address per PSQ entry; **UnalignQueue DELETED** (§15 R4) | APPLIED | Block:57, :88, :106, :315, :698 |
| 25 | §7 vector unaligned raises address-misaligned at s0 | APPLIED | Block:88, :106 |
| 26 | §7a `nsLsElem`/`psLsElem` naming; scalar store = 2 | APPLIED | Block:37, :38, :61, :78 |
| 27 | §8 R1 head-early per-uop drain, **amended by §13 R5** | APPLIED | Block:67, :505, :535 |
| 28 | §8 R2 drain-then-trap; `vstart = uop_idx·(VLEN/EEW) + elem`; **owner = VSQ head walk** (`g-13`) | APPLIED | Block:535, :655 |
| 29 | §8 R3 post-vstart cancel | APPLIED | Block:535, :543 |
| 30 | §8 vstart three-case semantics | APPLIED | Block:60, :543 |
| 31 | §8 STD uop-granular + per-cflow `write_data` routing | APPLIED | Block:381, :533 |
| 32 | §8 STD-before-STA (ORB data-only temp) | APPLIED | Block:381, :533 |
| 33 | §9 vector stores get LFST entries, CSR-gated, per-uop | APPLIED | Block:219 |
| 34 | §10 VSQ-only placeholders (no PSQ slot / credit / NSQ-ORB) | APPLIED | Block:502, :539 |
| 35 | §10 six companions to the placeholder rule | APPLIED | Block:539 |
| 36 | §20 **M3** — placeholder FREE/DEALLOC takes a **second trigger**, the RETIRE edge | **MISSING** | Block:716 (claim), :507, :535, :539 (pre-ruling form); `uop_drained`=0 — **S1 R-1** |
| 37 | §10 VSQ-id ordering frontiers; `sq_snap` a VSQ id | APPLIED | Block:49, :80 |
| 38 | §10 AMO-DRAIN scope AMO+LR+SC; `aq_class` at dispatch | APPLIED | Block:511, :519 |
| 39 | §10 retention package (per-instruction marks; aq-disable timing; squash fan-out gains Load/Store rows; C-6/C-7) | APPLIED | Block:539, :519 |
| 40 | §10 C-2 RMW hook / C-3 single-write / C-4 retired by R1 / C-6 / C-7 | APPLIED | Block:387, :519 |
| 41 | §10 C-8 NC/MMIO atomics fault; C-9 misaligned AMO raises; C-10 `atom_w` | APPLIED | Block:74, :480, :519, :286 |
| 42 | §11 TLBI stale-on-entry + epoch + per-entry re-translation | APPLIED | Block:547 |
| 43 | §11 `tlbi_sync_comp` = zero stale across LRQ/PSQ/ORB **with both producers** (§20) | PARTIAL | Block:292, :547 state the assertion, name no producer — **S2 R-13** |
| 44 | §11 violation register class-pending bits | APPLIED | Block:399 |
| 45 | §11 addressed CBOs are real PSQ entries; FENCE ≠ CBO | APPLIED | Block:302, :502 |
| 46 | §11 store admission: credit edge + NSQ slack (`A-6`) | APPLIED | Block:64, :243 |
| 47 | §11 cflow-translate Nack entry-driven retry | APPLIED | Block:532, :547 |
| 48 | §11 `fu_early_complete` entry-deduped compensation | APPLIED | Block:557 |
| 49 | §11 credit-metered sizing (per-uop bounds only) | APPLIED | Block:233–:242 |
| 50 | §11 parent status publication table; `st_data_ready_vec` RETIRED | APPLIED | Block:389, :397 |
| 51 | §11 exec-context call ratified: `vec_exec_context(tid, mb_index, vma_mask, old_vd)`; MB slot gains the mask | **CONTRADICTED** | Block:56, :175, :388 say `mask/has_mask`; `has_exec_context` = 0 — **S2 R-4** |
| 52 | §11 per-uop `create_vec_load`; ready-bit per-uop-destination | APPLIED | Block:379, :284, :291 |
| 53 | §12 R1 `sq_snap` pre-own-reserve; empty forward window **proven** | APPLIED | Block:48, :513–:517, :559 |
| 54 | §12 R2 PSQ owns `PSQCredits`; parent reads combinationally; no parent FF | APPLIED | Block:39, :173, :243, :560, :682 |
| 55 | §12 R3 LRQ allocate at generation; s3 `enqueue` = replay re-enqueue | APPLIED | Block:75, :169, :561, :624 |
| 56 | §14 **R3 AMENDMENT** — `generation_alloc` returns `lrq_idx` | N/A (declared cross-ref) | Block:638 states the need; LRQ/LoadUnit own it |
| 57 | §12 R4 RETIRE vs FREE/DEALLOC; two pointers; entry stays `allocated` at retire | APPLIED | Block:59, :300, :505, :507, :562, :625, :683 |
| 58 | §13 R5 visibility hold unified; subsumes addr-ready | APPLIED | Block:49, :81, :666, :686 |
| 59 | §13 R5 store's RAW check fires at PSQ entry (STA / promotion / deferred) | APPLIED | Block:532, :667 |
| 60 | §13 **R1 AMENDED** — retire needs PSQ-resident ∧ check-complete; ORB store holds the head; no load retire-gate | APPLIED | Block:50, :67, :505, :535, :668 |
| 61 | §13 R5 row-6b park REPLACED; nuke = squash + refetch | APPLIED | Block:377, :497, :525, :669, :710 |
| 62 | §13 ORB-no-drain liveness invariant (monotone, no deadlock) | APPLIED | Block:51, :81, :534, :670 |
| 63 | §13 R6 `SEGMENT ∧ nf = 0` hard raise | APPLIED | Block:576, :671 |
| 64 | §14 **G-1** third RAW fire site + `has_exception` vacuous-complete carve-out | APPLIED | Block:59, :505, :532, :547, :566, :706 |
| 65 | §14 **G-2** `VLENB` beat + bank map on `StoreToDCacheReq`; D-Cache width = `VLEN` | APPLIED | Block:159, :287, :288, :315, :568, :707 |
| 66 | §14 **G-3** `retire_ready` fourth frontier; parent publishes, VSQ ANDs `executed` | APPLIED | Block:49, :50, :389, :395, :708 |
| 67 | §14 **G-3 AMENDMENT** — settled escape (drained ⇒ leaves the set) | APPLIED | Block:49, :392, :507, :535, :636 |
| 68 | §14 **G-4** RAR owns the registration lifetime | N/A | Block:731 correctly says no Block-side site |
| 69 | §14 **G-5** I16 site set narrowed to match sites | APPLIED | Block:79, :557, :709 |
| 70 | §14 **G-6** nuke = squash + refetch (fresh dynamic instance) | APPLIED | Block:377, :497, :525, :710 |
| 71 | §14 **G-7** `tlb_walk_done` split (per-request wake + epoch-level re-arm) | APPLIED | Block:311, :393, :547, :711 |
| 72 | §14 **G-8** `C_SMF` wake = `drain ∨ visibility`; `promoted()` deleted | APPLIED | Block:80, :390, :712 |
| 73 | §14 **G-9** ORB data-only entry draws from the reserved pool; no 5th mutator | APPLIED | Block:731, :243 (four mutators) |
| 74 | §14 **G-10** cancel-return carrier (superseded by §15 R1) | N/A | Block:731 records the supersession |
| 75 | §14 **G-11** load record frees at `execute_vec_load` accept | APPLIED | Block:247, :532, :569, :713 |
| 76 | §14 **G-12** ordering marks ride the parent's Q-5′ pending table | APPLIED | Block:394, :525, :714 |
| 77 | §14 **G-13** superseded by §15 R4 (no `xhold`, no high-side half) | APPLIED | Block:673, :731 |
| 78 | §14 **F1-B / [g-22]** RAW fire once per (cflow, epoch) | APPLIED | Block:532, :566, :639 |
| 79 | §14 **R4 AMENDMENT** — no-alias rests on the ring-distance bound, not the free rule | APPLIED | Block:82, :507, :637, :697 |
| 80 | §20 — R4 bound is **CONSTRUCTED**: live-ref enumeration + Lemma R/V + **assert-with-a-named-residual**, `[ring-distance-sizing]` residual, "128 vs 64 headroom" derivation WITHDRAWN | **MISSING** | Block:82, :507, :575, :637 all pre-§20; `Lemma`/`pinning`/`ring-distance-sizing` = 0 — **S2 R-7** |
| 81 | §15 **R1** PSQ computes the cancel return; `redirect_clean` has no `credit_return` | APPLIED | Block:39, :243, :631 |
| 82 | §15 **R2** zero-participation uop completes vacuously | APPLIED (cross-ref) | Block:572, :623, :632 |
| 83 | §15 **R3** `DTLBPorts = 7` covering **every** requester | **OVERCLAIM** | Block:212, :248 — store-side `+1` only; `:218` vs `:212` structural contradiction — **S1 R-3** |
| 84 | §15 **R4** cross-line scalar store = two cflows; UQ deleted; `nsLsElem = 2` | APPLIED | Block:32, :37, :57, :88, :106, :132, :315, :503, :573, :574, :634 |
| 85 | §15 **R5** G-11 free-at-accept scoped to the VectorLSQ record only | APPLIED (re-scoped by §20) | Block:246, :247, :635 |
| 86 | §16/§17 **sizing** `g-2`/`g-3`/`g-4`/`g-V3`/`S1a` | APPLIED | Block:172, :174, :183–:199, :225, :645 |
| 87 | §17 **`g-22`** four StoreSet rows with provenance | APPLIED | Block:178, :179, :180, :181, :579, :646 |
| 88 | §16 **`g-1`/`g-P6`** `FlowIssueRate = 1`; LRQ/LQSupport `alloc_width = MaxFlowNum` | APPLIED | Block:218, :580, :647 |
| 89 | §16 **`g-15`** the map builder is the StoreUnit STA | APPLIED | Block:424, :425, :532, :581, :652 |
| 90 | §16 **`g-16`/W4a** entry-driven `translate_req` re-issue | APPLIED | Block:51, :534 (correct scope; no PSQ-RAW-fire misattribution) |
| 91 | §16 **`g-PE`** reader-guard is PSQ-internal | APPLIED | Block:81 |
| 92 | §16 **`g-L15`** `mb_index` + `lq_idx` ride `execute_vec_load` | APPLIED | Block:364, :369–:375, :648 |
| 93 | §16 **`g-cc-split`** two ordinary tags ⇒ `DTLBPorts = 7` holds | APPLIED | Block:212, :657 (the underlying census is S1 R-3) |
| 94 | §16 **`g-L11`** fifth frontier `data_ready`; `C_FF` re-key; drain disjunct drops | APPLIED | Block:49, :80, :389, :391, :649 |
| 95 | §17 **`g-11`** `sc_released`/`non_spec_release` fully retired | APPLIED | Block:657, PSQ:9 |
| 96 | §17 **`g-13`** VSQ head walk owns R2/R3 + `vstart` formula | APPLIED | Block:535, :655 |
| 97 | §17 **`g-17`/`g-19b`/`g-V7`…`g-V10`/`g-P4`/`g-P7`/`g-L12`…`g-L14`/`g-PE`** | N/A | Block:657 correctly declares no Block-side site |
| 98 | §17 **`g-P9`** `UNIT_STRIDE_WHOLE` `EEW = 64` domain | APPLIED | Block:353, :650 |
| 99 | §17 **`g-P2`** `mark_store_addr_ready(vsq_id)` rename + §20 single-argument shrink | APPLIED | Block:275, :503, :658 |
| 100 | §17 **`g-18`** `barrier` widening of the frozen `execute_store_addr` | APPLIED | Block:268, :275, :582, :651 |
| 101 | §17 **`g-21`** `test_frontier_monotone.py` obligation (five frontiers) | APPLIED | Block:557, :567, :656 |
| 102 | §17 **`g-testplan`** the 15 plans deferred by ruling | APPLIED | Block:430, :432, :584, :654 (0/15 on disk, correctly reported) |
| 103 | §17 **`g-frag1`** keep the store-side bit (encoding stability) | APPLIED | Block:132, :137, :583, :653, :695 |
| 104 | §18 **`g-9`** `slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0 | APPLIED | Block:219, :595 |
| 105 | §18 **`accept_vec_uop`** naming pin as a stated route-vs-port convention | N/A | Block:215, :221 state the bound; VectorLSQ §1.1/§8 #6 carries the convention |
| 106 | §18 **`g-store-pc-carrier`** PSQ-side fires re-key on `vsq_id` | N/A | 0 occurrences in Block; RAW/StoreSetCL/parent homes |
| 107 | §19 **`g-7`** `bc_free_sq_entries = min(VSQ-free, floor(free_credits/2))` | APPLIED | Block:295, :595 |
| 108 | §19 **`g-10`** `barrier_processed` setter = parent's rob-keyed ROB-head walk | APPLIED | Block:49, :396, :539, :595 |
| 109 | §20 **M1** `sta_done` conjunct on both retire-gate facts + every cflow-universe fold | APPLIED | Block:45, :46, :49, :50, :59, :67, :80, :81, :244, :391, :398, :505, :535, :557, :570, :571, :720 |
| 110 | §20 **M1** — `sta_done` is **false until set**, for every occupant of a VSQ id | **MISSING** (clear path absent) | Block:45 "clear until then" (initial only); PSQ:77/:130/:260 set, PSQ:220 clears on redirect only — **S1 R-2** |
| 111 | §20 **M2** `reserve_credits` keyed by `vsq_id`; payload `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` | APPLIED | Block:39, :243, :557, :631, :724 |
| 112 | §20 **M4** uop shape `(vecMode, eew, nf, vl, vstart, nsLsElem)` on **both** vector execute ports | APPLIED | Block:268, :364, :365, :367, :532, :557, :721 |
| 113 | §20 **M5** store-side `is_frag1` = cross-line line index; `idx` unchanged; cross-cycle | APPLIED | Block:132, :137, :139, :503, :557, :583, :722 |
| 114 | §20 **M6** `write_addr` per-cflow, one slot, `≤ storeAddrPorts + VStoreAddrPorts` | APPLIED (bound) | Block:39, :159, :244, :505, :557, :631, :725 |
| 115 | §20 **M6(a)** credit release fires once, at the call that begins the allocation | **MISSING** | Block:64, :503, :532 all pre-M6; StoreUnit:121/:132/:234 + PSQ:124 carry it — **S2 R-6** |
| 116 | §20 **M6** home `§2.3` carries a `write_addr` row | **MISSING** | Block:203–:219 has none; §8:725 names §2.3 — **S2 R-6** |
| 117 | §20 **ORBSize** reconciliation (size vs rationale) | APPLIED | Block:172, :190, :199, :225, :237, :723 |
| 118 | §20 **`ls_insts[]` split**; `VecUopEntries` **DELETED**; per-uop state → IQ entry | APPLIED | Block:41, :153, :154, :177, :195, :225, :236, :246, :247, :425, :726 — **the §2 parameter table does not size it** |
| 119 | §20 **`elem_to_cflow`** per-entry, in the PSQ/ORB entry's data buffer (+ sizing) | APPLIED | Block:41, :177, :246, :381, :424, :425, :565, :581, :727 |
| 120 | §20 `elem_to_cflow` removed from the record-free **reason** at §6.4a step 2 | PARTIAL | Block:532 still names it in the conjunction — **S2 R-12** |
| 121 | §20 **`xlate_epoch`** stored on the PSQ entry | N/A (PSQ §2/§3.9 home) | 0 occurrences in Block; no §8 §20 row |
| 122 | §20 **`stale_count`/`has_stale`** export, parent W16 reads both | PARTIAL | Block:292, :547 assert without a producer — **S2 R-13** |
| 123 | §20 **link list** `link_next` on entries, `link_head` on the VSQ entry, threaded in arrival order | PARTIAL | `link_head` Block:381, :533; `link_next` absent |
| 124 | §20 **`entries[i].fault`** kept with a producer | N/A | VSQ §1.1/§2 home |
| 125 | §20 **`mark_store_addr_ready` shrinks to `(vsq_id)`**; `ssid`/`storeSetHit` deleted | APPLIED | Block:275, :503, :658 |
| 126 | §20 **NSQ HEAD PRIORITY** | PARTIAL | Block:52, :64 ✓; **:531 ✗**; **no §8 §20 row** — **S2 R-5, R-14** |
| 127 | §20 **LRQ `scheduled`** set at generation, cleared at fate | N/A | LRQ/LoadUnit homes |
| 128 | §20 **`has_mask`** is not a second field; keep `has_exec_context`; losers re-arbitrate | **CONTRADICTED** | Block:56, :175, :388; `has_exec_context` = 0 — **S2 R-4** |
| 129 | §20 **R4 ring-distance constructed** | **MISSING** | see #80 — **S2 R-7** |
| 130 | §20 **`nuke_out` store operand = `store_vsq_id`** | N/A | RAW §1.1/§3.4/§6, StoreSetCL §3.2 #0, parent W7 |
| 131 | §20 **`write_data` signature** = `(tid, entry_id, byte_lanes, data)` | N/A | PSQ §1.1 home; no Block §3.6 mention (`byte_lanes` = 0) |
| 132 | §20 **`W4a`/`W4b` attribution** reconciled | APPLIED | Block:51, :534 cite `W4a` for the DTLB re-issue only; no `W4b` misattribution |
| 133 | §20 **`mdp_wakeup` field = `vsq_ids`** | N/A | StoreSetCL §1.2, parent W14, LRQ §1.2 all carry `vsq_ids` |
| 134 | §20 **process** — per-ruling checklist + live-open-flag census + W-row seam matrix; no spec-side attestation retained without a re-measure | **OVERCLAIM** | Block §8 has no live "STILL OPEN" (✓) but `:716` (M3) and `:595` (unregistered-id count) are false self-attestations; `:592`'s site census miscounts — **S2 R-8/R-9/R-10/R-11** |

**§2 sizing arithmetic — recomputed at both tiers (all correct):**

| Constraint | `MinimalLsqV2Config` | VLEN=128 parity | Tier formula | Verdict |
|---|---|---|---|---|
| `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` | 16 + 4 = **20 ≥ 16** | 64 + 16 = **80 ≥ 16** | `5·MaxFlowNum ≥ MaxFlowNum` | **holds** (stated at :225, :237) |
| `ORBSize = PSQSize/4` | 4 = 16/4 | 16 = 64/4 | `PSQSize/4` | **holds** |
| `ORBSize ≥ MaxFlowNum` ("absorb") | **4 < 16 — FAILS** | 16 ≥ 16 | `PSQSize/4 = MaxFlowNum` | correctly **struck** at :172, :190, :199, :225, :237 |
| `NSQSize = MaxFlowNum` | 16 = 16 | 16 = 16 | `MaxFlowNum` | **holds** (not scaled down — stated :174, :225) |
| `LRQSize ≥ MaxFlowNum` | 24 ≥ 16 | 120 ≥ 16 | `8·MaxFlowNum` | **holds** |
| `MergeBufferSize ≥ uopNum_max` | 8 ≥ 8 | 16 ≥ 8 | floor 8 | **holds** |
| `RARSize/RAWSize ≥ 2` | 24/12 | 96/56 | knob | **holds** |
| `LFSTEntries == 2^SSIDW` | 64 = 2^6 | 64 = 2^6 | — | **holds** |
| `MaxFlowNum == VLEN/8`, `NsLsElemW = ceil(log2)+1` | 16, 5 | 16, 5 | — | **holds** |
| `ReqTagW = IdxW(max(VLQ,VSQ)) + 2` | 9 | 9 | — | **holds** |
| `DTLBPorts = 3+2+1+1 = 7` | 7 | 7 | arithmetic **holds** | **census completeness is the defect (R-3)** |
| `VLEN` tier table (`MaxFlowNum`/`VLENB`/`PSQ`/`ORB`/`LRQ`/`VLQ`/`VSQ`/`MB`/`NSQ` at x=1/2/4) | — | 16/16/64/16/120/120/128/16/16 → 32/32/128/32/256/240/256/8/32 → 64/64/256/64/512/480/512/8/64 | — | **all recomputed, all correct** |
| `VecUopEntries` | **not present** | **not present** | deleted | **correctly removed from the parameter table** (:153, :177, :225, :236) |

**§5 memoryType (recomputed):** `isCacheable = ¬bit0 ∧ ¬bit1` yields exactly `b000` over the 5-value table; `isDeviceRegion = bit2`, `isMMIO = bit1`, `isPbmtNC = bit0 ∧ ¬bit1` are mutually consistent with all five rows; `classify()`'s three PBMT branches return exactly the declared codes; precedence note matches. **APPLIED, no defect.**

**§7 counts re-measured against the file as it now stands:**

| Claim (`file:line`) | Measured | Verdict |
|---|---|---|
| `:592` "`bank map` = 54 occurrences / 47 lines / nine files", per-file split LoadUnit 16, Block 11, MB 8, TB 6, PSQ 5, StoreUnit 3, VectorLSQ 3, parent 1, LRQ 1 | **54 / 47 / 9**, split matches exactly | **true** |
| `:593`/`:696` `LqIdxW` = "8 occurrences / 6 lines / 3 files" with `Block:143,593(×2),689,696(×2)` + `StoreSetCL:30` + `VirtualLoadQueue:192` | Block 6 on lines 143/593/689/696; StoreSetCL 1; VLQ 1 = **8 / 6 / 3** | **true** |
| `:593` `st_addr_ready_ptr` = "7 tokens in 2 files" at `StoreSetCL:126(×3)/176/194/208` + `Block:593` | StoreSetCL 6 on 4 lines + Block 1 = **7 / 2 files** | **true** (but its "Block:519 is a blank line" aside is false) |
| `:592` "`XIdxW = ceil(…)` … **exactly five sites**" | **six/seven** (`Block:47` ×2 forms, `Block:135`, `RAW:37`, `RAR:35`, `PSQ:33`, `VSQ:30`) + `VLQ:27` unmentioned | **false — S2 R-10** |
| `:595` "**unregistered-id count is 0**" | `g-P10` present in the file, absent from the register | **false — S2 R-9/R-11** |
| `:693` `hasException` "2 tokens … this file 19 … VSQ 7 … = 78" | 1 token; Block 20; VSQ 10; total **82** | **false — S3 #6** |
| `:58` "~71 uses / ~21 `is_before` / ~37 `is_not_before`" | **166 / 48 / 84** | **false — S3 #5** |
| `:71` I8 "the named-path set is a subset of the on-disk test set" | not re-measured (test-tree census out of scope for this file's pass) | **sampled/unverified** |
| `:596` sweep (g) "zero dead links" | all 42 relative `.md` links **resolve** | **true** |
| `:432` "0 of the 15 `docs/block_testplan/` files exist" | directory holds BAC/BPredUnit/Fetch/FTQ only | **true** |

---

## 6. Flags for the architect (spec gaps, open decisions)

1. **`sta_done` has no clear path on the normal free (R-2).** This is a *design* question as much as a text one: the ruling must say **where** the bit resets — the admission edge (`reserve_credits`, symmetric with `nsLsElem_resv[vsq_id]`) is the natural home, since `redirect_clean` already clears it there. Until it is ruled, ADR §20 M1's own failure mode survives on VSQ-id reuse. **This is the single highest-value item in this file.**
2. **M3's Block-side site must be chosen.** §8:716 already asserts one exists; either write it (§6.2 step 6 / §6.4a step 5 / §6.5 companion (4)) or amend the mapping. VSQ and PSQ are already applied.
3. **`DTLBPorts` requester census (R-3).** Needs one architect sentence stating (a) whether the Vector-LDU coalesce stage is a `LoadPorts` instance or a separate pipeline (Block `:212` vs `:218` vs LoadUnit `:11`), and (b) whether the load-side LRQ stale re-issue is absorbed into `LoadPorts` or is a second `+1`. The arithmetic `7` is only defensible under one of the four readings.
4. **`g-P10` has no ADR section (R-9).** Two files close a flag the authority never records. Either add it to ADR §19/§20 or rename it as an unnamed decision.
5. **`ls_insts[]`'s depth remains open** (§2.2 `:177`, §2.6 `:238`, §2.1 `:153`). The gate is stated and enforceable; the number is genuinely unruled. Registered as an open parameterization item — **not** a review defect, but it blocks any real VLEN-tier or multi-instruction-window configuration and should be assigned an owner.
6. **§20's R4 ring-distance residual (`[ring-distance-sizing]`) is registered at VSQ §8, not in Block §0 I19** — the invariant that *uses* the bound therefore does not point at the residual. Decide whether I19 carries a cross-ref or whether VSQ alone owns it.
7. **Block §7 sweep (c)/(d)/(f) are self-attestations with line-numbered measured status** — three of the seven are now false (R-10, R-11, S3 #4/#6). §20's closing note says such attestations should be **deleted rather than re-certified**; these were re-certified and drifted. Recommend converting to re-runnable checks or removing the numbers.
