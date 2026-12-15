# LSQv2 STE100 spec set — independent consolidated review

**Date:** 2026-12-15
**Target:** `src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2*.md` — 15 files, 4,588 lines, 0.99 MB
**Companion program documents read:** `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` (153 registered terms)
**Not read:** any file under `docs/reviews/` other than this one; the source set `docs/block_spec_cl/LSQv2*`; `COVERAGE_LEDGER.md`; `DTLBProbeCL_SubBlock_Spec.md` (not an `LSQv2*` file)

## 0. Method and independence

Every file in the target set was read in full, including the six lines longer than 2,000 characters
(`Block:49`, `PSQ:55/56/71`, `TestbenchInjection:83/115`), whose tails were printed separately.
Every finding below carries a `file:line` citation into the current text. Claims were checked by
pattern search across all 15 files, not by reading order.

The spec files were last modified on 2026-12-15, after the previous review cycle, so this is a
review of the current text and not a re-statement of earlier findings. Project memory from earlier
sessions was not used as evidence; where an earlier cycle had reached a similar area, the finding
here was re-derived from the present text and re-checked against it.

**Verdict in one line.** The architecture is sound and, in several places, unusually carefully
specified — but the set is **not yet self-contained**, and it carries **four defects that an
implementer following the text literally would build into silicon or into a deadlocked model**.
Two of the four are contradictions between files about the same field; one is a liveness argument
that does not hold; one is a scope contradiction about a structure the drain path depends on.

| Dimension | Verdict |
|---|---|
| Internally consistent | **No** — 4 HIGH contradictions, 20 MEDIUM inconsistencies |
| Clear | **Mostly** — prose is disciplined and the notation is exact; 13 coined terms are undefined |
| Self-contained | **No** — 73 section-level citations into 12 documents that have no twin here |
| Logically coherent | **Yes, with two gaps** — the ordering/visibility argument holds; two liveness claims do not |
| Functionally correct | **Conditionally** — correct if the four HIGH items are resolved as this report recommends |
| Hardware-implementation friendly | **Feasible but under-costed** — one structure has a bit budget, twelve do not |

---

## 1. HIGH findings

### H-1 — `psq_cmt_ptr` is defined three different ways, and the ROB commit gate's safety depends on which one wins

`psq_cmt_ptr[tid]` is the pointer Commit's ROB-commit gate reads (`Parent §3.4:217,219`). The three
files that define it disagree about whether a **check-pending** store holds it:

| Source | Definition |
|---|---|
| `Block §0:35` (Reservation pointers) | "the full-residency fold: the youngest VSQ entry such that all older VSQ entries are `sta_done` with cflows allocated to the PSQ. The pointer advances only over entries with `sta_done` set and with all cflows currently PSQ-resident or drained." — **no check term** |
| `VSQ §2:82` | "Pre-STA, stale/Nacked, replay-limbo, and partial-run entries hold it… **Unlike `retire_ready`, `psq_cmt_ptr` does not wait on RAW check completion.**" — **four** holding classes, check explicitly excluded |
| `Parent §3.4:229` and `PSQ §3.8:318` | "**Five** entry classes hold the pointer. The classes are pre-STA, stale or nacked, replay-limbo, partial-run, and **check-pending** entries." — check included |

This is not a documentation nit. The RAW detection pipeline runs P0→P3, so a store's check settles
three cycles after its presentation (`RAW §4`). If the commit gate omits the check class, a younger
load can commit inside that window; the nuke that follows then targets an architecturally committed
load, which no squash can repair. `Parent §3.4:217` states the intended fix in exactly those terms
("A store does not commit until its RAW check settles… The younger load never commits"), so the
five-class form is almost certainly the intended one — and the same line is also where the set
retains a delta sentence, "**The fold now carries the check class**", which is the fingerprint of a
landing that reached `Parent` and `PSQ` but not `Block §0` or `VSQ §2`.

**Fix.** Make the five-class form normative in `Block §0:35` and delete the "does not wait on RAW
check completion" sentence in `VSQ §2:82`. Restate `Block §0`'s pointer as
"full-residency **and** check-complete fold", and list the five holding classes once, in `PSQ §3.8`,
with `Block §0` and `VSQ §2` citing that list. Remove the word "now" from `Parent §3.4:217`.

### H-2 — `sta_done`'s clear set is contradictory, and the Block-only reading reopens the pre-STA vacuity hole for NSQ-parked uops

`sta_done` is the field that stops a not-yet-STA'd store from passing `visibility` and `retire_ready`
on empty-set vacuity. The two files that specify its clears disagree:

- `Block §0:31`: "`reserve_credits` clears it at the admission edge… So a recycled VSQ id is born
  with `sta_done = 0`, whatever free path its previous occupant took: drain pop, the placeholder
  retire edge, or cancel. **No free or dealloc edge clears it.**"
- `PSQ §2:102`: "This structure clears it at dispatch admission (`reserve_credits`), at replay-free
  (§3.1), at `redirect_clean`'s mark (§3.7), **and at key free**."

Both readings are individually implementable, but only one of them is safe. Under the Block-only
reading, a previous occupant that reached STA leaves `sta_done = 1` behind, because no free edge
clears it. The new occupant's clear is tied to `reserve_credits` — and for a store that **parks in
the NSQ**, `reserve_credits` fires at the *promotion* edge, not at dispatch (`Parent §3.6 rule 2`,
`PSQ §3.0`). Between dispatch and promotion the recycled key therefore reads `sta_done = 1` with an
empty cflow set, so `cflow-resident` and `raw-check-complete` are vacuously true, `visibility`
advances past a store that has not translated, and a younger load's RAW registration releases. The
store's later STA then fires a nuke against a load that may already have retired. This is precisely
the hole `sta_done` exists to close, reopened by the park path.

**Fix.** Pick one clear set and state it once. The safe form is: clear at the VSQ entry's
**allocation** edge (`VSQ enq_alloc`, which always precedes any park) *and* at `reserve_credits`
*and* at key free, with `Block §0` and `PSQ §2` both naming all three. If the intent is to keep
`reserve_credits` as the single structural clear (Block §0 I20's doctrine), then a parked uop needs
an explicit clear at its NSQ-holder creation edge, which no current edge provides.

### H-3 — MergeBuffer's two "bounded wait" claims bound the wrong quantity; a zero-participation uop can starve and wedge `ld_wb_ptr`

`MergeBuffer §3.2 #1:133` defers a vacuous (zero-participation or below-`vstart`) uop's standalone
initializing fill "to the first slack cycle, **bounded by the finite `LRQSize` cflow pool**."
`MergeBuffer §3.2 #6:144` bounds a queued clean completion record's wait because "faulted preemption
draws on the **finite dispatched in-flight window**."

Both arguments bound the *number* of items that can be in flight, not the *rate* at which new ones
arrive. Neither quantity bounds the other: a sustained stream of vector load uops keeps
`LoadPorts` (= 3) cflow return beats arriving every cycle indefinitely, and each new faulted uop
preempts the queue again. `state_vrf_write_q` has depth `LoadPorts` and "zero cross-cycle backlog"
(`MergeBuffer §2:91`), so a deferred fill never queues — it simply waits for a cycle with fewer than
`LoadPorts` arrival offers, and under saturation that cycle never comes.

The consequence is not a slow path. A starved vacuous uop never fires `create_vec_load` or
`mark_committed`, so its VLQ entry never dequeues (`VLQ §3.3`), `ld_wb_ptr` stalls behind it, RAR
registrations accumulate against `RARSize`, and `C_RAR` Nacks follow. A starved clean record in
`state_completion_q` has the same effect, because its `mark_committed` rides the same fire.

**Fix.** Reserve one of the `LoadPorts` `vrf_partial_write` grants per cycle for deferred fills and
for the oldest queued completion record, or give deferred fills a bounded age after which they
preempt an arrival offer. State the bound as a rate property ("at least one deferred fill is granted
every `N` cycles") rather than as a population property.

### H-4 — The drain path depends on an L1D Sbuffer that the same set declares out of scope, not built, and owned by two different blocks

`Block §1:106` lists the Sbuffer as out of scope, owned by "PL2 (`pymtl3/pl2_cache.py`), future work",
and adds: "**Future consequence, stated not built**: when PL2 buffers writes, 'all stores left the
LSQ' is no longer sufficient for a fence. Commit's `has_stores_to_wb` gate must also see the PL2
buffer empty." `Block §0 I10:66` states that no LSQ-internal write buffering exists and that the
drain payload carries no buffer handle. `Block §3.7` item 1 repeats the "not built" status.

Three other files already build the dependency:

- `Parent §3.4:215`: "`bc_iew_has_stores_to_wb` is the aggregate of `state_stores_to_wb > 0 ∨
  ¬sbuf_empty`. The signal `sbuf_empty` is **L1DCache §1.17's** combinational status output."
- `PSQ §3.5:279`: "**Sbuffer-absorb timing:** for cacheable stores, the response arrives at Sbuffer
  absorb (accept plus 1 FIFO transit), clearing the outstanding-beat record and **advancing
  `resp_frontier` at absorb**."
- `PSQ §3.5:275`: "**Local visibility.** An accept is local visibility. **The Sbuffer absorbs the
  beat**, or the hierarchy relays it. From that cycle, a local load can read the bytes through the
  overlay." And `PSQ §3.5:277` defines `has_stores_to_wb = (SQ not empty) OR (Sbuffer not empty)`.

So a fence-facing status output and a frontier's advance rule are both specified in terms of a
structure the set says does not exist, is future work, and is owned by PL2 in one place and by
L1DCache in another. The testbench papers over it by tying the wire high
(`TestbenchInjection §4 #9:192`: "the testbench drives L1DCache §1.17's `sbuf_empty` tied at 1"),
which means the LSQ's fence-visible status is only correct because a harness input is constant.

**Fix.** Decide whether the Sbuffer is in this set's scope. If it is not, restate `PSQ §3.5`'s
absorb timing and local-visibility rule in terms of the D-Cache accept, and reduce
`bc_iew_has_stores_to_wb` to `state_stores_to_wb > 0` with the Sbuffer term moved to `Block §3.7`
where it already sits. If it is, correct `Block §1:106`, `Block §3.7` item 1 and `Block §0 I10`, and
name one owner (L1DCache, not PL2) for `sbuf_empty`.

---

## 2. MEDIUM findings

### Consistency

**M-1 — `Block §0:28` states the drain-eligibility formula without `nc_sc_ready`.**
Block gives `allocated ∧ drain-marked ∧ (allValid ∨ has_exception ∨ sc_failed)`; `PSQ §3.5:269`
gives `… ∨ sc_failed ∨ nc_sc_ready`, where `nc_sc_ready` is an NC SC with `data_arrived` set.
An implementer following `Block §0` never drains an NC SC, and `StoreUnit §3.4 #2`'s NC arm depends
on that beat. **Fix:** `Block §0` should cite `PSQ §3.5` for the formula rather than restate it.

**M-2 — `RAR §1.1:45` says the E1 release port "has no queue and no ack"; three other files say it has a same-cycle ack.**
`Block §3.1:374-375` lists `snoop_resp` as "The same-cycle ack of `snoop_inv`"; `Parent §1.1:35`
repeats it; `TestbenchInjection §1:52` exposes `release_seen_by_dut` as "the echo of `snoop_resp`".
Separately, `RAR §1.1` states that "a dropped release is a missed marking and a producer contract
violation. **RAR cannot detect a dropped release**" — so the interface whose loss is a silent
wrong-value bug has, on RAR's own reading, no ack and no detection, and the producer must serialize
multi-line evictions that a real L1 cannot always serialize. **Fix:** state the ack once (it exists)
and state the serialization obligation as a producer-side requirement in `Block §3.2`, with the
consequence that a real L1 producer needs a release FIFO whose depth is its own spec's business.

**M-3 — The frontier folds have two owners and one missing edge.**
`PSQ §3.8:305` computes the folds itself: "The facts are computed once per entry per cycle, into a
shared ready mask. **Seven folds read the mask's bit-planes**: the six frontiers and the commit
pointer." `Parent §1.2a row 4:45` says the opposite: "The parent computes the frontiers from VSQ and
PSQ committed state." `Parent §3.4:221` adds "The operative fold definitions are PSQ §3.8's."
The folds need `VSQ`'s `{executed, barrier, barrier_processed}` — `PSQ §3.8:316`'s zero-participation
test is literally `executed ∧ ¬sta_done ∧ link list empty`, and the barrier clauses read
`barrier_processed` — but **no W-row and no `Parent §1.2a` mesh row delivers those three bits to the
PSQ.** **Fix:** name the parent as the fold owner (it already reads both structures), move `PSQ §3.8`'s
fold definitions to `Parent §3.4` as the operative text, and add a mesh row for
`VSQ {executed, barrier, barrier_processed} → parent fold`.

**M-4 — `Parent §1.2a`'s read mesh is incomplete against the `§3.4` publication table it feeds.**
`Parent §3.4:219` says the commit gate "reads the published `psq_cmt_ptr` fold **through the §1.2a
mesh**", and `§3.4:234` says StoreUnit's SC poll reads `sc_verdict_pending` "through §1.2a". Neither
has a mesh row. Nor do `psq_resv_ptr` (consumed by the IQ scheduling gate and the PSQ search),
`nc_sc_held_dests[tid]`, `mb_free_count`, or the per-entry `cflow-resident` / `raw-check-complete`
facts. Mesh row 3 is also missing entirely. **Fix:** make the mesh table and the publication table
one table with a producer and a reader per row.

**M-18 — `Block §2.2:227` calls `PSQSize/MaxFlowNum = 4` "the tier invariant"; `§2.4`'s minimal tier has ratio 1.**
Minimal is `PSQSize = 16`, `MaxFlowNum = 16`. The `ORBSize` row carries an explicit minimal-tier
override; the `PSQSize` row does not, so the "tier invariant" is false at one of the two
configurations the parity suite actually runs. **Fix:** state the ratio as a parity-and-scaled-tier
formula with the minimal override, as `ORBSize` already does.

**M-19 — `TlbHintW` has two values for one field.** `Block §2:160` defines it as "load side
`IdxW(LRQSize)`, store side `TLBTxnN`" — 7 bits and 4 bits — but `tlb_hint` is a single field on one
bundled `translate_req` / `translate_result` port carrying both classes. The shared width is never
stated. **Fix:** state `TlbHintW = max(IdxW(LRQSize), TLBTxnN)`.

### Self-containedness

**M-5 — `Block §1:11` claims "The ten external dependencies of §9 are the only exceptions."** The set
carries **73 section-level citations into 12 documents that have no twin here**: Commit (28
citations, §1.5/§1.6/§2/§3.2/§3.4/§3.6/§3.7/§3.11/§7), DTLBProbeCL (12), IQ (7, §2.1/§3.2/§3.9/§5.4/§9),
WriteBack (6), PhysRegFile (4, §2/§4.2), MMU (4, §1.2/§3.2/§7), L1DCache (3, §1.17/§3.9), PL2 (3, §3.9),
ROB (2), Scoreboard (2, §3.3), Rename (1, §3.4), ReadOperand (1, §3.1). `§9`'s ten items do not cover
Rename, Scoreboard, MMU, `L1DCache §1.17`, `IQ §5.4/§2.1/§3.2`, `Commit §1.5/§1.6/§3.2/§3.4/§3.6/§3.7/§3.11`,
or `PhysRegFile §4.2/§7` — several of which are load-bearing (`IQ §5.4`'s read-cycle NACK semantics
underpin `LoadUnit §3.8`'s multi-piece correctness invariant; `Commit §1.6/§3.7`'s squash sidebands
underpin `Block §6.6`; `Rename §3.4`'s non-allocation underpins `dest_alias_old`). Item (3),
"Dispatch deferred insertion", appears exactly once in the whole set — in the dependency list itself.
**Fix:** replace the "ten items" claim with a complete dependency table (document, section, what the
LSQ requires of it), or delete the claim.

**M-6 — `Block §0 I8:64` requires "Every sub-block spec §6 names real test files".** No twin has a §6:
every sub-block ends at §5, and `Block`'s own §6 is "End-to-end Flows". The clause also asserts
repository state ("The on-disk home is `pymtl3/o3-block-tests/LSQv2/`. The only test files on disk are
`test_w0_frozen_ports.py` and `test_wrow_census.py`") that contradicts the path used three times
elsewhere (`pymtl3/o3-block-tests/LSQv2_<Block>/`, `Block §4:558`, `Block §9:743`) and will go stale.
**Fix:** delete I8 or reduce it to "each sub-block's test obligations live in the coverage ledger".

**M-7 — `DTLBProbeCL` is a required dependency with no row in either index.** The Parent instantiates
it (`Parent:8`, "the twelve child sub-blocks … plus DTLBProbeCL"), and 12 citations depend on it,
but `Block §4`'s sub-block map has 15 rows and none is DTLBProbeCL, and `Block §9.1`'s cross-file port
index lists 15 files and omits it. `Block §5.3:606` calls it "an addendum, not an LSQv2 file" while
`REQUIREMENTS.md` lists it among the 16 spec files. **Fix:** add the row to both indexes.

**M-11 — `Block §9:745`'s assumptions register is half stale.** It lists "the six frontier samplers
(TestbenchInjection §4 #10)" as an open assumption; `TestbenchInjection §4 #10:195` provides all six
plus `sq_empty_sample` and `bc_free_sq_sample`. The second item is real and unresolved:
`L1_HIT_LAT` and `L2_HIT_LAT` are constrained only by inequalities (`LoadUnit §3.8:248`:
`L1_HIT_LAT > ISS_LAT`, `L2_HIT_LAT > L1_HIT_LAT`) with no values and no owner, yet they set the
shift-register depths that decide when `fu_early_complete` fires. **Fix:** drop item (1); give item (2)
a value and an owner.

**M-20 — VectorLSQ's `fs_idx` latch depends on an unstated Dispatch contract.** `VectorLSQ §2:85`
keeps one `fs_idx` entry per thread and is correct only because "dispatch holds an instruction at its
head until its last uop sends and `VLoadPorts = 1` serializes accepts." That requirement appears
nowhere in `Block §3.1`'s contract and is not in `§9`'s dependency list. **Fix:** state it as a
dispatch-side contract in `Block §3.1`'s `insert_load` row.

### Clarity and the project's own requirements

**M-8 — 13 coined Technical Names are used 170 times and are absent from `PROJECT_DICTIONARY.md`.**
`cflow-resident` (29 uses), `liveness gate` (24), `settled escape` (19), `visibility condition` (17),
`head grant` (14), `data-only park` (10), `link head` (10), `barrier clause` (10),
`raw-check-complete` (9), `trap grant` (8), `whole-chunk` (8), `park-reuse` (7), `bank conflict` (5).
Two of them are *declared canonical spellings* in `Block §0:32` ("Canonical spelling, set-wide: the
hyphenated prose names are `cflow-resident` and `raw-check-complete`"), which makes the omission
unambiguous. `REQUIREMENTS.md` Q1 requires every coined term to be registered once with one meaning
and one part of speech. **Fix:** register all 13; give `settled escape` and `liveness gate` their
definitions, since they are the two the correctness argument leans on hardest.

**M-9 — Four dictionary entries are used with a meaning or part of speech they do not carry.**
`census` is registered as a *verb* ("to count by construction") but `Block §2.3:246,250` and `§2.6:327`
use it as a noun for the port-count census, and `Block:64,66` use it as banned meta-commentary.
`head` is registered with exactly one meaning ("the oldest parked entry of one owner in the NSQ") but
the set uses it in at least six senses (ROB head, link head, head walk, head beat, head grant,
promotion head). `slot` is registered as the MergeBuffer per-uop entry but also names `tlb_txn` slots,
`resp[slot]` indices, `write_addr` slots and PSQ slots. `bank` is registered as the LRQ selection
partition (`lrq_idx mod LoadPorts`) but also names dcache banks throughout. **Fix:** either register
the additional senses as distinct terms or rename the over-loaded ones.

**M-10 — Four delta/history statements and one source-set reference survive in the twins.**
`Block:34` "The two spellings **no longer** name the same sample"; `Block:700` "**Under the current
form**, `elem` **no longer** enters the store trap's `vstart`"; `Parent:217` "The fold **now** carries
the check class"; `RAW:83` "**This spec no longer uses it** as its registration or release key";
`PSQ:160` "The bit has no ctrl-table row of its own **in the source form**." `REQUIREMENTS.md` bans
history, "formerly/previously" narratives, source-set references and meta-commentary. The `Parent:217`
instance is not cosmetic — it is the visible seam of the H-1 partial landing. **Fix:** delete all five
and state the current rule only.

**M-15 — `MergeBuffer`'s `mask` field is 8× wider than its content.** `MergeBuffer §2:82` stores
`mask[VLEN]` and `§1.1:53` carries `vma_mask[VLEN]` on `vec_exec_context`, but the value is the
uop's chunk slice: bit `i` is global element `chunk_idx·(VLEN/SEW) + i`, so at most `VLEN/SEW ≤
VLEN/8 = MaxFlowNum` bits are meaningful. `§2:97`'s storage total counts the full `VLEN`
("`2·VLEN + MaxFlowNum + VLENB`"). **Fix:** narrow both to `MaxFlowNum` bits.

**M-16 — `LoadUnit`'s `state_coalesce` has no capacity row, no admission term, and a bound ~5× its
achievable occupancy.** `LoadUnit §2:130` holds "Active vector uop's operands, coalesce cursor,
computed cflow set" — roughly `2·VLEN` bits of operands per uop — and states the bound as "per-thread
VLQ partition depth with no accept stall", i.e. 120 entries. Its real occupancy is bounded by
`MergeBufferSize` (16) plus the completion-queue delay, because it is freed at the MergeBuffer fire or
the kill. `Block §2.2` has no row for it. **Fix:** add a `§2.2` row sized to
`MergeBufferSize + completion-queue depth`, and make it an admission term alongside `mb_free_count`.

**M-17 — Two `VLEN`-wide fields carry no information.** `Block §3.5(b):468` declares
`create_vec_load`'s `data` as `VLEN` bits and then "On a clean vector completion, the content of
`data` is do-not-care (reserved). WriteBack performs no vector `rf_write` from this call." `old_vd[VLEN]`
rides `execute_vec_load` and is stored per MergeBuffer slot, although it is the previous architectural
destination value, which the previous physical register holds until this uop commits. **Fix:** see
H-2 and H-3 in §4.

### Hardware-implementation friendliness

**M-12 — The store TLB transaction table's 16 slots have no derivation, and the spec declines to
derive them.** `Block §2:159`: "The 16 is an accepted ceiling, not a derivation from `DTLBPorts`…
So no numeric derivation of 16 from 7 exists or is claimed." But the table's occupancy is
`storeAddrPorts + VStoreAddrPorts + 1` (4) requesters × translation latency, and a Nacked request
holds its slot for the whole walk (`StoreUnit §3.2 #3`, `PSQ §2`). 16 slots therefore supports a mean
store-side translation latency of about 4 cycles; a page walk is an order of magnitude longer. A full
table makes STA s0 hold and retry (`StoreUnit §3.1 #3`), so this is a throughput limiter with no
stated sizing basis. **Fix:** size it as `4 × T_walk` and make `T_walk` a configuration parameter, or
state the assumed walk latency the 16 was chosen for.

**M-13 — The replay search is specified as both single-searcher and multi-lane-serialized.**
`PSQ §1.1:57`: "1 search/cycle (single searcher, no arbiter, no busy flag)".
`PSQ §3.1:194`: "When multiple STA lanes trigger searches in one cycle, they serialize in pass order
so later searches see earlier frees." With three STA lanes that is up to three chained 64-candidate
combinational selections inside one pass — and `PSQ §4`'s intra-pass order already runs
`redirect_clean`, the drain engine, `mark_stale`, `write_addr`/`write_data`, the search, `set_can_wb`,
seven frontier folds and `forward_query` in the same cycle. **Fix:** make the search a one-per-cycle
resource with a per-lane request and a next-cycle grant, or bound the chain at one extra search.

**M-14 — Seven 128-entry combinational prefix folds per cycle, with the timing budget explicitly
undeclared.** `Block §0:36`: "Each frontier is a combinational prefix fold over the PSQ entry set
(PSQ §3.8). The fold recomputes in one cycle. So a frontier advances by at most `VSQSize` entries in
each cycle. **The timing and area budget of the combinational fold is a separate derivation, not stated
here.**" `PSQ §3.8:305` confirms the shape: "The walk stops at the first non-advancing entry. It
examines at most `VSQSize` entries per cycle", seven folds over one shared ready mask, recomputed
every cycle. `psq_cmt_ptr` in particular feeds Commit's commit gate combinationally across a block
boundary. This is very likely the LSQ's clock-limiting path and it has no budget. **Fix:** see H-8 in §4.

---

## 3. LOW findings

- **L-1 Numbering gaps with no in-twin tombstone.** `Block §0` has no I7 (I1–I6, I8–I20); `Parent §1.2a`
  has no row 3; `Parent §1.2b` has 60 rows and no W30; `Parent §3.7` has items 1–5, 7, 8 and no 6;
  `Block` has no §7 or §8. `REQUIREMENTS.md` puts removal tombstones in the coverage ledger, so the
  twins are conformant — but a reader cannot tell a retired number from a typo.
- **L-2** `Block §2.4`'s heading reads "Minimal parity configuration (mandatory)" while the body and
  `§2.6` call the same tier "the scaled config"; "scaled" elsewhere means the VLEN > 128 tiers.
- **L-3** `Block §2.1:184`'s `uopNum` row carries a redundant "Widening: `LMUL×2`" arm (already implied
  by `max(1, LMUL×EEW/SEW, LMUL)` at `EEW/SEW = 2`) and names `VWREDU/VWREDO`, which are reductions with
  no memory access.
- **L-4** `StoreUnit §1.2:77` says the DTLB tag's `idx = vsq_id`; `Block §2:26` says the tag's `idx` is
  "the low `SQIdxW` slot-index bits of the VSQ-id age key".
- **L-5** `Block §2.3:262` states `free_width`'s constraint as `LRQSize % free_width == 0`;
  `§2.6:311` states it as `size % free_width == 0` for all four consumers.
- **L-6** `TestbenchInjection:152,158` refers to "the test map", a program document with no short name
  in the twin set.
- **L-7** `Block §3.8:523-528` defines five `async_fault_record` types; `store_writeback` and
  `store_merge_fill` are emitted only by `PL2 §3.9`, which is out of scope and has no twin.
- **L-8** `TLBTxnN`'s 16-slot table and `DcacheWrTagW`'s `PSQSize`-sized tag pool are separate id
  spaces of the same width; the set never says whether they share storage.
- **L-9** `RAW §2:100`'s `entries[i].datavalid` is born True, is never read ("The P0 match gate does
  not read it"), and is never cleared — one dead bit per RAW entry.
- **L-10** `Block §0 I20:92` and `I10:66` carry meta-commentary about the set's own writing conventions
  ("Column-head convention, set-wide", "A strike note can still record what a banned head retires",
  "A state census over the LSQ's `state_*`").
- **L-11** `StoreSetCL §2:80`'s `state_ssid_recency` is a 64-entry total-order rank array whose update
  ("`s` moves to the highest rank and higher-ranked SSIDs shift down by 1") is a 64-wide compare/shift
  on every training and every LFST hit.

---

## 4. Improvement suggestions

### Performance

- **P-1 Scale the drain width with VLEN.** `DcacheWritePorts = 1` and the cursor handles one uop per
  thread, so a maximal uop drains in `MaxFlowNum` cycles — 16 / 32 / 64 at VLEN 128 / 256 / 512 — while
  `PSQSize` scales 64 / 128 / 256 over the same tiers. `Block §2.3:268` accepts the cost at parity, but
  the tier table scales the queue without scaling the drain, so drain time grows linearly with VLEN
  *and* occupancy grows with it. Scale `DcacheWritePorts` with `MaxFlowNum` (e.g. `MaxFlowNum/4`), or
  let the cursor issue across uops when the head uop's beats are exhausted.
- **P-2 Scale `FlowIssueRate` with VLEN.** The pacer is 1 cflow/cycle/pipeline (`Block §2.3:260`), so a
  64-cflow uop takes 64 cycles to generate at VLEN = 512. The pacer is declared "not a tuning knob
  without a new ruling"; that ruling is worth taking for the scaled tiers.
- **P-3 Split the shared vector accept budget.** `VLoadPorts = 1` is shared by vector loads *and*
  stores (`Block §2.3:257`), so an 8-uop segment instruction takes 8 cycles to dispatch while the
  scalar path accepts 4 stores/cycle. Give loads and stores separate accept budgets, or raise the
  shared one to 2.
- **P-4 Raise `free_width`.** At 4, a 120-entry LRQ squash returns its slots over 30 cycles, during
  which dispatch cannot reuse them. `120 % 8 == 0`, `120 % 12 == 0`, `24 % 8 == 0`, so 8 or 12 is legal
  under `§2.6`'s invariant.
- **P-5 Scale RAR and RAW with LRQ.** `Block §2.2:235` declares `RARSize`/`RAWSize` "unchanged" across
  VLEN tiers while `LRQSize` scales 120 → 256 → 512. At VLEN = 512 the registration tables are 9× and
  5× smaller than the cflow pool, which guarantees `C_RAW`/`C_RAR` Nack pressure and eventually drives
  `LRQ §3.9`'s breaker to squash real work. A ratio rule (`RAR = 0.8·LRQ`, `RAW = 0.5·LRQ`) costs area
  but removes a pathological path.
- **P-6 Route the cacheable D-Cache park through the LRQ.** `LoadUnit §3.5` parks a cacheable
  PA-read-not-accepted pass in `hold.park` and holds that pipeline instance, while a plain-NC
  non-accept takes `C_DM` + LRQ ready-gated retry (`LoadUnit §3.3 #3`). With three shared instances, a
  slow D-Cache can park all three and stop both new loads and re-issues. Using `C_DM` for the cacheable
  case releases the instance and reuses machinery that already exists.
- **P-7 Gate `canWB` on data arrival.** The four retire conjuncts are `executed`, cflow-resident,
  check-complete and commit (`VSQ §3.2 #1b`) — not `dataValid`. A committed store whose STD is late
  therefore stalls the whole per-thread drain queue at its head (`PSQ §3.5:263`: "A data-not-arrived
  head is a stall within its thread"), holding PSQ entries and credits behind it. Adding `dataValid`
  to the gate moves the wait earlier, where it is cheaper, or let the cursor skip a data-not-arrived
  head the way it already skips stale and Nacked nodes.
- **P-8 Reconsider the NSQ global park.** `Parent §3.6 rule 6` parks every thread's store dispatch when
  any thread's head is credit-blocked. Under a mixed workload this couples the threads' store
  throughput. A per-thread credit floor, or a bounded cross-thread borrow, would decouple them; the
  spec removed the former per-thread halving (`Block §3.1:376`), so this is a reversal worth pricing.
- **P-9 Replace `state_ssid_recency`'s rank array** with a small timestamp or a two-level tournament
  (L-11).
- **P-10 Drop RAW's stored sub-line bits.** `LQSupport §3.2:111` states "The key's `[1:0]` has no match
  consumer. Kind 1 compares `[23:2]` only." Two bits × `RAWSize` of dead state. Worth noting in the
  same place that the 22-bit XOR fold's minimum alias distance is `2^28 + 64` bytes, so the
  "structural alias" the file warns about is practically harmless — that is a strength, not a risk.

### Hardware cost

- **H-1 Narrow `mask` to `MaxFlowNum` bits** (M-15). Saves `(VLEN − VLEN/8) × MergeBufferSize`:
  1,792 bits at parity, 7,168 bits at VLEN = 512, plus `VLEN − VLEN/8` bits per uop on the
  `vec_exec_context` payload.
- **H-2 Replace `old_vd[VLEN]` with a latched old-physical-register id.** The value is the previous
  architectural destination, which the previous physical register holds until this uop commits, and a
  trap-resume re-rename latches the just-committed register. Latching `PhysVecRegW` bits at rename and
  reading the PRF at first arrival removes `VLEN` bits per MergeBuffer slot and `VLEN` bits per uop on
  `execute_vec_load`. `Block §3.5(a) #3:443` already establishes that the physical destination is
  latched at dispatch and never re-derived, so the same discipline extends to the old destination.
- **H-3 Drop `create_vec_load.data`** (M-17): `VLEN` bits of declared do-not-care on the writeback
  bundle.
- **H-4 Size `state_coalesce` to its achievable bound and give it a `§2.2` row** (M-16). At the stated
  bound (120 entries × ~`2·VLEN` bits) it is 30 Kb at VLEN = 128 and 123 Kb at VLEN = 512 — larger than
  the whole MergeBuffer, for a structure that never holds more than ~24 entries.
- **H-5 Remove RAW's dead `datavalid` bit** (L-9).
- **H-6 Collapse PSQ's per-VSQ-entry records.** `nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`,
  `addr_arrived_cnt`, `replay_freed` and `sta_done` are six records keyed by `(tid, vsq_id)` — an
  extended 9-bit age key, which means either a 512-entry table or a slot-index plus tag. One record
  with a small state encoding, indexed by the low `SQIdxW` bits with a `VSQIdW` tag, is both smaller
  and easier to reason about.
- **H-7 Give every structure a bit budget.** Only `MergeBuffer §2:99-107` carries a storage table
  (11,261 bits parity / 4,157 minimal). PSQ, LRQ, RAR, RAW, VSQ, VLQ, StoreSet, the NSQ and the pending
  table have field lists but no totals, and `state_coalesce`, `outstanding_beats`, `settle_record` and
  `tlb_txn` are described in prose only. One area model would make the tier table's scaling claims
  checkable.
- **H-8 Compute the frontier folds incrementally.** `PSQ §3.8` already registers the folds at the edge
  and the frontiers are monotone, so a fold that advances by a bounded number of entries per cycle is
  safe — it can only delay a release, never advance one early. That turns seven 128-entry priority
  encodes into seven bounded increments and takes `psq_cmt_ptr` off Commit's combinational path.
- **H-9 Reuse the held-beat mechanism for cacheable split loads.** The split-scalar-load path needs
  byte-masked partial writes into the integer PRF at up to `LoadPorts`/cycle, on top of the vector
  MergeBuffer stream (`Block §2.2:210` records it as a neighbour obligation). The page-crossing NC path
  already holds a beat in the LRQ entry (`LRQ §2:105`, `head_beat_data`). Doing the same for the
  cacheable pair removes the PRF byte-enable obligation and the `state_split_dest` /
  `state_split_done` records, at the cost of one held beat per in-flight split load.
- **H-10 Derive `TLBTxnN` from the walk latency** (M-12).

---

## 5. Items that need an author ruling

| # | Question | Why it blocks |
|---|---|---|
| R-1 | Does `psq_cmt_ptr` include the check-pending class? | H-1. If yes, `Block §0:35` and `VSQ §2:82` are wrong and must be corrected. If no, the ROB commit gate has a 3-cycle window in which a younger load commits ahead of its nuke, and `Parent §3.4:217`'s safety argument is false. |
| R-2 | Which edges clear `sta_done` for a recycled VSQ id? | H-2. The Block-only reading (admission edge only) leaves a pre-STA vacuity hole for NSQ-parked uops; the PSQ reading (admission + key free) is safe but contradicts `Block §0`. |
| R-3 | Who computes the six frontier folds and the commit pointer, and what edge delivers `VSQ {executed, barrier, barrier_processed}` to the fold? | M-3. `PSQ §3.8` and `Parent §1.2a row 4` each claim ownership, and no W-row carries the VSQ bits the fold needs. |
| R-4 | Is the L1D Sbuffer in this set's scope? | H-4. Two of `Block §3.8`'s five async-fault types, `resp_frontier`'s advance rule, local visibility and `bc_iew_has_stores_to_wb` all depend on the answer, and the owner is stated as both PL2 and L1DCache. |
| R-5 | What are `L1_HIT_LAT` and `L2_HIT_LAT`, and who owns them? | M-11. They set the early-complete shift-register depths, which decide when a speculatively woken consumer reads its operands. |
| R-6 | Does `snoop_inv` have a same-cycle ack, and what serializes a real L1 producer's multi-line evictions? | M-2. `RAR §1.1` says no ack and no loss detection; `Block`, `Parent` and `TestbenchInjection` say there is an ack. A dropped release is a silent wrong-value bug. |

---

## 6. What the set does well

These are worth preserving through any revision, because several of them are the reason the
correctness argument is as strong as it is.

- **`sta_done` as the pre-STA gate.** The two retire-gate facts are universals over a cflow set, so a
  store that has not reached STA reads vacuously true on both. Naming the hole, closing it with one
  per-VSQ-entry fact, and backing it with an I20 clear-at-admission doctrine is the right shape. The
  only defect is the clear-set disagreement (H-2).
- **The `data_ready` fifth frontier.** Keying `C_FF` on the covering store's data rather than its
  drain removes a real latency with no new mechanism — "a fifth instance of an existing pattern"
  (`Block §3.6:495`). The explicit statement that it is a wake datum and never a hold is exactly the
  kind of guard that keeps a frontier from being misused.
- **One predicate, one home, and an honest statement of its limits.** The sign-of-subtraction form is
  defined once (`Block §0:49`), the safe distance is `2^(m−1)`, and the set says plainly that the
  width alone is not the safety half — the liveness gate and the hard assert are. The explicit note
  that the `2 × depth` form fails at depth 120 (`Block §0:50`) is the kind of detail that prevents a
  real bug.
- **`visibility` and `retire_ready` are deliberately not deduplicated**, with the reason stated in
  functional terms (different consumers, different escapes) rather than as history.
- **A named consumer per frontier, with a defect check.** `Block §3.6:494`: "A gate that reads a
  frontier other than the one listed here is a defect (I17's check)." That is a machine-checkable
  invariant, and it is the kind of thing that catches M-1-class drift.
- **The NC SC post-commit verdict path is complete.** The held-dest list, `dest_release_pending`,
  `dest_release_push`, and the load-side skip-and-release companion (`Parent §3.4:235`) cover a case
  that most designs leave as a TODO.
- **`alloc_gen` + `settle_record`** closes the settle-pulse misattribution class structurally rather
  than by a tag: a replay-freed slot's re-allocation ticks its generation, so a stale pair mismatches
  by construction (`PSQ §2:158`).
- **Two-tenant PSQ data buffer.** Holding `elem_set` in the `VLEN`-bit data buffer between
  `write_addr` and `write_data`, with a stated read-before-write order and a park-reuse inversion
  rule, saves `MaxFlowNum × ElemIdxW` bits per entry at every tier.
- **The tier table is honest about what is untested**: "No tier above 128 is implemented or tested by
  this project's current suites" (`Block §2.2:237`). The same honesty should extend to the
  assumptions register (M-11).

---

## 7. Residue census (for the next revision pass)

| Token / pattern | Count in the 15 twins | Note |
|---|---|---|
| External `Document §` citations | 73 across 12 documents | M-5 |
| Coined terms absent from the dictionary | 13 terms, 170 uses | M-8 |
| Delta / history sentences | 4 | M-10 |
| Source-set references | 1 (`PSQ:160`) | M-10 |
| Meta-commentary about the set's own conventions | 3 sites | L-10 |
| Numbering gaps (I7, mesh row 3, W30, `Parent §3.7` item 6, `Block §7/§8`) | 5 | L-1 |
| Lines longer than 2,000 characters | 6 | tooling note only |
| Registered dictionary terms | 153 | `REQUIREMENTS.md` status line says 151 |
