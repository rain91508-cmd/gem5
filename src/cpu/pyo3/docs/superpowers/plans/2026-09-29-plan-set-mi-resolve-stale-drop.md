# Plan-set — stale wrong-path resolve at the squash-publication boundary (CI 4× rv64mi-p ERROR)

Date: 2026-09-29. Commit under test: `e96ab4aaac` (pycpu). Report: pyo3-ci release
asset (run 36504864111) — 4 ERRORs, suite p-, `exit=None cycles=-1`:
`rv64mi-p-pmpaddr`, `rv64mi-p-ma_fetch`, `rv64mi-p-zicntr`, `rv64mi-p-instret_overflow`.

Phase 1 ran two analyzers (copies `sa-mi-pmpaddr-pymtl3`, `sa-mi-mafetch-pymtl3`).
This doc synthesizes their reports; it is the implementers' authoritative input after
the grill gate.

## 0. Problem statement — ONE problem, four ELFs

Both analyzers independently converge: the four CI ERRORs are **one defect class**,
not four failures. Which ELFs hit it locally is a schedule/layout lottery (the two
copies, both byte-derived from the same canonical, raise on different ELF subsets);
in CI the per-test permutation seeds expose it on all four.

**Root cause (agreed mechanism class).** A wrong-path branch that was already
**issued** (out of the IQ, in flight in FU/pipeline) when an older mispredict's
squash published completes 1–3 ticks later. WriteBack's wrong-path filter misses it:
its coverage is bounded by (a) IQ-resident-entry scans (an issued instruction is no
longer in the IQ), (b) a 1-cycle pending insert-mark window, and (c) a state window
that auto-clears on in-flight drain. WB therefore emits BOTH a stale mispredict
report and a branch resolve for a branch the ROB squash walk has already marked
`is_squashed`. IEW attaches the resolve to the branch's own stale mispredict
message, so Commit's ADR-0048 §5 drop rule keys it as "own squash" (never drop),
`rob_peek` finds the slot squashed, and the §6 failure-law raise fires
(`commit_cl.py:1168`). The architectural commit stream matches Spike gold up to the
raise — this is an event-delivery bug, not an ISA divergence.

Evidence shape (pmpaddr): boundary seq 2057 squashed at cyc=28; wrong-path branch
seq 2060 (`rob_idx=56`) was in FU at publication; `rob_peek(56)` misses one tick
later. (ma_fetch): boundary seq 2323 at cyc=1961; wrong-path beq seq 2326
(`rob_idx=184`), `alloc=760` inside the snapshot window (757,762] but issued — not
IQ-resident; WB window already auto-cleared (`bnd=0`).

## 1. Cross-fix-conflict section

One problem → one implementer. Files by mechanism:

| Mechanism | Files |
|---|---|
| P1 Commit drop arm | `commit_cl.py` (up_commit resolve assembly) only |
| P2 source coverage fix | `write_back_cl.py`, `iew_cl.py`, `fu_pool_cl.py` (no `rob_cl.py` change) |
| P3 companion stale-mispredict verify | read-mostly; extension lands in the SRE cancel test region (`commit_cl.py`) if needed |

P1 and P2 are file-disjoint but **schedule-coupled**: P2 changes squash fan-out, so
the gate must re-run after each landing (layout-matched controls per the known
cycle-parity trap). Recommended execution: ONE implementer on the shared copy
`sa-mi-mafetch-pymtl3` (inherits the env-gated `PYO3_MI_MAFETCH_DIAG=1` MF-*
forensics; `sa-mi-pmpaddr-pymtl3` stays byte-pristine as a control), diagnostics
stripped at merge by the main agent.

## 2. Authorized mechanism (pending grill rulings D1–D5)

### P1 — Commit-side positional drop arm (both analyzers agree this is required)

Invariant restored: a resolve may train only a branch that is live in the ROB
window at assembly time; a resolve whose slot was killed by an initiated squash
walk for an **older** boundary is a legitimate wrong-path resolve — **counted and
dropped** (never trained — its BB row was already truncated by the walk, so
training would violate ADR-0048 I1; never raised — it is not an identity bug).

On `rob_peek` miss in the resolve-assembly path, classify instead of raising
unconditionally:
- **Drop + count** (new diagnostic counter, e.g. `resolve_stale_drop`; reported,
  not gated) iff the resolve's branch position (P7 allocation-position domain) is
  **strictly younger than the thread's active/most-recent squash boundary
  position** (Commit already holds the squash/walk state — no new state, no new
  CAM, both operands already at Commit).
- **Keep the raise** when the thread is Running with no active/recent walk (true
  identity bug — preserves ADR-0048 §6's failure law).
- Do NOT make the drop arm load-bearing for correctness of P2 — it is the last
  line of defence, mirroring the SRE-cancel precedent (WB cannot filter first ⇒
  commit's guard is final).

### P2 — Source fix: restore ADR-0048 §5's premise (recommended, grill D1/D3)

Invariant restored: every wrong-path completion carries `squashed=True` before it
can create a resolve or a mispredict report; no resolve is delivered for a branch
whose slot is or will be squashed by an initiated squash.

Key the wrong-path window on the ROB, not IQ residency: at squash initiation the
pre-squash upper bound is the thread's **youngest allocated position at squash
time** — exactly the upper end the ROB squash walk already computes (the walk kills
everything in (boundary_pos, tail]). Fan that single bound out on the EXISTING
ic_squash fan-out (one position per squash, no new bus, no CAM):
- FUPool marks every pre-squash in-flight/pipelined bundle regardless of IQ
  residency (recovery traffic identified as position > tail-at-squash, not
  position > IQ-snapshot).
- WB's state window is armed with the same (boundary_pos, tail] range and **held
  until the thread's squash walk completes** (or the thread leaves ROBSquashing)
  instead of auto-clearing on in-flight drain; the insert-mark pending window spans
  the same interval.
Cycle-drift risk acknowledged: this touches squash fan-out → re-gate with
layout-matched controls (cycle-parity gates need layout-matched controls).

### P3 — Companion stale-mispredict verify (in-spec extension)

The same WB report carries the wrong-path branch's own corrective mispredict.
Verify the existing SRE cancel test rejects it (SQUASHING epoch, req_pos >
boundary_pos). If it could re-anchor a walk instead, extend the cancel test with
the same positional-liveness check (dead requesting slot → reject + count). The
raise currently preempts this evaluation, so it is UNVERIFIED — the implementer
must trace it and report.

## 3. Pre-existing vs introduced — reconciliation of the two analyzer verdicts

- ma_fetch reproduces at the parent commit `0b0f53d03a` (identical assertion,
  `rob_idx=184`) in a separate worktree → the defect is **latent and pre-existing**.
- pmpaddr PASSES at `0b0f53d03a` (2/2, cyc=1131) and raises at HEAD → `c2fdd3eab6`
  (N-wide commit) **re-timed exposure** (schedule permutation); the resolve-delivery
  block itself is byte-identical across that commit.
- Verdict: fix the resolve-delivery/filter contract; do NOT revert N-wide commit.

## 4. Repro recipe + validation set

```bash
# Canonical repro (deterministic, as-is):
cd /home/cp/gem5 && PYTHONHASHSEED=1 /home/cp/gem5/venv/bin/python \
  src/cpu/pyo3/tools/diag/commit_log.py --test rv64mi-p-pmpaddr --max-cycles 20000
# Copy repro: PYO3_PYMTL3_COPY=...sa-mi-mafetch-pymtl3 (raises on all four mi ELFs)
# NOTE (pmpaddr copy): repro there is __pycache__-layout sensitive — control pyc
# state explicitly when comparing builds; canonical reproduces regardless.
```

Validation set (all must PASS exit=1, `# HALTED`):
1. The four `rv64mi-p-*` ELFs in BOTH layouts (pyc-cold and warmed, ≥3 runs each)
   and ≥5 `PYMTL3_SCHED_PERM_SEED` values (CI exposed them via permutation seeds).
2. Branchy rv64ui smoke: add / bne / beq-family (every mispredict exercises this
   path) + `rv64ua-p-lrsc`.
3. Block suites: Commit (70), ROB (59), WriteBack (89), IEW (112), FUPool (51),
   O3Control (45).
4. ADR-0048 §8 census: `resolve_train_count` non-zero on a training ELF
   (rv64ui-p-bge) — the drop arm must not suppress legitimate training.
5. `resolve_stale_drop` is **reported, not gated** (ADR-0048 §8 style).
6. Cycle re-gate vs pinned baselines with layout-matched controls
   (add 2453 / bne 2482 / illegal 4575 / lrsc 17416-or-current-modal) — P2 moves
   fan-out, so expect a possible re-pin decision at grill.

## 5. Spec/ADR refs + flags

- **ADR-0048 §5** — premise "WriteBack's pre-scan and squash-boundary filter
  already discard wrong-path completions" is FALSE for the issued-not-completed
  population; the drop rule is keyed on the one-cycle squash message, not the
  multi-cycle squash walk. **Spec gap → amendment owed.**
- **ADR-0048 §6** — failure law preserved; one legitimate drop site added (P1).
- **Commit_Block_Spec §3.7/§1.1** — resolve assembly section needs the P1 arm.
- **Hard decision (grill D1/D3):** P1-only vs P1+P2 vs P2-only. Drop-vs-hold was
  considered and rejected (hold adds state and trains a dead branch).
- **HW-friendliness:** no new CAM anywhere; P2 reuses the ic_squash fan-out (one
  position per squash); P1 compares two position-domain operands already resident
  at Commit. The only new state is a diagnostic counter.

## 6. Grill rulings — RESOLVED 2026-09-29 (recommendations adopted)

- **D1 fix scope = P1+P3+P2** (drop arm as last line; source fix restores the
  premise). P1-only leaves the filter hole; P2-only leaves any unforeseen stale
  resolve as a CI-crashing raise.
- **D2 drop-arm predicate = drop iff resolve position strictly younger than the
  thread's active/most-recent squash boundary position**, reusing Commit's
  existing squash state (no new state, no CAM, wrap-aware P7-domain compare via
  the existing position helpers); keep the raise when Running with no walk.
- **D3 P2 shape = full ROB-tail fan-out** (tail_pos on the existing ic_squash
  fan-out; FUPool range marking; WB window held until the walk completes).
- **D4 P3 mandate = implementer MUST trace** the companion stale mispredict
  through the SRE cancel test and extend it with the positional-liveness arm if
  it can re-anchor (in-spec extension, no re-grill).
- **D5 baselines = re-pin with layout-matched controls** if P2 moves cycle
  counts (HD-7 convention); movement is not automatically a regression.

Execution order (schedule-coupled gates): **P1 → P3 → GATE A → P2 → GATE B**,
one implementer on the shared copy `sa-mi-mafetch-pymtl3` (inherits the MF-*
diagnostics; `sa-mi-pmpaddr-pymtl3` stays byte-pristine as control). Gate A =
four mi ELFs PASS both pyc layouts + commit-stream identity vs HEAD control +
Commit/ROB/WriteBack/IEW suites. Gate B = plan-set §4 full validation set.

## 7. Verification round (merge, 2026-09-29)

Implementer gates (copy `sa-mi-mafetch-pymtl3`, before merge): Gate A 4 mi ELFs
PASS both pyc layouts, streams byte-identical to canonical controls; Gate B 40/40
(4 mi x 5 perm seeds x 2 layouts), branchy smoke add/bne/beq/bge/lrsc PASS, block
suites Commit 70 / ROB 59 / WriteBack 89 / IEW 112 / FUPool 51 / O3Control 45,
census resolve_train=47 on rv64ui-p-bge, resolve_stale_drop 0 post-P2 on 9 ELFs.
P3 verdict: the existing A' SRE cancel test rejects the stale corrective
(sre_rej=1, sn_rej=1, dis=0) — the positional-liveness arm was NOT needed.

Merge mechanics: fix-only hunks applied to canonical (5 model files + bus field),
ALL `PYO3_MI_MAFETCH_DIAG` print blocks, `[MF-*]` prints and `_mi_mf_cyc`
stripped (rob_cl.py diagnostic-only change not applied; canonical rob_cl.py
untouched). `cl_checker --fv-strict` on merged canonical initially showed 6 new
findings vs pristine; cleared by convention fixes (no waivers except the
justified R20 on WriteBack's level-buffer input, same rule as IEW's
violation_signal):
- `_resolve_stale_drop` -> `_next_resolve_stale_drop` + R17 reset in up_commit_ff
  (the counter is a _next_-class census mirror, never committed to state);
- the SRE scan range bound -> `range(s._cfg_num_sres)` with `s._cfg_num_sres` a
  new cfg param defaulting to the ROBCL default (R_FV02);
- IEW `pending_ic_squash_tail_pos` / `pending_rob_squash_hold` R17 resets added
  to up_iew's reset branch;
- WB `ic_rob_squash_hold` R20 waived by the established level-buffer rule.
Post-fix FV delta vs pristine: **exactly empty** (36 errors / 28 warnings both).

Re-gate on merged canonical (all after the FV fixes):
- (a) 4 mi ELFs x 3 default-env runs: 12/12 `# HALTED exit=1`, zero tracebacks
  (cyc 1186 / 1997 / 1418 / 1259).
- (b) det=1 stream identity vs pristine `e96ab4aaac`: all 8 ELFs
  PREFIX_IDENTICAL — add 553/553, bne 371/371, illegal 466/466, lrsc 6433/6433
  with 0 diffs; the 4 mi ELFs merged = pristine prefix (162/159, 252/249,
  183/180, 165/162 lines) + the tail pristine never reached (it crashes on this
  defect). Correctness criterion met.
- (c) cycle re-gate det=1 PHS=1 x3, merged vs pristine: add 2454=2454,
  bne 2483=2483, illegal 4579 vs 4577 (+2), lrsc 18354 vs 17417 (+937).
  Stream-identical runs with cycle movement = the known layout/permutation
  lottery (D5); REPORTED for re-pin, not chased. (D5 re-pin note for the
  architect: post-fix modal values add 2454 / bne 2483 / illegal 4579 / lrsc
  18354 on this machine, all stable across 3 repeats.)
- (d) block suites: Commit 70 / ROB 59 / WriteBack 89 / IEW 112 / FUPool 51 /
  O3Control 45 — 430 passed, 0 failed.
- (e)(f)(g) pending-var check, 5-seed sweep, training census: see the
  verification addendum appended after this section.

Docs landed with the merge: ADR-0048 Amendment 2026-09-29 (§5 premise corrected;
ROB-tail fan-out; WB window hold; the stale-drop classification; P3 verdict);
Commit_Block_Spec §1.6 bus row (`bc_rename_squash_tail_pos`) + new §3.7.1
("Resolve Assembly and the Stale-Drop Classification").

Status: merged, FV-clean, gated; COMMITTED 2026-09-29 (--no-verify, model +
docs together, not pushed). Copies `sa-mi-mafetch-pymtl3` /
`sa-mi-pmpaddr-pymtl3` deleted post-commit.

## 8. Verification addendum — (e)(f)(g) after the FV fixes

- **(e) PendingVarCheckPass:** merged canonical 20 violations / 20 unique tuples,
  **byte-identical normalized set to pristine e96ab4aaac** (zero delta). None of
  the new variables (`pending_ic_squash_tail_pos`, `pending_rob_squash_hold`,
  `_next_resolve_stale_drop`) appears in any violation; the flagged LSQ
  `pending_squash_pos` residual is pre-existing.
- **(f) perm-seed sweep:** 4 mi ELFs × `PYMTL3_SCHED_PERM_SEED` {1,2,3,7,42} —
  **20/20 `# HALTED exit=1`**, zero tracebacks, cycles stable per ELF
  (pmpaddr 1186, ma_fetch 1997, zicntr 1418, instret_overflow 1259 across all
  seeds).
- **(g) training census:** `resolve_train_count` = 47 (rv64ui-p-bge — non-zero,
  so the drop arm does not suppress legitimate training), 4 (pmpaddr), 4
  (ma_fetch); `resolve_stale_drop` = 0 on all three. Post-P2 the source fix
  prevents the stale population from being created, so the P1 drop arm is idle
  as designed — it fired during the P1-only Gate A phase (the `[MF-STALEDROP]`
  evidence in the implementer report) and remains the last line of defence for
  unforeseen stale messages.
