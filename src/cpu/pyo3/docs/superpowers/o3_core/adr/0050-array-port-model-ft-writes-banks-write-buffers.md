# ADR 0050: Front-End Array Port Model — Index Banking, Per-Bank Bypass Write Buffers, and a Predict-Time Saturation Filter

*(filename still carries the pre-ruling `ft-writes` slug; rename to
`0050-array-port-model-index-banking-write-buffers.md` at merge — not while the file is
open in an editor.)*

**Status: PROPOSED — review round 1 complete (2026-10-02), not implemented.** Its original
premise — that cPred training had to become k-writes-per-resolve to follow BPredUnit §6.5 —
is **retracted** (§1(b)); the model's one-write-per-resolve event model is the spec's own, and
ruling 2026-10-02 keeps it, taking throughput from banking instead. Refines ADR-0049 §9
("Ports and the write law"); it does not supersede it, and §9's priority list survives
unchanged in meaning — what changes is what "port" names.

**Review round 1 (2026-10-02) settled R1-R4 in §5; R4 needed a second pass, because the
first answer turned out to be equivalent to train-on-mispredict-only. One residual stays
open and is named in R2: cPred-L1's bank count.**

Date: 2026-10-01, amended 2026-10-02. Decided by: user rulings 2026-10-01 (port model +
per-member training + this document's sequencing) and 2026-10-02 (BTB indexed-banking with
per-bank install buffers and L1's window-wide fill write; `btb_num_banks` and
`cpred_num_banks` as separate knobs; and D4's **one saturation bit per member** replacing
the rejected counter-value copy).

## 1. Why now: the port story in the model is not a port story

Three as-is facts, each verified in the code, make the current write law
unimplementable as hardware and untestable as a model.

**(a) The BTB array writes an unbounded number of windows per cycle.** Each array
holds a request queue — `BTBv2CL._cfg_update_pending = 8` pending installs, and
`btb_update_req.rdy()` goes False when it is full, in which case §1.6.1 says the
request is **silently dropped** and the caller must poll. Admission then walks the
whole pending set, groups it by `(set, tag)`, and writes **one merged window write
per group** (`btb_v2_cl.py:1095-1140`). **The group is not a buffer** — there is one
physical queue per array (`_pending_installs`, 8 slots) and the grouping is a transient
partition recomputed each pass by `_group_leader()`, in pending order. And there is no
limit of one group per pass, so eight pending installs covering three windows produce
**three** window writes in one cycle. The queue depth and the port are two different
resources and only the queue is currently bounded.

**(b) RETRACTED (2026-10-02) — and it was this document's premise, so the correction is
first.** The first version of this section read: *"Training is one write per resolve; the
spec says one per member … a resolve therefore becomes a k-write event per table, k ≤ the
FT's conditional members (bounded by `FT_SIZE / minInstSize` = 16 slots)."* **That is wrong,
and the code was never violating the spec.**

The spec's own three statements all pin **one** update per cycle:

| | |
|---|---|
| §1.3 | *"Exactly one counter update per occurrence is enforced by **event disjointness** … a branch resolves once, so it trains once."* |
| §3.8 Ports | *"`IssueWidth_Branch = 1`, so one resolve per cycle: a **single pending slot, no vector**, no new backpressure surface."* |
| §7.1 | `cpred_table_ports` — *"one batch read + **one train write** per cycle."* |

and the transport enforces it end to end with asserts rather than merely omitting it:
`write_back_cl.py:877` reports **every** resolved branch ("correct included"), `iew_cl.py:216`
buffers into one slot per thread and asserts it free, `bpred_unit_v2_cl.py:3147` does the same.
So a k-member FT is trained by **k resolve events over ≥k cycles** — mechanism (a) — which
produces *exactly the same counter state* as the k-writes-in-one-cycle mechanism (b) this
document assumed was required. The two differ only in port pressure, never in what the
predictor learns, which is why the error is invisible to any retire log.

**Where the misreading came from.** §6.5's anchor row said members are "indexed at its own
`H₀ << k_i | 0^k_i`", and that expression is not an index at all: §1.6.2's rule — labelled
*"normative, one rule for every cPred implementation"* — is
`index_i = (group_i ^ fold_i ^ ghr) % N` with **one shared `ghr`**, differentiating members
by their own PC's group and 2-byte slot fold. `H₀ << k | bit` is §3.4-2's **GHR-repair**
formula, which folds older members' outcomes into the history *register*. The row borrowed a
history expression and filed it as an index expression; reading it as a write-count claim was
the second error on top of the first. §6.5's row and §7.1's port row are amended for this
(2026-10-02).

**Ruling 2026-10-02, which is what this document is now built on:** mechanism (a) is kept —
one resolve, one update — and **throughput comes from banking, not from batching**. A bank
count is what makes a `k`-member *batch read* serviceable at 1R1W-per-bank, and what would
make a second same-cycle training write conflict-free if branch resolve width ever exceeds 1.
That reframes D2 (its rule is unchanged; the demand it serves moves from the write side to
the read side), and it narrows D4/D6 from a throughput fix to a port-*accounting* fix, which
is stated where each of them lives.

**Consequence for this ADR's authority.** §1(a) — the BTB's unbounded groups per cycle —
survives intact and is the stronger of the two findings; the BTB really does take many writes
per cycle (fills, installs, repairs). What no longer stands is any part of the argument that
sized cPred banking off k writes per resolve.

**(c) The counter update is a read-modify-write whose read is currently free only
because the model keeps two images of the table.** `train_req` captures the
checkpoint's GHR image combinationally at request time
(`gshare_v2_cl._train_req_method`), and the drain pass computes
`idx = _counter_index(key, ghr)` and updates `_next_counters[idx]` — read and write
of the same cell from the *write-side* image. The predict-time batch read takes
`_state_counters`. That is what makes §7's "1R1W, read-first" satisfiable with no
arbiter in a CL model. In hardware the train's read occupies the port, so a
1R1W bank takes one training update per cycle, not one per member.

## 2. Decision

### D1 — The BTB is banked by **set index**; each bank owns its install buffer, its port and its per-set state; L1's banks additionally take a window-wide write

**Ruled 2026-10-02**, replacing this decision's earlier form ("the FT is the write
unit for L1, one group per cycle for L2"), which rested on coalescing doing work it
does not do.

**Why the merge is nearly worthless for installs.** The only multi-record producer for
one window in one array in one cycle is the `L1 ← L2` fill; §3.6's `(set, tag)`
coalescing exists to serve it. Resolve-driven installs cannot fill a group, because a
resolve emits **one** install for **one** branch (§3.5) and at `numThreads = 1` there is
at most one resolve per cycle — and the mispredict or resteer that produced that
resolve has already squashed every younger instruction, so the next resolve is on a
different path, which means a different window, not a second record of the same one.
For **BTB-L2 the merge therefore never fires** (L2 receives no fills), and for L1 it
fires only on the fill. Budgeting ports around a merge that does not happen was the
wrong abstraction.

**What replaces it:** per-bank install buffers with read bypass, and throughput from
banking rather than from merging.

| Resource | Decision |
|---|---|
| bank boundary | the **set index**: `bank = lsb(_win_index(wbase))`, `btb_num_banks = 2^n ≤ num_sets` — its own knob, separate from cPred's (D2) |
| per bank | its own write port, the per-set target pools and LRU rows that fall inside it, and its own depth-1 MRU slot — **all three landed in 2A.8b (2026-10-02)**. **The install BUFFER is per-bank in this decision and is NOT so implemented**, and the reason is a finding, not an omission: a CL `rdy()` takes no argument, so it cannot name the bank a record would land in, and a per-bank buffer can answer True from a bank with room while the callee's own bank is full, after which `_buffer_update` finds no slot and **drops the record silently** — the very failure §1(a) identifies, reintroduced by the fix. So the guard is the **any-bank reduction** (`_mru_slot_free()` for the read slot, `update_req.rdy()` for the one shared 8-deep install array), stated in the code as coarser than the per-bank truth. Making the buffer per-bank needs either that coarser guard plus an assert that the callee's own bank had room, or a port shape where the bank is an argument. **Open, and it is the remaining half of D1.**<br/>Routing installs and fills through one shared pending array to get the reservation inside a single buffer violates **R14a** (a pending variable has exactly one writer method) — measured: 20 violations against a file with zero at HEAD. Two arrays with one writer each is what landed, and the repair this ADR prescribed for it — "the §3.6 group helpers taking the array as a parameter" — is **itself infeasible**: a `range(depth)` bound that is a passed-in local is **R_FV02**, which cannot be waived, and `len(arr)` is the same error spelled differently. The shape that satisfies both rules is two walks, each bounded by its own `s._cfg_*` constant, sharing the **law** at record granularity (`_cell_off`, `_cell_need`, `_cell_agrees`, `_record_agrees`, `_write_cell(inst, …)`) rather than the iteration. That is also the honest description of the two classes: installs coalesce by coincidence of window, fills arrive already merged, and the §3.6 group of a fill is the fill. |
| port width | **one record write per bank per cycle** for installs; **L1 additionally one window-wide write per bank per cycle**, which is what makes a fill a single operation |
| read path | a `window_req` hitting a buffered-but-unwritten record **in its own bank** sees the buffered value (D3's bypass) |

**Measured 2026-10-02, and it is a finding about the traffic rather than a grade for the
model.** With the bound live and the census readable (`install_port_defer_cycles`,
`fill_port_defer_cycles`, printed per array by `tools/diag/transport_census.py` at any
`--btb-banks`), **no locally runnable workload defers anything**: zero on all six armed
`riscv-tests` ELFs and on `rv64ua-p-lrsc` dark at 1, 2, 4 and 8 banks. The bound is not dead
code — 13 pins force two same-bank groups into one cycle and read the census at 1 — but at
`numThreads = 1` nothing produces a second group in the same bank, which is this decision's own
argument about resolve installs, confirmed instead of assumed. So the BTB axis of §2's cost note
has to be swept **against a measured zero**: `num_banks > 1` currently buys no throughput on this
corpus, and the burden is on the cPred side (D2), where the traffic is a per-member train rather
than a per-resolve one. A sweep that reports a BTB winner without a non-zero defer count is
reporting noise.

**Why the bank boundary cannot be finer than a set** — three per-set structures, all in
the code today:

1. the target-slot pool is per set, `s._cfg_pool = cfg_slots + 1` = 17 entries
   (`btb_v2_cl.py:215`) with `_state_targets` sized `num_sets × pool` (`:287`), and
   `_free_slot_count()` / `_choose_victim_next()` scan the whole set's ways;
2. the replacement row is per set — `_state_lru[set_idx]`, one MRU→LRU ordering
   (`:157`, `:306`);
3. and the slot claims that make a record legal are set-local (ADR-0044's atomic pool
   gate), so a bank smaller than a set would put two banks' writes inside one pool and
   one LRU row, re-coupling exactly what banking is for.

**A fourth finding, and it is the one that would have made the design a no-op:** the
read side is already serialized **array-wide**. `window_req.rdy()` is the availability
of a single pending-MRU slot (`:422`), and that slot is one triple for the whole array
(`_pending_mru`, `_pending_mru_set`, `_pending_mru_way`, `:316-318`) — one buffered
promotion per cycle no matter how many banks exist. Banking the write path and leaving
the MRU slot shared would therefore buy no read throughput at all, and reads are what
this ADR must keep honest (the install-visibility gate below needs the read to see the
write). The MRU slot moves into the bank.

**Throughput, stated rather than implied.** `N` banks give up to `N` installs per cycle
only when they land in different banks — which, per the squashing argument above, is
the normal case for resolve installs and never the case for a fill (one window, one
set, one bank). So install throughput scales with banks; fill throughput does not need
to, and gets its window-wide L1 port instead.

**The visibility law that must be re-stated.** ADR-0049 §9 and ADR-0021 §7's
install-visibility gate say an install accepted in cycle N is visible to the lookup at
N+1. Today that falls out of the model for free: admission writes `_next_*` in the same
pass and the edge publishes it. With a per-bank buffer that no longer holds — a
buffered record is by definition not yet in the array — so the gate becomes an explicit
requirement on the bypass: *a lookup that hits its own bank's buffer sees the pending
value.* The sharper half of that was put to review and **ruled yes (R1)**: the bypass feeds
the predict read, so a predicted direction or target genuinely can depend on an **in-flight
write** — a read of a younger-than-committed value that the block spec has never stated for
the lookup path, and that §7.1 must therefore state rather than leave implicit.

### D2 — cPred is banked at both levels; the bank field is the PC's slot field

**Ruled 2026-10-02: the BTB bank count and the cPred bank count are separate
configuration parameters.** They are not derived from one another and not shared: a
BTB bank partitions *sets* (each bank owns whole sets, with their target pools, LRU
rows and MRU slots — D1), while a cPred bank partitions *one index space by the PC's
slot field* (below). Two different things are being cut, and the sweep axes are
therefore independent knobs: `btb_num_banks` and `cpred_num_banks`, at each level that
has the structure (BTB-L1/L2, cPred-L1/L2 — four knobs, or two if the levels are
deliberately tied; §5 keeps that open).

`cfg_num_banks` already exists on the shared engine (default 1, power-of-two
asserted) and is what cPred-L2 runs with today. Generalize the rule that made L2's
banking conflict-free (S21b, ADR-0049 §10) to **both** levels:

- `bank = f(PC's 2-byte slot field)`, `num_banks = 2^n`, `num_banks ≤ slots = 16`;
- the group index, the slot fold and the folded path history XOR **strictly above**
  the bank bits;
- therefore **the members of one FT land in distinct banks by construction**, and with
  `num_banks = num_slots` the whole FT is **readable** in one cycle, one read per bank.

**What the banks are for — corrected 2026-10-02, and the demand is on the read side.**
`_batch_lookup_method` (`gshare_v2_cl.py:261-277`) reads **every** member of the window in
one cycle: up to 16 counters from a table §7.1 calls 1R1W. That is the traffic banking pays
for, and it is a stronger demand than the one this section originally claimed (k *writes* per
resolve), because it is 16 accesses against 1 and because the model already performs it every
armed predict. Ruling 2026-10-02 keeps mechanism (a) — one resolve, one update — so the write
side needs one port and `IssueWidth_Branch = 1` bounds it there; the bank count is what would
make a *second* same-cycle training write conflict-free if resolve width ever exceeded 1, and
it is what makes the multi-member batch read serviceable today.

This is also the reason §10's conflict-freeness argument was called "structural, not
arbitrated": no bank ever needs an arbiter among the members of one FT, because two members
of one FT cannot *be* in the same bank — which is exactly why S21b's rule was written for the
L2 stage's *vetting read* of every member, not for its writes.

**Cost, stated — it is index entropy, not area.** Total counters do not change; the
hash's share of the index does. `above = group % (num_counters >> b)`
(`gshare_v2_cl._counter_index`) leaves the folded path history only
`log2(num_counters) − b` bits, where `b = log2(num_banks)`. At the default L1 depth
of 4096 counters, banking to 8 cuts the discriminating field from 12 bits to 9, so
one pair in eight that used to reach distinct counters now shares a counter **within**
its bank — and a shared 2-bit counter means one branch's resolves move another
branch's direction, which is the accuracy loss the model cannot predict a priori. The
landed L2 geometry shows the accounting is about bits per bank and not about size: at
the composed defaults (`NumCounters = 4096` unbanked L1, `CPredL2NumCounters = 8192`
L2 over `CPredL2NumBanks = 2` banks) L2 keeps 12 within-bank bits against L1's 12 —
banking cost L2 one bit of nothing, because its table is twice as deep. The same 8
banks applied to L1 would cost it three.

**And the FT guarantee is all-or-nothing, which is the real decision.** Because
`bank = (key >> 1) & bank_mask` is the PC's 2-byte slot field, an FT's 16 slots land
in `min(num_banks, 16)` distinct banks, so with 8 banks slots that differ by 8 share
a bank and **two members of one FT collide again** — arbitrating on the read side exactly
the case §10 said was engineered away. Full intra-FT conflict-freeness needs `num_banks =
slots = 16`, i.e. `b = 4`, which is also the point where the fold and history keep the
fewest bits, and `b > 4` would push window-address bits into the bank field and stop
being a slot partition at all. So the sweep is between "one FT readable in parallel"
and "maximum index entropy", and the middle ground is not conflict-free.

`b ≤ 4` is therefore a structural bound, not a sizing preference, and the bank-count sweep
(§3 step 4) is the only thing that can say what the entropy costs.

**Measured 2026-10-02 (§3 step 1) — and the first reading of it was wrong, so both numbers
are on the record.** The members-per-window histogram added to the BPU — `ft_k0`..`ft_k16`,
incremented at the same site as `multimember_ft` so `sum(hist) == predicted_ft` and
`sum(hist[2:]) == multimember_ft` hold by expression; pinned in `test_bpu_v8a_k_hist.py`):

| program | cycles | k=0 | k=1 | k=2 | k=3 | kmax | **k≥2 share** |
|---|---|---|---|---|---|---|---|
| ten `rv64ui/uc/ua-p-*` ELFs | full | ~98% | ~2% | 0 | 0 | **1** | **0%** |
| `memcpy.riscv` | 25000, did not halt | 61.4% | 38.6% | 0 | 0 | **1** | **0%** |
| `mt-memcpy.riscv` | 25000, did not halt | 70.3% | 29.7% | 0 | 0 | **1** | **0%** |
| `dhrystone.riscv` | 60000, did not halt | 82.0% | 17.3% | 0.44% | 0.30% | 3 | **0.73%** |
| `median.riscv` | 47656, halted exit=1 | 65.3% | 1.3% | 5.9% | 24.3% | 3 | **30.2%** |

Four of the five programs above never exceed `k = 1`, including two that are real code rather
than ISA unit tests; the fifth puts nearly a quarter of its windows at `k = 3`. `mm` and
`mt-matmul` did not report — each exceeded the instrument's wall-clock budget before its
window census could be printed, so the table is missing two entries, not showing two zeros.

**Retracted on sight:** the first version of this section concluded from dhrystone alone that
"`num_banks = 16` is sized to a demand this workload never presents". `median` — a program of
the same size, from the same suite, run to completion — presents `k≥2` in **30.2%** of its
windows, with `k=3` alone at 24.3%. That is a **41× spread**, and it is the same mistake this
ADR has already made once this week: promoting a single measurement into a design constraint.
`mm` and the `mt-*` benchmarks are running to fill the table; the point stands without them.

**What the numbers actually support.** `k` is program-dependent by more than an order of
magnitude, so:
1. **No bank count can be chosen from one program.** The sweep in D2 is the only instrument,
   and it has to be run over at least the whole `riscv-tests/benchmarks` set, reporting per
   program rather than a pooled average — a pooled figure would let `median`'s tail hide
   inside `dhrystone`'s bulk.
2. **`k=3` being a real mode, not a tail, does say something about the ceiling.** Nothing
   measured exceeded 3, and `FT_MAX_BRANCHES = 16` has never been approached by any corpus
   here, so `b = 4` is an upper bound justified by structure (the slot field), not by
   evidence. `b = 2` covers every observed `k`; the question the sweep must answer is whether
   the two-bit entropy cost is worth more than covering 100% of measured windows.
3. **The ISA tests' `kmax = 1` is a statement about the tests, not about predictors.** It is
   the quantitative form of task #38 and the reason task #40 has no composed disagreement:
   two tables cannot diverge over a window that holds one branch. Benchmarks are therefore the
   only local evidence for anything in 2A that assumes a multi-member FT.

### D3 — Every port gets a bypass write buffer; the merge composes, it does not overwrite

Each BTB **bank's** write port and each cPred bank's write port gets a small buffer —
sized by R3's per-class knobs `btb_install_buf_depth`, `btb_fill_buf_depth` and
`cpred_train_buf_depth` — that:

1. **absorbs** writes so a burst is accepted in the cycle it is produced — for the BTB that
   burst is real (a window's ≤16 records from a fill, plus installs and repairs in the same
   cycle); for cPred it is **not**, because §3.8 bounds training at one write per cycle, so
   the cPred buffer's job is queueing against the *read* side and the RMW, not absorbing an
   FT's writes. Stating which array has burst traffic is the difference between a buffer with
   a purpose and a latency source.
2. **merges write-after-write to the same cell** — and the merge *composes*: for a
   2-bit saturating counter, N buffered updates to one cell are applied in order to
   the base value, so two "taken" trains reach strong-taken rather than the second
   overwriting the first; for a BTB record, last-writer-wins per cell, which is
   already §3.6's rule;
3. **bypasses into reads**: a batch lookup or a train read that hits a buffered cell
   sees the merged pending value, not the stale committed one.

(2) is the load-bearing clause. A merge that overwrites turns two updates into one and
silently loses training signal — the same class of bug as a dropped install, except
that a counter has no recovery path (see D5).

### D4 — No counter *value* copy; one **saturation bit per member**, used as a training filter

**Ruled 2026-10-02.** Two halves, and they are not the same verdict.

**Rejected: the value copy.** Storing each member's counter *value* in the row so the
train becomes a blind write and the read port is freed. It does free the port and it is
the right instinct about where the cost is, but it fails on staleness: the snapshot is
the value at **predict** time, the resolve happens later, and any older resolve that
trained the same cell in between is silently overwritten by writing the snapshot back.
Aliasing makes "the same cell" ordinary, not exotic — and the two tables alias
differently *by construction*, which is the effect T6's both-tables ruling protects.

**Adopted: the saturation bit.** Each member carries one bit saying *"this counter was
saturated in the direction I predicted, at my predict time"* — and the bit is a filter on
the write, not a source of it:

| Clause | Rule |
|---|---|
| sample | at the predict read, per member: `sat_i = (ctr_i == 3)` if the member is predicted taken, `(ctr_i == 0)` if predicted not-taken |
| filter | at resolve, skip the train **iff** `pred_dir_i == actual_dir_i` **and** `sat_i` is set |
| exemption | **a mispredict always trains**, unconditionally, whatever the bit says |

**Measured in shadow (2026-10-02), and the size of the prize is not what the argument
assumed.** The bit is sampled, stored per member per table, and censused without
suppressing anything (`sat_skip_correct` / `sat_skip_wrong`, on the counter tables where
only a table can see the cell the bit was sampled against). Locally runnable traffic:

| workload | trains | would skip correctly | wrongly |
|---|---|---|---|
| `rv64ui-p-add` | 32 | 13 (41%) | 0 |
| `rv64ui-p-bge` | 47 | 7 (15%) | 0 |
| `rv64ua-p-lrsc` (dark) | 1029 | **1007 (97.9%)** | 0 |
| `rv64ua-p-lrsc` (armed) | 1029 L1 / 1029 L2 | 1007 L1 / 1008 L2 | 0 |

Three things worth keeping. The stable loop really is ~98% no-op writes, which is the
strict-saturation reading working as R4 predicted and not a marginal saving. The two
tables' counts **differ by one** on the armed run, which is R2's independence claim
appearing as traffic rather than as a rule. And `sat_skip_wrong == 0` everywhere is a
fact about this corpus, not evidence of safety — the aliasing arm is manufactured in
`test_bpu_v8c_sat_shadow.py` instead, because enabling D6 on a census whose negative arm
has only ever read zero would be enabling it on an instrument that cannot see the hazard.

**One consequence for D4's own wording, found by implementing it.** The filter's
predicate reduces: `filter_skip = NOT mispredict AND sat_bit`. On a correct prediction
the predicted direction IS the resolved one, so `pred_dir` carries no information the
mispredict flag does not already supply — and a target-only mispredict (direction right,
target wrong) trains anyway, which is the conservative side and the right one for a bit
that can only ever OMIT a write. This is why no direction field exists in the row or on
`train_req`; the row carries exactly the two saturation masks R2 ruled, not four.

**The first row is R4, and it was contested** (§5): the review's first answer was
`MSB-will-not-change`, which is provably the same predicate as "the prediction was
correct" and therefore collapses the filter into train-on-mispredict-only. Ruled: **strict
saturation**, as written above.

**The asymmetry is the whole argument.** A value copy can write a wrong number; this bit
can only *omit* a write. Staleness is therefore one-directional — it can never produce an
incorrect counter, only a missed strengthening step. Sharpened: the only events that clear
`sat_i` are `3 → 2` (a not-taken train on a cell saturated taken) and `0 → 1` (a taken
train on a cell saturated not-taken), and each of those is by definition a **mispredict**,
which this rule never suppresses. So a stale-set bit requires an intervening mispredict
that aliased onto this member's cell. Worked example: cell C saturates at 3; F_old predicts taken and sets its
bit; F_x (younger or older, same C by alias) mispredicts taken→NT and trains C to 2;
F_old then resolves *correctly* with `sat=1` → skips, and C sits at 2. The direction bit —
the MSB, which is what prediction reads — is unchanged. The loss is one step of
confidence, and under a stable alias pattern it can persist, which is precisely the number
shadow mode must produce (§3 step 2) before any write is ever suppressed.

**Where it lives: it rides `ft_bitmap`, field for field.** BPredUnit §2.1's `{ft_wbase,
ft_bitmap}` is written by the BB's **ending FT** at §3.1 step 6, is keyed by window slot
(`bit_i = 1` iff a record has `offset == i`), is 16 bits wide, and has
*lifetime ≡ row lifetime*. Invariant **I-A** — *"one member-bearing FT per BB"* (a BB is
its leading branch-less FTs plus exactly one ending FT) — is what makes 16 bits the whole
member set rather than one window's worth of a larger block, so a parallel
`sat_bitmap` needs no more space and no more logic to index. Invariant **I-C** is the
precedent that a per-member field in the row is *allowed* to be a predict-time snapshot
and must not be re-derived at commit; **I-B** ("every member below a branch's `ft_off`
pushed 0") is why §3.4-2's `ft_off`/`k_cnt` derivation already reaches any member from its
own PC, so the resolve reads `sat_i` at `(R.sat_bitmap >> ft_off) & 1` with no new lookup.
The one new keying discipline is the T6/T7a lesson: the batch response is indexed by
**record-list position**, the row by **slot**, so the mask must be re-keyed onto
`rec.offset` exactly as `_slot_dir_of` (`bpred_unit_v2_cl.py:1736`) does.

**Where it comes from: the read the predict path already performs.**
`GshareV2CL._batch_lookup_method` (`gshare_v2_cl.py:261-277`) loops the members and tests
`_state_counters[idx] >= 2`. That is the counter's MSB. Deciding `== 3` / `== 0` reads the
same cell — 2 bits is the cell's natural width, so this is wider decode, not a wider port,
and not a second read. It does widen `CPredBatchLookupResp` from one 16-bit mask to two
(and the same for the L2 engine's response).

**Two tables, two bits — and the filter is per table.** cPred-L1 and cPred-L2 have
different depths and therefore different saturation states for the same branch. The bit is
sampled from the table whose write it gates, so the row carries a pair
(`sat_l1_bitmap`, `sat_l2_bitmap`) and one-sided suppression is legal: skip L1's write,
keep L2's. D5 already gives this an instrument — `cpred_train_pair_skew` counts exactly
the resolves that reached one table only, and under this filter a skew caused by
`sat_l1=1, sat_l2=0` is *expected traffic*, not a bug report. That distinction has to be
written into D5's wording when the filter lands, or the census stops meaning what it says.

**Engine-independent by construction, and one boundary case ruled now rather than
discovered later.** §1.6.2 lets cPred-L1 be gshare *or* bimodal, so the filter needs a
saturation state both engines have. They do: both run 2-bit counters clamped in `[0,3]`
(`bimodal_v2_cl.py:435` and `gshare_v2_cl.py:684` are the same
`min(counter + 1, 3)` / `max(counter - 1, 0)` pair), and both decide direction with the
identical `>= 2` test. So
"strong-taken" is `3` and "strong-not-taken" is `0` for either engine, and no engine
config degrades the filter to a no-op.

**The snapshot belongs to the predict, not the finalize.** T7b's retry re-reads L2 and may
re-form the triple, but it does **not** re-sample `sat`: re-sampling at finalize would read
a table that the intervening resolves have already trained, which is the value-copy
failure reintroduced through the back door. A retried window therefore carries the bits its
predict cycle produced, exactly as I-C already requires of `ft_bitmap`.

**What it actually saves, restated after §1(b)'s retraction.** Training is one write per
cycle, so there is no write-queue backlog to relieve and the filter buys no write throughput.
What it buys is the **read port**, and that makes §7.1's own port line implementable for the
first time. §7.1 states `cpred_table_ports` as *"one batch read + one train write per cycle"*
and never counts the training write's read — but an unsuppressed counter update is a
read-modify-write, so the real demand is one batch read **plus one RMW read** on a single R
port, which the stated budget silently exceeds. A write gated by a predict-time bit needs no
read at all: it becomes a conditional blind write, and the R port carries only the batch read
the bank rule was written to serve. **D4's value is that it makes the documented port budget
true, not that it makes the machine faster.**

**And it applies with the transport dark.** Under `cfg_l2_enable=False` there is one table,
so the pair question vanishes and `sat_l1` gates the only write. The filter is a cPred
rule, not a 2A rule; it must not be gated behind the L2 flag.

Revisit the value copy only if the bank sweep in D2 shows the read port is the binding
constraint *and* shadow mode shows the filter is not paying for itself.

### D5 — Drop rules differ by array, and only one of them is safe

| Resource | Drop is | Rule |
|---|---|---|
| **BTB request queue full** | **recoverable** | §1.6.1's argument stands: an unadmitted taken conditional is predicted not-taken, mispredicts on **every** execution, and each resolve re-attempts. Queue-full costs latency, never a permanent gap. Counted as a queue drop, not a port loss. |
| **BTB port (a fill)** | **never droppable** | a record L1 lacks is invisible to L1 forever (§3.9). With D1's window-wide L1 port the fill is one operation and cannot be partially placed, so the assert stops being reachable — that is the point of D1, not a side effect of it. |
| **cPred bank port / buffer** | **not recoverable** | a counter has no re-attempt: the occurrence is gone. So the buffer must be **sized to never drop**, and its sizing term — corrected after §1(b) — is **not** "members per FT": training is one write per cycle (§3.8), so the buffer exists to hold a write whose RMW read lost §7.1's read-first arbitration to that cycle's batch read, not to absorb an FT burst. A depth of one per pending-RMW-latency is the honest number, and the drop counter stays a should-never-fire, not a statistic. `cpred_*_update_dropped` keeps that meaning. |

**A filtered write is not a dropped one, and the censuses must not share a name.** D4's
filter makes one-sidedness *normal*: a member whose L1 counter is saturated and whose L2
counter is not produces a train that reaches L2 only. `cpred_train_pair_skew` was written
to catch the forbidden case — a resource failure reaching one table and not the other — so
it has to be split, or read as `skew = dropped_leg + filtered_leg` with a separate
`filtered_leg` counter. A non-zero `dropped` stays a bug report; a non-zero `filtered` is
the mechanism working, and its ratio against total trains is the number D6 is judged on.

**Vocabulary to fix while we are here.** `l1_update_dropped` currently counts *queue*
refusals while `_l1_fill_claim` implements *port* sharing — one name across two
resources. §3.9's priority (older squash → younger resteer → **fill → update**)
arbitrates **ports**, never queues. Two names, one per resource, in §7.1.

### D6 — No-op training writes are suppressed at the source, **using D4's bit**

A training occurrence whose counter is already saturated in the resolved direction is not
issued at all. This is the cPred analogue of the BTB's S6 update-if-disagreeing rule, and
the same measured lesson applies: suppressing only the *cell write* on the BTB side left
the **admission** side effects (way marked live, LRU promotion) in place and cost
**+1874 cycles on `rv64ua-p-lrsc`** (ADR-0049 §9's S6 note). The counter analogue is
smaller — no LRU, no way state — but it must be dropped **before the bank is claimed**,
not after, or it buys nothing.

**And that is exactly why D6 needs D4 rather than duplicating it.** Deciding "already
saturated" at the resolve means reading the cell — which *is* the RMW read, which *is* the
port D6 was supposed to save. Without a predict-time bit the suppression is decided one
cycle too late to matter: the read has been taken, the bank has been selected, and all
that is skipped is the write half of an already-committed access. With D4's snapshot the
decision is made from the row, at issue time, before a bank is named — so the saving is a
port, not a cell. **Which port, after §1(b)'s correction: the R port.** Training is one write
per cycle, so no write port is ever contended; the suppressed access is the RMW's *read*, and
that is the access §7.1 never counted. D6 is therefore not a second optimization alongside
D4; it is D4's consequence, and it lands with it or not at all.

## 3. Sequencing — rewritten 2026-10-02 after §1(b)'s retraction

The original order opened with "per-member training first, because it is the traffic
generator for everything else". There is no such generator: training is one write per cycle
by spec, and the model already implements it. **The quantity everything here is sized on is
the batch read's member count `k`, and it has never been measured** — task #38 records that
`multimember_ft` has no producer, i.e. no locally-runnable ELF forms a k≥2 FT at all, so D2's
entire read-side demand exists so far only inside unit tests.

1. **Measure `k`.** The branch-dense microbench §6.5 already names as a required anchor (two
   2-byte conds inside one aligned 32B window), plus a members-per-window histogram on the
   existing ELFs. No model behavior changes; this is an instrument. It is simultaneously the
   precondition for task #40 (a composed L1/L2 disagreement, which needs k≥2 to have two
   tables to disagree) and the number that decides whether D2 is sized at all. If real code
   is k=1 nearly always, the bank sweep is measuring a phantom resource and the ADR should
   say so in its own text.
2. **D1 — LANDED 2026-10-02 as 2A.8b**, with its own correction attached. BTB index banking,
   per-bank MRU slots and write ports, and L1's window-wide fill write on a buffer of its own.
   Two of this item's three justifications need restating now that they have been measured.
   **"The BTB genuinely takes many writes per cycle" is true of the FILL and false of the
   installs**: the deferral census is zero on every locally runnable workload at every bank
   count, so per-bank install buffers — the remaining half of D1, still open — have no
   demonstrated demand, and their blocker is the `rdy()`-takes-no-argument problem rather than
   work. **The array-wide `_pending_mru` was a real read serializer**, and removing it is the
   one part of D1 that changed a mechanism rather than a capacity. The latent hard-fail this
   item also promised to remove — a fill wider than the install buffer — is gone by sizing
   rather than by assert: `btb_fill_buf_depth` counts whole windows, so the nine-member fill
   that used to raise now lands in one call.
3. **D4's bit in shadow, then D6.** Sample, store per member and census *before suppressing
   anything*: `sat_skip_correct` (bit set, cell verified still saturated by the RMW read
   shadow mode still performs) and `sat_skip_wrong` (bit set, cell in fact de-saturated — the
   aliasing case). Only when the wrong-skip count is measured on real code does D6 start
   dropping writes, and it drops them **before the bank is claimed**. Not caution for its own
   sake: the S6 BTB suppression shipped once with the wrong decision site, and the number it
   moved surfaced only on a three-repeat re-run at a fixed seed.
4. **D2 → D3 → D5**, with the sweep run against the measured `k` distribution and with
   **reads as the demand**: the bank count buys a `k`-member batch read at 1R1W-per-bank, not
   parallel writes. Paying entropy for banks the measured `k` never fills is the one way this
   sequence could make the design worse than the status quo.
5. §7.1's port rows and §3.9's priority wording amended last, once the names are settled —
   including the RMW-read accounting D4 makes honest.

None of this is 2A.6 (T7d) — T7d's scope is the write *law* sweep and the port
priority as already specified. This ADR changes what the ports *are*, so it is its own
phase. 2A.6's remaining pieces (T7b's `front` registers and retry, T7d) are unaffected
by it and are blocked on other things: T7b on a composed disagreement case (task #40)
and on the armed-`lrsc` reproducibility defect (task #42).

## 4. What this ADR does not change

- ADR-0049 §9's priority order and the L2-authoritative / `L1 ⊆ L2` laws.
- ADR-0048's one-writer training event — and per-member training is **not** an exception to
  it. A k-member FT is trained by k resolve events over ≥k cycles, one writer and one write
  per event throughout (§1(b)). What this ADR changes is the *read* side and the *banking*,
  never the event count.
- The retry/fill realignment loop (ADR-0049 §9 "divergence is realigned by the
  retry/fill loop, not by a second write path").
- TAGE's placement (phase 2B) — though D2's bank rule is precisely the rule §11 will
  need for `gindex`, so it should land before TAGE rather than with it.

## 5. Ruled on review (2026-10-02), and what each ruling costs

### R1 — The bypass feeds the predict read. **Ruled: yes, both arrays.**

A BTB `window_req` sees its own bank's buffered record, and a cPred batch lookup sees a
buffered cell. Accepted for both, so the *predicted target* and the *predicted direction*
can each depend on an in-flight write.

**What this actually buys, stated properly: it decouples visibility from buffer depth.**
ADR-0021 §7's install-visibility gate (an install accepted at N is visible at N+1) holds
today for free, because admission writes `_next_*` in the same pass and the edge publishes
it one cycle later. The moment a record can sit in a buffer for more than one cycle, that
free property disappears — and the gate is exactly what the bypass restores. So the gate
stops being a consequence of the commit edge and becomes a **functional requirement on the
bypass**: any record in the bank's buffer, at any age, is visible to a lookup in that bank.
Buffer depth is therefore free to exceed 1 only because the bypass pays for it; without the
bypass, a depth-1 buffer would be the only gate-preserving choice, and D3 would be
inexpressible.

**The cost is a spec statement, not a mechanism.** A younger-reads-older-write inside one
cycle is a law the block spec has never stated for the lookup path — §7.1's read table and
§1.6.2's batch read both describe reading *the array*. When §7.1 is amended (sequencing
step 5), the read rows must name the bypass as part of what the read is, or a future
reader will find a lookup that appears to read committed state and does not.

### R2 — Two bits per member, one per table. **Ruled.**

`sat_l1_bitmap` and `sat_l2_bitmap` both live in the row, as D4 already anticipated. This
is the independence ruling in its counter form: the two cPred levels are two tables, they
saturate separately, and no single bit may serve both.

**Residual, not answered by this ruling:** whether cPred-**L1** is banked at all, and if so
whether its bank count is derived from L2's. `cpred_num_banks` is ruled independent of the
BTB's knob; it is not yet ruled independent *between the two levels*. D4's ruling here
removes the last coupling argument that went the other way (a shared saturation state would
have wanted shared banking), so the honest position is now two sweepable knobs,
`cpred_l1_num_banks` and `cpred_l2_num_banks`, with L1's default the open question — and L1
is where the entropy is expensive (4096 counters, 12 bits, per D2). Keep it on the sweep
list.

### R3 — One buffer-depth knob per port class. **Ruled.**

Three classes, not two, because the fill's buffer entry holds a whole window while an
install's holds one record:

| Knob | Names |
|---|---|
| `btb_install_buf_depth` | per BTB bank, both levels — resolve/steer installs, one record per entry |
| `btb_fill_buf_depth` | BTB-L1 only — `L1 ← L2` fill writes, one **whole window** per entry |
| `cpred_train_buf_depth` | per cPred bank, both levels — training writes, one counter cell per entry |

An entry-width difference is a class difference, so naming the fill with the installs would
have hidden it: one knob whose value means "16 records" for one array and "1 record" for
another is not one parameter.

### R4 — `sat_i` is **strict saturation**. **Ruled, after the first answer was refuted.**

The first answer was *MSB-will-not-change*. The question as I posed it invited that by
observing "`2→3` cannot flip the direction bit either" and stopping there. Carried one step
further, it collapses:

**For a ±1-toward-the-predicted-direction step, "the MSB will not change" is exactly
equivalent to "the prediction was correct."** Proof: direction is the MSB
(`_state_counters[idx] >= 2`), so a *correct taken* prediction means the cell was 2 or 3,
and a taken train maps 2→3 and 3→3 — MSB 1 either way. A *correct not-taken* prediction
means 0 or 1, and an NT train maps 1→0 and 0→0 — MSB 0 either way. Both cases leave the MSB
alone; the only writes that would change it are the ones on a **mispredict**, which D4
already exempts unconditionally.

So the filter under this reading is: skip every correct prediction, train only on
mispredicts. That is not a refinement of D4 — it is **the squash-mode writer ADR-0048
deleted** reinstated (§3.4 step 1's struck annotation, whose rationale says the quiet part
explicitly: *"this was the ONLY reachable counter writer … and why a correct prediction
could never strengthen a counter."*) ADR-0048 moved training to §3.8's resolve precisely so
correct predictions *could* strengthen.

**And it costs the hysteresis bit's entire function while buying almost nothing.** The
second counter bit exists so that one anomaly does not flip a prediction: at 3, a
single NT resolve gives 2 and the MSB holds; at 2, the same resolve gives 1 and the
direction flips. Suppressing the 2→3 upgrade therefore parks every warm branch at 2 or 1,
where every transient mispredict flips its direction — the accuracy loss is structural, not
statistical. Meanwhile the write-count gain over strict saturation is **one write per
branch warm-up**: strict saturation (`3`/`0`) already suppresses every subsequent correct
prediction in a stable loop, which is the traffic the filter was introduced to kill. The two
readings differ by roughly one write per branch lifetime, and one of them throws away
confidence.

| Reading | Suppresses | Cost |
|---|---|---|
| **strict saturation** — `sat_i = (ctr == 3)` for taken, `(== 0)` for NT | every correct prediction on a warm branch | nothing but the one-time upgrade write, which is exactly the write that buys hysteresis |
| **MSB-will-not-change** | every correct prediction, period | reverts ADR-0048; branches never leave 1/2 |

**Ruled: strict saturation.** It is the rule D4's table states, it delivers essentially all
of the suppression, and shadow mode then measures the thing that actually matters — the
residual rate of correct-but-not-saturated trains, i.e. how much of the saving is warm-up
versus steady state. If that measurement ever shows the `2→3` writes dominating the port,
the wider reading can be revisited as the blunt instrument it is.
