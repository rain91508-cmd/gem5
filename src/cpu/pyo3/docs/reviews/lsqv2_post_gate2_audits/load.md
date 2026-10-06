# FRESH CLAUSE-BY-CLAUSE AUDIT — load-side core (LoadUnit, VLQ, LRQ) at HEAD ad9903b463

Authority: ADR 0043 §1–§13 (`adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`, 161 L).
Files: `LSQv2_LoadUnit_SubBlock_Spec.md` (281 L), `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (191 L),
`LSQv2_LoadQueueReplay_SubBlock_Spec.md` (217 L). Siblings checked for contradictions: Block, RAW, RAR,
PSQ, VSQ, LSQParentCL, MergeBuffer, VectorLSQ, StoreUnit, LQSupport. **Every citation below was verified by
local `grep`/`sed` read of the LIVE text at this HEAD — no fixlog statement was trusted; several prior
claims were re-derived from scratch and differ (see H1, M2, M4, M9).**

Verdict: the redesign **FIDELITY is largely landed** (VLQ per-uop ledger; LRQ per-cflow birth at
generation; the R1-amended / R4 / R5 load mirrors; coalescing by line membership + bank-conflict splits;
the AMO-DRAIN `sq_snap` proof; TLBI stale-on-entry + epoch; Q36 entry dedupe; `free_count ≥ k` atomic
prealloc; `mb_link` / `vec_exec_context` / per-uop `create_vec_load`; vector-unaligned raise; C-10
`atom_w`; C-2 `amo_old_value`). The defects are **subtraction/coherence** defects: four live
contradictions and a batch of cross-reference, frozen-signature, undefined-id and ADR-silence gaps.

Counts: **H = 4, M = 13, L = 9.**

---

## H — contradicts the ADR or a sibling on a correctness-relevant mechanism

**H1 — LRQ and LoadUnit give two different times for RAW registration on the LRQ entry. (CONTRADICTION/FIDELITY)**
`LRQ:108` ("**No new cause, no re-issue for the wait** … no re-issue is generated for a visibility stall")
and `LRQ:112` ("a pass that would formerly have been gate-blocked now **completes** … its entry **frees
normally** at the s3 enqueue") contradict `LoadUnit:143` (query bundle = RAR `alloc_and_query` + RAW
`register`, "Nacks latch (`C_RAR`/`C_RAW`)") with `LoadUnit:155` (row 3 revokes and **replays**, and
`LoadUnit:171` — a forward miss against an ORB-resident store "may complete"), and contradict `LoadUnit:25`
(I12: the s3 `enqueue` is "the replay **re-enqueue only**"). LRQ's text asserts registration is
**infallible**; LoadUnit admits `C_RAW` and, on a Nack, a **replay** that frees the entry via
`LRQ:101`'s complete kind and re-births it through `generation_alloc`. Fix: state the replay-on-Nack path
inside §3.2a.

**H2 — RAW's own §0 keeps the superseded addr-ready *release* key as LIVE text. (CONTRADICTION)**
`RAW:21` ("ADR 0043 §10 … the release test is `is_not_before(st_addr_ready_frontier, sq_snap)`") is not
struck, while `RAW:19` (the §13 R5 bullet) rules the same test "**replaced, not supplemented**", and the
concrete rule `RAW:83`/`RAW:93` uses `visibility_frontier`. A reader of bullets 4 and 5 finds opposite
instructions. Note the fix is partly **circular**: RAW:19's justification ("the addr-ready form releases
too early for ORB-resident stores") is only true under the definition `st_addr_ready` = "all cflows
PSQ-resident or drained" (`Block:44`, `PSQ:195`) — which is exactly the `visibility` condition — so the
set presents two frontiers with identical consumers and an unreconciled "≡". RAW's own escape is
unshippable: `is_none(vsq_ref)` is vacuous for every **ordinary** load (`RAW:70`), not only for
"older-than-ALL-stores" cflows (`RAW:19`/`RAW:83`).

**H3 — LoadUnit's parked-pass bookkeeping keys on an LRQ entry id the LRQ's own birth port does not carry. (CONTRADICTION/SELF-CONTAINMENT)**
`LoadUnit:100` (s2_l "query bookkeeping `{rar_alloc_id, raw_alloc_id, lrq_entry_id}`"),
`LoadUnit:103` (`hold.park` holds the same trio), `LoadUnit:75` W6 payload, and `LoadUnit:108` ("the
cflow's durable state … lives on its **LRQ entry**") all require the LoadUnit to *know* its LRQ entry id.
But `LRQ:37`'s `generation_alloc(tid, cf_low: [(cflow, resolved_addr, rar_reg, mb_link?)])` returns no
entry id, is called by the **coalesce stage / scalar s0** (not the pass), and the LRQ entry is indexed by
`sched_index` (`LRQ:63`, `:101`, `:102`) — a name that appears **nowhere** in the LoadUnit and is undefined
in LRQ. `LRQ:27` flags exactly this: the parent W6 row "names the s2/s3 edge and **must add the generation
edge in its own pass**". Until the id's producer and name are fixed, a parked scalar pass cannot name the
entry it must hold.

**H4 — Block I4 still asserts the pre-R4 drain prohibition, contradicting R1-amended/R4 that the same Block file states. (CONTRADICTION)**
`Block:61` I4: "**no store cflow leaves the LSQ before its VSQ entry is non-speculative at the ROB
head** … at the head, each uop whose cflows are PSQ-resident ∧ whose RAW check has completed … retires and
its cflows drain". `Block:430`/`Block:432`/`VSQ:99-103`/`VSQ:120` say the opposite: RETIRE at the head fires
`set_can_wb` and **the entry stays `allocated`**; cflows drain and the entry clears only at the later
FREE/DEALLOC (drained ∧ freed ∧ ORB-empty). The load-side consequence of the stale half is real — it
claims a *pre-head* store cflow may not reach memory — and the load specs consume I4 by name
(`LoadUnit:169`, `LRQ:157`). The correct form ("no store cflow **drains** before `canWB`") appears at
`PSQ:197` (headline: "Both ordering frontiers hold at stale/Nacked entries"); I4 alone still carries the
struck reading.

---

## M

**M1 — LoadUnit §5 still carries the deleted row-6b park as a live accepted limitation. (CONTRADICTION)**
`LoadUnit:238`: "**Park-window RAR staleness (accepted, recorded):** the RAR violation query runs at the
first s2; a release+younger-load sequence landing entirely inside a **park window** is not re-queried".
The only park left is the D-Cache wait (`§3.5:171`), and a D-Cache-wait park re-runs `forward_query` + the
PA read every cycle (`§3.5:169`) — the "second s2 execution" the note assumes cannot happen. §3.5:169
("a fresh `forward_query`") and §3.5:173(i) ("v1 waited in-entry for the D-Cache") also still describe a
park that re-enters **s2 only**, which contradicts row 4's park-on-RAR-violation (a **second** s2 execution
that re-queries RAR) — the note strains to patch that.

**M2 — The complete-and-nuke path is not guaranteed for a cflow a never-visible older store would cover. (FIDELITY)**
`LoadUnit:171` decides the ORB stack: a forward `miss` (including "no DB entry yet" = no cflow generated
yet) "falls through to the D-Cache read and **may complete** — and the RAW registration (keyed on the
visibility condition, RAW §3.1 #1) **guarantees** the nuke". But the first-pass registration lives on the
**LRQ entry** (`LRQ:86` `rar_reg`; `RAW:39` `lrq_idx` "names the housing LRQ entry"), and the entry is
**freed at completion** (`LRQ:101`, `LRQ:112`) — at which point `RAW:39`'s `revoke`, driven by LoadUnit s3
(`LoadUnit:73`, `LoadUnit:155`), frees the RAW entry too. So the very path §13 R5 relies on is the one that
withdraws the registration. The `RAW:86` claim that a **parked** pass "keeps its entry" is sound but does
not cover the no-DB-entry case (a cflow that never issued a query never registers, per `LoadUnit:142`).

**M3 — `uop_idx` is absent from LoadUnit's vector execute payload. (SELF-CONTAINMENT)**
`LoadUnit:59` declares `execute_vec_load = (tid, rob_idx, base_vaddr, stride, idx_operand, vma_mask,
old_vd)`; `uop_id := (entry_id, uop_idx)` (Block §0 `uop_id`; `Block:307`/`:308` both carry `uop_idx`;
`VectorLSQ:47` states "the Block §3.5(a) E4a operand set **with the M18 per-uop selector**"). LoadUnit's
§0:16 and §2:106 repeat the five-field form, so this file's copy of a **frozen interface** is missing the
selector that `Block:310` says exists precisely because "every sibling uop shares `rob_idx`".

**M4 — `k` is understated: the atomic prealloc does not cover the sources it must cover. (ADR-SILENT GAP / CONTRADICTION)**
`LoadUnit:25`, `:49`, `:116` define `k` = "the cflows generating this cycle (≤ `LoadPorts`)"; `LRQ:38`,
`:97`, `:155` agree. §1.0 rows 3 and 4 **both** allocate at generation on **separate instances** and the
text says they "hold together when the free list cannot cover **this cycle's generation set**" (`:49`) —
so a cycle's set can be up to `LoadPorts` (scalar, 3) **+** the vector coalesce's cflows, all bounded only
by `LRQSize`. `LoadUnit:49` already concedes the generator is the *whole source table*, not one row;
`k ≤ LoadPorts` contradicts it. ADR §12 R3 fixes only `k ≤ LoadPorts`, so the multi-source case is
ADR-silent — but as written a legal stream can trip the `free_count ≥ k` raise (`LoadUnit:116`, `LRQ:155`).
Also `LoadUnit:49` says the scalar source "is a generation, per §3.1a #3", i.e. a scalar pass enqueues to
an LRQ the coalesce-stage-generated `generation_alloc` is written for.

**M5 — The FlowIssueRate gap statement is internally inconsistent (three different readings in one file). (CONTRADICTION)**
`LoadUnit:188` and `LoadUnit:239` say the `FlowIssueRate` pacing question "is **Block §2.3's [g-1]** gap,
not resolved here"; `LoadUnit:280` defines the file's own `[g-1]` as "whether cflow generation from the
coalesce stage is parameter-rate-limited is **ADR-silent**"; `Block:181` retains `FlowIssueRate = 1` as a
live parameter pending the ruling. ADR 0043 names only LRQ-full stalling and the per-uop gates.
`LoadUnit:188` also miscites the region ("§2.3's `[g-1]` gap"), and `LoadUnit:280` calls its own item
`[g-1 → cross-ref]` while claiming the tag collision was fixed on this very line.

**M6 — LRQ §3.7 states a completion/free condition the rest of the file contradicts. (CONTRADICTION)**
`LRQ:151`: "A replayed or re-translated cflow does **not** re-early (the bit stays set through replays;
**only final completion/kill clears it**)" vs `LRQ:88` ("final completion **or kill** clears"),
`LoadUnit:195` ("only final completion or kill clears it"), `LRQ:143` (kill-path). Per §13 R5 the repairable
path is nuke → redirect → **replay**, so the narrow reading would suppress a later early-complete for a
load that replays after its early fired.

**M7 — RAW coverage of a scalar cross-line pair's high side is asserted closed in the load files, still open in the store files. (CONTRADICTION)**
`LoadUnit:183` #7 says "RAW likewise registers **one** slot for the pair … the revoke name is the cflow's
single registration". `RAW:20`'s C1-10a and `RAW:154` route the **high side's** check to STA/promotion, and
`[g-12]` is live text in three sibling specs — `RAW:131` (`storeAddrPorts`-width multi-slot payload), and
`PSQ:273` / `StoreUnit:164` / `StoreUnit:261`: "the ADR is silent on the **high side's** RAW/forwarding
visibility (v1's frag1 matched; F-59/F-60's two-slot form is explicitly collapsed)", keyed on the **low**
line. The required test (`LoadUnit:257`) asserts the count is 1 but not whether the high line is covered.

**M8 — `generation_alloc` states an allocation rule that excludes the vector path. (CONTRADICTION)**
`LRQ:37`: "allocate ONE FreeList slot per cflow in the payload". The masked-off-flow rule is "no cflow,
**no LRQ entry**" (`Block I1`, `Block:27`, `LoadUnit:114`, `VectorLSQ:98`), so the coalesce stage emits only
**participating** cflows; §3.1's "the VLQ/VSQ entries are reserved for the whole uop, mask-independent"
(`VectorLSQ:138`) must not be read as licensing LRQ slots for non-participating cflows.

**M9 — VLQ's central justification for completion-driven dequeue is empirically false. (FIDELITY)**
`VLQ:92`: "Freeing at ROB retire would **lag** completion and **over-register**". Under R1-amended
(`VSQ:16-18`, `VSQ:113`, `Block:61`) a store cannot retire until PSQ-resident ∧ check-complete, so retire
now *trails* completion — the same direction as the load's own dequeue — i.e. freeing at retire would
**under**-register loads in exactly the window R5 closes. `VLQ:117`'s parallel claim ("the v1
`older_stores_scanned` commit-hold is subsumed by RAW registration") is unchanged by R5 and should have
been re-checked.

**M10 — VLQ's own admissible set for this cycle's frees is ambiguous. (CONTRADICTION)**
`VLQ:133` item 5: `enq_alloc` admission "checks against `free_count_reg` (**pre-scan**: freed-this-cycle
entries are not allocatable this cycle)" vs `VLQ:130` item 2: the dequeue scan runs on committed state
"**this cycle's cancels included**". The dispatch path (`LRQ:112`, MB `test_alloc_backpressure`) assumes
same-cycle-freed = not allocatable. Item 2 should exclude this cycle's cancels, as §3.3:93 already says.

**M11 — VLQ's chain of authority for §3.5 rests on two premises R5 weakened. (COHERENCE)**
`VLQ:110` §3.5's "v1 semantics (pop LQ head at ROB commit) is migrated" plus `VLQ:114`'s "Stated
assumption (Q1) … retirement ⇒ completion is already visible"; `VLQ:92`'s "Sole authority" claim; and
`VLQ:94`'s "load-side mirror of R1–R3". The honest statement is that under R1-amended **a load may hold a
VLQ slot after its ROB slot is free** (retire ≱ complete for parked/failing uops), so the retire watermark
carries no liveness work. `VLQ:110` and `:114` also cite `Block §6.1 step 6` — `Block:423` **is** step 6,
but its actual text was corrected by M1 and no longer says "a parked uop holds the VLQ entry open".

**M12 — LoadUnit fires `amo_old_value` from a second site where the set's own one-producer discipline forbids it. (COHERENCE)**
`LoadUnit:83` and `:205` place the fire at "the `is_amo_half` cflow's **final completion**" (LoadUnit s3);
`MergeBuffer:20` §0 ("**ONE producer (M17)** … not by VectorLSQ … and not by LoadUnit", pinned by
`MergeBuffer:156` `test_exec_context_producer.py`) establishes the set's rule that a shared side-effect has
one producer. `Block:322` §3.6 names `amo_old_value` an "internal" call without disambiguating whose
Layer 4 issues it.

**M13 — Self-containment: per-block constants cited from LoadUnit are unverifiable locally. (SELF-CONTAINMENT)**
`LoadUnit:114` (participation = `[vstart, min(vl, vl_eff)) ∩ mask`), `:116` (`≤ LoadPorts`) and `:225`
(park latency) rest on `vstart`, `vl_eff`, `mask` and `LoadPorts`; `vstart` is **architectural** per
`Block:141`, never a `VecLSQUop` field (`Block:273-291`), and `LoadUnit:138` §3.3 #1 must recover it from
the pending table without saying so. Independently, LoadUnit has **no** VLQ/MergeBuffer call or read
(`LoadUnit:5` Consumes-list; `LoadUnit:76` routes the mark) yet `:143` passes the mark's identity and
`:158` row 6 fires both. No defect in the mechanism (the parent routes W5, `Parent:56`, `MB:55`) — the
load-side spec set simply never names the vehicle.

---

## L

**L1** `LoadUnit:188` and `LoadUnit:280` re-state Block §2.3's `[g-1]` (`Block:181`, the `FlowIssueRate`
pacing knob) as LoadUnit's own open item, and `LoadUnit:188` cites Block for the same gap — one gap, three
homes, resolvable by a one-line cross-ref.
**L2** `vl_eff` is used normatively at `LoadUnit:114` and `VLQ:86` and defined only at `Block:35`.
**L3** Cause mnemonics are used at first use without expansion (`LoadUnit:141`, `:155`, `:163`, `:188`;
gloss only at `Block:102`).
**L4** `Parent:134` — the table header says "consumers read via §1.2a's mesh"; the mesh is `Parent:35`.
Minor.
**L5** `LoadUnit:3` calls `StoreSet / RAW / LQSupport / VectorLSQ / TestbenchInjection` "siblings" — Block
§4 numbers them 15 / 7 / 4 / 13 / 2, and LoadUnit does not import their port names.
**L6** `LRQ:192` ("a first-pass **completing** cflow never calls s3 `enqueue`") and `LRQ:193` ("free-list
exhaustion **never** raises at s3") strike the only reading under which the struck `enqueue` row's
`allocated` clear has a writer on the first-pass completion path — leave a one-line positive statement of
the free edge instead of two negations.
**L7** `LRQ:111` says the §1.2 read is "polled every cycle" and "now consumed by the RAW key comparison the
entry's `uop.sq_snap` feeds (`is_before` … ; `is_not_before` for the RAW entry's release, **owned by RAW
§3.2**)" — but the release comparison is a **RAW**-structure evaluation against the parent frontier, so the
LRQ's own read of this row has no local consumer. `LRQ:110` half-admits this ("the read is retained, its
consumer changed"); the §1.2 row should be marked cross-reference-only.
**L8** `LRQ:155` — "the remaining hard raise is the assertion that `generation_alloc` was not called while
`free_count < k`" duplicates `LRQ:37`/`LRQ:97`; fine, but it is the third statement of the same assert.
**L9** `LoadUnit:9`, `VLQ:8` and `LRQ:9` all cite the ADR as "§6a" — correct for the ADR (its own §6a),
but a reader landing from the Block file must not confuse it with the (nonexistent) Block §6a; three
separate files carry the same ambiguity.

**Gap-ID collision (verified, L)** — `LoadUnit:281` and `LRQ:215` relabel `g-11→g-L11`, `g-12→g-L12` and
explain the collision; the consolidated registry really does own those ids (`audit_2026-10-04-gate2-consolidated.md:35-36`,
`[g-11]` = `sc_released`/`non_spec_release`, `[g-12]` = cross-line high-side coverage). **No live `[g-11]`/`[g-12]` use survives in the three files.**

---

## Checked and found CLEAN (so the next audit need not re-open them)

- **R3 "ONE statement" (LRQ §3.1/§2/§1.1, LoadUnit §1.2/§3.1a #3/§0 I12, Block I12)** — the birth is at
  **generation** everywhere; the s3 `enqueue` is the fate edge everywhere; no body text resurrects the s3
  birth. The residual is only the *undefined id* (H3).
- **R5 subtraction** — both parks (LoadUnit row-6b, LRQ `test_visibility_gate.py`) are structurally struck;
  `LRQ:108/:112/:135/:198`, `LoadUnit:158/:159/:161/:169/:171/:237/:263/:276`, `Block:45/:75/:325/:422/:450/:491/:537`,
  `PSQ:195/§3.8`, `Parent:136`, `VSQ:113` all speak the post-R5 form. Only M1's §5 note survives.
- **R4** — `LRQ:36,82,104,208`, `LoadUnit:25,75,116` and `LoadUnit:205`'s partial "s3 `enqueue` is the
  replay re-enqueue only" are half-landed; VSQ §3.2 is clean.
- **`mb_link`** — `LRQ:81` (`{mb_index, bank_map}`) now agrees with `[g-L12]` (`LRQ:216`); matches
  `LoadUnit:79`'s byte-key-set scatter and `MergeBuffer:81`'s idempotent re-derivation.
- **Ports vs fields** — the frozen `translate_req` tag really is
  `[is_sq:1][is_frag1:1][idx:N]` (`LoadUnit:69,122`; ADR 0022; `Block:121`); `resolved_addr` does carry
  the **VA** (`LRQ:28,80,147`, `LoadUnit:16,60`), and the `{VA, line PA, bank_map}` form comes from
  `Block:312` plus §6a's "(line + bank map)" — consistent, ADR-silent on the VA's storage position only.
- **Superseded-mechanism sweep** — no live `set_can_wb_range`, `ByteMaskW`, positional frontier,
  per-flow range or `mark_range_committed` in the three files; all occurrences are struck text or
  Block/PSQ-owned. `mark_committed` per-uop is consistent (LoadUnit §1.2 ↔ VLQ §1.1/MB §1.2).
- **Dangling refs listed in the task are all live and correct**: `Block §6a` appears **0** times in the
  set (all five LoadUnit occurrences became §6.1 step 4 / §6.4 step 2 / §6.4 step 3, all verified to
  exist); `StoreUnit §3.6` appears only in **PSQ:159** and is **correct** there ("Scalar misaligned store —
  … cross-line UnalignQueue" IS StoreUnit §3.6); `RAW §3.4` appears only in `RAW:109` and is correct
  (RAW §3.4 = "Nuke payload and MDP training"). The only dangling ref in the set is `RAW §1.2` (`RAW:57`,
  `:163`) — RAW has no §1.2 section, it has "§1.2 Outputs".
- **Coalescing/geometry, AMO-DRAIN proof, C-10, C-9, C-2/C-3, TLBI stale-on-entry + epoch, Q36 dedupe,
  `free_count ≥ k` atomic prealloc, `C_SMF` promote-or-drain, per-uop MDP gate, `vec_exec_context`,
  Q40 per-uop `create_vec_load`, vector-unaligned raise** — all faithful to ADR §1/§4/§6a/§10/§11/§12/§13,
  with no in-file contradiction found.
