# Plan-set: L1/L2 multi-cycle BPU with TAGE (Step 2 of the frontend predictor)

Date: 2026-09-26 (grilled through 2026-09-28). Status: **the design record is now
[ADR-0049](../o3_core/adr/0049-l1-l2-multicycle-bpu-design.md), which supersedes and
merges ADR-0021; this file stays the derivations record — why each ruling was chosen.
S21 is IMPLEMENTED (model + spec, uncommitted); the other rulings are design only, and
no 2A implementation is authorized.** Three questions remain open (§3).
Depends on: ADR-0048 / `2026-09-26-plan-set-resolve-training.md` (Step 1,
committed `96ee4e7923`, merged `cbcff4dc30`).
Substrate: ADR-0021 (L1/L2, deferred allocation, finalize/retry) — **amended
below**, ADR-0047 (window/FT substrate), ADR-0048 (resolve-time training).

## 0. Ground rules set by the user

- **GK-1** Row allocation and the FTQ push both move to **finalize**. Prediction
  is decoupled request/result so the front end can **run ahead** on provisional
  L1 state.
  - **Amended 2026-09-28 by explicit re-ruling, and it is a REVERSAL, not a
    transcription.** GK-1 was first stated as "**keep today's row allocation**,
    FTQ push all at finalize". This session's grill resolved the conflict the
    first half created with S3/S7/S7a and ADR-0021 §5: **the BB row and its cPred
    checkpoint both allocate at finalize**, from the history image the in-flight
    window carries. Consequences that follow and must not be re-litigated downstream: an
    in-flight window owns no row, so a void/retry releases nothing and **I2/I4's
    1:1 alloc-release accounting is unchanged** (its strict predict-time form
    holds); `hist_full` backpressure becomes the **finalize stall** of S7a rather
    than a predict reject; and the **anchor law moves stage** — every
    `_anchor_or_fail` today names a row from a predict/squash in the committed
    domain, and under this ruling the row a squash/resteer names is created by
    finalize, so BAC's anchor validation reads finalize-domain state only.
  - What "keep today's row allocation" *was* reaching for is preserved: the row
    scheme itself (one row per BB, `cur_bb_idx` in the committed domain, ANB
    entry-alloc) is not redesigned — only its **timing** moves one stage later.
- **GK-2** **No single-cycle TAGE.** It is not practical in hardware, so TAGE and
  the multi-cycle configuration land as one unit — no staged single-cycle TAGE.

## 1. Rulings so far

| # | Ruling | Consequence |
|---|---|---|
| S1 | **Run-ahead owner.** `predict_ft` becomes async. Stage 1 returns a **provisional** result `{in_flight_id, window_base, terminal_idx, end_pc, pred_target}`; finalize later returns the **FTQInsertReq-shaped record** (carrying `bb_idx` + slot fields) **or** a retry. BAC keeps a **new, separate lookahead state set** (lookahead FT PC etc.) advanced by provisional results; **today's `bacPC`/`bacStatus`/FTQ react only to finalized results**; the lookahead restores/retries when the final disagrees. | Because `bacPC` advances solely on finalize, `shadow ← front` on retry is **exact by construction** rather than by argument — this is the invariant ADR-0021 §2 asserted and §4's table only claimed. Corollaries: FTQ-full moves from a post-insert check (`bac_v2_cl.py:954`) to a **finalize stall** that transitively deasserts `ready`; BAC's §4.1 phase table and §4.2 two-cycle insert-to-consume table must be re-derived; `presp.bb_idx` (`:943`) can no longer be same-tick with prediction. Evidence for why a provisional result is unavoidable: `:912-949` derives `next_pc` from `presp.pred_target` and `end_pc` from window records, so BAC cannot advance at all without one — ADR-0021 §6's three-path list omits it. |
| S2 | **TAGE gets a lookahead copy.** Two register sets, mirroring the shadow-RAS pattern: `front` path history (advanced at finalize, checkpointed per row, the image training reads per ADR-0048) and ONE `lookahead` set (advanced at stage 1, restored `← front` on retry). | Cost ~`numTables × log2(tableSize)` = 80 bits. Justification: TAGE's accuracy *is* its long path history; indexing it on a front image that omits the last `predict_latency` FTs (up to ~16 branches in a dense loop) discards exactly the correlation it was added for — and unlike ADR-0021 §4's accepted staleness for **iPred**, where the stale item is a *target*, here the stale item is the *indexing signal*. gshare/cPred-L1 gets the same view per §4. Verified necessity: only two GHR views exist today (`_state_ghr`, `_next_ghr`, the latter re-initialised from the former every pass at `gshare_v2_cl.py:371`), and BAC predicts 1 FT/tick so today's horizon is exactly one cycle — `_next_ghr` **cannot** be repurposed as a 2-FT lookahead. |
| S3 | **In-flight windows carry their history image.** §5's record becomes `{aligned_base, saved_tos, issue_seqnum, tag_image}`; finalize allocates the row checkpoint **from that copy**. | Solves the aliasing S2 creates: the row ckpt is allocated at finalize, but TAGE indexed with the *stage-1* lookahead value, which includes provisional bits of older-than-k-but-still-in-flight windows. So `front@finalize ≠ image@issue` whenever >1 window is in flight — the steady state. Carrying the image keeps ADR-0048's H0-reader rule intact (same kind of payload, sourced one stage later) instead of inventing a second checkpoint payload class. |
| S4 | **Retry predicate = FT triple.** finalize iff `(terminal_idx, end_pc, pred_target)` equals the provisional triple; otherwise retry and re-form from the already-returned L2 results. | Subsumes §2's three triggers: I-B forces a predicted-taken conditional to be the terminal, so a member flipping NT→taken *becomes* the terminal and one flipping taken→NT moves it — direction disagreement and shape change are the same predicate; the only remaining difference is a target for the same terminal. No per-member direction vector must travel from the L2 stage. **Keep explicit:** an L2 hit that L1 missed still fills L1 unconditionally per §1 — that is how `L1 ⊆ L2` is maintained, independent of whether a retry fires. |
| S5 | **Two write triggers, one priority.** (a) *Outcome-driven*, at the **resolve**: L2 allocate-if-absent (evict-to-admit) **and** L1/L2 update-if-present-and-disagreeing. (b) *Capacity-driven*, at the **finalize** stage: L1 ← L2 fill, trigger `L2 hit ∧ L1 miss`, **independent of the retry decision**. When both want the L1 port in one cycle: **fill wins, the update is dropped**. | The fill must NOT be keyed on "a retry fired": a branch L2 sees **beyond** L1's terminal leaves the triple equal (finalize, no retry) yet still deserves promotion, and without it the record stays L1-invisible forever because it never causes a mispredict either. Fill/update collision is structural, never same-PC: a fill means L1 lacks that record, an update means L1 holds it with wrong contents. The dropped update is benign — that branch keeps mispredicting until its next resolve re-attempts, which is §3.5's existing "dropped ≠ lost" argument. Fill-wins is right because L2's content is the fresher of the two. |
| S6 | **Condition 5b's suppression is LIFTED** and replaced by an **update-if-present-and-disagreeing** test. A resident conditional whose stored target or class disagrees with the resolved outcome IS re-installed; one that merely agrees emits nothing, so 5b's port-pressure purpose survives for the common case. | **This reverses Step 1's ruling R8** ("keep 5b as landed", re-affirmed once) and is exactly the "lift condition 5b first" signature §3.5's consequence (b) recorded as the thing to do if a DirectCond re-mispredicted with a stable, non-evicting window. With a second array the stale-L1 case is no longer a one-off accuracy loss but a **recurring retry**, because the triple comparison fails on every pass while L1 holds the stale target. Side effect: consequence (b)'s permanent exposure closes itself. |
| S7 | **The lookahead domain holds NO row concept.** Exactly four speculative views: FT PC, direction GHR, path history (S2), RAS tos — plus the in-flight window records (S3). `cur_bb_idx`/ANB stay in the committed domain, driven by finalize instead of predict. | Raised as a problem by the orchestrator and **rejected by the user as a false premise**: `bb_idx` is consumed only by the FTQ entry (Decode/Rename/ROB stamping) and by the resolve-time residency/image test against a finalized row; a provisional FT reaches neither, so no instruction can ever carry a provisional row identity. In-order finalize makes it work — the BB's row is created at the BB's first finalize, so a later window's finalize reuses `front_cur_bb_idx` unchanged. ADR-0021 §2's provisional list ("PC, GHR, shadow RAS") never named a row and was right. |
| S7a | Asserted consequence, not asked: **`hist_full` predict-reject is replaced by a finalize stall.** Today a rejected predict emits nothing and holds `bacPC` (`bac_v2_cl.py:905-910`), because a fall-through FT through a rejected predict poisons the anchor chain. With allocation at finalize, stage 1 is bounded only by the in-flight window count = `predict_latency` (exactly §5's unified bound), and the poisoning hazard disappears with the check — a window that cannot finalize never advances committed state. |
| S8 | **iPred: no target-cache shadow; lookahead only for its history.** iPred is consulted at **stage 1** (a provisional taken-indirect needs its target to advance the PC). Its **target cache needs no shadow copy and no restore path**; its internal `ghr`/`path_hist` do, because they advance speculatively. | Verified: `_install_target` has exactly one caller, `_do_correct` (`indirect_pred_cl.py:573`), and the sole `_pending_lru_touch` is set inside `_install_target` itself (`:628`) — the read path writes nothing, not even LRU. `correct_req` stayed with the corrective under ADR-0048, so the table moves only on a mispredict. **Corollary that retires my own earlier worry:** because there is ONE iPred lookup per FT, no L1-vs-L2 channel can disagree about an indirect target, so the retry can never fire on iPred — the recurring-retry risk I raised for S4 does not exist here. `:26` ("spec_update ... speculatively updates GHR & path_hist") is the speculative part, and S2's rule covers it: every predictor's **history** gets a lookahead view; a predictor's **table** does not. The lookahead domain is therefore 5 views: PC, direction GHR, path history, RAS tos, iPred ghr/path_hist. |
| S9 | **Latency is generic for L2; L1 is 1 cycle.** `predict_latency` is a config parameter, not a constant; the L1 stage answers in the cycle it is asked, which is what preserves 1 FT/cycle. | §5's bound generalizes: in-flight windows ≤ `predict_latency`, skid depth = same, `ready` deasserts at that bound. Everything in this plan must stay latency-generic — nothing may assume 2. |
| S10 | **In-flight windows are voided by squash and resteer, NOT by the resolve.** | ADR-0021 §3 said it for decode/commit events; the resolve is the new event at branch rate and must not disturb them — a correct resolve trains a committed-path FT and nothing more. |
| S11 | **Ports: 1R1W per array, with a write-priority order.** Older squash overrides younger resteer; **L1 refill overrides L1 update**, because L1 can refill later on a mismatch. | Consistent with what BAC already does for the squash slot (`bac_v2_cl.py:217-221`: "The OLDEST squash owns the entry; a younger request MERGES into it") — but the port rule is NOT the same mechanism: the squash slot *merges*, a lost port write must be *dropped-and-retried* (or, for the update case, deliberately abandoned because S5 already gave it a later chance). Keep them distinct in the spec. See §3 for the port-model correction: the counter table has no port accounting at all today, and a batch read is already up to 8 reads. |
| S12 | **Reinstate `bpu_predict_req_ready` + Busy**, as the lookahead-stall signal (deassert at the in-flight bound, and transitively when finalize stalls on FTQ-full). | v2 §9 deleted both with the note "no pipe"; ADR-0048 §7 was written assuming that deletion. Reverses Step 1's deferral. |
| S13 | **TAGE parameters configurable, typical values as defaults.** | ADR-0048's two-history rule and S3's `tag_image` fix the *interface*; table count, lengths, allocation and useful-bit policy are open and being grilled (see §3). Note the good news for policy: because ADR-0048 made correct resolutions train, TAGE's classic useful-bit freeze on "provider right, provider≠alternate" is now expressible — it was unreachable under mispredict-only training. |
| S14 | **Real bank model for TAGE's tagged tables only.** The base/cPred-L1 counter table keeps v2's existing combinational batch read, but the spec must NAME it an abstraction rather than a port claim. | Because 8-16 accesses/cycle on one hashed table is what the committed single-cycle config already assumes, modelling it for real now would move every cycle-exact gate value for reasons unrelated to prediction. Put the honest model where the new pressure is. |
| S15 | **The L2/TAGE stage vets EVERY resident member**, not just the nominated terminal — each member needs its own TAGE direction so the L1 prediction can be corrected per member. Conflicts are engineered away, not arbitrated: **the bank bit comes from the PC's slot field, and the folded path history is XORed only into index bits above it.** | Verified necessity of the partition: the index (pre-S21) was `((key >> 2) ^ ghr) % num_counters` with `key = (pc + sz - 1) & ~1`, so consecutive members differ in the *low* bits of `key>>2` and a history XOR into those same bits destroys any slot-derived bank mapping. So TAGE's tables must reserve the low `log2(banks)` index bits for the bank and apply the history fold above them — a rule that must be stated, because any hash touching the bank field silently voids conflict-freeness. Residual: a window with more members than banks still needs the small arbiter, and `FT_MAX_BRANCHES = 16` bounds the worst case. |
| S16 | **Provider/alternate: store the terminal's, recompute an interior member's.** Cost stays at the ~10 bits/row Step 1 priced; interior training recomputes `gindex`/`gtag` from the checkpointed path image (S3) plus the member PC, accepting the standard risk that an intervening allocation moved the entry. | Justification: a TAGE entry's *address* is a pure function of (stored history, PC), so only "which tables matched" is non-recomputable, and it is non-recomputable only for the terminal, which is the case that shapes the fetch. Damage when recomputation is wrong is one misdirected counter update on a branch that was already mispredicting. This narrows Step 1's "store provider+alt on the checkpoint" ruling to the terminal; no committed text carries that ruling, so there is nothing to amend — only S15's per-member vetting is the reason it could not stay universal. |
| S17 | **Classic TAGE update policy.** Allocate on a mispredict in the 2 longest-history non-provider tables whose entries are not useful, gated by an `uroom` counter; on **every** resolution, correct included, age the provider counter and set/clear the useful bit on provider-vs-alternate disagreement. **No global useful-bit reset.** | ADR-0048 is what makes the second half implementable at all: the useful-bit rule needs an event on correct-but-disagreed resolutions, and before this change no such event existed. State cost is one `uroom` counter plus the 2-bit `u` field already declared (`params.py:151 TAGEUsefulBits`). Known residual risk, accepted: useful bits can lock onto stale entries over long runs, which is what option 2's adaptive reset exists to fix — if a measured run shows allocation pressure starving new entries, the reset returns. |
| S18 | **`maxFTPerCycle = 1`** (was 4 in `params.py:76` while BAC v2 §9 and `bac_v2_cl.py:1020` asserted 1, and `test_fetch_cl` F-341 pinned 4 — the contradiction was tested on both sides). §5's in-flight bound is therefore `predict_latency x 1`. | Verified: nothing in `o3/` reads the param except a comment, so this is a documentation-level fix plus the Fetch test amendment. Load-bearing going forward because §5 and the skid depth derive from it. |
| S19 | **The L1/L2 disagreement at write time is about the BTB, and L2 is authoritative.** One event (resolve or resteer) writes both arrays; they can diverge because of structural differences (capacity, associativity, eviction), and the divergence is realigned by the retry rather than by a second write path — on the assumption that L2 holds the more accurate copy of the branch info. | Consequence: the finalize/retry loop *is* the L1←L2 repair channel, so L1 staleness is bounded by one retry rather than by an eviction. Also means an L1 write that loses a port cycle is not a correctness problem, which is what makes S11's "refill overrides update, loser is dropped" tolerable. |
| S20 | **cPred-L2 is selectable: {gshare, TAGE}.** Phase 2A builds the L1/L2 pipeline, finalize/retry, deferred allocation, the five lookahead views and the bank/partition rules with **cPred-L2 = gshare**; phase 2B adds `tage_v2_cl.py` as a second L2 cPred against the proven transport. | This does not contradict GK-2 ("no single-cycle TAGE"): 2A has no TAGE at all, and TAGE still never runs in a single-cycle configuration. Rationale is the recurring one in this work — landing a transport change and a predictor change together makes a bug in either show up as "the cycle counts moved". |
| S21 | **The counter index becomes 2-byte-resolution by folding the slot bit into the hash**: `index = ((key >> cfg_inst_shift) ^ fold ^ ghr) % N`, `fold = SLOT_FOLD_MASK % N` when `key[1]` is set, else 0. `SLOT_FOLD_MASK = 0x01000193` (odd, bit-spread) and its reduction live in `interfaces/bpu_cpred_ifc_v2.py`, so gshare, bimodal and TAGE's future `gindex` share ONE term; iPred and the BTB window math are untouched. Landed (model + §1.6.2/§6/§7 + tests). | Chosen over the literal `>> 1` because that reintroduces §1.6.2's documented parity hole: measured on 4096 distinct 4B branches at N = 1024, `>> 1` reaches **512** indices (all odd) while `>> 2` and `>> 2`+fold both reach **1024**; on 500 in-group 2B pairs, pre-fold **500/500 collide**, post-fold **0/500**. The oddness is the proof: reduced into a power-of-2 table it can never be 0, so the pair can never re-alias — pinned by `test_fold_term_is_odd_in_every_legal_table`. The two §6 property tests are **mutation-checked**: deleting the fold fails distinctness, setting the shift to 1 fails reachability, so neither term can be "simplified" away unnoticed. |
| S21a | Asserted consequence, not asked: **S21 cannot move a riscv-tests cycle count anywhere in the current suite, and that is provable rather than lucky.** The fold changes an index only when one 4-byte group holds branches in **both** slots; a 4B branch's key is always `≡ 2 (mod 4)` = slot 1, so all-4B code sees one constant XOR across the table — a bijection on the index space that preserves every alias relationship and therefore every prediction. Census over all 377 `riscv-tests` disassemblies (by encoding width, not mnemonic): exactly **4** ELFs contain a mixed-slot group — `rv64uc-p-rvc` and `rv64uc-v-rvc` (7 groups each), `rv64si-p-ma_fetch` and `rv64mi-p-ma_fetch` (5 each). Every gate ELF has **0**. Measured unchanged, and unchanged again with the fold neutralised: `rv64ui-p-add` 2453, `-bne` 2482, `-ld_st` 4452, `rv64mi-p-csr` 3527, `rv64ua-p-lrsc` 17416, `rv64uc-p-rvc` 1666. Acceptance for S21 is therefore the arithmetic pins above; its payoff is only observable in the multi-member L2 work (S15) or an RVC-heavy trace. |
| S21a-1 | **Method correction, recorded because the first pass got it wrong.** The initial claim was "`rv64uc-p-rvc` contains zero compressed branches, so the suite has no 2B-branch workload". Both halves were false: this objdump prints compressed mnemonics **unprefixed** (`beqz`, `j`, not `c.beqz`, `c.j`), so a mnemonic grep finds nothing; counted by encoding width, `rv64uc-p-rvc` has 2155 2-byte instructions, **26** of them control transfers, and **7** mixed-slot groups. The corrected statement above is what survives — and it is stronger evidence, because rvc's 7 pairs are real and still moved nothing, which localises the reason to "cold / never co-terminal in one FT" rather than "absent". |
| S21b | Asserted consequence for TAGE: in the **unbanked** L1 counter table the fold is the *only* thing separating a co-located pair, but in TAGE's `gindex` the slot bit is already the **bank field** (S15), so the fold term must be applied **above** it or it silently corrupts the bank mapping S15 depends on. | This is the one place where S15 and S21 touch the same bits, and it is a rule about a hash, so it is easy to break by "improving" the folding function. State it in the 2B spec next to `gindex`. |

## 2. ADR-0021 text this plan must amend (currently false or stale)

**Applied 2026-09-28, then superseded.** They were first folded into ADR-0021 as a
numbered amendment block; **ADR-0049 now supersedes and merges ADR-0021 in full**, so
these seven corrections are live text in ADR-0049 (§1/§3/§5/§6/§8/§12) and ADR-0021 is
history. This list is kept as the audit trail of what was found false and why.

1. **§1** *"every training event (**commit walk, corrective squash**) always
   allocates in L2"* — both named events ceased to be training events under
   ADR-0048 (commit releases; the corrective neither trains nor installs).
   Antecedent is now `resolve_req`. Not cosmetic: the `L1 ⊆ L2` invariant is
   maintained by whichever event allocates.
2. **§4** *"one stored image serves both predictors' training"* — false for a
   path-history TAGE (ADR-0048's two-history correction; recorded in ADR-0048's
   consequences but **never applied to §4**).
3. **§6** omits the provisional response that ruling S1 makes unavoidable.
4. **§5**'s in-flight record lacks the `tag_image` of S3.
5. **§2/§4** never state that `_next_ghr` is unsuitable as the lookahead view.
6. **§9** still describes a `cfg_cpred_train_mode`-era configuration surface.
7. **ADR-0021 contains no reference to ADR-0048 at all** (`grep` verified).

## 3. Still open in the grill

- ~~**S15 forces per-member TAGE provider/alternate state**~~ — **closed by S16**
  (store the terminal's, recompute an interior member's).

- ~~**TAGE access model**: bank bit from the PC slot?~~ — **closed by S15 + S21**:
  the slot IS the bank field at 2 banks, and the S21 fold term must stay above it
  in TAGE's `gindex` (see S21's consequence).

- A dense window's member count vs the bank count: does the small arbiter extend
  the in-flight bound of §5 or fit inside `predict_latency`?
- L2 eviction/replacement policy (S19 assumes L2 is authoritative for the BTB,
  which prices an eviction policy it does not yet have).
- `predict_latency` generic + L1 = 1 cycle (S9) vs the batch completion question.
~~**ADR-0021 §5's `issue_seqnum` in-flight tag**~~ — **closed by ruling: `seqnum` is
  diagnostic-only.** It may appear in debug prints, assertions and mirrors, and never
  as an identity, comparison key, selection predicate or control input. ADR-0049 §4
  states it as rule D1 and re-keys the in-flight record to a BPU-local skid-slot
  `in_flight_id`; order is carried by the pipeline's FIFO structure, not by a tag.

## 4. What S7 changes about the BAC↔BPU contract

`predict_ft` today **returns** `cur_bb_idx`/`terminal_idx`/`pred_target`
synchronously, and BAC needs `bb_idx` for `ftq_insert` (`:943`). Under S1/S7 the
provisional response carries **no** `bb_idx` — only `{terminal_idx, end_pc,
pred_target}` for PC advance — and the finalized record carries the `bb_idx`. So
the two response shapes differ in exactly the fields that require allocation,
which is the cleanest possible statement of the deferral.

S6 reverses a ruling that is **committed** (`96ee4e7923`), so these are live
contradictions until fixed:

## 5. Step-1 text the rulings make false — applied vs outstanding

**Docs (applied 2026-09-28):**

- `BPredUnit_CL_v2_Block_Spec.md` §3.5 — the residency subsection is now the
  **update-if-stale** rule: condition 5b gates on agreement, consequence (b)
  became "the common case uses no port", and the "lift 5b first" signature is gone.
  §3.8's pseudocode and predicate table gained the `stale` arm; the section that
  attributed the retry of a dropped install to the corrective now names the resolve.
- §1.6.2 / §7 carry S21 as functional rules. The v1 `cfg_inst_shift=1` history and
  the "which file/line composes it" statements that had accumulated there are
  implementation status, so they live in this section instead: the composed
  configuration is `bpred_unit_v2_cl.py:163` default 2 with no override from
  `bac_v2_cl.py`, and v1's `rv64uc-p-rvc` fix had used shift 1.
- ADR-0048 §3's `install_arms` line and predicate-table row are annotated as
  superseded by S6 (training column unaffected); ADR-0047 got a header amendment for
  its three `cfg_cpred_train_mode` sites plus the index fold; ADR-0021 got §2's
  numbered amendment.
- **A phantom citation removed:** §3.5 credited "§6's install-count-equality pin"
  for the claim that moving the evaluation site did not change the install set.
  No such pin exists in the spec's §6 table or in any test — the `resolve_install`
  census counter has no comparison against the old site. The claim itself was
  rewritten instead (only the *allocation* arms are unchanged; the move ADDS the
  stale-record repair arm), so if a pin is ever wanted for the allocation-arm
  equivalence it is a new instrument, not a reference to an existing one.
- **ADR-0049 written** (complete L1/L2 design; supersedes and merges ADR-0021 including
  its amendment block) and the v2 block specs updated with its configuration-scoped
  sections: `BPredUnit_CL_v2` §1.1 scope note, **§1.8** message shapes + identity law,
  **§3.9** finalize/retry, **§6.1** added states, **§7.1** parameters, §6 Busy sentence
  scoped, §7 `bpuLatency` scoped, §9 pointer re-aimed; `BAC_CL_v2` §4.1 sentence
  corrected ("v2 defines no multi-cycle BPU path" → configuration-scoped), §4.5 scoped,
  **§4.6** BAC-side deltas + the two-PC lookahead rules, §9 `L2Enable`/`predict_latency`
  rows; `Frontend_Block_Spec` companion pointer. Decode/Fetch/FTQ need **no** delta —
  finalize is the FTQ boundary (ADR-0049 §16).
- **New finding recorded while writing it:** I1's image parity survives run-ahead only
  because a BB's leading FTs are *branch-less* and so push zero history bits in either
  domain. That argument is now in §0 I1's multi-cycle clause, §1.5's instrument note and
  §3.9's allocation comment; without it the `i1_violation` check would fire on every
  provisional lookup.
- **§1.4's anchor law closed a `PENDING` marker**: the spec carried both the
  "named by the causing instruction" law and, as still-normative, the derived
  equation `{rows younger than bb_idx} == {FTs flushed} − {bb_idx}` that the same
  paragraph admitted was unsatisfiable. The equation is now stated as the rejected
  definition with its reason, matching BAC §1.3/§1.4 and `_anchor_or_fail`.
- `Frontend_Block_Spec.md`: §8's `maxFTPerCycle` value is 1, and a scope banner now
  marks its predictor/BAC flows as the pre-v2 shape with the v2 companions named.
- `BAC_CL_v2_Block_Spec.md` §5.4 attributes the counter write to the resolve event
  and the history repair to the corrective, and states why a BTB-miss not-taken
  resolve writes nothing.

**Code and tests (outstanding — implementation status, so it stays here):**

- ~~`bpred_unit_v2_cl._do_resolve`: implement the stale arm~~ and ~~the 4
  `TestDirectCondResidencyFilter` tests~~ — **done in 2A.0**
  (`2026-09-28-plan-2a-l1-l2-transport.md`), implemented at the **array** rather
  than at the resolve, and with the agreement drop moved before admission after a
  +1874-cycle `rv64ua-p-lrsc` regression. The class is now `TestInstallIssuance`
  (emission) plus 11 new pins in `test_btb_v2_cl.py` (agreement, per-field
  differences, in-place repair, replacement-state no-op).
- `predict_latency` fixed vs generic — **settled by S18**: `maxFTPerCycle = 1` is
  now the single value in `params.py` and `Fetch/test_fetch_cl.py` F-341 pins it, so
  §5's Little's-law bound is `predict_latency × 1`.
- Reinstating `bpu_predict_req_ready`/Busy (v2 §9 deleted them: "no pipe") and
  interlocking with `hist_full`/ANB and the finalize stall.
- BTB array port budget (1R1W read-first declared for cPred only by ADR-0048)
  and §7's install-visibility gate on the post-retry re-predict.
- TAGE microarchitecture, which ADR-0021 §9 only names: table count/lengths,
  allocation policy, useful-bit reset, and what "batch vetting" costs when
  8 tables × up to 8 members are read in one stage.
- ~~Deferred allocation vs the anchor law~~ — **settled by GK-1's re-ruling and
  applied**: row + checkpoints allocate at finalize, `cur_bb_idx`/ANB update at
  finalize, and the anchor law reads finalize-domain rows only. Which events kill
  in-flight windows stands as ADR-0021 §3 says (squash/resteer yes, the resolve
  no — S10).
