# Review — BAC-CL_v2 block spec vs. CL model (independent, consolidated)

**Date:** 2026-10-28
**Scope:** `docs/block_spec_cl/BAC_CL_v2_Block_Spec.md` (the spec) and
`pymtl3/o3/bac_v2_cl.py` (the model), cross-checked against the interfaces it
binds (`interfaces/bac_ctrl_ifc.py`, `backward_ctrl_ifc.py`,
`bpu_predict_ifc_v2.py`, `bpu_btb_ifc_v2.py`, `bpu_squash_ifc.py`,
`bpu_update_ifc.py`, `ftq_ctrl_ifc.py`), its children (`ftq_cl.py`,
`storage_manager_cl.py`, `bpred_unit_v2_cl.py`), `params.py`, the companion
`BPredUnit_CL_v2_Block_Spec.md` (only the sections the BAC spec cites), and the
BACV2 block tests.
**Independence:** produced without reading the two existing BAC/BPU review
reports (`review_2026-09-19-adr47-v2-bac-bpu-specs.md`,
`review_2026-09-24-v2-bac-bpu-implementation.md`).
**Out of scope by instruction:** the L2 TAGE is not implemented (status.md,
2026-10-28); the L2 *transport* legs that do exist in BAC/BPU are reviewed, not
the L2 predictor.
**Baseline run:** BACV2 block suite, deterministic seed 1 — **99 passed in
11 s** (`PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=1 PYMTL3_SEED=1
PYTHONHASHSEED=1`, venv Python 3.12.3).

Severity used below: **H** = functional/spec error that can produce a wrong
machine state or points an implementer at a measured defect; **M** = a
behavioral spec/CL divergence or a coherence/completeness gap that will
mislead RTL work; **L** = clarity/hygiene, no behavioral consequence.

---

## 0. Verdict summary

| Question asked | Answer |
|---|---|
| Is the spec consistent, clear, self-contained, logically coherent? | **Substantially coherent in substance, not self-contained, not internally consistent in ~10 places.** §0/§0.1/§0.2 (the concepts, the row/checkpoint pairing, the last-2-byte convention) are unusually rigorous and match the model and the BPU bit-for-bit. But the interface sections do not enumerate the ports the model actually uses (serialize-after flush, decode-anchor covering row, transport ports, `resolve_req`), §6 defers the FSM table to the *replaced* v1 spec, three sections use three incompatible "P1/P2" numberings, and several rows contradict each other (A-5 vs §1.1; §1.5/P5 vs §2.1; §1.3 "no FTQ anchor" vs §1.3 covering row). |
| Is it hardware-friendly (CAM, logic balance, throughput/latency)? | **Mostly yes for CAM (no CAM in the BAC datapath; two small CAM-like structures, one of them functional on a rare path). The stage-budget story is the weak point:** §4.1's "one combinational chain, ≤8 batch counter reads" is stale and contradicts the BPU spec's own R10 (BTB and cPred reads are **parallel**, window-keyed, 16 wide). The model's "one window read" is in fact 1 record read + up to 16 target reads. FTQ fullness/ready are registered views (one-cycle bubbles and one real correctness hole — H1). |
| Functionally correct? | **One-cycle configuration: no functional defect found**; the reject/hold protocol, insert-before-fullness, FT-end/term-slot arithmetic, squash-cancel, R9 retry + status hold, resolve-first ordering all check out and are pinned. **L2 transport: one high-severity defect (H1: an FT can be consumed into a full FTQ and silently dropped).** Two latent correctness gaps (M6 merge precedence, M7 `clearStates` pending clear). |
| Does the CL model match the spec? | **No, in eight listed ways (H2, M1, M2, M3, M5, M7, M8, M9):** the most serious is H2 — the spec names the **wrong field** as the type-1 squash anchor (`bc_commit_bb_idx`), which is exactly the field the model's own comments document as the measured F-73 orphan defect. The spec is also **missing function statements** for several implemented behaviours (serialize-after BTB flush, decode type-0 anchor cascade, the two transport state books, the consume-before-generation phase order). |

---

## 1. Findings

### H1 — L2 finalize-consume can insert into a full FTQ; the FT is silently dropped while `bacPC` advances past it

**Type:** functional (L2 transport only). **Spec refs:** BAC §4.6 ("FTQ full |
checked at **finalize**; a full FTQ stalls finalize and transitively `ready`"),
BPU v2 §3.9 (`if pools_short or ftq_full: STALL finalize … emit`).

**Evidence (model):**
- `bac_v2_cl.py:1501-1506` — the consume leg runs whenever the status is
  `Running`; `_consume_finalized` (`:709-799`) takes delivery and calls
  `s.ftq_insert(...)` (`:779-792`) **without any pre-insert fullness check**.
- The post-insert check (`:796`) reads `s.ftq_is_full(tid)`, which is
  `ftq_cl.py:374-382` — `_state_ftq_count >= cfg_ftq_entries`, i.e. the
  **committed** count that does **not** include the insert issued this cycle.
  So the cycle that fills the FTQ does not latch `FTQFull`; the latch lands one
  cycle later (or never, in the L2 consume leg, because the next thing that
  runs is another consume).
- `ftq_cl.py:332-346` buffers the insert unconditionally, and
  `ftq_cl.py:1012-1027` performs `sm_push_back`; when the SM is full
  (`storage_manager_cl.py` — free list empty) it returns `INVALID` and the
  entry is **dropped with no counter and no error**. PyMTL's call path does
  not consult `rdy()` on a call (`NonBlockingIfc.__call__` →
  `MethodPort.__call__`, `pymtl3_submodule/pymtl3/dsl/Connectable.py:443-444,
  522-523`), so neither the port guard nor BAC prevents it.
- The BPU's own comment (`bpred_unit_v2_cl.py:3527-3536`) asserts the opposite
  invariant — *"The record cannot be LOST; it can only be HELD"* — but that
  argument assumes the consumer checks fullness before taking the record, and
  it does not.

**Reachable interleaving (FTQ = 8):** cycle X count 7 → BAC consumes the record
finalized at X-1, inserts (count 8 at X+1); post-insert check at X reads 7,
status stays `Running`. The BPU at X also finalizes the next window (BAC's
level at X said "not full") into the skid. Cycle X+1: the FTQ is full; the
notify level at X+1 stalls the BPU's *new* finalize, but the record emitted at
X is already in the skid; BAC's status is still `Running`, so it consumes that
record and pushes into a full SM → dropped. BAC then advances `bacPC` and
latches `FTQFull`. The `rec.start_pc == bacPC` assert (`:744-749`) does **not**
catch it, because the next record starts exactly where the dropped one ended —
so the FTQ stream is missing one FT and the fetch range it covered is never
fetched. This is architectural instruction loss, invisible to the counters.

**Why the tests miss it:** the finalize/consume tests script `ftq_is_full`
(the harness boolean, `test_bac_v2_cl.py:360-363`) and never forward it to the
real FTQ's count; the one test that claims to pin the order
(`test_bac_v2_finalize_consume.py:253-273`) flips `full` from *inside* the
insert, which proves call order but not that the real SM can accept. The real
FTQ is otherwise in the loop, so a test can be written with it.

**Recommended mechanism:** two coherent options.
(a) **Pending-inclusive FTQ fullness** (`_state_ftq_count + pending inserts −
pending pops` in `is_full`/`is_ready`): the cycle whose insert fills the FTQ
then latches `FTQFull` post-insert as §3.3 says, which on the next cycle gates
**both** the consume and generation (`Running` becomes false), so the skid
record waits and no new window is accepted. This is the smallest change and
also fixes M8's semantics.
(b) **A pre-insert gate in `_consume_finalized`** — check `ftq_is_full(tid)`
before taking delivery and, if full, return without marking
`_next_consumed_record`, without moving `bacPC`, without decrementing
`windows_in_flight`, **and without accepting a new window** (the same
"finalize stalled ⇒ `ready` low" posture the spec states transitively; a hold
that keeps accepting would let `windows_in_flight` exceed the
`predict_latency x maxFTPerCycle` bound and fire the parity assert in
`_generate_fetch_target` at `predict_latency = 1`).
Either way, add a test with the **real FTQ**: fill it via BAC's own inserts
with no pops, verify the pending record is not consumed until a slot frees,
that no insert is dropped (`_pending_perf_ftq_inserts` and `_state_ftq_count`
accounting), and that the emitted FT stream is contiguous.

---

### H2 — The spec names the wrong field as the type-1 squash anchor; the model uses `bc_bb_idx`, which the spec never declares

**Type:** spec-vs-CL (correctness-critical documentation).

**Evidence:**
- Spec §1.5 (`BAC_CL_v2_Block_Spec.md:365`): "`bc_commit_bb_idx[tid]` —
  Retiring branch's **BB row** idx — walks/updates (§3.6) and anchors type-1
  squash"; §3.2 P1 (`:479`): "if mispredict_inst: `squash_req(type=1,
  bc_commit_bb_idx, full payload)`".
- Model: `bac_v2_cl.py:910-918` anchors **both** the corrective and the bulk
  squash at `tick_req.bc_bb_idx[tid]`, and the comment `:891-909` explains why:
  the old `bc_commit_bb_idx` is the **commit head's** row, which sat at the
  list tail while Z's row was older, so `hist_squash_to` freed almost nothing
  and stranded every flushed row (measured, F-73).
- Corpus agrees with the model: `bac_ctrl_ifc.py:41-46` — `bc_bb_idx` is
  "for squash", `bc_commit_bb_idx` is "for training walk boundary";
  `o3_control_cl.py:409-414`; `commit_cl.py:555` ("mispredicted branch's bb_idx
  for bc_bb_idx (corrective squash)").
- The spec also **never declares `bc_bb_idx`** anywhere in §1.5; the string
  appears only twice, both in prose (§1.4) that says it is a source.

**Impact:** an RTL implementer reading only the spec wires the commit head's
row into the corrective anchor — the exact defect the CL documents as
measured (`rv64ua-p-lrsc` strand, `younger=0`). This is the single most
dangerous sentence in the spec.

**Recommendation:** fix §1.5's row and §3.2's P1 pseudocode to name
`bc_bb_idx` as the type-1 (and type-0) anchor, add `bc_bb_idx` to the §1.5
table, and re-word `bc_commit_bb_idx` to its sole role (P2's walk boundary).

---

### M1 — §3.2's `P2 … && !P1` is not what the model does (and the model is right)

**Type:** spec-vs-CL (behavioural).

Spec §3.2 (`:481`) fires `update_req` only "`bc_commit_bb_idx valid && !P1`".
The model moves P2 **above** P1 (`bac_v2_cl.py:835-883`) and fires it
unconditionally, with a long rationale: an update arriving on a
`bc_commit_squash` cycle would be dropped by P1's early return, so the reorder
keeps the commit-time observation ahead of the squash. This is pinned by
`test_bac_v2_cl.py:1841-1924` (`TestBACV2CommitEventSurvivesCommitSquash`).
The spec must adopt the model's rule (and its reason); as written, the spec's
rule drops a release-walk event on every mispredict cycle.

---

### M2 — Three incompatible "P1/P2" numberings; P8 is missing from the stated chain and its placement is unstated

**Type:** spec clarity/consistency.

- §3.1 (`:443-454`): **P1** = `checkSignalsAndUpdate`, **P2** = generate.
- §3.2 (`:474-490`): **P1** = commit squash, **P2** = commit bb_idx,
  **P3a** = decode squash, P5 deleted, **P6–P10** status legs.
- §4.1 (`:636-643`): **P0** = checkSignals, **P1** = generate, **P2** = the
  `@update_ff`.
- The model implements: **P8** (Squashing→Running) and **P0a** (retry) *before*
  the P1..P10 chain, then the chain, then deactivation, then the transport
  legs (P1.5/P1.6), then generation (`bac_v2_cl.py:1449-1556`). P8's
  before-the-chain placement is load-bearing — if it ran after a same-cycle
  squash, it would immediately undo the `Squashing` set by P1 and the cycle's
  generation would not be cancelled (contradicting §3.2's own "squash cancels
  this prediction").
- The spec's own list of "leg markers present in the code" (`:523`) omits P8
  and P0a, and the bullet above it ends mid-sentence ("… a second squash
  source. This").

**Impact:** the priority chain is the implementer's control spec; as written
it is neither the model's order nor self-consistent. Recommend one numbering
(phases vs. priority legs, labelled distinctly) and an explicit statement of
P8/P0a's position and why.

---

### M3 — Interface/function statements missing from the spec (implemented in the model, not written anywhere)

**Type:** spec completeness. Each of these is a real model behaviour with no
spec statement; several are non-obvious and load-bearing.

1. **Serialize-after BTB invalidation.** `bc_serialize_after_squash` (input,
   `bac_ctrl_ifc.py:47-54`) and `btb_flush_req` (output,
   `bac_v2_cl.py:338-342, 614-615, 1646-1673`) — the model pulses a global
   BTB flush **once per redirect**, only when the level is high, with a stated
   timing ("bank latches this cycle, commits at R→R+1, first post-redirect
   read sees empty"). None of this exists in the spec; the strings
   "serialize"/"btb_flush" do not occur in it.
2. **Decode type-0 anchor cascade** (`_decode_type0_anchor`, `:488-526`):
   stamped row → FTQ entry covering `dec_bpu_pc` → fail. The covering rung
   needs the **`ftq_bb_idx_covering` port** (`:326, 360`), which is not
   declared in §1.2/§1.3; the only mention is one prose clause at `:297`.
3. **`resolve_req`** — the model's only predictor-training path — is absent
   from §1.6's port table (it appears only in §8's delta row and the §3.2
   blockquote).
4. **Transport ports** `bpu_void_inflight`, `bpu_notify_ftq_full`,
   `bpu_retry_pending` (`:335-337`) are absent from §1.6.
5. **Transport state books** `_state_windows_in_flight` and
   `_state_consumed_record` (`:244-245`) — §4.6 says BAC owns "exactly one new
   view: `lookaheadPC`", which is contradicted by the two books the consume
   leg needs (they are not "views", but the spec should say so).
6. **§1.7's `updatepc`** is documented but does not exist (the model exposes a
   plain `set_pc`), and `deactivate_thread_ifc`/`drain_complete` are documented
   without semantics (and are unwired in the composed frontend).
7. **`stalls_drain[tid]`** is still listed as per-thread state (§2.1 `:422`)
   although §1.5 records the drain leg's deletion.

---

### M4 — The §4.1 single-cycle timing statement is stale and contradicts the BPU spec's own read architecture

**Type:** spec coherence / hardware-friendliness.

Spec §4.1 (`:644-649`): "window SRAM read, **≤8 batch counter reads**, terminal
select and target mux all fit in P1 … ONE combinational chain, no intermediate
latches."

- The counter batch is **16 wide**, not 8: `gshare_v2_cl.py:288` states
  "§7 `cfg_ft_max_branches` = 16 FT slots = the batch width", the BPU request
  carries `keys[16]` (BPU spec `:264`), and §9 of this same spec sets the cap
  to 16.
- BPU v2 §1.6.2 R10 (`BPredUnit_CL_v2_Block_Spec.md:264`) says the counter read
  is **the window**, issued on all 16 slot keys **in parallel with the BTB
  read** ("the BTB and cPred are read in parallel, so which slots hold
  branches is not known when the counter read is issued"). The BAC spec
  instead describes a **serial** chain (window read → filter → predict), which
  is what the CL's call order looks like but not what the hardware does. The
  hardware critical path is `max(BTB read, cPred read)` → member select →
  terminal/target mux, which is better than the spec says; an implementer
  following §4.1 literally would serialize the two reads and lose the design.
- The model's "exactly ONE window read per FT" conceals up to 16 **target**
  reads behind it (`btb_bank_v2_cl.py:474-487`, "one SRAM read per record").
  Whatever the intended RTL is (target stored with the record, or a wide
  target bank), the BAC spec's timing claim must be consistent with it.

**Recommendation:** replace §4.1's sentence with a per-stage budget that names
the parallel reads and the select/mux stage, and reconcile the "≤8" figure
with §9's cap and the BPU spec.

---

### M5 — The type-0 decode anchor law is self-contradictory (fail-on-unreachable vs. covering-row substitution), and the substitution puts a reachability test on the functional path

**Type:** spec coherence + hardware-friendliness.

- §1.4 (`:384-392`): "an absent (`None`), negative or unreachable value
  **FAILS the run** … There is deliberately **no `valid=0` escape** and no
  repair-only mode … The withdrawn fallbacks … are the measured cause of the
  `rv64ua-p-lrsc` strand."
- §1.3 (`:294-298`): the anchor may be "the `bb_idx` of the FTQ entry covering
  the correcting branch / resume PC" — i.e. a fallback **is** sanctioned.
- §1.2 (`:287-289`): "**No anchor is read from the FTQ.**"
- The model implements the §1.3 rung: `_decode_type0_anchor` accepts the
  stamped row only if `hist_is_reachable`, else tries the covering row, else
  fails (`bac_v2_cl.py:488-526`). So an *unreachable* (should-never-fire)
  stamp silently switches anchors to a live covering row instead of failing —
  the opposite of the law, and it makes `hist_is_reachable` (an O(depth) list
  walk in the model, `storage_manager_cl.py:420-437`, "debug-only") a
  **functional selector**, not an assertion. In RTL that becomes a 32-row
  membership CAM on the decode-squash path.

**Recommendation:** pick one rule. The coherent one is: the decode producer
**must** stamp a live row (assert-only reachability, like every other source);
an absent stamp is a producer bug that fails the run. If the covering row must
stay as a real rung, declare the port in §1.2/§1.3, delete §1.2's "no anchor
from the FTQ", and specify the 8-entry range match as a hardware unit.

---

### M6 — "Oldest arrival wins" merge can retain a decode redirect and discard a later commit redirect; the stated superset invariant is not enforced

**Type:** latent functional / spec soundness.

Spec §3.2 (`:509-541`) fixes: one issue per cycle, the pending (older-arrival)
squash is the winner, every other event "merges" into it, and "the retained
event's anchor must free a **superset** of what the discarded event's anchor
would free". The model drops the younger event's **redirect and FTQ flush**
entirely when the slot is occupied (`_buffer_retry`, `bac_v2_cl.py:562-568`;
`_squash_this_cycle`, `:528-540`), and the only pinned test
(`test_bac_v2_cl.py:1565-1617`) exercises commit-after-commit.

Two gaps:

1. **Program order ≠ arrival order.** A decode Case-1 squash can be pending
   (BPU slot busy) when a **commit** squash arrives. The commit's redirect is
   authoritative (its causing instruction is older; everything younger,
   including the decoded instruction, is killed). The model keeps the decode's
   `next_pc` and drops the commit's `pc` — the frontend would run at a PC the
   backend has already discarded. The anchor the commit named is **older** than
   the pending decode anchor, so the retained event frees a *subset* — the
   spec's own superset rule is violated.
2. **Reachability.** Today this is structurally unreachable: the BPU drains
   `_pending_squash` every pass (`bpred_unit_v2_cl.py:5411-5422`), so
   `squash_req.rdy()` cannot stay False across a cycle, and the whole R9 retry
   path is exercised only by block tests with a hostile stub. That is a
   property of one implementation, not of the spec — and the spec declares R9
   load-bearing for RTL.

**Recommendation:** state a **program-order precedence** rule (a commit squash
always supersedes a pending decode squash; the pending decode redirect is
replaced, not retained), and make the superset property a checked assertion in
the merge path. Keep the oldest-wins rule for equal/precedence-ordered
sources.

---

### M7 — `clearStates` does not clear the pending squash, contradicting §3.5

**Type:** spec-vs-CL (latent functional).

§3.5 (`:619-623`): "`bacStatus ← Running; bacPC ← committed_pc; **ack/pending
cleared**` (+ `ftq_reset_state`)". The model's `clear_states`
(`bac_v2_cl.py:1358-1366`) sets the status/PCs and resets the FTQ, but never
clears `_next_pending_squash` (nor `_state_pending_squash`). A thread reset
that lands while a squash is pending leaves P0a to retry the **old** squash
after the reset, against the new front. (Also latent today — the pending slot
cannot persist — but it is exactly the kind of state the spec says must be
cleared.) Fix the model to clear the slot (and the per-tick budget) or change
§3.5's sentence.

---

### M8 — FTQ fullness/ready are registered views, not the "combinational, post-insert" semantics the spec states

**Type:** spec-vs-CL / throughput.

- §1.3 (`:285`): the FTQ→BAC status is "**combinational**". §3.3 (`:601-607`):
  "The insert MUST precede the fullness check: **the fullness observed is
  post-insert**."
- The model's `is_full`/`is_ready` read `_state_ftq_count` /
  `_state_ftq_status` (`ftq_cl.py:374-391`) — committed registers, one edge
  behind the pending insert/pop. Consequences:
  - the post-insert latch fires only when the queue was *already* full before
    the insert (the one-cycle path is safe — the entry test catches it next
    cycle — but the spec's mechanism is not what runs);
  - after a fetch pop frees a slot, BAC still observes "full" for one more
    cycle: a one-cycle bubble on every FTQFull release;
  - in the L2 transport this staleness is the root of **H1**.
- Recommendation: state the intended observation point (committed vs.
  pending-inclusive) and, for hardware, provide a pending-inclusive
  occupancy/ready so the insert-then-check and the pop relief are same-cycle.

---

### M9 — §4.6's phase order (generation P1, consume P2) is the reverse of the model; the model's comment misreads the spec

**Type:** spec-vs-CL (order), currently functionally equivalent.

Spec §4.6 (`:722-727`): "P1 issues `predict_req` and consumes a provisional
response for an older window; **P2 latches `bacPC`/FTQ insert from a
finalized record**". The model runs the **finalized consume before
generation** (`bac_v2_cl.py:1486-1556`, "P1.5 … strictly BEFORE generation"),
and its comment claims §4.6 "names this leg P2 and moves generation behind
it" — which is not what §4.6 says. The two orders happen to be equivalent as
written (under L2, generation touches only `lookaheadPC`/the in-flight count,
and the consume's assert reads `bacPC`), but an implementer must not have to
prove that. Fix the spec's phase table or the model's order and comment; state
the invariant that makes the order irrelevant (committed state moves only in
the consume; the consume's gate is the pre-update status).

---

### L-findings (clarity, no behavioural consequence)

- **L1 — `bpu_history_valid` contradiction.** §1.1's note (`:264`) says it is
  "implicit 1 at insert (as v1)"; §7 A-5 (`:797-799`) says the bit, its
  clear and the pop refusal are **deleted** (ADR-0052 D13). Delete the note.
- **L2 — `stalls_drain` row (§2.1 `:422`)** survives §1.5's drain deletion.
- **L3 — `ftq_pred_target` sentence (`:255`)** is garbled: "0 = no terminal
  (A-3 sentinel; equal to `term_kind == TAKEN` because the producer demotes a
  taken terminal with no target…)". The intended statement is "0 iff
  `term_kind != TAKEN`".
- **L4 — dangling/ambiguous references:** `ftq_end_pc` cites "§6 A-2" (A-2 is
  §7) (`:253`); §8's "training site (§3.8)" should be "BPU v2 §3.8" (`:811`);
  §5.4's "(§1.7, BPU v2 §3.8)" uses §1.7 for the BPU's resolve (`:755`); §6
  defers the whole transition table to the **replaced** v1 spec (`:769-774`);
  §1.6's `squash_req` row (`:401-405`) is split across five malformed table
  rows, one of which reads as a sentence fragment.
- **L5 — table formatting:** §1.6 and §9 have continuation fragments in the
  wrong cells (e.g. §9's `FT_SIZE` row ends with a stray "`minInstSize`",
  `:826`). The spec's normative tables should render cleanly.
- **L6 — "member" is defined twice, differently.** §0.2(5) (`:155-160`):
  members are **all** records with `l2b ∈ [start_pc, window_edge)`. §0
  (`:14-17`): "leading members … precede the terminal". Records **after** the
  terminal are members by the first definition and unnamed by the second. The
  model includes them in `ftq_slots_valid` and the BPU row's `ft_bitmap`
  (`_slots_bitmap`, `:129-132`; BPU `:2827`), and `k_cnt` only reads bits
  below the resolving key, so this is functionally safe — but the spec must
  say which set the bitmap encodes and that post-terminal bits are
  unconstrained. Related: the §0 `k_cnt` contract's "bitmap written by the
  ending FT" has an implicit case — a BB whose only member is a BTB-miss
  (a leading branch-less FT) has no ending FT yet, so `ft_wbase = 0` and the
  guard yields `k_cnt = 0`. That is the correct answer (I-B: the BB has no
  members before Z), and it is verified in the BPU (`_kcnt_of`,
  `bpred_unit_v2_cl.py:1750-1823`), but the spec should state it rather than
  leave it to the guard's accident.
- **L7 — latent multi-thread violations:** generation is per-tid
  (`up_tick` loop) but the FTQ's `_pending_bac_insert` is one global slot
  (`ftq_cl.py:332-336`) and `maxFTPerCycle`/`_num_taken` are unenforced (the
  local `num_taken`, `bac_v2_cl.py:1392`, is never read). At `MaxThreads = 1`
  this is invisible; §9 should either state the restriction or define the
  global budget. Same class: the resolve/squash `rdy()` reductions are
  any-tid, so a second tid's same-cycle resolve raises.
- **L8 — ignored port answers / cosmetic flags:** `update_req` (`:876-883`)
  and `ftq_insert` (`:779-792`, `:1302-1316`) ignore their call results
  (`rdy` false would silently drop); `_retry_squash` reports
  `status_change = True` (`:1461-1462`) although the retry changes no status
  (the `BACTickResp` says "Any BAC thread status transition occurred").
- **L9 — unstated assumptions behind §4.4's numbers:** the spec never says
  whether the `tick_req` beat is same-cycle or registered, nor that ≤1 branch
  resolves per cycle (the model raises with "plan gap" text at
  `:824-832`). Without those, the 2-cycle commit / 1-cycle decode latencies
  are not derivable or checkable — the composed frontend adds its own
  one-cycle `_pending_decode_bpu_correction` buffer
  (`frontend_cl.py:216-267`) and leaves the `M(call_bac_bc)` vs
  `U(bac.up_tick)` order unconstrained.
- **L10 — stale "train_*" payload:** §1.6 (`:400`) and §3.6 (`:631-632`) say
  the commit event carries per-member train fields; the interface carries
  only `{valid, tid, bb_idx}` (`bpu_update_ifc.py:26-63`) and training is
  resolve-only (ADR-0048). Remove the bracket.
- **L11 — ADR status hygiene:** the spec header claims to implement ADR-0047,
  whose status line is `Proposed`, and ADR-0049 is `Proposed — design settled,
  not implemented`. Not a spec defect per se, but the header should say which
  parts are implemented (one-cycle + transport legs) and which are
  prospective (L2 TAGE, ADR-0049 §5/§7 stages).

---

## 2. What checks out (positive verification)

Verified against the model (and the BPU where the spec states the contract):

1. **Last-2-byte convention (§0.2).** `l2b = pc + sz − 2`; FT end
   `wbase + 2·offset + 2`; `term_slot = (end_pc − wbase)/2 − 1`; `slots_valid`
   bits set from **absolute** `offset`; `window_base` carried; pre-filter by
   key (`wbase + 2·offset >= start_pc`, which reduces to an offset mask).
   Model matches exactly (`bac_v2_cl.py:113-132, 1181-1214, 1265-1290`;
   `bpu_btb_ifc_v2.py:197-246`).
2. **`k_cnt` contract (§0).** BPU `_kcnt_of` is the spec's formula verbatim —
   key-based `ft_off`, guarded, popcount; `g' = (c.ckpt.ghr << (k_cnt+1)) |
   taken` (`bpred_unit_v2_cl.py:1750-1833`). No `k_cnt` field exists on any
   BAC port (checked against `BPUSquashReq`/`BPUUpdateReq`/`FTQInsertReq`).
3. **FT formation order and content (§3.3).** Entry test → one window read →
   filter → one `predict_ft` call (including `count = 0`) → insert → advance →
   fullness check. Reject (`hist_full`) emits nothing and holds both PCs
   (`:1105-1237`); the window is re-read on retry.
4. **Squash cancellation (§3.2).** A P1/P3a squash sets `Squashing` so the same
   cycle's generation cannot run; no separate cancel path (`:589-621,
   1553-1556`).
5. **R9 retry + status hold (§1.4/§3.2).** Pending squash is a register
   (`_state_pending_squash`), the redirect/flush are applied immediately, the
   issue is retried, `Squashing` holds while pending, and a retried squash
   restores `Running` the cycle after it lands (`:542-587, 1449-1462`;
   `test_bac_v2_cl.py:1517-1766`).
6. **Resolve-first (ADR-0048).** The resolve is validated and delivered before
   P2/P1/P3a, runs while `Squashing`, and a full resolve slot raises rather
   than drops (`:810-833`; BPU drains resolve before squash,
   `bpred_unit_v2_cl.py:5405-5422`).
7. **One owner, both pools, same anchor (§0.1).** The BPU issues the row and
   checkpoint truncation on **every** squash path from one anchor
   (`bpred_unit_v2_cl.py:4513-4700`); the commit release is the bounded,
   resumable catch-up walk keyed on `!= head` (`_catchup_release`, `:4866-4970`),
   with assertion A evaluated per commit event (`:4472-4478`).
8. **Transport accounting (§4.6).** `lookaheadPC` vs `bacPC` split; the
   consume's `start_pc == bacPC` check; in-flight bound
   `predict_latency × maxFTPerCycle`; retry restores the committed front and
   zeroes the books; a same-tick reset supersedes the retry and is counted
   (`:669-707, 709-799, 1141-1152, 1527-1548`).
9. **FTQ insert/squash semantics.** The FTQ accepts one insert per call,
   flushes the whole per-thread queue on `squash` (equivalent to "≥ flush
   point" because every queued FT is at/younger than it), and the pop is
   unconditional (ADR-0052 D13).

---

## 3. Hardware-friendliness assessment

**CAM usage.** No content-addressable memory in BAC's data path. The two
CAM-like structures:
1. **FTQ covering-PC range match** (`ftq_cl.py:601-643`; 8 entries × two
   comparators + priority) — used only by the decode type-0 anchor rung. It is
   functional (not an assertion) because of M5's fallback. Removing the
   fallback (fail on an absent stamp) deletes the structure; keeping it
   requires declaring it in the spec and sizing it (8-entry range match is
   cheap, but it is a new unit and a new failure/latency path on the decode
   redirect).
2. **`hist_is_reachable`** (`storage_manager_cl.py:420-437`, O(depth) walk,
   "debug-only") — called per resolve and per squash. As an assertion it is
   SVA-only and costs nothing in RTL; the model uses it as an assertion
   everywhere **except** the M5 fallback selector. Recommendation: freeze it
   as assertion-only so RTL does not grow a membership CAM.

The start filter is **not** a CAM: with absolute slot keys it is
`offset >= start_off`, i.e. a 4-bit compare against a decoded mask. The spec's
"pre-filters … by key" sentence (`§7 A-1`) invites an address-comparator
reading; say "mask by `(start_pc − window_base)/2`". The remaining cost is the
**compaction** of ≤16 raw records into `records[0..count-1]` — a 16-way
crossbar in front of the predictor. That is avoidable: the bitmap is already
the member set, so `predict_ft` could take the raw window + mask and iterate
set bits; either way the spec should name the compaction stage and its cost.

**Logic level balance.** As discussed in M4: the spec's §4.1 describes a
serial window→counter chain and a "≤8" batch; the BPU spec's R10 makes the two
reads parallel and the batch 16 wide. The BAC-side additions on the path are
the filter mask, the record compaction, the bitmap OR tree, `term_slot`
arithmetic and the FTQ insert mux. The one-cycle configuration is plausible at
a modest frequency, but the spec asserts fit without a budget; before RTL this
needs a stage table (read stage: BTB window + cPred window + RAS/iPred;
select stage: member select, terminal, target mux; write stage: FTQ insert,
`bacPC`, status). The L1/L2 configuration (ADR-0049, **not implemented**) is
the stated escape hatch, but its BAC-side coupling is larger than §4.6 claims
(§4.6: "only the `ready` gate"; the model also owns two transport books and a
consume/void/retry protocol).

**Throughput / latency.** One FT/cycle, FTQ 8, no skid; the reject
(`hist_full`) burns a whole cycle, which is justified by the anchor-chain
hazard and is measured demand-limited (status.md #136: memcpy 82% refused
cycles with cycles bit-identical across 16/32/64 arena depth). Registered
fullness/ready adds a bubble on every FTQFull release (M8) and is H1's root.
Squash latencies (2 commit / 1 decode) and the "Running the cycle after a
retried squash lands" rule match the model's P8 placement. One throughput
caveat: the squash/`ftq_squash` path in the BPU walks linked lists
(`_do_squash`'s truncation walk, `_catchup_release`); those are model
structures that must become index/bitmap operations in RTL — outside the BAC
spec, but §0.1's contracts are what an RTL BPU must implement, so the BAC spec
should not imply a list walk is the required mechanism.

---

## 4. Spec ↔ CL conformance matrix

| Spec section | Status | Notes |
|---|---|---|
| §0 Concepts, §0.1 aligned requirements, §0.2 last-2-byte | **Conformant** | k_cnt, I-A/I-B, term/bitmap arithmetic match; L6 wording gaps. |
| §1.1 FTQ insert bundle | **Conformant** | All 9 fields match `FTQInsertReq`; the table's `<entry_valid>` is the call itself; L3 note. |
| §1.2/§1.3 FTQ control + status | **Partial** | `ftq_squash(tid)` has no `squash_pc` although the text says "flush ≥ squash_pc's FT" (equivalent today, but the signature and the statement disagree); "no FTQ anchor" vs. the covering row (M5); status "combinational" vs. registered (M8); missing `ftq_bb_idx_covering` (M3). |
| §1.4 resteer deletion / R9 | **Conformant** | Deletions match the tree (`fetch_bac_ifc` gone, buffer/ack gone); merge soundness gap is M6. |
| §1.5 backward bus | **Mismatch** | Wrong anchor field (H2); `bc_bb_idx` absent; `bc_serialize_after_squash` absent; `bc_commit_pc` is `commit_info.pc`; L10 stale train fields. |
| §1.6 BPU ports | **Mismatch/incomplete** | `resolve_req`, `void_inflight`, `notify_ftq_full`, `retry_pending`, `btb_flush_req` missing; malformed table rows (L4/L5). |
| §1.7 other ports | **Mismatch** | `updatepc` documented, absent; `get_last_valid_bb_idx`/`update_predecode` correctly deleted. |
| §2.1 state | **Mostly conformant** | `pending_squash`/`issued_tick`/`lookaheadPC` match; `stalls_drain` stale (L2); transport books unlisted (M3); `_num_taken` dead (L7). |
| §3.1–§3.3 tick/generation | **Conformant in substance** | P-numbering chaos (M2); P2 order (M1); post-insert truth (M8); L2 phase order (M9). |
| §3.4 squash handling | **Conformant** | The serialize-after flush is an undocumented addition (M3). |
| §3.5 reset | **Mismatch** | Pending not cleared (M7). |
| §3.6 commit trigger | **Conformant** | L10. |
| §4.1–§4.5 timing | **Partial** | One-cycle flow matches; §4.1 claim stale (M4); §4.4 reference point undefined (L9); §4.5 reject timeline matches. |
| §4.6 multi-cycle | **Behavioral gap** | Consume-fullness hole (H1); phase order (M9); state books/ports undocumented (M3); "only the `ready` gate" understates the coupling. |
| §5 data flows | **Conformant** | §5.4 is a BPU-side statement (duplicated k_cnt definition — maintenance risk, not a defect). |
| §6 control FSM | **Not self-contained** | Defers the transition table to the replaced v1 spec. |
| §7 assumed decisions | **Conformant except A-5** | A-5 contradicts §1.1's note (L1); A-2 truncation correctly not implemented at cap 16. |
| §8 delta vs v1 | **Conformant** | §3.8 cross-ref needs "BPU v2". |
| §9 parameters | **Conformant** | `FtSize=32`, `FtSizeSlots=16`, `FTQEntries=8`, `MaxThreads=1` match `params.py`; table formatting (L5); M4's "≤8" vs cap 16. |

---

## 5. Direct answers

**Is the spec consistent, clear, self-contained, logically coherent?**
Logically coherent in its core design (§0–§0.2 are excellent and carry the
frontend's hardest invariants). Not self-contained at the interface level: the
port tables omit five ports and two inputs the model uses, §6 defers to a
replaced document, and the "self-contained" header claim is therefore only
true of the *conceptual* half. Inconsistent in the ten places above
(H2, M1, M2, M5, M7, L1, L2, L3, L4, L10), most of them stale text left by
successive rulings — a symptom of the revision history living inside normative
sentences (e.g. §0.2(6) is a paragraph of history that buries its rule).

**Is it hardware-friendly?**
Good on CAM: no CAM in the BAC datapath, and the two CAM-like structures are
small and can be removed or frozen as assertions. Weak on stage budgeting: the
single-cycle claim is stated without a budget and misdescribes the BPU's
parallel window-keyed read; the record-compaction crossbar and the up-to-16
target reads are hidden behind "one window read"; FTQ fullness/ready being
registered views costs a bubble and is H1's mechanism. The FTQ entry payload
(`window_base` + 16-bit bitmap + `term_slot`) is a reasonable area/assist
trade. Recommend a stage-budget table and the mask-based filter before RTL.

**Is it functionally correct?**
One-cycle configuration: yes, no functional defect found; the laws are
implemented and well pinned (99 passing tests). L2 transport: **no** — H1 can
drop an FT and skip a fetch range. Latent: M6 (merge precedence), M7
(`clearStates`).

**Does the CL match the spec, or is the spec missing function statements?**
Both: the CL matches the *conceptual* spec (§0/§0.2/§3.3/§3.4/§4.5/§5) and is
pinned for it, but the spec is stale in H2/M1/M7/M8/M9 (wrong field, wrong
order, missing clear, wrong fullness semantics, reversed phase), and it is
missing function statements for the serialize-after BTB flush, the decode
type-0 anchor cascade and its port, the resolve port, the transport ports and
state books, and the `bc_bb_idx`/`bc_serialize_after_squash` inputs (M3).

---

## 6. Recommended order of work

1. **Fix H1** — preferred: make FTQ fullness pending-inclusive (H1 option a);
   alternatively add the pre-insert gate plus the generation hold (option b).
   In both cases the skid record is held (not marked consumed, `bacPC`
   unchanged), and a real-FTQ test must pin it. This also supplies M8's
   post-insert semantics.
2. **Fix H2** (spec §1.5/§3.2 anchor field; add `bc_bb_idx`). This is a
   documentation change with the highest defect-reintroduction risk.
3. **Decide M5** (assert-only stamp vs. declared covering rung) and make the
   anchor law one rule; then align M6 (commit-over-decode precedence).
4. **Fix M7** (`clear_states` clears the pending slot) and add a test.
5. **Re-sync the spec text** for M1/M2/M8/M9 and add M3's missing interface
   rows and function statements; fix M4's timing paragraph with the BPU spec's
   parallel-read design.
6. **Doc hygiene L1–L11** (dead rows, dangling refs, table formatting,
   multi-thread restriction).
