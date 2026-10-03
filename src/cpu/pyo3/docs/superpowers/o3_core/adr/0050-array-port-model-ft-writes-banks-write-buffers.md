# ADR 0050: Front-End Array Port Model — Index Banking, Per-Bank Bypass Write Buffers, and a Predict-Time Saturation Filter

*(filename still carries the pre-ruling `ft-writes` slug; rename to
`0050-array-port-model-index-banking-write-buffers.md` at merge — not while the file is
open in an editor.)*

**Status: ACCEPTED, landing decision by decision.** Its original
premise — that cPred training had to become k-writes-per-resolve to follow BPredUnit §6.5 —
is **retracted** (§1(b)); the model's one-write-per-resolve event model is the spec's own, and
ruling 2026-10-02 keeps it, taking throughput from banking instead. Refines ADR-0049 §9
("Ports and the write law"); it does not supersede it, and §9's priority list survives
unchanged in meaning — what changes is what "port" names.
Landed so far: **D1** (BTB indexed banking, one child component per bank) with #52 on
2026-10-03, and **D4 + D6** with the §2A.8d run on 2026-10-03 — the latter as amended by
**R5**, which replaced D4's per-table bit pair with one row bit before any write was ever
suppressed. **D2** (cPred banking), **D3** (bypass write buffers) and **D5**'s drop
vocabulary are still open and are the remaining items of §3.

**Review round 1 (2026-10-02) settled R1-R4 in §5; R4 needed a second pass, because the
first answer turned out to be equivalent to train-on-mispredict-only. Round 2 (2026-10-03,
§5 R5) replaced R2's bit pair and closed the latch case that enabling D6 would otherwise
have shipped. One residual stays open: cPred-L1's bank count** (named under R2, still open
under R5).

Date: 2026-10-01, amended 2026-10-02 and 2026-10-03. Decided by: user rulings 2026-10-01
(port model + per-member training + this document's sequencing), 2026-10-02 (BTB indexed
banking with per-bank install buffers and L1's window-wide fill write; `btb_num_banks` and
`cpred_num_banks` as separate knobs; and D4's **one saturation bit per member** replacing
the rejected counter-value copy) and 2026-10-03 (**R5**: one bit per member for the
provider *pair*, both terms sampled against the row's direction, and D6 enabled on it).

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
| per bank | its own write port, the per-set target pools and LRU rows that fall inside it, and its own depth-1 MRU slot — **all three landed in 2A.8b (2026-10-02)**, and in **#52 (2026-10-03)** the array became literally what this row says: one `BTBBankV2CL` child per bank, owning its own sets' state, its own install and fill buffers, its own write port and its own depth-1 MRU slot, with **no addressed port on `BTBv2CL` at all**. Why 2A.8b could not finish the job is the finding worth keeping: a CL `rdy()` takes no argument, so a port shared by banks can answer only "SOME bank has room" — which accepts a request whose own bank is full and drops its promotion or record silently, §1(a) reintroduced by the fix — or "EVERY bank has room", which is safe and buys no parallelism whatsoever. **Per-bank ports dissolve it because the requester is the only party holding the address**: `BTBv2CL.bank_of(pc)` is a pure accessor, each bank asserts on a request naming a set it does not own, and the guard that answers is the guard for the bank the address selects. Pinned evidence: with `PYMTL3_DETERMINISTIC_SCHED=1` the commit logs at `btb_num_banks` 1, 2 and 4 are byte-identical to each other **and** to HEAD's, on six ELFs — and after the sampler fix below, the streams at 1 and 4 banks are byte-identical **without** any pin on seven ELFs including `rv64uziccid-p-ziccid`, and this tree's streams are byte-identical to HEAD's, unpinned, on all seven.<br/>**A false alarm this step produced, recorded because the instrument was the bug.** The first gate read `rv64ui-p-add` retiring 242 instructions at 4 banks against 322 at 1-2, which looked like banking reaching a wrong-execution ordering — one instruction missing after each of 80 redirect boundaries, test passing anyway. It was the log, not the model: `tools/diag/commit_log.py` sampled the ROB **head** once per cycle while `commit_cl` retires up to `commitWidth = 8` per cycle (`params.py:214`, `rob_retire_count = s._cfg_commit_width`), so any change in how many instructions share a commit cycle changes the line count and nothing else. The register values refuted the alarm on the spot: at 4 banks `add a4, a1, a2` still yields 2, 0xa and -32768, which is only possible if the "skipped" `li a2, 1` ran. Fixed by emitting every entry whose seqnum falls in `(prev_cmt_sn, cmt_sn]` — the rule `tools/run_o3_trace.py:306` had already documented — and closed as #53-no-defect.<br/>**What is real, and what it does to D1's throughput claim.** At 4 banks the model is deterministically faster with the stream held fixed: `rv64ui-p-add` reads 883 FTs predicted / 1867 cycles at 1 bank against 874 / 1838 at 4, stable across repeats, and all seven locally runnable ELFs are faster at 4 banks (add 2454→1871, bge 2727→2371, bne 2483→2136, lw 1732→1500, sw 2393→2111, uzba-p-add_uw 2456→1877, uziccid 7353→7280 in the `commit_log` harness). The install and fill deferral censuses are **0 in both columns**, so "no defers measured" does not mean "the bank count is inert". And the census localises it exactly: on `rv64ui-p-add` the whole printout is identical between 1 and 4 banks except two numbers — cycles 1867→1838 and FTs predicted 883→874 — and the `k` histogram says where the nine went, `{0: 861, 1: 22}` → `{0: 852, 1: 22}`. Every **branch-bearing** window is predicted the same in both configurations; only nine EMPTY windows are fetched and discarded at one bank. So the measured benefit is neither a port waiting nor a prediction arriving sooner: it is empty-window fetch work behind a redirect that lands inside a window, and no census today has an instrument for it. That is what amends this ADR's earlier reading — and #49's — namely that a zero defer count proved the bank count buys nothing measurable at `numThreads = 1`. It did not; it proved the deferral census is not the right instrument.<br/>Routing installs and fills through one shared pending array to get the reservation inside a single buffer violates **R14a** (a pending variable has exactly one writer method) — measured: 20 violations against a file with zero at HEAD. Two arrays with one writer each is what landed, and the repair this ADR prescribed for it — "the §3.6 group helpers taking the array as a parameter" — is **itself infeasible**: a `range(depth)` bound that is a passed-in local is **R_FV02**, which cannot be waived, and `len(arr)` is the same error spelled differently. The shape that satisfies both rules is two walks, each bounded by its own `s._cfg_*` constant, sharing the **law** at record granularity (`_cell_off`, `_cell_need`, `_cell_agrees`, `_record_agrees`, `_write_cell(inst, …)`) rather than the iteration. That is also the honest description of the two classes: installs coalesce by coincidence of window, fills arrive already merged, and the §3.6 group of a fill is the fill. |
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
*(field amended by **R6** below to `slot ^ group`; everything after this line is the ruling as
first written, kept because its reasoning — entropy, the all-or-nothing guarantee, the `b ≤ 4`
bound — is unchanged and still what the sweep reads.)*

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

**LANDED 2026-10-03, part 1 (the census, not the storage): D2's demand is now measured, and it
is real.** `GshareV2CL` and `BimodalV2CL` each carry a per-bank port census on the array itself
— `port_reads` (cells asked for), `port_read_accesses` (bank-reads that demands at 1R per bank
per cycle), `port_read_collisions` (the difference), plus the write and read-write arms — and
cPred-L1 gained its bank knob (`params.CPredNumBanks`, default 1, threaded through BAC exactly
like L2's). Task #45 ("counter collision = per-port") closes with it. Nothing in the census
changes an answer: §7.1's "counted, not asserted" is kept, and the seven-ELF gate is
byte-identical at unchanged cycles.

The first sweep rows, `rv64ua-p-lrsc`'s opposite — a program with multi-member windows:

```
$ tools/diag/transport_census.py --elf riscv-tests/benchmarks/median.riscv --l2 1 \
      --max-cycles 50000 --cpred-l2-banks 1|2|4|8
banks=1  reads=25504 accesses= 9345 collisions=16159
banks=2  reads=25530 accesses=16593 collisions= 8937   bank_reads=[18198, 7332]
banks=4  reads=25530 accesses=19763 collisions= 5767   bank_reads=[14767, 7332, 3431, 0]
banks=8  reads=25530 accesses=25530 collisions=    0
banks=16 reads=25504 accesses=25504 collisions=    0   8 of 16 entries zero
```

Three things come out of it that the ruling could not see.

1. **The demand is on the vetting path, and it is large.** 25,504 cell reads over 9,345
   read-cycles is a mean of 2.7 cells per cycle against a 1R-per-bank port — the 63% collision
   rate at one bank is exactly the "batch read of k members is not one access" claim this ADR
   opened §1 with, now with a number on it. `add`/`bge` report `collisions = 0` at EVERY bank
   count, because their `kmax = 1` gives the L1 batch path one member per cycle: the ISA tests
   cannot see this demand at all, which is what §3 step 1 predicted and what makes `median`
   the instrument's non-vacuity case.
2. **The low bank bit is dead on 4-byte-aligned code.** `bank = (key >> 1) & mask` is the PC's
   2-byte slot index, and a 4-byte branch's last-2-byte key is always `≡ 2 (mod 4)` — its slot
   index is always ODD. So on `rv64ui-p-add` (no compressed instructions) the vector is
   `[0, 25]` at 2 banks, `[0, 11, 0, 14]` at 4, `[0, 2, 0, 13, 0, 9, 0, 1]` at 8: **half the
   banks receive nothing, and the effective bank count is `num_banks / 2`.** `median` uses all
   of them (`[14767, 7332, 3431, 0]` at 4) because its members are not all 4-aligned. This
   does not break S21b's conflict-freeness — two members of one 4-byte group still separate —
   but it changes the entropy trade: covering `k` four-byte branches needs `2k` nominal banks,
   so the sweep must read `bank_reads`, not just the count, and `b ≤ 4` is structural while
   `b = 4` is only *effectively* 3 for RVC-free code.
3. **The entropy cost is already visible in the same rows.** `reads` moves 25504 → 25530 and
   `writes` 1166 → 1080 → 1153 → 1184 across the four rows. Nothing else was changed: banking
   takes index bits away from the hash, so a different pair of branches shares a counter, so a
   different direction is predicted, so a different set of branches resolves. That is the
   accuracy side of the trade arriving on the same screen as the collision count, and it is
   why D2 cannot be decided by the collision column alone.

**R6 — the bank field is `slot ^ group`, ruling the same day it was changed twice.** The
finding above that "`b` nominal banks are `b/2` effective" is correct and the dead banks are
real; the fix drawn from it — take the field from the 4-byte group index alone — was ruled,
implemented, and reversed on measurement inside one session, and the record of why belongs here.

The group field was reasoned, not measured, and the reasoning had an untested premise: that
two 2-byte branches of one group co-existing in a window is rare enough to trade away. On the
one local program with multi-member windows it is not rare. `median` is compressed-code dense,
and its vetting collisions at the shipped 2-bank default went **up by 45%** under the group
field, which is the metric the change existed to improve:

| field | `median` @2 banks | `median` @4 | dead banks on pure-4B `add` @2 |
|---|---|---|---|
| `(key >> 1) & m` — §10/S21b as first written | 8937 | 5767 | `[0, 25]` — half unreachable |
| `(key >> 2) & m` — ruled, reversed | **12977** | 3678 | `[11, 14]` |
| `(key >> 1) ^ (key >> 2)` — **R6, implemented** | 8942 | **3180** | `[14, 11]` |

The three rows are not one sweep: the slot row is the pre-change tree, the group row its copy, and the
R6 row the shipped tree — which is why the R6 column reads `3180` where the scratch tree for
the same rule printed `3131`. Cross-tree cycle and collision figures drift by a fraction of a
percent on this harness (unkeyed `@update_ff` order, #42), so the comparison is only safe in
the direction it is used: 12977 against 8942/3180, not 3131 against 3180.

Both candidate fields spend their one bit on one kind of member: the slot field on
compressed pairs, the group field on four-byte spreads. XORing them is Grey code, and it makes
that same bit answer to both — a 4-byte member's slot bit is fixed by its size so it inherits
the group's alternation, and a co-located pair shares a group so it keeps the slot's
distinction. It is best at 4 banks (3180 against 5767/3678), ties the slot field at 2, and
leaves no port idle on either program, so no bet on code density is required. Still a pure PC function, so
§10's "engineered away, not arbitrated" survives intact.

What R6 does not remove: Grey-code truncation is a bijection over `2^b` *consecutive* slots,
not over arbitrary sets, so a window straddling a group boundary can double-book a bank — the
8-members-over-4-banks case is 8 reads, 4 accesses, 4 collisions, pinned as
`test_the_bank_field_wraps_without_idling_a_bank`.

**Process note, since this ADR has now made the same mistake twice in two days.** §1(b) was
retracted because a premise about write traffic had never been measured; R6 reverses a ruling
about bank traffic for the same reason. What differs is only that the instrument existed this
time, so the correction cost one session rather than one phase. The lesson the ADR should carry
is not "prefer the group field" or "prefer the slot field" — it is that a field choice whose
two candidates differ by which *code density* they favor cannot be settled by reasoning about
which case is rarer, and the census that decides it is four numbers on one program.

**Still open in D2, and what part 1 deliberately did not do.** The storage is still one flat
array and the *guard* is still array-wide: what landed is accounting, not per-bank ports.
Turning a collision into a stall needs the requester to be refused by one bank while its
sibling is served, which is #52's `rdy()`-takes-no-argument problem arriving here — a bank
becomes a child component or the refusal cannot be per-bank. That belongs with D3, because a
deferred read is only safe once the bypass can feed the next cycle's lookup from the buffer
(R1). The L1 bank count stays unruled; `CPredNumBanks = 1` is the default the sweep starts
from, not a verdict.

**Engine note, found by the census rather than by reading.** `BimodalV2CL._batch_lookup`
answered `taken_mask` and `sat_mask` with two loops over the same keys, re-reading every cell
— the second access D4's own comment forbids, in the engine whose comment said it was avoided.
Collapsed to one pass (behavior-identical: both masks derive from values already in hand), so
the two engines now report the same traffic for the same window. The composed gate runs gshare
at both levels, so this fix is carried by the both-engine block pins in
`test_cpred_v2_bank_ports.py`, not by the ELF streams.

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

**Two tables, ONE bit — superseded by R5 (2026-10-03), below.** This section originally
ruled a pair (`sat_l1_bitmap`, `sat_l2_bitmap`) with one-sided suppression legal, on the
independence argument that a member warm in L1 is not warm in L2. That argument is sound
about the *cells* and wrong about the *decision*: D6 withholds the writes of both tables
or neither, so what the row needs is a statement about the training event. The pair is
replaced by one bit per member, formed as the **conjunction** of the two tables'
saturation, both terms tested against **one** direction. See R5 for the reasoning and for
the case that made the per-table reading unsafe.

The keying discipline survives unchanged and is the part that was learned rather than
assumed: the batch response is indexed by **record-list position**, the row by **slot**, so
each term must be re-keyed onto `rec.offset` exactly as `_slot_dir_of`
(`bpred_unit_v2_cl.py:1736`) does.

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

**LANDED 2026-10-03 (§2A.8d), as amended by R5.** The decision site is
`BPredUnitV2CL._train_both_tables`, called from `_do_resolve` with the row's `sat_bitmap`
bit for the member; a filtered event increments `cpred_train_filtered` — ONE count, because
the bit is one — and neither table is addressed. The `CPredTrainReqV2.filter_skip` field
2A.8c carried is deleted, and with it the table-side grading census that needed it: a field
that only exists so the table can see the bit is a field that proves the table was already
read.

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
2. **D1 — LANDED 2026-10-02 as 2A.8b, CLOSED 2026-10-03 as #52**, with corrections
   attached at both steps. BTB index banking, per-bank MRU slots and write ports, and
   L1's window-wide fill write on a buffer of its own; then, in #52, one child component
   per bank, which is what made the *ports* per-bank and retired the array-wide
   `window_req`/`update_req`/`fill_req` that could only ever guard on another bank's
   availability. Two of this item's three justifications need restating now that they
   have been measured.
   **"The BTB genuinely takes many writes per cycle" is true of the FILL and false of the
   installs**: the deferral census is zero on every locally runnable workload at every bank
   count, so per-bank install buffers were built for no demonstrated demand — and what
   finally justified the split was not throughput but **honesty of the guard**: the blocker
   was the `rdy()`-takes-no-argument problem, and per-bank ports are the shape that dissolves
   it without inventing an argument for `rdy()`. **The array-wide `_pending_mru` was a real read serializer**, and removing it is the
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

### R2 — Two bits per member, one per table. **Superseded by R5 (2026-10-03); its independence argument stands for the CELLS and fails for the DECISION.**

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

**Implemented as ruled as of #52 (2026-10-03):** both BTB knobs now name a *bank's*
buffer, because a bank is now a component and not an index inside one array — the depth
is a constructor fact of `BTBBankV2CL` rather than a slice length of a shared array. That
is what makes "per BTB bank" in the table above checkable rather than aspirational.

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

### R5 — ONE row bit for the provider pair, sampled against **one** direction. **Ruled 2026-10-03, superseding R2's pair.**

Ruled while enabling D6 (plan §2A.8d), from a case that surfaced as a test precondition
failure rather than as a census. The row now carries `sat_bitmap` — one bit per window
member — set iff **both** provider tables hold a cell already saturated in the direction
the row takes.

**Why one bit and not two: the consumer is one decision.** D6 withholds the writes of both
tables or neither (the resolve trains both — T6's ruling — from one event), so a per-table
bit answers a question nobody asks. Two bits also cost a row vector, a `train_req` field
each, and a second filtered census whose only content would be "the two tables warmed up at
different times".

**Why both terms must share a direction: the pair form latches.** Each table's own
direction is the reading R2's wording implies, and it is unsafe for the second table.
The bit means "saturated in the direction **I** predicted"; the resolve consumes it as
"saturated in the direction **the run** went", and the bridge between those sentences is
`not mispredict` — a property of the row's *provisional* (cPred-L1) prediction, because
that is the prediction the machine steered by. For L1 the two sentences are the same fact.
For L2 they are not, and S15 exists precisely to make L2's answer free to differ. So take
L1 saturated-taken (cell 3) and L2 saturated-not-taken (cell 0) with the branch resolving
taken, which is a *correct* prediction and therefore not exempt:

| form | L1 term | L2 term | AND | what the resolve does |
|---|---|---|---|---|
| per-table direction | 1 (3 saturated taken) | 1 (0 saturated NT) | **1** | withholds both writes |
| row direction (R5) | 1 | 0 (0 is not saturated taken) | **0** | writes both |

Withholding there is not D4's one lost step. Only a write can move that cell, and the thing
that keeps it from being written is a bit set by its own value — so it stays at 0, the bit
stays set, and every later occurrence is withheld too. A latch, not a lag. And the model
would hold both facts at once: `_vet_l2_members` increments `member_disagreements` on
exactly this member in exactly this cycle. After T7b the cost stops being
instrument-integrity: the disagreeing L2 triple becomes a standing retry source for a
branch that predicts correctly forever.

The conjunction is therefore formed at §3.9 finalize from two terms computed against
`slot_dir` — `wrow["sat_bitmap"] = l1_sat_dir & l2_sat_dir` — and an AND of per-table-
direction bits would be 1 exactly when the two tables saturate in *opposite* directions,
which is the latch case again. That is the one place where merging the two bits without
fixing the direction source would look like a simplification and be a defect.

**What it costs, measured.** One event per warm-up where a single table was already at its
target: 2A.8c's shadow reported the two tables' filtered legs as **1007 L1 / 1008 L2** on
`rv64ua-p-lrsc`, so the conjunction filters 1007 events and spends one extra write —
against the 1007 it still saves. `tools/diag/transport_census.py` on the current tree:

```
$ tools/diag/transport_census.py rv64ua-p-lrsc
  cpred.train_filtered = 1007  (events; writes: l1=23 l2=0)
$ tools/diag/transport_census.py rv64ua-p-lrsc --l2 1
  cpred.train_filtered = 1007  (events; writes: l1=23 l2=23)
$ tools/diag/transport_census.py rv64ui-p-add --l2 1
  cpred.train_filtered = 13  (events; writes: l1=20 l2=20)
```

1007 of 1030 training events on the loop workload, **identical dark and armed**, and the
architectural commit streams of `rv64ui-p-{add,bge,bne,lw,sw}`, `rv64uzba-p-add_uw` and
`rv64uziccid-p-ziccid` are byte-identical to pristine HEAD at identical cycle counts —
which is the point of a filter whose every omission is provably a no-op.

**Two residuals this ruling does not close.**
1. A member cPred-L2 holds that L1's `bmap` does not contributes **no term** — there is no
   provisional direction to test it against, and D6's rule under doubt is to write. This is
   also why the `_vet_l2_members` early-out on `l2w.count == 0` (a window the L2 array does
   not hold) is safe: it clears every term, so it suppresses nothing.
2. After T7b the direction source must be the row's **effective** direction, not L1's. The
   sentence "sampled against the direction the row takes" survives that; the identifier
   `l1_taken` does not. When a retry re-forms a window, the row that resolves is the retried
   row and its bits are re-sampled, so no additional forwarding is needed.

### R7 — The flush port stays a broadcast; it is NOT componentized. **Ruled 2026-10-04 (#54).**

#52 made every other BTB port per-bank because a CL `rdy()` takes no argument, so an
array-wide guard can only ever say ANY (accept, possibly lose the access) or AND (refuse
because a sibling is busy). `flush_req` was left array-wide with the AND, and #54 asked
whether that is the same defect in slower clothing. It is not, and the reason is worth
writing down because the two cases look alike:

- **The guard is exact here.** A bank's flush latch is set by the broadcast and cleared by
  the same cycle's `up_process`, so `flush_req.rdy()` can be False only because a flush is
  already buffered in that bank *this* cycle. With the one caller the array has, the AND
  therefore refuses the whole broadcast rather than admitting a partial one — no per-bank
  retry is needed to make the broadcast all-or-none.
- **Per-bank flush callers would be a regression, not a refinement.** A flush carries no
  address (§1.6.1 says so explicitly, and it is the only reason the port is not routed
  while its three siblings are). Handing a caller an array of flush ports lets it
  invalidate a strict SUBSET of banks — the one state the carve-out exists to make
  unrepresentable, and one the `L1 ⊆ L2` invariant has no way to describe.
- **Deleting it as dead was rejected too**, and the reason is not sentiment. The port is
  named in §1.6.1, given a semantic in §3.6 ("`flush` = clear all ways"), carried by a
  §4.6 scheduling edge and listed "kept" in §7.1; removal means rewriting four places to
  delete a surface whose only defect is that no event has been connected to it. Checked in
  history: it has **no caller in v1 either** (`git show 99fa4646bf^:.../bpred_unit_cl.py`
  has none), so this is not a v2 regression that deletion would be tidying up.

**The gap this leaves, filed rather than hidden.** The self-modifying-code path exists and
stops one stage short: `fetch_cl.py` issues an I-Cache invalidate on a committed store /
`fence.i`, and the BTB keeps entries for bytes that are no longer there. It is not a
correctness hole — a stale target is caught by the mispredict it causes, which is what makes
the absence tolerable and also what makes it invisible to every suite we run. It is an
accuracy gap, and it is the driver this port is waiting for. Filed as #55.
