# Parent/support/StoreSet family — LSQv2 review vs ADR 0043 (HEAD 343ccf84b6+)

Reviewer: parent/support/StoreSet/MDP family. Mode: docs-only, no repo edits, no test runs.
Files under review (all read in full, current HEAD `ad9903b463`, which contains `343ccf84b6`):

| File | Lines | Size |
|---|---|---|
| `LSQv2_LSQParentCL_SubBlock_Spec.md` | 226 | 45.3 KB |
| `LSQv2_LQSupport_SubBlock_Spec.md` | 151 | 17.7 KB |
| `LSQv2_StoreSetCL_SubBlock_Spec.md` | 181 | 32.3 KB |
| `LSQv2_TestbenchInjection_Spec.md` | 105 | 21.8 KB |

## 0. Coverage & method (files, line counts, positive controls, what you did NOT cover)

**Authority read first:** `/home/cp/gem5/.qoder/skills/pyo3-debug/IMPORTANT.md` (full) and
`src/cpu/pyo3/docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`
(161 lines, full; §1–§11 rulings Q1–Q40, §12 R1–R4, §13 R5–R6 + the R1 amendment + the
ORB-no-drain liveness invariant). md5 of the ADR copy used for grepping matched the repo file
(`ff9017a97af66043a925dcb2cee4aa48`).

**Method.** The UNC mount was confirmed hostile this session: `Read` on
`\\wsl.localhost\...\LSQv2_LSQParentCL_SubBlock_Spec.md` returned `EIO: i/o error, stat`; the Grep
tool / `rg` were not used against the UNC path at all. All four specs were read with
`wsl.exe -d Ubuntu-22.04 -- sed -n 'A,Bp' FILE` (chunked, line-numbered) and all searches were run
inside WSL over copies in `/tmp/lsqv2/` (`cp` of the 15 `LSQv2_*.md`), with
`MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'` exported and `grep -E "…"`/`grep -e pat -e pat`
(quoting loss was observed twice on `-E 'a|b'`; every result below was reproduced with the
alternative quoting before being used).

**Positive controls run** (each null result below is backed by one):
- `grep -c "FreeList" LQSupport` = 12 (search works on that file).
- `grep -c "cflow" TestbenchInjection` = non-zero (search works).
- `grep -n "st_data_ready_vec"` across the set → 14 hits incl. Block:324, LRQ:25/49/124,
  LoadUnit:88/141/274, parent:141/209/216, StoreSet:119 → the retirement sweep is real, so the
  *absence* of `st_data_ready_vec` readers in my files is a verified null, not a search failure.
- `grep -n "paddr2|memory_type2|vec_inactive|set_can_wb_range|AtomicsUnit|marker bundle|row 6b"`
  over my four files → the only hits are the intended struck/supersession mentions
  (parent:136 "row-6b park is struck") and the TB's retired-case note (TB:63 `numLsElem`);
  `grep -c "zzz-not-a-real-token"` = 0 with exit 1, proving the pipeline reports true absence.
- `grep -n "set_executed" LSQParentCL` → 0 hits, cross-checked by `grep -n "set_executed"` over
  StoreUnit/VSQ (12 hits) — i.e. the null in the parent is real, not a mount artifact.

**Not covered.** The other 11 `LSQv2_*` specs were read only as cross-reference targets (Block §2/§3/
§6.3–6.7, VSQ §1/§3.2–3.4, PSQ §1.1/§2/§3.4–3.9, LRQ §0–§3.8, RAW §0–§3.4, LoadUnit §1.2/§3.1–3.9,
StoreUnit §1.1–§3.9, VectorLSQ §1–§2, MergeBuffer/VLQ port tables, CONTEXT term records). Findings
*inside* those files are reported only as routing items (§6). No code, no tests, no ADR-0043
response-doc/review-doc archaeology beyond the two files the ADR names.

## 1. Fidelity matrix

Verdicts are about **my four files** only. `n-a` = the ruling does not touch this family.

| ADR ruling | Spec location(s) in my files | Verdict | Note |
|---|---|---|---|
| §1 hierarchy, bank geometry, operand delivery (B-6 cflow form) | parent W2/W2a:52–53; TB §3 "Execute side":59 | Faithful | `execute_vec_load/store` carry the full operand set + `uop_idx` (M18); TB drives `vec_exec_context` as *driver of the one producer* (M17) |
| §2 free-list PSQ, reserve `nsLsElem` at dispatch, release at STA, ORB sizing | parent W1:51, W4:55, §3.1 #1/#2:96–98, §2 struck row:83 | Faithful | |
| §2 B-10 "VectorLSQ uop table … admission folded into the W1 reservation echo" | parent W1:51, §3.1 #2:98–100 | **Partial** | no `VecUopEntries`/uop-table term anywhere in the parent → PAR-9 |
| §2/§5 free counter init = PSQ + ORB | parent §2:83; LQSupport §1.1a:38 | Faithful (parent) / **Contradicts** (LQSupport §0:18) | PAR-5 |
| §2a drain order, K beats/VSQ entry, `storesInFlight` = allocated cflops | parent W10:61; TB §4 #6:70 | Faithful | |
| §3 age matrix over VSQ ids (owner) | parent §2 note:89; LQSupport §3.5:110 | Faithful | M6 form (VSQ owns; parent cross-references) agrees in both files |
| §4 uniform line+bitmap key; intra-uop guard sites | parent W3:54, W4:55; LQSupport §1.3:52, §5:130 | **Partial** | W3 still says "intra-uop guard I16 **at eligibility**"; RAW H12 struck that site → PAR-8 |
| §5 ORB bidirectional swap + visibility frontier + reader-guard + init | parent §2:83, §3.4:134–136 | Faithful | |
| §6 NSQ vector-only, VSQ-order promotion, dispatch backpressure = VSQ full ∨ NSQ full | parent §3.6:153–162 | Faithful wording; **liveness claim unproven/false in a reachable state** → PAR-6 (H) |
| §6a VLQ per-uop; LRQ = per-cflow structure, **allocates at generation**, LRQ-full stalls generation; I12 tie superseded | parent W5:56, **W6:57**, §3.2 order 5/7:112–115; LQSupport §1.1:27 | **Contradicts** (parent W6) / **Partial** (LQSupport "at load s2/s3") | PAR-1 (H), PAR-20 (M). I12 tie: no surviving assertion in any of the four files (checked clean) |
| §7/§7a single address, UnalignQueue scalar-only, vector unaligned raises, `nsLsElem`/`psLsElem` naming | parent W4:55, §3.1; TB §3 coverage knobs:61 | Faithful | no `numLsElem`/`paddr2`/`memory_type2` residue (positive control above) |
| §8 D-1=B, R1/R2/R3, vstart three-case, STD uop-granular + per-cflow loop, STD-before-STA in ORB | parent W2/W12:63, §3.3:124, §3.2:120; TB §3:59 | Faithful | |
| §8/§13 **R1 amended = three conjuncts** (executed ∧ cflows PSQ-resident ∧ RAW-check-complete) | parent W12:63, §3.3:124 | Faithful in both rows | but §0:22 (`D1-R2/I4`) and §7:216 keep the one-conjunct "executed-gate" gloss → PAR-22 (L) |
| §9 vector stores get LFST entries, CSR-gated, **per-uop**, load SSIT at instruction PC, performance-only | StoreSet header:12, §0:20, §1.1 `check_inst`/`alloc_store`:43–44, §2 inv 2:73, §3.3:101–107, §5:144, §6:156 | Faithful | CSR **nature/owner/width** unresolved → PAR-18 (M) |
| §10 VSQ-only placeholders + six companions (barrier clause on addr-ready frontier, visibility frontier clause, drain hold/skip, no-op-pop class deleted, scalar-only, rl/aq keep real entries) | parent §0:18, §3.1 #1b:97, §3.4:134–136, §6:212 | **Partial / Contradicts** | visibility row has the clause; **addr-ready and drain rows are defined so that they vacuously pass the placeholder** → PAR-4 (H). no-op-pop deletion is in PSQ:163 (n-a here) |
| §10 VSQ-id frontiers: `st_addr_ready`/`drain`/`visibility` published by the parent; `sq_snap` a VSQ id; `is_not_before(frontier, sq_snap)` | parent §1.2a:40, §3.4:134–136 | Faithful publication; **Partial** on advance/monotonicity/housing → PAR-21 (M) |
| §10 AMO-DRAIN (AMO+LR+SC), NC/MMIO fault, C-2 RMW hook, C-7 `sc_eval`, C-3 single write | parent W18:69, §3.3:124, §3.2 3c:112 | Faithful | cites StoreUnit §3.4 **#3** where the rsv-clear rule is **#4** → PAR-24 (L) |
| §10 retention package (per-instruction aq/rl, rob_idx on the anchor, squash fan-out LoadUnit/StoreUnit rows, redirect publisher named) | parent §0:18, §3.1 #1b:97, §3.2 3b/3c:111–112, §1.2a:39, §2 `state_redirect_rob_idx`:85 | Faithful | |
| §11 TLBI stale-on-entry + epoch; `tlbi_sync_comp` = zero stale across LRQ/PSQ/ORB; `tlb_walk_done` re-arms | parent §0:20, W16:67, §3.4:138 | **Partial** | all three structures named ✓, but the per-structure stale count has no read port → PAR-12 (M); carrier shape conflicts with ADR/Block "pulse" and LRQ's set form → PAR-13 (M) |
| §11 violation register: class-pending bits, detectors never drop, covered-window drop (RAW always / RAR vs older-or-equal anchor), trains per presented payload, ADR 0003 frozen port untouched | parent §0:17, W7–W9:58–60, §3.5:143–151; StoreSet §0:19, §1.1 `violation`:45, §3.2:89 | Faithful | |
| §11 store admission = `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)` at the admission edge; can never go negative | parent §3.1 #2:98, #3:101, §3.6 preamble:155 | Faithful formula; **ordering under-specified for a multi-slot bundle** → PAR-16 (M) |
| §11 dispatch vector backpressure = VSQ full OR NSQ full | parent §3.1 #2:98, §3.6 #3:159 | Faithful | |
| §11 credit-metered sizing ("no instruction-level PSQ constraint") | LQSupport §0 I2:15, §1.1:32 | Faithful (delegates to Block §2.6) | no instruction-level PSQ capacity constraint survives in any of the four files (checked clean) |
| §11 Q38 publication table: `rob_head`, `tlb_walk_done`, `mb_free_count` join; `st_data_ready_vec` **retired** | parent §1.2a:41, §3.4:137/139/141, §6:209 | **Partial** | retirement is a struck note + zero readers ✓; `mb_free_count` ✓; `rob_head` has no producer/housing → PAR-11 (M) |
| §11 exec-context call (B-4) ratified | parent W2a:53; TB §3:59 | Faithful | |
| §11 Q40 per-uop `create_vec_load` | parent W15:66; TB §3/§6:59/93 | Faithful | |
| §11 CBOs as real PSQ entries / addressless VSQ-only / scalar misaligned native+UnalignQueue | TB §4 #7/#8:71–72; parent W4:55 | Faithful | |
| §12 R1 (`sq_snap` pre-own-reserve) | parent (no row; VSQ §3.3a/Block §6.3 own it) | n-a | parent's C_ST row cites the frontier form consistently |
| §12 R2 PSQ owns `PSQCredits`, parent reads it, four mutators, LQSupport §1.1a re-worded | parent §2:83, §1.2a:46, §3.1:98–101, §3.2 order 3:110, §3.6 #2:158, §4.1:177; LQSupport §1.1a:38, §5:130, §7:147 | **Faithful in the parent / Partial set-wide** | the *only* surviving parent-ownership text is LQSupport §0:18 + header:12 → PAR-5 (H) |
| §12 R3 LRQ allocates at generation; s3 `enqueue` = replay re-enqueue only | parent W6:57 | **Contradicts** | PAR-1 (H) |
| §12 R4 RETIRE vs FREE/DEALLOC, two pointers, entry stays `allocated` at retire | parent W12:63, §3.3:124, §3.4 drain row:135 | **Partial** | no pointer named; no parent text frees at retire ✓ → PAR-15 (M) |
| §13 R5 visibility hold unified; row-6b park REPLACED; no separate load retire-gate | parent §3.4 visibility row:136, §1.2a:40 | Faithful | the reported "parent still has the load-completion-gate form" is **not** present (see §3 below) |
| §13 R6 (`SEGMENT ∧ nf=0` hard raise) | TB §3 negative cases:62 (assertion #1 sweep), n-a elsewhere | n-a | home is VectorLSQ §3.1 #1 |
| §13 liveness invariant (ORB no-drain, promote-oldest, monotone) | parent §3.6 #6:162 | **Partial** | parent's version is asserted for the *NSQ* case, which the invariant does not cover → PAR-6 (H) |

## 2. Findings

### H

**PAR-1 (H) — `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2 W6, line 57 (ADR §12 R3, §6a).**
> `| W6 | LoadUnit s2/s3 → LRQ | LRQ `enqueue(cflow, cause, …)` — ONE LRQ entry per load cflow at generation (scalar-uniform, I12); **generation-side backpressure**: LRQ-full stalls cflow generation at the source … |`

Wrong on both halves of R3. R3: "every load cflow allocates its LRQ slot **at generation** … The s3
`enqueue` edge is the **replay re-enqueue only** … never a second slot". The callee declares two
ports — LRQ §1.1:36 `enqueue` = "The s3 fate edge — **never an allocation**" and §1.1:37
`generation_alloc` = "**The birth edge**". LRQ §0:27 explicitly indicts this row: "the parent's W6
row names the s2/s3 edge and **must add the generation edge in its own pass**". The wiring
authority therefore (a) attributes allocation to the wrong port and the wrong stage (s2/s3 vs
coalesce / scalar s0) and (b) has **no row at all** for `generation_alloc` or the `generation_hold`
poll in W1–W18. The LoadUnit's side of the edge (LoadUnit §1.2/§3.1a #3) is unreferenced by any W
row. *Fix:* split W6 into `generation_alloc` (coalesce / scalar s0, atomic combined, `free_count ≥ k`)
and the s3 `enqueue` fate edge, and add the `generation_hold` read to §1.2a.

**PAR-2 (H) — parent §3.2 order 2 + order 3, lines 109–110 (ADR §12 R2).**
> `| 3 | PSQ (+ORB) | **the whole cancel IS this row** …: `redirect_clean(tid, boundary_vsq_id)` clears … and **returns the credits on the PSQ's `free_credits`** …`

`redirect_clean` has two named firers in the same squash pass. The parent (order 3) fires it;
VSQ §3.3 step 3 (line 128) fires it as part of `cancel_after` ("Fire `redirect_clean(tid,
boundary_vsq_id)` to the PSQ — it frees the entries + credits"), and PSQ §1.1:44 lists the caller as
"**VSQ recovery (VSQ §3.3)**" while PSQ §3.7:187 says "**the parent's** PSQ squash fan-out row calls
this". PSQ §3.7's walk is **not idempotent** — it clears and increments for "every entry whose
`vsq_id` is younger than `boundary_vsq_id`" with no `allocated` filter — so a second call in the
same pass double-returns credits, pushing `free_credits` above its `PSQSize+ORBSize` bound and
permitting over-admission (the single-counter invariant R2 exists to protect). *Fix:* name exactly
one firer (the parent's row, per R2), state that the VSQ's `cancel_after` does **not** call the PSQ,
and add an `allocated`-guarded/idempotent form to PSQ §3.7.

**PAR-3 (H) — parent §3.2 order 2/3, lines 109–110: `boundary_vsq_id` is unhoused.**
The parent passes `boundary_vsq_id` to the VSQ and the PSQ (VSQ §1.1:39 `cancel_after(tid,
boundary_vsq_id)`; PSQ §1.1:44 same), but the only external squash input is Block §3.1:231
`ic_squash(squashed_num, tid=0, boundary_pos=None)` — a **position**, not a VSQ id — and no spec
anywhere states the position→VSQ-id conversion. The parent's order-2 text says "same uop-granular
cancel **by position**", i.e. it hands the VSQ a different key space than the callee declares.
Nothing in §1.2a (reads), §2 (state) or §3.2 (fan-out) names a source for the VSQ-id boundary, so
the cancel fan-out is unwireable as written. *Fix:* state the derivation (parent reads the VSQ
snapshot queue's `pos → vsq_id` map combinationally at the `ic_squash` edge, or the callee takes
`boundary_pos` and maps internally) and align order 2's wording.

**PAR-4 (H) — parent §3.4 lines 134–135: two of the three frontiers vacuously pass a barrier placeholder (ADR §10, Block §6.5(2)/(4)).**
> `| `st_addr_ready_frontier` | … | the oldest VSQ entry **(with store bytes)** not yet fully address-visible …`
> `| `drain_frontier` | … | the oldest VSQ entry not fully drained (**link list empty ∧ ORB-empty**) …`

ADR §10's companions require "the addr-ready frontier **holds at `barrier ∧ ¬processed`**" and "the
drain gate **holds/skips on the VSQ flag**". A pure placeholder has *no* store bytes, an *empty*
cflow link list and is ORB-empty, so both definitions as written step straight over an unprocessed
FENCE/aq-anchor — exactly the vacuous-pass the ADR names for `visibility` (which, correctly, has the
clause at line 136). The parent's own §6:212 `test_placeholder_routing.py` asserts "frontiers hold
at `barrier ∧ ¬processed`", so §3.4 and §6 disagree inside one file, and Block §6.5:464 (2)/(4) is
contradicted. *Fix:* add "… ∧ no unprocessed `barrier` entry precedes it" to both rows and drop the
"(with store bytes)" qualifier (or restate it as "carrying store bytes **or** the barrier flag").

**PAR-5 (H) — `LSQv2_LQSupport_SubBlock_Spec.md` §0 line 18 (+ header line 12): parent-owns-credits survives R2.**
> `- **ADR 0043 §2/§5:** … The `PSQCredits` counter arithmetic (init `PSQSize + ORBSize`, `nsLsElem` decrement at admission, STA-time release, drain frees) **lives in the parent** (LSQParentCL §2/§3.1) …`

ADR §12 R2 deleted the parent's `state_psq_credits` FF and states "All mutators are **PSQ-side**";
the parent §2:83 now says `PSQCredits` "has exactly ONE storage site — the PSQ's `free_credits` FF"
and warns that "a parent-held mirror FF would be a second counter (double-decrement on admission,
double-increment on cancel)". §0 is the file's "Inherited Frozen Decisions (no re-litigation)"
section, and it points at a parent section that now denies the claim. The same file's §1.1a:38,
§5:130 and §7:147 carry the corrected wording, so R2's "LQSupport §1.1a re-worded" instruction
landed on §1.1a only — line 12's softer "credit arithmetic lives in the parent/PSQ" is the second
survivor. (This independently confirms the other reviewer's `LQSupport:18` report.) *Fix:* rewrite
lines 18 and 12 to "the PSQ's counter, read by the parent (ADR 0043 §12 R2)".

**PAR-6 (H) — parent §3.6 #2/#3/#6, lines 158–162: NSQ-park liveness is not established and fails in a reachable state.**
> `6. Credits feed the NSQ: R1 head-early per-uop drain frees credits at the head … — the liveness mechanism that eventually promotes every parked uop (closes the B-3 deadlock with D-1=B).`

The claim is circular in the case that matters. A uop parks **because** `free_credits < nsLsElem`
(§3.6 preamble:155); while it waits, #3 keeps dispatch running ("VSQ full OR NSQ full") so
**younger** store uops keep reserving credits, and the parked head holds no credit it can reclaim.
Once the parked uop reaches the ROB head, R5's amended R1 (VSQ §3.2, Block §6.4a step 5) makes it
non-retirable until its cflows are PSQ-resident; I4 blocks every *younger* entry from draining; and
credits are only returned by STA release (`nsLsElem − psLsElem`, bounded) or drain (+1/entry). State
`Σ_younger ps_i = PSQSize + ORBSize` (all slots held by uops younger than the head, each having been
admitted on a then-positive free count) is reachable and leaves `free_credits = 0` permanently:
the head can never promote and the pipeline stalls forever. ADR §13's invariant covers only
**ORB**-resident stores (its monotone chain runs on *older* entries draining, which is exactly what
is absent here), and ADR §6 says nothing about in-order credit arbitration. *Fix:* one ruling
sentence in §3.6 — e.g. "while the NSQ head is unpromoted, no **younger** vector-store uop may take
`reserve_credits` (dispatch `rdy()` deasserts), so the head's worst case is the next allocation" — or
allow a parked head to promote into ORB slots, which need no credit.

### M

**PAR-7 (M) — parent W14, line 65: phantom port name + wrong Block cite.**
> `| W14 | StoreSet → LRQ / issue path | LFST wakeup: `wakeup(sq_idx)` unblocks LRQ `C_MA` waiters (Block §6.3) …`

No spec declares a `wakeup` port. StoreSet §1.2:53 and LRQ §1.1:40 both declare
`mdp_wakeup(tid, sq_idxs ≤ DependentBroadcastWidth)` (StoreSet §3.3 #2 emits
`mdp_wakeup(tid, [vsq_id …])`). Block §6.3 is the LR/SC/AMO-DRAIN walk and never mentions the LFST
wake (grep: 0 hits for `mdp_wakeup` in Block); the LFST→`C_MA` role is Block **§4 row 15**
(Block:354). An implementer wiring W14 from the parent alone cannot find the callee. *Fix:*
`mdp_wakeup(tid, vsq_ids ≤ DependentBroadcastWidth)` + cite Block §4 row 15 / LRQ §1.1.

**PAR-8 (M) — parent W3, line 54: intra-uop guard site stale after H12.**
> `… RAW `register` (per cflow; **intra-uop guard I16 at eligibility**) …`

RAW §3.1 #1 (line 84) strikes exactly this: "The guard is **a MATCH-site (P1) rule ONLY** … **not** a
registration-eligibility condition … 'the eligibility form is the same test' is **STRUCK** (Review A
H12)". The parent's W3 row describes the callee's registration call and still attaches the guard
there. (The ADR §4 and Block I16:73 wording is the upstream source of the three-site list — routed
in §6.) *Fix:* "intra-uop guard at the RAW **match** site (P1) and at the forward CAM; registration
eligibility is the frontier test alone (H12)".

**PAR-9 (M) — parent W1:51 / §3.1 #2:98–100: two admission inputs missing.**
ADR §2: "the VectorLSQ uop table is bounded by a Block §2 parameter **with admission folded into the
W1 reservation echo (B-10)**" (Block §2.2:160 names it `VecUopEntries`). Neither W1 nor §3.1 #2's
conjunction mentions the uop table (grep: `VecUopEntries`/`uop table` = 0 hits in the parent), so the
parent's admission test is `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)` with the B-10 term
missing. Separately, W1 lists `enq_alloc(uop)`, `reserve_credits` and `check_inst(pc)` but **never
`alloc_store`** — the LFST update point StoreSet §0:19 pins to W1 ("W1 (`check_inst` + `alloc_store`
at insert)"), so the file that owns the wiring omits the dispatch→predictor write entirely. *Fix:*
add `VecUopEntries`-free to the conjunction and name `alloc_store(tid, pc, sq_idx, rob_idx,
is_vector_uop)` in W1.

**PAR-10 (M) — parent §1.2a, lines 37–47: the mesh's completeness claim is false; the frontiers' housing is ambiguous.**
The section heading asserts "**every** cross-child read goes through the parent", yet four
documented cross-child reads are absent from the table: VSQ `vsq_free` (VSQ §1.3:57 "dispatch
`rdy()` … parent §3.1"), LRQ `free_count` (LoadUnit §1.2:88 — the generation hold), the PSQ's
per-entry `cflow-resident`/`raw-check-complete` facts (VSQ §1.1:50–51 read them **from the PSQ**,
Block §2.6:203 says "PSQ-produced … consumed by the VSQ's retire walk"), and the MergeBuffer free
count behind `mb_free_count` (§3.4:139), as well as the VLQ/VSQ free counts latched into
`state_free_lq/state_free_sq` (§2:82). Related: the frontier *storage* home is stated three ways —
parent §1.2a:40/§3.4 "computed from VSQ/PSQ committed state" (derived, combinational), PSQ §3.8:189
"this structure produces the per-VSQ-entry **facts**", and VSQ §3.3 step 3 / PSQ §3.7:187 "**re-bases
its frontier facts by the min-rule** (I19)" (a held register). *Fix:* list the four reads (or
soften the claim to "every read not declared in a child's §1.3"), and state in §3.4 whether the
three frontiers are combinational functions of committed state (then no min-rule re-base is needed)
or parent registers (then state the re-base).

**PAR-11 (M) — parent §3.4 line 137 + §1.2a line 41: `rob_head` is published with no producer.**
> `| `rob_head` (a rob_idx) | LoadUnit C_SO wake | a strictly-ordered load completes only when it IS the head (v1 `nonSpecInstReady` analog — no new mechanism) |`

The LoadUnit consumes it as a live value (LoadUnit §3.3:139 `strictly_ordered ∧ rob_idx ≠ rob_head`).
But Block §3.1's port table carries no `rob_head` input; the parent's §2 state table has no FF for
it; §1.2a has no read row; and §3.3 routes the one candidate source, `nonSpecInstReady(rob_idx)`
(Block §3.1:230, 1/cycle), only to the VSQ placeholder's `barrier_processed` and StoreUnit `sc_eval`.
The ADR is silent on the mechanism (so this is a gap, not a contradiction), but the parent claims the
publication. *Fix:* add `state_rob_head[tid]` (latched at the `nonSpecInstReady` edge — or a named
ROB input in Block §3.1) and cite it in the row.

**PAR-12 (M) — parent W16:67 / §3.4: `tlbi_sync_comp` aggregation has no inputs.**
The three structures are named ✓ and "parent aggregates" is stated, but no port or combinational
read carries a stale count from LRQ/PSQ/ORB to the parent: LRQ only hints at it (§4:170
"`tlbi_sync_comp` reflects the entry counts"), PSQ exposes `mark_stale`/`no_valid_translation`
(§1.1:45, §2:95) with no count read, and the parent's §1.2a mesh has no row. Block §3.1:243/§6.7:474
are equally silent, so this is an ADR-silent gap — but the parent is the asserted aggregator and
must name the reads. *Fix:* add three combinational-read rows (`lrq_stale_count`,
`psq_stale_count`, `orb_stale_count`, or one `stale_any` flag per structure) to §1.2a and to the
children's read tables.

**PAR-13 (M) — parent §3.4 line 138 / §2 line 86 vs ADR §11 and Block §3.6: `tlb_walk_done` carrier shape is a third, contradictory form.**
The parent publishes "an **epoch-carrying LEVEL** … `state_tlb_walk_epoch[tid]` … re-arms iff
`state_tlb_walk_epoch[tid] ≠ stale_epoch`". ADR §11 (line 111) and Block §3.6:324 and CONTEXT:728
all say "**an epoch/event pulse**"; LRQ §1.2:53 says "epoch/event pulse" and LRQ §3.2:123 evaluates
`C_TM` as `tlb_hint_id ∈ tlb_walk_done` — a **set** of walk ids. So the same signal is a level, a
pulse and a set in three places, and the parent's §6:209 test ("a level held across two cycles …
does not re-arm a second time") and LRQ's §6:201 test ("a stale `tlb_walk_done` **pulse** wakes a
`C_TM` entry early") assert incompatible behaviours. The parent does flag this properly ([g-P4], §8
line 224, "flagged for ratification, not invented as fact"), which is why this is M rather than H —
but the flag does not make the set buildable. *Fix:* route for one ruling; if the level stands,
amend ADR §11/Block §3.6/CONTEXT:728 and LRQ §1.2/§3.2/§6 in the same pass.

**PAR-14 (M) — parent §3.6 line 164 (the g-R5-facts note): claims a publication home the table does not carry, and contradicts Block §2.6's ruled carrier.**
> `**[g-R5-facts — routing home …]:** … **This spec is their natural publication home** (the status publication table, §3.4) — a parent row carrying both facts to the VSQ walk is the flagged carrier …`

§3.4 has **no** row for `cflow-resident`/`raw-check-complete` (verified: the table's eight rows are
the three frontiers, `rob_head`, `tlb_walk_done`, `mb_free_count`, `sq_empty`, and the struck
`st_data_ready_vec`). Block §2.6:203 already rules the carrier — "PSQ-produced (PSQ §1.2/§3.4/§3.6)
and consumed by the VSQ's retire walk (VSQ §1.2/§3.2 #1b)", PSQ §3.4:143 "the walk computes the
conjunction; this structure only receives the callee" — so the "open point" is not open; and, as
written, the note contradicts VSQ §1.1:50–51, which reads the facts from the PSQ directly. The flag
is also **not registered in §8** (lines 220–226 list g-7, g-3, g-10, g-11, g-P4, g-5, g-2). *Fix:*
re-word the note to "Block §2.6 rules PSQ→VSQ direct; this spec publishes neither fact" and either
drop the flag or add it to §8.

**PAR-15 (M) — parent W12:63 / §3.3:124: ADR §12 R4's two-event / two-pointer distinction is absent.**
Both rows say "`commit_stores` → VSQ retire walk … → PSQ `set_can_wb` for the retired uop's cflow
link list". R4 requires the naming: "RETIRE … advances a **retire pointer**, feeds
`stores_to_wb`/fence.i — the entry **stays `allocated`**. FREE/DEALLOC … clears `allocated`,
advances the **dealloc pointer** (= the current `state_deq_ptr`), feeds `vsq_free` **and the drain
frontier**". The parent, which *publishes* `drain_frontier` (§3.4:135), never says which event
advances it or which pointer the walk moves. No parent text frees at retire ✓ (checked clean).
*Fix:* one clause per row: "the walk advances `state_retire_ptr` only; FREE/DEALLOC (VSQ §3.2 #1a,
drained ∧ freed ∧ ORB-empty) advances the dealloc pointer and is the event that feeds `vsq_free` and
`drain_frontier`".

**PAR-16 (M) — parent §3.1 #2/#3 lines 98–101: the check-vs-decrement ordering is not pinned for a multi-slot bundle.**
> `… the credits are **taken at the same edge as admission** through the PSQ `reserve_credits` call …`
> `**The admission read is combinational on the PSQ's `free_credits`** … so the edge the credits are tested at is the edge they are taken at`

`StoreInsertPorts = 4` (Block §2.3:171) and W1 explicitly allows a "multi-slot payload", while R2
makes the read a function of **committed** child state. Every uop in a 4-uop bundle therefore tests
against the *same* pre-decrement figure, and the bundle's sum can exceed `free_credits` — the exact
negative counter ADR §11 forbids ("the free list can never go negative"). The all-or-nothing rule
that closes it appears only in the test table (§6:206 "all-or-nothing admission under partial
capacity"); §3.1 never states it, and `reserve_credits` has no documented per-call aggregate form
(VSQ §3.1 #1:95 states it for the VSQ's own defensive re-check, and LQSupport §1.1's `do_allocate(count)`
shows the combined pattern). The ADR's own non-negativity argument (`psLsElem ≤ nsLsElem`) covers the
release side only, not bundle admission. *Fix:* state in §3.1 #2 that the conjunction is evaluated
once per bundle against `free_credits − Σ nsLsElem` of the already-admitted slots (all-or-nothing,
overflow to the NSQ), and that `reserve_credits` is one combined call per cycle.

**PAR-17 (M) — StoreSetCL §0 line 24 / §5 lines 141+144 / §1.1 line 44: local constants and phantom parameter names against Block §2, the declared single source.**
> `- **I5/I6:** … Sizes: `SSITEntries=1024` (direct-mapped), `LFSTEntries=64` (SSID width 6), `storeList` = `SQSize`-class …`

Block §2's opening rule is normative: "**No `LSQv2_*` spec may define a local capacity/width
constant; all reference this section**" (Block:109). Block §2.1–2.4 contain **no** `SSITEntries`,
`LFSTEntries`, `StoreSetClearThreshold`, `strictResetPeriod`, `StoreSetEnable`, `LFSTEnable` or
`SQSize` (verified by grep). `SQSize` is a v1 name; the v2 name is `VSQSize` (Block §2.2:153). §5
further collapses "XS's … `EnableMdp` runtime record" into "`StoreSetEnable`/`LFSTEnable` params
(Block §2)" — names Block does not have. *Fix:* add the four StoreSet sizes to Block §2.2 (or mark
them explicitly as StoreSet-owned predictor sizes with a Block pointer) and rename `SQSize`→`VSQSize`,
`LFSTEnable`→ the Block §2.3 "Vector-store LFST enable" row.

**PAR-18 (M) — StoreSetCL §5:144 / §1.1 `alloc_store`:44 / §6:156: the vector-LFST CSR's mechanism is unresolved where the test needs it resolved.**
ADR §9: "**CSR-gated** by a custom register controlling whether vector stores get LFST entries".
The specs correctly record "existence ruled by §9, name/address/default NOT ruled [g-9]"
(§5:144, §8:179) — but they *also* re-describe it as "a config parameter (Block §2.3)" (i.e.
construction-time, Block §2.5's PMA analogue), while §6:156 `test_vector_lfst_csr.py` requires
"CSR on ⇒ …" **and** "CSR off ⇒ zero LFST/storeList effect" in the same suite, which needs
per-test writability. TB §8:104 flags the same ("if the CSR is testbench-writable for A/B tests, its
identity must be ruled first"). Nothing states who writes it, its width, or whether it is one CSR or
a config field; `alloc_store`'s `is_vector_uop?` flag is the read point but no port carries the CSR
value into the block. *Fix:* one sentence — "read at `alloc_store` time from `VecLfstEnable`, a
testbench-writable level owned by Block §2.3; A/B tests toggle it per test" (or declare it a static
config param and move the CSR-off case to a second build config, updating §6 accordingly).

**PAR-19 (M) — TestbenchInjection §4 #4 line 68: the required observables are not on any declared status surface, against the file's own intro.**
> `**`credit_conservation_counter`** (… the counter is the **PSQ's** `free_credits`, so the TB samples it …), … **`addr_ready_frontier_sample`** (the VSQ-id frontier value at each sample …), **`stale_epoch_sample`** (`tlb_walk_done`'s epoch level per cycle …)`

The intro promises "every injector drives an already-specified LSQ port (Block spec §3) and **adds no
LSQ-internal reach**", and Block §3.1:246's observable surface is exactly `free_lq_entries`,
`free_sq_entries`, `has_stores_to_wb`, `update_next_cycle` — no `free_credits`, no frontiers, no
epoch. The parent's §6:209 additionally asks for an R2 "FF census" (`state_psq_credits` zero
references), which is a source-level grep, not a port. *Fix:* state the probe convention (test-only
read of `psq.free_credits` / the parent's publication table, no functional reach), or add the three
values to Block §3.1's Status reads.

**PAR-20 (M) — LQSupport §1.1 line 32: allocation stage and granularity stale against R3.**
> `- **Alloc width** per consumer: … LRQ = `LoadPorts` (**allocation happens at load s2/s3, one per pipeline pass**); …`

R3: allocation is **at generation** (vector coalesce emit; scalar s0 accept — LRQ §6:192), and it is
one **atomic combined** call of the k cflops generated that cycle (LRQ §1.1:37), not "one per
pipeline pass". The consumer list is also incomplete for R3's shape: the LRQ's hold is a
`free_count ≥ k` poll (`generation_hold`), which is the *exact* (non-registered) form, while §1.1's
pre-alloc note (line 33) puts LRQ in the registered-window camp — the two disagree on which form the
birth edge uses. *Fix:* "LRQ = `LoadPorts`, consumed at the **generation** edge as one combined
`do_allocate(k)` gated by `free_count ≥ k` (ADR §12 R3/C1-4); prealloc registered form applies to
RAW only".

**PAR-21 (M) — parent §3.4: no advance/monotonicity condition for any of the three frontiers.**
ADR §10 makes them "VSQ-id **prefix pointers** published by the parent" and I17 makes the arithmetic
`is_not_before(frontier, sq_snap)`; VSQ §3.4/Block I18 rely on them being monotone
(VSQ:89 "the retire walk never moves backward"). Each §3.4 row gives only a definiendum ("the oldest
entry not yet X") — no statement that the pointer is monotone, what fires its advance (which child
event), or how it interacts with the retire/dealloc pointers. The `visibility` row is the only one
with an advance-adjacent phrase ("woken on promote-or-drain" is in PSQ §3.8:195, not here), and
`sq_empty` (line 140) is defined off "the drain frontier's own walk" — a rule that needs the walk's
advance condition to exist. *Fix:* add a per-row "advances on: ⟨event⟩; monotone in VSQ-id space,
re-based by the I19 min-rule on squash (or never, if combinational)".

### L

**PAR-22 (L)** — parent §0 line 22 (`D1-R2/I4: R1 head-early per-uop drain … ADR 0043 §8`) and §7
line 216 (`and R1's **executed-gate** commit routing (§3.3)`) both keep the pre-R5 one-conjunct
gloss of the gate that W12/§3.3 now state as three conjuncts. Not wrong about the mechanism (the
drain-early half is unchanged), but the sweep is incomplete. *Fix:* "executed ∧ PSQ-resident ∧
check-complete (§13 R5)".

**PAR-23 (L)** — parent §3.2 order 8 line 118 fires `squash(squashed_num, tid)`; StoreSet §1.1:47
declares `squash(squashed_sq_idx, tid)`. StoreSet §0:17 and §7:166 both acknowledge the parent keeps
the v1 argument *name* while the payload is the sq_idx boundary — a documented but live two-spelling
seam on a wiring-authority row.

**PAR-24 (L)** — parent §3.2 order 3c line 112 cites "`rsv` clear … StoreUnit **§3.4 #3** gains its
caller"; StoreUnit §3.4 #3 is the SC verdict three-terms rule, the rsv-clear-on-squash is §3.4 **#4**
(StoreUnit:152).

**PAR-25 (L)** — parent line 10 says it "instantiates the **eleven** v2 sub-blocks plus the amended
v1 DTLBProbeCL"; Block §4's map (rows 4–15) lists twelve child specs incl. LQSupport (and LQSupport
has its own `lq_support_cl.py`). Either the count is off by one or LQSupport's instantiation status
(library inlined vs a child CL) needs one word.

**PAR-26 (L)** — naming drift on the parent's own rows: §3.4:128 uses `up_bc_contribute` where §1.3:73
and Block §3.1:245 use `bc_contribution`; W1:51 cites `check_inst(pc)` while StoreSet §1.1:43
declares `check_inst(tid, pc)`; W14:65 uses `wakeup(sq_idx)` (see PAR-7). Also §1.2:33 says "Rows
W1–W18 **above**" while the W table sits below §1.2a (lines 50–69).

**PAR-27 (L)** — StoreSet §7:166 claims "every `state_storeList`/`state_lfst` **field** that names the
store key is `vsq_id`", but §2:64's LFST shape still reads `{valid, sq_idx, rob_idx}` (only the prose
column adds the "is a VSQ id" gloss). The closure claim is one table cell ahead of the table.

**PAR-28 (L)** — StoreSet §0:17 keeps `ss_dep.sq_idx`/`producer_sq_idx`/`alloc_store(sq_idx)` while
`updateLFST` moved to `vsq_id` (g-P2). The gloss makes the equivalence explicit, but the same row of
the same table now uses both spellings for one space; §1.2's `mdp_wakeup` payload says `sq_idxs`
while §3.3 #2 emits `[vsq_id …]`.

## 3. Verification of 343ccf84b6's claimed parent-side fixes

| Claim | Verdict | Evidence |
|---|---|---|
| (i) "LSQParentCL **§3.4 visibility row re-scoped**" (R5) | **APPLIED** — and the competing reviewer's report that it "still describes the load-completion gate (I18/F1-1/H8) form" is **NOT CONFIRMED** | line 136: "**the RAW registration/release key (R5, ADR 0043 §13)** … **R5 SUPERSESSION:** the former 'load-completion gate' / LoadUnit row-6b park is **struck** — the hold is now (i) program order … and (ii) the RAW nuke"; "the load no longer gates its completion on this frontier". Matches PSQ §3.8:195 and Block §3.6:325. Residual nit: the row's barrier clause cites "Block §0 I18" rather than ADR §10 (the clause's home), and the advance trigger ("woken on promote-or-drain") is left in PSQ §3.8 rather than the publication row (PAR-21) |
| (ii) "**W12 + §3.3 R1-walk wording → three conjuncts**" | **APPLIED in both rows** (the report that "W12/§3.3 still say the per-uop executed-gate" is **NOT CONFIRMED**); set-wide sweep **PARTIAL** | W12:63 "**AMENDED (R5, ADR §13): the retire condition is executed ∧ cflows PSQ-resident ∧ RAW-check-complete**"; §3.3:124 "a store retires only when its uop EXECUTED/fault-resolved AND its cflows are PSQ-resident AND its RAW check has completed … for SC/fence placeholders 'executed' = `barrier_processed`, SG-5, and the PSQ-resident/check conjuncts do not apply" (correct placeholder carve-out, matching VSQ §3.2 line 114). Residual: §0:22 and §7:216 still use the one-conjunct gloss (PAR-22); §6:210's `test_placeholder_routing` covers the carve-out but no parent test row asserts the three-conjunct gate (it is homed in VSQ/PSQ per Block §7:491 — acceptable) |
| (iii) "a **g-R5-facts publication-home note**" | **PRESENT but PARTIAL / partly wrong** | line 164 carries the note ("This spec is their natural publication home (the status publication table, §3.4) … the carrier surface is the open point"), but (a) §3.4:131–141 has **no such row**, (b) Block §2.6:203 already rules the carrier as PSQ→VSQ-direct (so it is not an open point) and VSQ §1.1:50–51 reads the PSQ directly, (c) `g-R5-facts` is not registered in §8:220–226 (PAR-14) |
| (iv) "StoreUnit `set_executed` → '1 of 3 conjuncts' reflected in **the parent's W-row for `set_executed`**" | **NOT APPLIED on the parent side** (StoreUnit side is fine) | StoreUnit §1.2:69 carries "`executed` is **one of three** conjuncts of R1's amended retire gate (VSQ §3.2 — executed ∧ cflows-PSQ-resident ∧ RAW-check-complete …)". `grep -n "set_executed" LSQv2_LSQParentCL_SubBlock_Spec.md` → **0 hits** (positive control: 12 hits across StoreUnit/VSQ). No W1–W18 row names the StoreUnit→VSQ `set_executed` edge or the VectorLSQ→VSQ per-uop completion edge, and §1.2a (reads) does not cover it either (PAR-1/§4 below) |

Other `343ccf84b6` parent-side claims in §7:216 that I verified independently: `state_psq_credits`
deleted ✓ (line 83, struck, and no live reference — `grep` shows it only in the struck row, §6:209's
census and §7); `sc_released` route struck ✓ (line 124, [g-11] cross-referenced to PSQ §8);
`tlb_walk_done` producer + level ✓ (lines 86/138, [g-P4] flagged, but contradicts ADR/Block/LRQ —
PAR-13); `sq_empty` published ✓ (line 140) but **absent from Block §3.6:324's enumeration** (routed
§6); v1 "keep-window" struck ✓ (line 110); StoreSet-LFST read of the PSQ/ORB free counters removed ✓
(line 46, "Q1 fix … no StoreSet path reads a PSQ/ORB free counter"); `set_canWB`→`set_can_wb` ✓
(line 63, no camel form survives in the four files); `updateLFST` key `vsq_id` ✓ (line 55 + StoreSet
§1.1:46); `uop_idx` on the vector execute ports ✓ (line 52 + TB §3:59); `visibility_frontier`
consumer named ✓ (line 136 + line 40); age-matrix home = VSQ ✓ (line 89 + LQSupport §3.5:110).

## 4. W-row seam audit

Row → both ends checked against the callee's declared signature.

| Row | Producer end | Callee end | Verdict |
|---|---|---|---|
| W1 | dispatch router (parent §3.1) | VLQ/VSQ `enq_alloc` ✓ (VLQ §1.1:33, VSQ §3.1); PSQ `reserve_credits` ✓ (PSQ §3.0); **`accept_vec_uop` never named** (VectorLSQ §8:203 flags it); **`alloc_store` absent** (StoreSet §0:19 pins it to W1); `check_inst` present but `(pc)` vs `(tid, pc)`; **B-10 `VecUopEntries` term absent** | **Partial** — PAR-9, §5 note |
| W2 / W2a | issue router | LoadUnit/StoreUnit/VectorLSQ §1.1; signatures match Block §3.5(a) incl. `uop_idx`; `vec_exec_context` matches Block §3.6 ✓ | Clean |
| W3 | LoadUnit s2 | RAR `alloc_and_query` ✓ (RAR §1.1:37), RAW `register` ✓ (RAW §1.1:39 — payload list matches), PSQ `forward_query` ✓ (PSQ §3.3) — guard-site attribution stale (PAR-8) | Partial |
| W4 | StoreUnit STA s1 / Vector-STA | PSQ `write_addr` + free-list alloc + credit release ✓ (PSQ §3.1, §3.0), RAW `store_addr_writeback` ✓ (RAW §1.1:40), StoreSet `updateLFST(vsq_id, ssid, storeSetHit)` ✓ (StoreSet §1.1:46) | Clean |
| W5 | LoadUnit s3 / MergeBuffer | VLQ `mark_committed` ✓ (VLQ §1.1:34, per-uop vector marks; `mark_range_committed` struck) | Clean |
| **W6** | "LoadUnit s2/s3" | LRQ `enqueue` = **fate edge only**; **`generation_alloc` / `generation_hold` have no row** | **H — PAR-1** |
| W7/W8/W9 | RAW / RAR / arbiter | parent §3.5 rules 1–5 match ADR §11 line-for-match; `violation_signal` payload (`rob_idx`+`sre_id`, I13) ✓ Block §3.1:236 | Clean |
| W10 | PSQ drain engine | `dcache_store_pa_req` — parent-owned port ✓; K = `DcacheWritePorts` ✓; PSQ §3.5 has **no external ports** so the row must be a parent-fired edge on PSQ facts — the mediation sentence is present ("PSQ write engine →") but thin | Minor (see §5) |
| W11 | D-Cache resp ports | routed by `idx`/`is_frag1` ✓ (ADR 0022) | Clean |
| W12 | commit router | VLQ `pop_by_retire_pos` ✓ (VLQ §1.1:37), VSQ retire walk ✓, PSQ `set_can_wb` ✓ (PSQ §1.1/§3.4) — pointer vocabulary missing (PAR-15) | Partial |
| **W13 / §3.2** | squash fan-out | order 1 VLQ `cancel_after(boundary_pos)` ✓; order 2 VSQ `cancel_after` expects **`boundary_vsq_id`** (no producer, PAR-3); order 3 PSQ `redirect_clean` — **two firers** (PAR-2); 3b/3c LoadUnit/StoreUnit rows ✓ (StoreUnit cite off-by-one, PAR-24); 5 LRQ = `squash_cancel` (LRQ §1.1:39) unnamed but described ✓; 7 VectorLSQ ✓ (§3.5); 7b NSQ ✓; 8 StoreSet `squash` name drift (PAR-23); **DTLBProbeCL absent from the fan-out** while §1.2:35 claims "the fan-out omits nothing" | **H ×2 + L** |
| **W14** | StoreSet | callee port is `mdp_wakeup(tid, sq_idxs ≤ DependentBroadcastWidth)` (StoreSet §1.2:53, LRQ §1.1:40); parent writes `wakeup(sq_idx)`; cite "Block §6.3" wrong | **M — PAR-7** |
| W15 | MergeBuffer → WriteBack | `create_vec_load` per uop ✓ (Block §3.5(b) Q40); §1.3 says the parent fires it, §3.5(b) says "fired by the MergeBuffer" — mediation-by-bridge is stated only in §1.3 | Minor (see §5) |
| **W16** | TLBI router | LRQ `tlbi_inv`-style mark ✓ (LRQ §3.6), PSQ `mark_stale` ✓ (PSQ §1.1:45), **ORB** named ✓ — but **no stale-count read** for `tlbi_sync_comp` (PAR-12) and the epoch carrier is contested (PAR-13) | **M ×2** |
| W17 | status aggregator | §3.4 table ✓ except `rob_head` producerless (PAR-11), `sq_empty` absent from Block's enumeration, and the R5 facts claimed-but-absent (PAR-14) | **M ×2** |
| W18 | LoadUnit → StoreUnit | `amo_old_value(sq_phys_idx, data, size)` ✓ (Block §3.6/§6.3, StoreUnit §3.3 #3); `sq_phys_idx` = VSQ id per H6/C1-8 ✓ | Clean |
| **missing rows** | StoreUnit/VectorLSQ → **VSQ `set_executed`** (VSQ §1.1:41 names both producers; StoreUnit §1.2:69 fires it; VectorLSQ never mentions `executed` at all) | | **Orphan — folded into PAR-1's "no row" finding; the VectorLSQ half routes to §6** |
| **missing rows** | DTLB response fan-out: the parent owns the shared `translate_req` port (§1.3, three-way alias) but **no W-row routes `translate_result`** back to LoadUnit s1 / StoreUnit STA s1 / LRQ re-translation / PSQ (§3.4's W11 covers only the D-Cache responses) | | **M, folded into PAR-10's mesh/§1.2a claim** |

## 5. Self-containment & clarity

- **Parent:** buildable for the wiring proper; §1.2 + §1.2a + §3.4 are a genuinely good triad
  (producer/consumer/house are named per Q38). Three things stop an implementer cold: (a) the LRQ
  birth edge (PAR-1), (b) `boundary_vsq_id`'s provenance (PAR-3), (c) `rob_head` and the stale counts
  (PAR-11/12). §3.4's rows are definienda without advance rules (PAR-21), so the frontier section
  reads as an enumeration rather than a spec. The §1.2 "Rows W1–W18 above" pointer (PAR-26) and the
  double role of `sq_empty` ("derived from the drain-frontier walk" while `drain` itself is derived
  from the same walk) make the derivation graph mildly circular for a first-time reader.
- **LQSupport:** self-contained for the three primitives; F-48's monotone-counter rule, FL-1/FL-2 and
  the `BytePresentW` re-key are all stated with test hooks. Its two §-level ownership sentences (line
  12/18) are the file's only non-buildable text (PAR-5), and the §1.1 alloc-width bullet is the one
  place a stage claim is load-bearing (PAR-20).
- **StoreSetCL:** the most self-contained of the four — port table, four invariants, per-rule §3.1–3.5
  and eight test files, with the key-space gloss (§0) doing real work. Missing only the CSR mechanics
  (PAR-18) and Block §2 parameter homes (PAR-17). F-32 (the `updateLFST` misnomer) is honestly
  flagged rather than invented ✓.
- **TestbenchInjection:** drives real ports throughout; every hook I checked exists (`snoop_inv`
  Block §3.2 ✓, `translate_result` + epoch Block §3.3:261 ✓, `VecLSQUop` hand-off assertions
  Block §3.5(a) #1–#4 ✓, "the VectorLSQ spec §2 formula" resolves to VectorLSQ "## 2. Internal State
  and the Flow Count (normative)" ✓, `execute_store_data(tid, uop_id, vs_value[VLEN])` matches
  StoreUnit §1.1:54's vector form exactly ✓, `cbo_type` on `StoreToDCacheReq` ✓ Block §3.1:239). The
  open item is the sampling surface (PAR-19) and the [g-5] beat-width conditionality, which is
  correctly held open rather than resolved.

## 6. Cross-spec issues to route

1. **LRQ (load family, H):** no `generation_alloc` row in the parent, and the parent's W6 attributes
   allocation to s3 `enqueue` — LRQ §0:27 already says the parent "must add the generation edge in
   its own pass". (PAR-1's callee side is correct; the fix lands in the parent.)
2. **VSQ §3.3 step 3 / PSQ §1.1:44 vs PSQ §3.7:187 (store family, H):** contradictory
   `redirect_clean` caller attribution (VSQ-recovery vs parent-fan-out) and a non-idempotent credit
   return. One firer must be struck and the walk made `allocated`-guarded. (PAR-2)
3. **VSQ §1.1 `cancel_after(tid, boundary_vsq_id)` (store family, H):** no spec produces a
   VSQ-id squash boundary from `ic_squash(squashed_num, tid, boundary_pos)`. (PAR-3)
4. **LRQ §1.2:53 / §3.2:123 / §6:201 (load family, H-adjacent):** `tlb_walk_done` as "pulse" and as
   `tlb_hint_id ∈ tlb_walk_done` (a set) vs the parent's monotone epoch level vs ADR §11 / Block
   §3.6:324 / CONTEXT:728 "pulse" — three shapes, two contradictory test obligations. Needs one
   ruling; then ADR §11 wording may need amending (the level form is the safer one). (PAR-13)
5. **RAW §0 line 21 (load family, M):** still states "the release test is
   `is_not_before(st_addr_ready_frontier, sq_snap)`" while §0:19, §1.3:57, §3.1:83 and §3.2:93 of the
   same file re-key release to `visibility_frontier` (§13 R5). Incomplete strike inside one file.
6. **Block I16 (line 73) and ADR §4 (line 41) vs RAW §3.1 #1 H12 (M):** both still list "RAW
   registration eligibility" as an intra-uop-guard site; RAW declares the guard match-site-only and
   strikes the eligibility form. The parent's W3 inherits the ADR wording (PAR-8). Needs a
   consolidation note in the ADR/response doc, not a spec edit.
7. **Block §3.6:324 publication table (Block family, M):** enumerates three frontiers + `rob_head` +
   `tlb_walk_done` + `mb_free_count` but omits `sq_empty` (parent §3.4:140 publishes it and LRQ §1.2
   consumes it) and omits the R5 retire-gate facts that Block §2.6:203 rules PSQ→VSQ-direct.
8. **Block §2 (parameter home, M):** `SSITEntries`, `LFSTEntries`, `StoreSetClearThreshold`,
   `strictResetPeriod`, `StoreSetEnable`/`LFSTEnable`, `SQSize` are referenced by StoreSetCL and
   absent from §2.1–2.4, against §2's "no local capacity constant" rule. (PAR-17)
9. **VectorLSQ (vector family, M):** VSQ §1.1:41 names VectorLSQ as the second `set_executed`
   producer, but VectorLSQ never mentions `executed`/`set_executed` anywhere (grep: 0 hits) — an
   undeclared producer for the first conjunct of the amended R1 gate.
10. **VectorLSQ §8 #7 / §1.2:5 (vector family, M):** `accept_vec_uop` vs the parent's generic
    `enq_alloc(uop)` (flagged by VectorLSQ itself) — the parent side is unresolved. (PAR-9)
11. **PSQ/StoreUnit [g-5] beat width (store family, L):** the TB's §4 #6 obligation is conditional on
    a Block resolution that Block §2.1:142 leaves open; three files carry the same flag, consistent.
12. **Block §6.4a step 2 vs ADR §2 (Block family, L):** Block strikes the ADR's "record frees at
    loop-end ∧ all-STA-acked" in favour of C1-2's "STA completion ∧ STD trigger delivered"; the ADR
    text (§2, §11 Nack retry) still says loop-end. Deviation appears ruled by the response doc —
    worth a ratification line rather than a spec change.

## 7. Checked and clean (no finding)

- **R2 in the parent, exhaustively:** `state_psq_credits` appears only as the struck §2 row and the
  §6/§7 census text; no parent-side credit arithmetic anywhere (W1, W4, §3.1 #2/#3, §3.2 order 3,
  §3.6 #2, §4.1's "No credit FF here" all read `free_credits` combinationally and attribute every
  mutator to the PSQ); the NSQ promotion test reads the same counter; no duplicated increment exists.
  The only surviving parent-ownership text in the whole family is LQSupport:12/:18 (PAR-5).
- **`st_data_ready_vec`:** struck note present (parent:141 "No consumer may read it"), zero live
  readers in all four files, test guard at parent:209, and StoreSet §3.5 correctly records it as the
  retired C_MA disjunct; LRQ/LoadUnit/Block/CONTEXT agree.
- **Retired-mechanism sweep (TB + family):** no `paddr2`, `memory_type2`, `set_can_wb_range`,
  AtomicsUnit bypass, born-`vec_inactive`, marker bundles, per-flow ranges, `LRQ == VLQ`, or row-6b
  visibility park; `numLsElem` appears once, as the retired `lsqIdxEnd − lsqIdxStart` case (TB:63) —
  correct supersession context, not live text.
- **Q38 publication half:** `mb_free_count` in the load conjunction matches Block §3.5(a) #2:297 and
  VectorLSQ §3.1 #2:96; `rob_head`'s consumer (LoadUnit C_SO, §3.3:139) and the three frontiers'
  consumers (§1.2a rows) match LRQ §1.2:46–52 and RAW §1.3:56–57 in name and key space.
- **ADR §11 violation arbiter:** all five rules of parent §3.5 map 1:1 onto ADR §11 line 104,
  including the asymmetric RAW-always/RAR-older-or-equal coverage test and "StoreSet trains per
  PRESENTED payload"; ADR 0003's sticky+ack port untouched; W7/W8/W9 rows and §6:210's test agree.
- **ADR §9 in StoreSetCL:** CSR-gated vector LFST entries, **per-uop** keys (three independent
  statements: §1.1 `alloc_store`, §2 invariant 2, §3.3 "one call per store uop, never per cflow"),
  vector-load query at instruction PC, performance-only-for-vectors with the per-cflow RAW backstop,
  and a matching test (`test_vector_lfst_csr.py`) — faithful and buildable apart from PAR-17/18.
- **ADR §10 placeholders in the parent:** §0:19 struck ADR 0041 form, §3.1 #1b (VSQ-only, no credit,
  never NSQ/ORB, anchor shares `rob_idx`, scalar-only, rl-stores/aq-AMOs keep real entries) matches
  ADR §10 and Block §6.5 companions (1)(3)(5)(6); the (2)/(4) gap is PAR-4.
- **ADR §12 R4:** no parent text frees a VSQ slot at retire (grep of "free"/"dealloc" in §3.3/§3.4
  confirms the parent only fires `set_can_wb` and publishes the frontier), so the R4 direction is
  preserved even though the pointer vocabulary is missing (PAR-15).
- **LQSupport vs its own scope:** the §3.5/§5 M6 correction (age matrix is the VSQ's, "the earlier
  note assigned it to the PSQ's state") matches parent §2:89 and VSQ §3.4 — the two files now agree;
  the ORB linked-list boundary is flagged (g-P1) rather than invented; `BytePresentW` re-key agrees
  with Block §2.1:141 and RAW; no instruction-level PSQ capacity constraint and no `LRQSize ==
  VLQSize` tie survives (grep: 0 hits for `VLQSize`/`MaxFlowNum`/`instruction-level`).
- **TestbenchInjection vs ADR §1/§2a/§7/§11:** cflow-beat responder with the H13 byte-key set
  (non-contiguous keys, `bankaddr`-level recording, `cflow_beat_count` per cflow never per flow),
  epoch-stamped translate responses with `epoch_stale_drop_count`, CBO maintenance-action responder
  with `cbo_action_count` and "a FENCE and a CBO never share a VSQ entry", UnalignQueue low-then-high
  drain order, vector unaligned as a negative case raising at s0 (ADR §7), `nsLsElem` derived from
  `(VLEN, EEW, vecMode, nf)` with no `vl` term and `SEGMENT = VLEN/EEW` per uop (B-15/B-16/Q10),
  per-uop `create_vec_load` (Q40) and `uop_id` as the per-uop key in every beat record (H4/H5/M16) —
  every one of these hooks exists in the spec it names.
- **`343ccf84b6` claims not in my files** (StoreUnit/VSQ/PSQ/LRQ sides of R2/R3/R4, the g-P2 key
  alignment) spot-checked only as far as needed for seam confirmation; the StoreUnit `set_executed`
  "one of three conjuncts" wording is present as claimed (StoreUnit §1.2:69).
