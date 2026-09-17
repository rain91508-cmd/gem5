# Plan-set: merge the squash-range ledger into the SRE pool (Direction B)

- **Date:** 2026-09-17
- **Status:** Phase-1 measurement COMPLETE; one open user decision (R6 backpressure,
  §5). No implementation authorized yet.
- **Canonical base:** `866b19a417` (post `cl_checker --fv-strict`; `pymtl3/o3/` clean).
- **Analyzer:** `fv-sre-ledger-range` (copies `sa-fv-sre-ledger-range-pymtl3`; driver
  `sa_ledger_range_run.py`; artifacts `/tmp/fv-sre-ledger-range/`).
- **Authoritative inputs:** ADR-0034 (SRE), ADR-0045 (ledger), `ROB_Block_Spec.md`
  §3.6.2 + §3.6.3, and the two measurements below.

## 0. Decisions already taken (user, 2026-09-17)

1. **Same-cycle term = Shape A — keep R5 verbatim.** Shape B (speculative SRE union)
   was measured behaviorally identical on this corpus, but its pending terms are
   inert (`t2 = t4 = disp_loadbearing = bound_bite = 0` on all 18 runs) and it costs
   ~4× per-entry compare (O(`cfg_num_sres`) scan + `min()` chains vs one comparator),
   replicated across the walk's O(ROBSize) inner scans. It also introduces an
   **undocumented** dependency: its equivalence rides on `rob_squash` lagging
   `rob_insert` by exactly the cycle the walk fires. Shape A buys the same behaviour
   for one comparator and no new dependency.
2. **Measurement before plan-set** — done; results below and in §1.

## 1. What the measurements established (the empirical basis)

### 1.1 Range equality (measurement 1)

For the ROB free-on-complete walk consumer, over the **full ROB-entry lifetime**:

- **At end-of-cycle the two structures are identical**: per-cycle covered-set
  symmetric difference `diff_n = 0`, `led_only = 0`, `sre_only = 0` on 6 ELFs ×
  perms {1,2,3}. `ledger.tail == SRE.youngest` for every epoch (both are the ROB-tail
  seqnum at squash-commit), and the ledger release (`tail <= cs`, retire site) and
  the SRE drain (`cs >= youngest`, step 7.5) read the SAME post-advance
  `committed_seqnum` in the same `up_rob_ff` pass → they coincide **same-cycle**
  (`gap_n = 0`; 191/192 epochs same-cycle, 1 benign jalr end-of-run artifact).
  *This REFUTES the prior worry that the SRE drains ~1 cycle before the ledger releases.*
- **The ONE divergence is the R5 same-cycle NEW-walk window.** At the squash-request
  cycle the walk fires (`rob_squash_walk_req=1`) in the same cycle Commit buffers the
  squash, so the SRE transition commits in `up_rob_ff` **one cycle later**. The SRE
  union covers **zero** of the R5-window entries (`r5_sre_covered = 0`; `r5_missed`
  251–1962/test). A pure SRE-union predicate would report `free_done=True` early on
  `fd_only` = 33–400 NEW-walk cycles/test, **before any reclaim is applied** →
  stranded un-reclaimed dests → walk terminates prematurely → hang. **The `reclaimed`
  bit and the retire gate do NOT make this safe** (they gate retirement, not the
  walk's completion test).

### 1.2 Shape-B equivalence (measurement 2 — the swap test)

`A = (SRE-union ∨ ledger ∨ R5)` (current model) vs `B = (SRE-union ∨ ShapeB)`:
`beats_only_A = beats_only_B = 0`, `fd_A == fd_B`, `fd_diff = 0` on all 18 runs; no
`AN_FP_DIFF` ever fired. `R5_only = 0`. `sre_false = 0` (no Shape-B-only entry
outside the committed SRE union). `continue_leak = 0`.

⇒ **`(SRE-union ∨ R5) ≡ (ledger ∨ R5)`** for both the per-beat reclaim decisions and
the `free_done` scan. This is the licence for the swap in §2.

### 1.3 Consequence: the ledger is removable, the SQ term is not

The ledger can drop out because `SRE-union ∨ R5` reproduces it. What cannot drop out
is the **SQ-keyed** same-cycle term: it is the encapsulation of "a squash that is not
in state yet", and no SRE-derived formulation removes the need for it (§0.1).
**The merge therefore is: delete the ledger; the walk's membership becomes
`SRE-union ∨ (same-cycle SQ term)`; R5 stays as an explicitly-documented
current-squash predicate rather than a ledger footnote.**

## 2. Behaviour-equivalence gate (binding for the implementer)

Reuse the fv-strict protocol verbatim (`2026-09-15-plan-set-fv-strict-zero.md` §1),
including the §1.1 rule that **cycle COUNT is not an oracle on trap-heavy ELFs**:

- **Gate 1 (exact):** `rv64ui-p-add`, det + perms {1,2,3} — byte-identical commit log.
- **Gate 2 (value stream):** `rv64mi-p-illegal`, `rv64si-p-dirty`, `rv64ua-p-lrsc`,
  `rv64ui-v-add` × seeds {1,2,3}, normalized:
  `grep '^core' | sed -E -e 's/ seq=[0-9]+//' -e 's/=P[0-9]+/=P/g'` — **0 diff is
  PASS; any diff is a hard fail and a plan gap.** This batch touches the ROB's
  squash/reclaim path, so gate 2 is mandatory.
- **Plus the analyzer's own instrument** (a stronger, ledger-specific gate): the
  `SRE_LEDGER_RANGE` covered-set + `SHAPEB_fullpred` counters must report
  `diff_n = 0`, `R5_only = 0`, `fd_diff = 0` on the 6-ELF corpus. Because the swap is
  *supposed* to be behaviour-preserving, a nonzero counter here is a plan gap even if
  the commit logs happen to match.
- **Suites:** ROB 59, Commit 65, Rename 84, IEW 112 (IEW on canonical only —
  sibling-copy conftest quirk), SQStore/LQCore/WriteBack. `cl_checker --fv-strict`
  must stay at **0 errors / 0 warnings** (the deleted code currently carries waivers;
  deleting waived code is fine, but the remaining tree must not regress).

## 3. The deletion surface (ledger is ROB-private)

**Verified: no consumer of `_in_squash_range` or the ledger arrays exists outside
`rob_cl.py`.** The SRE has external consumers (`rob_sre_query` → `iq_cl.py` shadow);
the ledger has none. This is what makes the swap a single-file change.

Sites in `pymtl3/o3/rob_cl.py` (line numbers at `866b19a417` / the copy):

| # | site | action |
|---|---|---|
| 1 | `_cfg_squash_ranges_max` (235), `_cfg_squash_range_invalid` (239) | delete (drop the `cfg_squash_ranges_max=8` construct param) |
| 2 | `_make_range_bound` (351), `_make_range_tail` (360) | delete |
| 3 | `_state_squash_range_bound` / `_state_squash_range_tail` / `_state_squash_ranges_tail` (366-371) | delete + drop from reset (1794-1796) |
| 4 | `_in_squash_range` (456) | delete (replaced by an SRE-union membership helper) |
| 5 | `_range_rel_b` / `_range_rel_t` (479-480) | delete (R4 scratch) |
| 6 | ABSORB-SUBSUME insert (2090-2145) + `FV_RANGE_CHECK` asserts (2140-2147) | delete |
| 7 | R4 release at the retire site (2600-2621) | delete |
| 8 | `_in_squash_range` call sites: NEW beat (1275), NEW free_done (1367), CONT beat (1497), CONT free_done (1557) | retarget to the SRE-union helper |
| 9 | **R6 dispatch-stall gate (725-729)** | **DECISION PENDING — see §5** |

**New helper required (the swap's core):** an SRE-union membership predicate over
SQUASHING SREs — `∃ sid : state == 2 ∧ boundary < sn ≤ youngest` — as a pure,
constant-bound function callable from `@update_ff`, `@update_once` and the walk
callee alike (the `_in_squash_range` contract it replaces). This is the mechanism
ADR-0045 §3 predicted would let the ledger absorb the IQ job; here it runs in the
opposite direction and the same closure property (I5: a post-squash redirect entry
`sn > tail` can never fall inside a live range) is what makes it sound for the walk.

**R5 stays exactly as-is** at sites 1272 and 1364 (`req.rob_squash_walk_req and seqnum > SQ`),
and at the two free_done scans — unchanged text.

## 4. Coupled consequences to handle in the same batch

1. **The `was_squashed` sticky's rationale changes.** ADR-0045 records that the
   sticky compensates for the IQ-side SRE predicate's self-destruct at drain, and
   that the ledger predicate covered 83–100% of sticky-only hits. With the ledger
   gone, the IQ side keeps the SRE predicate + sticky unchanged (the IQ is NOT part
   of this swap — it already consumes the SRE shadow). Do not touch `int_iq_cl.py` /
   `mem_iq_cl.py` in this batch; the sticky stays load-bearing there exactly as
   ADR-0034 §5 documents.
2. **`_state_squash_ranges_tail`'s repurposing disappears.** ADR-0045 §4 repurposed
   this formerly-dead field as the pool occupancy counter. Deleting the ledger
   deletes the counter, and with it the R6 gate's input (§5).
3. **Doc/ADR updates required** (this batch is a design change, not a rename):
   - `ROB_Block_Spec.md` §3.6.2: the Phase-3 range is now **the SRE union**, not
     "member of the squash-range ledger"; R5's text stays but must state explicitly
     that the SRE transition lags the walk request by one cycle and that R5 is the
     **only** same-cycle coverage (the load-bearing fact nobody wrote down).
   - `ROB_Block_Spec.md` §3.6.3: superseded — revise to the SRE-union membership
     definition + the retained R5 window; record what happened to R1–R4, R6, R7.
   - **ADR-0045** gains a `Superseded by` / status update; **a new ADR** records the
     merge (Direction B), because this is hard-to-reverse + surprising (the two
     structures were ruled "working together, not duplicated" and that ruling is now
     revisited) + a real trade-off (fewer structures vs the dormant-mechanism losses).

## 5. DECIDED — the SRE pool carries the backpressure job (R6)

**User decision 2026-09-17: "let the SRE pool carry the job. delete the ledger.
create a new ADR."** So option (b) is taken: the ledger is deleted *and* its R6
dispatch-stall duty is owned by the SRE pool.

**Reading the insert path shows this is likely a no-op, not a new mechanism.** The
SRE-exhaustion gate **already exists** immediately above the ledger's R6 gate in
`_rob_insert_method`:

```python
sre_id = work_disp_sre[tid]
if sre_id < 0:                      # no DISPATCHING SRE -> allocate an IDLE one
    for sid in range(s._cfg_num_sres):
        if s._state_sre_list[tid][sid]["state"] == 0: ... break
if sre_id < 0:                      # ALL SREs SQUASHING -> ack=False  (ADR-0034)
    resp.rob_insert_ack[i] = False
    continue
if s._state_squash_ranges_tail[tid] >= s._cfg_squash_ranges_max:  # ADR-0045 R6
    resp.rob_insert_ack[i] = False
    continue
```

So ADR-0045's R6 is a **second `ack=False` condition on a channel ADR-0034 already
owns**. Deleting it loses no backpressure *if* the SRE gate is the tighter
constraint — the claim under verification:

- **(i)** `cfg_num_sres = 4` < `cfg_squash_ranges_max = 8`.
- **(ii)** per-cycle SRE occupancy ≥ ledger occupancy, because several SQUASHING SREs
  can ABSORB-SUBSUME into ONE ledger range while the SREs stay distinct. First-sweep
  data is consistent: `jalr led_occ_peak=1, sre_occ_peak=2`; add/bne/illegal 1/1;
  lrsc/v-lb 2/2.

**Verification RESULT (analyzer, 18 runs — 6 ELFs × perms {1,2,3}, ~77k cycles):**
- **`led_block_not_sre = 0` on all 18** — no cycle where the ledger gate's condition
  holds while the SRE gate's does not. Reaching the ledger gate already implies
  `sre_id >= 0`, so every ledger block would necessarily be ledger-only; there are
  none. **Deleting the ledger gate is behaviour-neutral on this corpus.**
- **Claim (ii) CONFIRMED universally:** `sre_lt_led_occ = 0` on all 18 runs
  (`#SQUASHING SREs >= #live ledger ranges` on every cycle of every thread).
  Structural witness `rv64ui-p-jalr`: ledger peak 1 / SRE peak 2, peaking at
  *different* cycles (91 vs 926) — the SRE pool stays saturated long after the ledger
  collapses. Other peaks: add/bne/illegal 1/1; lrsc/v-lb 2/2.
- **Both gates are DORMANT**: `led_gate_reach = 0`, `sre_gate_reach = 0`,
  `led_blocks = 0`, `sre_blocks = 0`. So the subsumption is
  **provably-by-construction on the measured corpus, not observed-exercised** — the
  ADR says this explicitly.
- **Residual couplings to carry into implementation:** (i) `4 < 8` is a config
  invariant — raising `cfg_num_sres` above `cfg_squash_ranges_max` would require
  re-deriving (ii), so add an assertion or document the coupling at the construct;
  (ii) is untested for **SMT > 1** (no such test; both gates are per-thread so the
  comparison is apples-to-apples, but only `MaxThreads=1` is covered).
- Inertia re-verified after the probe edits: `cl_checker` clean (13 waivers),
  env-unset commit log byte-identical to canonical, ROB+Commit+Rename 208 passed,
  canonical untouched.

## 6. Validation set (what the implementation must reproduce)

- Gate 1 + gate 2 of §2 (0 diff).
- Analyzer counters (§2): `diff_n = 0`, `R5_only = 0`, `fd_diff = 0` on
  `rv64ui-p-bne/jalr/add`, `rv64mi-p-illegal`, `rv64ua-p-lrsc`, `rv64ui-v-lb` × perms {1,2,3}.
- Suites of §2.
- **Occupancy report** (ADR-0045's own requirement): peak SRE occupancy + any
  pool-full stall events over the trap-storm ELF (`rv64mi-p-illegal`, 111 squashes)
  — and, per §5, the chosen R6 replacement's behaviour under that ELF.
- **Delete-the-asserts check:** the ledger's `FV_RANGE_CHECK` asserts go with it;
  the SRE-union helper inherits no assert obligation (I1–I4 were ledger structure
  invariants with no SRE analogue).

## 7. Merge order and scope

Single-file mechanism change (`rob_cl.py`) + spec/ADR docs. No conflicts with other
open work (the ledger is ROB-private; the FIXC/M1 item and the `sa-*` housekeeping
item in `status.md` are independent). Recommended: one implementer, one batch, then
independent verification on canonical.
