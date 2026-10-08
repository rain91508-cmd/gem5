# A2b — the two virtual queues (VSQ, VLQ)

**Scope reviewed.**
ADR 0043 requirements homed in the two virtual-queue specs — §2/§3 (per-uop entries, linked cflows), §6a (VLQ per-uop), §8 (R1/R2/R3 + vstart three-case + STD routing), §10 (VSQ-only barrier placeholders), §11 (squash fan-out), §12 R1/R4 + the **R4 AMENDMENT**, §14 G-1/G-3 + **G-3 AMENDMENT** / **F1-B**, §15 R1/R2/R4/R5, §16 g-P5/g-L11/g-V4/g-V6, §17 g-11/g-13/g-21, §19 g-7/g-10, and **§20** (M1–M6 + the `link_head` / `fault` / `ring-distance` / `W4a-W4b` / `ORBSize` rulings) — read at the highest-numbered non-superseded statement — against
`docs/block_spec_cl/LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (323 lines) and
`docs/block_spec_cl/LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (196 lines), with
cross-checks into Block, LSQParentCL, PhysicalStoreQueue, StoreUnit, MergeBuffer and LRQ only where a ruling names a **producer** that the VSQ/VLQ consumes.

**Method.** Read both files end to end (§0–§8, in `sed`/`awk` windows; the longest VSQ lines are 4.9 KB), read ADR §10–§20 end to end, then ran targeted `grep -n` sweeps over the 15-file set for every mechanism token: `sta_done`, `sq_snap`, `link_head`, `link_next`, `credit_return`, `barrier_processed`, `set_barrier_processed`, `sc_released`/`non_spec_release`, `xhold`/`UnalignQueue`, `VSQSize/2`, `is_before`/`is_not_before`, `zero-participation`, `uops[]`, `NSQ`/`ORB`, `STO-5`/`cancel-then-survive`, `uop_drained`, `set_can_wb`, `is_placeholder_anchor`. Every verdict below is read from the live normative text; struck/tombstone text is not counted as evidence.

---

## 1. Verdict tally

| Verdict | Count | of which |
|---|---|---|
| APPLIED | 62 | 55 plain + 6 cross-ref (no VSQ/VLQ site by design) + 1 "as scoped" |
| PARTIAL | 8 | V5, V15, V25, V38, V55, V56 (VSQ) · L9, L18 (VLQ) |
| MISSING | 3 | V20 (`sta_done`), V41 (FENCE/CBO sentence — VSQ only), L11 (no-NSQ/ORB — VLQ only) |
| CONTRADICTED | 2 | V50 (`set_can_wb` bound), V51 (cancel-then-survive class) |
| OVERCLAIM | 0 | no live text claims more than it supports — see §6 #6 |
| N/A | 1 | V33 (STD routing, StoreUnit/PSQ-owned) |
| **Total** | **76** | 56 VSQ rows (V1–V56) + 20 VLQ rows (L1–L20) |

*(V41 and L11 are MISSING from *this file* only — the sentence exists in a sibling (Block §0/§11, LRQ §5, Block §6.4 step 3). V55's PARTIAL and V56's PARTIAL are the checklist facets of R-05 and R-08, not extra defects.)*

Severity tally: **S1 × 1 · S2 × 7 · S3 × 10.**

---

## 2. S1 findings (an implementer builds the wrong hardware)

### R-01 ADR §20 M1's `sta_done` conjunct is absent from the VSQ — the file that owns the retire walk — PARTIAL, S1

- **Requirement (ADR §20 M1):** "both facts gain an explicit **`sta_done`** conjunct … and both facts read **false** until it is set." The consumer is the VSQ's three-conjunct walk (`Homes:` Block §0, PSQ §3.1a/§3.4/§3.8, parent §3.4 — plus the walk that consumes them, which Block §0/PSQ:161/§3.4 both name as "**consumed by the VSQ retire walk (VSQ §1.2/§3.2 #1b)**").
- **Home checked:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` — `grep -c sta_done` = **0**; the walk's three-conjunct statements at `:16`, `:120`, `:123`–`:124`, `:132`, `:136`, and the §7 census row for R1-amended at `:264`.
- **What the text says:** `VSQ:124` — "**cflow-resident** — every cflow of the uop has a **real PSQ entry**: **no cflow ORB-resident**, and none stale/Nacked" — no `sta_done`; `VSQ:264` lists the R1-amended homes and omits M1 entirely.
- **Consequence:** an implementer coding §3.2 #1b from the VSQ's own restatements builds the three conjuncts **without** the pre-STA gate — exactly the hole M1 exists to close (a not-yet-STA'd store passes `retire_ready` and the `visibility` frontier, the younger load's RAW registration releases, the load completes on stale memory and there is nothing in flight to nuke). The producer side is correct (PSQ:77/:161/:167/:230, parent:151/:153, Block:45/:46/:505); the **consumer restatement** is the gap, and the brief's own warning — "a fix lands where the ruling was named and stops before the site that references it, and the referencing site is frequently the producer, not the consumer" — applies in mirror here.
- **Suggested fix:** add `∧ sta_done` to the conjunct list at `VSQ:16`, `:120`, `:123` (conjunction read), `:132`, `:136`, and to the §7 census row `:264`; one sentence in §1.2's `retire_ready` row naming `sta_done` as the first conjunct of the published pointer.

---

## 3. S2 findings

### R-02 `set_can_wb`'s per-cycle bound contradicts the walk it is fired from — CONTRADICTED, S2 (producer/consumer seam)

- **Requirement:** the retire walk retires up to `uopNum_max` uops per `retire_walk` call and "**Fire `set_can_wb(tid, vsq_id)` per retired entry**" (`VSQ:129`); §3.2 #1b's own bound (`VSQ:120`) and §4.2's bounds row (`VSQ:227`) both repeat "≤ `uopNum_max` entries per `retire_walk` call".
- **Home checked:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:46`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:43`, `LSQv2_LSQParentCL_SubBlock_Spec.md:67`.
- **What the text says:** `VSQ:46` — "`set_can_wb` | `(tid, vsq_id)` | **≤ 1/cycle** | … Fired per retired uop" (identical `≤ 1/cycle` at PSQ:43 and parent W12).
- **Consequence:** the payload is one `vsq_id` per call, so ≤1/cycle means one **uop** retired per cycle, while the walk's own declared bound is `uopNum_max` per call; the two cannot both hold. A build that honors the port bound serializes retire and breaks §3.2's stated bound and §4.2's "≤ `1 + uopNum_max` freed entries/cycle" arithmetic (trigger (b) is counted off the retire edges of that same pass, `VSQ:104`).
- **Suggested fix:** change the bound to `≤ uopNum_max/cycle (one call per retired entry, ≤ uopNum_max calls per retire_walk)` at the three sites, or declare the port as a batched list payload.

### R-03 The §20 ring-distance residual does not name the two carriers ADR §20 names — PARTIAL, S2

- **Requirement (ADR §20, the ring-distance ruling):** the lemmas "leave **two classes named by the spec itself unpinned** — (a) the **cancel-then-survive free** … and (b) the **predicted-store carriers (`block_ref`, `ss_dep.sq_idx`)**", and "**The residual is registered at VSQ §8's `[ring-distance-sizing]`**".
- **Home checked:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:161` (enumeration), `:164` (`block_ref`/`ss_dep.sq_idx`), `:176` (§3.3b (iii)), `:319` (§8's `[ring-distance-sizing]`).
- **What the text says:** `VSQ:176` — "a **cancel-then-survive** entry frees with **no retire at all** … while a **pure placeholder** takes one VSQ entry and **0 credit**"; `VSQ:319` — "the two lemmas pin the **drainable** and **RAW-registration** classes, but a **cancel-then-survive** entry … and a **pure placeholder** takes 1 VSQ entry at **0 credit**".
- **Consequence:** the second unpinned class (the `block_ref` / `ss_dep.sq_idx` predicted-store carriers, which name a *store* id that neither lemma bounds) is present in the **enumeration** at `:164`–`:165` but **absent from both statements of what the lemmas do not settle**; instead a third class (the placeholder's 0-credit sizing) is substituted, which §3.3b (iii) itself says is *safe* by the trigger-(b) coupling. The registered residual therefore reads as though only the sizing question remains, when ADR §20 says a **carrier class** remains unpinned.
- **Suggested fix:** in `:176` and `:319`, name both ADR classes — "and (b) the predicted-store carriers `block_ref`/`ss_dep.sq_idx`, whose `sq_snap`-style compare neither lemma bounds" — keeping the placeholder's 0-credit sizing as the *sizing* half of the same item.

### R-04 §20 M2's own diagnosis of §15 R1's false premise survives unmarked at three VSQ sites — PARTIAL, S2 *(independently found by A7c as EX-1)*

- **Requirement (ADR §20 M2):** "'it knows `nsLsElem` (from `write_addr`)' is **false for the very class the ruling exists to serve** — a uop squashed **before** STA never reached `write_addr`."
- **Home checked:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:47`, `:146`, `:267`.
- **What the text says:** `VSQ:47` — "computed by the PSQ, **which holds both terms (`nsLsElem` from `write_addr`, retained per `vsq_id`** …)".
- **Consequence:** the VSQ is one of the two files an implementer of the cancel path opens first (it owns `cancel_after`), and it states the argument M2 struck. The corrected form (`nsLsElem_resv[vsq_id]` latched at the admission edge) is applied at PSQ:69/§3.7 and Block:243/:631 but not at these three sites.
- **Suggested fix:** replace the parenthesis at `:47` and `:146` (and the matching clause at `:267`) with the M2 form: the pre-STA term is the **admission-edge reservation record** `nsLsElem_resv[vsq_id]`.

### R-05 No per-occupancy clear for `executed` / `barrier_processed` / `fault` / `link_head` — PARTIAL, S2 (state set-but-never-cleared)

- **Requirement:** every parked/holding state needs a named clearing event with a producer (brief step 4); the VLQ states the rule for its own file.
- **Home checked:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:73` (Reset column), `:79`, `:80`, `:81`, `:82`, `:90` (mutation discipline).
- **What the text says:** `VSQ:90` — "entries are **write-once-per-occupancy** (except `barrier_processed`/`executed`, single-writer each) — **and `link_head`**" — no clearing event is named for any of them; the Reset column reads `False`/`none` for `executed`/`fault`/`link_head`, and `barrier`/`barrier_processed` show `enq_alloc` (only) as the writer of the marker with **no** clearer.
- **Consequence:** on ring reuse (32/128 ids against far more dispatches) an entry written once with `executed = True` and re-carved for a new uop reads `executed = True` at §3.2 #1b before `set_executed` fires — the R1 gate is vacuously open for the new uop, and the placeholder's "executed = `barrier_processed`" rule (`VSQ:16`, `:132`) lets an unprocessed FENCE retire. The VLQ states the mirror rule explicitly (`VLQ:72` — "A freed slot's fields … are stale until re-allocation overwrites them — readers must check `allocated` first"); the VSQ has no such sentence and §3.1 #2's carve list (`allocated/rob_idx/uop_idx/nsLsElem/barrier`) does **not** include `executed`, `barrier_processed`, `fault` or `link_head`.
- **Suggested fix:** add to §3.1 #2's carve — "and clear `executed`/`barrier_processed`/`fault`/`link_head` on carve" — or state the VLQ's reader-checks-`allocated` discipline verbatim.

### R-06 `link_head` breaks on cancel (and is never cleared on drain) — PARTIAL, S2 (chain integrity)

- **Requirement (ADR §20):** "each **VSQ entry gains `link_head`** … the drain follows `link_head → next → …`", written by the **PSQ's first `write_addr`**.
- **Home checked:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:80` (writer), `:144` (cancel step 1 clears `allocated` only), `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:73`, `:106`, `:192`, `:220`.
- **What the text says:** `VSQ:80` — written "**the PSQ's `write_addr`, at the FIRST such call for this `vsq_id`**"; `PSQ:220` — the cancel clears "`allocated/addrValid/dataValid/has_exception/no_valid_translation/in_flight`" (no link fields); `PSQ:192` pops cflows one at a time and never says the chain is torn down.
- **Consequence:** (a) an entry that reached `write_addr` once and is then canceled keeps a `link_head` pointing at a freed `ps_idx`; the next occupant (different uop, possibly a **different** `vsq_id` … no — same id after rollback) inherits it until *its* first `write_addr`, so a second cancel or any reader of the head (PSQ §3.6's reader-guard note, the drain cursor's `vsq_id` + link position) resolves a stale id; (b) after the last pop, `link_head` still names a cleared entry while `uop_drained` fires — `cflow-resident` then reads false over a non-empty head, which is the settled-escape reading, but the field itself is never reset.
- **Suggested fix:** add `link_head` to PSQ §3.7's clear list and to §3.1's per-uop reset ("the first call sets it, the cancel clears it"), or state "the head is read only while `allocated ∧ ¬settled`".

### R-07 The cancel-then-survive free class is impossible under the file's own cancel rule — CONTRADICTED, S2

- **Requirement (ADR §20):** the cancel-then-survive free is one of the **two** classes the lemmas leave unpinned, and §3.2 #1a's STO-5 case is its named instance.
- **Home checked:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:113` vs `:144`, `:145`, `:136`.
- **What the text says:** `VSQ:113` — "an entry **canceled by `cancel_after`** (§3.3 step 1) that *survives* the squash … **after the cancel its entry is `allocated` again with zero cflows**, so 1a's three conjuncts are all **vacuous** and it frees immediately"; but `VSQ:144` — step 1 "**Clear `allocated` on entries with VSQ id `> boundary_vsq_id`**" and `:145` rolls `state_enq_ptr` back past them.
- **Consequence:** the class a ring-distance residual rests on is described by a mechanism that does not exist: step 1 clears `allocated` and removes the entry from the window, so nothing "is `allocated` again", and a vacuous trigger-(a) free at `VSQ:110` would advance `state_dealloc_ptr` over a non-allocated slot (§3.2 #5's hard raise: "a covered-but-unallocated entry is a hole"). Either the class is phantom — in which case the ADR residual overstates what is unpinned — or a "stopped NT/NC-load store" mechanism exists somewhere and is stated nowhere in the set (`grep survive` finds no such producer).
- **Suggested fix:** state where the canceled-but-not-removed entry comes from (a `canWB` carve-out? a stopped non-temporal store?), or retract `:113` and re-name the second unpinned class as the `block_ref`/`ss_dep` carriers (R-03).

### R-08 `is_placeholder_anchor` is carried on `enq_alloc`'s payload and read nowhere — PARTIAL, S2

- **Requirement:** payload shape and consumer must agree on both sides of a call (brief step 4).
- **Home checked:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:36` (payload) vs `:97` (the carve, which writes `barrier` only); set-wide `grep -rn is_placeholder_anchor` = **1 hit, this file only**.
- **What the text says:** `VSQ:36` — "`(tid, reqs: [(rob_idx, uop_idx, nsLsElem, barrier, is_placeholder_anchor)] ≤ StoreInsertPorts)`"; `VSQ:97` — "write `allocated/rob_idx/uop_idx/nsLsElem/barrier`".
- **Consequence:** the payload's `barrier` bit alone distinguishes a placeholder, so the second, differently-named flag is undefined (is a q-load anchor `barrier = 1, anchor = 1` while a FENCE is `barrier = 1, anchor = 0`? the text never says) and never reaches state. The admission test at `:96` ("a pure placeholder needs none" of the credits) cannot be evaluated without it, so the parent's and this structure's carve disagree about what a req contains.
- **Suggested fix:** either drop `is_placeholder_anchor` from `:36`, or define it and add it to the `:97` carve list with its effect on `nsLsElem = 0` / the admission conjunction.

### R-09 §12 R1's homes are §2/§3.2 but neither carries the sample — PARTIAL, S2 (citations only)

- **Requirement (ADR §12 R1):** "`Homes: Block §3.5(a)/§6.3, LoadUnit §1.1/§3.9, **VSQ §2/§3.2**`."
- **Home checked:** `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` — §2 (`:69–:91`) has **no** `sq_snap` row; §3.2's two steps are the FREE/DEALLOC step and the RETIRE walk, and `sq_snap` appears in §3.2 only in Lemma R's prose (`:173`).
- **What the text says:** `VSQ:263` (§7's own R1 census) — homes "**§0 …; §3.1 #2; §3.3a; §6**" — i.e. the spec itself relocated the home to a `### 3.3a` subsection.
- **Consequence:** a reader following ADR §12's `Homes:` line lands in §2 and §3.2 and finds no sampling statement; the mechanism is present (§3.3a `:180`, §3.1 #2 `:97`, §0 `:15`, and the actual latch is parent W18a `parent:190`) so this is a citation defect, not a mechanism defect.
- **Suggested fix:** one line in §2 and one in §3.2 pointing at §3.3a ("`sq_snap`'s statement: §3.3a — this section produces `state_enq_ptr`, the frontier the sample reads").

---

## 4. S3 findings (clarity / naming / citation / hygiene — one line each)

1. **`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:190`–`:199`** — §3.6 states five of §10's six companions (the "FENCE and a CBO are never the same VSQ entry" sentence is absent); `grep -ic cbo` in the file = **0** — the sentence is ADR-only (Block §0/§11 own it).
2. **`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:80` / `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:73,:106`** — the incremental-threading rule (first arrival sets `link_head`, each later arrival links its **predecessor's** `next`) is stated in neither file (`grep 'arrival order\|predecessor'` = 0 hits in both); only `PSQ:186` pins the resulting order for the 2-cflow case.
3. **`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:86`** — "its entry and its **`uops[]`** record would leak" is stale: ADR §20 deleted `uops[]` for `ls_insts[]`, which the same file's §7 (`:190`) spells correctly.
4. **`LSQv2_VirtualLoadQueue_SubBlock_Spec.md`** — no statement that the load side needs **no NSQ and no ORB** (ADR §6a); the sentence lives at `LSQv2_LoadQueueReplay_SubBlock_Spec.md:192` and `LSQv2_Block_Spec.md:525`.
5. **`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:86`, `:167`** — the VLQ cites Q40 but has no site for Q40's per-uop-destination scoreboard or for §16 `g-V6`; both are MergeBuffer's (`LSQv2_MergeBuffer_SubBlock_Spec.md:56`, `:123`) — correct ownership, but the VLQ does not say whose half it is.
6. **`LSQv2_Block_Spec.md:53` vs `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:43`** — the exported pointer is spelled **`ldWbPtr`** in Block's §0 term table and in Block's sub-block map (`:417`), and `ld_wb_ptr` everywhere else (9 hits in the VLQ, 13 in RAR, 8 in LRQ); the spelling sweep at `Block:593` polices frontier names but not this one.
7. **`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:173`** — Lemma R cites "`§3.2 #1a's STO-5 scoping`" for `state_dealloc_ptr ≤ state_retire_ptr`, but `#1a`'s STO-5 note (`:112–:116`) concludes the **opposite scope** (it says the blanket no-pass claim is false); the lemma needs "`canWB` gates drain, `canWB` is set only by the walk" as its grounds, which it states in the preceding sentence — the citation is dangling, not the argument.
8. **`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:113`** — "a stopped **NT/NC-load** store" (`NT` undefined set-wide; the set's NC token is "non-cacheable") is the only description of the cancel-then-survive survivor.
9. **`LSQv2_LSQParentCL_SubBlock_Spec.md:139`** — cites "VSQ §1.1/§3.6 #1" for `set_barrier_processed`'s setter but the §1.2a read-mesh (`:31–:46`) has **no row** for the setter's resolver, though it rows `reader_guard`, `redirect_rob_idx`, frontiers and `ld_wb_ptr`.
10. **`LSQv2_LSQParentCL_SubBlock_Spec.md:152`** — the `retire_ready_frontier` row defines the pointer as "not yet (all cflows PSQ-resident ∧ RAW check complete)" **without** the `sta_done` conjunct its sibling `visibility` row (`:151`) spells out; the next clause at `:153` does carry it, so the row is self-inconsistent from one sentence to the next.

---

## 5. Full requirement checklist

### VSQ

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| V1 | §12 R1 — `sq_snap` sampled **pre-own-reserve** at the instruction's dispatch position | APPLIED | `VSQ:15`, `:97`, `:180`; producer latch `LSQParentCL:190` |
| V2 | §12 R1 consequence (a) — AMO's own SQ half at `vsq_id ≥ sq_snap`, cycle broken with no new term | APPLIED (cross-ref) | `VSQ:15`, `:180`; proof homes Block §0/§6.3 named at `VSQ:180` |
| V3 | §12 R1 consequence (b) — forwarding window `vsq_id < sq_snap` provably empty | APPLIED (cross-ref) | `VSQ:15` ("the consumer-side proof lives there"), `VSQ:242` test |
| V4 | §12 R1 consequence (d) — an `aq`-load anchor excludes its own placeholder likewise | APPLIED | `VSQ:15`, `:24`, `:76`, `:201` (shares the load's `rob_idx`) |
| V5 | §12 R1 **homes §2/§3.2** | PARTIAL | §2 has no `sq_snap` row; §7 relocates to §0/§3.1 #2/§3.3a (`VSQ:263`) — **R-09** |
| V6 | §12 R4 — RETIRE and FREE are **two events, two pointers**; entry holds slot + age key enqueue→fully-drained | APPLIED | `VSQ:71`, `:75`, `:84`, `:85`, `:102`, `:129`, `:138` |
| V7 | §12 R4 — **fix `VSQ:94`'s "clear `allocated` at retire"**; no surviving sentence says so | APPLIED | struck at `VSQ:102`, `:256`; `Block:683` records the strike; no live sentence |
| V8 | §14 R4 AMENDMENT (i) — free rule is necessary, **not sufficient** | APPLIED | `VSQ:153`, `:152` |
| V9 | §14 R4 AMENDMENT (ii) — sufficient condition = the half-range / **ring-distance bound** | APPLIED | `VSQ:155` |
| V10 | §14 R4 AMENDMENT (iii) — hard assert surviving-reference span **< `VSQSize/2`** | APPLIED | `VSQ:157`; `Block:82`/`:507` identical |
| V11 | §20 ring-distance — **enumerate** what a live reference IS | APPLIED | `VSQ:161–:167` (four carriers + derived-key carve-out) |
| V12 | §20 ring-distance — **Lemma R** stated | APPLIED | `VSQ:173` (citation dangling — S3-7) |
| V13 | §20 ring-distance — **Lemma V** stated | APPLIED | `VSQ:174` |
| V14 | §20 ring-distance — text does **NOT** overclaim the derivation as complete | APPLIED | `VSQ:176` "the residual is ARCHITECT (flagged, not decided here)" |
| V15 | §20 ring-distance — **both** unpinned classes named | PARTIAL | `block_ref`/`ss_dep.sq_idx` in the enumeration (`:164`–`:165`) but not in `:176`/`:319` — **R-03** |
| V16 | §20 ring-distance — residual registered at **§8 `[ring-distance-sizing]`** | APPLIED | `VSQ:319` (PARTLY CLOSED, architect item) |
| V17 | §20 ring-distance — the former "128 vs 64 headroom" derivation **WITHDRAWN** | APPLIED | `VSQ:176`, `:244`, `:319`; no live headroom derivation |
| V18 | §14 G-3 — walk reads the parent's `retire_ready` and ANDs its own `executed` | APPLIED | `VSQ:46`, `:120`, `:123` |
| V19 | §14 G-3 AMENDMENT — `#1b` states the walk advances past **settled** entries | APPLIED | `VSQ:127`, `:110`, `:197` |
| V20 | §20 **M1 `sta_done`** conjunct visible to the consumer walk | **MISSING** | `grep sta_done VSQ` = 0; restatements `:16`,`:120`,`:123`–`:124`,`:132`,`:136`,`:264` — **R-01** |
| V21 | §20 **M3** — FREE/DEALLOC takes **two triggers** | APPLIED | `VSQ:17`, `:104`, `:105`, `:106`, `:197`, `:224`, `:226`; `PSQ:196` |
| V22 | §20 M3 — **`uop_drained` not overloaded**; strict meaning preserved | APPLIED | `VSQ:48`, `:108`, `:197`, `:247` |
| V23 | §20 M3 — rationale (**128 FENCEs wedge dispatch**) stated at both homes | APPLIED | `VSQ:106`, `:197`; `PSQ:196` |
| V24 | §20 — `link_head` **in the §2 field table** | APPLIED | `VSQ:80` (writer, home rationale, single-writer split) |
| V25 | §20 — incremental threading (first sets head, later link predecessors) stated | PARTIAL | neither VSQ nor PSQ states it — S3-2 |
| V26 | §20 — `entries[i].fault` **KEPT**, distinct from PSQ `has_exception` | APPLIED | `VSQ:82` (both facts contrasted), `:192` |
| V27 | §20 — `entries[i].fault`'s **producer named** | APPLIED | `VSQ:40` (`set_executed`'s `fault` leg), `:82`, `:188`, `:192`; test `VSQ:245` |
| V28 | §8 R1 — head-early per-uop drain, `executed`-gated at the ROB head | APPLIED | `VSQ:15`, `:102`, `:118`, `:129` |
| V29 | §8 R1 **AMENDED** (§13 R5 / §20 M1) — PSQ-resident ∧ check-complete | APPLIED | `VSQ:16`, `:46`, `:118–:136`, `:264` (the `sta_done` half: **V20**) |
| V30 | §8 R2 drain-then-trap; §8 R3 post-vstart cancel | APPLIED | `VSQ:134`, `:135` |
| V31 | §8 — the **vstart three-case** semantics | APPLIED | `VSQ:147` |
| V32 | §8 — `storesInFlight` counts **allocated cflow entries**, not credits | APPLIED (cross-ref) | `Block:506`, `PSQ:178`, parent W10 — no VSQ-side site (correct) |
| V33 | §8 — **STD routing** (vstd latch, per-cflow `write_data`, STD-before-STA temp store) | N/A | no VSQ-side site by design; StoreUnit/PSQ own it (`VSQ:236` "drain gating (PSQ)") |
| V34 | §17 **g-13** — the VSQ head walk owns R2/R3 and computes `elem` (`vstart = uop_idx·(VLEN/EEW) + elem`) | APPLIED | `VSQ:134`, `:188`, `:245`, `:293`, `:307` |
| V35 | §2 — **one VSQ entry per uop at dispatch, in order**, carrying `nsLsElem` | APPLIED | `VSQ:96`, `:97`, `:78` |
| V36 | §20 **M2** — `reserve_credits` keyed by `vsq_id`; VSQ returns the id for the key | APPLIED | `VSQ:36`, `:78`, `:274`, `:235` |
| V37 | §15 **R1** — the **PSQ** computes the cancel return; `redirect_clean` payload has **no `credit_return`**; VSQ holds no credit-return state; `[g-20]` closed | APPLIED | `VSQ:38`, `:47`, `:146`, `:246`, `:312`; set-wide `grep credit_return` has **no VSQ field** |
| V38 | §15 R1 — the *rationale* sentence must not be the M2-struck premise | PARTIAL | `VSQ:47`, `:146`, `:267` — **R-04** |
| V39 | §10 — VSQ-only placeholders + **six companions** | APPLIED | `VSQ:194` (1 `barrier_processed`), `:195` (2 addr-ready hold), `:196` (3 visibility clause), `:197` (4 drain gate), `:198` (5 scalar-only), `:199` (6 rl/AMO real PSQ) |
| V40 | §10 — placeholder carries the anchor's `rob_idx`; **aq-load anchor shares the load's** | APPLIED | `VSQ:24`, `:76`, `:201` |
| V41 | §10 — a **FENCE and a CBO are never the same VSQ entry** | MISSING (in this file) | `grep cbo VSQ` = 0 — **S3-1** (owned by Block §0/§11) |
| V42 | §10 — placeholder **release next-cycle** + §3.6 flag discipline | APPLIED | `VSQ:226`, `:194` |
| V43 | §19 **g-10** — `barrier_processed` setter rides the parent's rob-keyed ROB-head walk (no new state) | APPLIED | `VSQ:39`, `:194`, `:306`; `LSQParentCL:259` |
| V44 | §17 **g-11** — `sc_released`/`non_spec_release` **FULLY RETIRED**, no live role | APPLIED | `VSQ:9`, `:194`, `:298`, `:313`; no live role anywhere in the 15 |
| V45 | §14 **G-13** superseded by §15 R4 — tombstones only, no live `xhold`/UQ | APPLIED | `VSQ:269` (UQ recorded **deleted**); `grep xhold VSQ` = 0 |
| V46 | §11 — VSQ's role in the **squash fan-out**; §15 R1 moved the cancel return to the PSQ | APPLIED | `VSQ:38`, `:144–:147`, `:246` |
| V47 | §14 **G-3 AMENDMENT / §17 g-21** — the five-frontier monotonicity obligation | APPLIED (cross-ref) | `VSQ:19`, `:300`; home Block §7 (`Block:567`) |
| V48 | §20 `W4a`/`W4b` attribution | APPLIED | `VSQ:9`, `:277`, `:295`, `:309` (W4b owns both PSQ fires) |
| V49 | §20 `ORBSize = PSQSize/4` (size) vs §2.3 (rationale) | APPLIED (cross-ref) | no VSQ-side sizing claim; `Block:190`, `:237` |
| V50 | `set_can_wb` per-cycle bound consistent with the walk's bound | **CONTRADICTED** | `VSQ:46`/`PSQ:43`/`parent:67` vs `VSQ:129` — **R-02** |
| V51 | §3.2 #1a — the cancel-then-survive class exists as described | **CONTRADICTED** | `VSQ:113` vs `VSQ:144`/`:145` — **R-07** |
| V52 | Two-pointer discipline: FREE condition **non-vacuous for every entry class** | APPLIED (as scoped) | `VSQ:104–:110`, `:136` (drainable scoped assert), `:112` (ordering note corrected); the only residual is V51 |
| V53 | `is_before`/`is_not_before` polarity correct at every VSQ site | APPLIED | 3 uses, all `(frontier, reference)`: `VSQ:174`, `:319`, `:314`; no `is_before` in the file; `Block:58` is the definition |
| V54 | §8 Open Items — no live "STILL OPEN" for a ruled flag; self-attestations tested | APPLIED | `VSQ:304–:323` — 13 tombstones, all `~~CLOSED~~` with a citation; **no** `grep VERIFIED\|STILL OPEN\|grep =` hit in the file |
| V55 | per-occupancy state hygiene (a named clearing event for every field set at carve or by a port) | PARTIAL | `VSQ:73`–`:86`, `:90`, `:97` — **`executed`/`barrier_processed`/`fault`/`link_head` have no clearer — R-05** |
| V56 | `enq_alloc` payload ⇄ consumer agreement | PARTIAL | `is_placeholder_anchor` unread — **R-08** |

### VLQ

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| L1 | §6a — **VLQ = per-UOP ledger**, one entry per load uop at dispatch, freed at uop completion (scalar = 1 uop = 1 entry) | APPLIED | `VLQ:10`, `:14`, `:33`, `:78`, `:79`, `:90` |
| L2 | §6a — **per-flow range reservation retired** (no range arithmetic) | APPLIED | `VLQ:14` (SUPERSEDED), `:16` ("the VLQ no longer consumes them"), `:65` (`vec_head`/`head_num` struck), `:79` (allocation writes no range) |
| L3 | §6a — **whole-range marking retired** (per-uop mark instead) | APPLIED | `VLQ:35` (`mark_range_committed` struck, supersession note in the same cell), `:191` (retired before implementation) |
| L4 | §6a — closes **A-2** (shared uop-granular space) and **B-13** (no ranges to split) | APPLIED | `VLQ:14`, `:102`, `:179` |
| L5 | §6a — squash is **uop-granular**; no range-split rule exists | APPLIED | `VLQ:36`, `:102` |
| L6 | §15 **R2** — zero-participation uop completes **VACUOUSLY**; **§3.5 is a named home** | APPLIED | `VLQ:108` (§3.5 heading) + `VLQ:121` (the full statement: empty set, `vstart ≥ vl` / all-masked, `create_vec_load` with undisturbed `old_vd` per `vta`, mark fires, entry frees); also `VLQ:86`, `:178`, `:190` |
| L7 | §15 R2 — the mechanism home agrees on the **trigger** (`alloc_slot`/`vec_exec_context`, not an arrival) | APPLIED | `VLQ:121` names `MergeBuffer §3.2 #1/#3` and states the trigger; `MB:90` identical |
| L8 | §15 R2 — a zero-participation uop is **not** a never-completing hold | APPLIED | `VLQ:86`, `:121`, `:178` |
| L9 | §11 **Q40** — per-uop `create_vec_load`; **per-uop-destination vector scoreboard** | PARTIAL | `VLQ:86`, `:167` cite Q40; the scoreboard has no VLQ site (MergeBuffer `LSQv2_MergeBuffer_SubBlock_Spec.md:56` owns it) — **S3-5** |
| L10 | §16 **g-V6** — a below-`vstart` re-issued uop **SKIPS the value write** | APPLIED (cross-ref) | `LSQv2_MergeBuffer_SubBlock_Spec.md:123`, `:161`, `:212` owns it; the VLQ has no site (correct — it writes no value); `VLQ:86` names the no-access semantics |
| L11 | §6a — the load side needs **no NSQ and no ORB** (LRQ-full stalls generation at the source) | MISSING (in this file) | no NSQ/ORB statement in the VLQ — **S3-4** (LRQ `:192`, Block `:525`) |
| L12 | Squash behaviour and its interaction with the **LRQ's generation-time allocation** | APPLIED | `VLQ:36`, `:102` (canceled uop's cflows die via LRQ §3.5), `VLQ:179` (the cross-assert); `VLQ:121` |
| L13 | §6a — entries leave **in program order driven by completion**, never by ROB commit; `ld_wb_ptr` = oldest not-yet-completed uop | APPLIED | `VLQ:10`, `:43`, `:90`, `:92` |
| L14 | `commit_loads` **frees nothing** (frozen port → watermark + assert only) | APPLIED | `VLQ:37`, `:110`, `:121`, `:148`, `:181` |
| L15 | §3.5 `is_not_before` — cited from Block §0, not redefined | APPLIED | `VLQ:117` ("Block §0's predicate (MC-11 — cited, not redefined)") |
| L16 | Completion-driven dequeue **bounded** (stop condition + per-cycle bound stated) | APPLIED | `VLQ:90` (≤ `VLQSize`, stops at first hole), `VLQ:163`, `:177` |
| L17 | Cancel walk **bounded** with stop condition / resume state | APPLIED | `VLQ:102` (window `(boundary_pos, enq_ptr)`, ≤ `VLQSize`, single pass) |
| L18 | `mark_committed` payload matches **both** producers (LoadUnit, MergeBuffer) | PARTIAL | `VLQ:34` list-of-pairs vs LoadUnit `:77` flat 3-tuple — arity mismatch recorded at `VLQ:34` ("being aligned to the same pair … the V family's pass carries that edit") |
| L19 | §8 Open Items empty / no ruled flag presented open | APPLIED | `VLQ:194` (heading) + `VLQ:196` — "None … nothing in this file is open" |
| L20 | No self-attestation of the banned form | APPLIED | one `confirmed against Block §6.1` at `VLQ:121`, which is a cross-reference to a mechanism that does state it (`Block:498`) |

---

## 6. Flags for the architect (spec gaps, open decisions)

1. **`sta_done`'s consumer restatement (R-01) is the only S1.** The ruling, the producer, the publication table and Block's fact rows all carry it; the VSQ walk's own five restatements do not. This is precisely the class ADR §20's closing note warns delivers per-ruling checklists — `§20 M1`'s `Homes:` line does not list the VSQ at all, so the omission is arguably the **ADR's** omission, not the spec's. Recommend adding "VSQ §0/§1.2/§3.2 #1b/§7" to M1's homes.
2. **The cancel-then-survive class (R-07) does not exist under the text as written**, yet it is load-bearing twice: it is the sole reason the dealloc pointer may pass the retire pointer (`VSQ:112`), and it is one of the two classes ADR §20 declares unpinned from the ring-distance bound. Either name the mechanism that re-`allocates` a canceled entry, or the §3.3b/§8 residual shrinks to the `block_ref`/`ss_dep` carrier class (R-03) — and the assert's operand set changes with it.
3. **`set_can_wb ≤ 1/cycle` (R-02)** needs one of: a batched payload, a widened bound, or a stated `uopNum_max`-cycle retire drain. The three sites disagree with the walk's own bound in the same file.
4. **Per-occupancy clearing of `executed`/`barrier_processed`/`fault`/`link_head` (R-05/R-06)** is an open design point: the VLQ answers it with a reader discipline (`VLQ:72`); the VSQ has neither that sentence nor a carve-time clear. Recommend the architect pick one and state it in §2's mutation discipline.
5. **`is_placeholder_anchor` (R-08)** is an undefined third flag on `enq_alloc`'s payload alongside `barrier`; one of the two should be deleted or they should be defined as a pair.
6. **Ring-distance sizing remains the open architect item it says it is** (`VSQ:319`, `Block:82`): the bound is `< VSQSize/2`, the lemmas cover two classes, the generation-tag alternative is still offered, and **neither file overclaims**. No action beyond R-03's naming fix.
7. **Out of area, flagged while reading:** the `retire_ready` parent row (`LSQParentCL:152`) omits `sta_done` in its definition while its own next clause and its sibling row carry it — the parent agent's file, but the same M1 residual.
