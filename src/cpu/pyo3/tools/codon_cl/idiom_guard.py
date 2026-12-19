#!/usr/bin/env python3
"""idiom_guard.py - census guard for the compiled-seam
silent-mistranslation idiom class (compiled-core FP/AMO seam
fix, 2026-12-16; dict_guard/aux_guard family).

The class: Python arbitrary-precision integer idioms that are
correct in Python, are emitted verbatim into int64-typed Codon
functions, and silently change meaning there. Two live sites
stood for months (see compiled_seam_divergence_diagnosis.md):

  * mask-then-arithmetic-shift normalization -
    ((val & 0xFFFF...) >> k) != ALLONES: in int64 the mask is
    -1 (a no-op) and >> is arithmetic, so the check compares -1
    against the all-ones constant and always misfires
    (_sb_nan_box / _nan_box_fp_operand, both now rewritten to
    the post-shift-mask form).
  * mask collapse - (1 << (size*8)) - 1 at size 8: Codon/LLVM
    evaluates int64 1 << 64 as 1, so the mask is 0 and every
    AMO _d stored 0 (_amo_compute_new, now size-8-branched).

This guard censuses the two patterns across the compiled
module set (pymtl3/o3/**; the generated seam file
static_isa_compute.py is the census target for the nan-box
site - the generator template is kept in sync by the regen
discipline, and the compiled-semantics fixture extracts the
helpers from the generated file):

  PATTERN S - (x & ALLONES) >> k, an all-ones mask (>=
  0xFFFFFFFF) applied BEFORE a right shift. The conforming
  form masks AFTER the shift. Pinned: ZERO hits, live or in
  the emitted engine.

  PATTERN M - (1 << k) - 1 mask constructions. Every hit is
  classified into exactly one pinned class:
    CONST-LT64  k a constant < 64: exact in both semantics.
    CONST-GE64  k a constant >= 64: legitimate only as masks
      riding Int[128]/declared-wide values in the emitted
      engine, or in Python-side helpers never emitted
      (types.py _u64/_uLine, the static_isa loader) - the
      diagnosis audit's disposition, corroborated by the
      integer core's bit-exactness (an int64-0 mask on a live
      path would zero it everywhere). Pinned per file.
    EXPR        k a non-constant expression outside the
      watchlist: configuration-bounded shifts (cfg widths,
      tag/index/set widths), page-table format shifts
      (ptshift / sz_shift / e_shift, <= 48 by the Sv39/48
      formats), byte-size*4 masks (<= 32), small structural
      expressions. None can reach 64 under the model's
      configurations. Pinned per file.
    WATCHLIST   byte-size (* 8) sites and the fix's own
      sites, pinned individually below with dispositions.
      CONFORMING / BOUND / NOT-EMITTED entries pass; LIVE
      and SUSPECT entries are standing FAIL lines - named
      findings that stay visible on every run until their
      own ruling resolves them (a guard that greens over a
      known live form would be a false gate).

  PATTERN V - value recombination (lo | (hi << 64)): a
  128-bit register image assembled from two 64-bit lanes.
  In int64 the << 64 collapses and the high lane aliases
  onto the low half. The conforming form is cast-led:
  VecValue(hi) << 64 with the low lane taken as a bit
  pattern before widening. Every hit is pinned in
  WATCHLIST_V with its led-ness; an unpinned hit fails.

  WIDE-LITERAL CENSUS (layer 2) - no Int[N](c) with c at
  or past the int64 boundary (>= 2**63 or <= -2**63) may
  appear in the emitted engine.  _int_wrap's limb path
  once emitted such constants bare, and Codon types the
  decimal as int64 first - Int[128](18446744073709551615)
  evaluates to -1 - so the limb itself was wrong (the
  wide-literal folding defect, repaired 2026-12-17:
  every limb is now built from two 32-bit halves, and
  the VecValue call arm delegates out-of-range constants
  to the same path).  A conforming engine carries none;
  the largest emitted wide constant in the standing
  bake is 2**32 - 1.

  LAYER 2 - a real O3CoreCL generation (aux_guard's recipe,
  both manifests) whose emitted engine.codon is censused:
  pattern S must be absent; the emitted (1 << ...) - 1 lines
  must be exactly the watchlist's emitted counterparts (the
  fixed _amo_compute_new ternary among them); the fixed
  _sb_nan_box must carry its post-shift forms; the
  Python-side _u64/_uLine helpers must not be emitted.

  NEGATIVE FIXTURES - embedded snippets carrying the two
  pre-fix forms must be flagged by the same census code.

Any hit that does not match its pinned class, count, or
watchlist entry fails and forces a re-classification.
--emit-census prints the computed census (maintenance aid
for re-classification; the pinned table below rules).

Exit 0 and prints IDIOM GUARD GREEN on success; violations
print IDIOM GUARD FAIL lines and exit 1.
"""

import ast
import json
import os
import re
import subprocess
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
PYO3_DIR = os.path.normpath(os.path.join(_HERE, "..", ".."))
GEM5_DIR = os.path.normpath(
    os.path.join(PYO3_DIR, "..", "..", ".."))
PYMTL3_DIR = os.path.join(GEM5_DIR, "pymtl3_submodule")
MODEL_DIR = os.path.join(PYO3_DIR, "pymtl3")
MODEL_O3 = os.path.join(MODEL_DIR, "o3")
GEN_ENGINE = os.path.join(
    PYMTL3_DIR, "tools", "codon_cl", "gen_engine.py")
BACKDOOR_MANIFEST = os.path.join(_HERE, "tb_access_manifest.json")
AUX_MANIFEST = os.path.join(
    _HERE, "aux", "cosim_aux_manifest.json")

FAILS = []


def fail(msg):
    FAILS.append(msg)
    print(f"IDIOM GUARD FAIL: {msg}")


# ----------------------------------------------------------------
# Census core (shared by the live tree, fixtures, and layer 2's
# source side). A hit is a dict: pattern, kclass, ktext, func
# (innermost enclosing def), line.
# ----------------------------------------------------------------

def _is_one(n):
    return isinstance(n, ast.Constant) and n.value == 1


def _all_ones(v):
    return isinstance(v, int) and v >= 0xFFFFFFFF and (v + 1) & v == 0


class _Census(ast.NodeVisitor):
    def __init__(self):
        self.hits = []
        self._stack = []

    def _func(self):
        return self._stack[-1] if self._stack else "<module>"

    def visit_FunctionDef(self, node):
        self._stack.append(node.name)
        self.generic_visit(node)
        self._stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_BinOp(self, node):
        if (isinstance(node.op, ast.Sub)
                and isinstance(node.right, ast.Constant)
                and node.right.value == 1
                and isinstance(node.left, ast.BinOp)
                and isinstance(node.left.op, ast.LShift)
                and _is_one(node.left.left)):
            k = node.left.right
            if isinstance(k, ast.Constant) and isinstance(k.value, int):
                kclass = "CONST-LT64" if k.value < 64 else "CONST-GE64"
                ktext = f"const {k.value}"
            else:
                kclass = "EXPR"
                ktext = ast.unparse(k)
            self.hits.append({
                "pattern": "M", "kclass": kclass, "ktext": ktext,
                "func": self._func(), "line": node.lineno})
        if isinstance(node.op, ast.RShift) \
                and isinstance(node.left, ast.BinOp) \
                and isinstance(node.left.op, ast.BitAnd):
            for side in (node.left.left, node.left.right):
                if isinstance(side, ast.Constant) \
                        and _all_ones(side.value):
                    self.hits.append({
                        "pattern": "S", "kclass": "-",
                        "ktext": f"mask {side.value:#x}",
                        "func": self._func(), "line": node.lineno})
        if isinstance(node.op, ast.LShift) \
                and isinstance(node.right, ast.Constant) \
                and node.right.value == 64 \
                and not _is_one(node.left):
            left = node.left
            wide = isinstance(left, ast.Call) and (
                (isinstance(left.func, ast.Name)
                 and left.func.id == "VecValue")
                or (isinstance(left.func, ast.Attribute)
                    and left.func.attr == "VecValue"))
            self.hits.append({
                "pattern": "V",
                "kclass": "WIDE" if wide else "NARROW",
                "ktext": ast.unparse(node)[:90],
                "func": self._func(), "line": node.lineno})
        self.generic_visit(node)


def census_source(src):
    c = _Census()
    c.visit(ast.parse(src))
    return c.hits


def census_tree(root):
    """{relpath: [hits]} over a .py tree, relpath from root."""
    out = {}
    for dirpath, _dirs, files in os.walk(root):
        for fn in sorted(files):
            if fn.endswith(".py"):
                p = os.path.join(dirpath, fn)
                rel = os.path.relpath(p, root)
                try:
                    out[rel] = census_source(open(p).read())
                except SyntaxError:
                    fail(f"{rel}: does not parse")
    return out


# ----------------------------------------------------------------
# Pinned census. WATCHLIST entries are matched first (file,
# func, ktext, count) and removed from the counted classes.
# disposition: CONFORMING / BOUND / NOT-EMITTED pass;
# LIVE / SUSPECT print standing FAIL lines.
# ----------------------------------------------------------------

WATCHLIST = [
    # The fix's own sites (compiled-seam fix, 2026-12-16).
    dict(file="sq_store_cl.py", func="_amo_compute_new",
         ktext="size * 8", count=1, disp="CONFORMING",
         why="residual arm of the size==8 literal-mask branch; "
             "on this arm size == 4, shift 32"),
    dict(file="sq_store_cl.py", func="_amo_unsigned_lt",
         ktext="half", count=1, disp="CONFORMING",
         why="the fix's unsigned-compare helper; half in "
             "{16, 32} by construction (size in {4, 8})"),
    # Bound in source: the dominating branch takes size >= 8
    # with the literal mask; this line sees size < 8 only.
    dict(file="lq_core_cl.py", func="_sext_load_data",
         ktext="size * 8", count=1, disp="BOUND",
         why="dominating `if size >= 8` branch uses the "
             "0xFFFFFFFFFFFFFFFF literal; shift <= 56 here"),
    # Not emitted into the gated O3CoreCL engine (layer 2
    # re-verifies every run); in-body forms retained for
    # configurations where these components are driven from
    # Python. Standalone roots are generation-gated only.
    dict(file="icache_cl.py", func="_extract_window",
         ktext="size * 8", count=1, disp="NOT-EMITTED",
         why="ICacheCL is not in the gated engine's module "
             "set (layer 2 emitted census)"),
    dict(file="icache_v2_cl.py", func="_extract_window",
         ktext="size * 8", count=1, disp="NOT-EMITTED",
         why="ICacheV2CL's window extract is not emitted in "
             "the gated engine (layer 2 emitted census)"),
    dict(file="pl2_cache_cl.py", func="_byte_mask",
         ktext="size * 8", count=1, disp="NOT-EMITTED",
         why="PL2CacheCL's byte extract is not emitted in "
             "the gated engine (layer 2 emitted census)"),
    # Python-side serialization helpers, never emitted
    # (layer 2 checks their absence from the engine).
    dict(file="interfaces/types.py", func="_uLine",
         ktext="P.CacheBlkSize * 8", count=1,
         disp="NOT-EMITTED",
         why="512-bit line mask for the to_dict/from_dict "
             "serialization path; Python-side only"),
    # Cache-line-width masks (line bytes * 8 = the 512-bit
    # line width) in peek helpers: not byte-size access
    # masks, and not emitted into the gated engine (layer 2
    # re-verifies every run).
    dict(file="l1dcache_cl.py", func="peek_line",
         ktext="s._cfg_cache_line_width * 8", count=1,
         disp="NOT-EMITTED",
         why="512-bit line-width mask in a peek helper; not "
             "emitted in the gated engine (layer 2 census)"),
    dict(file="pl2_cache_cl.py", func="peek_fresh",
         ktext="s._cfg_cache_line_width * 8", count=1,
         disp="NOT-EMITTED",
         why="512-bit line-width mask in a peek helper; not "
             "emitted in the gated engine (layer 2 census)"),
    # The SQ forwarding byte-selects (vector-walker fix,
    # 2026-12-17): the pricing's instrumented probe proved
    # both sites reachable and load-bearing at size == 8
    # (227 executions in rv64ui-p-ld_st; an int64-semantics
    # mirror fails the test) - the bare form was LLVM poison,
    # benign in the pre-fix bake by optimizer outcome only.
    # Both now carry the size==8 literal ternary (the
    # _amo_compute_new form); the pinned hit is the ternary's
    # residual arm (size < 8 there). Site 2's result has no
    # consumer in the tree but is maintained as site 1's
    # mirror and was fixed identically.
    dict(file="sq_store_cl.py", func="_forward",
         ktext="size * 8", count=1, disp="CONFORMING",
         why="residual arm of the size==8 literal-mask "
             "ternary (vector-walker fix, 2026-12-17)"),
    dict(file="sq_store_cl.py", func="up_process_forward",
         ktext="s.pending_forward_size * 8", count=1,
         disp="CONFORMING",
         why="residual arm of the size==8 literal-mask "
             "ternary (vector-walker fix, 2026-12-17)"),
    # The LSQ vector-load assembly walker's LIVE entry
    # stood here until the vector-walker fix (2026-12-17).
    # Its mask construction is now cast-led -
    # (VecValue(1) << (_sz * 8)) - 1 on the declared
    # Int[128] width - which is outside pattern M's form by
    # construction (M matches the bare-literal 1 <<), so
    # the census counts no hit and no entry is pinned. The
    # compiled form is gated by the compiled-semantics
    # fixture's walker corpus and layer 2's emitted-form
    # presence checks.
]

# Pattern V pinned census (vector-walker fix, 2026-12-17).
# Matched on (file, func, led-ness); any other pattern-V hit
# in the tree fails as unclassified.
WATCHLIST_V = [
    # The FUPool seed pack: cast-led recombination. Lane 6
    # is masked to its 64-bit pattern after widening; the
    # mask constant folds through _int_wrap's limb path,
    # whose limbs are built from 32-bit halves since the
    # folding repair (2026-12-17) - before it, the fold
    # emitted the mask as a wide literal the compiled form
    # evaluated as -1, and this site carried the halves
    # construction by hand.
    dict(file="fu_pool_cl.py", func="_fu_operand_impl",
         wide=True, count=1, disp="CONFORMING",
         why="seed pack rides VecValue (Int[128]); lane 6 "
             "masked to its 64-bit pattern after widening, "
             "the mask folded through the repaired "
             "halves-limb path"),
    # The vec-store STD handoff pack stood here as LIVE
    # until the fourth-instance landing (2026-12-17).
    # Proven operative at the LSQ level (the forwarding
    # CAM byte-selects element 0 from the entry's
    # store_data - consumer census + instrumented probe
    # in fourth_instance_folding_pricing.md), it was
    # dropped to the operative low lane under shape (ii)
    # (data = operands[4]); the source census now counts
    # no pattern-V hit at the site, and layer 2 pins the
    # emitted form (the pack's shift absent engine-wide,
    # the low-lane assignment present) in check_emitted.
]

# Per-file pinned counts for the counted classes (relpath
# from pymtl3/o3). Files with no entry must have zero hits
# in that class. Authored by --emit-census on the fixed
# tree, 2026-12-16.
CENSUS = {
    ("bpred_unit_v2_cl.py", "EXPR"): 2,
    ("btb_bank_v2_cl.py", "EXPR"): 1,
    ("decode_cl.py", "CONST-GE64"): 5,
    ("fu_pool_cl.py", "CONST-GE64"): 3,
    ("gshare_v2_cl.py", "EXPR"): 1,
    ("icache_cl.py", "EXPR"): 3,
    ("icache_v2_cl.py", "EXPR"): 4,
    ("indirect_pred_cl.py", "EXPR"): 3,
    ("interfaces/commit_rob_ifc.py", "EXPR"): 1,
    ("interfaces/static_isa.py", "CONST-GE64"): 1,
    ("interfaces/static_isa_dialect.py", "EXPR"): 1,
    ("interfaces/types.py", "CONST-GE64"): 1,
    ("interfaces/types.py", "CONST-LT64"): 3,
    ("interfaces/wb_physreg_ifc.py", "EXPR"): 2,
    ("itlb_cl.py", "CONST-GE64"): 8,
    ("itlb_cl.py", "EXPR"): 6,
    ("l1dcache_cl.py", "EXPR"): 14,
    ("lsq_parent_cl.py", "EXPR"): 1,
    ("mmu_cl.py", "CONST-GE64"): 30,
    ("mmu_cl.py", "EXPR"): 25,
    ("phys_reg_file_cl.py", "EXPR"): 1,
    ("pl2_cache_cl.py", "EXPR"): 5,
    ("read_operand_mem_cl.py", "CONST-GE64"): 1,
    ("read_operand_vector_cl.py", "CONST-GE64"): 1,
    ("sq_store_cl.py", "EXPR"): 1,
    ("tage_v2_cl.py", "EXPR"): 8,
}

# Emitted (layer 2) pinned mask lines, whitespace-stripped.
# The full (1 << ...) - 1 population of the gated engine,
# read off the fixed bake's engine.codon: the watchlist's
# emitted counterparts (amo ternary, _amo_unsigned_lt hmask,
# the LQ bound site, the SQ suspect pair, the walker pair)
# plus the benign emitted population (constant shifts, the
# Int[128]-riding extract, cfg-bounded widths, instruction
# field extracts). Any drift fails for re-classification.
EMITTED_M_LINES = {
    "mask = 18446744073709551615 if size == 8 else (1 << size * 8) - 1",
    "hmask = (1 << half) - 1",
    "_fwd_mask = 18446744073709551615 if size == 8 else (1 << size * 8) - 1",
    "result = data & (1 << size * 8) - 1",
    "_fwd_mask = 18446744073709551615 if s.pending_forward_size == 8 else (1 << s.pending_forward_size * 8) - 1",
    "byte_enable = (1 << 128 // 8) - 1",
    "h ^= path >> 10 * s & (1 << width) - 1",
    "idx_mask = (1 << N) - 1",
    "mask = (1 << s) - 1",
    "return h & (1 << 10) - 1",
    "return int((self._value >> (i * s)) & Int[128]((1 << s) - 1))",
    "self._cfg_k_cnt_mask = (1 << 5) - 1",
    "self.cfg_lrsc_reservation_mask = ~((1 << cfg.lrsc_reservation_set_size_exp) - 1)",
    "val = mach_inst >> lo & (1 << hi - lo + 1) - 1",
}


def check_fixtures():
    """The census must flag the two pre-fix forms."""
    s_fix = (
        "def _sb_nan_box(val, width):\n"
        "    if width == 32:\n"
        "        if ((val & 0xFFFFFFFFFFFFFFFF) >> 32) != 0xFFFFFFFF:\n"
        "            return 0x7FC00000\n"
        "        return val & 0xFFFFFFFF\n"
        "    return val\n")
    hits = census_source(s_fix)
    if not any(h["pattern"] == "S" for h in hits):
        fail("negative fixture: pre-fix nan-box form NOT "
             "flagged as pattern S")
    m_fix = (
        "def _amo_compute_new(old, rs2, op, size):\n"
        "    mask = (1 << (size * 8)) - 1\n"
        "    return (old + rs2) & mask\n")
    hits = census_source(m_fix)
    m = [h for h in hits if h["pattern"] == "M"]
    if not (len(m) == 1 and m[0]["ktext"] == "size * 8"
            and not _watchlist_match("sq_store_cl.py", m[0],
                                     in_fixture=True)):
        fail("negative fixture: pre-fix AMO mask NOT flagged "
             "as an unclassified byte-size site")
    v_fix = (
        "def pack(lane6, lane7):\n"
        "    return lane6 | (lane7 << 64)\n")
    v = [h for h in census_source(v_fix)
         if h["pattern"] == "V"]
    if not (len(v) == 1 and v[0]["kclass"] == "NARROW"):
        fail("negative fixture: pre-fix pack form NOT "
             "flagged as a narrow pattern-V site")
    v_fix2 = (
        "def pack(lane6, lane7):\n"
        "    return VecValue(lane6) | (VecValue(lane7) << 64)\n")
    v = [h for h in census_source(v_fix2)
         if h["pattern"] == "V"]
    if not (len(v) == 1 and v[0]["kclass"] == "WIDE"):
        fail("negative fixture: cast-led pack form NOT "
             "classified as a wide pattern-V site")
    bad = "x = Int[128](18446744073709551615)\n"
    if not _emitted_wide_literal_hits(bad):
        fail("negative fixture: emitted Int[128](2^64-1) "
             "NOT flagged by the wide-literal census")
    good = ("x = Int[512](4294967295) | "
            "Int[512](4294967295) << Int[512](32)\n"
            "y = Int[128](-1)\n")
    if _emitted_wide_literal_hits(good):
        fail("negative fixture: halves-limb emission "
             "flagged by the wide-literal census")


def _watchlist_match(rel, hit, in_fixture=False):
    """True if the hit is consumed by a watchlist entry (the
    caller tracks counts). Fixture hits never match: their
    func/file context is synthetic."""
    if in_fixture:
        return False
    for w in WATCHLIST:
        if w["file"] == rel and w["func"] == hit["func"] \
                and w["ktext"] == hit["ktext"]:
            return w
    return None


def check_tree():
    tree = census_tree(MODEL_O3)
    # Pattern S: zero live hits.
    for rel, hits in tree.items():
        for h in hits:
            if h["pattern"] == "S":
                fail(f"pattern S live at {rel}:{h['line']} "
                     f"({h['ktext']}) in {h['func']}")
    # Watchlist consumption.
    consumed = {id(w): 0 for w in WATCHLIST}
    counted = {}
    for rel, hits in tree.items():
        for h in hits:
            if h["pattern"] != "M":
                continue
            w = _watchlist_match(rel, h)
            if w is not None:
                consumed[id(w)] += 1
                continue
            if "* 8" in h["ktext"]:
                fail(f"unclassified byte-size mask at "
                     f"{rel}:{h['line']} ({h['ktext']}) in "
                     f"{h['func']} - re-classify in idiom_guard")
                continue
            key = (rel, h["kclass"])
            counted[key] = counted.get(key, 0) + 1
    for w in WATCHLIST:
        got = consumed[id(w)]
        if got != w["count"]:
            fail(f"watchlist {w['file']}:{w['func']} "
                 f"({w['ktext']}): census counts {got}, "
                 f"pinned {w['count']}")
        elif w["disp"] in ("LIVE", "SUSPECT"):
            fail(f"{w['disp']} idiom instance: "
                 f"{w['file']}:{w['func']} ({w['ktext']}) - "
                 f"{w['why']}")
    # Pattern V consumption.
    consumed_v = {id(w): 0 for w in WATCHLIST_V}
    for rel, hits in tree.items():
        for h in hits:
            if h["pattern"] != "V":
                continue
            w = None
            for cand in WATCHLIST_V:
                if cand["file"] == rel \
                        and cand["func"] == h["func"] \
                        and cand["wide"] == \
                        (h["kclass"] == "WIDE"):
                    w = cand
                    break
            if w is None:
                fail(f"unclassified pattern-V site at "
                     f"{rel}:{h['line']} ({h['ktext']}) in "
                     f"{h['func']} - re-classify in "
                     f"idiom_guard")
                continue
            consumed_v[id(w)] += 1
    for w in WATCHLIST_V:
        got = consumed_v[id(w)]
        if got != w["count"]:
            fail(f"watchlist-V {w['file']}:{w['func']} "
                 f"(wide={w['wide']}): census counts {got}, "
                 f"pinned {w['count']}")
        elif w["disp"] in ("LIVE", "SUSPECT"):
            fail(f"{w['disp']} idiom instance (pattern V): "
                 f"{w['file']}:{w['func']} - {w['why']}")
    # Counted classes vs the pinned table.
    keys = set(counted) | set(CENSUS)
    for key in sorted(keys):
        rel, kclass = key
        got = counted.get(key, 0)
        want = CENSUS.get(key, 0)
        if got != want:
            fail(f"census drift {rel} {kclass}: counted "
                 f"{got}, pinned {want} - re-classify")
    return tree


def emit_census():
    tree = census_tree(MODEL_O3)
    counted = {}
    for rel, hits in tree.items():
        for h in hits:
            if h["pattern"] != "M":
                continue
            if _watchlist_match(rel, h) is not None:
                continue
            if "* 8" in h["ktext"]:
                print(f"UNCLASSIFIED {rel} {h['func']} "
                      f"{h['ktext']}")
                continue
            key = (rel, h["kclass"])
            counted[key] = counted.get(key, 0) + 1
    for (rel, kclass) in sorted(counted):
        print(f"    ({rel!r}, {kclass!r}): "
              f"{counted[(rel, kclass)]},")


_EMITTED_M_RE = re.compile(r"\(1 << .*\) - 1")
# The emitter renders constants in decimal, so pattern S is
# matched as (x & CONST) >> with CONST captured and tested
# for the all-ones shape in code.
_EMITTED_S_RE = re.compile(r"& (0x[0-9A-Fa-f]+|\d+)\) >>")


def _emitted_s_hits(engine_src):
    hits = []
    for ln in engine_src.splitlines():
        for m in _EMITTED_S_RE.finditer(ln):
            v = int(m.group(1), 0)
            if _all_ones(v):
                hits.append(ln.strip())
    return hits


_EMITTED_WIDE_LIT_RE = re.compile(
    r"Int\[\d+\]\((-?(?:0x[0-9A-Fa-f]+|\d+))\)")


def _emitted_wide_literal_hits(engine_src):
    """Emitted Int[N](c) constants at/past the int64
    boundary - the _int_wrap limb defect's signature.
    Codon types a bare decimal as int64 first, so such a
    constant is unrepresentable as written."""
    hits = []
    for ln in engine_src.splitlines():
        for m in _EMITTED_WIDE_LIT_RE.finditer(ln):
            v = int(m.group(1), 0)
            if v >= (1 << 63) or v <= -(1 << 63):
                hits.append(ln.strip())
    return hits


def check_emitted(engine_src):
    lines = [ln.strip() for ln in engine_src.splitlines()]
    m_lines = {ln for ln in lines if _EMITTED_M_RE.search(ln)}
    if m_lines != EMITTED_M_LINES:
        fail(f"emitted mask lines drift: extra "
             f"{sorted(m_lines - EMITTED_M_LINES)}, missing "
             f"{sorted(EMITTED_M_LINES - m_lines)}")
    s_hits = _emitted_s_hits(engine_src)
    if s_hits:
        fail(f"pattern S in the emitted engine: {s_hits[:3]}")
    i = engine_src.find("def mh_static_isa_compute__sb_nan_box")
    if i < 0:
        fail("emitted _sb_nan_box not found")
    else:
        body = engine_src[i:i + 700]
        for form in ("val >> 32 & 4294967295",
                     "val >> 16 & 281474976710655"):
            if form not in body:
                fail(f"emitted _sb_nan_box lacks the "
                     f"post-shift form {form}")
    if "def mh_sq_store_cl__amo_unsigned_lt" not in engine_src:
        fail("emitted _amo_unsigned_lt not found")
    # The fourth-instance retirement (2026-12-17): the
    # vec-store STD handoff must carry the low-lane drop -
    # the pack's emitted shift is absent engine-wide and
    # the low-lane assignment is present.
    if "operands[5] <<" in engine_src:
        fail("emitted handoff still carries the vec-store "
             "pack (operands[5] << ...) - the fourth "
             "instance is live in the engine")
    if "data = operands[4]\n" not in engine_src:
        fail("emitted handoff lacks the low-lane form "
             "(data = operands[4])")
    # The wide-literal census (folding repair, 2026-12-17).
    wl_hits = _emitted_wide_literal_hits(engine_src)
    if wl_hits:
        fail(f"emitted wide literal(s) at/past the int64 "
             f"boundary (the _int_wrap limb defect): "
             f"{wl_hits[:3]}")
    # The vector-walker fix's emitted forms (2026-12-17):
    # cast-led Int[128] lines the (1 << ...) - 1 census does
    # not see - pin their presence verbatim.
    for form in (
            "_wmask = (Int[128](1) << Int[128](_sz * 8)) - Int[128](1)",
            "_val = Int[128](walker.dc_data) & Int[128](_wmask)",
            "_emask = _wmask << _shift",
            "Int[128](req.operands_data[6]) & (Int[128](4294967295) | Int[128](4294967295) << Int[128](32))",
            "resp.vec_result = walker.assembled"):
        if form not in engine_src:
            fail(f"emitted vector-walker form missing: {form}")
    for name in ("mh_types__u64", "mh_types__uLine"):
        if f"def {name}" in engine_src:
            fail(f"Python-side helper {name} IS emitted - "
                 f"its CONST-GE64 disposition is void")


def check_generation():
    tmp = tempfile.mkdtemp(prefix="idiom_guard_")
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([PYMTL3_DIR, MODEL_DIR])
    cmd = [
        sys.executable, GEN_ENGINE,
        "--module", "o3.o3_core_cl", "--class", "O3CoreCL",
        "--param", "cfg.initial_pc=2147483648",
        "--out", os.path.join(tmp, "engine.codon"),
        "--fields", os.path.join(tmp, "fields.json"),
        "--report", os.path.join(tmp, "report.txt"),
        "--map", os.path.join(tmp, "map.json"),
        "--backdoor-manifest", BACKDOOR_MANIFEST,
        "--aux-manifest", AUX_MANIFEST,
    ]
    r = subprocess.run(cmd, env=env, capture_output=True,
                       text=True)
    rp = os.path.join(tmp, "report.txt")
    report = open(rp).read() if os.path.isfile(rp) else ""
    if r.returncode != 0 or "GENERATION REFUSED" in report:
        fail(f"generation failed: {report[-1500:]}")
        return
    m = re.search(r"(\d+) problem\(s\)", report)
    if not m or int(m.group(1)) != 0:
        fail("generation report is not clean: "
             f"{m.group(0) if m else 'no problem count'}")
        return
    check_emitted(open(os.path.join(tmp, "engine.codon")).read())


def main():
    if "--emit-census" in sys.argv:
        emit_census()
        return 0
    check_fixtures()
    check_tree()
    check_generation()
    if FAILS:
        print(f"IDIOM GUARD: {len(FAILS)} violation(s)")
        return 1
    print("IDIOM GUARD GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
