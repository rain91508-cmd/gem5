# Review: LSQv2 spec set — latest-state fidelity + coherence (2026-10-14)

**Scope.** Complete, independent document review of the LSQv2 spec set at HEAD
(`004886cdf8`), covering the delta `720fef444f..HEAD` (5 upstream commits:
`681eb75cd3` four-review grill G-23..G-40 + Gate 4; `cc583ea9d5` audit-fix
round; `e2a390fdcb` grill of the remaining open items G-41..G-49 + Gates 1–2
+ Gate 4 scoping; `9a2376667e` apply G-41..G-49 + Gate 3 second pass;
`004886cdf8` audit-repair round fixing 18 findings) against the design
authority **ADR 0043**
(`docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`,
Status: **Accepted**), now extended with **§20 G-23..G-40** (four-review
grill) and **G-41..G-49** (two post-commit audits), plus amendments to older
rulings. Related plan-set `docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`
and `CONTEXT.md` (`docs/superpowers/o3_execute/CONTEXT.md`) checked where cited.

**Method.** Coordinator + six independent worker agents (Block+RAW; PSQ+ORB;
VSQ+StoreUnit+vector path; LRQ+Parent+cross-cutting; ADR-0043+gates+record;
Q5 duplication/redundancy sweep), all docs-only. Spec-first methodology per
`.trae/skills/pyo3-debug/IMPORTANT.md`; ADR supersession checked (ADR 0043
Accepted/live). The 10-08 review
`review_2026-10-08-lsqv2-spec-latest-fidelity-coherence.md` (state at
`720fef444f`: 2 HIGH · 8 MEDIUM · 7 LOW) was used **only as a verification
checklist** — every verdict below was re-derived from ADR 0043 and
re-confirmed by direct grep at HEAD. Upstream's own newer reviews (the
10-09 comprehensive, ADR-0043 comprehensive, and plans reviews; the 6-panel
comprehensive review; the four-review response) were treated as **input to
check, not authority** — their headline claims were spot-verified against
spec text (see Part F). Reviewed at HEAD `004886cdf8`; no tracked file was
modified by this review.

---

## Headline verdicts

- **Q1 — Fidelity: FAITHFUL, with qualifications.** All 27 new §20 rulings
  (G-23..G-49) have normative spec homes; 22 FAITHFUL, 5 PARTIAL (G-23
  column-head conversion incomplete; G-25 VSQ home missing; G-30
  mark-advance unstated in PSQ; G-41 ADR home citation points at the wrong
  Block section; G-42 VectorLSQ gap). Gate 4 passes all 27 rulings'
  `asserts:` predicates. Qualification: **one HIGH** — the probe-skip gate
  (LoadUnit declares it, DTLBProbeCL disclaims it, timing incoherent).
- **Q2 — Consistency: 1 HIGH · 16 MEDIUM · 29 LOW.** The HIGH is the
  probe-skip gate (specified observable unimplementable as written; needs an
  architect decision among three options). The dominant defect patterns of
  this delta: the record/register did not keep pace with the mechanism
  (status.md Open Issues stale in bulk; Block §7 Gate 2 row false as a tool
  verdict), and carried prose defects (M-2, M-3, M-4, B-1) survived two more
  fix rounds untouched.
- **Q3 — Coherence: all 3 chains HOLD** (Chain 2 strengthened by G-25;
  Chain 3 holds-with-residual, unchanged). Specs are genuinely
  ZERO-OPEN-FLAGS (Gate 1 PASS, independent grep confirms). But the
  `status.md` Open Issues register is stale in bulk (one entry factually
  false), and Gate 2 FAILs (17 mismatches / 10 unresolved) against Block §7's
  acceptance row claiming `mismatch=0`.
- **Q4 — Closure: MIXED.** Gates 1/3/4 claims in the commit messages verify
  by re-running. But two audit-count claims have no record file (recurring
  unverifiable-count class), one Gate 4 count does not reconcile (22+8=30
  vs 27 rulings with asserts), and Gate 2 "closed/OK" claims hold only in
  the real-seam sense, not the tool-verdict sense.
- **Q5 — Duplication: NOT CLEAN.** 11 duplication candidates: 4 MEDIUM
  (visibility-wording drift, coalescing kernel stated twice, Block:409 C_ST
  outlier, CONTEXT.md triple-homing) and 7 LOW. 5 intentional splits
  correctly kept (retire_ready vs visibility, ORB vs NSQ, VSQ vs VLQ,
  RAR vs RAW, Homes indexing).

**Defect counts (new): 1 HIGH · 16 MEDIUM · 29 LOW.** Prior-review
re-verification: H-A FIXED; H-B PARTIAL (identity fixed, routing residue);
M-1 PARTIAL (port rows fixed, prose restatements stale); M-2, M-3, M-4,
M-5/B-1, M-7 STILL PRESENT; M-6 PARTIAL (rule fixed, enforcement absent);
M-8 PARTIAL (historical); L-1, L-2, L-4 STILL PRESENT; L-3 PARTIAL;
L-5 FIXED; L-6/L-7 PARTIAL (old wording gone, new undercounts).

---

## Part A — Fidelity map: §20 G-23..G-49 (new rulings) → homes

One named home spot-checked per ruling (read, not trusted from the `Homes:`
clause). Gate 4 independently passes all 27 rulings' `asserts:` predicates
(`clean=27 failures=0`).

| Ruling | Home spot-checked | ✓ |
|---|---|---|
| G-23 clear-at-admission doctrine | VSQ §2 / PSQ §2 / MB §2 / StoreUnit §2 / StoreSetCL §2 / VectorLSQ §2 `Set / cleared by` heads; Block §0 I20 | PARTIAL — Replay §2, RAR §2, LoadUnit §2, RAW §2 still `Written by` |
| G-24 `asserts:` / Gate 4 | ADR §20; `tools/diag/applied_form_census.py` runs, `clean=27` | ✓ |
| G-25 standing ORB exchange | PSQ §3.6:230 "the exchange is STANDING, not issue-triggered — whenever the PSQ is full and the ORB's oldest eligible entry is older than the PSQ's youngest, they are exchanged"; Block §0 / §7 | PARTIAL — VSQ §0/§6 carry nothing though named as homes |
| G-26 drain cursor defers | PSQ §3.5:200 "The cursor DEFERS a parked link node; it never stalls on one"; Block §7 | ✓ |
| G-27 running `avail` admission | Parent §3.1 #2:112 "evaluated per request in PROGRAM ORDER against a running `avail`"; Block §0 I1 / §2.6 / §7; VSQ §0:18; VectorLSQ §3.1:100 | ✓ |
| G-28 post-take head priority | Parent §3.1:197 "Head priority on freed credits, evaluated POST-TAKE"; Block §0 NSQ row / §6.4a; VectorLSQ §3.1:100 | ✓ |
| G-29 DTLB keyed by identity | DTLBProbeCL §2 `state_in_flight[(is_sq, tlb_hint)]`; Block §2.1 `ReqTagW` unchanged; PSQ §2 `tlb_txn` table | ✓ |
| G-30 epoch advances at mark | DTLBProbeCL §0:27 epoch LEVEL "advanced ~~at a walk-drain event~~ **AT THE MARK**"; Block §6.7; StoreUnit §3.2 #1; LoadUnit §3.10 (content, label missing) | PARTIAL — PSQ never states the mark-advance itself (`state_tlb_walk_epoch` = 0 hits in PSQ) |
| G-31 Nacked slot keeps fields; `line_idx` deleted | PSQ §1.1 `write_addr` slot carries `nack`; §3.1 three-arm effect set; §2 `line_idx` row struck DELETED; Block §3.1; StoreUnit §1.2:68 / §3.2 #3 | ✓ |
| G-32 two-site fault clip | PSQ §3.9:267 retry-fault arm; §3.5 settled-outcome guard; StoreUnit §3.2 #4; VSQ §3.2 #3 | ✓ |
| G-33 load age-key width | Block §2:123 `LQIdW = IdxW(VLQSize) + 2`; VLQ §2:16 / §4; RAR §2/§3.3; Replay §3.2 | ✓ (MB §3 never names `LQIdW` — LOW) |
| G-34 `kill_real_complete` identity | Replay §1.3:71 builds `fu_real_complete(cluster_id, iq_local_id)` "from the entry's stored pair"; §2:89 entry stores pair from `generation_alloc`; Parent W6a; LoadUnit §3.1a #3 / §3.8 | ✓ (identity; routing residue → H-B PARTIAL) |
| G-35 per-cflow partial writeback | MB §1.2/§2/§3 direct partial write, first-arrival init; LoadUnit §3.1a #4; VLQ §2 `dst_initialised` | ✓ (set-edge unwired → MEDIUM F3) |
| G-36 RAW same-pass P0 bypass | RAW §3.3:112 "The same-pass bypass (ADR §20 G-36 — P0 matches the CAM OR this pass's incoming `register` payload)"; Block §7; StoreUnit §5:230 | ✓ |
| G-37 RAR alloc/query split | RAR §1.1/§1.2/§2 `rar_p0[]` "The query staging array"; §3.3; Block §7 | ✓ |
| G-38 squash boundary = ROB slot | Block §6.6:567 "the boundary is a ROB slot"; Parent §3.2; Replay §1.1/§3.5; RAR §1.1/§3.3; VSQ §3.3; VLQ §3.4; VectorLSQ §3.5/§6; MB §3.3/§6 | ✓ |
| G-39 dispatch-echo producer | Dispatch §1:46 "Returning `iq_dispatch` — Dispatch is the producer of `{cluster_id, iq_local_id}`"; Block §3.1 `iq_dispatch_echo` / §3.5(d); Parent W1; VectorLSQ §1.1:46 / §3.1:101 | ✓ |
| G-40 no `ic_squash` source field | TestbenchInjection §4:106 "RULED, NO SOURCE FIELD (ADR §20 G-40)"; Parent §3.2; Block §0 / §3.1 / §7 | ✓ |
| G-41 `cflow_hint := lrq_idx` | LoadUnit §1.2 `dcache_load_pa_req` carries `cflow_hint := lrq_entry_id`; §3.3 #3 / §3.4 / §3.5; Replay §1.1/§3.5 | PARTIAL — mechanism faithful; ADR home citation "Block §2.1" is vector geometry, rows live in §3.1 |
| G-42 mark-and-drain | Parent §3.2:119 "parallel MARK deliveries, not an ordered walk"; Block §6.6 / §7; VSQ §3.3 / §6 `test_mark_drain.py`; VLQ §3.4 / §6; MB §3.3 / §6; Replay §3.5; RAR §3.3; StoreSetCL §3.4; StoreUnit §3.9; LoadUnit §3.4 | PARTIAL — VectorLSQ missing (eager kill/free, no G-42, no `test_mark_drain`) |
| G-43 g-V10 live/test split | MB §3.1 #3: "the LIVE check is STRUCTURAL only, value-equality is a TEST-layer obligation … **the split RULED by ADR §20 G-43**"; LoadUnit §3.1a #4; Block §7 | ✓ (LoadUnit idempotence sentences unqualified — LOW) |
| G-44 NC loads at ROB head | LoadUnit §1.3 / §3.1 #3 / §3.3 / §3.5 `head-authorization` (LOCAL DERIVATION, no new port); Parent §5; MB §3.1 #3 (iii); Block §0 I11 / §5 / §7 | ✓ |
| G-45 vector early per-uop | LoadUnit §2 `uop_early_fired` in `state_coalesce` + §3.8 (one early per uop; settlement = MB fire or uop-level kill real); MB §1.2/§3.3/§8 item 12; Block §3.1 / §7 | ✓ |
| G-46 minimal-tier ORB override | Block §2.2:178 minimal column "`8` = `PSQSize/2` (**tier override, ADR §20 G-46**)"; §2.4 / §2.6 / §7; PSQ §0:27 / §8:381; Parent §3.1 #2 / §6 | ✓ (PSQ §2:99 "4 scaled" literal contradicts — MEDIUM) |
| G-47 gates 1/2 ruled + Gate 4 scoping | `tools/diag/wrow_census.py`, `open_flag_census.py` exist and run; Block §7:616–617 acceptance rows; Parent §1.2b 28-row census | ✓ (tools exist; Gate 2 itself FAILs — see M-NEW-3) |
| G-48 VLQ held until echoes land | VLQ §3.2/§3.4:94 "the entry, **and with it `lq_idx`, is HELD — not freed, not recyclable**"; MB §3.1 #1; Block §0 I19; Replay §1.1/§3.5 | ✓ |
| G-49 below-`vstart` via `old_vd` init | MB §3.2 #1 (vacuous completion = whole-register init from `old_vd`) + §3.5 (no-access STANDS, no-value-write STRUCK); LoadUnit §3.1a #1/#4; Block §0 `vstart` case 2 / §3.5(b) / §7 | ✓ |

**Older-ruling amendments in this delta:** §6 NSQ head-priority supersession
marker present and consistent; §14 G-7 (superseded in part by §20 G-10/G-30)
and §14 G-10 (superseded by §15 R1; M2/G-1 amendments noted) consistent;
§15 R2 (G-12/G-21) and §15 R3 (CORRECTED to §2.3) consistent. One
contradiction: **M-NEW-1** (§16/§17 g-V6 vs §20 G-49), see Part C.

---

## Part B — Prior-findings re-verification (10-08 review)

| 10-08 finding | Verdict at HEAD | Evidence |
|---|---|---|
| H-A §15 R3 body vs Homes | **FIXED** | ADR:175 "update Block ~~§2.2~~ **[CORRECTED: the update target is §2.3, not §2.2]**/§2.3/§2.6", matching Homes "Block §2.3/§2.6" |
| H-B `kill_real_complete` | **PARTIAL** | Identity FIXED (Replay §2:89 entry stores `cluster_id`/`iq_local_id` from `generation_alloc`, G-34; LRQ §3.5 fires `fu_real_complete` itself). Routing residue: Parent has no W-row for `kill_real_complete` (only identity-use mention in W6a:60); Block documents it only inside the `fu_real_complete` CallerIfcCL row (§3.1:302). Gap now closed by ruling (status.md records G-34 application; LRQ §8:258 no open item), not by a report note — the "unreported gap" half is moot |
| M-1 M4 tuple propagation | **PARTIAL** | Port rows FIXED everywhere: Block §3.5(a) both ports, Parent W2:55, ReadOperand §1.4:87–92, StoreUnit §1.1:54, VectorLSQ §1.1:47/48, LoadUnit §1.1 — all carry full `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`. Block:377's two false claims struck. Residue (LOW): StoreUnit §0:16 and §8:261 restate only the 6-field shape, contradicting the normative §1.1 row in the same file |
| M-2 G-11 "freed at this very accept" residues | **STILL PRESENT** | StoreUnit §0:16, §1.1:54, §8:261; Parent W2:55; Block §7:621 (self-contradictory within one sentence: "already freed at that accept" + "freed when the instruction's last sibling is done"); LoadUnit §8:307 tombstone quoting the rejected form. Re-pointed G-11 frees per-instruction `ls_insts[rob_idx]` at the LAST sibling's accept (VectorLSQ §3.2 #4). Two StoreUnit sites also still name the deleted `uops[]` table |
| M-3 PSQ §3.8 M1-falsified tail | **STILL PRESENT** | PSQ:257 "the one condition that covers **both** the TLB-miss store and the ORB-evicted store, **since an addr-unknown store has no PSQ entry yet and is therefore outside the PSQ exactly like an ORB-resident one**" — verbatim the M1-falsified sentence, in the same bullet that correctly states the M1 form. Internally inconsistent |
| M-4 RAW W4a/W4b attribution | **STILL PRESENT (worse)** | RAW:221 "the two PSQ-side RAW-fire **port attributions** ride **W4a**" vs Parent:79–80 (W4a = DTLB re-issue only; W4b = both PSQ RAW fires) and RAW:109 itself ("Site 2 (**W4b**, PSQ §3.6 promotion)", "Site 3 (**W4b**, PSQ §3.9 deferred)"). RAW:221 now contradicts both the Parent and RAW's own §3.3 |
| M-5 / B-1 RAW `sta_done` conjunct | **STILL PRESENT** | RAW:19 + RAW:65 lack the conjunct; `grep -c sta_done` in RAW = 0. Q5 extension: Parent:169 and Replay:54 also drop it (see Q5-D1) — B-1 now spans 4 sites |
| M-6 identifier collisions | **PARTIAL** | Rule FIXED: ADR:266 ID NOTE covers "§14's closure-review family **G-1…G-13** and §20's five/four-review family **G-1…G-40**", plus "[g-20] vs §20 G-20", rule "Every citation must carry its section prefix". Residue (LOW): no gate enforces it; bare `G-n` still occurs in prose |
| M-7 G-7/G-8 registration | **STILL PRESENT** | Homes exist (ReadOperand §1.4:84 / §3.5:417; WriteBack §1.2:63). status.md:2683 registers the gap itself but names no owner and no blocking batch; CONTEXT.md has 0 hits for `§20 G-7`/`§20 G-8`; no Block §8 row |
| M-8 status.md counts | **PARTIAL** | "fourteen rulings G-1…G-14", "Homes 9→23", "19 in total", "9→28" still exist verbatim — but only inside dated 2026-10-08 historical log entries (accurate when written), now superseded by later Current Focus entries (G-41..G-49, Gate 3 clean=72). Residue (LOW): no "historical/superseded" marker, so a count-grep still surfaces stale numbers |
| L-1 WriteBack §2.15 cite | **STILL PRESENT** | WriteBack:63 + :969 "LSQv2 Block §2.15's shared vector-dispatch budget"; Block §2 has only §§2.1–2.6; `VLoadPorts` lives at Block §2.3:223 |
| L-2 M4 premise in ADR | **STILL PRESENT** | ADR:229 "the shape lives in the VectorLSQ `uops[]` record — **which §14 G-11 frees at the very `execute_vec_load` accept that needs it**." `uops[]` deleted (→ `ls_insts[]`); G-11 re-pointed to last-sibling accept. Ruling + Homes correct; premise describes a deleted table + old free semantics |
| L-3 Parent test-row assertion | **PARTIAL** | Contract exists at Parent §8 [g-7]:278 ("**Contract: `== 0 ⟺ `rdy()` refuses one more scalar store.**"); test row Parent §6:265 still lacks the assertion (`publish == 0` = 0 hits in Parent) |
| L-4 Block §7 `LqIdxW` citations | **STILL PRESENT** | §8's "Block:143/593(×2)/689/696(×2)" stale; actual Block occurrences at 149/658/754/761 (4 lines, naming/strike/sweep notes, non-normative). §7(c) "RAW:37" citation VERIFIED (RAW:37 is the widths line) |
| L-5 MB §3.1 #1 I19 presentation | **FIXED** | Block §0 I19:82 lists `lq_idx`, "TAGGED LIFETIME-PROTECTED by ADR §20 G-48"; MB §3.1 #1 "Block I19 lists `lq_idx` as a lifetime-protected reference" + "both follow-ups are discharged"; FLAGGED text struck |
| L-6 counts + Block:49 cell | **PARTIAL** | "21 rulings" text gone. Residue (LOW): Block:49 cell still 6,349 chars (never split; BLK-1 carve-out content present and accurate); §20 header "63 bullets" undercounts 72; Status line enumerates §20 only through "G-23…G-40" (omits G-41..G-49) |
| L-7 §20 header / Status line | **PARTIAL** | Literal "nine rulings G-1…G-9" gone (0 hits). Same defect class recurred: see L-6 residue (§20 header "63 bullets" vs 72; Status omits G-41..G-49) |

Net prior-review: **3 FIXED (H-A, L-5, plus B-2/B-3/B-7/G-12 confirmed still fixed
from the 10-07 set), 1 PARTIAL-to-substance (H-B), 5 PARTIAL, 8 STILL PRESENT
(M-2, M-3, M-4, M-5/B-1, M-7, L-1, L-2, L-4).** None regressed from FIXED to
present except by the new rulings' additions (see Part C).

---

## Part C — New findings

### HIGH

**H-NEW-1 — Probe-skip gate: producer declared, consumer missing, timing
incoherent.** LoadUnit declares the port and the assert: LoadUnit §1.2:70
"`probe-skip decision` | DTLBProbeCL (E3 / Block §5.3) | `(tag, skip)` | s1,
with the classification — `skip = ¬isCacheable`; zero `VAProbeReq`
observable for skipped accesses (I3 check)"; §3.2 #2:133 "Probe-skip: assert
`skip = ¬isCacheable(memory_type)` to DTLBProbeCL (Block §5.3 slice;
observable zero `VAProbeReq`, I3)." DTLBProbeCL has no `skip` input, issues
the probe unconditionally, and disclaims the port: DTLB §1.4:73
"`dcache_va_probe_req(tag, vaddr)` | — | Speculative L1 probe with VA (cycle
N, no refill)"; §3.1:110 "Send speculative L1 probe:
`dcache_va_probe_req(tag, vaddr)`"; §3.5:237 "**Out of §20 G-6's scope lock —
declared by a consumer, absent here, not realised by this pass.** The
`probe-skip decision` port `(tag, skip)` … and E3's `memory_type` on
`VAProbeReq`/`VAProbePA` … Both are ruled and consumed elsewhere; §20 G-6
names neither, so this file neither realises them nor supersedes them."
Block §5.3 assigns the mechanics to DTLBProbeCL, so "consumed elsewhere"
is circular — no file implements the gate. **Timing incoherence:** the skip
fires at s1 "with the classification", but the probe fires at translate-req
accept (cycle N) — one cycle *before* the `memory_type` the skip is computed
from arrives. As written, the mechanism cannot deliver its own observable.
Architect must pick one: probe-after-classify (loses speculation), a VA-side
pre-check, or a restated observable (probe fires, response dropped). Blast
radius bounded (a speculative probe is non-mutating), but the I3 observable
is unimplementable as written. **HIGH** (architect decision needed).

### MEDIUM (new)

**M-NEW-1 — ADR g-V6 contradicts §20 G-49.** ADR:190: "**g-V6 — a
below-`vstart` re-issued uop SKIPS the value write** (scoreboard-ready edge
only; the destination is already correct from the first execution…)" with
only G-15/G-15a notes. ADR:346 (G-49) strikes exactly that half ("g-V6's
no-value-write half is struck", premise "already correct" false under
renaming). The g-V6 bullet carries no G-49 marker, and G-49's `Homes:` omit
the ADR g-V6 bullet. A reader of §16 gets the struck rule. Spec homes (MB
§3.5, WriteBack §3.4) carry G-49 correctly, so the mechanism is not lost —
the ADR contradicts itself. Fix: strike/annotate ADR:190's first sentence per
G-49 and add ADR g-V6 to G-49's Homes.

**M-NEW-2 — `status.md` Open Issues register stale in bulk; one entry
factually false.** The 2026-10-09 entries (18-blocker list, 3-blocker list,
§8/registration gaps, architect spec-gaps, `field_idx` symmetry,
gate-hardening, `VectorLsIqSize`, section-level `Homes:`) are still listed
OPEN with no RESOLVED markers, though G-23..G-49 + C1 closed nearly all
(B1 M4 tuple → C1; B2 G-1 two-branch → G-1 third branch; B3/B4/B8 → G-23;
B5 → G-18 gate; B6 → G-25; B7 → G-27/G-28; B9 → G-30; B10 → G-29;
B11 → G-41; B12 → G-36; B13 → G-37; B14 → G-38; B15 → G-33; B16 → G-32;
B17 → G-27 corrected to 22; `kill_real_complete` identity → G-34; LRQ
`scheduled` → single rule; RAR contradiction → G-37 split). On the 10-08
review's 4 live items: (1) gate-hardening TODO — still listed; moot in
outcome (Gate 3 parses 72 = 72 bullets) but the exit-2 assert was not
verified in tool source; (2) `VectorLsIqSize` numeric default — **honestly
still open**; (3) section-level `Homes:` verification — **honestly still
open** (gate is file-level); (4) `field_idx`/`chunk_idx` symmetry —
**STALE/FALSE**: the Open Issue still says the load port lacks the pair and
it is "not ruled", but M4-as-amended + the C1 application put the 8-field
tuple on `execute_vec_load` (Block §3.5(a), LoadUnit §1.1). The register
needs a RESOLVED pass for the G-23..G-49 closures.

**M-NEW-3 — Block §7 Gate 2 acceptance row false as a tool verdict.**
Gate 2 FAILs (`rows=28 ok=1 mismatch=17 unresolved=10`), contradicting
Block §7:617, which states Gate 2 "reports `mismatch=0 unresolved=0`
(exit 0)". Spot-check of the 17 mismatches supports the commit/status
reading that they are the documented limitation class (Action-cell prose
bleed, e.g. W13 order 3 parent tokens `canWB, free_credits…`;
argument-vs-signal naming, e.g. W13 order 6 parent `rob_idx` vs callee
`ic_squash_rob_idx`), and Block §7 carries no residual note (0 "essay"
hits). But the gate cannot prove no real seam hides among the 17. Either
the row must carry the residual qualification or Gate 2 must be fixed to
compare payloads, not Action-cell prose. Same class as 10-08 Part D: gate
verdicts in messages ≠ tool verdicts.

**M-NEW-4 — PSQ §2:99 gives two ORBSize values for the PSQSize=16 tier.**
PSQ:99: "Value ruled: `ORBSize = PSQSize/4` … — 16 parity / **4 scaled** —
… with the minimal-tier override `ORBSize = PSQSize/2` = **8**". PSQ:27
uses "PSQSize = 64 parity / 16 scaled", i.e. "scaled" = the PSQSize=16 tier
— so the same row assigns that tier both 4 and 8. If "scaled" instead means
Block §2.4's VLEN tiers, 4 contradicts Block's 32/64. Either reading, "4
scaled" is wrong. An implementer following 4 gets minimal pool 20 < 22,
violating the G-27 dispatch-bundle bound that G-46's override exists to
satisfy. (PSQ §0:27, §8:381, Block §2.2:178 all correctly state 8.)

**M-NEW-5 — Block §3.1 `alloc_tlb_txn` routing sentence vs G-19.**
Block §3.1: "Routing: StoreUnit STA **s0** → PSQ on the parent's **W4
family** — the same edge class as `write_addr`". G-19 rules a **direct**
StoreUnit→PSQ callee, explicitly **rejects** "a new parent W-row (adds a hop
and a cycle…)", and says "Block §3.1 only if the edge crossed the block
boundary — it does not". The Parent file contains **0** occurrences of
`alloc_tlb_txn`. The callee signature/alloc semantics in the row are
correct; the transport attribution invites the rejected parent-hop routing.
(Caveat: if "W4 family" is read as pattern-only, downgrade to LOW.)

**M-NEW-6 — `kill_real_complete` still has no W-row (H-B routing residue).**
Parent's only `kill_real_complete` hit is the identity-use mention in W6a:60;
no W-row has source=LRQ, signal=`kill_real_complete`. Parent §1.3
CallerIfcCL list includes `fu_real_complete`/`fu_early_complete`/`fu_nack`
but **not** `kill_real_complete`. Block documents it only inside the
`fu_real_complete` CallerIfcCL row (§3.1:302). Scope note: the W-table's
coverage of ADR 0033 signals is partial generally — only W15 carries
`fu_real_complete` (vector MB path); scalar LoadUnit `fu_real_complete`
likewise has no W-row. So this residue hinges on whether the W-table is
meant to route CallerIfcCL signals at all; if not, downgrade to LOW.

**M-NEW-7 — VectorLSQ G-42 gap: squash stated as eager kill/free.**
VectorLSQ §1.1:40 "`squash` row: whole-record kill of flushed uops (kill
precedes any further effect)"; §3.5 #1:132 "**whole-record kill** — the
record frees"; §6:190 "`test_squash.py`: a range match frees **exactly
one** record". Zero occurrences of "G-42" in the whole file. ADR §20 G-42
rules squash = mark-and-drain ("semantics 'mark' not 'free'") and requires
"Block §7 + each child §6 (`test_mark_drain.py`)". Bounded: the `ls_insts[]`
record holds no credits and no frontier reads it, so eager free is
observationally equivalent to mark-then-free — but the text contradicts the
set-wide doctrine and the §6 test obligation is unmet. Fix by converting to
mark semantics or recording an explicit exemption. (Note: ADR G-42's
enumerated squash-row homes name VSQ/VLQ/PSQ/LRQ/RAW/RAR/MB/StoreSetCL/
LoadUnit/StoreUnit but not VectorLSQ — the "each child §6" clause is what
covers it.)

**M-NEW-8 — `[dst-init-edge]` still unwired: no port/W-row carries the G-35
`dst_initialised` set from MB to VLQ.** VLQ §8:206: "the **port/W-row that
carries that set from the MB to this ledger does not exist yet** (the MB's
current W5 edge is the per-uop `mark_committed`, which fires at completion,
not at first arrival). The MB family's pass names the edge (its §1.2/§3)."
MergeBuffer's pass does not name it: MB §1.2 has no such port (only
`create_vec_load`, VLQ mark, `mb_free_count`); MB §3.1 #2 merely asserts
"The VLQ records whether the destination has been initialised (the flag's
home is VLQ §2 — not this block's…)" with no write port; no Parent W-row
carries it. Bounded: the flag has no named consumer anywhere, and MB's
per-element bitmap remains the mechanism-level first-arrival detector — but
a G-35 bookkeeping edge explicitly recorded as owed is still open after two
audit rounds.

**M-NEW-9 (Q5-D2) — Cflow-coalescing kernel stated in full twice, flow
table a third site.** LoadUnit §3.1a #1–2: participation set + "coalesce by
**line membership**, not address contiguity" + "bank conflict … SPLITS into
a new cflow — cflows-per-(uop,line) = max bank multiplicity". StoreUnit
§3.1a:121 re-derives the same participation bound ("`[uop_idx·(VLEN/EEW),
(uop_idx+1)·(VLEN/EEW))` as the third term"), plus its own G-12
zero-participation arm and G-32 two-place clip; LoadUnit §3.1a instead
carries a G-32 ordering guarantee — the two sections already cite
*different ruling subsets* for the same kernel. VectorLSQ §3.4:118: the
flow `k` ↦ address table, self-described as "**consumed by Vector-STA/LDU
at cflow formation**". Block §0 cflow row + ADR §1: the kernel a fourth/fifth
time. The kernel is the architect's core mechanism; two full statements + a
table is the highest drift-risk kernel in the set. **Merge:** VectorLSQ
§3.4 owns the whole kernel; Block §0 cflow row becomes a pointer +
one-line shape; LoadUnit/StoreUnit §3.1a keep only side effects (LoadUnit:
LRQ birth + generation gating; StoreUnit: PSQ alloc + credit release +
G-12/G-32).

**M-NEW-10 (Q5-D3) — Frontier→consumer mapping restated 4×, one site
disagrees.** Block §3.6:409: "`st_addr_ready` → **`C_MA`** … **and `C_ST`'s
residual address-visible half**" vs Parent §3.4:167: "those gates do **NOT**
wait on this frontier — `C_ST` … wait[s] on `drain` … **this frontier's gate
consumer is `C_MA` alone**" (BLK-01 split) vs Replay §3.2:50–60
frontier→cause table (agrees with Parent; its `data_ready` row explicitly
says the definition "**is Block §0's / §3.6's … and is CITED here, not
redefined**") vs RAW §1.4:64–65 (frontier inputs, "read, not owned"). Three
sites agree C_ST is drain-only; Block §3.6:409 reads as a stale pre-BLK-01
remnant, and it contradicts Block §6.2:540 ("`C_ST`'s `drain_frontier ≥
sq_snap` requires only strictly-older stores to have drained") and
Replay:53. **Merge:** Parent §3.4 owns the consumer table; Block §3.6:409
conforms to it (delete the C_ST residual half); Replay/RAW keep their
cite-don't-redefine form.

**M-NEW-11 (Q5-D4) — CONTEXT.md term records are a third normative home.**
ADR 0043 header (ADR:5–7) declares: "**The normative record is §12–§20
plus the `CONTEXT.md` term records**." So the same rules are normative in
three places: cflow def (CONTEXT:592 ≈ ADR §1 ≈ Block §0:33); forwarding key
(CONTEXT:607–609 ≈ ADR §4 ≈ PSQ §0:18); `kill_real_complete`
(CONTEXT:981–983 ≈ ADR §20 G-34 ≈ Replay §1.3:71); five frontiers
(CONTEXT:684 ≈ Block §0:80 ≈ Parent §3.4:160). CONTEXT also carries
struck-through superseded wordings alongside live ones (e.g. CONTEXT:616
"~~retires/frees~~", CONTEXT:640 struck UnalignQueue). **Merge:** strike
"plus the CONTEXT.md term records" from the ADR's normative sentence
(CONTEXT becomes grill record + pointers), or reduce CONTEXT LSQv2 terms to
one-line pointers to ADR/spec homes. One normative home per rule.

### LOW (new; carried LOWs are in Part B)

- **L-NEW-1 (PSQ Q2-B):** PSQ §6 `test_drain.py` row (:315) carries a
  stale unqualified line-index claim ("every store **drain** request
  presents `is_frag1 = 0` … a store `translate_req` presents the cross-line
  LINE INDEX instead, **asserted in `test_stale_nack.py**"). Under G-31 the
  PSQ re-issue `translate_req` presents 0; only StoreUnit's *initial* pair
  carries the line index. The cited `test_stale_nack.py` row (:319) now
  asserts the opposite. Needs the G-31 qualifier (cf. correct §7 R4 row,
  PSQ:346, attributing the line index to "StoreUnit §1.2/§3.1 #3").
- **L-NEW-2 (PSQ Q2-C):** PSQ §2:91 stale M5/G-9 parenthetical ("two
  cflows of one vector uop share `idx` and **differ in one `is_frag1`
  bit**") vs PSQ §1.3:63 ("two cflows of one vector uop **return
  indistinguishably**"). Under G-31, vector cflows' re-issues all present
  `is_frag1 = 0`; the "differ" claim was true only under the superseded
  M5/G-9 line-index use. Conclusion (tag cannot identify) still holds;
  justification stale.
- **L-NEW-3 (PSQ Q2-D):** PSQ §0 header's §20 list and §7 ledger omit the
  four-review PSQ homes. §0:9 names G-23/G-25/G-26/G-31/G-32/G-46 but not
  G-27/G-28/G-29/G-30/G-38/G-42; §7 ledger has no rows for
  G-23/G-25–G-32/G-38/G-42. Mechanisms present in body; checklist staleness
  only.
- **L-NEW-4 (G-30 PSQ half):** PSQ keeps `xlate_epoch` (:121) and states
  epoch-checked matching + "an epoch-stamped response can never be consumed
  by a pre-invalidation re-issue" (§3.9), but never states the mark-advance
  itself (`state_tlb_walk_epoch` = 0 hits in PSQ). The "retargeted to the
  mark path" half of the ADR's PSQ home is unstated; it lives at Parent W16
  / DTLBProbeCL.
- **L-NEW-5 (G-38/G-41 home citations):** ADR's "Block §3.2" (G-38)
  resolves to E1 snoop, not the fan-out contract (§6.6); "RAW §1.4" (G-38)
  carries no G-38 text (landed in RAW §0/§1.1/§3.2); "Block §2.1" (G-41)
  is vector geometry, not the dcache rows (§3.1). Content landed in all
  three cases; pointers don't resolve.
- **L-NEW-6 (G-23 heads):** Replay §2:83, RAR §2:68, LoadUnit §2:98,
  RAW §2:73 still use the plain `Written by` head, vs Block §0 I20's
  set-wide "`Set / cleared by`" convention and the §7:594 sweep claim.
  Hedged honestly: ADR G-23's `asserts:` ban only `Written by (single
  writer)` / `Written when` (neither present); doctrine content (rows name
  setters + clearers) present in all three files. Head-only nit.
- **L-NEW-7 (G-16/G-20 trailing Homes):** ADR §20 G-16 and G-20 list in
  trailing Homes `RAR §1/§2`, `Parent §1/§3`, `DTLBProbeCL §1` (G-16),
  `LRQ §1/§2` (G-20). Grep: zero `G-16` hits in Parent; zero `G-16`
  hits in DTLB §1 (G-16 lives at DTLB §3.1); zero `G-16`/`G-20`/`epoch`
  hits in RAR. All *primary* Homes state the rulings. Likeliest reading:
  trailing lists are extractor mention-lists, not normative section homes.
  Needs one architect confirmation; no mechanism gap either way.
- **L-NEW-8 (G-25 VSQ home):** Zero occurrences of "G-25", "standing",
  or "exchange" in VSQ, although ADR §20 G-25 names VSQ §0/§6 as homes.
  Mechanism stated at PSQ §3.6:230 and Block §7:596, with PSQ §6
  `test_orb.py`. Citation/test gap only.
- **L-NEW-9 (M-2-family shorthands):** VectorLSQ §0:10 ("the load record
  frees at `execute_vec_load` accept") and §3.2 #2 ("its G-11
  free-at-accept is unobstructed") omit the "last sibling" qualifier
  (normative §3.2 #4, §4, §8 #1 state LAST correctly). LoadUnit §0 header
  ("G-11 (the load uop record frees at `execute_vec_load` accept)") keeps
  the old per-uop framing + missing qualifier (normative §3.1a #4 states
  LAST correctly). LoadUnit §3.10 states G-30's content but never cites
  the "G-30" label.
- **L-NEW-10 (G-43 qualification):** LoadUnit §3.1a #4 ("Re-issued cflows
  re-write idempotently … value-identically") and §1.2 beat row ("a
  duplicate write to an already-valid element is legal and value-identical")
  state value-identical re-write unqualified. Under G-43, value-equality
  is test-layer and cacheable-scoped; NC re-writes are last-write-wins by
  rule (MB §3.1 #3 states the split). Bounded: G-44 makes the NC re-issue
  unreachable in the ordinary pipeline.
- **L-NEW-11 (G-33 `LQIdW` in MB):** Zero occurrences of "LQIdW" in MB.
  MB §3.1 #1 calls `lq_idx` "a recycled ring index (`VLQSize` positions
  over monotone extended counters)" — consistent with extended width but
  never names `LQIdW = IdxW(VLQSize) + 2` (VLQ §2/§4, Block §2). MB's
  stale-filter equality is width-independent, but the arbitration tie-break
  (§3.2 #6, "ascending `entry_id`") is width-sensitive under VLQ wrap.
  Bounded: only completion-order fairness among siblings.
- **L-NEW-12 (PSQ `data_only` derivation):** PSQ §2 carries no stored
  `data_only` field — data-only-ness is a derived predicate, used e.g. at
  PSQ §3.6 eligibility `¬data-only` — but PSQ never states the derivation
  behind G-23's `data_only => set` assert.
- **L-NEW-13 (Gate 4 "22/8" arithmetic):** `e2a390fdcb` claims Gate 4
  "clean=22/8-failures"; 22+8=30 does not reconcile with the 27 rulings
  carrying asserts (18+9). Possibly counts predicates, but no record says
  so.
- **L-NEW-14 (audit tallies, no record file):** `cc583ea9d5` ("12 coherence
  breaks (3 severe), 12 unaddressed, 16 partial") and `004886cdf8` ("fix
  all 18 findings (9 coherence + 9 coverage), three high") are consistent
  with status.md prose but backed by **no audit record file** — the counts
  live only in the message + status prose. Same unverifiable-count class as
  10-08 Part D.
- **L-NEW-15..21 (Q5-D5..D10, D15 — duplication LOWs):** see Part D for
  full entries: W-row/port edges 2–3× (D5); G-42 restated ~10× (D6);
  `drained` formula triplicated (D7); credit accounting 4+ places (D8);
  Q36 restatement (D9); squash vocabulary (D10); Homes dual-index (D15).

---

## Part D — Q5: Duplication / redundancy

Method: grep-driven across all 15 `LSQv2_*` specs + ADR 0043 + CONTEXT.md.
A pointer ("see PSQ §3.8") is not duplication; a full re-statement of a rule
is. Verdict per candidate: INTENTIONAL restatement with a named home
(acceptable) vs TRUE DUPLICATION (defect).

### Duplication candidates (ranked strongest first)

**Q5-D1 — (d) Visibility wording diverges — folded into B-1 (MEDIUM).**
Block §0:81 (I18, canonical): "an older store that is **neither
(`sta_done` ∧ PSQ-resident ∧ its RAW check complete) nor drained**";
Block:417 agrees. Parent:169: "(“an older store **neither
PSQ-resident-and-check-complete nor drained**”, subsuming addr-ready)" —
**no `sta_done`**. Replay:54: "an older store that is **neither
(PSQ-resident ∧ check-complete) nor drained**" — **no `sta_done`**. If
"PSQ-resident" is read as the per-uop `cflow-resident` universal ("all
cflows PSQ-resident", PSQ:184), it is *vacuously true* for a zero-cflow
pre-STA store — and "check-complete" likewise vacuous (Block:255) — so the
Parent/Replay shorthand reads as *visible* and the store passes, re-opening
exactly the M1 vacuity hole I18's `sta_done` was added to close. If read
existentially it holds. The shorthand admits both readings. **TRUE
DUPLICATION with wording drift — MEDIUM** (bounded: the frontier value is
computed once by the parent, and RAW consumes the value via
`is_before(visibility_frontier, …)` at RAW:92/102, so no live divergence
today — but an implementer working from Replay/Parent alone could
reintroduce M1). **Merge:** Block I18 owns the definition; Parent:169 and
Replay:54 delete the definitional clause and cite I18 + the frontier value.
(RAW:19/:65 are the B-1 sites in Part B; this candidate adds Parent:169 and
Replay:54 — B-1 now spans 4 sites.)

**Q5-D2 — (c) Coalescing kernel — M-NEW-9 above (MEDIUM).** See Part C.

**Q5-D3 — (a) Frontier→consumer mapping — M-NEW-10 above (MEDIUM).** See
Part C.

**Q5-D4 — (a) CONTEXT triple-homing — M-NEW-11 above (MEDIUM).** See
Part C.

**Q5-D5 — (a) Every W-row / port edge specified 2–3× (Parent W-table +
caller row + callee row) — TRUE DUPLICATION, LOW–MEDIUM → LOW.** Example
`generation_alloc`, all three **agree** today (payload incl. G-34
`{cluster_id, iq_local_id}`, bound `≤ MaxFlowNum`): Parent W6a:60 |
LoadUnit:71 (caller) | Replay:40 (callee). Same pattern for
`forward_query` (Parent W3:57 + PSQ:43), `write_addr` (Parent W4 + PSQ:41),
`enqueue` W6b (Parent + LoadUnit:76 + Replay). Agreement today is good,
but the pattern already charges amendment cost: the G-34 pair had to land
identically in all three `generation_alloc` rows. **Merge:** callee §1.1
owns each payload; the Parent W-table becomes an index (W# + callee
pointer + one-line purpose); caller rows reduce to a pointer.

**Q5-D6 — (a) G-42 mark-and-drain restated ~10× — TRUE DUPLICATION, LOW.**
Block:611 ("§6.6 restates the fan-out contract"), Parent §3.2:119
("parallel MARK deliveries, not an ordered walk"), Parent §3.4:163 (skip
term: "a **marked** entry never holds a frontier"), RAR:99–102, RAW:100–103
("the mark IS the death sentence"), Replay:156, VSQ §3.3, VLQ §3.4,
MergeBuffer:99, LoadUnit:76. All agree. **Merge:** Parent §3.2 owns the
fan-out contract (mark semantics + skip term); every child keeps only its
W13 order # and its per-structure mark predicate, citing Parent §3.2.

**Q5-D7 — (a) `drained` formula triplicated — TRUE DUPLICATION, LOW.**
Block I18:81: "`drained` being **`sta_done ∧ (link list empty ∧
ORB-empty)` with the zero-cflow placeholder carve-out (ADR §20 G-2)**";
Parent:168: same formula; Parent:169 + PSQ:54: same formula again. PSQ:59:
"The drained fact feeds the VSQ FREE, not the VSQ retire" (the one
statement of *consumption*, not definition). Agree today; the G-2 carve-out
is subtle enough that drift would bite. **Merge:** one definitional home —
PSQ §3.8 (the producer, which also owns `sta_done`) or Block §0; all other
sites cite it.

**Q5-D8 — (a) Credit accounting restated in 4+ places — TRUE DUPLICATION,
LOW.** Block:254 (single-owner credits: "exactly ONE storage site — the
PSQ's `free_credits` FF"; "every mutator is PSQ-side") + Block:39
(`PSQCredits` row) + Block:696 (R1: "the PSQ computes `credit_return`");
PSQ:98 (`free_credits` row); Parent §3.1 #2 + §3.6 rule 2 (shared-`avail`
balance, G-27) + Parent:285 (`[g-20]` closure). Positive counter-example:
LQSupport:140 explicitly says "**The `PSQCredits` counter is not here**
… credit arithmetic lives with … the **PSQ**" — the cite-don't-restate
pattern. **Merge:** PSQ owns the mutator list; Block §0 keeps its one-line
single-owner statement; Parent cites PSQ for the mutators and keeps only
the admission-conjunction logic.

**Q5-D9 — (a) Q36 early-compensation rule restated 3× — TRUE DUPLICATION,
LOW** (producer split INTENTIONAL). LoadUnit §3.8:197: "ONE compensating
`fu_real_complete` per early — fired at the cflow's **final completion OR
kill**, **deduped by the LRQ entry**"; Replay §3.7: same rule; Parent:151:
"early-completed cflows get the entry-deduped compensation" (third
restatement). Producer partition intentional and disjoint: LoadUnit §3.8
fires at s3 final completion / with-pass kill (vector cflows excluded);
Replay §1.3 `kill_real_complete` fires the **no-pass** kill compensation;
MergeBuffer §1.1/§3.2 fires the **vector per-uop** `fu_real_complete`
(G-45 re-base at MB:247). **Merge:** Q36 stated once (Replay §3.7, the
dedupe-bit owner); LoadUnit §3.8 and Parent:151 cite it.

**Q5-D10 — (d) Squash vocabulary: "squashed / marked / flushed / killed"
for one predicate — TRUE DUPLICATION / reverse risk, LOW.**
MergeBuffer:99 mixes three verbs in one sentence: "MARK every slot whose
`rob_idx` is in the **squashed** instruction range … the **flush** test is
this **marked**-range membership". Replay:156: "**flushed** range" |
RAR:29: "**marked** instruction range" | Parent W13: "mark deliveries" |
LoadUnit:155: "**MARKED** range" | Block:569: `ic_squash(squashed_num, …)`
(port name). Post-G-42 the canonical verb is *marked*, but children still
say *squashed/flushed* for the same membership test. **Merge:** Block §0
glossary owns the verbs — *marked* = post-G-42 state, *squash* = the
event/port name (`ic_squash`, `squash_cancel`), *kill* = pass-drop, *flush*
retired except the RAR `flushAfter` cause name; all children use *marked
range*.

**Q5-D15 — Homes clauses: INTENTIONAL indexing, dual-index caveat — TRUE
DUPLICATION of the routing map, LOW.** ADR carries the forward index: raw
grep finds 118 bold `**Homes:**` in ADR 0043 (several are meta-mentions, so
clause counts depend on scoping; the 10-08 scoped census of 101 is not
contradicted). Specs carry back-pointers, not duplicate clauses (Block §6
bullets: "this spec's homes are §X"; PSQ:100/130 carry the only 2 bold
`**Homes:**` in the spec files); Block §8's "Where this spec states it"
tables (§12/§15) are a *second* routing index (ruling → Block site)
alongside ADR Homes (ruling → all sites). Each clause is a one-line routing
pointer, not a re-statement of a rule — **INTENTIONAL indexing**. Caveat:
two indexes of the same mapping can diverge, and already have once (10-08
H-A: §15 R3's ruling body vs its Homes). **Merge:** one canonical routing
index (ADR Homes clauses); Block §8 tables become generated/pointer rows,
not a second hand-maintained index.

### Intentional splits — correctly kept (no defect)

- **Q5-I1 — `retire_ready` vs `visibility`: near-identical folds.**
  Parent:170: "`retire_ready` … **It is `visibility_frontier` minus the
  drain conjunct**"; Block:414: "**It is deliberately NOT deduplicated
  with `visibility`** … `visibility` is the RAW registration/release key
  and carries the `¬drained` escape, `retire_ready` is the head-walk gate
  and carries the settled escape." Different escapes, different consumers
  (RAW release vs ROB-head walk); merging would conflate them.
  Suggestion (not a defect): name the shared predicate once in Block §0
  (e.g. `store-visible(uop) := sta_done ∧ resident ∧ check-complete`) so
  the two frontiers differ *only* in their escape term.
- **Q5-I2 — ORB vs NSQ: two overflow buffers.** ORB (PSQ): post-STA
  cflows *with* address+data awaiting a drain slot; "the ORB has **no
  D-Cache interface**" (PSQ:21). NSQ (Parent §3.6): pre-STA vector-store
  uop halves *without* addresses, parked for credits. Different
  timing/class/contents/owners; Block:419–420 assigns each exactly one
  spec home. Shared free-list/linked-list/VSQ-order structure is reuse of
  a pattern, not duplication of a rule.
- **Q5-I3 — VSQ vs VLQ: parallel per-uop ledgers.** VSQ §3.2 (retire walk
  + R4 FREE/DEALLOC + §3.6 barrier placeholders + credit linkage) vs VLQ
  §3.3 (completion-driven dequeue + §3.5 `pop_by_retire_pos` compat sink);
  different keys (`vsq_id` vs `lq_idx`), different liveness. Structural
  symmetry, not duplicated rules.
- **Q5-I4 — RAR vs RAW: parallel CAMs.** Opposite directions: RAR §3.4
  violation query (store-time registration, checks loads) vs RAW §3.3
  store-side detection (load-time registration, checks stores); different
  CAM widths (16-bit vs 24-bit partial-PA, Block:173–174); different §3
  structures. Shared CAM/FreeList machinery already deduped via LQSupport
  (RAR:26/76 cites LQSupport §1.1/§3.1; LQSupport:24). Their one
  duplication is the shared W13 order-4 squash row (RAR:44, RAW:46),
  folded into D6.
- **Q5-I5 — Homes indexing** (see D15): intentional indexing; caveat is
  the dual-index divergence risk.

### Discrimination checks (examined, no finding)

- Two pointers, same frontier: VSQ retire pointer (walk cursor) vs
  `retire_ready_frontier` (published gate) are different objects;
  `ld_wb_ptr` (RAR:101) is the VLQ writeback pointer, not a second retire
  pointer; `sq_empty` has a single derivation (Parent:176, cited by
  Block:408).
- Two credit paths: `avail` (Parent §3.1 #2/§3.6) is a combinational read
  of `free_credits` plus within-bundle subtraction, not a second counter;
  `storesInFlight` vs `free_credits` are different quantities.
- Two gates, same info: `C_SMF`'s wake (`drain ∨ visibility`, Parent:168)
  vs `C_ST` (drain) + `C_RAW` (visibility) differ in granularity/scope.
- DTLB tag: DTLBProbeCL §0 restates the tag encoding but explicitly
  carries "no local width definition," deferring to Block §2.1 — the
  cite-don't-restate pattern the rest of the set should copy.
- TestbenchInjection vs per-spec §6: different layers (harness
  obligations/injectors/responders vs per-block test lists). Complementary.
- v1 files (`LSQ_Block_Spec.md`, `LQCoreCL`, `SQStoreCL`, `LSQParentCL`,
  `StoreSetCL`, `MemDepUnit`): explicitly stamped SUPERSEDED / historical
  record; their duplication of v2 content is archival by design. LOW
  observation only: ~3k lines of superseded spec remain in grep's path.

### Reverse-risk summary

Places that SHOULD share one definition but restate it in diverging words:
visibility condition (D1 — 4 sites, 2 diverging); `drained` (D7 — 3 sites,
agreeing today); squash verbs (D10); Q36 (D9); credit mutators (D8). The
canonical-definition owner should be: visibility → Block I18; `drained` →
PSQ §3.8 or Block §0; squash verbs → Block §0 glossary; Q36 → Replay §3.7;
credit mutators → PSQ.

---

## Part E — Coherence + open-items register + gates

### The three load-bearing chains — all HOLD

**Chain 1 — AMO-DRAIN non-deadlock via `sq_snap`: HOLDS.** Block §0
`sq_snap` row (pre-own-reserve; own SQ half lands at `vsq_id ≥ sq_snap`),
Block §6.3 ("Why this cannot deadlock": SQ-half-first; `C_ST` requires
only strictly-older stores; forward window empty by construction),
Replay §3.2 `C_ST` row (gate key = load's own `uop.sq_snap`;
`is_not_before(drain, uop.sq_snap) ∨ sq_empty`), Block §7 test.
Untouched by G-23..G-49 (G-38's range uses distinct `vsq_snap`/`lq_snap`).
RAW touch: RAW §3.1 #1 registration keys on `sq_snap`/visibility; RAW
states nothing contradicting the chain.

**Chain 2 — R1-amended liveness via ORB-no-drain: HOLDS, strengthened.**
PSQ §0 liveness bullet + §3.5: ORB has no D-Cache interface —
`dcache_store_pa_req` issued for **PSQ-resident** entries only; an
ORB-resident cflow reaches memory **only by promotion**. PSQ §3.6:
**promote-oldest** / **evict-youngest** keeps the **global minimum — the
oldest in-flight cflow — PSQ-resident** (weaker-premise disclaimer intact).
Amended retire gate (PSQ §3.4; Block §6.4a step 5): `executed ∧ sta_done ∧`
PSQ-resident `∧` RAW check complete; promotion-time RAW fire (§3.6) starts
the `raw_check_complete` window. G-25's standing atomic exchange (PSQ:226)
closes the straddling-head circularity the 10-09 review flagged (B6); G-26
drain-cursor defer (PSQ:200). The "Monotone; no deadlock" close now rests
on the standing exchange, not the arrival trigger.

**Chain 3 — R4 no-aliasing + G-18: HOLDS-WITH-RESIDUAL (unchanged).**
(n+2)-bit key + liveness gate (VSQ §3.3b, Block I19); G-48
lifetime-protects `lq_idx` (Block:82). G-42 is consistent: marked entries
skip frontiers, `enq_ptr` never rolls back onto marked positions, `marked`
clears at admission per G-23. G-42's async free lengthens, never shortens,
the live window — direction is safe. Residual remains the gate-not-proof
for predicted-store carriers, honestly stated (VSQ §3.3b(iii)).

### G-11 / G-21 / G-22 coherence (re-checked)

- **G-11 (store TLB transaction table + `tlb_hint`): COHERENT end to end.**
  PSQ `tlb_txn` table (PSQ §2); alloc via `alloc_tlb_txn` callee (G-19);
  both issue paths allocate at issue (G-11a); hint rides
  `translate_req`/`translate_result` both directions; consumers match by
  **`tlb_hint` + epoch, never by tag**; G-16 slot-hold; promote/evict
  rewrite `location`; epoch (G-20) requester-stamps, DTLB echoes unchanged.
- **G-21 (FREE/DEALLOC FOLLOWS RETIRE): COHERENT.** VSQ §3.2 #1a:114
  ordering note + three-point structural argument + #5:141 assert
  (`state_dealloc_ptr ≤ state_retire_ptr` for every class); §3.2 #1b
  vacuous retire for the zero-participation store.
- **G-22 (credit release via PSQ-as-listener): COHERENT with §12 R2.**
  Producer: StoreUnit §3.1a:125 zero-participation arm (releases full
  `nsLsElem` on the coalesce edge). Transport: Parent W19:76. Listener:
  PSQ §1.1:47 (W19 row — "listener, not a callee"; "`nsLsElem` is NOT on
  the payload" — reads own `nsLsElem_resv[vsq_id]`). Double-return guard:
  PSQ §3.0:142 (two cancel-return latches; STA'd arm returns
  `k + (psLsElem_latched − k) = 0 + 0 = 0`). No double-return window.

### W-row census

Parent §1.2b: 21 labels − W6 + W6a/W6b + 6 suffixed rows (W2a, W18a,
W18b, W19b, W4a, W4b) = **28 rows; arithmetic checks**. Spot-checks W1,
W2, W4a/W4b, W19 resolve to real consumer/producer sites. Gaps:
`kill_real_complete` has no W-row (M-NEW-6); the probe-skip port has no
consumer (H-NEW-1). Kill split (Replay §3.5/§3.7 `scheduled ∨
pass_in_flight` vs `¬scheduled ∧ ¬pass_in_flight`) internally consistent;
LoadUnit row 1 vs LRQ `kill_real_complete` disjoint. RAR lifetime (born at
s2 `alloc_and_query`, freed only by RAR's own law, never by LRQ free)
consistent. StoreSet resolution re-keyed, `free_store` + `squash` removal
edges present. DTLBPorts = 7 census agrees across Parent §1.3, Block
§2.3:220, DTLB §1.1 (3 + 2 + 1 + 1 entry-driven re-translation).

### Open-items register

**Spec files (`LSQv2_*.md`): 0 genuinely-open items.** No live `[g-*]`
flag (Gate 1: `live=0 closed=344 struck=52`), no live "OPEN"/"STILL OPEN"
presentation, no TODO/FIXME in normative text. "ZERO OPEN FLAGS" is true as
a textual claim at HEAD. LRQ §8 / RAR §8 / StoreSet §8: all
tombstoned/registered, no hidden open items.

**`status.md` → "## Open Issues / TODOs": STALE IN BULK (M-NEW-2).** The
2026-10-09 entries are still listed OPEN with no RESOLVED markers though
G-23..G-49 + C1 closed nearly all. Honestly still open: `VectorLsIqSize`
numeric default; section-level `Homes:` verification (gate is file-level);
gate-hardening TODO (moot in outcome, exit-2 assert unverified in tool
source).

### Gates — verdicts vs reality

- Gate 1 PASS (`live=0`) ✓ matches independent grep.
- Gate 3 PASS (`clean=72, 0 unlisted`) ✓ matches the 72-bullet count.
- Gate 4 PASS (`clean=27, failures=0`) ✓ within its scope (rulings
  carrying `asserts:`).
- **Gate 2 FAILS (`rows=28 ok=1 mismatch=17 unresolved=10`)** ✗
  contradicting Block §7:617 ("`mismatch=0 unresolved=0` (exit 0)").
  See M-NEW-3. The 17 mismatches are of the documented limitation class
  (Action-cell prose bleed; argument-vs-signal naming), but the gate
  cannot prove no real seam hides among them.

---

## Part F — Record integrity + upstream-review spot-checks

### Commit-message claims (5 new commits)

| Commit | Quantitative claims | Verdict |
|---|---|---|
| `681eb75cd3` four-review grill | "57 claims: 49 CONFIRMED, 3 PARTIAL, 5 REFUTED"; "§20 carries 63 bullets"; "Gate 4 clean=18 failures=0"; "Gate 3 clean=63/0" | **VERIFIED.** Response doc `:25` states exactly "57 distinct claims re-verified → 49 CONFIRMED · 3 PARTIAL · 5 REFUTED". 63 + 9 (G-41..G-49) = 72 at HEAD. 18 = G-23..G-40 rulings with asserts; 63 = bullet count then |
| `cc583ea9d5` audit-fix | "12 coherence breaks (3 severe), 12 unaddressed, 16 partial"; "Gate 4 clean=18; Gate 3 clean=63" | **CONSISTENT but UNVERIFIABLE.** Tallies match `status.md`'s 2026-10-11 entry. **No audit record file exists in the repo** for the two post-commit audits — counts live only in message + status prose. Same unverifiable-count class as 10-08 Part D (L-NEW-14) |
| `e2a390fdcb` G-41..G-49 grill | "Gate 1 PASS (0 live)"; "Gate 2 first-run FAIL (17 real mismatches)"; "Gate 3 9-unlisted"; "Gate 4 clean=22/8-failures" | **MIXED.** Gate 1 ✓. Gate 2 count matches (17 mismatches at HEAD) but "real" overstates — several are naming/prose artifacts. Gate 3 ✓. **Gate 4 "clean=22/8-failures" UNVERIFIED: 22+8=30 does not reconcile with the 27 rulings carrying asserts** (L-NEW-13) |
| `9a2376667e` G-41..G-49 apply | "Gate 4 PASS (27, failures=0); Gate 3 PASS (clean=72, 0); Gate 1 PASS (0 live)"; "Gate 2 real seams fixed (W1, W12x2, W13-order-2 OK); residuals = documented limitation" | **MOSTLY VERIFIED.** Gates 1/3/4 re-run: exactly as claimed. Gate 2: W12 `set_can_wb` OK ×2 ✓, W13 order 2 OK ✓, **but W1 still MISMATCH in the tool** (prose-bleed class) — "W1 OK" holds only in the real-seam sense, not the tool-verdict sense. Residuals documented in status/commit prose but not in Block §7 (M-NEW-3) |
| `004886cdf8` audit-repair | "fix all 18 findings (9 coherence + 9 coverage), three high"; "Gates: 1/3/4 PASS (Gate 4 27/0; Gate 3 72/0; Gate 1 0-live)"; "Gate 2 order-6 real seam closed"; `nc_head_auth` struck; G-45/G-48 fixes | **MOSTLY VERIFIED.** Gates 1/3/4 re-run: exactly as claimed. "18 findings" consistent with `status.md` 2026-10-15 entry but **no audit record file** — UNVERIFIABLE as a count (L-NEW-14). Order-6: the `include`/`include_inst` seam is closed; the remaining order-6 mismatch is the `rob_idx` vs `ic_squash_rob_idx` naming class — closed in substance, still MISMATCH as a tool verdict. `Commit:155` `nc_head_auth` struck ✓; `uop_early_fired` in `state_coalesce` with settlement discharge ✓ |

### Upstream 10-09 reviews as input — top-3 claims each, spot-verified

| Doc | Claim | Verdict |
|---|---|---|
| `review_2026-10-09-lsqv2-spec-comprehensive.md` | (1) "No §12–§19 mechanism missing; G-10/G-11/G-12 now genuinely wired" | CONFIRMED — all three still wired at HEAD |
| | (2) "56 findings: 7 F1 / 24 F2 / 25 C1" | CONFIRMED — arithmetic 7+24+25=56, tally in the record itself |
| | (3) "Only one of three promised gates is mechanical; Gates (i)/(ii) have no tool" | CONFIRMED at its HEAD; SUPERSEDED since — Gates 1–2 built in `e2a390fdcb` |
| `review_2026-10-09-lsqv2-spec-adr0043-comprehensive-review.md` | (1) "34 blocker-class claims raised, 18 confirmed" | CONFIRMED at its HEAD — the 18 enumerated; spot-checks B7/B10/B12 were real then, now closed by G-27/G-28, G-29, G-36 |
| | (2) "The set is not implementation-ready" | CONFIRMED at its HEAD; SUPERSEDED as a current verdict — its 18 blockers closed by G-23..G-49 + C1, though Gate 2 still FAILs |
| | (3) "Gate 3 covers 45 of 99 `Homes:` clauses, prints PASS while suppressing 106 identifiers" | CONFIRMED at its HEAD; SUPERSEDED — Gate 3 now parses 72/72 and passes clean |
| `review_2026-10-09-lsqv2-adr0043-plans-fidelity-coherence.md` | (1) "0 fidelity blockers §1–§20; headline mechanisms APPLIED at primary homes" | CONFIRMED as stated (their bar); caveat: the M4 load-side application gap (C1) was simultaneously recorded as fixable-by-editing |
| | (2) "3 blockers: `kill_real_complete`, LRQ `scheduled`, RAR contradiction" | CONFIRMED at its HEAD; all three now closed (G-34 identity, single `scheduled` rule, G-37 split) |
| | (3) "144 findings: 3 BLOCKER / 51 MAJOR / 90 MINOR" | CONFIRMED — per-panel sums re-add exactly |
| `response_2026-10-09-lsqv2-four-review-response.md` | (1) "57 claims → 49 CONFIRMED · 3 PARTIAL · 5 REFUTED" | CONFIRMED — doc `:25` verbatim |
| | (2) "R-A's `st_addr_ready` blocker refuted as a contradiction" | CONFIRMED — Block:49 states both the "(with store bytes)" exclusion and the barrier hold on one row, with the override rationale |
| | (3) "R-A's RAR fix foreclosed by LQSupport" | CONFIRMED — G-37's Rejected list rejects lifting LQSupport §5's one-query/cycle simplification and instead splits alloc/query widths |

**Bottom line:** the mechanism record is strong — gate counts (1/3/4),
Homes counts, ruling counts, blocker lists, and the register's spec side
all verify against the files. The integrity failures are all in the
commit messages' unverifiable claims and the register's staleness. The
cleaner-than-actual pattern persists in record form: counts and tallies
that exist only in messages, never in a checkable record; gate verdicts
in messages ≠ tool verdicts (Gate 2).

---

## Part G — Recommended actions (ordered)

1. **H-NEW-1 (architect decision):** probe-skip gate — pick one of
   probe-after-classify, VA-side pre-check, or restated observable; and
   wire the consumer (DTLBProbeCL) to whichever is chosen. This is the
   only HIGH and the only specified observable that is unimplementable as
   written.
2. **M-5/B-1 + Q5-D1 (correctness-relevant prose, 4 sites):** add the
   `sta_done` conjunct to RAW §0:19 + §1.4:65 (draft in
   `docs/reviews/draft_fixes_2026-10-07-lsqv2-MEDIUMs-B1-B2.md`); conform
   Parent:169 and Replay:54 to Block I18 (delete the definitional clause,
   cite I18 + the frontier value).
3. **M-2 + M-4 + M-3 (amendment-propagation hygiene):** fix the G-11
   residues (StoreUnit ×3, Parent W2, Block §7:621); fix RAW:221's
   W4a/W4b attribution; reword PSQ:257's consumer-(i) tail to the M1 form.
   Process: after any ADR amendment, mechanically re-grep every spec site
   quoting the amended ruling (catches the M-1/M-3 class).
4. **M-NEW-2 + M-NEW-3 (record honesty):** RESOLVED pass on the
   `status.md` Open Issues register for the G-23..G-49 closures (esp. the
   false `field_idx` entry); qualify Block §7's Gate 2 acceptance row
   (or fix Gate 2 to compare payloads, not Action-cell prose).
5. **M-NEW-7 + M-NEW-8 (wiring gaps):** convert VectorLSQ squash to mark
   semantics (or record an explicit exemption) + add `test_mark_drain`;
   name the MB→VLQ `dst_initialised` set edge (port + W-row) or close the
   VLQ §8 deferral as overtaken by the MB bitmap.
6. **M-NEW-1 + M-NEW-4 + M-NEW-5 + M-NEW-6 + M-NEW-10 + M-NEW-11
   (one-line fixes):** annotate ADR g-V6 per G-49; fix PSQ:99 "4 scaled"
   → 8; fix Block §3.1 `alloc_tlb_txn` routing sentence to the direct
   callee; add a W-row for `kill_real_complete` (or rule the W-table does
   not route CallerIfcCL signals); conform Block §3.6:409 to Parent
   §3.4; strike "plus the CONTEXT.md term records" from the ADR's
   normative sentence.
7. **M-NEW-9 + Q5 LOWs (dedup passes):** merge the coalescing kernel into
   VectorLSQ §3.4; then the LOW dedup batch (W-row payloads → callee
   §1.1; G-42 → Parent §3.2; `drained` → one home; credit mutators →
   PSQ; Q36 → Replay §3.7; squash verbs → Block §0 glossary; Homes
   index → ADR canonical).
8. **M-7 + M-6 + M-8 + L-series (record/identifier hygiene):** register
   the G-7/G-8 owner + blocking batch in status.md/CONTEXT.md; enforce
   the §-prefix citation rule (or accept prose bare `G-n`); mark
   historical status.md count entries as superseded; fix WriteBack
   §2.15 cites, M4 premise, Parent test-row assertion, `LqIdxW`
   citations, §20 header "63 bullets" + Status line (add G-41..G-49),
   G-23 column heads (4 files), G-16/G-20 trailing Homes, G-25 VSQ home,
   G-30 PSQ mark-advance, G-41 home citation, G-33 `LQIdW` in MB,
   G-43 qualification, PSQ `data_only` derivation, PSQ §6/§2:91/ledger
   residues.
9. **Process (prevents recurrence):** put verification tallies and audit
   findings in a record file, not just the commit message (ends the
   unverifiable-count class); make Gate 2 compare payloads; make the
   third gate assert parse-count == bullet-count (closes the honest
   hardening TODO); re-grep amendment sites mechanically.

**No defect here re-opens a settled ADR mechanism.** The set is faithful,
substantially consistent, and coherent; the remaining work is one
architect decision (probe-skip), one correctness-relevant prose fix (B-1,
4 sites), wiring gaps (VectorLSQ G-42, dst-init-edge), amendment
propagation (M-2/M-3/M-4), dedup passes (Q5), and honest record-keeping
(register, Gate 2 row, commit-message discipline).

---

## Open-items register (at HEAD `004886cdf8`)

**Spec files:** 0 live open items (Gate 1 `live=0`). **Honestly still
open (not defects):** `VectorLsIqSize` numeric default; section-level
`Homes:` verification (gate is file-level); Gate 2 limitation class (17
mismatches / 10 unresolved — documented limitation, but Block §7's
acceptance row overstates it); Chain 3 gate-not-proof residual for
predicted-store carriers (honestly stated at VSQ §3.3b(iii)).

**This review's open findings:** 1 HIGH (H-NEW-1), 16 MEDIUM (M-2, M-3,
M-4, M-5/B-1, M-7, M-NEW-1..M-NEW-11), 29 LOW (see Parts B/C/D). The
`status.md` Open Issues register itself needs a RESOLVED pass (M-NEW-2)
before it can be trusted as the tracking surface for these.

---

*Reviewed at HEAD `004886cdf8`. Docs-only review — no spec, model, test, or
tool file was modified by this review.*
