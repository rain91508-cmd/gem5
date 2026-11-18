# MMU Test & Development Plan (TDD)

Goal: `goal_581bbae3384a` — implement the in-core MMU specified by ADR 0057
(Proposed, committed `a8ce069dc4`) and `MMU_Block_Spec.md` (451 lines, §6 test
rows MMU-T01–T22, §8 rules R1–R19), with the DTLBProbe/ICache/LSQv2 conforming
sweeps already committed inside `e1fa2703b3`.

Status: PLAN ONLY. No code written, no test written, nothing committed under
this plan yet. Each increment below starts with its tests failing (red) and
ends with them passing (green) plus the spec gates re-run.

## 0. Ground rules (read first)

- **The TDD skill is `~/workspace/gem5/.trae/skills/test-driven-development/SKILL.md`.**
  It was missed on the first pass (the catalog search does not index
  `.trae/skills/`); this revision of the plan follows it. Its Iron Law:
  **NO PRODUCTION CODE WITHOUT A FAILING TEST FIRST.** Code written before
  its test is deleted and rewritten, not adapted — no "keep as reference",
  no "test after to verify". The repo's pyo3-debug skill
  (`~/workspace/gem5/.trae/skills/pyo3-debug/SKILL.md` — spec-first, stop on
  spec gaps, gold-trace-first against Spike) and the landed block-test
  pattern in `pymtl3/o3-block-tests/ITLB/test_itlb_cl.py` (pinned behaviors
  T1–T10, `conftest` harness with `map_page` / `mk_pte` / `mk_satp` /
  `preload_entries` / `translate` / `drive` / `collect`) supply the
  repo-specific harness; the TDD skill supplies the discipline.
- **TDD loop, per increment — the skill's red-green-refactor, no shortcuts:**
  (1) RED: write ONE minimal test per behavior, clear name, real code (no
  mocks unless unavoidable), asserting a spec row named in the increment's
  table. (2) VERIFY RED (mandatory, never skipped): run
  `python3 -m pytest <test file> -q` and confirm the test FAILS — and fails
  for the expected reason (feature missing), not a typo or an error. A test
  that passes immediately is testing existing behavior: fix the test. A test
  that errors is fixed until it fails correctly. (3) GREEN: write the
  minimal code that passes the test — nothing beyond it (YAGNI: no extra
  features, no "improving" neighboring code). (4) VERIFY GREEN (mandatory):
  the test passes AND all other tests still pass AND output is pristine
  (no errors, warnings). A failing test is fixed in the code, not the test.
  (5) REFACTOR only under green: remove duplication, improve names,
  extract helpers; keep tests green, add no behavior. Then the next failing
  test. **Per-increment completion checklist** (from the skill, all boxes
  required): every new function/method has a test; each test was watched
  failing before its implementation; each failed for the expected reason;
  minimal code written; all tests pass; output pristine; tests use real
  code; edge cases and errors covered. Any box uncheckable means TDD was
  skipped — start that increment over.
- **Existing code is a refactor, not a free pass.** The ITLB walker already
  exists in `itlb_cl.py`. Moving it behind the MMU boundary (Increment 1)
  is refactoring: it happens only after the MMU tests for that behavior are
  red, and the existing ITLB tests must stay green through the move. If
  implementation code gets written before its test during an increment,
  delete it and start the increment over — the skill is explicit that
  "keep as reference" is just testing-after.
- **Bug fixes follow the same cycle.** A bug found at any stage (including
  a gate regression) gets a failing test reproducing it first; the fix is
  the minimal green step. Never fix a bug without a test.
- **Test doubles: the PL2 stub is a boundary, not a mock of the unit under
  test.** The Increment 0 harness drives the MMU through its real
  interfaces with a memory model + PL2 stub at the boundary (the same
  shape as the ITLB conftest's memory model). The anti-pattern to avoid is
  testing the stub's behavior instead of the MMU's: the T13 stall test
  asserts the walker's stall at PTE-read issue against the stub's MSHR
  count, and Increment 9 replaces the stub with the real PL2 in the
  integration tests. If a test can only pass by mocking the MMU itself,
  the design is too coupled — simplify the interface (dependency
  injection), don't add test-only methods to production code.
- **Spec is the oracle.** Every test asserts a spec row (MMU §6) or a spec
  rule (§8). If a test cannot be written from the spec as it stands, STOP —
  that is a spec gap, route it through a grill, do not invent the behavior
  in the test.
- **Long compute needs a go-ahead.** The `-p-` regression (204 tests,
  `./run_regression_status.sh`, est. 1–2 h) and the `-v-` regression
  (173 tests, `./run_all_vv_80000.sh`, CI splits 4 shards) are NOT started
  without the user's explicit go-ahead, per standing memory. Block tests
  (`pytest pymtl3/o3-block-tests/*/`) run freely at every increment.
- **Concurrency.** The main chat is landing LSQv2 work into the same tree.
  MMU code touches `pymtl3/o3/itlb_cl.py`, `dtlb_probe_cl.py` (new DTLB +
  walker files are new files, low conflict), and the Testbench tests. Check
  `git status` before each increment; never revert another agent's hunks.
- **Commits.** One commit per green increment, exactly the files that
  increment touched, commit-only unless the user says push. Never
  `--no-verify` unless explicitly ordered.

## 1. Increment 0 — Harness and frozen interfaces (first, blocks everything)

**Goal:** the test rig exists before any MMU code, and the wire forms are
pinned so later increments cannot drift them.

**Tests first (red):**
- New dir `pymtl3/o3-block-tests/MMU/` (`__init__.py`, `conftest.py`,
  `pytest.ini`, mirroring `ITLB/` and `DTLBProbe/`): a `make_mmu_harness`
  with a byte-addressable memory model holding page tables
  (`map_page`/`mk_pte`/`mk_satp` reused from the ITLB conftest where the
  helpers already exist), a PL2 stub with a configurable MSHR count
  (free/busy), and `drive`/`collect` helpers for both wire forms.
- `test_mmu_frozen_ports.py` (W0-style, standalone, no pymtl3 import for
  the parser half): parses MMU spec §1 and asserts the D-side
  `translate_req` / 8-field `translate_result` and the I-side
  `txn_id`-keyed request/response shapes, field order included. Mirrors
  `LSQv2/test_w0_frozen_ports.py` (6 tests), which the census gates do NOT
  run — this one is run manually at every increment too.
- `test_mmu_identity.py` (MMU-T20): Bare / M-mode request → identity
  answer, no walk, no fill; a later translating request for the same VA
  does not hit a cached identity entry.

**Then implement (green):** the harness only (no MMU yet — the T20 test
fails until Increment 1 wires the fast path). Exit: harness tests pass
except the MMU-behavior rows, which fail with "no MMU" rather than with a
harness error; frozen-ports test green.

## 2. Increment 1 — DTLB L1 + identity fast path + single walker

**Spec:** MMU §2.1/§2.2/§3.1/§3.2, ADR 0057 D6/D14/D16.
**Tests first:** `test_mmu_dtlb_l1.py` — MMU-T06 (2M leaf → ITLB/DTLB hit,
masked match), MMU-T20 (identity, from Increment 0), MMU-T08 (satp change,
same ASID, no fence → old entries still match). Reuse the ITLB T2/T5
patterns (preloaded entry, LRU eviction at 65th distinct page for the
64-entry DTLB).
**Then implement:** `DTLBCL` (64 entries, fully associative, true LRU,
`size[2]` + `vmid` fields per the swept ICache §2.2) + the MMU-owned
identity fast path (Q16) + one walker (the ITLB's serialized Sv39 walker
moved behind the MMU boundary, same 2-cycle/level behavior). The existing
`ITLBCL` keeps its API; its walk engine delegates to the MMU walker.
**Exit:** T06/T08/T20 green; `pytest pymtl3/o3-block-tests/{MMU,ITLB,DTLBProbe}/`
green; gates at baseline.

## 3. Increment 2 — Walk cache + shared L2

**Spec:** MMU §2.3/§2.4/§3.3/§3.4, D2/D5/D18.
**Tests first:** `test_mmu_walk_cache_l2.py` — MMU-T02 (neighbouring 4K page
in the same 2M region resumes from the cached L1 pointer: one table read),
MMU-T07 (1G leaf → DTLB native 1G hit; L2 holds only the containing 2M
unit), MMU-T22 (600 distinct 2M units of one 1G region → L2 accrues only
the requested units, no 512-entry splinter).
**Then implement:** `MMUTC` (64 entries, fully associative, true LRU,
key `(stage, level, prefix, ASID, VMID, global)`, both pointer levels) and
the shared L2 TLB (2048 entries, 8-way, PLRU, uniform index `VA[28:21]`,
cap 2M with on-demand splinter). Walker consults walk cache → L2 → table
reads, in that order.
**Exit:** T02/T07/T22 green; walk-read counts asserted (the test counts
PL2 reads, not just outcomes — a resume that re-reads the root fails).

## 4. Increment 3 — Four walkers, coalescing, I/D arbitration

**Spec:** MMU §2.6/§3.6/§3.11, D3/D4.
**Tests first:** `test_mmu_walkers.py` — MMU-T01 (concurrent D-side + I-side
miss, one MMU, shared L2/pool, separate L1s), MMU-T03 (5 concurrent misses,
4 walkers: 4 walk, 5th waits in the miss queue, nothing dropped),
MMU-T04 (second miss, same VA + context, attaches as waiter; one walk,
both answered under their own keys), MMU-T05 (D-only then I-only misses:
round-robin grants alternate; idle side's turn skipped).
**Then implement:** the 4-walker pool (build-time parameter, default 4),
duplicate-miss coalescing with per-waiter fan-out, work-conserving
round-robin I/D arbitration, bounded miss queue.
**Exit:** T01/T03/T04/T05 green; walker-occupancy asserted per cycle
(a 5th miss starting a walk fails the test, not just the outcome).

## 5. Increment 4 — Large pages, overlap, tags

**Spec:** MMU §3.10, D6/D7/D15.
**Tests first:** `test_mmu_overlap.py` — MMU-T19 (fill 2M, then fill a 4K
entry inside its range, same tags → 2M evicted, exactly one entry matches
afterwards), MMU-T09 (sfence.vma VA+ASID inside a cached 2M entry → the
2M entry dies, unrelated entries survive). Extend the Increment 1 LRU test
to mixed sizes.
**Then implement:** fill-time overlap eviction at all four structures
(Q15) + the masked-match tag check (VA+size+ASID/VMID/global).
**Exit:** T09/T19 green; an invariant assertion (no two valid entries
match one lookup) runs in the harness on every fill.

## 6. Increment 5 — Fences, drain-then-sweep, generation stamp

**Spec:** MMU §1.8/§3.9, D8/D9/D13, Q19/Q21 rulings.
**Tests first:** `test_mmu_fences.py` — MMU-T10 (`hfence.gvma` VMID-only →
all combined entries with that VMID die at all four structures), MMU-T11
(`mmu_fence` with two walks in flight + a fill landing during the drain →
fence waits, sweep kills the in-scope fill, fence completes after the
sweep), MMU-T12 (miss after the fence mark, pre-fence walk still in flight
→ no attach, queues for its own post-sweep walk), MMU-T18 (`hfence.vvma`
all-ASID kills the combined entry; `hfence.gvma` all-VMID likewise),
plus a Q19 test (fence.i raise → cache lines only, no `mmu_fence`).
**Then implement:** `mmu_fence` with the Q8 forms, drain-then-sweep, the
fence-generation counter + stamp (attachment-only gating, Q21), and the
retirement of the `itlb_invalidate` pulse (its landed ordering contradicts
Q9 — the code must implement drain-then-sweep, not the pulse).
**Exit:** T10/T11/T12/T18 + Q19 test green; the old ITLB T10 test
(all-entries invalidate pulse) is updated or deleted with the reason
recorded — it asserts retired behavior and must not stay green by accident.

## 7. Increment 6 — PL2 backpressure + Svadu A/D

**Spec:** MMU §1.5/§3.7, D10/D11.
**Tests first:** `test_mmu_pl2_ad.py` — MMU-T13 (PL2 MSHRs full, then start
a walk → walker stalls at PTE-read issue, no read dropped, walk proceeds
when an MSHR frees), MMU-T14 (store to a page with A set, D clear, ADUE=1
→ D set by atomic compare-and-set through PL2 before the response, as a
STORE-class write), MMU-T15 (same with ADUE=0 → fault response, no A/D
update, no fill).
**Then implement:** walker-as-PL2-requester with stall-at-issue, and the
Svadu leaf-only CAS update path (A speculative, D exact, in program
order; PMA/PMP-violating PTE store raises an access fault).
**Exit:** T13/T14/T15 green; the A/D update is asserted visible in the
PL2 memory model before the causing access's response (ordering asserted,
not just the final bit).

## 8. Increment 7 — Faults + two-stage translation

**Spec:** MMU §3.5/§3.8, D12/D13.
**Tests first:** `test_mmu_faults_twostage.py` — MMU-T16 (leaf with V bit
clear at level 1 → fault response, single-stage code, no fill anywhere,
faulting pointer not cached), MMU-T17 (forced two-stage request → one
combined VA→PA entry, ASID+VMID tagged, permissions folded; second
request hits in one lookup).
**Then implement:** walker fault reporting as responses on the existing
wire forms with `FaultInfo` (12/13/15, 0x14–0x17), no fill on fault; the
nested walk (worst case 9 dependent reads) with per-stage walk-cache
keying.
**Exit:** T16/T17 green; a faulting pointer is asserted absent from the
walk cache after the walk (negative assertion, not just "no entry").

## 9. Increment 8 — Snapshot + TB walker retirement

**Spec:** MMU §3.11, D17; ADR 0057 §5.
**Tests first:** `test_mmu_snapshot_retire.py` — MMU-T21 (start a walk,
change `satp` mid-walk → walk completes under the latched root, fill
tagged with the latched ASID/VMID). Plus a retirement test: the TB walker
(`up_tlb_resp` / TB I-Cache responder walk) is not consulted — a testbench
that would previously have walked in the TB now gets every translation
from the in-core MMU (assert by disabling the TB walk path in the
harness and observing identical responses).
**Then implement:** per-request VM-context latching at the MMU boundary
(Q17, already partially present — the ITLB reads `satp` per request;
extend to the D-side and to `hgatp`/`vsatp`), TB walker removal, and the
TB type-0 fan-out re-wired to `mmu_fence`.
**Exit:** T21 + retirement test green; `grep` for the TB walker entry points returns zero live call sites **on the MMU-integrated cachehier TB path (scoped by ruling Q28(a), 2026-11-09: the bare-metal TB permanently keeps its TB-side MMU as its translation source — its walker entry points and 1-tick `dtlb_resp` contract rows stand unchanged)**.

## 10. Increment 9 — Integration, Spike gold, full regression

**Tests first (they already exist — make them fail, then green):**
- `pymtl3/o3-block-tests/Testbench/test_o3_core_bare_metal_tb_cl.py`
  and `test_integration_run_elf.py`: full-core runs with the in-core MMU
  serving both sides; the bare-metal TB's `_sv39_walk_fetch` path must
  not be taken.
- `test_riscv_tests_isa.py`: the riscv-tests ISA suite through the new
  MMU.
- **Spike gold (pyo3-debug §D):** for every walk sequence exercised
  above, generate a Spike gold trace from `riscv-isa-sim` and
  cross-reference the CL trace; debug from the FIRST mismatch
  (`run_o3_trace.py`, `diff_spike.py`). Gold first, before debugging any
  divergence by reading code.
- **Full regression:** `-p-` (204) and `-v-` (173) — only on the user's
  explicit go-ahead; report via `python3 make_ci_report.py results/
  --out-md`.
**Exit criteria for the whole job:** all MMU-T01–T22 green as block tests;
frozen-ports test green; Testbench + ISA suites green; Spike gold traces
match with zero first-mismatch; `-p-`/`-v-` green (or their failures
attributed file-by-file as pre-existing, never hand-waved); spec gates
1–4 + `id_collision` + W0 at the post-sweep baseline (Gate 2 PASS 48/48,
Gate 4 PASS, W0 6 passed; Gate 1/3 + id_collision fail pre-existing).
ADR 0057 stays Proposed until the user accepts it; acceptance is a
separate decision, not implied by green tests.

## 11. What is NOT in this plan

- Performance measurement (Q20-style): the size/latency defaults are
  starting points; quantitative evaluation is deferred post-implementation
  and is not an exit criterion for any increment.
- The ADR 0039 Status-line edit and the duplicate-0044 ADR numbering
  collision: process items, tracked separately, not code work.
- Any change to LSQv2/ICache/DTLBProbe specs: already landed and committed;
  if an increment finds a spec gap, stop and grill — do not silently
  restate the spec in code.
