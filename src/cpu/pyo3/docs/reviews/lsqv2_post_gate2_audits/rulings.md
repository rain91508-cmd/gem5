# Audit — ADR 0043 §12 (R1–R4) + §13 (R5–R6, liveness invariant) vs. live spec text at HEAD `ad9903b463`

Method: every claim verified by grep/read against the live `LSQv2_*.md`, the ADR, CONTEXT.md and the
plan-set at HEAD. Fixlogs read for scope only, **never trusted as evidence**. Severity: H = contradicts
the ADR or a sibling spec on a correctness-relevant mechanism, or a stated fix that did not land; M; L.

---

## R1 — `sq_snap` = pre-own-reserve VSQ allocation frontier

**Verdict: CONSISTENT (proof landed). One M-level contradiction on the I16 site list.**

Sites verified identical in substance: Block §0 `sq_snap` row (`LSQv2_Block_Spec.md:43`), §6.3
(`:436–442`), §7 table (`:523`), `:553` struck list; VSQ §0 R1 bullet (`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:15`),
§3.3a (`:133–135`), §3.1 #2 (`:96`), §1.3 `sq_snap` semantics (`:58`); LoadUnit §1.1 `execute_load` carries
`sq_snap` (`:58`), §3.9 (the proof, `:200–203`); PSQ §1.1 `forward_query` payload (`:42`), §3.3 `in_window`
(`:129`), §7 table (`:261`); RAW §0 (`:18`), §1.1 `register` note (`:39`), §2 field row (`:69`); StoreUnit §7
R1 row (`:246`).

**The empty forward window is PROVEN, not asserted** — in two independent places, both stating the two
preconditions explicitly: (a) a drained entry is never a forwarding candidate (`drain ≥ sq_snap` ⇒ every
`vsq_id < sq_snap` has left the PSQ; the CAM only matches real-PSQ entries); (b) the AMO's own SQ half lands
at `vsq_id ≥ sq_snap` **by construction**, not by a self-skip field. LoadUnit `:201–202`, Block `:439–440`,
PSQ `:129`. Both cite Q-5′ (SQ half allocated first) as the enabling dispatch order. No site merely restates
the claim.

**Pair-exclusion consistency.** Block `:442`, LoadUnit `:203`, VSQ §8/test tables (`VSQ:135`) all state that
`pair_vsq_ref`/I16 "stays as the *general* same-instruction rule … it is not what makes this case empty".
That is coherent and non-conflicting: R1 removes the AMO case from I16's job without deleting I16.

**DEFECT (M) — the I16 site list was not swept by the H12/R1 pass.**
`LSQv2_Block_Spec.md:73` (I16), `LSQv2_LoadUnit_SubBlock_Spec.md:26` (I16), and
`LSQv2_LSQParentCL_SubBlock_Spec.md:54` (W3: "RAW `register` (per cflow; intra-uop guard I16 **at eligibility**))
all still list **"RAW registration eligibility"** as one of I16's three guarded sites. R1/§12 and the H12 fix
strike exactly that clause: `LSQv2_LoadQueueRAW_SubBlock_Spec.md:17` and `:84` ("It is **not** a
registration-eligibility condition, and there is **no** 'eligibility form of the same test'" — STRUCK),
Block §7 (`:524` table, `:551`). Registration has no store candidate to compare against, so the eligibility
form is ill-formed, and with `sq_snap` excluding the pair it is also redundant. Three live sites contradict
two live strikes on a rule the task calls correctness-relevant. **Action:** drop the third conjunct
("RAW registration eligibility") from Block I16, LoadUnit §0, and parent W3.

---

## R1-AMENDED — store retires only when executed ∧ PSQ-resident ∧ RAW-check-complete

**Verdict: LANDED at every mandated site (VSQ §0/§1.2/§2/§3.2/§5, PSQ §0/§1.1/§1.2/§3.4, Block
§0 I4+I18/§6.2/§7, StoreUnit `set_executed`, parent W12/§3.3). Two L defects; the carrier question is
correctly flagged, not invented.**

Landed: VSQ `:16` (+ a **duplicate** bullet at `:18`), `:47`, `:80` ("one of THREE conjuncts"),
`:105–113` (§3.2 #1b — three conjuncts + P0–P3 rationale + placeholder carve-out), `:177`, `:185`, `:219`;
PSQ `:20`, `:52` (both facts named/defined), `:143–147` (§3.4 + producer side), `:262`; Block `:45` (new
R1-amended row), `:53`, `:61`, `:75`, `:203`, `:430`, `:460`, `:536`; StoreUnit `:69` ("one of three
conjuncts … the other two are the PSQ's facts"); the parent at `:63` and `:124` (both three-conjunct).

No site states the OLD one-conjunct gate as a live rule. Remaining "R1's executed-gate" occurrences
(`PSQ:141` title, `PSQ:237`, `PSQ:251`, `Block:53`, `VSQ:83`, `VSQ:107`) are re-qualified or denote the
unchanged drain-eligibility half (C-4).

**Two-fact carrier.** The facts are **named**, under **three spellings** — `cflow-resident`+
`check_complete` (VSQ `:51`, `:60`, `:177`), +`check-complete` (`VSQ:16`, `:18`, `:109`, `Block:536`),
+`raw-check-complete` (`PSQ:52`, `:147`, `Block:203`, `Block:45`). No spec invents a carrier: `[g-R5-facts]`
is carried identically at `VSQ:232`, `PSQ:150`, `Block:203`, `PARENT:164` ("a parent row carrying both facts
to the VSQ walk is the flagged carrier; the rule is stated … the carrier surface is the open point"). Two
specs do claim *different* carriers as their declarative form — `PSQ:52` routes the facts to the "Parent
status publication table", `VSQ:49–51` declares them as free-internal **reads from the PSQ** — but that
divergence *is* the flag, so this is a genuine **ADR-SILENT GAP (correctly flagged)**, to be resolved before
implementation because the two forms disagree on who owns the interface.

**L defects.** (1) `VSQ:16` and `VSQ:18` are two R1-AMENDED bullets with the same heading and near-identical
content in §0 — one is redundant, and the duplicate produces the naming drift above. (2) `StoreUnit:197`
frames the latency row as "`set_executed` → the VSQ retire gate opens" (one-conjunct framing; says nothing
about the two PSQ facts) — inconsistent with `:69` in the same file. (3) `StoreUnit` §7's §12-as-applied
table (`:246–254`) is the only family table **not extended to §13** (Block §7, VSQ §7, PSQ §7 all were);
R1-AMENDMENT/R5/R6 have no StoreUnit row beyond the C1-10a query half at `:252`.

---

## R2 — `PSQCredits` owned by the PSQ; parent reads it; no parent FF

**Verdict: CONSISTENT except one H contradiction in LQSupport §0.**

Zero live uses of `state_psq_credits`: the only occurrences are `LSQv2_LSQParentCL_SubBlock_Spec.md:83`
(struck/deleted row), `:209` and `LSQv2_Block_Spec.md:550` (census asserts), `LSQv2_LQSupport_SubBlock_Spec.md:147`
(change note). No FF read or write survives.
Admission read: `PARENT:99`, `:46`, `:95`; `Block:39`, `:156`, `:202`. Single-owner statement + four
mutators: `PSQ:74`, `:110`, `:244` (census test). W1 reserve `PARENT:51`, `:99`; STA release `StoreUnit:17`,
`:247`, `PSQ:108`, `:114`; drain free `PSQ:155–165`, `:187`; cancel increment on the parent's PSQ fan-out row
`PARENT:83`, `:110` (order 3), `PSQ:187`, `VSQ:128` — all four mutate the *same* field, no double-count path.
Init consistent at `Block:39`, `:156`, `PSQ:74`, `LQSupport:38`, `CONTEXT:744`.

**DEFECT (H) — `LSQv2_LQSupport_SubBlock_Spec.md:18`:** "The `PSQCredits` counter arithmetic (init
`PSQSize + ORBSize`, `nsLsElem` decrement at admission, STA-time release, drain frees) **lives in the parent**
(LSQParentCL §2/§3.1)". This is the pre-R2 wording and directly contradicts R2 — and contradicts LQSupport's
own §1.1a 20 lines lower (`:38`), which the Gate-A/B/C pass re-worded to "the PSQ's counter, read by the
parent". The fixlog claims LQSupport §1.1a was the (only) edited site; §0 was missed. A sibling-spec
contradiction about the counter's storage site, i.e. the exact defect R2 closed.

---

## R3 — LRQ entries allocate at GENERATION; s3 = replay re-enqueue; hold = `free_count ≥ k` atomic prealloc

**Verdict: CLOSED / CONSISTENT.**

LRQ §3.1 (`LSQv2_LoadQueueReplay_SubBlock_Spec.md:97`) states birth-at-generation as "one statement
(H9/C1-3 closed)" and moves the hard raise to generation; §1.1 `enqueue` (`:36`) / `generation_alloc` (`:37`,
"atomic and combined"), `:77`, `:104` agree; §3.8 (`:155`) states `free_count < k` (k ≤ `LoadPorts`), the
atomic combined step and the C1-4 race closure — `:38`, `:193`, `:208`. LoadUnit agrees: §1.2 (`:75`,
"**This edge never allocates** … FIRST allocation … at GENERATION"), §3.1a #3 (`:116`), §1.0 (`:35`, `:49`).
**The scalar source is gated too**: LoadUnit §1.0 row 4 (`:50`) + §3.1a #3 (`:116`) state the scalar s0
accept *is* a 1-flow cflow generation subject to the same hold; `:49` says so explicitly. Block §6.1 step 4
(`:420`) matches. No "s3 ⇒ hard raise" text survives (only struck/annotated forms).

---

## R4 — VSQ RETIRE vs FREE/DEALLOC are two named events; slot+age-key held enqueue→fully-drained

**Verdict: CONSISTENT. One L (dangling identifier).**

VSQ §2 (`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:71`): "**Three pointers, two events (R4)**" —
`state_enq_ptr` / `state_retire_ptr` / `state_dealloc_ptr`, "never the same pointer"; `:73` (`allocated`:
"**RETIRE does NOT clear it (R4)**"), `:83`, `:85`, `:87`, `:188`. §3.2 #1a (`:103`) and #1b (`:105–113`,
"**Do NOT clear `allocated` here**"); #5 (`:118`) asserts the two-pointer invariant. PSQ agrees:
`:56` ("**The drained fact feeds the VSQ FREE, not the VSQ retire**"), `:159–165`, `:195`; Block `:432`,
`:53`. **No live text clears `allocated` at retire** (grep: FREE step, cancel step, struck rows only).

**L — dangling identifier:** `LSQv2_Block_Spec.md:432` still says the dealloc pointer "= the current
`state_deq_ptr`". ADR §12 R4 carries the same aside (`adr/0043…md:122`), but the VSQ deleted that name
("The single `deq_ptr` of the pre-R4 draft is superseded", `VSQ:87`); VSQ §3.3 uses
`state_dealloc_ptr`. The live spec should name `state_dealloc_ptr`.

---

## R5 — visibility key subsumes addr-ready; check fires at PSQ entry; row-6b park struck; nuke repairs

**Verdict: the three named structures are correct; TWO H/M defects remain in the two files the R5 pass
partially swept; the I18 completion gate is correctly struck everywhere.**

Gate struck with no normatively-stated survivor: LoadUnit `:158`, `:159` (row 6b STRUCK), `:161`, `:169–171`,
`:237`, `:263`, `:276`; LRQ `:108–116` (§3.2a rewritten), `:135`, `:157`, `:169`, `:198`; Block `:450`,
`:491`, `:537`; PSQ `:195`, `:128`; RAW `:86`, `:144`; `PARENT:136`.
No spec states addr-ready-based registration as normative: `RAW:57` keys on `visibility_frontier`; the
addr-ready row `RAW:56` is **demoted to diagnostic-only**; `RAW:83`, `:93` re-keyed; `RAW:154`/`:159` record
the delta. Registration/release stated once (`RAW:19`), applied at `RAW:83`/`:93`; the store's check fires at
PSQ entry (`RAW:20`, `:40`; `StoreUnit:76–80` C1-10a; `PSQ:181`). Block I18 (`:75`) is the unified statement.

**DEFECT (H) — `LSQv2_LoadQueueRAW_SubBlock_Spec.md:21` (the ADR §10 bullet) is unrevised and states the
OLD key:** "the release test is `is_not_before(st_addr_ready_frontier, sq_snap)` over VSQ ids". This flatly
contradicts `RAW:19`, `RAW:56`, `RAW:57`, `RAW:83`, `RAW:93` in the same file — R5 says the addr-ready form is
"**replaced, not supplemented**". It is the exact stale statement §0 of the same spec declares superseded.

**DEFECT (M) — `LSQv2_LSQParentCL_SubBlock_Spec.md:134`:** the publication table's
`st_addr_ready_frontier` row still lists its consumers as "**RAW §3.1/§3.2 (registration/release)**, LRQ
`C_RAW` wake, C_ST/C_MA/AMO-DRAIN sites". R5 removed both RAW consumers (they now read
`visibility_frontier`) and removed the `C_RAW` second disjunct (`LRQ:46`, `LRQ:52` re-scoped). A partial
fix: the row below it (`:136`) was correctly re-scoped, `:134` was not.

**L — fact-name drift** (see R1-AMENDED): `check_complete` / `check-complete` / `raw-check-complete`.

**L — narrowed but unedited referents** (the R5 fixlog's own "no edit forced" items): 
`LSQv2_MergeBuffer_SubBlock_Spec.md:111` ("a parked/failing uop holds its VLQ entry open") and
`LSQv2_VirtualLoadQueue_SubBlock_Spec.md:119` (same, quoting Block §6.1 step 6). With the visibility park
struck, "parked" now denotes only the D-Cache wait (LoadUnit row 5) and failing uops — true but ambiguous
where it once covered three cases. Not a contradiction.

---

## R6 — `vecMode = SEGMENT ∧ nf = 0` is a hard raise

**Verdict: CLOSED / CONSISTENT.**

`LSQv2_VectorLSQ_SubBlock_Spec.md:85–90` (§2 note: ruling, Spike rationale `vle32_v.h` /
`VI_LD(0, (i*nf+fn), …)` / `nf = v_nf()+1`; "unencodable … decode bug"; explicitly "the raise is on the
**combination**, never on `nf = 0` alone"), `:95` (§3.1 #1 contract-assertion list carries the assert),
`:171` (`test_nf_encoding.py` asserts the raise *and* accepts `nf = 0` on non-segment modes), `:193`
(§7 struck-table row), `:204` (§8 #8 CLOSED). Block §7 `:539` carries the R6 obligation as a cross-ref only
(correct — no second statement). Zero live neutrality text: grep for `neutral` /
`pending ruling` / `not asserted either way` / `neither required nor forbidden` returns only struck/annotated
forms (`VectorLSQ:87`, `:171`, `:193`).

---

## Liveness invariant — ORB has no D-Cache interface; promote-only; promote-oldest/evict-youngest

**Verdict: CLOSED / CONSISTENT.**

Stated where it binds: `PSQ:21` (§0, with the starter), `:153` (§3.5, "The drain engine has no ORB
interface … stated where it binds"), `:173–176` (§3.6, the two aged halves + the promotion-time fire
identified as the `raw-check-complete` producer), `:240`, `:262`; `Block:75`, `:459` (§6.4a step 4,
"**only by promotion**"), `:460`, `:538`; `VSQ:16` (consequence (d)); `CONTEXT:779`.
**The "PSQ fills before ORB overflows" starter is stated at the mechanism home** — `PSQ:21` (credits admit
up to `PSQSize` before any park). It is not repeated at the binding sites (Block §6.4a step 4, VSQ §0(d));
since both defer to the PSQ as mechanism home this is acceptable.

---

## Record integrity (task 2)

**DEFECT (H) — `adr/0043-…md:3` (Status).** "…rulings Q1–Q40 … + R1–R4 (Gate-2 review, 2026-10-05). Gate-2
spec edits APPLIED …; **the R1–R4 rulings and the Gate-A/B/C review fixes are the outstanding spec-edit
work**". Two errors: (i) it **does not mention §13 R5/R6 or the liveness invariant at all**; (ii) it calls
edits "outstanding" that landed in `343ccf84b6` ("Gate-2 review fixes + R5/R6 rulings — LSQv2 spec set
closed"), HEAD's parent. The authority document's status line mis-describes the state it governs.

**DEFECT (M) — plan-set Status (`…/plans/2026-10-03-plan-set-lsq-v2-refinement.md:3`).** "…rulings R1–R4
(2026-10-05); Gate-2 spec edits APPLIED …; Gate-A/B/C review fixes **in progress**" — omits R5/R6, stale on
"in progress" (it does defer to ADR 0043 correctly).

**CONTEXT.md — R5/R6 reflected: yes.** R1–R4 `:740–760`; R5 `:767`; R1 AMENDMENT `:771`; R6 `:775`;
liveness `:779`. Terms recorded: `cflow` `:591`, `ORB` `:599`/`:628`, `NSQ` `:623`, `nsLsElem`/`psLsElem`
`:667`, RETIRE/FREE `:752`, "visibility condition" `:767`. **The two facts are not recorded as terms** —
`:771` describes the retirement rule but never names `cflow-resident` / `raw-check-complete` as symbols.

**DEFECT (M) — two CONTEXT records now contradict the rulings.**
- `CONTEXT:628` ("PSQ-ORB full bidirectional swap (frontier carries all)") still states the struck rule
  normatively: "**a younger load may not complete until every older VSQ entry is PSQ-visible or drained,
  woken on promote-or-drain**" — that *is* the row-6b completion gate R5 struck. `CONTEXT:619` ("ORB as
  physical parking … ORB entries are treated as NOT YET ISSUED for visibility") carries the same superseded
  framing. Both should get R5 supersession markers like the R1–R4/R5/R6 records have.
- `CONTEXT:624` ("NSQ is vector-only") still says "**A VLD-side NSQ is anticipated symmetrically** (gating
  resource to be ruled)", contradicting `CONTEXT:635` ("VLD-NSQ: **WITHDRAWN**"), which is the same file
  12 lines below.
- `CONTEXT:761` `FlowIssueRate` — correctly marked retired.

## Task 3 — the R5 fixlog's three stale spots, at HEAD

| Fixlog-listed spot | Status at HEAD |
|---|---|
| Parent §3.4 row describing `visibility_frontier` as the load-completion gate | **FIXED** — `PARENT:136` is the RAW key + explicit R5 supersession |
| Parent §3.3 / W12 one-conjunct ("R1's per-uop executed-gate") | **FIXED** — `PARENT:63` and `:124` both three-conjunct |
| StoreUnit `set_executed` row ("executed gates R1's retire walk") | **FIXED** — `StoreUnit:69` "one of **three** conjuncts … the other two are the PSQ's facts" |
| MergeBuffer §3.4 #7 / VLQ §3.2 "parked uop holds its VLQ entry open" | **NOT edited, still live** — `MB:111`, `VLQ:119`. Non-contradictory (referent narrowed to the D-Cache park), L |

**Two additional stale spots the R5 fixlog did not list** (both from R5's re-scoping of
`visibility_frontier`, both outside the 7 files the fixlog owned): `RAW:21` (H) and `PARENT:134` (M), above.

---

## Summary table

| Ruling | Verdict |
|---|---|
| R1 | Consistent; proof landed; **M** — I16 "registration eligibility" conjunct live in Block/LoadUnit/parent |
| R1-AMENDED | Landed at all mandated sites; **L** duplicate VSQ bullet, **L** fact-name drift (3 spellings), **L** StoreUnit §7 table not extended to §13 |
| R2 | Consistent; **H** — LQSupport §0 says the counter "lives in the parent" |
| R3 | Closed |
| R4 | Consistent; **L** — dangling `state_deq_ptr` in Block §6.2 step 6 |
| R5 | Gate struck everywhere; **H** — RAW §0 `st_addr_ready` release test; **M** — parent `st_addr_ready` consumer row |
| R6 | Closed |
| Liveness invariant | Closed; starter stated at the mechanism home (PSQ §0) |
| Record integrity | **H** ADR Status omits R5/R6 + calls landed edits outstanding; **M** plan-set Status; **M** two stale CONTEXT records; two facts unnamed as terms |
