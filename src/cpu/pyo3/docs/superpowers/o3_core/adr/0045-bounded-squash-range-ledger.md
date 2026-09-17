# ADR 0045: Bounded squash-range ledger — ABSORB-SUBSUME repair, retire-aligned release, dispatch-side pool backpressure (SRE boundary of responsibility)

- **Status:** **Superseded by ADR 0046** (2026-09-17) — the ledger is deleted; the SRE
  pool becomes the ROB free-walk's range source and sole owner of the insert-side
  dispatch stall. The measured equivalence that licensed the deletion (and that
  refuted this ADR's §3 "not clean" premise about drain-vs-release timing) is in
  ADR-0046 §1–§3 and plan-set `2026-09-17-plan-set-sre-ledger-merge.md`. Retained
  below as historical context: the ABSORB-SUBSUME repair (§1) was correct and its
  equivalence proof stands; §3's "Boundary of responsibility" ruling is what
  ADR-0046 reverses. Original: Accepted (2026-09-16, user decisions during the
  fv-strict campaign)
- **Supersedes:** revision **6i**'s implementation of the squash range list
  (`docs/superpowers/plans/2026-08-27-plan-set-vv-lrsc-ziccid.md`, 2026-08-30,
  USER-AUTHORIZED FINAL: "NEW-ABOVE / SUBSUMES, monotonic non-overlapping,
  every squashed entry belongs to exactly ONE range") — the *text* of 6i stands,
  its *insertion implementation* is repaired here (bounds-only scan → tail-aware
  ABSORB-SUBSUME), and the cardinality/release rules 6i left unspecified are
  added. 6i's promised `ROB_Block_Spec` amendment was never applied; applied now
  as **§3.6.2 correction + new §3.6.3**.
- **Closes spec gaps:** (a) `ROB_Block_Spec.md` §3.5/§3.6.2 were silent on range
  **cardinality** and **drain**, and §3.6.2's "Range: `seqNum > SQ`" contradicted
  6i's `(bound, tail]` model (the 6g-identified spec/review-resolution
  contradiction); (b) **no documented boundary of responsibility** between the
  6i range list and ADR-0034's SRE pool — the direct cause of a re-litigation
  during this campaign (see §"Boundary of responsibility").
- **Extends:** ADR-0034 (SRE: reuses its `rob_insert` ack=False exhaustion channel,
  now for the *range* pool; documents why SRE itself is NOT deleted),
  ADR-0002 (`cmt_fip_full` walk stall — release must not fire inside the
  FIP-stalled branch), ADR-0033 (`reclaimed`/free-once), ADR-0044 (pool-gate
  precedent; this ADR *deliberately does not* gate the squash path — see R3/R6).
- **Related:** plan-set `2026-09-15-plan-set-fv-strict-zero.md` (item `fv-rob`:
  this ledger's fixed-array shape is also what clears `rob_cl.py`'s R23/R24/
  R_FV04/R_FV12/R17/R_VAR cluster); audits `fv-sre-dup-audit`,
  `fv-range-repair`, `fv-sre-replace-feas` (copies `sa-fv-*-pymtl3`, 2026-09-16).

## Context

`_state_squash_ranges[tid]` (rob_cl.py:298) is the free-on-complete walk's
reclaim ledger: a per-thread Python list of `(lower_bound, tail]` seqnum windows,
grown at every squash (NEW-ABOVE append / SUBSUMES slice-collapse), cleared only
at reset. Three properties made it an fv-strict blocker and a reliability risk:
it is **unbounded** (measured 109–334 live records after 5000–50000 cycles;
~16-24 per 1000 cycles, monotone), it is **never drained**, and 6i's
non-overlapping invariant was **violated in the model**.

The violation was reproduced exactly (analyzer `fv-range-repair`, env-gated
trace of all 111 inserts on `rv64mi-p-illegal`):

```
[RTRACE] tid=0 cnum=2819 bound=2819 tail=2824 sub_i=None
  pre=[... (2818, 2824)]  post=[... (2818, 2824), (2819, 2824)]  flag=OVERLAP
```

Cause: the find-first scan compares **bounds only** (`_rb >= _bound`), so a new
bound strictly inside the topmost range (`_rb < _bound <= _rt`) matches nothing
and falls through to NEW-ABOVE, appending a nested range. Two trap-path squashes
one cycle apart hit exactly this. Behavior was saved only incidentally:
membership is an OR across ranges and the per-entry `reclaimed` bit carries
free-once — i.e. the invariant 6i *names* was decorative. User ruling:
*"this violates the SUBSUMES rule … this should be repaired."*

## Decision

### 1. ABSORB-SUBSUME insertion (the repair) — spec §3.6.3 R1

Select on **tail-absorbability** (`k := first slot with tail >= b`), not
bounds; collapse from `k` with `bound := min(b, bound_k)` and
`tail := max(t, all tails >= k)`; NEW-ABOVE only when `b` exceeds every tail.
Post-conditions (I1–I5 of §3.6.3) restore 6i's "non-overlapping / exactly one
range" text as a *locally checkable* invariant. The `tail`-`max` clause also
kills a second latent defect at the same site (SUBSUMES could shrink a covered
window — proven unreachable via the committed-youngest snapshot + in-order
retirement, measured 0/620 inserts, but made structurally impossible for one
comparator).

**Equivalence was measured, not argued:** a shadow replay compared OLD-rule vs
NEW-rule covered sets after all 620 inserts across 5 ELFs — **union diff 0/620**;
commit logs byte-identical on `rv64ui-p-add`/`rv64ua-p-lrsc`, value streams
identical on `illegal`/`dirty`/`v-add` (plan-set §1.1 normalizer); ROB 59 /
Commit 65 / Rename 84 unchanged.

### 2. Bounded pool `cfg_squash_ranges_max = 8`, release aligned with retirement, stall at DISPATCH (user decisions 2026-09-16)

- **Pool = 8 records/thread** (not `ROBSize`): ≥ `InsertWidth` so a quiet
  pipeline never stalls on it; measured live peak ≤ 2 under the release rule;
  cost is 8 × (2 × seqnum-width) bits + one O(8) membership scan (the walk's
  inner scan is already O(ROBSize) in `free_done`).
- **Release (R4):** `tail <= _state_committed_seqnum[tid]`, evaluated at the
  retire site right after the `committed_seqnum` update, skipping same-cycle
  ranges. This is "release when the last ROB entry is released" made exact:
  in-order retirement cannot pass an in-range entry that is still awaiting
  reclaim (the `reclaimed` retire gate `rob_cl.py:696-706` blocks it), so a
  retired tail certifies every covered entry already reclaimed. **Bound proof
  restored:** disjoint+ascending + release ⇒ each live range owns a distinct
  live uncommitted tail entry ⇒ live count ≤ uncommitted entries; 8 is 4× the
  measured peak.
- **Dispatch-side stall (R6):** pool full ⇒ `rob_insert` ack=False (Rename
  Blocked ⇒ Dispatch stalls), reusing ADR-0034's SRE-exhaustion channel — which
  has never fired for SREs (peak 2/4, 0 stalls across ISA tests); this ledger's
  first exercised use. **The squash path is never gated** (R3): with the pool
  full, a new range MERGES into the topmost, so squashes always land correctly
  and the pool drains via R4. (User: *"no need to stall on the squash side"*.)
- Rationale for not reusing SRE's release instead: SRE releases at
  `committed >= youngest` for the NOP job; this ledger's release rides the same
  `committed_seqnum` signal but against `tail` — deliberately identical shape,
  different owner.

### 3. Boundary of responsibility vs ADR-0034 SRE (closes the gap that caused the re-litigation)

Audit `fv-sre-dup-audit` verdict: **WORKING TOGETHER, not duplicated** — they
encode the same underlying fact ("seqnum X is wrong-path of epoch E") twice, with
different keys and different lifetimes, read by disjoint consumers:

| | ADR-0034 SRE (pool 4) | This ledger (pool 8) |
|---|---|---|
| question | "is this **IQ entry** wrong-path → NOP at issue?" | "does this **ROB entry** still owe a dest-reg reclaim?" |
| consumer | `rob_sre_query` → IQ shadow → `int/mem_iq` issue check (live: 175/175 NOP decisions on `bne` matched) | free-on-complete walk membership (`:1055`/`:1290`) + `free_done` |
| lifetime | epoch: alloc at insert, drains at `committed >= youngest` (recycles the slot) | reclaim: released by R4 (this ADR adds what 6i lacked) |
| identity | per-entry `sre_id` (2-bit, threaded ROB→rename→dispatch) | none — seqnum membership suffices (I5 closure) |

Deleting either today breaks a live consumer, so this ADR does NOT consolidate.
But `fv-sre-replace-feas` proved consolidation is *feasible in one direction
only*: the ledger CAN absorb the IQ's NOP job (I5's closure property makes
`sre_id` unnecessary for the predicate — measured 175/175 and 97/97 range-hits,
0 false-negatives), while the SRE pool CANNOT cleanly absorb the ledger (its
`committed >= youngest` release fires before wrong-path entries that retire
without ever issuing have been scanned — the jalr recycle-race that forced the
`was_squashed` sticky). **Consolidation (Direction A: one ledger, SRE deleted)
is deferred as its own post-campaign arc** (user decision: land repair+pool
first), to be re-proposed with the open item below resolved.

**MEASURED 2026-09-16 (analyzer `fv-sre-align`, 6 ELFs × 3 perm seeds; artifacts
`/tmp/fv-sre-align/`)** — the alignment question is now settled by measurement,
and it INVERTS the earlier "release rule" worry:

- **Interval alignment is an exact identity, not an approximation.** 2193/2193
  non-empty squash events: `ledger(containing range).tail ==
  max{SRE.youngest : state==2 ∧ boundary==SQ}`, and `ledger.tail ==
  ROB tail-entry seqnum`, 2193/2193. The two interval endpoints are computed on
  independent code paths and agree exactly. Freeze-timing: 0 mismatches (the tail
  snapshot and the SRE freeze happen at the same point in `up_rob_ff`); absorption:
  multi-squash collapses preserve the union in 100% of sampled cycles.
- **Per-entry predicate agreement: 100%.** 495,939 issue-visible decisions →
  agree-true 11,937 (2.41%), agree-false 484,002, **SRE-only 0, LEDGER-only 0.**
  `LEDGER-only` is structurally impossible (every ledger tail is a ROB tail
  seqnum, so a live entry with `seqnum <= tail` implies some SQUASHING SRE with
  `youngest >= seqnum` and `boundary < seqnum`).
- **⚠️ The sticky is compensating for the SRE predicate, not for the ledger.**
  Decomposing `was_squashed`-only hits by the raw predicates: `sre-also-true = 0`
  in all six ELFs, while `ledger-also-true` covers 83–100% (jalr 5013/5528,
  bne 6993/7411, lrsc 3049/3078, v-lb 40096/41938, illegal 2257/2257). The SRE's
  `state==2` self-destructs at drain (boundary reset to 0) whereas the ledger
  range persists until `tail <= committed` — so the ledger's window is *wider*,
  and the sticky's residual need shrinks rather than staying the same.
- **Behavioral A/B** (commit logs, all `# HALTED`-verified): with the **SRE**
  predicate, disabling the sticky **breaks `rv64ui-v-lb`** (`HALTED cyc=10944
  exit=72339069014638657` vs baseline `cyc=27631 exit=1`) and diverges `jalr` by
  88 arch lines. With the **ledger** predicate and the sticky disabled, all five
  tests reproduce baseline byte-for-byte (`arch-diff = 0`).
- **The agreement is not robust — two sensitivity probes show it rides on the
  per-entry `sre_id` lookup**: (a) a shape-preserving variant that keeps `sre_id`
  but drops the per-entry qualifier (any SQUASHING SRE whose boundary the seqnum
  exceeds) makes SRE-ONLY jump 0 → 9–326 per test; (b) the ROB carries **no**
  `sre_id` at all (its `is_squashed` is ROB-internal and never SRE-fed), so the
  A/B is evaluable only on IQ entries. A replacement that changes *which*
  structure is consulted is safe; one that changes the qualifier shape is not.
- **Mechanism of the residual window**: the ledger release reads the
  post-advance `committed_seqnum` with `tail <= cs` (not `cs + 1`), so it fires
  ~1 cycle after the SRE drain. That *window* — not the threshold, which
  coincides exactly — is the sticky's real job, and it is why the sticky must not
  be deleted while the SRE predicate is live whereas the ledger predicate covers
  it.
- **Release timing**: 1,649 real releases, every one in the *same cycle* as its
  SRE drain; live-range ceiling 2 of 8.
- **Caveat on the A/B arm (main-agent audit of the instrumentation)**: the
  `AN_LEDGER_ONLY` arm is not a pure ledger swap — `mem_iq_cl.py` carries no
  instrumentation and therefore keeps the SRE predicate + sticky throughout, and
  one select-loop sticky write (`int_iq_cl.py:1077`) is still active unless
  `AN_NO_STICKY` is also set. So the byte-identical ledger arm is *suggestive*,
  not a clean proof that SRE+sticky can both be deleted. The **counting** results
  (alignment + 0 asymmetric decisions) are toggle-independent and unaffected by
  this caveat.

**Consequence for any future consolidation**: the earlier premise ("release
must move to walk-done, and the sticky cannot be claimed dead") is *not*
supported — the ledger's retire-aligned release already covers the SRE's window
and more. What is NOT yet proven: that a *complete* swap (SRE deleted, both IQ
classes on the ledger, sticky removed) is behavior-identical, since the A/B arm
left `mem_iq` and one sticky path untouched. That is the experiment a
consolidation arc must run first.

### 4. Dead state (checklist §8, from the audit)

`_state_squash_ranges_tail` (declared/reset, never read) is REPURPOSED as this
pool's occupancy counter (R4/R6); SRE's `oldest` field (written, never read —
`rob_sre_query` exports only state/boundary) is dropped by this ADR's
implementation batch or documented as reserved — implementation chooses the
cheaper and reports which.

## Consequences

- `rob_cl.py` becomes fv-strict-clean for the whole R23/R24/R_FV04/R_FV12/R17/
  R_VAR `_state_squash_ranges`/`_state_fault_info` cluster (fixed 8-slot array,
  indexed writes, `range(cfg_squash_ranges_max)` loops, constant init).
- The ledger gains an occupancy-visible resource: dispatch can now stall on
  range-pool exhaustion. Worst case under an adversarial squash storm is a
  merge-heavy regime (R3) with the pool pinned at 8 and insert-stall — measured
  peak 2, so margin is 4×; the implementer must run the trap-storm ELF
  (`rv64mi-p-illegal`, 111 squashes) with an occupancy ceiling report.
- The 6i "bound above the top" wording is restated precisely: above the topmost
  **tail**. The imprecision was the bug.
- Not in scope: the `fv-strict` violations elsewhere in `rob_cl.py` follow the
  plan-set's normal mechanisms (the 6i ledger change is the only design delta).

## Validation (implementation batch must reproduce)

- Gate 1 exact: `rv64ui-p-add`, det + perms {0,1,2,3}.
- Gate 2 value stream (plan-set §1.1): `rv64mi-p-illegal`, `rv64si-p-dirty`,
  `rv64ua-p-lrsc`, `rv64ui-v-add` seeds {1,2,3} — value diff must be 0; cycle
  counts are not an oracle (both `illegal` and `v-add` flip run-to-run on
  unmodified code).
- Suites: ROB 59, Commit 65, Rename 84, IEW 112 (IEW only on the canonical tree
  — sibling-copy conftest quirk), SQStore/LQCore/WriteBack.
- Occupancy: ceiling report over the trap-storm ELF (peak vs 8; any pool-full
  stall event must be listed).
- Disjointness/monotonicity check after each insert (I1–I4), assert-style inside
  `@update_ff` (builtins are R_FV08-legal; do NOT use print-style diag blocks).
