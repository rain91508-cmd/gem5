# Closure verification — did `343ccf84b6` actually land what it claims?

Reviewer role: **closure verification** (one of ten parallel independent reviewers). DOCS-ONLY: no
repository file was created, edited or deleted; no test was run. The only writes are this report and
throwaway grep scripts + a read-only mirror under `C:\Users\chenpeng\AppData\Local\Temp\lsqv2-review-2026-10-06\`.

---

## 0. Method & coverage

### 0.1 Documents read (all at HEAD `ad9903b463`; `git diff 343ccf84b6 HEAD -- src/cpu/pyo3/docs/`
shows **no LSQv2 spec changed after the commit**, so "current spec text" == "post-`343ccf84b6` text")

| Class | Files |
|---|---|
| Mandatory pre-reads | `.qoder/skills/pyo3-debug/IMPORTANT.md` (spec-first iron rule; ADR-supersession markers), ADR 0043 **in full** (161 lines: §1–§11 + §12 R1–R4 + §13 R5/R6 + R1-amendment + the liveness invariant) |
| Claim sources | commit message of `343ccf84b6` (verbatim, 58 lines); `reviews/response_2026-10-05-gate2-cflow-spec-reviews.md` (97 l); the **7** fixlogs (`gateABC-block/-S-store/-L-load/-V-vector/-P-parent-support/-consolidated`, `R5R6`); `reviews/audit_2026-10-04-gate2-consolidated.md` (72 l) |
| Prior reviews | `review_2026-10-05-lsqv2-gate2-cflow-spec-audit.md` (**Review A**: H1–H13, M1–M22, L1–L10), `review_2026-10-05-lsq-v2-gate2-cflow-spec-fidelity.md` (**Review B**: F1-1/F1-2/misstatement, C1-1…C1-12, F3, S1, Q1/N2) |
| Specs | all **15** `block_spec_cl/LSQv2_*.md` (3 423 lines total). Block read end-to-end; VSQ/PSQ/LoadUnit/LRQ/RAW/parent/VectorLSQ/StoreUnit read at every cited section; LQSupport/VLQ/MB/RAR/StoreSet/TB by targeted full-line grep |
| Other | ADR 0041, ADR 0042 (supersession notes), `CONTEXT.md` (781 l, term records), plan-set `2026-10-03-plan-set-lsq-v2-refinement.md` status line, `docs/status.md` diff |

**Provenance note (matters for reading the matrix):** the task brief swaps the two reviews. Per the
response doc (line 3) and per grep, **Review A = `…-lsqv2-gate2-cflow-spec-audit.md`** (it holds the
16 `**H/M/L n**` headings; `C1-n` count = 0) and **Review B = `…-lsq-v2-gate2-cflow-spec-fidelity.md`**
(31 `C1-n` hits; 0 `H`-headings). This report uses the response doc's mapping.

### 0.2 Tooling discipline (the UNC mount produces silent false negatives)

1. Every search that touches the repository ran **inside WSL** (`wsl.exe -d Ubuntu-22.04 -- …`) via
   script files written to the Windows temp dir, `sed -i 's/\r$//'`-cleaned, then `bash /mnt/c/…`.
   No `wsl.exe -- bash -c '…'` multi-statement quoting was used.
2. To make the ~120-pattern sweep reproducible I mirrored the 15 specs + ADR + CONTEXT + the 11 review
   docs to a **local** Windows folder and ran the pattern sweeps there. The mirror was proven faithful
   (positive control #1 below), so a null result on the mirror is a real null.
3. 34 batch scripts / ~120 distinct grep patterns × 15 specs (≈1 600 file-greps), plus 3 whole-tree
   checks in WSL (CR census, relative-link resolution, git diffs).

### 0.3 Positive controls used before believing any null result

| # | Control | Result |
|---|---|---|
| PC-1 | `md5sum` of the 15 specs in WSL vs the local mirror | **15/15 identical** ⇒ mirror greps are sound |
| PC-2 | link-checker fed a temp copy with two injected bogus targets (`adr/0026-does-not-exist.md`, `NoSuchFile_Spec.md`) | **both reported DEAD** ⇒ "0 dead links" is a real null, not a broken checker |
| PC-3 | `grep -c sq_snap LSQv2_Block_Spec.md` before the R1 sweep | **18** ⇒ grep alive on that file |
| PC-4 | the null `grep "Block §6a"` (L1) was run in the same script as 16 patterns that all hit | ⇒ the null is real |
| PC-5 | CR census run on the **WSL originals**, not the mirror | CR=0 ×15 |
| PC-6 | the null `LqIdxW`-in-Block result was cross-checked by finding it live in VLQ | ⇒ the sweep distinguishes present/absent per file |

### 0.4 Verdict scale

APPLIED · PARTIAL (present but incomplete/ambiguous) · NOT APPLIED · APPLIED-BUT-INCOMPLETE-ACROSS-SIBLINGS
(the fix landed in the named file, a sibling still states the pre-fix rule) · CANNOT-VERIFY.

---

## 1. Closure matrix

### 1.1 ADR 0043 §12 R1 — `sq_snap` = pre-own-reserve (closes H2 + M9)

| # | Claim / site | Expected text | Verdict | Evidence (file:line) |
|---|---|---|---|---|
| 1 | R1 @ Block §0 + §6.3 (the proof) + §3.6 Q-5′ + §7 + §8 | frontier sampled *before* the instruction's own SQ/LQ halves reserve; own SQ half lands at `vsq_id ≥ sq_snap`; the two M9 preconditions named | **APPLIED** | `LSQv2_Block_Spec.md:43` "`sq_snap` \| The **VSQ allocation frontier at the instruction's dispatch position, taken BEFORE the instruction's own SQ/LQ halves reserve**"; `:438-442` labelled proof ("(a) a drained entry is never a forwarding candidate … (b) … excluded by the **`sq_snap` boundary itself**, not by a 'self-skip field'"); `:322`, `:484`, `:523`, `:553` |
| 2 | R1 @ **Block §3.5(a)** — an apply-site the ADR names explicitly ("Apply: Block §3.5(a)/§6.3, LoadUnit §1.1/§3.9, VSQ §2/§3.2") | `sq_snap` in the uop hand-off contract | **PARTIAL** (site empty; substance homed at §0/§3.6/§6.3 instead) | `LSQv2_Block_Spec.md:269-301` — §3.5(a) carries `field_idx`/`chunk_idx`/`uopIdx`/`entry_id` but **no `sq_snap`**; the stamp is at `:322` (§3.6). ADR `0043:119` still points at §3.5(a) |
| 3 | R1 @ LoadUnit §1.1 + §3.9 (ADR-named) | payload carries `sq_snap`; §3.9 states the proof, not the claim | **APPLIED** | `LSQv2_LoadUnit_SubBlock_Spec.md:58` (`sq_snap` in the `execute_load` payload); `:23`; `:200`; `:262` (`test_amo_drain.py` "the load half **completes while its own SQ half is still `vsq_id ≥ sq_snap` and undrained**") |
| 4 | R1 @ VSQ §2 + §3.2 (ADR-named) | sampling order + the dedicated statement | **APPLIED** (at §0/§3.1 #2/§3.3a/§6/§7 — the ADR's §2/§3.2 slots carry R4 instead) | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:15`, `:67`, `:133` ("### 3.3a `sq_snap` (R1 — the pre-own-reserve frontier)"), `:196`, `:218` |
| 5 | R1 @ RAW | `sq_snap` is a VSQ id, pre-own-reserve for an AMO/SC pair | **APPLIED** | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:18`, `:39`, `:69` |
| 6 | R1 @ LRQ (`C_ST` key) | `block_ref` = the load's own pre-own-reserve `sq_snap` | **APPLIED** | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:84`, `:125` |
| 7 | R1 @ PSQ + StoreUnit | `in_window` / `amo_rec` state the pre-own-reserve reading | **APPLIED** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:129`, `:261`; `LSQv2_StoreUnit_SubBlock_Spec.md:139`, `:225`, `:246` |

### 1.2 §12 R2 — `PSQCredits` owned by the PSQ, parent FF deleted (closes H7/C1-11)

| # | Claim / site | Verdict | Evidence |
|---|---|---|---|
| 8 | PSQ §1.1/§2/§3.0/§3.7/§5/§6/§7 — single storage site + four mutators | **APPLIED** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:74` "**The PSQ OWNS it (ADR 0043 §12 R2): this FF is the counter's single st[orage site]**"; `:110` "**Single owner …** the parent … does not keep its own counter (`state_psq_credits` is deleted…)"; `:187` (cancel increments `free_credits`); `:229`; `:244`; `:259` |
| 9 | parent §2 row **deleted** + §1.2a/§3.1 #2/§3.6/§4.1/§6 read-combinationally | **APPLIED** | `LSQv2_LSQParentCL_SubBlock_Spec.md:83` "~~`state_psq_credits`~~ \| — \| **DELETED (ADR 0043 §12 R2; closes H7/C1-11)**"; `:99`; `:155`; `:158`; `:174` "**No credit FF here** (R2…)"; `:206` |
| 10 | Block §0/§2.2/§2.6/§6.4a/§7/§8 | **APPLIED** | `LSQv2_Block_Spec.md:39`, `:156`, `:202` ("exactly ONE storage site … Sweep assert: exactly one writer set"), `:457`, `:485`, `:498(b)`, `:550` |
| 11 | LQSupport §1.1a + §5 + §7 re-worded to "the PSQ's counter, read by the parent" | **APPLIED** | `LSQv2_LQSupport_SubBlock_Spec.md:38` "it is **the PSQ's counter** (`free_credits`, PSQ §2), **read by the parent** … the parent holds no credit FF"; `:130` |
| 12 | **LQSupport §1.1** (the ADR-carried bullet) — the same file, one screen above the fixed §1.1a | **NOT APPLIED** → **CL-01 (H)** | `LSQv2_LQSupport_SubBlock_Spec.md:18` "The `PSQCredits` counter arithmetic (init `PSQSize + ORBSize`, `nsLsElem` decrement at admission, STA-time release, drain frees) **lives in the parent (LSQParentCL §2/§3.1)**" |
| 13 | VSQ §3.1/§5/§7 — no credit accounting | **APPLIED** | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:96`, `:189`, `:222` |
| 14 | set-wide: no duplicate credit arithmetic survives | **APPLIED-BUT-INCOMPLETE-ACROSS-SIBLINGS** (row 12 is the only survivor; all 8 other `state_psq_credits` hits are strike/census notes) | sweep of `state_psq_credits` / `free_credits` / `reserve_credits` over all 15 files |

### 1.3 §12 R3 — LRQ allocates at GENERATION; s3 = replay re-enqueue only (closes H9/C1-3/C1-4)

| # | Claim / site | Verdict | Evidence |
|---|---|---|---|
| 15 | LRQ: `generation_alloc` port, `free_count ≥ k` atomic prealloc, hard raise moved to generation, s3 = fate edge | **APPLIED** | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:37` "`generation_alloc` … **The birth edge** (R3/H9/C1-3) … 1 call, **atomic and combined**"; `:97` "**Birth (`generation_alloc`) — at the SOURCE, not at s3**"; `:155` "holds cflow generation when **`free_count < k`** … one atomic combined step"; `:208` (the s3 hard raise retired); `:192`/`:193` |
| 16 | LoadUnit §1.2 `enqueue` re-worded ("never allocates") + §1.0 rows 3/4 + §3.1a #3 | **APPLIED** | `LSQv2_LoadUnit_SubBlock_Spec.md:75` "the pass's *fate* edge … **This edge never allocates.** The **FIRST alloca[tion is at generation]**" |
| 17 | Block I12/§2.2/§4 row 8/§6.1 step 4/§6.4 step 3/§7/§8 | **APPLIED** | `LSQv2_Block_Spec.md:69`, `:152`, `:347`, `:421`, `:450`, `:486`, `:525` |
| 18 | VLQ (ADR-named sibling) | **APPLIED** (as the I12 supersession note) | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:20` "~~I12 (old form) … `LRQSize == VLQSize`~~ — **SUPERSEDED** … the LRQ is generation-backpressured" |
| 19 | **parent W6** — the wiring row that owns the LRQ edge | **NOT APPLIED** → **CL-02 (H)** | `LSQv2_LSQParentCL_SubBlock_Spec.md:57` "\| W6 \| LoadUnit **s2/s3** → LRQ \| LRQ **`enqueue(cflow, cause, …)` — ONE LRQ entry per load cflow at generation** …" (no `generation_alloc` row anywhere in W1–W18). LRQ itself flags this: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:27` "the parent's W6 row names the s2/s3 edge and **must add** the generation edge" |
| 20 | **LQSupport §1.1** alloc-width note (the FreeList consumer table) | **NOT APPLIED** → folds into **CL-02 (H)** | `LSQv2_LQSupport_SubBlock_Spec.md:32` "**Alloc width** per consumer: … LRQ = `LoadPorts` (**allocation happens at load s2/s3, one per pipeline pass**)" |

### 1.4 §12 R4 — RETIRE vs FREE/DEALLOC as two named events (closes H3; fixes `VSQ:94`)

| # | Claim / site | Verdict | Evidence |
|---|---|---|---|
| 21 | VSQ: "clear `allocated` at retire" struck; three pointers; §3.2 split #1a/#1b; §3.3/§3.6/§4/§5/§6/§7/§8 | **APPLIED** | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:101` "**RETIRE and FREE/DEALLOC are two distinct events (ADR 0043 §12 R4 — the pre-R4 draft conflated them; `VSQ:94`'s "clear `allocated` at retire" is struck.)**"; `:75` "**RETIRE does NOT clear it (R4)**"; `:82-84` (`state_enq_ptr`/`state_retire_ptr`/`state_dealloc_ptr`); `:103` (#1a FREE/DEALLOC), `:105-111` (#1b RETIRE); `:198` (`test_r4_retire_vs_free.py`); `:211`, `:221` |
| 22 | PSQ §1.2/§3.5/§3.8/§6/§7 — the drained fact feeds FREE, not RETIRE | **APPLIED** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:56` "**The drained fact feeds the VSQ FREE, not the VSQ retire (ADR 0043 §12 R4)**"; `:165`; `:49`(VSQ read row) |
| 23 | Block §0 `canWB`/§3.1 retire-key note/§6.2 steps 4–6/§6.4a step 5/§7/§8 | **APPLIED** | `LSQv2_Block_Spec.md:430` (step 4 RETIRE, "**The entry stays `allocated`**"), `:431` (step 5 drain), `:432` (step 6 FREE/DEALLOC + the no-aliasing guarantee), `:460`, `:487`, `:526`, `:551` |
| 24 | parent R1-walk wording (W12 + §3.3) | **APPLIED** | `LSQv2_LSQParentCL_SubBlock_Spec.md:63`, `:124` |
| 25 | dealloc-pointer **name** consistency | **PARTIAL** → **CL-14 (L)** | Block `:432`/`:551` say "the **dealloc pointer** (= the current `state_deq_ptr`)" (ADR's phrasing) but the VSQ renamed the field `state_dealloc_ptr`; `state_deq_ptr` no longer exists in the VSQ spec (it survives only in VLQ, a different queue) |

### 1.5 §13 R5 / R1-amendment / ORB-no-drain liveness / R6

| # | Claim / site | Verdict | Evidence |
|---|---|---|---|
| 26 | RAW registration **and** release re-keyed to the visibility condition | **APPLIED** | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:19`, `:57` ("**The registration and release key (ADR 0043 §13 R5)**"), `:83` (`is_before(visibility_frontier, req.sq_snap)`), `:93` (`is_not_before(visibility_frontier, …)`), `:154`, `:165` |
| 27 | **RAW §0's pre-existing I17 bullet** — the same section, four lines below the R5 bullet | **NOT APPLIED** → **CL-03 (H)** | `LSQv2_LoadQueueRAW_SubBlock_Spec.md:21` "**ADR 0043 §10 (VSQ-id frontiers, I17):** … **the release test is `is_not_before(st_addr_ready_frontier, sq_snap)`** over VSQ ids" — contradicts `:19` ("the release condition is **`is_not_before(visibility_frontier, sq_snap)`**") and `:56` (which demotes `st_addr_ready_frontier` to "a **diagnostic/status read only**") |
| 28 | LoadUnit row 6b **struck**; row 6 = complete with no other gate; §1.3/§3.5/§5/§6/§7 re-scoped | **APPLIED** | `LSQv2_LoadUnit_SubBlock_Spec.md:159` "\| ~~6b~~ \| ~~… the pass parks~~ \| **STRUCK (ADR 0043 §13 R5)**"; `:158` (row 6 "**no other gate — the I18 visibility gate is STRUCK**"); `:161` (Row-6 note); `:171` ("**this park is the D-Cache wait ONLY**"); `:237`, `:263`, `:276` |
| 29 | LRQ §3.2a rewritten (gate struck, read retained, no hold, no cause) + §1.2/§3.3/§3.8/§4/§6/§7 | **APPLIED** | `LSQv2_LoadQueueReplay_SubBlock_Spec.md:106-116` ("**That gate is STRUCK** … **no row-6b park, no hold on the LRQ entry for visibility**"); `:48`, `:52`; `:135`; `:169`; `:198`; `:211` |
| 30 | the store's RAW check fires on PSQ entry (STA s1 / promotion) | **APPLIED** | `LSQv2_StoreUnit_SubBlock_Spec.md:76` ("**C1-10a — when the RAW query fires (both paths, stated)**"), `:78`, `:127`; `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:181`; `LSQv2_LoadQueueRAW_SubBlock_Spec.md:20`, `:40` ("**Two arrival sites, one port**") |
| 31 | PSQ §3.8 `visibility` frontier re-scoped (no longer a load-completion gate) | **APPLIED** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:195` "**I18's condition, re-scoped by §13 R5 (its hold is now program order, not a load park)**" |
| 32 | R1 amendment = three conjuncts @ VSQ (§0/§1.2/§2/§3.2 #1b/§4.2/§5/§6/§7/§8) | **APPLIED** | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:16`, `:18`, `:47`, `:50`, `:51`, `:80` ("this bit is one of THREE r[etire conjuncts]"), `:105-113` (#1b "all THREE conjuncts"), `:176` (§4.2 latency row), `:185`, `:197`, `:219`, `:232` |
| 33 | R1 amendment @ PSQ (fact producer: §0/§1.1/§1.2/§3.4/§7) | **APPLIED** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:20`, `:43`, `:52`, `:141-146` ("§3.4 Retire mark (`set_can_wb` — R1's executed-gate, **as amended by §13 R5**)"), `:262` |
| 34 | R1 amendment @ Block (I4/§0 rows/§2.6/§6.2 step 4/§6.4a step 5/§7/§8) | **APPLIED** | `LSQv2_Block_Spec.md:45`, `:53`, `:61`, `:203`, `:430`, `:460`, `:491-492`, `:536` |
| 35 | R1 amendment @ parent (W12 + §3.3 → three conjuncts) **and** StoreUnit `set_executed` → "1 of 3 conjuncts" | **APPLIED** | `LSQv2_LSQParentCL_SubBlock_Spec.md:63` ("**AMENDED (R5, ADR §13): the retire condition is executed ∧ cflows-PSQ-resident ∧ RAW-check-complete**"), `:124`; `LSQv2_StoreUnit_SubBlock_Spec.md:69` "`executed` is **one of three** conjuncts of R1's amended retire gate … the other two are the PSQ's facts" |
| 36 | ORB-no-drain liveness invariant @ PSQ §3.5/§3.6 + Block I18 | **APPLIED** | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:21`, `:153` ("**The drain engine has no ORB interface (§13 R5's liveness invariant, stated where it binds)**"), `:173` ("**Promote-oldest / evict-youngest — … why it is load-bearing (§13 R5)**"), `:240`; `LSQv2_Block_Spec.md:75`, `:459`, `:491`; `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:113`, `:220` |
| 37 | R6 `SEGMENT ∧ nf = 0` hard-raise @ VectorLSQ §3.1 #1 (+§2/§6/§7/§8 #8) | **APPLIED** | `LSQv2_VectorLSQ_SubBlock_Spec.md:85-89` ("**RULED by ADR 0043 §13 R6: a `SEGMENT ∧ nf = 0` arrival is a HARD RAISE**"), `:95`, `:171`, `:193`, `:204` ("**CLOSED**"); cross-refs `LSQv2_Block_Spec.md:493`, `:539`. Neutrality residue: 0 live hits (the 3 `neutral*` hits are all strike notes) |
| 38 | parent §3.4 `visibility_frontier` row re-scoped (the R5R6 fixlog's #1 "new inconsistency") | **APPLIED** | `LSQv2_LSQParentCL_SubBlock_Spec.md:136` "**R5 SUPERSESSION:** the former 'load-completion gate' / LoadUnit row-6b park is **struck** … the load no longer gates its completion on this frontier" |
| 39 | `[g-R5-facts]` publication-home note in the parent | **APPLIED** | `LSQv2_LSQParentCL_SubBlock_Spec.md:164` "**[g-R5-facts — routing home (R5, ADR 0043 §13)]** … **This spec is their natural publication home**"; twins at `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:232`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:143-146`, `LSQv2_Block_Spec.md:203` |
| 40 | set-wide: no live "load-completion gate" text survives | **APPLIED** | 20 hits of `load-completion gate|completion gate` across 6 files — every one is a STRUCK/RE-SCOPED/supersession note (Block `:75,:325,:347,:350,:422,:541,:554`; parent `:136`; LRQ `:9,:48,:106,:108,:135,:198,:211`; LoadUnit `:88,:159,:276`; PSQ `:195,:243`) |

### 1.6 The ~34 text/wiring findings (Review A H/M/L + Review B C1/F1/F3/S1/Q1)

| # | ID | Source | What the fix had to be | Site(s) | Verdict | Evidence |
|---|---|---|---|---|---|---|
| 41 | **H1 / B-2** | A §2.1 / resp | `SEGMENT(nf)` per-uop count → `VLEN/EEW` with `field_idx` per uop; widths/bounds re-derived | Block §2.1/§2.6/§3.5(a)#1; VectorLSQ §2/§3.4/§6; TB §3 | **APPLIED** | `Block:296` "**`SEGMENT` = `VLEN/EEW` per uop with `field_idx` per uop** … the pre-Gate-2 row `(nf+1)·(VLEN/EEW)` is **struck** (H1/B-2 …)"; `Block:138`, `:196`, `:201`; `VectorLSQ:81`, `:162`; `TestbenchInjection:63`-region |
| 42 | **H2** | A / resp → R1 | the AMO-DRAIN cycle broken with no new term | Block §6.3; LoadUnit §3.9 | **APPLIED** (via R1) | rows 1, 3 |
| 43 | **H3** | A / resp → R4 | one ruling on "VSQ free condition" | VSQ §3.2; PSQ §3.5 | **APPLIED** (via R4) | rows 21, 22 |
| 44 | **H4 / C1-1 / B-1** | A+B / resp | re-key `uops[]` off bare `rob_idx`; MB arbitration tie-broken by `uop_idx` | Block §0/§3.5(a)#3/§4 row 13; VectorLSQ §0/§1.1/§2/§3.1#3/§3.5; MB §3.2#6 | **APPLIED** | `Block:34` "**`rob_idx` alone is NOT unique** (H4/C1-1)"; `Block:298`; `VectorLSQ:70` "`uops[uop_id]`", `:102`; `MergeBuffer:95` "**oldest `(rob_idx, uop_idx)` first — ascending `uop_idx` breaks the tie**" |
| 45 | **H5** | A / resp | ONE definition `uop_id := (vsq_id, uop_idx)`; align the three spellings | Block §0; VSQ §2/§3.5; StoreUnit §1/§1.1/§2/§3.5/§3.9; VectorLSQ; MB; TB | **PARTIAL** → **CL-06 (M)** | `Block:41` "**`uop_id := (entry_id, uop_idx)`** … (the ONE definition)" **vs** `Block:34` "the uop identity is **`(rob_idx, uopIdx)`**" and `Block:298` "the per-uop identity is `(rob_idx, uopIdx)` — **the `uop_id` of §0**"; `VectorLSQ:102/:109` "addressed by `(rob_idx, uop_idx)`"; `MergeBuffer:95`. The Block fixlog's own **Flag #1** asked for confirmation and it was never resolved |
| 46 | **H6 / C1-8** | A+B / resp | `sq_phys_idx` ≡ VSQ id only; `ps_idx`/`orb_idx` for entries; drop PSQ:32's slot reading | Block §0/§3.1/§3.6/§6.3/§7/§8; PSQ §1/§1.1/§8; StoreUnit §1/§2/§3.3 | **APPLIED** | `Block:42`, `:251`, `:497`; `PSQ:~32`-region + `:275`-region ([g-14] records the negative); `StoreUnit:139`, `:225`; 8 files carry `uop_id`, all consistent on the key space |
| 47 | **H7 / C1-11** | A+B / resp → R2 | single credit owner | see §1.2 | **APPLIED-BUT-INCOMPLETE-ACROSS-SIBLINGS** | rows 8–14; the survivor is `LQSupport:18` (**CL-01**) |
| 48 | **H8 / F1-1** | A+B / resp → R5 | either wire the consumer or rule the conservative form | RAW/LRQ/LoadUnit/parent/Block/PSQ | **APPLIED** (ruled, then re-scoped coherently by R5 in all 6 files) | rows 26–31, 38, 40 |
| 49 | **H9 / C1-3 / C1-4** | A+B / resp → R3 | generation-time allocation; s3 = re-enqueue; `free_count ≥ k` | see §1.3 | **APPLIED-BUT-INCOMPLETE-ACROSS-SIBLINGS** | rows 15–20; survivors are parent W6 + LQSupport §1.1 (**CL-02**) |
| 50 | **H10 / C1-9** | A+B / resp | `write_addr` bound re-derived to `psLsElem ≤ MaxFlowNum` | PSQ §1.1/§3.1/§8; StoreUnit §1.2/§3.1a/§3.2 | **APPLIED** | `PSQ:40` "… `≤ MaxFlowNum)`"; `PSQ:116` "**Slot bound (H10/C1-9)** … **not** by `storeAddrPorts + VStoreAddrPorts`"; `StoreUnit:126`; `PSQ:269` ([g-5a]) |
| 51 | **H11 / F3-1** | A+B / resp | live `ByteMaskW` → `BytePresentW` + a sweep test | LQSupport §1.3/§6/§7 | **APPLIED** | `LQSupport:56` "key = **`BytePresentW`**-bit byte-present bitmap (H11/F3-1 …) `ByteMaskW` has **no live use anywh[ere]**"; `:143` (`test_mask_key_width.py`). Set-wide: the only other `ByteMaskW` hits are `Block:143` (struck row) |
| 52 | **H12** (disputed-and-split) | A vs B / resp §3.2 | strike `RAW:79`'s "eligibility form is the same test"; **keep** §3.3 P1 unchanged; state `vsq_ref = None`; make the test writable | RAW §0/§1.1/§2/§3.1 #1/§3.3/§6/§7 | **APPLIED — both halves** | `RAW:84` "**H12 FIX** … there is **no** 'eligibility form of the same test'"; `RAW:17` "**MATCH SITE ONLY (H12)**"; `RAW:70` "**`None` for ordinary loads** … Used ONLY by the match-site guard"; `RAW:102` (P1 guard kept verbatim); `RAW:141` (`test_intra_uop_guard.py` written, incl. "registration does not consult `vsq_ref`") |
| 53 | **H13** | A / resp | the MB beat carries a **byte-key set**; `elem_valid[e]` derives from keys | MB §1.1/§2/§3.1#2/§3.4#1/§6/§7; PSQ §3.5; LoadUnit §1.2/§3.1a; TB §4#6 | **APPLIED** | `MergeBuffer:46`, `:69`, `:80` ("**Byte-key write (H13 — the beat carries a key set, not a range)**"), `:105`, `:150`, `:169`; `PSQ:158`, `:239`; `LoadUnit:79`; `TestbenchInjection:74` |
| 54 | **M1 / L5** | A / resp | `commit_loads` frees nothing; a failing/parked uop holds the entry | Block §6.1 step 6; VLQ §3.5 | **APPLIED** | `Block:423` "the port **frees nothing** … *(Prior wording attributed the free/hold-open behavior to `commit_loads` itself — corrected per M1)*"; `VLQ:119` |
| 55 | **M2 / g-15** | A / resp | cflow compute is StoreUnit/LoadUnit §3.1a; Block §4 row 13 attribution fixed; VectorLSQ disclaims | Block §4 row 13; VectorLSQ §0/§3.3/§3.4/§5 | **APPLIED** | `Block:352` "**NOT the cflow computation** … (M2 — this row previously assigned the mechanism here, contradicting both owner specs)"; `VectorLSQ:24`, `:149` |
| 56 | **M3** | A+B / resp | `resolved_addr` = VA + line PA + `bank_map` | LRQ §0/§1.3/§2/§3.6/§6/§7 | **APPLIED** | `LRQ:80` "**the VA + line PA + bank_map** … **M3: the VA is included because the re-translate path needs it**" |
| 57 | **M4** | A / resp | define the producing event + how a pulse carries an epoch (or make it a level) | parent §1.2a/§2/§3.4/W16/§6/§8 | **APPLIED at the producer; NOT ALIGNED at the consumers** → **CL-04 (H)** | producer: `Parent:86` (`state_tlb_walk_epoch[tid]`, monotone), `:138` ("**Carrier: a LEVEL, not a pulse** … re-arms … iff `state_tlb_walk_epoch[tid] ≠ stale_epoch`"), `:224` ([g-P4]); consumers: `LRQ:53` "`tlb_walk_done`: **epoch/event pulse**", `LRQ:123` wake = "**`tlb_hint_id ∈ tlb_walk_done`**", `Block:324` "an **epoch/event pulse**" |
| 58 | **M5** | A / resp | `sq_empty` in LRQ §1.2 + published by the parent | LRQ §1.2; parent §1.2a/§3.4/§6 | **APPLIED** | `LRQ:54` "**Parent publication table** … **Not derived locally**"; `Parent:42`, `:140` ("**M5 FIX — a published status, not an orphan input**"), `:209` |
| 59 | **M6** | A+B / resp | ratify the VSQ as the age-matrix home; fix LQSupport's note | VSQ §1.3/§3.4; PSQ §2/§3.3/§5; LQSupport §3.5/§5; parent §2; RAR §0 | **APPLIED (all five sites)** | `VSQ:59` "**This structure is its HOME (M6)**", `:139`; `PSQ:68` "**No PSQ-side age matrix (M6)**", `:129`, `:221`; `LQSupport:110` ("**Correction (M6)**" per the fixlog); `Parent:90`; `RAR:18` (g-P3) |
| 60 | **M7** | A / resp | state the promote-or-drain wake producer (PSQ side **and** LRQ side) | PSQ §3.3/§3.6/§3.8/§4/§6; LRQ §1.2/§3.2/§3.8/§6 | **APPLIED both sides** (the S-fixlog's "LRQ still says drain only" seam is closed) | `PSQ:178` "**The promote-or-drain wake (M7)** … both halves are produced here", `:214`; `LRQ:47` "(blocking store drained **or promoted** — §3.2)", `:126` (`is_not_before(drain, block_ref) ∨ promoted(block_ref)`) |
| 61 | **M8** | A / resp | declare the entry-driven re-translation port + a parent W-row | PSQ §1.3/§3.9/§8; StoreUnit §1.2/§3.2#3/§3.8/§5 | **APPLIED (port declared; W-row flagged [g-16], not invented)** | `PSQ:60` "this structure declares the **`translate_req` re-issue output**", `:242`, `:275` ("**[g-16 — new, from the M8 fix]** … the parent spec's W-table names no row"); `StoreUnit:5`-region/§1.2 split |
| 62 | **M9** | A / resp | state the two empty-window preconditions | Block §6.3; LoadUnit §3.9 | **APPLIED** | `Block:440` "(a) a drained entry is never a forwarding candidate …; (b) the AMO's own SQ half is excluded by the **`sq_snap` boundary itself**"; `LoadUnit:23`-region |
| 63 | **M10** | A / resp | name the `aq_class` and `barrier` carriers | LoadUnit §1.1/§3.3#1; StoreUnit §1.1/§3.1#4/§8 | **APPLIED (both carriers named; [g-18] flags the frozen-port widening)** | `LoadUnit:58` "**`aq_class` carrier (M10 …):** … carried … by the **dispatch-latched pending table keyed by `lq_idx`** — the same Q-5′ table"; `StoreUnit:52` (`flags{…, **barrier**}`), `:115`, `:255`, `:264` ([g-18]) |
| 64 | **M11 / C1-12** | A+B / resp | strike the parent's `sc_released` route; tag [g-11] | parent §3.3/§8; PSQ §7/§8 | **APPLIED** | `Parent:223` "**[g-11]** `sc_released` … the parent's route to it is **struck** here"; `PSQ:251`, `:272`. Set-wide: the 3 remaining parent `sc_released` hits are `:124`(retirement prose)/`:216`/`:223` |
| 65 | **M12 / F3-2** | A+B / resp | `st_addr_ready_ptr` → `st_addr_ready_frontier`; delete the phantom `st_addr_ready_vec` | StoreSet §3.5/§6/§7 | **APPLIED** | `StoreSet:119` (live row uses `st_addr_ready_frontier`), `:159` "the former `st_addr_ready_ptr` name is **retired**, M12/F3-2; **no `st_addr_ready_vec` exists to consult**", `:174`. All `_ptr`/`_vec` hits are retirement notes |
| 66 | **M13** | A / resp | define or strike "keep-window" | parent §3.2 order 3/§7; **Block §6.6** (the 1st cross-family leftover) | **APPLIED (both files)** | `Parent:110` "**the whole cancel IS this row** (M13 — the v1 positional 'keep-window' is **STRUCK** …)"; `Block:468` "selected by the PSQ `redirect_clean` mechanism … **the v1 positional 'keep-window' language is struck, M13**". The P-fixlog's "STILL OPEN — Block §6.6" is therefore closed |
| 67 | **M14** | A / resp | state the data-only ORB entry's release | PSQ §3.2/§3.6/§3.7/§6/§8 | **APPLIED** | `PSQ:216` ("the data-only-ORB read-out-and-free of §3.2"), `:241` (`test_redirect_clean.py` "…**and a data-only ORB entry, §3.2 case (b)**"), `:276` ([g-17]) |
| 68 | **M15** | A / resp → R6 | rule the `nf = 0` meaning | VectorLSQ §2/§3.1/§6/§8 | **APPLIED** (via R6, row 37) | — |
| 69 | **M16 / C1-6** | A+B / resp | MB W5 payload → `(tid, [(lq_idx, rob_idx)])` | MB §1.2/§3.2#3/§6/§7; VLQ §1.1/§3.2 | **APPLIED** | `MergeBuffer:55` "**`(tid, [(lq_idx, rob_idx)])`** — `lq_idx` = the slot's `entry_id`"; `VLQ:34` (`marks: [(lq_idx, rob_idx)] ≤ LoadPorts + VLoadPorts`); `Parent:56` (W5) |
| 70 | **M17** | A / resp | one `vec_exec_context` producer (the parent's W2a) | parent §1.2 W2a; VectorLSQ §1.2/§7; MB §0/§1.1/§3.2#4/§6/§7; LoadUnit §1.1 | **APPLIED (all four voices aligned — the V-fixlog's "half-fixed" seam is closed)** | `Parent:53` (W2a row exists); `VectorLSQ:56` "~~`vec_exec_context`~~ … **NOT produced here (M17)**", `:187`; `MergeBuffer:45` "**Parent W2a row** … **M17: ONE producer**", `:156` (`test_exec_context_producer.py`), `:173` |
| 71 | **M18 / g-V5** | A / resp | `uop_idx` on the vector execute ports | Block §3.5(a); VectorLSQ §1.1; parent W2; TB §3 | **APPLIED** | `Block:307-310`; `VectorLSQ:47-48`; `Parent:52` ("**`uop_idx` is the M18 per-uop selector**"); `TestbenchInjection:59` |
| 72 | **M19** (set-coherence → the record corrections) | A §5/§6 / resp §4 | 5 retractions; g-8 tombstone → 28; class tallies; **audit-row location fixes**; ADR Status; 0041/0042 notes; plan-set Status | `audit_2026-10-04-gate2-consolidated.md`; ADR 0043; ADR 0041/0042; plan-set | **PARTIAL** → **CL-08/09/11 (M)** | retractions `:63-67` ✓ (5), "28 IDs; g-8 never existed" `:73` ✓, Lane-A correction `:69` ✓; **class tallies explicitly deferred** `:66`; **audit-row location not fixed** (`audit_2026-10-04-gate2-block.md` row 24 still claims "§4 row 15 + §7 updated" and is not in the commit's file list); ADR/plan-set status lines stale (rows 88–89) |
| 73 | **M20** | A / resp | retire `flow_fault` as live vocabulary | MB §1.0/§1.1/§3.4/§7; LoadUnit §1.2 | **PARTIAL by design** → **CL-15 (L)** | `MergeBuffer:103` ("M20: this section's heading previously read `flow_fault` …"), `:172`; but `LoadUnit:80` still carries the live port row "\| vector `flow_fault` \| MergeBuffer …" — recorded as a cross-family naming item, never renamed |
| 74 | **M21 / C1-7** | A+B / resp | make `cbo_blocked` reachable (fix the filter/rule pair) | PSQ §3.3/§6 | **APPLIED** | `PSQ:126` ("**Suppliers** … `¬cbo(clean/flush/inval)`"), `:127` ("**Blockers** — entries that **match the key but supply nothing**"), `:133` ("youngest is a **blocker** … → **`cbo_blocked`** … This is the branch C1-7 fo[und unreachable]"), `:236` |
| 75 | **M22 / C1-10a** | A+B / resp | declare the promotion-time RAW output (or fold to g-V4) | StoreUnit §1.2/§3.1a/§3.2#1b/§4/§6; PSQ §3.6/§4/§8 | **APPLIED (rule declared; shape flagged [g-19]/[g-V4-adjacent])** | `StoreUnit:76`, `:127`, `:265` ([g-19]); `PSQ:181`, `:277` |
| 76 | **C1-2** | B / resp | one record-free statement (STA-complete ∧ STD-trigger-delivered) | Block §2.2/§2.6/§6.4a/§8; VectorLSQ §2/§3.3#3/§6/§8#2 | **APPLIED** | `Block:204` ("**Vector-uop record free condition (C1-2, one statement)**"), `:457`, `:160`, `:552`; `VectorLSQ` §3.3 #3 + §8 #2 CLOSED |
| 77 | **C1-5** | B / resp | strike LoadUnit's "head+tail entry pair"; align to RAR's one-per-cflow law | RAR §0/§3.1#1/§3.5/§5/§6/§7; LoadUnit §3.6#7/§6 | **APPLIED both sides** | `RAR:17` "**C1-5 (ONE registration per cflow — the univocal law; this file is the authority for it)**", `:131`; `LoadUnit:183` "**RAR: the pair registers ONE RAR entry, not two (C1-5 — RAR's law)**", `:257` |
| 78 | **C1-10b** | B / resp | declare the VSQ `executed` setter | VSQ §1.1/§2/§3.5/§4.2/§8; StoreUnit §1.2/§3.2/§3.3/§3.4/§3.5/§3.9/§4/§6 | **APPLIED** | `VSQ:41` (`set_executed` callee, producers named, single-writer), `:80`, `:143`, `:176`, `:230` ([g-V4-adjacent]); `StoreUnit:69`, `:129`, `:196-197`, `:228-229`, `:253` |
| 79 | **F1-2 / C-10** | B / resp | LoadUnit `translate_req` carries `cmd ∈ {ld, atom_w}` | LoadUnit §1.2/§3.1#2/§3.9 | **APPLIED** | `LoadUnit:69` "`cmd` is the **3-valued command class** (C-10/F1-2 …): `ld` … **`atom_w` for the `is_amo_half` cflow**"; `:122` |
| 80 | **F3-1 / F3-2** | B / resp | the two live stragglers | LQSupport §1.3; StoreSet §3.5 | **APPLIED** | rows 51, 65 |
| 81 | **S1 / S1a** | B / resp | `MaxThreads` value row (or a flag) | Block §2 one-width-home table | **APPLIED as a flag** | `Block:122` "\| `MaxThreads` \| config (`P.MaxThreads`; **1** in the bare-metal testbench) … **[GAP S1a:** … Flagged, not invented.]" |
| 82 | **L1** | A / resp | the five dangling `Block §6a` refs | LoadUnit ×3, VLQ ×2 | **APPLIED** | set-wide `grep "Block §6a"` = **0 hits** (PC-4) |
| 83 | **L2** | A / resp | repoint the 10 (+1) dead ADR/XS links | Block header line 9 + the XS behavior-source link | **APPLIED** | link-checker over all 15 specs: **0 dead**; the Block header's **16** ADR targets all resolve (incl. the cross-area `../superpowers/o3_control/adr/0010-p7-squash-positions-robidx.md` and `../xiangshan/xiangshan-lsq-spec.md`); PC-2 proves the checker detects dead links |
| 84 | **L3** | A / resp | define `uopNum`/`uopNum_max`, `vl_eff`, `sc_rec` | Block §2.1 ×2, §0 ×2, §1 | **APPLIED** | `Block:136` (`uopNum` formula + XS provenance), `:137` (`uopNum_max = 8`), `:35` (`vl_eff`), `:36` (`sc_rec`) |
| 85 | **L4** | A / resp | `LQIdxW` (not `LqIdxW`); `bank_map` (not "bank map") | Block §2 note/§7 sweep(d)/§8; **all sub-blocks** | **PARTIAL** → **CL-07 (M)** | canonical note `Block:126` ✓, but **live** `LqIdxW` survives at `VLQ:16` ("widths symbolic (`LqIdxW`)") and `VLQ:27` ("`LqIdxW = ceil(log2(VLQSize))`"), and "bank map" is live prose in ≥7 files (parent `:62`, LoadUnit `:17/:60/:74/:79/:117/:126/:177`, MB `:12/:23/:46/:80`, PSQ `:158`, StoreUnit `:163`, VectorLSQ `:103/:149`, LRQ `:197/:216`). `Block:498(d)` asserts "zero hits" |
| 86 | **L5** | A / resp | folded into C1-2/M1 | Block §6.1 step 6 | **APPLIED** | row 54 |
| 87 | **L6** | A / resp | CONTEXT records for the 6 coined symbols | `CONTEXT.md` | **APPLIED** | `CONTEXT.md` hits: `BankAddrW` 1 (`:757`), `BytePresentW` 1, `VStdEntries` 1, `VecUopEntries` 1, `NSQSize` 1 (`:761`), `FlowIssueRate` 1 (`:763`), plus `ORBSize` (`:762`) |
| 88 | **L7** | A / resp | `ElemIdxW` disposition + all index widths homed in Block §2 ("no local constant") | Block §2 table/§2.1/§3 preamble/§7 sweep(c) | **PARTIAL** → **CL-07 (M)** | `Block:111-122` table ✓, `:139` (`ElemIdxW` **Reserved**) ✓; but `Block:216` claims "**no local `...IdxW = ceil(log2(...))` line exists in any `LSQv2_*` spec**" while 6 files carry one (`RAR:31` `RarIdxW`, `RAW:33` `RawIdxW`, `PSQ:33`, `VectorLSQ:32`, `VLQ:27`, `VSQ:31`), and `RarIdxW`/`RawIdxW` have **no row** in the one-width-home table |
| 89 | **L8** | A / resp | remove the ADR 0041 same-file contradiction | Block §3.1 | **APPLIED** | `Block:248` "**NOT frozen: ADR 0041's barrier placeholder shape** … (this line previously read 'ADR 0041 barrier placeholders' in the verbatim list, contradicting §6.5 — L8)" |
| 90 | **L9** | A | (reviewer self-cleared: "OK") | — | **N/A — no fix owed** | Review A `:374-376` |
| 91 | **L10** | A / resp | state or flag `VLoadPorts+1` | Block §2.3 note; VectorLSQ §1.1/§7/§8#6 | **APPLIED as a flag** | `Block:178`, `:184` ("**Flagged — needs a ruling; this spec does not resolve it**"); `VectorLSQ:46` ("**[L10 ruling pending:** the prior '+1' slack was local arithmetic…") |
| 92 | **Q1 / N2 compendium** | B / resp | cause-mnemonic gloss; `set_canWB`→`set_can_wb`; gap-id collisions; `mb_link`; `C_ST block_ref`; `C_RAW` mis-cite; VLQ stale cross-family note; TB API alignment; StoreSet key space | Block §1; parent W12/§3.3; LRQ §1.2/§2/§3.2/§8; VLQ §1.1/§8; StoreSet §0/§1.1/§2/§3.x; TB §3/§4/§6 | **APPLIED** | `Block:102-103` (the 8-mnemonic gloss + the "no `C_DM`/`C_DR`/…" note); `Parent:63` ("**`set_can_wb` is the canonical spelling** … the former `set_canWB` camel form is retired set-wide, N2") — set-wide `set_canWB` = 2 hits, both retirement prose; `LRQ` `[g-L11]`/`[g-L12]` re-keyed (`:215`, `:216`), `mb_link` = "`{mb_index, bank_map}` — the stored minimum" (`:81`), `C_ST block_ref` = `uop.sq_snap` (`:84`, `:125`), `C_RAW` cite → "RAW §3.1–§3.2"; `VLQ:191` ("**Cross-family status (updated — the prior note here was stale, Q1)** … has **landed**"); `StoreSet:16-19`, `:44`, `:46`; `TB:56`, `:59`, `:74` |
| 93 | **Leftover 2** — `field_idx`/`chunk_idx` in Block §3.5(a) | gateABC-consolidated | add both Q-4 fields to the `VecLSQUop` payload | Block §3.5(a) | **APPLIED** | `Block:279-283` (`field_idx` with the Q-4 split rationale; `chunk_idx` "0 when the mode does not chunk") — closes the V-fixlog's "`field_idx` has no home" / VectorLSQ §8 #9 |
| 94 | **Leftover 3** — Block §3.1 "frozen-vs-extended" note | gateABC-consolidated | reconcile §3.1's "signatures unchanged" with the v2 execute-port extension fields | Block §3.1 | **PARTIAL / WRONG FOR THE SCALAR PORTS** → **CL-05 (H)** | `Block:220` "The v1 argument list of each port below is **retained verbatim** … These are **appended, not replacements; the scalar call omits them**" — but `Block:226` still lists `execute_load(lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id)` while `LoadUnit:58` normatively defines the scalar payload as `(tid, rob_idx, sre_id, pc, lq_idx, sq_snap, vaddr_operands, size, is_lr, is_amo_half, strictly_ordered, aq_class, ss_dep{…}, cluster_id, iq_local_id)` (no `squashed`/`predicated`, `vaddr`→`vaddr_operands`); same for `Block:227` vs `StoreUnit:52` (`sq_idx`→`vsq_id`, `flags{…}`) |
| 95 | **Leftover 4** — RAW `store_addr_writeback` bound | gateABC-consolidated (S flagged) | bound → ≤ `MaxFlowNum` per call, one slot per cflow | RAW §1.1 | **APPLIED** | `RAW:40` "… `≤ MaxFlowNum per call, one slot per cflow` — a maximal vector store uop delivers its whole cflow set in one call (scalar carries ≤ storeAddrPorts; **H10/C1-9 aligned**)" — closes the S-fixlog's "only remaining bound too small" |
| 96 | **Leftover 1** — Block keep-window | gateABC-consolidated | see row 66 | Block §6.6 | **APPLIED** | row 66 |

### 1.7 Hygiene claims

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| 97 | "fixed the dead ADR links" (every ADR link in the 15 specs resolves) | **APPLIED** | row 83 + PC-2. Note ADR **0026** genuinely does not exist in `o3_execute/adr/` (43 files, 0001–0043 minus 0026) and no spec links to it |
| 98 | "the 'one width home' table (Block)" | **PARTIAL** → **CL-07 (M)** + **CL-13 (L)** | table present `Block:111-122`; omits `RarIdxW`/`RawIdxW`; §3/§7's absolute "no local definition" claims falsified; `Block:124` contains the **same sentence twice verbatim** |
| 99 | "corrected the earlier Gate-2 consolidated record (5 retracted claims, g-8 tombstone → 28 gaps)" | **APPLIED for the literal claim; PARTIAL for the response's full Gate-C list** → **CL-11 (M)** | `audit_…-consolidated.md:63-67` = exactly 5 numbered retractions; `:73` "the working open list (**28 IDs; g-8 never existed**)"; the gap table itself has **28 rows** (g-1…g-7, g-9…g-15, g-V1…g-V9, g-L11/L12, g-P1…g-P3) and is internally consistent (no g-8, no duplicates). **But** the list was not extended with the fix pass's ≥11 new IDs (`g-5a, g-16, g-17, g-18, g-19, g-19b, g-P4, g-R5-facts, g-dealloc-source, g-V10, S1a`) although the P-fixlog asked for `g-P4` registration and resp §4 asked for "the missing IDs restored as g-16.."; the class tallies are self-declared deferred; audit row 24's location claim was not corrected; the file ends with **no trailing newline** |
| 100 | "ADR 0041/0042 partial-supersession notes" | **APPLIED** | `0041-…md:42` "**Superseded (partial) by [ADR 0043] §10 (2026-10-05, LSQv2 only):** … PURE placeholders … occupy a **VSQ entry only** … ADR 0041 remains the live record for the v1 model."; `0042-…md:48` "**Extended by [ADR 0043] §3/§10 (2026-10-05, LSQv2)** … This ADR remains the live record for the v1 model." |
| 101 | "plan-set status" | **PARTIAL — updated but stale** → **CL-09 (M)** | the commit changed exactly one line: `2026-10-03-plan-set-…md:3` now reads "…**Gate-A/B/C review fixes in progress**. The binding authority is ADR 0043 (its §12 carries **R1–R4**)…" — i.e. the same commit that declares the set closed leaves the plan-set saying the fixes are *in progress* and never mentions R5/R6 |
| 102 | (implied by resp §4 Gate C) "ADR 0043 Status line → Q1–Q40 + applied" | **NOT APPLIED** → **CL-08 (M)** | `0043-…md:3` (edited *by this very commit*) still reads "…+ R1–R4 (Gate-2 review, 2026-10-05). Gate-2 spec edits APPLIED …; **the R1–R4 rulings and the Gate-A/B/C review fixes are the outstanding spec-edit work**" — and the census omits §13/R5–R6 entirely, contradicting the commit's "13 sections: Q1-Q40 + R1-R6" |
| 103 | "new CONTEXT.md term records (R1-R6, cflow/ORB/NSQ vocabulary)" | **APPLIED** | `CONTEXT.md:739` (R1), `:743` (R2), `:747` (R3), `:751` (R4), `:767` (R5 "Visibility hold = RAW registration …"), `:771` (R1 AMENDMENT), `:775` (R6), `:779` (the ORB-no-drain liveness invariant), each with an `_Avoid_:` line; plus `:636` (NSQ/VLD-NSQ withdrawn), `:651` (LRQ as the load's PSQ+ORB), `:655`, `:668` (`nsLsElem`/`psLsElem`), `:680` (VSQ-only placeholders), `:684` (VSQ-id frontiers), `:704` (CBOs), `:711`, `:716`, `:724` |
| 104 | fixlog-vs-spec fidelity: `fixlog_2026-10-05-gateABC-consolidated.md` "Verified closed" | **STALE / FALSE post-R5** → **CL-10 (M)** | `:39` "**The I18 visibility gate is now wired both sides**: parent publishes (P), LRQ §3.2a + §1.2 read + **LoadUnit §3.4 row 6b consume** (L). F1-1 closed." — row 6b is struck and LRQ §3.2a is a re-scope; `:51-52` "**Two items that genuinely need an architect ruling** … (1) the I18 gate's LRQ-side exact form … (2) the `nf=0` segment case" and `:56` "**two ruling items remain** before it is fully closed" — both were ruled (R5/R6) in the same commit |
| 105 | "Every superseded term now clears" (13-term sweep) | **APPLIED** | `state_psq_credits` 8 hits (all strike/census except `LQSupport:18`, row 12), `ByteMaskW` 4 (strike/test/mention), `sc_released` 8 (strike/[g-11]), `st_addr_ready_ptr`/`_vec` 6 (retirement notes), `numLsElem` 4 (strike + "repurposed" definition + a TB negative-case label), `mark_range_committed` 4 (struck rows), `set_can_wb_range` 1 (inside the `set_can_wb` row's strike text), `paddr2` 10 (all supersession), `reg_offset` 4 (retired-by-construction), `flow_map` 2 (strike), `vec_inactive` 8 (strike/superseded), `is_fence_store` 1 (**the frozen `insert_store` arg — the declared exception**), `set_canWB` 2 (retirement notes), `Block §6a` 0 |
| 106 | "shared names uniform (`uop_id`, `sq_phys_idx` = VSQ id, `sq_snap` = pre-own-reserve VSQ id)" | **PARTIAL** | `sq_phys_idx` ✓ (one key space, 3-file agreement), `sq_snap` ✓ (11 files, one meaning); `uop_id` **✗** — two pair-forms both called `uop_id` (row 45 / CL-06). Also `st_addr_ready` vs `st_addr_ready_frontier` is split (StoreSet/RAW/parent use `_frontier`; Block/LRQ/LoadUnit/PSQ/VSQ/StoreUnit use the bare name) → **CL-18 (L)** |

### 1.8 The commit's own mechanical verification claims (re-run independently)

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| 107 | "CRLF=0/CR=0 on all 15 specs" | **CONFIRMED** | per-file `grep -c $'\r'` **inside WSL on the originals**: `CR=0` for all 15 (Block 573 l … VirtualStoreQueue 232 l); all 15 also end with a newline |
| 108 | "all park/one-conjunct references are supersession notes only" | **CONFIRMED for the visibility park; the literal wording is loose** | full `-i park` census (93 hits / 12 files). Every **visibility**-park hit is a strike/re-scope note (Block `:75,:325,:491,:537,:541,:554`; LoadUnit `:159,:161,:171,:237,:263,:276`; LRQ `:108,:114,:116,:135,:169,:198`; PSQ `:195`; VSQ `:113`). The *live* `park` hits are four unrelated legitimate mechanisms: NSQ parking (Block `:47,:157,:328,:342,:456`; parent `:84,:117,:155,:161-162,:211`; TB `:60`), ORB residency (Block `:459`; PSQ `:171`; StoreUnit `:78`), the **retained** row-5 D-Cache park (LoadUnit `:103,:145,:157,:167-173,:179,:193-194,:199,:221,:238,:255-257,:265`), and `C_RAR`/`C_RAW`. One-conjunct census: `executed-gate`/"only safety gate" hits all carry the amendment inline (Block `:53`; PSQ `:20,:141,:237,:251`; VSQ `:83,:107,:185`; StoreUnit `:69`) |
| 109 | "the remaining 'parked uop holds its entry' referents are the still-valid fault-park (R2/R3), not the struck visibility park" | **CONFIRMED** | 3 referents: `MergeBuffer:111` (inside "**The load's R2/R3 mirror** … a parked/failing uop holds its VLQ entry open"), `VLQ:86` (§3.2 completion marking, "A failing or parked uop holds…"), `VLQ:175` (`test_completion_driven_dequeue.py`). None is a visibility referent; no visibility park exists anywhere to be confused with. (Residue: the phrase stays unqualified — the R5R6 fixlog itself notes "the phrase's referent narrowed" without an edit) |
| 110 | "no model or test changed. New content: fixlogs + response + the two reviews" | **CONFIRMED** | `git show --stat 343ccf84b6`: 31 files, all under `src/cpu/pyo3/docs/` (15 specs, 7 fixlogs, response, Review A, `audit_…-consolidated.md`, `status.md`, CONTEXT.md, ADR 0041/0042/0043, plan-set). Zero `.py` files. Review B (`…-fidelity.md`) was already present pre-commit (it is not in the file list) — a trivial wording slip in the commit message |

### 1.9 The overstated / disputed / rejected findings (must NOT have been implemented)

| # | Item | Verdict | Evidence |
|---|---|---|---|
| 111 | Review A's overstatement "Block §7 has ZERO LFST" (downgraded by resp §3.1 to "audit row 24 cites the wrong section") | **NOT IMPLEMENTED as a finding — correct** | `Block:499` still carries `clear_lfst` fire count in §7's metrics; `Block:182` still carries the vector-LFST CSR row in §2.3; `Block:354` still assigns the CSR-gated vector LFST to StoreSetCL. The *downgraded* residue (audit row 24's "§4 row 15 + §7 updated") was **not** corrected → folds into CL-11 |
| 112 | Review B's understatement "the audit record is honest" (resp §3.1 #2: it understates) | **CORRECTED IN THE RIGHT DIRECTION** | `audit_…-consolidated.md:64` retraction #2 names the three live uses (`sc_released`, `st_addr_ready_ptr`+phantom `_vec`, `ByteMaskW`) that falsify "no live normative uses found"; `:69` Lane-A correction. All three underlying defects are now actually fixed (rows 51, 64, 65) |
| 113 | H12 disputed-and-split (resp §3.2) — both halves had to be handled | **BOTH HALVES HANDLED** | half 1 (Review A right): `RAW:79`'s clause struck — `RAW:84` "there is **no** 'eligibility form of the same test'"; half 2 (Review B right): `RAW:102`'s P1 guard **kept unchanged** and `RAW:70` defines `vsq_ref = None` as vacuously-true, and `RAW:141` shows `test_intra_uop_guard.py` **is** writable (Review A's "cannot be written unambiguously" not propagated) |
| 114 | no rejected alternative silently implemented (ADR 0043 "Rejected alternatives": D-1=A, strict FIFO drain, two-rule CAM, ORB-as-slack, bounded swap, VLD-NSQ, whole-instruction load commit, PSQ-slot placeholders, PSQ-position frontiers, AMO-only drain gate, XS NoSpec+BlockBack, within-bundle subtraction, IQ re-issue for Nacks) | **CLEAN** | spot-checked all 13: D-1=B kept (`Block:34`), ORB = real entries (`Block:46`), full bidirectional swap kept (`PSQ:171`), no VLD-NSQ (`Block:69` I12 "there is NO load-side NSQ"), VSQ-only placeholders (`Block:464`), VSQ-id frontiers (`Block:74`), credit-at-edge with "no within-bundle subtraction window" (`PSQ:108`), entry-driven Nack retry (`Block:108`-region/`PSQ:201`) |

---

## 2. Findings

### HIGH

---

**CL-01 · H · R2 incomplete inside the very file the P family edited — the pre-R2 credit owner survives**

- **File:§:line** `src/cpu/pyo3/docs/block_spec_cl/LSQv2_LQSupport_SubBlock_Spec.md` §1.1 (ADR-carried bullet), line **18**
- **Claim source** ADR 0043 §12 R2 ("the parent's `state_psq_credits` FF is **deleted** … All mutators are PSQ-side"); `fixlog_2026-10-05-gateABC-P-parent-support.md` §2 row "R2 (boundary wording) | §1.1a; §5; §7"; commit message "R2 `PSQCredits` owned by the PSQ (parent reads it; the parent FF is deleted)"
- **Quote** "The `PSQCredits` counter arithmetic (init `PSQSize + ORBSize`, `nsLsElem` decrement at admission, STA-time release, drain frees) **lives in the parent (LSQParentCL §2/§3.1)** — the support lib provides only the slot-id allocation primitive…"
- **What is wrong** This is the exact rule R2 deleted, stated as live normative text, and it cross-references **`LSQParentCL §2`** — the row that R2 *deleted* (`LSQv2_LSQParentCL_SubBlock_Spec.md:83` "~~`state_psq_credits`~~ … **DELETED (ADR 0043 §12 R2)**"). The same file contradicts it 20 lines later at §1.1a (`:38` "it is **the PSQ's counter** (`free_credits`, PSQ §2), **read by the parent** … the parent holds no credit FF") and at §5 (`:130` "credit arithmetic lives with the counter's owner, the **PSQ**"). The P fixlog lists §1.1a/§5/§7 as the R2 sites and never mentions §1.1, so the miss is unflagged. An implementer reading LQSupport top-down hits the wrong owner first, and Block §7's own R2 sweep (`Block:498(b)`, "exactly one storage site (PSQ), the parent's occurrence is a read") plus `Block:485`'s FF-census obligation would fail against this sentence.
- **Suggested fix** Rewrite `LQSupport:18` to "…the `PSQCredits` counter is the **PSQ's** `free_credits` (PSQ §2, ADR 0043 §12 R2), read combinationally by the parent's admission router (LSQParentCL §1.2a/§3.1 #2) — the support lib provides only the slot-id allocation primitive…", and delete the `LSQParentCL §2` pointer.

---

**CL-02 · H · R3 incomplete across siblings — the parent's W6 row and LQSupport's alloc-width note both still state the pre-R3 birth point**

- **File:§:line** `LSQv2_LSQParentCL_SubBlock_Spec.md` §1.2 **W6**, line **57**; `LSQv2_LQSupport_SubBlock_Spec.md` §1.1 alloc-width note, line **32**
- **Claim source** ADR 0043 §12 R3 ("every load cflow allocates its LRQ slot **at generation**; the s3 `enqueue` edge is the **replay re-enqueue only**"); `fixlog_2026-10-05-gateABC-L-load.md` Part B row R3 + "New inconsistencies" #3 ("**Two parent-table corrections are needed (W6's stage and the generation edge) — flagged for the P family**"); commit message "R3 LRQ slots allocate at generation (s3 = the replay re-enqueue only…)"
- **Quotes** parent W6: "\| W6 \| LoadUnit **s2/s3** → LRQ \| LRQ **`enqueue(cflow, cause, …)` — ONE LRQ entry per load cflow at generation** …" · LQSupport: "**Alloc width** per consumer: … LRQ = `LoadPorts` (**allocation happens at load s2/s3, one per pipeline pass**)"
- **What is wrong** Both sentences make `enqueue` the allocation site — precisely the conflation R3 exists to kill. The owning specs say the opposite in normative terms: `LSQv2_LoadQueueReplay_SubBlock_Spec.md:37` (`generation_alloc` = "**The birth edge** … 1 call, **atomic and combined**"), `:77` ("**Only `generation_alloc` ever sets it**"), `:97`, and `LSQv2_LoadUnit_SubBlock_Spec.md:75` ("**This edge never allocates.**"). The parent's W1–W18 table — the set's wiring authority — contains **no row for `generation_alloc`**, so R3's birth edge is un-wired on the parent side (the same defect class as `[g-16]`, which *was* flagged for the PSQ re-translate port). The LRQ flags it (`:27` "the parent's W6 row names the s2/s3 edge and **must add** the generation edge"), the P fixlog does not mention W6 at all, and the commit claims the parent-side leftovers are fixed. LQSupport's note additionally fixes the alloc **width** to a per-pipeline-pass model that the k-slot atomic prealloc replaced.
- **Suggested fix** Split parent W6 into W6a (`LoadUnit coalesce stage / scalar s0 → LRQ generation_alloc`, Layer 2–4, `≤ LoadPorts` cflows, atomic) and W6b (`LoadUnit s3 → LRQ enqueue`, the fate edge), and add `[g-…]` only if the routing surface is genuinely unruled. Change LQSupport's LRQ alloc-width cell to "`LoadPorts` cflows/cycle at **generation** (`generation_alloc`, one atomic `do_allocate(k)` — ADR 0043 §12 R3)".

---

**CL-03 · H · R5 incomplete inside RAW §0 — the pre-R5 release key survives four lines below the ruling**

- **File:§:line** `LSQv2_LoadQueueRAW_SubBlock_Spec.md` §0 (Inherited Frozen Decisions), line **21**
- **Claim source** ADR 0043 §13 R5 ("the load's RAW registration **AND release** key on the **visibility condition**"); `fixlog_2026-10-05-R5R6.md` §3 ("§0 **two new bullets** … §3.2 #1 release re-keyed to `is_not_before(visibility_frontier, sq_snap)` + why (the missed-violation case)"); commit message "R5: the load's RAW registration/release keys on the visibility condition"
- **Quote** "**ADR 0043 §10 (VSQ-id frontiers, I17):** `sq_snap` is **a VSQ id** …; **the release test is `is_not_before(st_addr_ready_frontier, sq_snap)`** over VSQ ids; the frontier is published by the **parent**…"
- **What is wrong** §0 line **19** states the R5 rule ("the release condition is **`is_not_before(visibility_frontier, sq_snap)`**") and explicitly warns that the addr-ready form "is **stricter-or-equal in the wrong direction** for the release test (it can release while an ORB-resident older store is still inv[isible])"; §1.2 line **56** demotes `st_addr_ready_frontier` to "a **diagnostic/status read only**"; §3.2 #1 line **93** uses the visibility frontier. Line 21 is therefore a live normative statement of the *struck* key inside the same normative bullet list — the one rule whose error mode is a **missed store-to-load violation** (release too early → the RAW entry is gone before the ORB-resident store's check fires → no nuke → the load keeps stale data). The R5R6 fixlog claims §0 gained "two new bullets" and does not list the I17 bullet as re-keyed, so the strike is incomplete and unflagged.
- **Suggested fix** In `RAW:21`, replace the release-test clause with "…the release test is `is_not_before(**visibility_frontier**, sq_snap)` over VSQ ids (§13 R5 — the addr-ready form is diagnostic-only, §1.2)", or delete the clause and point at the R5 bullet above it.

---

**CL-04 · H · M4's fix is contradicted by the two consumers it names — `tlb_walk_done` is an epoch level in the parent, an id-set pulse in the LRQ and Block**

- **File:§:line** producer `LSQv2_LSQParentCL_SubBlock_Spec.md` §2 line **86** + §3.4 line **138**; consumers `LSQv2_LoadQueueReplay_SubBlock_Spec.md` §1.2 line **53** and §3.2 line **123**; `LSQv2_Block_Spec.md` §3.6 line **324**
- **Claim source** Review A **M4** ("`tlb_walk_done` has no producer rule"); resp §2.2 ("Define the producing event + how a pulse carries an epoch (**or make it a level**)"); `fixlog_2026-10-05-gateABC-P-parent-support.md` §1 row M4 ("**Carrier ruled as a LEVEL with a latched epoch** rather than a bare pulse: new `state_tlb_walk_epoch[tid]` … a stale/Nacked entry latches the epoch at mark time and re-arms iff the published epoch differs")
- **Quotes** parent: "**Carrier: a LEVEL, not a pulse** — the parent holds `state_tlb_walk_epoch[tid]` (monotone FF…) … re-arms its re-translation iff `state_tlb_walk_epoch[tid] ≠ stale_epoch`" · LRQ §1.2: "\| `tlb_walk_done`: **epoch/event pulse** \| Parent publication table …" · LRQ §3.2 `C_TM` wake: "**`tlb_hint_id ∈ tlb_walk_done`**" · Block §3.6: "`tlb_walk_done` (an **epoch/event pulse** re-arming all stale entries' re-translation — Q30's machinery, XS's replay_all shape)"
- **What is wrong** The parent's own row names the consumers ("LRQ `C_TM` wake, **and** LRQ/PSQ/ORB stale-entry re-translation re-arm"), but the LRQ still consumes an **id set** (`tlb_hint_id ∈ tlb_walk_done`, "unless `tlb_walk_done` already covers the id") and still labels the carrier "pulse"; the LRQ's §2 entry field list carries `tlb_hint_id` but **no `stale_epoch` latch**, so the parent's "latch the epoch at mark time, re-arm on `≠`" rule has no field to live in on the load side. Block §3.6 — the publication table's normative description — also still says "pulse". `TestbenchInjection:72`/`:105` *were* aligned to the epoch form (`stale_epoch_sample`, "[g-P4 (carried from LSQParentCL)]"), which makes the LRQ the odd one out. As written the `C_TM` wake is not evaluable against the published carrier. `[g-P4]` records the carrier as unruled **only** in the parent and TB; nothing flags the consumer-side mismatch.
- **Suggested fix** LRQ §1.2 row → "`tlb_walk_done[tid]`: **epoch-carrying level** (parent §2 `state_tlb_walk_epoch`, M4/[g-P4])"; §3.2 `C_TM` wake → "the entry's latched `stale_epoch` ≠ `tlb_walk_done[tid]`"; add `entries[i].stale_epoch` to LRQ §2 (written by `mark_stale`/the Nack mark); align `Block:324`'s parenthetical to "an epoch-carrying level (M4)".

---

**CL-05 · H · the "frozen-vs-extended" leftover asserts something false about the scalar execute ports, contradicting LoadUnit §1.1 and StoreUnit §1.1**

- **File:§:line** `LSQv2_Block_Spec.md` §3.1 note line **220** + frozen table lines **226–227**; vs `LSQv2_LoadUnit_SubBlock_Spec.md` §1.1 line **58** and `LSQv2_StoreUnit_SubBlock_Spec.md` §1.1 line **52**
- **Claim source** commit message ("4 cross-family leftovers (… **Block §3.1 frozen-vs-extended note** …)"); `fixlog_2026-10-05-gateABC-consolidated.md` "Cross-family leftovers" row 3; `fixlog_2026-10-05-gateABC-L-load.md` "New inconsistencies" #1 ("as written, LoadUnit §1.1's payload **contradicts** Block §3.1's freeze claim … **This is a Block-side edit (out of family) — flagged, not fixed**"); `fixlog_2026-10-05-gateABC-S-store.md` "New inconsistencies" #2 (same class for `execute_store_addr`)
- **Quotes** Block §3.1: "The v1 argument list of each port below is **retained verbatim** … These are **appended, not replacements; the scalar call omits them**." · Block table: "`execute_load` … `(lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id)`" · LoadUnit §1.1: "`execute_load` \| Issue router (W2) \| load uop: `(tid, rob_idx, sre_id, pc, lq_idx, sq_snap, vaddr_operands, size, is_lr, is_amo_half, strictly_ordered, aq_class, ss_dep{valid, sq_idx (a VSQ id), strict}, cluster_id, iq_local_id)`"
- **What is wrong** The note was added to close exactly this contradiction and instead makes it explicit and *worse*: the **scalar** `execute_load` row in LoadUnit is neither "v1 retained verbatim" nor an "append" — it drops `squashed`/`predicated`, renames `vaddr`→`vaddr_operands`, and adds ~8 dispatch-time fields. StoreUnit's scalar `execute_store_addr` does the same (`sq_idx`→`vsq_id`, a `flags{…}` group, no `squashed`). The note also mis-attributes M18: it says "`execute_load`/`execute_store_addr` gain … the per-uop selector `uop_idx` (M18)", while Block §3.5(a) itself (`:310`) says the opposite ("the scalar twin `execute_load` carries `lq_idx` for the same reason"). Block §3 is the set's **External Interface Contract** ("Frozen v1 surfaces stay callable by unchanged callers"), so the authority now states a false contract for two ports that the cutover is supposed to keep v1-callable; `[g-18]` flags only the `barrier` widening, not the dropped/renamed args.
- **Suggested fix** Either (a) re-declare Block §3.1's `execute_load`/`execute_store_addr` rows as **E4a-extended scalar ports** with the LoadUnit/StoreUnit payloads and move them out of the "frozen verbatim" table (recording the cutover consequence for v1 callers), or (b) keep the v1 rows and add a "v2 payload" column; then fix the note's `uop_idx` clause to "the **vector** variants gain `uop_idx`; the scalar twin carries `lq_idx`/`vsq_id`".

---

### MEDIUM

**CL-06 · M · H5's "ONE definition" of `uop_id` is stated two incompatible ways inside the vocabulary-authority file**
`LSQv2_Block_Spec.md:41` "**`uop_id := (entry_id, uop_idx)`** … (the ONE definition)" vs `:34` "the uop identity is **`(rob_idx, uopIdx)`**" and `:298` "the per-uop identity is `(rob_idx, uopIdx)` — **the `uop_id` of §0**". Downstream the two forms are both live: `VectorLSQ:70` keys `uops[uop_id]` on `(entry_id, uop_idx)` while `VectorLSQ:102/:109` "addressed by `(rob_idx, uop_idx)`", and `MergeBuffer:95/:155/:174` arbitrate on `(rob_idx, uop_idx)`. Both pairs are uop-unique, so nothing breaks — but the Gate-A item was "**one** definition, then the other files align", and the Block fixlog's **Flag #1** explicitly asked the architect to confirm the load-side form; no confirmation landed. *Fix:* pick `(entry_id, uop_idx)` as `uop_id`, rename the other pair `(rob_idx, uop_idx) := the instruction-relative uop address (flush/debug + MB arbitration order)`, and say so once in Block §0.

**CL-07 · M · the L4/L7 hygiene claims are falsified by six sibling files (and Block §7's own sweep asserts would fail)**
`LSQv2_Block_Spec.md:216` "**no local `...IdxW = ceil(log2(...))` line exists in any `LSQv2_*` spec (L7)**" and `:498` sweep "(c) every `XIdxW` resolves to §2's width table, **no local `ceil(log2(...))` definition in a sub-block spec**; (d) `grep -n 'LqIdxW\|bank map'` — **zero hits** (spellings unified, L4)". Reality: `RAR:31` `RarIdxW = ceil(log2(RARSize))`, `RAW:33` `RawIdxW = ceil(log2(RAWSize))`, `PSQ:33`, `VectorLSQ:32`, `VLQ:27` `LqIdxW = ceil(log2(VLQSize))`, `VSQ:31` all carry local width formulas; **`RarIdxW` and `RawIdxW` have no row in the §2 one-width-home table at all**, so Block §2's "No `LSQv2_*` spec may define a local capacity/width constant" is unachievable for RAR/RAW as written; the deprecated spelling `LqIdxW` is live at `VLQ:16` and `VLQ:27`; "bank map" is live prose in ≥7 files. The Block fixlog's own verified-column claimed `grep -c 'LqIdxW'` = 3 *in Block* — true, but the claim was written set-wide in §7. *Fix:* add `RarIdxW`/`RawIdxW` rows to the §2 table, retitle the sub-block lines "widths **per Block §2** (formula restated for readability)", and soften §7(c)/(d) to "no local *definition*; the deprecated spellings appear only in mentions" — or actually sweep VLQ.

**CL-08 · M · ADR 0043's Status line — edited by this commit — still declares the applied work outstanding and omits R5/R6**
`superpowers/o3_execute/adr/0043-…md:3`: "## Status: Accepted — rulings Q1–Q40 … **+ R1–R4** (Gate-2 review, 2026-10-05). Gate-2 spec edits APPLIED …; **the R1–R4 rulings and the Gate-A/B/C review fixes are the outstanding spec-edit work**". The same commit added §13 (R5/R6 + the R1 amendment + the liveness invariant), edited all 15 specs to implement them, and titled itself "LSQv2 spec set closed" / "13 sections: Q1-Q40 + R1-R6". `response_…md:89` (Gate C) explicitly required "ADR 0043 Status line → Q1–Q40 + **applied**". Per `IMPORTANT.md`'s ADR-supersession rule, the Status line is the first thing a future reader trusts — it currently tells them the rulings are *not* in the specs. *Fix:* "…+ R1–R4 (§12) + R5–R6 (§13). Gate-2 spec edits **and** the Gate-A/B/C review fixes **APPLIED** to all 15 `LSQv2_*` specs (commit `343ccf84b6`); open items are the flagged `[g-*]` gaps only."

**CL-09 · M · the plan-set status line was updated in this commit but left saying the fixes are "in progress"**
`superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md:3` (the commit's only change to that file): "…**Gate-2 spec edits APPLIED to all 15 `LSQv2_*` specs; Gate-A/B/C review fixes in progress.** The binding authority is ADR 0043 (its §12 carries **R1–R4**)…". Contradicts the commit title/message and `docs/status.md`'s new entry ("**LSQv2 spec set CLOSED** … Q1–Q40 + R1–R6 + the Gate-A/B/C review fixes applied"). *Fix:* "Gate-A/B/C review fixes **APPLIED** (`343ccf84b6`); ADR 0043 §12 R1–R4 **and §13 R5/R6** are the binding rulings."

**CL-10 · M · `fixlog_2026-10-05-gateABC-consolidated.md` — committed in the same commit — certifies a mechanism the same commit struck**
`:39` "**The I18 visibility gate is now wired both sides**: parent publishes (P), LRQ §3.2a + §1.2 read + **LoadUnit §3.4 row 6b consume (L). F1-1 closed.**" and `:51-52`/`:56` "**Two items that genuinely need an architect ruling** … (1) The I18 gate's LRQ-side exact form … (2) The `nf=0` segment case … **two ruling items remain** before it is fully closed." Post-R5/R6 both statements are false: row 6b is struck (`LoadUnit:159`), LRQ §3.2a is a re-scope that explicitly withholds nothing (`LRQ:108`), and both "remaining ruling items" were ruled (ADR §13). A reader following the consolidated record as the fix index will look for a gate that no longer exists. *Fix:* append a "**SUPERSEDED by `fixlog_2026-10-05-R5R6.md`**" banner to those three lines (the two logs are siblings in one commit; the later one must win).

**CL-11 · M · the Gate-2 consolidated record's correction pass is incomplete: the gap index was not extended and the audit-row location fix was not made**
`reviews/audit_2026-10-04-gate2-consolidated.md:73` "The consolidated gap list below is **the working open list (28 IDs; g-8 never existed)**" — the 28-row table is correct and internally consistent (verified by count: g-1…g-7, g-9…g-15, g-V1…g-V9, g-L11/L12, g-P1…g-P3), but the fix pass created **≥11 new gap IDs that live only in the specs** (`g-5a`, `g-16`, `g-17`, `g-18`, `g-19`, `g-19b`, `g-V10`, `g-P4`, `g-R5-facts`, `g-dealloc-source`, `S1a`), so the "working open list" understates the open set by ~40 %. `fixlog_…-P-parent-support.md:87` explicitly asked: "**The consolidated-index correction pass should register `g-P4`**"; `response_…md:89` asked for "g-8 tombstone → 28 **with the missing IDs restored as g-16..**; class tallies; **audit-row location fixes**". The class tallies are self-declared deferred (`:66`), and `audit_2026-10-04-gate2-block.md` row 24 still claims "§4 row 15 + **§7 updated**" for the vector-LFST obligation (which lives only in StoreSetCL §6) — that file is not in the commit at all. *Fix:* add the new IDs as a second table ("gaps opened by the Gate-A/B/C + R5/R6 passes") and correct audit row 24's location cell.

---

### LOW

**CL-12 · L · ADR §12 R1's "Apply:" site list does not match where the text landed.** `0043-…md:119` says "Apply: Block **§3.5(a)**/§6.3, LoadUnit §1.1/§3.9, VSQ **§2/§3.2**". `sq_snap` appears nowhere in Block §3.5(a) (it is at §0:43, §3.6:322, §6.3:438), and VSQ §2/§3.2 carry R4's pointers/split, not R1 (R1 is at VSQ §0:15, §3.1 #2, §3.3a:133). Substance is present everywhere; only the ADR's pointers are off. *Fix:* update the ADR's apply-site list to the as-applied sections (the specs' own §12 tables already do this correctly).

**CL-13 · L · duplicated sentence in the "one width home" fix.** `LSQv2_Block_Spec.md:124` contains "Every sub-block spec that previously opened with a local `XIdxW = ceil(log2(...))` line now cites these rows instead — the formula is unchanged there; only the *home* moved." **twice, verbatim, in one line** — an editing artifact of the L7 fix.

**CL-14 · L · the VSQ dealloc pointer is named two ways.** `Block:432` and `Block:551` say "advances the **dealloc pointer** (= the current `state_deq_ptr`)" (ADR §12 R4's phrasing), but VSQ §2 renamed the field `state_dealloc_ptr` (`VSQ:84`) and no `state_deq_ptr` exists in the VSQ spec (the only `state_deq_ptr` hits are VLQ's, a different queue). A reader following Block §6.2 step 6 into VSQ §2 finds no such field. *Fix:* "(= the VSQ's `state_dealloc_ptr`; the pre-R4 `state_deq_ptr`)".

**CL-15 · L · M20's cross-family half never landed.** `MergeBuffer:103`/`:172` rename the channel to "cflow return fault" and record that "`flow_fault` survives as **LoadUnit's live signal name** for the same edge (cross-family naming item)"; `LoadUnit:80` still carries the live port row "\| vector `flow_fault` \| MergeBuffer (MergeBuffer §1.1) \| …". Flagged by design in the V fixlog, never closed, and not listed in the commit's leftovers.

**CL-16 · L · `reviews/audit_2026-10-04-gate2-consolidated.md` ends with no trailing newline** (the commit's diff carries "\ No newline at end of file"). Cosmetic, but the same commit certifies "CRLF=0/CR=0" hygiene as a discipline.

**CL-17 · L · VSQ §0 states the R1 amendment twice.** `VSQ:16` ("**R1 AMENDED (ADR 0043 §13 R5 — the retire precondition, no separate load gate)** … consequences (a)–(d) + the placeholder carve-out") and `VSQ:18` ("**R1 AMENDED (retire requires PSQ-residency + check-complete, ADR 0043 §13 R5)** …") are adjacent bullets in the same list covering the same rule with overlapping content. Not contradictory; redundant, and it makes §0's bullet census unreliable.

**CL-18 · L · `st_addr_ready` vs `st_addr_ready_frontier` spelling split.** StoreSet (`:119/:159/:174`), RAW (`:56/:69`) and parent (`:135`-region) use the `_frontier` form; Block, LRQ, LoadUnit, PSQ, VSQ and StoreUnit use the bare `st_addr_ready`. The consolidated fixlog's uniformity claim only covers "no `_ptr`/`_vec`", which holds.

---

## 3. Fix-induced regressions / incomplete strikes across sibling specs

These are the cases where a fix that **did** land in its named file left a sibling stating the pre-fix
rule. Each is a two-citation finding; the family reviewers could not see them.

| # | Fix that landed | Sibling still stating the pre-fix rule | Severity | ID |
|---|---|---|---|---|
| 1 | **R2** — PSQ §2/§3.0 owns `free_credits`; parent §2 row DELETED (`Parent:83`); Block §2.2/§2.6; LQSupport §1.1a/§5 | **`LQSupport:18`** — "the `PSQCredits` counter arithmetic … **lives in the parent (LSQParentCL §2/§3.1)**", pointing at the deleted row | **H** | CL-01 |
| 2 | **R3** — LRQ §1.1/§3.1 `generation_alloc` is the birth edge; LoadUnit §1.2 "**This edge never allocates**" | **`Parent:57` (W6)** — "LRQ `enqueue(…)` — **ONE LRQ entry per load cflow at generation**"; **`LQSupport:32`** — "LRQ = `LoadPorts` (**allocation happens at load s2/s3**, one per pipeline pass)"; no `generation_alloc` row in W1–W18 | **H** | CL-02 |
| 3 | **R5** — RAW §0:19 / §1.2:56-57 / §3.1:83 / §3.2:93 all key registration **and release** on `visibility_frontier` | **`RAW:21`** (§0's I17 bullet) — "**the release test is `is_not_before(st_addr_ready_frontier, sq_snap)`**", the exact key §1.2 demotes to diagnostic-only | **H** | CL-03 |
| 4 | **M4** — parent §2/§3.4/W16 publish `tlb_walk_done` as a **monotone epoch LEVEL** with a consumer-side `stale_epoch` latch; TB §4 aligned (`stale_epoch_sample`) | **`LRQ:53`** ("epoch/event **pulse**"), **`LRQ:123`** (wake = "`tlb_hint_id ∈ tlb_walk_done`", a set test on a scalar), **`Block:324`** ("an epoch/event **pulse**"); the LRQ §2 field list has no `stale_epoch` | **H** | CL-04 |
| 5 | **Block §3.1 frozen-vs-extended note** (claimed leftover #3) | **`LoadUnit:58`** and **`StoreUnit:52`** define different scalar payloads for the same port names (`squashed`/`predicated` dropped, `vaddr`→`vaddr_operands`, `sq_idx`→`vsq_id`), while **`Block:226-227`** still tabulate the v1 signatures and `Block:220` asserts they are "retained verbatim" | **H** | CL-05 |
| 6 | **H5/L4/L7** — Block §0's `uop_id`, §2's one-width-home table, §7's sweep asserts | **`Block:34/:298`** (`(rob_idx, uopIdx)` also called `uop_id`), **`VectorLSQ:102/:109`**, **`MergeBuffer:95`**; **`RAR:31`/`RAW:33`/`PSQ:33`/`VectorLSQ:32`/`VLQ:27`/`VSQ:31`** local width lines; **`VLQ:16/:27`** live `LqIdxW` | **M** | CL-06, CL-07 |
| 7 | **R5/R6** — the whole spec set re-scoped | **`fixlog_…-gateABC-consolidated.md:39/:51-52/:56`** still certifies "row 6b consume … F1-1 closed" and "two ruling items remain" | **M** | CL-10 |
| 8 | **M20** — MB renamed the fault channel | **`LoadUnit:80`** keeps `flow_fault` as the live port name | **L** | CL-15 |
| 9 | **R4** — VSQ's three-pointer rename | **`Block:432/:551`** still name `state_deq_ptr` as the dealloc pointer | **L** | CL-14 |

**Checked and found clean (no sibling regression):** R1 (7 sites agree, incl. the AMO pair transport in
Block §3.6 / LoadUnit §3.9 / StoreUnit §3.3 / PSQ §3.3 / LRQ §2 `block_ref`); R4 (VSQ/PSQ/Block/parent
all name RETIRE ≠ FREE and all say the entry stays `allocated`); the R1 amendment (VSQ/PSQ/Block/parent/
StoreUnit — five files, one three-conjunct rule, plus the placeholder carve-out stated in three of them);
the ORB-no-drain liveness invariant (PSQ §0/§3.5/§3.6/§6 + Block I18/§6.4a/§7 + VSQ §0/§7 — no file
claims an ORB drain path); M6 age-matrix home (five files, one owner); M7 promote-or-drain (PSQ **and**
LRQ — the S-fixlog's flagged seam is genuinely closed); M17 `vec_exec_context` (four files, one
producer — the V-fixlog's "half-fixed" seam is genuinely closed); M13 keep-window (parent **and** Block
— the P-fixlog's "STILL OPEN" item is genuinely closed); C1-5 (RAR **and** LoadUnit); H13 (MB **and** PSQ
**and** LoadUnit **and** TB); H10/C1-9 (PSQ **and** StoreUnit **and** RAW — all three bounds now
`≤ MaxFlowNum`); C1-2 (Block **and** VectorLSQ); M16/C1-6 (MB **and** VLQ **and** parent W5).

---

## 4. Re-verification of the commit's own mechanical claims

| Claim (commit message, "Verified:") | Method | Result |
|---|---|---|
| **"CRLF=0/CR=0 on all 15 specs"** | per-file `grep -c $'\r'` run **inside WSL on the originals** (not the mirror) | **HOLDS.** `CR=0` for Block(573), LQSupport(151), LSQParentCL(226), RAR(164), RAW(170), LRQ(217), LoadUnit(281), MergeBuffer(184), PSQ(277), StoreSetCL(181), StoreUnit(266), TestbenchInjection(105), VectorLSQ(205), VLQ(191), VSQ(232). All 15 end with a newline |
| **"all park/one-conjunct references are supersession notes only"** | `-i park` census (93 hits / 12 files) + `row[- ]6b` census (25 hits / 7 files) + `executed-gate`/"only safety gate"/"three conjuncts"/`set_can_wb`/`set_canWB` census, each hit classified by hand | **HOLDS for the visibility park** (every one of the 25 `row 6b` hits and every visibility-park `park` hit is a STRUCK/RE-SCOPED/supersession note). The literal wording is loose: 79 other `park` hits are **live** but belong to four unrelated legitimate mechanisms — NSQ parking, ORB residency, the **retained** LoadUnit row-5 D-Cache park, and `C_RAR`/`C_RAW`. One-conjunct: no live single-conjunct retire statement survives; all 9 `executed-gate` hits carry the amendment inline |
| **"the remaining 'parked uop holds its entry' referents are the still-valid fault-park (R2/R3), not the struck visibility park"** | targeted grep for `holds? (its\|the) … entry` / `holds the entry open` | **HOLDS.** Exactly 3 referents: `MergeBuffer:111` (inside "**The load's R2/R3 mirror** … a parked/failing uop holds its VLQ entry open"), `VLQ:86`, `VLQ:175`. None is a visibility referent |
| **"fixed the dead ADR links"** (L2; Block fixlog: "all 17 relative links verified to resolve, `dead: []`") | scripted resolution of **every** `](…)` target in all 15 specs against the real WSL tree, with an injected-bogus-link positive control | **HOLDS.** 0 dead links set-wide (Block has 38 unique targets, 16 of them ADRs in its header line 9 — all resolve, including the cross-area `../superpowers/o3_control/adr/0010-p7-squash-positions-robidx.md` and `../xiangshan/xiangshan-lsq-spec.md`). Control detected both injected dead links. Corollary: nothing links to the non-existent ADR 0026 |
| **"g-8 tombstone → 28 gaps"** | hand count of the consolidated gap table + ID-collision scan | **HOLDS.** 28 rows, no g-8, no duplicate IDs, `:73` says 28. **But** the list is not the complete open set any more → CL-11 |
| **"Docs only — no model or test changed"** | `git show --stat 343ccf84b6` | **HOLDS.** 31 files, all under `src/cpu/pyo3/docs/`; 0 `.py` files |
| **"the architecture authority is ADR 0043 (13 sections: Q1-Q40 + R1-R6)"** | ADR read in full | **PARTIALLY HOLDS.** §13 exists with R5/R6 + the R1 amendment + the liveness invariant, but the ADR's own **Status line** still says "Q1–Q40 + R1–R4" and calls the R1–R4 rulings and the Gate-A/B/C fixes "the **outstanding** spec-edit work" → CL-08 |
| (implied) "the LSQv2 spec set is now closed" (`docs/status.md` new entry, `:319`) | whole-matrix sweep | **DOES NOT HOLD as stated.** 5 H findings remain, 4 of them mechanism-level (R2/R3/R5/M4 incomplete strikes) and one an interface-contract contradiction |

---

## 5. Checked and clean — claims confirmed as genuinely applied

**Rulings (mechanism):**
- **R1** — pre-own-reserve `sq_snap` with the *proof* (not the assertion) at Block §6.3 and LoadUnit §3.9, both M9 preconditions named, `pair_vsq_ref`/I16 explicitly retained as the general rule; consistent in 7 files.
- **R2** — PSQ is the single storage site with all four mutators named; the parent's FF row is deleted (not struck-and-kept); the parent's admission, NSQ-promotion and squash-cancel paths all read/increment the PSQ counter; VSQ and StoreUnit both disclaim credit accounting. (One survivor: CL-01.)
- **R3** — `generation_alloc` declared as a port with an atomic combined payload; `free_count ≥ k` stated with the per-generator poll explicitly rejected; the s3 `enqueue` redefined as the fate edge in both LRQ and LoadUnit; the "FreeList empty at s3 ⇒ hard raise" retired. (Two survivors: CL-02.)
- **R4** — the `VSQ:94` "clear `allocated` at retire" rule struck *with its citation*; three named pointers; §3.2 split into #1a FREE/DEALLOC and #1b RETIRE; the no-aliasing guarantee (slot + age key held enqueue→fully-drained) stated in VSQ, Block and PSQ; separate `retire_per_cycle`/`dealloc_per_cycle` counters and `test_r4_retire_vs_free.py`.
- **R5** — visibility condition stated once per file with the subsumption argument; row 6b struck with rationale; LRQ §3.2a rewritten as a re-scope (read retained, no hold, no cause, no re-issue); the store's check fires at STA s1 **or** PSQ promotion in StoreUnit, PSQ and RAW; PSQ §3.8's frontier re-scoped; parent §3.4's row re-scoped; **no live load-completion-gate text anywhere in the set**.
- **R1 amendment** — three conjuncts in VSQ (§0 ×2, §1.2 ×3, §2, §3.2 #1b, §4.2, §5, §6, §7, §8), PSQ (§0, §1.1, §1.2, §3.4, §7), Block (I4, §0 ×2, §2.6, §6.2 step 4, §6.4a step 5, §7 ×2, §8), parent (W12, §3.3), StoreUnit ("one of three"); the P0–P3 rationale and the placeholder carve-out both stated; "no separate load retire-gate" stated in all five files.
- **ORB-no-drain liveness invariant** — PSQ §0 bullet + §3.5 ("**The drain engine has no ORB interface … stated where it binds**") + §3.6 ("**Promote-oldest / evict-youngest … why it is load-bearing (§13 R5)**") + `test_orb.py`; Block I18 + §6.4a step 4 + §7; VSQ §0 (d) + §7 row. The PSQ-fills-first starter is stated.
- **R6** — VectorLSQ §2 (the `nf` domain + the ruling + the Spike rationale), §3.1 #1 (the contract assertion), §6 (`test_nf_encoding.py` asserts the raise *and* that `nf=0` on a non-segment mode is accepted), §7 strike row, §8 #8 **CLOSED**; Block §7 obligation + §8 table row. Zero live neutrality text.

**Text/wiring findings confirmed applied (each verified at the cited line, not just at the fixlog):**
H1/B-2, H2, H3, H4/C1-1, H6/C1-8, H8/F1-1, H9(partial→CL-02), H10/C1-9, H11/F3-1, **H12 (both halves of the split verdict)**, H13, M1, M2, M3, M5, M6, M7, M8(+[g-16]), M9, M10(+[g-18]), M11/C1-12, M12/F3-2, M13, M14(+[g-17]), M15→R6, M16/C1-6, M17, M18, M21/C1-7, M22/C1-10a(+[g-19]), C1-2, C1-5, C1-10b(+[g-V4-adjacent]), F1-2/C-10, F3-1, F3-2, S1(+[S1a]), L1, **L2**, L3, L5, **L6**, L8, L10(flagged), Q1/N2 (all nine sub-items), and **3 of the 4 cross-family leftovers** (Block keep-window, Block §3.5(a) `field_idx`/`chunk_idx`, RAW `store_addr_writeback` bound).

**Hygiene confirmed applied:** dead ADR links (0 set-wide, control-verified); ADR 0041 partial-supersession note; ADR 0042 "Extended by" note; CONTEXT.md term records for R1, R2, R3, R4, R5, the R1 amendment, R6 and the liveness invariant (each with an `_Avoid_:` line) plus the cflow/ORB/NSQ/`nsLsElem`/`psLsElem`/frontier/CBO/TLBI/Nack/early-complete vocabulary and all 6 coined symbols from L6; the 13-term superseded sweep (only survivor: CL-01); the "no model or test changed" claim.

**Rejected/overstated/disputed handling confirmed correct:** Review A's "Block §7 has ZERO LFST" was **not** implemented (Block §7 still carries `clear_lfst`; §2.3 still carries the CSR row); Review B's "the audit record is honest" was corrected in the right direction (retraction #2 + the Lane-A correction); H12's split verdict landed on both halves. No entry from ADR 0043's "Rejected alternatives" list was silently implemented (all 13 spot-checked).

---

## 6. Closure statistics

| Verdict | Rows |
|---|---|
| APPLIED | 78 |
| PARTIAL | 9 (rows 2, 25, 45/H5, 72/M19, 73/M20, 85/L4, 88/L7, 98, 106) |
| NOT APPLIED | 5 (rows 12, 19, 20, 27, 102) |
| APPLIED-BUT-INCOMPLETE-ACROSS-SIBLINGS | 2 aggregate rows (14/R2, 49/R3) — resolving to the 3 NOT-APPLIED sites above |
| CANNOT-VERIFY | 0 |
| N/A (no fix owed) | 2 (rows 90/L9, 114 is a clean check) |
| **Matrix rows total** | **114** |

Findings raised: **5 H** (CL-01…CL-05), **6 M** (CL-06…CL-11), **7 L** (CL-12…CL-18).
Cross-family incomplete strikes: **9** (5 of them H).

**Bottom line.** The four §12 rulings and the whole §13 package (R5, the R1 amendment, the ORB-no-drain
liveness invariant, R6) are genuinely and coherently in the spec text — the mechanism-level work is real,
not cosmetic, and the strike-through discipline is unusually good. What is *not* true is the closure
claim: R2, R3 and R5 each left one live pre-fix statement in a sibling (or in the same file's own §0),
M4 changed the carrier without changing either consumer, and the Block §3.1 "frozen-vs-extended" note
asserts a contract its own sub-blocks contradict. All five are one-to-three-line edits; none needs a new
ruling. The three stale status/record documents (ADR 0043 Status, plan-set Status, gateABC-consolidated
fixlog) should be corrected in the same pass, because per `IMPORTANT.md` they are what a future reader
trusts first.
