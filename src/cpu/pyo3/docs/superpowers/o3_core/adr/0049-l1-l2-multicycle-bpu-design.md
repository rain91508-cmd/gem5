# ADR 0049: L1/L2 Multi-Cycle BPU — Complete Design

- **Status:** **Proposed — design settled, not implemented.** The 2A plan
  ([`2026-09-26-plan-set-l1-l2-tage.md`](../../plans/2026-09-26-plan-set-l1-l2-tage.md),
  rulings **S1–S21**, ground rules **GK-1/GK-2**) is the derivations record: every
  ruling below was chosen against alternatives, and *why* lives there, not here.
  Nothing in this ADR is authorized for implementation until 2A is written.
- **Date:** 2026-09-28
- **Supersedes and merges:** **ADR-0021** in full, including its 2026-09-28
  amendment block (the amendment corrected seven statements ADR-0048 had made
  false; those corrections are folded into the text here, so ADR-0021 should be
  read as historical).
- **Modifies:** **ADR-0048** §3 (the install arm gains the stale-record repair;
  its training law is adopted unchanged); **ADR-0047** (the bank/way access model
  of §3.6 becomes real for the L2 tagged tables only); **ADR-0020/0019** (window
  substrate and FT formation are reused verbatim by both arrays).
- **Depends on:** the v2 block specs
  [`BPredUnit_CL_v2_Block_Spec.md`](../../../block_spec_cl/BPredUnit_CL_v2_Block_Spec.md)
  and [`BAC_CL_v2_Block_Spec.md`](../../../block_spec_cl/BAC_CL_v2_Block_Spec.md),
  which this ADR extends (§16 lists exactly what must change in each);
  ADR-0013 (history policy); ADR-0009/**0010** of the **o3_control** area
  (identity by `(rob_idx, generation)` and squash positions — the lineage of the
  sequencing rule in §4).

---

## 1. Scope and ground rules

- **GK-1 (as re-ruled).** The **BB row and its per-predictor checkpoints allocate
  at finalize**, from the history image the in-flight window carries. Provisional
  predictions allocate nothing and mutate no committed state. The **FTQ push is at
  finalize** as well.
- **GK-2.** **There is no single-cycle TAGE configuration.** TAGE and the
  multi-cycle configuration land together: a one-cycle TAGE is not a hardware-
  plausible design, so it is not modelled, not configured, and not tested.
- The **one-cycle configuration stays valid and unchanged** — it is the substrate
  this ADR extends, and both configurations share the ADR-0047 interfaces and FT
  formation semantics. Nothing in §2–§15 applies to it except where a rule is
  marked *configuration-independent*.
- **Phase split (S20).** **2A** builds the whole transport — pipeline,
  finalize/retry, deferred allocation, the lookahead views, the ready/Busy
  interlock, the bank/partition rules — with **cPred-L2 = gshare**. **2B** adds
  `tage_v2_cl.py` as a second selectable cPred-L2 against the proven transport.
  Rationale: landing a transport change and a predictor change together makes a
  defect in either show up as "the cycle counts moved".

## 2. Structure and roles

| Element | Behavior |
|---|---|
| **L1 BTB** | The ADR-0047 window-organized array, unchanged in organization. **1-cycle**: answers in the cycle it is asked, which is what preserves 1 FT/cycle. **Update-if-present** — training never allocates in L1. Grows only by the capacity-driven fill (§9). |
| **L2 BTB** | The **same** window structure, `L2Entries = 16 × L1Entries`, `L2Ways >= L1Ways` (both configurable; **shipped equal at 4** — ADR-0050 R11 makes the ratio a construction law, not a tuning choice). **Pipelined**: accepts one request per cycle, returns **in-order** responses `predict_latency` cycles later. Allocates on the outcome-driven write (evict-to-admit). **Authoritative** (§9). |
| **cPred-L1** | gshare **or** bimodal (both compose and both are tested). Index carries the 2-byte slot fold (§10). Answers in the L1 cycle. |
| **cPred-L2** | Selectable **{gshare, TAGE}** (2A ships gshare, 2B adds TAGE). Batch-vets **every** BTB-resident member of the window (§10). |
| **Parallel probe** | L1 and L2 are probed in the **same cycle with the same window key**; an L1 hit does **not** cancel the L2 probe — the L2 response is still consumed at finalize, and discarding it would break `L1 ⊆ L2`. |
| **Flush** | `btb_flush` clears **both** arrays. Clearing only L1 would let stale L2 entries re-install on the next probe. |

**Alignment invariant (`L1 ⊆ L2`)** is maintained by the *allocate-always-in-L2*
half of §9's write law AND by capacity — **amended 2026-10-08, because the sentence
below was written as if only the first half mattered, and ADR-0050 R11 measured the
second.** Two conditions make it hold: the *write* half (one event installs into both
arrays atomically, and a way hit never destroys the window it is writing — R11), and
the *capacity* half (`L2`'s set index refines `L1`'s **and** `L2Ways >= L1Ways`),
because L1 with more ways than its refill authority can simply retain what L2 has
already replaced. That is not a slow configuration: at `L1 8 / L2 4` on
`rv64uziccid-p-ziccid --l2 2` all 19,713 sampled violations were `L2 win_count=0` —
whole windows L2 had evicted and L1 still carried — and since §9's refill runs only
when L2's answer is non-empty, 6,551 shape retries performed **zero** fills and the
run did not halt. The ratio is therefore a construction law now, not a tuning choice.
What the write law still buys on its own: L1 eviction never loses a branch, and L1
staleness is bounded by one fill rather than by an eviction.

## 3. Time domains and the lookahead views

Three domains, and the boundary is load-bearing:

1. **Stage-1 (lookahead) domain** — speculative, per-window, **holds no row
   concept at all** (no `bb_idx`, no ANB, no checkpoint, no FTQ). Its state:
   **five views** — lookahead FT PC, direction GHR, TAGE path history, RAS tos,
   iPred `ghr`/`path_hist`.
2. **Committed (finalize) domain** — `front` GHR/path history/RAS, the hist row
   arena, ANB/`cur_bb_idx`, the FTQ. Advanced **only** by finalize.
3. **Training domain** — the resolve event (ADR-0048), which writes counters and
   BTB records and touches none of the above registers.

- **Two-register discipline.** Each lookahead view is a distinct register set from
  its `front` counterpart. `cPred._next_ghr` is **not** usable as the lookahead
  view: it is re-initialised from `_state_ghr` every pass, so it cannot hold a
  multi-window horizon. Cost ≈ `numTables × log2(tableSize)` for a TAGE path
  history (~80 bits at typical values).
- **Restore law.** `lookahead ← front` on retry is **exact by construction**, not
  by argument: the committed views advance only at finalize, and retries always
  target the oldest in-flight window, so the lookahead is always `front` + the
  in-flight deltas in order.
- **No table shadow (S8).** iPred's **target cache** needs no lookahead copy and
  no restore path — its read path writes nothing, not even LRU; only its
  `ghr`/`path_hist` are speculative. A predictor's **history** gets a lookahead
  view; a predictor's **table** does not.

## 4. Identity law — seqnum is diagnostic-only

**Rule D1.** `seqnum` may appear only in **debug prints, assertions and
diagnostic mirrors**. It is never an identity, a comparison key, a selection
predicate or a control input in functional logic. (Generalizes the o3_control
lineage: ADR-0009/0010 moved the checkpoint tag to `(rob_idx, generation)` and
squash ranges to allocation positions precisely to reach this state.)

Consequences for this design:

- **The in-flight window record is**
  `{in_flight_id, window_base, tag_image, saved_tos}` where `in_flight_id` is a
  **BPU-local skid-slot index** — a positional identifier of the outstanding
  window, not a sequence number. An earlier draft of ADR-0021 §5 carried an
  `issue_seqnum` here; **deleted**.
- **Response validation** (§8) compares `in_flight_id` and the in-flight slot's
  occupancy — no ordering arithmetic on any tag.
- **Row identity is unchanged**: rows are addressed by `bb_idx`; a resolve names a
  row by its anchor `bb_idx` and identifies the branch by the ADR-0009
  `(rob_idx, window-generation)` tag.
- **Order itself is structural, not stored**: L2 returns in order because the
  pipeline is FIFO, and finalize is strictly in order. No timestamp is needed to
  express "oldest in-flight".

## 5. Deferred allocation and finalize

- **Stage 1** reads arrays and advances lookahead views. It allocates **nothing**.
- **Finalize** (strictly in order, one window per cycle) performs, in this order:
  1. allocate the BB row **and** the per-predictor checkpoints from the window's
     carried `tag_image` — the row is created at the BB's **first finalize**, and
     a later window of the same BB reuses `front_cur_bb_idx` unchanged;
  2. advance `front` GHR/path history with the **final** direction bits in program
     order; absorb the terminal's RAS operations;
  3. emit the **FTQInsertReq-shaped finalized record** to BAC (§6);
  4. drop the window's in-flight record.
- **`hist_full` stops being a predict reject.** Pools-short now stalls
  **finalize**, which transitively deasserts `ready` (§8). The
  side-effect-free-reject protocol of the one-cycle configuration
  (BAC §4.5 / BPU §3.1 step 0) is retired for this configuration: it exists to
  protect the anchor chain, and a window that cannot finalize never touches
  committed state, so the hazard is gone rather than worked around.
- **No allocation rollback machinery exists.** There is never a wrong-path
  checkpoint or row to free; squash and resteer restore committed state through
  today's `squash_to`, then reset `lookahead ← front` and kill all in-flight
  windows.
- **Consequence — I2/I4 accounting is unchanged**, in its strict form: every
  allocation is on a committed path, so `alloc_total == rel_commit + rel_squash`
  still holds with no speculative arm.
- **I1 (image parity) survives the move, and this is the non-obvious part.** The
  row is created at the BB's **first** finalize and stores that window's carried
  image, while the counter lookups that matter happen on the BB's **member-bearing**
  (ending) window. A BB is its leading **branch-less** FTs plus exactly one
  member-bearing FT (I-A), and a branch-less FT has no members, so it pushes zero
  history bits in *either* domain. Therefore the image the first window carried
  equals the image the member-bearing window looked up with, and
  `row.ckpt.ghr == predict-time image` still reproduces every member index. The
  `i1_violation` instrument moves its evaluation point from *each predict* to
  *each finalize* accordingly — left at the old point it fires on every
  provisional lookup, because no row exists at stage 1.
- **The anchor law moves stage.** Every squash/resteer/resolve anchor names the
  row of the causing instruction; under this ruling that row is one finalize
  created, so BAC's `_anchor_or_fail` validates against finalize-domain rows only.
  The law itself (name it or fail the run; never derive it from the flush set) is
  configuration-independent and unchanged.

## 6. The provisional / finalized contract (BPU ⇄ BAC)

| Message | Payload | Notes |
|---|---|---|
| `predict_req` (was `predict_ft`) | `{window_base, tid}` | **Asynchronous.** Accepted whenever `ready` is asserted; the answer does not come back in the call. |
| **Provisional response** (stage 1) | `{in_flight_id, window_base, terminal_idx, end_pc, pred_target}` | Advances the lookahead FT PC only. **Carries no `bb_idx` and no slot fields** — those require allocation. |
| **Finalized record** (finalize) | the `FTQInsertReq` shape: `{bb_idx, start_pc, end_pc, pred_target, is_branch, branch_taken, window_base, slots_valid, slot_size}` | BAC inserts verbatim; `bacPC`/`bacStatus`/FTQ react **only** here. |
| **Retry signal** | `{in_flight_id, window_base}` | BAC restores the lookahead FT PC and discards younger in-flight window records. |
| `ready` | 1 | Deasserted at the in-flight bound or when finalize stalls (§8). |

The two response shapes differ in exactly the fields that require allocation —
that difference *is* the design, and it is why stage 1 cannot be a same-tick
callee return: BAC derives `next_pc` from `pred_target` and `end_pc` from the
window records, so it cannot advance at all without a provisional result.

**AMENDED 2026-10-08 (2A.6 follow-up): a row above with its own payload type is an edge,
and an edge is a port pair.** Calling a child's port straight through the child object
makes the message invisible from the interface files, which is the only place a reader
auditing §6's contract can look; three rows shipped that way (`void_inflight`,
`notify_ftq_full`, `retry_pending`) and are now wired `//=` like the rest. What decides
pair-or-not is **whether the call carries the contract**, not whether it mutates and not
who speaks first: `retry_pending` *returns* a value, but §6 gives it a payload and a
one-cycle lifecycle, so it is a row and it gets a pair. The exception is a read whose
payload is data the consumer already accounts for on its own (`finalized_record`, the
row-anchor queries), which stays a plain method under a stated waiver — that is a ruling
about those two, not a test to apply to a new row.

## 7. Finalize predicate and retry

**Finalize iff the L2-vetted triple equals the provisional triple:**
`(terminal_idx, end_pc, pred_target)`. Otherwise **retry**: restore the lookahead
views, discard younger in-flight windows, and **re-form** the FT from the L2
results already computed — no second predictor lookup. The re-formed FT may have a
**different shape** (a leading member re-graded taken becomes the terminal and
shrinks the FT to `[start, that branch)`).

**AMENDED 2026-10-07 (2A.6 T7b B2b) — "re-form from the L2 results already computed" names a REPAIR, not a re-read.** Measured at shipped L1/L2 capacity (unbanked counter arrays), every one of `median`'s 495 composed disagreements is a *direction* one: the two BTBs hold the identical record set and the two counter tables disagree, `member_disagreements = 693`, zero whole-window capacity misses. A retry that only rewound BAC and re-read L1 therefore re-derives the same provisional triple forever. So the re-form is: fill the BTB window AND install the L2 stage's counter cells into L1 at the window's own history image — a write, not an RMW — after which the re-entered stage 1 reads the vetoed direction and agrees. The in-order law is what makes the install land on the cell that will be consulted: the retried window is the oldest, so `lookahead ← front` restores precisely the image it captured.

The triple subsumes the three triggers ADR-0021 listed separately, because
**I-B** (a predicted-taken conditional must be the terminal) makes a direction
disagreement *become* a shape change: a member flipping NT→taken is the new
terminal, and one flipping taken→NT moves the terminal. Consequently **no
per-member direction vector travels from the L2 stage** — the retry recomputes the
terminal from the vetted bits.

- **L2 hit that L1 missed** finalizes or retries per the same predicate; the
  **fill** it triggers is unconditional and independent of the decision (§9).
- **Kill set (S10):** a commit **squash** or a **resteer** voids all in-flight
  windows (everything provisional is younger than any decode/commit event by
  construction). A **resolve does not** — it trains a committed-path FT and
  disturbs nothing.
- **In-order invariant (load-bearing):** L2 responses arrive in order, finalize
  happens in order, and a retry always targets the oldest in-flight window.

## 8. Throughput, outstanding bound, backpressure

- **Bound:** `in_flight ≤ predict_latency × maxFTPerCycle`, and
  **`maxFTPerCycle = 1`** (S18 — the value the frontend asserts, now the single
  value in `params.py`), so the product is `predict_latency`. By Little's law at
  1 FT/cycle the in-flight count *equals* the latency in steady state, so
  **latency, bound and skid depth are one configuration**.
- **`ready` (S12)** — reinstated, together with a **Busy** state. The
  one-cycle configuration deleted both with the note "no pipe"; this
  configuration needs `ready` as the lookahead-stall signal: deassert at the bound
  and transitively when finalize stalls on FTQ-full or pools-short.
- **Skid buffer** depth = bound. A pipelined array cannot pause, so responses
  keep arriving during a stall: a **hit** landing mid-stall performs its
  register-only restore bookkeeping immediately and holds the re-predict until
  stage 1 resumes. **Responses are never dropped for lack of buffering.**
- **Response validation:** a response is processed only if its `in_flight_id`
  still names an occupied in-flight slot (§4 — no tag arithmetic). Responses for
  windows killed by a retry or a squash are dropped; a global squash clears the
  skid and all in-flight records.
- **Throughput:** 1 FT/cycle through direct-branch and fall-through windows.
  Taken-return and indirect windows start their RAS/iPred access on cycle 2 ⇒
  **1 FT/2c** for those classes — accepted.

## 9. Ports and the write law

**Read/write budget (S11):** **1R1W per array**, read-first. Write priority,
highest first: **older squash override → younger resteer override → L1 refill →
L1 update**. **AMENDED 2026-10-08 (2A.6 T7d): the four names are not four contenders
for one port.** The first two are history-StorageManager writes; a squash or a resteer
trains the path history and never addresses a BTB or counter cell, so they cannot meet
the last two at an array port at all. Only **refill → update** is an array-port
arbitration, and only that pair is instrumented (`btb_l1_fill_port_lost` on the BTB,
`fill_train_composed` / `fill_train_deferred` on cPred, ADR-0050 D3.5). The chain stays
in this order because the *ordering* of the four is still the law for the resource each
one owns — an older squash does outrank a younger resteer in the history buffer — but a
reader must not conclude from this row that an array port has four requesters. It was
that reading which made #56 a sweep over a contention that cannot occur.
A lost port write is **dropped**, and dropping an *update* is
acceptable precisely because the refill path can recover it later; this is
distinct from the squash-slot *merge* rule in BAC §3.2, which coalesces rather
than drops — keep the two mechanisms separate in the block specs.

**Two write triggers (S5):**

| Trigger | Site | Effect |
|---|---|---|
| **Outcome-driven** | the **resolve** | **L2: allocate-if-absent** (evict-to-admit). **L1: update-if-present *and* disagreeing.** The disagreement test is evaluated by each array's **write path** — the resolve emits, the array keeps or repairs (§10). |
| **Capacity-driven** | the **finalize** | **L1 ← L2 fill** when the window hit in L2 and missed in L1 — fired **independently of the retry decision**. |

The fill must not be keyed on "a retry fired": a branch L2 sees **beyond** L1's
terminal leaves the triple equal (finalize, no retry) yet still deserves
promotion, and without it that record stays L1-invisible forever, because it
never causes a mispredict either.

**L2 is authoritative (S19).** One event writes both arrays and they can diverge
for structural reasons (capacity, ways, eviction). The divergence is realigned by
the **retry/fill loop**, not by a second write path — which is why an L1 write
that loses a port cycle is a latency problem, never a correctness one.
**AMENDED 2026-10-08 (2A.7e): the loop realigns a divergence only when L2 has an
answer to realign FROM.** An L2 window that is *empty* carries nothing the refill
can install, so treating "no answer" as a negative answer made every such window an
unrepairable shape veto — measured at `L1 8 / L2 4` ways: 6,551 retries, **zero**
fills performed, no halt. The authority law is therefore conditional in exactly one
place, and it is a condition on L2 having answered, not on which array is bigger:
**where L2 carries no record for the window it ABSTAINS, and finalize adopts the
record's own triple.** Where L2 answers, it wins, as before, and the refill repairs
L1. `L1 ⊆ L2` is not relaxed by this: a window L1 holds and L2 lacks is still the
violation ADR-0050 R11's write and capacity laws forbid, and
`l1_subset_violation` still samples it and still must read 0. What changes is that
the violation now costs a prediction instead of the run.

**Collision shape is structural, never same-PC:** a fill means L1 *lacks* the
record; an update means L1 *holds* it with wrong contents.

**Install-visibility acceptance gate** (carried from ADR-0021 §7): an install
accepted in cycle N must be visible to the lookup at N+1 — unit (BTB update at N →
lookup at N+1 **hits**) and composed (freshly installed PCs re-probed after a retry
hit). The restart path depends on it: the post-retry re-predict reads the freshly
filled L1 entry.

## 10. Prediction and training across the two arrays

- **Training is the resolve event, unchanged from ADR-0048**: one writer, correct
  resolutions included, no history mutation, image read from the retained row
  (I1 / the H₀-reader rule). Configuration-independent.
- **Install arm as amended (S6):** the resolve emits on **every** taken
  resolution, and the array's write path suppresses the write when the live cell
  already matches (`target`, branch class and flags) and performs it otherwise —
  in place, reusing the slot the record already holds. In this configuration the
  stale case is not a one-off accuracy loss but a **recurring retry**, because the
  finalize comparison fails on every pass while the stale copy is held, which is
  the reason the suppression was lifted.
- **An agreeing install is a no-op for ADMISSION and REPLACEMENT too, not only for
  the cell.** The request itself re-marks the way live and promotes it in the set's
  LRU, so suppressing only the write still perturbs every later victim choice:
  measured **+1874 cycles on `rv64ua-p-lrsc`** from a hot loop branch re-installing
  its own identical record each iteration. The whole window group is therefore
  dropped before admission; a repair keeps the ordinary install behavior, promotion
  included. This is the L1/L2-relevant half of the rule, because L1 receives an
  update per resolve and a churning L1 would silently rewrite the replacement
  history the fill/eviction policy depends on.
- **Why the test cannot live at the resolve (found by implementing it).** The row
  is pointer-only and stores no target or class, so a source-side comparison needs
  a second read of a 1R1W array for a value the predict read cycles earlier. Worse,
  the predicate that was there (`btb_resident`) answers a question about the row's
  **bitmap**, not about the array: a row can call a branch resident while the array
  holds nothing, so suppressing on it lost the allocation — and a branch the BTB
  does not hold is predicted not-taken, so it then mispredicts forever. Both facts
  are pinned, the second by `test_a_resident_directcond_still_emits_an_install`.
- **Per-member vetting (S15):** the L2 stage predicts **every** BTB-resident
  member of the window, not only the nominated terminal — an interior member must
  be able to disagree, since I-B promotes it to terminal. Conflicts are
  **engineered away, not arbitrated**: the **bank bit comes from the PC's 2-byte
  slot field**, and folded path history is XORed **only into index bits above it**.
  Any hash that touches the bank field silently voids conflict-freeness.
- **Counter-index rule (S21, landed in the one-cycle configuration):**
  `index = ((key >> cfg_inst_shift) ^ fold ^ ghr) % N`, `fold = SLOT_FOLD_MASK % N`
  when `key[1]` is set. For TAGE's `gindex` the same slot bit is already the
  **bank field**, so the fold applies **above** the bank bits or it corrupts the
  mapping above (S21b). In the unbanked cPred-L1 counter table the fold is the
  only thing separating a co-located pair.
- **Provider/alternate (S16):** store the **terminal's**; an interior member
  recomputes `gindex`/`gtag` from its checkpointed path image plus its PC. A TAGE
  entry's *address* is a pure function of (stored history, PC), so only "which
  tables matched" is non-recomputable, and that matters only for the terminal.
  Worst-case damage from a mis-recompute is one misdirected counter update on a
  branch that was already mispredicting.

## 11. TAGE cPred-L2 (phase 2B)

- **Classic structure:** a base predictor plus `numTables` tagged tables of
  increasing history length; 2-bit saturating counters; 2-bit useful bits.
- **Update policy (S17):** allocate on a mispredict in the **two longest-history
  non-provider tables whose entries are not useful**, gated by a `uroom` counter;
  on **every** resolution — correct included — age the provider counter and
  set/clear the useful bit on provider-vs-alternate disagreement. **No global
  useful-bit reset.** The second half is only expressible because ADR-0048 made
  correct resolutions events; under mispredict-only training it was unreachable.
  Accepted residual risk: useful bits can lock onto stale entries over long runs;
  if measurement shows allocation pressure starving new entries, an adaptive reset
  returns.
- **Access model (S14):** **real banks for the tagged tables only.** The
  base/cPred-L1 counter table keeps the existing combinational batch read as an
  abstraction, and the spec must *name* it as one rather than claim a port budget
  it does not model.
- **Parameters (S13):** table count, per-table lengths, sizes and bank count are
  configuration; typical values are the defaults. `TAGEUsefulBits` (2) is already
  declared in `params.py`.
- **Cost question deferred to 2B:** what batch vetting costs when
  `numTables × members` reads land in one stage — bounded above by
  `8 tables × 16 members`, and the bank rule of §10 is what keeps the common case
  conflict-free.

## 12. Parameters

| Parameter | Default | Meaning |
|---|---|---|
| `predict_latency` | 2 | L2 response latency; **also** the in-flight bound and the skid depth (§8 unified bound). L2 latency is generic — nothing may assume 2. |
| L1 latency | **1** | Fixed: L1 answers in the cycle it is asked. |
| `maxFTPerCycle` | **1** | FTs generated per cycle; the frontend asserts it, so the bound is `predict_latency × 1`. |
| `L2Entries` / `L2Ways` | 16 × `L1Entries` / **4, = `L1Ways`** | L2 capacity and associativity. `L2Ways >= L1Ways` is enforced at construction (ADR-0050 R11); the shipped point sits on that boundary because extra ways measured as cost, not benefit. |
| `W_L1` | 10 | cPred-L1 (gshare) direction-history width. |
| cPred-L1 counters | 1024 | Small gshare table, indexed per §10. |
| `numTables` / lengths | TAGE typical | Phase 2B; configurable (S13). |
| L2 slots per set | `FT_SIZE / minInstSize` | Same shared-slot scheme as L1. |
| `cPred-L2 type` | gshare (2A) | Selectable **{gshare, TAGE}** (S20). |

## 13. Acceptance and test plan

- **Unit — pipeline:** in-order L2 responses at latency-generic depth; evict-to-admit
  in L2; **L1 update-if-present proves L1 never grows from training**; retry
  restore exactness (each lookahead view ≡ `front` after `shadow ← front`);
  stale-response discard; backpressure at the bound; flush clears both arrays.
- **Unit — allocation:** **zero provisional allocations** — SM occupancy measured
  across a window that is voided by a squash mid-flight; `alloc_total ==
  rel_commit + rel_squash` still holds with no speculative term (§5).
- **Unit — index:** the two arithmetic pins already landed (all-4B reachability,
  in-group 2-byte distinctness, odd-fold non-zero reduction), plus for TAGE: no
  bank-field collision between co-located members.
- **Contract:** provisional response carries **no** `bb_idx`; finalized record is
  `FTQInsertReq`-shaped and round-trips the FTQ; a retry re-forms an FT of
  **different shape**.
- **Diagnostics-only seqnum (D1):** an instrumented run asserts that no functional
  read of `seqnum` exists in the frontend path (the residual reads listed in the
  o3_control lineage are outside the BPU).
- **Acceptance gate (§9):** install-visibility re-verified after every refactor.
- **Composed:** the multi-cycle BPU in the core; riscv-tests regression; branch-dense
  and loop microbenchmarks reporting **restart rate**, effective FT/cycle and the
  L1-fill count; `PYMTL3_SCHED_PERM_SEED` sweep over the new cross-component
  constraint pairs (finalized-record stream, retry signal, `ready`).

## 14. Known costs and open items

**Accepted costs:** 1 FT/2c for taken-return and indirect windows; ~80 bits of
path-history lookahead registers plus a shadow RAS; the L2 array at 16 × L1 with a
pipelined read port; retries in dense loops bounded by restart rate.

**Open (carried in plan §3, to close before 2A is written):**
1. A dense window's member count vs the bank count — does the small arbiter
   extend the in-flight bound of §8 or fit inside `predict_latency`?
2. **L2 eviction/replacement policy.** CLOSED 2026-10-08 (ADR-0050 R11 + the
   way-ratio law in §2/§9, plan 2A.7d, abstention arm 2A.7e). The policy is named
   (LRU victim; a way hit never evicts the window it is writing; `ways(L2) >=
   ways(L1)` is enforced at construction). The residual "L1 holds what L2
   replaced" is unreachable by those laws, survivable by abstention, and
   self-healing on the orphan's next resolve, so NO removal mechanism is built:
   `l1_subset_violation` remains the should-never-fire tripwire for a law break,
   and the flush port is the only legitimate remover — removing from BOTH arrays,
   because its reason is code changing under the predictor (#55).
3. Provisional taken-returns/indirects: RAS/iPred at stage 1 or stall (interacts
   with the 1 FT/2c cost above).

## 15. What this ADR does *not* change

The one-cycle configuration's rules stay as specified: same-index-same-history
(I1), the H₀ reader rule, the anchor law, the resolve-only training writer, the
conditional-class gate, the 1R1W read-first cPred budget, and the counter-index
rule of §10. `bpuLatency = 1` is not a knob for this configuration's *L1*; the
multi-cycle configuration is selected by `L2Enable`/`predict_latency`, not by
retuning the one-cycle path.

## 16. Required updates to the v2 block specs

Applied alongside this ADR (and the reason the delta is listed rather than
scattered): the block specs are the normative functional description of the v2
frontend, so each of these must read correctly **in them**, while implementation
status stays in the 2A plan.

- **`BPredUnit_CL_v2_Block_Spec.md`** — §1.1 `predict_ft` becomes an asynchronous
  request with a provisional response; §1.6.2/§1.6.1 gain the L2 array and the
  cPred-L2 selection; §3.1 loses the predict-time allocation and the
  side-effect-free `hist_full` reject; §3.4's anchor rules gain "finalize-domain
  rows only"; new §3.9 finalize/retry + in-flight window record (§4's identity
  law); §6 gains **Busy**; §7 replaces `bpuLatency fixed` with
  `L2Enable`/`predict_latency`; §9's "not covered here" pointer now resolves to
  this ADR.
- **`BAC_CL_v2_Block_Spec.md`** — §3.1's phase table and §4.2's insert-to-consume
  timing re-derived for provisional-vs-finalized advancement; the FTQ-full check
  moves from post-insert to a **finalize stall**; `bacPC`/`bacStatus` advance only
  on finalized records; a lookahead PC with a retry-restore leg; §4.5's
  `hist_full` true-backpressure leg retired for this configuration.
- **`Decode_Block_Spec.md` / `Fetch` / `FTQ` — no delta, and that is the point.**
  Finalize *is* the FTQ boundary: only finalized records are inserted, so every
  downstream consumer sees the same `FTQInsertReq`-derived entry with a real
  `bb_idx`, and nothing provisional can reach it. Decode's `bb_idx` stamping, the
  correction it sends back, and Fetch's attach rules are unchanged in both
  configurations. `Frontend_Block_Spec.md` only needs its companion pointer.
