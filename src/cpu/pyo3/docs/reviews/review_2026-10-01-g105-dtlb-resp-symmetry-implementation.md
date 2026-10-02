# Review 2026-10-01 — G10-5 step 3: DTLB→LSQ response-interface symmetry + dead-import cleanup

**Scope.** The uncommitted increment described in
`review_prompt_2026-10-01-g105-dtlb-resp-symmetry.md`, on top of the already
uncommitted G10 waves 1–2 (Batch 5/6 multi-port DTLB and friends):

| File | Footprint (whole working-tree diff) | This step's share |
|---|---|---|
| `src/cpu/pyo3/pymtl3/o3/interfaces/lsq_dtlb_ifc.py` | 20 lines | all of it: 6 dead imports removed, `DTLBToLSQResp` docstring + `dtlb_resp_tag` + to_dict/from_dict |
| `src/cpu/pyo3/pymtl3/o3_testbench/o3_core_bare_metal_tb_cl.py` | 100 lines | fifo comment + import + `resp = DTLBToLSQResp(` construction + both positional unpacks; the rest is Batch 5/6 content (see §5) |

**Method.** Read-only review per the prompt. Diff-level equivalence analysis
against HEAD, full read of both files and the four code anchors
(`lsq_parent_cl.py` L1102-1107, `dtlb_probe_cl.py` L166-182/L301-354,
`types.py` FaultInfo + `as_fault_info`), spec-first read of the four docs, then
reviewer-side rerun of the full §5 verification baseline plus an independent
dataclass roundtrip smoke.

**Severity code** (per the prompt §7): blocker / major / minor / note.

---

## Executive summary

The change does exactly what it claims: it rewires the TB's DTLB response path
through `DTLBToLSQResp` as a payload-shape carrier while keeping the physical
call positional, and removes six dead imports. I verified the four positional
arguments are the *same expressions, in the same order, from the same
`_sv39_walk(req)` call* as the pre-change `resp_args` tuple, at both call
sites (latency-0 direct and fifo). No consumer of the old tuple shape exists
outside the two edited regions; the fifo countdown machinery only ever touches
`entry[1]`. The dataclass roundtrips losslessly, old dicts deserialize with
`dtlb_resp_tag=0`, and the four pre-existing field defaults are unchanged.

Runtime: py_compile clean; DTLBProbe 29, LSQParent 266, Testbench 115+1xf all
green (reviewer rerun); ELF `rv64ui-v-and` det=1 seed=42 **cycles=15574 PASS,
all_squashes=171 — bit-exact** against the pre-change baseline, confirming
zero behavior change.

No blockers, no majors. Two pre-existing documentation findings (one of them
the spec drift the prompt explicitly asked me to look for), two optional
notes. **APPROVE.**

---

## 1. Findings

### Blocker
None.

### Major
None.

### Minor

**M-1 (spec drift, pre-existing Batch 5 — NOT introduced by this change).**
"at most one `dtlb_resp` per cycle" is stale in two places:
- `DTLBProbeCL_SubBlock_Spec.md` §1.3 L29: "The TB MMU must emit at most one
  `dtlb_resp` per cycle."
- `ADR 0039` §"TB (MMU) emulation" L54: "The TB must emit at most **one
  `dtlb_resp` per cycle** (the single-slot DTLBProbe pending buffer drops
  back-to-back responses)."

The Batch 5 code is multi-port on the response side:
`dtlb_probe_cl.py:301-304` drains `min(cfg_DTLBPorts, len(pending_dtlb_resps))`
per cycle, and the TB (`o3_core_bare_metal_tb_cl.py:173-227`) fires up to
`_cfg_dtlb_ports` per cycle with the `fired`/`budget`/`held_fifo` throttle.
The spec's own §Timing L108 already carries a SUPERSEDED note lifting the
single-port limit for the *request* side; the response-side sentences at L29
(and ADR 0039 L54) were simply not updated. Non-blocking per prompt §6.6.
Suggested fix when the spec is next revised: extend the L108 supersession
pattern to the §1.3 sentence, and add an ADR-0039 errata/annotation (ADRs are
historical records; a dated note is the usual treatment here).

### Notes

**N-1 (doc gap, pre-existing).** `LSQParentCL_SubBlock_Spec.md` documents no
external DTLB→LSQParent `dtlb_resp` port at all (grep: zero `dtlb_resp`
occurrences in the file — §1 covers `translate_result` §1.7 but not the
DTLB response ingress). The pass-through contract exists only in code
(`lsq_parent_cl.py:1102-1107`, `s.dtlb_resp //= s.dtlb_probe.dtlb_resp`) and
in the audit doc. The review prompt's doc table assumed a "dtlb_resp 端口节"
there; it does not exist. Worth adding alongside the M-1 spec fix.

**N-2 (this change; optional).** No committed regression test pins the
`DTLBToLSQResp` shape. The audit's "smoke (构造/序列化/roundtrip/默认值)" was
ad-hoc — the two untracked test files are G10-4's, and grep confirms zero
`DTLBToLSQResp` references under `o3-block-tests/`. The class is now
load-bearing (constructed once per TB translation response), so a ~10-line
roundtrip/field-order test would pin it against future edits. Optional: the
full path is exercised end-to-end by the Testbench suite and every ELF run.

**N-3 (this change; by-design).** `dtlb_resp_valid=True` is constructed but
never consumed — the physical call does not pass it and the probe never sees
it. This mirrors `dtlb_req_valid=True` on the request side (TB L140) and is
exactly the "dataclass documents the payload; call is positional" convention,
so it is consistent. Recorded so a future reader does not mistake it for a
live signal.

---

## 2. Checklist verification (prompt §6)

**1. Physical signature unchanged — VERIFIED.**
Pre-change (HEAD): `resp_args = (req.dtlb_req_tag, paddr, fault_info, False)`
fired as `s.core.dtlb_resp(*resp_args)`; fifo held `[resp_args, latency]` and
fired `s.core.dtlb_resp(*entry[0])`.
Post-change: `resp = DTLBToLSQResp(dtlb_resp_valid=True,
dtlb_resp_tag=req.dtlb_req_tag, dtlb_resp_paddr=paddr,
dtlb_resp_fault=fault_info, dtlb_resp_miss=False)`
(`o3_core_bare_metal_tb_cl.py:182-188`), unpacked as the same four positional
arguments at both call sites (L190-195 latency-0; L216-221 fifo). The four
expressions are identical to the old tuple: tag ≡ `req.dtlb_req_tag`, paddr
and fault from the same `_sv39_walk(req)` call (L177), miss ≡ `False`. The
callee signature `method(tag, paddr, fault, miss)` with `rdy=True` is
unchanged (`dtlb_probe_cl.py:170-182`), and `as_fault_info` passes the
`FaultInfo` instance through untouched (`types.py:201-206`), so the probe
stores exactly what it stored before.

**2. Symmetry — VERIFIED.** `LSQToDTLBReq` docstring (L25-26: "The actual
core->TB call is positional; this dataclass documents/structures the payload")
and the new `DTLBToLSQResp` docstring (L99-106: "The actual LSQ-side call
stays positional (tag, paddr, fault_info, miss); the TB constructs this
dataclass and unpacks the fields at the call site") state the same convention
in both directions. The request side constructs `LSQToDTLBReq` in
`_dtlb_req_method` (TB L138-158) and the response side now constructs
`DTLBToLSQResp` in `up_tlb_resp` — mirrored structure, mirrored comments.

**3. Dataclass shape — VERIFIED** (reviewer-side smoke, independent of the
author's):
- `to_dict`/`from_dict` roundtrip of a fully-populated instance is lossless
  (`ROUNDTRIP_OK`), including the new `dtlb_resp_tag`.
- Backward compatibility: a dict without `dtlb_resp_tag` deserializes with
  tag=0 and default `FaultInfo()` (`BACKCOMPAT_OK`).
- The four pre-existing field defaults are unchanged: `(False, 0, 0,
  FaultInfo(), False)` (`DEFAULTS_OK`).
- Field order is `(valid, tag, paddr, fault, miss)`; the only constructor in
  the tree is keyword-based (grep: zero other `DTLBToLSQResp(` sites), so the
  mid-class insertion cannot shift any positional use.
- `dtlb_resp_valid=True` semantics: see N-3.

**4. Fifo semantics — VERIFIED.** Entry shape changed from
`[4-tuple, countdown]` to `[DTLBToLSQResp, countdown]`; the only machinery
that touches fifo entries outside the two edited regions is the countdown
decrement `if entry[1] > 0: entry[1] -= 1` (TB L536-538), which is
payload-agnostic, and `s._tlb_resp_fifo.clear()` on reset (L523). The
countdown / port-budget (`fired < s._cfg_dtlb_ports`, `budget =
s._cfg_dtlb_ports - fired`, `budget -= 1`) / held-ordering
(`held_fifo + remaining`) logic is byte-identical to the Batch 5 state — this
step's only edit inside the consumption loop is `r = entry[0]` plus the
attribute unpack replacing `*entry[0]` (same four values, same call count).

**5. Dead-import adjudication — VERIFIED.** Full-file read of
`lsq_dtlb_ifc.py` (133 lines): the six deleted names (`List`, `O3Params as P`,
`PhysRegId`, `RegId`, `VMContext`, `_u48`) have zero references — "VM context"
in the `LSQToDTLBReq` docstring is prose, not a binding. The six kept names
are all referenced: `dataclass` (L16/L95), `field` (L111), `Any`/`Dict` (type
hints), `FaultInfo` (L111/L119/L129-130), `_u64` (L118). Additionally, the
only external importer of the module in the tree is the TB (L113-116),
importing just the two dataclasses, so the removals cannot break any other
consumer.

**6. Spec consistency — VERIFIED with one drift finding.** The physical
signature matches DTLBProbe spec §1.3 (L29: `dtlb_resp(tag, paddr, fault:
FaultInfo, miss)`) and §3.2 (L70); the fault semantics match ADR 0039 (the TB
walker returns `FaultInfo` descriptors with mcause 12/13/15 coding —
`_sv39_walk` return sites, TB L744-1097). The stale "at most one per cycle"
sentence is recorded as M-1 (pre-existing, non-blocking per the prompt).

**7. No out-of-scope changes — VERIFIED.** `LSQToDTLBReq` is untouched (the
interface-file diff has no hunks inside it). The TB diff's only hunks outside
the TLB-agent region are `_cfg_dtlb_ports` (L68-69, Batch 5) and the
dcache_resp comment rewording (~L409-421, Batch 6) — both prior batches, both
comment/wiring-only relative to this step. No LSQ-side consumer handler,
`translate_result`, or walker logic was touched.

---

## 3. Runtime verification (reviewer rerun, prompt §5)

| Check | Result | Expected |
|---|---|---|
| `py_compile` both files | OK | OK |
| DTLBProbe block tests | **29 passed** (0.79s) | 29 |
| LSQParent block tests | **266 passed** (23.70s) | 266 |
| Testbench block tests | **115 passed, 1 xfailed** (881.21s) | 115 passed, 1 xfailed |
| ELF `rv64ui-v-and` det=1 seed=42 | **cycles=15574 PASS, all_squashes=171** | 15574 PASS, 171 (bit-exact) |
| Dataclass smoke (roundtrip / backcompat / defaults / field order) | all OK | — |

The three block-test directories were run separately (the known sibling
conftest collection clash is a pre-existing condition, not exercised here).
The ELF number is bit-identical to the batch-11 baseline recorded in the
audit, which is the strongest available evidence for the "zero behavior
change" claim.

---

## 4. Decomposition: this step vs prior uncommitted content

Working-tree diff of the TB file contains three authorship layers; the
reviewed increment is the third:

| Layer | Anchors |
|---|---|
| Batch 5 (prior) | `_cfg_dtlb_ports` wiring L68-69; `up_tlb_resp` header comment L165-172; `fired` counter L173/L200; port budget L209/L222; `held_fifo` reorder L211/L224/L227 |
| Batch 6 (prior) | dcache_resp comment rewording ~L409-421 |
| **G10-5 wave-2 (this step)** | fifo comment L111; `DTLBToLSQResp` import L113-116; `G10-5 wave-2` comment L178-181; `resp = DTLBToLSQResp(` L182-188; positional unpack L190-195; fifo payload L197-199; `r = entry[0]` unpack L215-221 |

The interface-file diff is entirely this step's. The audit's §6.E "同日追加"
entry decomposes the same way, and the cumulative tree state (31 modified
files + 2 untracked test files) matches the audit's recorded terminal state.

---

## 5. Verdict

**APPROVE.**

- The restructuring is provably value-equivalent at both call sites, and the
  full verification baseline (four suites + bit-exact ELF) reproduced green
  on the reviewer side.
- The dataclass completion (`dtlb_resp_tag`) fixes the shape gap that made
  the class unusable as a carrier, with lossless roundtrip and backward-
  compatible deserialization.
- All findings are documentation-level and pre-existing (M-1, N-1) or
  optional hardening (N-2, N-3); none block this change. M-1/N-1 should be
  folded into the next spec-revision pass for DTLBProbeCL/LSQParentCL and an
  ADR-0039 annotation.
