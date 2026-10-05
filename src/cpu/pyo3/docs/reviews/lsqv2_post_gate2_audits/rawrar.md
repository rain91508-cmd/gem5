# LSQv2 clause-by-clause audit — RAW / RAR / LQSupport at HEAD ad9903b463

Files: `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (170 L), `..._LoadQueueRAR_...` (164 L),
`..._LQSupport_...` (151 L), vs ADR 0043 §1–§13. Independent re-grep of live text; fixlogs not
trusted. Counts: **H = 4, M = 13, L = 8**. XS = `XiangShan-kunminghu-v3/src/main/scala/
xiangshan/mem/lsqueue/`.

## A. FIDELITY — RAW

**A1. [H] The raw key's granularity is wrong against the ADR's own uniform key.** `RAW:25`
("the 24-bit RAW key `paddr[27:4]`"), `RAW:73` ("**Line-granular** key (the cflow's line…) +
byte-present bitmap"), `LQSupport:88-90` ("drops the 4 sub-16 B-word bits below
`DCacheVWordOffset`") and `LQSupport:96` (kind 1 compares `[23:2]` = 64 B line ∧ `[1:0]` = 16 B
word) are self-consistent, but ADR §4 keys RAW on "`{line PA, 64-bit byte-present bitmap}` …
RAW at line granularity" and Block §0/`BytePresentW` make the uniform line+bitmap key the CAM
space. `paddr[27:4]` plus a `[1:0]` compare is a **16 B-word** key (XS legacy), so a
same-line/different-word store cflow is not caught by the CAM (only by `whole_line`). One of the
two texts must move; a reader cannot tell which is the authority.

**A2. [M] Registration is now stated ONCE and is operable — three residues survive.** The
visibility re-key is single-stated and clean (`RAW:19/39/57/83/93`); the prior review's "three
incompatible statements" is closed. Residues: (a) `RAW:21` (the §10 frozen bullet) still says
"the release test is `is_not_before(st_addr_ready_frontier, sq_snap)`" — the *replaced* key;
(b) `RAW:153` says "`sq_snap` **and the release test** re-keyed to VSQ ids" with no mention of
the visibility re-key, and the §13-R5 apply-table (`RAW:159-166`) lists no fix for `RAW:21`;
(c) `RAW:17` still presents the intra-uop guard as a §4 carry-over without the H12
match-site-only qualifier its own next bullet makes load-bearing.
**A3. [M] `store_addr_writeback`: the row is fixed, its own footnote is not.** `RAW:40`
correctly fixes `≤ MaxFlowNum per call` (matches H10/C1-9 — StoreUnit:66, PSQ:116, ADR §6a), but
`RAW:131` still places the payload inside "the **`storeAddrPorts`-width** multi-entry payload
discipline" — the superseded narrow bound, in the bullet claiming the fix. Seam: `RAW:40`
consumes C1-10a (STA s1 / PSQ promotion) while StoreUnit §3.2 #1b ([g-19]) records that the
`write_addr` return carries no residency bit, so the first caller cannot know which cflows it may
fire for (StoreUnit's open flag, not RAW's).
**A4. [L] `is_cbo_line?` is declared-but-unused** (`RAW:39` only; the CBO path is keyed by
`whole_line` — `RAW:40/102/147`, ADR 0018/§11). `ElemIdxW` got an explicit "declared-but-
unconsumed (L7)" note for the identical situation (Block §2.1); this field did not.
**A5. [L] `nuke_pipe.p1` is in the state table (`RAW:75`) but no §3.3 step writes it** (#2
computes match+select without naming the register; #3 writes P2). Cosmetic.
**A6. [L] "youngest-generation table" (`RAW:11`) is undefined** — no youngest concept exists
elsewhere (FreeList allocation; the match sweeps all allocated entries).

**A7. [OK — verified, not merely asserted]** `sq_snap` per §12 R1 (`RAW:18/39/69`: a VSQ id
taken before the instruction's own SQ/LQ halves reserve; matches LoadUnit §3.9's proof); the
subsumption argument (`RAW:19/57/83`); the `C_RAW` wake `¬raw_full ∨ is_not_before(visibility,
uop.sq_snap)` (`RAW:87`, verbatim in LRQ:129); the intra-uop guard as ONE match-site rule with
`vsq_ref = None` defined-and-vacuous and "the eligibility form is the same test" struck
(`RAW:17/70/84/102/141`); the per-pair N/N+1 matched-delay argument at cflow granularity
(`RAW:120`); the §11 payload register + RAW/RAR class-pending bits and per-presented-payload
StoreSet training (`RAW:104/107-109`); nuke from the load **inclusive** (`RAW:48/105`); `RAWSize`
as a throughput knob, floor ≥ 2, Nack replay the liveness backstop (`RAW:23/54/126`) — all exact
matches to ADR §11 and Block §2.6.

## B. FIDELITY — RAR

**B1. [OK — verified across siblings] The one-registration law (C1-5) is clean and nothing
contradicts it.** `RAR:16/17/19/81/109/129/131/145/160`: one cflow = one line-granular
registration; a line-crossing scalar load = one entry + a high-side **completion splice**.
Grepped the set: `LoadUnit:183` ("the pair registers ONE RAR entry, not two"), `LoadUnit:126`,
`LoadUnit:257` (`test_misaligned.py` asserts ONE), RAW (one slot per cflow). **No live head+tail
pair claim survives**; the prior review's C1-5 is closed. (Answering the brief: `RARSize ≥
2·MaxFlowNum` is *not* required — the live rule is `RARSize ≥ 2`, `RAR:19` + Block §2.6, which is
correct under C1-5.)

**B2. [H] The `2 × LoadPorts` margin's rationale has no cflow backing.** `RAR:109`:
`rar_full = free_count < 2 × LoadPorts`, justified by "two cflows of one vector uop … occupy two
slots within one pass's allocation window". But RAR's port is `≤ LoadPorts` reqs per **call** and
a call is **per cflow** (`RAR:37`; LoadUnit §3.1a #3; ADR §6a makes every cflow its own s2 pass),
so two cflows of one uop arrive in **different calls** — the single-call atomicity the margin
protects is gone and nothing states the margin's new reading. Either it is vestigial (say so) or
the ADR owes a multi-cflow call. The residue is XS-inherited: XS:285-286's comment is the
two-entry **unaligned pair**, which C1-5 deleted.
**B3. [M] The `C_RAR` wake predicate is wider than the registration predicate.** `RAR:109` wake =
`¬rar_full ∨ ¬is_after(lq_idx, ld_wb_ptr)`; `RAR:81` registration = `req.valid ∧
is_after(lq_idx, ld_wb_ptr) ∧ ¬same-cycle-cancel`. §3.5 claims the wake means "the load became
the oldest — in which case §3.1 #1 no longer registers it at all", which holds for one of the
three terms only (a cflow Nacked during a canceled pass wakes, then registers — benign, but the
justification overstates). LRQ:128 copies the same two-disjunct form.
**B4. [L] `RAR:19`'s "occupancy ≤ `LRQSize` by construction"** is not derivable inside this
file — the argument runs through "one RAR registration rides one LRQ entry" (Block I12), implied
but never stated here.
**B5. [OK — verified]** Fragment concept struck with its last live residue named and removed
(`RAR:16/131/160`); per-cflow registration riding the LRQ entry at generation (`RAR:9/16/37`);
RAR-less-loser / class-pending handling (`RAR:20/105`) matches ADR §11 and ParentCL §3.5.
`RAR:103`'s query correctly reproduces XS's four-term mask (XS:249-260) — but see E1 for its
match-kind citation.

## C. FIDELITY — LQSupport

**C1. [OK] `ByteMaskW` is gone**, with the H11 guard test and sweep-list entry
(`LQSupport:56/143/147`; Block §2.1:143). Replacement is coherent: `LqMaskModule` keys on
`BytePresentW = 64`, RAW §2 stores the 64-bit bitmap, `overlap_match` is `(q & e) != 0`
(`:57`); zero live occurrences set-wide.
**C2. [OK] `PSQCredits` ownership per R2 is single-owner and correctly worded.** `LQSupport:18`,
`:38`, `:130` — "the PSQ's counter (`free_credits`, PSQ §2), **read by the parent** for
admission"; PSQ §2:74 + §3.0:110 assert the one storage site and the deleted
`state_psq_credits`; Block §2.2/§2.6 and ParentCL §1/§3.1/§3.6 agree, all four mutators PSQ-side.
**C3. [M] The FreeList alloc-width row contradicts the H10/C1-9 fix the rest of the set now
carries.** `LQSupport:32`: "PSQ = **`storeAddrPorts`-derived** (STA-time cflow allocation, one per
cflow **per STA port**, W4)" — exactly the bound StoreUnit:66 / PSQ:116 / RAW:40 now name as
wrong ("`psLsElem ≤ MaxFlowNum`, **not** `storeAddrPorts + VStoreAddrPorts`"). With
`alloc_width = storeAddrPorts` a maximal vector uop's whole cflow set cannot be allocated in the
one atomic `write_addr` call that §1.1a itself describes. The H10 fix missed this file.
**C4. [M] The same row states the struck pre-R3 LRQ allocation point.** `LQSupport:32`:
"LRQ = `LoadPorts` (allocation happens at load **s2/s3**, one per pipeline pass)". ADR §12 R3 /
LRQ:36-37/97 / LoadUnit §3.1a #3 require allocation at **generation** with a `free_count ≥ k`
atomic prealloc; s3 is the replay re-enqueue only. A reader sizing this FreeList from the row
builds the pre-R3 structure.
**C5. [M] The flush path has no FreeList-side story and is absent from the consumer inventory.**
`RAW:42`/`RAR:40` spend `squash_cancel(tid, flushed_rob_idx_set)` via W13 order 4 (ParentCL:113),
but `LQSupport:9` scopes the lib to three components and `free` takes a `one_hot_mask` only —
converting a **flushed rob_idx set** into each consumer's entry mask needs `rob_idx` state the
FreeList does not hold, and no file assigns that step. (Aggregation itself is fine: per-consumer
masks — RAR `match_mask` `RAR:103`, RAW `need_check`/`willRevoke` `RAW:101`.)
**C6. [L] `LQSupport:18` mis-states where credit arithmetic lives** — "lives in the **parent**
(LSQParentCL §2/§3.1)" — corrected two clauses later in the same bullet and contradicted by
§1.1a/§5 (`:38`, `:130`) and ADR §12 R2 ("**All mutators are PSQ-side**").
**C7. [OK] The class-pending arbiter is correctly out of scope here** (recorded so the omission
is not read as a gap).

## D. COHERENCE + CONSISTENCY (in-file and cross-file)

**D1. [H] RAW §3.3's P0/P1 order contradicts §3.1 #3's `willRevoke` guarantee.** `RAW:86`: "the
`willRevoke` same-cycle mask (§3.3 P0) plus free-on-revoke guarantee such an entry **never
reaches a matching P0**". `RAW:101`: `need_check[i] = … ∧ **¬revoking_this_cycle[i]**`, "an entry
being revoked this same cycle is **excluded**" — so the entry *does* reach P0 and is masked
there, the opposite of "never reaches". Load-bearing, not editorial: `revoke` (`RAW:41`) and
`squash_cancel` (`RAW:42`) are different inputs in different cycles from the P0-latched store, so
an entry revoked at N can sit in `nuke_pipe.p0` latched at N and be evaluated at P1 (N+1); and
`RAW:102` does **not** re-check `allocated[i]` at P1, whereas XS's `willRevoke` is purely
within-pipeline (XS:211-222). Depending on which clause holds, the seam is a missed violation
(P1 fires on a freed/reused slot) or a spurious nuke. ParentCL:113 repeats the absolute claim.
One line fixes it (drop the claim, or add `allocated[i]` at P1).
**D2. [H] §4's intra-pass order leaves the same-cycle register/P0 gap that §3.1 #3's soundness
claim excludes.** `RAW:122` orders (2) `store_addr_writeback` → P0 latch over **committed**
entries, then (3) `register` (judgment on committed state); `RAW:140` asserts the consequence
("writeback at N, same cycle as register → **no** detection — accepted window"). But `RAW:86`
justifies s2 registration by "one cycle before the **earliest** store writeback it can be
required to catch" — a same-cycle writeback is earlier. The test states the gap; the soundness
note claims coverage that does not exist. One of the two must give (the note, since the delay
pair is normative at `RAW:120`).
**D3. [M] Two readers of `st_addr_ready_frontier` disagree about whether it is live.** `RAW:56`
demotes it to "**diagnostic/status read only**" (`RAW:83/93` agreeing); ParentCL:134 still lists
its consumers as "RAW §3.1/§3.2 (registration/release), LRQ `C_RAW` wake, C_ST/C_MA/AMO-DRAIN".
Compatible only if ParentCL's row is read as the pre-R5 list; nothing says so.
**D4. [M] `RAW:40`'s writeback payload crosses two key spaces without a gloss.** It carries both
`vsq_id` (consumed by the match guard, `RAW:102`) and `sq_alloc` (referenced nowhere else in the
file). The register side's analogue, `lq_idx`, is used in §3.1 *and* §3.3 (`RAR:68/81/95`,
`LRQ:84`), so `sq_alloc` reads as a second, unused VSQ id — the more so because StoreUnit:66
calls `write_addr`'s slot fields `(vaddr, line_paddr, bank_map, size, …)` and Block §0 unifies
`sq_phys_idx` ≡ VSQ id. The behaviour is likely right (the pre- vs post-own-reserve snapshot
asymmetry has no `sq_snap` analogue here), but an unused, unexplained field in a payload an
implementer must synthesize is a real ambiguity.
**D5. [L] Local index-width formulas against Block §2's one-width-home rule.** `RAW:33`
(`RawIdxW = ceil(log2(RAWSize))`) and `RAR:31` (`RarIdxW = ceil(log2(RARSize))`). Block §2
("the one width home") and its §7 sweep (c) say "every `XIdxW` resolves to §2's width table, **no
local `ceil(log2(...))` definition in a sub-block spec**"; the table lists only
`LQIdxW/SQIdxW/VsIdxW/PsIdxW/OrbIdxW/TidW/ReqTagW`, so neither symbol resolves (VLQ:27 is a third
instance).
**D6. [L] The free-side per-consumer width is unstated.** `RAR:39` feeds `revoke` "entry_ids ≤
LoadPorts"; LQSupport's `free` capacity is `free_width = 4` while `LoadPorts = 3` — fits today,
but §1.1's **Alloc width** row states alloc widths only, so the bound is stale by construction if
`LoadPorts` rises.
**D7. [OK] `vsq_ref` is defined and coherent for ordinary loads.** `RAW:17/39/70/84/102/141` all
say `None` for ordinary loads — a *defined* value whose `None ≠ S.vsq_id` comparison is vacuously
true; set-wide grep shows only RAW mentions the field and no site treats it as unset. The prior
review's [g-9] concern is closed.

## E. SELF-CONTAINMENT

**E1. [M] `RAR:103` cites the wrong LQSupport match kind and an undefined symbol.**
`match_mask[i] = … ∧ **exact_key_match**(cam[i], hash(Q.paddr)) …`: the RAR violation query is
**kind 2** (`release_violation_match`, `LQSupport:47/97`; XS drives the release-violation CAM on
the query path), not kind 3 (`release_match`, which §3.2's marking uses — `RAR:89`).
`exact_key_match` is defined nowhere, and `LQSupport:100` already says the consumer applies its
own `allocated`/age/flag filters on top. Wrong-kind citation on the query path.
**E2. [M] The born-released fold's "line-match" and the marking's "exact 16-bit key" are
different predicates, and `RAR:85` asserts the fold uses the wrong one.** `RAR:83`:
`released₀ = is_nc_or_device ∨ (data_valid ∧ (release **line-matches** this cycle ∨ last cycle))`;
`RAR:85`: "the folded release match uses the **exact 16-bit key** equality … on the fold inputs";
`RAR:89` (marking) uses that same equality. XS's enqueue fold compares
`paddr(PAddrBits-1, DCacheLineOffset)` — a **line** compare against the *raw* incoming
`release.paddr` (XS:183-188), deliberately wider than the hashed marking key. The prose collapses
them, so an implementer following `:85` rejects the XS-faithful line compare — and both are
normative ("XS verbatim formula", an assert, "reproduce it").
**E3. [L] `RAR:62`'s `state_rar = { entries, free_list, last_release, resp_buf, alloc_ret }`** —
`alloc_ret` appears nowhere else in the file (written by no pass, read by no pass); `resp_buf`
and `last_release` are live. Dead or undefined field.
**E4. [OK] None of the three files asserts a prior-review "clean" claim** (grep for
`clean|no gaps|self-contain`: zero hits); prior-review language appears only as attributed
quotes.

## F. Most consequential items

| # | Sev | Where | One line |
|---|---|---|---|
| A1 | H | RAW:25/73, LQSupport:88-96 | RAW's CAM key is 16 B-word-granular; ADR §4/Block §0 mandate a 64 B line key |
| D1 | H | RAW:86 vs :101-102 | "never reaches a matching P0" vs the mask *at* P0, with no `allocated` re-check at P1 |
| D2 | H | RAW:86 vs :122/140 | "one cycle before the earliest catchable writeback" vs the accepted same-cycle-register gap |
| B2 | H | RAR:109 vs :37 | the `2×LoadPorts` margin's "two slots in one allocation window" has no per-cflow call window |
| C3 | M | LQSupport:32 vs StoreUnit:66/PSQ:116/RAW:40 | PSQ FreeList alloc width still `storeAddrPorts`-derived (H10 fix missed this file) |
| C4 | M | LQSupport:32 vs LRQ:36-37/97 (ADR R3) | "LRQ allocation happens at load s2/s3" — the struck pre-R3 reading |
| D4 | M | RAW:40/102 | `sq_alloc` in the writeback payload: unused, unexplained, collides with the unified VSQ-id space |
| E2 | M | RAR:83 vs :85/:89 (XS:183-188) | fold's line-compare mis-stated as exact-key equality, with an assert on it |
| E1 | M | RAR:103 vs LQSupport:47/97 | wrong match kind on the RAR query path; `exact_key_match` undefined |
| D3 | M | RAW:56 vs ParentCL:134 | addr-ready frontier "diagnostic only" vs still a live RAW consumer |
| A2/A3 | M | RAW:21/153/131/159-166 | stale `st_addr_ready_frontier` release test + stale `storeAddrPorts` bound, both in bullets claiming the fix |
| C5 | M | LQSupport:9 vs RAW:42/RAR:40 | flushed-rob_idx-set → entry-mask translation unassigned; flush path absent from the inventory |
