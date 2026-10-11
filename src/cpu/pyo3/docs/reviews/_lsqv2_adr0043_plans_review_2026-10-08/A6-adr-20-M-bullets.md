# A6: ADR §20 M-series + id-less bullets fidelity

**Verdict:** 0 B / 2 MAJOR / 2 MINOR

Slice: ADR 0043 §20 lines 219–253 — the 2026-10-07/08 rulings (M1–M6, W4a/W4b,
ORBSize, UnalignQueue tombstone, case-collision ids, `mdp_wakeup` `vsq_ids`,
VectorLSQ record split, `elem_to_cflow` per-entry, `xlate_epoch`, PSQ
`stale_count`/`has_stale`, link list, `entries[i].fault`,
`mark_store_addr_ready` shrink, NSQ head-priority, LRQ `scheduled`, MergeBuffer,
R4 ring-distance, `nuke_out` `store_vsq_id`, `write_data` signature).
Authority: `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
§20 (Status: Accepted; no superseding ADR; §20 G-1…G-9 rulings live in the next
reviewer's slice — interplay noted where it touches this one).

Method: bullet-by-bullet re-derivation of every citation against each bullet's
`Homes:` clause across the 14 `LSQv2_*` specs + `IQ_Block_Spec.md`,
`ReadOperand_Block_Spec.md`, `DTLBProbeCL_SubBlock_Spec.md`. Semantics, not just
tokens; every cited section number checked to exist.

## Findings

### A6-1 — RAW §1 still asserts the pre-M1 vacuity argument M1 struck

[MAJOR][CONSISTENCY] A6-1 — `LSQv2_LoadQueueRAW_SubBlock_Spec.md:19` still
carries the exact quantifier argument ADR §20 M1 falsified: "*an addr-unknown
store has NO PSQ entry yet … is therefore outside the PSQ, exactly like an
ORB-resident store: one condition covers both the TLB-miss store and the
ORB-evicted store*" — presented as the reason the visibility key suffices. The
whole point of M1 is that a pre-STA store is **live and HOLDS both frontiers**
(via the `sta_done` conjunct), not "outside the PSQ" and passable. The word
`sta_done` appears **0 times** in RAW, although the ruling names **RAW §1** as a
home. Mechanism is not broken — RAW keys on the parent-published
`visibility_frontier` pointer, whose definition (parent `LSQParentCL:165`, PSQ
§1.2 `:183–191`) embeds `sta_done` — but the normative prose a reader of RAW §1
absorbs contradicts the ruling where the ruling says it lands.
Authority: ADR §20 M1 (line 223, "both facts read false until it is set …
Homes: … · RAW §1"). Impact: a future editor of RAW's registration rationale
could "simplify" the frontier back to the bare R5 form and silently reopen the
unrecoverable-retired-load hole. Fix: one sentence in RAW §1 — the frontier
*definition* (parent §3.4 / PSQ §1.2) carries M1's `sta_done` conjunct; a
pre-STA store HOLDS the frontier rather than sitting "outside the PSQ".

### A6-2 — VectorLSQ §1 states the vector-store admission without the head-priority conjunct

[MAJOR][CONSISTENCY] A6-2 — `LSQv2_VectorLSQ_SubBlock_Spec.md:16` states the
admission as "`admission = VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`" —
the pre-ruling two-term form. The NSQ-head-priority ruling (ADR line 247) homes
it at "**VectorLSQ §1 (the vector-store admission gate)**", and every other
carrier has the middle conjunct: parent §3.1 #2 (`LSQParentCL:112`
"`VSQ-free ∧ (NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧ (free_credits ≥
nsLsElem ∨ NSQ-slot-free)`"), VSQ §3.1 (`VirtualStoreQueue:96`, same
conjunction), Block §6.1 step 1 (`Block:550`). VectorLSQ §1 is the one named
home still carrying the starvation-able form — a newly-dispatched vector store
reading this row could take freed credits from a parked head indefinitely, the
exact hole the ruling closes.
Authority: ADR §20 NSQ-head-priority (line 247). Impact: implementers of the
vector accept path citing VectorLSQ §1 reproduce the starvation; the three
other homes disagree with it (set-wide consistency breach). Fix: restate line
16's parenthetical with the parent's three-term conjunction (or cite Parent
§3.1 #2 verbatim and strike the local two-term form).

### A6-3 — VectorLSQ §1.1 `execute_vec_store` row drops `field_idx`/`chunk_idx`

[MINOR][CONSISTENCY] A6-3 — Block §3.5(a) (`Block:375`) and StoreUnit §1.2
(`StoreUnit:54`) both carry `field_idx, chunk_idx` on `execute_vec_store`
(Block's note at `:377` explains they are the members M4's own tuple does not
enumerate and that the Vector-STA cannot address a SEGMENT store without
them), but VectorLSQ's callee row (`VectorLSQ:48`) omits them — same port,
three spellings. (The *load* port's omission is deliberate and honest: Block
`:377` says "the load side's carrier is not ruled here — reported, not
settled"; this finding is only the store port, where the question IS settled.)
Authority: ADR §20 M4 (line 226) + Block §3.5(a) applied form. Impact: a
VectorLSQ-side implementer builds an accept surface that cannot pass the SEGMENT
store's field group to the STA. Fix: add the two fields to VectorLSQ §1.1's
store row, or annotate it "shape group shown; `field_idx`/`chunk_idx` trail per
Block §3.5(a)".

### A6-4 — LRQ `scheduled` ruling missing at three named register homes

[MINOR][RECORD] A6-4 — the set-at-generation ruling (ADR line 248) is fully
and correctly applied in its owner (LRQ §0 semantics `:31`, field row `:86`
"set by `generation_alloc` … any s3 fate clears it", fate-edge statement
`:108`, selection predicate `:146`, two-pass-hazard test `:219`) and the
LoadUnit test row (`LoadUnit:257`) consumes the corrected kill split. But the
ruling's homes "**Block §8, Parent §1/§3, RAR §0/§6**" carry no cite: Block §8
has R3's generation rows only (no `scheduled` token anywhere in Block); RAR has
**0** `scheduled`/F-04/H13 occurrences in §0 or §6; the parent has W6a/W6b
(`:60–61`, the birth/fate edges) but never names the bit. Nothing contradicts —
pure register drift at the named homes.
Authority: ADR §20 LRQ-scheduled (line 248). Impact: the set's own lesson (the
per-file pass is structurally insufficient; register rows are the audit trail)
is violated for this one ruling; a future RAR/Block edit can't see why the bit
moved. Fix: one-line register rows at Block §8, RAR §8 (or §0), parent §1.2
notes pointing at LRQ §1.

## Per-bullet verification log (not findings)

- **M1 (sta_done conjunct)** — APPLIED at every primary home: Block §0 two fact
  rows (`Block:45–46`) + fact-production §2.6 (`:252`); PSQ §1.2 fact
  definitions with the explicit PRE-STA / POST-STA / EXCEPTING three-case split
  (`PSQ:183–191`), §2 record with set-at-`write_addr` / clear-at-admission
  (`:81`), §3.1 set edge, §3.4/§3.8 frontier walk (`:250–253`); parent §3.4
  frontier rows carry `sta_done` in drain/visibility/retire_ready
  (`Parent:164–166`) plus the G-12 `psLsElem > 0` reading (`:175`). G-3's
  clear-at-admission (next slice) is present at PSQ §2 — noted, not graded.
  Consumer side: RAW/LRQ/StoreSetCL read the parent's frontier pointer, so
  mechanism propagates; RAW prose gap is A6-1. Register cite at StoreSetCL §8
  absent — subsumed under A6-1's class, not separately graded.
- **M2 (reserve_credits keyed by vsq_id)** — APPLIED: PSQ §1.1 payload
  `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)` (`PSQ:39`), §2
  `nsLsElem_resv[vsq_id]` latch (`:71`), §3.0 two-edge decrement (`:140`),
  §3.7 cancel return keyed on the record; parent W1 row carries the keyed
  payload (`Parent:54`); VSQ §8 register (`VSQ:280`); Block §0 + §8 M2 ledger
  (`Block:662`, `:755`); TestbenchInjection cites the four credit mutators.
- **M3 (placeholder FREE/DEALLOC two triggers)** — APPLIED: VSQ §3.2 #1a two
  triggers with `uop_drained` NOT overloaded and the settle-event rationale
  (`VSQ:85`, `:104–108`, walk summary `:215`, §8 register `:281`); PSQ §3.5
  "NOT the sole FREE/DEALLOC source" (`PSQ:216`, register `:345`). R4 RETIRE/
  FREE split preserved.
- **M4 (shape on the two vector execute ports)** — APPLIED: Block §3.5(a) both
  rows + the normative note (`Block:375–377`); LoadUnit §1.1 row + §3.1a #1
  "arrives on the SAME port" (`LoadUnit:59`, `:116`); StoreUnit §1.1/§1.2
  (`StoreUnit:44`, `:54`); VectorLSQ §1.1 (`:47–48`); ReadOperand §1 shows the
  shape fields as not-its-to-produce (`ReadOperand:87–95`). The three
  "role-discharged-at-accept" claims corrected per the ruling. Two open
  edges, both honestly recorded in Block `:377`: (i) load-port
  `field_idx`/`chunk_idx` "reported, not settled"; (ii) store-port extra
  members not in the ADR's tuple — the spec's precision exceeds the ADR, not
  vice versa. Store-port VectorLSQ row drift is A6-3.
- **M5 (store-side is_frag1 = line index)** — APPLIED with G-9's scoping:
  StoreUnit §1.2 translate_req row (`StoreUnit:66`), §3.1 #3 (`:117`), §3.6
  #2, g-frag1 register (`:295`); Block §2.1 g-frag1 rows incl. the load-side /
  D-cache-response carve-outs (`Block:141–145`); PSQ §1.3/§2 (`line_idx` field
  `PSQ:122`, ADR §20 M5/G-9)/§3.9/§5/§6/§7 (15 `is_frag1` occurrences); parent
  W4a is DTLB-re-issue-only; DTLBProbeCL §0 premise note (`DTLBProbeCL:20`,
  `:202`). Drain path stays `is_frag1 = 0`.
- **M6 (write_addr one cflow per call; release re-homed; psLsElem latched)** —
  APPLIED: PSQ §1.1 authoritative callee signature with the exact slot tuple
  incl. `xlate_epoch` (`PSQ:41`), §3.1 "One call, one cflow" + struck
  `slots[psLsElem]` bound (`:152–154`), credit release at the
  allocation-beginning call (`:98`, `:150`), `sta_nsLsElem` latched on first
  call (`:77`); StoreUnit §1.2 callee-verbatim row (`StoreUnit:68`) + §3.1a
  + M6(d) pipeline-occupancy note (`:185`); parent W4 row per-cflow one slot
  (`Parent:58`); Block §0 PSQCredits row, §2.6, §6.2, §8 M6 ledger (`:747`);
  LQSupport §1.1 struck-premise note (width kept as over-wide safe bound,
  `LQSupport:34`) + §6 test "one `do_allocate(1)` per `write_addr`"
  (`:153`). No residual `slots[…]` payload anywhere (only MergeBuffer's
  unrelated `slots[mb_index]`).
- **W4a/W4b attribution** — APPLIED: parent §1.2b W4a = DTLB re-issue only
  (`Parent:79`), W4b owns BOTH PSQ-side RAW fires sites 2+3 (`:80`); PSQ §8
  correction rows (`PSQ:347`, `:369`, `:383`); StoreUnit §8 g-16/g-V4-adjacent
  split (`StoreUnit:287–289`); VSQ §8 (`VSQ:286`, `:304`). §17's
  "g-16's" struck at every site checked.
- **ORBSize reconciliation** — APPLIED: Block §2.2 rows (SIZE = `PSQSize/4`,
  independence = rationale, `Block:176`, `:196`), §2.4 strike of
  "holds at every tier", §2.6 liveness bound `PSQCredits ≥ MaxFlowNum`
  (`:240`, `:245`), §8 rows (`:676`, `:754`); PSQ §2 `orb_free_list` row +
  §8 `[g-2]` tombstone (`PSQ:27`, `:99`); parent §8 (`:279`). Minimal-tier
  `ORBSize=4 < MaxFlowNum=16` handled by the liveness-bound reframe.
- **UnalignQueue tombstone (ADR's own three mentions)** — APPLIED in the ADR:
  §7 body (`ADR:71`), §11 scalar-misaligned bullet (`:114`), §14 G-13 (`:159`)
  each carry the §15 R4 SUPERSEDED marker; §7 heading rewritten to the
  two-cflows form (`:69`). Specs needed no edit (LoadUnit/StoreUnit/PSQ/parent
  all state "no UnalignQueue" — verified as context).
- **Case-collision ids** — APPLIED: ADR §16 opening corrects 55→54
  (`ADR:178`, "36+15+3 = 54 … the third-round verification caught the
  arithmetic"); Status line no longer carries a flag-count claim; spec
  registers disambiguate on sight (PSQ G-10-superseded row `:337` vs parent
  g-10-closed `:275`; VSQ G-10 `:273`; parent G-10 credit_return `:281`; g-13
  head-walk vs G-13 superseded at VSQ `:137`).
- **mdp_wakeup `vsq_ids`** — APPLIED: StoreSetCL §1.2 normative spelling
  (`StoreSetCL:56`) + §8 resolution (`:236`); parent W14 (`Parent:69`); LRQ §1.2
  (`LRQ:46`); VSQ §1 (`:171`). Zero `sq_idxs` live spellings set-wide (only
  quoted in the resolution row). Block §3/§2 carried via the frontiers'
  dependent-broadcast path — no contradicting spelling.
- **VectorLSQ record split** — APPLIED: `ls_insts[rob_idx]` per-INSTRUCTION
  record (`VectorLSQ:28`, `:70`, latch `:101`, lifetime `:109`, tests
  `:186–188`); `VecUopEntries` DELETED + tombstoned (`:206`, `:235`, `:245`;
  Block `:181–183` `LsInstEntries`, `:232`, `:244`); IQ §4 G-5(i) dispatch
  echo writes `{entry_id, mb_index, dest_vec_reg}` with the conditional bound
  argument (`IQ:423–427`); parent W1 dispatch-echo row (`Parent:54`), W21
  (`:81`), `ls_insts_free` in the load gate (`:113`); LoadUnit §1/§2
  re-scoped G-11 (`LoadUnit:259`, `:288`); MergeBuffer §0 cross-ref (`:22`);
  StoreUnit §2 C1-10b (`:275`); VLQ §1/§2 cites (`VLQ:87` region); VSQ's
  per-uop store progress stays `executed` on the entry (`VSQ:194`); ReadOperand
  §1 unaffected. Third bullet (store post-issue record empty) consistent —
  `vstd[u]` delivery-state only (`StoreUnit:99`).
- **elem_to_cflow per-entry in the data buffer** — APPLIED: PSQ §2 statement
  (`PSQ:73`, "no uop-level map exists anywhere"), §1 §8-cite (`:23`), data row
  (`:111`); Block §6.2 step 3 with the superseded link-head path struck
  (`Block:552`), §8 ledger (`:759`); VectorLSQ §2 record + §3.3 #2 attribution
  to the Vector-STA (`:70`, `:114`); StoreUnit §3.1a per-entry note + §2 vstd
  row (`StoreUnit:127`, `:99`, register `:278`).
- **xlate_epoch stored on the PSQ entry** — APPLIED: PSQ §2 field row written
  by `write_addr`, rewritten by §3.9 (`PSQ:121`), slot payload (`:41`), §8
  six-review carrier row (`:350`); StoreUnit, parent W4, DTLBProbeCL §1 all
  carry it in the tag/epoch paths.
- **PSQ exports stale_count/has_stale** — APPLIED: PSQ §1.2 output row
  (`PSQ:56`); parent W16 aggregation explicitly reads BOTH the LRQ's and the
  PSQ's pairs (`Parent:71`); LRQ §1.3 export (`LRQ:70`); Block §3
  `tlbi_sync_comp` ("zero stale entries across LRQ/PSQ/ORB", `Block:302`) now
  has both producers. StoreUnit/VSQ correctly NOT dependents.
- **cflow link list (link_next / link_head)** — APPLIED: PSQ §2 field table
  `vsq_id`/`link_next` (`PSQ:120`) + `link_head[vsq_id]` ORB-resident writer
  note (`:75`); VSQ §2 `entries[i].link_head` written at the FIRST write_addr
  call for the vsq_id, incremental threading (`VSQ:80`), `[link-head]` CLOSED
  (`:295`, `:327`); drain follows head→next (PSQ §3.5). ADR §3's sentence true
  as written.
- **entries[i].fault kept + producer** — APPLIED: VSQ §2 field row with
  `set_executed`'s fault leg as producer and the has_exception distinction
  (`VSQ:82`), `[fault-carrier]` CLOSED (`:294`), R2 head-walk consumer
  (`:137`); parent W19 carries `(tid, uop_id, fault)` (`Parent:76`); StoreUnit
  sole store-side producer noted (`StoreUnit:275`). VLQ correctly NOT a
  dependent.
- **mark_store_addr_ready shrinks to (vsq_id)** — APPLIED: StoreSetCL §1.2
  callee `(vsq_id)` (`StoreSetCL:48`), W-row pin "never per cflow" (`:19`),
  §3.3 steps CAM-by-vsq_id / mdp_wakeup / no-LFST; `execute_store_addr`'s
  payload carries NO `ssid`/`storeSetHit` (`StoreUnit:53`); Block/Parent/RAW/
  LRQ/VSQ cites consistent (LRQ C_MA frontier form separate, as the ruling
  requires).
- **NSQ head priority** — PARTIAL: parent §3.1 #2 full conjunction
  (`Parent:112`), §3.6 rule 0 + [g-P11] closure (`:191–199`, `:292`), Block
  §6.1 (`:550`), VSQ §3.1 admission (`VSQ:96`). VectorLSQ §1 gap → A6-2.
- **LRQ scheduled set-at-generation** — PARTIAL: LRQ complete (see A6-4);
  register homes missing → A6-4.
- **MergeBuffer has_mask / loser re-arbitrates** — APPLIED: `has_exec_context`
  is the one flag, mask collapsed (`MergeBuffer:20`, `:70`); unmasked encoding
  `vm = 1 ⇒ vma_mask = all-ones` at ReadOperand §1 (`ReadOperand:102`);
  `complete_pending` as the loser's holding state (`MergeBuffer:71`), "a loser
  keeps its slot" + oldest `(rob_idx, entry_id)` re-arbitration (`:96–99`);
  zero-participation branch an arbiter input (`:156`). No pending-fire queue.
- **R4 ring-distance (lemmas + named residual)** — APPLIED, with G-18
  interplay stated honestly: VSQ §3.3b carries the live-reference enumeration,
  Lemma R (`VSQ:179`), Lemma V (`:180`), and the residual-classes paragraph
  (`:182`) — which now records that ADR §20 G-18 re-scoped the resolution from
  a sizing proof to a GATE, and G-21 withdrew the cancel-then-survive residual
  example; `[ring-distance-sizing]` register (`:328`) reflects that. The
  ruling's "assertion remains an ASSERT with a named residual" state is
  preserved and superseded-in-place by G-18 (a later, higher ruling) — no
  contradiction, `< VSQSize/2` not left as a bare myth. The withdrawn
  "128-vs-64 headroom" derivation does not reappear.
- **nuke_out store operand = store_vsq_id** — APPLIED: RAW §1.1 five-field
  payload (`RAW:56`), §3.4 (`:120`), payload test (`:158`); parent W7
  re-keyed (`Parent:62`); StoreSetCL §3.2 #0 resolver
  `violation(store_vsq_id, load_pc)` from `storeList` (`StoreSetCL:47`,
  `:93–97`, `:144`); StoreUnit cites consistent.
- **write_data signature = PSQ §1.1's** — APPLIED: callee `(tid, entry_id,
  byte_lanes, data)` with extras trailing (`PSQ:42`, `:158`); StoreUnit §1.2
  verbatim row (`StoreUnit:73`), scalar accept site (`:148`), SC resolution
  write in the same order with absent data fields (`:159`), vector per-cflow
  loop paced by the callee's aggregate bound (`:170`), AMO path calls no
  `write_data` (`:150`), test asserts the signature (`:241`). Parent/Block/
  VectorLSQ homes carry the constant/rate form without a contradicting
  spelling; LoadUnit/WriteBack correctly NOT dependents.

## Coverage

Bullets verified APPLIED (no finding): M2, M3, M4*, M5, M6, W4a/W4b
attribution, ORBSize, UnalignQueue tombstone, case-collision ids (incl. the
54-flag arithmetic correction at ADR §16), `mdp_wakeup` `vsq_ids`, VectorLSQ
record split (`uops[]`→`ls_insts[]`, `VecUopEntries` tombstoned, IQ-entry half
conditional on G-5 (i)+(ii), both present), `elem_to_cflow` per-entry,
`xlate_epoch` stored, PSQ `stale_count`/`has_stale` + W16 aggregation, cflow
link list (`link_next`/`link_head`, arrival-order threading),
`entries[i].fault` kept+producer, `mark_store_addr_ready(vsq_id)` shrink +
`ssid` deletion, MergeBuffer single-flag + loser re-arbitration, R4
ring-distance lemmas + residual (G-18 interplay noted), `nuke_out`
`store_vsq_id`, `write_data` signature.
Bullets PARTIAL: M1 (mechanism complete; RAW §1 prose — A6-1), NSQ
head-priority (VectorLSQ §1 — A6-2), LRQ `scheduled` (register cites — A6-4),
M4 store-port VectorLSQ row (A6-3).
Homes-section existence: every section number cited in the slice's bullets
resolves in the target spec (no phantom section found in this slice — the
ADR's own two self-corrections, the former PSQ §3.1a and Block §2.3 pointers,
are already fixed in the ruling text itself).
G-n interplay (next slice): G-2/G-3/G-5/G-9/G-12/G-18/G-21 mechanisms are
visible and consistent where this slice's bullets reference them; no conflict
found that would reverse a finding above.
