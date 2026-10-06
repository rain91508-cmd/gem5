# Fresh clause-by-clause audit — LSQv2 store side (PSQ / VSQ / StoreUnit) at HEAD `ad9903b463`

Authority: ADR 0043 §1–§13. Files: `PSQ` = `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (277 L),
`VSQ` = `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (232 L), `SU` = `LSQv2_StoreUnit_SubBlock_Spec.md` (266 L).
Siblings read: `Block` (LSQv2_Block_Spec.md), `Parent` (LSQv2_LSQParentCL_…), `RAW`, `LRQ`, `LoadUnit`,
`VectorLSQ`, `MergeBuffer`, `LQSupport`. Prior reviews/fixlogs read as input only; every finding below was
re-derived from live text with own greps. Method: read all 3 files + ADR end-to-end, then targeted
superseded-term sweeps (`set_canWB`, `set_can_wb_range`, `mark_range_committed`, `sc_released`, `paddr2`,
`flow_map`, `ByteMaskW`, `vec_inactive`, `req_num`, `phys_enq_ptr`, `retired_ptr`, `entry_end_sq_idx`,
`position`) and cross-file definition checks.

Severity: H = contradicts the ADR or a sibling spec on a correctness-relevant mechanism; M; L.
Categories: FID = fidelity defect, CON = contradiction, SC = self-containment, GAP = ADR-silent (reported, not resolved).

---

## H

**H1 — CON — `PSQ:195` (§3.8 `visibility`) omits the check-complete conjunct; contradicts ADR §13 R5, `Block:44`, `RAW:19/57/93`.**
`PSQ:195` defines the frontier as "the frontier never passes a VSQ entry that has any cflow outside the real
PSQ (ORB-resident, stale, or Nacked — addr-ready or not)", and then says `visibility` and `st_addr_ready` are
"near-equivalent on the store side (both are 'no cflow outside the real PSQ')". ADR §13 R5's condition is
*neither (PSQ-resident ∧ its RAW check complete) nor drained* — strictly later than residency, which is exactly
why it subsumes addr-ready and why `RAW:93` (§3.2 #1) and `RAW:139` assert the release must NOT fire while the
check is in P0–P3. `Block:44` and `Parent:136` state it correctly ("not (PSQ-resident ∧ its RAW check
complete)"). `PSQ:52` (`raw-check-complete`) and `PSQ:176` do carry the conjunct, so the file contradicts itself
and the RAW release key. If a CL model implements §3.8's sentence, a registration is released inside the 3-cycle
window → missed violation.
*Fix direction: reword `PSQ:195` to ADR R5's condition verbatim (residency ∧ check-complete, or drained) and drop
the "near-equivalent to `st_addr_ready`" claim (the two coincide only for a cflow whose check already landed).*

**H2 — CON/FID — an excepting (or NC-atomic) store can never satisfy the amended gate's third conjunct; `PSQ:143` asserts the opposite.**
`PSQ:147` (and `VSQ:109` #3) define `raw-check-complete` as "every one of its cflow slots has been presented to
RAW (the STA-s1 fire …) **and** the RAW pipeline's P0→P3 window has elapsed". `SU:132` (§3.2 #4) and the C-8
clause state that a faulting store and an NC/MMIO atomic take `write_addr(has_exception=True)` with **no RAW
call**. With no fire, the fact is never true ⇒ conjunct (iii) never holds ⇒ the VSQ walk never fires
`set_can_wb` ⇒ the entry never drains (the drain gate needs `canWB`, `PSQ:155`) ⇒ the ROB head stalls on a
faulting store, and R2's drain-then-trap has no path. `PSQ:143` asserts "an excepting store still retires and
drains as a no-op pop", which is unreachable under the text as written; only `PSQ:238` ("a store that never
needed a check … completes the fact trivially") hints at the intended carve-out, and it names the no-older-load
case, not the no-fire case. ADR §13 R5 is silent on the excepting/NC store (GAP) — but the specs must not claim
a retire that their own definition forbids.
*Fix direction: define `raw-check-complete` as "the check has reached its outcome OR is vacuous (no slot
presented because none is due — fault, NC-atomic, CBO-marker-only case)", and say so at `PSQ:143`/`PSQ:238`,
`VSQ:109`, `SU:132`; flag the ADR silence rather than inventing the mechanism.*

**H3 — CON — the ORB-routed cflow's RAW fire has two contradictory normative owners; `SU:80` vs `SU:127` + `PSQ:40/116` + `Parent:55`.**
`SU:80` (§1.2 C1-10a) states, normatively and unhedged: "**This block fires the s1 form for every cflow that
gets a real PSQ entry**, and **must not** fire a second one for the same cflow". `SU:127` (§3.2 #1b) states the
opposite operational rule: "This block cannot tell the cases apart at s1, so it fires the slots the PSQ reports
as PSQ-resident". There is no residency notice in the `write_addr` return — `PSQ:40`/`PSQ:116` are explicit that
the return carries **links only** ("the form this spec states … the `write_addr` return's link form today
carries no residency bit" at `SU:265` [g-19]) — and the parent's W4 row (`Parent:55`) attributes the whole
per-cflow RAW query to "StoreUnit STA s1 / Vector-STA", naming no PSQ-side fire. So either the StoreUnit fires
for a parked cflow (double/early registration against an entry that never forwards) or it fires for none of the
parked set (a lost registration — the `RAW:139` promotion-case test). `PSQ:181`/`SU:265` flag the *port
attribution* ([g-V4-adjacent]/[g-19]); the live contradiction is in the normative sentence at `SU:80`.
*Fix direction: demote `SU:80`'s "for every cflow that gets a real PSQ entry" to the conditional it is
(per-cflow, iff residency is known), and make one of the two: add a residency/kind bit to the `write_addr`
return, or move the whole per-cflow RAW fire to the PSQ.*

---

## M

**M1 — SC — `PSQ:155` uses `allValid`, which is defined nowhere in the set.**
The drain gate is `allocated ∧ canWB ∧ (allValid ∨ has_exception ∨ sc_failed)`. `allValid` appears at `PSQ:143`,
`PSQ:155`, `PSQ:235`, `SU:137/170/220`, `VSQ:115/197`; a set-wide grep finds no definition (the only
definitions live in `xiangshan-lsq-spec.md:754` — `addrValid ∧ dataValid` — and in the plan-set). The straddled
name matches nothing in §2's data/ctrl tables (`addrValid`/`dataValid` are separate rows, `PSQ:94/96`).
*Fix direction: either write the conjunct as `addrValid ∧ dataValid` (the cflow-era reading, with `cbo_zero`/
resolver writes already covered) or add an `allValid` row to §2 defining it; the same for `VSQ:115`/`SU:170`.*

**M2 — CON — `VSQ:47` bounds `set_can_wb` at ≤ 1/cycle while `VSQ:105-111` walks per uop.**
ADR §12 R1 retires "each EXECUTED uop's VSQ entry" at the head; under D-1=B a vector instruction has up to
`uopNum` (≤ 8) store uops sharing one `rob_idx`. `VSQ:47`'s output row ("≤ 1/cycle") and `PSQ:43`'s matching
callee bound mean at most one uop retires per cycle, so the head instruction's walk costs `uopNum` cycles
(`VSQ:163` step 2 fires once per call, with no multi-uop allowance). Nothing else in the set states a
per-cycle retire limit; `Block:430/460` reads as if all head uops retire in one pass. Bounded cost (≤ 8 cycles),
ADR-silent (GAP) — but the two texts cannot both be exact.
*Fix direction: state the intended form — a per-uop walk bounded at 1 uop/cycle (then say the R1 liveness is
per-uop and the head holds `uopNum` cycles), or raise the bound to "all head uops in one call".*

**M3 — GAP — the two retire-gate facts still have no named carrier surface (three specs each flag it).**
`PSQ:52` ("produced here and consumed by the VSQ's walk"), `PSQ:147` [g-R5-facts], `VSQ:50/51/232`,
`Parent:164`. ADR §13 R5 names the facts and the condition but no surface. The mechanism is stated everywhere;
the routing is nowhere. Not invented here.
*Fix direction: rule one — a parent publication-table row (`Parent:164` is its natural home) or a direct
PSQ→VSQ free-internal read; then strike the three [g-R5-facts] pointers.*

**M4 — SC/CON — the PSQ's promotion-time RAW call has no declared output row, though it appears in the intra-pass order.**
`PSQ:216` step (8) lists "(8) ORB promotion/swap … + its **promotion-time RAW fire** (§3.6) and the
entry-driven `translate_req` re-issues of §3.9" as calls this structure makes, and `PSQ:181` says the call
"goes out on the RAW interface the parent's W4 row names". But §1.3 declares only the `translate_req`
re-issue output (`PSQ:60`), and the parent's W4 row (`Parent:55`) names no PSQ-side RAW caller. The same class as
[g-16], flagged at `PSQ:277` [g-V4-adjacent] — but [g-16]'s fix ("the parent must add or re-point a row") is
stated for one call and silently assumed for the other.
*Fix direction: extend [g-16]'s ruling to cover both PSQ-side Layer-4 calls (RAW promotion fire + entry-driven
translate), or add a second W-row to the parent's flag.*

**M5 — SC/CON — the `age_matrix` home is unclaimed by the structure that claims it.**
`VSQ:59` ("This structure is its HOME (M6) — it is exported here (as a built table or a combinational compare
over the enqueue/dequeue positions)") and `VSQ:202` repeat the claim; `VSQ:221` does not list it among "New:";
`VSQ §2`'s per-thread state is `{entries, enq_ptr, retire_ptr, dealloc_ptr, recovery_step}` — no age matrix.
`LQSupport:110` records the same correction ("the PSQ §2 state list holds no `age_matrix` — the VSQ is the
owner"). So the home moved from a structure that never listed it to a structure that also does not list it.
*Fix direction: add `age_matrix` (or "built combinationally, not stored") to `VSQ §2`'s state row and to §7's
"New" list, or point both at `LQSupport §3.5`.*

**M6 — FID/GAP — `SU:69` rests on unnamed completion edges.**
The `set_executed` row fires "at the uop's completion edge … for a vector store when its delivery/STA is
complete", yet ADR 0043 names no notification surface for the STA-ack/STD-trigger edges — the same hole the VSQ
admits at `VSQ:230` [g-V4-adjacent] and `VSQ:41`. The StoreUnit's version reads as settled fact while the
callee it targets is flagged open. (Also the row's one-line key for a vector uop is `(vsq_id, uop_idx)` while the
trigger it keys on is `uop_id` — consistent, but only via `VSQ:77`.)
*Fix direction: mark the StoreUnit row with the same [g-V4-adjacent] flag rather than asserting the edge.*

**M7 — CON — `VSQ:16` and `VSQ:18` are duplicate R1-AMENDED bullets, and the second drops the placeholder carve-out.**
`VSQ:18` restates the amendment without the `VSQ:16` placeholder carve-out, and phrases the gate as "the VSQ
entry's cflows must be PSQ-resident (no cflow ORB-resident, stale or Nacked) and its RAW check must have
completed" — read alone, a pure placeholder (zero cflows) cannot satisfy "must be PSQ-resident", contradicting
`VSQ:114`/§3.6 #4 ("vacuous") and `Block:53` ("both added conjuncts are vacuous"). Readers of §0 alone get two
different rules.
*Fix direction: delete `VSQ:18` (it is wholly subsumed by `VSQ:16`) or add the carve-out sentence to it.*

**M8 — SC — `VSQ:81`'s `entries[i].fault` writer is unnamed, and R2's `elem` producer is unnamed.**
The row's "Written by" cell says "the fault delivery path" — no spec in the set defines that path or a port for
it (`VSQ §8` [g-13] flags only the *trap-fire owner*). `VSQ:143` derives `elem` "at the fault site,
StoreUnit/VectorLSQ §3" — `SU §3` contains no fault-record emission to the VSQ.
*Fix direction: name the writer (and the `elem` producer) or fold both into the existing [g-13] flag.*

**M9 — SC (prose/I2) — retired positional vocabulary survives.**
`PSQ:197` "no PSQ-position pointer is used as an age anywhere"; `PSQ:78` "`drain_cursor` (VSQ-id + link
position)"; `VSQ:59` "compare over the enqueue/dequeue positions". ADR §10 / the Block struck table
("PSQ-position ordering frontiers → VSQ-id prefix pointers") retired the vocabulary; the audit charge is met
only in substance, not in wording.
*Fix direction: s/position/frontier or link ordinal/ in the three sites; `PSQ:197`'s sentence is the one that
reads as a live negative claim.*

**M10 — CON/GAP — mixed hit/Nack slot sets, and the two specs' implied readings differ.**
`SU:133` (§3.2 #5, [g-19b]) asks for a ruling; the "safe reading" is per-slot (hit slots take #1b, Nacked slots
the mark). `PSQ:114` states the Nack rule per-slot ("a slot named in this cycle's `redirect_clean` drops …
A **Nacked** slot allocates the entry but writes the mark") and `PSQ:40` says "A Nacked slot writes the entry's
Nack mark instead of the address", so the PSQ is already per-slot while `SU:132` frames #3 as a whole-pass path.
A reader implementing SU §3.2 #3 wholesale under-registers the hit cflows' RAW (SU's own warning).
*Fix direction: promote SU:133's per-slot reading into §3.2 #1b/#3 text (not a flag) and keep [g-19b] for the
ruling only.*

---

## L

**L1 — SC — `Block:432`/`Block:551` write the dealloc pointer as `state_deq_ptr`; `VSQ:84/103` call it `state_dealloc_ptr`.**
The Block even marks it "= the current `state_deq_ptr`" as if quoting the VSQ. Name drift across the
vocabulary authority and the owner; `VSQ:94`'s `VSQ:94` self-reference no longer points at the struck text.
*Fix direction: one spelling (`state_dealloc_ptr`) in the Block; make `VSQ:94`'s reference a section ref.*

**L2 — GAP (recorded, not a defect) — the cflow-beat port width.** `PSQ:158` [g-5], `PSQ:268`, `SU:259`: the
frozen `StoreToDCacheReq` (`data` 64 bits, contiguous span) cannot carry `VLENB` bank-scattered bytes or a
byte-key set; `Block §2.1`'s `ElemDataW = 64` says the same. The requirement is stated and no width invented —
correct, and consistent with `MergeBuffer:12/80` and `LoadUnit:79`'s load-side byte-key set.

**L3 — SC — `PSQ:272` [g-11] leaves the v1 release-ordering question open.** `sc_released` is struck as a field
(`PSQ:102`) and the parent's route STRUCK (`Parent:124/216`); the PSQ still asks the architect to "confirm no
release-ordering role survives". No live text carries the mechanism, only the flag's residue. Acceptable.

**L4 — L (documented) — declared-but-unrouted outputs.** `PSQ:60` [g-16] (PSQ/ORB re-translation W-row) and
`SU:265` [g-19] are honest flags, listed so the coherence ledger is complete.

**L5 — CON (minor) — where the cross-line high-side record lives is stated twice.** `PSQ:19` ("UnalignQueue
(StoreUnit-owned)") + `PSQ:100`'s `uq_pending` flag + `PSQ:159`'s "issue the high side from the UQ record" vs
`SU:100`'s `uq` record ("keyed by the entry"). Two structures hold the high-side state; neither says which is
authoritative for the PA, and `SU:164` calls the drain "PSQ machinery … not this block's" while the record is
this block's. *Fix direction: name the UQ record's home; keep `uq_pending` a flag only.*

---

## Faithful (verified against live text)

- **Free list / `PSQCredits` / R2.** `PSQ §2`'s `free_credits` is the single storage site; the four mutators
  (`reserve_credits` W1, STA release `nsLsElem − psLsElem`, drain `+1`/entry, squash increment — `PSQ:110`,
  `PSQ:187`) and the parent's combinational read / deleted FF (`Parent:83`, `Parent:99`, `Block:202`) agree with
  ADR §12 R2 on every sentence checked. `grep set_canWB` = 0 hits in all three files (`set_can_wb` throughout,
  "canonical spelling" at `Parent:63`).
- **VSQ-id age space / no positional frontiers.** No PSQ-position pointer is used as an age in any live
  sentence; `sq_snap` is a VSQ id in `PSQ:42`, `VSQ:135`, `SU:139`, `Block:43`; R1's pre-own-reserve sampling is
  stated at `VSQ:15/96/135` and consumed at `SU:139`/`Block:439`.
- **Allocation model (ADR §2/§7/§7a).** nsLsElem/psLsElem at `PSQ:16/74/108/114`, `VSQ:19`, `SU:119`;
  masked-off flows allocate nothing (`PSQ:16/102/163/235`, `SU:119`, `Block:58`); one address per entry with
  `paddr2`/`cross`/`memory_type2` struck (`PSQ:19/81/102/249`), scalar-only UnalignQueue. Struck-terms sweep:
  no live `set_can_wb_range`, `mark_range_committed`, `flow_map`, `ByteMaskW`, `vec_inactive`, `reqNum` in the
  three files (all struck-quoted or absent); `sc_released`/`non_spec_release` survive only as the [g-11] flag
  (L3).
- **Drain (ADR §2a/§5).** VSQ program order, K = `DcacheWritePorts` in flight within one VSQ entry,
  `storesInFlight` counts allocated cflow entries (`PSQ:151/153`, `Block:174/431`); the ORB has no D-Cache
  interface and promotion is the only path (`PSQ:21/153/176`, `VSQ:16(d)`, `Block:456`); promote-oldest /
  evict-youngest and the nine-site reader-guard are complete (`PSQ:183/174/175`).
- **R4.** RETIRE (`set_can_wb` + retire pointer, entry stays `allocated`) vs FREE/DEALLOC (drained ∧ freed ∧
  ORB-empty → clear `allocated`, dealloc pointer, `vsq_free`) is consistent across `PSQ:56/165/194`,
  `VSQ:17/71/101-104/111`, `Block:430/432`, including the placeholder vacuous-free case (`VSQ:152`) and the
  "drained feeds free, never retire" note (`PSQ:56/194`).
- **StoreUnit halves.** STA s0/s1 with cflow computation at s0 and one `write_addr` call carrying the whole
  cflow set at s1 (`SU:35-36/114/119/126`), the element→cflow map, uop-granular `vstd[]` keyed on
  `uop_id = (vsq_id, uop_idx)` (`SU:29/96/143/159`), STD routing, ORB temp-store for STD-before-STA with its
  two release events (`PSQ:120`), and the AMO package C-2/C-3/C-4/C-6/C-7/C-8/C-9/C-10 all present and
  cross-referenced (`SU:113/132/139/146-152`, `PSQ:24/96`). `set_executed` is declared at `VSQ:41` and its
  producer side at `SU:69`.
- **Barrier placeholders.** VSQ-only, no slot/credit/NSQ/ORB, six companions, `barrier_processed` on the VSQ
  ctrl with the [g-10] setter flag (`VSQ:25/147-156`); the PSQ has no barrier model at all (`PSQ:102/163/169`).
- **R6.** Out of these three files' scope; the VectorLSQ contract assert is present there
  (`VectorLSQ:95/171/204`).
