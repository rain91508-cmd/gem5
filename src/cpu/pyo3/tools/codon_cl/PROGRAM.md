# Codon program records — pyo3 CL model + pyisa

The Codon translator (`gen_engine.py`), its differential
harness (`gen_tb.py`), the demo, and the ruled design contract
(Grills 1-14, the dialect summary) are managed in the pymtl3
repo at `tools/codon_cl/` (in this tree:
`pymtl3_submodule/tools/codon_cl/`). What follows is the
record of the program that applied the tool here: the
full-sweep fix program over the O3 CL classes, the F1/F2
work, and the pyisa static backend.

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


## Sweep cluster (4) — module-level helpers: RULED (a) + LANDED 2026-12-01

The user ruled (a) translator-side (2026-12-01): the generator
extracts module-level pure functions as helpers, completing the
Grill 8 extraction rule's third leg (construct closures in v1/v2,
plain class methods in v3, module functions now). No model files
changed. gen_engine.py md5 6e78b3c06bebd6562af0164e761d5335,
identical in the pymtl3 home, the proto copy, and the local
mirror. Design: Translator.collect_module_helpers() runs after
plan construction and before Inference. A called bare name
resolves through the live namespace of the module the calling
body was written in (plan body → its class's module, dataclass
method → the dataclass's module, helper body → its defining
module), exactly as Python resolves it; the live object's
__module__ + source index gives the defining (module, function).
A function qualifies only if it is a plain function whose source
lives under the calling module's top-package directory — the
model's own tree; pyisa, the standard library, and pymtl3 itself
stay refused. Reachability closes transitively over helper
bodies. Registration also scans the defining module for
dataclasses (a helper may construct types no component module
imports — Pair in the fixture, found the hard way). Signatures
live in one translator-level table (module_sigs), unified across
all call sites; Inference processes each helper body once under
its defining module as resolution home (Inference._cur_home /
_cur_dc thread the home through _call_type). Two typing lessons:
a not-yet-typed callee must report UNKNOWN, never NONE_T —
NONE_T unifies into Optional[...] and the poison sticks to
caller argument types for the whole fixpoint (fixture caught
Optional[int] on three helpers); and _try_fold needs an info
adapter, so the helper Rewriter carries its ModuleFuncInfo as
dc_info. Defaults cross into the emitted signature only as
literals or scalar module constants (legalize_mstatus_storage's
MISA_DEFAULT shape); anything else leaves the helper
unregistered and its call sites refused. Emitted names are
module-qualified (mh_<module tail>_<fn>, deduped) — the
_sv39_parse_pte collision (two different functions, itlb_cl vs
mmu_cl) survives. The Scanner gains scan_module_body: the Grill
8 purity rule applied to helper bodies (no s, no dynamic calls,
nested module calls must themselves resolve). The seam keeps
refusing, more precisely: _extract_results (pyisa) and the six
decode_* functions Decode imports from pyisa's generated
decoder stay NOT_IMPLEMENTED at their call sites, and
snapshot_from_pyisa — in-tree, so registered — is refused
inside its own body, its ~30 sanctioned getattr reads now
reported at inst_snapshot_ifc.py instead of as three call-site
refusals in Dispatch.

Verification (all 2026-12-01): purpose-built fixture
(~/workspace/codon-demo/c4fix/, package fx: same-module,
cross-module, transitive cross-module, name-collision pair via
a subcomponent, scalar-constant default, dataclass construction
through helpers) — generation 0 problems, 8 helpers emitted,
Codon build OK, DIFFERENTIAL PASS (6 pushes); negative fixture
refuses correctly (impure helper attributed to its own file,
foreign os.path.join refused). Demo: 0 problems, build OK,
DIFFERENTIAL PASS (79, 5). FTQ: exactly 2 problems, unchanged.
Full sweep: 857 → 763 unique problems; module-level helper
call 173 → 7 (the pyisa seam set above); NOT_IMPLEMENTED
232 → 69. Surfaced, as posed: +73 problems that were hiding
inside helper bodies (getattr 151 → 182, unknown name 192 →
227 — dominated by snapshot_from_pyisa's sanctioned getattr
site and the types.py fault helpers), now counted once per
real site instead of once per call site. The four previously
clean classes stay at 0; a fifth (FreeListCL) was already at 0
in the pre-landing sweep — the standing "4 clean" figure was
stale. BimodalV2CL newly reaches 0 (its 10 baseline problems
were exactly bank_field/counter_step/sat_in_dir call sites).

Exposed, pre-existing, NOT caused by this landing (verified by
building the same engines with the pre-landing generator —
identical errors at identical lines): generation-clean does
not mean the emitted engine compiles. StoreSetCL (List[int]
vs List[Optional[...]] in emitted code), CacheCtrlCL (same
family), TlbiControllerCL (a missing attribute in emitted
code), PL2CacheCL and FreeListCL (dataclass field(...)
defaults emitted as Field-object reprs — "unexpected
dedent"), BimodalV2CL (method-export construction of a
list-carrying dataclass, CPredBatchLookupReq, flattens its
list fields to scalars). These emission-layer defects are the
next generator work after the sweep clusters, in whatever
order the user directs. Cluster (4) is committed nowhere yet;
the gen_engine.py change sits in the pymtl3 working tree
awaiting the user's word, like the rest of the program.

## Sweep cluster (5) — comprehensions: RULED (a) + LANDED 2026-12-01

The user ruled (a) translator pass-through (2026-12-01).
Recon had priced the cluster at 58 unique sites — 44 list
comprehensions and 14 generator expressions, zero set/dict
comprehensions — in two idioms (replicated construction over
range; map/filter over a sequence) with every genexp fully
materialized by its consumer (12 sum() counting idioms, 2
tuple() in TAGE helpers). Codon 0.20.8 probes verified native
support for every shape the model uses, except tuple(genexp
over range) and tuple(listcomp), both rejected by Codon.
gen_engine.py md5 303c5611f91d0350194a7cd485accae8, identical
in the pymtl3 home, the proto copy, and the local mirror. No
model files changed.

Implementation: the Scanner accepts ListComp / GeneratorExp /
DictComp in bodies and module helpers (SetComp and set
literals stay refused — the type algebra has no set type).
Inference types a comprehension in a chained loop-variable
environment (each generator's iter typed in the env the
previous ones built; range yields int, enumerate yields
(int, elem), zip yields a tuple of element types); a genexp
is typed by its materialization, ("list", elem); sum() calls
type INT; tuple()/list() over a comprehension type as the
comprehension. The Rewriter materializes every GeneratorExp
as a ListComp and drops tuple()/list() wrappers around
comprehensions (their consumers index, iterate, and take len
only) — the one narrow desugar, for the Codon-rejected
shapes. Three adjacent generator fixes landed with it, each
forced by a priced site or by a class the cluster unblocked:
(i) module-level literal constants (scalars and flat
tuples/lists of scalars) are typed by Inference and folded
inline by the Rewriter — TAGE's tuple(genexp over
TAGE_HIST_LENGTHS) shape needs the constant visible, and the
hole was general (any body referencing a module constant
emitted an undefined name); (ii) annotation_type maps a bare
List/Dict annotation to the container type with unknown
element instead of ("dataclass", "List") — the dc_leaves
KeyError crash, the same defect recorded against RenameMap
in the Grill 3 (b) landing, exposed now because ICacheV2
reaches field-table emission; (iii) the Optional list
promotion in visit_Assign gains two arms — a ListComp value
wraps its element, and any other List[X] expression assigned
to a List[Optional[X]] field (typically a factory helper's
return) is wrapped through a generated comprehension, with
the init path reading the callee's recorded signature since
it rewrites without an Inference.

Verification (all 2026-12-01): purpose-built fixture
(~/workspace/codon-demo/c5fix/, package cx: nested replicated
construction, map/filter, enumerate with tuple elements,
sum(genexp) over a list and over a range, both tuple(genexp)
shapes through module helpers, a dict comprehension local,
loop-variable shadowing) — generation 0 problems, Codon
build OK, DIFFERENTIAL PASS (4 pushes, scalars plus list
contents through probe methods); the negative fixture's
SetComp refuses with its diagnostic. Demo: 0 problems, build
OK, DIFFERENTIAL PASS (79, 5). FTQ: exactly 2 problems,
unchanged. Full sweep: 763 → 705 unique problems — exactly
the 58 comprehension sites (NOT_IMPLEMENTED 69 → 11); every
other kind identical to the post-cluster-(4) sweep; zero
generator crashes. ICacheV2CL newly reaches generation-clean
(7 classes at rc=0) — clusters (4)+(5) together cleared its
whole list.

Build state of the generation-clean engines, honestly: the
promotion arms fixed ICacheV2's _state_twb type error (its
build now stops later, on a pre-existing [None]*n factory
return-typing defect in _make_resp_q — the translator types
the None-list's return List[int] against the field's
Optional element type) and StoreSet's two List/Optional
type errors — but StoreSet's build now segfaults Codon
during realization (control build without the wraps stops
at the original type error; the wrap shape itself is
probe-valid, so this is a Codon-side crash on the large
engine, unbisected). CacheCtrl (a List[Optional] site of a
shape the arms don't cover), TlbiController (missing
attribute), PL2Cache and FreeList (dataclass field()
defaults), and Bimodal (export flattening) remain as
recorded after cluster (4). These are the emission-layer
backlog, not sweep-cluster residue. Cluster (5) is committed
nowhere yet; the gen_engine.py change joins cluster (4)'s in
the pymtl3 working tree awaiting the user's word.

## Sweep cluster (6) — construct fields: RULED (a) + LANDED 2026-12-01

The cluster was 178 unique problems in three message groups (114
"cannot determine the type of field", 60 "cannot determine the
element type of list field", 4 Bits-port refusals) plus the 3
remaining in-body imports. Recon (c6_compose/c6_dossier over the
post-cluster-5 reports) showed six shapes: port aliases
(~71: `s.x = s.sub.x` re-exports, incl. two-level chains), port
arrays (~19 CallerIfcCL lists), None-initialized fields (~35),
empty-list staging queues (~40), callable/object config (~10),
Bits1 ports (4). RULED (a) translator-side for the mechanical
majority (aliases, Bits ports, Optional-from-assignments,
append/extend harvest); port arrays, dict-payload queues,
object-identity fields and callable/object config stay refused.

Landed in gen_engine.py (no model files touched):
- Port aliases: a construct chain `s.<name> = s.<chain>` that
  bottoms out at an interface or caller port (own, a
  subcomponent's, or a sub's alias — chains fully expanded at
  resolution, at the end of _build_plan) is wiring, not a field.
  The name leaves field typing/declaration/init/field-table;
  body uses rewrite to the chain (Rewriter), calls type through
  the target plan's interface sig (Inference._resolve_chain_ifc
  + _component_target splicing), and a root alias gains
  forwarding exports eng_<name>/eng_<name>_rdy onto the owning
  subcomponent's interface methods.
- Bits fields: the NOT_IMPLEMENTED refusal is removed — bits
  fields declare as UInt[N] (codon_type already mapped them),
  InPort/OutPort assignments are classified (port_fields) and
  skipped in _init_state, and the field table converts bits
  leaves at the ABI boundary (int(path) reads, UInt[N](val)
  writes; Optional bits leaves likewise). A Rewriter arm turns
  PyMTL3's @= (MatMult AugAssign) into a plain assignment —
  port writes in update blocks need it.
- Append/extend harvest: Inference._process_stmt now harvests
  element types from append/insert/extend calls on s-fields,
  locals/promoted names, dataclass self-fields, and — for
  per-thread/per-slot buffers — subscripted bases
  (s.f[i].append(x) types f's element as a list). Harvested
  types must be complete (type_complete: no UNKNOWN part; a
  None slot inside a tuple counts as determined).
- Strict dict literals: a Dict literal with any key/value whose
  type never resolved types as UNKNOWN. unify() drops UNKNOWN,
  so a heterogeneous dict was previously mistyped by whichever
  value resolved (the bad fixture emitted Dict[str, Note] for a
  dict holding an int under one key) — latent unsoundness the
  harvest would otherwise have exposed into field types.

Fixture (c6fix, new): AliasAccumCL exercises all four landed
shapes — a root alias exported and driven (eng_ping), an
internal alias called from a block, a Bits1 InPort/OutPort pair
driven through the field table, a None-initialized Optional
dataclass register, and an append-only int queue. Generation 0
problems, engine builds, DIFFERENTIAL PASS (3 notes, final
total=263). BadQueueCL (heterogeneous dict-payload queue)
stays refused with the element-type error.

Verification: c4 fixture DIFFERENTIAL PASS (45, 6) with its bad
fixture at exactly 3 problems; c5 fixture DIFFERENTIAL PASS
with its bad fixture at 1; demo generation 0 problems (engine
differential PASS on this generator line). Full sweep:
705 -> 609 unique (ERROR 372 / OUT_OF_DIALECT 230 /
NOT_IMPLEMENTED 7), 0 generator crashes; construct-field
problems 178 -> 88 (type 114 -> 51, list-element 60 -> 37,
Bits 4 -> 0); FTQCL still exactly 2. Generation-clean classes
7 -> 8: L1DCacheCL joins (its last blocker was the Bits1
OutPort sbuf_empty).

Corrections and findings from the landing:
- A first version also tightened _check_fields to refuse any
  list field with an incomplete element type. That un-cleaned
  PL2CacheCL: [None]*n factory storages (_make_pending) type
  their elements ("optional", UNKNOWN) and passed the old
  check through a hole (the list arm only refused bare
  UNKNOWN/NONE elements). The tightening was REVERTED to
  protect the clean set; the harvest-side completeness guard
  (which is what the dict-queue refusal needs) stays. The hole
  is recorded: list fields whose payloads the translator never
  determines (e.g. BAC's _state_consumed_record, typed
  ("list", ("optional", UNKNOWN)) identically under the old
  and new generators) pass the check and would emit
  List[Optional[int]] — a checker gap for a future ruling, not
  a cluster-(6) regression.
- FrontEnd's three sub-aliases (icache_req, icache_flush,
  decode_to_rename) and O3Core's two through it did NOT
  resolve: the chains pass through INJECTED child components
  (cfg_fetch_child etc.), which are not sub-plans — the
  attached-object family in alias clothing; they stay in the
  residue with that mechanism named.
- Bimodal's _cfg_num_entries (an int param field, clean as a
  root) fails only in BAC/BPredUnitV2 reports: the shared
  sub-plan's instance lacks the attribute (instance picked up
  from a different elaboration context) — a pre-existing
  translator quirk, mechanism identified, not cluster-(6)
  scope.
- TAGE's stage-register family still doesn't type: the
  registers copy among themselves in a cycle anchored on
  _pending_window_req, whose own source never resolves —
  inference depth, not a missing mechanism. MMU _next_walkers
  is the same family (list(s._state_walkers) and a pool local
  built in another body).

Residue (88): type group 51 = callable config (~13),
attached-object/injected-child refs (~9), None-fields in
copy-cycles or with untyped sources (~15), port arrays in
type clothing (2), the shared-plan _cfg_num_entries quirk (1),
foreign objects (RiscvDecoder, TageTables, 2), a fresh-dict
field (1), get_pc (a method reference stored as a field, 1).
List-element group 37 = port arrays (14), dict-payload queues
(~8), queues whose payloads inference still cannot type
(pending_set_phys_addrs x2, pending_was_squashed x2, MMU
_next_l2_fill/_next_walker_attachments/resp queues,
pending_inserts x2, state_dcache_resp_fifo_data, IEW slot_*
x2), and the dead pending_free_indices (assigned [] twice,
read nowhere in the tree).

gen_engine.py md5 e61dbfdaeefdc80d29a6f79e9729ae53 in all
three copies (local mirror, pymtl3 home, proto). Uncommitted
in the pymtl3 working tree (now carrying clusters 4+5+6).
Next in queue order: cluster (7) try/except (16).
## Sweep cluster (7) — try/except: RULED (a, split at FUPool) + LANDED 2026-12-01

The cluster was 16 unique sites in four shapes: unwired-port
guards (10: commit x2, csr_file x2, dtlb_probe x2, fetch x2,
iq x1, read_operand_base trigger stamp x1 — every one already
checks wired-ness first; the try is a second belt against a
callee that raises instead of returning, handler swallows to a
documented default), seam defensive conversions (4: decode's
branch-target typed catch falling through to manual immediate
extraction — TypeError deliberately NOT caught there —
snapshot's int() conversion to 0, read_operand_base's
mach_inst attr to None, its fp_raw_read import+isinstance to
False), a diagnostic-only try (1: ftq pop_head, reads feed an
env-gated diagnostic), and the FUPool fault channel (1).
Codon 0.20.8 probes (run before posing): single-type handlers,
multiple handlers, except-as with field access, except
Exception, pass handlers, finally, and catches of real runtime
errors (KeyError/IndexError/ZeroDivisionError) all compile and
run; tuple handlers `except (A, B):` are REJECTED ("expected
type expression") — 3 of the 16 sites use them.

The user ruled: fix the easily fixable now, defer the rest.
FUPool's site is deferred whole, on the record: its three
layers (the _static_isa bridge call, the pyisa_inst.compute
fallback, the IllegalInstFault handler + SimpleNamespace fault
result) are seam work, to be resolved later — with the
direction that for the fault layer the fault should RETURN AS
A RESULT, not be raised directly (the static backend's
sb_last_fault channel is that shape) — after which the model's
try block there can be removed. No other model files touched.

Landed in gen_engine.py:
- Scanner._check_try (called from all three scan loops —
  component bodies, dataclass methods, module helpers): a Try
  is in the dialect when it has no orelse and every handler
  names Codon builtin exception types (EXCEPTION_NAMES), as a
  single name or a tuple of names. Bare except, try/else, and
  non-builtin handler names stay refused, with the classic
  message prefix plus the reason (FUPool's reads: handler names
  'IllegalInstFault', which is not a Codon builtin exception
  type).
- Rewriter.visit_Try: tuple handlers expand to one handler per
  type, each with a deep copy of the handler body (Codon
  rejects the tuple form); the except-as variable binds UNKNOWN
  in the rewrite env for its handler body. assigned_names now
  counts ExceptHandler bindings as locals.
- Inference needed no change: _process_stmt walks statement
  subtrees, so assignments/returns/calls inside try and handler
  bodies were already harvested — verified by the fixture
  (locals assigned in both arms, read after the try).

Fixture (c7fix, new): TryAccumCL exercises all five landed
shapes against a KeyError-raising dict-backed subcomponent
callee — guarded return-in-try with a default, typed catch
with a fallback value, tuple handler (IndexError,
ZeroDivisionError), except-as with a finally counter, and a
swallow-pass stamp read on later ticks. Generation 0
problems, engine builds, DIFFERENTIAL PASS. BadTryCL (handler
naming a model-local exception class) stays refused rc=2 with
exactly 1 problem.

Verification: c4 fixture DIFFERENTIAL PASS (45, 6), bad at 3;
c5 fixture PASS, bad at 1; c6 fixture PASS (263), bad at 1;
demo 0 problems, DIFFERENTIAL PASS (79, 5). Full sweep:
609 -> 594 unique (ERROR 372 / OUT_OF_DIALECT 215 /
NOT_IMPLEMENTED 7), 0 generator crashes; try/except kind
16 -> 1 (the deferred FUPool site, now with its specific
message); every other kind identical; the unique-problem diff
against the cluster-(6) sweep is exactly the 15 cleared try
entries (remaining diffs are the pre-existing schedule
slot-index wobble in the OTHER family). FTQCL 2 -> 1: its
pop_head try cleared; the remaining problem is the
pre-existing reset-coverage one, unchanged. Generation-clean
set unchanged (8 classes + ViolationSink).

gen_engine.py md5 952a41802b1c07660e3337b023518903 in all
three copies (local mirror, pymtl3 home, proto). Uncommitted
in the pymtl3 working tree (now carrying clusters 4+5+6+7).
Deferred, on the record: the FUPool try (fu_pool_cl.py:539)
with the seam program — bridge call, pyisa compute fallback,
and the fault channel recast as fault-as-result; the try
block is removed from the model when those land.
Next in queue order: the getattr() kind (182) is the largest
remaining, but it is Grill 2 substance (pattern residue:
commit/csr_file wiring probes not covered by the pattern-D
ruling, Optional-target sites, the pyisa seam surface) rather
than a fresh cluster — posing order is the user's call.
## Detour — StorageManagerCL generation blocker: FIXED 2026-12-01

At the user's direction (other work depends on it), the sweep
paused for storage_manager_cl.py. Both roots (StorageManagerCL
and StorageManager) were refused with exactly 1 problem:
`_cfg_entry_factory` (line 169) — a callable config stored as
a field, which the dialect cannot type.

The field was dead: `s._cfg_entry_factory` is written once in
construct and read nowhere in the tree (grep over src/, tests
included); the factory itself is used only through the
construct local captured by the `_make_fresh_entry` closure.
Landed (model-side, gem5 working tree, uncommitted): the one
assignment line is deleted. Python behavior is unchanged —
StorageManager block tests 33 passed, FTQ 159, FrontEnd 21,
BACV2 134.

Verification (generator, post-cluster-7 build): both SM roots
rc=0, 0 problems. Dependents re-checked: RASCL 1 -> 0 (its
only problem was this site — RASCL is now generation-clean),
SimpleIndirectPredictorCL 2 -> 1 (keeps its own
_pending_target_install), FTQCL unchanged at 1 (the
reset-coverage problem), BACV2 21, BPredUnitV2CL 19,
GshareV2CL 2, BimodalV2CL 0 — all identical to baseline.
Unique sweep total 594 -> 593 by this site.

Standing caveat, recorded not fixed: generation-clean is not
compilable for the standalone SM engine. Codon build fails at
`eng_alloc(h, tid, data: int)`: the entry payload typed
Dict[int, int] from the default factory's empty dict, while
the data-carrying exports (alloc / insert_after /
write_entry, and the entry-returning reads) take the payload
as int over the i64 ABI. StorageManager is generic over a
caller-supplied payload — dataclass checkpoint entries (RAS/Indirect),
FTQEntry dataclass (FTQ), None (Bimodal/Gshare/BPredUnit) —
under one shared per-class plan, so no single payload type
exists for a standalone engine; the payload-generics question
belongs to the callable-config / dict-payload residue family
and will also gate a parent engine's build (FTQ) when that is
attempted.

Addendum (same day, verified by generating at parent level):
the entry type DOES become known at the use site. In the RAS
engine the SM state declares
`_state_data: List[Optional[RASChkptEntry]]`; in the Bimodal
engine `List[Optional[int]]` (payload is None by design —
structure-only use). Parent translation analyzes the parent's
elaborated tree, so the factory in that tree monomorphizes
the payload, exactly as a generic should. Neither parent
build is stopped by the SM payload: RAS's Codon build stops
at a duplicate dataclass attribute (cfg_checkpoint_with_addr)
and Bimodal's at a dataclass constructor mismatch in an
export — both in the recorded emission-layer defect family.
One hazard stands: plans are per class, so two SM instances
with different factories in ONE parent tree would share an
analysis and one would be mistyped; today every parent
instantiates exactly one SM, so it does not bite.

FTQ engine build (2026-12-01, follow-up to the SM detour):
FTQ's last generation problem was not StorageManager — it
was a reset-coverage refusal: `_state_perf_ftq_term_no_target`
is accumulated in the update_ff else arm but was never
assigned in the reset arm, although its `_pending_` twin
and every sibling `_state_perf_ftq_*` counter are. One-line
model fix in ftq_cl.py's reset arm (after
`_state_perf_ftq_inserts_dropped_control`):
`s._state_perf_ftq_term_no_target = 0`. With it, FTQCL
generates with 0 problems; its SM state types as
`List[Optional[FTQEntry]]` (payload specialized at the use
site, as in RAS); the 4,277-line engine COMPILES under
Codon, and the FTQ differential (ftq_diff.py: insert,
bac-insert, pop-head, squash, SM head/tail/count compared
every step) PASSES. FTQ block tests 159 passed, FrontEnd
21 passed. Generation-clean classes now 10. The model fix
is in the gem5 working tree, uncommitted, alongside the SM
one-line deletion.

getattr() cluster — ruled (b) model-side normalization on a
core-TB static analysis, landed 2026-12-01. 182 unique sites
priced by producer analysis against the baremetal core TB
build: for each site, the target's producers in that build
decide whether the member exists. InstSnapshot is fully
closed — populated (3 constructors: the inst_snapshot_ifc
factory, the static-isa bridge builder, Dispatch's inline
construction, plus Dispatch's field stamps) is a subset of
its 54 declared fields — and every name probed on a
snapshot, FUOperandReq, IQIssueReq, IQDispatchReq,
PhysRegId, DynInstFetchDecode, DynInstDecodeRename,
DynInstRename or FaultInfo target is declared there, so
direct access is exact (a getattr default can only fire on
a missing attribute, and none is ever missing).

Landed: 130 sites rewritten across 11 model files (123
direct accesses, 6 twin reads, 1 None-guarded read in
FUPool's _trigger_match_fault), plus the four dead
_ev_* helpers in bpred_unit_v2_cl.py deleted — their only
caller arm was removed under ADR-0048 and the model's own
comment says the readers were deleted with it; the frozen
BPUUpdateReq carries none of the four names.

FLAGGED BEHAVIOR CHANGE (twin reads): Dispatch read the
pyisa PascalCase names IsAtomic/IsSC/IsLR/IsAcquire/
IsRelease off snapshots, where they never exist. IsAtomic
and IsSC were rescued by the rename-dict arm of the same
expressions; IsLR, IsAcquire and IsRelease had no working
arm — they were always False, so the SQ is_lr stamp and
the aq/rl barrier classification at Dispatch were silently
dead. The sites now read the declared snake_case twins
(is_atomic/is_sc/is_lr/is_acquire/is_release) that both
snapshot producers populate from the pyisa class flags.
Full battery green, including LSQv2, SQStore, IEW and the
full-core Testbench.

Stand-in audit (per the ruling): three IQ test files built
req.inst as a type("MockInst") attribute bag missing
category/rob_idx/alloc_no — converted to real InstSnapshot
construction. ReadOperand's MockPhysRegId carried
class_value where the model reads reg_class — converted
to a real PhysRegId subclass mapping the legacy kwarg.
ReadOperand's MockInstruction was audited and left: it
never reaches the model — make_iq_issue_req already
converts it to a real InstSnapshot on the test side.

Residue (49 unique getattr problems): the inst_snapshot_ifc
factory reading live pyisa objects (~27, the sanctioned
seam, incl. the dynamic-name reads), the FUPool compute
seam (result.* / extracted.flags / req.inst.pyisa_inst,
~15 at the FUPool root — joins the deferred seam program
with FUPool's try), port .method probes (3, generated-port
family), attached-object probes (_sb_ref x2,
_iq_parent_ref), and phys_reg_file's f-string dynamic
name (1).

Sweep: getattr kind 182 -> 49 (per-report occurrences
841 -> 147, in exactly the predicted files). Unique total
594 -> 454, but the rest of that delta is NOT this
landing: the installed gen_engine.py changed after the
cluster-7 sweep (the SM B+C work's _check_fields
type_complete tightening, in the pymtl3 working tree),
which newly refuses List[Optional[unknown]]-style fields
— construct-field kind rose and PL2CacheCL, FreeListCL,
BimodalV2CL, ICacheV2CL and L1DCacheCL left the clean set
on those problems (PL2CacheCL 0 -> 6, all of that form).
Verification: full block-test battery 36/36 dirs pass
(~3,500 tests, only baseline xfails); fixtures c4-c7 PASS
at baseline against the current generator. All model and
test edits are in the gem5 working tree, uncommitted.

## Cluster M1+M2 — return annotations as the type declaration (construct fields, first landing)

Ruled (a) on the model-side construct-field proposal: M1+M2 land as one
cluster, M3/M4/M5 follow as their own landings. The governing principle,
same as the getattr ruling: the baremetal build is the ground truth, the
model declares the type at the exact place the build produces the value,
and the translator reads declarations — it never infers across
components. (M3's form was corrected on the record before landing: the
IQ fanout lists stay parameterized in the source — they are interface
arrays the translator classifies and lowers after elaboration, when
cfg_num_clusters is known — not named ports expanded in the PyMTL3
source.)

### Mechanism (gen_engine.py, three contained changes)

1. `annotation_type` learns `Tuple[...]` (depth-aware comma split,
   mirroring the Dict branch).
2. Inference._sig seeds a signature's return slot from the function's
   declared return annotation, and process_body lets a complete
   declared annotation GOVERN the return slot: body return evidence no
   longer widens it. This matters because a maker's own body builds its
   result through `[None]*n` scaffolding, whose inferred shape
   (Optional wraps at every scaffolded level) otherwise poisons the
   declared contract — _make_fip_data inferred
   List[Optional[List[Optional[int]]]] against its declared
   List[List[Optional[int]]], and the hybrid matched nothing.
3. Translator._build_plan: a field whose construct initializer is a
   direct call to an annotated construct-local maker takes the declared
   return type as its field type, in place of the elaborated value's
   type (whose payload parts are unknown exactly when the maker fills
   the container with None scaffolding). This is the M2 idiom: the
   maker is the declaration site; no `[None]*n` field changed its reset
   semantics.

Declarations are trusted the way dataclass field annotations already
are: a complete annotation is the model's stated contract, kept honest
by the block tests and the baremetal build, per the ruling.

### Model annotations added (each verified against the build's producers)

- rename_cl: `_make_empty_lists -> List[List[DynInstRename]]` (its only
  uses are the four inst queues), `_queue_peek -> Optional[DynInstRename]`.
- commit_cl: `_make_fip_data -> List[List[Optional[int]]]` (slots hold
  cmt_fip_write_phys_reg ints; None is the empty marker).
- csr_file_cl: `_make_fflags_pending -> List[Optional[Tuple[int, int]]]`
  (slots hold (phys_idx, value & 0xFF)), `_make_csr_storage ->
  List[Dict[int, int]]` (per-thread CSR maps).
- tage_v2_cl: `_make_window_request -> WindowRequest`,
  `_make_request -> WindowRequest`, `_make_result -> WindowResult`.
- gshare_v2_cl: `_chkpt_ghr_at -> Optional[int]` (GHR images are ints,
  per _state_ghr = [0]*n).
- bpred_unit_v2_cl: `finalized_record -> Optional[BPUFinalizedRecord]`
  (truthful; its BAC consumers do not clear — see residue).
- mmu_cl: `_copy_walk -> _WalkState` (sig types; the receiving field is
  residue — see below).
- rob_cl: an annotation on `_make_entry_list` was tried and REVERTED:
  ROBEntry is a plain class, not a dataclass, so the declared type
  names a payload the translator cannot mirror. ROB is the plain-class
  payload family (residue), not an M1 case.

### Results (sweep, same driver as the 454 baseline)

- Unique problems 454 -> 436; construct-field kind 158 -> 139.
- 19 fields cleared, 0 new field problems, generation-clean set
  unchanged (11 report dirs, none lost, none gained):
  rename x8 (_state_insts, _state_skid_buffer, _state_serialize_inst,
  _pending_insts_push, _pending_insts_push_front, _pending_skid_push,
  _pending_skid_push_front, _pending_serialize_inst_set_val),
  tage x6 (_pending_window_req, _state_stage1_req, _next_stage1_req,
  _next_stage3_result, _state_stage3_result,
  _state_last_consumed_result), gshare x1 (_pending_train_ghr),
  commit x2 (_state_fip_data, _next_fip_data), csr x2 (_state_csr,
  _pending_fflags_write).
- One honest exposure, not a regression in kind: Tage's exported
  window_result method now has a known return type,
  Optional[WindowResult], and the export-ABI check flags it as
  unrepresentable at the root boundary — the pre-existing export-ABI
  family (List[int] returns elsewhere). Tage is consumed as a
  subcomponent, where the method is internal; the flag fires only when
  Tage is the generation root, which was already refused.
- Fixtures c4-c7 and the demo differential remain at baseline; the
  block battery remains at baseline (annotations and typing imports
  are runtime-inert; the battery confirms it).
- Compile caveat, stated plainly: the classes whose fields cleared are
  still generation-refused for other kinds, so their engines cannot be
  compile-checked standalone yet. A declaration that contradicted body
  evidence would have surfaced as new sweep problems (unify conflicts
  keep the concrete type and the field stays flagged); none appeared.

### Residue (construct fields, 139) — traced families

- Attach-fed payloads: BAC's consumed-record/train/companion fields —
  s.bpu is an attached reference, so `s.bpu.finalized_record` does not
  resolve as a callee method at all (two pre-existing "not a member"
  problems); the annotation on the BPU side is in place for when the
  attach path resolves. Commit's companion/backlog fields chain from
  these.
- Plain-class payloads: ROBEntry (ROB entry lists), TrainResult (Tage
  train writes). Converting these classes to dataclasses is a model
  decision for a later cluster.
- Generic maker: PL2's `_make_pending(n)` serves several payload kinds
  (resp tokens, coalesce tuples, int free lists) from one body, so no
  single annotation is truthful; its fields need per-payload makers or
  store-side typing. The int free lists' stores are subscript stores
  of callee-returned indices two levels deep, which the elem harvest
  does not reach.
- Local-copy gap: MMU `_next_walkers` (Optional[List[_WalkState]] by
  design, None = keep) is assigned locals built by list(x) copies and
  subscript stores, which local typing does not track.
- PTF: several fields are written only inside the tick entry method,
  whose body coverage differs from blocks/interfaces.
- Staging tuples (IQ pending_inserts/issues, LSQ pending slots),
  dict payloads (Dispatch fifos carry inst_dicts), a set field (BPU
  _pending_released_rows), the IQ fanout interface arrays (M3),
  _cfg_*/attached collaborators (M4), dict-payload conversions and
  dead fields (M5) — as posed in the proposal.

## Cluster M3 — interface arrays (fanout caller lists)

Ruled as part of sequencing (a), in the form corrected on the record
before landing: the IQ fanout lists stay parameterized in the PyMTL3
source — the translator classifies a fully-wired CallerIfcCL list as
an interface array (wiring, not state) and lowers its indexed calls
after elaboration, when the configuration is known. No named ports
were expanded in the source. One model-side tidy came with it: the
ten IQ fanout declarations in iq_cl.py hardcoded range(5) while the
wiring loop already used range(cfg_num_clusters); the declarations
now size from cfg_num_clusters too.

### Mechanism (gen_engine.py)

- ModelInfo.extract_ifc_arrays reads the declaration from the
  construct text: an s.<F> assigned a list of CallerIfcCL (a
  comprehension over range(B) or a literal), plus its element wiring
  (s.<F>[i] //= <chain> directly, or in a for loop over the index).
  Wiring chains may root at a construct-local tuple of subcomponents
  (the IQ _fanout_clusters shape) or run through a subcomponent's
  component-list field (the BPU s.btb.banks[i] shape). Guard Ifs
  enclosing the declaration are recorded.
- Translator._resolve_ifc_arrays resolves a declaration per plan:
  guards evaluated against the plan's bindings (so BPU's L2 arrays,
  declared under `if cfg_l2_enable:`, classify exactly in the plans
  where L2 exists), the count resolved from the wiring bound, and
  every element's target chain expanded. An array whose wiring is
  incomplete or unresolvable is not classified and keeps its field
  problems — the mechanism never guesses.
- Two lowerings. PASS (every arm is the same chain with the index in
  the same place — the banked shape): a call rewrites directly to
  the wired target, the caller's index passing through
  (s.pick_mid[i](v) -> s.mid.banks[i].ping(v); .rdy() maps to the
  target's <callee>_rdy method). DISPATCH (the index selects among
  distinct subcomponents): a call rewrites to a generated
  _ifc_<name> helper on the component, an if/elif over the index
  with one arm per wired target; likewise _ifc_<name>_rdy.
- Inference types an interface-array call by typing the wired
  target's call. That needed one general fix in the same pass: a
  method call on a component-typed expression (s.mid.banks[i].ping)
  previously typed unknown — _call_type's generic tail handled
  dataclass/list/dict receivers but not components; it now records
  against the target plan's interface signature like the
  s.<sub>.<method> branch does.
- The Scanner refuses any other use of an interface array (an
  element read as data, len(), iteration) as OUT_OF_DIALECT, and
  records which forms (method/rdy) each array is used in, so the
  emitter generates exactly the helpers needed. Classified arrays
  are excluded from state fields everywhere (class body, __init__,
  _init_state, the field table).

### Fixture (m3fix, in the sweep's fixture family)

FanTopCL carries both shapes over LeafCL targets: a dispatch array
over two distinct subcomponents and a pass array into MidCL.banks.
Generation is clean, the engine builds, and the differential passes
(6 dispatch drives, 4 pass drives, obs + the rdy mask agree). The
bad fixture — an interface array element read as data — is refused
with exactly the OUT_OF_DIALECT problem. c4-c7 fixtures and the demo
differential remain at baseline.

### Results (sweep, same driver as the 436 baseline)

- Unique problems 436 -> 426; construct-field kind 139 -> 129.
- 13 fields cleared: IQ's ten fanouts and BPU's three BTB caller
  arrays (btb_window_req_caller, btb_update_req, btb_fill_req).
  BPU's L2 pair classifies in L2-enabled plans (verified by probe
  with cfg_l2_enable=1); the sweep's default-config BPU root has
  L2 disabled, so they do not appear there.
- Two honest exposures, stated plainly: IntIQ's pending_sre_shadow /
  state_sre_shadow were "complete" before only through the silent
  placeholder (the set_sre_shadow argument typed as a bare int).
  The fanout call now records IQ's actual argument, whose element
  type is undetermined (the shadow rows are dicts built through
  .get() chains — the dict-payload family, M5), so the fields read
  List[Optional[List[None]]] and are flagged. No engine exists for
  IntIQ either way (it is refused for other kinds); the placeholder
  would have emitted a wrong type silently had that changed.
  IntIQ's pending_inserts problem changed shape the same way
  (Tuple[unknown, unknown] -> Tuple[unknown, None]); it was a
  problem in both sweeps.
- Block battery at baseline (36/36 dirs).

### Two pre-existing defects found behind the fixture (not M3's)

- Component-list construction: a component construction carrying
  kwargs inside a body, and a comprehension-built component list,
  do not emit (LeafCL(cfg_base=...) reaches Codon verbatim, whose
  class __init__ takes no such arguments; a list comprehension of
  components types as List[int]). BTBv2CL's _make_banks stands
  behind the same wall. The fixture's MidCL therefore builds its
  banks as an argless literal. This family blocks any banked
  component's engine, with or without interface arrays.
- Plan-sharing bindings: a plan's key is its class (plus the
  gentime entry suffix); bindings are not part of the key, so two
  sibling instances of one class with different literal bindings
  share the first instance's plan, and the emitter writes the first
  instance's _init_state kwargs for both (the fixture's two leaves
  both received cfg_base=1). BPU's btb/l2 pair — two BTBv2CL
  instances with different configurations — stands behind this one
  too. The fixture gives both leaves cfg_base=1 and distinguishes
  the arms by drive history.

## Cluster M4 — attach refs and collaborators

The fields whose values are other components or callables living
elsewhere in the tree. Four declaration forms the model already
uses, each now read by the translator; no model file changed.
Two corrections to the cluster's original pose are recorded at
the end.

### P1 — cross-component class methods

A plain class method is promoted when interpretation code reaches
it; reachability now crosses component boundaries. A call through
an s-chain (s.bpu.finalized_record(tid)) or through a local
holding a subcomponent or an attach handle (ftq =
s._sq_pair_ftq; ftq.get_sq_flush(tid)) promotes the method in its
home component, and calls to a promoted helper record against the
helper's signature like interface calls do — so BAC's
consumed-record fields take their type from finalized_record's
declared return. The member check also accepts a subcomponent's
own subcomponents (IEW reaches s.iq.int_iq). Every "is not a
member" problem in the sweep is gone. One emission fix rode
along: a promoted class method's leading s parameter is the
component itself — the emitter now drops it from the signature,
as _sig already did when typing (describe(self, s: int) was the
symptom).

### P2 — setattr-declared children

FrontEndCL declares its children with setattr under an alias of
s, because its own checker forbids the direct assignment form.
ModelInfo now classifies setattr(s, "name", ChildCL(...)) —
constant name, any alias of s, any construct nesting depth — as
the subcomponent/interface/port declaration it is, and _init_state
constructs such children like direct ones. FrontEnd's tree
resolves end to end: the three port aliases (icache_req,
icache_flush, decode_to_rename) type, and the twenty
schedule-identification problems the invisible subtree caused are
gone. Construct helpers defined inside config branches of
construct are registered as closures on the same pass (BPU's
shared-state readers live in the branch that builds the L2
predictor; they were invisible before).

### P3 — attach methods

A class method whose whole body assigns its argument (or a tuple
of its arguments) to one field is a pure attach. A construct call
to one — BAC's s.bpu.attach_sq_pair_ftq(s.ftq), O3Core's
s.frontend.bac.bpu.attach_forward_progress_views(s.control.rob,
s.frontend.bac) — registers the field on the target's plan as a
back-reference (a tuple of back-references for the views pair)
and emits the wiring assignment in the caller's _init_state in
place of the call. The field stays None where no parent attaches,
which is exactly how the model reads it. In O3Core's tree both
BPU attach fields clear; in BAC's tree _sq_pair_ftq clears and
_fp_views remains, correctly — BAC does not attach it.

### P4 — callback fields

A field holding a callable that lives elsewhere: a parent
construct closure passed as a cfg parameter (IEW's WriteBack
handlers), a bound caller port passed the same way (IEW's
lsq_execute_store_data.method, whose holder resolves through the
connection to the LSQ), a parent closure or sibling method
assigned directly in the parent's construct (Frontend wiring
Fetch's get_fd_tid_not_empty into Decode). The registration
resolves the source expression from the child's binding or the
assignment, records the holder and method, and drops the field
from state. Emission types the field as the method itself —
Optional[Callable[[args], ret]] from the holder's signature —
which is the value's true type, matches the model's None guards,
and names no holder class, so no class-order cycle arises; the
parent wires the bound method (as the _init_state argument and
again as the field assignment). When the target signature is not
fully determined the field keeps the holder-reference form and
calls rewrite to method calls on it.

### Fixture and results

m4fix composes all four shapes in one tree (setattr child,
closure callback, attach handle, class methods reached only from
outside): generation clean, engine builds, differential passes.
c4-c7 fixtures, the demo, and the M3 fixture remain at baseline.
Sweep: unique problems 426 -> 376; construct-field kind 129 ->
122; the generation-clean set is unchanged (11). The battery was
not rerun: M4 changed no model file (the gem5 tree's modified set
is exactly the earlier clusters' uncommitted files).

Accounting, stated plainly. Callback and attach fields clear in
the trees that wire them (IEW's report loses all nine WriteBack
handler mentions; O3Core's loses both BPU attach fields;
Frontend's loses Decode's hook). Their standalone-root reports
keep the fields flagged: unbound there, the type is genuinely
undetermined, and the flag is the honest marker. The sweep's
headline therefore understates the composed-tree clearing, the
same way it does for StorageManager's parent-level specialization.

### Residue and corrections

- BPU's shared-state readers (Gshare's and Tage's cfg_chkpt_reader
  / cfg_ghr_reader) do not register: BPU's cpred_l2 attribute
  names three classes by config (gshare / TAGE / bimodal) and the
  translator plans one class per attribute — the bimodal branch,
  registered last. Config-selected subcomponent classes are an
  architectural gap of their own; the readers are visible as
  closures now (P2) for whenever it is addressed.
- FetchCL's _cfg_pt_* lists are arrays of its own per-thread
  caller ports, assembled by dynamic name (setattr/getattr over
  f"pt_tick_{i}") — the dynamic per-thread port family, not an
  attach or callback shape.
- itlb's cfg_mem_read and Decode's _cfg_bac_get_last_valid_bb_idx
  are hook slots no in-tree caller wires (the latter's removal is
  documented in Frontend's construct); they stay flagged.
- PerThreadFetch's _cfg_decoder (a RiscvDecoder) and Tage's
  _tables stay flagged as the seam markers they are.
- Correction to the pose: TageTables is not "math". It holds the
  TAGE table state itself (the entry arrays, the base array, the
  per-bank write buffers) behind methods — a state-container
  collaborator. Translating it means mirroring a small class with
  dict-keyed buffers (the M5 dict family is entangled); it is a
  sub-program of its own, not a classification.
- Ancestor-typed references: an attach field whose target is an
  ancestor class (a child holding its parent) cannot be emitted
  as a typed field today — Codon requires every field
  annotation's class to be already defined, and containment makes
  the pair cyclic. Callback fields avoid it by carrying the
  method's type; attach fields to siblings (the fixture's shape,
  and _sq_pair_ftq) emit fine. _fp_views' BAC half is the in-tree
  case; an erasure or ordering design for it is a separate ruling.
  and _sq_pair_ftq) emit fine. _fp_views' BAC half is the in-tree
  case; an erasure or ordering design for it is a separate ruling.

### Addendum — dead hook fields removed model-side (2026-12-02)

Asked why the dead stay, the two provably dead ones were removed
from the model (uncommitted): Decode's _cfg_bac_get_last_valid_bb_idx
(never read anywhere; its own comment recorded the consumer as
deleted) and FrontEnd's three cfg_*_child placeholders plus the
_cfg_child_placeholders tuple (read by nothing; the setattr
constructions they scaffolded for are unaffected). cl_checker on
both files: unchanged verdict (the same 3 pre-existing decode
errors; the 4 placeholder waivers are gone with their lines).
Decode tests 126 passed, FrontEnd tests 21 passed. Regeneration:
DecodeCL 12 -> 11 problems, FrontendV2 33 -> 29 — exactly the
dead fields' problems, no new ones. itlb's cfg_mem_read is NOT
dead and stays: it is the page-table walker's only memory source
in ITLBCL (a walk without it raises), and the ITLB block tests
inject memory through it (harness cfg_mem_read=mem.read). The
earlier "nobody in-tree passes it" was wrong about the tests.
## M4 mechanisms converted model-side — P2/P3/P4/P1 landings (2026-12-02)

Ruling (user, 2026-12-02): "fix all 4 in model. properly fix test if
required. if interface is dead in barematel core tb, remove. repose
options" — re-posed with a core-TB audit of every site; user ruled
(a): one landing per family in the order P2 → P3 → P4 → P1, each with
its test fixes, battery, and sweep. The audit found NONE of the
converted interfaces dead in the composed core — every callback is
functionally consumed and both BPU attach handles feed live checkers
— so nothing was removed under the dead-interface clause. All work
uncommitted in the whss5 working trees.

Shared mechanism learned: an unwired CallerIfcCL's `.method` is a
connectable placeholder, NOT None; the tree's wired-test is
`port.rdy.method is None` (CommitCL's idiom for mmu_fence /
violation_ack / rob_find), and tests that activate a port by hand
assign BOTH `.method` and `.rdy.method` (Commit ride-along test
idiom). All guards and test wirings below use exactly that.

### P2 — FrontEnd setattr children → direct assignments
frontend_cl.py: the three `setattr(_this, ...)` constructions became
`s.bac = BACV2(...)` / `s.fetch = FetchCL(...)` / `s.decode =
DecodeCL(...)` inside the existing cfg_cpred_type branch (the
placeholders + tuple were already deleted). Making the children
visible to cl_checker surfaced real findings, handled in the tree's
idioms: the R30 waivers moved to trailing position on the assignment
lines (BAC's own form); the two `get_perf()` diagnostic aggregations
took trailing `allow=R26` waivers (the get_perf family is the model's
standard parent-aggregated diagnostic surface). Checker: 0 errors
(baseline 0), 4 R30 warnings — all four are interfaces the checker
cannot see driven from this file: fetch.get_fd_tid_not_empty
(cleared later by P4's //= wiring), bac.get_pending_squash (wired by
O3Core, added by P3), and the undriven trio below. FrontEnd 21
passed; battery all-pass at baseline xfails; sweep 376 → 365 (the
delta includes the dead-field removals' full-sweep effect).

### P3 — BPU attach handles → query ports
bpred_unit_v2_cl.py: `_sq_pair_ftq` and `_fp_views` fields and both
attach methods deleted. New caller ports: `sq_flush_query` (wired by
BAC: `s.bpu.sq_flush_query //= s.ftq.get_sq_flush`),
`rob_inflight_query`, `bac_squash_query` (wired by O3Core). New
callees: ROB `get_inflight_count` (returns `_state_count[tid]`), BAC
`get_pending_squash` (returns `_state_pending_squash[tid]`) — the
callee methods read settled `_state_*`, preserving the detectors'
one-tick-late semantics exactly. Guards use `rdy.method is None`
(the first attempt's `.method is None` guard crashed every BPU test:
an unwired port's method is a placeholder object). Tests: the
_StubRob/_StubBac stand-ins gained the query methods; helpers wire
.method + .rdy.method; the BAC construction test now asserts the
wiring functionally (`dut.bpu.sq_flush_query(0) ==
dut.ftq.get_sq_flush(0)`). Checker: identical verdicts on all four
files (BPU waivers 32 → 27 as the attach waivers left). Sweep
365 → 364; battery green.

### P4 — callbacks → caller/callee ports
- WriteBack ×3: cfg params + `_cfg_wb_*` fields deleted; caller
  ports `wb_mispredict_handler` / `wb_resolve_handler` /
  `wb_report_query` declared with the other caller ports (the
  R28+R29 comment block now records the full arc: port removed 2026
  -07 as dead → G5 callable → wired ports). IEW grew matching
  CalleeIfcCLs carrying its existing closures and wires its child's
  ports to them. WriteBack's conftest translates the fixture's
  handler kwargs onto the ports (.method + .rdy.method).
- ReadOperandMem: cfg callable → `execute_store_data` caller port;
  IEW wires it to its own lsq_execute_store_data port (the
  pass-through the G5 form was simulating). Conftest assigns the
  capture handler onto the port.
- Decode: `_cfg_fetch_tid_not_empty` field → `fetch_tid_not_empty`
  caller port; Frontend wires it with //= to Fetch's existing
  CalleeIfcCL (this also cleared the P2 R30 warning for that
  interface).
- Predictors: Gshare's reader presence was a CONSTRUCT-TIME
  structural switch (own checkpoint StorageManager + alloc
  interfaces exist only in owner mode), so it became the cfg flag
  `cfg_shared_chkpt` plus `chkpt_reader` / `ghr_reader` caller ports
  (marked `# @export`); BPU wires them to new `shared_chkpt_ghr` /
  `shared_curr_ghr` CalleeIfcCLs carrying its existing closures.
  Tage's reader was a runtime-optional call only: `chkpt_reader`
  port + `shared_chkpt_payload` wiring, no flag. The tage component
  test wires its reader onto the port.
- ITLB fork (posed and ruled as convert): `cfg_mem_read` →
  `mem_read` caller port; the walker's unwired raise preserved. The
  block is not composed into the core (MMUCL implements its own
  walker); the ITLB harness now wires a `_MemReadSource` stub
  component's CalleeIfcCL to the DUT port with a real //=.
Checker: all files at baseline except IEW 12 → 14 errors — the two
handler closures, now visible as callee methods, carry R_FV02 on
their `range(P.IssueWidth_Branch)` lane loops, the file's standing
unwaivable fv-strict family (2 pre-existing instances of the same
pattern); the R19 slot-write findings were waived at the write
sites with the ADR-0057 §4 justification (slots are IEW's per-cycle
buffers, gated by the report query, consumed by up_emit), and the
report query's direct list iteration was rewritten to the range
form (R23 cleared). Sweep 364 → 358 (WriteBack's standalone report
10 → 7 as its cfg fields cleared); battery green.

### P1 — cross-component class methods → interfaces
- BPU `finalized_record`: class method deleted; the same body (and
  docstring) is now a construct-local def behind
  `s.finalized_record = CalleeIfcCL(...)`. BAC's and the tests' call
  sites are unchanged in form — they now hit an interface.
- BPU `hist_is_reachable` was already a caller port (to hist_buf);
  BAC was calling THROUGH its child's caller port. BPU grew a
  callee facade `is_reachable` forwarding to the port; BAC's six
  call sites and the Fetch test now call the facade. The facade's
  method carries `-> bool` (M1 annotation discipline): without it
  the standalone BPU root reported the exported interface's return
  as unknown (caller-port returns are not inferred across plans).
- IEW `scheduleNonSpec` fan-out: the five two-level calls inside
  `nonSpecInstReady`'s method/rdy became five caller ports
  (`non_spec_int/branch/float/vector/mem`) wired to the cluster
  IQs — the identical form the same function already used for its
  LSQ branch (`non_spec_lsq`); the ADR 0006 comment now says every
  branch rides a caller.
Checker: all files at baseline. Sweep 358 → 358 (the conversion's
effect is architectural: the translator's P1 promotion and P2/P3/P4
recognition now have no in-tree model users; the mechanisms stay in
gen_engine per the pose's stated default). Battery green.

### Undriven interfaces — NOT removed, awaiting the user's word
Three interfaces have no consumer in the composed core: BAC's
`deactivate_thread_ifc`, Decode's `dr_pop`, Decode's `_decode_inst`.
Each has dedicated block tests asserting designed behavior and —
unlike the removed wb_mispredict port — no consumed replacement
carrying the same function, so removing them would delete designed,
tested capability rather than dead weight. They stand as R30
warnings on FrontendV2's report. Removal or parent-level export is
a separate ruling.

### Exclusions (unchanged, by design)
PerThreadFetch's `_cfg_decoder` (pyisa seam object, not an
inter-component callback); IEW's pattern-A `object.__setattr__`
backrefs (pre-M4 family); Fetch's dynamic-name port setattr family;
bimodal's `_cfg_num_entries` (a plain int config field, not a
callback).
# M5 — dict payloads, model-side (LANDED + VERIFIED 2026-12-02, uncommitted)

User ruling (2026-12-02): land core M5 + add-ons — the priced 8 cases
(m5_pricing.md), delta 8 expected. Model side only; no translator
changes; nothing committed.

## What landed

Core (pricing §1):

1. **LQCore `pending_insert_delta`** (lq_core_cl.py) — construct-local
   annotated factory `_make_insert_delta() -> Dict[int, int]`; the
   construct initializer and all three reset/commit re-init arms call
   it. Semantics unchanged (`.get(tid,0)+1` producer, `.items()` commit
   consumer, wholesale clears now via the factory).
2. **SQStore `pending_insert_delta`** (sq_store_cl.py) — identical twin,
   same factory idiom, all four assignment sites.
3. **LSQParent `pending_fault_retry`** (lsq_parent_cl.py) — shared
   construct-local `_make_tag_int_map() -> Dict[int, int]`; construct
   init + reset arm.
4. **LSQParent `trans_req_era`** — same shared factory; construct init
   + reset arm.
5. **ROB `_state_fault_info`** (rob_cl.py) — the slot dict is now the
   module-level dataclass `FaultSlot {seqnum: int, rob_idx: int,
   fault: FaultInfo = field(default_factory=FaultInfo),
   trap_updates: Optional[Dict] = None}`, placed next to ROBEntry.
   `_make_fault_slot() -> FaultSlot` / `_make_fault_slot_list() ->
   List[FaultSlot]` annotated (M1 idiom). All consumers converted from
   `_slot["x"]` to `_slot.x` (squash release, WB populate, retire
   release, head forward — including the two release-match `if` lines).
   `trap_updates` itself stays a plain unparameterized dict per the
   pricing §4 exclusion (sparse CSR map + dynamic `"_redirect"` key);
   the field cleared anyway — the Optional[Dict] declaration is
   complete enough for the translator.

Add-ons (pricing §3.4, §2.1, §2.2):

6. **Dispatch `next_intra_batch_shadow`** (dispatch_cl.py) — annotated
   factory `_make_intra_batch_shadow() -> Optional[Dict[int, int]]`
   returning None at construct, matching the field's real lifecycle
   (None → fresh {} per batch in up_process → None at reset). The
   reset arm calls the same factory (R17 exact-match).
7. **BPU `train_filter_query`** (bpred_unit_v2_cl.py) — return is now
   the module-level dataclass `TrainFilterOwed {counter_write_owed,
   install_owed, tage_work_owed: bool}` (all-True defaults = the
   query's answer-on-uncertainty); the method is annotated
   `-> TrainFilterOwed` and builds through the construct-local
   const factory `_make_train_filter_owed(...)`. BAC's two consumer
   sites (bac_v2_cl.py drain + companion) read attributes. Tests:
   BACV2's scripted stub and the ADR-0057 hook constants
   (_COUNTER_ONLY / _INSTALL_OWED / _NOTHING_OWED in three test files)
   now build TrainFilterOwed.
8. **CSRFile triggers** (csr_file_cl.py) — module-level dataclass
   `TriggerData {tdata1, tdata2, tdata3: int}`. The `_state_triggers`
   storage is retyped (`_make_triggers_state() ->
   List[List[TriggerData]]`), the CSR read/write paths use attribute
   access, and `read_triggers` is annotated `-> List[TriggerData]`
   returning fresh TriggerData copies (snapshot copy semantics
   preserved), built through the construct-local const factory
   `_make_trigger_data(...)`. Consumer: FUPool's `_trigger_match_fault`
   reads `slot.tdata1` / `slot.tdata2` (attribute access replaces
   `.get(...)` — model-produced snapshots never contain None slots;
   ReadOperand only stamps the snapshot through). CSRFile tests
   updated to attribute assertions.

Judgment calls (named): dataclass names `FaultSlot` (ROB),
`TrainFilterOwed` (BPU), `TriggerData` (CSR) — all module-level in the
owning model file, following the ROBEntry / interface-record idiom;
the two BPU/CSR dataclasses are constructed in callee methods only
through construct-local const factories, because direct construction
in a method trips R32 (the checker's own advice is the factory form);
Dispatch's factory returns None rather than changing the field's
initial value to {} (the lifecycle is genuinely Optional).

## Verification

- Targeted suites (each dir its own invocation): LQCore 131, SQStore
  120, LSQParent 273, ROB 59, O3Control 45, Commit 97, Dispatch 50,
  IEW 113, BPredUnitV2 696 + 2 xfailed (baseline), BACV2 134, CSRFile
  56, FUPool 63, ReadOperand 43, ReadOperandMem 6 — all pass.
- Full battery: 36/36 dirs at baseline xfails (BPredUnitV2 2 +
  Testbench 1), run on the final source.
- cl_checker vs each touched file's own baseline: lq_core 10e→9e,
  sq_store 17e→16e, lsq_parent 12e→10e (the `= {}` initializers were
  R_FV12 violations; the const-factory calls clear them), rob 2e→2e,
  dispatch 2e→2e, bpred 36e→36e, bac 16e→16e, csr_file 2e→2e,
  fu_pool 0e→0e. No new violations anywhere. (First pass had three:
  dispatch R17 reset-mismatch and R32 ×3 on direct dataclass
  construction in methods — all fixed by the factory forms above and
  re-verified to exact baseline.)
- Sweep (/tmp/cl_sweep_m5 vs /tmp/cl_sweep_p1b, run twice on the
  final source with identical results; 0 generator crashes;
  generation-clean root set identical):
  - Per-root standalone problems: LQCoreCL 11→10, SQStoreCL 6→5,
    LSQParentCL 23→19, ROBCL 17→16, DispatchCL 74→73,
    BPredUnitV2CL 17→16, CSRFileCL 12→12.
  - Total problem instances across all 56 roots: 997 → 976 (−21;
    composed trees multiply each cleared field).
  - Message-text diff, report-verified: **6 unique problems cleared**
    — `pending_insert_delta` (one message covering both the LQ and
    SQ fields), `pending_fault_retry`, `trans_req_era`,
    `_state_fault_info`, `next_intra_batch_shadow`, and
    `train_filter_query`'s Dict[str, bool] export refusal. Case 8's
    `read_triggers` problem transformed, net 0 (see Residue).
    **Zero genuinely new problems**: the diff's apparent additions
    (O3Core `get_pc` + one schedule identification; Dispatch fifo
    fields re-typed under the O3Core root) were verified present
    verbatim in the p1b reports — artifacts of the line-shifted
    unique-key accounting.
  - Categorize headline (unique-key count): 358 → 358 — flat despite
    the clears, because the keys embed line ranges and the nine
    edited files shifted lines throughout (this program's standing
    accounting caveat). The kind table moved construct-field
    102→101 and dict-related 4→3 (both dict returns left the dict
    kinds; read_triggers re-appears under the export-ABI kind). The
    pricing's ~350 headline estimate did not materialize in this
    accounting; the instance-level (−21) and message-level (−6,
    +0 new) figures above are the measured effect.

## Residue (unchanged, per pricing)

- Case 8's standalone-root problem changed shape, not count: the
  `read_triggers` export problem is now `List[TriggerData]` instead of
  `List[Optional[Dict[str, int]]]` — the standing export-ABI family
  (same as the List[int] interface returns); the payload itself is
  honestly typed in storage, return, and consumer.
- Excluded and untouched: SRE bundle (ROB rob_sre_query + IQ
  sre_shadow), Dispatch inst_dict fifos, TageTables, BPU _predict_ft
  row dict, trap_updates internals, LQ/SQ/IQ entry-record dicts.
# SRE bundle — LANDED + VERIFIED 2026-12-02 (uncommitted)

User ruling (chat, 2026-12-02): "Land the SRE bundle — delta 3."
Model side only; gen_engine.py untouched (md5 74215f33…). Scope was the
SRE shadow payload chain end to end: ROB `rob_sre_query` → IQ
distributor → IntIQ/MemIQ cluster shadows → Commit's two readers.
Pricing: m5_pricing.md §2.3 + §3.1; census confirmation:
remaining_census.md §8. Backups: whss5 /tmp/pre_sre_*.

## Payload shapes (traced in the current tree, post-M5 line numbers)

- ROB storage `_state_sre_list[tid][sid]` is a dict
  `{state, youngest_pos, boundary_pos}` (`_make_sre`, rob_cl.py) —
  storage keys are NOT the query keys.
- The query row is `{state, boundary, boundary_pos}` where `boundary`
  mirrors `boundary_pos`; the per-thread return is
  `{sres, alloc_count, tail_ptr, max_entries}`.
- The IQ distributor repeats the per-thread meta into every cluster
  entry: `{state, boundary, boundary_pos, alloc_count, tail_ptr,
  max_entries}` (all int).

## What landed

Three dataclasses, module level in rob_cl.py next to FaultSlot (the
M5 placement precedent — ROB owns the SRE contract; consumers that
construct import from `.rob_cl`, read-only consumers just use
attribute access, the TrainFilterOwed/BAC pattern):

- `SreQueryEntry {state, boundary, boundary_pos}` — query row.
- `SreThreadShadow {sres: List[SreQueryEntry], alloc_count, tail_ptr,
  max_entries}` — per-thread query return.
- `SreShadowEntry {state, boundary, boundary_pos, alloc_count,
  tail_ptr, max_entries}` — cluster shadow entry.

Conversions:

- rob_cl.py: `_rob_sre_query_method` annotated
  `-> List[SreThreadShadow]` (M1 idiom) and builds the dataclasses.
  Construction goes through construct-local const factories
  (`_make_sre_query_entry`, `_make_sre_thread_shadow`) — direct
  construction in the callee method tripped R32 ×2 on the first
  checker pass, exactly the M5 lesson; routing through the factories
  restored the file to its exact baseline (2e/1w).
- iq_cl.py: distributor reads `_tmeta.sres / .alloc_count / .tail_ptr
  / .max_entries` and builds `SreShadowEntry` via a construct-local
  factory `_make_sre_shadow_entry` (same R32 fix; iq back to 0e/3w).
  The distributor's `"sres" in _tmeta` branch and its plain-list
  passthrough arm are GONE (see judgment calls).
- int_iq_cl.py / mem_iq_cl.py: `_sre_wrong_path` converted from
  `.get()` chains to attribute access (both twins). The pending/state
  fallback reads and `set_sre_shadow` needed no change — they only
  select and index the shadow list.
- commit_cl.py: both readers converted — the stale-resolve
  classification scan (`_st_row.sres`, `_st_r.state/.boundary_pos`)
  and the IEW-squash SRE cancel test (`_row.sres`, `_r.state`,
  `_r.boundary_pos`).

Tests converted to the dataclass shape: Commit conftest MockSREQuery
(builds SreQueryEntry/SreThreadShadow), the two Commit test overrides
of `sres_shadow[0][0]`, IEW conftest `mock_sre_squash` (all threads
now return SreThreadShadow), and the six IQ adr0033 fixtures (the
stale dict keys `oldest`/`youngest`/`counter` were dropped — no
consumer ever read them).

## Judgment calls (named)

1. **ROB storage NOT converted.** `_state_sre_list`/`_next_sre_list`
   stay dicts: the literal in `_make_sre` is fully typed
   (Dict[str, int]), the storage is ROB-internal and unflagged, and
   the query return's honest type comes from its own construction +
   annotation. Converting storage would have touched ~15 more
   internal sites (insert walk, up_rob mirror, drain scans) for zero
   flagged problems.
2. **Distributor passthrough arm removed.** It existed for test
   doubles returning plain lists/dicts (IEW conftest's non-target
   threads returned `[{"state": 0, ...}]`). All in-tree doubles now
   return SreThreadShadow, so the arm is dead; the distributor's
   contract is the dataclass, uniformly.
3. **`_sre_wrong_path` membership arm is vacuous under the
   dataclass.** Previously `"boundary_pos" not in sre` raised the
   P7 hard error for meta-less fixture dicts. A SreShadowEntry always
   carries the field, so that arm cannot fire; the surviving
   `max_entries <= 0` arm preserves the hard error for meta-less
   fixtures (a default entry has max_entries=0). The `.get(k, 0)`
   defaults map 1:1 to the dataclass field defaults (all 0). The
   raise message now prints the entry repr instead of sorted keys.
4. **Dataclass names/placement**: pricing's two names kept
   (SreThreadShadow, SreShadowEntry); the 3-field query row needed
   its own name — SreQueryEntry. All three module-level in rob_cl.py.

## Verification

- Targeted suites: IQ 132, ROB 59, Commit 97, IEW 113, O3Control 45 —
  all pass.
- Full battery: 36/36 dirs, 3,509 tests passed, baseline xfails only
  (BPredUnitV2 2 + Testbench 1), zero failures.
- cl_checker vs own baselines: rob 2e/1w, iq 0e/3w, commit 24e/6w —
  identical; int_iq and mem_iq clean (as at baseline).
- Sweep (/tmp/cl_sweep_sre vs /tmp/cl_sweep_m5, message-text diff):
  the 3 SRE messages cleared (IntIQ `pending_sre_shadow` +
  `state_sre_shadow`, ROB `rob_sre_query` Dict export); total
  problems 976 → 970 instances; unique keys 273 → 271. Per-root:
  IEWCL 220→218, IQCL 35→33, ROBCL 16→16. MemIQ's shadow pair
  converted identically and surfaced nothing (MemIQCL 6→6).
- **Transformed, not cleared**: the ROB standalone-root problem is
  now "method return has type List[SreThreadShadow], which the
  export ABI cannot represent" — the standing export-ABI family
  (remaining_census §2), the same landing shape as M5's
  List[TriggerData]. The payload is honestly typed end to end; the
  remaining refusal is the ABI ruling's, not this bundle's.


# Staging tuples, Groups T + I — LANDED + VERIFIED 2026-12-02 (uncommitted)

One landing, as ruled (the pricing had recommended two; the user ruled
T + I together). Model side only — gen_engine.py untouched
(md5 74215f33…). Pricing: staging_pricing.md. Backups of every touched
file at whss5 /tmp/pre_stg_*.

## Group T — BranchResolve train path (9 keys / 26 instances)

Declarations only, via the M1/M2 annotated-factory idiom: a
construct-local `# cl_check: const_func` factory with an annotated
return now produces each field's initial value at the construct
declaration AND at every reset arm. No consumer rewrites, no runtime
change — the factories return exactly the `[None] * n` /
`[[] for …]` values the fields held before.

- T1 (5 keys) `List[Optional[BranchResolve]]`: Commit
  `_next_bc_train_companion` (`_make_bc_train_companion`), Commit
  `_state/_next_train_companion_hold` (`_make_train_companion_hold`),
  BAC `_state/_next_train_companion_hold`
  (`_make_train_companion_hold`). The O3Control/Frontend bus fields
  were already declared with this type and were not touched.
- T2 (2 keys): BAC `_state/_next_train_buffer` via
  `_make_train_buffer() -> List[List[Tuple[BranchResolve, bool]]]`
  (typed tuple, per pricing — not a dataclass; positional consumers
  unchanged).
- T3 (1 key + the unflagged twin): Commit `_state/_next_resolve_backlog`
  via `_make_resolve_backlog() -> List[List[Tuple[bool, BranchResolve]]]`.
  test_commit_adr0057.py's raw-tuple seeding is untouched and passes.
- T4 (1 key): BPU `_pending_resolve` via
  `_make_pending_resolve() -> List[Optional[BranchResolve]]`. The
  annotation names the one existing BranchResolve definition
  (imported from interfaces/backward_ctrl_ifc); it does not
  re-declare it, so the bpred_unit_v2_cl.py design note against a
  BPU-side copy of the record stands.

Imports added for the annotations: commit_cl.py (Tuple;
BranchResolve), bac_v2_cl.py (typing List/Optional/Tuple;
BranchResolve — the file previously named the type nowhere),
bpred_unit_v2_cl.py (List; BranchResolve).

## Group I — BPU inflight records (3 keys / 12 instances)

New module-level dataclass in bpred_unit_v2_cl.py, beside
TrainFilterOwed (the M5 placement precedent):

`InflightRecord` — the pricing's 18 fields in push-literal order
(in_flight_id, window_base, tag_image, ghr_seq, ghr_n, terminal_idx,
terminal_slot, end_pc, pred_target, count, bmap, ras_ck, ind_ck,
start_pc, is_branch: bool, l1_slot_dir, l1_sat_dir,
l2_resp: Optional[CPredBatchLookupResp]); every field carries a
default (0 / False / None — see trap (a)).

- The three ring fields (`_pending/_state/_next_inflight`) are
  declared and reset via `_make_inflight_slots()
  -> List[List[Optional[InflightRecord]]]`.
- Both `_predict_ft` push literals and the transport-dark subset
  literal became `_make_inflight_record(...)` calls — a
  construct-local const factory (R32 routing, trap (b)); the pushes
  pass all 18 fields as keywords, in the literals' own order, with
  their interleaved comments preserved in place.
- All 52 `w["…"]` reads in `_do_finalize` (incl. two comment/f-string
  mentions) converted to attribute reads. The hist-row dict
  (`row[…]` / `wrow[…]`) is a different record and was not touched.
- Tests: 13 dict reads converted to attribute access across
  test_bpu_v2_transport_t1.py (10), test_bpu_v3a_skid_ring.py (2),
  test_bpu_v3b_finalize_stall.py (1).

## Traps, as handled

(a) **Transport-dark subset record** (bpred_unit_v2_cl.py, the
`_pending_inflight[tid][0] = {…}` 3-key write): re-verified
dropped-unread before relying on it — in dark mode
(`not s._cfg_l2_enable`) up_process clears slot 0 unread, the write
never goes through `_push_inflight` so `_pending_inflight_count`
stays 0 and the promotion loop (`_advance_inflight`, `range(p)`)
can never carry it into the ring, and `_do_finalize` reads only
`_next_inflight`. It now constructs a full InflightRecord through
the factory with only the 3 census keys passed; the other 15 fields
take the dataclass defaults. Dropped-unread semantics preserved
exactly.
(b) **R32**: all dataclass construction in callee/update contexts
routes through the construct-local const factories
(`_make_inflight_record`, `_make_inflight_slots`,
`_make_pending_resolve`); the post-landing checker shows no R32
(see Verification).
(c) **Test dict reads**: converted (above); one further site the
pricing's grep had not listed — see judgment call 3.
(d) **Aliasing/copy semantics**: model-side, records are only ever
moved by identity between the three rings (promotion copies the
reference; commit copies the reference) and are never mutated after
push (no `w[…] =` writes exist — the only record mutations in the
file are hist-row writes, a different record). A dataclass preserves
this exactly, since the same object is assigned throughout. The one
copy site in the whole conversion surface was in a test (judgment
call 3).

## Judgment calls (named)

1. **Factory names/shapes**: `_make_bc_train_companion`,
   `_make_resolve_backlog`, `_make_train_companion_hold` (Commit —
   placed in Commit's existing const-factory block);
   `_make_train_buffer`, `_make_train_companion_hold` (BAC — placed
   immediately before the train-buffer declaration; BAC had no
   const-factory block); `_make_inflight_slots`,
   `_make_pending_resolve`, `_make_inflight_record` (BPU).
   List-building factories use the tree's loop form
   (`result = [None] * n; result[i] = []`) where the local idiom
   avoids comprehensions in const factories (Commit, BAC); the BPU
   slots factory returns the same comprehension literal the
   declaration previously used, verbatim.
2. **InflightRecord field order/defaults**: push-literal order;
   defaults on all 18 fields so the transport-dark subset
   construction is expressible (trap (a)). The two real pushes pass
   every field explicitly, so defaults are load-bearing only on the
   dark path.
3. **Test snapshot copy (outside the pricing trace)**: 
   test_bpu_v2_transport_t1.py snapshotted the record with
   `carried = dict(accepted_window(dut))` before settle, then read
   `carried["…"]`. `dict(d)` was a shallow copy; the faithful
   dataclass equivalent is `dataclasses.replace(...)` (the file
   already imports dataclasses). Changed to that; the three
   `carried[…]` reads became attribute reads with the rest. This was
   the landing's only test failure on first run (695 passed / 1
   failed), fixed and re-verified (696 + 2xf).
4. **BAC `get_pending_squash` did NOT transform**: the pricing
   allowed for its pending-squash 6-tuple's companion element [5]
   retyping from None to BranchResolve under Group T. Measured: the
   problem is message-identical before and after
   (`Optional[Tuple[int, int, BPUSquashReq, int, int, None]]`) —
   the tuple's element inference evidently does not flow from the
   T1 hold declarations. Counted delta 0, as priced; reported here
   because the transform was the priced uncertainty.

## Verification

- Targeted suites: Commit 97, BACV2 134, BPredUnitV2 696 + 2xf,
  O3Control 45, FrontEnd 21, IEW 113 — all pass.
- Full battery: 36/36 dirs, 3,509 passed, baseline xfails only
  (BPredUnitV2 2 + Testbench 1), zero failures.
- cl_checker vs own baselines (message-text diff, line numbers
  normalized): commit 24e/6w → 20e/6w, bac 16e/3w → 12e/3w,
  bpu 36e/2w → 30e/2w. **Zero new violations in any file**; the
  only deltas are cured R_FV04 (ListComp in @update_ff reset arms)
  and R_FV12 (non-constant initial value) entries — bac ×4,
  commit ×4, bpu ×6 — the violations the bare `[[] for …]` /
  comprehension initializers themselves carried.
- Sweep (/tmp/cl_sweep_stg vs /tmp/cl_sweep_sre, message-text diff):
  unique keys 271 → 259 (−12), categorize headline 356 → 344 (−12),
  problem instances 970 → 932 (−38 = T −26, I −12). The diff is
  exactly the 12 targeted construct-field keys (T1 ×5, T2 ×2, T3 ×1,
  T4 ×1, I ×3) and **0 genuinely new problems**; 0 generator crashes,
  clean-root set unchanged. Per-root: BACV2 13→5, BPredUnitV2CL
  16→13, CommitCL 11→7, FrontendV2 28→20, O3ControlCL 19→15,
  O3CoreCL 260→249.

## Excluded (unchanged, per pricing)

Group S (`_pending_released_rows` set — no dialect set type; awaits
its micro-ruling), the BAC pending-squash 6-tuple itself (different
sub-shape; its OTHER problem stands verbatim, judgment call 4), the
hist-row record (BPU record program), and everything else in the
remaining queue.
# Export-ABI A+B — widen return projection (B), then flatten fixed-capacity lists at the boundary (A)

Date: 2026-12-02. Ruled by the user 2026-12-02 in chat: "Rule A+B —
one translator program, B first". Pricing: `export_abi_pricing.md`
(51 keys carry the export check; 42 are ABI-shape problems, 9 are
unknown-type refusals in the same message, out of scope).
TRANSLATOR SIDE ONLY: `gen_engine.py` in the pymtl3 submodule
working tree on whss5. No model files changed. UNCOMMITTED.
Baseline gen_engine md5 74215f331201dc301f5f7ae8b01a02d0 (backup
/tmp/gen_engine_pre_abi.py); final md5
82a28d7a30d295e8989e47bd6c5871f3. Baseline sweep /tmp/cl_sweep_stg
(259 keys / 932 instances, headline 344).

## Step B — widen return projection

- `exportable_ret` is now recursive (`_exportable_ret`): nested
  dataclass fields and tuple elements that are dataclasses/tuples
  project recursively over int-like leaves; str leaves at nested
  positions project as `_len` + indexed `_chr` exports (ord,
  index-guarded). The pre-A+B predicate is preserved verbatim as
  `exportable_ret_v1` and the emitter dispatches on it, so every
  previously-exportable shape emits byte-identical code; new shapes
  go through the recursive `_project_exports` (one int export per
  scalar leaf, v1 naming: field/tuple suffixes, `_present`
  companions, bodies bind `r = call` once, guards fold into
  conditionals returning 0). `_return_exports_with_builds` routes
  composite returns to the projector (its old fall-through emitted
  the raw call as an int — broken).
- Kept refused, by design: bare str returns (str only nested),
  Optional[Tuple] returns (the one in-tree case, BAC
  get_pending_squash, carries a None-typed element), Dict / float /
  unknown / callable leaves anywhere.
- Enabling fix (judgment call, in scope because no A+B engine with
  a `field()` default could build without it): DataclassInfo's
  default-text capture stored `repr(Field(...))` for `field(...)`
  defaults and emit_dataclass emitted it verbatim — unparseable
  Codon (the standing latent PL2Cache/FreeList mirror defect; no
  building engine contained a `field()` default, so the fix cannot
  regress a building engine). Now: a default_factory becomes the
  factory call `(factory)()` (list → `[]`, dict → `{}`); a plain
  default keeps its repr.
- Fixture (new package /tmp/abifix on whss5, sources in
  codon-demo/abifix/): BRetCL returns a nested dataclass
  (OuterNested{Inner}), Tuple[Inner, int], Tuple[str, int].
  Pre-change: rc=2, exactly 3 export problems. Post-B: rc=0, engine
  BUILDS, differential (abi_tb_b.py, ctypes vs PyMTL3 sim) PASS —
  including the str len/chr round-trip and out-of-range chr → 0.
  Negative fixture NegCL still refuses with exactly its 2 export
  problems.
- Measured (sweep /tmp/cl_sweep_abiB vs stg, message-text diff):
  headline 344 → 343, keys 259 → 258, instances 932 → 931; exactly
  1 message cleared (LQCoreCL Tuple[str, FaultInfo] return), 0 new.
  The other priced B candidates (RenameMap resp tuple pair, ROB
  resps) are entangled with List fields and cleared under A
  instead — B's mechanism is fixture-proven; its standalone sweep
  delta is small for that reason, reported as measured.

## Step A — flatten fixed-capacity lists at the boundary

- Capacity proof (judgment call): a list argument's capacity is
  the length of that list in the dataclass's own default instance
  (`DataclassInfo.cls()`), the same elaboration grounding the
  field table's instance walk uses; nested lists are
  uniformity-checked against the default instance, dataclass
  elements take their own type's default-instance caps recursively
  (cycle-guarded, cached). A zero-length, missing, or None default
  proves nothing; a bare List argument (no owning dataclass
  default) is unprovable. Any unprovable list field makes the whole
  dataclass argument unprovable — the export stays refused with
  the standing diagnostic.
- Flat layout (judgment call): argument side — a `<name>_count`
  int parameter first, then the per-index flattened element
  parameters in field/index order, recursively; the build lines
  reconstruct the full capacity-length list and truncate it with
  `[:count]`, so the body sees exactly the caller's list. Return
  side needs no capacity proof: a `<path>_count` export plus
  `<path>_elem` exports whose trailing parameters are the indices
  (idx0, idx1, … per nesting level), index-guarded to 0. The count
  representation is a plain int (c_int64), like every ABI scalar.
- `exportable_arg` takes the cap tree; `_check_export_types` and
  all four `_flatten_arg` call sites thread
  `Translator._caps_for_type(t)`. Caps are computed only after
  Inference completes (Scanner runs after Inference.run), so they
  read refined field types.
- Fixture: AbiCL in the same package — a dataclass-with-List-fields
  argument AND return (Outer{List[int] cap 4, List[Inner] cap 3}
  via default_factory), a ListBox argument (cap 5), List[int] and
  List[Inner] returns. Pre-A: rc=2 with exactly the 5 list-carrying
  problems. Post-A: rc=0, engine BUILDS, differential (abi_tb_a.py)
  PASS — list contents round-trip at lengths 0, 1, capacity−1,
  capacity in BOTH directions, plus the put_outer sum over the
  reconstructed lists. NegCL unchanged (exactly 2 refusals).
- CPredBatchLookupReq (the known Bimodal defect case): its
  keys/window_keys defaults are None, so capacity is unprovable
  and the export STAYS REFUSED — verified in the final sweep:
  GshareV2CL still generates no engine (report only), so the shape
  is refused honestly, never emitted broken. The round-trip
  correctness of the mechanism it would use is the AbiCL fixture
  above.

## Final measurement (sweep /tmp/cl_sweep_abi vs /tmp/cl_sweep_stg)

- Headline 344 → 316 (−28); unique keys 259 → 238 (−21);
  instances 932 → 901 (−31). Export-ABI messages 34 → 16:
  19 cleared (16 N / 3 S per the pricing's split), 0 genuinely new.
  The one apparent new message is a categorize representative flip
  at span rob_cl.py:751-868: the span carried two export problems
  at baseline and stores one representative; A+B cleared the
  RenameROBInsertResp return, so the representative became the
  still-standing RenameROBInsertReq argument problem (present in
  the baseline report verbatim, count 1 in both).
- Cleared: MemIQ List[int] ret; CSR List[TriggerData] ret;
  FreeList req arg + resp ret; Gshare List[Optional[int]] ret (S);
  LQ Tuple[str, FaultInfo] ret (step B); RenameMap tuple-pair ret,
  RenameMapSetResp, CommitRenameMapResp; ROB RenameROBInsertResp,
  ROBSquashResp, RenameROBSquashWalkResp, List[SreThreadShadow]
  ret; Scoreboard req args ×2 + query resp ret; Commit
  RenameCommitFIPWriteReq arg; BTBWindowResp ret (S); Tage
  Tuple[int, List[int]] ret (S).
- FreeListCL is newly generation-clean (clean roots 9 → 10).
- Residue — all 16 remaining messages, each named:
  - Priced residue: BAC Optional[Tuple[…, None]] ret; Tage
    Optional[WindowResult] ret (plain __slots__ class, not a
    dataclass); CPredBatchLookupReq arg (None defaults, above);
    BTBWindowResp arg (records default [] — zero-length proves
    nothing; its return cleared).
  - Unknown-type family (out of scope, not ABI shapes): Tage
    unknown ret; Tage Optional[Tuple[unknown, unknown]] ret;
    ROBReadHeadResp ret (head_inst / head_batch_insts / find_inst
    typed unknown — every list field of the resp IS carriable
    now); ROBFindResp ret (inst unknown); IEWToCommitReq arg
    (ic_resolve unknown); LSQExecuteRespBundle arg (fault_info
    unknown).
  - Dict-carrying fields: WBToROBUpdate arg (trap_updates
    List[Dict]); RenameROBInsertReq arg (rob_insert_inst
    List[Dict[unknown, unknown]] — the inst_dict family).
  - Zero-length defaults: LoadToDCacheReq / StoreToDCacheReq args
    (bank_map is field(default_factory=list) → []).
  - None-typed element: BackwardCtrlBus args at IEWCL and
    O3ControlCL — bc_train_companion refines to List[None] in
    these elaborations (the companion slots are never populated
    with a concrete BranchResolve there); every other field of
    the bus has proven caps.
- Exposed next-layer defect (not caused by A+B, out of scope):
  the FreeListCL engine, emittable for the first time, does not
  build — the dataclass mirrors' __init__ defaults emit the
  models' default_factory lambdas verbatim,
  `(lambda: [False] * (P.MaxWidth * P.MaxDestRegs))()`, and the
  params module P is not defined in the engine. A mirror-defaults
  emission item, latent while the root was refused.

## Consumer compatibility

- FTQ engine generated with the baseline gen_engine and with the
  final one: BYTE-IDENTICAL (diff empty). Demo (PulseAccumCL)
  engine likewise byte-identical. Previously-exportable shapes are
  dispatched through the preserved v1 predicate/arms by
  construction and confirmed by these diffs.
- FTQ differential PASS with the final gen_engine; demo
  differential PASS (final (79, 5)).

## Verification

- Fixtures: abifix per step (above); regression set c4fix, c5fix,
  c6fix, c7fix, m3fix, m4fix — all PASS, including their negative
  fixtures, with both the step-B state and the final state.
- Demo + FTQ differentials PASS (above).
- Sweeps: /tmp/cl_sweep_abiB (step B) and /tmp/cl_sweep_abi
  (final), diffed against /tmp/cl_sweep_stg by message text.
- Battery NOT run: translator-only landing, no model file touched
  (M4 precedent — the bar is fixtures + demo + FTQ differentials +
  sweep).
- Judgment calls: the capacity-proof mechanism, the flat layout
  order, and the count representation (Step A); the kept-refused
  shapes (Step B); the DataclassInfo field()-default enabling fix
  (Step B). One fixture-side note: the abifix Inner factory
  constructs with literals because the translator's standing
  convention types unannotated closure parameters as int (a bool
  field refined to int keeps a 'False' default text) — fixture
  avoided the shape; no translator change was made to unify.
