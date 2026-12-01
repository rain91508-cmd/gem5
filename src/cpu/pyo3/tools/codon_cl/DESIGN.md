# Codon-compiled PyMTL3 interpretation — ruled design

Status: Grills 1–14 ruled 2026-11-29. Generator BUILT and proven on the
demo 2026-11-29 (user's go-ahead): `gen_engine.py` elaborates
PulseAccumCL and emits `gen_engine.codon` (182 lines) + `fields.json`;
Codon compiles it to `libgenengine.so`; `gen_tb.py` differential PASSES
(post-reset full-state checkpoint + per-push output and full-state
compares, wrap case included), standalone mode (compare OFF) passes,
two instances at nbits=8/4 run independently from one `.so`, and a
field-table poke (100 then push 5 → 105) verifies the write path.
Tick rate on the demo: ~3.8–4.4M/s generated engine vs ~0.53–0.57M/s
PyMTL3 in the same runs (~7–8x, per-tick fixed costs dominate at this
size; whss5 load varies between runs).

Generator v2 (2026-11-30, user-directed "fix all identified issue on
the translator side"): the full frontier the FTQ first contact exposed
is implemented — hierarchy mirroring with recursive subcomponents
(Grill 2), CallerIfcCL → direct subcomponent method calls, white-box
subcomponent chains, per-thread/container fields (Grill 6), dataclass
mirroring with Optional payloads, construct-local helper extraction
(Grill 8), and the clk/reset net-writer kernel classification. On the
real FTQCL the report went 53 → 51 (clk/reset fix) → **2 problems,
both model-side**: a try/except in `pop_head_method` (ftq_cl.py:552–
562) and a reset-coverage hole the v2 check caught that v1 missed —
`_state_perf_ftq_term_no_target` is `+=`-written by `up_ftq` but never
assigned in its reset arm, unlike every sibling perf counter (a real
model bug, the model's call to fix). With those two fixed in a scratch
copy only (repo untouched), FTQ generates a 4,274-line engine that
Codon builds cleanly, and a lockstep differential against PyMTL3
passes: post-reset checkpoint, insert / bac_to_ftq insert (including
a `bb_idx=None` entry) / pop_head / squash, comparing size, fullness,
SM head/tail/count, and the full peek head entry each step.
Reconfiguration is verified separately: `eng_configure(4, 1)` makes
the engine fill at 4 entries, matching a 4-entry PyMTL3 model.
Remaining NOT_IMPLEMENTED gaps (all reported as located diagnostics,
exercised by the `accum_bad2.py` fixture): BitsN-typed fields, dict-
typed state fields, module-level (non-closure) helper functions, and
f-strings in print position.

v2 judgment calls, named per practice:
- Root scalar parameters are **runtime bindings**, never folded into
  generated code: the elaborated defaults are only create-time
  defaults that `eng_configure` may override (Grill 7b). A sub-plan's
  literal bindings fold only when they trace to construct constants
  or the sub's own signature defaults; a parent-param passthrough
  (`cfg_depth=cfg_ftq_entries`) stays a runtime expression. (The
  first v2 build folded root defaults — the demo's post-reset
  checkpoint caught `_cfg_nbits` stuck at the default 32 under an
  nbits=8 configure.)
- Dataclass field types are refined by constructor/attribute write
  flows, because annotations can lie: `FTQHeadEntry.ft_bb_idx` is
  annotated `int` but holds `None` for entries with no BB row (the
  model's own roundtrip test proves it), so the mirror types it
  `Optional[int]`; the annotation is only the starting evidence.
- The field table (Grill 11) is int-only: str/float leaves (config
  tags, tap labels) get no leaf — they are not per-tick checkable
  state in this ABI.
- Reset coverage counts AugAssign (`+=`) writes as writes; v1
  counted only direct assignments and missed the FTQ perf counter
  above.

Generator judgment calls, named per practice:
- Reset coverage (14) is defined over fields written by @update_ff
  blocks. Fields written only by @update_once/methods are combinational
  staging (re-derived/consumed each cycle, validity carried by valid
  flags) and are not coverage-required.
- The first coverage implementation had a hole: it walked the whole
  `if s.reset:` node, so elif/else arms (which run when reset is NOT
  asserted) counted as reset assignments. A negative test (reset arm
  gutted) exposed it; fixed to walk only the true arm, after which the
  generator refuses the gutted model naming `_state_count`.
- Extracted bodies pass through `ast.unparse`, which normalizes
  redundant parentheses per Python precedence; Codon shares Python's
  precedence, and the differential (including the masking/wrap case)
  confirms the emitted form is semantically identical.
Scope of the build: CL only (Grill 13); RTL remains the TODO.

## Premise (Grill 1)

The model is authored and maintained **only** in PyMTL3 terms. Elaboration
stays in CPython/PyMTL3. Codon compiles only the interpretation part:
the tick loop, the schedules, block bodies, methods, and reachable helpers —
**mechanically lowered per design** at elaboration time (option b). The
lowering machinery is an **extractor + seam rewriter** (AST-based, reusing
PyMTL3's own block parse), not a general AST→Codon compiler: for CL bodies
in the restricted dialect, most text passes through; the rewrites are the
enumerated PyMTL3 seams (root `s` rebinding, Bits/bitstruct ops, interface
call resolution, print/assert/raise).

## Rulings

1. **Lowering (b).** Per-design mechanical lowering; extractor + seam
   rewriter. No hand transcription; the PyMTL3 model is the only source
   of truth.
2. **State layout (a).** Mirror the hierarchy: one generated Codon class
   per PyMTL3 component class; instances nest as fields; attribute paths
   survive with only the root `s` rebound.
3. **Bits (a).** `BitsN` → `UInt[N]` for **every** N (Codon `Int[N]`/
   `UInt[N]` are LLVM arbitrary-width ints; probe-verified on whss5:
   128-bit wrap arithmetic, 512-bit shifts, truncating conversion,
   sign-extension). No generator masks for Bits fields — truncation is
   the type's conversion behavior. Plain-`int` fields → `Int[64]`.
4. **Methods (a).** Methods stay methods: callee methods become Codon
   methods on the mirrored class; caller-interface calls are rewritten to
   direct calls on the bound instance (bindings from elaboration);
   `rdy()` stays a separate method. TB-facing methods get generated
   `@export` wrappers.
5. **Bitstructs (a).** A bitstruct is its packed `UInt[total_width]`
   (its actual PyMTL3 identity). Field reads → shift/mask; field writes →
   mask-and-insert read-modify-write, offsets from elaboration.
6. **Containers (a).** `List`→`List`, `Dict`→`Dict` 1:1, element types
   restricted to scalars / `UInt[N]` / mirrored classes. Block code whose
   result depends on dict iteration order is out of the dialect.
7. **Parameters (b).** Scalar parameters are runtime fields set via a
   generated configure export (one engine serves all scalar configs of a
   design). Widths and class shapes are baked (forced by the type
   system). The generator must catch a parameter that secretly shapes a
   type and bake it.
8. **Helpers (a).** Module-level helper functions reachable from block
   bodies are extracted transitively, if pure over dialect types. An
   impure / out-of-dialect reachable function is a **generation error
   naming the call site** — never a silent bridge fallback.
9. **Instances (a).** Handle-based: a create/configure export returns an
   opaque handle; every export takes the handle first. One `.so` hosts
   any number of instances of its design.
10. **Qualification (a, amended).** A generated lockstep differential
    harness (PyMTL3 vs engine, same TB stimulus) qualifies an engine:
    TB-visible outputs compared every tick, full state at checkpoints
    and end of run, plus a mandatory checkpoint immediately after reset
    (see 14). Qualified engines run standalone; lockstep remains a debug
    mode. **User amendment: the compare is enable/disable via an option**
    — same stimulus runs with compare on or off, no artifact change.
11. **TB state access (a).** The generator enumerates a field table
    (path → ID, width, container addressing) and exports generic
    read/write-by-ID (wide values in 64-bit words). The generated TB
    shim resolves white-box attribute paths to IDs, so existing TBs run
    unchanged; the differential's state compare walks the same table.
12. **print/assert/raise (a, amended).** All three are preserved and
    rewritten. **User amendment: print enablement is controlled
    explicitly by the model** (a model-level flag on the ordinary
    state/parameter path). The generator has no print flag of its own
    and strips nothing.
13. **Scope (b, phased — user amendment).** CL + RTL are both in scope.
    **CL is the first implementation step; RTL (double-buffered signals,
    real flip schedule) is a recorded TODO**, not part of the first build.
14. **Initialization (a′ — user's proposal).** Strict reset
    initialization: **no construct()-state snapshot**. The dialect
    requires every state field to be assigned in some reset branch; the
    generator runs a coverage check and refuses with uncovered fields
    named. Reset on the engine is the model's own schedule run with
    reset asserted (PyMTL3 semantics: reset does not restore
    construct-time values). Non-computable preload data (e.g. file
    images) enters via TB field-table writes (11), not via create/reset.
    Rationale: a snapshot is per-elaboration data and cannot cover
    runtime-parameter-dependent initial state (7); reset code reads
    runtime parameters naturally.

## Dialect summary (what a compilable CL model may use)

- State: scalars (`int`, `bool`, `float`), `BitsN`, bitstructs, `List`/
  `Dict` per (6), nested component instances per (2). All state fields
  assigned under reset (14).
- Blocks: `@update_once` / `@update_ff` (CL semantics, plain assignment),
  callee/caller methods per (4). RTL `@update` blocks: TODO (13).
- Bodies: ordinary arithmetic/control flow; Bits ops rewritten per (3);
  helper calls per (8); print/assert/raise per (12). No dict-iteration-
  order dependence (6); no dynamic toolkit (getattr, lambda rebinding,
  dict-shaped state).

## Diagnostics (added 2026-11-29, user's request)

The generator collects ALL translation problems (never fails on the
first) and prints a report (also written to `gen_report.txt`); any
problem refuses generation with exit code 2. Each entry carries the
category, model file:line range, the enclosing construct, the
offending source text, and a concrete fix or the DESIGN.md ruling it
comes from. Categories:

- `OUT_OF_DIALECT` — the model must change (getattr/dynamic calls,
  lambdas in bodies, try/global/yield, reset-coverage violations).
- `NOT_IMPLEMENTED` — legal per the rulings, a gap in this build of
  the generator (Bits fields, containers, helper extraction,
  subcomponent chains, f-string rewriting).
- `ERROR` — dangling references (unknown `s.<attr>`, unbound
  interface method) and PyMTL3 elaboration failure, which is caught
  and wrapped as a diagnostic (with PyMTL3's own file:line report)
  instead of crashing the generator; the AST-only checks still run,
  so a model that fails elaboration gets its other problems reported
  too.

Emission is per-statement and produces `gen_engine.map.json`
(generated line → model file:line + construct) for tracing Codon
compiler errors back to the model. Verified: clean demo reports
0 problems; the reset-gutted model reports the uncovered field with
its write site and the existing reset arms; a kitchen-sink fixture
(`accum_bad2.py`, six planted problems) reports all six plus the
elaboration failure. One bug found by this testing: synthesized
lambda-rdy `Return` nodes carried no source location and crashed
the line-map emitter — an earlier run masked it by testing against
a stale `.so`; fixed (location borrowed from the lambda) and the
clean path re-verified end-to-end against a freshly built engine.

## Full-sweep fix program (2026-11-30)

The generator ran over all 56 CL component classes in `o3/`:
1,588 unique problems (2 models clean, 7 models masked by 4
generator crash sites). The user directed a category-by-category
grill program. Translator bugs (the crash sites, inherited-block
schedule identification, undetermined list element types) need no
ruling and are fixed as found.

**Sweep Grill 1 — plain class methods: ruled (a), landed.**
Plain class methods are invisible to Grill 8's closure extraction,
so every `s._helper()` call errored and the failures cascaded.
Ruled: the translator extracts plain class methods as helpers
under the same purity rule as closures, and `method=` bindings to
them resolve the same way. Landed in the generator:

- Reachability promotion: a class-level method (own class or
  inherited) becomes a helper only when interpretation code
  reaches it — an `s.<name>()` call, an interface binding, or a
  construct alias — so TB-only methods (line_trace) are never
  analyzed. Impure bodies draw the usual diagnostics.
- Inheritance: qualifying base classes (same package tree)
  contribute candidates, class-level blocks, and constants; a
  construct that delegates via `super().construct(...)` merges
  the base's construct statements (ReadOperandBaseCL pattern).
  Adopted nodes carry their defining file/line for diagnostics
  and the line map. Body name resolution unions the modules of
  the class and its bases.
- `method=s._foo` resolves as a method binding.
- Construct assignments nested in compound statements
  (if/for/while/try) register fields and wiring like top-level
  ones (config-dependent field initialization).
- Factory bindings: `method=_make_foo(args)` resolves to the
  closure the construct-local factory returns, with the factory's
  parameters substituted by the call-site arguments (constants
  and plain names only). Judgment call, recorded: factories were
  counted in this cluster's 72 `method=` rejections when posed,
  so they were landed with it; a factory whose capture is not a
  constant or plain name keeps the rejection diagnostic.
- Robustness: inference and schedule building no longer crash on
  missing interfaces, closures, or a half-elaborated instance;
  the scanner owns those diagnostics.

Verified: ROB 68→6, GshareV2 55→6, BimodalV2 43→10, DTLBProbe
32→9, LQCore 135→36, SQStore 122→36, LSQParent 453→159 raw
problems; demo and FTQ differentials still pass; bad2 reports
exactly its planted problems. Re-sweep: 1,185 unique problems,
4 models clean (CacheCtrlCL, StoreSetCL, PL2CacheCL,
TlbiControllerCL), 0 generator crashes — every model now shows
its real surface. Remaining queue, in order: literal-name
introspection (getattr/hasattr/isinstance), unknown-name
residual, module-level helpers, comprehensions, callable config
fields + in-body imports, try/except.

**Sweep Grill 2 — literal-name introspection: ruled by the user
in a sharpened form, partially landed.** The user's ruling:
getattr should not exist in the first place — the model is
static, so the field either exists or it does not; validate each
site, turn the existing ones into direct accesses, and bring the
actually-missing ones back for a joint review. All 246 unique
getattr/hasattr sites were validated against the target's static
type (validator: validate_getattr.py). Verdicts: 44 proven to
exist on a mirrored dataclass/component; the rest group into the
patterns below, which await the user's rulings.

Landed (the proven-exists half): Inference resolves a
literal-name getattr/hasattr when the target's type is a mirrored
dataclass — field present → direct access (hasattr → True);
field absent → hasattr is False, and getattr becomes its default
expression (a dataclass's attribute surface is closed, so absence
is a proof, not a guess). Component targets resolve only the
present case: a component's surface is open (pattern A below), so
absence proves nothing there. The Scanner exempts a site only if
it resolves under every signature its body is emitted with; the
Rewriter rewrites with the same environment discipline, so
exemption and rewriting agree. Supporting translator work: the
structural pass counts a non-defaulted getattr name as coverage
evidence (it asserts presence like a direct access; a defaulted
name and hasattr names are not evidence); calling one's own
callee method from a block now records argument types on the
method signature; plain classes whose attribute surface is
exactly their annotated fields (FUAllocReq's shape) register as
mirror dataclasses. Optional targets stay unresolved — their
default is the empty-slot value, a separate question (pattern C).
Verified on a purpose-built fixture (all four rewrite forms,
compiled engine returns the Python values), demo and FTQ
differentials pass, bad2's getattr plant — `getattr(s,
"_pending_valid")` on a field that exists — now resolves, so
bad2 reports its 4 remaining plants. Re-sweep: 1,185 → 1,115
unique problems (35 introspection sites and their 35 shadow
unknown-name errors cleared; WriteBackCL 52 → 18 raw), 4 models
clean, 0 crashes.

The go-over list (A ruled + landed; B–F awaiting ruling):
- A. Parent-injected back-references: `_sb_ref` (int_iq_cl.py:
  1229, mem_iq_cl.py:1240), `_iq_parent_ref` (dispatch_cl.py:
  953) — set on children post-construct by IEW via
  object.__setattr__ (iew_cl.py:342, 350), never declared.
  RULED (a) 2026-11-30: translator-side. ModelInfo records each
  construct `object.__setattr__(child, "name", s.<ref>)` (direct
  s-chain target, or a loop variable over a tuple of s-chains)
  as a back-reference declaration; once the subtree exists the
  declaring plan resolves it — the child's plan gains the field,
  typed as the target component, declared `Optional[Target]`
  and initialized None; the wiring assignment is emitted in the
  declaring plan's _init_state at the setattr statement's
  position (NOT __init__: _init_state re-creates the
  subcomponents, so __init__-time wiring is discarded — caught
  by the fixture's value test). Reads resolve as direct
  accesses (present-case introspection, _attr_type, chain
  validation all consult plan.backref_fields). Plans are shared
  by class key, so the field rides every plan of the class and
  simply stays None where no parent injects it — the value the
  Python getattr default yields there; a standalone child with
  no injecting parent anywhere still refuses generation.
  Verified: purpose-built fixture (loop + unwired child) —
  wired read 42 for score 41, unwired −1; demo DIFFERENTIAL
  PASS; scratch FTQ 0 problems + DIFFERENTIAL PASS; real FTQ
  still exactly its 2 model-side problems; bad2 4; reset-gutted
  1. No model files changed. Re-sweep: IEWCL 1655→1643 and
  O3CoreCL 1769→1757 raw (−12 each; the sites resolve in the
  aggregate trees, zero _sb_ref/_iq_parent_ref entries left in
  IEWCL's report); standalone IntIQCL/MemIQCL/DispatchCL
  unchanged (17/8/59) — as roots no parent injects, so their
  sites stay flagged, by design; unique total unchanged at
  1,115 for the same reason; no other class moved.
- B. `hasattr(req, "operoperands_data")` (fu_pool_cl.py:1252):
  the name exists on no class; the guard is permanently False.
  RULED (a) 2026-11-30: fix the model. Landed the same day —
  the dead arm is deleted, the line is now `_od =
  req.operands_data` (fu_pool_cl.py, 1 insertion / 5 deletions;
  the first model-file change of this program, at the user's
  direction). Verified: FUPool block tests 63 passed, and with
  BGE_DEBUG=1 the debug block actually executes (23 EXE_DBG
  lines) and still passes — the new line reads exactly the
  field the old else-arm always read. FUPoolCL generation:
  775 → 715 raw problems, zero operoperands entries left (the
  enclosing execute body is replicated per FU type, so one
  site accounted for ~60 entries). Uncommitted, with the rest
  of the codon_cl working tree.
- C. Optional[DynInstDecodeRename] targets (15 sites, decode/
  rename): the fd_/dr_/ri_ fields exist; the getattr default is
  the None-slot value. RULED (b) 2026-11-30: rewrite the sites
  in the model. Landed the same day for 14 of the 15 — every
  field verified declared on the target's dataclass
  (fd_* in fetch_decode_ifc.py, dr_* in decode_rename_ifc.py,
  robhi_strictly_ordered in commit_rob_ifc.py:672), and at
  every site the target is provably non-None in flow (an
  explicit `is not None` guard, an `inst is None: break` just
  above, or direct dereferences of the same object in
  neighboring lines), so each site became a plain direct
  access — no conditional form was needed anywhere. Sites:
  decode_cl.py ×10, rename_cl.py ×3, commit_cl.py ×1 (the
  commit site is the same pattern on ROBHeadInst). Verified:
  Decode+Rename+Commit block tests 319 passed; generation
  DecodeCL 56→36, RenameCL 29→23, CommitCL 16→14 (each site
  had carried exactly 2 problem entries). HELD BACK, not
  rewritten: rename_cl.py:819 reads
  `ri_inst_branch_confidence_high` from dr_inst — that name
  is a field of the OUTPUT dataclass (rename_types.py:93),
  not of DynInstDecodeRename, and nothing anywhere produces
  a branch-confidence value on the decode→rename path, so
  the getattr yields False permanently; it is a pattern-B
  fact pattern inside C's list and awaits its own ruling
  (posed with the C landing report). RESOLVED 2026-11-30:
  the user first ruled tie-to-False with a TODO that the
  signal should come from BAC; landing it broke one Rename
  block test (95 passed / 1 failed) — the ADR 0005 test
  test_cond_branch_high_confidence_skips_save injects the
  value by dynamically attaching the attribute to a
  DynInstDecodeRename instance and driving the convert path,
  a channel the earlier "nothing produces it" report had
  missed (corrected on the record). The user then ruled
  (3): the field is now DECLARED on DynInstDecodeRename
  (decode_rename_ifc.py, `ri_inst_branch_confidence_high:
  bool = False`, with to_dict/from_dict entries and the BAC
  TODO in the comment), and the convert reads it directly.
  The test's poke now sets a declared field; in the
  integrated model the value remains False everywhere until
  BAC is plumbed. Verified: Decode+Rename+Commit block
  tests 319 passed; RenameCL generation 21 (the site's 2
  entries gone), DecodeCL unchanged at 36.
- D. Wiring probes (14 sites, read_operand_base_cl):
  getattr/hasattr on caller ports' `.method` — "is this optional
  callee connected" — connectivity is static per design.
  RESOLVED 2026-11-30: posed as translator-fold (a) vs
  model-side explicit state (b) vs leave (c). The user asked
  whether the interface is always connected; the answer given
  (yes in IEW, mocks in tests) was WRONG on the test half —
  several ReadOperand tests run the ports unwired and depend
  on the probe's skip. The user first ruled (b′) delete the
  probes; landing it broke 39 tests (baseline 63 passed),
  the edit was reverted, the premise corrected on the record,
  and D re-posed. The user then ruled: update the block
  tests. Landed: the probes are deleted from
  read_operand_base_cl.py (csr_read, read_triggers,
  completion_done now called directly), and the three
  ReadOperand conftest factories (base/Int/Mem) now always
  attach mocks for all three ports. Verified: ReadOperand
  43 + Int 14 + Mem 6 = 63 passed (same totals as the
  pre-change baseline), IEW 113 passed; generation
  ReadOperandIntCL 95→79, ReadOperandMemCL 96→80, IEWCL raw
  1643→1503. NOT covered by this ruling: the same probe shape
  in commit_cl.py (_csr_read_value) and csr_file_cl.py
  (fflags_arch_read, instret_count_read), whose unwired arms
  return semantically real defaults in standalone Commit /
  CSRFile tests — a separate question, not posed.
- E. Computed names (10 sites, icache_v2_cl.py:519–528): an
  isinstance branch picks a `flush_req_`/`icache_req_` prefix;
  all ten suffixed fields exist on both request dataclasses.
  RESOLVED 2026-11-30: the user ruled (a) model-side. The
  helper now splits on the isinstance it already had: the
  ICacheFlushReq arm builds ITLBReq from req.flush_req_*
  fields, the other from req.icache_req_* — every field
  named directly, no string arithmetic. Verified: ICache 63
  + ICacheV2 27 block tests passed; ICacheV2CL generation
  31→11 (exactly the 10 sites' 2 entries each).
- F. The pyisa Instruction (~150 sites): `req.inst` is a live
  pyisa object — per fu_operand_ifc's own doc, NOT a mirrored
  dataclass — whose attributes pyisa populates per category, so
  the defaults are semantically real there; the object cannot
  cross into an engine at all (the same wall as inst.compute()).
  RULED (a) 2026-11-30 + F1 LANDED (model-side materialization):
  new o3/interfaces/inst_snapshot_ifc.py — InstSnapshot (~50
  fields: pyisa-derived, Dispatch stamps, IQ stamps, ReadOperand
  stamps) + snapshot_from_pyisa(), the one sanctioned getattr
  site. Population point is the Dispatch funnel: the Instruction
  is either carried in the rename dict or re-decoded there from
  the machInst word, so every execute-region consumer is
  downstream. Judgment calls, each forced by read-site evidence:
  priv_mode defaults to PRV_M (3) — every FUPool read site
  defaults it there; alloc_no defaults to -1 (RO squash-scan
  default); misa_c defaults to 1 (FUPool unstamped default);
  population carries a pre-stamped fault/fault_addr/fault_addr2/
  fault_inst off the object (IEW E2E tests inject fault that
  way; the dict-routed stamp applied after population still
  wins); pyisa class identity is data — _fp_inst_read_width
  keys on type(inst).__name__, so the snapshot carries
  pyisa_class. Conversions: Dispatch (funnel, early numSrcRegs
  reads, IsAtomic/IsSC), ReadOperand (numSrcRegs/numDestRegs
  names, machInst._value -> mach_inst, IsFloating/IsControl,
  fault presence -> int-code truthiness, readPredicate ->
  predicate field; pyisa has no readPredicate — it was a
  test-mock-only method), FUPool (compute via the seam, the
  type-name keys). THE SEAM: InstSnapshot.pyisa_inst (Any,
  excluded from the static contract) — FUPool calls
  pyisa_inst.compute() and mirrors the compute-stamped
  csr_num/csr_write_valid back onto the snapshot. Test-side:
  RO/FUPool conftest factories and the Int/Mem ad-hoc MockInst
  factories now build InstSnapshots. Verified at baseline:
  Dispatch 50, IQ 132, ReadOperand 43+14+6, FUPool 63, IEW 113,
  Commit 97, Rename 96, Decode 126, ROB 59, WriteBack 101.
  Generation: FUPool's report carries ZERO InstSnapshot
  problems; the pyisa residue is exactly 15 seam entries
  (pyisa_inst/compute) plus the pyisa result-object surface.
  F2 — static decode + the 919 generated compute bodies +
  extract_results (1,692 lines) — is a separate program, to be
  posed separately.

F2 DECOMPOSED + PARTLY RULED 2026-11-30 (user, in chat): the
question split into three blockers. (1) The generator flags the
compute() call because the receiver is untyped (Any) — SOLVABLE
as the user proposed: mirror the pyisa Instruction base type,
type the seam field as that base, declare compute as a virtual
on the mirror; Codon dispatches subclass arguments correctly
(probe-verified on Codon 0.20.8: base-typed parameter, subclass
instances, virtual dispatch + base field reads). This moves
the boundary to "FUPool included, execute semantics behind one
declared virtual"; it does not by itself translate any body.
(2) pyisa class patterns vs Codon's fixed fields — RULED
SOURCE-SIDE and LANDED 2026-11-30 (uncommitted): the residue
fields (category, imm, csr_num, csr_write_valid, fence_pred,
fence_succ, amo_op, fm, old_vl, old_vtype, mem_size) are now
declared on the hand-written Instruction base in
pyisa/riscv/runtime.py, and pyisa's generator (pyisa_parser
builder strings + all 25 Declare templates in riscv/isa/
formats/*.isa) emits each subclass's per-class constants
(flags, opClass, numSrcRegs/numDestRegs, src/destRegSpecs,
category, mem_size) as __init__ instance assignments instead
of class-attribute redeclarations. Safety census first: every
read of the moved set in the tree is instance-mediated (zero
class-object readers; the decoder's field-specific decode
functions read the parser's metadata map, not the classes).
Regenerated isa_header.py AST-verified: 919 classes, zero
class-level assignments of the moved set, every __init__
assigns them. Behavior differential vs the pre-change tree
IDENTICAL over 30,264 encodings / 366 classes (class,
category, opClass, counts, specs, mem_size, imm, full flag
set). Block suites at baseline on the canonical tree:
Dispatch 50, FUPool 63, IEW 113, IQ 132, ReadOperand 43+14+6,
Commit 97, Rename 96, Decode 126, ROB 59, WriteBack 101.
decoder.py also regenerated (its committed form was stale +
black-formatted; after black the residual diff is import
ordering only). NOTE: pyisa/test_generated.py fails collection
on the UNCHANGED tree too (imports CSR_JVT, which does not
exist in runtime.py) — pre-existing, not a gate. (3) The
decoder tree (40,242-line generated decode_inst if-tree) and
the runtime library the bodies are written against
(bitfield extractors over MachInstWrapper, integer helpers,
soft-float bits_to_float/f32_add family, vector helpers,
exception faults) exist only in Python — explained to the
user 2026-11-30; ruling still open. SOURCE-FIX SCOPING
(measured 2026-11-30): every piece has a source-side fix.
The generator already emits the decode tree in data form
(decode_opClass/decode_numSrcRegs/decode_numDestRegs/
decode_srcRegIdx/decode_destRegIdx/decode_branch_flag via
_transform_decode_body over inst_meta_map) — a class-tag/
category decode is the same transform. The compute bodies'
entire free-name surface is 184 names: 26 generated
extractors (mechanical), 26 phase dataclasses (already
static), 8 builtins, 28 runtime.py helpers (closure 181
lines), 39 rvk.py crypto helpers (pure bit functions), the
2 fault classes (26 raise sites in compute bodies), and the
FP kernel: 51 fp.py functions called directly, transitive
closure 87 functions / 1,391 of fp.py's 2,455 lines (the
f16/f32/f64 add/sub/mul/div/sqrt/min/max/roundToInt/FMA
families + conversions + bits_to_float + effective_rm) plus
the 8-line f16/f32/f64 result wrapper classes. The FP layer
is the only deep port; its mechanism (compute in binary64,
round to binary32; bit-level NaN/flags handling) is
expressible in the dialect with the Python original as the
bit-exactness oracle.
GENERATOR-BACKEND ROUTE (user's question, scoped 2026-11-30):
instead of hand-porting generated code, the pyisa generator
can emit the static form directly — the compute bodies are
already ~entirely generator-produced. The authored core is
1,034 snippets in decoder.isa; the generator munges them
textually today (mungeSnippet: bit-op substitution, operand
name munging, bitfield-call substitution; _transform_vector_
code for VEC categories) and template-substitutes them into
class shells with generated operand reads / result
construction. Source-level census of the snippets: 1,016 of
1,034 parse as Python as-is; constructs are bounded —
assignments, arithmetic, If x319, For-over-range x337,
IfExp x153, Subscript x128, helper calls (142 distinct
names); NO comprehensions, lambdas, dict/set literals,
while, or try. Residue needing ISA-source changes (user has
put them on the table): 18 unparseable snippets, 5 in-snippet
imports, 20 raises (the fault channel). A static backend =
one added AST emission stage in the generator (parse the
munged snippet, emit over static bindings, dispatch on the
decode tag) + the runtime library in dialect form: the
generator emits CALLS to the 142 names, so fp.py (closure
1,391 lines) / runtime.py (181) / rvk.py (39 fns) still need
one dialect re-expression, after which a single source
serves both backends. Qualification oracle: the Python
backend stays; static compute is differentially testable
against pyisa compute per category. RULED (go ahead)
2026-11-30: the generator-backend program (a-prime) with the
staging integer/vector first, FP library second, faults
last. STAGE 1b LANDED 2026-11-30 (uncommitted): isa_parser
gained additive static-backend state (bitfield_defs /
bitfield_members recorded in the def-bitfield grammar
actions, static_insts records appended at the inst_meta_map
store, raw_decode_body stashed at the top-level decode
block, a class_tag leaf in _transform_decode_body +
class_tag_map() = sorted inst_meta_map); new
pyisa_parser/static_backend.py emits the Codon module
(bits/sext, 99 extractors, per-tag constants read from
ground-truth constructed instances and cross-checked
against parser metadata — 0 failures, 0 warnings over 919
classes); gen_riscv.py gained --static-out. Verified in the
isolated b2 copy: the emitted module compiles under Codon
0.20.8 (4.5 s), and sb_decode_tag matches pyisa's Decoder
on 30,264 encodings with 0 mismatches (rv_type=1,
enable_zcd at the wrapper default True); the Python
backend's behavior is IDENTICAL to the pre-patch baseline
over the same corpus. Canonical regeneration with
--static-out is deferred until stage 1 completes.
STAGE 1c LANDED 2026-11-30 (uncommitted): the backend
translates the generated compute() bodies (AST transform:
operands fields -> parameters, self.machInst -> the word,
self attrs -> their __init__ bindings, Result construction
-> a flat tuple, result-field post-assignments folded) for
the scalar integer categories (INT_ALU_RR/RI, LUI_AUIPC,
BRANCH, JUMP_JAL/JALR/CJ, INT_ALU_CM_MV): 134 compute
functions + 63 runtime/rvk helpers emitted; 32 instructions
defer on raise (the stage-3 fault channel; JUMP_CJR's C_jr
among them). KEY FINDING (probe-verified): Codon 0.20.8's
plain int is 64-bit — oversized literals wrap (2^64-1 parses
as -1) and shift counts mask mod 64, silently corrupting
64-bit datapath code; the compute section therefore runs
in an Int[128] domain (every constant built by the backend
as an Int[128] construction from i64-safe pieces, int()
calls and extractor results widened, subscript indices
narrowed, range() args narrowed, rv_type carried as
Int[128] after a mixed-domain comparison in rvSelect
silently inverted it). Exports stay i64 with UInt[64]
boundary conversions (imm sign-extended). Verified in the
b2 copy: module compiles; decode differential still 0 over
30,264 words; compute differential 16,560 field
comparisons, 0 mismatches, all 134 classes covered (16
decode only under rv_type=0 and are differenced there);
Python backend behavior identical to baseline.
STAGE 1d FINDING 2026-11-30 (ruling posed, pending):
pyisa's phased vector compute is unfinished at the
source. Empirical census over all 474 VEC_ALU_VV compute
bodies: ZERO run. 200 fail on a missing VecBits import in
the generated header; 111 leak xc (the phased transform
never substituted the execution context); 139 reference
result_vec on paths where it is never created. The
generated VecBits bodies also call set_element(i, sew,
val) against the class's (i, val, sew) signature — the
243 generated call sites are the class's only consumers
besides its own from_list. Production is unaffected
because phase_executor catches the failure and falls
back to execute() on every vector instruction, even
though VEC_ALU_VV is listed phased-compatible; FUPool
already builds VecAluVVOperands for the category. So
there is no working Python oracle for vector compute:
the live semantics are the xc-coupled execute() bodies.
FP categories by contrast have working compute
(Fadd_s verified). Options posed: (a) defer vector in
the static backend and proceed to the FP stage
(recommended); (b) finish the phased vector path in
pyisa first (import + set_element convention + the
xc/result_vec transform patterns), validate compute
against execute(), then emit; (c) fix only the two
mechanical defects and emit the subset that then runs
(still flips those classes from fallback to phased in
production, so it needs the same equivalence check).
RULED (a) 2026-11-30: vector is deferred in the static
backend; the program proceeds to the FP stage. Finishing
pyisa's phased vector path is a separate pyisa project,
not part of this backend program.

STAGE 2 LANDED + VERIFIED 2026-11-30 (FP library): the
backend emits all 114 FP compute functions over the 7 FPU
categories (FPU_RR 34, FPU_FLOAT_TO_INT 20, FPU_RI 15,
FPU_COMPARE 15, FPU_INT_TO_FLOAT 15, FPU_FMA 12, FPU_FLI
3), 73 translated fp.py library functions and 5 runtime
externals, 0 deferred. fp.py's exact core is integer-based
(_decode_finite -> (sign, M, E); _round_ratio rounds the
exact rational), so the dialect re-expression carries
fractions as an SBFrac class over Int[4096] (num/den, no
gcd -- value-identical; the f64 FMA/div/sqrt alignment
worst case stays under ~3,400 bits). Codon 0.20.8 has no
float.from_bits/to_bits and no struct module in compiled
code (probed), so Python floats are mirrored as SBFloat
(signed exact SBFrac + kind finite/inf/nan + sign + format
tag) with IEEE comparison and Inf/NaN-path arithmetic
dunders; bits_to_float*/float*_to_bits are hand-written
in the emitted prologue (float*_to_bits' finite path is
_ieee_round at RNE, the same call Python's struct path
falls back to). The fmt dicts are mirrored as an SBFormat
class (int fields Int[4096], min_normal an SBFrac, plus a
format tag for the function-valued entries). _FpResult
becomes SBFpResult (value + flags); the f16/f32/f64
wrapper classes become SBf16/SBf32/SBf64 carrying the
narrowed bit pattern. Judgment calls: _fdiv_diag calls
are dropped (BGE_DEBUG-gated diagnostic print, value-
inert); the library's only raises (effective_rm's
reserved rounding modes) become a placeholder exception
pending the stage-3 fault channel -- the differential
exercises valid modes only; Codon overloads become
generic functions and cannot sit under @export, so the
operand-bits helpers are emitted as distinctly-named
variants per argument kind (wrapper/freg/result/int/
SBFloat) with call sites rewritten by tracked arg type.
Two Codon facts shaped the emission: plain int is 64-bit
(oversized literals wrap, shift counts mask mod 64), so
the library runs in a uniform Int[4096] domain and the
compute bodies in Int[128]; and Codon fixes a local's
type at first assignment, so the FP compute transform
tracks big-valued variables by whole-body fixpoint.
VERIFICATION: the emitted module compiles under Codon
0.20.8 (~4 min, 8.9 MB .so); the FP differential is
BIT-EXACT -- 1,125,300 field comparisons, 0 mismatches,
all 114 classes, every result field including flags,
over per-format edge patterns (NaN payloads, sNaNs,
subnormals, +-0, +-inf, max/min normals) crossed
pairwise plus seeded randoms, with rounding covered
both ways (static rm in the word, dynamic rm via frm);
Fmvh_x_d/Fmvp_d_x decode only at rv_type=0 and are
differenced there. Regressions: decode differential
30,264 / 0, integer compute differential 16,560 / 0,
Python backend behavior dump byte-identical to the
pre-stage-2 baseline. static_backend.py and the new
fp_prologue.txt are synced into the canonical tree
(uncommitted, like the rest of the program).

STAGE 3 LANDED + VERIFIED 2026-11-30 (fault channel +
remaining categories): compute bodies' raises become a
static fault channel -- `raise IllegalInstFault` /
`raise BreakpointFault` translate to `raise SBFault(1|2)`
(SBFault is a Codon Exception subclass carrying the code;
neither fault class's payload is read by any consumer).
Every sb_compute_* export catches SBFault, parks the code
in a module global, and returns 0; sb_last_fault()
reads-and-clears it. The FP library's effective_rm raises
go through the same channel. Emission now covers the LSU
EA/store/atomics/LR-SC categories, CSR, SYSTEM_PRIV /
VSETVL / FENCE / FENCE_I, ZCMP_MV, PSEUDO_OP and JUMP_CJR
alongside the stage-1c set: 271 integer-side compute
functions over 22 categories + the 114 FP functions =
385 of 919 classes. The result object is modeled as one
local per field initialized at the construction point, so
result post-assignments at any depth keep their
conditionality (the atomics' misalignment If and Sret's
privilege If forced this; the earlier kwargs fold applied
them unconditionally). The vsetvl family's bodies compute
values that never reach a result (Python returns an
all-defaults SystemVsetvlResult for every input --
verified by direct execution); a body whose only return
is that NameError-idiom default is emitted as the default
result directly. A body may only call names in the
generated header's own namespace (its functions plus its
runtime imports). DEFERRED as proven no-oracle (8):
Cm_jt / Cm_jalt (live-path xc read of the JVT CSR),
C_ebreak (live-path xc reads before its raise),
Hinval_gvma (calls runtime's warn, which the generated
header never imports -- Python compute raises NameError),
and Cm_push / Cm_pop / Cm_popret / Cm_popretz (the bodies
read operands.src_val_0, which their operands dataclass
does not carry -- Python compute raises AttributeError).
Backend-local judgment call: where the parser's recorded
result class disagrees with the class a body actually
constructs (LSU_ATOMIC / LSU_LR_SC), the body wins.
VERIFICATION: the module compiles (9.4 MB .so); the
stage-3 differential is 18,716 field comparisons, 0
mismatches, every emitted stage-3 class differenced,
fault codes compared per vector in both rv_type arms
(the rv_type a Python compute sees is the one the
constructed instance carries -- Instruction.__init__
re-wraps with rv_type=1 -- so the static side is given
that value, plus a mutated-to-0 pass for the RV32 arms);
FP reserved-rounding-mode faults match (rm=5, and rm=7
with frm=5, both raise code 1). Regressions: decode
30,264 / 0, integer compute 16,560 / 0, FP 1,125,300 / 0,
Python backend behavior dump byte-identical. Remaining
in the F2 program: vector (526 classes, deferred by the
stage-1d ruling) and wiring the static decode/compute
into the F1 seam.

SEAM WIRING LANDED + VERIFIED 2026-11-30 (the F2
program's last step): a bridge module
(o3/interfaces/static_isa.py) loads libstatic_isa.so +
the abi (default location pyisa/out/riscv/, env
overridable; absence degrades everything to the pyisa
path) and serves the two seam operations. Dispatch's
re-decode funnel calls static_snapshot(mach_inst) first:
population from sb_decode_tag + the per-tag tables,
offered only for classes that also have a static
compute (the snapshot then carries no pyisa
back-reference, so FUPool must be able to finish the
job). Population is field-for-field identical to
snapshot_from_pyisa -- 25,172 snapshots over 208
classes, 0 mismatches -- which took two backend
additions: body-written seam attrs (csr_num,
csr_write_valid) are appended to the CSR compute tuple
(abi self_* fields), and the word-dependent population
fields are served by per-tag __init__ arms
(tag_word_fields: the __init__ statements assigning
imm / fence_pred / fence_succ / the Is* flags,
translated statement-by-statement -- AMO aq/rl are word
expressions and compressed immediates use a conditional
sign-extension, so neither is a per-class constant;
Sltiu's mask-to-unsigned imm is flagged per tag).
FUPool's compute site tries static_compute first
(raising IllegalInstFault / BreakpointFault exactly as
pyisa does, mirroring the csr seam fields from the
self_* values); the pyisa mirror block is skipped on
the static path, and the compute gate widens to
snapshots the bridge covers. Result fields the pyisa
dataclass declares bool are coerced back to bool (the
model's consumers use identity checks). One latent F1
wart fell out: Dispatch's mach_inst stamp clobbered
the word population had recovered from the Instruction
object when the rename dict carries no mach word (0);
the stamp now preserves the recovered word (the static
compute is the first reader of snap.mach_inst).
Canonical regeneration with --static-out is done:
static_isa.codon + abi.json + a built libstatic_isa.so
live in pyisa/out/riscv/, so the canonical tree runs
the static path by default. VERIFICATION, all with the
static path active (and repeated inert with it off):
the full block battery at baseline -- Dispatch 50,
IQ 132, ReadOperand 43+14+6, FUPool 63, IEW 113,
Commit 97, Rename 96, Decode 126, ROB 59, WriteBack
101; differentials on the final module: population
25,172 / 0, stage-3 19,484 / 0, decode 30,264 / 0,
integer compute 16,560 / 0, FP 1,125,300 / 0, Python
backend dump byte-identical. Generator view: FUPoolCL
691 problems with the seam call appearing as
OUT_OF_DIALECT entries inside the existing try/except
region; DispatchCL 51 with no static-specific entries.
The F2 program is complete except vector (526
classes), which stays deferred under the stage-1d
ruling.

**Sweep Grill 3 — unknown-name residual: ruled (b)
MODEL-SIDE NORMALIZATION, landed + verified.** The 336
unknown-name problems (fresh re-sweep, identical to the
post A–F count) decomposed as: 156 getattr/hasattr as an
unknown name inside factory-made scopes, 131 bare free
names (parameters of factory-returned methods and
construct-local helpers), 35 in-body import aliases, 26
builtins outside the dialect set (any/isinstance/hex).
The user ruled (b) over the recommended translator-side
(a) after both were priced in files and changes. Landed,
per file, with each block suite re-run after its file:
(1) Factory methods became plain class methods —
zero-arg factories hoisted verbatim (LSQParent
insert_load/insert_store, SQStore forward/set_dependent,
LQCore set_phys_addr, CSRFile fflags_read, WriteBack
ro_issued); construct-local helpers bound or called as
methods became plain methods (IQ set_dependency +
get_cluster_iq chain, MMU plan_l1_fill /
finish_walk_fault_into / stage_walker / l1_vtag,
ReadOperandBase direct-complete bundle + trigger stamp,
FUPool build_operands); pure helpers became module
functions (MMU is_combined / tag_scope_match / entry +
fault-info + translate-result constructors, IQ
resolve_producer_cluster, LQCore's fault_code_of
forwarder deleted in favour of the imported original);
chain dependencies surfaced one NameError at a time and
were hoisted the same way. FUPool's capturing factory
became one plain impl method (cluster as a parameter)
behind five thin per-cluster plain methods; its
try/except pyisa import moved to module level, as its
own comment already claimed. (2) All 35 import aliases
eliminated: os/sys/traceback aliases rewritten to the
module-level import where one existed, otherwise the
import itself hoisted (Commit's BranchType, FreeList's
traceback, Fetch's and BTBBank's os); Dispatch's three
in-body decode_cl helper imports hoisted (no cycle:
decode_cl never imports dispatch_cl); fu_operand_ifc's
WBInfo lazy import made unconditional (the claimed
cycle verified absent). (3) Builtins rewritten: any/all
became explicit loops (L1DCache x6, Decode, Rename,
O3Control, IEW, MMU), hex became format specs (ICache,
ICacheV2, FUPool debug print), isinstance became tag
checks or arm splits where the value domain is proven
(Dispatch phys-reg dicts — every producer serializes
via to_dict; IQ's SRE shadow dict; LSQParent's
FaultInfo arm proven DEAD — the LQCore producer's
single return always carries a FaultInfo — and
deleted with its now-dead helper; ICacheV2's
_make_itlb_req split into per-type helpers, completing
pattern E's arm split at the selector). IEW's
lambda-keyed min became an explicit first-minimal loop.
VERIFICATION: full 36-directory block battery, every
directory at its pre-(b) baseline (~3,380 tests; the
975-test core battery included), with ONE exception
below. Re-sweep: 1,007 -> 857 unique problems;
unknown-name 336 -> 192; import-inside-body 40 -> 3;
isinstance-call 11 -> 5; generator-expression 23 -> 12;
same 4 clean classes; ZERO generator crashes.
Module-level helper calls ROSE 107 -> 173: the
module-mode hoists transferred their call sites to
cluster (4)'s kind, and bodies that previously refused
early now analyze deep enough to reach the module
helpers they always called — problems moved, not
created; cluster (4)'s queue is correspondingly
larger. RESIDUE, named: (i) 161 getattr/hasattr names
— as priced, (b) did not clear them; most did NOT
reclassify into the getattr()-call kind (151, from
146) because the scopes they sit in still do not
register the builtin; they remain Grill 2-queue
residue in substance. (ii) Generated-port exceptions:
Scoreboard's four per-slot factory families (6
phys_reg sites — port names are setattr-generated in
cfg-sized loops; a plain method cannot know its slot)
and CSRFile's per-port fflags_write (flat_index) —
converting either is an interface redesign, not a
normalization. (iii) The ADR 0025 int-or-PhysRegId
isinstance family (ROB x2, PhysRegFile write factory
x3, Scoreboard wb_set x1): the else arm preserves the
object, so no tag check is semantics-exact; the fix
is producer-side normalization, a separate ruling.
(iv) RenameMap's any() rewrite was landed and then
REVERTED: the plain loop lets the translator proceed
into check_phys_reg_invariant, where it crashes
(KeyError 'list' in dc_leaves) — a generator defect
the refusal previously masked; the site stands as
before. (v) PerThreadFetch's ft_len @property on a
mirrored dataclass was not touched: converting it to
a field changes the dataclass's surface, which no
ruling covers. (vi) MMU nested-helper residue (9:
req, vaddr_/size_, asid_ in helpers outside the
flagged chains). SEPARATE FINDING from the battery,
NOT a (b) regression: Testbench rv64ui-p-sltiu fails
(tohost=13) with the F2 static path active and passes
with it disabled; reproduced at bridge level —
static compute of Sltiu returns 0 for every source
when the encoding's immediate is negative, correct
for non-negative immediates (probe:
~/workspace/codon-demo/sltiu_probe.py). The stage
differentials missed it because they fed imm from
constructed instances. An F2 backend/bridge fix is
a separate commission. All changes UNCOMMITTED.

## F2 Sltiu defect — ROOT-CAUSED + FIXED 2026-11-30
(commissioned by the user after the Grill 3 report)

ROOT CAUSE: pyisa's Sltiu.__init__ stores imm as
sext(IMM12, 12) & 0xFFFFFFFFFFFFFFFF — the UNSIGNED
64-bit interpretation — and its compute body compares
Rs1 & MASK < imm as an unsigned comparison. The
static backend's compute exports
(_compute_export_lines) converted the imm operand
argument as Int[128](imm) — SIGN-extension of the i64
ABI bit pattern — for every class. For Sltiu the
bridge passes the stored value's bit pattern (-1 for
immediate -1); sign-extension handed the body
Int[128](-1), turning the unsigned comparison into a
signed one against -1: false for every source, so
result_0 was always 0. Every other operand was
already zero-extended; imm was the lone sign-extended
one, which is correct for the signed-imm classes
(Addi/Slti/...). The backend already detected this
exact shape for population (_word_field_arms'
imm_unsigned flag, which the bridge uses to
re-interpret sb_tag_imm) — the compute export path
never consulted it. The stage differentials missed
it because the corpus word found for Sltiu carried a
non-negative immediate.
FIX: _compute_export_lines takes imm_unsigned_tags
(computed in emit_static from wf_arms and threaded
through _emit_compute/_emit_fp); a flagged tag's imm
argument is zero-extended, Int[128](UInt[64](imm)),
like every other operand. Regeneration changed
exactly 3 emitted lines — Sltiu's three result-field
exports; Sltiu is the only compute-emitted class
with an imm operand and the unsigned shape.
VERIFIED: fix probe (sltiu_fix_check.py) 330 cases /
0 diffs — Sltiu over 11 immediates incl. -1, -2048,
-256 x 12 sources, plus Slti/Addi/Xori signed
controls and Lui — against both the b2 build and the
canonical in-tree build. Differentials on the fixed
build: decode 30,264 / 0, integer compute 16,560 /
0, stage-3 19,484 / 0, FP 1,125,300 / 0. Canonical
regen + re-black: isa_header/decoder AST hashes
unchanged (d03868a8 / 9c8e335a) — the Python backend
is untouched. Testbench with the static path active
by default: 136 passed, 1 xfailed (was 1 failed /
135 passed / 1 xfailed); FUPool 63, Dispatch 50,
IEW 113 at baseline. All UNCOMMITTED.

## Vector phased compute — RULED (c) + LANDED 2026-11-30
(supersedes the stage 1d (a) deferral as the standing
plan; the backend still does not emit vector)

The user ruled (c) over stub emission (a) and
translate-the-subset (b): fix pyisa's phased vector
compute defects at the source, because the model has
not tested vector yet and (c) lays ground for future
bug fixes. Correctness of the bodies is NOT claimed —
the ruling buys bodies that RUN; compute-vs-execute
validation is future work.
DEFECTS FIXED (all in _transform_vector_code and the
header writer in pyisa/pyisa_parser/isa_parser.py,
plus pyisa/riscv/phase_dataclasses.py):
(1) VecBits was never imported into isa_header —
added to the phase_dataclasses import list.
(2) Rule 9 rewrote xc.write_vec_element(vd, i, sew,
val) only when val was a single word, and emitted
set_element in the xc argument order; 91 bodies
write expression values. The rule now captures the
value to end-of-statement and emits VecBits'
declared order, set_element(i, val, sew).
(3) Rule 14 injected result_vec's creation only
before a first loop matching `for i in range(<word>)`;
replaced with an unconditional
result_vec = VecBits(0, 128, 8) at the top of every
transformed body.
(4) VecAluVVOperands lacked fields the transformed
bodies read: scalar_val / src_val_0 (the VX/VI forms
are categorized VEC_ALU_VV) and vec_src_2 (the FMA
third source, rule 7) — all three declared with
defaults; the Phase A reader does not fill them yet.
RESULT (runtime census, mock operands, all 526
vector classes): 382 RUN, was 0. Remaining 144:
79 FP-vector xc shapes the rules don't cover
(get_float_reg family), 52 LSU whole-register
fragments whose source snippet is `Vd[i] = Mem`
pseudo-code (unimplemented at the source — no
read_memory call exists to transform), 10 shorthand-
fragment bodies (Vs2 / sat_* dialect), 2 slide1
bodies reading a vm attribute the machInst wrapper
doesn't carry, 1 Vfdiv_vf division by the census's
zero scalar (a census artifact; the body reaches
its arithmetic).
CONTAINMENT: AST diff of the regenerated isa_header
against the pre-fix tree — exactly the 526 vector
classes differ, zero non-vector classes; decoder
AST identical; the Python behavior dump md5 is
unchanged (cedc2ec51d0e0c4fa0565b3b1e5a379d). The
static backend is unaffected (abi.json
byte-identical; vector categories are still not
emitted or advertised). Block battery: all 36
directories at baseline, Testbench 136 passed /
1 xfailed. All UNCOMMITTED.

## Vector 144 closing — RULED (c) layered + LANDED 2026-12-01

After the 2026-11-30 (c) landing, 144 of the 526
vector compute bodies still failed the runtime
census (79 xc survivors, 52 `Mem` load fragments,
10 shorthand-dialect bodies, 2 machInst.vm, 1
census artifact). The user ruled (c) again:
layered close at source — (a) widen the transform,
then (b) rewrite the fragment snippets. All 144
were pyisa-side; nothing in the CL model or the
Codon backend was involved. LANDED + VERIFIED
2026-12-01; census outcome **525 of 526 RUN** (the
526th, Vfdiv_vf, runs until a division by the
census's zero scalar operand — a probe artifact,
in the deferred-correctness family).

LAYER (a) — transform widening (isa_parser.py).
Rules 1–13 of `_transform_vector_code` were
regexes accepting only single-word arguments, so
every xc call with an expression argument
survived into the generated body. They are
replaced by a balanced-argument splitter
(`_split_call_args`) plus two passes:
`_rewrite_vec_memory_ops` (whole-assignment
read_memory/write_memory → eff_addrs/elem_sizes/
store_data appends; a dropped load assignment
leaves its target defined as 0, the data lands in
Phase C) and `_rewrite_xc_calls` (get_vl/get_vtype,
get_int_reg AND get_float_reg with any selector
expression → operands.scalar_val, get_vreg(0),
read_vec_element over full expression index/sew
for 0/vs1/vs2/vs3/vd, write_vec_element →
set_element(i, val, sew) or dropped for memory
categories, set_int_reg/set_float_reg →
result_0). Plus: `self.machInst.vm` →
`operands.vm`, and the prologue initializes
eff_addrs/elem_sizes/store_data whenever memory
ops are present (presence, not just category,
gates this — the Vle*/Vse* bodies are categorized
VEC_ALU_VV by the parser but are memory bodies in
substance). Census after (a): 463 RUN (+81).

LAYER (b) — fragment snippets (decoder.isa, 62
blocks). The 52 load fragments (`Vd_*[i] = Mem_vc`
and kin: whole-register vl{1,2,4,8}re{16,32,64},
indexed vluxei/vloxei{8,16,32,64}, strided
vlse{8,16,32,64}, strided-segment
vlsseg{2..8}e{8,16,32,64}) and the 10 shorthand
VX bodies (vand/vor/vxor/vmin/vminu/vmax/vmaxu,
vsadd/vsaddu/vssubu with gem5 `sat_*<vu|vi>`
helpers) were rewritten as full phased snippets
in the house xc dialect, mirroring vle16_v /
vadd_vx / vssub_vx (saturation written as explicit
clamps in the vssub idiom). Census after (b):
the ALU 10 run; the loads exposed the deeper
defect below.

THE CATEGORY/INFERENCE DEFECT (found by (b),
fixed at source). The gem5 operand scanner
(operand_list.py) reads the fragment dialect and
derives src/dest specs, Mem usage, and through
them category/opClass/flags. Every vector class
was emitted with category VEC_ALU_VV and mostly
empty specs because house-style snippets are
invisible to the scanner — and the fragment
classes' correct LSU metadata existed only
because their pseudo-code happened to be
scanner-legible. Rewriting the snippets zeroed
their specs (caught by the behavior dump: 81
rows moved). Fixes, all in isa_parser.py /
phase_dataclasses.py: (i) `_vec_idiom_scan_lines`
— when a snippet uses the xc vector idioms,
scan-only renderings of those usages in the
fragment dialect are appended to the code handed
to OperandList (emitted code unchanged; gated on
the vec-element idioms, which occur only in
vector snippets, so scalar/FP inference is
untouched). Categories now derive truthfully:
462 VEC_ALU_VV + 60 VEC_LSU_UNIT_STRIDE_LOAD +
4 VEC_LSU_UNIT_STRIDE_STORE. (ii) The header's
phase_dataclasses import now carries every
Vec*Result class the transform can emit (only
VecAluVV/VX were imported — the VecBits defect
family again). (iii) The LSU operands dataclasses
declare the fields the bodies read (load:
src_val_0/src_val_1/scalar_val/vtype/vec_src_1;
store: src_val_0/scalar_val/vec_src_0), additive
with defaults; the Phase A readers do not fill
them yet.

VERIFICATION. Census on the canonical tree:
525/526 RUN. Behavior dump vs the pre-round
baseline: differing rows confined to 123 V
classes, ZERO non-V classes; the 62 fragment
classes keep their canonical metadata exactly
(ALU specs identical; loads keep
LSU/MemReadOp/VD and GAIN their true sources —
Vlse8_v [RS1, RS2], Vluxei32_v [RS1, VS2]); the
remaining movement is the other vector classes'
specs populating from empty. Canonical header
class ASTs identical to the qualified b2 copy
(919/919). Static backend emission unchanged
(abi.json byte-identical, e0c34ad9); the in-tree
libstatic_isa.so was rebuilt anyway for TAG-table
consistency (DONE_EXIT=0). Full 36-directory
block battery at baseline with the static path
active by default (Testbench 136 passed /
1 xfailed). Correctness of vector results
remains deferred (bodies run; reader filling of
the new operands fields and compute-vs-execute
validation are future work), and the static
backend still does not emit vector. All
UNCOMMITTED.

## The 8 non-vector deferrals — RULED (combined package) + LANDED 2026-12-01

The user accepted the combined-package recommendation
2026-12-01. Four defect shapes, all fixed at source
(fix_defer8.py, count-asserted, applied to b2 then
canonical; sources byte-identical in both trees):

- Hinval_gvma: isa_parser.py's header import list gains
  `warn` — and `BreakpointFault`, found during the
  landing: C_ebreak's raise name was likewise never
  imported (its execute() shared the defect). Both
  Python computes now run.
- Cm_push / Cm_pop / Cm_popret / Cm_popretz:
  `src_val_0` declared on LsuCmPushPopRetOperands
  (the generated prologue reads it; the phased arm
  uses sp), and the CmPopret / CmPopretz templates
  in formats/zcmp.isa assign `NPC = new_npc` in the
  phased arm — the generated result construction
  reads NPC, previously assigned only in the
  execute arm (UnboundLocalError).
- Cm_jt / Cm_jalt: `jvt` declared on JumpCJOperands
  / JumpJalrOperands; the decoder.isa snippets split
  on the house dir() idiom, phased arm reads
  operands.jvt (reader filling deferred, as with
  the vector fields).
- C_ebreak: decoder.isa snippet split on the dir()
  idiom; the phased arm raises
  BreakpointFault(0, False) with no xc access (the
  payload is read by no consumer — FUPool converts
  on exception type, the static channel drops
  payloads by design).

Backend (static_backend.py): (i) _dataclass_fields
unwraps dataclasses.field(...) defaults —
field(default_factory=list) → [], field(default=X)
→ X; the Cm result's reg_list / reg_values blocked
all four Cm classes ("call to field"). (ii) _ToI128
narrows Slice bounds and list-repeat counts to
plain int (Codon rejects Int[128] for both; the Cm
bodies are the first slice / repeat users).
(iii) _ComputeTranslator renames a body local that
collides with an operands field ONLY when the field
is read through operands.<name> and some assignment
can diverge from the field value (the Cm sp case:
`new_npc = operands.sp + stack_adj` read the
already-adjusted local); the `x = self.x` prologue
drop is suppressed for renamed names. The first
cut renamed every assigned param-named local and
deferred 46 classes on _loc_imm (the
`imm = self.imm` prologue convention) — refined
to the diverging-only rule and re-qualified.

Emission: 279 compute functions over 23 categories,
0 deferred (was 271 / 8); FP unchanged 114 / 0.
The static backend now covers all 393 non-vector
classes; only the 526 vector classes remain
unemitted. Verification: Codon build exit 0 (b2 and
canonical in-tree); defer8 differential 134
comparisons / 0 (all 8 plus C_j / Jalr / Ebreak
controls, the rlist<4 and C_ebreak fault arms
included); compute 16,560 / 0; stage-3 19,580 / 0
(Hinval now differenced); FP 1,125,300 / 0; decode
30,264 / 0; population 25,173 snapshots (209
classes) / 0; Python behavior dump byte-identical
to the layered-closing dump (decode / specs
untouched); full 36-directory battery at baseline
(3,509 passed; Testbench 136 / 1 xfailed). The
bridge still does not serve ZCMP_STACK
(list_results), so the Cm four are emitted and
differenced but the model keeps serving them via
pyisa fallback; the other four are live through
the seam. Zcmp phased semantics (popret's
placeholder new_npc) remain unvalidated against
execute(), as with vector. All UNCOMMITTED.

## Open implementation order (first build)

1. Generator: elaborate in CPython → emit Codon engine (classes,
   schedules from PyMTL3's `_sched`, extracted blocks/methods/helpers,
   field table, handle ABI, configure export, reset-coverage check).
2. TB shim + differential harness with compare toggle (10, 11).
3. Prove on the PulseAccumCL demo (replacing the hand-written
   `engine.py`), then on a real gem5 CL block model.
4. TODO: RTL support (13).
