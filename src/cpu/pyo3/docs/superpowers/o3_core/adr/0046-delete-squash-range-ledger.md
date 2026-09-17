# ADR 0046: Delete the squash-range ledger — the SRE pool becomes the ROB free-walk's range source and sole backpressure owner

- **Status:** **Implemented** (merged into canonical 2026-09-17 as an uncommitted
  staged change to `rob_cl.py` — 76 insertions / 230 deletions; independently
  verified: gate 1 byte-identical, gate 2 zero value diff over 21 runs, suites 644
  passed / 0 failed, `cl_checker --fv-strict` 162 waivers unchanged, `diff_n = 0`
  re-measured). Original: Accepted (2026-09-17, user decision).
- **Date:** 2026-09-17
- **Scope:** O3 Control — ROB squash state, free-on-complete reclaim walk, insert-side
  backpressure.
- **Supersedes:** **ADR-0045** (bounded squash-range ledger: ABSORB-SUBSUME repair,
  retire-aligned release, dispatch-side pool backpressure) — the whole structure,
  including its R1–R7 rules and its "Boundary of responsibility" ruling.
- **Modifies:** **ADR-0034** (SRE) — the SRE pool gains the ledger's Phase-3
  membership job and becomes the single owner of the insert-side dispatch stall. Its
  §3 transition rules, its §5 IQ-side predicate/sticky, and its `rob_sre_query`
  contract are unchanged.
- **Reverses:** ADR-0045 §3's ruling that the two structures are "WORKING TOGETHER,
  not duplicated" and that consolidation is "deferred as its own post-campaign arc."
  That arc is this ADR; its precondition (measured equivalence) is now satisfied.
- **Evidence:** analyzer `fv-sre-ledger-range` (copies `sa-fv-sre-ledger-range-pymtl3`;
  driver `sa_ledger_range_run.py`; artifacts `/tmp/fv-sre-ledger-range/`); plan-set
  `docs/superpowers/plans/2026-09-17-plan-set-sre-ledger-merge.md`.
- **Related:** `ROB_Block_Spec.md` §3.6.2 (Phase 3 range) + §3.6.3 (ledger rules) —
  both amended by this ADR; ADR-0044 (pool-gate precedent).

## Problem

`rob_cl.py` maintained **two per-thread structures** that both answered "which seqnums
are wrong-path of a squash epoch":

| | ADR-0034 SRE pool (`cfg_num_sres = 4`) | ADR-0045 ledger (`cfg_squash_ranges_max = 8`) |
|---|---|---|
| question | "is this **IQ entry** wrong-path → issue as NOP?" | "does this **ROB entry** still owe a dest-reg reclaim?" |
| consumer | `rob_sre_query` → IQ shadow → IQ issue check (+ §5 sticky) | the ROB free-on-complete walk's membership |
| record | `{state, oldest, youngest, boundary}` | ascending `(bound, tail]` slots |
| lifetime | epoch: alloc at `rob_insert`, drains at `committed >= youngest` | reclaim: released at retire (`tail <= committed`) |

ADR-0045 examined whether this was a duplication violation and ruled **no** — deleting
either broke a live consumer — while recording that consolidation was *feasible in one
direction* (the ledger absorbing the IQ's NOP job) and that the reverse (SRE absorbing
the ledger) was **not clean**, because the SRE's `committed >= youngest` release was
thought to fire before wrong-path entries that retire without ever issuing had been
scanned (the jalr recycle race that forced the §5 sticky).

This ADR takes the reverse direction anyway, on the strength of measurement that
refutes the blocking premise and closes the one remaining gap.

## Decision

### 1. Delete the ledger; the walk's Phase-3 membership becomes the SRE union

The free-on-complete walk's range test changes from
`∃(bound, tail] ∈ ranges : bound < sn ≤ tail` to
`∃ sid : SRE[sid].state == SQUASHING ∧ boundary < sn ≤ youngest`.

**Measured equivalence (6 ELFs × perms {1,2,3}, deterministic):** per-cycle covered-set
symmetric difference over the **full ROB-entry lifetime** is **zero** — `diff_n = 0`,
`led_only = 0`, `sre_only = 0`. The reason is an exact identity, not an
approximation: `ledger.tail == SRE.youngest` for every epoch (both are the ROB-tail
seqnum captured at squash-commit), and the ledger's release (`tail <= committed`) and
the SRE's drain (`committed >= youngest`) read the **same post-advance
`committed_seqnum` in the same `up_rob_ff` pass**, so they coincide same-cycle
(`gap_n = 0`; 191/192 epochs same-cycle, 1 benign jalr end-of-run artifact).

This **refutes** the premise ADR-0045 left open (that release-on-retire and
drain-on-commit could diverge by a cycle at the tail). They do not. The jalr recycle
race that forced the §5 sticky is an **IQ-side** phenomenon and is untouched here:
the IQ keeps its SRE predicate + sticky exactly as ADR-0034 documents (§4 below).

### 2. Rule R5 is retained verbatim, as the walk's same-cycle NEW-walk window — and is now the *only* non-SRE-derived term

The ledger's **R5** ("while `rob_squash_walk_req` is active, entries with
`seqnum > SQ` are treated as in-range directly") is **kept unchanged** at all four
sites (the Phase-3 beat selection and both `free_done` scans).

**Why it cannot be derived from SRE state, and why that was tested rather than
assumed.** The squash is *requested* on cycle N (Commit buffers it via `rob_squash`,
and O3Control fires the walk with `req=1` in the same cycle) but *committed* in
`up_rob_ff` on cycle N+1, because the SRE list is `_state_*` (mutable only in
`@update_ff`) while `rob_squash` is a callee that may only buffer. So on the NEW-walk
cycle the SRE union covers **none** of the current squash's entries
(`r5_sre_covered = 0`; `r5_missed` 251–1962/test), and without R5 the `free_done`
scan would report done on `fd_only` = 33–400 NEW-walk cycles per test — **before any
reclaim is applied** — stranding un-reclaimed dests and terminating the walk early.
The `reclaimed` bit and the retire gate do **not** cover this: they gate retirement,
not the walk's completion test.

A **speculative SRE union ("Shape B")** — applying the pending squash to the SRE list
combinationally per ADR-0034 §3, then falling through to `sn > SQ` per §8 — was
implemented and measured as the alternative. Result: it is behaviourally equivalent
on the corpus (`beats_only_A = beats_only_B = 0`, `fd_diff = 0`, `R5_only = 0`,
`sre_false = 0`), **but its pending terms are inert for the walk consumer**
(`t2_pending_SQ = 0`, `t4_fallthrough = 0`, `disp_loadbearing = 0`, `bound_bite = 0`
on all 18 runs): the DISPATCHING branch admits exactly `sn > SQ`, and its
`sn <= youngest` bound never rejects a live entry. It costs an
O(`cfg_num_sres`) scan with two `min()` chains per beat and per `free_done` entry
(~4× the per-entry compare, replicated across the walk's O(ROBSize) inner scans), and
its equivalence rides on an **undocumented** timing property (`rob_squash` lagging
`rob_insert` by exactly the walk-firing cycle). **User decision: keep R5 verbatim
(one comparator on an `SQ` the walk already holds).**

**Consequence for the spec:** R5 is no longer a footnote to a ledger rule. It is the
walk's *only* same-cycle coverage, and §3.6.3 must state plainly that the SRE
transition lags the walk request by one cycle — the load-bearing fact that neither
ADR-0034 nor ADR-0045 currently writes down.

### 3. The SRE pool becomes the sole owner of the insert-side dispatch stall

The ledger's **R6** (`rob_insert` returns `ack=False` while the range pool is full →
Rename Blocked → Dispatch stalls) is **deleted with the ledger, and its duty is not
re-implemented** — it is already owned by ADR-0034's SRE-exhaustion gate at the same
site:

```python
sre_id = work_disp_sre[tid]
if sre_id < 0:                      # no DISPATCHING SRE -> allocate an IDLE one
    ...
if sre_id < 0:                      # ALL SREs SQUASHING -> ack=False
    resp.rob_insert_ack[i] = False
    continue
```

ADR-0045's R6 was a **second `ack=False` condition on a channel ADR-0034 already
owns**. Deleting it loses no backpressure because the SRE gate is the tighter
constraint — verified per-cycle on the corpus:

- **(i) pool sizes:** `cfg_num_sres = 4` < `cfg_squash_ranges_max = 8`.
- **(ii) occupancy ordering:** `#SQUASHING SREs >= #live ledger ranges` held on
  **every cycle of every thread** in all 18 runs (`sre_lt_led_occ = 0` over ~77k
  cycles). The mechanism is structural, not incidental: ABSORB-SUBSUME collapses
  several SQUASHING SREs into ONE ledger range, so the ledger can only ever hold
  fewer ranges than the SREs that created them. Witness: `rv64ui-p-jalr` peaks
  ledger 1 / SRE 2, and the two peak at *different* cycles (91 vs 926) — the SRE pool
  stays saturated at 2 long after the ledger has collapsed to 1.
- **The decisive counter `led_block_not_sre = 0` on all 18 runs** — there is no cycle
  where the ledger gate's condition holds while the SRE gate's does not. Reaching the
  ledger gate already implies `sre_id >= 0`, so every ledger block would necessarily
  be a ledger-only block, and there are none.

**Stated honestly: both gates are DORMANT on this corpus** — `led_gate_reach = 0`,
`sre_gate_reach = 0`, `led_blocks = 0`, `sre_blocks = 0` (the real insert-site
counters never fired). So the subsumption is **provably-by-construction on the
measured corpus, not observed-exercised-and-dominated**. ADR-0045 §2 already noted
the SRE exhaustion path "never fired in ISA tests — peak SRE 2/4"; that remains true.

**Two residual couplings a reviewer must see:**
- (i) is a **config invariant, not a proof.** `4 < 8` holds for the shipped defaults;
  raising `cfg_num_sres` above `cfg_squash_ranges_max` would require re-deriving (ii).
  Either add an assertion or document the coupling at the construct.
- (ii)'s direction is corpus-observed (all ~77k cycles) with a structural mechanism;
  it is **untested for SMT > 1** (no such test in this corpus). Both gates are
  per-thread, so the comparison is apples-to-apples, but only `MaxThreads=1` is covered.

### 4. What does NOT change

- **The IQ side is untouched.** `int_iq_cl.py` / `mem_iq_cl.py` already consume the
  SRE shadow via `rob_sre_query`; their issue-time predicate and the ADR-0034 §5
  `was_squashed` sticky stay exactly as they are. The sticky's rationale (compensating
  for the SRE predicate's self-destruct at drain, and covering the IQ's own
  process-vs-retire window) is **unaffected** by removing a ROB-side structure that
  the IQ never read.
- **ADR-0034's SRE semantics** — allocation at `rob_insert`, the §3 squash transition
  rules, `oldest`/`youngest`, the drain rule, `rob_sre_query`'s `{state, boundary}`
  contract, and the `sre_id` threading — are unchanged.
- **The `reclaimed` bit and the retire gate stay.** ADR-0045 §R7 argued they carry
  free-once and close the process-vs-retire window; that is still true with an
  SRE-union membership (membership re-fires while an SRE stays SQUASHING). ADR-0002's
  `cmt_fip_full` walk stall is likewise unaffected.

### 5. Dead state removed with the ledger

`_cfg_squash_ranges_max`, `_cfg_squash_range_invalid`, `_make_range_bound`,
`_make_range_tail`, the three `_state_squash_range*` arrays (and their reset),
`_in_squash_range`, the `_range_rel_b` / `_range_rel_t` R4 scratch, the
ABSORB-SUBSUME insert block and its `FV_RANGE_CHECK` assertions, and the R4 release
block. Note this **also removes ADR-0045 §4's repurposing** of the formerly-dead
`_state_squash_ranges_tail` as the pool occupancy counter — the field is deleted
outright rather than restored, since the SRE pool's occupancy is derivable from
`_state_sre_list` itself.

**The ledger is ROB-private** — verified: no consumer of `_in_squash_range` or the
range arrays exists outside `rob_cl.py` (the SRE, by contrast, has the
`rob_sre_query`→`iq_cl.py` consumer). This is what makes the change single-file.

## Consequences

- **One structure instead of two** for the same underlying fact, with the walk's
  membership sourced from the SRE pool. `rob_cl.py` loses the ledger's bounded-array
  apparatus (~120 lines incl. rules, scratch, asserts).
- **A dormant backpressure guarantee changes hands.** R6 was the ledger pool's only
  exercised-by-design use (ADR-0045 §2 called it "its first exercised use"), yet it
  never fired; the SRE gate that now owns the duty also never fires. Net: an
  unexercised guarantee is replaced by another unexercised guarantee that was already
  present. This is recorded, not hidden.
- **The walk's `free_done` semantics become SRE-shaped.** Membership now depends on
  an SRE's `state == SQUASHING`; the drain rule (`committed >= youngest`) is
  therefore load-bearing for walk liveness in a way it was not when the ledger
  outlived the SREs. The measured same-cycle coincidence (`gap_n = 0`) is what makes
  this safe, and any future change to the drain rule must re-run that gate.
- **Spec/ADR bookkeeping:** `ROB_Block_Spec.md` §3.6.2's range definition is
  rewritten to the SRE union; §3.6.3 is superseded and revised (R1–R4, R6, R7 gone or
  restated; R5 retained and promoted to the load-bearing current-squash term);
  ADR-0045 gets a `Superseded by ADR 0046` status line.
- **Not in scope:** ADR-0034's `oldest` field (written, never read) — this ADR does
  not claim it; it remains the separate cleanup ADR-0045 §4 left open.

## Validation (the implementation must reproduce)

Per the plan-set `2026-09-17-plan-set-sre-ledger-merge.md` §2/§6 — briefly:

- **Gate 1** (exact): `rv64ui-p-add`, det + perms {1,2,3}, byte-identical commit log.
- **Gate 2** (value stream): `rv64mi-p-illegal`, `rv64si-p-dirty`, `rv64ua-p-lrsc`,
  `rv64ui-v-add` × seeds {1,2,3}, normalized
  (`grep '^core' | sed -E -e 's/ seq=[0-9]+//' -e 's/=P[0-9]+/=P/g'`) — 0 diff.
  Cycle **counts** are not an oracle on trap/vector ELFs (plan-set §1.1).
- **The analyzer's ledger-specific counters**: `diff_n = 0`, `R5_only = 0`,
  `fd_diff = 0`, and the new `led_block_not_sre = 0` (§3), over the 6-ELF corpus.
- **Suites**: ROB / Commit / Rename / IEW / SQStore / LQCore / WriteBack, and
  `cl_checker --fv-strict` at 0 errors / 0 warnings.
- **Occupancy report** over the trap-storm ELF (`rv64mi-p-illegal`, 111 squashes):
  peak SRE occupancy and any pool-full stall event.
