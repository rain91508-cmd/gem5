# ADR 0043 §16–§19 (the `[g-*]` grill close + the five architect rulings) — LSQv2 review 2026-10-09

Reviewer slice: ADR 0043 §16 (line 176), §17 (190), §18 (201), §19 (211, incl. §20's correction
embedded in its heading). Authority read: ADR 0043 at HEAD `720fef444f`; the 15 `LSQv2_*` specs;
BRIEF §4 evidence rules applied to every citation below (each `file:line` opened and read).

## Verdict

My slice is **substantially faithful on the emptiness axis**: after an independent census there is
**no ruled `[g-*]` flag presented as OPEN anywhere in the 15 specs** — every §8 register row and
every `[g-*]` token in normative body text carries a CLOSED / RULED / TOMBSTONED / STRUCK /
superseded marker (census below). The §19 heading's "EMPTY" correction is therefore no longer live
in the spec text: `[g-P1]` is closed at `LQSupport:166`, `[g-14]` at `PSQ:378` / `StoreUnit:306` /
`VSQ:317`. The §16–§17 rulings are applied at their named homes and, unusually, also at their
dependents (W20, W4a/W4b, W19b, W21, the fifth frontier, the pacing pair). The residual defects are
of a **different** shape than last round: (1) one file (`RAW`) still carries the **pre-§20**
`g-V4-adjacent`/`g-16` port attribution that §20 struck, contradicting its own §3.3 and four sibling
files; (2) the `store_addr_writeback` payload still *declares* a store-side `rob_idx` that §18's own
ruling establishes two of the three producers cannot hold, with no stated value or optionality —
while `RAW §8` claims "Nothing is owed and nothing is open"; (3) three §18/§19 rulings are
**PARTIAL at their own named homes** (`Parent §1.2a/§1.2b` for `g-9`, `Parent §1.2b` W12 + `§2` +
`VSQ §7` for `g-10`, `Parent §1.2b`/`VLQ §1.1`/`VSQ §1.1` for the `accept_vec_uop` convention); and
(4) two stale "still owed / not-yet-authored" debts survive in `TB:176` and `PSQ:377`.

## Flag ledger (how it was parsed)

Method: `python3` regex `\[?g-[A-Za-z0-9]+(-[A-Za-z0-9]+)?\]?` over the ADR line ranges
176–189 (§16), 190–199 (§17), 201–210 (§18), 211–218 (§19); bullets counted as the ruling units;
duplicates inside one line counted once; the `Homes:` clauses were then parsed separately
(`Alias §N.M` tokens) and every token validated against the *target file's real heading list*.

| § | bullets | distinct `[g-*]` ids | ids |
|---|---|---|---|
| §16 | 9 | 11 | `g-P5`, `g-1`, `g-P6`, `g-15`, `g-16`, `g-PE`, `g-L15`, `g-cc-split`, `g-V6`, `g-L11`, `[g-dealloc-source]` (named as the same-event residual, not separately ruled) |
| §17 | 7 (sizing / `g-22` / behaviour / MergeBuffer-V16 / call shapes / singletons / register integrity) | 31 | `g-2`,`g-3`,`g-4`,`g-V3`,(+ non-`g` `S1a`),`g-22`,`g-11`,`g-13`,`g-17`,`g-19b`,`g-L13`,`g-V7`,`g-V8`,`g-V9`,`g-V10`,`g-V4`,`g-V5`,`g-P4`,`g-P9`,`g-P7`,`g-P2`,`g-18`,`g-L14`,`g-L12`,`g-frag1`,`g-21`,`g-testplan`,`g-V4-adjacent`,`g-8`(tombstone),`g-19`(grouping), + cross-refs `g-15`/`g-16` |
| §18 | 3 rulings | 2 + 1 non-`g` pin | `g-9`, `g-store-pc-carrier`, and the `accept_vec_uop` naming pin (ADR calls it "the `accept_vec_uop` pin", VectorLSQ numbers it Q1) |
| §19 | 2 rulings | 2 (+2 in the §20 correction) | `g-7`, `g-10`; the heading's bracket names `g-P1`, `g-14` |

Union over §16–§19: **46 distinct `[g-*]` ids**; 43 of them are ruled/closed by §16–§19, 2 by §20
(`g-P1`, `g-14`), 1 is a tombstone of an id with no subject (`g-8`). Ruling units: 9 + 7 + 3 + 2 = 21.
The five architect rulings named in the task = §18's three (`g-9`, `accept_vec_uop`, `g-store-pc-carrier`)
+ §19's two (`g-7`, `g-10`).

`Homes:` phantom test (§16–§19, 113 `Alias §N.M` tokens parsed): **0 phantom LSQv2 homes** at HEAD.
Every external home resolves too — `ReadOperand §1.4` (`ReadOperand_Block_Spec.md` has 1.1–1.7),
`WriteBack §3.4`/`§1.2` (has 1.1–1.10, 3.1–3.8), `DTLBProbeCL §0/§1.1/§1.6/§3.5/§7`.
Whole-set citation test (all 15 specs, alias-qualified `Alias §N.M`, 2275 occurrences): **1
unresolved**, and it is a *quoted historical* bad citation (`VectorLSQ:248` records that the earlier
text read "Block §1.2's `VLoadPorts` row" and that MC-5 fixed it to §2.3). The commit-`1d3c55aaca`
claims are therefore **re-tested and refuted as live defects**: no `LRQ §3.10` citation exists
anywhere (`grep -rn "LRQ §3\.\(9\|10\)" LSQv2_*.md` → no output; `LRQ`'s §3 list is
3.1, 3.2a, 3.2, 3.3–3.8, and every `§3.10` hit belongs to `LoadUnit`, which has a real §3.10), and
the §15 R3 / `Block §2.2`-vs-`§2.3` citation class is clean set-wide (`DTLBProbeCL:41` cites
"ADR 0043 §15 R3" against `Block §2.3`, which is where `DTLBPorts` lives).

## Findings

### F-01 [MAJOR][D][B][A §18 `g-store-pc-carrier`] `store_addr_writeback` declares a store-side `rob_idx` that two of its three producers provably do not hold, with no stated value or optionality
- Where: `RAW:44` (`LSQv2_LoadQueueRAW_SubBlock_Spec.md` §1.1) + `Parent:80` (§1.2b W4b) + `RAW:218` (§8) + `PSQ:267` (§3.9) + `RAW:76` (§2)
- Quote (`RAW:44`): "`(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] ≤ MaxFlowNum + storeAddrPorts slots per call, one slot per cflow …)`" and, in the same row: "**The `rob_idx` field's residual (RULED — ADR §18, then re-keyed by ADR §20; §8's entry):** this tuple keeps its `rob_idx` … and the two **PSQ-side** fires hold neither `rob_idx` nor `pc` (PSQ §3.9 has no `rob_idx` and no `pc`)."
- Quote (`Parent:80`, W4b = "PSQ → RAW", sites 2 and 3): "**`store_addr_writeback(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] …)` — the callee's declared payload verbatim (RAW §1.1, which is authoritative and carries BOTH `tid` and `rob_idx`; this row's former `store_addr_writeback(vsq_id, paddr, byte_present, whole_line)` was missing them)** … the **age key is `vsq_id`** (ADR §14 G-1's AMENDMENT — the PSQ holds no `rob_idx`"
- Why it is a defect: premise 1 — the callee signature demands a per-slot `rob_idx` and the parent's W-row for the **PSQ-sourced** fires restates it "verbatim", calling RAW §1.1 authoritative. Premise 2 — `PSQ:267`: "The PSQ holds **no `rob_idx`** — the `write_addr` slot tuple (§1.1) does not carry one, and neither §2 field table has one — so a fire keyed on `rob_idx` would be **unformable here**". Inference: the PSQ must either fabricate a field the rulings say it does not hold (and §18 forbids: "No new PSQ state, no payload growth, no `pc` plumbing") or violate the declared payload. No spec states the presented value, marks the leg optional/don't-care, or narrows the signature for sites 2–3; `RAW:76` confirms `rob_idx` is still *consumed* in RAW (of the load's entry: "`rob_idx` is the oldest-select tie-break and the anchor source"), so the reader cannot infer the store-side leg is dead from the payload row alone. Aggravating: `RAW:218` declares the closure complete — "**Nothing is owed and nothing is open.**"
- Restores: ADR 0043 §18 (`g-store-pc-carrier`: "the PSQ-side fires … present **`vsq_id`** — which they hold"), with §14 G-1's AMENDMENT (MC-13).
- Fix direction: make the callee payload's store-side identity leg explicit per site — either drop the store `rob_idx` from `store_addr_writeback`'s slot tuple (the guard/age already use `vsq_id`/`sq_snap` per §3.3 P0/P1) or declare it `Optional`/`None` for the two PSQ-side fires and say what RAW does with a `None`; then re-point `Parent:80`'s "verbatim … carries BOTH `tid` and `rob_idx`" claim.

### F-02 [MAJOR][B][A §17 `g-V4-adjacent` as struck by §20] `RAW §7` still assigns both PSQ-side RAW fires to `W4a` — the attribution §20 struck — contradicting `RAW §3.3` and four siblings
- Where: `RAW:212` (§7) vs `RAW:109` (§3.3), `PSQ:269`/`PSQ:383`, `VSQ:318`/`VSQ:332`, `StoreUnit:309`, `Parent:290`
- Quote (`RAW:212`): "`g-16`/`g-V4-adjacent`/`g-V4` (the two PSQ-side RAW-fire **port attributions** ride **W4a**; the **deferred re-query edge itself** — the third `store_addr_writeback` fire site — is the parent's **`W4b`**, distinct from `W4` (STA-s1) and `W4a` (TLB re-issue)"
- Contradicting quote (`RAW:109`, same file): "**Site 2 (W4b, PSQ §3.6 promotion)** … **Site 3 (W4b, PSQ §3.9 deferred)**"; (`PSQ:269`): "**`W4a` carries the DTLB re-issue ONLY — the port attribution of THIS handler's RAW fire is `W4b`'s, not `W4a`'s (ADR §20's `W4a`/`W4b` reconciliation)**"; (`Parent:290`): "**`W4b`** — the PSQ §3.9 **deferred RAW re-query** needed its own W-row, because PSQ §3.9 and RAW §3.3 both cite 'the parent's `W4a`'".
- Why it is a defect: one row per direction is the set's own rule (`Parent §1.2b` W4a row: "`translate_req` re-issue … and nothing else"). `RAW §7` is the file's v1-delta/registration table and states the opposite split (site 2 on `W4a`, site 3 on `W4b`); an implementer routing RAW's three fire sites from §7 would put the promotion fire on the DTLB row. Note this is **APPLIED-WRONG / stale-pre-§20**, not an open flag: §17's own sentence ("the PSQ's two RAW-fire port owners are `g-16`'s") was struck by §20, and §7's text inherited it un-struck.
- Restores: ADR 0043 §17 singletons bullet ("**STRUCK at §20: both PSQ-side RAW-fire port owners are `W4b`'s**") + §20's `W4a`/`W4b` reconciliation.
- Fix direction: restate the §7 row to the §20 split verbatim (W4 = site 1 only; W4a = entry-driven `translate_req` → DTLB only; W4b = sites 2 ∧ 3), matching `RAW §3.3:109`.

### F-03 [MAJOR][A][C] §18 `g-9`'s two named Parent homes are empty — the ruled `VEC_LFST_ENABLE` input has no route or mesh row anywhere in the set
- Where: named homes `Parent §1.2a` / `Parent §1.2b` (ADR 0043:205 `**Homes:** Block §2.2/§2.3/§7 · StoreSetCL §1.0/§1.1/§5/§7.1 · StoreUnit §1.2 · Parent §1.2a/§1.2b`); landed at `StoreSetCL:38`, `StoreSetCL:155`, `StoreSetCL:159`, `Block:226`, `StoreUnit:70`, `TB:175`
- Quote (`StoreSetCL:159`): "| `VEC_LFST_ENABLE` | combinational **static-configuration input**, 1 bit — a configuration wire, **not** a CalleeIfcCL method | combinationally at `alloc_store`'s LFST/`storeList`-effect gate (§3.1 #4) … A write to the bit takes effect at the next `alloc_store` |"
- Evidence of absence (greps run at HEAD): `grep -c "VEC_LFST_ENABLE" LSQv2_LSQParentCL_SubBlock_Spec.md` → **0**; `grep -c "slvpredctl" …` → **0**; `grep -c "0x5C2" …` → **0**. The mesh's StoreSet row (`Parent:46`) is "| StoreSet `check_inst` / `alloc_store` | SSIT+LFST tables | StoreSetCL (combinational `check_inst(tid, pc)`; `alloc_store` buffered at W1 — W1, StoreSet §1.1) |" — no enable leg. Set-wide, `grep -in "StoreSetEnable\|static-configuration\|configuration input\|config input" LSQv2_Block_Spec.md` → **no output**: Block §3.1's port census declares no inbound CSR/config wire for it.
- Why it is a defect: §18 ruled the bit **runtime-writable** ("a write takes effect at the next `alloc_store`"), so it is a live combinational input crossing the LSQ boundary, and the set's own rule is that every cross-boundary read into a child is parent-routed ("every cross-child read goes through the parent", `Parent §1.2a` heading). As written the input has **no driver**: an implementer of the parent has no row to build and an implementer of the StoreSetCL has a port with no named caller. Restores the two empty named homes; also an axis-C orphan obligation.
- Restores: ADR 0043 §18 `g-9` ("**The read interface is defined in the LSQ** … on the StoreSetCL").
- Fix direction: add the enable to the parent's §1.2a mesh (or §1.2b as an inbound config row) naming its producer (the CSR/commit surface, by file and §) and state the same quantity in Block §3.1's external-input census, or declare it a construction-time parameter — but then drop "a write to the bit takes effect at the next `alloc_store`".

### F-04 [MAJOR][A] §19 `g-10`'s ruled call is absent from the parent's wiring census (`§1.2b` W12) and from two other named homes (`Parent §2`, `VSQ §7`)
- Where: named homes `Parent §1.2b/§3.3/§8 · VSQ §1.1/§3.6/§7 · Block §3.6/§6.5 · StoreUnit §1.2 · PSQ §3.8` (ADR 0043:215); landed at `Parent:153` (§3.3), `Parent:275` (§8), `VSQ:39` (§1.1), `VSQ:200` (§3.6), `Block:406`/`Block:410` (§3.6), `Block:558` (§6.5), `StoreUnit:71` (§1.2), `PSQ:252` (§3.8)
- Quote (`Parent:67`, the commit-router census row): "| W12 | Commit router → VLQ / VSQ / PSQ | `commit_loads` → VLQ `pop_by_retire_pos` …; `commit_stores` → VSQ retire walk … → PSQ `set_can_wb` … |" — **no `set_barrier_processed`**, although the same walk is the ruled producer (`Parent:153`: "it sets `barrier_processed` (the release — **the `barrier_processed` setter is RULED: the parent's rob-keyed ROB-head walk fires `set_barrier_processed(tid, vsq_id)` … (ADR §19 `g-10` — CLOSED …)**)").
- Evidence of absence (greps run): `grep -n "set_barrier_processed" LSQv2_LSQParentCL_SubBlock_Spec.md` → lines **153** and **275** only (i.e. §3.3 and §8 — §1.2b and §2 are empty); `grep -n "barrier_processed\|nonSpecInstReady" ` over §1.2b → the rows W12/W17 do not carry it. `grep -n "set_barrier_processed" LSQv2_VirtualStoreQueue_SubBlock_Spec.md` → 39, 40, 79, 81, 200, 232, 315 — **none in §7** (the §7 delta table lists `g-11` at 307, `g-7` at 310, `g-L11` at 308, but no `g-10` row).
- Why it is a defect: §1.2b is declared the exhaustive call census ("Row census … the census is EXHAUSTIVE — the table holds 28 rows", `Parent:50`, guarded by `test_wrow_census.py`, `Parent §6`). Every other §16–§19 call-edge got its own row (W4a, W4b, W19b, W20, W21, W18a/b); this ruling's parent→VSQ edge did not, so an implementer building the wiring table from §1.2b omits the setter while §3.3's prose requires it — and the census test then silently blesses the omission.
- Restores: ADR 0043 §19 `g-10`, whose own Homes clause names `Parent §1.2b`.
- Fix direction: extend W12 (or add a W12b) with `set_barrier_processed(tid, vsq_id)` fired by the same walk on anchor-`rob_idx` match ∧ `nonSpecInstReady`, and add the `g-10` row to VSQ §7's delta table.

### F-05 [MINOR][A] §18's `accept_vec_uop` naming convention was ruled to become "a stated convention rather than a local aside", but it exists only in the one file the ADR called the aside
- Where: named homes `VectorLSQ §1.0/§1.1/§2/§8 · Parent §1.2b · Block §2.3 · MergeBuffer §1.0/§1.1 · VLQ §1.1 · VSQ §1.1` (ADR 0043:207)
- Quote (`VectorLSQ:60`): "**Port-name reconciliation (Q1 — CLOSED as a CONVENTION, ADR §18):** … **RULED: the two namespaces need not agree** — a W-row names the wire, not the callee's port."
- Evidence: `grep -c "accept_vec_uop"` → `Parent:0`, `VLQ:0`, `VSQ:0`; the divergence is visible exactly there — `Parent:54` (W1) says "`enq_alloc(uop)` … → VLQ / VSQ / VectorLSQ / StoreSetCL / NSQ", while `VectorLSQ:38`/`VectorLSQ:46` declare `accept_vec_uop`. `Block:221`/`Block:228` mention `accept_vec_uop` only as the `VLoadPorts` bound, not as the naming rule; `MergeBuffer:36`/`MergeBuffer:46` name it as the sender's echo. The convention statement itself appears in **one** file (`grep -rn "namespaces\|need not agree\|names the route\|local port name"` → `VectorLSQ:5`, `:60`, `:249` only).
- Why it is a defect (axis A, graded MINOR because the information is reachable both ways): the ruling's *remaining work* was to lift the statement out of VectorLSQ; the parent's W-table is where an implementer resolves row-name ↔ port-name and it says nothing, so the set still presents one unexplained name mismatch on W1.
- Restores: ADR 0043 §18 ruling 2.
- Fix direction: one sentence in `Parent §1.2b`'s preamble ("a W-row names the route; a child's local callee port may be named differently — see VectorLSQ §1.1") plus a "same name as the route, no divergence" note at `VLQ §1.1`/`VSQ §1.1`.

### F-06 [MINOR][D][gap] §19 `g-7`'s stated contract is false against the parent's own `rdy()` definition (recovery conjunct)
- Where: `Parent:274` (§8) and `VSQ:325`, `PSQ:377` vs `Parent:114` (§3.1 #3), `Parent:157` (§3.4)
- Quote (`Parent:274`): "**Contract: `== 0 ⟺ `rdy()` refuses one more scalar store.**"
- Contradicting quote (`Parent:114`): "Capacity: inserts are admitted only while **`state_recovery[tid] is None`** AND the admission conjunction (above) holds — **`rdy()` reflects it**".
- Why it is a defect: premise → inference → contradiction. During a tid's recovery, `rdy()` refuses a scalar store while `bc_free_sq_entries` can still be `min(VSQ-free, floor(free_credits/2)) > 0`, so the biconditional's right-to-left arm fails; `Parent:157` correctly scopes the value as "an early-indication gate only — the authoritative admission is §3.1 #2's credit-edge conjunction", but the register rows restate the unscoped ⟺. The ruling's own sentence is the source, so this is tagged `[gap]` in the ruling as applied, not a spec-side misapplication.
- Restores: ADR 0043 §19 `g-7`.
- Fix direction: scope the contract at the three restatement sites — "⟺ rdy() refuses one more scalar store **for credit/VSQ-capacity reasons** (recovery is an orthogonal refusor, §3.1 #3)" — or add the recovery term to the published quantity and say which.

### F-07 [MINOR][A] §16 `g-1`/`g-P6`: two of the three named LoadUnit homes carry no pacing statement
- Where: named homes `Block §2.3/§7 · LQSupport §1.1/§3.5 · LRQ §1.1/§7/§8 · LoadUnit §1.0/§1.2/§7 · Parent §1.2b · StoreUnit §1.2 · VSQ §7` (ADR 0043:181); landed at `Block:228`/`Block:678`, `LQSupport:162`, `LRQ:263`, `LoadUnit:118` (§3.1a #3), `LoadUnit:292` (§7), `Parent:294`, `LoadUnit:304` (§8)
- Evidence: in `LoadUnit`, `FlowIssueRate`/`alloc_width`/"cflow/cycle"/"pacer" occur only at lines **118, 190, 292, 304** — none inside §1.0 (34–53, the normative stage contract) or §1.2 (65–87, the CallerIfcCL output rows) as the Homes clause names them.
- Why it is a defect (MINOR): the ruling's per-cycle bound ("1 cflow/cycle per pipeline") is the kind of quantity the stage contract row exists to carry; it is present at §3.1a #3 and §7, so the obligation is not homeless — only under-placed relative to the ruling.
- Restores: ADR 0043 §16 `g-1`/`g-P6`.
- Fix direction: state the ratified pacer in §1.0's stage-contract table (and on §1.2's `translate_req` row as the per-cycle generation bound it implies).

### F-08 [MINOR][C] `TB:176` still presents a §17-ruled obligation as an outstanding debt, and points at a section that does not exist
- Where: `TB:176` (`LSQv2_TestbenchInjection_Spec.md §8`), vs `DTLBProbeCL_SubBlock_Spec.md:151`/`:156`/`:223`
- Quote: "*(The addendum itself is a **separately-flagged, not-yet-authored artifact** — see the new inconsistencies below; that is a **documentation debt**, not a change to this spec's obligation, which is complete either way.)*"
- Why it is a defect: §17 `g-P4` assigned the walk-drain signal's **name** to the DTLBProbeCL E2 addendum, and that addendum **is authored at HEAD**: `DTLBProbeCL:151` "**`tlb_walk_drain(tid)`**", `:156` "This addendum (ADR §17 `g-P4` assigned the name here; §20 G-6 carried the assignment across)", `:223` register item 7 "`g-P4`'s walk-drain signal name | §3.5 (`tlb_walk_drain(tid)`), §6 `test_walk_drain_event.py`, §7". So the sentence asserts a live debt where none exists (the exact "ruled item presented as still owed" class, one step down in weight because it concerns a non-LSQv2 file). Second, its cross-reference "see the new inconsistencies below" is dangling: `grep -rn "inconsistenc" LSQv2_TestbenchInjection_Spec.md` matches **only line 176** — §8 has no such list.
- Restores: ADR 0043 §17 `g-P4` (and §20 G-6).
- Fix direction: delete the debt clause and cite `DTLBProbeCL §3.5` for the name; remove the dangling pointer.

### F-09 [NIT][E] `PSQ:377` promises a "pre-ruling framing" block that is not in the file
- Where: `PSQ:377` (§8 `g-7` row)
- Quote: "*(The grill (§16/§17) did not rule it; ADR §19 did — **the block below records the pre-ruling framing**.)*"
- Why it is a defect: there is no such block — the rows below 377 (`PSQ:378`–`PSQ:388`) are all closed/tombstoned ruled framing (`[g-14]`, `[g-11]`, `[g-12]`, `[g-16]`, `[g-17]`, `[g-V4-adjacent]`, `[g-dealloc-source]`, `[g-20]`, `[g-22]`, `[g-19-carry]`, `[g-21]`). A reader looking for the pre-ruling framing to understand the `/2` derivation finds nothing. (Related wording NIT: `Parent:274` labels the ruling "ADR **§18-era §19**", a hedge that obscures which section ruled `g-7`; `PSQ:377` and `VSQ:325` both say cleanly "ADR §19".)
- Fix direction: drop the parenthetical pointer, or state the pre-ruling framing inline in one clause.

## Emptiness census (measured, not inherited)

- Token census: `grep -c "\[g-" LSQv2_*.md` sums to **298 lines / 344 bracketed `[g-*]` tokens** across the 15 files (PSQ 55, StoreUnit 33, Parent 41, VSQ 30, StoreSetCL 28, Block 32, MergeBuffer 18, TB 16, LRQ 12, VectorLSQ 12, LoadUnit 7, RAR 5, RAW 4, LQSupport 5, VLQ 0).
- Closure test: for every line containing a bracketed `[g-*]` token, require a closure word (`CLOSED|RULED|TOMBSTONE|STRUCK|RATIFIED|SUPERSEDED|resolv|land|applied|defer|register|confirm|cross-ref|tombston|deletion|not this file`) on the same line. **12 lines fail** — `Block:247`, `Block:380`, `PSQ:45`, `PSQ:152`, `PSQ:206`, `PSQ:366`, `VSQ:288`, `StoreUnit:176`, `StoreUnit:295`, `StoreSetCL:30`, `StoreSetCL:103`, `TB:128`. Each was opened and read: all 12 are **citations of the resolving ruling inside closed prose** (e.g. `Block:247` "`(ADR §17 `[g-22]`)`: the LFST is indexed **by** the SSID…"; `PSQ:45` "the former `credit_return` field and its `[g-20]` composition flag are **deleted**"), so none presents a flag as open. **Open-marker presentations of ruled flags remaining in the 15 specs: 0.**
- Register test: all 15 files' §8 (and `Block §7`'s gap-register row (f) + `Block §8`'s delta table) were read in full. `RAR §8:194` = "None."; `VLQ §8:199` = "None — and the cross-family notes this register formerly carried as 'two residuals' are resolved, not open."; `RAW §8:216` = "**No open item — the single entry below is CLOSED (ADR §18)**"; `MergeBuffer §8:223` = "**No genuine open architect ruling remains in this file**"; `PSQ/VSQ/StoreUnit/StoreSetCL/Parent/TB/VectorLSQ/LQSupport/LRQ/LoadUnit §8` = CLOSED/tombstone rows throughout.
- §19-heading-specific: `[g-P1]` closed at `LQSupport:166` ("CLOSED by ADR §20's register sweep, on the §1.1a terms"); `[g-14]` closed at `PSQ:378`, `StoreUnit:306`, `VSQ:317` (three-file agreement, `sq_phys_idx` ≡ the VSQ id — also visible at `Block §0:47`, `StoreSetCL:46`). The "EMPTY" claim is **true of the spec text at HEAD**; the §20 correction in the ADR heading is historical.
- Retired-symbol hygiene: `rar_reg` — `grep -rn "rar_reg"` → 23 hits, every one a deletion/negative statement (`LRQ:94` "| ~~`entries[i].rar_reg`~~ | — | — | **DELETED (ADR §17 `g-L13`** …"; `RAR:21` names RAR as the ruling's normative home; `RAR:100` uses `entries[i].lq_idx`, not `rar_reg`). `sc_released`/`non_spec_release` → 24 hits, all retirement statements (`VSQ:322` "this structure is the statement's HOME", `PSQ:379`, `Parent:277`, `LRQ:253`). No live consumer survives — §17 `g-11` and `g-L13` are applied, not merely asserted.
- Section-citation hygiene (independent re-run, 2275 alias-qualified citations): the only failure is the quoted historical one at `VectorLSQ:248`. No `LRQ §3.9/§3.10`, no `Block §1.x`, no `Block §3.8/§3.9` citation exists in live text.

## Checked and clean

§16 rulings verified **APPLIED** at their named homes and dependents:
- **`g-P5`** — `Parent:78` (W20 "`uop_drained(tid, vsq_id)` … **Fired by the PSQ's drain pop** … An event edge, not a combinational read"), `PSQ:214` (§3.5), `PSQ §3.8`, `VSQ:319` (§8) + VSQ §3.2 #1a, `Block §8`, `StoreSetCL:232` (§8) + §1.1/§7.1; `g-dealloc-source` closes on the same edge with §20 M3's second (retire) trigger (`VSQ:319`, `PSQ:384`).
- **`g-16`** — `Parent:79` (W4a row), `PSQ:63` (§1.3)/`PSQ:269` (§3.9), `StoreUnit §1.2:66`/`§3.8:194`, `Block §0:51` (see F-02 for the one stale dependent).
- **`g-PE`** — nine-site enumeration is identical in `PSQ:238` ("(1) forward query, (2–5) RAW P0/P1/P2/P3, (6) `C_SMF` block_ref, (7) frontier advance, (8) drain comparator, (9) LFST walk") and `Parent:37`; site (6) swap-invariance and the "count stays NINE" hold; `RAW:32`/`RAW:210`, `RAR:30`/`RAR:188`, `StoreSetCL:165`, `PSQ:102`. No tenth site was invented anywhere.
- **`g-L15`** — `VectorLSQ:47` (`execute_vec_load … mb_index, lq_idx`), `Block:380` (§3.6 `mb_index` bullet, "the ruling takes the port payload"), `LoadUnit §1.1`, `MergeBuffer §1.1:46`, `Parent` W1/W2/W21, `ReadOperand §1.4` (external home verified to exist).
- **`g-cc-split`** — `StoreUnit:305` (§8) + §3.1 #3/§3.6 #2, `PSQ §3.5`, `Block §8:677`, `Parent §1.2b` W4a census, `DTLBProbeCL:41`/`:205` (`DTLBPorts = 7` as a service width).
- **`g-V6`** — `MergeBuffer:125`/`§8 #1` + `test_vstart_resume.py` (`MergeBuffer:161`), `Block:393` (§3.5(b)) and `Block:579` (§7, "the two write-skip cases have TWO carriers, one apiece (ADR §20)"), external `WriteBack:283`/`:628`.
- **`g-L11`** — the fifth frontier is stated as **five** at `Block §0:49`, `Block §3.6:405`, `Parent:38`/`:159`/`:167`, `LRQ:131`/`:259`, `LoadUnit:305`, `PSQ:252`/`:368`, `VSQ:19`/`:263`/`:308`/`:323`, `TB:137`/`:169`; the wake formula `is_not_before(data_ready_frontier, block_ref) ∨ sq_empty` with the `drain` disjunct dropped is at `LRQ:259` and `VSQ:323`; `st_data_ready_vec` is retired at `Block:411`/`Parent:173`.
§17 rulings verified **APPLIED**:
- Sizing — `Block:176` (`ORBSize` **16** parity / **4** scaled, "= `PSQSize/4`"), `Block:240` ("`PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` … the **ONLY** liveness constraint"), `Block:244`/`:245`, `Block:608` (config-sweep asserts), `PSQ:374`, `Parent:197` (`NSQSize = MaxFlowNum`, "the former 'value TBD' is closed"), `Block:232` + `Block:244` + `VectorLSQ:245` for `VecUopEntries` **DELETED** per §20. The §17↔§20 reconciliation (liveness vs performance expectation at `MinimalLsqV2Config`) is stated identically in ADR:192, `Block:240`/`:245` and `PSQ:374` — no contradiction between the two rulings.
- `g-22` — `Block:184`–`:187` (four rows incl. `StoreSetClearThreshold = 250000`), `Block:247` (`LFSTEntries == 2^SSIDW`), `Block:609`, `StoreSetCL:230` (citation-only).
- `g-11`/`g-13`/`g-17`/`g-19b`/`g-L13` — `VSQ:322`/`Parent:277`/`PSQ:379`; `VSQ:316` + VSQ §3.2 #3 (`vstart = uop_idx·(VLEN/EEW) + elem`, "No other structure computes `vstart`"); `PSQ:382` (`test_orb.py` leak check); `StoreUnit:311` (per-slot hit/Nack) consistent with `StoreUnit:309` (`[g-19]`); `RAR:21`/`LRQ:94`.
- `g-V7`–`g-V10` — `MergeBuffer:227`–`:231` (§8 tombstones) with mechanism homes `§3.4 #1`, `§1.1`/`§2`, `§3.4 #6a`, `§3.1 #3`; `g-V8`'s sibling leg landed at `VectorLSQ:55` (`alloc_slot … seqnum …`), closing `MergeBuffer:232`.
- `g-V4`/`g-V5`/`g-P4`/`g-P9` — `Parent:77` (W19b `set_store_delivery_done(tid, uop_id)`), `Block §3.6`, `VectorLSQ:246`; `Parent:81` (W21) + `Parent:288` + `Parent §3.7 #7` with the identity-on-table / values-on-port boundary stated; `Parent:278` + `DTLBProbeCL:149`–`:160`; `Block:363` (the `EEW = 64` one-clause domain) + `VectorLSQ:252`.
- Singletons — `g-P7` `free_store(tid, vsq_id)` at `Parent §3.2` row 8b + `StoreSetCL:231`; `g-P2` — `updateLFST` now appears **only** in strike/closure text (`Block`, `Parent:270`, `StoreSetCL:226`, `StoreUnit:70` canonical name); `g-18` `StoreUnit:308`; `g-L14` `LRQ:69` (1-bit `retranslate` on `reissue_out`) + `LRQ:166` + `LoadUnit §1.1`/`§3.10`; `g-L12` `LRQ §2` `mb_link`; `g-frag1` `Block:141` + `StoreUnit:295` (bit kept **and** used as the line index per §20 M5); `g-21` `Block:687` (obligation over all five frontiers) + `Parent:297`; `g-testplan` `Block:448` ("DEFERRED by RULING … not struck and no longer an open flag").
- Register integrity — the three double-booked ids are split and the collisions recorded (`PSQ:386` `[g-22]` renumbering, `PSQ:388`/`VSQ:324` `[g-21]` collision, `VSQ:318`/`StoreUnit:309` `g-V4-adjacent`); `g-8` tombstone honored (no spec uses `[g-8]`).
§18/§19 soundness-as-applied (method step 4): no ruling's spec text contradicts another ruling's, **except** F-02 (`g-V4-adjacent`/`g-16` vs §20's reconciliation, one stale file) and F-06 (`g-7`'s contract vs the parent's `rdy()` definition, `[gap]`). F-01 is the one place where §18's ruling and §1.1's payload declaration do not meet.

## Not covered / out of reach

- Axes A/C/D/E **outside §12–§20's rulings**: v1-mechanism correctness of the drain/credit/ORB
  liveness arguments (slice A1–A8 territory), and the five v1 files sitting beside v2 in
  `block_spec_cl/` (authoritativeness of `LSQParentCL_SubBlock_Spec.md` vs `LSQv2_*`).
- Two genuinely **unruled** open items found while censusing (NOT §16–§19 faithfulness defects — no
  §12–§20 ruling covers them; verified by grepping the ADR for `source class`, `Q-15`, `F-22`,
  `mdp_wakeup` → no hits): (a) `TB:106` "**ARCHITECT ITEM** (R3's Q-15, and the half of F-22 that is
  not harness capability): either `ic_squash`'s payload gains a source class, or a sub-block owns
  source discrimination"; (b) `StoreSetCL:237`'s closing sentence "`mdp_wakeup`'s **`tid`** argument
  has no more named a carrier than `ssid` did". Both remain live architect/queue debts and neither is
  marked closed by anything I read; the STOP-on-spec-gap rule applies to (a).
- `reviews/`-side registers: `StoreSetCL:238` records that
  `reviews/audit_2026-10-04-gate2-consolidated.md` still lists `g-22`/`g-P7`/`g-P5`/`g-dealloc-source`/`S1a`
  as open. I did not audit that file (outside the 15 specs and explicitly disclaimed by the spec),
  but the consolidated pass should confirm it is not read as an LSQv2 open list.
- `tools/diag/homes_dependent_census.py` (GATE 3) was not run; my `Homes:` phantom test is an
  independent re-implementation over §16–§19 only, so ids with **no** `Homes:` clause in those
  sections (the §17 `S1a` subject, `g-8`) are covered by reading, not by the gate.
- DTLBProbeCL/IQ/WriteBack/ReadOperand/Rename were read only to validate cross-file citations and
  the §16–§19 named external homes — not reviewed for their own fidelity.
