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


# Interface-array rewrite of factory gap 2 — callee arrays

Date: 2026-12-02. Ruled by the user 2026-12-02 in chat: "rewrite
setattr using interface array in this case" — for the factory-made-
methods GAP 2 families, replace the `setattr(s, f"…_{i}",
CalleeIfcCL(method=<factory>(...)))` construct loops with named
interface-array declarations (the M3 declaration shape, in the
CALLEE direction) and extend the translator's interface-array
scheme to cover callee arrays. Pricing: `factory_pricing.md`
(gap 2 = 9 keys). Landed as a pair (model rewrite + translator
extension) on whss5, UNCOMMITTED, on top of the pre-rewrite
checkpoint commits (gem5 `608056bb3f`, pymtl3 `6b5a396f`).
gen_engine.py md5 82a28d7a30d295e8989e47bd6c5871f3 (backup
/tmp/gen_engine_pre_ifa2.py) → b131a25f498432aa6c315d80381a3ad9.
Baseline sweep /tmp/cl_sweep_abi (headline 316, 238 (file:lines)
keys, 903 instances). FUPool gap 1 (T1, `_resolve_factory`
s-rooted args, 7 keys) is NOT ruled and NOT in this landing.

## Model side

- **ScoreboardCL** (scoreboard_cl.py): the four setattr families
  become list-of-lists interface arrays sized from the same cfg
  parameters — `s.getReg[i][s]`, `s.unsetReg[i][d]`,
  `s.setReg[w][d]`, `s.setRegSquash[sq][d]`. Shape judgment call:
  list-of-lists, because every consumer (constraints, tests)
  indexes the family by its two coordinates separately; a flat
  list would have forced a documented index formula onto all of
  them. Per the priced exception, getReg/setReg use ONE shared
  plain def each (`_getReg_method`, `_setReg_method`): their
  factories never used the captured slot (setReg's lane is a
  legacy label per ADR-0057 §7 — placement routes by register
  class in `_wb_place`). unsetReg/setRegSquash keep per-element
  factory calls with the slot folded from the comprehension
  indices (`i * cfg_max_dest_regs + d`, `sq * cfg_max_dest_regs
  + d`). The scheduling-constraint blocks that fetched ports via
  `getattr(s, f"getReg_{gi}_{gs}")` (bundle, per-slot, and
  producer constraint sets) now index the arrays directly.
- **CSRFileCL** (csr_file_cl.py): `s.fflags_write` is a 1D list
  of CalleeIfcCL, element `[_w]` built by the existing
  `_make_fflags_write_method(_w)` / `_make_fflags_write_rdy(_w)`
  factories (port_idx is load-bearing in both). The fflags_read
  setattr loop is out of scope (not a gap-2 family) and stays.
- **PhysRegFileCL** (phys_reg_file_cl.py): seven guarded 1D
  arrays `s.writeReg_<cls>` (int/float/vec/vecelem/vecpred/mat/
  cc), each under its existing `if s.cfg_has_<cls>:` guard,
  elements from `_make_write_method("<cls>", w)` with the shared
  `_write_rdy_true`. A class whose guard is off has NO array —
  exactly the old absence of its `writeReg_<cls>_<w>` attributes.
  The read_reg_{cluster} setattr aliases are out of scope and
  stay.
- **Consumers**: IEW wiring (iew_cl.py) — the CSR loop now wires
  `s.write_back.fflags_write[_fw] //= s.csr_file.fflags_write[_fw]`
  directly; the PRF loop keeps one `getattr` per class to fetch
  the ARRAY attribute by class name (the class name is a loop
  variable; judgment call — the per-port getattr is gone, the
  remaining getattr fetches the family, then indexes). Block
  tests converted tree-wide: Scoreboard (both test files — call
  sites to `dut.<F>[i][d]`, the four existence tests to array
  shape assertions), IEW (`dut.scoreboard.unsetReg[i][d]`),
  CSRFile (`dut.fflags_write[w]`), PhysRegFile (call sites to
  `dut.writeReg_<cls>[w]`; the cc-omission assertions become
  array-attribute absence — `not hasattr(dut, "writeReg_cc")` —
  and the port-count test becomes per-class length assertions).
- **Spec-surface change (named, per the ruling's terms)**: the
  per-slot ports were spec-named, so the prose that stated the
  synthesized spellings as the interface was updated to the array
  form: scoreboard_cl.py's module docstring and Layer-1 section
  comments; `interfaces/wb_scoreboard_ifc.py` (setReg[w][d]);
  `interfaces/wb_physreg_ifc.py` (writeReg_<cls>[w]);
  `docs/block_spec_cl/PhysRegFile_Block_Spec.md` (§1 port table,
  §4.2 trigger text and pseudo-code); the two cross-references in
  `docs/block_spec_cl/LSQv2_LoadUnit_SubBlock_Spec.md` and
  `LSQv2_MergeBuffer_SubBlock_Spec.md`; comments in
  write_back_cl.py and csr_file_cl.py. Scoreboard_Block_Spec.md
  names the operations only (no synthesized spellings) and is
  unchanged; `docs/block_spec_gem5/` (the C++ model's spec) is
  not touched. Deliberate provenance notes of the form "element
  [i][d] is the port the pre-array form installed as
  <name>_<i>_<d>" remain in the model comments — they document
  the mapping, they do not state the old form as the interface.

## Translator side (gen_engine.py)

The M3 interface-array scheme is extended to the callee
direction, with M3's discipline: classification is per plan,
after elaboration, and anything unresolvable is NOT classified
(its problems stay) — the mechanism never guesses.

- **Declaration**: `ModelInfo.extract_callee_arrays` — a named
  `s.<F>` assigned a list of CalleeIfcCL (a 1D/2D list
  comprehension over `range(...)`, or a literal list) classifies
  as a callee-array declaration; enclosing construct Ifs are
  recorded as guards.
- **Resolution** (`Translator._resolve_callee_arrays`, before
  `_resolve_ifc_arrays`): counts come from the elaborated
  instance (ground truth) cross-checked against counts folded
  from plan bindings — disagreement or indeterminacy does not
  classify. Guards evaluate through `_guard_value`: literals,
  bindings, comparisons/boolean combinations over generation-time
  integers, and derived config flags followed through their
  defining assignment (PRF's `s.cfg_has_int = cfg_num_int_regs
  > 0` — cfg_has_* are derived fields, not parameters). A guard
  definitively FALSE for the plan drops the field (the family
  does not exist in this configuration — no element-type problem
  is reported for an absent array); a guard that cannot be
  decided does not classify.
- **Elements** register in `info.interfaces` under the OLD
  synthesized names (`getReg_0_0`, `fflags_write_0`,
  `writeReg_int_0`), so the root export surface and parent plans
  see exactly the ports the setattr form created. Each element's
  method/rdy ref resolves from the element's CalleeIfcCL call
  with the comprehension variables substituted by the literal
  indices.
- **Factory specialization, plan-side** (`_resolve_factory_for`):
  a factory call resolves to a synthetic closure named
  `<factory>__<elem_name>` with generation-time arguments folded
  (`_fold_gentime`: literals, bindings, integer arithmetic —
  Scoreboard's `i * cfg_max_dest_regs + d` element arguments
  fold). Two enabling fixes over a verbatim copy of
  `ModelInfo._resolve_factory`'s shape: (1) the factory's OWN
  returns are collected without descending into the inner def —
  a plain `ast.walk` also collects the inner method's returns
  and the name check then fails for every factory whose method
  returns a value; (2) factory-body locals the inner def
  captures (plain single-name assignments outside the inner def,
  e.g. PRF's `_base = _cls_to_base[cls_name]`,
  `_reg_class = _cls_to_reg_class[cls_name]`) are replayed at
  the head of the synthetic body — without this the captured
  names are unknown in the specialization (any other factory-
  body statement shape refuses). `ModelInfo._resolve_factory`
  itself is unchanged.
- **Call lowering**: a call reaching an element through a
  subscripted chain (`s.<sub>.<F>[i]`, the owner's own array, or
  a chain produced by an M3 PASS lowering of a caller array —
  the two lowerings compose) rewrites to the element's method
  for a literal index, and to a generated dispatcher `_cal_<F>`
  (if/elif over the row-major flattened index, one arm per
  element) for a variable index; `.rdy()` maps to
  `<element>_rdy` / `_cal_<F>_rdy`. Inference records argument
  types on the addressed element (all elements for a variable
  index). Classified arrays leave the field set everywhere
  (state fields, field table, init emission — including the
  guarded-assign skip PRF needs).
- **Data use refused**: any reference to the array in the
  owner's bodies other than element calls / wiring is
  OUT_OF_DIALECT (`_check_callee_uses`) — the callee-side mirror
  of M3's rule; the array is interface surface, never data.

## Fixture

/tmp/ifa2fix (mirror of the m3fix pattern): ServeLeafCL serves a
1D factory callee array `serve` (index load-bearing in method
AND rdy) and a 2D `grid`; ServeTopCL wires a PASS caller array
onto `leaf.serve[i]` (variable index → dispatcher) and a
DISPATCH caller array onto literal `leaf.grid[i][j]` elements,
and reads `.rdy()` through both. Generation clean for both
roots, engines build, both differentials PASS (top drives the
dispatcher + literal arms + rdy mask; leaf standalone drives the
per-element exports). Negative fixture BadServeCL (`len(s.serve)`
in a block) is refused with exactly the one data-use
OUT_OF_DIALECT.

## Verification

- **Generation, standalone**: ScoreboardCL 9 → 2 problems (the
  ADR-0025 isinstance pair at scoreboard_cl.py:725 stays — other
  family); CSRFileCL 11 → 9 (the two fflags_write unknowns,
  flat_index/value, cleared); PhysRegFileCL 5 → 4 keys (the
  `value` key cleared; the isinstance/getattr pair stays — see
  the transform note). IEWCL 218 → 209, O3ControlCL 15 → 15,
  WriteBackCL 7 → 7, O3CoreCL 249 → 240. No new message text in
  any model, anywhere in the sweep.
- **Transform (named)**: PRF's two staying families are now
  reported once per element specialization (24 elements) instead
  of once for the shared factory — same source lines, same
  messages, same 4 unique keys; instance count rises
  accordingly. Sweep instances 903 → 967 (+64 net: +92 per-
  element transform instances, −28 cleared gap-2 instances
  across Scoreboard/CSR/PRF standalone, IEW and O3Core).
  Per-model header diffs also show schedule-block index shifts
  (e.g. BPredUnitV2 `ff[6]`) — verified relabeling: those
  models' problem counts and message multisets are identical.
- **Sweep** (/tmp/cl_sweep_ifa2 vs /tmp/cl_sweep_abi, message-
  text diff): headline 316 → 307 (−9, all in ERROR 228 → 219;
  OUT_OF_DIALECT 81 and NOT_IMPLEMENTED 7 unchanged); (file:
  lines) keys 238 → 229 (−9); zero new messages; generation-
  clean model set identical (11).
- **cl_checker** vs each file's own HEAD baseline: scoreboard
  2e/0w = , csr_file 2e/13w = , phys_reg_file clean = , iew
  14e/2w = , write_back 12e/2w = , both interface files clean =.
  One waiver was needed: CSR's array elements carry
  `rdy=_make_fflags_write_rdy(_w)`, a factory call the checker's
  interface-array extraction cannot see (it recognizes only a
  plain-name/lambda rdy=), which fired a spurious R27; the
  declaration carries `# cl_check: allow=R27` with the reason
  stated. (Scoreboard/PRF elements use plain-name rdy and needed
  no waiver.)
- **Suites**: Scoreboard 57 passed, CSRFile 56, PhysRegFile 27,
  IEW 113 — each from inside its dir. FULL battery (all 37
  block-test dirs, own invocation each): all passed; xfails
  exactly the baseline pair (BPredUnitV2 2, Testbench 1).
- **Regression**: fixtures c4–c7, m3, m4 all PASS with the final
  translator (negative fixtures refused as before); the new
  translator's reports on the UNREWRITTEN models were verified
  byte-identical to baseline before the model edits landed.
  Demo and FTQ engines generated with baseline vs final
  gen_engine are BYTE-IDENTICAL (demo 995bfddf…, FTQ
  5cc092a5…); demo differential PASS (final (79, 5)), FTQ
  differential PASS, both run live against engines built from
  the final translator's output.

## Judgment calls

- Scoreboard array shape: list-of-lists (consumer indexing),
  not a flat list with an index formula.
- getReg/setReg shared plain defs (the priced exception);
  unsetReg/setRegSquash keep factories.
- IEW's PRF wiring keeps one getattr per class to fetch the
  array attribute by its loop-variable class name; the per-port
  getattr is gone.
- CSR R27 waiver (checker extraction limitation), reason stated
  at the declaration.
- Guard-false callee arrays drop as fields rather than staying
  unclassified: an unconfigured family is absent wiring, and
  reporting an element-type problem for it would be a false
  problem in every plan that configures the class away.
- The plan-side factory resolver's two enabling fixes (own-
  returns collection, factory-prefix replay) are scoped to
  `_resolve_factory_for`; the standing `ModelInfo._resolve_
  factory` behavior is untouched, so no previously-resolving
  direct factory interface changes shape.

## Residue

- ScoreboardCL, CSRFileCL and PhysRegFileCL still do not
  generate standalone: the remaining problems are other families
  (the ADR-0025 isinstance pair + PRF's dynamic getattr — queue
  item (6); CSR's unrelated set). The callee-array mechanism
  itself is proven end-to-end by the fixture (build +
  differential), not by these components.
- FUPool gap 1 (T1) remains unruled and untouched.

# T1 — factory-made methods with s-rooted cfg arguments — LANDED

Date: 2026-12-03. Ruling: user, chat 2026-12-03 ("accept T1
change"), from the factory-made-methods pricing
(factory_pricing.md §1/§6). Translator side ONLY: gen_engine.py
in the pymtl3 submodule working tree on whss5, md5 82a28d7a…
(gap-2 baseline was b131a25f…; the deployed T1 file is
f2a185b076ec701847100eabd33ca3c0, local mirror synced). Backup:
whss5 /tmp/gen_engine_pre_t1.py. NO model files changed.
UNCOMMITTED, on top of checkpoint commits gem5 608056bb3f /
pymtl3 6b5a396f plus the uncommitted gap-2 rewrite.

## What T1 is

FUPool's five getUnit ports are installed as
`CalleeIfcCL(method=_make_getunit_method(Cluster.INT,
s.cfg_fu_opclasses_int, s.cfg_fu_latency_int), …)`
(fu_pool_cl.py:1922-1961). The translator's factory mechanism
substitutes call-site arguments into the factory's returned
closure, but extraction-time resolution
(`ModelInfo._resolve_factory`) admits only Constants, plain
Names, and Attributes *not rooted at s* — it has no plan, so it
cannot tell a cfg field from a state field, and it degrades
every s-rooted call to a ("bad", …) ref. Result before T1:
5 method= OUT_OF_DIALECT refusals + 2 unknown-name ERRORs
(`op_class`, fu_pool_cl.py:1893/1903) from the factory body
being scanned as a plain helper — 7 keys, 21 instances.

## The change (all in gen_engine.py)

T1 rides the gap-2 plan-side specialization path rather than
growing a second substitution implementation — named choice:
extraction-time `ModelInfo._resolve_factory` is left byte-
identical (it has no plan and therefore no sound way to make
the cfg/state distinction), and the widening lives entirely in
the plan-side machinery gap-2 built.

1. `Translator._resolve_factory_ifcs(plan)` (new, :3161),
   called from `_build_plan` (:2553) alongside the other
   per-plan resolution passes. For each direct interface whose
   method/rdy ref is ("bad", <factory call>), it folds the
   call's arguments (`_fold_factory_call`) and retries
   specialization through `_resolve_factory_for` — the same
   plan-side resolver callee-array elements use. On success
   the ref becomes ("fn", <synthetic closure>) and the factory
   moves from `info.closures` to `info.factories`, mirroring
   `ModelInfo._resolve_factory_refs`; that move is what clears
   the in-body unknowns, because the factory body is no longer
   scanned as a plain helper. A ref that still does not
   resolve keeps its "bad" form and its diagnostic, unchanged.
2. `Translator._factory_s_arg_ok(plan, expr)` (new, :2898) —
   the admissibility predicate for an s-rooted argument. It
   admits exactly a single `s.<attr>` naming a declared field
   of the class (`info.field_nodes`) that is never rebound in
   any runtime body. The rebound set is computed by
   `_runtime_written_fields` (:2876) from the class's
   extracted bodies (update blocks, construct-local defs and
   factories, plain class methods) via `s_attrs_assigned`,
   cached on the info. This is the cfg/state distinction made
   mechanically: a field bound once in construct and never
   rebound is a construction-time constant, so substituting
   the field reference yields the very object the Python
   closure captured — there is no semantics change, including
   for mutation through the shared object (only rebinding
   could diverge, and rebinding is exactly what the set
   excludes). A runtime state field, a method name, an
   undeclared attribute, or a deeper s-rooted chain
   (`s.a.b`) is not admissible and keeps refusing — the
   mechanism never substitutes a guess. FUPool's
   `cfg_fu_opclasses_*` / `cfg_fu_latency_*` qualify: assigned
   once in construct (fu_pool_cl.py:1700-1719, from the
   `cfg_fu_config_*` params) and never written again.
3. `_fold_gentime` (:2919) passes an admissible s-rooted cfg
   field through unchanged (after the existing gentime-int
   fold, which still claims scalar cfg bindings first), and
   `_resolve_factory_for`'s binding-admissibility loop (:3013)
   accepts the same shape. The substitution itself is the
   existing `_substitute`: the captured factory parameter is
   replaced by the `s.cfg_…` attribute node, so the synthetic
   closure reads the cfg field — the same shape the factory
   body already uses for its `s.state_*` reads. In the
   generated FUPool-shaped code, `pick_a` reads
   `self.cfg_table_a`/`self.cfg_caps_a` and `pick_b` the `_b`
   fields (fixture engine, below).

## Fixture (whss5 /tmp/t1fix, package t1fx)

`PickLeafCL` mirrors FUPool's getUnit shape: one construct-
local factory `_make_pick_method(kind, table, caps)` installed
on two named ports, called with (enum literal, s-rooted cfg
list, s-rooted cfg list); the cfg lists are built in construct
from `cfg_config_*` params and never rebound; the method reads
per-kind state through `s` and scans the captured lists.

- Pre-T1 gen_engine: generation refused, rc=2, 3 problems —
  2 method= OUT_OF_DIALECT + 1 unknown-name ERROR (the
  `op_class` analogue).
- Post-T1: rc=0, **0 problems**; engine builds with Codon;
  ctypes **DIFFERENTIAL PASS** — drives distinguish the two
  specializations (op 11/12 answer only on pick_a with A's
  caps, op 21 only on pick_b with B's cap, op 99 on neither),
  and a state bump exhausts A's first slot (pick_a reports
  full) while B is unaffected.
- Negative (`BadPickCL`): the same factory called with an
  s-rooted **state** field (`s.state_table`, rebound by the
  churn method) as the table argument. Post-T1 report is
  exactly 1 problem — pick_bad's method= OUT_OF_DIALECT,
  identical in kind, message, and location to pre-T1 — while
  the control port pick_ok (cfg-field arguments) resolves.
  The refusal is preserved, not papered over.

Fixture-shaping judgment calls (both forced by pre-existing
translator behavior adjacent to T1, neither changed by T1):

- The fixture builds its cfg lists with construct
  comprehensions, not FUPool's construct-local helper calls.
  A helper called only from construct init statements gets
  int-typed parameters: helper signatures are recorded from
  call sites in translated bodies, of which there are none.
  Verified against the real model: FUPool's
  `_build_latency_list` / `_build_opclass_list` are called
  only from construct init statements (fu_pool_cl.py:1700-
  1719), so the same typing would meet a future FUPool engine
  build. It is a build-layer gap, not a generation problem;
  T1's bar is generation, and the fixture keeps the
  T1-relevant shape (construct-bound, never-rebound fields)
  intact.
- The fixture's enum is `IntEnum`. The constant folder folds
  an enum member to a literal only when the member is an
  int/str *instance* stripped to a plain value (`int()` for
  the int case): a plain `Enum` member (FUPool's own
  `Cluster` form) does not fold, and a str-mixed member folds
  to a Constant whose repr is the Enum repr — both observed
  live during fixture work, both pre-existing emission
  behavior, neither in T1's scope. T1's concern is only that
  the enum literal is an admissible factory argument, which
  the pricing established and T1 does not touch.

## Verification (translator-only bar; battery NOT run — no
## model files changed, M4/A+B precedent)

- Regression fixtures with the final gen_engine: c4, c5, c6,
  c7, m3, m4, ifa2 — all PASS, including every negative
  fixture (each bad case still refused with its baseline
  problem). t1 fixture PASS as above.
- Demo (PulseAccumCL): differential PASS; generated engine
  **byte-identical** baseline vs final.
- FTQ: differential PASS. Engine comparison: the single
  differing line is the `SCHED_UPDATE` list rotation
  ([2, 3, 4, 2] vs [2, 2, 3, 4] — same multiset). This is
  pre-existing run-to-run nondeterminism in schedule
  construction, proven not a T1 effect: the *baseline*
  gen_engine itself produced both rotations across two runs,
  and baseline-run-2 is byte-identical to final-run-1.
- Sweep (/tmp/cl_sweep_t1 vs /tmp/cl_sweep_ifa2, categorized,
  diffed by message text): headline **307 → 300** (ERROR
  219 → 217, OUT_OF_DIALECT 81 → 76, NOT_IMPLEMENTED 7 → 7);
  file:line keys 229 → 222. The message-text diff is exactly
  the 7 priced FUPool keys — the 5 getUnit method= refusals
  and the 2 `op_class` unknowns — **0 new problems**. The
  only other diff lines are four schedule-identification
  problems (`up_gshare`, `up_per_thread_fetch`,
  `s_stores_pending_ext__1_0/__2_0`) whose schedule slot
  indices (and, for up_gshare, the representative root)
  relabeled between runs; direct re-generation of BACV2 and
  BPredUnitV2CL under both engines shows the identical
  problem present in both roots under both engines, at
  varying slot indices — the known schedule-construction
  nondeterminism, not a clearing and not a regression.
  Clean-model set unchanged (10 roots).

## Residue

- The factory-made-methods program is now closed: gap 1 by
  this landing (T1), gap 2 by the interface-array rewrite
  (previous landing), which superseded the pricing's T2.
- FUPoolCL still does not generate standalone — its remaining
  problems are other families (the pyisa-seam getattr set and
  friends), untouched here. The getUnit mechanism itself is
  proven end-to-end by the fixture (generation + build +
  differential), not by FUPool.
- Two pre-existing emission-layer observations recorded
  above (construct-only helper parameter typing; enum-member
  folding forms) are named for the queue, not fixed here.
## MMU batch — LANDED + VERIFIED 2026-12-03 (uncommitted, on top of
608056bb3f/6b5a396f + gap-2 + T1; model-side only, mmu_cl.py + one new
test file; gen_engine.py NOT touched)

Priced at 16 keys / 18 instances, all in the MMUCL standalone report
(mmu_pricing.md). Landed in the priced order — reset fix first, then
field typing, the dead field, and the closure hoists — with three
judgment calls inside the priced shapes, named below. Result: the
translator's analysis of MMUCL reports **0 problems**; the sweep's
MMUCL entry is a single GENERATOR-CRASH problem, a pre-existing
emitter defect the batch exposed by reaching emission for the first
time (see Residue). Sweep vs cl_sweep_t1 (message-text diff):
headline 300 → 283, keys 222 → 207 (−16 priced keys, +1 crash key),
instances 944 → 927; MMUCL is the only model whose count changed
(18 → 1).

- **Reset fix (class D, the genuine bug).** One line in up_commit's
  reset arm beside the twin's: `s._state_d_resp = [None] *
  s._cfg_resp_queue_size`, between the d_resp counters and the
  `_state_i_resp` storage re-init. Pinned by a new gray-box test,
  o3-block-tests/MMU/test_mmu_reset_coverage.py: hold the response
  sink (`resp_sink.blocked`), drive a D translation so its response
  parks in the ring, pulse reset mid-stream, assert the storage
  array is all None with head/tail/count zero. Red/green verified:
  pre-fix the test FAILS on the storage assert (stale
  `TranslateResult(tag=1, paddr=69632, …)` surviving at index 0);
  post-fix it passes. Side effect, honestly recorded: cl_checker's
  standing R17 on `_state_d_resp` ("reset value differs from
  construct initial") cleared with the fix — the checker total for
  mmu_cl.py went 189 → 188 errors, 38 warnings, and the normalized
  violation-set diff vs baseline is exactly that one R17 removed,
  zero new.
- **Field typing (class A).** `_state_missq_d`/`_state_missq_i` via
  the annotated const factory `_make_missq() -> List[Optional[
  _QueuedMiss]]` at construct + all three reset-arm assignments.
  `_next_walkers` via `_make_next_walkers() -> Optional[List[
  _WalkState]]` returning None at construct — and, one step past the
  pricing text, at the reset arm too: with the factory only at
  construct, cl_checker raised a NEW R17 (construct `_make_next_
  walkers()` vs reset-arm literal `None`); the reset arm now calls
  the factory, the missq pattern, and the R17 does not appear.
  `_next_l2_fill`: module-level `_L2FillRow` dataclass (14 fields;
  `a`/`d`/`kind`/`global_` defaults preserve the consumer's `.get`
  semantics), producers converted from `dict(...)` to the
  construct-local const factory `_make_l2_fill_row(...) -> _L2FillRow`
  (R32 routing — both producers sit in up_walk), the one consumer
  loop converted to attribute reads. `_next_l2_evict`: one return
  annotation on `_l2_plan_fill` → `Tuple[int, int, List[Tuple[int,
  int]]]` — and the FLAGGED RIDER DID NOT MATERIALIZE: the
  extend-harvest consumes the declared return and the key cleared
  with the annotation alone; no translator change was needed or
  made.
- **Pending FIFOs — the priced cure was necessary but not
  sufficient.** `_pending_pl2_resps`/`_pending_ad_resps`: the
  pricing's primary cure (parameter annotations on `_pl2_resp_
  method`/`_ad_resp_method`) plus its named alternative (`Type=
  MMUPL2Resp`/`MMUADResp` on the callees, matching the file's
  `_translate_req_method` shape) BOTH landed and the fields still
  typed `List[List[unknown]]` — neither declaration governs the
  field type through the FIFO's pop/`[:] = held` recirculation in
  up_pl2_collect. The fields cleared only when their types were
  declared at the fields themselves: annotated const factories
  `_make_pl2_resps() -> List[MMUPL2Resp]` / `_make_ad_resps() ->
  List[MMUADResp]` at construct + reset arms (the M1/M2 idiom, the
  same mechanism that cleared the missq rings in this file). The
  annotations and `Type=` stay — they are honest declarations, just
  not the governing one.
- **Dead field (class B).** `_next_walker_attachments` deleted:
  declaration, the up_process_requests clear, the reset-arm clear,
  and the stale comment naming it refreshed (attachments live on
  `_WalkState.waiters`, §3.6). Post-deletion `git grep` over
  src/cpu/pyo3: zero code references; the two remaining hits are
  historical prose (a dated status.md journal entry and this
  program's own pricing record).
- **Closure hoists (class C), split outcome.** `_resp_code` hoisted
  exactly as priced: a plain method taking `mem_fault`/`two_stage`
  as explicit parameters, four call sites updated — its 3 keys
  cleared. `entry_proto` did NOT land in the priced hoist form: a
  bound method placed in the plan dict (`entry_proto=s._entry_
  proto`) fails generation — in value position the translator
  resolves `s.<attr>` only against fields/interfaces/ports/
  subcomponents/constants, and a class method is none of those
  (call position, as `_resp_code` proves, resolves fine). The
  landed form keeps the nested def inside `_plan_l1_fill` with its
  parameters renamed `vaddr_`/`size_`/`asid_` → `vaddr`/`size`/
  `asid`: Python shadowing makes this identical to the original
  (the body uses only its own parameters), and a standalone probe
  of the exact shape verified the emitter produces a genuine
  nested Codon function carrying its own parameters — the emitted
  closure is semantically exact, not a mis-scoped inline. The
  test contract `plan["entry_proto"](vaddr, size, asid)` is
  unchanged (and the model itself never calls it — only tests do).

Verification: MMU suite 106 passed (105 baseline + the new reset
test); full battery all 37 dirs pass, 3,510 passed, xfails exactly
the baseline pair (BPredUnitV2 2 + Testbench 1), zero failures;
cl_checker as above (189 → 188, set diff = the one R17). Backups:
whss5 /tmp/pre_mmu_mmu_cl.py; patch scripts mmu_patch.py /
mmu_patch2.py / mmu_patch3.py in ~/workspace/codon-demo/.

RESIDUE (named, not landed): MMUCL's generated engine cannot be
emitted — the emitter crashes in `collect_leaves`/`dc_leaves` with
`KeyError: 'tuple'` on the PRE-EXISTING `_WalkState` fields
`waiters: tuple` (mmu_cl.py:381) and `ad_targets: tuple` (:418),
whose bare `tuple` annotations the field-table walk treats as a
dataclass name. Untouched by this batch; emission was never reached
before because analysis always refused MMUCL. Same family as the
standing RenameMap `dc_leaves` KeyError ('list'). Analysis-clean is
this batch's claim; the dc_leaves bare-container defect is a
translator-queue item, and whether the MMU engine then compiles is
the further build-layer question (cf. the FreeListCL
mirror-defaults defect).

# ADR 0025 producer normalization — LANDED + VERIFIED 2026-12-03

User ruling (chat, 2026-12-03): land the ADR 0025 producer
normalization as ONE landing, 4 keys. Model + test files only;
gen_engine.py untouched. UNCOMMITTED, on top of checkpoint
608056bb3f / 6b5a396f plus the uncommitted gap-2 + T1 + MMU work.
Pricing: adr0025_pricing.md. Direction per the pricing's ADR finding:
ADR 0025 designs `WBInfo.dest_phys_reg: List[int]` — the PhysRegId
object arms are legacy compat, NOT ADR-sanctioned — so the PhysRegId
channels normalize TO INT and the fault channel TO FaultInfo (the
DECISION 1 type). Every conversion is the exact construction the
consumer's wrap arm performed before; no semantics change. Order
inside the landing: C, then A, then B.

## Channel C — fault helpers (types.py:213/:265, 2 keys)

- `fault_code_of(f: FaultInfo) -> int` is now `return f.fault_code`;
  `as_fault_info(f: FaultInfo) -> FaultInfo` is the identity (kept so
  the ~36 call sites keep their shape). Both isinstance arms deleted.
- Port surfaces take FaultInfo only: LSQParent `translate_result`
  (append unchanged — the helper is identity now), DTLBProbe
  `dtlb_resp` (same), LQCore `_set_phys_addr` and SQStore's
  set_phys_addr port method: `fault=0` default replaced by
  `fault=None` → `FaultInfo()` at entry (the MMU idiom; a dataclass
  instance as a default arg was avoided deliberately).
- Internal sentinels: LSQParent split-dict `"frag0_fault": 0` /
  `"frag1_fault": 0` initializers (×2 sites) and LQCore's entry
  template pair now construct `FaultInfo()`; every
  `.get("fragX_fault", 0)` read feeding `fault_code_of` now defaults
  to a FaultInfo (LQCore ×4, SQStore ×4) so a minimal test split dict
  cannot feed an int into the FaultInfo-only helpers.
- Test producers (AST-span transform, real Call nodes only): DTLBProbe
  tests 17 edits; LSQParent tests 121 edits across 8 files (the main
  test_lsq_parent_cl.py alone drives translate_result positionally
  with int faults at 102 sites — the pricing cited only the fault=15
  kwarg site; the full set is converted); IEW tests 18 dtlb_resp
  edits; TlbiController 1; LQCore frag tests 2 (fault=5). Int 0 →
  `FaultInfo()`, nonzero N → `FaultInfo(fault_valid=True,
  fault_code=N)` — exactly as_fault_info's old construction.

Producers the pricing missed, found by the landing's re-grep and
fixed (named per the landing brief):

1. **DTLBProbe's in-flight fault store** (dtlb_probe_cl.py:495):
   `entry["fault"] = resp["fault"].fault_code` kept the bare code in
   the in-flight entry, re-wrapped at the result-queue append (:593).
   The store stays int — it is a deliberate internal encoding with a
   gray-box contract (test_dtlb_probe_cl.py pins
   `state_in_flight[0]["fault"] == 5`) — and the single wrap exit now
   builds the descriptor via a new construct-local helper
   `_fault_info_from_code(code)` (replacing the `_as_fault_info`
   wrapper, whose only use was that site). This was the root cause of
   the first suite run's LSQParent/IEW failures.
2. **LQCore's D-Cache response fault**: `LoadDCacheResp.fault` is a
   bare mcause code (int by that interface's own dataclass design —
   NOT retyped) and reaches the frag machinery via
   `pending_dcache_resp_fault`. Converted at the LQCore drain
   (`_lq_drain_one_resp`): `FaultInfo(fault_valid=(_fault != 0),
   fault_code=_fault)`; the field's init/reset values are now
   `FaultInfo()`, the entry-template frag pair likewise, and the two
   frag merge sites compare via `fault_code_of(f0_fault) != 0`
   (previously `f0_fault != 0`, exact for ints only).
3. **IEW adr0033 primary tests** drive `fu_pool.sb_setReg` /
   `lsq.sb_setReg` with `PhysRegId(flat_index=…)` directly (channel A
   object producers in test form): now bare ints 42 / 99.
4. **Scoreboard adr0033 test** (:244) fed `wb_set_req` via the
   `_mk_phys(20)` helper (its other uses feed unsetReg/setReg/
   setRegSquash, which take PhysRegId by design and are untouched):
   now `wb_set_req(20)`, comment updated.

## Channel A — Scoreboard wb_set_req (scoreboard_cl.py:724, 1 key)

Consumer drops the isinstance: `flat = phys_reg`, then the
unconditional wrap `phys_reg = PhysRegId(flat_index=flat)` for storage
(the R32 waiver rides the construction line as before). Model
producers verified int-only (FUPool sb_setReg fire sites, LSQ entry
dest_phys_reg) — no model producer edits. Test producers: the 5
adr0057 lines pass bare ints, plus items 3–4 above.

## Channel B — PRF writeReg (phys_reg_file_cl.py:301, 1 key)

The writeReg element factory drops the isinstance; the construction
is unconditional with class/index derived from the port (`_reg_class`,
`_base`) as before. WriteBack (sole model producer) verified sending
the bare int — no edit. The 25 PhysRegFile test lines now pass
`(P.FlatIndexBase_<Cls> + index)` ints (module-level
`from o3.params import O3Params as P` added to the test file; the
transform's first pass missed the import because method-local imports
of the same name already existed in the file — the resulting NameError
failures were the first PRF suite run's 12). The entangled getattr key
at phys_reg_file_cl.py:308 is a different family and is NOT touched.

## Checker judgment calls

Bare `FaultInfo()` constructions inside @update bodies trip R32 (and
R_FV08 in an @update_ff) — the landing routes them through the
construct-local `_make_fault_info()` factories that already existed in
all three LSQ files (the SRE/staging idiom): LQCore's drain `.get`
defaults ×2 and its up_clear reset assignment; SQStore's four `.get`
defaults; LSQParent's four split-dict initializers. Constructions in
construct bodies and in the class-level `_set_phys_addr` keep the
literal form (not update bodies; the factory is construct-local and
out of that method's scope). Final cl_checker verdicts are EXACTLY the
files' own baselines (types.py clean; phys_reg_file_cl.py clean;
scoreboard 2e/0w; lq_core 9e/5w; sq_store 16e/3w; lsq_parent 10e/2w;
dtlb_probe 8e/0w — summary-identical and normalized-diff empty).

## Verification

- Affected suites (own invocation per dir): Scoreboard 57, PhysRegFile
  27, IEW 113, WriteBack 101, FUPool 63, LSQParent 273, LQCore 131,
  SQStore 120, DTLBProbe 32, MMU 106 (control), TlbiController 11 —
  all at baseline.
- Full battery: all 37 dirs pass, 3,510 passed, xfails exactly the
  baseline pair (BPredUnitV2 2 + Testbench 1), zero failures.
- Sweep (/tmp/cl_sweep_adr vs /tmp/cl_sweep_mmu, message-text diff):
  keys 207 → 201 (−6), headline 283 → 273, 0 new messages. The 4
  priced keys cleared, PLUS two knock-on clears from channel C's
  uniform typing: the element types of DTLBProbe's
  `pending_dtlb_resps` and LSQParent's `pending_translate_results`
  now resolve. ScoreboardCL is newly generation-clean (clean roots
  10 → 11). The 4 remaining isinstance entries are the fenced
  families (ROB inst-dict seam ×2, ReadOperandBase ×2).
- Completeness: an AST re-scan of every test + testbench file for
  int-literal faults into dtlb_resp/translate_result/set_phys_addr
  and PhysRegId into wb_set_req/writeReg_* returns zero; the core TB
  already sends FaultInfo on dtlb_resp (verified, untouched);
  LoadDCacheResp's int fault field is that interface's own design and
  is converted at the LQCore drain (item 2), not retyped.

Backups: whss5 /tmp/pre_adr/ (all touched model + test files).
Scripts: adr_model_edit.py, adr_test_edit.py, adr_fixup.py,
adr_fixup2.py, adr_scan.py in ~/workspace/codon-demo/.

RESIDUE (named, not landed): phys_reg_file_cl.py:308 getattr
(gap-2 residue family) still blocks PhysRegFileCL standalone
generation; the ROB/ReadOperandBase isinstance entries belong to
their own families. Nothing else in the three channels remains
dual-typed.
# Schedule identification T3+T1 — LANDED + VERIFIED 2026-12-03

User ruling (chat, 2026-12-03): "Rule T3+T1 — one translator
landing, T2 posed separately." ONE translator landing,
gen_engine.py ONLY (pymtl3 submodule tools/codon_cl/gen_engine.py),
no model files, UNCOMMITTED. Baseline md5
f2a185b076ec701847100eabd33ca3c0 (backup
/tmp/gen_engine_pre_sched.py) → final md5
549b1ebd7b60d07bf9daa61b9695fe24 (local mirror
~/workspace/codon-demo/gen_engine.py synced). Priced membership
(sched_pricing.md): 11 instances / 7 root reports — T3 clears
s_stores_pending_ext ×2 (IEW, O3Core), T1 clears up_gshare ×4
(BAC, BPU, Frontend, O3Core); T2 (list children, 5 instances)
NOT in this landing. The battery was NOT run (translator-only,
M4/T1 precedent).

## T3 — *_ext net-writer recognition

`_is_clk_reset_net_writer`: the name arm now also matches the
GenDAGPass net-writer grammar via a module-level
`_NET_WRITER_NAME_RE = ^s_.*__\d+_\d+$` (sanitized writer repr +
`__<all_fanout>_<fanout>` suffix). The module-None arm and the
`Net (writer is` filename arm are VERBATIM — all three arms
must still agree, so a model block can never become a net
writer by name alone. Docstring updated to state the agreement
requirement.

## T1 — config-selected subcomponents

Extraction keeps candidate lists ONLY for attributes assigned
≥2 distinct component classes: `ModelInfo.subcomponent_candidates`
(attr → [(cls_name, Call, stmt)]), registered by a new
`_register_subcomponent` helper called from both classify paths
(`_classify_setattr`, `_classify_assign`); the `subcomponents`
dict entry stays the last-assigned class (today's fallback).
Single-class attributes are byte-identical in behaviour.
`_build_plan` fetches the elaborated sub-instance FIRST, then
selects the candidate whose class name equals
`type(sub_inst).__name__`; no instance / no match → the
last-assigned entry, as before. Plans stay class-keyed;
unselected classes are never planned and never emit.

## Judgment calls (named; all three go beyond the priced text)

1. **Typing oracle for config-absent subcomponents.** First
   smoke regressed BPU standalone 13 → 27 problems (+15 Bimodal
   field errors): BPU has TWO multi-class attributes — `cpred`
   (748 Gshare / 768 Bimodal) and `cpred_l2` (821 Gshare / 846
   Tage / 866 Bimodal) — and with `cfg_l2_enable=False` the
   elaborated instance has NO `cpred_l2` attribute at all. The
   pricing assumed the fallback plan only arises in
   extraction-only contexts; in fact it arises for config-guarded
   absence. Baseline masked it: cpred's borrowed-instance Bimodal
   plan was shared to cpred_l2. With T1, cpred correctly selects
   Gshare, leaving cpred_l2's fallback Bimodal plan instanceless
   (all fields UNKNOWN → 15 errors). Fix, in `_build_plan`'s
   new-plan branch: when `sub_inst is None` and a parent instance
   exists, build a typing oracle — a bare instance of the
   fallback class elaborated with `apply(DefaultPassGroup())`
   (a bare instance carries no construct attributes until
   elaboration; verified on BimodalV2CL) — used ONLY to type the
   plan's fields. Bindings still come from the real call site;
   the plan still mirrors source structure (the emitter indexes
   `plan.sub_plans[attr]` directly, so skipping the plan would
   KeyError on clean roots; bodies guard at runtime). Oracle
   construction failure keeps instance None (today's behaviour).
   Side effect, measured not promised by the pricing: the real
   Bimodal's field typing also cleared the standing
   `_cfg_num_entries` caller-field problem in all four
   BPU-containing trees (×4 instances).
2. **Selected-branch fold for init Ifs (`_fold_selected_if`).**
   The T1 fixture exposed that `_init_state` emission rewrites a
   construct If generically, emitting BOTH branches' raw
   constructions — referencing the unselected class, which no
   longer exists in the engine (`name 'LeafBCL' is not defined`).
   Baseline was broken for both fixture selections, differently:
   sel=0 refused at identification, sel=1 generated but
   unbuildable (same defect, mirrored class). New fold in
   `emit_init_stmts`: when every statement in both branches of an
   init If assigns a candidate attribute and exactly one branch
   assigns the selected class for every attribute it assigns,
   emit only that branch's constructions (construction +
   `_init_state` + callback wiring, via `_emit_sub_construction`)
   and drop the If. Consequence, inherent to per-selection plans:
   the selecting param is structural for a generated engine —
   `eng_configure` must not flip it (the child field's type is
   fixed at generation). Boundary: nested or wiring-mixed
   selection Ifs (BPU's `cpred_l2` block, inside
   `if cfg_l2_enable:` with wiring statements) still emit
   generically — no currently-emitting root contains one; BPU's
   `cpred` If IS the flat shape and is covered.
3. **Signal-connection skip in init emission.** The T3 fixture's
   engine crashed at `eng_create` (ZeroDivisionError in
   UInt.__floordiv__): a pass-through connection
   `s.leaf.flag //= s.flag` was emitted VERBATIM into
   `_init_state`, where Codon reads `//=` as floordiv. In
   construct, `//=` is PyMTL3's connect operator — the statement
   declares wiring, not an initializer; only the caller-port
   shape was previously skipped. Added a narrow skip beside it:
   an AugAssign with FloorDiv op whose target AND value are both
   s-rooted chains is a connection and is not emitted. The engine
   represents a net as one field per member (all exposed in
   fields.json); the harness drives the net's fields coherently —
   the value the GenDAG net block would propagate — which is
   what the T3 fixture's TB does. Adding a copy mechanism to the
   engine is out of this landing's scope; clk/reset remain fully
   structural via `eng_reset`.

## Fixtures (new: /tmp/ext3fix, /tmp/cfgfix on whss5)

- **ext3fix (T3)** mirrors lsq_parent→iew→o3_core in miniature:
  root TopCL InPort `flag` → MidCL pass-through → LeafCL counts
  high ticks. Baseline: classifier probe classifies the
  fabricated *_ext GenDAG entry False; generation rc=2,
  `cannot identify schedule function 's_flag__2_0' (module
  None)`. New: generation 0 problems, engine builds,
  DIFFERENTIAL PASS (final seen=4 over an 8-cycle drive pattern,
  compared every cycle). Negative = classifier unit probe with
  fabricated entries (stated as such, per the brief): GenDAG
  shapes (s_flag__2_0, s_clk__1_0, s_reset__0_1; synthetic
  `Net (writer is` filename, __module__ None) classify True;
  model-block shapes stay False under BOTH engines — a real
  function named s_flag__1_0 / s_clk__1_0 in a real file, a
  grammar-named function with module None but a real filename,
  and a module-cleared copy. The widened name arm alone never
  suffices.
- **cfgfix (T1)**: SelTopCL selects LeafACL (+1/cycle) or
  LeafBCL (+10/cycle) by cfg_sel. New engine: BOTH selections
  generate 0 problems, engines build, differentials PASS
  (probe 1,2,3,4 vs 10,20,30,40), and the dead-plan grep
  assertions hold — LeafBCL absent from the sel=0 engine,
  LeafACL absent from the sel=1 engine. Baseline: sel=0 rc=2
  (`up_a` unidentified); sel=1 rc=0 but the build fails on the
  unplanned LeafACL (judgment call 2). (The fixture runners'
  differential lines in the baseline logs are stale-.so reuse;
  the baseline evidence is the generation/build lines.)

## Smoke + sweep

Standalone smokes: BPU 13 → 11 problems (0 cannot-identify),
IEW 194 → 193 (cannot-identify 1 → 0). Full sweep
(/tmp/run_sweep_sched.py, ROOT=/tmp/cl_sweep_sched) vs
/tmp/cl_sweep_adr: headline 273 → 266, keys 201 → 197,
ERROR 195 → 188, OUT_OF_DIALECT 71 and NOT_IMPLEMENTED 7
unchanged; the one generator crash is MMUCL's standing
dc_leaves KeyError 'tuple' in both sweeps (its message re-keys
only because gen_engine line numbers shifted — same root, same
crash, the user-deferred build-layer defect). Message-text diff
(report lines, line-numbers normalized): CLEARED exactly
up_gshare ×4, _cfg_num_entries ×4 (judgment call 1's side
effect), s_stores_pending_ext__1_0 ×1, s_stores_pending_ext__2_0
×1; NEW: none; count changes: none. Per root: BPU 13→11,
BAC 5→3, Frontend 20→18, O3Core 225→222, IEW 194→193.
Generation-clean roots unchanged at 11; of their engines, 9 are
byte-identical across the sweeps and 2 differ only in schedule
transcription order (FTQ, RAS — next section).

## Demo + FTQ

Demo (PulseAccumCL): engine and fields BYTE-IDENTICAL vs
baseline gen_engine; differential PASS (79, 5). FTQ
(cfg_ftq_entries=8, cfg_max_threads=1): the engine differs from
baseline ONLY in schedule transcription order, itemized:
block-id assignment swaps (StorageManager 0 ↔ FTQ up_ftq 1);
the ff phase orders the two independent commit blocks
(up_ftq, SM up_storage_manager) in the opposite order;
SCHED_UPDATE [2, 2, 3, 4] → [3, 4, 2, 2] — only the no-op
(net/clk) dispatches move, the real update blocks keep their
relative order; blk_FTQCL_up_ftq's emission position follows
the id order. fields.json differs only inside its schedules
section. Root cause: gen_engine transcribes `dut._sched`
unchanged in both versions, and PyMTL3's elaborated order for
dependency-independent entries varies with driver allocation
history — proven with PyMTL3-only processes (no translator
involved) producing BOTH RAS update orders ([RAS, SM] and
[SM, RAS]) under different invocation patterns; each engine is
self-consistent across runs. RASCL's clean-root engine differs
the same way (its two up_process blocks swap transcription
order; all block bodies byte-identical — the sorted-line diff
is exactly the SCHED_UPDATE line). FTQ DIFFERENTIAL PASS on
the new engine, so the reordered transcription is behaviourally
inert for the tested stimulus; the same order variance exists
in the Python model's own elaboration.

## Regression fixtures

c4, c5, c6, c7, m3, m4, ifa2, t1 — all PASS including every
negative (c4 bad refused with 3 problems; c5/c6/c7/m3/ifa2 bad
fixtures refused rc=2 with exactly their standing problems;
t1's state-field negative refused rc=2).

## Part 2 audit — the name-only fallback (instrumentation only)

Method: a one-off patched copy (/tmp/gen_engine_audit.py) of
the landed gen_engine that logs, per root, every identification
that succeeds ONLY via the pass-2 name-only fallback
(gen_engine.py:6037), run over the full 56-class sweep set
(/tmp/run_audit.py; logs in /tmp/audit_logs). No behaviour
change — the same key is chosen in the same order; nothing
about the fallback changed in this landing.

Result: **55 fallback identifications across 13 roots**; 43
roots use it not at all.

LEGITIMATE — 25, all standalone roots, all the same shape: the
entry's function is defined in a base class's module and binds
to the ROOT plan itself (the instance's own plan, which carries
the inherited blocks). Pass 1 fails them only on its module
arm (plan module = subclass module ≠ base module); the
fallback lands on the right plan, right body, right instance.
- BranchIQCL, FloatIQCL, VectorIQCL (5 each: up_commit,
  up_process, up_fu_complete, up_fu_nack, up_fu_early_complete;
  fn module o3.int_iq_cl).
- ReadOperandBranch/Float/Int/Mem/VectorCL (2 each: up_commit,
  up_process; fn module o3.read_operand_base_cl).
Control case: MemIQCL defines its own up_process/up_commit in
its own module → pass 1 → no fallback, no log.

MISBINDINGS — 30: the entry binds to an UNRELATED component's
plan; in an emitted engine the wrong body would run on the
wrong instance and the entry's own block would never run.
- BTB banks ×8 (fn module o3.btb_bank_v2_cl; the banks have no
  plans — T2's territory): bank up_commit → BACV2's up_commit
  (BAC, Frontend, O3Core trees) or BPredUnitV2CL's (BPU tree);
  bank up_process → BPredUnitV2CL's up_process (all four trees).
  (The pricing reported StorageManager's up_process as the
  winner; measured, the first plan in iteration order carrying
  the name is BPU's — the misbinding class is as priced, the
  winning plan differs.)
- ReadOperand-base entries in composed trees ×20 (IEW 10,
  O3Core 10): the five RO children's up_commit entries →
  StoreSetCL (IEW) / BACV2 (O3Core); their up_process entries →
  LSQParentCL (IEW) / BPredUnitV2CL (O3Core).
- PhysRegFile up_commit ×2 (IEW ff[4], O3Core ff[4]; fn module
  o3.phys_reg_file_cl) → StoreSetCL / BACV2.

Assessment: the fallback is load-bearing and correct exactly
when the bound plan is the entry's own component plan (the
inherited-block case). It misbinds whenever the entry's own
plan is absent (banks) or loses the first-match name race
inside a composed tree. The instrumentation records the
binding outcome, not why pass 1 missed; the two mechanisms
consistent with the evidence are pass 1's module arm rejecting
inherited blocks (proven standalone) and absent plans (proven
for the banks). A future ruling could make pass 1
inheritance-aware (a block present in a plan's blocks matches
regardless of which hierarchy module defined it — that alone
retires the RO composed-tree misbindings and promotes the 25
legitimate cases to pass 1) and refuse or warn when the
fallback would bind across unrelated components. NOT changed
here, per the brief.

## Residue / boundaries

- T2 (component-list children: Fetch per-thread machines, BTB
  banks) remains posed as its own program; the banks' visible
  identification problems and their 8 fallback misbindings both
  belong to it.
- Nested/wiring-mixed selection Ifs in _init_state (BPU
  cpred_l2's block) — judgment call 2's boundary.
- MMUCL's dc_leaves 'tuple' generator crash is the
  user-deferred build-layer defect, untouched.
- Battery not run (translator-only landing); nothing committed.

# Schedule fallback fix F3 + rider P — LANDED + VERIFIED 2026-12-03

User ruling (chat, 2026-12-03): "Rule F3 + rider P — one
translator landing." ONE translator landing, gen_engine.py ONLY
(pymtl3 submodule tools/codon_cl/gen_engine.py), no model files,
UNCOMMITTED. Baseline md5 549b1ebd7b60d07bf9daa61b9695fe24
(backup /tmp/gen_engine_pre_fb.py) → final md5
2a4f55e0c9d2eeda6b141bf7f41e6725 (local mirror
~/workspace/codon-demo/gen_engine.py synced). Priced in
fallback_pricing.md: the T3+T1 audit's 55 name-only-fallback
identifications decompose into three causes — the module arm
(45), PRF's missing plan (×2, rider P), the banks' missing
plans (×8, T2's territory). The battery was NOT run
(translator-only, standing precedent).

## F3 — ownership pass 0, restricted fallback, warning residue

`build_schedules` now attributes every schedule entry to its
owning component BEFORE the existing passes
(`_tr_sched_owners` + `_tr_sched_fn_owner`, both new):

- **The ownership walk** records, for every component instance
  in the elaborated tree, its attribute path and every callable
  attribute by identity (PyMTL3 assigns a construct-nested
  block onto its instance, `s.up_commit = up_commit`). The walk
  recurses into lists/tuples/dicts of components — list-held
  children are components too; they simply have no plan.
  Cycles are cut by a visited set (backref-held components are
  recorded at their first path).
- **Attribution** of a schedule function: by attribute
  identity, else by `__self__` (bound methods — class-level
  @update models, e.g. the demo), else by the captured
  construct parameter `s` (a block closure's owner is the s it
  closes over).
- **Owner → plan** resolution: by the plan's own instance,
  then by attribute path through the plan tree, then by class
  (a config-absent child's plan is typed from a T1 oracle
  instance, so instance identity alone cannot always find it).
- **Pass 0:** an entry whose owner's plan carries the block
  binds to `(owner_plan.key, nm)` directly. Inherited blocks
  are included — extraction merges base-construct statements
  into the subclass plan — whatever module the block's text
  lives in. Pass 1's module arm can never agree for an
  inherited block (base module vs subclass module); that is
  what pushed all 45 onto the fallback.
- **Restricted fallback:** the name-only pass survives only
  under the inheritance rule — the winning plan's class must
  be the owner's class or one of its base classes
  (`plan.info.cls in type(owner).__mro__`). Pass 1 and the
  kernel arm are unchanged.
- **Residue (F3):** an entry whose owner is a real component
  but no plan can carry its block gets an E′-class WARNING
  (Diags.add_warning — never refuses) naming the entry, the
  owner class, and its path, and drops to `__flip__`. A
  foreign body running in the slot — the old fallback's
  outcome — is strictly worse than the block not running.

## Rider P — construct-local ImportFrom resolution

`ModelInfo._collect_construct_imports` (new) walks the merged
construct body and resolves every name bound by an import
statement inside construct, against the class's own package
for relative imports; failed resolutions are skipped (the name
stays unresolvable, as before). `_callable_class` consults the
table after the module dict and the bases' modules (and the
bases' own tables). IEW's `from .phys_reg_file_cl import
PhysRegFileCL` (iew_cl.py:478, the tree's only in-construct
child import) now classifies `s.phys_reg_file` as a
subcomponent: PRF gets its plan in IEW/O3Core trees and its
entries bind by ownership. No model-side import hoist — the
translator absorbs its own blind spot.

## Fixture (new: /tmp/sibfix on whss5, package sibfx)

BaseCL in its own module defines a construct-nested up_commit
whose increment is a construct parameter; SibACL/SibBCL
inherit it via super().construct; ForeignCL (own up_commit,
+100) is constructed FIRST in SibTopCL so its plan wins the
old pass-2 race. Baseline evidence, all four arms:

- **SibTopCL: generation CLEAN under the old engine (rc=0) but
  the differential FAILS exactly as a misbinding must** —
  foreign advances +300/tick (its block runs for all three
  entries), the siblings never advance (python a=3,b=7 per
  tick; engine a=0,b=0). Under F3: clean, DIFFERENTIAL PASS —
  each sibling advances by its own step on its own instance.
- **SibACL standalone** (the legitimate case): PASS under both
  engines; under F3 it binds by pass 0 instead of fallback
  luck.
- **ImportTopCL (rider P arm):** baseline rc=2, 2 ERRORs (the
  child invisible, no subcomponent). Under F3+P: rc=0,
  0 problems, engine builds, DIFFERENTIAL PASS.
- **ListTopCL (warning arm):** baseline rc=2, 2
  cannot-identify ERRORs, 0 warnings. Under F3: 0 problems,
  2 WARNINGs naming ListChildCL at .kids[0]/.kids[1], entries
  dropped to __flip__.

## Audit rerun — the decisive check

Method: a one-off instrumented copy of the NEW gen_engine
(/tmp/gen_engine_audit2.py, built by /tmp/make_audit2.py) logs
every schedule entry's outcome (pass0 / pass1 / pass2r /
kernel / warn / error) with its bound key and owner, over the
full 56-class sweep set (/tmp/run_audit2.py; logs in
/tmp/audit2_logs; analysis /tmp/analyze_audit2.py). Matching
against the original audit is by (root, name, fn module)
multiset — schedule indices permute between runs (the known
PyMTL3 elaboration-order variance), so entry identity is
(name, module, owner), not the phase index.

Result: **all 55 original fallback identifications are in
their designed outcome class, 0 problems** — 25 legitimate
bind to the same own plan (now by pass 0), 20 composed RO
entries rebind to their own RO plans by ownership, PRF ×2
bind to PhysRegFileCL by pass 0, banks ×8 are warnings.
**Restricted-fallback (pass2r) binds in the entire rerun: 0**
— pass 0 + pass 1 covered everything attributable. Pass 0
binds total 498, with **0 violations of the ownership
invariant** (every pass-0 key's class is its owner's class,
modulo the entry-type key suffix). Identification ERRORs in
the rerun: 0.

Warnings in the rerun: 13 — banks ×10 (8 composed + BTBv2
standalone ×2) and **up_per_thread_fetch ×3, a finding beyond
the priced set**: Fetch's per-thread children (owners at
._cfg_per_thread[0], the dynamic-name family) were NOT in the
audit's 55 because under the old engine their entries never
bound at all — they were cannot-identify ERRORs in FetchCL,
FrontendV2, and O3CoreCL (verified in the baseline sweep
reports). Under F3 they convert ERROR → warning + __flip__,
the same designed outcome as the banks (the block did not run
under the ERROR either — the entry was skipped). Per-thread
children are T2 territory, named in sched_record.md's residue.

## Clean-engine identity (multiset method)

The 11 generation-clean roots were generated with baseline
and new gen_engine (/tmp/run_multiset.py) and compared by
per-phase (plan.key, name) MULTISET from fields.json:
**all 11 IDENTICAL, 0 diffs** — including FTQ and RAS, whose
byte-level order variance the multiset separates from binding
changes. No clean root's engine changed what runs. Demo
(PulseAccumCL): engine BYTE-IDENTICAL, differential PASS.
FTQ: differential PASS; the engine differs byte-wise only in
block-function emission order (sorted-line diff empty; the
SCHED arrays are byte-identical this run; multiset equal).

## Regression fixtures

c4, c5, c6, c7, m3, m4, ifa2, t1, ext3fix, cfgfix — all PASS
including every negative fixture (12 DIFFERENTIAL PASS lines,
no FAIL). sibfix as above.

## Sweep (/tmp/cl_sweep_fb vs /tmp/cl_sweep_sched)

Categorize: headline 266 → 265, unique keys 197 → 193,
ERROR 188 → 185. Clean roots 11 → **12 (BTBv2CL is newly
generation-clean**: its only 2 problems were the bank
identifications, now warnings). Per-root problem counts:
BTBv2CL 2 → 0, FetchCL 6 → 5, FrontendV2 18 → 17 (the
cannot-identify instances cleared), BACV2 3 → 3 and
BPredUnitV2CL 11 → 11 (their bank entries were silent binds,
now warnings), warnings overall 2 → 15 (+10 banks, +3
per-thread). The one generator crash is MMUCL's standing
dc_leaves KeyError 'tuple' in both sweeps (user-deferred
build-layer defect).

**Rider P blast radius, measured exactly as priced:** IEWCL
193 → 241 and O3CoreCL 222 → 269 problem instances. Proven
(not asserted): the multiset of NEW problem messages in each
parent report is EXACTLY PhysRegFileCL's 48 pre-existing
standalone problems (multiset-equal, verified
programmatically) — PRF is now a real subcomponent plan in
those trees, and the standard sweep accounting repeats a
subcomponent's problems in every parent's report. PRF's own
standalone report is unchanged (48 problems in both sweeps).
Zero genuinely new problem kinds; no new unique keys from the
PRF surface (its problems were already keys).

## Residue / boundaries

- T2 (component-list emission) retires the warning residue
  automatically when it lands: bank and per-thread entries
  will have owners WITH plans and bind by pass 0. This
  landing's restricted fallback is the "pass-2 constraint"
  sub-item sched_pricing.md priced inside T2 — T2's price
  drops by exactly it.
- The restricted fallback never fired in the rerun (0 pass2r
  binds); it remains as the guard for entries pass 0 cannot
  attribute (e.g. a block closure whose owner walk is defeated
  by an exotic holding shape), where it can now only bind
  within the owner's class hierarchy.
- Same-class sibling instances still share one class-keyed
  plan (the standing plan-sharing limitation): their entries
  bind to the shared plan by ownership, and run_blk dispatches
  on the plan's path — unchanged from today's pass 1, and no
  audited case has that shape.
- Battery not run (translator-only landing); nothing
  committed.

# T2-a component-list emission (BTB shape) — LANDED + VERIFIED 2026-12-03

User ruling (chat, 2026-12-03): T2 as one program in two
sequential landings, T2-a then T2-b. This is T2-a ONLY (T2-b:
Fetch's loop + f-string setattr + append shape, the element-alias
substitution, the iteration form — a separate later landing, not
built). Translator side only: gen_engine.py 2a4f55e0… →
e8e00116… (~810 diff lines; backup /tmp/gen_engine_pre_t2a.py).
No model files changed. Full record: t2a_record.md.

## Mechanism

A named s.<attr> whose elaborated value is a list of Components
with a visible per-element construction call — a construct-local
factory returning a list comprehension/literal (the _make_banks
shape), a direct comprehension, or a direct literal list — is a
COMPONENT LIST: element class from the call node (no annotation
requirement), count from the elaborated instance cross-checked
against the folded range bound (disagreement → not classified),
per-element bindings = the call node's kwargs with the loop
variable folded. One shared plan per (parent, class) from
element 0, behind the MANDATORY verification gate: every element
instance's field types must match the representative plan, else
the list is not classified (a failed gate rolls back plans
created during the resolution). Emission is per-element fields
(banks_0, …) as ordinary sub-plans — plan_paths / run_blk /
eng_reset / collect_leaves flow unchanged, and NO schedule code
was touched: F3's pass 0 attributes the element entries by
ownership once the plans exist. Body forms: literal index →
element attribute; variable index → per-(list, method)
_lst_ dispatcher on the owner plan (the _cal_ precedent,
grandchild chains via M3 PASS included); gentime range loops →
unrolling. A list used as data, or an element used as a value, is
OUT_OF_DIALECT; find_bank (returns an element) stays unemitted —
named follow-on, no translated-body caller.

Judgment call the fixture forced (the no-fold rule): a parameter
whose per-element binding differs from the plan's own binding is
read from the child's _init_state ARGUMENT, never folded from the
representative's literal — per-element _init_state args at the
sites are necessary but not sufficient when the shared body
folded another instance's value. Boundary: such a parameter must
not feed a generation-time fold in the child's bodies (in-tree
cfg_bank_id / cfg_tid are pure stored values). Rider:
literal_node strips Enum members to their underlying values (7
BTB_V2_TYPE_* sites; without it the BTB engine cannot build).

## Fixture (new: /tmp/t2afix, package t2afx)

Factory-built list of 3 leaves whose trajectories are
cfg_step + cfg_id — element 0's bindings written for all elements
FAIL the differential outright. Literal-index, variable-index
dispatch and gentime-loop broadcast exercised; DIFFERENTIAL PASS.
The fixture caught the fold defect above on its first run
(elements 1–2 ran with cfg_id=0). Negatives: opaque factory (not
classified, report byte-identical to baseline); divergent element
field types (verification gate refuses, baseline outcome);
data-use arm (exactly the 2 designed OUT_OF_DIALECT problems).

## Verification

- BTBv2 shipped outcome exactly as priced: 1 problem (the bank's
  pre-existing _pending_read) + 0 warnings; clean roots 12 → 11
  (BTBv2's fiction-correction). Gate-relaxed copy (never shipped)
  emits a structurally real engine — BTBBankV2CL defined, banks_0
  field, dispatchers, unrolled broadcast/sums — and at
  cfg_num_banks=2, banks_1 with cfg_bank_id=1 and the body
  reading the argument. The relaxed engine's build is blocked
  only by itemized pre-existing bank-internal typing debt
  (_pending_read payload typing; _make_lru_row helper signature;
  _state_lru factory/field mismatch) — the deferred build-layer
  family; the mechanism's build + differential proof is the
  fixture's. BTBv2's multiset changes only by __flip__ → the two
  bank block binds.
- Audit rerun: pass0 498 → 508 (+10 bank binds), restricted
  fallback 0, ownership violations 0, errors 0, warnings 3 =
  exactly the per-thread entries (T2-b territory, untouched).
- Sweep /tmp/cl_sweep_t2a vs /tmp/cl_sweep_fb: headline
  265 → 263, keys 193 → 192, instances 927 → 931 (+5 bank
  _pending_read as priced; −1 BPU _btb_window export-ABI key —
  the bank call's return type is now determined through the
  dispatcher), warnings 15 → 5. 0 unexplained new problems (the
  3 new categorize keys are collision re-surfacings at the same
  file:lines, verified at report level). MMU dc_leaves crash
  unchanged.
- The other 11 clean roots' schedule multisets identical; demo
  engine byte-identical, differential PASS (79, 5); FTQ
  differential PASS on a rebuilt engine.
- Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix, cfgfix,
  sibfix all PASS incl. negatives — m3fix after the generalized
  no-fold fix (its literal banks list now classifies; the shared
  LeafCL plan had folded leaf_a's cfg_base), sibfix's ListTopCL
  warnings retiring by the same design. Battery not run
  (translator-only landing); nothing committed.

# T2-b component-list emission (Fetch shape) — LANDED + VERIFIED 2026-12-03

Second landing of the T2 program (ruling above: T2-a then T2-b).
Translator side only: gen_engine.py e8e00116… → f40c672d…
(~590 diff lines; backup /tmp/gen_engine_pre_t2b.py). No model
files changed. Full record: t2b_record.md.

## Mechanism

- Loop extraction: a construct loop of exactly the Fetch shape —
  s.<L> = []; for <v> in range(<bound>): <local> = <Cls>(...);
  optional setattr(s, f"<pre>{<v>}<suf>", <local>);
  s.<L>.append(<local>) — with no other statements in the body,
  records the SAME component-list declaration as T2-a's factory
  shape, plus the loop statement and the setattr's (prefix,
  suffix) as the list's dynamic-name pattern. Resolution is
  T2-a's unchanged (instance count cross-checked against the
  folded bound, per-element bindings with the loop variable
  folded, verification gate, no-fold rule — cfg_tid lands in
  no_fold_params). Init emission skips the classified loop;
  per-element construction is emitted at the s.<L> = [] site by
  the existing component-list branch. No schedule code touched.
  The fenced neighbour stays fenced: Fetch's interface /
  gathering / wiring loops match no part of the shape, and the
  _cfg_pt_* dynamic-name interface family is untouched.
- Element alias (_clist_alias_analysis, one analysis shared by
  the Scanner's exemption and the Emitter's rewrite): a local
  bound to an element reference and used only as an attribute
  base is substituted by the element reference (assignment
  dropped). Strict qualification — not a parameter, every store
  is an alias assignment, no nested-scope occurrence, every load
  attribute-consumed, and a statement-list flow simulation finds
  every load governed by an assignment whose index free names
  are not rebound in between (poisoning). Fetch's multi-site
  pattern (same local aliased in several loops of one body; the
  index stored earlier in the same loop body) qualifies; failure
  keeps the ordinary element-as-value refusal.
- Iteration: for <x> in s.<F> qualifies when x occurs nowhere
  outside the loop, is never stored inside it, and every load is
  attribute-consumed; unrolled per element to literal references.
- Dynamic names: bodies reach elements through the list (census);
  a getattr(s, f"<pre>{<idx>}<suf>") matching a classified list's
  recorded pattern, consumed by an attribute, is marked resolved
  by the Scanner and rewritten by the Rewriter to s.<F>[<idx>] —
  an alias of the element, not a dynamic-name mechanism; no other
  dynamic name matches.

## Fixture (new: /tmp/t2bfix, package t2bfx)

LoopTopCL: 3 ElemCL children by the Fetch loop shape, trajectory
cfg_step + cfg_tid (the no-fold discriminator). Bodies exercise
the local-index alias, the parameter-index alias in a helper, a
direct variable-index call, a dynamic-name call, and direct
iteration. Generation clean, engine builds, differential PASS;
baseline refuses it (2 problems + 3 warnings). Negatives —
BadNameTopCL (setattr name not the plain fold of the loop
variable) and BadBoundTopCL (loop over a pre-built list) — are
not classified; their reports are byte-identical under baseline
and new engines.

## Verification

- Audit rerun: the only outcome changes vs the T2-a rerun are
  the 3 up_per_thread_fetch entries, warn → pass 0. Totals:
  pass0 508 → 511, warnings 0, restricted-fallback binds 0,
  errors 0, ownership violations 0. Schedule identification has
  no warnings left; the sweep's remaining 2 warnings are the
  unrelated StorageManager pair.
- Sweep /tmp/cl_sweep_t2b vs /tmp/cl_sweep_t2a: instances
  931 → 961, keys 192 → 191, warnings 5 → 2, clean roots
  11 → 11. Deltas only in FetchCL / FrontendV2 / O3CoreCL
  (+10 each): the message-text multiset diff is exactly PTF's
  10 standalone problem texts ×3 — pre-existing problems
  repeated in parent reports (rider-P pattern), proven; zero
  texts removed or otherwise added. Keys −1 is the retired
  O3Core warning's key; 0 gained. Fetch stays refused (its
  _cfg_pt_* ×4 + _read_misa_c byte-identical). MMU dc_leaves
  crash unchanged.
- The 11 clean roots' schedule multisets identical; demo engine
  byte-identical, differential PASS (79, 5); FTQ differential
  PASS. Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix,
  cfgfix, sibfix, t2afix all PASS incl. negatives — t2afix
  unmodified. Battery not run (translator-only landing);
  nothing committed.
- Size note: ~590 diff lines vs the priced +120–200 — the
  alias flow simulation is the overage (Fetch's multi-site
  aliases and in-loop index stores need governing-assignment +
  staleness tracking, and the Scanner must run the identical
  analysis); the extraction/iteration/dynamic-name/init pieces
  are ~150 lines, inside the estimate.
- The T2 program is complete: every censused list-held
  component has element plans and the schedule-warning class
  is empty. find_bank stays unemitted; the _cfg_pt_*
  dynamic-name interface family remains its own fenced item.


# S3 sibling plan-sharing guard — LANDED + VERIFIED 2026-12-03

User ruling (chat, 2026-12-03): "Rule S1+D+G as the program —
S3 as its first stage." This is S3 ONLY (the guard); S1+D+G
remain the follow-on program. TRANSLATOR SIDE ONLY:
`gen_engine.py` in the pymtl3 submodule working tree (baseline
md5 `f40c672d…`, backup `/tmp/gen_engine_pre_s3.py`; landed
md5 `b1353542…`, +172 diff lines, additions only). NO model
files changed. UNCOMMITTED. Full record: s3_record.md.

## Mechanism

- At the plan-key hit in `_build_plan`'s subcomponent loop,
  the site's computed bindings (about to be discarded for the
  shared plan's) are compared against the plan's BY VALUE via
  `_warn_sibling_bindings`; any difference → one E′-class
  warning naming the class, the plan-owning instance's path,
  the site's path, and each differing parameter with both
  values. Warnings never refuse; generation is unchanged.
- Value evaluation: literals/runtime payloads directly; an
  expr binding is evaluated in its scope plan's construct
  scope — ancestor parameter values computed recursively by
  path to the root's runtime values, over the module namespace
  (`_binding_value` / `_param_value`); indeterminable steps
  make a parameter uncomparable, never differing. Gentime
  compares by payload; cross-classified parameters (value at
  one site, gentime factory at the other) report as a
  difference by classification. Expression-text differences
  with equal values stay silent (BTB cfg_ways / cfg_num_banks
  at BPU defaults). Only sites whose instance exists in the
  tree can warn (BPU l2 silent at default config, warns under
  L2). Component-list elements never reach the hook (T2 owns
  them); identical-value siblings (IEW IQs, Scoreboard ×11)
  stay silent.
- Size: +172 lines vs the priced ~40–70 — the overage is the
  recursive scope evaluator (~90 lines with comments), the
  comparison machinery S1 reuses as priced.

## Verification

- Fixture pairfix: exactly one warning (cfg_step, plan 3 vs
  site 7); engine byte-identical to baseline; differential
  still FAILS as at baseline (a +6/tick, b +0) — S3 is a
  guard, not a fix, stated plainly in the record. New
  negative arm (identical bindings): no warning.
- Census (BPU at default / L2-gshare / L2-bimodal): every
  audit-census pair warns exactly once per root where both
  instances exist, with the audit's differing parameters —
  BTB cfg_num_sets 16 vs 256 only; Gshare's five plus a sixth
  the audit missed (cfg_shared_chkpt False vs True); Bimodal's
  four; SM hist_buf caps (8, 1) vs (1, 2).
- FINDING: RAS/IPred ckpt_sram warn on cfg_entry_factory —
  a Name-passed factory classifies as an expr binding and
  does NOT split the plan key (the audit's §5 key-split claim
  holds only for Lambda site kwargs; its own probe B registry
  showed one SM plan). The factories differ in value, so the
  guard fires as designed: +2 warnings per BPU-containing
  root beyond the priced count.
- FINDING: FTQ gains NO warning — its tree holds exactly one
  SM, on its own suffixed key; no key hit exists. The
  tasking's contrary expectation is corrected in the record;
  FTQ's report is 0 problems / 0 warnings and its
  differential PASSes.
- Sweep (/tmp/cl_sweep_s3 vs /tmp/cl_sweep_t2b): per-report
  problems 961 → 961, problem-text multiset diff EMPTY,
  full-text report diff identical except IQCL's entry-order
  noise (baseline re-run produces a third ordering — proven
  run-to-run variance). Warnings 2 → 14: exactly +3 in each of
  BACV2 / BPredUnitV2CL / FrontendV2 / O3CoreCL, nowhere
  else. Clean roots 11 → 11. MMU dc_leaves crash unchanged.
- Clean-engine identity: 7 of 11 byte-identical; CacheCtrl /
  FTQ / ITLB / RAS differ only by intra-phase schedule-entry
  permutation (block-name multisets and field order
  identical). Control-proven NOT an S3 action: baseline + one
  dead never-called method reproduces RAS's exact permutation;
  baseline + a comment does not; the S3 hook executes zero
  times in RAS's tree. The transcription order follows the
  translator's compiled footprint — the standing FTQ/RAS
  order-variance class. Demo engine byte-identical,
  differential PASS (79, 5); FTQ differential PASS.
- Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix,
  cfgfix, sibfix, t2afix, t2bfix: all PASS incl. negatives.
  Battery not run (translator-only landing); nothing
  committed.

# S1+D sibling plan-sharing fix — LANDED + VERIFIED 2026-12-03

User ruling (chat, 2026-12-03): "Rule S1+D — one translator
landing, ckpt_sram as named residue." This is S1 (no-fold
generalization) + D (per-instance dispatch); G remains the
program's following stage. TRANSLATOR SIDE ONLY:
`gen_engine.py` in the pymtl3 submodule working tree (baseline
md5 `b1353542…`, backup `/tmp/gen_engine_pre_s1d.py`; landed
md5 `3aca8a5c…`, +231/−36 diff lines). NO model files
changed. UNCOMMITTED. Full record: s1d_record.md.

## Mechanism

- S1: at the plan-key hit, every site's bindings are recorded
  on the parent plan (`site_bindings`, unconditionally —
  stage G consumes the store). A pair is ACTED ON iff every
  differing parameter is value-classified at both sites (a
  gentime/cross-classified difference blocks — cfg_entry_
  factory above all: called, not read, key-shaping, unruled
  stage F), the site is a top-level construct assignment
  (guarded sites are G's), and the T2-a field-type gate
  passes for the site instance. Acted on: differing params
  join the shared plan's `no_fold_params`, the site is marked
  live, both init arms deliver its recorded bindings, and
  the S3 warning retires. Not acted on: warning and today's
  emission stand. S3's comparison is reused verbatim
  (`_sibling_diffs`); the warning text is unchanged.
- D: pass 0's dispatch key keeps the owner pass 0 already
  attributed — (plan.key, block, owner engine path), the
  path derived by a segment-wise plan-tree walk
  (`.btb.banks[0]` → `.btb.banks_0`); untranslatable →
  legacy ownerless key. First-encounter id assignment
  preserved; block functions deduplicated by (plan, block);
  fields.json `block_ids` names extend with `@<path>` (no
  in-repo parser consumes them — grep-verified).
  gen_extract untouched, flagged as that program's
  follow-on.
- UNPRICED FACE the fixture forced: `plan_paths` rendered
  the shared plan's canonical path at every occurrence, so
  eng_reset pulsed the FIRST sibling's reset for all and
  never the others' (pre-existing in the baseline engine,
  invisible while b never ticked). Fixed by accumulating
  the traversal path — measured byte-neutral on all 11
  clean roots (no duplicated pulse exists in any baseline
  clean eng_reset). Recorded as a judgment call in
  s1d_record.md.

## Verification

- pairfix: PairTopCL generation clean, ZERO warnings,
  DIFFERENTIAL PASS (a +3/tick, b +7/tick; SCHED_FF [0,1],
  per-owner run_blk arms, per-instance reset pulses).
  New arms: PairWideTopCL (field-type gate refuses —
  warning persists, outcome bit-identical to baseline) and
  PairFacTopCL (factory — warning persists verbatim naming
  only cfg_entry_factory; engine delta is exactly D's arm
  + the reset pulse). PairSameCL still silent.
- SM split (probe): BPU/BAC — the plain SM plan's two
  blocks go 1 shared id → 4 owner ids each (chkpt,
  ras.ckpt_sram, hist_buf, ipred.ckpt_sram). Warnings:
  default BPU 3 → 2 (hist_buf retired); L2 gshare/bimodal
  geometries keep BTB/Gshare/Bimodal warnings (guarded —
  G's), ckpt_sram persists everywhere.
- Clean engines: 8/11 BYTE-IDENTICAL; CacheCtrl/FTQ/RAS
  differ only by intra-phase schedule permutation
  (canonical skeleton + per-phase (name, path) multisets
  identical) — the footprint class, re-proven by the
  dead-method control (baseline + one dead method
  reproduces the S1+D CacheCtrl engine byte-for-byte, and
  permutes RAS/FTQ against the original baseline the same
  way). Demo engine byte-identical + differential PASS;
  FTQ differential PASS on the permuted engine.
- Scoreboard/RAS rebuilt-engine differential NOT runnable:
  neither engine compiles at BASELINE either (duplicate
  data attribute — deferred build-layer family; identical
  error, identical line, on the baseline engines). Named
  as owed to the build-layer program in the record; the
  multi-instance differential is discharged by pairfix +
  sibfix.
- Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix,
  cfgfix, sibfix, t2afix, t2bfix: all PASS incl. negatives,
  unmodified.
- Sweep (/tmp/cl_sweep_s1d vs /tmp/cl_sweep_s3): problems
  961 → 961, problem-text multiset diff EMPTY; headline
  263 → 263, keys 192 → 192 identical sets; warnings
  14 → 10 (exactly the 4 hist_buf retirements); clean
  roots 11 → 11; MMU dc_leaves crash unchanged. Battery
  not run (translator-only); nothing committed.

# G sibling plan-sharing, guarded sites — LANDED + VERIFIED 2026-12-03 (program CLOSED)

User ruled the sibling plan-sharing program S3 → S1+D → G
(2026-12-03); S3 and S1+D landed and verified; the user
said "go" for G. Translator side only (gen_engine.py
3aca8a5c… → 8b88434c…, +371/−4 lines; backup
/tmp/gen_engine_pre_g.py). NO model files. UNCOMMITTED.
Record: g_record.md.

## Mechanism

- The guarded act (Translator._sibling_act_guarded, at
  the same key hit, after _sibling_act): S1's test (ii)
  is replaced by reachability — the site's Assign must be
  reachable from top-level construct statements by
  descending through ast.If bodies/orelse ONLY
  (_guard_chain; the emitter replays exactly that chain).
  Tests (i)/(iii) are S1's unchanged (site instance
  present; all differing params value-classified — a
  factory difference still blocks; field-type gate). On
  act: textually differing params join no_fold_params,
  the site is marked sibling_live + guarded_live, the
  S3 warning retires.
- Correction on the record: the S1+D pricing provided
  guarded sites' params already sat in no_fold_params
  under S1 — they did not (_sibling_act returns at test
  (ii) before its registration loop; baseline probe:
  BTBv2CL/GshareV2CL no_fold_params EMPTY under L2). G
  performs the registration itself as part of acting.
- The gate correction (_g_types_match): the unmodified
  T2-a gate compares raw elaborated types, and BTBv2CL's
  banks reads UNKNOWN on the plan side (component-list
  resolution deletes the field from field_types) vs
  ('list', ('component', 'BTBBankV2CL')) at the l2 site —
  it would refuse every pair whose child holds a
  component list. The corrected gate compares
  component-list fields by element count; every other
  field exactly as _elem_types_match (unmodified).
- Guard-off delivery (Plan.guarded_off): a key-hit site
  whose instance is absent (guard off at elaboration) has
  no pair and no warning — but its verbatim replay does
  not compile in ANY tree (baseline: the fixture's
  flag-off engine fails to build), so the site is
  registered for emission delivery from recorded
  bindings under the replayed guard. No no-fold
  registration (instance absent, unscheduled,
  unreachable in-contract). In-tree: BPU's l2 under
  default configs, in refusing roots.
- The emission surgery (Emitter; Plan.site_stmts records
  every site's Assign at build time): _g_surgeried
  locates a deliverable guarded site by node identity
  through Ifs only, deep-copies the enclosing statement,
  and _g_walk rewrites the copy — a site Assign becomes
  _g_site_stmts (construction + _init_state with the
  site's recorded bindings, kwargs exactly as
  _emit_sub_construction, callback substitutions
  included, gentime excluded), and a nested selection If
  folds to its taken branch (the _fold_selected_if
  precedent). The surgeried statement then runs through
  the UNCHANGED _emit_init_stmt pipeline: guard and
  non-site statements render bit-identically; only the
  sites change. _g_emit_folded delivers guarded-live
  sites on the folded-branch path.

## Verification

- Fixture (new /tmp/gfix, guardfx): baseline — flag-on
  clean + 1 warning but engine FAILED TO BUILD (verbatim
  kwargs construction); flag-off clean, build failed
  identically; seltop 1 warning, build failed. Under G:
  flag-on clean, ZERO warnings, DIFFERENTIAL PASS (a +3,
  b +7, per-owner dispatch, per-instance reset pulses);
  flag-off clean, no warning, DIFFERENTIAL PASS on a
  alone (engine b stays 0, unscheduled, asserted);
  PairSelTopCL clean, 0 warnings, DIFFERENTIAL PASS
  (outer guard replayed, nested selection folded — no
  OtherLeafCL named in the engine); PairGuardWideTopCL
  (gate-failure negative) report BYTE-IDENTICAL to
  baseline (warning persists, refusal identical).
- In-tree (L2-config BPU probes; BPU still refuses
  overall for its other standing problems — problems
  9 → 9 in the full pipeline — so the emitted text +
  warning retirement are the proof, as priced): the
  three pairs' warnings RETIRE in every geometry —
  gshare L2 warnings 4 → 2 (BTB l2 + Gshare cpred_l2;
  BTB no_fold {cfg_num_banks, cfg_num_sets, cfg_ways},
  Gshare its six), bimodal-pair L2 4 → 2 (Bimodal its
  four), mixed L2 (cpred_l2 a first instance, no pair)
  only l2 acts, default config guarded_off={l2}. The 2
  remaining warnings per L2 tree are the ckpt_sram
  factory pair. Emitted init text diff vs baseline is
  EXACTLY the two guarded sites: `self.l2 = BTBv2CL()`
  + `self.l2._init_state(cfg_num_sets=cfg_btb_num_sets *
  cfg_l2_sets_multiplier, …)` and
  `self.cpred_l2 = GshareV2CL()` +
  `_init_state(…, cfg_shared_chkpt=True, …)` under the
  replayed guards.
- Clean engines: 9/11 BYTE-IDENTICAL; ITLBCL and RASCL
  permutation-only by canonical comparison (block
  functions, per-phase multisets, rest all equal) — the
  footprint class. Demo engine byte-identical +
  differential PASS (79, 5); FTQ differential PASS.
- Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix,
  cfgfix, sibfix, t2afix, t2bfix, pairfix (all arms):
  all PASS incl. negatives, unmodified.
- Sweep (/tmp/cl_sweep_g vs /tmp/cl_sweep_s1d, message
  text): problems 961 → 961, warnings 10 → 10, both
  multiset diffs EMPTY; headline 263, keys 192; clean
  roots 11; MMU dc_leaves crash unchanged. The empty
  default-sweep delta is designed (the guarded pairs do
  not exist at default config).
- Census/boundaries: the tree's only guarded component
  sites are BPU's and FrontendV2's fetch/decode (first
  instances, not pairs — untouched, keep verbatim
  emission; a general guarded-construction fix is
  unpriced). Non-If enclosures are not G-deliverable
  (none in-tree). Nested selection arms carrying
  non-assignment statements (cpred_l2's) do not fold —
  both guards replay, the selected site is delivered
  inside the taken arm; unselected arms unchanged from
  today. Callback wiring at guarded sites is built for
  parity but unexercised in-tree (BPU callback_wiring
  empty, probe-verified).
- PROGRAM CLOSED: S3 + S1+D + G. A shared plan serves
  two instances silently in exactly one remaining case —
  the factory-valued difference (ckpt_sram, 8 warnings) —
  and that case is neither silent (the S3 warning stands)
  nor unrecorded: its named fix is a plan-key split on
  Name-passed factory identity (stage F, UNRULED, out of
  this landing). Battery not run (translator-only);
  nothing committed.


# Singles batch — LANDED + VERIFIED 2026-12-03

Five unrelated one-key sweep problems as ONE model-side landing
(user ruled 2026-12-03: all five, ft_len as P-c, Group S as S-a).
Model + test files only; gen_engine.py untouched (md5 8b88434c…).
Record: singles_record.md; pricing: singles_pricing.md.

## The five edits

- WriteBack lambda (write_back_cl.py, up_process): the
  sorted(key=lambda) becomes a sort of (alloc_no, position, slot)
  triples fed by a generator expression over enumerate(); the
  position tiebreak is exactly the stable sort's placement order.
- Frontend (frontend_cl.py): the in-body BACBackwardCtrlBus import
  deleted — redundant; the module-level import (:44-47) is
  unconditional (verified).
- Fetch (fetch_cl.py): the dead assignment s._read_misa_c =
  _read_misa_c deleted — full-tree grep verified no reader exists;
  the closure is consumed only via its local name.
- ft_len P-c (per_thread_fetch_cl.py): @property deleted,
  FetchTargetStamp.ft_len is a plain method; dataclass surface
  unchanged; the two test read sites (test_fetch_v2_ft_stamped_pdb
  :211, :248 — the only readers in the tree, verified) gained ().
- Group S S-a (bpred_unit_v2_cl.py): _pending_released_rows
  List[Set[int]] -> List[List[int]] via the construct-local factory
  _make_released_rows() -> List[List[int]] (the _make_pending_resolve
  idiom, const_func marker, docstring recording that duplicates are
  possible and inert); construct + reset via the factory, take
  = [], the two .add sites -> .append. bac_v2_cl.py unchanged.
  test_bpu_v2_released_rows.py: exactly the 7 set-equality
  assertions set-normalized.

## Verification

- Checker (multiset vs each file's own baseline): write_back,
  frontend, fetch, per_thread_fetch IDENTICAL; bpred_unit_v2
  strictly better (30 -> 28 errors: the R_FV12 on the field's init
  and the reset ListComp R_FV04 cleared; the two .append sites
  carry allow=R24 waivers in the rename/fetch idiom — no new
  violation of any rule). Formulation note: the tuple sort was
  first written with a list comprehension, which added an R_FV04;
  the shipped generator-expression form is outside R_FV04's target
  types and clears the sweep key.
- Block tests (own invocation per dir, baselines captured
  pre-edit): WriteBack 101, FrontEnd 21, Fetch 272, BPredUnitV2
  696 + 2 xfailed, BACV2 134 — all identical to baseline.
- Full battery (37 dirs): 3,510 passed, 0 failed, 3 xfailed
  (BPredUnitV2 2 + Testbench 1) — exactly the standing baseline.
- Sweep (/tmp/cl_sweep_singles vs /tmp/cl_sweep_g, message text):
  exactly the 5 priced keys clear (16 instances) PLUS the
  released_rows_tid export-ABI knock-on the pricing named as
  possible (x1, BPredUnitV2CL — the take's return type is now
  determinable); ZERO new problems. Keys 192 -> 186, headline
  263 -> 256, instances 971 -> 954. Warnings 10 -> 10, clean
  roots 11 -> 11, MMU dc_leaves crash unchanged. All five remain
  report-level in-tree, as priced. Nothing committed.


# BL-1 build-layer stage 1 (dc_leaves family + empty-body pass) — LANDED + VERIFIED 2026-12-03

Translator only: gen_engine.py `8b88434c…` → `75a6f6a4…`
(backup /tmp/gen_engine_pre_bl1.py), +69/−1 lines, inside the
priced ~35–70. NO model files changed. UNCOMMITTED. Battery
not run (translator-only bar). Full record:
~/workspace/codon-demo/bl1_record.md.

## Mechanism

- annotation_type arms (after the c5 bare List/Dict arms):
  bare `Tuple`/`tuple` → `("tuple", (UNKNOWN,))` (the c5
  container precedent — kind preserved, UNKNOWN element
  yields no field-table leaves); bare
  `Set`/`set`/`FrozenSet`/`frozenset`/`Any`/`object` →
  UNKNOWN (the dialect has no set kind at all — codon_type /
  unify / emit_typed / _dc_deps have no set arm — and
  Any/object name no shape; a `("set", …)` type would be an
  invented kind every consumer silently defaults). Covers
  MMU's 2 live crash fields (_WalkState.waiters/ad_targets:
  tuple, mmu_cl.py:381/:418) and the 4 latent pyisa-seam
  Any/object payload fields.
- dc_leaves guard: the lookup is `.get()`; a miss raises the
  new `UnresolvedDataclass` exception naming the class and
  the field, caught in main around emit() and rendered as a
  clean ERROR problem (context "field table"), generation
  refused, no engine. An exception, not diags.add inside
  the walk, because main renders the report and passes the
  refusal gate BEFORE emit() — a problem recorded during
  emission would be invisible. (The pricing sketched "skips
  with a warning"; the landed form refuses rather than emit
  an engine with a silently truncated field table.)
- Empty-body pass: `eng_write_field` emits `pass` when the
  field table is empty (ViolationSink's shape). Census of
  the emitter's other def sites: all constant-bodied,
  source-bodied behind an explicit empty guard, or
  structurally non-empty — this was the only
  data-dependent hole.

## Outcomes and verification

- MMUCL GENERATES: 1 ERROR (generator crash, KeyError
  'tuple') → 0 problems, 19,009-line engine. Its BUILD was
  attempted (first attempt, not promised): fails at
  `name '_make_entry' is not defined` (engine:731) — the
  helper IS emitted as `mh_mmu_cl__make_entry` (engine:456)
  and body sites use the mh_ name, but the _init_state
  lines call the bare name. Init-emission helper-name
  resolution: NOT a BL-1 mechanism, named for a later
  stage. Behind it, untested: `waiters: Tuple[int] = ()`.
- ViolationSink: engine diff vs baseline is exactly the
  `pass` line (fields.json identical). Its build does NOT
  complete under BL-1 alone — correction to the landing
  brief's premise: the census carried the latent M1 item
  behind the indentation error and the pricing promised
  the build under M1+M8 (BL-2 + BL-1); the build now fails
  on BackwardCtrlBus's verbatim `(lambda: [CommitInfo()
  for _ in range(P.MaxThreads)])()` mirror defaults
  (M1, BL-2). The empty-body fix is proven in isolation
  by the fixture's leaf-less arm.
- Fixture (new /tmp/bl1fix): shapes arm — baseline
  generation crashes (KeyError 'tuple'); post-BL-1 0
  problems, engine builds, differential PASS (field table
  holds exactly `count`, `rec.tag`; the bare tuple/list
  and Any/object fields yield no leaves). Empty arm —
  baseline build fails `unexpected indentation`; post-BL-1
  builds + smoke PASS. Bad arm (field typed by a never-
  registered plain class) — baseline KeyError with
  traceback; post-BL-1 exactly 1 clean ERROR problem
  naming 'PlainPayload' and field rec.payload, no
  traceback, no engine: the guard is reachable and
  exercised.
- Clean-engine identity (11 roots): 8 byte-identical
  (FTQCL, FreeListCL, ITLBCL, ScoreboardCL,
  StorageManager, StorageManagerCL, StoreSetCL,
  TlbiControllerCL); ViolationSink = the `pass` line only;
  RASCL + CacheCtrlCL permutation-only (line multisets
  identical; fields names/types/order identical;
  fields.json differs only in block_ids — same key set and
  id multiset, 2 swapped assignments each). Demo engine
  byte-identical + differential PASS (79, 5); FTQ rebuilt,
  differential PASS.
- Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix,
  cfgfix, sibfix, t2afix, t2bfix, gfix, bl1fix: all PASS
  incl. negatives, unmodified. pairfix: all four arms'
  reports byte-identical to the G-era reports; pairtop
  differential PASS.
- Sweep (/tmp/cl_sweep_bl1 vs /tmp/cl_sweep_singles,
  message text): exactly 2 reports change — MMUCL (crash
  → 0 problems) and IQCL (one problem's detail lines
  permuted; documented ordering noise). Generator-crash
  models 1 → 0; unique problems 256 → 255 (ERROR 178 →
  177); per-report instances 944 → 943 by identical
  recount of both sweeps (the singles record's 945
  differs by one from a recount of its own sweep — the
  method-identical delta is exactly −1, all MMU);
  warnings 10 → 10; clean roots 11 → 12 (MMUCL joins).
  Nothing committed.


# BL-2 build-layer stage 2 (mirror correctness: M1 + M2 + M6, + M1b found in stage) — LANDED + VERIFIED 2026-12-03

Translator only: gen_engine.py `75a6f6a4…` → `c3c12683…`
(backup /tmp/gen_engine_pre_bl2.py), +268/−17 lines against
a priced ~110–220 — the overage is the M1 redesign and
M1b, both forced by evidence in-stage. NO model files
changed. UNCOMMITTED. Battery not run (translator-only
bar). Full record: ~/workspace/codon-demo/bl2_record.md.

## Mechanism

- M1 mirror factory defaults: DataclassInfo evaluates the
  default_factory in the home module's namespace and
  literalizes the constructed value (scalars / None /
  enums / containers / dataclass instances as kwargs
  constructor calls); unliteralizable → None (the standing
  zero_value fallback), never the verbatim source.
  DESIGN CORRECTION: both signature forms the pricing
  offered alias — Codon evaluates signature defaults once
  (probed: literal default and factory-call default both
  share the list and its elements across instances; the
  fixture's shadow payload caught it). Landed form:
  factory_fields are recorded; mutable-bearing kinds
  (list/dict/dataclass/tuple/optional) get an Optional
  sentinel parameter and the __init__ BODY constructs the
  value per construction; scalar kinds keep the signature
  default. Census (286 dataclasses, 266 factory fields):
  245 factories evaluated, 16 literalization fallbacks —
  all VecBits fields in pyisa vector-operand dataclasses
  (refused roots), none in a clean root.
- M1b cross-module dataclass registration (a fourth
  mechanism, found in stage, named not absorbed
  silently): _register_type_class resolved field-type
  names only through component modules; a dataclass's
  home module is never an info, so CommitInfo (defined
  beside BackwardCtrlBus in backward_ctrl_ifc) stayed
  unregistered while ViolationSink's mirror named it.
  The referring dataclass's home module is now the
  fallback resolution source (infos search first,
  unchanged).
- M2 promoted-field dedup by (name, type) identity, at
  the two emission surfaces (emit_component's field
  block, collect_leaves' walk) — plan.promoted itself is
  the capture record the Rewriter/Inference consult and
  stays intact. A promoted type that differs from the
  declared field's raises PromotedFieldMismatch → clean
  ERROR problem, generation refused (the
  UnresolvedDataclass pattern).
- M6 signature-default folding: Emitter._sig_default at
  all four signature sites folds a home-module constant
  name (defined OR imported — ITLB_FAULT_NONE → 0) to
  its literal, the visit_Name body fold applied to the
  position that bypasses the Rewriter. A name that is
  neither foldable nor engine-defined raises
  UnresolvableDefault → clean ERROR problem naming the
  constant.

## Outcomes and verification

- ViolationSink BUILDS (M8 + M1 + M1b). The other three
  promised builds are each blocked by a distinct defect
  BEHIND the BL-2 one (the census priced from first
  errors; Codon reports one at a time) — dispositioned,
  none of them a BL-2 mechanism: FreeList — M1 fixed,
  build stops at engine:119 `no module named 'os'` (the
  model's SB_TRACE_P180 os.environ hooks in alloc_req,
  free_list_cl.py:310/:339, emitted verbatim; a
  body-emission family, unpriced). Scoreboard — M2
  fixed, build stops at engine:193 on the M5 shape
  (_make_pending_unset's None-seed-then-fill return vs
  the List[SBUnsetReq] field) — BL-3's priced mechanism,
  in Scoreboard as well as CacheCtrl; not absorbed.
  ITLB — M6 fixed, build stops at engine:341 (tuple
  unpack of an Optional[Tuple] field under an
  is-not-None guard; the narrowing does not reach the
  unpack; body-emission family, unpriced). RAS
  attempted: M2 removes the duplicate; the build fails
  in neither the SM child nor mirror/promotion code but
  at engine:1172 `name 'tid' is not defined` — the
  Type=None CalleeIfcCL lambda's parameter is dropped
  from the emitted signature (ras_cl.py:471);
  interface-signature family, unpriced. MMU build
  re-attempted: disposition unchanged (engine:731
  _make_entry, BL-1's init-emission residue; BL-2 does
  not touch that path).
- Fixture (new /tmp/bl2fix): baselines reproduce the
  three in-tree errors exactly (no module named 'P'
  under %_lambda realization; duplicate data attribute
  'cfg_width'; IMP_FAULT_NONE not defined). Post-BL-2:
  fac / prom / imp build + DIFFERENTIAL PASS (fac's
  shadow payload is the aliasing probe that forced the
  body-construction form; prom's fields.json carries
  cfg_width once vs twice at baseline); promneg refuses
  with exactly 1 clean ERROR naming cfg_x and both
  types (int vs List[int]); impbad refuses with exactly
  1 clean ERROR naming IMP_THING; no engines, no
  tracebacks for the negative arms.
- Clean-engine identity (12 roots): 4 byte-identical
  (StorageManager, StorageManagerCL, StoreSetCL,
  TlbiControllerCL); the rest itemized — FreeList (M1
  sentinels), Scoreboard (M2 + M1 + fid cascade),
  RAS (M2 + fid cascade + schedule permutation),
  ViolationSink (M1b's three classes + M1 sentinels),
  MMU (M1 sentinels on two dataclass-kind factory
  fields), ITLB (M6 fold + block permutation),
  CacheCtrl (pure block permutation), FTQ (one
  SCHED_UPDATE permutation, same id multiset). Demo
  byte-identical + differential PASS (79, 5); FTQ
  builds + differential PASS. Verbatim census over the
  12 engines: default_factory 0, P. refs 0, (lambda 0;
  the only lambda text is SM's cfg_entry_factory
  assignment — the census's named M3/G1-family item,
  not a mirror default.
- Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix,
  cfgfix, sibfix, t2afix, t2bfix, gfix, bl1fix, bl2fix:
  all PASS incl. negatives, unmodified. pairfix: four
  reports byte-identical to the BL-1-era reports;
  pairtop differential PASS.
- Sweep (/tmp/cl_sweep_bl2 vs /tmp/cl_sweep_bl1,
  per-report message text): EMPTY diff. Headline 255,
  problems 255 (177/69/9), warnings 10 → 10, clean
  roots 12 → 12, crashes 0. Nothing committed.

# BL-3 — build-layer stage 3 (typing: signature inference from elaborated values, M5 provable fill, BTB _pending_read model arm, M7 unwired-caller placeholder) — LANDED + VERIFIED 2026-12-04

Translator: gen_engine.py `c3c12683…` → `53797c16…`
(backup /tmp/gen_engine_pre_bl3.py), +739/−25 lines against
a priced ~175–325 — the overage is three in-stage finds,
each forced by evidence and named below (the placeholder's
tree-wide census machinery, the structural pass's
flow-sensitive alias rewrite, and the rebind-dead guards
the RAS regression forced). PLUS the program's one model
edit: btb_bank_v2_cl.py (the BTB _pending_read arm).
UNCOMMITTED.

## What landed

1. **Item 1 — signature inference from elaborated values.**
   - `Inference._process_init_stmts` (new): construct init
     statements join the fixpoint. A helper called ONLY from
     an init statement (the FUPool shape) previously
     received no argument evidence and fell to default-int.
     The walk is ordered, tracks plain-name locals seeded
     from the parameters' types, and types every call
     expression, recording arguments exactly as body call
     sites do. Field typing is NOT redone (the elaborated
     instance already typed the fields).
   - `Translator._param_type` elaborated-value arms: a
     callable binding types as a callable BY ITS PRODUCT
     (the value is called; an unobtainable product leaves
     the return UNKNOWN, never a guessed scalar); a None
     binding defers to the construct's own None-guard
     rebind (`_none_guard_rebind_type`), whose right-hand
     side is typed by `_construct_rhs_type`. The arms apply
     only when the value IS what the construct receives —
     a literal/runtime binding, or the default of an
     unbound parameter. An `("expr", …)` binding (a parent
     supplied the value by expression) keeps the plain
     value_type-of-default behaviour: the child's default
     is not evidence for the parent's value.
   - `_construct_rhs_type` new arms: Lambda (product typed
     from the body expression), a module-namespace dataclass
     constructor call, and Tuple (elementwise; parts in the
     canonical tuple form — a list-form parts tuple crashed
     `unify` on its `{a, b} == {INT, BOOL}` arm, caught by
     the sig fixture).
   - `_call_type` new arms: `list(range(...))` →
     List[int] and `list(x)` over a list keeps its type
     (BTB's `_make_lru_row` now infers `-> List[int]`, the
     census's `-> int` item); a bare-name call through a
     callable-typed promoted capture or parameter returns
     the callable's product (SM's `cfg_entry_factory()`);
     an s-attr call through a callable-typed field likewise;
     an s-attr call on an own caller port harvests argument
     types into `plan.caller_sigs`.
   - `_check_callable_params` refinement: the standing E′
     warning for a called construct parameter is skipped
     when `_param_type` resolves the parameter to a
     callable type — its premise (the parameter arrives as
     an int) no longer holds. This retired the two SM
     warnings.
   - **Rebind-dead guards (in-stage find, forced by a RAS
     regression):** the first cut typed RAS's SM child's
     `cfg_entry_factory` capture as `Callable[[], int]` —
     SM's own `lambda: 0` fallback — because
     `_find_promoted` unified the parameter's None-guard
     rebind assignment like any other local assignment, and
     the child's pending/update field circle then typed
     itself `List[Optional[int]]` instead of
     `List[Optional[RASChkptEntry]]` (a 7,553-line engine
     diff). The rebind's contribution now belongs to
     `_param_type` alone (guard- and binding-aware):
     `_find_promoted` skips a parameter's own None-guard
     rebind assignments, and `_process_init_stmts` skips
     them when the binding proves the value is not None
     (an expr binding naming a real value, or a non-None
     literal/runtime binding). After the fix the RAS engine
     differs from BL-2's by one SCHED_UPDATE permutation
     line only.

2. **Item 2 — M5 provable-fill reconciliation.**
   `_provable_fill` is a pure predicate over a function
   body. The proof rule, exactly: a top-level seed
   `v = [None] * B` (either operand order); a LATER
   top-level `for i in range(B)` (bound ast-identical, no
   orelse) whose body is exactly `v[i] = <fill>`; the fill
   contains no occurrence of `v`; `v` occurs NOWHERE else
   in the body except the seed target, the loop's
   subscript base, and return values (any other occurrence
   — escape, read, second write, capture — rejects the
   proof); every Return returns `v`, at top level, at or
   after the loop; at least one return. Where the
   predicate matches AND the fill expression types to
   exactly the recorded element type X, `Inference`
   reconciles the signature `List[Optional[X]]` →
   List[X] and records the proof; the Emitter then
   rewrites the emitted body (seed and loop replaced by
   `v = [<fill> for i in range(B)]`), so the engine never
   materializes the None seed. The reconciliation is
   sticky in `process_body`, and the fill pass runs once
   after the argument-use fixpoint and again after the
   default-int fixpoint. Dataclass methods are excluded
   (no in-tree case; the construct-helper idiom only).
   In-tree shapes covered: CacheCtrl `_make_release_q`,
   Scoreboard's four factories (`_make_pending_unset`,
   `_make_wb_set`, `_make_sq_set`, `_make_set_producer`),
   FreeList `_make_head`. Unprovable stays mismatched and
   build-visible (fixture negative arm).

3. **Item 3 — BTB _pending_read, model side**
   (btb_bank_v2_cl.py, the program's only model edit):
   the `_make_pending_resolve` idiom — a
   `# cl_check: const_func` factory
   `def _make_pending_read() -> Optional[BTBWindowReq]:
   return None`, `s._pending_read = _make_pending_read()`
   in construct, and the up_commit reset-arm site changed
   to the factory as well (cl_checker R17: a field's
   reset-arm value must match its construct value; the
   two up_process clear sites keep `= None`, not reset
   arms, not flagged). Facts on the record: the field is
   only ever assigned None in the model and never read;
   the pricing's "writes flow through _buffer_fill" was
   loose — the bank's second scan problem is
   `_buffer_fill`'s resp export-ABI problem, which appears
   only in the standalone BTBBankV2CL root. BTBv2CL's only
   problem was the field.

4. **Item 4 — M7 unwired-caller placeholder.**
   `Translator.resolve_unwired_callers` (after inference,
   before the scan): a caller port of a plan is unwired in
   this tree iff it is not connected, not aliased, is
   actually USED in the plan's bodies, and the elaborated
   instance evidence says unwired (the port's
   `.method.method is None`; no instance → connection
   evidence only). The return type is evidence-typed:
   discarded at every call site → None; a site returned
   from a body with a known complete signature, or
   assigned into a typed field → that type; any other
   value-consuming use → int. The Emitter emits, per
   unwired used port, two classes before the component
   class — `<Plan>_<port>_Unwired` (field
   `method: Optional[Callable[…]]` = None, field `rdy`,
   `__call__` raising RuntimeError naming the port) and
   `<Plan>_<port>_UnwiredRdy` (`method:
   Optional[Callable[[], bool]]` = None, `__call__ -> bool`
   raising) — declares the port field on the component
   class and assigns it in `__init__`. Call sites stay
   verbatim: `s.port(...)`, `s.port.rdy()`, and the
   model's own wired-test `s.port.rdy.method is None` all
   work, and read None exactly as PyMTL3's unconnected
   port does. Placeholder fields are not in the field
   table or reset coverage. ONE E′ warning per plan names
   ALL its unwired used ports. `CallerIfcCL(Type=…)` is
   not a reliable signature source (it is an argument type
   for some ports, a return type for others), so
   signatures come from call-site harvest only.
   **Census / blast radius:** Tlbi is not alone. The same
   silent drop affected used unwired callers in most
   standalone trees — 69 new warnings tree-wide (one per
   plan instance with used unwired callers), including
   CacheCtrl (4 ports; its required build depends on the
   placeholders), MMU (its own translate_result plus the
   DTLBProbe child's ports), ITLB (mem_read, itlb_resp),
   and most non-clean roots. FTQ is unaffected (its ports
   are `//=`-connected).

5. **In-stage find — the structural pass's alias
   attribution was flow-insensitive** (CacheCtrl's build
   depended on it): the field half built ONE alias map
   per body (last writer wins, in walk order), so
   CacheCtrl's reused local `a` (`a = s.pending_ack_l1d`
   … `a = s.pending_ack_pl2`) attributed every `a.tag`
   access to the second field; `pending_ack_l1d` fell to
   default-int (`Optional[int]` while bodies read `.tag`)
   — a defect present verbatim in the BL-2 engine, behind
   its M5 error. The field half now walks each body in
   source order, attributing each access to the binding
   in force; any other binding of the name clears it.
   Both ack fields now type `Optional[CacheCtrlAck]`, and
   both interface methods take the dataclass argument.
   (The method half's factory-alias collection has the
   same latent shape; no in-tree failure names it —
   dispositioned, not absorbed.)

## Outcomes

- **CacheCtrlCL engine BUILDS** (rc=0): M5 + placeholders
  + the ack-field typing. **TlbiController engine
  BUILDS** (rc=0): placeholders; its report is 0 problems
  + exactly 1 warning naming both ports, as designed.
  **ViolationSink still BUILDS** (its engine diff is a
  pure class-emission reordering — identical line
  multiset). **FTQ builds + differential PASS**;
  **demo byte-identical + differential PASS (79, 5)**.
- **ScoreboardCL**: M5 fixed (all four factories
  reconciled); the build now stops at a DISTINCT
  pre-existing defect behind it — `'ScoreboardCL' object
  has no attribute 'getReg'` at engine:204, the
  add_constraints replay in `_init_state` referencing the
  callee ARRAY `self.getReg[gi][gs]` while the mirror
  carries per-element methods (`getReg_0_0`, …). The text
  is byte-identical in the BL-2 engine; it was masked by
  the M5 error. Interface-array emission in construct
  constraint statements — dispositioned, not absorbed,
  per the brief.
- **StorageManager roots**: the `cfg_entry_factory`
  typing error is REMOVED in both (field and `_init_state`
  now `Optional[Callable[[], int]]`, zero None seeds);
  both builds stop at `name 'tid' is not defined` in
  `is_reachable` — the Type=None CalleeIfcCL lambda whose
  parameters the mirror drops (storage_manager_cl.py's
  `method=lambda tid, idx: …`), which is exactly RAS's
  named-residue family from BL-2, NOT the payload-
  generics wall: the standalone payload is int-typed
  throughout, and the G1-shaped instance (RAS's child,
  dataclass payload) sits behind RAS's own earlier error
  of the same family (ras_cl.py:471, engine:1172,
  unchanged). BL-3 does not absorb either.
- **BTBv2CL generation-clean** (1 → 0 problems; the key
  cleared in all four trees carrying the bank). First
  build attempt: stops at `_init_state`,
  `List[List[int]]` vs the field's
  `List[List[Optional[int]]]` — the `_next_lru` inner
  element is Optional-tainted through a self-referential
  inference cycle (field → `_choose_victim_next` return →
  `_apply_fills`/`_apply_installs`' `way` →
  `_mru_update_next`'s `way` parameter → its rebuilt
  `row` → the field's element write), in which inference
  widens one member to Optional[int] and the widening
  propagates around the cycle; no None is ever assigned
  to these values in the model, and the taint reproduces
  identically under the pre-BL-3 engine (verified) — a
  pre-existing defect, not a BL-3 regression. The
  census's `_make_lru_row -> int` item itself IS fixed
  (the factory infers `-> List[int]`; `_state_lru` is
  correctly `List[List[int]]`). The standalone bank root
  keeps its one priced export-ABI problem (`fill_req`
  resp), line-shifted by the model edit only.
- **FUPool**: report delta stated precisely — problem
  count unchanged (38: the pyisa-seam getattr/hasattr
  family, untouched), +1 warning (the placeholder
  census: fu_complete, fu_complete_lsq_load,
  fu_complete_lsq_store, fu_early_complete,
  fu_real_complete, sb_setReg). Its fixture-level defect
  is fixed (bl3fix sig arm).
- Remaining clean-root build dispositions, all
  pre-named and unchanged: FreeList — `no module named
  'os'` (the SB_TRACE_P180 os.environ hooks; its engine
  also gained the rebind-typed
  `cfg_init_consumed_per_class: Optional[List[int]]` and
  the `_make_head` fill reconciliation); ITLB — the
  Optional[Tuple[int, _ITLBEntry]] unpack narrowing
  (now behind its placeholders); MMU — `_make_entry`
  init-name (BL-1 residue, now behind its placeholders);
  StoreSet — Codon segfault rc=139 on a byte-identical
  engine (BL-4's subject); RAS — the `tid` item above.

## Verification

- Fixture bl3fix (package bl3fx), baselines reproduced
  exactly with the pre-BL-3 engine: sig — gen clean,
  build fails `'int' object has no attribute '__iter__'`
  (helper parameter `table: int`); fill — gen clean,
  build fails the List[Optional[FillEntry]] mismatch;
  call — gen clean and SILENT, build fails
  `has no attribute 'out_msg'`, no placeholder, no
  warning. Post-fix: sig BUILDS + DIFFERENTIAL PASS
  (`_init_state` carries
  `cfg_table: Optional[List[Tuple[int, int]]]`); fill
  BUILDS + DIFFERENTIAL PASS (emitted body is the
  comprehension, no None seed); fillneg (escaping seed)
  NOT reconciled — return stays List[Optional[FillEntry]]
  and the build keeps failing on the mismatch; call
  BUILDS + DIFFERENTIAL PASS (per-tick increments; the
  Python side leaves sim_reset one increment ahead —
  PyMTL3 evaluates an @update_once block once more after
  reset deasserts inside sim_reset — with exactly 1
  warning naming both ports and both placeholder pairs
  present).
- Clean-engine identity (12 BL-2-clean roots): StoreSet
  byte-identical; FTQ 2 lines and RAS 2 lines — one
  SCHED_UPDATE permutation each (same multiset; the
  ftq_diff-parameter FTQ engine was byte-identical this
  run); SM ×2 8 lines (factory typing); Scoreboard 24
  (M5 rewrites); Tlbi 36 (placeholders); ITLB 54,
  MMU 100, CacheCtrl 112 (placeholders + their named
  mechanisms); FreeList 22 (rebind typing + fill);
  ViolationSink 36 (pure class-order permutation,
  identical line multiset). BTBv2CL is the 13th clean
  root — no BL-2 engine exists (it refused).
- Model arm bar: cl_checker on btb_bank_v2_cl.py —
  "No violations found. (1 waiver(s) applied)",
  identical to its pre-edit baseline. BPredUnitV2
  block-test dir, own invocation: 696 passed +
  2 xfailed, exactly baseline. The edit touched only
  btb_bank_v2_cl.py, so the full battery was not run
  (the brief's BTB-dir bar).
- Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix,
  cfgfix, sibfix, t2afix, t2bfix, gfix, bl1fix, bl2fix:
  all PASS incl. negatives, unmodified. pairfix: four
  reports identical to the BL-2-tagged ones (pairwide
  still refuses with its 1 ERROR); pairtop builds +
  differential PASS.
- Sweep (/tmp/cl_sweep_bl3 vs /tmp/cl_sweep_bl2):
  total problems 943 → 930; clean roots 12 → 13
  (BTBv2CL joins); generator crashes 0. Message-text
  key diff ((cat, file, construct, msg) keying): removed
  — BTB `_pending_read` (×6 across trees), Decode
  `dr_pop` unknown return, ICache `_next_mshr_fill`
  tuple part, ROB `_pending_sre_updates` (×3), Tage
  `_pending_finalize_keys` + `_pending_path_branch_keys`
  (all item-1 evidence flow: init-statement and
  call-argument typing now reach them); added — Tage
  `_next_stage2_reads` + `_state_stage2_reads` in a
  reshaped form only (fully undetermined → the partial
  `Optional[List[unknown]]`: still problems, better
  shaped, the TageTables mirror program's territory).
  Per-root deltas: BACV2 3→2, BPredUnitV2CL 9→8,
  BTBBankV2CL 2→1, BTBv2CL 1→0, DecodeCL 10→9,
  FrontendV2 24→23, ICacheCL 3→2, O3ControlCL 15→14,
  O3CoreCL 275→273, ROBCL 12→11, TageV2CL 12→10 (sum
  −13 ✓). Warnings 10 → 77: +69 placeholder warnings
  (the item-4 census, one per plan with used unwired
  callers), −2 SM callable warnings (item 1), RAS's 4
  standing warnings unchanged. NOTE on the categorize2
  headline: it prints 255 → 268, which is a PARSER
  ARTIFACT of the new warnings sections — categorize2
  keeps its current-problem pointer open across a
  report's warnings section, so the first warning's
  message overwrites the last problem's message in its
  key set (~35 keys flipped, net +13 after the genuine
  −6). The counts above are by direct message-text
  diffing, not the categorize headline.
- Nothing committed. Remaining named residue carried
  forward: Scoreboard's getReg constraint replay, BTB's
  `_next_lru` widening cycle, the Type=None callee-lambda
  parameter family (RAS + both SM roots), FreeList's
  os.environ hooks, ITLB's Optional-tuple narrowing,
  MMU's `_make_entry`, StoreSet's segfault (BL-4).

# BL-4 — build-layer stage 4 (StoreSet minimization + standing build check + residue pricing) — DONE 2026-12-04

Investigation + tooling + pricing only: NO gen_engine changes
(md5 `53797c16…` throughout), no model changes. Full report:
bl4_report.md. UNCOMMITTED.

- **StoreSet segfault DIAGNOSED (part 1, priced not
  landed).** The trigger is elif-chain depth alone in one
  function: eng_read_field's 5,250-branch chain. Bisection:
  write chain alone (5,250 branches) builds; read chain
  builds truncated to 4,750, segfaults at 4,900. Synthetic
  isolation (bl4fix, a diagnosis artifact in /tmp/bl4fix —
  a 15-line generator, NOT a regression fixture): a single
  function of `if/elif fid == k: return k` segfaults
  Codon 0.20.8 at 5,250 branches in every body shape
  (literal / list read / bool ternary / Optional ternary);
  threshold at the default 8 MiB stack is 4,875 builds /
  4,900 segfaults; the real engine BUILDS under
  `ulimit -s unlimited`. Verdict: a genuine Codon compiler
  bug (stack exhaustion recursing over nested elif) on
  legal emitted code — the compiler fix is upstream's and
  unpriceable by us. Priced avoidance (R-0 in the
  addendum): balanced/range-split field-table dispatch,
  ≤ ~1,000 branches per function, ~40–80 translator lines.
- **run_builds.py LANDED as a tool (part 2).** Canonical
  home `tools/codon_cl/run_builds.py` (the sweep drivers
  are per-run /tmp templates; a standing gate needs a
  durable home), mirrored to ~/workspace/codon-demo/,
  run from /tmp like the sweep. It reuses the sweep's
  class list, PARAMS and generation invocation; every
  0-problem root gets a `codon build -release`; exit is
  nonzero iff any clean root fails to build (gate
  verified: a FreeList-only run exits 1). **End-state
  census (full run, 301s): BUILD PASS = FTQCL,
  CacheCtrlCL, TlbiControllerCL, ViolationSink (4 of 13
  clean roots) + the PulseAccumCL demo; BUILD FAIL = the
  9 residue roots, first errors exactly as recorded
  across BL-1..BL-3** (BTB widening :236, FreeList os
  :119, ITLB Optional unpack, MMU _make_entry :803 —
  BL-1's :731 line moved with BL-3's placeholder engine
  growth, same mechanism — RAS tid :1172, Scoreboard
  getReg :204, SM ×2 tid :460, StoreSet SIGSEGV).
- **Residue PRICED as one addendum, R-0 → R-5 (part 3;
  diagnoses + fix shapes + sizes in bl4_report.md).**
  Probe-built epistemics, the stage's new facts: (a) the
  Type=None lambda-callee family (25 lambda-method sites
  tree-wide, 22 Type=None) is **probe-PROVEN the last
  blocker for both StorageManager roots** — with params +
  return + eng_ wrapper patched textually, both SM
  engines build in full; the G1 wall does not stand
  behind it standalone. RAS's probe advances past (a) to
  a new item (`RASOpType` enum members in body positions,
  engine neither defines nor folds) with its SM child
  still behind that. (b) FreeList's env family is wider
  than os.environ — `_tb.print_stack()` (traceback) sits
  inside the same blocks, and behind both sits an
  (e)-family nested-Optional widening at _init_state;
  the model arm (hooks → construct params, print_stack
  deleted) is the recommended, ruling-conformant one.
  (c) ITLB's narrowing: indexed extraction under the
  guard is the proven Codon-legal shape (local binding
  does not help; module-level and int-tuple probes
  mislead — the failing shape needs a function + a
  dataclass-carrying tuple). (d) Scoreboard: _StripElab
  already strips add_constraints calls in bodies; the
  init-replay path replays the loops that BUILD the
  constraint list — the prune belongs there; (b)'s
  Scoreboard slice sits behind it. (e) BTB: behind the
  widening sits a second defect (`BTBInstallV2` vs
  `BTBWindowRecord` in _cell_need). (f) MMU: the chain
  is (f1) init-name → (f2) `Tuple[int] = ()` mirror
  default (probe-reproduced at engine:828) → (b)'s MMU
  os.environ site. Nothing in the addendum is landed;
  it is posed for ruling as R-0 → R-5.

# R-0 — build-layer addendum stage 0 (range-split field-table dispatch) — LANDED + VERIFIED 2026-12-04

Translator only: gen_engine.py `53797c16…` → `fca12b53…`
(backup /tmp/gen_engine_pre_r0.py), +83/−19 lines. NO
model files changed, UNCOMMITTED. Full record:
r0_record.md.

## What landed

BL-4 part 1's priced avoidance, threshold form. A named
module constant `FIELD_CHAIN_MAX = 1000` carries a comment
citing the measured Codon 0.20.8 threshold (4,875 branches
build / 4,900 segfault at the default 8 MiB stack — a
genuine upstream compiler bug, stack exhaustion recursing
over nested elif, on legal emitted code). `emit_field_table`
factors per-fid branch emission into read_chain/write_chain
helpers over (fid, leaf) chunks: tables at or under the
bound emit the flat chain byte-identically to before;
above it, per-range part functions
(`_eng_read_field_part<k>` / `_eng_write_field_part<k>`,
each ≤ 1,000 branches) sit behind an outer range dispatch
in `eng_read_field` / `eng_write_field` with the flat
chain's exact fall-through semantics (read → `return 0`,
write → no-op). Per-fid bodies, field-table contents and
fields.json are unchanged; only dispatch topology differs.
Threshold over uniform split, stated: 9 of 13 clean roots
sit at or under the bound and keep byte-identical engines.

## Outcomes and verification

- **StoreSetCL BUILDS at the default 8 MiB stack** (was
  Codon SIGSEGV rc 139): 22,457 → 22,511 engine lines,
  6+6 parts, max chain 1,000, fields.json identical,
  per-fid bodies identical for all 5,250 fids (extraction
  check). The pre-R-0 engine re-verified rc 139 at the
  default stack and rc 0 under `ulimit -s unlimited`; the
  unlimited-stack build is the reference for a purpose-built
  fid-sweep differential (/tmp/r0_fid_sweep.py): ALL 5,250
  fids equal across fresh state, ticks over fresh state,
  per-fid write+readback, post-write sweep, and
  out-of-range probes. (No ticks over written state:
  arbitrary values in index-typed leaves are not valid
  model state — recorded in the harness.)
- **run_builds.py: BUILD PASS 4 → 5 of 13** (StoreSet
  joins FTQ/CacheCtrl/Tlbi/ViolationSink) + demo; every
  other row identical to BL-4's table, first errors
  included.
- The split also reached MMUCL (3,638 leaves → 4 parts),
  ScoreboardCL (3,116 → 4), RASCL (2,088 → 3): per-fid
  bodies identical, fields.json identical, engine text
  outside the field-table region byte-identical; build
  outcomes unchanged (their standing first errors are
  R-1/R-4/R-5 territory).
- New regression fixture r0fix (WideTopCL, 1,202 leaves):
  baseline flat 1,202-branch chains (builds — under
  Codon's threshold; the segfault-scale case is StoreSet,
  covered by run_builds); post-R-0 parts 1,000 + 202,
  build PASS, fid-sweep differential PASS over all 1,202
  leaves. bl4fix remains a diagnosis artifact, not promoted.
- Clean-engine identity: 8 of 13 byte-identical; the four
  split roots topology-only (proven); BTBv2CL differs by
  one line — `SCHED_UPDATE [1, 2, 1]` → `[1, 1, 2]`, the
  documented schedule-permutation noise (its fields.json
  differs only in the same schedules entry). Demo engine
  byte-identical + differential PASS (79, 5); FTQ engine
  byte-identical, rebuilt, differential PASS.
- Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix,
  cfgfix, sibfix, t2afix, t2bfix, pairfix (reports
  identical to BL-3; pairtop differential PASS), gfix,
  bl1fix, bl2fix, bl3fix, r0fix — all PASS incl.
  negatives, unmodified.
- Sweep (/tmp/cl_sweep_r0) vs BL-3 by direct report
  comparison: ZERO differing reports; problems 930,
  warnings 77, clean roots 13 — unchanged. Battery not
  run (no model files).

# R-1 — build-layer addendum stage 1 (the Type=None lambda-callee family) — LANDED + VERIFIED 2026-12-04

Translator only: gen_engine.py `fca12b53…` → `7c2ad5c0…`
(backup /tmp/gen_engine_pre_r1.py), +311/−46 lines. NO
model files changed, UNCOMMITTED. Full record:
r1_record.md.

## What landed

BL-4 part 3(a)'s family in general form — the probe's
three textual patches (method parameters, return type,
`eng_` wrapper) as one mechanism. (1) A `_ref_node`
helper returns the AST node carrying a ref's signature
(the def for `"fn"` refs, the lambda itself for
`"lambda"` refs); all `_call_type` harvest sites and
`_callee_array_call_type` gate on it, so caller argument
types record onto lambda signatures through the standing
`_record_args` path. (2) `_process_lambda` runs in the
inference fixpoint for method/rdy lambda refs: parameters
seed from the lambda's own annotations or literal
defaults, the body is typed with the parameters bound,
the body type becomes the return, and `_lambda_forward`
types a parameter from the signature of the call it is
forwarded into. Lambda callables join `_all_callables`;
`_default_int_pass` and `_fill_pass` deliberately skip
lambda nodes (no int guess). (3) `_check_lambda_sigs`:
a lambda parameter or method return that no evidence
determines is an ERROR naming the interface and the
parameter — generation refuses, no engine. Emission
takes parameter names/defaults from the lambda node and
types from the harvested signature, in `emit_callable`,
the four export sites, and the three dispatcher
name-recovery sites. Mid-stage correction (recorded):
`_promote_class_methods` now seeds its walk with lambda
interface bodies — class methods referenced only from
lambdas (Bimodal/Gshare's `_do_chkpt_*` helpers) were
never promoted, so their signatures never existed.

## Outcomes and verification

- run_builds BUILD PASS 5 → 7 of 13 + demo: both SM
  roots (StorageManagerCL and its alias StorageManager)
  build, as probe-proven. RASCL's two lambda sites are
  fixed; its build advances exactly to the RASOpType
  item (engine:1279 `no module named 'RASOpType'`) —
  dispositioned, not absorbed; priced with the
  addendum's remainder.
- New fixture r1fix (sm / ras / neg arms): baseline
  reproduces `name 'tid' is not defined`; post-fix the
  sm and ras arms build + differential PASS, the neg
  arm (indeterminate parameter) yields exactly one
  ERROR problem and no engine.
- Clean-engine identity: 7 of 13 byte-identical
  (StoreSet's R-0 topology untouched); BTBv2CL and
  ViolationSink order-only (permutation / mirror
  relocation, text identical); FTQ one line (the SM
  child's `is_reachable` signature); SM ×2 and RAS
  changed by the mechanism. Demo byte-identical +
  differential PASS (79, 5); FTQ builds + differential
  PASS.
- Regression fixtures c4–c7, m3, m4, ifa2, t1, ext3fix,
  cfgfix, sibfix, t2afix, t2bfix, pairfix, gfix, bl1fix,
  bl2fix, bl3fix, r0fix, r1fix — all PASS incl.
  negatives, unmodified.
- Sweep (/tmp/cl_sweep_r1) vs R-0 by direct report
  comparison: problems 930 → 984 (+61 −7), warnings
  77 → 77, clean roots 13 → 13, NO root changed status.
  The delta is itemized in r1_record.md in three
  families: 31 designed lambda-indeterminate problems
  (incl. the `checkpoint_empty_req` tid ×12 whose only
  in-tree evidence is BAC's literal-None drain probe);
  6 SM-payload field problems in Bimodal standalone
  (the `(True, ghr)` pair evidence unmasks the baseline's
  silent int payload — the G1-family hole); 24 Scanner
  problems in newly promoted PerThreadFetch subtrees
  (the pyisa-seam getattr/decode_* family). Removed:
  BPU's 3 shared_* export-ABI return problems and the
  Fetch family's 4 `_pending_resp` field problems, both
  now determined. Battery not run (no model files).

# R-2 — build-layer addendum stage 2 (FreeList's env-gated trace hooks, model arm) — LANDED + VERIFIED 2026-12-04

Model side only: free_list_cl.py +14/−19. gen_engine.py
UNTOUCHED (md5 `7c2ad5c0…` before and after). UNCOMMITTED.
Full record: r2_record.md.

## What landed

BL-4 part 3(b)'s FreeList slice, the recommended model
arm (the 2026-12-01 ruling: env vars must not gate model
behavior — the gate belongs in a construct parameter).
Two construct params in the model's idiom,
`cfg_trace_p180=False` and `cfg_debug=False`, stored as
`s._cfg_*`; all six `os.environ.get("SB_TRACE_P180")` /
`("BGE_DEBUG")` guards in alloc_req/free_req rewritten
to them (the gated prints untouched); the four
`_tb.print_stack()` calls deleted (nothing consumes
their output — verified) and the `import traceback as
_tb` removed. Defaults reproduce today's behavior
exactly: no in-tree instantiation passes either param
(RenameMapCL :494 and the Rename conftest are the only
two sites) and no test sets either env var. Left alone
by name: the module-level `[FL_LOAD]` print (:38) — not
emitted, blocks nothing; `import os` stays for the path
setup. Scoreboard's (b) slice stays with R-4, MMU's with
R-5 — not pulled forward. BL-4's (c) ITLB narrowing,
also labelled R-2 there, is a translator mechanism and
was out of this landing's brief — NOT landed here.

## Outcomes and verification

- run_builds BUILD PASS unchanged at 7 of 13 + demo.
  FreeList's `no module named 'os'` error is GONE; its
  build now fails at engine:111 on the (e)-family
  nested-Optional widening at `_init_state`
  (`List[Optional[List[Optional[PhysRegId]]]]` vs
  `List[List[Optional[PhysRegId]]]`, through the
  rebind-typed `cfg_init_consumed_per_class`) — BL-4's
  probed next layer, R-3's mechanism, dispositioned not
  absorbed. The new FreeList engine carries zero
  `os.environ`/`_tb`/`print_stack` text.
- FreeList's engine diff vs R-1 is exactly the
  mechanism (two bool fields, `_init_state` signature,
  six guards, four deleted lines) plus the fid cascade
  the inserted fields cause.
- cl_checker on free_list_cl.py: "No violations found.
  (3 waiver(s) applied)" — identical to baseline.
- Rename block-test dir (holds FreeList's tests and
  parent RenameMapCL's): 96 passed, baseline-exact.
- FULL BATTERY: 3,510 passed / 0 failed / 3 xfailed —
  the standing baseline exactly (required: a construct
  param changes the public construction surface).
- Sweep (/tmp/cl_sweep_r2) vs R-1 by direct report
  comparison: problems 984 → 984, warnings 77 → 77,
  clean roots 13 → 13; all reports byte-identical
  except IQCL's two swapped schedule lines (documented
  ordering noise). Engine deltas beyond FreeList are
  permutation-class only (ViolationSink/ITLB line-
  multiset identical; FTQ/BTBv2CL/RAS one permuted
  SCHED_UPDATE line each).
- Demo differential PASS (79, 5); FTQ builds +
  differential PASS (engines byte-identical — the
  translator is untouched).

# R-3 — build-layer addendum stage 3 (the (e) family: nested-Optional widening + the _cell_need mix-up) — LANDED + VERIFIED 2026-12-04

Translator: gen_engine.py +599/−49 (md5 `7c2ad5c0…` →
`3fa7ec30…`), plus one model file (btb_bank_v2_cl.py,
four edits). UNCOMMITTED. Full record: r3_record.md.

## What landed

The priced pair split into THREE mechanisms on probe
evidence. (1a) BTB's widening is the NONE_T seed
poison: a signature's return is seeded NONE_T, and
read as call evidence it unifies into Optional and
sticks — a local bound from a not-yet-processed
helper's call, rebound from a typed call, carried
Optional[int] through the bank into `_next_lru`
(its twin `_state_lru` stayed clean — the fingerprint).
Fix A: `Inference._sig_ret` reads NONE_T as UNKNOWN at
all fourteen signature-return reads, with companion
no-evidence guards in process_body/_process_lambda.
(1b) FreeList's instance is a different mechanism:
BL-3's provable-fill proof required a one-statement
fill loop; `_make_free_list`'s has five. Fix B: a
general shape (one top-level store, loop var never
rebound, no break/continue/return) reconciles the
return; the Emitter rewrites seed→`[]`, store→append;
the strict shape's emission is byte-identical.
(2) _cell_need is not a mix-up at a registration
point: `_wants_slot`/`_slot_type` are deliberately
duck-typed over two record shapes and first-wins
conflict resolution claimed the parameter for one.
Fix C: a duck type — conflicting dataclass evidence
merges (`_merge_arg`), the parameter is emitted
unannotated (Codon instantiates a generic parameter
per call-site type, probe-verified), and
`_check_duck_sigs` validates the body's accesses
against every member. Calibration (named, evidence-
forced): coverage failures are E′-class WARNINGS,
not errors — MMU's `_regime` is a discriminated duck
(each shape's fields read only under its selecting
branch) and members can be structural-pass fictions
(CPredFillReqV2 via `.key`, SBSetProducerReq via
`.flat_index`); ERROR is kept for ducks in interface
signatures, containers, and stored fields, and
stored shapes never absorb duck evidence
(`_field_write`/`_refine_dc_field`/promoted arms
skip duck values). Censuses: nested-Optional field
declarations tree-wide = exactly 3 (BTB `_next_lru`
poisoned, FreeList `_state_free_list` genuine, MMU
`_next_walkers` Optional-of-list, R-5's chain);
duck sites = 8 helper params, no interface methods.

Three in-stage finds, all named in the record.
Find 1: None-defaulted parameters annotated bare
(`tgts_src: List[…] = None`) fail Codon realization
— the parameter is emitted Optional[…] ONLY when
its body branches on its None-ness (SM's reset tid,
stored raw and never None-checked, is the counter-
case that prices the condition; conditioned, SM's
engines are byte-identical). Find 2:
`_construct_rhs_type` gained module-constant
Attribute and int-arithmetic arms — what honestly
types FreeList's rebind-guarded cfg parameters
(`Optional[List[int]]`, `Optional[int]`). Find 3
(model arm, R-2's idiom, taken for BTB's build):
the bank's `_os_pe.environ.get("BTB_POOL_EVICT_
DEBUG")` hook became `cfg_pool_evict_debug=False`;
the import is gone, defaults reproduce today's
behavior, no instantiation passes it, no test sets
the env var.

## Outcomes and verification

- run_builds BUILD PASS 7 → 9 of 13 + demo: BTBv2CL
  and FreeListCL flip; the other rows reconcile
  exactly (Scoreboard's `getReg` = R-4, MMU's
  `_make_entry` = R-5, ITLB's (c) = the remainder,
  RASOpType = the named exception — all with
  unchanged first errors).
- New fixture /tmp/r3fix, four arms: poison (the
  seed-poison shape), fill (the general fill),
  duck (the _cell_need shape) — baseline builds fail
  on the verbatim errors, post-fix builds +
  differentials PASS; neg (List[List[str]] into a
  List[List[int]] field) refused at build before
  and after.
- Regression fixtures c4–c7, m3, m4, ifa2, t1,
  ext3fix, cfgfix, sibfix, t2afix, t2bfix, pairfix
  (all arms), gfix (all arms), bl1–bl3fix, r0fix,
  r1fix: all PASS incl. negatives, unmodified.
- Sweep (/tmp/cl_sweep_r3) vs R-2, direct report
  comparison: problems 984 → 982 (two export-ABI
  unknown-return problems GONE, in BPU and Tage —
  returns the poisoned harvest left undetermined),
  warnings 77 → 166 (+89, all duck access-coverage
  warnings: BAC +10, BPU +10, Fetch +9, Frontend
  +19, L1D +4, MMU +18, O3Core +19; BTB's own
  helpers pass coverage and warn nowhere), clean
  roots 13 → 13, no root changed status.
- Clean-engine identity by mechanism: SM ×2
  byte-identical; FTQ Fix A de-poisoning only (7
  hunks); ViolationSink topology-only (multiset-
  verified); ITLB/CacheCtrl one permuted schedule
  block each; Scoreboard one line (`_wb_place`'s
  duck parameter unannotated); MMU de-poisoned
  dataclass fields; RAS extensive (named exception,
  counts unchanged); BTB 255 lines and FreeList 5
  hunks, each exactly its mechanisms.
- Demo byte-identical + differential PASS (79, 5);
  FTQ builds + differential PASS.
- Model bar: cl_checker on btb_bank_v2_cl.py
  identical to baseline ("No violations found.
  (1 waiver(s) applied)"); BPredUnitV2 dir 696
  passed + 2 xfailed = baseline; FULL BATTERY
  3,510 passed / 0 failed / 3 xfailed — the
  standing baseline exactly.

# ENV-DEBUG REMOVAL — remove every os.environ-controlled debug gate — LANDED + VERIFIED 2026-12-04

Model files only (20 files, −1,764/+52); gen_engine.py
NOT touched (md5 `3fa7ec30…` throughout). UNCOMMITTED.
Full record: envdbg_record.md.

## What landed

User ruling 2026-12-03 (premise verified first: no test,
setter, script, or CI config sets SB_TRACE_P180 or
BGE_DEBUG): every remaining os.environ-controlled debug
gate in o3/*.py + the bare-metal testbench + pyisa fp.py
is deleted — 154 deletion ranges over the BGE_DEBUG
family and its siblings (BGE_DBG, BGE_EAC_DEBUG,
LRSC_DEBUG, TRACE_D2R, DF_TRACE_P175, SEQNUM_SRE_PROBE,
PYO3_SQUASHORIGIN, PYO3_ILLEGAL_DBG, SB_DBG,
SB_TRACE_P180, BTB_SUBSET_DEBUG, LSQ_AGE_CHECK,
PYO3_MMU_INVARIANT, PYO3_LSQ_SQCHK, SB_TRACE), all three
gate shapes (if-guards, module-level, assign-then-test).
Gated writers/readers of the dedicated diagnostic fields
went with their blocks (access census: init/reset + gates
only); the fields and four now-no-op diag method shells
are retained — state surface unchanged. Orphaned imports
removed (bpred/fetch/mmu `import os`); dead apparatus
removed (commit `_DIAG_STALL`, sq `_DIAG_DUMP_PARTS`).
Three verifications that lived only inside gates are
removed AND NAMED: fu_pool's fsgnj spec-check
(`_fsgnj_spec_check` + its gated caller), MMU's D15
invariant (`_assert_single_hit` + PYO3_MMU_INVARIANT
calls), sq_store's SQCHK assert (+ `_LSQ_SQ_CHK`); plus
fp.py's `_fdiv_diag` and FreeList's `[FL_LOAD]` module
gate (left by R-2's narrower brief). lq_core's Design B
shadow checker is ungated at evaluation and untouched —
only its gated prints went. ONE class-(v) EXCEPTION left
for the user's ruling: write_back's PYO3_LSQ_WBCHK block
— a mode-valued read ("strict" raises) fused with the
`_next_fu_fallback_hits` increment. Retained class (iv):
the testbench's construct configuration reads
(PYO3_ARCH_INT_REGS, PYO3_LRSC_RESERVATION_SET_SIZE_EXP,
PYO3_IC_RAND/SEED/MAX_OUTSTANDING) and every `import os`
serving os.path path setup.

## Outcomes and verification

- FULL BATTERY 3,510 passed / 0 failed / 3 xfailed —
  baseline exactly.
- cl_checker: 18 of 20 files identical to their own
  baselines; mmu −4 / sq_store −1 violations, all
  belonging to the removed verifications themselves.
  No new violations.
- Sweep: problems 982 → 974, warnings 166 → 166,
  clean roots 13 → 13, no root status changed. Delta
  fully reconciled: −4 × 3 roots (two `getattr` sites
  inside removed fu_pool debug code) and +1 × 4 roots
  (sq_store `_next_diag_wb_wait_seq` — its only typed
  assignment was inside a removed gate, so the field is
  now honestly reported untypable; the field pair is
  retained dead diag state, its deletion a
  state-surface decision for the user).
- Engines: 9 of 13 byte-identical or permutation-only
  (RAS/BTB differ by one SCHED_UPDATE permutation line
  each); ScoreboardCL −17 / MMUCL −20 lines, every line
  removed debug apparatus verbatim, 0 added.
- run_builds.py BUILD PASS 9 of 13 + demo, all rows
  unchanged (fails at baseline first errors: Scoreboard
  → R-4, MMU → R-5, ITLB (c), RAS RASOpType).
- Demo differential PASS (79, 5); FTQ differential
  PASS. Post-removal census: os.environ reads in scope
  are exactly the WBCHK exception + the retained
  testbench configuration.

# R-4 — build-layer addendum stage 4 (Scoreboard's _init_state constraint replay, item (d)) — LANDED + VERIFIED 2026-12-04

Translator only: gen_engine.py `3fa7ec30…` → `695d0b84…`
(backup /tmp/gen_engine_pre_r4.py), **+194/−0 lines** vs
the priced ~40–70 — the overage is named below, not
hidden. NO model files changed; UNCOMMITTED. (A previous
R-4 attempt ended after its census step without landing
anything; this stage started fresh from its census script
after re-verifying it, gen_engine still at baseline.)

## Item 2 first: Scoreboard's (b) slice is MOOT

BL-4 staged Scoreboard's env-hook slice ((b), 5 sites)
behind (d) because it sat behind (d)'s error. The
env-debug removal has since deleted Scoreboard's
env-gated debug wholesale: scoreboard_cl.py today has
**zero os.environ reads** (grep, exit 1). Nothing of the
(b) slice remains to land. R-4 is item 1 alone.

## Census (the shape, tree-wide)

AST census over the whole pymtl3 tree (the previous
attempt's /tmp/census_r4.py, re-run and verified, plus a
supplement over `src/cpu/pyo3/pymtl3/**/*.py`): **52
construct-level `s.add_constraints` users; exactly ONE
feeds it a list built in construct — ScoreboardCL** (5
sinks; the three built lists `bundle_constraints`,
`constraints_list`, `producer_constraints`). The other 51
pass direct arguments; their sinks were already stripped
and the prune's dead set for them is the sinks alone (one
guarded-sink consequence below). The fix therefore had to
cover the shape at the mechanism, and its only in-tree
engine-text effect beyond Scoreboard is the removal of
no-op shells the same mechanism legitimately reaches.

## What landed — the init-replay dead-flow prune

`_StripElab` strips the `add_constraints(...)` call from
bodies, but the _init_state replay is a different path:
the loops that BUILD the list are ordinary init statements
and replayed verbatim — carrying `self.getReg[gi][gs]`
(the callee array, whose mirror is per-element methods),
`M(...)` (undefined in the engine), and `.rdy` on array
elements. Baseline re-derived post-removal: ScoreboardCL
generates clean (0 problems, 15,543-line engine) and its
build fails at engine:204, `'ScoreboardCL' object has no
attribute 'getReg'`, during _init_state realization.

The prune, all in gen_engine.py:

- **`_elab_dead_stmts(stmts)`** — a greatest-fixpoint
  dead-flow slice over a plan's construct statements.
  Candidates: sinks (`_is_elab_expr`); append/extend Exprs
  on a plain name; Assign/AnnAssign/AugAssign to plain
  names with an `_elab_pure` RHS; If/For/While whose body
  and orelse are all dead and whose header is
  `_elab_pure` (a For's target names dead-valued too).
  A name is dead-valued when every load of it sits in a
  dead statement; a name loaded under a nested
  function/lambda is never dead-valued (a live closure
  could read the local). An append's argument is not
  purity-checked: it is a constraint expression by the
  same token that makes the sink itself strippable.
  Anything unclassified is live, and a name loaded by any
  live statement keeps its whole producer chain live, so
  removing the dead set simultaneously cannot change
  what live statements observe.
- **`_elab_pure(expr)`** — no effect beyond building an
  elaboration value: reads, arithmetic, and calls only to
  `M` (the dialect's constraint constructor — the name
  the stripped sink's own arguments are built from) or
  the pure loop builtins (range/len/enumerate/zip); no
  method calls, walrus, yield, or lambda.
- **Integration** — `emit_init_stmts` computes the dead
  set once per plan and skips dead top-level statements
  (after the component-list loop check, so T2-b's
  identity check keeps precedence); `_emit_init_stmt`
  returns early for a dead statement and, after the
  `_StripElab` deepcopy, **`_strip_dead_subs`** removes
  dead sub-statements inside a kept statement (a
  constraint append inside an otherwise live loop) by
  parallel-walk pairing — the `_g_surgeried` pattern —
  leaving a Pass in an emptied list, as `_StripElab`
  leaves them.

Size, honestly: +194/−0 vs BL-4's ~40–70 for "a single
backward slice". The landed mechanism is a full fixpoint
with the poison and purity discipline above plus the
copy-side stripper; the slice sketch would have needed
the same soundness rules the moment it met a name a live
closure or a live statement also loads. No extra scope
was taken: the analysis fires only where a stripped sink
consumes the value.

## Scoreboard outcome — the replay defect is gone; the build is NOT green, and why

Post-R-4 engine: 15,484 lines; **zero constraint
residue** (no `bundle_constraints` / `constraints_list` /
`producer_constraints` / `M(` text); **fields.json
byte-identical** to baseline; the whole engine diff vs
baseline is 67 lines inside `_init_state` — the
`bundle_constraints` chain (init + both loops + guard
If) pruned whole; for `constraints_list` /
`producer_constraints` the outer `for i / for d` loops
remain as `pass` shells with their dead interiors
sub-stripped: `i`/`d` (and the inner `gi`/`gs` where
reused) are also loaded by live construct statements
elsewhere, so under the flow-insensitive name analysis
those names are not dead-valued and the shells stay.
The shells are pure no-ops (range over a cfg parameter,
Pass bodies); the field table and per-fid bodies are
untouched (the R-0 split topology is exactly as it was).

The build now advances past `_init_state` and stops at
a **successor defect, dispositioned here, NOT absorbed**:

> engine:1301 — `'SBSetProducerReq' does not match
> expected type 'PhysRegId'`, at `buf.phys_reg = phys_reg`
> in the realization of `setRegSquash_0_0`.

Named precisely: the model's `SBSetSquashReq.phys_reg`
is a `PhysRegId` (o3/interfaces/rename_scoreboard_ifc.py:
122), and `_make_setRegSquash_method`'s closure assigns
its `phys_reg` argument to that field; the translator
typed setRegSquash's payload **SBSetProducerReq** — the
set_producer payload, a same-shaped neighbour closure
family (the eng_ wrapper for every setRegSquash element
constructs an SBSetProducerReq). The method text is
byte-identical in the baseline engine (there at :1354) —
the defect is pre-existing, hidden behind the getReg
error, and belongs to the signature/payload-harvest
family (kin to R-1's lambda signatures and R-3's duck
typing), not to init replay. It is unpriced and unlanded
here; it wants its own pricing (the harvest evidence for
per-element callee-array closures whose factory is shared
in shape with a scalar-payload neighbour).

Consequence, stated plainly: **run_builds stays at
BUILD PASS 9 of 13 in-tree roots + demo.** The brief's
expected 9 → 10 assumed (d) was Scoreboard's last
blocker (BL-4's own epistemic note already doubted it);
(d) is landed and proven, and Scoreboard's row changes
its first error to the successor above — reconciled by
re-attempt, per the standing rule.

## Second successor, fixture-exposed (also dispositioned)

The fixture's first mixed arm (a local accumulated in a
loop, stored to a field after the loop) failed its
differential: engine 0 vs Python 6. Cause, proven
pre-existing: `_emit_init_stmt`'s `_init_env` constant
fold substitutes the local's PRE-loop value into the
post-loop store — the probe model (kept in r4fix as
`r4fx/mixedold_cl.py`, a labelled non-arm artifact)
generated with the PRE-R-4 engine emits `self._total =
0` at _init_state line 28 while emitting the loop
verbatim at line 20. The fold never invalidates a name
a replayed loop or AugAssign mutates. A different
mechanism (init constant folding), not the prune: the
emitted loop and the stripped append were both correct.
The mixed arm was reshaped to accumulate into the field
directly so the arm isolates the prune; the fold defect
is named here for the addendum's remainder.

## Fixture (new, /tmp/r4fix)

- **constr** (Scoreboard's shape, minimal): a callee
  array built by nested comprehension, a constraint list
  built in nested loops over `s.getReg[gi][gs]`, a guard
  If, and a live store after the chain. Baseline: clean
  generation, residue present, build fails `has no
  attribute 'getReg'`. Post-R-4: no residue, the live
  store survives, build PASS, differential PASS.
- **mixed** (the sub-statement case): a live loop that
  accumulates into a field and appends to a constraint
  list. Baseline: build fails `name 'M' is not defined`.
  Post-R-4: the loop and the accumulation are kept, the
  append is stripped from the emitted copy, build PASS,
  differential PASS.

## Outcomes and verification

- **run_builds.py (full run)**: BUILD PASS set identical
  to envdbg — 9 of 13 in-tree roots + demo. Fails:
  Scoreboard (first error changed to the successor
  above), RAS (`no module named 'RASOpType'`, engine
  :1279 → :1275 — the same error, shifted by the shell
  removal below), ITLB ((c) `expected iterable
  expression`, unchanged), MMU (`_make_entry` at
  engine:803, unchanged). Every row reconciled by
  re-attempt (ITLB/MMU re-run individually after the
  main run's tail cut their rows off).
- **Sweep** (/tmp/cl_sweep_r4 vs /tmp/cl_sweep_envdbg,
  direct report comparison): problems **974 → 974**,
  warnings **166 → 166**, clean roots **13 → 13**,
  clean set identical. Exactly one report differs:
  IQCL, where two `up_process` listing lines swap order
  (branch_iq / float_iq) with identical counts — the
  documented listing-permutation class.
- **Clean-engine identity**, itemized: BYTE-IDENTICAL —
  FreeList, ITLB, MMU, StoreSet, Tlbi (5).
  PERMUTATION-ONLY — CacheCtrl, ViolationSink (2;
  CacheCtrl's fields.json differs only in block_ids,
  up_once_drain/up_once_cmd swapped). Scoreboard —
  the prune only, fields.json identical. FTQ, RAS,
  StorageManager, StorageManagerCL, BTB — each −4
  lines: a no-op guarded-sink shell pruned whole (the
  embedded SM plan's `if self._cfg_enable_peek_port:
  pass / else: pass` in FTQ/RAS/SM/SMCL; BTB's own
  `for _b in range(self._cfg_num_banks): pass / else:
  pass` bank loop) plus the proven permutation class
  (block emission order, block_ids, SCHED_UPDATE order;
  SMCL's fields.json content-identical, the alias's
  differing only in block_ids).
- **Regression fixtures**: c4–c7, m3, m4, ifa2, t1,
  ext3, cfg, sib, t2a, t2b, g, bl1, bl2, bl3, r0, r1,
  r3 — all PASS incl. negatives, unmodified (the few
  "fail" greps are the negative arms' own self-check
  texts: "traceback: absent", "failure expected").
  pairfix via its per-stage runner: all four arm
  reports identical to the r0-tagged reports, pairtop
  build + differential PASS. r4fix as above.
- **Demo**: engine byte-identical to the envdbg-era
  copy, build PASS, differential PASS (79, 5) via the
  current-ABI harness (/tmp/demo_diff_r0.py pattern;
  the repo's accum_tb_engine.py predates the ABI).
- **FTQ**: builds, differential PASS.
- **Battery NOT run** — translator-only, no model
  files touched (stated per the brief's bar). Working
  tree: the only repo file this stage wrote is
  gen_engine.py (the pymtl3 submodule's EQUIV_PLAN.md /
  equiv/ dirt predates the stage and is the equivalence
  program's).

## WBCHK addendum (2026-12-04)

The env-debug removal's one class-(v) exception is removed at
the user's ruling ("Remove the WBCHK block too — it's never
set in tests either"): write_back_cl.py's PYO3_LSQ_WBCHK gated
block — the guard, the fused `_next_fu_fallback_hits`
increment, the "strict" mode's AssertionError, and the print —
plus the counter field and its reset line (3 sites; census
zero tree-wide afterward). Model file only; gen_engine
untouched (695d0b84…). Verified: checker multiset identical
(line-normalized), WriteBack 101 passed, full battery
3,510 / 0 / 3, sweep 974 / 166 / 13 clean unchanged vs R-4
(WriteBackCL's report differs only by line shifts; all 13
clean engines byte-identical), run_builds 9 of 13 + demo
unchanged, demo + FTQ differentials PASS. Detail:
envdbg_record.md addendum.

## R-5 (2026-12-04) — the MMU chain; the addendum is COMPLETE

The sixth and final addendum stage. gen_engine 695d0b84… →
2324e976…. All three links of BL-4's MMU chain dispositioned;
NO model file changed (the priced model arm was not taken —
see (f2)); the battery and cl_checker were therefore not
run, per the translator-only bar.

- **(f1) Init-emission helper name — LANDED, translator.**
  `_emit_init_stmt` built its Rewriter without inf/home, so
  the mh_ module-helper arm (which body emission uses) could
  never fire in init replay; the two sub-construction
  binding-expression sites had the same gap. All three now
  pass `inf`/`home`. Tree-wide census (AST scan of all 13
  clean engines' `_init_state` for bare helper calls): MMUCL
  was the ONLY root with the shape — `_make_entry` ×2, now
  `mh_mmu_cl__make_entry()`. Safety: every env-gated Rewriter
  arm still checks `env is None`; init mode never seeds env.
- **(f2) The tuple mirror default — LANDED, translator;
  the model arm was NOT taken, two probe-proven reasons.**
  (1) As sketched it is illegal Python at the site: mmu_cl.py
  has no deferred annotations, the venv evaluates annotations
  eagerly (3.12.3), and `_QueuedMiss` is defined AFTER
  `_WalkState` — a bare `Tuple[_QueuedMiss]` raises NameError
  at import (micro-probe verified); a quoted annotation
  classifies UNKNOWN and would drop the field. (2) Codon has
  NO variable-length tuple type at all (probes p1–p6:
  `Tuple[Q] = ()`, `Tuple[str] = ()` fail exactly as
  `Tuple[int]` did; `Tuple[Q]()` is a fixed 1-tuple
  constructor; `Tuple[T,...]` is rejected) — the defect is
  the REPRESENTATION, not the element type or default text.
  The translator half: bare-tuple dataclass fields (declared
  type exactly `("tuple",(UNKNOWN,))`) harvest an element
  type from the model's own writes (tuple literals, `+`
  tuple-literal operands, `tuple(<list>)`; literal elements
  unwrap one Optional layer — the coalescing shape; conflicts
  poison the field). A field with complete evidence is
  re-represented as `List[et]` (mirror sentinel parameter +
  `[]` body default per BL-2 M1; fields.json unchanged —
  verified byte-identical for MMU); stored values are
  rewritten (tuple literal → list literal, `tuple(x)` → x),
  and an Optional[et]-typed literal element is hoisted into
  a typed temporary (`_r5uw<N>: <et> = <elt>`) ahead of the
  assignment — Codon narrows at an annotated assignment but
  never into a list literal or a conditional expression
  (probes p8–p13, q1–q8). Element types verified against the
  model's usage: waiters = _QueuedMiss, ad_targets = str —
  BL-4's sketch was right. Zero in-place mutations of either
  field exist, so the list representation is safe. Blast
  radius: a tree-wide census finds EXACTLY two bare-tuple
  dataclass fields in the tree — these two.
- **(f3) MOOT, verified.** The env-debug removal deleted
  MMU's os.environ sites wholesale (grep of current
  mmu_cl.py: zero hits for os.environ / PYO3_MMU_INVARIANT /
  _assert_single_hit). Nothing to land.
- **Outcome for MMU's build**: (f1)+(f2) clear completely —
  MMU's engine now builds down to a NAMED SUCCESSOR, not
  absorbed: the export-ABI wrapper flattens MMUFence.form
  (declared str, mmu_ifc.py) to an int parameter and passes
  it positionally into the str-typed mirror constructor
  (`no function 'MMUFence.__init__' with arguments
  (MMUFence, int, MMUFenceScope)`, the ONLY error in MMU's
  final build). A probe chain patching probe copies of the
  engine textually walked FIVE further pre-existing latent
  defects behind it, each byte-identical at baseline, none
  in this stage's scope: (i) mmu_pl2_resp / mmu_pl2_ad_resp
  parameter typing (Type-ful CalleeIfcCL def-methods whose
  parameter is evidenced only by an append into a typed list
  field keep the default int; exactly 2 instances); (ii)
  `_plan_l1_fill`'s `combined: int` vs the bool field;
  (iii) `_finish_walk_fault_into`'s swapped parameter types
  (mem_fault: _WalkState for bool, addr2: bool for int);
  (iv) the module dict constant `_SIZE_SHIFT` never
  materialized in the engine (12 body sites); (v)
  `_plan_l1_fill`'s OrderedDict/entry_proto construction
  (dict-returning helper machinery). The probe chain stopped
  at (v); the chain's full depth is unknown.
- **Fixture** (whss5 /tmp/r5fix, local r5fix/): bag arm —
  baseline reproduces both defects (bare helper in
  _init_state, `Tuple[int] = ()` mirror, build fails on the
  bare name); post-R-5: mh_ name, `List[Item]`/`List[str]`
  mirror, hoisted unwrap at the concat, build rc=0,
  differential PASS over the coalescing/tag/slice sequence.
  Conflict arm (negative): conflicting element evidence
  poisons — report and mirror byte-identical to baseline.
- **Verification**: sweep /tmp/cl_sweep_r5 by DIRECT report
  comparison vs /tmp/cl_sweep_wbchk — problems 974,
  warnings 166, clean roots 13, per-root counts identical,
  clean sets equal. Clean engines: 8 of 13 byte-identical;
  BTB/RAS/FTQ/ViolationSink pure schedule permutation
  (canonical multiset identical); MMU's diff itemized as
  exactly the (f1)+(f2) mechanism + one schedule permutation.
  run_builds: BUILD PASS 9 of 13 + demo, unchanged; the only
  row delta is MMU's first error (_make_entry → the
  MMUFence item); the other fails are the standing named
  items (ITLB (c), RAS RASOpType, Scoreboard
  SBSetProducerReq). Demo engine byte-identical, DEMO PASS
  (79, 5). FTQ builds + FTQ DIFFERENTIAL PASS (engine
  rebuilt from the r5 sweep output). Regression fixtures
  c4–c7, m3, m4, ifa2, t1, ext3, cfg, sib, t2a, t2b,
  pairfix (all four arm reports identical; pairtop engine
  identical, build + differential PASS), g, bl1, bl2, bl3,
  r0, r1, r3, r4 — all PASS incl. negatives, unmodified.
  Detail: r5_record.md.

**The build-layer addendum R-0 → R-5 is thereby COMPLETE.**
Named residue for a future pose: RASOpType enum item (RAS);
Scoreboard's SBSetProducerReq payload-harvest successor
(R-4); R-4's init constant-fold defect; ITLB (c)
indexed-extraction (priced in BL-4, never staged); and the
MMU successor chain above, headed by the MMUFence export-ABI
str-field flattening.

## REM-1 (2026-12-04) — remainder stage 1: mechanism O, the `_init_env` constant fold

First stage of the remainder program (13 mechanisms priced
in remainder_pricing.md; user ruled the 7-stage program
with H as the model-side split and L as the translator
fold). Translator only: gen_engine.py `2324e976…` →
`63e2aead…` (+112/−0; backup /tmp/gen_engine_pre_rem1.py).
No model files changed, UNCOMMITTED. This closes the
"R-4's init constant-fold defect" residue named above.

- **Defect**: `_emit_init_stmt`'s constant fold tracked
  `_init_env` only through the top-level Assigns it folded
  itself; a name mutated inside a replayed For/While body or
  by an AugAssign was never invalidated, so a loop-mutated
  local's PRE-loop value could be folded into its post-loop
  store (a silent wrong value). Census re-verified: exactly
  2 carriers — BimodalV2CL/GshareV2CL `_cfg_bank_bits` (the
  halving loop), both generation-refused today, so no engine
  carried the wrong text; the defect was latent. A
  diagnostic probe (gate bypassed, partial emission dumped)
  shows both carriers' baseline fragments at cfg_num_banks=2
  ending `self._cfg_bank_bits = 0` after the verbatim loop
  (correct: 1); post-fix both read
  `self._cfg_bank_bits = bank_bits`.
- **What landed**: at the fold's choke point
  (`_emit_init_stmt` :11557-11577), every name the emitted
  statement binds — computed by the new `_init_bound_names`
  (:12320): Store/Del names at any nesting, handler/import/
  match bindings, nested def/class names; nested scopes not
  descended into, comprehension targets excluded (no leak),
  comprehension walruses collected — is popped from
  `_init_env`, except a name this statement's own tracked
  Assign fold (or Name-copy) re-establishes for its direct
  Name targets. The statement's own RHS still folds against
  the pre-statement env. After each replayed statement the
  env maps a name only if the fold has tracked its exact
  value through every statement so far.
- **Fixture** (new, /tmp/rem1fix): fold arm (the r4fix
  mixedold shape) and carrier arm (the halving loop
  verbatim) — baseline differentials FAIL (6 vs 0; 1 vs 0),
  post-fix PASS with verbatim stores; invar negative arm —
  a loop-invariant local still folds (`self._x = 7` in text,
  7=7) while its loop-mutated control goes verbatim.
- **Verification**: all 13 clean roots regenerated with the
  pre-REM-1 engine vs the rem1 sweep — 9 byte-identical, 4
  permutation-only (CacheCtrl, FTQ, ViolationSink, RAS;
  line multisets identical modulo SCHED phase lines with
  identical id multisets); zero content change. (MMU's
  delta vs the older wbchk sweep is R-5's (f2) change,
  already recorded; against the pre-stage engine MMU is
  byte-identical.) Demo byte-identical + PASS (79, 5); FTQ
  permutation-only, builds, DIFFERENTIAL PASS. run_builds:
  9 of 13 + demo, table unchanged (fails at the standing
  first errors: ITLB (c), MMU MMUFence, RAS RASOpType,
  Scoreboard SBSetProducerReq). Sweep by direct comparison
  vs wbchk: problems 974, warnings 166, clean roots 13 —
  identical; the only differing report is IQCL
  (line-multiset identical, the documented listing swap);
  Bimodal/Gshare reports byte-identical (fragments
  corrected, refusals stand). Regression fixtures c4–c7,
  m3, m4, ifa2, t1, ext3, cfg, sib, t2a, t2b, pairfix
  (reports identical to r0; pairtop differential PASS), g,
  bl1, bl2, bl3, r0, r1, r3, r4, r5 — all PASS incl.
  negatives, unmodified. Battery not run (translator-only).
  Detail: rem1_record.md.
- **REM-2 (remainder stage 2: mechanisms B+I+J, the
  harvest-evidence family) LANDED + VERIFIED 2026-12-04**
  (gen_engine 63e2aead… → 49608653…, translator only,
  UNCOMMITTED; backup /tmp/gen_engine_pre_rem2.py).
  Diagnosis: I+J are ONE defect — receiver-pairing
  misalignment. _sig excludes a leading receiver (s/self)
  from arg slots, but process_body (offset only for
  dataclass bodies), _record_args' keyword placement,
  _structural_pass, _arg_use_pass, _forward_callee_sig
  ×6, _check_duck_sigs' plan candidates, and
  Rewriter.begin_body paired name lists INCLUDING the
  receiver with those slots: _resp_code's body read req
  through is_i's bool slot and poisoned the fault-code
  trio (I); mem_fault=True landed in addr2's slot and
  nxt's accesses on mem_fault's (J). NOT mechanism C's
  unify line (no shared line; C untouched). Fix:
  caller-side pairing flags (module_sigs are full-length
  and a helper's first param may be a plain value named
  s, so no blanket name-drop; _arg_names' drop is
  conditioned on the name being s/self); the receiver
  local binds ("component", plan.key). B separately:
  append evidence was never harvested for params —
  _append_landings (append/insert/extend into declared
  list fields) fills still-UNKNOWN slots in
  _arg_use_pass, below call evidence and assignment
  landings; _check_append_evidence refuses generation
  when call evidence and a declared field element type
  disagree (never a silent pick). MMU: pl2 resp methods
  typed MMUPL2Resp/MMUADResp with flattened exports,
  trio Optional[TranslateReq], _finish_walk_fault_into
  row corrected (+ a fourth shifted signature found by
  the census: _plan_l1_fill combined int→bool); build
  advances to engine:18425 MMUFence.__init__ —
  mechanism A (stage 4). The disagreement rule fired
  6× in-tree (fu_complete/direct_complete 'bundle' in
  IEW, WriteBack, O3Core — genuine latent
  inconsistencies, named in the record, not suppressed).
  Fixture rem2fix: append/fault/shift arms reproduce the
  census shapes at baseline, build + differential PASS
  post-fix; J negative arm (module-helper row) engine
  BYTE-IDENTICAL; conflict arm refused with the named
  ERROR. Verification: run_builds 9 of 13 + demo PASS,
  table unchanged (fails: MMU at A; ITLB, RAS, Scoreboard
  at standing errors); SimpleIndirectPredictorCL newly
  generation-clean (14th root), first build error named
  (nested-list init seed `[0] * n`, not a B/I/J shape,
  disposition open). Clean engines: 10 byte-identical,
  BTB + RAS SCHED-permutation only, MMU itemized; demo
  byte-identical + PASS (79, 5); FTQ byte-identical +
  DIFFERENTIAL PASS. Sweep by direct comparison vs
  rem1: problems 974 → 950 (−30 field-type ERRORs
  resolved downstream, +6 append-evidence firings),
  warnings 166 → 169 (+3 Gshare duck-coverage from the
  corrected pairing), clean roots 13 → 14. Regression
  fixtures c4–c7, m3, m4, ifa2, t1, ext3, cfg, sib,
  t2a, t2b, pairfix (all arms), g, bl1, bl2, bl3, r0,
  r1, r3, r4, r5, rem1 — all PASS incl. negatives,
  unmodified. Battery not run (translator-only).
  Detail: rem2_record.md.
- **REM-3 (remainder stage 3: mechanism K,
  duck-evidence resolution) LANDED + VERIFIED
  2026-12-04** (gen_engine 49608653… → 1076e461…,
  translator only, UNCOMMITTED; backup
  /tmp/gen_engine_pre_rem3.py). Diagnosis re-derived:
  K is three defects. (1) No stored-field evidence
  reaches helper parameters: Scoreboard's element
  signatures (setReg ×24, setRegSquash ×16, unsetReg
  ×16) carried the structural pass's smallest-covering
  pick SBSetProducerReq for access {flat_index}, while
  the values are stored into SBSetSquashReq.phys_reg /
  SBSetReq.phys_reg, both declared PhysRegId — a
  dataclass-field store through a local was invisible
  to _arg_use_pass, and _wb_place carried the
  unresolved duck. First build error re-verified at
  engine:1301 (the store itself). (2) _wb_place's
  flat_index was PhysRegId via a process_body
  3-iteration locals-carry artifact: _wb_set_req_method
  rebinds phys_reg mid-body, and iteration 2 re-read
  flat from the post-rebind value (record probe:
  (PhysRegId, PhysRegId) ×960 artifact records against
  (SBSetProducerReq, int) ×8640 genuine). (3) Container
  evidence could not form a duck: MMU _lru_victim's
  List[_TLBEntry] / List[_MMUTCEntry] evidence unified
  to UNKNOWN and first-wins pinned List[_TLBEntry];
  Optional[duck] params emitted as fictitious
  Optional[int] (codon_type has no duck arm). Fix,
  precedence stated once — declared stored-field type
  > duck merge > structural representative; a concrete
  call-evidenced type is NOT displaced (disagreement =
  named ERROR, the _check_append_evidence rule one
  source over; resolution flows one way only, the
  field is never re-typed): a _field_landing_pass
  before _structural_pass (source-ordered walk;
  dataclass-registry declared types, component fields,
  list elements; forwarding inheritance along
  bare-name/s.<name>/subcomponent edges; worthiness
  gate — NONE_T and unsettled declared types are not
  evidence, MMU's _pending_dreq stays _arg_use_pass's
  as at baseline; conflict distinctness judged after
  the Optional strip — PL2CacheCL's int vs
  Optional[int] false firing fixed in-stage);
  process_body parameter re-seeding at iterations 2–3
  (non-parameter locals keep carried values);
  _duck_merge recursing into list elements +
  _check_duck_sigs generic-duck arm over element
  accesses (R-3 calibration kept) + _param_ann ""
  for any duck-carrying type. Outcome: ScoreboardCL
  BUILDS — run_builds 10 of 14 + demo (rises by
  exactly Scoreboard; root set is 14 since REM-2,
  SIP a standing row failing at its named-open
  engine:1143). Scoreboard census: SBSetProducerReq
  sig lines 92 → 33 (setReg ×24, setRegSquash ×16,
  unsetReg ×16, _wb_place, _cal_ ×3 → PhysRegId;
  wrapper constructions 88 → 32); the residue is
  getReg ×32 + _cal_getReg, which has NO stored-field
  flow (no landing, no forwarding, no in-tree
  callers) — K's rule does not reach it, its body
  reads only .flat_index, and the build passes with
  it standing; named on record, not absorbed. MMU:
  _lru_victim resolves (entries unannotated,
  List[duck]); _regime/_miss_key emit unannotated
  instead of Optional[int] (H's split still stage
  7's); build advances to engine:18425 — mechanism
  A (stage 4). Duck census: resolved via stored-field
  evidence = _wb_place's duck (the only true duck in
  a clean root); all 92 duck-coverage warnings across
  8 refused roots stand with identical messages
  (genuine ducks); zero duck ERRORs, zero landing
  ERRORs in-tree. Fixture rem3fix: land arm baseline
  reproduces both census shapes ('Wrong' does not
  match 'Right'; _place's flat_index: Right poison)
  → post-fix build + differential PASS (42, 9, 9);
  con arm refused with the named disagreement ERROR
  (baseline generated and failed its build); vec arm
  List[EntA] pin → unannotated, build + differential
  PASS (2, 1). Verification: sweep by direct
  comparison vs rem2 — problems 950 → 950, warnings
  169 → 169, clean roots 14 → 14, ZERO deltas.
  Clean engines: 5 byte-identical (FreeList, SM ×2,
  StoreSet, Tlbi), 4 permutation-only (CacheCtrl,
  ViolationSink, ITLB, SIP), BTB/FTQ/RAS
  SCHED_UPDATE-line only (same entry multiset), MMU
  3 signature lines (all K), Scoreboard the flagship
  change. Demo byte-identical + PASS (79, 5); FTQ
  builds + DIFFERENTIAL PASS. Regression fixtures
  c4–c7, m3, m4, ifa2, t1, ext3, cfg, sib, t2a, t2b,
  pairfix (all arms), g, bl1, bl2, bl3, r0, r1, r3,
  r4, r5, rem1, rem2, rem3 — all PASS incl.
  negatives, unmodified. Battery not run
  (translator-only). Detail: rem3_record.md.
- **REM-4 (remainder stage 4: mechanisms A+D+M+N)
  LANDED + VERIFIED 2026-12-04** (gen_engine
  1076e461… → da54bcf8…, translator only,
  UNCOMMITTED; backup /tmp/gen_engine_pre_rem4.py).
  A — str fields cross the int-only export ABI as
  intern codes: Translator.str_intern harvests each
  str dataclass field's closed value set (default +
  assignments/constructions/comparisons, through a
  carrier fixpoint per body group; a bare local
  named for the field collects literals but never
  opens), the wrapper reconstructs
  INTERN_<Dc>_<field>[code] from the emitted table,
  and the export check (root interfaces + aliases)
  refuses an open set or an unanchored str leaf by
  name. MMU's sets are exactly the census sets
  (form {hfence.gvma, hfence.vvma, sfence.vma},
  cmd {atom_w, ld, st}). D — referenced module
  dict/set constants with homogeneous foldable
  scalar content are materialized once as mc_
  definitions and references rewritten (MMU's
  _SIZE_SHIFT/_SIZE_LEVEL). M — helper
  reachability also seeds from bare Load Names and
  from construct statements + binding expressions,
  and visit_Name rewrites value-position names to
  mh_ (RAS's and SIP's _ckpt_entry sites). N —
  _param_type's expr arm types a callable delivery
  by the delivered value's product (Optional when
  the default is None), and _rem4_factory_rebind
  re-points a provably-dead None-guard rebind at
  lambda: <Entry>(); RAS/SIP embedded-SM end-state
  matches the census's predicted text exactly.
  Outcomes: run_builds BUILD PASS 10 of 14 + demo
  (set unchanged); MMU's first error advances past
  A+D to engine:1541 — mechanism E (stage 6);
  RAS's first error stays RASOpType/L (:1279), and
  the new RAS engine with only the L stand-in
  compiles in full (probe, rc=0 — RAS's chain is
  exactly L). Sweep by direct comparison vs rem3:
  problems 950 → 952, warnings 169 → 169, clean
  roots 14 → 14; the ONLY message deltas tree-wide
  are +1 SQStoreCL (insert) and +1 LSQParentCL
  (insert_store) — the A audit refusing the bare
  str argument amo_op, silently an int at baseline.
  Clean engines: 7 byte-identical, 4
  permutation-only, 3 substantive by mechanism
  (MMU A+D, RAS M+N, SIP M+N — all non-building).
  Two defects in the new code were found by the
  stage's own verification and fixed in-stage (an
  alias-unpack crash that truncated four roots'
  scans — its fake −115 was caught by direct
  comparison and never reported; the rebind
  transform's callable-shape/orelse misreads,
  caught by the fixture). Fixture rem4fix: A/D/M/N
  arms build + differential PASS, A negative
  refused with the named open-set problem, N
  standalone engine byte-identical. Demo
  byte-identical + PASS (79, 5); FTQ
  byte-identical + differential PASS. Regression
  fixtures c4–c7, m3, m4, ifa2, t1, ext3, cfg, sib,
  t2a, t2b, pairfix (all arms), g, bl1, bl2, bl3,
  r0, r1, r3, r4, r5, rem1, rem2, rem3 — all PASS
  incl. negatives, unmodified. Battery not run
  (translator-only). Detail: rem4_record.md.
- **REM-5 (remainder stage 5: mechanism C)
  LANDED + VERIFIED 2026-12-04** (gen_engine
  da54bcf8… → 5368e9a6…, +51/−0, translator only,
  UNCOMMITTED; backup /tmp/gen_engine_pre_rem5.py).
  The priced safe form — declared-field-type wins
  at storage sites, unify untouched — implemented
  at the ONE site where a declared dataclass field
  type merges with unify evidence:
  `_refine_dc_field` now repairs its unify result
  through `_declared_wins` (bool↔int scalar leaves
  repaired against the declaration, descending
  list/tuple/dict/Optional in step; all other
  widenings preserved). The stage's storage-site
  census: component plan.field_types never merge
  declared annotations, and REM-3's landing pass
  only reads dc.fields — construction args,
  attribute writes, duck-member writes and
  list-appends into a dataclass field all funnel
  through the one function. Instance 1
  (_TLBEntry.combined/.user) was ALREADY resolved
  by REM-2 (J) + REM-3 (K): the current MMU engine
  carries both fields bool and a whole-dataclass
  model-vs-engine comparison shows zero bool/int
  divergences; the guard is its standing
  protection, fixture-pinned. Instance 2
  (_L2FillRow.user) is NOT resolved by the priced
  form and the stop condition is honored: the
  field is DECLARED int in the model (mmu_cl.py
  :459) while every producer (user=nxt.leaf_user,
  :2291/:2329/:2409) and consumer (_state_l2_user:
  List[List[bool]], :3325) is bool — a model
  cross-declaration inconsistency the census walk
  had patched textually (flow-wins), which the
  priced form is not. Two resolutions priced in
  the record for a new pose: (i) the model-side
  1-line annotation int → bool; (ii) a translator
  field-flow resolution for stored fields
  (against REM-3's stored-shapes calibration).
  It stays latent behind E; MMU's first error is
  unchanged at engine:1541 (E, stage 6). Codon
  facts probed: no implicit bool↔int conversion
  at call/construction boundaries in either
  direction; int → bool is accepted only at an
  attribute assignment. Fixture rem5fix: the
  poison arrives via a harvested-but-never-
  realized dataclass method (DeadRec.poison) —
  baseline flag: int + build FAIL, post-fix
  flag: bool + build/differential PASS incl. the
  count=7 store; bool-only negative arm
  byte-identical. FULL GATE (this stage's
  condition): run_builds 10 of 14 + demo, all
  rows unchanged; sweep 952/169/14 with ZERO of
  56 reports differing; clean engines 6
  byte-identical + 8 permutation-only (hunk
  multiset + fields block_ids/schedules walks);
  demo byte-identical + PASS (79, 5); FTQ build
  + differential PASS; regression fixtures
  c4–c7, m3, m4, ifa2, t1, ext3, cfg, sib, t2a,
  t2b, pairfix (all arms), g, bl1, bl2, bl3, r0,
  r1, r3, r4, r5, rem1, rem2, rem3, rem4 — all
  PASS incl. negatives, unmodified. Battery not
  run (translator-only). Detail: rem5_record.md.
- **REM-6 (remainder stage 6: mechanisms F+G+E)
  LANDED + VERIFIED 2026-12-04** (gen_engine
  5368e9a6… → 99e0131b…, +1264/−0, translator
  additive only, UNCOMMITTED; backup
  /tmp/gen_engine_pre_rem6.py; plus ONE model
  line — the REM-5 pose resolved model-side by
  the user's in-flight ruling: mmu_cl.py:459
  `_L2FillRow.user: int → bool`). F — guarded
  unpack: the Rewriter tracks `x is not None`
  guards (poisoned by any overlapping store) and
  emits a guarded Optional[Tuple] unpack as
  per-element indexed extractions, the form
  Codon narrows. Sites: ITLB ×1 (its blocker),
  MMU ×2, SIP ×3 (unenumerated by the census,
  same shape); ICache/CSRFile family covered
  when their trees generate. Fixture finding:
  the failing shape is the _unpack-helper route,
  taken for DATACLASS elements — a scalar-only
  tuple unpacks directly and Codon narrows it.
  G — tuple-return Optional elements: an
  Inference pass de-Optional's a candidate's
  return (sentinel zeros at None positions,
  producers only, NO caller edits) iff the
  sentinel shape is zero-safe (scalars / tuples
  of scalars), every return is a literal or an
  in-group forward, every call site destructures
  or forwards in-group, and a per-body UNION
  observability scan (multi-site bodies rebind
  the same names — MMU's walker ×5) proves no
  derived use can tell None from the sentinel;
  call arguments are judged interprocedurally
  against declared dataclass field types with
  callee-body recursion. Refusal is a named
  ERROR problem. Converted: ITLB's parse pair,
  MMU's three parse functions. The one in-tree
  refusal is a TRUE positive: BAC's
  _squash_bound None ("whole anchor row kept")
  is load-bearing across a child CallerIfcCL —
  +1 problem × the 3 roots containing BACV2,
  all already refused. **ITLBCL BUILDS —
  run_builds 11 of 14 + demo**; RAS :1279 (L)
  and SIP :1147 (named-open) unchanged. E —
  STOPPED on the brief's own condition: the
  census's dead-code claim is WRONG —
  entry_proto is live test surface
  (o3-block-tests/MMU/test_mmu_overlap.py:93
  calls plan["entry_proto"]; the model's
  comment says "for tests"); mmu_cl.py NOT
  edited there, so MMU's first error REMAINS E
  at engine:1541 (OrderedDict/entry_proto),
  and E needs a disposition of its own
  (translator record-synthesis for dict
  returns, or a test-preserving model edit —
  unpriced, unposed). The user fix: engine
  carries _L2FillRow.user: bool; the census
  walk's List[bool] setitem is resolved at the
  source. MMU probe (E stood in textually on a
  copy): the build advances past F/G/user to
  exactly H — engine:1192, _regime realizing
  'TranslateReq' has no attribute 'itlb_req_v'
  — so MMU's remaining chain is E (stopped) →
  H (stage 7) → end. Model-file bar for the
  annotation: cl_checker BYTE-IDENTICAL under
  an int↔bool flip-test; MMU block tests 106
  passed (incl. the E-stop witness test,
  untouched). Sweep (direct comparison):
  problems 952 → 955 (the +3 is the one BAC
  G-problem × 3 roots), warnings 169, clean
  roots 14; IQCL text/order only. Clean
  engines: 9 byte-identical, 2 permutation-
  only (CacheCtrl, FTQ), 3 substantive by
  mechanism (ITLB, MMU, SIP). Demo
  byte-identical + PASS (79, 5); FTQ build +
  differential PASS (SCHED permutation line
  only). Fixtures: all prior PASS incl.
  negatives + pairfix (own driver; stage-local
  delta permutation only) + new rem6fix (F arm
  baseline build fails "expected iterable
  expression" → PASS + differential; G arm
  baseline build fails → PASS + differential;
  G negative arm generation REFUSED with the
  named problem). Battery not run beyond the
  MMU dir (brief's bar). Detail:
  rem6_record.md.
- **REM-7 (remainder stage 7: mechanisms H+L)
  LANDED + VERIFIED 2026-12-04 — REMAINDER
  PROGRAM COMPLETE** (gen_engine 99e0131b… →
  57e63183…, +24/−0, translator additive only,
  UNCOMMITTED; backup /tmp/gen_engine_pre_rem7.py;
  plus the H split in mmu_cl.py only, +61/−33).
  L — plain-Enum fold: _try_fold unwraps an
  Enum-member result to its value and judges it
  by the same scalar arms; RASOpType.SQUASH_TO /
  COMMIT fold to 2 / 3 into the List[int]
  consumers, the model's declaration unchanged.
  Census: five plain Enums tree-wide (RASOpType;
  fu_pool Cluster; interface MemUopType, CboType,
  MemoryType) — the arm covers the rest when
  their trees generate. COMPOSITION GUARD
  (caught by this stage's own verification,
  fixed in-stage): the arm alone folded the
  INNER member of CacheCtrl's CboType.INVAL.value
  first, leaving (1 .value, 2 .value, 3 .value)
  and a CacheCtrl BUILD FAIL; visit_Attribute
  now tries the fold on the un-descended node
  first (the same fold baseline performs on the
  intact chain), and CacheCtrl's engine is
  byte-identical to REM-6's again. H — the
  model-side split as ruled: _regime →
  _regime_i/_regime_d, _miss_key →
  _miss_key_i/_miss_key_d (branch bodies and
  shared tails verbatim; the internal
  pass-through resolves per variant; all ten
  call sites passed literal flags, re-pointed).
  Engine: _regime_i(req: Optional[ITLBReq]),
  _regime_d(req: Optional[TranslateReq]) —
  concretely typed, no duck emission; the 18
  duck-coverage warnings on the two helpers
  retire. E-probe (REM-6's technique): the new
  MMU engine with ONLY E stood in compiles in
  full (rc=0, 544,856 B) — MMU's chain is
  E → end; MMU does NOT flip this stage (E is
  dispositioned separately). Model-file bar:
  checker identical modulo line numbers (234
  lines both); MMU block tests 106 passed;
  no new test (split is verbatim; both
  discriminants exercised by the existing
  I-side and D-side suites). run_builds:
  BUILD PASS 12 of 14 + demo (RAS flips;
  fails: MMU at E :1550, SIP at :1147
  named-open). Sweep (direct comparison):
  problems 955 → 955, warnings 169 → 151
  (−18, all H's retirements), clean roots 14;
  IQCL text/order only. Clean engines: 9
  byte-identical, 2 permutation-only
  (ViolationSink, SIP), MMU +42/−33 (H) and
  RAS +2/−2 (L) substantive by mechanism,
  CacheCtrl byte-identical post-guard; all
  fields.json diffs confined to block_ids.
  Demo byte-identical + PASS (79, 5); FTQ
  build + differential PASS. Fixtures: all
  prior PASS incl. negatives + pairfix (own
  driver; reports identical to the rem5 set)
  + new rem7fix (baseline build fails "no
  module named 'OpKind'" → PASS +
  differential). Battery not run beyond the
  MMU dir (brief's bar). Residue: E's
  disposition still owed (MMU's sole blocker;
  with it, 13 of 14); the run_builds 900 s
  timeout ruling still rides (this stage's
  uncapped full-MMU probe compile completed
  under load; no run_builds MMU row timed
  out). Detail: rem7_record.md.
- **E (mechanism E, route (ii-b)) LANDED +
  VERIFIED 2026-12-04** (MODEL + TEST FILES
  ONLY, gen_engine UNTOUCHED at 57e63183…,
  UNCOMMITTED). The user ruled (ii-b) after
  the E pricing (e_pricing.md): hoist the
  entry_proto closure out of _plan_l1_fill
  into a private method _l1_entry_proto
  (verbatim body; it captured only s) and
  return the overlaps list directly. mmu_cl.py:
  closure hoisted, dict return → return
  overlaps, 4 call sites ov["overlaps"] → ov,
  comment updated to the new shape. Tests
  (access paths only, no assertion changes):
  test_mmu_overlap.py 9 plan["overlaps"] →
  plan + the one closure call →
  h.dut._l1_entry_proto(inner, 0, 1);
  test_mmu_faults_twostage.py 6 reads →
  plan/plan2. IN-LANDING CORRECTION to the
  pricing: its "no annotation needed" claim
  was wrong — the translator harvests the
  return annotation List[int] from the call
  sites' iteration evidence, contradicting
  the body's append evidence, and Codon
  refused at the return (gate run 1, MMU
  FAIL :1548). Fix model-side: the method
  now declares -> List[Tuple[int, _TLBEntry]]
  (+1 line; the translator reads declared
  annotations), reproducing probe B's proven
  engine form exactly. MMU's chain is
  CLOSED: uncapped direct build of the final
  engine rc=0, empty log, ELF 561,488 B
  (byte-size-identical to probe B's).
  run_builds gate run 2: 12 of 14 + demo
  PASS; SIP fails at its named-open :1147;
  MMU's row reads BUILD FAIL timeout at the
  gate's 900 s limit under the gate's own
  parallel load — the gate's generated MMU
  engine is line-multiset identical to the
  uncapped-built probe engine, so the build
  is proven and the gate row is a timeout
  artifact; the timeout ruling is the user's
  next grill item (run_builds.py unchanged).
  Sweep (direct comparison vs rem7): 955 /
  151 / 14 identical; MMU report delta = one
  warning's line shift; MMU engine itemized
  as E's shape + schedule permutation;
  _l1_entry_proto is not emitted (nothing
  in-engine calls it — test-facing only, as
  the closure was). Checker: mmu_cl.py + both
  test files identical to own baselines
  modulo line shifts and the 4 edited loops'
  R23 subject ('ov' for '<unknown>', count
  unchanged). MMU dir 106 passed (baseline,
  post-edit, final file). Demo byte-identical
  + PASS (79, 5); FTQ build + differential
  PASS (SCHED permutation only). All fixtures
  PASS incl. negatives + pairfix (own
  driver). Battery not run beyond the MMU
  dir. Detail: e_record.md.
- **run_builds TIMEOUT RULING (grill 2)
  LANDED + VERIFIED 2026-12-05** (run_builds.py
  only, md5 17e2baa1… → c03ec23e…, canonical +
  local mirror identical, UNCOMMITTED; backup
  /tmp/run_builds_pre_timeout.py; no model
  files, gen_engine untouched at 57e63183…).
  User ruled 2026-12-05 ("accept your
  recommendation"): a NAMED PER-ROOT BUDGET —
  BUILD_TIMEOUTS = {"MMUCL": 1800} overrides
  the --timeout default for MMU only; every
  other root keeps 900 s, the gate's
  hang-detector, unrelaxed. A timeout now
  reports the budget that applied ("timeout
  (>1800s budget)"), and an override row's
  PASS reports its measured build time;
  PASS/FAIL and exit semantics unchanged.
  Gate run (/tmp/cl_builds_timeout, elapsed
  1,271 s): BUILD PASS 13 of 14 clean roots
  + demo — MMUCL PASS, built in 1,101 s of
  its 1,800 s budget (ELF 561,488 B,
  byte-size-identical to the E landing's
  uncapped build); the only FAIL is SIP at
  its named-open engine:1147 (a real error,
  not a timeout). Every other row unchanged
  from the E landing's gate run 2 — the
  single delta is MMU flipping timeout →
  PASS. run_builds is now a pure regression
  gate for the 13 building roots. No sweep /
  fixtures / battery (gate tooling only).
  Detail: timeout_record.md.
- **SIP (route M) LANDED + VERIFIED
  2026-12-05** (model file ONLY:
  indirect_pred_cl.py md5 d53240bb… →
  27de5325…; gen_engine untouched at
  57e63183…; UNCOMMITTED). User ruled (M)
  2026-12-05. Both seed+fill bodies are
  replaced by the direct construction
  (route M as priced, probe D's engine
  form), delivered through a construct-
  local const_func helper
  (_make_target_cache_initial, the
  _make_lru_initial pattern): the priced
  literal comprehension form is checker-
  illegal here (R_FV12 at the construct
  init, R_FV04 in @update_ff, both
  unwaivable), append-built helpers trip
  R24, [None]-seed nested provable-fill
  helpers hit a translator fixpoint gap
  (the outer helper's payload is
  harvested from the inner helper's
  pre-reconciliation type and sticks),
  and kept fill loops poison the field
  type through the same gap — the full
  chain is in the record. Checker
  identical to baseline; BPredUnitV2 dir
  696 passed + 2 xfailed, exact baseline
  match; sweep 955/151/14 identical
  (deltas = SIP-embedding roots' line
  shifts only; SIP engine diff itemized
  as the seed shape + replay
  materialization + permutations).
  run_builds: BUILD PASS 14 of 14 clean
  roots + demo, fails 0 — the gate's
  first fully green run (MMU 979 s of
  its 1,800 s budget). Demo byte-
  identical + PASS (79, 5); FTQ build +
  differential PASS; all fixtures PASS
  incl. negatives + pairfix. Battery not
  run beyond the BPU dir. The last
  named-open build item closes.
  Detail: sip_record.md.

SQDIAG (2026-12-05; user ruled
"Delete the dead diag field pair from
sq_store"): the state-surface item
flagged in envdbg_record.md is closed.
sq_store_cl.py only (-7 lines): the
pair _next_diag_wb_wait_seq /
_next_diag_wb_wait_n — declarations
(with their dedicated comment block)
and the up_clear reset lines. Census
re-verified first: the pair occurred
only at init/reset in its own file,
zero live readers/writers tree-wide.
The sibling _diag_wb_hold pair and
_state_diag_cycle are untouched.
gen_engine untouched (57e63183...).
Checker identical to own baseline
(15 errors / 3 warnings; line shifts
only). Block dirs exact: SQStore 120,
LSQParent 273, LQCore 131. FULL
battery: 3,510 passed / 0 failed /
3 xfailed, the standing baseline.
Sweep 955 -> 951 problems, warnings
151, clean roots 14 — the entire
delta is the untypable-field ERROR
retiring in the 4 carrier roots
(SQStoreCL, LSQParentCL, IEWCL,
O3CoreCL); clean engines 13 byte-
identical + 1 permutation-only.
run_builds stays 14 of 14 + demo,
exit 0. Demo byte-identical + PASS
(79, 5); FTQ build + differential
PASS; all fixtures PASS incl.
negatives + pairfix.
Detail: sqdiag_record.md.
STAGE F (2026-12-05; user ruled (a),
the translator Name arm): _bind_kwarg
now gentime-classifies a bare-Name
factory by its resolved product —
_named_factory_dc resolves the name
in the site module to a module-level
function whose every Return calls
one mirror class with a DEFAULT
construction; the classification
reaches the plan key exactly as the
Lambda form's does. The three
ckpt_sram factories partition into
three plans (plain None-product,
StorageManagerCL__RASChkptEntry,
StorageManagerCL__IPredChkptEntry);
RAS/SIP engines convert from the
REM-4 N runtime form to the gentime
(FTQ) form. In-stage tightening
(rem4fix caught it): a mirror
construction carrying args/kwargs
disqualifies the factory — the
gentime fold emits a default
construction, so Entry(tag=3) is
not faithfully foldable and the
runtime form serves it instead.
gen_engine 57e63183... -> 09dd57f5...
(+56/-0), translator only.
Sweep: problems 951 unchanged,
warnings 151 -> 143 (exactly the 8
cfg_entry_factory warnings retire,
-2 in each BPU-tree root), clean
roots 14; engines 10 byte-identical,
2 permutation-only (footprint class,
phase-checked), RAS/SIP substantive
by the mechanism. run_builds 14 of
14 + demo PASS, exit 0 (MMU 1004s of
1800s). Demo byte-identical + PASS
(79, 5); FTQ build + differential
PASS; all fixtures PASS incl.
negatives + pairfix (its scalar-
product warning persists by design)
+ stageffix. Residue named: the
None-product plan's ('lambda', None)
capture hole and untypable payload
fields — stage F does not make BPU
generate. Battery not run
(translator-only). Detail:
stagef_record.md.
SEAM S-A (2026-12-05; seam program
stage 1, as priced in
seam_pricing.md): type the snapshot
channel. The three interface `inst`
fields (IQDispatchReq / IQIssueReq /
FUOperandReq) retype Any/object ->
Optional[InstSnapshot];
InstSnapshot.trigger_snapshot typed
List[TriggerData] from its element
census (CSRFile read_triggers
output; TriggerData moved into
inst_snapshot_ifc.py, csr_file_cl
imports it back); iq_cl.py's
hasattr(preq.inst, "seqnum") probe
-> the direct read. The pricing's
fields.json verification item FAILED
at baseline by probe: the mirror
carried `pyisa_inst: int = None`,
which Codon cannot realize - any
engine mirroring the snapshot would
fail to build - so the priced
translator contingency landed: the
codon_cl_python_only field-metadata
marker; DataclassInfo records it,
emit_dataclass and dc_leaves drop
marked fields, analysis keeps them
as UNKNOWN. gen_engine 09dd57f5...
-> df029eb7... (+44/-4); model
+48/-35 over 6 files. Sweep:
problems 951 -> 945 (exactly the iq
probe pair x3 roots: IEW 235->233,
IQ 32->30, O3Core 278->276),
warnings 143 unchanged, clean roots
14; engines 10 byte-identical, 4
permutation-only (footprint class).
Checker: all six files at own
baselines. Block dirs FUPool 63 /
Dispatch 50 / ReadOperand 43 /
IEW 113 at baseline; FULL battery
3,510 / 0 / 3 exactly. run_builds
14 of 14 + demo PASS, fails 0
(MMU 901s of 1800s). Demo
byte-identical + PASS (79, 5);
FTQ build + differential PASS;
all fixtures PASS incl. negatives
+ pairfix + stageffix + new safix
(guards the marker: baseline engine
leaks pyisa_inst and fails the
build; control arm pins unmarked
Any unchanged). FUPool's 34 seam
problems stand for S-B/S-D, as
priced. Detail: sa_record.md.

SEAM S-B (2026-12-05; seam program
stage 2, as priced in
seam_pricing.md): the flat
ComputeResult contract. NEW
o3/interfaces/compute_result_ifc.py
(594 lines): ComputeResult (24
fields, the abi union + the
pyisa-only vec fields vec_result /
eff_addrs / vec_store_data split
from the scalar store_data),
ExtractedResult (pyisa's 10
fields), and extract_results +
the 36 extractors ported once
from pyisa's phase_executor as a
category if/elif chain (executor
behavior governs where the stale
SystemPrivResult docstring
disagrees; dest_vals lengths
preserved exactly). Bridge
(static_isa.py): static_compute
builds ComputeResult from the abi
dict; new compute_result_from_
pyisa adapter + pyisa_compute
entry (owns the csr mirrors on
both paths). FUPool: 13
result-getattr + 2 hasattr ->
direct reads, extraction
unconditional via the dialect
module, the inline mirror block
deleted, the except arm's
SimpleNamespace -> ComputeResult
(identical kwargs; the try stays
for S-D), and the fast-path seed
pair via a const_func helper
(SIP pattern) - both fields land
List[Tuple[int, int]], both
field ERRORs retired. THE NAMED
BEHAVIOR CHANGE: ReadOperand's
fp_raw_read stamp, dead since
the isinstance ran pyisa classes
against a snapshot, converted to
the intent form (pyisa_class in
{Fmv_x_h, Fmv_x_w, Fmv_x_d});
verified CORRECT activation -
the FMV.X.H consumer arm
discriminates (marker ON raw
0x12345678, OFF canonical h-NaN
0x7E00) and the FULL battery is
exact with it live. Translator
UNCHANGED (md5 df029eb7...).
Sweep: problems 945 -> 750
(-195, all removals: FUPool
34 -> 1 - the try alone remains,
S-D's item; IEW 233 -> 170,
O3Core 276 -> 213; the six
ReadOperand roots 6 -> 0),
warnings 143 unchanged, clean
roots 14 -> 20. Engines of the
14 old clean roots: 8
byte-identical, 2 permutation-
only, 3 SCHED-line permutation
class, demo byte-identical +
PASS (79, 5); FTQ build +
differential PASS. Checker: all
touched files at own baselines.
Block dirs FUPool 63 / Dispatch
50 / ReadOperand 43 / IEW 113;
FULL battery 3,510 / 0 / 3
exactly. New fixture sbfix:
contract consumption generates
0 problems, builds, compiled
differential PASS, plus the
round-trip arm (pyisa compute ->
contract -> dialect extract ==
pyisa extract: 15 real insts,
static arm, fault arm, 42
synthetic category cases, fp
arms) ALL PASS. All standing
fixtures PASS incl. negatives.
EXPOSED, NOT CAUSED: the six
new ReadOperand roots fail
run_builds ('int' object has no
attribute 'inst' in ic_squash):
state_fromiq / pending_fromiq
type Optional[int] in EVERY tree
incl. IEW - the fromIQ req has
no typing source anywhere (no
import, no declared Type, no
call-site reach); invisible to
every sweep, enrolled by the
gate only now that the roots
generate clean. Gate outcome:
the original 14 + demo BUILD
PASS (MMU 933s of 1800s), exit
1 on the 6 new rows. The fix is
unpriced design surface - priced
as follow-on S-B2, not landed
here. Next: S-D (fault-as-
result; retires FUPool's last
problem), S-C, S-E. Detail:
sb_record.md. UNCOMMITTED.
SEAM S-D (2026-12-05; seam program
stage 3, as priced in
seam_pricing.md): fault as result -
the 2026-12-01 ruling landed
literally. Bridge (static_isa.py,
311 -> 380 lines): static_compute
stops raising - sb fault codes 1/2
return _fault_result (the deleted
except arm's 12 kwargs,
parameterized by fault_type); new
compute_or_fault entry (static
first, pyisa fallback, Illegal /
Breakpoint converted there; None
exactly under FUPool's old gate).
pyisa_compute unchanged (still
raises; its S-B contract). Model
(fu_pool_cl.py, -33 net): the
try/except (:450 era) and the
except-arm ComputeResult DELETED -
one compute_or_fault call;
IllegalInstFault + ComputeResult
imports dropped (the arm was their
only code use); Dispatch funnel
comment truthed. Baseline probe
corrections: fault_type values are
mcause codes (ILLEGAL=2,
BREAKPOINT=3; the pricing's 1/2
are the sb codes mapping to them);
C_ebreak faults on BOTH paths and
at baseline PROPAGATED out of
FUPool uncaught - carrying it is
the contract change the pricing
prescribed (battery arbitrated:
nothing pinned the propagation).
Fixture sdfix: fault round-trip
arms (illegal static+pyisa
identical to the S-B arm
field-for-field; breakpoint
carried on both paths; non-fault
results unchanged vs the S-B
dumps; unservable -> None;
extraction parity) ALL PASS.
Checker = own baselines (fu_pool
0e/5w, bridge clean, dispatch
2e/0w). Block dirs FUPool 63 /
IEW 113 / Dispatch 50 exact;
battery 3,510/0/3 exact. Sweep
750 -> 747 (the try item x3
roots), clean roots 20 -> 21 -
FUPoolCL at literal zero. Engines:
10 byte-identical, 8
multiset-permutation, FTQ/RAS
SCHED-permutation (proven class).
Demo byte-identical + PASS
(79, 5); FTQ build + differential
PASS. run_builds: original 14 +
demo PASS (MMU 919s of 1800s);
FUPool's new row FAILS at
engine:234 'VecBits' is not
defined (no Codon mirror - the
(V) follow-on owns it; a passing
FUPool build is S-C's bar) and
the 6 ReadOperand rows fail
unchanged on S-B2. All standing
fixtures PASS incl. negatives.
Next: S-C (externs + wrapper),
S-E (Decode tables). Detail:
sd_record.md. UNCOMMITTED.

## S-C (2026-12-06) — the dialect bridge: extern declarations + dialect wrapper + generated abi tables — LANDED + VERIFIED, priced FUPool build bar STOPPED on (V), carrier bar landed

The program's ONE new translator mechanism: two
declared forms for module defs, keyed on decorator
names at helper collection. @codon_cl_extern("sym")
seeds the signature from the def's annotations, never
walks/scans/infers its body, and the Emitter renders a
Codon @C declaration under the C symbol (call sites
rewrite to the symbol); engines carrying externs gain
the header marker `# codon_cl: extern-link
libstatic_isa.so`, which run_builds keys on to add
`-l static_isa` + LIBRARY_PATH/LD_LIBRARY_PATH.
@codon_cl_python_only seeds the return from its
annotation and emits a zero-value stub. One general
fix the stage required: module_func_key's line check
now starts above the def line by the decorator count
(a decorated def's code starts at its first decorator
line; every decorated helper was previously refused —
218 problems on the first attempt). Generated by
tools/codon_cl/gen_sb_tables.py from the in-tree
abi.json (byte-idempotent): o3/interfaces/
static_isa_tables.py (393-entry dicts; 119 extern
defs forwarding masked args through _SB_LIB;
ZCMP_STACK's list-valued slots 4/5 have NO .so export
— excluded; the rider stays a separate stage) and
static_isa_compute.py (the bridge's static_compute
ported once: 28 category arms + ZCMP_MV, sb_last_fault
checked after every call, fault codes → the S-D fault
result, csr mirrors stamped on the snapshot).
o3/interfaces/static_isa_dialect.py (new): sb_snapshot
/ sb_covers (tables-only), _sb_static_compute (with
the decode availability probe), sb_compute_or_fault
(static → has_pyisa gate → python-only fallback, the
(F-a) dual path in dialect form), and the two
python-only defs (sb_has_pyisa, sb_pyisa_compute_or_
fault). Bridge shim: pyisa_compute_or_fault factored
out of compute_or_fault; bind_dialect_externs fills
only _SB_LIB (defs never rebound; 119/119 bound).
Operand sourcing ports _build_operands faithfully
(csr_num → 0 as the model's builder leaves it;
SYSTEM_VSETVL judgment: the model's arm is broken —
TypeError kwargs — so the wrapper sources vtype_val /
csr_vl from the snapshot's old_vtype / old_vl).
rv_type=1 verified exact for the model's decoder
config. Model switches: FUPool's gate + call and
Dispatch's population now go through the wrapper —
the model's only translated pyisa_inst read is gone.
Python-land differentials (wrapper vs bridge,
field-for-field): 28-category battery × 4 operand
sets, hand-built ZCMP_MV / ZCMP_STACK (covers False,
compute None, both) / PSEUDO_OP arms, fault (type 2)
+ ebreak (type 3) arms, FMV.X.H fp_raw_read
discrimination (OFF 0x7E00 / ON 0x5678, both) — 0
mismatches. FUPool generates at 0 problems with the
full backing (109/119 externs, reachability-exact;
zero residual bridge references); its extractors
retype result: int → Optional[ComputeResult].
PRICED BAR STOPPED: the FUPool build, attempted WITH
the link, fails at blockers all independent of the
bridge — (1) engine:239 VecBits not defined, the (V)
item, FIRST as at S-D; (2) FaultInfo/WBInfo not
defined (quoted-annotation field materialization,
kin to S-B2's rider); (3) _build_opclass_list
List[int] vs List[List[str]] closure fiction;
(4) the FaultInfo/int mismatch at the construction
site; behind them the unbound RiscvISA.validate_
csr_access_for_prv call (not a bridge entry, not
S-C scope). Enumeration by diagnostic stubbing,
not exhaustive past (4); no bridge-attributable
error anywhere. SUBSTITUTE BAR LANDED: new fixture
scfix — a non-vector BridgeCL carrier crossing the
seam only through the wrapper: 0 problems, 112 @C
declarations, builds + links, compiled differential
PASS end-to-end (addi/add/beq/csrrw, fault arm,
ebreak arm, uncovered arm). run_builds: original
14 + demo PASS (MMU 944s of 1800s); fails = FUPool
(VecBits) + the 6 ReadOperand rows at the unchanged
S-B2 error. Sweep 747 → 747, warnings 143 → 143,
clean roots 21 → 21, zero per-root deltas. Engines:
11 byte-identical, 9 permutation class, FUPool by
design (itemized in the record). Battery 3,510/0/3
exact; checker = own baselines (new files clean).
Demo byte-identical + PASS (79, 5); FTQ build +
differential PASS (SCHED permutation only). All
standing fixtures PASS incl. negatives (TAG-gated
arms at TAG=new; stageffix at its standing bar).
Detail: sc_record.md. Next: S-E (Decode tables).
UNCOMMITTED.

## S-E (2026-12-06) — Decode's static tables — LANDED + VERIFIED; the seam program is COMPLETE

Decode's six pyisa decode_* free functions + the
branch_target hasattr (8 of DecodeCL's 9 problems)
get the static-table treatment. CONTINGENCY, on
the record: the pricing's check FAILED as sketched
— sb_tag_word_fields packs no register indices, so
the priced remedy would have needed a pyisa-
generator packing extension + .so rebuild. NO
generator change landed; the stage took an alternate
route inside the existing machinery: register
indices computed wrapper-side from the raw word
over generated per-tag spec tables (ground truth =
isa_parser's decode records in isa_header.py; 20
distinct spec strings; all 18 fields already
sb_bits extractors in the .so). Table-size note:
Decode serves all 919 classes (vector words decode
in Decode), so the decode tables span the full tag
space, not the 393-sparse abi numbering. Landed:
gen_sb_tables.py gains gen_decode_tables
(byte-idempotent; the two S-C modules regenerate
byte-identical); new generated module
static_isa_decode_tables.py (3,213 lines); the
dialect wrapper gains DecodeBranchFlags +
sb_decode_opclass/num_src/num_dest/src_regs/
dest_regs/branch_flags + sb_branch_target (gates:
has-branch_target ∧ isDirectControl → pc + imm,
else None, declining to the model's manual
extraction); decode_cl.py switches all 6 call
sites + the hasattr arm. REPRESENTATION FINDING:
a Dict[int, List[int]] module constant is NOT
materialized into engines (silently skipped) —
the specs ship FLAT (FLAT List[int] + SPAN
Dict[int, int], offset | count<<40), and the span
is resolved in the caller because a dict helper
parameter is mistyped int by signature inference.
JUDGMENT CALL (named): the DECODE-2 test pinning
the retired lazy arm's TypeError-propagation
contract was rewritten to assert the successor
property (isolation: tick proceeds, mispredict
still detected) — Decode dir 126 passed = baseline.
EQUIVALENCE: wrapper vs pyisa over 371,411 words,
0 mismatches on all six functions; branch target
vs the pre-S-E form over 37,795 control words ×
4 PCs, 0 mismatches — both run twice (dict form
and landed flat form). New fixture sefix: 0
problems, builds + links, compiled differential
PASS. Sweep 747 → 723 (−24 = 8 items × 3 carriers:
DecodeCL 9→1, FrontendV2 −8, O3CoreCL −8),
warnings 143 → 143, clean roots 21 → 21. Residue,
exact: DecodeCL's sole problem is the ruled
_decode_inst ERROR (2026-12-02 leave-as-is).
Engines: 11 byte-identical, 7 permutation class,
FUPool +17 lines purely additive (the new
dataclass). Battery 3,510/0/3 exact; checker =
own baselines. run_builds: 14 + demo PASS (MMU
928s of 1800s); fails = FUPool (VecBits) + the 6
ReadOperand rows (S-B2 error), both unchanged.
Demo byte-identical + PASS (79, 5); FTQ build +
differential PASS. All standing fixtures PASS
incl. negatives (pairfix all arms; stageffix at
its standing bar). Translator unchanged
(a8107514…). Detail: se_record.md. The seam
program (S-A, S-B, S-D, S-C, S-E) is COMPLETE.
Still owed: the S-B2 ruling; the ZCMP_STACK
rider; (V) as its own program. UNCOMMITTED.

NO-HANDLE landed 2026-12-06 (user ruled (a)):
InstSnapshot.pyisa_inst DELETED — the snapshot is
pure flat data; snapshot_from_pyisa no longer
populates a handle. compute_or_fault (bridge +
dialect wrapper) RAISES AssertionError naming
class/category/mach_inst on uncovered instead of
falling back; faults (illegal=2, breakpoint=3)
still return fault RESULTS. FUPool's gate is
req.inst is not None alone; the wrapper's
operands parameter dropped. Bridge pyisa entries
retained with an explicit-object signature for
the backend's own differential gates — zero
model callers (grep-proven). The S-A field
marker and the S-C def marker both now have ZERO
in-tree users (mechanisms stay). Fixtures
sbfix/sdfix/scfix RE-PINNED to the assertion
contract. Sweep 723/143/21 EXACT (zero per-root
deltas; FUPool engine differs by design, rest
identical/permutation). DISCOVERY MAP (battery
3,508/2/3 — the only failures are the hits):
decoder-unknown sentinel snapshots (hand-built
class-less "unknown" snapshots in 2 FUPool
tval tests) assert — a contract question, not a
coverage gap; vector: NO hits; ZCMP_STACK: NO
hits; scalar declines: NO hits. ELF suites not
run (no go-ahead) — their map arrives on their
next runs. run_builds 14 + demo PASS; FUPool
still VecBits-blocked (engine:239); 6 RO rows
unchanged. S-B2 LANDSCAPE: the export-ABI
refusal premise is GONE (IQIssueReq now embeds
only flat data) — (M) becomes a pure typing fix
with no refusal rider; S-B2 itself still
unruled. Translator unchanged (a8107514…).
Detail: nohandle_record.md. Still owed: the
S-B2 ruling; the ZCMP_STACK rider; (V);
a route for class-less snapshots. UNCOMMITTED.

UNKNOWN-CLASS (user ruled "go" 2026-12-06 on the
proposal: give decode-failure an explicit class in
the taxonomy rather than special-casing the
consumer) — LANDED, UNCOMMITTED. The no-handle
map's one open contract question is closed:
decode failure is a class, not an absence.
Decided values: pyisa_class "Unknown", category
"UNKNOWN", mnemonic "unknown" (pyisa's own),
reserved tag 919 (SB_UNKNOWN_TAG — one past the
919-tag decode space; numbering probe-verified
against abi.json). The snapshot factory stamps
it when the populated category is empty (pyisa's
base Instruction is the only category-less decode
product); the bridge's static_snapshot and the
dialect's sb_snapshot stamp it for an undecodable
word (the dialect tells seam-absent from
undecodable by a probe on a known-decodable word,
preserving the population degradation).
compute_or_fault + sb_compute_or_fault check the
UNKNOWN pair BEFORE the coverage question and
return the illegal-fault RESULT (S-D discipline:
a result, not a raise); extract_results gains an
UNKNOWN arm carrying the fault fields (without
it the all-default return dropped the fault);
sb_covers excludes UNKNOWN (a contract serve is
not backend coverage). FUPool's dead _is_illegal
residue (the pre-seam no-compute discriminator,
unreachable since the no-handle gate change) is
removed — the unknown case now takes the normal
compute path and the F1 choke point stamps its
tval, reproducing the baseline side path's
observable behavior exactly. A still-empty class
keeps asserting: a construction error, correctly
loud; the uncovered assertion now names exactly a
KNOWN unserved class. gen_sb_tables.py injects
the reserved entries + a tag-numbering integrity
assert; regeneration byte-idempotent, compute +
decode tables byte-identical. The 2 FUPool
sentinel tests RE-PINNED by explicit stamping
(the factory path probe-disproven for their
words — they decode to Csrrwi / C_jr; the words
are tval payloads). New fixture unkfix (compiled
differential: population, contract fault execute,
both tval arms, bridge arm, assertion arms) PASS.
Battery EXACTLY 3,510/0/3; FUPool dir 63;
checker at own baselines; sweep 723/143/21 ZERO
deltas (FUPool engine differs by design,
itemized; rest identical/permutation); all
standing fixtures PASS, stageffix at its bar;
demo byte-identical + differential PASS (79, 5);
FTQ build + differential PASS; run_builds 14 +
demo PASS (MMU 1,041s), fails exactly FUPool
(VecBits, the (V) item) + the 6 RO rows (S-B2).
Translator UNCHANGED (a8107514…). Detail:
unkclass_record.md. Still owed: the S-B2 ruling;
the ZCMP_STACK rider; (V). UNCOMMITTED.

S-B2 (fromIQ typing fiction) LANDED as priced —
(M) + three riders — with the headline bar
STOPPED and decomposed. (M): a typed-slot
const_func seed (_make_fromiq_slot ->
Optional[IQIssueReq]) types ReadOperand's two
fromIQ slots; the reset arm carries the same
call (checker R17, the fu_pool precedent).
Rider 1: InstSnapshot's phys lists declared
List[PhysRegId] (3 lines, the baremetal truth).
Rider 2: plain-Enum field materialization — a
field naming a plain Enum folds to its value
type at DataclassInfo and _refine_dc_field
(IQIssueReq.uop_type is Optional[int]). Rider 3:
the (W) honesty warning — a no-evidence-defaulted
parameter stored whole into a None-seeded,
attribute-read field is named at generation.
STOP: the six RO roots still do not build. The
export-ABI refusal persists, re-grounded by
probe on ONE cause: InstSnapshot's three list
fields (phys_src/dest_reg, trigger_snapshot)
have empty defaults, and the ABI's list-capacity
proof requires a non-empty default instance —
the capacity leaf the pricing's probe 3 (which
attributed the refusal to the pyisa object) and
no-handle section 6 (which reported the premise
gone) both missed. End state = the pricing's
Q2 refusal-first, by the capacity route:
problems 723 -> 729, clean roots 21 -> 15,
run_builds exit 1 with FUPool (VecBits) the
sole build fail of 16 enrolled (MMU 1,154s).
(M)'s substance probe-verified in IEW's tree:
all five RO plans type the slots
Optional[IQIssueReq], the param IQIssueReq.
(W) census correction: the family is 7, not 5 —
two live fictions the census missed (Commit
rob_resp, Dispatch rename_to_iew; warnings
143 -> 148, named per carrier root); IEW's
three bc-bus methods did NOT fire (evidence-
typed, like FTQ's) and take no seed. Battery
EXACTLY 3,510/0/3; checker at baselines;
engines itemized (FUPool differs by rider 1
only; RO engines gone); new fixture sb2fix
PASS both arms (control arm fires (W)); all
standing fixtures PASS, stageffix at its bar,
pairfix all arms; demo byte-identical +
PASS (79, 5); FTQ permutation-only + build +
differential PASS. gen_engine a8107514… ->
1327135d… (+238/-0; rider 3 over its estimate,
named in the record). Detail: sb2_record.md.
Still owed: the list-capacity pricing (the
only item between the RO roots and the build
gate); the two (W)-named fictions with their
trees; the ZCMP_STACK rider; (V). UNCOMMITTED.

LISTCAP (2026-12-06): (M) generalized LANDED —
padded factory defaults for the pure list-capacity
family (user ruled (M) to all 16 dataclasses;
placeholder completion NOT in scope). Per-dataclass
capacity audit first: 14 of 16 landed (trio 4/2/4;
IQDispatchReq 4/2/4; BPU records / BTB records /
CPred keys+window_keys 16 = FtSizeSlots; fd/dr/pop/
pt vectors 8 = MaxWidth; SreThreadShadow 4 =
cfg_num_sres; FUOperandReq latent via inst, no edit).
bank_map STOPPED at the audit: cap 64 established
but NO count governance — no producer sets it, "[] =
scalar contiguous", no count field, and L1DCache
asserts it empty; padding would assert-fail every
current request. Bulk/CommitEntryData confirmed out
(no default instance; RenameMap's pricing). Two
in-landing corrections, battery-arbitrated: instance
fills not None fills (a None fill crashes every
default instance's own unguarded to_dict — the 2
Fetch failures), and Optional element declarations
on the six None-carrying vectors (the declaration
now states the census's refined type). End state:
problems 729 -> 719, warnings 148 -> 148, clean
roots 15 -> 22 (six RO + BTBBank); battery EXACTLY
3,510/0/3; checker at baselines; engines itemized
(7 identical, 5 permutation class, BTBv2/FUPool
by-design mirror defaults). run_builds: 23 enrolled,
original 14 + demo PASS (MMU 1,475s of 1,800s,
contention-noted), fails = FUPool (VecBits), six RO
at the bypass_query placeholder (the unruled T2
completion, verified first-hand), BTBBank TIMEOUT
at the 900s default budget (107,081-line engine;
manual build still compiling at record time — a
budget ruling is the remedy, not taken here).
New fixture listcapfix PASS (trio signature 4/2/4,
fd_insts 8 generation-only by the unwired-tree
mechanism, BTB records compiled differential
[0, 0, 303, 439], poison slots never observed);
all standing fixtures PASS, stageffix at its bar,
pairfix reports identical + differential PASS;
demo byte-identical + PASS (79, 5); FTQ build +
differential PASS. gen_engine UNCHANGED 1327135d…
(translator zero, as priced). Detail:
listcap_record.md. Still owed: the bypass_query
placeholder completion; a BTBBank build-budget
ruling; the bank_map consumer contract; the two
(W)-named fictions; the ZCMP_STACK rider; (V).
UNCOMMITTED.

T2 PLACEHOLDER COMPLETION (P′) LANDED 2026-12-06
(user ruled: "Land (P′), then price the companion
chain"): _caller_ret_evidence gains the two missing
consuming shapes — tuple-unpack targets (element
types from each name's own downstream uses: a typed
store carries the declared type, a boolean-position
use is bool, else int; conflicting declared types
void the arm) and attribute-of-typed-local targets
(the field's declared type, via a bounded evidence
env: harvested-signature parameters + shallow-typed
assignment chains, declared evidence only).
gen_engine 1327135d… → c3afd321… (+173/−9,
translator only, 0 model lines; over the +60–110
sketch — the general typed-receiver env the priced
arm-2 generalization requires, named in the record).
The pricing prescribes NO E′ warning for the
still-defaulted case (re-verified against
t2ph_pricing.md §5–6); none landed — the silent int
default remains for unrecognized shapes, pinned as
intentional by t2phfix's control arm. The two ports
type in all 12 instances: bypass_query
Tuple[bool, int], read_triggers List[TriggerData].
Battery exactly 3,510 / 0 / 3; sweep 719 / 148 / 22,
zero per-root deltas; clean engines 10 byte-identical,
6 permutation class, the six RO engines differing by
exactly the four placeholder signature lines each.
run_builds (23 enrolled): 15 PASS (original 14 +
demo; MMU 1,084s of 1,800s); fails = BTBBank timeout
(>900s, budget ruling still pending), FUPool VecBits,
and the six RO roots — placeholder errors GONE from
all six; each now stops at the companion chain's
link 3 (engine:588, MemCL:612, fp_raw_read bool vs
declared int), verified first-hand. New fixture
t2phfix PASS both tags (base: clean generation, int
fictions, build fails on the 2-unpack; new: typed
signatures + int control, builds, Python arm
TypeError, compiled arm dies with the placeholder's
RuntimeError). All standing fixtures PASS incl.
negatives (rem2/3/4 need GEN exported — runner
environment, not a regression); stageffix at its
bar; pairfix reports identical, engines
permutation-only, differential PASS; demo
byte-identical + PASS (79, 5); FTQ byte-identical +
differential PASS. Detail: t2ph_record.md. Still
owed: the companion-chain pricing (next, per the
ruling); the BTBBank budget ruling; the bank_map
contract; the two (W)-named fictions; the
ZCMP_STACK rider; (V). UNCOMMITTED.

## Companion chain landed (2026-12-06)

All six links as priced (companion_pricing.md):
link 3 InstSnapshot.fp_raw_read declared bool;
link 4 (T-ann) the translator seeds plain helpers'
signature slots from their parameter annotations
(a declaration outranks harvest; _record_args skips
the merge for declared slots) + the fault_addr
helper annotated — its sole call site passes an
`or` fallback, which harvest types BOOL, so the
declaration is the only honest source; link 5
FUCompleteBundle's uop_type / trap_updates declared
Optional (plus the translator's Optional-arm
unquoting of a quoted inner name, and — landing-time
completion — MemUopType's move from TYPE_CHECKING to
a runtime import in fu_complete_ifc.py, since the
enum fold resolves the name in the module __dict__);
link 6 the operands seed [0]; link 7 the dead
defensive try around inst.mach_inst deleted;
link 8 the Rewriter falls back to module_lookup for
inherited cross-module helper calls, agreeing with
Inference. Battery exactly 3,510 / 0 / 3; block dirs
at baselines; cl_checker diff 0. Sweep 712 / 148 /
22: the only deltas are 7 problems RETIRED (0 added)
— the unquote arm also resolves BackwardCtrlBus's
Optional["BcMispredictInst"], retiring the export-ABI
"cannot represent" ERRORs in Commit (−2), IEW (−4),
O3Control (−1), and ViolationSink's engine now
materializes BcMispredictInst honestly (still BUILD
PASS). Clean engines: 10 byte-identical, 4
permutation class (MMU, RAS, BTBv2, SIP), FUPool
mirror-only, ViolationSink as itemized, the six RO
engines by design. run_builds (23 enrolled, 1,459s):
21 PASS — original 14 + demo + ALL SIX ReadOperand
roots; MMU 1,167s of 1,800s. Fails exactly 2:
FUPool VecBits (the (V) item) and BTBBankV2 timeout
(>900s, as-is; budgets untouched). New fixture
compfix PASS both tags (base documents the bare-name
subclass engine + a failing base build; new: both
roots build, differential PASS incl. the `or`-fallback
fault address and the None-vs-NONE distinction).
All standing fixtures PASS incl. negatives (rem2/3/4
need GEN and TAG exported — runner environment);
stageffix at its bar; pairfix permutation-only +
differential PASS; demo byte-identical + PASS
(79, 5); FTQ byte-identical + differential PASS.
Detail: companion_record.md. Still owed: the BTBBank
budget ruling; the bank_map contract; the two
(W)-named fictions; the ZCMP_STACK rider; (V);
the commit/push ruling. UNCOMMITTED.

## Interface-only census (2026-12-06) — LANDED + VERIFIED; run_builds 22 PASS / 1 FAIL

The field census defaults to INTERFACE-ONLY (user
proposal + ruling): gen_engine gains `--fields-mode
{interface,all}`, default `interface` — the root walk
keeps only `plan.info.port_fields` and does not
recurse into sub-plans; `collect_leaves` is retained
in full as the all-mode path; fields.json gains a
`fields_mode` marker (gen_engine c82f0f36 → c1802f77;
landed file differs from the pricing probe only by
the two default flips + the marker). run_builds gains
`FIELDS_ALL = {}` (empty; MMU's 1800 s budget entry
vestigial, left in place); gen_tb +3 asserts the
marker is `all`. Every exception takes the opt-in:
15 one-token `--fields-mode all` edits across the 14
fixture scripts (mechanism family, r0fix, ext3fix) +
the FTQ differential's generation; ftq_diff.py and
all testbenches untouched; no model file touched.
Sweep zero-delta: 712 / 148 / 22, per-root problem
texts identical (IQCL's report differs only in the
order of two problem lines — sorted-text identical;
the §6.3 census-reporter mechanism did not fire).
Census 47,906 leaves → 0 across the 22 clean roots;
engines 225,890 → 26,335 lines (BTB 107,081 →
1,132). Engine identity mechanized: outside the
field-table block byte-identical or permutation-only
(line-multiset + the SCHED-line id-permutation form;
RAS is the one sched-form case), schedule
name-multisets equal everywhere. run_builds:
22 PASS / 1 FAIL — FUPool only, VecBits first error
unchanged; BTBBankV2CL PASS inside the 900 s default
(16.6 s probe); MMU built in 9 s; the whole gate ran
in ~4.5 min against ~3.5 h of dispatch compilation
before. Battery exactly 3,510 / 0 / 3. All 39
run_fixture.sh fixtures PASS in their priced modes
(r0fix in all-mode is the carve-out's regression;
fields marker verified); pairfix reports identical +
differential PASS; stageffix at its bar (arm1 build
fails with the comp era's identical first error —
the ('lambda', None) hole; arm2 PASS). Demo all-mode
engine byte-identical + differential PASS (79, 5)
via demo_tb_r1.py (the accum_tb_engine.py in the
script pattern predates the eng_configure ABI);
FTQ all-mode engine permutation-class only
(multiset-verified) + differential PASS. Equiv
run_all.sh run once: all differential gates PASS
(M1 A2/B/C, M2, M3 SM REF, M5 FTQ REF + TIR); at
record time it remains inside its own long
ftq_check_ind adv cell — reported to that chat, not
fixed here. RETIRED as moot: the BTB budget ruling,
the nested-list BTB restructure, the
computed-dispatch follow-on. Detail: ifc_record.md.
Still owed: (V); the two (W)-named fictions;
bank_map; the ZCMP_STACK rider; the commit/push
ruling. UNCOMMITTED.

## (W) fictions fix (2026-12-06) — LANDED + VERIFIED; warnings 148 → 143, problems 712 → 715 (the priced honest-refusal trade)

The two remaining (W)-named fictions (S-B2 rider 3's
census correction) are fixed with the (M) typed-slot
seed idiom, model-only, translator ZERO lines
(gen_engine c1802f77 throughout). commit_cl.py
(+6/−2): `# cl_check: const_func`
`_make_rob_resp_slot() -> Optional[ROBToCommitResp]`
seeding `_pending_rob_resp` at construct AND the
reset arm (R17 form). dispatch_cl.py (+7/−2):
RenameToIEWReq import + `_make_rename_req_slot() ->
Optional[RenameToIEWReq]` seeding
`pending_rename_req` at construct AND the up_commit
reset arm. Consume-clears stay bare. The edited files
are byte-identical to the pricing probe's copies.
Sweep (direct vs cl_sweep_ifc, header accounting):
problems 712 → 715, warnings 148 → 143, clean roots
22 — only the five carriers move, exactly as priced:
Commit/Dispatch/IEW +1 problem each (the export-ABI
refusal naming the true payload: ROBToCommitResp,
blocked on the robhi_trap_updates Dict leaf;
RenameToIEWReq, blocked on ri_insts List[dict] —
the inst_dict family), all five −1 warning (the (W)
lines retired); O3Control/O3Core pure retirements;
6 count-neutral unknown → Dict[unknown, unknown]
text improvements in Dispatch/IEW; IQCL order-only
(the standing two-line swap). Engine identity: all
22 clean roots byte-identical (16) or
permutation-only (six RO roots) outside the field
table, schedule multisets equal. run_builds unmoved:
22 PASS / 1 FAIL (FUPool, VecBits). Battery exactly
3,510 / 0 / 3 (Commit 97, Dispatch 50, IEW 113).
cl_checker identical to pre-edit at both files' own
baselines (commit 20e/6w, dispatch 2e/0w — verified
against the pre-edit copies). New fixture wfixfix
(3 arms): seeded (no (W), Optional[ToyResp], builds,
round-trip PASS), control ((W) fires, Optional[int]
fiction), dict arm (ABI ERROR naming ToyDictResp,
no (W) — the trade pinned). One fixture correction
on the record: single-slot miniatures do NOT
reproduce the fiction (the probe's reads on the
stored field are duck-evidence-rescued), so arms 1–2
use the family's pair/move miniature (sb2fix shape);
the real sites' consumers are @update_once bodies
where no rescue occurs. All 40 fixtures PASS
unmodified; pairfix DIFFERENTIAL PASS; stageffix at
its bar; demo (79, 5) + FTQ differentials PASS.
The (W) family is closed (7 of 7). Commit's chain
to clean is now steps 2–3 only: the
robhi_trap_updates Dict leaf, then the
_csr_read_value probe pair. Detail: wfix_record.md.
Still owed: (V); bank_map; the ZCMP_STACK rider;
Commit steps 2–3; the commit/push ruling.
UNCOMMITTED.

## Commit steps 2+3 (2026-12-07) — LANDED + VERIFIED; CommitCL generation-clean (clean roots 23), gate 22 PASS / 1 FAIL / 1 HELD

Step 2 (M-fixed)(a): ROBHeadInst.robhi_trap_updates (the
Dict leaf, sole failing leaf of ROBToCommitResp) replaced
by the pair robhi_trap_prv / robhi_trap_mstatus
(Optional[int]) — the field's true payload is FUPool's
return-from-trap dict over the closed 2-key space
{MISCREG_PRV_KEY, 0x300}. Conversion at ROB's two head
stamps (pair-stamps from the source dict) and Commit's
consumption (the 2-entry dict rebuilt for trap_write);
cosim_cl_readout rebuilds the snapshot dict from the pair.
Every dict upstream (FUCompleteBundle, WBToROBUpdate, ROB
entry/FaultSlot) untouched. Step 3 (3b): _csr_read_value's
getattr/hasattr probe pair replaced by the sibling
wired-test idiom (csr_read.rdy.method is not None + direct
call, try/except kept). The three probe files landed
BYTE-IDENTICAL to the pricing probe's copies; model
measured +38/−26 across 4 files, translator 0 (gen_engine
c1802f77… unchanged). run_builds gains BUILD_HOLD =
{"CommitCL"} (+12): Commit enrolled, reported HELD, not
attempted — its build carries the latent B-chain.
Sweep: problems 715 → 702, warnings 143 → 143, clean
roots 22 → 23 — exactly the pricing table (Commit −5,
O3Control −4, O3Core −4, all the probe pair + Dict leaf;
IEW raw-identical; ROB text-identical after line
normalization). Battery exactly 3,510 / 0 / 3 (Commit 97,
ROB 59). cl_checker identical pre/post at all four files'
own baselines (commit 20e/6w, rob 2e/1w, ifc + readout
CLEAN). run_builds: 22 PASS / 1 FAIL (FUPool, VecBits
first error unchanged) / 1 HELD, clean roots 23. Engine
identity for the 22 standing roots: 16 byte-identical,
6 permutation-only (ViolationSink + five RO roots),
schedule multisets equal. New fixture cclfix: head arm
FULL PASS (ROBToCommitResp crosses the ABI; pair
round-trips both arms; rebuilt dict equals the retired
field's dict; compiled differential [-1, -2, 300006144]);
csr arm PASS with a DISCOVERY — in a wired tree the
translator materializes a caller port as forwarding
methods and emits no port object, so the (3b) helper's
.rdy.method read fails the CsrWiredCL build
("'CsrReaderCL' object has no attribute 'csr_read'").
Named B4-candidate for the B-chain (same shape awaits
real Commit in O3Core, and the trap_write idiom): the
wired value outcome is pinned by the Python arm, the
compiled unwired outcome passes, and the fixture pins
the exact build error as its standing bar (stageffix
pattern). All 41 fixtures PASS (40 standing unmodified
+ cclfix); pairfix DIFFERENTIAL PASS; stageffix at its
bar; demo (79, 5) + FTQ differentials PASS. Residue:
two prose comments in commit_cl.py (2751, 3747) still
name robhi_trap_updates (probe left them; recorded).
Detail: commit_clean_record.md. Still owed: the
B-chain (B1+B2+B3+B4-candidate; bar 23 PASS / 1 FAIL,
hold emptied); (V); bank_map; the ZCMP_STACK rider; the
push ruling. UNCOMMITTED.

## B-chain (2026-12-07) — LANDED + VERIFIED; run_builds 23 PASS / 1 FAIL, BUILD_HOLD empty

The B-chain as priced (B1–B3 + B5–B18, no B19; B4
separate, untouched — cclfix's wired arm stays at its
pinned error, verified byte-identical), landed per the
user's ruling. CommitCL BUILD PASS (12.36 s direct
timed build); the gate is 23 PASS / 1 FAIL (FUPool,
VecBits first error unchanged) / 0 HELD. Battery
exactly 3,510 / 0 / 3 (Commit 97, ROB 59, IEW 113).
cl_checker at baselines. Sweep 702 → 697 problems
(B10 retires ROB −3 / WriteBack −2: the whole-quoted
ROBHeadInst / FaultInfo / WBInfo fields classify),
warnings 143 → 141 (L1DCache duck narrows), clean
roots 23. Engine identity: 8 roots byte-identical, 7
permutation-only, the REAL-DIFFs all attributed (B9a
placeholder signatures on Type=-declared ports in
CacheCtrl/ITLB/MMU; B3's mirror type in ViolationSink;
B10's FaultInfo/WBInfo classes in FUPool). New
fixture b1fix pins B1 (base build fails on the
clashing splice; new builds, differential exact); all
42 standing fixtures PASS; demo engine byte-identical
+ differential (79, 5); FTQ differential PASS (engine
delta = one SCHED_UPDATE id permutation). Equiv
run_all.sh: every completed leg PASS (M1/M2 gates, SM
+ FTQ reference gates, FTQ TIR gate); the final FTQ
symbolic-op proof was still running at record time,
no leg failed.

Three priced "Translator 0" claims were falsified at
landing — the walk's stand-ins were hand-shaped
ENGINE text, sufficient as shapes but not proof the
translator produces them; the completions are named
in the record, not folded in silently: (1) def
parameter annotations are now seeded for
construct-local defs (B8/B14 — Inference._sig +
declared slots; ITLB's declared ITLBReq params
narrow likewise); (2) a bare list parameter's export
capacity is proven from the method body's storage
anchor (B8 — _caps_for_param; eng_interrupt_in
flattens at cap 1 = the generation's MaxThreads);
(3) the divert-sink reverse flow (B7(T-c)) — the
callee's declared parameter type types the caller's
list local in Inference._record_args and in the
Rewriter, whose subscript writes also refine element
types; the _companion unwrap now engages
(_r5uw2). B9b's priced Type= port declaration failed
(PyMTL3 instantiates the Type; typing.List cannot be
instantiated) — the pricing's own fallback landed
instead: the _rob_sre_query wrapper closure, whose
direct return types the placeholder
List[SreThreadShadow] via the Return-evidence arm.
B16 landed as the priced pair return (not the walk's
-1 sentinel): the builder declares
Tuple[Dict[int, int], Optional[int]] and the
fault_code==0 arm returns ({}, None) — the empty dict
is the no-updates value the call sites already test
by truthiness. Translator 16,239 → 16,715 lines
(pricing estimated ~+105–170 for the six priced
links; the excess is B1's emitter, B9a's walker, and
the three completions). Detail: bchain_record.md.
Still owed: B4 (its own landing); (V); bank_map; the
ZCMP_STACK rider; the push ruling. UNCOMMITTED.

## B4 (2026-12-07) — LANDED + VERIFIED; proxy materialization, cclfix wired arm full PASS

B4 as priced (bchain_pricing.md §B4), the (T-b) route:
one port object for wired and unwired caller ports, the
target bound by the parent's emitted init. The Scanner
records parent-declared wirings raw (ClassInfo
.port_wirings); Translator.resolve_wired_callers resolves
them (top-level construct statements only), chasing caller
ports transitively to the ultimate callee — probe basis:
PyMTL3 method nets resolve transitively, an rdy-less
ultimate callee fails elaboration itself, and the wired
test is `port.rdy.method is not None` (a bare `.method`
read is a placeholder object even unwired, never a wired
test). The Emitter's proxy is the BL-3 placeholder plus a
target slot: method starts None, `__call__` delegates or
raises the placeholder's RuntimeError; the declaring
component's init binds `.method` / `.rdy.method` at the
`//=` statement's own position. Unwired emission text is
unchanged. Translator-only, no model file touched;
16,715 → 17,071 lines (priced +100–180; the excess is the
transitive chase machinery, named in the record).

Headline bar met: cclfix's wired arm flips from its
pinned B4 error to FULL PASS (wired build rc=0, wired
compiled differential exact); its standing bar is
re-stated to full PASS, pin removed. New fixture b4fix
pins the per-instance contract end to end: one instance
parent-wired (test reads True, rdy delegates, call lands),
a same-class sibling unwired (test reads False, call
raises — Python TypeError, compiled abort on the proxy's
named RuntimeError). Sweep 697 / 141 / 23 clean roots,
exactly the baseline (O3CoreCL 200 unmoved); engine
identity for the 23 clean roots ALL OK (10 byte-identical,
13 permutation-only; Commit's own engine unchanged —
proxies materialize only in wired trees). run_builds
23 PASS / 1 FAIL (FUPool, VecBits) / 0 HELD. Battery
exactly 3,510 / 0 / 3. All 43 standing fixtures PASS
incl. negatives (stageffix at its standing bar); demo
differential (79, 5); FTQ differential PASS (engine
delta = one SCHED_UPDATE id permutation). Equiv
run_all.sh: every completed leg at its expected outcome;
the M3 TIR-gate DialectError ('cfg_entry_factory')
reproduced identically under the pre-B-chain HEAD
translator — pre-existing, equiv-side, reported not
fixed; the final FTQ symbolic-op proof (L=4) was still
running at record time. Named limitation: the proxy's
callable type is the harvested call-site signature — a
wired port whose call sites omit defaulted trailing
arguments could mismatch the bound method's Codon type
at the binding assignment (not present in cclfix or
Commit's csr_read sites). Detail: b4_record.md. Still
owed: (V); bank_map; the ZCMP_STACK rider; the push
ruling. UNCOMMITTED.

## Bank_map removal (2026-12-07) — LANDED + VERIFIED; L1DCacheCL generation-clean (24 roots)

User ruling (chat): "remove it for now, lsqv2 has not been
implemented. this can be add back when implement it" —
overrides bankmap_pricing.md's flag-form recommendation;
the removal is the pricing's option (c). RE-ADD DUTY,
recorded prominently in bankmap_record.md and at the
field's home in lsq_dcache_ifc.py: bank_map is a frozen
LSQv2 §3.1 census field (ADR 0044) for bank-conflict-split
cflow beats, removed because the LSQ v2 producers are
unimplemented; when LSQ v2 lands it is re-added WITH
count/flag governance (the pricing's flag form
recommended), never as a bare empty-default list.

Landed: the bank_map field, its to_dict entries and
from_dict handling deleted from LoadToDCacheReq /
StoreToDCacheReq (from_dict is explicit-key, so legacy
dicts carrying the key are tolerated and ignored —
censused: no in-tree dict carries it non-empty);
L1DCache's two now-vacuous asserts deleted; the ctor
with a bank_map argument now fails loudly (TypeError),
pinned by the new bankmapfix fixture, not softened.
run_builds BUILD_HOLD = {"L1DCacheCL"}: its build chain
(the _make_*_slots seed family) is independent of
bank_map and is the named follow-on (bar 24 PASS /
1 FAIL, hold emptied). Translator 0 lines (md5
3112fa54… unchanged).

End state exactly as stated: L1DCacheCL 0 problems —
generation-clean, clean roots 23 → 24; sweep 697 → 695
problems (the only differing report is L1DCacheCL's;
warnings 141 unchanged); battery exactly 3,510 / 0 / 3
(L1DCache 73, LSQParent 273, LSQv2 10, LQCore 131,
SQStore 120 re-measured and held); cl_checker at own
baselines (ifc clean; l1dcache 6e/0w pre-existing);
run_builds 23 PASS / 1 FAIL (FUPool-VecBits) / 1 HELD;
engine identity for the 23 standing roots ALL OK;
bankmapfix PASS (no bank_map text in the generated
engine, differential exact, contract arms pinned); all
standing fixtures PASS (pairfix identical, stageffix at
its bar); demo (79, 5) and FTQ differentials PASS. The
listcap family is closed 16/16. Detail:
bankmap_record.md. Still owed: the L1D build chain;
(V); the ZCMP_STACK rider; the push ruling.
UNCOMMITTED.

L1D BUILD CHAIN LANDED 2026-12-07 (user ruling: "Land
the L1D build chain as priced"; l1dchain_pricing.md,
l1dchain_record.md). L1: the shared _make_probe_slots
split into three per-field annotated probe helpers,
load/store annotated in place, six call sites retargeted
(ends the shared helper's union typing of the pending
slots). L2: _make_touches' n_touch local inlined. L3:
up_once_classify's store-section local renamed req -> st.
L4: _overlay_payload's parameter annotated
Optional[L1DPL2LoadResp]. L5 (translator, +47 lines):
the Rewriter wraps int/bool values in UInt[k](...) on
assignment to bits / optional-bits s-attrs (plain and
MatMult arms), confined to UInt targets — UInt[ appears
in exactly 1 of 56 sweep engines (L1DCacheCL's, at
s.sbuf_empty). run_builds BUILD_HOLD emptied (set stays,
empty). L6, a landing-time addition the priced fixture
forced: the compiled DUT answered a cold load as a
phantom hit with data 0 — Codon's i64 shift masks the
shift amount mod 64, so (1 << (size*8)) - 1 is 0 at
size 8 and the buffer-coverage test (fm & span) == span
went vacuously true; the idiom is rewritten at 9 sites
to ((1 << (N*4)) - 1) * ((1 << (N*4)) + 1), Python-exact
for all N >= 0 (the first form tried broke at N = 0 —
_overlay_payload sees r.size == 0; the L1DCache block
tests caught it). Recorded boundary, unfixed (no i64
form): the 512-bit line territory — peek_line's 2^512-1
mask and _byte_mask_to_bits above line byte 8; line data
is i64 in compiled land by design.

End state: run_builds 24 PASS / 1 FAIL (FUPoolCL,
VecBits unchanged) / 0 HELD — L1DCacheCL BUILD PASS
(~6.8 s); sweep 695 problems / 139 warnings / 24 clean
roots (the warning delta is L1DCacheCL's alone, 3 -> 1:
the two _store_effect union warnings retired by L1, one
line-shift +7; LSQParentCL and O3CoreCL reports
byte-identical to bm); battery exactly 3,510 / 0 / 3;
cl_checker l1dcache_cl.py at its 6e/0w baseline; engine
identity for the other 23 clean roots all OK (11
byte-identical, 12 permutation-class, per-phase
multisets verified); l1dbuildfix PASS all arms (root
build, the carrier lockstep differential — cold miss,
refill, hit, miss, store absorb with sbuf_empty 1->0->1
— the old-seed control pinning L1's error text, the
Bits arm pinning L5); standing fixtures PASS (stageffix
at its bar); demo (79, 5) and FTQ differentials PASS.
Equiv run once and reported in the record (M1/M2 gates
pass; the M3 cfg_entry_factory TIR stop is the
pre-existing equiv-side state; the M5 L=4 symbolic leg
still running at record time, the documented wall).
The listcap/build program's build layer is closed:
every generation-clean root builds except FUPoolCL,
whose blocker is (V)'s VecBits mirror. Still owed:
(V); the ZCMP_STACK rider; the commit/push rulings.
UNCOMMITTED.

ZCMP_STACK RIDER LANDED 2026-12-07 (user ruling:
"Land the ZCMP_STACK rider as priced"; zcmp_pricing.md,
zcmp_record.md). Consumer-side only - the backend
already exports slots 4/5 in _len/_at form and the
shipped .so carries all 11 ZCMP symbols, so the pyisa
generator / .so / abi.json are untouched.
gen_sb_tables learns the list-export pair (list_slots;
119 -> 123 externs), emits the ZCMP_STACK arm in
static_isa_compute (list slots built by _len + a
bounded _at loop, fault-checked per call; DEFAULT_SRC
gains sp -> _od(od, 0), num_regs / stack_op -> 0), and
SB_CAT_LIST_RESULTS is recomputed as list results NOT
served by the generated externs - ZCMP_STACK flips to
False; decode tables byte-identical. The bridge drops
its list_results refusal (_load / covers /
static_compute) and gains the generic list arm
(_list_compute + _pending_fault helpers). The dialect
flips via the generated dict; its sb_compute_or_fault
docstring's asserting example is truthed to a vector
class. One landing-time correction: _sb_static_compute's
seam-absence probe now probes the known-decodable word
0x13 (sb_snapshot's probe) instead of the snapshot's
own word - 112 of the 1,024 grid words do not decode
under the model's zcd=1 configuration, so the own-word
probe declined hand-built snapshots the bridge serves
on coverage alone; the priced full-grid differential
exposed it.

End state: all 393 non-vector classes covered by
bridge + dialect (census-verified); a hand-built
Cm_push snapshot is served (reg_list the full 12 at
rlist=15, reg_values zeros); cm.* words still
snapshot as C_fsdsp (population pin, both lands).
Triple differential (dialect vs bridge vs pyisa) over
the 3,072-case grid incl. the 768 fault-arm cases: 0
mismatches - int fields compared as 64-bit values (the
seam's signed-i64 convention vs pyisa's unsigned
Python ints; bridge vs dialect compared exactly),
extract_results exercised on every result. zcmpfix
PASS all arms (123 @C declarations; the two boundary
arms - Vadd_vv for the vector set, Cm_jt for
JUMP_CM_JALT - raise/abort naming the instruction in
both lands). Sweep zero-delta (695/139/24, all 56
reports identical); engine identity: 23 roots
identical/permutation, FUPool's engine differing by
exactly the itemized additive delta (dict flip, 11
extern decls, the arm, the gate line, the docstring
line). Battery exactly 3,510/0/3; run_builds 24 PASS
/ 1 FAIL (FUPoolCL, VecBits intact) / 0 HELD;
standing fixtures PASS (stageffix at its bar); demo
(79, 5) and FTQ differentials PASS (FTQ engine
byte-identical to the L1D landing). gen_engine md5
unchanged. The coverage boundary is now exactly the
526 vector classes ((V)) plus Cm_jt/Cm_jalt. Still
owed: (V); the commit/push rulings. UNCOMMITTED.

CMJT JVT OPERAND FILL LANDED 2026-12-07 (user ruling:
"Land the jvt operand fill (form (b)) as priced";
cmjt_pricing.md, cmjt_record.md). The ZCMP record's
boundary note was stale in the rider's favor once
more: there is no JUMP_CM_JALT category - Cm_jt is
JUMP_CJ, Cm_jalt is JUMP_JALR, both already covered -
and the real defect was one unfilled operand: jvt
(the JVT CSR, 0x017) defaulted 0 in every land
(pyisa's readers deferred the fill, FUPool's arms
omitted it, gen_sb_tables sourced the literal "0"),
silently wrong under any real JVT base. Landed on
the csr_val rail: InstSnapshot gains a jvt field;
ReadOperand stamps it at Execute time, class-gated
on Cm_jt / Cm_jalt, via csr_read(0x017) (no new
CSRFile state); FUPool's JUMP_CJ / JUMP_JALR arms
pass it through and the dead phantom JUMP_CM_JALT
arm + its import are deleted; pyisa's two phased
readers fill it from MISCREG_JVT (the constant added
to RiscvISA, 0x017, CSR-number-keyed); gen_sb_tables
DEFAULT_SRC sources "snap.jvt" and the regenerated
compute module changes exactly the two arms' 7 call
lines (tables + decode tables byte-identical).
One landing-time completion, named: _read_jump_jalr
gained the file's numSrcRegs guard on its src read -
Cm_jalt has no source register and the unguarded
read crashed the reader (execute_phased absorbed it
via its fallback, so the phased path was never
exercisable for the class); inert for Jalr / C_jalr.
Bridge / ComputeResult / extract_results /
translator / .so / abi all zero.

End state: Cm_jt / Cm_jalt served with the true jvt
in all lands. Three-land differential (pyisa
readers vs bridge vs dialect) over both classes x
index 0-255 x 5 jvt values = 1,280 cases
field-identical; shared-category controls (C_j,
C_jalr, Jalr) identical and jvt-invariant;
population pins hold (C_fsdsp at zcd=1; true classes
at zcd=0). zcmpfix re-pinned: the phantom-category
boundary arm was a fiction - Cm_jt / Cm_jalt move to
a served feed_cmjt arm (new_npc over the real base,
Cm_jalt's link pinned), and the boundary keeps
exactly one resident, Vadd_vv. Sweep zero-delta
(695/139/24, reports identical after line-number
normalization); battery exactly 3,510/0/3;
run_builds 24 PASS / 1 FAIL (FUPoolCL, VecBits
intact) / 0 HELD; engine identity itemized to the
landing's lines (FUPool + the six ReadOperand
roots); standing fixtures PASS (stageffix at its
bar); demo (79, 5) and FTQ differentials PASS.
gen_engine md5 unchanged. THE BOUNDARY, documented
not landed: pyisa itself returns the table entry's
address as npc and never performs the load Spike
specifies (no mode check, RV64 entry size
hardcoded) - architectural completion awaits a
Zcmt-enablement ruling. The coverage boundary is
now exactly the 526 vector classes ((V)). Still
owed: (V); the Zcmt-enablement ruling; the
commit/push rulings. UNCOMMITTED.

## Step-1 configuration socket (2026-12-07) — LANDED + VERIFIED; VLEN is a configuration constant from the start, regeneration byte-reproducible

Priced in step1cfg_pricing.md (user ruling: "Land the
step-1 config socket as priced (stages A → B, before
V-0)"). Record: step1cfg_record.md. pyisa generation
(step 1) took NO configuration — VLEN lived as
hardcoded spellings (the isa_parser prologue literal,
VecBits defaults, the VLENB seed, 14 decoder.isa
sites). It now reads a checked-in configuration of
record, pyisa/riscv/isa_config.py (VLEN = 128,
VLENB = VLEN // 8). Extension enables stay runtime
over superset tables, untouched.

Stage A (reproducibility first): the static backend's
runtime-helper closure seeded its work queue from a
set, permuting the emitted helper blocks between
regenerations; the queue is now sorted. New checked-in
harness pyisa/regen_check.py (two staged regens,
black -l 79, 4-file byte diff + stamp check). The
one-time re-baseline's entire content delta is the 3
named stale _fdiv_diag lines (line-multiset proven);
decoder.py / isa_header.py / abi.json byte-identical.
libstatic_isa.so rebuilt from the re-baselined module
(123 @export symbols = the abi surface); sbfix /
scfix / zcmpfix PASS on it. regen_check PASS — two
independent regenerations byte-identical and
reproducing the checked-in set, demonstrated again
after Stage B.

Stage B (the socket): gen_riscv.py imports the config
and passes vlen into ISAParser (vlen=None lazily reads
the config, keeping direct callers working);
InstObjParams threads VLEN at snippet intake — the
two census shapes (a body local named vlen;
get_vlmax's second argument) rewritten over the one
stored snippet both generated forms derive from —
and _transform_vector_code's prologue becomes an
f-string over it; the abi writer stamps "vlen" into
abi.json; the hand-written runtime readers
(phase_dataclasses x3, riscv_isa's VLENB seed,
runtime's get_vlmax x2) import the config.
Coincidental 128s untouched. Generation log:
substitutions=14, the census count to the site.
Regeneration after Stage B is byte-identical to the
Stage A baseline except the abi's single additive
"vlen": 128 line. The 256 probe through the real
socket (a copy whose only edit is VLEN = 256 in its
isa_config.py) confines its delta exactly: isa_header
554/554 lines, every new line carrying 256; decoder
and static_isa.codon byte-identical; abi stamp only;
the Python backend self-consistent at 256 (VecBits
default 256, VLENB seed 32, Vmv1r_v an exact 256-bit
copy). 256 is a generator/oracle probe, not a
supported configuration.

Verification: battery exactly 3,510 / 0 / 3; sweep
695 / 139 / 24 clean roots, zero-delta in substance
(five reports carry only line-number shifts from
concurrent tree movement — gem5 HEAD advanced to
e47239bc8b during the window — identical after
line-number normalization); run_builds 24 PASS +
demo / 1 FAIL (FUPoolCL, VecBits first error intact)
/ 0 HELD; all standing fixtures PASS (pairfix
differential PASS; stageffix at its standing bar —
arm1's pinned cfg_entry_factory build failure, arm2
differential PASS); demo (79, 5) and FTQ
differentials PASS. gen_engine untouched (md5
89ca6e3e…).

V-0 CONSEQUENCE: this landing is BEFORE V-0 (the
pricing's order A). V-0's seam constant now sources
from riscv/isa_config.py — through the abi "vlen"
stamp emitted here — and its priced drift-guard
design is SUPERSEDED by the shared config read (both
guard legs read the same config; the guard is a
tautology). V-0 keeps its admission machinery and
the SB_VLEN chain downstream of the stamp. Still
owed: (V) (V-0 next, re-sourced per above); the
Zcmt-enablement ruling; the commit/push rulings.
UNCOMMITTED.

## V-0 — the vector representation + ABI stage (2026-12-07)

LANDED, UNCOMMITTED (record: v0_record.md). Vmv1r_v
is SERVED end-to-end in compiled land: representation
(a) as ruled — VecBits = VLEN//64 i64 lanes at the
export seam, Int[128] in the backend's internal
domain, the mirror type in gen_engine, and the
VecValue alias widening ComputeResult.vec_result to
Int[128] (no silent i64 truncation). The seam
constant sources from isa_config through the abi
"vlen" stamp (step1cfg): gen_sb_tables emits
SB_VLEN / SB_VEC_LANES, gen_engine reads SB_VLEN
from the loaded tables module; the pricing's drift
guard is superseded by the shared config read, and
what remains guarded is a malformed stamp — a
vec-carrying abi without a usable vlen makes
gen_sb_tables refuse and the bridge treat the
category as uncovered (both pinned). Backend:
VEC_ALU_VV admitted with allowlist {Vmv1r_v} only,
the VecBits ctor / get_element / set_element
transform surface, slot-numbered exports (a vec
result occupies VLEN//64 consecutive slots).
gen_sb_tables: lane-expanded externs, the VV arm
under the od lane convention (the k-th VecBits field
at od[SB_VEC_LANES*k .. +SB_VEC_LANES)). Bridge:
lane expansion + slot assembly + the covers() guard
(a landing find: covers() was stamp-blind). Dialect:
.get() at the two SB_TAG_TO_CATEGORY sites. The
priced i64 shift-combine was replaced on evidence —
Codon has no implicit int → Int[128] widening and
an i64 << 64 is a compile error — the generated arm
assembles through the VecBits value itself (byte
lanes via set_element, read back as .value), exact
in both lands. Population finding: the real vmv1r.v
word 0x9E5031D7 decodes UNKNOWN in pyisa (decoder.isa
SIMM3 sits at <12:10>, the spec encodes nr in
[17:15]) — the served arm uses hand-built snapshots;
the SIMM3 defect and the Vmv2r/4r/8r overflow defect
are .isa-source business for V-2/V-5, untouched here.

Verification: four-land differential exact (vecfix:
17 served patterns, 10 mirror seeds, boundary arms
Vadd_vv + Vmv2r_v asserting in both lands, the
population pin); regen_check PASS, isa_header +
decoder byte-identical, abi delta the one added
category; battery exactly 3,510 / 0 / 3; sweep
695 / 139 / 24 reconciled (clean engines vs the
cmjt baseline: 9 identical, 14 permutation-only,
FUPool's itemized delta only); run_builds 24 PASS /
1 FAIL / 0 HELD with FUPool's first error moved to
engine.codon:3368, 'List[int]' does not match
'List[List[str]]' — the _build_opclass_list fiction,
V-1's first named link; sbfix / scfix / zcmpfix PASS
unmodified, b4fix / cclfix / stageffix / pairfix
PASS; demo (79, 5) + FTQ differentials PASS.
Hand-written +716/−60 over the priced 430–690 (the
backend slot generalization + the mirror template).
The asserting boundary is now the remaining 525
vector classes. Still owed: V-1 (FUPool builds —
25/0/0) through V-5; the Zcmt-enablement ruling;
the commit/push rulings. UNCOMMITTED.

V-1 LANDED 2026-12-07 (user ruling: "Land V-1 with R2
(loud boundary at the vec dest copy; R1 widening
later)"; record v1_record.md). FUPool builds:
run_builds 25 PASS / 0 FAIL / 0 HELD — the gate fully
green for the first time. All 9 priced links landed:
L2 opclass annotation; L3 pipeline-stages hoist (the
pre-priced (T) fallback taken at reduced scope —
STOP-2: the absorption only reconciled
List[Optional[X]] returns, so _fill_pass now records
the fill proof for a declared List[X] return); L4
export-wrapper self-drop (argnames pairing; no other
clean root's export surface moved — STOP 4 clean);
L5/L6/L10 forward-parameter annotations; L7 the CSR
validator (gen_sb_tables packs pyisa's _CSR_INFO into
the flat SB_CSR_INFO table, 166 entries; dialect
sb_validate_csr_access; exhaustive 65,536-case
differential vs pyisa, 0 mismatches); L9 — STOP-3
triggered: the priced Optional["MemUopType"] form
was unresolvable in the engine, landed instead as a
runtime import + unquoted declaration (enum fold at
declaration, mirror Optional[int] in every tree)
plus the priced (T) fallback (a None-defaulted
scalar field's mirror annotation wraps in Optional);
L8 as R2 — ExtractedResult gains vec_dest_val (the
S-B split, Python land identical), and compiled
FUPool's vec dest copy is the new python_only
RAISING-STUB variant (aborts loudly, named; no
truncation, no zero stub). Two unpriced translator
fixes the links forced: the intern harvest now reads
dict-constant comparisons (category/pyisa_class
close), and a bare str at the top of an exported
method argument crosses as a real str — which also
retired the same refusal at LSQParent.insert_store
and SQStore.insert (sweep 695 -> 693 / 139 / 24;
IEW 166 and O3Core 200 unmoved, STOP 5 clean).
Verification: battery exactly 3,510 / 0 / 3; new
fixture fubuild PASS (scalar + fault + CSR arms in
lockstep; the opclass configure pin; the Vmv1r_v arm
as the R2 boundary arm — compiled FUPool aborts at
the vec dest copy, named AssertionError; the busy
arm landed as a saturation pin after a probe proved
busy unreachable by feeding in the default
geometry); vecfix / sbfix / scfix / zcmpfix /
l1dbuildfix / bankmapfix / b4fix / cclfix PASS
unmodified; stageffix at its bar; demo (79, 5) +
FTQ differentials PASS; regen_check PASS; cl_checker
at baselines. R1 (dest-channel widening) is later
work in V-2..V-5 territory and deletes the R2
boundary when it lands. Still owed: V-2..V-5; the
Zcmt-enablement ruling; the commit/push rulings.
UNCOMMITTED.

V-2 LANDED 2026-12-08 (user ruling: "Land the V-2
program as priced (V-2.0 → V-2a → V-2b → V-2c)";
record v2_record.md). 220 of 526 vector classes
served (613 of 919 covered); the asserting remainder
is exactly the 306 named (FP 101 → V-4; 134
stub-bodied LSU-in-VV + 64 VEC_LSU → V-3; the 7
exclusions → V-5). V-2.0: SIMM3 → [17:15] at the .isa
source; the Vmv2r/4r/8r bodies rewritten to form A
(low-register copy, group tails commented as
unimplemented under the single-dest contract; classes
stay unadmitted); the 371,653-word decode comparison
shows 19,456 transitions, ALL inside the vmv family
(STOP-5 clear); vecfix's population pin re-stated.
V-2a (core 92): the VTYPE helpers emitted flat in the
Int[128] domain (get_vlmax = (vlen·num)//(sew·den),
vlen default bound at generation); gen_sb_tables
DEFAULT_SRC re-sourced (vl → snap.old_vl, vtype →
snap.old_vtype, vm → word bit 25, scalar_val →
_od(od, 0); STOP-2 census precondition verified);
admission by name to 93; the sbfix/zcmpfix/vecfix
boundary arms re-pinned Vadd_vv → Vfadd_vv; fixture
vecaluA 2,790 four-land cases 0 mismatches +
monolithic spot-check 24/24. V-2b (width 74): the
priced sew=64 contingency fired — 38 of 74 classes
mismatched at sew=64 only, bridge 0 — and was landed
as priced, never by shrinking the grid: the width-edge
family in static_backend.py around the flat helper
sb_vec_pow2 (2**e mod 2**128, exact at e = 128): the
sew*2 mask/sign-dance sites route through it, wide
get_element shifts turn logical (sign fill masked),
undanced wide locals' body shifts turn logical
(danced locals keep arithmetic), and ordering
compares over taint-propagated wide values take the
sign-bit-flip form; vecaluB 2,055 cases 0 mismatches.
V-2c (mask/permute 53): the `.value` transform rule
(vec_params plumbed from cat_vec; pre-admission
emission byte-identical) and the get_element range
guard the batch-C differential caught (Codon masks
Int[128] shift amounts mod 128 — Vrgatherei16's
16-bit index reads under a sew=8 vl reached shift
240; shift ≥ VLEN now yields element 0); admission
to 220 (499 compute functions, 0 deferred); vecaluC
1,633 cases 0 mismatches incl. the vtype helper pin
(32 (vsew, vlmul) encodings through Vrgather_vv);
vecaluA/B re-run green against the guarded .so;
docstring truth 525 → 306 in the dialect + bridge
(the decline example is Vfadd_vv now); covers()
audit PASS (919 classes, 613 served, the uncovered
set exactly the 306 named). Verification at every
stage: sweep zero-delta 693 / 139 / 24 (per-root
reports byte-identical), battery exactly
3,510 / 0 / 3, run_builds 25 / 0 / 0, regen_check
PASS, abi diffs confined to VEC_ALU_VV tags,
isa_header.py / decoder.py byte-identical, standing
fixtures PASS (with the 2a re-pins), demo (79, 5) +
FTQ PASS. Still owed: V-2.5 (data path + R1, which
deletes the R2 boundary), V-3, V-4, V-5; the
Zcmt-enablement ruling; the commit/push rulings.
UNCOMMITTED.

## V-2.5 — the data-path program (2026-12-08) — LANDED + VERIFIED, UNCOMMITTED

Ruled as priced (v25_pricing.md; vl/vtype deferred
under (c), (a) queued as V-2.6). 2.5a (oracle):
pyisa's Phase A reader completed spec-driven —
v0/vec_src_2/scalar_val filled by srcRegSpecs
position, vm from machInst bit 25, the idx>0 guards
that zeroed genuine v0 sources dropped; probe found
the old positional fill also wrong for [VS2]-only
forms (.vi bodies read vec_src_1). Reader fixture
49/49 (30 full-state, 19 pinned-divergent).
STOP-1 fired as priced: the phased bodies build a
fresh VecBits, so elements outside a body's write
set return zero where monolithic execute()
preserves the old vd — named as the V-5 oracle
defect, pinned in the fixture's divergent shape.
2.5b (operand channel): snapshot phys_mask_reg;
RO base pack hook (identity outside the vector
cluster); the RO-Vector pack (five spec-position
layouts over the 220, census-verified, Vmv_v_v the
named [VS1]-only exception, v0 via bypass/rf_read,
8-lane layout [src0, src1, v0, src2] + scalar
overlay); _build_operands DELETED (−290; the CL
spec names it only inside the stale pre-seam §3.2
flow — staleness note in v25_record.md). Pack block
tests +9. vecpath Python arm green end-to-end vs
the oracle. vl/vtype has NO home in the model
under (c): the fixture stamps old_vl/old_vtype;
THE PRODUCTION FLOW COMPUTES VECTOR INSTRUCTIONS
AT vl=0 until V-2.6 lands ruling (a) (CSRFile
0xC20/0xC21 + 0xC22 seed + RO stamp rail +
Commit-ordered writeback via ADR 0040
trap_updates; its landing must demonstrate the
Execute-vs-Commit window, not assume it). 2.5c
(R1): FUDestResult.data folded to VecValue (the
ExtractedResult split stays), four VecValue(...)
wrap sites, _copy_vec_dest undecorated — the R2
raising stub greps OUT of FUPool's engine (0
occurrences); gen_engine gained the VecValue call
fold (source VecValue(x) → Int[VLEN](x), the
annotation fold's sibling) plus a literalize
companion (nested factory defaults carry
Int[VLEN] literals for VecValue-annotated fields).
The compiled arm exposed a latent seam-era defect:
FUOperandReq.operands_data's factory default was
[0]*4, truncating lanes 4..7 (v0, vec_src_2) at
every compiled export surface — widened to [0]*8
(MaxSrcRegs × VLEN//64 lanes, derivation on the
field). fubuild's Vmv1r_v boundary arm is a full
data arm (vec_abort.py retired); vecpath compiled
arm green (compiled bundles == Python field-by-
field, PRF tail == oracle shadow). Verification:
battery 3,510 → 3,519 / 0 / 3 (the +9 are the pack
block tests, named in the record), sweep zero-delta
693 / 139 / 24 in counts at every stage,
run_builds 25 / 0 / 0, regen_check PASS, demo
(79, 5) + FTQ byte-identical PASS, standing
fixtures PASS (sbfix's roundtrip restored to its
V-2-era baseline by a rider — it was the deleted
function's last consumer, missed at pricing;
scfix's no-handle arm stale since V-2a, both noted
in the record as owed fixture debt). Asserting set
unchanged at 306. Record: v25_record.md.
UNCOMMITTED.

## V-2.6 — the vl/vtype home (2026-12-08) — LANDED + VERIFIED, UNCOMMITTED

Ruled as priced (v26_pricing.md; ruling (a)).
2.6a (oracle rider): pyisa's phased vsetvl path
made real — the phase_executor rider as priced
(reader src guards; Phase C writer vtype key
0x0C1 → 0xC21, both `!= 0` guards dropped) plus
the evidence-driven expansion in the same defect
family: the reader fills src_val_0/src_val_1 and
the writer's dest from the machInst fields, the
VectorConfDeclare template tail constructs the
result (the generated computes returned
all-default zeros before — the model's vsetvl rd
writeback through the dialect was 0 in every land,
masked by posture (c)), the static_backend
dead-computation shortcut no longer fires for
keyword-carrying handler calls, and get_new_vl /
get_new_vtype gained flat Int[128]-domain forms
(oracle-faithful: vill is never set). readerfix
72/72 (23 SYSTEM_VSETVL cases, all phased, 0
fallback). 2.6b (state home + writeback):
CSRFile 0xC20/0xC21 are real trap-writable
entries (TRAP_WRITE_KEYS 12 → 14), 0xC22 vlenb
seeded at reset from the config (16), read-only
by discipline; ExtractedResult gains new_vl /
new_vtype; FUPool's SYSTEM_VSETVL site builds
bundle.trap_updates = {0xC20, 0xC21} (fault-
gated); ROB head-info flattens the pair; Commit
applies it at the batch retire walk (fp_dirty
precedent, with the priced rdy-hold). 2.6c
(stamp + mark + fixture): ReadOperandBaseCL
stamps old_vl/old_vtype from committed CSRFile
state for VEC_ALU_VV and SYSTEM_VSETVL (one base
site, both consumers); Decode marks the
funct3=111 OP-V family serialize-after (the
csrw EXTENSION 2 mechanism); vecpath converts
to interleaved vsetvl + vector ops through RO +
FUPool in both arms, trap_updates compared by
CONTENT in the compiled arm, end state PRF +
CSRFile vl/vtype == the oracle's. THE (c)
POSTURE IS RETIRED: the production flow stamps
and updates vl/vtype — vector instructions
compute at their architected vl. Two findings
named in v26_record.md: the pricing's Int-cluster
routing premise fails against the model's opclass
table (sb_decode_opclass gives SimdAddOp →
Vector cluster; the stamp is in the shared RO
base, so no model change resulted), and the
vsetvl family's register operands are declared
nowhere (pyisa classes and the model's decode
tables both return no src/dest regs for the
family), so the production AVL/vtype operand
feed and the rd writeback have no Rename path —
the fixture fills the implicit operands from the
machInst fields (readerfix pattern); fixing the
production feed is a gen_sb_tables matter, posed
as its own question. Verification: battery
3,519 → 3,531 / 0 / 3 (delta = the 12 new block
tests only, named in the record), sweep
zero-delta 693 / 139 / 24 with every per-root
hold exact, run_builds 25 / 0 / 0, asserting set
unchanged at 306, regen_check PASS, demo (79, 5)
+ FTQ differential PASS (engine delta confined
to the schedule-permutation class). Record:
v26_record.md. UNCOMMITTED.

## VSETVLFEED — the vsetvl production-feed fix (2026-12-08) — LANDED + VERIFIED, UNCOMMITTED

The V-2.6 finding is closed: the vsetvl family
declares its register operands everywhere. Root
cause was a scanner gap, not a missing declaration:
pyisa derives each class's src/dest specs by
scanning its .isa body, and the VConfOp bodies —
written in the xc dialect — fell through two gaps
in the parser's xc→fragment scan-rendering bridge
(the gate fired only for vec-element bodies, and
there was no dest rendering for xc.set_int_reg).
The fix completes the bridge in isa_parser.py
(+19/−3: gate widened to the scalar xc idioms,
`xc.set_int_reg(RD…)` rendered as `Rd = 0`) — the
only production-code change; the .isa bodies are
untouched and every downstream artifact moved by
regeneration. STOP-1 held exactly: regen delta =
the probed itemization (isa_header 39, decoder.py
40, static_isa.codon 11 diff lines, abi
byte-identical); the model's decode tables change
semantically at exactly tags 768–770 (Vsetivli
[]/["RD"], Vsetvl ["RS1","RS2"]/["RD"], Vsetvli
["RS1"]/["RD"]); static_isa_tables.py and
static_isa_compute.py byte-identical;
libstatic_isa.so rebuilt (127 sb_ symbols).
vecpath's machInst hand-fill block is deleted
(−29 lines) — the family now flows through the
generic construction in both arms, which PASS.
New word-level fixture vsetvlfeed: snapshots built
from the production tables only (never a machInst
fill), under a free-pool rename discipline with
Decode's x0-discard; 105 grid cases + an
interleaved vadd.vv stream (Python arm) and 15
compiled-carrier cases, rd writeback and CSRFile
vl/vtype compared against the monolithic oracle
per instruction. Block tests +6 (Decode +3,
Rename +3). Verification: battery 3,531 → 3,537 /
0 / 3 (per-dir delta exactly the new tests),
sweep zero-delta 693 / 139 / 24, run_builds
25 / 0 / 0, asserting set unchanged at 306,
regen_check PASS, readerfix 72/72 unmodified,
vecfix/vecaluA/B/C/fubuild PASS, demo (79, 5) +
FTQ PASS. Cm_mvsa01/Cm_mva01s (fixed architectural
registers) stay out of scope per STOP-3. The ELF
suites were not run; the first -p-/-v- run after
this landing is where vsetvl executes end-to-end
in anger. Record: vsetvlfeed_record.md.
UNCOMMITTED.

## V-3 — VECTOR LSU (2026-12-08) — LANDED + VERIFIED, UNCOMMITTED; STOP-4 fired (strided 32 excluded)

V-3a (oracle + seam) serves 32 population-A classes
(Vl{1,2,4,8}re{16,32,64}_v, Vle{8,16,32,64}_v,
Vle{8,16,32,64}ff_v, Vloxei/Vluxei{8,16,32,64}_v,
Vse{8,16,32,64}_v): pyisa reader completion by spec
position (the V-2.5a pattern), the `.append`
transform rule and `_body_result_class` (B1) in
static_backend, category admission by name,
gen_sb_tables' DEFAULT_SRC `base` entry,
`elem_sizes` declared on the model's ComputeResult,
libstatic_isa.so rebuilt (141 sb_ symbols), regen
byte-stable outside the two new categories. The
fault posture lands as the oracle has it (pyisa
memory never faults; vle*ff = regular load; no body
reads the mask; vstart absent everywhere — deferral
recorded). STOP-4 fired for the 32 strided classes
(Vlse{8,16,32,64}_v + Vlsseg{2..8}e{8,16,32,64}_v):
the xc→fragment transform collapses every
get_int_reg read to the single scalar_val, so phased
compute uses base as stride (probe-pinned); the
classes leave the served set, the defect (no
per-source scalar sourcing in the transform) is
named and queued to V-5 with the population-B
ruling family. Two further defects: the store_data
list/scalar name collision (fixed in gen_sb_tables
+ the bridge — the list rides vec_store_data), and
the vlNre (N>1) monolithic register-group defect
(pinned, not fixed; owned by the register-group
program / V-5). V-3a bars: battery 3,537 / 0 / 3,
sweep 693 / 139 / 24 zero-delta, run_builds
25 / 0 / 0, regen_check PASS, readerfix 108/108
(LSU arm added), veclsu seam fixture 396 cases
four-land exact.

V-3b (model channel) takes 23 single-dest classes
end-to-end (vle/vleff/vluxei/vloxei/vl1re/vse; the
9 vlNre group classes are seam-served only): the
RO-Mem pack (spec positions recovered from
per-source reg_class; loud assert outside the
closed census; the STD intercept recovers the full
VecValue from the packed lanes), the stamp gate
extended to the LSU categories, FUCompleteBundle's
vec list fields (ExtractedResult not widened) and
the vec siblings of the ADR 0030 FUPool→LSQ fire,
the lists riding a VecLsuPayload dataclass
(export-ABI representability; VLMAX-capacity list
defaults), the sequential per-element walker in
LSQParent over the existing DTLB/DCache ports
(translate responses diverted in the parent's
drain — no LQCore gate needed, the entry never
becomes eff_addr_valid; DCache responses diverted
at the parent's new dcache_load_resp bridge on the
cflow_hint walker marker; completion through the
existing resp currency; zero-base assembly, the
STOP-1 convention), and SQStore's own walk
(set_vec_payload as a direct entry write, the
set_phys_addr divert, per-element writeback drain,
per-element ack counting). Verification: veclsu
model fixture 23/23 end-to-end vs the monolithic
oracle; fuvec compiled-carrier fires identical +
replay to the same end state (3/3); battery
3,548 / 0 / 3 (delta exactly the 11 new block
tests); sweep zero-delta 693 / 139 / 24 with
per-class counts identical to V-3a; run_builds
25 / 0 / 0; regen_check PASS; covers() audit:
served 220 → 252 (645 of 919), asserting remainder
exactly 274 (FP 101 + population B 134 + strided
32 + 7 exclusions); standing fixtures PASS, demo
(79, 5) + FTQ PASS. Population B untouched.
Record: v3_record.md. UNCOMMITTED.

V-4 (2026-12-08, ruled "Land V-4 as priced
(V-4a → V-4b → V-4c)"): vector FP — the prologue
completion (SBFloat __truediv__/__neg__/__abs__,
the (−0)+(−0) zero-sign correction in __add__,
sb_round_dbl wrapping every FP BinOp so the
compiled land rounds per-step exactly like
Python, sb_sqrt_dbl, sb_isinf/sb_isnan/
sb_copysign/sb_float_from_int/sb_float_lit/
sb_widen4096) and the static_backend vecfp
transform (bits_to_float/float_to_bits to the tag
forms, float()/int() rules, math.* rules, FP
type tracking), admission by name of the 49
V-4a classes; then the VD two-half fix
(isa_parser rule 8 → vec_src_2, blast radius
exactly 8 reads; phase_executor fills vec_src_2
per the VD spec; regen_check PASS) and admission
of the 51 V-4b classes (FMA, widening MAC,
converts, reductions); then the model channel:
ReadOperandVectorCL's FP pack arms ([VD,VS1,VS2]
→ [2,0,1], [VD,RS1,VS2] → [2,−1,1],
[VS1,RS1,VS2,VS3] → [0,−2,1,2] with the scalar
diverted to lane 8, keyed on pyisa_class as
literal equality chains — set membership breaks
the interning closure) and gen_sb_tables
disposition (a) (the generated VV arm sources
scalar_val per-tag through _sb_vv_scalar: od[8]
for the 8 FMA .vf tags). Served oracle-faithfully
with divergences named, not fixed (vfclass bits,
vfncvt_rod, vfrec7/vfrsqrt7 exact forms, the
.vf INT-file provenance; NaN payloads and the
oracle's raise domains out-of-grid and pinned;
frm and fflags need nothing). New fixtures
vecfpA (2,495 cases), vecfpB (1,983 cases),
vecfpC (end-to-end, both arms; the compiled
arm pins the gen_engine feed-slot bound —
operands_data flattens to the default's 8 slots,
so the FMA .vf lane 8 cannot cross into the
compiled carrier — at its exact shape);
readerfix FP arm 148/148 with three pinned
pyisa cross-land divergences (compare/slide .vf
FP-file provenance, the .wf monolithic
non-computation, the .vf MAC monolithic
no-write). Verification: battery 3,554 / 0 / 3
(+6 exactly, the ReadOperand FP pack tests);
sweep zero-delta 693 / 139 / 24; run_builds
25 / 0 / 0; regen_check PASS; fp_diff
1,125,300 / 0; covers() audit: served 252 → 352
(745 of 919), asserting remainder exactly 174
(population B 134 + strided 32 + 7 exclusions +
Vfmv_f_s, never admitted — V-5 recategorization
rider); standing fixtures PASS, demo (79, 5) +
FTQ PASS. End-to-end scope: 100/100 FP classes
in the model channel, 92/100 through the
compiled carrier (the 8 FMA .vf blocked by the
named feed bound). Record: v4_record.md.
UNCOMMITTED.

V-5 — CLOSE-OUT (2026-12-09, ruled V5-R1 = (c)
split by completion shape, V5-R2 = (a) fix
tail-zeroing at the source; staged V-5a → V-5f):
the (V) program CLOSES. V-5a: the operands_data
capacity truth-up ([0]*11 — 8 dialect lanes + the
FMA .vf scalar lane + the vd pair; the
translator-side generalization stays rejected)
flips vecfpC's compiled-replay pin (FP compiled
scope 100/100), and the _rewrite_xc_calls
per-source scalar dispatch (rs2-shaped get_int_reg
args → operands.src_val_1; census exactly the 32
strided sites) re-admits the 32 strided classes
(STOP-2b held exactly: execute() bodies
byte-identical, abi +32). V-5b (R2 (a)): the
phased prologue seeds result_vec from the new
reader-filled vd operand; the model chain
(snapshot phys_old_dest_reg — RenameMap's
rename_prev_phys_reg through Rename/Dispatch —
the Vector pack at lanes 9..10, the Mem pack at
6..7 for loads, FUPool's vec_old_vd latch,
LSQParent's walker seed with masked-placement
assembly) carries the same seed, and every served
family re-arbitrates at FULL-WIDTH equality (the
19 STOP-1 pinned-divergent readerfix cases flip
to exact; judgment call recorded: vd added only
to VecAluVVOperands — the parser categorizes every
non-memory vector class VEC_ALU_VV, so the four
sibling dataclasses serve no generated class).
V-5c: the recategorization rider — a VD-local
scalar write renders as a dest in the scanner
bridge (the vsetvlfeed precedent), a single
scalar-dest vector class categorizes
VEC_EXTRACT_TO_SCALAR, its operands dataclass and
reader are completed, and Vmv_x_s / Vcpop_m /
Vfirst_m / Vfmv_f_s are admitted with a compiled
carrier differential (vecext, 54 cases × 4 lands;
the arbitration caught and fixed the extract
writer's missing FD dispatch); Vcompress_vm joins
the VV allowlist (veccomp, 45 × 4). V-5d: the
OPFVF investigation (STOP-8b, mirrored) — Spike's
VI_VFP_WF_LOOP_WIDE reads vs2 at the double width
for .wf, so the pricing's dsew token is a red
herring and both lands' bodies are spec-correct;
the widening .wf pair and the widening-MAC .vf
family diverge ONLY through the .vf provenance
pin (8d), and readerfix's pins are re-expressed in
the provenance form with FP-seeded agreement
checks (FP arm 12 → 15). Item 9 lands
description-side (no STOP-9 fallback): operands
.isa gains 'Rp1b' (the bare RP1 field), the fixed
a0/a1 operands take the A0Reg/A1Reg constant-field
form (runtime accessors + _SPECIAL_REGS,
gen_sb_tables _DECODE_CONST_FIELDS, the isa_header
import list — the StackPointerReg precedent in
all three places), the scan-lines bridge renders
the pair's register shapes gated on its bits(9,7)
+ bits(4,2) signature, _read_zcmp_mv becomes the
generic spec-driven fill (its hardcoded a0/a1 was
wrong for cm.mva01s), and the templates bind dest
operand names for the generated write section;
ccmv fixture 72 cases × 4 lands, Decode tests +2.
Observed and named, not fixed: the pair's slot-0
register is the raw RP1 field in pyisa's bodies
where Spike (RVC_R1S) and gem5 C++ (StackRegs)
both apply the +8 mapping — an oracle-semantics
question for a future ruling; the declaration
follows the bodies, as priced. V-5e (R1 (c)): the
15 single-dest population-B bodies authored at
the .isa source (vsse/vsuxei/vsoxei mirrored from
vlse/vluxei/vloxei, vl1re8 from vl1re16, vlm/vsm
byte-granular at ceil(vl/8)) with the store-side
operand contract completed (dataclass fields,
spec-driven store reader, the RO-Mem pack's
strided/indexed store shapes with the
category-relative idx lanes); veclsu seam fixture
79 classes, model fixture 42 classes 0 failures
incl. the mask pair's ceil edge. V-5f: sbfix's
roundtrip comparison learns the S-B split and
both no-handle arms re-pin to Vmv2r_v (scfix's
arm made gating); the exceptions audit runs in
both directions. FINAL ACCOUNTING: served 404 of
526 vector classes (VEC_ALU_VV 321,
VEC_EXTRACT_TO_SCALAR 4, VEC_LSU_UNIT_STRIDE_LOAD
62, VEC_LSU_UNIT_STRIDE_STORE 17), covered 797 of
919; exceptions exactly 122, every one named with
its owner — the register-group / LMUL program:
segment loads/stores 112 (Vlseg/Vsseg/Vssseg),
whole-register group loads at EEW8 3 (Vl2re8_v,
Vl4re8_v, Vl8re8_v), whole-register group stores
4 (Vs1r_v, Vs2r_v, Vs4r_v, Vs8r_v), register-group
moves 3 (Vmv2r_v, Vmv4r_v, Vmv8r_v). Two named
oracle pins stand (classes served): (8a) the
vlNre monolithic register-group defect (phased
lists are the serving oracle; LMUL-owned), (8d)
the .vf scalar provenance divergence (the seam
follows the phased reader's uniform INT
provenance; reopening is a semantics ruling).
The registry lives in static_isa_dialect's
boundary note and is enforced by the audit
fixture. (The pricing table's parenthetical
covered figure for R1(c), 779, undercounts the
abi measure by 18; the served 404 and exceptions
122 agree with the abi exactly.) Verification at
the close: battery 3,565 / 0 / 3 (V-5's priced
new tests: +5 V-5b pack/walker, +2 V-5c extract
pack, +2 V-5d Decode, +2 V-5e store pack, over
the 3,554 V-4 close); sweep zero-delta 693 / 139
at every stage; run_builds 25 / 0 / 0;
regen_check PASS at every regen with deltas
itemized to the named classes; standing fixtures
PASS incl. the repaired sbfix/scfix; demo (79, 5)
+ FTQ PASS. POST-CLOSE OBLIGATIONS (not landing
bars): the ELF -p- (204) / -v- (173) suites have
never run against the (V) stack — the first run
needs the user's explicit go-ahead and produces
the no-handle dependency map; a commit/push
ruling for the whole uncommitted stack (step-1
socket through V-5) is still owed; the LMUL
program owns the 122 exceptions, the vlNre pin,
and multi-dest completion currency. Record:
v5_record.md. UNCOMMITTED.

## Run-able layer (2026-12-09/10) — generation half LANDED + VERIFIED; NAMED STOP at the R-7 build; UNCOMMITTED

Priced in runable_pricing.md; driver (a) (Python driver
through the export ABI) ruled by the user 2026-12-09.
Stages R-1…R-6 landed in order: O3CoreCL 200 problems →
140 → 80 → 61 → 49 → 9 → **0** (the two dynamic-Python
mechanisms first — snapshot_from_pyisa via
@codon_cl_python_only, PRF's dynamic-name getattr →
indexed container; then the IQ dict records, the B.2
RenameInstRecord conversion, the declaration-at-construct
clusters, B.8's S-E dialect bridges with a 217,691-word
differential at 0 mismatches, B.5's lambda signatures and
the BAC _squash_bound triple form). §B.7 sequence, stated
plainly: the pricing's disposition (i) (a construct-local
wrapper keeping Decode's _decode_inst interface in place)
was landed mid-flight in R-6; the user then ruled
(2026-12-09) that s._decode_inst be REMOVED from DecodeCL
entirely, superseding disposition (i) and, for this one
interface, the 2026-12-02 leave-as-is ruling; the other
two 2026-12-02 interfaces are untouched. R-7 enrollment
landed (BUILD_TIMEOUTS O3CoreCL 1800, FIELDS_ALL
{O3CoreCL}; census ~290–313 s, no doubling; core engine
~201k lines) and RenameCL reached BUILD PASS through the
sub-build chain (translator fixes R-7e…R-7u and the model
fixes itemized in the record). The core build then stops
the program — NAMED STOP: (1) plain-class mirrors are
missing (TageCheckpoint, PredSide, ROBEntry are named in
the engine, never emitted; first error TageCheckpoint at
the Gshare StorageManager's write_entry); (2) the
None-product StorageManager plan is a chimera — Bimodal
chkpt, Gshare chkpt (payload (bool, int, TageCheckpoint))
and BPU hist_buf (payload = ANB row dicts) share the one
('lambda', None) plan key, its _state_data typed
Tuple[bool, int] against a Tuple[bool, int, TageCheckpoint]
write_entry, _make_fresh_entry emitting
`return cfg_entry_factory()` verbatim; §C expected B.5 to
retire this hole and the build arbitrated otherwise;
(3) a bounded folded-If init-replay gap (Gshare's guarded
SM block replays verbatim) is understood and named as the
follow-on's first item. R-8 (host-callback driver) and
R-9 (rv64ui-p-add differential) not started — they depend
on the core build. The R-9 Python golden ran: 2,140
cycles / PASS under the worker configuration the pricing
cites, against the pricing's recorded 2,463 — the
discrepancy must be resolved before the exact-equality
bar can be applied as written; the bar was not relaxed.
Verification at the stop: sweep 693 / 24 clean →
**58 problems / 38 clean roots** (the 58 are the priced
off-path remainder); battery **3,565 / 0 / 3** flat;
run_builds 39 clean roots enrolled, **27 BUILD PASS /
12 BUILD FAIL** (the 12 are newly-clean roots' first
builds; first-error census in the record; the 25 baseline
roots all still pass, RenameCL a new pass); standing
fixtures PASS (41; pairfix/stageffix dirs gone from /tmp,
sdfix pre-broken against HEAD); demo (79, 5) + FTQ
differentials PASS. Record: runable_record.md.
UNCOMMITTED.

## Build tail (BT-1…BT-4) — CLOSED with two named re-prices, 2026-12-09

BT-1 (plain-class mirrors: ROBEntry + TageCheckpoint, the
Int[400] coercion family, wiring/forward signature seeding,
the generalized export relief), BT-2 (the ('lambda', None)
chimera retired by the RAS-pattern conversion: BPChkptEntry
+ ANBRow) and BT-3 (folded-If init classification) landed
to their bars. BT-4 landed for eight of its twelve roots
(O3ControlCL, CSRFileCL, DecodeCL, FetchCL,
PerThreadFetchCL, PhysRegFileCL, BimodalV2CL + the
O3Control chain) and un-refused five more (BACV2, IEWCL,
ROBCL, WriteBackCL, BimodalV2CL now generation-clean).
The core build — and with it R-8/R-9, whose gate it is —
stops on two design pieces the pricing's STOP discipline
names for re-pricing: (1) WriteBack's rf_write/fflags_write
caller-port arrays (helper-built, 2-D, programmatically
wired, runtime-indexed — outside the M3 array machinery's
shape), blocking O3CoreCL/IEWCL/WriteBackCL at the field
declaration; (2) the mixed-type state-entry dict family
(IQ/LQ/SQ/DTLBProbe entry dicts under List[Dict[str, int]]
annotations — no dict-record conversion exists in the
dialect), blocking DTLBProbeCL/LQCoreCL/LSQParentCL/
SQStoreCL and waiting inside the core behind (1).
FrontendV2's tail is the third named item: Gshare's
plan-shared two-query chkpt_reader port, and behind it the
name-keyed dataclass registry's BTBWindowRecord collision
(both model-side resolutions reverted on battery evidence).
Final state: run_builds clean roots 44 (was 39), BUILD PASS
35, generation-refused 43 problems (was 58, no root worse);
battery 3,565/0/3 flat; standing fixtures 43/44 (sdfix
pre-broken); demo (79, 5) + FTQ differentials PASS; the
BT-1 path_fold fixture PASS. R-8/R-9 not started; the R-9
golden stands at 2,140 cycles / digest 8554eb44… for the
future landing. Record: buildtail_record.md. UNCOMMITTED.

## Build tail 2 (2026-12-10, user: "Land the tail as priced, including (M1) — 44/44")

Priced in buildtail2_pricing.md; record:
buildtail2_record.md. Piece 1 (translator dispatch2
nested caller arrays) landed by the first agent;
WriteBackCL builds. Piece 2 landed in full: the
entry-dict → dataclass conversions (DTLBProbe, LQ, SQ,
LSQParent incl. PendingExecSlot/VecWalker/SplitRecord,
IntIQ/MemIQ with producer_seqnums kept a Dict field and
alloc_no the conditionally-born field), with the
gray-box test conversions in the LSQ/IQ/IEW/FTQ/Tlbi
dirs. The BACV2 rider landed (one annotation site;
the bus is BACBackwardCtrlBus). Piece 3 landed:
(T1) module-qualified dataclass registry identity
(dc_key mangling, home-module resolution across fields,
signatures, bodies, defaults — BTBWindowRecord's two
layers now emit distinctly), 3(i)(b) the chkpt_reader
port split (liveness census: no consumer of the L2
payload path; the latent ghr-int wrong-value path
closed), (M1) the BTB boundary conversion +
install-test re-pointing to the bank's storage read
path. Translator arms landed with the pieces: caller-
proxy target-signature adoption, the provable-fill
empty-list arm, seeded-locals declared-return seeding
+ depth fix, IfExp None-guard narrowing, return
Optional promotion, mechanism F count-guard + loop
break-guard unpack forms, and the classmethod-helper
carry (params routing classmethods; model-side wrappers
at the four call sites). Final arbitration:
run_builds 44 enrolled / 39 BUILD PASS / 5 BUILD FAIL;
sweep 43 problems (exact); battery 3,565/0/3 (exact).
The five fails are named stops in the record: (A)
predict_ft's two-type return (BACV2, FrontendV2 — an
unpriced §1.1/§1.8 interface seam; dispositions are a
port split or gentime specialization, both needing a
ruling), (B) LSQParentCL's _check_inst sig-record
divergence, (C) O3CoreCL's root cfg splat/defaults
(the _control_kwargs bindings), (D) IEWCL's nested
None-seeded bucket lists in IQCL._dispatch_method.
R-8/R-9 NOT started — the gate (O3CoreCL BUILD PASS)
did not open; the R-9 bar stands (suite-default
config, 2,140 cycles, digest 8554eb44…a24d9).
UNCOMMITTED.

## Build tail 3 (2026-12-10)

User ruling: "land others as priced" — Stops E + A + B +
D of buildtail3_pricing.md (Stop C carved out to the
cfg-hoisting program; Stop A as (a) the port split).
Every priced mechanism landed and its witness error is
cleared: (E) the BAC train-buffer narrowing as an
annotated binding at the producing site (the guard makes
None unreachable — the priced hard stop did not fire);
(A) the predict_ft port split — shared derivation
returning a no-Optional (armed, predict_args,
provisional_args) triple, two leg wrappers and ports
(`predict_ft` §1.1 / `predict_ft_accept` §1.8), the rdy
guard split along the same branch, BAC consuming each
leg under its own name, tests re-pointed per leg with
assertions preserved (BACV2 134, BPU 696/2, FrontEnd 21);
(B) (B-i) declared returns on StoreSet's three closures,
carried into both sig records, plus the annotated-binding
narrowing inside _lfst_lookup — (B-ii) not taken
(StoreSet 22, LSQParent 280, LQCore 131, SQStore 120);
(D) (D-i) in gen_engine.py: nested seeded evidence in
_scan_seeded_locals (deep stores type the row, the fill
counter is recorded; range induction variables type
INT), the empty-typed-row seed rewrite, the count-bounded
slice arm with its per-body narrow helper, and a
companion child-rdy arm (a child callee port's `.rdy()`
rewrites to the mirror's `_rdy` method). The landing
does NOT reach 43/44: final arbitration run_builds
39 PASS / 5 FAIL, sweep exactly 43 (composition
unchanged), fixtures 46/47 (sdfix pre-broken), demo
(79, 5) + FTQ differentials PASS. Behind each priced
stop stood a further latent error of a different family,
now named stops for pricing: T3-α the TAGE stage-port
facade (window_result/checkpoint_image are value ports
the non-TAGE cpred_l2 engines cannot honestly stub;
BACV2, FrontendV2), T3-β the caller-port proxy harvest
of defaulted parameters (translate_req arity,
translate_result kwargs; LSQParentCL), T3-γ the
polymorphic cluster accessor _get_cluster_iq (IEWCL);
O3CoreCL still fails in the _control_kwargs region —
Stop C, the cfg program's. Battery read 3,380/185/3 with
all 185 failures traced to a foreign uncommitted
dispatch_cl.py edit (cluster_base UnboundLocalError),
not this landing. UNCOMMITTED (gem5 af9e961898,
pymtl3 2d254288).
- BUILD TAIL 4 (priced buildtail4_pricing.md; record
  buildtail4_record.md): α-1, β-1, γ-3 all landed.
  α-1: the five-port TAGE stage-port facade stated on
  GshareV2CL/BimodalV2CL (command ports no-op rdy True;
  window_result rdy False returning the stored field born
  via the M1 annotated-factory idiom; checkpoint_image
  rdy False returning (0, path_folds(0))), plus four
  companions (the _vet_l2_members annotated binding, the
  WindowResult/SlotPrediction BT-1c mirror typing, the
  BTB agrees-chain boundary restatement with declared
  records on both defs, the window_at path_mode tail).
  β-1 (the landing's only translator change): 
  _emit_caller_proxy states the single resolved target's
  FULL signature (names+defaults recovered via the BT2-2
  def-node precedent, defaults via _sig_default;
  positional forwarding) when the priced shape holds,
  else the pre-BT4 emission byte-for-byte. Mandatory
  census over the 57-root roster under PYTHONHASHSEED=0
  with a validated canonical form (pristine-vs-pristine
  control identical): 33 roots identical, 13 refused on
  both sides, 4 roots differ (IEWCL, LSQParentCL,
  O3ControlCL, O3CoreCL) and every differing chunk is a
  *_Proxy class — 88 proxies, all verified defaulted-
  target, in-pattern. Two LSQ companion families landed
  (two-record entry locals at the identity-tie gate and
  _retranslate_stale; the set_phys_addr is_frag1 bool
  seam in SQStoreCL/LQCoreCL). γ-3: _get_cluster_iq
  split into four typed accessors in iq_cl.py; the
  pending-tuple probe diverged (Int 2-tuple, Mem
  3-tuple), so the match-accessor fallback landed
  (Tuple[bool, int], exact under the verified
  producer_seqnum invariant); Mem legs return scalars
  directly (MemIQEntry ≠ IntIQEntry). The landing does
  NOT reach 43/44: run_builds 39 PASS / 5 FAIL, sweep
  exactly 43 (composition unchanged), battery
  3,380/185/3 with all 185 verified first-hand as the
  foreign dispatch_cl.py edit's cluster_base
  UnboundLocalError (the conditional bar's accounting),
  fixtures 46/47 (sdfix pre-broken), demo (79, 5) + FTQ
  differentials PASS, no test re-pointed. Two new
  design-size stops named for pricing, NOT improvised:
  T3-δ the BPU's TAGE-leg call shapes vs the non-TAGE
  cpred_l2 ports (window_at List[int] image vs int ghr;
  train_req 4 scalars vs the CPredTrainReqV2 record
  ADR-0050 D4/D6 deliberately excludes d6_sat from) —
  BACV2 and FrontendV2 fail first at _issue_tage_accepts;
  T3-ε caller ports with non-1-level binding chains are
  dropped from the mirror (LSQParent's fu_nack alias
  re-export; IEW's non_spec_int grandchild wiring) —
  LSQParentCL and IEWCL. O3CoreCL still fails in the
  _control_kwargs region — Stop C, the cfg bundle
  program's, which is next (B-0…B-5 as priced in
  cfgbundle_pricing.md; β-1's census is its attribution
  baseline). UNCOMMITTED (gem5 af9e961898,
  pymtl3 2d254288).
- BUILD TAIL 5 (priced buildtail5_pricing.md; record
  buildtail5_record.md): δ(a) and ε-1 landed. δ(a): the
  BPU's cpred_l2 TAGE legs split — cpred_l2_window_accept
  and cpred_l2_train_tage added (both existing names keep
  their shared forms; shape unification stays rejected
  per ADR-0050 D4/D6; CPredTrainReqV2's field set
  untouched). The fan-in probe FALSIFIED the priced
  primary wiring (two caller ports onto one unannotated
  callee: one signature wins, the other leg breaks), so
  both new ports wire unconditionally to per-engine
  callees — TAGE forwarders into the existing methods,
  α-1 facades on Gshare/Bimodal (train facade returns
  False per D5); cpred_l2_train_req's wiring is
  gentime-branched to a record-shaped TAGE facade.
  counter_at disposed of as priced (wired, never called;
  named latent, not split). Two companions inside the
  reserve: the facade methods' annotated params (the
  types are the contract), and C-δ1 — the BT3-E annotated
  binding at _apply_predict_effects' Optional unpack,
  proven pre-existing against the baseline engine.
  ε-1 (the landing's only translator change; gen_engine
  4442bcec… → 0e8649e3…): _classify_augassign admits the
  (1, ≥3) wiring shape; the seeders count an alias-fired
  port as used; and — the named refinement — the alias
  branch harvests caller-port bottoms' signatures onto
  the owner plan (without it the seeders would emit
  0-arg materializations against 2-arg calls). The
  44-engine diff census is CLEAN: 41 engines canonically
  identical; LSQParentCL, IEWCL, O3CoreCL differ only by
  the fu_nack and five non_spec_* proxy/placeholder
  materializations. The landing does NOT reach 43/44:
  run_builds 39 PASS / 5 FAIL, sweep exactly 43
  (composition unchanged), battery 3,380/185/3 with all
  185 verified first-hand as the foreign dispatch_cl.py
  edit's cluster_base UnboundLocalError, fixtures 46/47
  (sdfix pre-broken), demo (79, 5) + FTQ differentials
  PASS, no test re-pointed beyond δ(a)'s additive
  hasattr extension. Two new design-size stops named for
  pricing, NOT improvised: T3-ζ — the Scanner's
  connection rewrite chases exactly one hop, so a caller
  port connected to another caller port (the BPU's
  cpred_train_release_head → Gshare's chkpt_release_head
  → the checkpoint SM's release_head) emits a call on an
  attribute no mirror carries; proven pre-existing in
  the baseline engine's text; BACV2 and FrontendV2 fail
  there, past every δ leg. T3-η — a body reads a child
  caller-port object in boolean context
  (if s.sq_store.tlbi_inv:) and proxy classes carry no
  __bool__; proven pre-existing (the ε census shows the
  site byte-identical); LSQParentCL fails there, past
  fu_nack. IEWCL fails inside DispatchCL's plan on the
  foreign edit's own RenameInstRecord declarations, in
  the pricing caveat's exact terms. O3CoreCL still fails
  on the cfg surface — Stop C, the bundle program's,
  which is next (B-0…B-5 as priced in
  cfgbundle_pricing.md; ε-1's translator, md5 0e8649e3…,
  is its attribution baseline). UNCOMMITTED (gem5
  af9e961898, pymtl3 2d254288).
- BUILD TAIL 6 (priced buildtail6_pricing.md; record
  buildtail6_record.md): ζ-1 and η-3 landed; the priced
  bar 42/44 is REACHED. T3-ζ as ζ-1 (the landing's only
  translator change; gen_engine 0e8649e3… → e1211480…):
  _chase_conn iterates the Scanner arms' one-hop
  connection substitution — each hop resolved in the
  owning plan's own connections table, visited set +
  hop cap 8, one-hop emission byte-identical outside
  the family. The 44-engine diff census is EXACTLY as
  priced: BACV2, FrontendV2, O3CoreCL differ, each by
  the one line self.cpred.chkpt_release_head(tid) →
  self.cpred.chkpt.release_head(tid); IEWCL identical;
  the six latent IEW chains emit nothing before or
  after. BACV2 and FrontendV2 BUILD PASS (FrontendV2
  under run_builds' S-C extern-link rule). T3-η as
  η-3 (user ruling 2026-12-11, over the priced η-1):
  the hasattr(s.sq_store, "tlbi_inv") probe at
  lsq_parent_cl.py:3085 is deleted — constantly True
  (sole sq_store class; the port declared
  unconditionally), the forward unconditional; the
  engine diff against baseline is exactly that site.
  PARKED, NAMED, NOT FIXED: resolve_introspection's
  component branch returns "direct" for hasattr (a
  kind change — an existence probe becomes a value
  read); the defect stands with NO live site (the
  census's only component-target introspection site
  was this one) and is owned by no priced program.
  Three companions behind η in the one blk function
  blk_LSQParentCL_up_process, each proven pre-existing
  by byte-identity in the baseline engine, the reserve
  again consumed by family rather than by site
  (tail-4 precedent, ~12 model lines total): C-η1 the
  insert methods' size/vaddr None sentinels stated as
  Optional[int] (params + PendingInsert /
  PendingInsertSQ fields; the drains' is-not-None
  checks prove the sentinel live; LQCoreCL and
  SQStoreCL standalone builds pass under the retype);
  C-η2 the tree's only .get(k, None) loses its
  explicit default (probe-verified: Dict[int,int].get
  with a None default does not realize in Codon, the
  bare get does; Python-identical); C-η3 d_lo's None
  sentinel becomes its own fallback value paddr
  (value-identical on every path). LSQParentCL BUILD
  PASS. Final arbitration: run_builds 42 PASS / 2
  FAIL — IEWCL on the foreign dispatch_cl.py edit's
  own added expression (foreign-edit-bound, in the
  pricing caveat's exact terms; the edit still
  present, diff stat identical, untouched) and
  O3CoreCL on the cfg surface (Stop C, bundle-owned,
  the same splat error text as tail 5). 43/44
  required the foreign edit's departure, which did
  not obtain. Sweep exactly 43 (composition
  unchanged); battery 3,380/185/3 with all 185
  verified first-hand as the foreign edit's
  cluster_base UnboundLocalError (Dispatch 39, IEW
  74, Fetch 1, MMU 1, Testbench 70 — 67 direct + 3
  via subprocess stderr, as tail 5); fixtures 46/47
  (sdfix pre-broken); demo (79, 5) + FTQ
  differentials PASS; no test re-pointed. Next: the
  bundle program B-0…B-5 on the ζ-1 translator
  baseline (e1211480…), whose B-5 arbitration is the
  shared run at 44/44, then R-8 + R-9. UNCOMMITTED
  (gem5 af9e961898, pymtl3 2d254288).
- **CFG bundle program LANDED 2026-12-11**
  (record: cfgbundle_record.md; priced
  cfgbundle_pricing.md, ≈1,650–2,500 lines, form (i)
  unpack-at-construct, 38 bundle types). B-0
  mechanisms (dotted --param cfg.<field>=…, the
  eng_configure bundle-default arm, bundle-field
  delivered-value reads, guard-off caller-array
  registration, init-fold bundle seeding; CFGB-3
  recursive sequence literalization; CFGB-5 per-field
  bundle evaluation + per-field init-fold seeding +
  the ast.fix_missing_locations fix in
  _eval_in_scope) → B-1 Frontend (15 classes) → B-2
  O3Control (6) → B-3 IEW (15 + 8 **kwargs shells) →
  B-4 core (CoreCfg, 23 fields; _control_kwargs splat
  deleted; cfg_num_arch_int_regs kept as the -1
  derive-sentinel field on the TB-caller census;
  arch derivation in the patch-the-INT-entry form) →
  B-5 guard + full arbitration. cfg_guard.py GREEN
  (37 bundled classes, 38 sites, 0 failures; 24
  frozen pre-existing divergences). Per-wave cfgdump
  arbitration EMPTY at every wave (whole core 64
  components / 945 fields vs the pre-program
  baseline). run_builds 44 clean roots, 42 BUILD
  PASS — IEWCL on the foreign edit's DispatchCL
  mirror lines, O3CoreCL on the foreign edit plus a
  standing CSRFileCL fflags_arch_read Callable-typing
  wall at core depth (wiring identical to baseline;
  NOT bundle-caused); O3CoreCL generation 0 problems
  in both the default and the L2-gshare
  configurations. Sweep 41 (bar ≤43; BPU 3→1, rest =
  tail 6). Battery exactly 3,380/185/3, all 185
  verified first-hand as the foreign edit's
  cluster_base UnboundLocalError (Dispatch 39, IEW
  74, Fetch 1, MMU 1, Testbench 70). Both cycle
  goldens (2,140 suite-default; 2,136 L2-gshare) NOT
  RUN — the Python-model golden driver crashes at
  dispatch_cl.py:1251 in both configurations;
  blocked on the foreign edit's departure, reported
  as such, never as passed or failed. DEFERRED,
  named: DispatchCL's own cfg migration (DispatchCfg,
  5 fields) — dispatch_cl.py untouched per the
  foreign-edit constraint (diff stat unchanged, 208
  insertions / 257 deletions); IEWCL's Dispatch site
  still passes flat kwargs, which works because the
  class is unconverted. Also corrected on the record:
  the early cfgdump baseline loader was vacuous
  (shadow never took sys.path precedence); the fixed
  loader re-verified the wave diffs genuinely EMPTY.
  UNCOMMITTED (gem5 af9e961898, pymtl3 2d254288).
  Next: R-8 + R-9; the goldens re-run when the
  foreign edit departs.
- BUILD TAIL 7 (priced buildtail7_pricing.md; record
  buildtail7_record.md): the CSRFileCL core-depth
  fflags defect landed as M-1 — call the port, not
  .method(). One model file (csr_file_cl.py), 13
  lines: s.fflags_arch_read() and
  s.instret_count_read() at the family's exactly 2
  sites, plus the body-1 comment restatement (the
  port call dispatches through the port's method
  chain to the same callable; the suite's
  .method.method stub is reached unchanged — CSRFile
  suite 58 passed, the stub file 56 passed, no test
  touched). NO translator change (gen_engine stays
  at the bundle baseline 8b27ff70…; T-1 parked as
  the named route if a third site appears; M-2
  rejected on probe, M-3 on semantics, as priced).
  Arbitration: O3CoreCL generation 0 problems in
  both configurations; the core engine's multiset
  diff vs the pre-edit engine is exactly the two
  call lines (plus the SCHED_UPDATE literal's known
  permutation — identical 93-element multiset,
  verified); CSRFileCL standalone BUILD PASS; the
  O3CoreCL build's error chains reduce to exactly
  the single foreign chain (the RenameInstRecord
  list mix realized in blk_DispatchCL_up_commit) —
  the priced bar, build PASS not claimed.
  run_builds 44 clean roots, 42 BUILD PASS (IEWCL +
  O3CoreCL fail on that same foreign chain); sweep
  exactly 41, composition = the bundle record's;
  battery exactly 3,380/185/3, all 185 verified
  first-hand as the foreign edit's cluster_base
  UnboundLocalError; fixtures 46/47 (sdfix
  pre-broken; pairfix + stageffix at their standing
  bars); demo differential PASS (79, 5); FTQ
  differential PASS. Two arbiter repairs recorded
  in the record (tools, not tree, not tests): the
  local run_builds/sweep mirrors' PARAMS carried
  pre-bundle flat forms — repaired to the bundle
  program's dotted forms (the in-tree run_builds.py
  already carried them) and the roster/sweep
  re-run; and the standing /tmp FTQ driver's flat
  eng_configure(h, 8, 1) call segfaulted against
  any post-bundle engine (bundle ABI passes the
  cfg by pointer — probed) — the driver now passes
  the FTQCfg struct by reference. O3CoreCL's build
  blockers are down to the one foreign cause.
  UNCOMMITTED (gem5 af9e961898, pymtl3 2d254288).
  Next, unchanged: the DispatchCL cfg migration +
  completion arbitration (44/44; goldens 2,140 /
  2,136) on the foreign edit's departure, then
  R-8 + R-9.
- COMPLETION PASS (2026-12-11, user: "No one else
  is modifying it now, you can go ahead and fix the
  issues"; record completion_record.md): the R-4
  conversion (Rename→Dispatch payload dict →
  RenameInstRecord, three files) taken over,
  completed, not redesigned. STEP 1: the
  cluster-stamping shadowing fixed (the local
  renamed to cluster_base_id; the imported
  cluster_base keeps its bare name) — Dispatch
  suite 50, battery exactly 3,565/0/3 restored,
  no failure outside the fix's blast radius.
  STEP 2: the bundle program's deferred DispatchCL
  migration landed in form (i) — DispatchCfg
  (5 fields, inventory verified first-hand), the
  IEW site restated every-field, the conftest
  factory converted inside the factory; cfgdump
  diff EMPTY at IEWCL (39/632) and O3CoreCL
  (64/945); cfg_guard GREEN at 38 bundled classes
  (the DispatchCL inventory entry added, both
  copies). DispatchCL's standing 2 problems
  dispositioned standing: one site (the
  getattr(_iq_parent_ref) pair in up_process),
  unchanged by the migration, blocking nothing
  (0 problems in parent plans). STEP 3
  arbitration on the final tree: battery exactly
  3,565/0/3; sweep exactly 41, composition
  unchanged; fixtures 46/47 at standing bars;
  demo (79, 5) + FTQ differentials PASS (one
  arbiter repair recorded: the standing FTQ
  driver's flat --param forms regenerated dotted);
  suite-default golden EXACT — 2,140 cycles,
  digest 8554eb44…a24d9. Four companions on the
  R-4 file, all arbitrated above: C-R4-1 the fifo
  commit narrowing (the RenameInstRecord
  Optional/non-Optional concat — the chain the
  program had called "the foreign edit's mirror
  code"); C-R4-2 the stamped-count int bindings;
  C-R4-3 the dict-era bool→int ready-flag
  conversion deleted (both sides List[bool]);
  C-R4-4 the T3-γ five-class _target_iq selection
  replaced by per-cluster free-count reads —
  provenance on the record: that site is
  byte-identical at HEAD (pre-existing, not R-4),
  fixed under the hand-over + the ruled γ-3 shape.
  TWO BARS UNMET, both with named pre-existing
  causes outside this pass: (1) the L2-gshare
  golden reads 2,124 against the BT-5-era 2,136 —
  swap-test-exonerated for this pass, two driver
  shapes agree, the default config's cycles +
  digest exact; the −12 sits in the tails 3–6 /
  bundle interval (the L2 golden was blocked
  throughout, never an arbiter); the re-measured
  count 2,124 is recorded per BT-5's doctrine for
  the parent program's disposition. (2)
  run_builds 42/44: IEWCL stops at DispatchCL's
  Phase-B reqs None-seeded list (byte-identical
  at HEAD; the model-side append form is closed
  by R24/R_FV02 — a translator-side (D-i)-family
  item) and O3CoreCL at IQCL's
  _ifc_set_sre_shadow_fanout core-depth
  realization (IQCL builds standalone); further
  links behind them unobservable (one error per
  compile) — the next build tail, to be priced.
  R-8/R-9 stay gated on the compiled core
  building. UNCOMMITTED (gem5 af9e961898, pymtl3
  2d254288); gen_engine untouched (8b27ff70…).

## Build tail 8 (2026-12-11/12, user: "Land tail 8 as priced")

- TAIL 8 LANDED (record buildtail8_record.md):
  T8-1 Link 2 as M-1 (the two set_sre_shadow
  annotations + SreShadowEntry imports — all five
  IQ leaves emit the full signature in both witness
  engines) and T8-2 Link 1 as T8-1a (seeded→seeded
  promotion, the flatpat break-guard fill record,
  the flat slice-arm branch; census 41 in both,
  diffs confined to IEWCL/O3CoreCL with exactly the
  priced line pattern). Behind the two links stood
  a chain of further latent links, every one
  pre-existing at HEAD in bodies that had never
  compiled: consumed as fourteen named companions
  C-T8-1…C-T8-14, by family rather than by site —
  the priced reserve was exceeded on the
  translator side (C-T8-9 the VecValue-alias fold
  in declared returns, C-T8-14 read-only tuple
  leaves in the field table), stated plainly on
  the record. IEWCL BUILD PASS — the first witness
  root ever to build. O3CoreCL cleared every
  realization error (the last: the field table's
  tuple-element setter, C-T8-14); its compile was
  still in flight at 4 h 26 min (100% CPU, no
  diagnostics) at record time, past run_builds'
  1800 s budget — 44/44 NOT certified as measured;
  the miss is wall-time, not a code error, and the
  budget was not touched. Battery exactly
  3,565/0/3; census 41 with diffs confined to the
  companion subtrees; cfgdump EMPTY (IEWCL 39/632,
  O3CoreCL 64/945); cfg_guard GREEN at 38;
  suite-default golden EXACT (2,140 cycles, digest
  8554eb44…a24d9); L2-gshare re-measured 2,124,
  reported only (ruling still open); fixtures 41
  rc=0, sdfix rc=1 standing, pairfix + stageffix
  MISSING on whss5; demo + FTQ differentials PASS.
  No test re-pointed. UNCOMMITTED (gem5
  af9e961898, pymtl3 2d254288); gen_engine
  c241f61c…. R-8/R-9 stay gated on the compiled
  core finishing (or a budget re-enrollment).

## Run-able 3 — R-8/R-9 as revised (2026-12-12, user: "Land R-8/R-9 as revised — backdoor + manifest, interface-only compare")

- R-8 LANDED, R-9 STOPPED at a named find
  (record runable3_record.md). R-8a-0: manifest
  mode in gen_engine (--backdoor-manifest,
  unresolvable entry = generation error),
  tb_access_manifest.json checked in with exactly
  the one censused entry (iew.csr_file._state_csr,
  dict, rw r, six keys), tb_access_guard GREEN
  (1 entry, 66 accesses, 0 failures), tracer
  checked in. R-8a: backdoor emission for
  manifest v1 (surface exactly the has/get pair);
  host-callback mechanism for root caller ports
  (12 setters; 3 ports skipped with reasons —
  chkpt_payload_reader vecvalue, mmu_fence str
  leaf, tlbi_sync_comp untyped); six-key
  differential PASS in its re-formed shape
  (presence included); fixture PASS incl. the
  RE-ENTRANT backdoor read mid-tick (payload-form
  STOP not triggered); FIELDS_ALL emptied,
  BUILD_TIMEOUTS[O3CoreCL] DELETED. R-8b: TB
  factored into bare_metal_services.py (plugs
  only; delegating blocks keep names/schedule),
  driver run_compiled_core.py (bindings =
  wire_handlers exactly; trap CSR source = the
  backdoor), trace sink in trace_records.py, off
  by default. Finds consumed in-stage:
  eng_configure cannot move folded _cfg_*
  literals (suite cfg = generation-time --param;
  driver asserts baked initial_pc == ELF entry);
  the 8-site sink-return family fixed in
  emit_callable; placeholder kw-forwarding made
  positional + slot widened (DTLBProbeCL /
  LQCoreCL / SQStoreCL build again); response
  delivery reconciled to the tick's update phase
  (lazy phase at first host interaction +
  end-of-tick fallback — between-tick delivery
  is a phase early: icache slot reuse at cycle 2
  vs Python's 3). R-9 STOP:
  ICacheToFetchResp.icache_resp_data carries a
  256-bit line in a plain-int field; Codon int
  is 64-bit (probed) and ctypes wraps oversized
  ints into c_int64 (probed), so the compiled
  core sees only the low 8 bytes of every line
  and decode hits mach_inst=0 in tick 7 — the
  compiled trace matches Python's for the first
  17 records; the Python reference stands at
  PASS / 2,140 cycles / trace digest
  02361206…0112 / mem digest b0a65e5b…0495.
  Both fixes sit outside the mandate — Route M
  (model-side Int[256] annotation of the resp +
  buffer fields) or Route T (a translator width
  mechanism for plain-int fields) — stopped and
  named for a ruling, not improvised. Arbiters:
  battery exactly 3,565/0/3; suite-default
  golden EXACT (2,140, 8554eb44…a24d9);
  L2-gshare 2,124 reported only; sweep 41, all
  in 13 other-chat classes (O3CoreCL/IEWCL 0);
  cfg_guard GREEN at 38; tb_access_guard GREEN;
  run_builds 0 BUILD FAIL with O3CoreCL BUILD
  PASS — 44/44 NOT certified: 13 roots
  GENERATION REFUSED on other chats' in-flight
  files (the sweep's same 13; TageV2CL's 7 is
  the parked item), named, not fixed. Demo +
  FTQ differentials PASS (FTQ under bundle-form
  params; the R-7 script's flat params are
  stale). UNCOMMITTED (gem5 af9e961898, pymtl3
  2d254288); gen_engine 0c23423c….

## Route M corrected — R-9 completion attempt (2026-12-12, user: "Route M, corrected — Int[CacheBlkSize*8], probe 8-word ABI crossing, then land")

- STOPPED at the Stage-1 probe gate; Stages 2/3
  not attempted; no model file edited (record
  routem_record.md). Corrected premises
  re-verified: the line is 512 bits
  (CacheBlkSize=64, types.py _uLine), 256 is the
  FtSize window only; the round-trip test stands
  as arbiter; the PL2 pair deferred untouched,
  as ruled. The probe (six annotation variants of
  a resp-shaped dataclass delivered through a
  root callee — the eng_icache_resp shape) FAILS
  on every form: `Int[512]` literal / quoted /
  params-expression annotations classify UNKNOWN
  in annotation_type (no Int[N] arm; mirror types
  the field plain int or leaves it UNKNOWN, which
  itself unexports the port); the one wide fold
  that exists, the VecValue name fold, is
  hard-wired to VLEN and its type is OUTSIDE the
  export grammar — exportable_arg admits no wide
  leaf and _flatten_arg has no wide arm — so the
  port silently leaves the export surface (BT-4f
  warning, 0 problems, no eng_ export). There is
  no multi-word flattening in the translator at
  any width; the 8-word crossing does not exist
  to round-trip. Also observed: an unannotated
  state carrier narrows a wide store with an
  explicit int() cast (per-carrier declaration
  discipline confirmed). Stage-2 dataflow
  determined for the record: both PerThreadFetch
  buffers (and both state mirrors) copy the
  response value WHOLE — the FtSize-window
  hypothesis is falsified; under any future
  annotation they take the field's line width.
  Completing the route needs translator work —
  a params-derived width fold + the export
  grammar's wide arm + the driver's wide layout
  kind — named in the record for a new ruling,
  not improvised. No arbiter re-run (nothing
  landed); runable3 §6 measurements stand.
  UNCOMMITTED (gem5 af9e961898, pymtl3
  2d254288); gen_engine untouched.

## Declared-width mechanism + Route M; R-9 stopped past the width fix (2026-12-12, user: "Build the declared-width mechanism, then land Route M + R-9")

- Mechanism LANDED (record declaredwidth_record.md):
  a new translator type kind ("wideint", N),
  declaration-driven only — plain int keeps meaning
  64-bit everywhere, no inference, no translator-side
  width table. The width fold evaluates Int[...]
  expressions in the defining module's namespace;
  an unevaluable/non-int width raises
  DeclaredWidthError (a generation error, never a
  silent narrow). Export wide arm: ceil(N/64) int64
  limbs both directions (_flatten_arg split +
  _project_exports projections), and the export audit
  now ERRORs on a wide-carrying port in internal_skip
  (the BT-4f silent-skip form is closed). Boundary
  arms landed with it: store/BinOp/constructor/
  plain-call/dispatch2/ifc-fwd coercions, mirror
  defaults, extraction-return narrowing, the wide
  seed arm, the AnnAssign routing fix, and the
  untyped-local BinOp narrowing (Fetch's hw).
  Fixtures in-tree (dw_fixtures/): positive PASS
  (8-limb crossing both directions, hw shape),
  dw_bad1 PASS (unbound name = Python NameError at
  import; non-int width = DeclaredWidthError),
  dw_bad2 PASS (unexportable wide leaf = named
  refusal). Named boundaries: host-callback grammar
  refuses wide leaves (_HCOutOfGrammar); the field
  table does not enroll wide leaves (vecvalue
  precedent); local-variable annotations are not a
  covered declaration site.
- Route M LANDED: DeclaredInt/Int marker in
  o3/interfaces/types.py; icache_resp_data annotated
  Int[P.CacheBlkSize * 8] (spelling: bare
  CacheBlkSize is unbound in the defining modules;
  P. is the tree idiom and the fold evaluates as
  written — the width still derives from
  CacheBlkSize); the four PerThreadFetch carriers
  annotated List[Int[P.CacheBlkSize * 8]] per the
  proven whole-value dataflow; the driver's layout
  machinery gained the matching wide kind (width
  read back from the model's own marker). PL2 pair
  + PL2 state records stay UNANNOTATED — deferral
  stands, named in the record.
- R-9: the width wall is RETIRED and probe-proven
  (WRRESP/FILL/EXTRACT prints in a probe build: the
  compiled core writes, stages, and extracts the
  512-bit line whole; eng_icache_resp carries 8
  limbs). Correction on the record: the tick-7
  mach_inst=0 attribution in runable3 §5 was
  single-cause and wrong — the truncation was real
  at the ABI, but the abort's proximate cause was
  C-DW-1, which produces the identical symptom with
  perfect data. C-DW-1 LANDED: Dispatch's
  _population_snapshot is python-only by R-4 design
  and its compiled stub returned None, leaving
  FUPool a bare snapshot (mach_inst/class/category
  at defaults); _build_iq_req now falls back to the
  dialect's sb_snapshot (S-C — the Python helper
  already runs it first, so the arm is unreachable
  in Python land; battery arbitrates), and the
  compiled core executes real instructions (Jal,
  Addi probe-verified). R-9 then STOPPED past the
  width fix, per the stop rule: the compiled trace
  matches Python through cycle 9, diverges at
  cycle 10 (sequential fetches where Python
  redirects), and the run aborts with a Codon
  IndexError after two executed instructions —
  bracketed upstream of Dispatch's view
  construction (Rename's processing of seq 10 or
  seq 9's completion path), exact site not
  isolated. The §5.3 bar is NOT met; the Python
  reference was re-run first-hand and stands
  exactly (PASS, 2,140, trace 02361206…0112, mem
  b0a65e5b…0495). The remaining defect is not a
  width defect and not in a file this mechanism
  touches; it needs its own pricing/ruling.
- Arbiters: battery exactly 3,565/0/3; Fetch 272
  + round-trip 3 passed; suite-default golden
  EXACT (2,140, 8554eb44…a24d9); L2-gshare 2,124
  reported only; sweep 41 with composition
  identical to the standing state (O3CoreCL 0);
  run_builds 0 BUILD FAIL with O3CoreCL BUILD
  PASS and the same 13 ambient GENERATION REFUSED
  roots (44/44 not certified, as standing);
  cfg_guard GREEN at 38; tb_access_guard GREEN;
  demo + FTQ differentials PASS. UNCOMMITTED
  (gem5 af9e961898, pymtl3 2d254288).

## Cycle-10 translator fix — arms landed, STOPPED at the _mem_skip shape (2026-12-12, user: "Land the translator fix, then complete R-9")
- Both cycle-10 arms landed in gen_engine.py,
  translator-only, zero model changes: (a) the
  (1 << k) - 1 mask arm, TYPE-GATED as a scope
  correction to the pricing's §4(a) wording —
  k == 64 with a sibling not proven wide (the
  gate is _side_vec_type, the translator's one
  wide-detector) folds to -1, bit-pattern-
  faithful only (the fixture asserts bit
  patterns with high-bit operands);
  wideint/vecvalue operands are never
  intercepted (the _int_wrap limb fold owns
  them); non-wide k > 64 and standalone
  k >= 64 masks are generation ERRORs. The arm
  went through two earlier forms (type-blind;
  a strict gate that over-refused three
  plain-int sites), both replaced before any
  root was certified. (b) The Optional-
  membership arm lowers `in` over literal
  containers to == / is-None or-chains and
  refuses the rest via C10Unlowerable (the
  BL-2 raise channel — the first
  implementation's diag-write silently did
  nothing because main's refusal gate runs
  before emission). Fixtures in-tree
  (c10_fixtures/): positive PASS (both arms,
  bit-pattern values, the wide control at
  generation + engine-text level), bad1 PASS
  (non-literal container refusal), bad2 PASS
  (plain-int k = 128 refusal).
- Census complete: 61 k = 64 mask occurrences
  on 55 engine lines across 7 roots; the
  oversized literal benign in plain-int
  contexts (619 occurrences); runtime-count
  masks a named residual (163, no live >= 64
  site); membership candidates classified.
  Addenda: parent contexts (47 BitAnd-operand
  k = 64 sites; 3 module-level _MASK64 Assigns;
  no standalone body site; no k > 64 anywhere)
  and the sibling census (every sibling an
  address/PC/PTE/target datum — no wide
  carrier). Sign-sensitive consumers: exactly
  mmu_cl.py:636/:664 (masked value >>
  page_offset_width), MMUCL root only, not on
  the R-9 path — reported under STOP 4 as a
  pre-existing representation divergence, not
  fixed and not endorsed.
- STOPPED at the pricing's STOP 1: FUPoolCL
  refuses with exactly one C10 ERROR —
  bundle.uop_type not in _mem_skip
  (fu_pool_cl.py:2008), the container a local
  name bound once to a tuple literal (:1993).
  The arm cannot lower a name container (the
  translator tracks local types, not values);
  the pricing named the shape an ERROR pending
  a priced shape, and it was NOT widened ad
  hoc. Final sweep: 44 problems = the standing
  41 (same 13 ambient classes) + exactly this
  refusal in FUPoolCL, IEWCL, O3CoreCL. The
  extension is priced in cycle10_record.md §4
  (constant-bound name containers via an
  Inference-side sequential binding tracker,
  ~60-100 lines + fixture). The R-9 re-bake
  and the compiled-side arbiters could not
  run (O3CoreCL refuses); Python-side
  standings carry over by construction (zero
  model changes, gen_engine not imported by
  the Python model).
- New find, named not fixed: _int_wrap's limb
  literals >= 2^63 are parsed by Codon as
  wrapped int64s and sign-extend, corrupting
  any wide CONSTANT with a high-bit limb
  (compiled probe f1-f5; Codon's Int[N] ops
  are sound with sub-2^63 literals). Owned by
  the declared-width mechanism / the width
  audit; the census's A2 benign classification
  is plain-int only. Record:
  cycle10_record.md §5.
- UNCOMMITTED (gem5 af9e961898, pymtl3
  2d254288); record cycle10_record.md.

## C10 extension — the _mem_skip shape landed; R-9 stopped at STOP 3 (2026-12-12, user: "Land the §4 extension, then complete R-9")

- The §4 extension is landed (translator-
  only, ~300 lines in gen_engine.py
  against the ~60-100 priced — the
  overage is the dominance/shadowing
  discipline, not new shapes): an
  Inference-side sequential binding
  tracker admits a container name bound
  EXACTLY ONCE, by a plain Assign
  dominating the test in statement-list
  order, to a Tuple/List/Set literal; the
  resolution is substituted into the AST
  (the Emitter deep-copies body
  statements, so the priced per-Compare
  record cannot survive to emission —
  the BT2-2 substitution precedent
  carries it), and the membership arm's
  literal path lowers it unchanged (the
  arm's container check now also admits
  ast.Set). Rebound, non-literal,
  non-dominating, and shadowed
  (loop/with/handler/match/comprehension
  targets; lambdas never resolve) stay
  the arm's C10 ERROR. Zero model
  changes.
- Fixture-proven: tracker unit 17/17;
  c10ext_fixtures/ (positive: generation
  0, == chain at all four sites, build
  clean, classify() == Python on all 16
  matrix points; four negatives refuse
  with the C10 ERROR); the C10 landing's
  own fixtures re-run green.
- FUPoolCL, IEWCL, O3CoreCL regenerate
  at 0 problems; the binding stands in
  the FUPool engine (_mem_skip = (3, 1,
  2, 4, 5)) and all four test sites
  (fu_pool_cl.py:2008/:2041/:2061/:2081)
  are lowered to the five-element ==
  or-chain. Sweep: exactly the standing
  41, the same 13 ambient classes count
  for count.
- R-9 re-bake: generation 0, build rc 0,
  Python reference PASS / 2,140 / trace
  02361206…0112 / memory b0a65e5b…0495.
  The compiled run aborts rc -6 with the
  same Codon IndexError — and STOP 3's
  discriminator (probe engine: prints at
  the tick, Commit's squash sites,
  Fetch's bus receipt, both blocks'
  entries) renders its verdict: the
  compiled trace is a byte-identical
  PREFIX of Python's (23 records, no
  divergence anywhere before the abort),
  the cycle-5 decode PT_SQUASH fires on
  schedule, and the abort lands inside
  WriteBack's up_process block in the
  processing after TICK 10, upstream of
  the squash chain's first observable
  link (no BC_RAISE / BC_RECV in the
  run). Not wreckage of a divergence
  that never occurs: an INDEPENDENT
  list-index defect, stopped here for
  its own isolation per STOP 3's
  consequent. The R-9 bar is NOT met;
  the bar read waits on that defect's
  isolation + pricing.
- The _int_wrap wide-constant find does
  NOT touch R-9 on this evidence: the
  512-bit export reassembly is in the
  engine text, the build is clean, and
  the compiled icache_resp records carry
  full line values matching Python's
  across the whole prefix — runtime
  limbs are variables; the abort is a
  list index, a different axis. The
  find stands as named for the
  declared-width mechanism / the width
  audit.
- Arbiters: battery exactly 3,565/0/3;
  Fetch suites green (272, round-trip
  included); suite-default golden 2,140
  exact; L2-gshare 2,124, reported only
  (ruling still open); run_builds:
  clean roots 44, build fails 0 —
  FUPoolCL, IEWCL, O3CoreCL BUILD PASS;
  the 13 GENERATION REFUSED roots are
  the ambient set, not cleared;
  cfg_guard GREEN at 38; tb_access_guard
  GREEN (1 entry, 66 accesses); demo +
  FTQ differentials PASS.
- UNCOMMITTED (gem5 af9e961898, pymtl3
  2d254288); record c10ext_record.md.
  Remainder: isolate + price the
  WriteBack IndexError, then read the
  R-9 bar.
- Post-init arm LANDED (user ruling,
  2026-12-12): the mirror wires
  `self.__post_init__()` as the final
  statement of a synthesized dataclass
  __init__ (real dataclass, zero-arg
  __post_init__, no model-written
  __init__); InitVar / model-written /
  unattributable shapes are generation
  ERRORs (PostInitUnlowerable, BL-2
  channel). +75 translator lines, zero
  model changes; fixtures PASS
  (postinit_fixtures/: both model
  classes in miniature + 2 refusals);
  C10 + C10EXT fixtures re-run green.
  All 12 post_init-carrying roots
  regenerate at 0 problems, defs ==
  calls in every engine; sweep exactly
  the standing 41 (same 13 classes).
- R-9 re-bake: generation 0, build
  rc 0; the compiled run now traverses
  the cycle-10 squash chain - trace a
  byte-identical prefix of Python's
  for 55 records (was 23) through
  cycle 21 - then aborts with a Codon
  IndexError inside cycle 22's
  processing. STOP 2: a further defect
  past IEW's emit, stopped for its own
  isolation; the R-9 bar is NOT met.
- Arbiters: battery exactly 3,565/0/3;
  Fetch 272 green; suite-default
  golden 2,140 exact; L2-gshare 2,124,
  reported only (ruling still open);
  run_builds clean roots 44, build
  fails 0 - O3CoreCL BUILD PASS; the
  13 GENERATION REFUSED roots are the
  ambient set, not cleared; cfg_guard
  GREEN at 38; tb_access_guard GREEN
  (1 entry, 66 accesses); demo + FTQ
  differentials PASS.
- UNCOMMITTED (gem5 af9e961898, pymtl3
  2d254288); record postinit_record.md.
  Remainder: isolate + price the
  cycle-22 IndexError, then read the
  R-9 bar.
- Source-order wiring fix LANDED
  (user ruling, 2026-12-12): loop/
  getattr-harvested child-array
  connects are emitted at their
  source statement's position in
  the _init_state replay instead of
  at the array owner's construction
  site (the cycle-22 prologue
  defect: IEWCL's 48 rf_write + 8
  fflags wirings, harvested from
  loops at iew_cl.py:646/:762,
  landed at WriteBack's
  construction, ahead of
  PhysRegFileCL (:595) and
  CSRFileCL, and captured the
  __init__ placeholders). +84
  translator lines, zero model
  changes; a consumed binding the
  replay never emits is a
  generation ERROR
  (ArrayWiringUnlanded, BL-2
  channel); non-consumed bindings
  keep the construction-site
  disposition. Fixtures PASS
  (wiring_fixtures/: both loop
  shapes + the named-connect
  contrast; the negative control
  against the pre-fix translator
  reproduces the placeholder
  capture and aborts with the
  List._idx_check IndexError);
  C10 + C10EXT + postinit fixtures
  re-run green.
- Regeneration: IEWCL and O3CoreCL
  at 0 problems; the engine-text
  arbiter reads 56 wiring-order
  violations before, 0 after
  (both engines); the _px_ binding
  multiset is unchanged - only
  positions moved. Sweep exactly
  the standing 41 (same 13
  classes). STOP 4 discharged by
  the _init_state-scoped diff: the
  ONLY class whose _init_state
  text changes is IEWCL, in
  exactly the two engines that
  contain it; whole-file diffs in
  other roots are SCHED_UPDATE
  schedule permutations
  (per-process hash order - the
  sweep sets no
  PYMTL3_DETERMINISTIC_SCHED),
  which never touch _init_state.
- R-9 re-bake: generation 0, build
  rc 0; the compiled run COMPLETES
  for the first time - verdict
  PASS, final memory byte-equal
  (b0a65e5b...0495) - but at 2,143
  cycles with trace 5f561403...:
  a byte-identical prefix of
  Python's for 5,205 records,
  then a first divergence at
  cycle 2133 in the exit sequence
  (the compiled dcache_va_probe
  responses run one cycle behind
  Python's, with one extra flag-0
  probe_resp for seq 68; +15
  records, +3 cycles). STOP 2: a
  new first-divergence point,
  stopped for its own isolation;
  the R-9 bar is NOT met.
- Arbiters: battery exactly
  3,565/0/3; Fetch 272 green;
  suite-default golden 2,140
  exact; L2-gshare 2,124, reported
  only (ruling still open);
  run_builds clean roots 44, build
  fails 0 - IEWCL, O3CoreCL BUILD
  PASS; the 13 GENERATION REFUSED
  roots are the ambient set, not
  cleared; cfg_guard GREEN at 38;
  tb_access_guard GREEN (1 entry,
  66 accesses); demo + FTQ
  differentials PASS.
- UNCOMMITTED (gem5 af9e961898,
  pymtl3 2d254288); record
  wiring_record.md. Remainder:
  isolate + price the
  exit-sequence probe divergence
  at cycle 2133, then read the
  R-9 bar.

## Split-tick landing (Route T2,
cycle2133_pricing) — 2026-12-13

- User ruling (chat, 2026-12-13):
  "Land the split-tick fix, then
  read the R-9 bar." LANDED as
  priced; the bar read STOPPED at
  STOP 2 (below). Record
  splittick_record.md.
- Translator (gen_engine.py,
  +82/−1): beside the standing
  tick_inst, every root now emits
  tick_ff_inst (SCHED_FF +
  SCHED_FLIP loops) and
  tick_update_inst (SCHED_UPDATE),
  with @export wrappers
  eng_tick_ff / eng_tick_update
  beside the untouched eng_tick.
  The _split_tick_halves guard
  raises the new SplitTickShape
  (BL-2 channel, names the root
  and the phases found) unless
  the schedules are exactly
  {ff, flip, update} — no split
  exports for a guessed boundary
  (STOP 1; inert on the roster,
  refusal unit-exercised in the
  fixture).
- Driver (run_compiled_core.py,
  +42/−48): the cycle loop is
  eng_tick_ff → run_phase() (the
  five TB processes, TB order,
  exactly once per cycle) →
  eng_tick_update → tick_ff. The
  R-8b lazy-phase apparatus —
  phase dict, pre_hook,
  phase_fallback — is DELETED in
  full; callbacks carry no
  pre-hook. STOP 3 accounted:
  eng_tick's standing consumers
  (demo TB, FTQ differential)
  are untouched and re-ran PASS;
  nothing outside the driver
  referenced the retired
  apparatus. Zero model changes.
- Fixture (splittick_fixtures/,
  25/25 PASS): generation 0,
  engine text split at the seam,
  build clean; a 6-cycle scripted
  run agrees at cycle boundaries
  across Python, eng_tick, and
  the split halves; the seam
  probes show a delivery at the
  seam consumed by this cycle's
  update phase (seen 0 → 701)
  and the next tick's ff phase
  (ff_saw 0 → 7), by no earlier
  consumer. Standing fixtures
  re-ran green (14/14): C10 ×3,
  C10EXT ×5, postinit ×3,
  wiring, R-8a re-entrancy
  (STOP 4 discharged: the
  re-entrant backdoor log equals
  the Python handler log).
- R-9 bar read — STOP 2, bar NOT
  met. Re-bake (/tmp/stbake):
  generation 0 problems, build
  rc 0. Python reference stands
  (PASS / 2,140 / 02361206…0112 /
  b0a65e5b…0495). The compiled
  run: PASS, memory byte-equal,
  at 1,223 cycles / 3,280
  records (trace a85a5d91…).
  First divergent record #175
  (cycle 61): Python's icache_req
  for 0x80000660 (cycle 61, resp
  62) has no compiled
  counterpart; the compiled fetch
  stream continues from
  0x800000C0 at cycle 63 — an
  early control-flow divergence
  in the prologue region, not
  the cycle-2133 probe window.
  Cross-isolation: the landed
  driver + the pricing's shadow
  t2bake engine meets the bar
  EXACTLY (2,140 / 02361206…0112
  / memory byte-equal); the
  shadow driver + the stbake
  engine reproduces the identical
  1,223 failure byte-for-byte.
  The split mechanism is proven
  faithful; the divergence lives
  in the stbake generation,
  which differs from the
  wiringbake generation in
  block-id assignment (131 ids)
  and in the ff and update
  block-NAME sequences (permuted,
  same multisets — the standing
  hash-order generation noise).
  The non-inert element is NOT
  isolated; no driver tuning, no
  regeneration roulette.
- Arbiters: sweep exactly the
  standing 41 (same 13 classes);
  battery exactly 3,565/0/3;
  Fetch 272 green; suite-default
  golden 2,140 exact; L2-gshare
  2,124, reported only (ruling
  still open); run_builds clean
  roots 44, build fails 0 —
  IEWCL, O3CoreCL BUILD PASS;
  the 13 GENERATION REFUSED
  roots are the ambient set;
  cfg_guard GREEN at 38;
  tb_access_guard GREEN (1 entry,
  66 accesses); demo + FTQ
  differentials PASS.
- UNCOMMITTED (gem5 af9e961898,
  pymtl3 2d254288); record
  splittick_record.md. Remainder:
  isolate + price the cycle-61
  engine-generation divergence,
  then read the R-9 bar.
- MODEL CONSTRAINT FIX (user ruled
  (ii) over deterministic
  generation (i)): STOPPED at the
  RAW-grounding gate; NO edges
  written, sweep and re-bake NOT
  run. The five IQ→RO pairs share
  one handshake verbatim
  (ReadOperandBaseCL, no subclass
  overrides; Float/Branch/Vector
  IQ inherit IntIQCL.up_process,
  MemIQCL carries the identical
  rdy gate). RAW grounding per
  the model's own comments
  dictates writer-first —
  U(ro.up_process) <
  U(iq.up_process): the
  _pending_fromiq_clear term in
  _fromiq_rdy exists "so IQ can
  issue a new request in the
  same cycle (preserving 1-tick
  back-to-back latency)", and
  the flag is False at every
  phase start, so the term can
  only fire under writer-first
  order. The bisection GOOD
  relation and this session's
  reference-schedule dump (IQ
  up_process at update idx
  48-52, RO at 74-81, all five
  pairs reader-first) dictate
  the exact opposite. Per the
  user's steering note (edges
  must follow the method-level
  RAW dependency; the two
  directions must agree), the
  fix stops for a ruling on the
  _pending_fromiq_clear
  visibility semantics.
  UNCOMMITTED (gem5 af9e961898,
  pymtl3 2d254288; zero tree
  edits this session); record
  constraintfix_record.md.
  Remainder: the §5 ruling, then
  Part 1 (edges in the ruled
  direction + perm sweep) and
  Part 2 (re-bake + R-9 bar) as
  briefed.
- RAW-CONSTRAINT TRIAL (user ruled
  2026-12-13: "add the correct RAW
  constraints, and try if the test
  can still pass or not"). The five
  RAW-correct writer-first edges
  U(ro_<X>.up_process) <
  U(iq_<X>.up_process) were added
  to IEWCL's catalogue (iew_cl.py
  :1298-1302, TRIAL-labelled) and
  the test was run. Elaboration
  accepted all five (no cycle);
  the elaborated schedule is now
  writer-first for all five pairs
  (RO at update idx 72-81, IQ at
  73-84). rv64ui-p-add, Python,
  suite-default: verdict PASS,
  exit 1, final memory BYTE-EQUAL
  (b0a65e5b...0495) — but the
  golden numbers MOVED: cycles
  2,140 -> 1,243, trace digest
  8554eb44...a24d9 -> c55c3a26...,
  records 5,228 -> 3,333. First
  divergence record 175 / cycle
  61 — the known lost-redirect
  signature (no icache_req for
  0x80000660; fetch continues from
  0x800000C0), recovered later in
  the run. Battery EXACTLY
  standing: 3,565/0/3 (IEW 113/0).
  L2-gshare 2,124 -> 1,284,
  reported only. R-9 re-bake NOT
  run (golden moved; bar answered
  by that). Trial edges LEFT IN
  the tree, uncommitted, pending
  the (a)/(b) ruling; pre-trial
  backup /tmp/iew_cl.py.pretrial
  on whss5. Record
  rawtrial_record.md. UNCOMMITTED
  (gem5 af9e961898, pymtl3
  2d254288).
- SQUASH-SAFETY PROOF + WRITER-FIRST
  ADOPTION + RE-BASE (user rulings
  2026-12-13: "Prove the excursion is
  squash-safe first, then adopt
  writer-first and re-base"; and the
  RAW SCHEDULING RULE, verbatim: "the
  data RAW scheduling is the golden
  rule. If the PyMTL3 scheduling
  violates this, the missing or
  incorrect constraint needs to be
  updated." — the five edges are the
  RAW-mandated constraints, goldens
  re-base to the RAW-correct schedule,
  never the reverse). PROOF CLOSED.
  The excursion isolated exactly
  (method-wrapped probe + ROB polls):
  the branch is seq 40 @0x800000cc;
  writer-first issues the body at a
  1-cycle cadence (golden: 2), its
  ic_squash broadcasts at cycle 61
  (golden: 90) and resteers fetch to
  0x800000c0 at 63 — the "lost
  redirect" is a 29-cycle-earlier
  landing, not a loss. One true
  escapee: seq 55 @0x80000108 (alloc
  47) issues in the squash's own
  cycle, after the broadcast, unmarked
  (SRE shadow un-flipped; RO/FUPool
  marking passes already past), and
  executes unmarked. Its ROB entry is
  the net: walk marks is_squashed at
  cycle 63 (position-domain,
  state-independent), its WB update is
  dropped (never even is_executed),
  reclaimed at 64, consumed by the
  squashed-head drain — never
  committed. General argument from the
  code: identity keys are
  dispatch-stamped; the ROB walk marks
  every younger entry regardless of
  execution state; WB updates apply
  only to non-squashed entries;
  commit's normal path (arch map, CSR/
  trap, store release) never sees a
  squashed entry; rename walk restores
  the map over the same range; LSQ /
  FUPool / resolve classification are
  position-keyed the same way. No
  squash defect to name — the redirect
  handling is correct under the RAW
  schedule. Evidence: 24-seed
  PYMTL3_SCHED_PERM_SEED sweep 24/24
  PASS, memory byte-identical
  (b0a65e5b...0495), all 1,243 cycles,
  22 distinct trace digests (real
  permutations, invariant outcome);
  battery exactly 3,565/0/3 with all
  branch-dense suites green.
- ADOPTED + RE-BASED (uncommitted):
  TRIAL label replaced by the landed
  RAW comment in iew_cl.py (edges
  byte-identical); read_operand_
  base_cl.py:140 "(a next_ variable)"
  corrected to the same-phase
  characterization (one site, nothing
  else). Goldens re-measured
  first-hand on the adopted tree:
  suite-default PASS / 1,243 /
  trace c55c3a26...0915 / 3,333
  records / mem b0a65e5b...0495
  (supersedes 2,140 / 8554eb44...);
  golden_ref final-state digest
  33c4ae41... (cycles is a digest
  input); L2-GSHARE BAR RE-BASED to
  1,284 — the 2,136 bar and the 2,124
  standing measurement are SUPERSEDED
  BY THIS RULING (that open item is
  closed). Re-based R-9 bar: PASS +
  1,243 + c55c3a26...0915 +
  b0a65e5b...0495.
- R-9 CLOSE — STOPPED at the bar's
  trace-digest field. Re-bake
  (/tmp/sqbake, ordinary generation):
  0 problems, build rc 0; compiled
  run PASS / 1,243 / 3,333 records /
  memory byte-equal — trace digest
  dcb829f9... vs bar c55c3a26...:
  MISS. First divergence named, not
  tuned: record 280, cycle 99 — the
  same two records (icache_req
  0x80000220, wb_fault 521) in
  opposite intra-cycle order;
  per-cycle record multisets
  identical for EVERY cycle, overall
  multiset identical. Arbiters at the
  stop all green: sweep exactly the
  standing 41 in the same 13 classes;
  run_builds clean roots 44 / 0 fails
  / O3CoreCL BUILD PASS; cfg_guard
  GREEN at 38; tb_access_guard GREEN
  (1 entry, 66 accesses); demo + FTQ
  differentials PASS; fixtures 14/14
  families 0 failures. R-9 NOT
  closed; remainder is ONE ruling:
  the bar's trace field — exact-
  sequence digest vs per-cycle
  multiset (or generation-order
  determinism for sink order,
  disposition (i), not taken).
  UNCOMMITTED (gem5 af9e961898,
  pymtl3 2d254288); record
  squashsafe_record.md.
- R-9 CLOSED (2026-12-13). The user
  ruled the bar's trace field:
  "the within cycle ordering
  relaxing is OK as long as the
  final cycle counter is identical.
  otherwise there're true data
  dependency scheduling that is not
  scheduled correctly and mismatch
  occurs between the two models."
  Recorded at runable2 S5.3 (as
  amended) and in
  r9_close_record.md: trace
  equality = PER-CYCLE MULTISET
  equality of records, final cycle
  count REQUIRED IDENTICAL (a
  cycle-count mismatch is by
  definition a true data-dependency
  scheduling mismatch); the
  exact-sequence digest is kept as
  a diagnostic, not a bar field.
  Implemented in comparison code
  only: trace_records.py gains
  multiset_digest +
  per_cycle_multiset_compare
  (additive; digest/serialize
  untouched), run_compiled_core.py
  _finish also emits
  trace_multiset_digest. FINAL BAR
  READ on the existing /tmp/sqbake
  engine (no re-bake): verdict PASS
  both sides; cycles 1,243 ==
  1,243 (the re-based reference);
  per-cycle multisets equal over
  1,244 cycles compared, 0
  mismatched; multiset digest
  672e18d6...2a6f both sides;
  records 3,333; memory byte-equal
  b0a65e5b...0495. Exact-sequence
  digests (diagnostic): Python
  c55c3a26...0915, compiled
  dcb829f9...6711. Arbiters: the
  two bar-read runs re-measured in
  this close; battery 3,565/0/3,
  sweep 41, run_builds, cfg_guard,
  tb_access_guard, demo + FTQ
  differentials, 14 fixture
  families carried from
  squashsafe_record.md S5 (same
  tree state; the comparison
  change is additive and touches
  nothing they import). THE
  RUN-ABLE PROGRAM (R-8 + R-9) IS
  COMPLETE. Still open, none
  folded in: commit/push rulings
  for the whole post-(V) stack +
  the (V) push itself; ELF -p-/-v-
  suites' first run (own
  go-ahead); width-audit re-run
  (go-ahead); deterministic
  generation (i) (available, not
  taken); the method-carried RAW
  class audit (posed, not
  ordered); parked
  resolve_introspection,
  TageV2CL, PL2 pair, MMUCL pair,
  _int_wrap find. UNCOMMITTED
  (gem5 af9e961898, pymtl3
  2d254288); record
  r9_close_record.md.
- STATIC MEMBERS (SM) LANDED
  2026-12-13 (user ruling: "Land
  Route 1, then Route 2 with the
  checker arm — zero dynamic
  sites remain", plus the
  translator-flagging addition).
  Route 1: all 29 class-(C)
  in-body getattr/setattr/hasattr
  sites rewritten to direct
  static access (WriteBack 17,
  FUPool 2, Commit 5, MemIQ 2,
  back-reference reads 3 via
  = None declarations in the
  holders); Arm T landed — the
  Scanner's resolved-site
  exemption deleted at both
  DYNAMIC_CALLS checks, in-body
  dynamic forms are a generation
  ERROR (negative fixture
  dynattr_bad1). The pricing
  S8.5 stop on the back-reference
  family was raised on the first
  sweep and FALSIFIED first-hand:
  pristine engine + model show
  the standalone IQ/Dispatch
  roots were already refused
  (2 problems each; IQCL 11) —
  the declaration form strictly
  improves them (1 each; IQCL 6)
  and IEWCL/O3CoreCL generate
  clean in both states; reinstated
  as the priced S4.3 form.
  Route 2: all 21 class-(B)
  construct-time sites to static
  forms. Fetch's "dead aliases"
  were load-bearing PyMTL3 child
  registration (public-name rule
  in NamedObject.__setattr__):
  final form is the T2-b loop
  minus the f-string setattr,
  one public per_thread
  assignment carrying the
  registration, and the four
  pt_* interface lists as
  public-named fields. IEW's
  writeReg wiring is unrolled
  per class (indexed-list forms
  do not harvest, BT2-1 (a3)).
  CSR fflags_read is a hybrid:
  the named array plus named
  per-element members (PyMTL3
  cannot wire a CallerIfcCL to
  a list element). GShare chkpt
  exception eliminated via the
  checker arm: R_VAR placeholder-
  None waiver in
  cl_checker/rules/r_var_prefix.py
  (+ 2 fixtures; suite 55/55),
  then plain s.chkpt = None with
  the allow comment. Census
  guard landed
  (tools/codon_cl/static_members_guard.py,
  cfg_guard idiom): GREEN — 45
  class-(A) python-only sites
  inside pinned territories,
  zero unallowlisted in the
  translated part. Translator
  flagging arm (user addition):
  construct-time dynamic forms
  are WARNING-flagged per site
  (file, line, form, component)
  with an end-of-generation
  DYNAMIC-CONSTRUCT CENSUS on
  stderr; object.__setattr__ is
  flagged as its own named
  category (back-reference
  injection), allowlisted by
  target member (_sb_ref /
  _iq_parent_ref) — flagged and
  listed, never silent, not
  counted against the gate.
  O3CoreCL census at close:
  0 unallowlisted, exactly the
  2 allowlisted injections.
  Ten translator completions
  beyond the priced arms were
  forced by named first-hand
  failures (None-placeholder
  field drop; alias bottom at a
  component list + resolution
  order; direct-read array gate;
  gate hoist for config-off
  wiring tops; value-chain
  element hop for subscripted
  wiring values; base-merged
  all_caller_ports view + its
  three passes and declared-type
  lookup; callee-element naming
  classification; element-naming
  emission skips) — each named
  with its evidence in the
  record. End state, in the
  priced record's terms: ZERO
  unallowlisted dynamic sites in
  the translated part; exactly
  the two named back-reference
  injections flagged-and-
  allowlisted; the 45 class-(A)
  sites remain by design, out
  of scope, count-pinned by the
  guard. Arbiters on the final
  tree: battery 3,565/0/3;
  goldens unmoved (1,243 /
  c55c3a26...0915; L2-gshare
  1,284); sweep 30 problems /
  13 classes, composition
  attributed (18 ambient + 12
  back-reference-family
  standalone; the 2026-12-13
  standing 41 does not reproduce
  on today's tree in either
  direction); re-bake + compiled
  differential at the R-9 bar
  (PASS, 1,243, per-cycle
  multiset equal, memory
  byte-equal b0a65e5b...0495);
  run_builds O3CoreCL BUILD
  PASS, clean roots 44, 0 build
  fails (44/44 NOT certified —
  the 13 refused roots persist,
  as pre-landing); cfg_guard
  GREEN at 38; tb_access_guard
  GREEN; static_members_guard
  GREEN; demo (79, 5) + FTQ REF
  GATE differentials PASS; 31
  fixture drivers across 9
  families, 0 failed (incl. the
  3 new dynattr fixtures).
  UNCOMMITTED (gem5 af9e961898,
  pymtl3 2d254288); record
  static_members_record.md.

## Backref replacement — Route A landed; Route B stopped at a pre-existing differential (2026-12-13, user: "Land Route A, then Route B")

Route A (Dispatch _iq_parent_ref → free_count method interface) LANDED: _free_count closures promoted to free_count CalleeIfcCL in IntIQCL (inherited by Float/Branch/Vector) and MemIQCL; five direct CallerIfcCL ports on Dispatch selected by if/elif-over-ports (not an indexed list — the else also covers cluster −1/NoOp); injection and None pre-declaration deleted; Dispatch conftest mocks the five callers unbounded (the capacity block was None-guarded and never ran standalone before). Gate: battery 3,565/0/3; goldens unmoved (1,243 / c55c3a26…0915; L2-gshare 1,284); sweep 29 problems / 12 classes (DispatchCL's standalone refusal cleared, all else at the 30/13 baseline composition); static_members_guard GREEN with exactly 1 allowlisted injection (_sb_ref). The re-bake + compiled differential is RED — pre-existing and proven not Route A: the compiled run matches on verdict/cycles (1,243)/records (3,333)/final memory (byte-equal) but the per-cycle multiset differs at cycles 1239–1242 (fetch tail: compiled icache_req addresses advance sequentially where Python loops), and a bake of the pre-Route-A tree produces byte-identical compiled output (trace 10c337fd…, multiset ce118971…), as do PYTHONHASHSEED 0/7 bakes (deterministic, not a generation draw). The gate passed at R-9 close and per the SM record at SM close; the divergence window is post-SM/pre-backref and touches no Route A file — named finding, not tuned, not re-barred (backref_record.md §4). Route B NOT landed (stop-and-name): its gate requires the same differential, and its IQ insert-path move would be unattributable on a red differential. Route B probe + full edit script staged unapplied (br_probe.py, br_route_b.py) with design decisions recorded (bits-before-req tuple placement per iq_cl.py's req-is-last invariant; insert_ready in the fflags hybrid named-member form; guard verbatim; IQCL harness not-ready mocks; cfg cleanup skipped). Resumption needs the §4 finding resolved or ruled on. UNCOMMITTED (gem5 af9e961898, pymtl3 2d254288); record backref_record.md.

## Fetch-tail differential — isolated as a method-carried RAW (BPred↔BTBBank); Route B remains stopped (2026-12-13, user: "Isolate the fetch-tail differential divergence, then resume Route B")

The backref §4 finding is isolated (record fetchtail_record.md): classification (b), a Python-side scheduling sensitivity of the IQ/RO family. Nothing in the tree changed in the post-SM window — gen_engine.py is md5-identical to the SM-close mirror and the framework is pristine; generation tie-breaking is per-run nondeterministic, and the R-9/SM closes drew writer-first schedules while the backref bakes drew reader-first ones. The compiled engine is faithful: Python under the divergent generation's schedule reproduces the compiled trace byte-for-byte (10c337fd…), and the phase split puts the sensitivity entirely in the UPDATE order. Relocation bisection (both directions) isolates the minimal non-inert element: the relative order of BPredUnitV2CL.up_process and BTBBankV2CL.up_process. The datum is a BTBInstallV2 request in the bank's _pending_installs buffer — written by BPred's update leg through the bank's update_req method, read by the bank's up_process apply pass; the pair is unordered in the constraint graph (reachability empty both ways), so reader-first draws add a full cycle of BTB install latency (polled directly: installs buffered at cycles 1222/1236 sit unapplied overnight under reader-first; none do under writer-first). The cycle-1236 install's late visibility is what the cycles 1239–1242 fetch tail exposes; all architectural results (verdict, 1,243 cycles, byte-equal memory) are identical and the differing fetches are post-final-commit speculation, but the divergence is a genuine RAW scheduled backwards, so under the user's golden rule it is a missing constraint, not a benign draw. FIX (shaped + priced in fetchtail_record.md §6, NOT landed — new ruling): a U<U edge U(BPredUnitV2CL.up_process) < U(BTBBankV2CL.up_process) per bank at BPredUnitV2CL (~5–20 lines), gated on battery/goldens/permutation sweep plus ≥6 independent generation draws all passing the compiled differential. Route B does NOT resume (disposition rule for (b)); its staged work stands, and its gate now additionally requires the differential to be green by construction, not by draw. This is the second proven member of the method-carried RAW class (after IQ/RO) and joins the posed class-audit queue. UNCOMMITTED (gem5 af9e961898, pymtl3 2d254288); records fetchtail_record.md + backref_record.md §7.

## BPred→BTBBank RAW edge landed; Route B landed — back-reference replacement complete (2026-12-14, user: "Land the BPred→BTBBank edge, then resume Route B; the class audit stays queued")

Part 1 — the fetchtail §6 fix LANDED in BPredUnitV2CL's construct: one U<U edge U(BPredUnitV2CL.up_process) < U(BTBBankV2CL.up_process) per bank (L1 over cfg.btb_l1_num_banks; L2 over cfg.btb_l2_num_banks under cfg.l2_enable), with the comment naming the RAW grounding (writer _do_btb_install → bank update_req → _buffer_update appends the BTBInstallV2 to _pending_installs; reader bank up_process drain). Census: BPred's up_process is the only update_req caller. Elaboration reaches every bank writer-first in both configs, no cycle. Gate (baseline re-measured first: 29/12 sweep, baseline bake reproducing the 10c337fd… defect): battery 3,565/0/3; goldens unmoved (1,243 / c55c3a26…0915 / b0a65e5b…0495 / multiset 672e18d6…2a6f; L2-gshare 1,284); BPredUnitV2 696 passed/2 xfailed, BACV2 134, FTQ 159; permutation sweep 24/24 identical memory; sweep 29/12 unchanged; 6/6 independent generation draws PASS, all exact-digest — the differential is green by construction. Part 2 — Route B LANDED. Probe first (after a staging correction: the staged scripts under-counted MemIQCL's pending_inserts unpacks — _dispatch_rdy's scan at :587 plus _free_count's at :615; both fixed and the census re-verified): exactly 1 consulted source fired in the corpus (INT seq=2 s_idx=0), old=1 new=1 agreement, 0 disagreements → lands as priced, no Trap-#3 constraint (coverage thin — 1 fire — with the directed IEW lost-wakeup tests inside the IEW suite under the probe). ScoreboardCL gains the insert_ready query (predicate verbatim, NOT getReg; 5-element array + named members hybrid); Int/Mem IQ evaluate it in _dispatch_method and carry the bits in the widened pending-insert records (bits before req); @update_ff consumes the bits with the call-site guard verbatim (Float/Vector narrowing preserved); the _sb_ref injections and None pre-declarations are deleted; the census-guard allowlist is RETIRED (static_members_guard GREEN with no allowlisted exceptions — any object.__setattr__ in the model is now a plain violation). Three completion fixes inside the priced widening arm, each forced by a named bake error: the _make_pending_inserts factory annotations widened to the new record shapes; the bits element declared List[bool] (not int); MemIQCL's _init_entry closure parameter annotated List[bool] (subscript-only use had defaulted to int). Gate: goldens unmoved; battery 3,565/0/3 (the in-gate run read 3,429/0/2 — the Testbench directory hit the battery's 600 s timeout under severe contention, WriteBack 72.7 s vs 2.0 s baseline in the same run; Testbench re-run isolated: 136 passed/1 xfailed, restoring the total); suites IEW 113 / IQ 132 / Dispatch 50 / Scoreboard 57; permutation sweep 24/24; demo + FTQ differentials PASS; cfg_guard GREEN at 38, tb_access_guard GREEN; 6/6 independent draws PASS, all exact-digest. Generation sweep 29/12 → 19 problems / 7 classes: the five cluster-IQ standalone roots generate clean and IQCL drops 6 → 1; IQCL's remaining problem is an elaboration UpblkCyclicError ring through up_distribute_sre_shadow that the swap test proves pre-exists Route B (pre-Route-B tree: 6 problems, the same cycle family first) — standalone-only, full core unaffected, no fix attempted. Back-reference replacement is COMPLETE: both injections replaced by method interfaces; the translator's pattern-A apparatus retirement stays deferred behind its all-roots census. UNCOMMITTED (gem5 af9e961898, pymtl3 2d254288); record backref_record.md §§8–9.
