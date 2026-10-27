# Triage — Consolidation Grill List (2026-10-19)

Source: `consolidation_2026-10-19-lsqv2-five-independent-reviews.md` (2,161 lines).
Triaged 2026-10-19 by 4 workers + coordinator spot-fill. No spec edited, nothing committed, nothing ruled.

## Counts

| Bucket | Entries |
|---|---|
| NEEDS-RULING (grill, one at a time) | 62 |
| SELF-DECIDE (resolve directly) | 114 |
| TBD-BLOCKED (architect must supply) | 6 |
| No action (C-B02: refuted pointer to §8 R-14) | 1 |
| **Total C-entries** | **183** (182 verdict-bearing + C-B02 pointer) |

Excluded from triage: §12 (39 refuted claims — kept in report), §13 (3 unverifiable),
§14 (R5 §8/§10 carryover, NOT verified). §8 (11 dup/merge entries) listed separately below.

Pre-classified carries: SELF-DECIDE M-57→C-I03, M-53→C-E16, M-58→C-I04, M-60→C-D07
(all confirmed in workers' lists); M-27 has no C-entry (carried standalone).
NEEDS-RULING B-01→C-A01, B-04→C-C01, B-06→C-A02, B-09→C-A03, narrow B-02→C-B01,
narrow B-05→C-C02 (all in grill order below, marked "carried").

## Grill order (dependencies first, families grouped)

Wakeup/completion: C-A02 → C-A09 → C-A05 → C-A06 → C-A03 → C-A01.
Then BLOCKERs: C-F03 → C-E37 → C-E02 → C-G06.
Squash: C-B03 → C-B05 → C-B01 → C-B13.
DTLB: C-C01 → C-C02 → C-I12 → C-C23.
Store/drain: C-E01 → C-E06 → C-E29 → C-E34.
Vector: C-F05 → C-F06 → C-F13.
DTLB/store misc: C-C09 → C-C10 → C-C11 → C-C12 → C-C14 → C-C15 → C-C16 → C-C21.
Params: C-D04 → C-D10 → C-D11.
Interfaces: C-G01 → C-G03 → C-G05 → C-G13 → C-G18 → C-G19.
Wakeup remainder: C-A08 → C-A11 → C-A13 → C-A14 → C-A15 → C-A18 → C-A19 → C-A20 → C-A21.
Citations/neighbors: C-I16 → C-J01 → C-J04 → C-J05 → C-J08 → C-J09 → C-J11 → C-J13 → C-J14 → C-J15.
Close: C-K09 (v1 retention scope).

---

## NEEDS-RULING

### 1. C-A02 | BLOCKER (carried: B-06) — FUPool ADR 0033 direct-signal producer

**Background:** FUPool's only 3 `fu_real_complete` mentions (:71/:184/:313) sit inside
supersession-update banners; operative §1.2 names a single completion output port to
WriteBack (not IQ), and §3.4's operative gate is `fu_complete_valid` to WriteBack.
ADR 0033's direct signals (`fu_real_complete` / `fu_early_complete` / `fu_nack` /
`sb_setReg`) have no port, payload, timing, or firing rule in FUPool.

**Decision:** Write the operative FUPool producer (port + payload + firing rule) for the
ADR 0033 direct signals, or strike the ADR 0033 direct-signal requirement for FUPool.

**Options:** (a) Add operative producer rows with payloads and firing rules, consistent
with the ruled FU early-ack clamp and LoadUnit-owned early/NACK/real. (b) Strike the
direct-signal requirement, keeping the WriteBack-mediated path — contradicts ADR 0033
banners and the C-A07 caller fix. (c) Keep both — risks double wake (C-A04/C-A05).

**Recommendation:** (a); the payload widths must be fixed jointly with C-A09.

### 2. C-A09 | MAJOR — `fu_complete` width self-contradiction

**Background:** FUPool :77/:78 define scalar `fu_complete_valid` (1 bit) /
`fu_complete_seqnum` (SeqNumWidth) while :79–88 array metadata `[WritebackWidth]`;
:91 defines `CompletionWidth = Min(IssueWidth, NumFUs_in_cluster)`; `WritebackWidth`
has 0 definitions set-wide. Scalar valid/seqnum vs arrayed metadata vs two width
names, one unvalued.

**Decision:** Fix the completion interface shape — unify the widths or value
`WritebackWidth` independently — and resolve scalar-vs-arrayed.

**Options:** (a) Unify `WritebackWidth := CompletionWidth` (the only defined width);
correct :77/:78 to the arrayed shape. (b) Give `WritebackWidth` an independent
architect-supplied value with a stated relation to `CompletionWidth`. (c) Scalar
completion interface (one completion/cycle; delete both width concepts).

**Recommendation:** (a) — an independent second value has no basis anywhere in the
set; the per-lane valid detail is part of the same ruling.

### 3. C-A05 | MAJOR — three live wakeup paths for one event

**Background:** FUPool :889 signals IQ via `wb_wake_seqnum` (twice-superseded, C-A04);
:659 fires `fu_or_lsq_done_idx` alongside `fu_complete_valid` (v1 path, supersession
unstated, C-A06); ADR 0033's `fu_real_complete`/`sb_setReg` have no operative producer
(C-A02).

**Decision:** Name the single normative wakeup path and retire the others (decided
jointly with C-A02/C-A06).

**Options:** (a) ADR 0033 direct signals as the single path (`fu_real_complete` →
`sb_setReg` + WBInfo-based wake per ADR 0025); retire `wb_wake_seqnum`, explicitly
supersede `fu_or_lsq_done_idx`. (b) WriteBack-mediated path as the single path —
contradicts ADR 0033 and C-A07. (c) `fu_or_lsq_done_idx` as the single path —
v1-compatible but leaves the C-A02 direct-signal requirement unimplementable.

**Recommendation:** (a).

### 4. C-A06 | MAJOR — `fu_or_lsq_done_idx` supersession unstated

**Background:** v1 LSQ :233 mandates `fu_or_lsq_done_idx(inst_list_idx)` after EVERY
memory access completion (:522 calls it); Block mentions it 0×, and no LSQv2 text
states supersession or retention.

**Decision:** Supersede or retain `fu_or_lsq_done_idx` in LSQv2 (folds into the C-A05
single-path ruling).

**Options:** (a) Explicitly supersede — replaced by the ADR 0033 direct-signal path.
(b) Retain as the LSQ→IQ wake path — must then be reconciled with
`fu_real_complete`/`sb_setReg` to avoid double wake.

**Recommendation:** (a), as a consequence of the C-A05 ruling.

### 5. C-A03 | BLOCKER (carried: B-09, landing-scope confirmation) — WriteBack CAM operative rewrite

**Background:** WB §2.1 carries ADR 0025's elimination notice ("the in-flight tracking
CAM … is eliminated"), yet §§3.1–3.6, 3.8, 4.2 still operate it (§3.1/§3.2: "The CAM
by seqnum (ADR 0009) is the lookup mechanism"). Both cannot be implemented.

**Decision:** Confirm landing scope for rewriting the operative sections to ADR 0025's
ruled counter+WBInfo replacement model (no new mechanism).

**Options:** (a) Rewrite §§3.1–3.6, 3.8, 4.2 to counter+WBInfo. (b) Revert the ADR 0025
elimination — reinstates a deliberately removed CAM.

**Recommendation:** (a); use the already-landed WB §4.2 reconciliation (ReadOperand
N+D+L+4, G-61 notes) as the template.

### 6. C-A01 | MAJOR (carried: B-01, landing-scope confirmation) — Scoreboard-ready vs PRF-value timing

**Background:** PRF §6.2 :373 states the no-bypass invariant — Scoreboard ready-bit
flip and SRAM value commit take effect simultaneously at the N→N+1 boundary — while
PRF §6.4 :383–390 describes the split model (ready at N, `rf_write` commits at N+1,
`readReg` at N+1 returns the stale pre-write value), with `bypass_query` defined as
the same-cycle bypass source. The §6.2 invariant is false under the §6.4 model (the
"bypass_query undefined" sub-claim is refuted — it is defined at PRF §6.4).

**Decision:** Confirm the split model (§6.4) as normative and restate §6.2 under it,
keeping `bypass_query` — landing scope only.

**Options:** (a) Restate §6.2 under the split model (ready at N; value readable at N+1
only via `bypass_query`; direct read sees stale) — consistent with the ruled
early/real timing model. (b) Revert to the §6.2 simultaneous model — contradicts §6.4's
mechanism text and the early-fires-blind design.

**Recommendation:** (a).

### 7. C-F03 | BLOCKER — VRF partial-write single writer

**Background:** LoadUnit :121 and MB :88 both claim the VRF partial write of a
completing cflow's beat into `dest_vec_reg` (each beat writes only its own
lanes/bytes, routed by the cflow's `mb_link`). Two implementers build two drivers (or
zero, each assuming the other); no exclusion or priority sentence exists. Must stay
consistent with C-F04's producer edge (MB→WriteBack for `create_vec_load.data`).

**Decision:** Name the single VRF partial-write owner — LoadUnit or MergeBuffer — and
strike the other claim.

**Options:** (a) MergeBuffer the single writer (beats routed LoadUnit→MB→VRF). Pro:
write ownership sits with the block owning the per-uop completion bitmaps and the
final data assembly (C-F04). Con: MB is post-G-35 a tracking record; this expands its
role to the physical write path. (b) LoadUnit the single writer (MB :88 struck; MB
keeps `elem_valid`/mask tracking only). Pro: the beat originates in the LoadUnit
pipeline and `mb_link` travels with the cflow; keeps MB as pure tracking. Con: MB's
:88 byte-routing text must be rewritten as tracking-only.

**Recommendation:** (b), tentative — the physical beat originates in the LoadUnit
pipeline; architect confirms, since MB :88's routing language suggests the original
intent may have been (a). Land together with C-F04.

### 8. C-E37 | BLOCKER — `write_addr` first-call vacuity

**Background:** PSQ :294 lands uop-granular first-call effects (credit release,
`sta_nsLsElem`/`psLsElem` latches, `sta_done` set, VSQ `link_head` write) on the
FIRST `write_addr` call of a multi-cycle delivery (`psLsElem` ≤ 16 cflows, one per
cycle). But PSQ :191 (`cflow-resident` := `sta_done` ∧ every cflow linked to the VSQ
entry holds a real PSQ entry) and :266 (`st_addr_ready` := `sta_done` ∧ all cflows
PSQ-resident ∧ none stale/Nacked, or drained) quantify over the currently-linked set
— after the first call the quantifiers are already satisfiable over the partial set
(the same vacuity hole M1 once closed); §6 :330 proves the intermediate state
reachable.

**Decision:** Gate the frontier quantifiers on full residency, or declare the
first-call effects provisional until the last call lands?

**Options:** (a) Quantify over the full expected set: `cflow-resident` := linked
real-entry count == `psLsElem_latched` (the latch lands on the first call per :294,
so no new state). Cost: frontier satisfaction delayed by (psLsElem−1) cycles vs the
current text; `st_addr_ready` timing shifts. (b) Keep current timing; state
first-call effects as provisional (visible to frontiers only after the last call).
Cost: adds a provisional/visible distinction with no current text support —
effectively (a) in different words. (c) Move the first-call effects to the last
call. Cost: re-times the ruled first-call landing (PSQ :294) — revisits settled text.

**Recommendation:** (a) — uses already-latched state, preserves the ruled first-call
landing timing, and closes the vacuity with a count the spec already maintains.

### 9. C-E02 | BLOCKER — canWB walker/pop race

**Background:** Ruled F6-5 made canWB propagation a background walker (PSQ :188:
"background scanner — the walker, NO FIFO … the walker runs on its own schedule";
`set_can_wb` is the sole setter, PSQ :132), but PSQ :305's §3.5 intra-pass order
(steps 1–9) has no walker step. If the drain engine pops the head before the walker's
own-schedule visit propagates canWB to `link_next`, the successor permanently loses
canWB → unrecoverable wedge; the ruled "retire walk never stalls on walker" forbids
stalling the fix.

**Decision:** What mechanism guarantees the successor's canWB survives the head pop?

**Options:** (a) Pop gated on propagation (head pops only after `canwb_propagated`
set). Cost: reintroduces a retire↔walker dependency — revisits the "never stalls"
ruling. (b) Walker runs inside the §3.5 pass (add it to the :305 order). Cost:
contradicts the ruled background-scanner design. (c) Pop carries canWB forward — the
drain engine propagates canWB to `link_next` as part of the pop when the popped entry
has canWB ∧ ¬canwb_propagated. Cost: adds a pop side-effect; keeps walker background
and retire unblocked.

**Recommendation:** (c) — the only option consistent with both ruled properties.

### 10. C-G06 | BLOCKER — born-selectable double free

**Background:** LRQ :167's born-selectable lets "every entry that has been allocated
but not yet issued" be freed "on the cycle it is created" via `ic_free_lrq_entries`
(:118–:119: "the free is final, never revisited"). The same squash also drives the
PSQ-side free of the cflow — two frees of one logical entry, and `state_free_entries`
has no double-count guard.

**Decision:** Which side owns the born-selectable free (LRQ or PSQ), and what guards
the free-list?

**Options:** (a) LRQ owns it — LRQ frees born-selectable entries via its echo; PSQ's
squash path skips never-issued passes. Cost: single owner; PSQ must distinguish
"never issued". (b) PSQ owns it — LRQ's born-selectable only marks; the PSQ-side free
is the real one. Cost: single owner; LRQ's "free is final" language must be restated
as mark. (c) Remove born-selectable — allocated-but-unissued entries aren't freed on
squash. Cost: some other path must free them or they leak; that path needs
specifying.

**Recommendation:** (a) — the echo and the born-selectable concept are already
LRQ-side; add the explicit free-exactly-once guard.

### 11. C-B03 | BLOCKER — frozen `ic_squash` vs §6.6 payload

**Background:** Block :588 requires the squash emission to carry the ROB entry's
dispatch-time frontiers `vsq_snap`/`lq_snap` (with `ic_include_squash_inst` selecting
≥ vs >), and §6.6/TB :105 drive `include_inst` through `ic_squash` — but Block :305
freezes `ic_squash` as `(squashed_num, tid=0, boundary_pos=None)` with "NO source
field" added, and Block :630 (W0) fails any build adding a field to a frozen port. R5
refuted "no carrier" for `include_inst` (Parent :133) and `vsq_snap` (Parent :162 as
`squashed_sq_idx`); the surviving gap is the Commit→Parent `ic_squash` hop naming no
`vsq_snap` field.

**Decision:** Reconcile the frozen port with §6.6's payload — separate edge vs amend
the W0 freeze.

**Options:** (a) Keep the W0 freeze; state frontier delivery rides the existing
Parent-side squash rows (:133/:162), not the frozen `ic_squash` args, and correct
:588's "emission carries" wording. (b) Amend W0 to permit frontier fields on
`ic_squash` — reopens the frozen-port contract.

**Recommendation:** (a) — the carriers already exist Parent-side; no port change
needed.

### 12. C-B05 | BLOCKER — `cause=killed` encoding

**Background:** LRQ :25 locks the cause set to 8 values (`C_FF=0`…`C_RAW=7`, 3 bits,
"UNCHANGED by ADR 0043"); LRQ :240 (test row) uses "`cause=killed`" as the squash
mark ("the mark is the whole logical effect"); LRQ :95 asserts `cause` is one of the
8 at free. Three bits exactly fill with no `killed` encoding. (Operative
`cause=killed` text is at LRQ :240, not :167 as R5 cited.)

**Decision:** Widen the cause field or add a separate `marked` bit.

**Options:** (a) Widen cause to 4 bits — touches §2 widths and the :95 one-hot-at-free
assert. (b) Add a separate `marked` bit — preserves the locked 8-cause set and the
:95 assert; :240's "`cause=killed`" restated as `marked=1`.

**Recommendation:** (b) — honors the ADR 0043 lock with the smaller blast radius.

### 13. C-B01 | MAJOR (carried: narrow B-02, landing-scope confirmation) — `ic_squash` fields normative home

**Background:** R1's BLOCKER (`iew_to_commit` lacking `rob_idx`/`sre_id` that Commit
§1.1/:3.7 hard-errors on) was adjudicated against the deprecated IEWControl §1.1
table; live IEW §2.5 :151–152 DOES carry `ic_squash_rob_idx`/`ic_squash_sre_id` in
the `iew_to_commit` flow, and :154 states the squash boundary key. Surviving residue:
§2.5 is a flow summary, not a normative port table — no live normative table row
carries the two fields.

**Decision:** Promote the fields to a live normative home without rewiring — landing
scope only.

**Options:** (a) Add rows to IEW's normative port table (producer home). (b) Add them
to Commit §1.1's consumer table as a cross-check.

**Recommendation:** (a); (b) as cross-check only.

### 14. C-C01 | BLOCKER (carried: B-04) — DTLB→Probe routing key

**Background:** DTLBProbe §1.3 defines `dtlb_resp(tag, paddr, fault, miss)` — tag
only. But §3.2's handler writes `state_pending_pa[(is_sq, tlb_hint)]` though the
response carries no `tlb_hint`; §1.1 sets `tlb_hint := lrq_idx` (load) while the
tag's `idx = lq_idx`; §2 keys all tables `(is_sq, tlb_hint)`. Decoding the tag yields
`(is_sq, is_frag1, lq_idx)` — not `lrq_idx` — so the DTLB→Probe leg cannot index the
identity-keyed tables. (Probe→Parent `translate_result` is fine: 8 fields incl.
`tlb_hint`+epoch.)

**Decision:** Choose the routing-key mechanism for the DTLB→Probe leg.

**Options:** (a) Widen `dtlb_resp` to carry `(is_sq, tlb_hint)` — matches the table
keys directly; costs DTLB interface width. (b) State a tag→key decode — insufficient
as shown (tag yields `lq_idx`, tables need `lrq_idx`). (c) Add an `lq_idx`→`lrq_idx`
outstanding map in the Probe — keeps DTLB narrow, adds Probe state.

**Recommendation:** (a) — carry the `(is_sq, tlb_hint)` key on `dtlb_resp`; it is the
key the tables are already keyed by, so no new state and no lossy decode.

### 15. C-C02 | MAJOR (carried: narrow B-05, landing-scope confirmation) — duplicate-in-flight guard

**Background:** DTLBProbe §3.1 step 1 does `state_in_flight[(is_sq, tlb_hint)] = {…}`
unconditionally — no guard/assert against a second `translate_req` under the same
hint overwriting the epoch. §2 claims the "pair is unique per in-flight request by
construction … transaction slot is never shared," and G-16 holds the requester's id
until its response is matched-and-dropped. The stale-accept exploit requires violating
G-16, so the live defect is only the missing defensive check at the save site.

**Decision:** At the DTLB §3.1 save site — defensive duplicate-in-flight assert, G-16
cite, or both? Landing scope only.

**Options:** (a) Assert (verification-only) the slot is unoccupied before overwrite —
encodes the "by construction" claim as checkable; zero hardware cost. (b) Cite G-16
at the save site — documents the reliance, no check. (c) Both.

**Recommendation:** (c) — assert + G-16 cite: the assert makes the construction claim
auditable (Gate-4 assert culture); the cite records why it can never fire.

### 16. C-I12 | MAJOR — TB `translate_result` vs DTLBProbe 8-field form

**Background:** TB's `translate_result` form and DTLBProbe's 8-field form differ in
field count; the entry confirms the difference but states nothing about whether the
TB reduction is intentional (see C-C01).

**Decision:** Declare which form is canonical, or declare both intentional with stated
producer/consumer contracts.

**Options:** (a) Probe 8-field canonical, TB conforms to it — one form everywhere;
may add fields no TB consumer needs. (b) TB reduced form intentional — payloads
match consumers; two forms to keep consistent. (c) Unify into a single parameterized
form.

**Recommendation:** (b), but only after confirming the TB consumers never need the
missing fields; state the TB contract explicitly (which fields, why reduced). If any
consumer does need them, (a).

### 17. C-C23 | MAJOR — `is_frag1`: M5 line-index vs G-31 deleted

**Background:** Block :157 and StoreUnit state `is_frag1` as the cross-line LINE INDEX
(M5: 0 ⇒ low line, 1 ⇒ high line). PSQ §3.9 strikes that reading per ADR §20 G-31
(`line_idx` DELETED; re-issue presents 0), and Block :668 itself carries the G-31
retry-presents-0 half — Block is internally two-voiced. R2's R1 ruling item is OPEN.

**Decision:** Is `is_frag1` the M5 cross-line line index, or deleted per G-31
(per-cflow `vaddr`, re-issue presents 0)?

**Options:** (a) M5 line-index — keeps a DTLB line hint for split-line stores;
contradicts the ADR §20 G-31 strike. (b) G-31 — `line_idx` deleted, each cflow
carries its own `vaddr` so no index is needed; re-issue presents 0.

**Recommendation:** (b) — G-31 is the later ADR §20 ruling and PSQ §3.9 + Block :668
already implement it; strike/align the M5 remnants at Block :157 and StoreUnit.

### 18. C-E01 | BLOCKER — canWB `allValid` gate vs exception entries

**Background:** Block :44 says `canWB` "is never set for a uop whose cflows are not
`allValid`"; Block :67 (the canWB walk row) fires on `executed ∧` cflows PSQ-resident
∧ RAW complete — no allValid term; PSQ :213 makes cursor eligibility `allocated ∧
canWB ∧ (allValid ∨ has_exception ∨ sc_failed)`. The :213 disjuncts promise canWB to
exception/failed-SC entries that :44 says can never receive it; such an entry at the
head wedges forever.

**Decision:** Do `has_exception`/`sc_failed` entries receive canWB via the normal
walk, or are the :213 disjuncts dead?

**Options:** (a) Drop the :44 allValid gate (align with :67) — exception/failed-SC
entries get canWB and drain normally. Cost: changes retire semantics for faulting
stores; :44's invariant may be load-bearing. (b) Keep :44; strike the :213 disjuncts
as dead. Cost: must verify the squash/fault path actually removes such entries before
the drain cursor. (c) Split: `sc_failed` drains via canWB (a failed SC retires
normally), `has_exception` leaves via the squash path — :44 stands for exceptions
only. Cost: requires the per-case path audit.

**Recommendation:** (c), conditional on verifying that `has_exception` entries are
always squash-removed before reaching the drain cursor; if that audit fails, fall
back to (a).

### 19. C-E06 | MAJOR — `drained` vs `drain_frontier` barrier term

**Background:** PSQ :267 defines the `drained` frontier with no barrier term; Parent
:184 says `drain_frontier` "holds at barrier entry". If they are the same quantity,
PSQ's definition is missing the hold; if different, the difference is stated nowhere
(the `retire_ready`-subsumed sub-claim was not found).

**Decision:** Is PSQ's `drained` the same quantity as Parent's `drain_frontier`, and
does the barrier term belong in it?

**Options:** (a) Same quantity → add the barrier-hold term to PSQ :267. Cost:
changes PSQ drain behavior under barriers (single consistent definition). (b)
Different quantities (PSQ-local vs parent-aggregated) → write the distinction. Cost:
preserves both texts but adds a subtle two-level semantic.

**Recommendation:** (a) — the names denote the same frontier, and a parent asserting
a hold the child doesn't implement is a real divergence; confirm the barrier's
definition first.

### 20. C-E29 | MAJOR — `recovering` clear timing (three faces)

**Background:** Parent :104–:105 say "`recovering` clears the cycle the marks are
written"; :265 (§4.4) says "`recovering` clears the next cycle and dispatch
resumes"; :285's test expects "re-admitted the cycle after the mark pass"; Block
:588 says no insert-`rdy()` stall gate during the window. R5's reconciliation
(FF-write cycle vs visible cycle vs test-expectation cycle) is plausible but stated
nowhere — the text gives three literally different cycles.

**Decision:** Enshrine the three-face timing convention (and write it), or align all
sites to one cycle semantic?

**Options:** (a) Adopt R5's convention — :105 = FF-write cycle, :265 = visible
clear, :285 = test expectation; write the distinction into §4.2/§4.4. Cost: adds a
timing vocabulary, but all existing sentences stand. (b) Align to one cycle — pick
the normative clear cycle, rewrite the other two sites. Cost: simplest text, but
functionally changes either the test or the §4.4 resume timing.

**Recommendation:** (a) — preserves the test row and both mechanism sentences for
one defined paragraph.

### 21. C-E34 (shape-fields half) | MAJOR — uop shape record fields

**Background:** VectorLSQ :116 says the uop shape (`vecMode`, `eew`, `nf`, `vl`,
`vstart`, `nsLsElem`) "reaches the Vector-LDU on the `execute_vec_load` payload
itself … so this block's record is never consulted for it"; :155 says "the record
holds the config its siblings still read"; `uopNum` IS read at free (:118). The
per-field reader audit was never completed, so which of the 7 shape fields are truly
unread is unknown. (Store-gate half of this entry is SELF-DECIDE per C-E33.)

**Decision:** Per shape field: delete from the record, or keep as (redundant) record?

**Options:** (a) Delete fields with no reader. Cost: must complete the audit first —
a missed reader is a functional bug. (b) Keep all as documented redundancy. Cost: no
audit risk; retains dead state the spec must justify.

**Recommendation:** (a), after the per-field reader audit; fields read by siblings
(:155) or at free (:118, `uopNum`) stay.

### 22. C-F05 | BLOCKER — `vstart` boundary: raise vs vacuous

**Background:** Block :384 asserts `vstart ≤ vl` (violation = hard raise); TB :72
requires `vstart > vl` to trip that raise; but TB :166–:167 and MB :94 say `vstart ≥
vl` (vl = 0, fully masked) is legal RVV completing vacuously. The boundary differs by
the equality case (`vstart == vl`).

**Decision:** Is `vstart > vl` a hard raise, a vacuous completion, or split at
equality?

**Options:** (a) Raise iff `vstart > vl`; vacuous completion iff `vstart == vl` (or
vl == 0 / fully masked). Cost: requires narrowing TB :166's "`vstart ≥ vl`", but
matches RVV (`vstart == vl` = zero elements, legal, e.g. post-fault resume) while
keeping the raise as an impossibility tripwire. (b) All `vstart ≥ vl` complete
vacuously; strike Block :384 #4. Cost: simplest; loses the impossible-state tripwire.
(c) Raise on `vstart > vl` AND on `vstart == vl` with vl > 0 unmasked. Cost: most
precise; most text.

**Recommendation:** (a).

### 23. C-F06 | BLOCKER — `dst_initialised` consumer

**Background:** Ruled G-3 wired the MB→VLQ `dst_initialised_set` port (first-arrival
set; port shape simplified to `(tid, lq_idx)`); VLQ :68 records the flag and its
policy write; Parent :89 (W22) routes it. But no rule in VLQ/Parent/MB reads the
flag — the port carries a write-only signal.

**Decision:** Name the consumer rule (what reads `dst_initialised`, to what effect),
or delete the flag (revisiting ruled G-3)?

**Options:** (a) Name the consumer + effect. Cost: preserves the ruled G-3 wire; the
architect must state the consumer semantics. (b) Delete the flag and the port. Cost:
removes dead state; re-opens G-3 (ruled and applied).

**Recommendation:** (a) — G-3's wiring ruling stands, so the flag has an intended
consumer; do not delete without revisiting G-3.

### 24. C-F13 | MAJOR — `nsLsElem`/`flowNum` single home

**Background:** Block :381 defines `nsLsElem`/`flowNum` "per the VectorLSQ spec §2
formula"; VectorLSQ :82 defines the flow count as "the §3.5(a) #1 formula"; per-mode
values are restated in both (VecLSQ :87–:90 and Block :381). Circular canonical home
— the one place the single-source discipline fails outright.

**Decision:** Single home: VectorLSQ §2 or Block §3.5(a) #1?

**Options:** (a) VectorLSQ §2. Cost: minimal — the per-mode table (:87–:90) already
lives there and Block :381 already defers to it; only VecLSQ :82's back-pointer
needs fixing. (b) Block §3.5(a) #1. Cost: homes the formula with its execution rule;
requires moving the per-mode table.

**Recommendation:** (a) — follows the existing deferral direction.

### 25. C-C09 | MAJOR — orphan ports (`force_virt`, `dcache_va_probe_resp`, `l1_data`)

**Background:** `force_virt` is a true orphan on the LSQ side (StoreUnit :68, LoadUnit
:72 lack it; default only at DTLBProbeCL :42). `dcache_va_probe_resp` has no
sub-block consumer, but Block :308 declares it as an LSQ in-port. `l1_data` has no
consumer read, but Parent :67 lists it in the tuple.

**Decision:** For each port — wire a consumer, mark reserved/future, or delete?

**Options:** (a) Wire consumers — real mechanism work, only if needed. (b) Mark
reserved/future at the declaration sites — honest, no mechanism. (c) Delete (at
least `force_virt`) — cleanest if truly dead.

**Recommendation:** (b) for all three; flag `force_virt` as a delete candidate if the
architect confirms no future use (Block :308's in-port declaration suggests
`dcache_va_probe_resp` is intended, not dead).

### 26. C-C10 | MAJOR — five undefined carriers

**Background:** RAW :113 uses `¬flushed[i]` (no `flushed` field in RAW §2, no
writer); RAR :89 uses `¬same-cycle-cancel` (defined nowhere); RAR :43's
`alloc_and_query` payload includes `data_valid` "from LoadUnit s2" but LoadUnit never
states how s2 computes it; RAR :56 Nacks (→`C_RAR`) when `free_count <
2×LoadPorts` while RAR :92 Nacks only when `¬free_list.can_allocate` — they disagree
at `free_count = 2·LoadPorts−1`; LRQ :167 uses `lq_free_edge(lq_idx)` (VLQ :213
references it; 0 hits in Parent) with no port-table or Parent mesh row.

**Decision:** Define-or-remove for each of `flushed[i]`, `same-cycle-cancel`, the
`data_valid` producer, the Nack-owner conflict, `lq_free_edge`.

**Options:** (i) `flushed[i]`: add a RAW §2 bit (set on squash-mark, cleared on
realloc — distinct from transient `revoking_this_cycle`); or drop the conjunct.
(ii) `same-cycle-cancel`: define (e.g., squash racing alloc cancels the enqueue); or
drop. (iii) `data_valid`: state s2's computation (e.g., AND of registered RAR/RAW/PSQ
response-valids); or drop from payload. (iv) Nack owners: document :56 as a
conservative `rar_full` watermark (backpressure) vs :92 as the exact allocator
check; or unify on one predicate. (v) `lq_free_edge`: add the port-table row +
Parent mesh row; or remove the LRQ :167 / VLQ :213 uses.

**Recommendation:** define all five rather than remove (the uses are live): (i)
flushed bit as above; (ii) define same-cycle-cancel; (iii) `data_valid` :=
registered response-valid AND; (iv) document :56 as watermark vs :92 exact; (v) add
the `lq_free_edge` row.

### 27. C-C11 | MAJOR — W4/W4b arbiter (part (c); (a)/(b) SELF-DECIDE)

**Background:** Parent W4 (:65) and W4b (:87) fire the same 1-call/cycle RAW port
from two rows; :87 says "single shared call taken by three producers … the
one-call bound is a capacity statement" — no arbiter/priority named. RAW §3.3 :133's
"merged call of up to `P0Slots` contributors" is the P0 query merge, not a W4/W4b
arbiter; "loser silently drops" is not established.

**Decision:** How are same-cycle W4/W4b collisions on the shared RAW call resolved?

**Options:** (a) Name an explicit arbiter/priority between W4 and W4b. (b) State
RAW's P0 merge absorbs the collision (both rows' contributors merge into the one
call) — requires verifying W4/W4b contributors are in the P0 merge set. (c) Prove
W4/W4b can never fire same-cycle (mutual exclusion by construction).

**Recommendation:** verify (b) first; if the P0 merge set covers both rows, state it
— otherwise (a) with a fixed priority.

### 28. C-C12 | MAJOR — StoreUnit gaps (parts (2)/(4); (1)/(3) SELF-DECIDE)

**Background:** (2) StoreUnit :158's scalar accept calls `write_data(tid, entry_id,
…)` with no stated source for `entry_id`; :180–:181 says the loop reads the element
set the entry already holds — "not a uop-level map and not via any VSQ link-head
indirection" — and no §2 field stores an `entry_id` resolver. (4) StoreUnit :120: "a
**full** table returns **no** id and the pass takes the RETRY arm stated below" — no
RETRY-arm text exists anywhere else in StoreUnit, and no §2 retry/hold field.

**Decision:** (2) What resolves `entry_id` at STD accept; (4) what the TLB-table-full
RETRY arm does (hold? NACK? retry condition/bound) and what state backs it.

**Options:** (2): (a) add a §2 `entry_id` resolver — but :180–:181 explicitly
disclaims both candidate mechanisms, so this needs fresh design; (b) carry
`entry_id` on the STD accept payload. (4): (a) hold-and-retry with a bounded counter
+ §2 hold field; (b) NACK to dispatch for re-issue; (c) drop-and-retry via the
existing miss/replay path.

**Recommendation:** (2)→(b) carry `entry_id` on the STD payload (avoids contradicting
:180–:181's disclaimers); (4)→(a) hold-and-retry with explicit bound — least
invasive, matches "the pass takes the RETRY arm" phrasing (the pass itself retries
rather than being NACKed out).

### 29. C-C14 | MAJOR — s2 fan-in unspecified

**Background:** LoadUnit §3.1a #3 names the per-cycle union assembler for
`generation_alloc` (LOD-7), but §3.3 #2's per-pass query bundle (RAR
`alloc_and_query`, RAW register, PSQ `forward_query` — one call each per I5) has no
per-cycle assembler across the LoadPorts instances' s2 queries.

**Decision:** s2 query port topology — per-instance interfaces, or a shared port with
a per-cycle assembler/arbiter?

**Options:** (a) Per-instance s2 query interfaces (each LoadPort instance queries
independently; no union assembler) — multiplies interface rows by LoadPorts, no
arbitration; consistent with the already-ruled F6-4 multi-interface precedent (one
port per STA lane). (b) Shared query ports with a LoadUnit per-cycle
assembler/arbiter — fewer ports, needs priority and collision rules.

**Recommendation:** (a) — matches the per-pass "one call each (I5)" framing and the
F6-4 pattern; state explicitly that s2 queries are per-instance.

### 30. C-C15 | MAJOR — generation gate omits `sq_empty`/`mdp_wakeup`

**Background:** LoadUnit §3.3's ordering gate (C_SO `rob_head`, C_ST
`drain_frontier`, C_MA `st_addr_ready` frontier) omits the `sq_empty`/`mdp_wakeup`
disjuncts in LRQ §3.2's wake table (C_FF wake: `is_not_before(data_ready_frontier,
block_ref) ∨ sq_empty`; C_MA has an `mdp_wakeup` event input). The two are different
gates — generation-time vs LRQ replay-wake for resident waiters — and no evidence
shows a pass wrongly admitted or held.

**Decision:** Does the LoadUnit generation gate need the `sq_empty` / `mdp_wakeup`
disjuncts?

**Options:** (a) Add the disjuncts to the generation gate. (b) State the generation
gate intentionally excludes them (different gate, different population: candidates
vs resident waiters).

**Recommendation:** (b) — adding wake-table disjuncts to a generation gate is a
category error; record the one-sentence rationale at LoadUnit §3.3.

### 31. C-C16 | MAJOR — row 3 can revoke a not-yet-allocated RAR registration

**Background:** LoadUnit §3.4 row 3 ("Replay … revoke this pass's RAR/RAW
registrations") evaluates before row 5b ("data available but the RAR response slot is
not yet valid … Hold … until the slot is valid"). RAR §1.1's `revoke(tid, entry_ids
≤ LoadPorts)` takes entry_ids from the query response, and `alloc_id: RarIdxW or
None` with staged queries answering a cycle later — so at row 3 the `alloc_id` may
not exist yet.

**Decision:** How is a replay-raced, not-yet-allocated RAR registration revoked?

**Options:** (a) Order row 3's revoke after the response is valid (gate row 3 on
response-valid / evaluate after 5b resolves) — delays the replay path by the query
latency, no new state. (b) Define revoke-of-unknown-id as no-op plus a
pending-revoke flag firing when the `alloc_id` lands — more state, no replay delay.
(A bare "no-op" without the flag leaks the registration — not a valid option alone.)

**Recommendation:** (a) — simplest and leak-free.

### 32. C-C21 | MAJOR — `amo_op` has no carrier

**Background:** StoreUnit :104's `amo_rec` row says STD accept writes `{rs2, amo_op,
size, old, fired}`, but `execute_store_addr` (:55) carries no `amo_op`
(flags{is_sc, is_atomic, is_release, is_cbo, cbo_class, barrier}) and
`execute_store_data` (:57) carries only unnamed `data`; `amo_old_value` (:59) is
`(sq_phys_idx, data, size)`. `size` is carried; `rs2` is only the unnamed `data`;
`amo_op` has no carrier — AMO computation is underspecified.

**Decision:** Which input carries `amo_op` (and name `rs2`)?

**Options:** (a) Extend `execute_store_addr`'s flags with `amo_op`, latched STA→STD
accept — establishes the op with the uop's identity, needs a latch. (b) Add
`amo_op` to the `execute_store_data` payload and name `data`→`rs2` — single-point
change at STD accept, widens the STD payload.

**Recommendation:** (b) — everything the `amo_rec` write needs arrives together at
STD accept; no new latch.

### 33. C-D04 | MAJOR — combined generation bound (16+3=19 > 16)

**Background:** Three generation bounds coexist — LRQ :111 (`alloc_width =
MaxFlowNum`, whole set allocated atomically), Block :646 (multi-generator case k ≤
LoadPorts "never trips the hard raise on a legal stream"), RAW :111
(`FlowIssueRate=1`). Worst case 16 (vector) + 3 (scalar s0) = 19 > 16 defeats
"k>MaxFlowNum unreachable." Whether vector+scalar generation can coincide in one
cycle is unsettled; :646 asserts without a combined-bound proof.

**Decision:** What bounds the combined per-cycle generation, and is vector+scalar
same-cycle generation reachable?

**Options:** (a) Prove the combined bound from the dispatch model. (b) State an
explicit reachability assumption (e.g., vector and scalar generation never coincide;
or scalar s0 serializes after vector) at Block :646 with its scope. (c) Add a
combined hard raise / raise the bound to cover 19.

**Recommendation:** (b) — the proof (a) needs dispatch-model analysis outside the
LSQv2 set; record the assumption explicitly so it is auditable, and revisit if the
dispatch model changes.

### 34. C-D10 | MAJOR — ORB occupancy not metered by credits

**Background:** PSQ :103 `ORBSize` = 16 parity; :223 ORB data-only entries never
reach the pop cursor, contributing no pop-credit (§14 G-9); :102 `free_credits` =
PSQSize+ORBSize = 80. Sixteen pre-STA vector stores reserving `nsLsElem`=2 fill all
16 ORB slots while `free_credits` still reads 48 — credits do not meter ORB occupancy
and no ORB-full rule exists.

**Decision:** What backpressures ORB data-only allocation when the ORB is full?

**Options:** (a) Add an explicit ORB occupancy counter + ORB-full rule at data-only
allocation (hold/NACK when full) — new state, direct. (b) Charge pop-credits for
data-only entries — overturns landed §14 G-9. (c) Dispatch-side cap on in-flight
pre-STA vector stores — pushes LSQ internals into dispatch.

**Recommendation:** (a) — (b) contradicts a landed ruling; (c) leaks implementation
detail across the boundary.

### 35. C-D11 | MAJOR — 1/cycle shared `do_allocate` vs 3/cycle PSQ demand

**Background:** LQSupport :32: shared FreeList `do_allocate` is 1/cycle with `count
≤ alloc_width`; :169: one `do_allocate(1)` per `write_addr` call; :26: PSQ STA-time
per-cflow allocation. Parent W4 bounds ≤ `storeAddrPorts` + `VStoreAddrPorts` = 3
`write_addr` calls/cycle (Block :226 `storeAddrPorts`=2). PSQ needs up to 3
allocations in one cycle from a 1/cycle primitive.

**Decision:** Per-call serialized allocation or batched allocation?

**Options:** (a) One batched `do_allocate(count)` per cycle using the :32 `count ≤
alloc_width` escape; align :169. (b) Keep one-`do_allocate(1)`-per-`write_addr` and
serialize the 3 allocations across cycles — changes STA timing ("1 cycle to first
`write_addr`" claims). (c) Split FreeLists per port — more state, fragmentation
risk.

**Recommendation:** (a) — uses the already-stated :32 escape; minimal timing impact.

### 36. C-G01 | MAJOR — `write_addr` port dedication vs sharing

**Background:** Ruled F6-4 made `write_addr` multi-interface: one port per STA lane,
≤1 call/port/cycle, "2 scalar + 1 vector at parity" (Block :306, PSQ :242). Nothing
states how the port set is budgeted when the two producers (StoreUnit scalar,
VectorLSQ vector) collide — dedicated ports vs a shared pool with arbitration.

**Decision:** Are M6 ports producer-dedicated, or shared with a named arbiter?

**Options:** (a) Producer-dedicated (2 scalar → StoreUnit, 1 vector → VectorLSQ), no
cross-producer arbitration. Cost: matches F6-4's provisioning language; wastes a
port when one producer idles. (b) Shared pool with named arbiter + priority. Cost:
better utilization; needs arbiter, priority, and starvation rule specified.

**Recommendation:** (a) — F6-4's "2 scalar + 1 vector at parity" reads as dedicated
provisioning; state the dedication explicitly.

### 37. C-G03 | MAJOR — `ic_free_lrq_entries`: internal, routed, or dropped

**Background:** LRQ :88–:89 define `ic_free_lrq_entries` (typed "out", CalleeIfcCL)
as "the LRQ's echo of `ic_squash` … the LRQ frees its entries for exactly the same
squash, in the same cycle"; :118 says it "delivers the `lq_free_edge(lq_idx)`
condition". No other spec names the edge or a consumer — unclear whether it is
LRQ-internal broadcast or a routed edge.

**Decision:** Is `ic_free_lrq_entries` LRQ-internal, a parent-routed edge with a
named consumer, or should the echo framing be dropped?

**Options:** (a) LRQ-internal broadcast derived from `ic_squash` (retype from "out",
restate as internal). Cost: removes a phantom port; matches "the LRQ's echo"
wording. (b) Parent-routed edge — name the consumer. Cost: keeps the port; requires
identifying a consumer that doesn't exist today. (c) Drop the echo framing — state
:118's `lq_free_edge` directly on `ic_squash`. Cost: simplest text; loses the
same-cycle echo semantics if anything depended on them.

**Recommendation:** (a).

### 38. C-G05 | MAJOR — P0-full behavior

**Background:** RAW :85 sizes `p0[]` as "`P0Slots ≥ LoadPorts`" (the 3-load scalar
side); P0 takes 1/cycle per `defer_query` fire with no full-case rule; claimed peak
is 11/cycle (3 scalar LoadPorts + 8 vector `uopNum_max`). No stated behavior when P0
is full.

**Decision:** P0-full behavior: backpressure, drop, or bounded-by-construction?

**Options:** (a) Backpressure — `defer_query` stalls when P0 is full. Cost: always
correct; adds a stall path to size. (b) Drop rule — specify which entry drops. Cost:
dropping a deferred RAW check is architecturally suspect (lost check). (c) Bounded
by construction — prove P0 can't fill. Cost: no mechanism change, but the proof is
owed and must cover the 11/cycle peak against `P0Slots ≥ LoadPorts` sizing.

**Recommendation:** (a) — preserves correctness without a proof burden; (c) only if
the peak-vs-sizing proof is produced.

### 39. C-G13 (tie-break half) | MAJOR — `pbmt_map` tie-break rule

**Background:** TB §§1–4 claim sole-producer status for the injector/PMA/stub/
responder, but the `pbmt_map` tie-break rule for overlapping regions is not stated
anywhere. (Reciprocal-producer lines are SELF-DECIDE.)

**Decision:** What is the `pbmt_map` tie-break rule?

**Options:** (a) First match in program order wins. Cost: simplest hardware;
order-dependent — the map's program order becomes normative. (b) Most-specific region
wins. Cost: order-independent; "specificity" must be defined. (c) Lowest matching
index wins. Cost: deterministic; arbitrary relative to intent.

**Recommendation:** (a), tentative — confirm against the PMA model's expectations
before landing.

### 40. C-G18 | MAJOR — LSQ insert payload: Block :311 vs Parent :126

**Background:** Block :311 carries the LSQ insert payload as a spec row; Parent :126
carries it as a note; the set never states whether the two describe the identical
payload.

**Decision:** Identical (single-home cite) or different (rule the normative one)?

**Options:** (a) Identical → state identity, cite the row from the note. Cost: none,
once verified. (b) Different → rule which payload is normative and fix the other.
Cost: one of the two texts changes.

**Recommendation:** (a), pending field-by-field verification — both purport to
describe the same LSQ insert; any difference found escalates to (b).

### 41. C-G19 | MAJOR — pending-slot index space owner

**Background:** LoadUnit §3.3 #2 uses pending-slot indices, but no spec text states
which structure owns the pending-slot index space (allocates/retires the indices).

**Decision:** Which structure owns the pending-slot index space?

**Options:** (a) LoadUnit — the §3.3 #2 user owns allocation. Cost: simplest; must
verify no other structure mints these indices. (b) Another structure (e.g., LRQ) or a
dedicated allocator owns them; LoadUnit merely uses. Cost: matches if the slots
actually live elsewhere.

**Recommendation:** (a), pending verification that LoadUnit is the only minter;
state the owner explicitly either way.

### 42. C-A08 | MAJOR — same-cycle set-vs-unset priority

**Background:** Scoreboard `getReg` computes `(state_regScoreBoard[idx] |
sq_bypass) & ~unset_bypass` — unset masks set (unset wins); `up_commit` checks
`sq_hit` first (priority 1), `unset_hit` second (set wins). Same (sq, unset) pair,
opposite priority orders.

**Decision:** Choose one priority order for same-cycle set-vs-unset.

**Options:** (a) Unset-wins everywhere (align `up_commit` to `getReg`) — a same-cycle
clear/invalidate dominates a set, preventing a stale set from resurrecting readiness.
(b) Set-wins everywhere (align `getReg` to `up_commit`) — risks stale-ready if the
unset was a kill.

**Recommendation:** (a), but the architect must confirm what `unset_bypass`
semantically is (squash kill vs weaker signal), since that determines the correct
order.

### 43. C-A11 | MAJOR — same-cycle issue+squash: contract vs escape

**Background:** FUPool §4.6 describes the allocate+squash race — squash matches the
NEW FU (reads-old-values), so the new FU runs to completion — yet the same section
states the design contract "the IQ MUST NOT issue and squash [in the] same cycle,"
forbidding the case the escape handles.

**Decision:** Which is normative — the IQ contract (race never happens) or the §4.6
escape (race tolerated with defined behavior)?

**Options:** (a) Keep the contract; restate the escape as defensive/assert-unreachable
— relies on the IQ guarantee. (b) Keep the escape as specified behavior; weaken the
contract to "should" — requires defining completion ownership when the slot was
reallocated (duplicate-completion hazard).

**Recommendation:** (a) — the contract is the stated design contract; (b) would
require new duplicate-completion machinery.

### 44. C-A13 | MAJOR — seqnum ban scope

**Background:** Block :327/:674 ban seqnum as anything but frozen-signature
pass-through ("never a functional match key"), while IQ :24 declares "Seqnum is the
identifier," WB :386 keys its CAM by seqnum, and WB :699 / RO :473/:488 filter on
seqnum comparisons.

**Decision:** Scope the ban to frozen-port signatures (internal functional match keys
stay legal) or lift it where keys are real.

**Options:** (a) Scope the ban — it governs frozen port signatures only; WB/IQ/RO
internal seqnum keys stand. (b) Lift/replace the ban with enumerated exceptions at
every live key use.

**Recommendation:** (a) — the ban's own context (:327/:674) is the frozen-signature
discussion; smaller, self-consistent change.

### 45. C-A14 | MAJOR — per-cflow `expected_data` producer

**Background:** LoadUnit §3.8 uses per-cflow `expected_data` ("all emitted cflows'
`expected_data` … are set"; "`predicted_fill` = max over the emitted cflows of
`expected_data`"), but the identifier occurs only at :201, :231, :284 — all uses, no
producer or formula — while the ruled shift-register push needs `predicted_fill` at
generation-complete.

**Decision:** State the producer and exact formula for per-cflow `expected_data`.

**Options:** (a) LoadUnit generation logic computes it per emitted cflow at
generation-complete from coalesce-cursor state. (b) MergeBuffer computes it from uop
config — but MB holds per-uop completion state, not generation state, and the push
is LoadUnit's.

**Recommendation:** (a), consistent with the ruled generation-complete trigger
(2026-10-17) and LoadUnit ownership of the shift register; architect confirms the
exact per-cflow formula (no invented formula here).

### 46. C-A15 | MAJOR — scalar double early-complete

**Background:** LoadUnit §3.8 scalar path pushes the shift register at issue (L1
stage) and again at T_tlb (L2 stage, entered after an L1 NACK); each pop fires
`fu_early_complete` WITHOUT gating on hit outcome — one cflow can yield two early
completes but only one `fu_real_complete`, while the vector path is capped at one
early per uop.

**Decision:** Gate the second (L2-stage) pop, or declare duplicate early benign with
a consumer dedup rule.

**Options:** (a) Gate the L2 pop on ¬early_fired for the cflow, using the ruled
persistent scalar early-fired record in LoadUnit (2026-10-17). (b) Declare duplicate
early benign — requires stating a consumer dedup rule (e.g., Scoreboard `setReg`
idempotence) that no spec text currently states.

**Recommendation:** (a) — reuses an already-ruled structure and restores the
one-early-per-cflow invariant the vector path already has.

### 47. C-A18 | MAJOR — IQ shadow-scoreboard combination rule

**Background:** O3 §2.2 gives two readiness sources — the shadow scoreboard ("only
catches the Rename→IQ-insert race window") and Rename's `readySrcIdx[]` — restated
in §2.7, with no combination formula.

**Decision:** State the combination rule.

**Options:** (a) Boolean OR — ready if either source says ready. (b) Temporal
partition — shadow authoritative inside the race window, `readySrcIdx[]` outside it.

**Recommendation:** (b) — matches the stated purpose ("only catches the race
window"); a plain OR lets a stale `readySrcIdx[]` mask the window the shadow exists
to cover. Architect confirms the window-boundary definition.

### 48. C-A19 | MAJOR — `MaxSrcRegs` vs 5 vector operands

**Background:** RO :93–94 lists 5 vector operands (`base_vaddr, stride,
idx_operand, vma_mask, old_vd`), but :782 states `MaxSrcRegs` as "compile-time
(3–4, ISA-dependent)" and :50–54 size the read arrays `[MaxWidth × MaxSrcRegs]` — 5
operands don't fit.

**Decision:** Raise `MaxSrcRegs` to cover the vector operand set, or split vector
reads out of the `MaxSrcRegs`-sized arrays.

**Options:** (a) Raise `MaxSrcRegs` to 5 — evidence-grounded (exactly 5 named
operands). (b) Split vector reads into separately-sized arrays — larger structural
change, no stated motivation.

**Recommendation:** (a).

### 49. C-A20 | MINOR — NoNeedFU gate order + §3.5 gap

**Background:** RO :522/:362 place the NoNeedFU check FIRST (before fault/predicate
gates); :604 (§5.1) places it LAST ("§3.2 pre-exec fault → §3.3 predicate → §3.7
NoNeedFU"); the §3.5 LSQ-handoff code (:393–458) has no NoNeedFU check despite :522's
claim.

**Decision:** Fix the normative gate order and resolve the §3.5 gap (add the check or
correct :522).

**Options:** (a) §5.1 order (NoNeedFU last) + add the missing §3.5 check —
fault/predicate are correctness gates that must run before the optimization
short-circuit. (b) :522 order (NoNeedFU first) + add the §3.5 check first — risks
skipping fault/predicate on no-need-FU uops (faults must still trap).

**Recommendation:** (a).

### 50. C-A21 | MINOR — `wbCycle`: advance-on-accept vs reset-each-cycle

**Background:** WB :326 says `wbCycle` "advances on completion accept" while :329
says it "resets at the start of each cycle's @update_ff block" — incoherent for a
persistent write pointer.

**Decision:** Per-cycle phase counter (reset each cycle) or persistent write pointer
(advance on accept)?

**Options:** (a) Advance-on-accept — delete the reset. (b) Reset-each-cycle — delete
advance-on-accept.

**Recommendation:** (a), subject to verifying `wbCycle`'s consumers expect a
persistent pointer; if any consumer relies on the reset, that consumer's expectation
decides.

### 51. C-B13 | MINOR — `bc_done_seqnum` vs `bc_rename_commit_seqnum`

**Background:** Commit :123 `bc_done_seqnum` "latest retired OR squashed" vs :134
`bc_rename_commit_seqnum` "last committed", both broadcast per :311 — two wires
carrying near-identical quantities with no stated distinction.

**Decision:** State the distinction or merge into one wire.

**Options:** (a) Keep both; document the as-described distinction
(squashed-inclusive vs committed-only). (b) Merge to one wire — requires
re-verifying all consumers.

**Recommendation:** (a) — non-destructive; merging is the design change and needs
consumer-by-consumer sign-off.

### 52. C-I16 | MAJOR — plan-set authority rung

**Background:** No document rung assigns authority over the plan set; plans are
described in multiple documents and nothing says which one is normative.

**Decision:** Name the single document authoritative for the plan set.

**Options:** (a) Parent (`LSQv2_LSQParentCL_SubBlock_Spec`) authoritative, others
cite — pro: LSQParent owns the plan mechanism; con: if plans are a Block-level
contract, authority sits one level too low. (b) Block authoritative — pro:
top-level contract home; con: Block is frozen-ports/API surface, plans may be
sub-block detail. (c) ADR §20 authoritative — pro: ADR holds the rulings that define
the plan; con: ADR is a decision record, not the mechanism home.

**Recommendation:** (a) Parent as authority, Block/ADR cite it — consistent with
Parent being the LSQ integration home; record the ruling in ADR §20.

### 53. C-J01 | MAJOR — Commit thread selection

**Background:** Commit §1.1/§3 state no rule for which thread commits when multiple
threads are ready.

**Decision:** The thread-selection rule.

**Options:** (a) Fixed priority — cheapest hardware arbiter; starvation risk. (b)
Round-robin — fairness; more arbiter state. (c) Oldest-ready — matches OoO intuition;
needs age tracking. (d) Implementation-defined/out of scope.

**Recommendation:** the architect must pick; lean (b) round-robin as the
fairness-safe default, but (a) is legitimate if the model is single-threaded in
practice. Either way it must be stated, not left silent.

### 54. C-J04 | MAJOR — Commit interrupt guard vs commit window

**Background:** Commit §3 states an interrupt guard but says nothing about its
interaction with the commit window.

**Decision:** The ordering semantics — is the guard checked before the window forms,
does it preempt a formed window, or do interrupts only land at window boundaries?

**Options:** (a) Guard gates window formation (no window while interrupt pending) —
simple; can stall commit on a pending interrupt. (b) Guard preempts within a window,
in-flight commits drain first — precise interrupt semantics; partial-window state to
handle. (c) Interrupts taken only at window boundaries — cleanest invariant;
worst-case interrupt latency grows by a window.

**Recommendation:** (c) — state that interrupts are taken only at commit-window
boundaries with no partial windows; simplest consistent rule.

### 55. C-J05 | MAJOR — G-49 has no operative step

**Background:** ADR §20 records the G-49 ruling, but no Commit/IEW spec step
implements or cites it.

**Decision:** Add an operative spec step in Commit/IEW, or record G-49 as
recording-only.

**Options:** (a) Add the operative step — pro: ruling is actually implemented and
testable; con: adds normative surface if G-49 was only an observation. (b) Mark
recording-only in ADR §20 — pro: closes the item cheaply; con: a real behavioral
ruling stays unimplemented.

**Recommendation:** read G-49's text: if it states a mechanism, do (a); if it is an
observation/classification, do (b). Cannot be decided without G-49's content.

### 56. C-J08 | MAJOR — Dispatch bundle atomicity

**Background:** Dispatch §1.1/§3 never state whether dispatch of a bundle is atomic
(all-or-none) or partial.

**Decision:** The bundle atomicity rule.

**Options:** (a) Atomic dispatch — simple rename/IQ invariants; wasted dispatch slots
on fragmentation. (b) Partial dispatch allowed with stated rules (fill what fits,
remainder next cycle) — hardware-realistic, better slot utilization; backpressure
accounting must handle partial bundles. (c) Implementation-defined.

**Recommendation:** (b) partial dispatch with explicit rules — the realistic O3
default — but the architect must confirm; if the model assumes atomicity anywhere,
(a).

### 57. C-J09 | MAJOR — Dispatch NOP rule

**Background:** Dispatch §1.1/§3 state no rule for whether NOPs consume dispatch
slots.

**Decision:** NOP dispatch treatment.

**Options:** (a) NOPs consume slots like any instruction — simplest, no
special-casing; slot waste. (b) NOPs eliminated at rename (zero dispatch slots) —
saves slots; needs a rename-stage elimination mechanism the spec does not describe.
(c) NOPs dispatched but bypass downstream.

**Recommendation:** (a) — the spec describes no NOP-elimination mechanism, so adding
one via (b) would be new design; state (a) explicitly.

### 58. C-J11 | MAJOR — Dispatch entry-pulse skid

**Background:** Dispatch §3 states entry-pulse timing with no skid guard; a
one-cycle skid is possible.

**Decision:** Add a skid guard, or rule the skid benign with rationale.

**Options:** (a) Guard the pulse (qualify by ready) — timing-safe by construction;
extra gating. (b) Rule benign (pulse is edge-detected/idempotent) — no change; only
valid if idempotency actually holds. (c) Assert no-skid as an invariant with an
assert.

**Recommendation:** (b) if the pulse is idempotent — verify that first; otherwise
(a). Needs the timing fact checked before choosing.

### 59. C-J13 | MAJOR — SC two deciders

**Background:** Commit text and StoreSet text both claim the store-conditional
success decision.

**Decision:** Name the single decider.

**Options:** (a) Commit decides — Commit owns architectural state/retirement; needs
reservation state routed to it. (b) StoreSet decides — StoreSet already tracks
address/reservation state; splits SC handling from the retire path. (c) Split:
StoreSet evaluates, Commit records — matches information locality; two homes for one
decision.

**Recommendation:** conditional — if StoreSet owns the reservation/link state, (b);
otherwise (a). The architect must confirm which unit owns that state; do not leave
both claiming it.

### 60. C-J14 | MAJOR — IEW monolithic vs ReadOperand split handoff

**Background:** IEW §1.1 states the handoff in monolithic form; ReadOperand §1.1
states it in split form; the two forms disagree.

**Decision:** The single canonical handoff form.

**Options:** (a) IEW monolithic canonical, ReadOperand cites it. (b) ReadOperand
split canonical, IEW cites it. (c) Reconcile as two views of one protocol, one
normative.

**Recommendation:** pick the form that matches the implementing hardware path as
normative and cite it from the other — the architect must rule which side implements
the handoff, since the forms currently disagree rather than merely restate.

### 61. C-J15 | MAJOR — WB §3.2 vector vs scalar guards

**Background:** WB §3.2 states vector guards; their interaction with the scalar
guards is unstated.

**Decision:** The scalar/vector guard interaction.

**Options:** (a) Vector guards subsume scalar (single check). (b) Both apply
conjunctively. (c) Disjoint domains (scalar guards for scalar uops, vector guards
for vector uops).

**Recommendation:** (c) — disjoint by uop class is the natural reading; state it
explicitly so a vector uop is never double-gated and a scalar uop never escapes its
guard.

### 62. C-K09 | MAJOR — v1 retention scope (covers C-K01–C-K08)

**Background:** v1 files (`MemDepUnit_Block_Spec.md`, `StoreSetCL_SubBlock_Spec.md`,
`SQStoreCL_SubBlock_Spec.md`, `LSQ_Block_Spec.md` — without `LSQv2_` prefix) are
marked "deleted" but still cited elsewhere; the "6 live refs" count was not
confirmed.

**Decision:** v1 retention scope — delete the files and remove/strike all live refs,
or retain them as explicitly non-normative history.

**Options:** (a) Delete v1 files, remove or strike every live ref — no dead
citations; loses the audit trail, breaks any external refs. (b) Retain as
non-normative history with tombstones, fix live refs to point at tombstones —
cheapest, preserves history, aligns with C-K01–C-K08 tombstones; files stay in the
tree. (c) Retain temporarily, delete after LSQv2 completion.

**Recommendation:** (b) — retain with tombstones; the tombstones for C-K01–C-K08
below are moot if (a) is chosen instead.

---

## SELF-DECIDE (entry → resolution)

### Pre-classified carries
- **M-57 → C-I03**: Amend ADR :338 G-44 `asserts:` AND body (iii): replace the
  superseded `¬isCacheable` gate with the ruled form — head-gated selection +
  `side_effect = bit2 ∨ bit1` at consumption (G-62). Operative LRQ text already
  correct. (Worker text matches.)
- **M-53 → C-E16**: Strike/correct only the zero-participation half of Block :578's
  sentence (`sta_done` never sets for zero-cflow uops per :709); leave the same
  bullet's correct non-zero-participation sentence untouched.
- **M-27** (no C-entry): Delete the LQCoreCL §3.13 parenthetical in LoadUnit §3.8
  :201; keep :7/:288 historical notes.
- **M-58 → C-I04**: Add Block §8 to the §20 G-52 Homes list (ADR :354 per
  pre-classification; worker cites :347 — confirm line at landing).
- **M-60 → C-D07**: Amend ADR :169 (§14 R4) BOTH the numeric bound (<VSQSize/2 →
  <VSQSize) AND the framing: strike the rejected "half-range discipline / span ≥
  half the ring" premise, adopt the §20 G-18 liveness-gate derivation.

### Theme A (C-A04, A07, A10, A12, A16, A17)
- **C-A04** → Delete the operative drive of twice-superseded `wb_wake_seqnum`:
  remove WB :411/:438–440 Phase-C drive and the :407 "STILL send `wb_wake_seqnum`
  to IQ" statement; mark IQ :140 §3.2 `wb_wake_seqnum` CalleeIfcCL row
  struck/superseded. (Single wake path decided under C-A02/C-A05.)
- **C-A07** → Update normative tables to the ADR 0033 callers: O3 :215, Scoreboard
  :20, PRF :308 — change `setReg` caller from "Writeback (IEW)" to FU/LSQ. Banners
  (e.g. Scoreboard :23) already declare the old label stale.
- **C-A10** → Apply the :274 correction to :84 and :328: remove divide-by-zero from
  the `fault_type`/`completionFaultDetect` operand-dependent-fault examples (RISC-V
  divide-by-zero is non-trapping per :274).
- **C-A12** → Align all wakeup→operand-read latency statements to ruled WAKE_LEAD
  = ISS_LAT + 1 = 3 (IQ_WAKE_SELECT_CYCLES merge 2026-10-16; G-61 :367; WB :776 /
  IQ :1012). Correct IEW :341's "2 cycles = ISS_LAT" table and the WB §4.2 vs §4.4
  N+D+L+1/N+D+L+2 inconsistency.
- **C-A16** → Add the explicit pop-cycle↔s3 link: the NACK-firing pop is defined to
  occur at the miss's s3 cycle (= E + ISS_LAT for an early fired at E, per :202), so
  the :202 timing is derived, not merely asserted.
- **C-A17** → State ReadOperand's bypass source as `bypass_query` (PRF §6.4), per
  the C-A01 resolution. Residual: `commit_loads`/`commit_stores` still lack an
  identified producer in Commit (only a non_spec_release mention at :343) — needs a
  producer-identification follow-up, not a design ruling.

### Theme B (C-B04, B06, B07, B08, B09, B10, B11, B14; C-B02 no action)
- **C-B02** → No action — refuted as a live defect (pointer to §8 R-14).
- **C-B04** → Add a collision note at Block :305 and VLQ :39: the two
  `boundary_pos` names denote different quantities (frozen `ic_squash` vestigial
  third arg, default None, vs VLQ `cancel_after`'s live range bound carrying the
  boundary slot's `lq_snap`). Do not rename the frozen-port arg (W0).
- **C-B06** → Rewrite the two raw-≥ squash-membership copies to the wrap-aware
  predicate: MB :103 and StoreUnit :259 (test_redirect_key note) → `is_after`
  (Block §0's predicate row), matching StoreSetCL :124/:191.
- **C-B07** → Strike Block :845's "squash is uop-granular" sentence; state the
  reconciliation in one place (§6.6 or §9): per-uop entry marking within an
  instruction-granular ROB-slot boundary (ADR §20 G-38). Mechanism already
  adjudicated consistent; text-only fix.
- **C-B08** → Correct Block :588's tail: RAR/RAW/LRQ free by the boundary slot's
  emitted `lq_snap` frontier (LRQ :45), not by "boundary-instruction range
  membership on `rob_idx`" — the `rob_idx` form is already struck at Parent :157.
- **C-B09** → State that with `include_inst=1` the squash walk invalidates entries
  at-or-after `squashed_sq_idx` synchronously — the boundary store's own
  storeList/LFST entries included — so nothing waits on the async `free_store`
  (Parent row 8b); qualify the StoreSet :124 walk predicate with `include_inst`
  (≥ when include=1). Forced by StoreSet's "nothing waits on a physical free"
  invariant.
- **C-B10** → Re-point citations from deprecated IEWControl to live IEW wherever
  other specs cite IEWControl as a producer/consumer home (live producer is IEW
  §2.5); do not implement from the deprecated file.
- **C-B11** → Keep only the verified LSQ-internal StoreSet training path (Parent
  W7 :69 `violation(store_vsq_id, load_pc)` → StoreSetCL; Parent §3.5 :204 trains
  per presented payload); do not assert the unlocated IEWControl→IQ forward path
  — strike or flag it as unlocated.
- **C-B14** → Rename `rob_squash_walk_start_seqnum` (ROB :51) to
  `rob_squash_walk_start_rob_idx`, per the set's ROB-slot boundary convention
  (G-38; `boundary_rob_idx` throughout Theme B); apply consistently to all uses.

### Theme C (C-C03–C08, C-C11(a)(b), C-C12(1)(3), C-C13, C-C17, C-C18, C-C19, C-C20)
- **C-C03** → Add `memory_type` to the DTLBProbeCL port rows (:75/:76
  `dcache_va_probe_req/resp`) to match Block :314's E3 `VAProbeReq`/`VAProbePA`
  shape; consistent with landed G-62 (3-bit `memory_type` on the translation path).
- **C-C04** → Annotate the struck `L1_LAT`/`L2_LAT` tokens (LQCore :639–640,
  LoadUnit :314) in the tombstones as dead aliases of `L1_HIT_LAT`/`L2_HIT_LAT`
  (or leave with the tombstone rule stated).
- **C-C05** → At DTLBProbe §3.3 (:135–136) / §3.4 (:148), state the two
  `translate_resp` sends are phase-sequential — miss-arm send at request time,
  walk-completion send at walk-drain — so they cannot fire in the same cycle for
  the same request; no arbiter needed (the walk is initiated by the miss arm,
  hence strictly later).
- **C-C06** → Align LoadUnit :41/:135's outcome list with the delivery arm: miss is
  delivered via the DTLBProbe §3.1 miss path, not via `translate_result`.
- **C-C07** → State the fault arm's `memory_type` is pass-through (unclassified):
  `classify()` is invoked only on the hit path per §3.2 step 2, so the fault
  payload carries the field as-is.
- **C-C08** → Assign the 2 extra DTLB ports (vector STA, entry-driven
  re-translation) to probe groups at DTLBProbe :55–58, or state they share group
  ports; census stays 7.
- **C-C11(a)** → Tombstone-annotate the struck aggregation meaning at Parent :112
  — live meaning is the epoch level everywhere (:78 W16, :112-amended, Block :428).
- **C-C11(b)** → Restate `tlbi_sync_comp` via Block :318's "zero stale entries
  across LRQ/PSQ/ORB" condition, with a tombstone note on the struck counter
  mention — no live counter row exists.
- **C-C12(1)** → Declare the cross-child read of the published
  `state_tlb_walk_epoch[tid]` level in StoreUnit §1.3 (LoadUnit :92 already
  declares it).
- **C-C12(3)** → Reattribute `set_can_wb` firing to the VSQ retire walk per VSQ
  :137 (§3.2 #1b), striking StoreUnit :198's self-attribution.
- **C-C13** → Amend Parent W3 (:64): calls are combinational within the pass;
  responses are registered and consumed at s3 (per RAR :50, RAW :52, PSQ :57/:180)
  — state call timing and response timing separately.
- **C-C17** → State at LRQ §3.3 that head-gated selection covers first selection
  too, per already-ruled G-44 (2026-10-17: NC cflow candidate only when its
  instruction is ROB head); LoadUnit §3.3 #3's "issues immediately" then applies
  only to passes the LRQ has already released.
- **C-C18** → Add one disambiguation sentence at the `xlate_epoch` definition: the
  live meaning is the stored F1-B per-(`cflow`, `epoch`) re-fire dedup key (PSQ
  :289/:125); the consumption-gate operand use is struck (StoreUnit :141).
- **C-C19** → Set `addrValid` on the PSQ §3.9 retry-success path (`addrValid :=
  True` where :277 rewrites the address fields with the fresh result — the
  write_addr-equivalent); unblocks the :236 `eligible` and :213 `allValid` gates.
- **C-C20** → Add the `include` argument to StoreSet `squash`, honoring Parent :160
  row 8's ≥ arm per `ic_include_squash_inst` (:124's strict `>` becomes ≥ when
  include set); soften StoreSet §3.3 :114–115 "no reader" to "no operational
  reader" (invariant #1(b)'s read is definitional).

### Theme D (C-D01, D02, D03, D05, D07, D08, D09, D12, D13)
- **C-D01** → Align Block :190 (Scaled-down cell), Block :663 ("8 scaled"), PSQ
  :103 ("4 scaled") to the :259 / PSQ :394 per-tier form: `ORBSize = PSQSize/4`
  at parity and scaled, `= PSQSize/2` (8) at minimal per ADR §20 G-46; invent no
  new tier rule.
- **C-D02** → Keep PSQ :41 / Parent W1f (:60) ≤2 (already ruled: F6-6/F6-7
  2026-10-16 A + ADR §20 G-55 draw-rate width); change Block :717 (M2) and VSQ
  :292 to ≤2; change Block :618's bundle test — a `{MaxFlowNum,2,2,2}` bundle
  needing 4 pairs/cycle is not dispatchable in one cycle under the ruled bound, so
  the test must use a legal bundle (or multi-cycle dispatch).
- **C-D03** → Strike "ONLY" ("the ONLY liveness constraint on the ORB's size") at
  Block :254; :255's dispatch-bundle bound (G-27) strictly dominates.
- **C-D05** → Add a Block §2 home row for `RarP0Slots` carrying RAR :81's stated
  relation (`RarP0Slots ≥ LoadPorts`) per the §2:124 discipline; invent no numeric
  value — a numeric default, if wanted, is architect-owed.
- **C-D07** → (M-60, see pre-classified carries.)
- **C-D08** → Change VSQ :142/:317 and VectorLSQ :143 to `vstart =
  uop_idx·(VLEN/SEW) + elem` per already-ruled G-60 (SEW-unit; MB :22) — a
  correction, not a new ruling.
- **C-D09** → (i) Align VectorLSQ :79 with Block :171: drop the `min(…,8)` clamp
  form (or mark it as the legal-range statement, not a truncation) — reject, not
  clamp; (ii) fix Block :172 wording: the 3-bit `uopNum` field holds 0–7; 8 is
  `maxSplitUopNum`, a count, not a field value.
- **C-D12** → Annotate MB :51/:52 cflow return beat/fault bounds (≤ `LoadPorts`)
  as assumed — no in-set derivation located; invent none.
- **C-D13** → Make Block :235 the single home of the `VLoadPorts` accept bound;
  convert VectorLSQ :159 and MB :49 to cites.

### Theme E (C-E03–E05, E07, E08, E10, E11, E13–E15, E16, E17–E28, E30–E33, E34-half, E35, E36; no-action E09, E12)
- **C-E03** → Add G-42's third landing (cancel-MARKED entry's asynchronous
  physical free, echo-drop-paced) to Block §6.2 step 6 and the §8 M3 row; VSQ §3.2
  #1a is the mechanism home.
- **C-E04** → Cite-only: Parent §3.4 (:195, declared publication home) is the
  single home of the zero-participation-store rule; convert the ~9 derived
  restatements to cites (G-7 cite-first).
- **C-E05** → Qualify Block :72's admission conjunction as vector-only; scalar
  behavior already stated at Parent :122.
- **C-E07** → Strike "subsumes" at Block :54; replace with "visibility is strictly
  stronger than st_addr_ready" + guard sentence (routing a C_SMF/AMO-DRAIN wait
  through st_addr_ready clears up to 3 cycles early); keep both predicates, do NOT
  merge.
- **C-E08** → Single-home the `sta_done` conjunct + settled-escape at Block I18
  (:89) / PSQ §3.8 per ruled G-6; convert §0:51–:56 restatements to cites.
- **C-E09** → No action — recorded do-not-merge (`data_ready` vs `retire_ready`
  stay distinct).
- **C-E10** → One ownership statement: Block §0:44–46 is gloss, PSQ §2 owns the
  ctrl fields; apply consistently.
- **C-E11** → No normative change: keep both spellings with :50 as the single home
  of the equivalence (Block §2: `sq_snap`; squash path: `vsq_snap`).
- **C-E12** → No action — spelling bridge already exists at Parent §3.2 order 8.
- **C-E13** → `vsq_id` canonical in normative text; `sq_idx`/`sq_phys_idx`
  acknowledged aliases homed at Block :49 (one key space).
- **C-E14** → Merge to one width row (`SQIdxW`); `VsIdxW` as deprecated alias
  (:133 already states the unification).
- **C-E15** → Normative text uses the :48 canonical spelling
  (`raw-check-complete` prose / `raw_check_complete` symbol); other forms
  prose-only or aliased.
- **C-E16** → (M-53, see pre-classified carries.)
- **C-E17** → Add the antecedent cite: the 1a trigger list = VSQ §3.2 #1a /
  Block :550 triggers (a) `uop_drained` edge, (b) RETIRE edge.
- **C-E18** → Single-home the zero-participation credit-release carrier at Parent
  W19 :83 (`set_executed`, PSQ noted for credit release); other framing cites it.
- **C-E19** → Add the missing citation to VLQ :123's adjudication: the
  in-order-retire (ROB) home behind "cannot pass the hole".
- **C-E20** → Fix ADR :299 asserts to the spec's literal STANDING wording
  (case-exact); verify the `test_orb.py` "straddl" assert against :329's
  STRADDLING-HEAD row.
- **C-E21** → Exempt dispatched-but-not-yet-translated stores from StoreSet's
  threshold clear (:106); invariant #1 (:77) stands per ruled F3-12 — do NOT
  restate the invariant.
- **C-E22** → One listener-identity sentence: StoreSetCL's `free_store(tid,
  vsq_id)` is the sole listener on the VSQ FREE/DEALLOC edge — declared at PSQ
  :51 (per ruled F6-2), routed via Parent order 8b (per ruled g-P7/ADR §17);
  correct VSQ :148's "PSQ declares itself the listener" wording. (Lean: F6-2 +
  g-P7/ADR §17 jointly yield StoreSetCL as the one listener; flag if the architect
  reads F6-2 differently.)
- **C-E23** → Renumber: §3.3a (`sq_snap`) before §3.3b (ring-distance bound).
- **C-E24** → Add the one-line §0 status banner (I8 pending per :79; Gate 2
  not-green per :638) — statuses already stated, just surfaced.
- **C-E25** → Renumber the §4 sub-block map (sequence TestbenchInjection's `2`).
- **C-E26** → Declare the TB §-shape deviation (Block :30 style): TB §§1–4 are
  injector/PMA/stub/responder, not Interfaces/State/Functionalities/Timing.
- **C-E27** → Add the verbatim Variant pointer line to Parent §0 and TB §0.
- **C-E28** → Split Block §3.1's `execute_load`/`execute_store_addr` rows:
  v1-frozen baseline row vs v2 contract row (payload authority: LoadUnit §1.1);
  mark which is which.
- **C-E30** → Add the missing §1.2a combinational-read mesh rows for the named
  exports (VSQ→PSQ/RAW `age_matrix`, RAR/RAW→LoadUnit+LRQ `rar_full`/`raw_full`,
  LRQ+PSQ→parent `stale_count`/`has_stale`, VSQ `vsq_free`/`empty`/`recovering`,
  `lq_free_edge` — named at PSQ :87/172/310, LRQ :72, PSQ :60); narrow the §1.2a
  "every cross-child read goes through the parent" claim only for any export shown
  not to be a cross-child read.
- **C-E31** → Add the seven missing parent W-rows (RAR/RAW `revoke`, PSQ
  `alloc_tlb_txn`, StoreUnit `set_reservation`, LoadUnit `lrq_reissue`, StoreUnit
  `sc_eval`, MB `alloc_slot`, LoadUnit→MB beat/`flow_fault`); update the
  exhaustiveness claim at Parent :291 (38 → 45 rows).
- **C-E32** → Strike Block :600's acceptance text as SUPERSEDED by Q-8; keep :673's
  report-only ±10% window (retraction already recorded at :673 and StoreSet
  :205/:220).
- **C-E33** → Add the `ls_insts_free` term to the store admission gate (Parent :125
  store-uop conjunction; Block :382) — stores latch `ls_insts[]` records (VecLSQ
  :110), so the load-only gate (Parent :126, Block :261) under-protects.
- **C-E34 (store half)** → Same as C-E33.
- **C-E35** → Convert RAR/RAW §3, §1.1, §6 restatements of the squash-mark
  comparison to cites of LQSupport :130 (declared home; consumers state only
  structure-specific pointers) — G-7 cite-first.
- **C-E36** → De-duplicate amendment-history notices to a single home per strike
  (fix the C20 four-copy repetition); keep Template B.3's inline-marker convention
  — full appendix migration is a separately-scoped pass.

### Theme F (C-F01, F02, F04, F07–F12; no-action C-F12)
- **C-F01** → Use the wrap-aware age predicate (PSQ §3.8 `is_not_before` / StoreSet
  §3.4 #1 `is_after`) for MB §3.2 #6 arbitration instead of raw ascending
  `entry_id`.
- **C-F02** → State the set-early/fire-late composition explicitly at MB :75/:97
  (`complete_pending` may be set at alloc; the exec-context precondition gates the
  FIRE, not the SET).
- **C-F04** → State the producer edge: MergeBuffer → WriteBack for
  `create_vec_load.data`, with the assembly rule (mask / vta / vstart against
  `old_vd`, per MB §3.2); WriteBack :69 already attributes assembly to MB in
  prose. Caveat: keep consistent with the C-F03 writer ruling.
- **C-F07** → Apply ruled G-42 to `ls_insts[]`: add the marked/killed-but-not-freed
  state at VecLSQ §3.5 #1 (the mark is the whole logical effect); physical free
  drains asynchronously as the §6 test row (:200) states — correct :140's "the
  record frees" to mark-then-async-free.
- **C-F08** → Re-point V16's MergeBuffer contract cites (VecLSQ :182, MB :20) from
  §4 (Timing) to §3.4.
- **C-F09** → Define O-6 once: LAST-uop discriminator (`uop_idx == uopNum − 1`
  against the latched `uopNum`), definition extractable from VecLSQ :118/:124
  usage.
- **C-F10** → State the formula: `mb_free_count` = number of invalid (physically
  free) slots; marked-but-valid slots (logically dead per :103, physical free
  pending per :138) are NOT counted until the async physical free invalidates
  them.
- **C-F11** → Strike "gathered bytes" and "failing" from the MB :249 tombstone
  (G-35 struck gathered bytes; "failing" narrowed to park-only) — or mark the
  tombstone as quoting struck text.
- **C-F12** → No action — recorded JUDGMENT (MergeBuffer survives; not a defect).

### Theme G (C-G02, G04, G07–G12, G13-half, G14–G17, G20; no-action C-G07)
- **C-G02** → Document the VSQ `link_head` write as a defined cross-structure
  effect of the M6 `write_addr` interface (Block :306 / PSQ :294),
  Parent-agnostic — no parent mesh/W-row, since no parent-routed edge exists; the
  gap is documentation, not wiring.
- **C-G04** → Keep PSQ :245's per-cycle bound (exactly `StoreInsertPorts`
  P0Entries/cycle when s3 active); replace the struck G-25 one-cycle-promotion
  justification with the live premise. Caveat: if no live premise supports that
  rate, the bound itself needs an architect ruling.
- **C-G07** → No action — the "Timing / arbitration" column exists at RAR §2/:92;
  acknowledge (or split it editorially).
- **C-G08** → Add the one-line mutation-discipline callout to PSQ §1.1
  (`write_data` is the ONLY mutation of a state_data/ctrl/data block — Parent
  :105).
- **C-G09** → Annotate each VSQ §1.4 latency number with its derivation; any
  number with no derivation in the design is labeled explicitly as an assumption
  (architect to confirm/derive).
- **C-G10** → Own or cite each Block §9 cell — add the home citation or derivation
  (verified instance: :845 "squash is uop-granular" → cite its home; overlaps
  C-B07).
- **C-G11** → State at StoreUnit §3.x that on the vector STA path `vsq_id` is
  supplied by `get_or_alloc_vsq_id` (:106), not `alloc_store` (:104).
- **C-G12** → Promote LRQ :167's free-internal note to a normative row (content
  already stated).
- **C-G13 (reciprocal half)** → Add reciprocal producer lines (consumers' §1.1
  list TB as producer).
- **C-G14** → Write the one-place division: §3.1 = frozen external contract (sole
  contract home, as declared); §3.6 = internal interfaces; §6.6 = fan-out
  contract.
- **C-G15** → Delete TB :34's dangling "see the new inconsistencies below" (no
  target exists).
- **C-G16** → Replace U+2011 with ASCII hyphen in TB :133's `g-L11`.
- **C-G17** → Re-anchor the 7 drifted W-row cross-reference anchors (census count
  already matches at Parent :291; tooling-verifiable).
- **C-G20** → Define `uop_drained`'s vec width per ruled F6-6/F6-7 at Block :550:
  one vec call/cycle, up to N `vsq_id`s, N = PSQ pop rate (configurable parameter).

### Theme I (C-I01–I11, I13–I15; no-action C-I15)
- **C-I01** → Replace every `ADR §302` cite (Block :259, :264, :272; Block :302
  label) with a cite to the real home — the ADR 0043 G-27 text (struck form where
  struck); strike the live-premise uses. Parent sites already record it struck;
  converge on the Parent form.
- **C-I02** → Qualify bare `ADR §N` cites with family prefixes (§14 / §20 / CG /
  §10) per the id-allocation ruling; keep the §14 definition-head bare exception.
- **C-I03** → (M-57, see pre-classified carries.)
- **C-I04** → (M-58, see pre-classified carries.)
- **C-I05** → Strike per-entry retired-state from the ADR :3 open-items list; note
  it landed in `7801354189` and is recorded at VLQ :69 and VSQ :2.
- **C-I06** → For each phantom ref (`ADR §2.3` ×8, `RAR §110`, `LRQ §3.10`, `LRQ
  :679`): search for the real home and re-point; strike the cite where no home
  exists.
- **C-I07** → Give every tombstone an unambiguous struck marker at the use site (or
  move tombstones to an appendix).
- **C-I08** → Annotate the `state_next_tag`, `line_idx`, `boundary_vsq_id`
  occurrences as struck/tombstone at each use site, or delete them.
- **C-I09** → Attach the G-45 marker to the Block §11 rule.
- **C-I10** → Add G-47 to Gate 3's census scope; if G-47 is out of Gate 3's scope,
  record the hole explicitly — either action closes it.
- **C-I11** → Re-label status.md "RESOLVED"-style entries with links to the spec
  evidence resolving them; downgrade labels lacking evidence.
- **C-I13** → Give each "settled" test row a normative spec home; downgrade to
  draft any row with no home.
- **C-I14** → Define "No pending broadcast wakeup" from its usage sites, or delete
  the phrase.
- **C-I15** → No action (closed); keep the closed record so it is not re-raised.

### Theme J (C-J02, J03, J07, J10, J12)
- **C-J02** → Commit: state `commitWidth = 1` as current (F6-5 ruled out-of-scope
  enhancement) and 8 as the future enhancement — two separate facts, not one
  contradictory line.
- **C-J03** → Keep one canonical Commit guard form; convert the other three
  formulations to cites of it.
- **C-J07** → Add a `rob_entry` declaration row to Commit §1.2.
- **C-J10** → State the reset: `dis_num_inst` resets at the start of each dispatch
  cycle (it is a per-cycle counter).
- **C-J12** → Keep one "no fault" sentinel; convert the other to a cite or state
  the equivalence explicitly.

### Theme K (C-K01–C-K08; moot if C-K09 rules deletion)
- **C-K01–C-K08** → One-line tombstone each: "Superseded by LSQv2 (LSQv2_* specs);
  v1 text retained for history only, not normative."

---

## TBD-BLOCKED (architect must supply; do not invent)

- **C-B12** → Owed: the `ic_drain` release signal/condition at FUPool :168–174
  ("until released" names nothing; "may instead read state directly" for
  `fu_drained` is an alternative with no selection rule). Blocks: completing the
  FUPool drain interface contract. No basis anywhere in the entry to choose the
  releaser.
- **C-C22** → Owed: the vector-cflow `translate_req` count, timing, and per-cycle
  budget for StoreUnit vector STA — none of :38/:125/:192/:218 states how many
  `translate_req`s a vector uop emits, when, or under what budget. Blocks:
  completing the StoreUnit vector-STA translation path and validating it against
  DTLB port capacity (cf. C-C08's vector-STA ports). No spec basis to choose.
- **C-D06** → Owed: numeric values for `iq_completion_port_width` (TBD at Block
  :315, IQ :632; no numeric default per IQ :1290) and `VectorLsIqSize` (IQ-sourced,
  no value in-set; hence `LsInstEntries = ceil((VectorLsIqSize + NSQSize)/2)`
  unvalued). Blocks: F6-4 `fu_real_complete` transport sizing (LSQ vec[W] of
  {valid, cluster_id, iq_local_id}, one call/cycle), LSQ/VectorLSQ dispatch-entry
  sizing, and every width-dependent assert/test row referencing W or
  `VectorLsIqSize`. Owed alongside: the in-set /2 derivation for the
  `LsInstEntries` formula (Block :195–197).
- **C-J06** → Owed: FIP drain reservation width and `RmapSquashWidth` (both
  unvalued in Commit §3). Blocks: sizing the FIP drain and the rename-map squash
  path in the Commit spec; nothing downstream can be sized until the architect
  supplies both.
- **C-J16** → Owed: the producer of `misc_reg_val` in the `wb_rob_update` payload
  (WB §3.1). Blocks: completion of the WB→ROB payload contract — the field cannot
  be wired until its producer is named.
- **C-J17** → Owed: FUPool pending-entry widths (FUPool §1.1). Blocks: FUPool §1.1
  port/state declarations and any gate checking width consistency.

---

## §8 MERGE-CANDIDATES (merge / keep — grill as a batch after the defect rulings)

- **C-H01** → Cite-first now, merge deferred: convert drifted groups to cites of
  the single home per standing ruling G-7; merge decisions go to the dedicated
  pass.
- **C-H02** → Merge the 5 sampled-verified (R-F1, R-C1, R-C2, R-L4, R-S2); hold
  R-F2 until the IEWControl→IQ forward path is located; keep the 11 do-not-merge;
  verify the 16 extracted-only premises before merging in the dedicated pass.
- **C-H03** → Cite-first now (cite-first candidates per G-7); keep text, no merge
  yet.
- **C-H04** → Merge only premise-VERIFIED (M-3, M-4, M-5, M-6, M-7, M-11); keep
  M-9/M-10 separate (premise failed); verify M-1/M-2/M-8 premises first.
- **C-H05** → Cite-first now (G-38 clause and Lemma R/V triplication → cite the
  single home); keep, no merge.
- **C-H06** → Merge/single-home the three reduce-candidates (walk discipline, P0
  staging, gate→frontier map) in the dedicated editorial pass; keep until then.
- **C-H07** → Keep; only 2/7 §3.1 seams spot-checked — finish the checks before
  any merge decision.
- **C-H08** → Keep; quantitative hygiene (links, CRLF, census), not a merge
  candidate.
- **C-H09** → Keep; 7 groups / 19 sub-items unverified carryover — verify before
  any merge decision.
- **C-H10** → Keep; resolve the 4 disagreements before any merge.
- **C-H11** → Keep; R2 correction stands (no action), R1/R4 opens tracked at
  C-C23 and C-I16, R3 partial at C-C17.

---

## Notes

- C-E34 and C-G13 are split across buckets (half NEEDS-RULING, half SELF-DECIDE)
  as marked above.
- Cross-item dependencies: grill C-A02 before C-A05/C-A06; C-A09 before C-A02's
  payload; C-F03 together with C-F04 (SELF-DECIDE); C-E02/C-G06 preserve the ruled
  F6-5 walker transport; C-I12 after C-C01; C-B03 independent of the wakeup
  cluster. C-F04's MB→WriteBack edge must stay consistent with the C-F03 writer
  ruling.
- Lean-on-ruling resolutions (no new ruling needed, flag if the architect reads
  the ruling differently): C-D02 (F6-6/F6-7 + ADR §20 G-55 fix ≤2; open consequence
  is the Block :618 bundle test), C-E22 (F6-2 + g-P7/ADR §17 jointly yield
  StoreSetCL as the sole `free_store` listener), C-F04 (WriteBack :69 already
  attributes `data` assembly to MB in prose).
- Excluded: §12 refuted (39), §13 unverifiable (3), §14 carryover (R5 §8/§10, not
  verified).
