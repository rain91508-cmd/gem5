# Comprehensive Review: `fv_cl_rtl` and `cl_checker` Formal Verification Tooling

**Review Date:** 2026-06-25
**Scope:**
- Primary target: `src/cpu/pyo3/pymtl3/fv_cl_rtl/` (CL↔RTL Z3 equivalence prover)
- Related target: `src/cpu/pyo3/pymtl3/cl_checker/` (static checker, including `--fv-strict` mode)
**Reviewed Against (Criteria):**
- Skill: `RTL-designer/formal-equivalence-checking.md` (the usage skill for the FV tool)
- Skill: `pymtl3-modeling/SKILL.md` (PyMTL3 CL/RTL/FL modeling conventions)
**Predecessor Document:** `src/cpu/pyo3/docs/changes/fv_cl_rtl_gaps_report.md` (2026-06-24) — the earlier gaps report. Several of its gaps (interface protocol, invariant framework, output verification) have since been addressed by ADRs 0001, 0003, 0006; this review supersedes that report for those items and identifies the remaining gaps.

---

## 1. Executive Summary

The `fv_cl_rtl` package and `cl_checker` together form a **layered formal verification stack** for PyMTL3 CL↔RTL equivalence:

| Layer | Tool | Role |
|-------|------|------|
| 1. Static gate | `cl_checker --fv-strict` | Enforces 12 non-waivable rules (`R_FV01`–`R_FV12`) ensuring CL models are mechanically translatable to Z3 |
| 2. Schema gate | `fv_cl_rtl/auto/schema.py` + `fv_config.py` | Declares CL↔RTL state/array/input/output mappings declaratively |
| 3. Translation | `cl_to_z3.py`, `rtl_to_z3.py` | Translates CL `@update_ff`/`@update_once`/callees and RTL `@update`/`@update_ff` to Z3 |
| 4. Proof | `prover.py :: prove_with_config()` | Single Z3 call proving `state_equiv ∧ invariants ∧ val_consistency → (next ∧ output ∧ rdy)_equiv` (ADR-0006) |
| 5. Diagnostics | `_generate_counterexample_test()` | Emits a Python test skeleton from a Z3 counterexample model |

**Overall Assessment:** The stack is **architecturally sound and substantially complete for the equivalence-checking scope it claims.** Six ADRs (0001–0006) document the design rationale and converge on a coherent model: outputs/rdy are proof *goals* (not assumptions), declarative invariants are auto-generated, pipeline registers are auto-excluded via `common_keys` intersection, and counterexamples become runnable tests.

However, this review identifies **12 concrete gaps** spanning four categories: (A) skill documentation drift, (B) translation coverage holes, (C) missing test infrastructure, and (D) verification scope limitations. None are blockers for the BTB and StorageManager case studies, but they constrain the tool's applicability to new modules.

---

## 2. Coverage Analysis vs. the RTL-designer Skill

### 2.1 Skill Feature → Implementation Coverage

The skill (`formal-equivalence-checking.md`) documents the following features. Coverage status:

| Skill Feature | Skill Section | Implementation | Status |
|---|---|---|---|
| Primary flow: `prove_with_config()` | "Primary Flow" | [prover.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/prover.py) lines 1146–1532 | ✅ Implemented |
| Fallback flow: manual Z3 encoding | "Manual Z3 Encoding" | `prove_equivalence()` (auto/manual mode, lines 116–395) | ⚠️ Partial — auto mode exists; the skill's step-by-step manual workflow (hand-write Z3 transitions, build refinement mapping by hand) is not packaged as a reusable scaffolded entry point |
| FVConfig schema (state/array/input/output) | "FV Config File Format" | [fv_config.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/fv_config.py) dataclasses | ✅ Implemented |
| ADR-0006 output mappings (`return_fields`, `rtl_val`, `rtl_rdy`, `method_args`) | "Output Mappings" | `_build_output_constraints()` in prover.py | ✅ Implemented |
| Three output categories (combinational reads, SendIfcRTL handshake, status mirrors) | "Output Categories" | Categorized in ADR-0006 table; consumer-driven `send.rdy` correctly treated as free input | ✅ Implemented |
| `method_args` three forms (string→scalar, dict→struct, int→constant) | "method_args Forms" | Handled in prover output-constraint builder | ✅ Implemented |
| Refinement mapping for extra RTL state (pipeline registers, skid buffers) | "Refinement Mapping" | `find_extra_rtl_state()` in [schema.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/schema.py); `common_keys` intersection (ADR-0002) | ✅ Implemented (auto-exclusion via `common_keys`); ⚠️ Abstraction function + coupling invariant as a *user-declared* refinement mapping (skill's three-case taxonomy) is not exposed as a config field — only `extra_rtl_state` documentation list |
| LRU permutation invariant pattern | "LRU Permutation Invariant" | `_build_lru_invariant()`, `_build_permutation_invariant()` (declarative, ADR-0001) | ✅ Implemented |
| StorageManager linked-list invariant | "Linked-List Invariant" | `_build_storage_manager_invariant()`, `_build_linked_list_invariant()` (declarative, ADR-0001) | ✅ Implemented |
| Three levels of automation (L1 skeleton generator, L2 RTL-auto+CL-manual, L3 full fv-strict) | "Three Levels of Automation" | L2 and L3 implemented; L1 (prover skeleton generator) **not implemented as a standalone tool** | ❌ Gap — see §4.4 |
| Pre-proof gate: `cl_checker --fv-strict` | "Prerequisites" | `_check_fv_strict()` in prover.py; `--fv-strict` flag in cl_checker | ✅ Implemented |
| Pre-proof gate: RTL synthesizes to Verilog | "Prerequisites" | `_check_verilog_synthesis()` in prover.py | ✅ Implemented |
| Counterexample generation | "Counterexamples" | `_generate_counterexample_test()` in prover.py | ⚠️ Partial — see §4.5 |
| Runnable counterexample tests (ADR-0004) | ADR-0004 | Emits test skeleton, but assertions are commented out with a "template" note | ⚠️ Gap — see §4.5 |

### 2.2 fv-strict Rules: Skill vs. Implementation

The skill's "Proposed fv-strict rules" table lists **R_FV01–R_FV10**. The actual `cl_checker/rules/fv_strict.py` registry implements **R_FV01–R_FV12**. The two undocumented rules:

| Rule | Implementation File | What It Checks | Documented in Skill? |
|---|---|---|---|
| `R_FV11` (array_const_dim) | [r_fv11_array_const_dim.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/r_fv11_array_const_dim.py) | State array dimensions must be compile-time constants (`cfg_` params or integer literals) | ❌ No |
| `R_FV12` (init_const) | [r_fv12_init_const.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/r_fv12_init_const.py) | Construct-time initial values must be constant expressions; supports `# cl_check: const_func` annotation for factory functions | ❌ No |

Additionally, the skill's R_FV08 entry reads: *"checks each helper called from `@update_ff` for purity (no writes to `s.*`, no interface calls, no dynamic alloc, no while/recursion). **Pure helpers are allowed and auto-inlined by the Z3 translator.**"* The implementation in [r_fv08_pure_update_ff.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/r_fv08_pure_update_ff.py) is **more permissive than the skill's headline phrasing**: state writes (`s.*=`) **are allowed** inside `s.method()` helpers invoked from `@update_ff` (the "factored-out transition logic" pattern), but forbidden inside plain helper *functions*. The skill table does not surface this distinction.

The skill's R_FV09 entry says: *"ignores all `# cl_check: allow` suppressions (equivalent to `--no-suppress`)."* The actual implementation [r_fv09_no_z3_if_call.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/r_fv09_no_z3_if_call.py) checks something **different**: it forbids Z3 `If()` function calls in CL models (CL models must use Python `if/elif/else`, which the visitor lowers to `z3.If`). The "ignore suppressions" behavior is implemented at the `CLChecker` orchestrator level (`fv_strict=True` makes FV rules non-waivable), not in R_FV09. **The skill's R_FV09 description is wrong.**

---

## 3. Coverage Analysis vs. the `pymtl3-modeling` Skill

The `pymtl3-modeling` skill documents the **CL 5-layer design pattern** (Callee / `@update_once` Layers 2–4 / `@update_ff` Layer 5) with variable-prefix conventions (`pending_*`, `next_*`, `state_*`, `cfg_*`). The `cl_checker` rules enforce much of this discipline:

| Skill Convention | Enforcing Rule(s) | Status |
|---|---|---|
| Callee methods write only `pending_*`, never `state_*` | R14, R14a, R14b (single-writer); R_FV05 (no `next_` in callee) | ✅ Enforced |
| `@update_once` reads `state_*`, writes `pending_*`/`next_*` | R15, R16, R17 (writer/reader tracking) | ✅ Enforced |
| `@update_ff` is the sole writer of `state_*` | R14 single-writer; R_FV08 (pure `@update_ff`) | ✅ Enforced |
| `@update_ff` runs before `@update_once` (CL schedule) | (Timing invariant, not a static property) | N/A — not statically checkable |
| `cfg_*` params are immutable | R_FV06 | ✅ Enforced |
| State arrays pre-allocated with explicit size | R_FV07, R_FV11 | ✅ Enforced |
| `pending_*` cleared by the *last consumer* (Layer 4 or Layer 5, not both) | **No rule** | ❌ Gap — see §4.9 |
| Multi-`@update_ff` blocks cannot read each other's `<<=` results | **No rule** | ❌ Gap — see §4.10 |
| `@update_once` must declare inter-block constraints via `add_constraints` | **No rule** | ❌ Gap — see §4.11 |
| Pure helpers inlined by Z3 translator | R_FV08 permits; `cl_to_z3.py` inlines | ✅ Enforced + translated |
| `mk_bits(n)` for dynamic bit widths | R_FV12 allows; `rtl_to_z3.py` supports | ✅ Enforced + translated |

The `pymtl3-modeling` skill also documents the **inline StorageManager pending-ops buffer variant** (`pending_op_*` arrays applied in `@update_ff`). The StorageManager FV config [storage_manager_fv_config.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/storage_manager_fv_config.py) directly verifies this pattern with 11 array specs and 7 input mappings, so the FV tooling does cover the variant.

---

## 4. Identified Gaps

Gaps are grouped by category and assigned a severity:
- **HIGH** — blocks the tool's claimed scope or produces silently-incorrect results
- **MEDIUM** — narrows applicability or increases user burden
- **LOW** — documentation, ergonomics, or future-proofing

### 4.1 [HIGH] Skill Documentation Drift on fv-strict Rules

**Finding:** The skill's "Proposed fv-strict rules" table is out of sync with the implementation in three ways:

1. **R_FV11 and R_FV12 are not listed.** A user reading the skill will not know that `--fv-strict` also enforces constant array dimensions and constant construct-time initialization.
2. **R_FV08's "pure helper" nuance is not surfaced.** The skill says "no writes to `s.*`" but the implementation permits `s.*=` writes inside `s.method()` helpers called from `@update_ff` (the factored-transition pattern). Users following the skill's literal phrasing will avoid a pattern that is actually supported.
3. **R_FV09's description is incorrect.** The skill says R_FV09 "ignores suppressions"; the implementation actually forbids Z3 `If()` calls in CL source. Suppression-handling lives in the `CLChecker` orchestrator, not in R_FV09.

**Impact:** Users and LLM agents consuming the skill will mis-predict what `--fv-strict` accepts, leading to either over-conservative CL models or surprise failures.

**Recommendation:** Update `formal-equivalence-checking.md` §"Proposed fv-strict rules" to:
- Add rows for R_FV11 and R_FV12.
- Correct R_FV08 to distinguish plain helper functions (no `s.*` writes) from `s.method()` helpers called from `@update_ff` (state writes allowed).
- Correct R_FV09 to describe its actual behavior (forbid `z3.If()` calls); move the "ignore suppressions" property to a separate note about the `fv_strict=True` orchestrator behavior.

### 4.2 [HIGH] No Test Suite for the `fv_cl_rtl` Package

**Finding:** `Glob **/fv_cl_rtl/tests/**` returns **zero files**. The `fv_cl_rtl` package has no unit tests, integration tests, or regression tests. The only validation is the two example configs (`btb_fv_config.py`, `storage_manager_fv_config.py`) which are runnable but not asserted by any test harness.

By contrast, `cl_checker` has [run_tests.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/tests/run_tests.py) with a `TEST_CASES` dict mapping fixtures to expected/expected-absent rule violations.

**Impact:** Refactors to `prover.py` (1782 lines), `cl_to_z3.py`, or `rtl_to_z3.py` can silently break the prover. The 55 `NotImplementedError` paths (§4.6) and the ADR-0006 output-goal logic are particularly fragile. There is no regression net.

**Recommendation:** Add a `fv_cl_rtl/tests/` directory with at minimum:
- A `test_prover_smoke.py` that runs `prove_with_config()` on `btb_fv_config.py` and asserts `PROVEN`.
- A `test_counterexample.py` that constructs a deliberately-broken config and asserts the prover returns `COUNTEREXAMPLE` and emits a test file.
- A `test_translators.py` that asserts specific CL/RTL idioms (if/elif, for-range, BitStruct access, `mk_bits`, pure helper inlining) translate without `NotImplementedError`.
- A `test_schema.py` for `schemas_match()` and `find_extra_rtl_state()`.

### 4.3 [HIGH] Counterexample Test Generation Is Template-Only

**Finding:** ADR-0004 specifies that counterexamples should produce **runnable** Python tests with active assertions. The implementation in [prover.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/prover.py) lines 1651–1655 emits:

```python
# NOTE: This test is a template. Uncomment and adapt the
# input application and assertion code for your specific model.
# The raw counterexample values are preserved in comments above.
```

The generated assertions are commented out. The user must manually uncomment and adapt them.

**Impact:** ADR-0004's stated benefit — *"Developers can immediately run the test to reproduce the mismatch, without manual reconstruction"* — is not delivered. The value of automatic counterexample generation is largely forfeit.

**Recommendation:** Either:
- (Preferred) Implement the active-assertion generation per ADR-0004, decoding Z3 `Bool`/`BitVec`/`Array` models into Python value assignments and `assert cl.X == rtl.X` statements. The `ArraySpec` metadata already exists to reconstruct `entries[i][j].field` access patterns.
- (Lower effort) Update ADR-0004's status to reflect the template-only reality and document the manual step as required.

### 4.4 [MEDIUM] Level 1 Prover Skeleton Generator Not Implemented

**Finding:** The skill describes "Three Levels of Automation":
- **Level 1:** Prover skeleton generator — emits a per-module `prove_X.py` file with hand-written Z3 encoding scaffolding.
- **Level 2:** RTL-automated + CL-manual — `rtl_to_z3.py` translates RTL automatically; CL transition functions are hand-written.
- **Level 3:** Full automation via `--fv-strict` — both CL and RTL translated automatically via `prove_with_config()`.

The implementation provides Level 2 (via `prove_equivalence()` auto/manual mode) and Level 3 (via `prove_with_config()`). **Level 1 — a standalone skeleton generator that emits a per-module proof file — does not exist as a packaged tool.** The `deep-research-report_24337.md` and the skill both reference it, but no CLI subcommand or function produces a skeleton.

**Impact:** For modules that fail `--fv-strict` or whose CL is too complex for `cl_to_z3.py`, the only fallback is hand-writing a proof from scratch. A skeleton generator would lower the manual-encoding barrier.

**Recommendation:** Either implement a `fv_cl_rtl generate-skeleton --cl <file> --rtl <file>` CLI that emits a `prove_<module>.py` template with pre-filled state/schema boilerplate, or remove Level 1 from the skill's documentation and mark Level 2 as the lowest-automation tier.

### 4.5 [MEDIUM] Translation Coverage: 55 `NotImplementedError` Paths

**Finding:** A `Grep TODO|FIXME|XXX|HACK|NotImplementedError` across `fv_cl_rtl/` returns **55 lines** of `NotImplementedError`:

| File | Approx. Count | Examples of Unsupported Constructs |
|---|---|---|
| [rtl_to_z3.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/rtl_to_z3.py) | ~25 | `while` loops, impure function calls, list/dict ops, certain `@update` patterns, nested `s.ifc.msg.field @=` writes (ADR-0006 flags this as "to be discovered during implementation") |
| [cl_to_z3.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/cl_to_z3.py) | ~15 | Same family: `while`, comprehensions, dynamic dispatch, certain helper inlining edge cases |

The skill and ADR-0005 explicitly defer some builtins (`sorted`, `list`/`dict`/`set`/`tuple` constructors) as "not adding." But other paths — notably `min`, `max`, `abs`, `sum`, `enumerate`, `zip` — are listed in ADR-0005 Priority 1–3 as "to be added." It is unclear from the code alone which of these are now handled (ADR-0005 is dated the same day as the prover; the implementation status is not visible in the ADR).

**Impact:** CL models that pass `--fv-strict` can still fail at Z3 translation time. The user sees a `NotImplementedError` rather than a proof result. The failure mode is *loud* (not silent), so this is MEDIUM not HIGH, but it narrows the space of provable modules.

**Recommendation:**
- Audit which ADR-0005 builtins are now handled and update ADR-0005 with a "Status: Implemented / Deferred" column.
- For each remaining `NotImplementedError`, either implement the translation or add a clearer error message pointing to the fv-strict rule that should have caught the pattern (turning a translator crash into a cl_checker error).
- Add the unsupported-construct list to the skill's "Limitations" section so users know what to avoid.

### 4.6 [MEDIUM] No Liveness / Deadlock Property Checking

**Finding:** The prover verifies **safety** properties only: state equivalence, next-state equivalence, output equivalence, rdy equivalence, and state-invariant preservation (as antecedents). There is no mechanism to verify **liveness** properties:
- No deadlock-freedom proof (e.g., "the BTB always eventually accepts a request").
- No eventual-response proof (e.g., "every `alloc` eventually returns a valid index").
- No fair-progress proof (e.g., "no thread is starved indefinitely").

This gap was identified in the predecessor gaps report (Gap 3) and remains open. ADR-0002's "no new machinery" decision addresses pipeline *safety* equivalence, not liveness.

**Impact:** A CL model with a livelock bug (e.g., a flush that never completes) and an RTL that replicates the bug will both pass equivalence — the bug is "equivalent" but the spec is wrong. Liveness bugs in the RTL alone (e.g., an extra stall condition not in CL) would be caught by output/rdy equivalence only if they manifest combinationally; multi-cycle stalls may escape.

**Recommendation:** Liveness verification is a substantial scope expansion (Z3 alone is poor at liveness; typically requires IC3/PDR or bounded model checking with induction). Document this as an explicit non-goal of `fv_cl_rtl` in the skill, and recommend complementary simulation-based liveness checks (the `block_testplan/` directory already contains test plans). Do not attempt to add liveness to `prove_with_config()` without a separate ADR.

### 4.7 [MEDIUM] Refinement Mapping Not Exposed as a Config Field

**Finding:** The skill describes a three-case taxonomy of extra RTL state (output pipeline, state pipeline, redundant flags) and an abstraction-function + coupling-invariant mechanism for handling it. ADR-0002 decides that **no new machinery is needed** because `common_keys` intersection auto-excludes extra RTL state.

This works when the extra RTL state is *informationally equivalent* to CL state delayed by pipeline registers. It does **not** work when:
- The RTL maintains a redundant flag whose value is a *function* of shared state (e.g., `s.valid_dirty` mirroring `s.entries[i].valid`). The flag is excluded from `common_keys`, so its correctness is never checked. If the flag drifts from its defining function, the proof still passes.
- The abstraction function is non-trivial (e.g., RTL stores a compacted representation; CL stores a sparse one). `FVConfig` has no field to declare the abstraction.

**Impact:** The "redundant flags" case from the skill is not actually verified. Bugs in redundant-flag maintenance logic go uncaught.

**Recommendation:** Extend `FVConfig` with an optional `redundant_state_invariants` list (declarative, per ADR-0001's `implication` type) that asserts the redundant flag equals its defining function of shared state. Add this as a proof *goal* (negated), not an antecedent. Update ADR-0002 to note this exception to "no new machinery."

### 4.8 [MEDIUM] ADR-0003 Marked "Superseded" but Its `rdy_expr` Escape Hatch Is Still Referenced

**Finding:** ADR-0003 is marked `Status: Superseded by ADR-0006`. However, ADR-0006's "Consequences" section states: *"The fallback is a manual `rdy_expr`-style override in FVConfig (per ADR-0003's escape hatch)."* The `InputMapping` dataclass in [fv_config.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/fv_config.py) does not appear to expose an `rdy_expr` field (based on the summary review; the field is not in the documented dataclass fields: `cl_method`, `rtl_signals`, `method_args`).

**Impact:** When `cl_to_z3.py` cannot translate a CL `rdy()` function (e.g., complex multi-branch rdy), there is no documented config-level escape hatch. The user must either simplify the CL model or hand-patch the prover.

**Recommendation:** Either:
- Add `rdy_expr` (and a general `method_return_expr` for outputs) to `InputMapping`/`OutputMapping` as optional Z3-expression strings, and document the escape hatch in ADR-0006.
- Or update ADR-0006 to remove the reference to ADR-0003's escape hatch and state that complex rdy functions are unsupported (must be simplified).

### 4.9 [LOW] No Rule Enforces "Last Consumer Clears `pending_*`"

**Finding:** The `pymtl3-modeling` skill's CL 5-layer pattern includes a critical rule: *"`pending_*` must be cleared by the last consumer; if Layer 4 (`@update_once`) is the consumer, Layer 5 (`@update_ff`) MUST NOT touch `pending_*` written by Layer 1."* The skill documents this as "the #1 source of CL timing bugs" via the violation table.

`cl_checker` enforces single-writer (R14) and `@update_ff` purity (R_FV08), but **no rule verifies that `pending_*` is cleared by exactly one consumer in the correct schedule order.** A CL model where `@update_ff` clears a `pending_*` that Layer 1 wrote for Layer 4 will pass `--fv-strict` but silently drop operations (the skill's "Pending ops silently lost" violation).

**Impact:** The FV tool can prove equivalence for a CL model that has a latent timing bug. The bug only surfaces in simulation, not in formal verification (because the bug is in the CL *spec*, and the RTL faithfully replicates the buggy spec).

**Recommendation:** Add a new `cl_checker` rule (e.g., `R_FV13_pending_single_consumer`) that, for each `pending_*` variable, verifies:
1. Exactly one block clears it (either a specific `@update_once` block or the `@update_ff` block, not both).
2. If cleared by `@update_ff`, the `pending_*` is not read by any `@update_once` block (otherwise `@update_ff`'s early execution destroys it).
3. If cleared by `@update_once`, the `@update_ff` block does not reference it.

This is a static, intra-component check and fits the `cl_checker` architecture.

### 4.10 [LOW] No Rule Enforces "Multi-`@update_ff` Block Independence"

**Finding:** The `pymtl3-modeling` skill states: *"Multiple `@update_ff` blocks cannot read each other's `<<=` results. If CL's `@update_ff` is split into phases, RTL must merge them into a `@update` combinational chain."* This is because `@update_ff` execution order across blocks is undefined.

No `cl_checker` rule verifies this. A CL model with two `@update_ff` blocks where block B reads `s.reg` that block A writes via `<<=` in the same cycle will pass `--fv-strict` but exhibit non-deterministic behavior depending on the scheduler's block ordering.

**Impact:** Same as §4.9 — the FV tool can prove equivalence for a CL model with a latent non-determinism bug.

**Recommendation:** Add a `cl_checker` rule (e.g., `R_FV14_update_ff_independence`) that builds a write-read graph across `@update_ff` blocks and flags any cross-block `<<=`→read dependency within the same cycle. This is a standard dataflow analysis.

### 4.11 [LOW] No Rule Verifies `add_constraints` Presence for `@update_once` Caller Blocks

**Finding:** The `pymtl3-modeling` skill's CL 5-layer pattern requires each `@update_once` block that calls an external interface to declare `add_constraints(...)` ordering constraints. Without them, interface call order is non-deterministic.

No `cl_checker` rule verifies that a `CallerIfcCL` call inside an `@update_once` block has a corresponding constraint entry. R17 tracks caller/callee relationships but does not enforce constraint declaration.

**Impact:** Non-deterministic interface call ordering in CL, which can mask or create bugs that the FV tool then proves "equivalent" to a similarly-non-deterministic RTL.

**Recommendation:** Add a `cl_checker` rule that flags `CallerIfcCL` calls inside `@update_once` blocks that lack a matching `U(block) < M(callee)` or `M(callee) < U(block)` constraint. Lower priority than §4.9 and §4.10 because the symptom is more often a test flake than a silent proof pass.

### 4.12 [LOW] Skill Does Not Reference the Six ADRs

**Finding:** The `formal-equivalence-checking.md` skill documents the *what* (FVConfig format, output mappings, refinement mapping, LRU invariant) but does not link to the six ADRs that document the *why*:
- ADR-0001: why invariants are declarative
- ADR-0002: why pipeline verification needs no new machinery
- ADR-0003: (superseded) why handshake equivalence was originally an assumption
- ADR-0004: why counterexamples are runnable tests
- ADR-0005: which CL builtins are translatable
- ADR-0006: why outputs/rdy are goals, not assumptions

A user/LLM reading only the skill has no path to the design rationale.

**Impact:** Low — the ADRs are discoverable via the `docs/changes/fv_changes/` directory. But the skill is the primary entry point for LLM agents, and omitting ADR references means agents miss the rationale when making edge-case decisions.

**Recommendation:** Add a "Design Rationale" section to the skill with links to each ADR. One paragraph per ADR summarizing the decision.

---

## 5. Verification Scope: What the Tool Does and Does Not Claim

To prevent the gaps above from being read as "the tool is broken," this section makes the tool's scope explicit.

### 5.1 In Scope (and Well-Implemented)

- **One-step state equivalence** for CL↔RTL pairs with shared state schema.
- **Next-state equivalence** over `common_keys` intersection (auto-excludes extra RTL pipeline state).
- **Output equivalence** for three categories: combinational reads, SendIfcRTL `val`/`msg`, status mirrors (ADR-0006).
- **rdy equivalence** as a proof goal (module-driven `recv.rdy` only; consumer-driven `send.rdy` is a free input).
- **val consistency** as an assumption (both models see the same input transaction).
- **Declarative state invariants**: `permutation`, `linked_list`, `range`, `implication` (ADR-0001).
- **Pre-proof gates**: `--fv-strict` static check + Verilog synthesis check.
- **Counterexample extraction** (raw Z3 model values; test-skeleton generation is partial — §4.3).
- **Config-driven extensibility**: adding a new module requires only a new `*_fv_config.py` file, no prover code changes.

### 5.2 Explicitly Out of Scope (Per ADRs)

- **Liveness / deadlock freedom** (§4.6).
- **Pipeline register internal correctness** (ADR-0002: pipeline registers are excluded; their correctness is inferred from shared-state matching).
- **Verification of CL model correctness vs. an external spec** (the CL model is the golden reference; if the CL is wrong, the proof is meaningless — ADR-0002 "Negative" consequence).

### 5.3 Implicitly Out of Scope (Not Documented)

- **Multi-cycle input protocols** (e.g., a request that takes 2 cycles to assert). The current `InputMapping` assumes single-cycle val/rdy.
- **Parameterized verification across array sizes** (the config fixes one parameterization; verifying `cfg_assoc ∈ {2,4,8}` requires three separate proof runs).
- **Compositional / hierarchical verification** (each `prove_with_config` call covers one module; no assume-guarantee reasoning across module boundaries).

These should be documented in the skill's "Limitations" section.

---

## 6. Recommendations Summary

Prioritized closure plan for the 12 gaps:

| # | Gap | Severity | Effort | Action |
|---|---|---|---|---|
| 4.1 | Skill doc drift (R_FV11/R_FV12, R_FV08 nuance, R_FV09 wrong) | HIGH | Low | Edit `formal-equivalence-checking.md` |
| 4.2 | No `fv_cl_rtl` test suite | HIGH | Medium | Add `fv_cl_rtl/tests/` with smoke, counterexample, translator, schema tests |
| 4.3 | Counterexample test is template-only | HIGH | Medium | Implement active-assertion generation per ADR-0004, or downgrade ADR-0004 status |
| 4.5 | 55 `NotImplementedError` paths | MEDIUM | High | Audit per ADR-0005; either implement or improve error messages; document limits in skill |
| 4.4 | Level 1 skeleton generator missing | MEDIUM | Medium | Implement `generate-skeleton` CLI, or remove Level 1 from skill |
| 4.6 | No liveness checking | MEDIUM | N/A | Document as explicit non-goal; do not implement without separate ADR |
| 4.7 | Refinement mapping not exposed | MEDIUM | Medium | Add `redundant_state_invariants` to FVConfig; update ADR-0002 |
| 4.8 | `rdy_expr` escape hatch referenced but not implemented | MEDIUM | Low | Add `rdy_expr`/`method_return_expr` fields, or remove the ADR-0006 reference |
| 4.9 | No "last consumer clears `pending_*`" rule | LOW | Medium | Add `R_FV13` to `cl_checker` |
| 4.10 | No multi-`@update_ff` independence rule | LOW | Medium | Add `R_FV14` to `cl_checker` |
| 4.11 | No `add_constraints` presence rule | LOW | Low | Add `R_FV15` to `cl_checker` |
| 4.12 | Skill does not reference ADRs | LOW | Low | Add "Design Rationale" section to skill |

### Suggested Closure Order

1. **Quick wins (LOW effort, HIGH/LOW severity):** §4.1, §4.12, §4.8 — documentation edits that align the skill with reality.
2. **Test infrastructure:** §4.2 — unblocks all future refactoring.
3. **Counterexample quality:** §4.3 — delivers ADR-0004's promised value.
4. **Translation audit:** §4.5 — systematic triage of `NotImplementedError` paths.
5. **New cl_checker rules:** §4.9, §4.10, §4.11 — close the CL-spec-correctness gaps that FV cannot catch.
6. **Scope expansions (defer):** §4.4, §4.6, §4.7 — require ADRs and significant design work.

---

## 7. Conclusion

The `fv_cl_rtl` + `cl_checker` stack is a credible formal verification framework for PyMTL3 CL↔RTL equivalence. Its strongest points are:

- **Config-driven extensibility** — new modules need only a new `*_fv_config.py`.
- **Sound proof structure** (ADR-0006) — outputs/rdy as goals, val as assumption, invariants as antecedents.
- **Declarative invariants** (ADR-0001) — no per-module Python code for common invariant patterns.
- **Pipeline auto-exclusion** (ADR-0002) — `common_keys` intersection elegantly handles extra RTL state.

Its weakest points are:

- **No test suite** for the FV tool itself (§4.2).
- **Skill documentation drift** that misleads users about what `--fv-strict` enforces (§4.1).
- **Counterexample generation stops short of runnable** (§4.3).
- **Translation coverage holes** that surface as `NotImplementedError` rather than proof results (§4.5).
- **No enforcement of CL-spec timing invariants** that the FV tool relies on the CL model satisfying (§4.9–§4.11).

Closing the HIGH-severity gaps (§4.1–§4.3) would bring the tool's reality into alignment with its documented scope. Closing the MEDIUM gaps (§4.4–§4.8) would expand its applicability to modules that currently fall back to manual encoding. The LOW gaps (§4.9–§4.12) are quality-of-life improvements that protect against the FV tool proving "equivalent" two models that share the same latent bug.

---

## Appendix A: Files Reviewed

### Primary Targets (`fv_cl_rtl/`)
- [auto/__init__.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/__init__.py)
- [auto/prover.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/prover.py) (1782 lines)
- [auto/fv_config.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/fv_config.py) (240 lines)
- [auto/schema.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/schema.py) (82 lines)
- [auto/cl_to_z3.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/cl_to_z3.py)
- [auto/rtl_to_z3.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/rtl_to_z3.py)
- [auto/btb_fv_config.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/btb_fv_config.py)
- [auto/storage_manager_fv_config.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/auto/storage_manager_fv_config.py)
- [deep-research-report_24337.md](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/fv_cl_rtl/deep-research-report_24337.md)

### Related Targets (`cl_checker/`)
- [CONTEXT.md](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/CONTEXT.md)
- [spec.md](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/spec.md)
- [checker.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/checker.py)
- [__main__.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/__main__.py)
- [rules/fv_strict.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/fv_strict.py)
- [rules/r_fv08_pure_update_ff.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/r_fv08_pure_update_ff.py)
- [rules/r_fv09_no_z3_if_call.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/r_fv09_no_z3_if_call.py)
- [rules/r_fv10_permutation_array_invariant.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/r_fv10_permutation_array_invariant.py)
- [rules/r_fv11_array_const_dim.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/r_fv11_array_const_dim.py)
- [rules/r_fv12_init_const.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/rules/r_fv12_init_const.py)
- [tests/run_tests.py](file:///home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker/tests/run_tests.py)

### Skill Files (Review Criteria)
- [.trae/skills/RTL-designer/formal-equivalence-checking.md](file:///home/cp/gem5/.trae/skills/RTL-designer/formal-equivalence-checking.md)
- [.trae/skills/RTL-designer/SKILL.md](file:///home/cp/gem5/.trae/skills/RTL-designer/SKILL.md)
- [.trae/skills/pymtl3-modeling/SKILL.md](file:///home/cp/gem5/.trae/skills/pymtl3-modeling/SKILL.md)

### ADRs (Design Rationale)
- [0001-declarative-state-invariants.md](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0001-declarative-state-invariants.md)
- [0002-pipeline-verification-no-new-machinery.md](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0002-pipeline-verification-no-new-machinery.md)
- [0003-handshake-equivalence.md](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0003-handshake-equivalence.md) (Superseded)
- [0004-runnable-counterexample-tests.md](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0004-runnable-counterexample-tests.md)
- [0005-cl-translator-builtins.md](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0005-cl-translator-builtins.md)
- [0006-output-verification-as-goal.md](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/adr/0006-output-verification-as-goal.md)
- [docs/changes/fv_changes/CONTEXT.md](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_changes/CONTEXT.md)

### Predecessor Report
- [docs/changes/fv_cl_rtl_gaps_report.md](file:///home/cp/gem5/src/cpu/pyo3/docs/changes/fv_cl_rtl_gaps_report.md) (2026-06-24)

## Appendix B: fv-strict Rule Coverage Matrix

| Rule | Skill Documents? | Implementation Matches Skill? | Notes |
|---|---|---|---|
| R_FV01 (no `while`) | ✅ | ✅ | Also flags `while` in all contexts |
| R_FV02 (range constant bound) | ✅ | ✅ | |
| R_FV03 (no `.pop()`) | ✅ | ✅ | |
| R_FV04 (no comprehensions) | ✅ | ✅ | |
| R_FV05 (no `next_` in callee) | ✅ | ✅ | |
| R_FV06 (`cfg_` immutable) | ✅ | ✅ | |
| R_FV07 (state array sized) | ✅ | ✅ | |
| R_FV08 (pure `@update_ff`) | ✅ | ⚠️ Partial mismatch | Skill says "no `s.*` writes"; impl allows `s.*=` in `s.method()` helpers (factored transition) |
| R_FV09 (ignore suppressions) | ✅ | ❌ Mismatch | Skill describes suppression-ignoring; impl actually forbids `z3.If()` calls. Suppression handling is in the orchestrator. |
| R_FV10 (permutation array invariant) | ✅ | ✅ | |
| R_FV11 (array const dim) | ❌ Not in skill | N/A | Undocumented rule |
| R_FV12 (init const) | ❌ Not in skill | N/A | Undocumented rule; supports `# cl_check: const_func` annotation |
