# Review: LSQ v2 spec set (15 `LSQv2_*` specs)

**Date:** 2026-10-03 · **Reviewer scope:** full spec-set review requested against
`docs/superpowers/plans/2026-10-02-plan-set-lsq-v2.md` (R10) and
`docs/superpowers/plans/2026-10-02-plan-set-lsq-v2-spec-set.md` (S3), with
`docs/block_spec_cl/_TEMPLATE_CL_Block_Spec.md` as the conformance baseline.

**Artifacts reviewed** (all in `docs/block_spec_cl/`, 15 files, ~41 000 words)

| # | File | Kind |
|---|---|---|
| 1 | `LSQv2_Block_Spec.md` | Block (anchor: §2 params, §3 contract, §5 memoryType) |
| 2 | `LSQv2_TestbenchInjection_Spec.md` | Injection |
| 3 | `LSQv2_LSQParentCL_SubBlock_Spec.md` | SubBlock |
| 4 | `LSQv2_LQSupport_SubBlock_Spec.md` | SubBlock |
| 5 | `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` | SubBlock |
| 6 | `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | SubBlock |
| 7 | `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | SubBlock |
| 8 | `LSQv2_LoadQueueReplay_SubBlock_Spec.md` | SubBlock |
| 9 | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` | SubBlock |
| 10 | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | SubBlock |
| 11 | `LSQv2_LoadUnit_SubBlock_Spec.md` | SubBlock |
| 12 | `LSQv2_StoreUnit_SubBlock_Spec.md` | SubBlock |
| 13 | `LSQv2_VectorLSQ_SubBlock_Spec.md` | SubBlock |
| 14 | `LSQv2_MergeBuffer_SubBlock_Spec.md` | SubBlock |
| 15 | `LSQv2_StoreSetCL_SubBlock_Spec.md` | SubBlock |

**Also read:** both plan-sets in full; `_TEMPLATE_CL_Block_Spec.md`;
v1 `LSQ_Block_Spec.md` §1.1–§1.2 (to verify the frozen signatures);
`docs/top_spec/xiangshan-lsq-spec.md` §3.3/§7.2/§7.3/§7.4/§8.2–§8.5/§9.1/§10.2/§11.1
(the declared behavioural source).

**Method.** Complete read of all 15 specs (no sampling), then four passes:
(a) *conformance* — every file against the spec-set §2 skeleton and the template's
Variant-A/B section discipline; (b) *consistency* — every named port, status read,
parameter and index space traced from producer to consumer across all 15 files;
(c) *source fidelity* — every XS-derived number, formula and wake condition checked
against `xiangshan-lsq-spec.md`; (d) *plan conformance* — each spec against its
spec-set §3 card and the plan-set decisions V1–V16 / D1–D4 / I1–I11.
Per spec-set §0 ("cross-references by file + section, never by line number") all
anchors below are **file §section**, not line numbers.

**Tooling caveat (affects reproducibility, not findings).** `grep`/`rg` over the
`\\wsl.localhost\…` UNC path fails *silently* on some files ("File too large",
"insufficient system resources"), returning empty results that look like "no match".
All mechanical results below were re-run from inside WSL (`wsl.exe -d Ubuntu-22.04`)
or on a local copy. Anyone repeating the I2 grep audit must do the same, or they
will get false negatives.

---

## 1. Verdict

**Not yet implementable as a set — but close, and the gap is concentrated.**
The individual specs are of unusually high quality: they are self-contained,
internally disciplined, and — where I could check them — *faithful to the
XiangShan source to a degree that is rare in this repo's spec corpus*. The
blocking problems are almost all at **seams**: the external interface contract
(Block §3) has not caught up with what the sub-blocks actually need, and one
index space (`sq_idx`) is defined two different ways. Seven findings (F-1…F-7)
must close before Batch-1 tests can be written against a stable contract; the
rest are edit-class.

Concretely: **a designer can implement any one of these sub-blocks from its own
spec, but cannot yet integrate them**, because (i) the execute ports do not carry
the fields the pipelines need (F-1), (ii) `sq_idx` means "virtual" in VSQ and
"physical" in StoreUnit/Block §3.5(c) (F-2), (iii) four status inputs have no
producer (F-7), and (iv) the vector execute ports exist in five specs and in none
of the contract sections (F-4).

### 1.1 Scorecard against the four requested criteria

| Criterion | Grade | Basis |
|---|---|---|
| **Consistent** (internally + across the set) | **B−** | 410/410 internal cross-references resolve; all 21 XS-spec citations resolve. But 7 contract-level contradictions (F-1…F-7) and one boolean inversion (F-3). |
| **Concise** | **A−** | No change-history narrative, no legacy interfaces, no filler. Density is high but earned. Two specs carry drafting residue (F-38, F-42). |
| **Logical / sound** | **B** | The hard arguments (RAW matched-delay, LRQ liveness, RAR born-released fold, I4) are explicit and mostly correct. Three over-claims: F-3, F-14, F-16. |
| **Self-contained for a designer** | **B+** | Each spec restates the rulings it consumes rather than link-only — the spec-set's central goal is met. Broken by the orphan inputs (F-7), the undefined `StoreSetClearThreshold` (F-11) and the dangling "#22" refs (F-31). |
| **HW-implementable** | **B−** | Structures are XS-scale and feasible. Risks: unbounded walks with no stated HW bound (F-22), unsatisfiable capacity constraints above VLEN=128 (F-10), segment `numLsElem` exceeding `MaxFlowNum` (F-6), undefined mask coordinate space (F-23), unbounded vector uop table (F-21). |
| **Follows the original plans** | **B** | All 15 cards delivered, all in DAG order, skeleton conformance 100%. But 4 deviations were taken at authoring time without the plan-set §7 escalation the spec-set §0 authority order requires (F-3, F-5, F-8, F-11), and the spec-set file itself is still marked S3/"authoring not started" (F-43). |

### 1.2 Blocking set

| ID | Sev | Item | Owner |
|---|---|---|---|
| **F-1** | HIGH | Frozen `execute_load`/`execute_store_addr` cannot carry the fields v2 needs; the v1 per-entry state that held them is retired | Block §3 + LoadUnit §1.1 + StoreUnit §1.1 |
| **F-2** | HIGH | `sq_idx` index space defined as *virtual* (VSQ) and *physical* (StoreUnit, Block §3.5(c)); no owner for the mapping; breaks StoreSet keys | Block §3 notation, VSQ §1.1, StoreUnit §1, StoreSetCL §1.1 |
| **F-3** | HIGH | LRQ `C_MA` wake uses `∨` where XS uses `∧` → non-strict MDP waits never block (re-creates the exact G1 "correct but inert" defect) | LRQ §3.2 |
| **F-4** | HIGH | `execute_vec_load` / `execute_vec_store{,_addr}` / `accept_vec_uop` used by 5 specs, absent from Block §3; two names and two signatures for the same port | Block §3.5, VectorLSQ §1.1, parent §1.2, TB §3 |
| **F-5** | HIGH | E4c vector store data: per-flow (Block §3.5(c), TB §3, spec-set card 12) vs per-uop `vs_value` (StoreUnit §1.1/§3.5) | Block §3.5(c) vs StoreUnit |
| **F-6** | HIGH | `SEGMENT` flow count `(nf+1)×(VLEN/EEW)` exceeds `MaxFlowNum` (32…128 vs 16 at VLEN=128) → VLQ assert fires, range cannot fit `VLQSize=120`; and segment merge assembly is declared out of scope by the only block that could do it | VectorLSQ §2/§3.4, Block §2.1/§2.6, MergeBuffer §2/§5 |
| **F-7** | HIGH | Orphan inputs: `rob_head`, `tlb_walk_done`, `st_addr_ready_vec`, `st_data_ready_vec`, `sq_drain_ptr`, `sq_empty`, `mb_free_count` consumed but never produced | Block §3, PSQ §1.2, parent §1.2 |

Findings F-8…F-23 are MEDIUM (correctness-of-reasoning, parameter discipline,
completeness); F-24…F-43 are LOW (editorial, traceability, hygiene). Full list in
§2/§3/§4. **No finding requires re-opening a grilled decision (V1–V16, D1–D4)** —
the architecture itself survives the review intact.

---

## 2. What is verifiably strong

Recorded so that the fixes below do not damage it.

**S1 — Skeleton conformance is 100 %.** All 14 sub-block/injection specs carry
exactly `§0…§8` in the spec-set §2 order, with §0 "inherited frozen decisions",
§6 named test files, §7 v1 delta and §8 open items (all "None"). This is the
specific drift the spec-set §2 preamble says v1 lacked ("v1 sub-block specs only
had §1–§5; that is exactly why they drifted"). The remedy landed.

**S2 — Cross-reference discipline is excellent.** 410 intra-set references were
extracted and resolved against the target files' actual heading sets: **all 410
resolve**. All 21 distinct `XS §n.m` citations resolve to real headings in
`xiangshan-lsq-spec.md`. The 2026-09-28 audit's "line refs rot" lesson was
internalised — no spec cites a line number in another spec.

**S3 — Source fidelity, spot-checked and confirmed.** Every XS-derived value I
checked matches the source exactly:

| Claim in the v2 set | Source (`xiangshan-lsq-spec.md`) | Result |
|---|---|---|
| VLQ 120 / RAR 96 / RAW 56 / LRQ 120 / VSQ 128 / PSQ 64 (Block §2.2) | §3.1 table; §12 comparison row "120 / 96 / 56 / 16 / 120"; "PSQ 64 + VSQ 128" | ✅ exact (Uncache 16 correctly dropped, I11) |
| memoryType 5 values `b000/b001/b010/b101/b111` + all four predicates (Block §5.1) | §10.2 table + "判定辅助" line | ✅ verbatim, incl. `isCacheable = ¬bit0 ∧ ¬bit1` |
| RAR hash: low `paddr[6+i]^paddr[49−i]` i=0..4; high `paddr[6+i]^paddr[17+i]^paddr[28+i]^paddr[39+i]` i=0..10; `Cat(high,low)` (LQSupport §3.1) | §7.2 "地址哈希 genPartialPAddr" | ✅ verbatim |
| RAR: 96 entries, alloc width = `LoadPipelineWidth` = 3, **free width 4**, `enablePreAlloc=false`, `numRead=numWrite=3`, `numWDelay=1`, `numWBank=8`, no line-granularity check (LQSupport §1.1/§1.2/§5, RAR §0) | §7.2 "职责与组织" | ✅ exact |
| RAR `needEnqueue = valid ∧ isAfter(lqIdx, ldWbPtr) ∧ ¬cancelEnqueue` (RAR §3.1 #1) | §7.2 生命周期 1 | ✅ verbatim |
| RAR born-released fold `released := nc ∨ (dataValid ∧ (release hit this cycle ∨ last cycle))` **and** the runtime-marking asymmetry (no `dataValid` requirement) (RAR §3.1 #3, §3.2) | §7.2 生命周期 1–2, incl. "源码注释明确要求" | ✅ verbatim, asymmetry included |
| `rar_full = free < 2 × LoadPorts` + the misaligned head/tail spin rationale (RAR §3.5) | §7.2 "判满与性能" | ✅ verbatim rationale |
| RAW: 56 entries, `enablePreAlloc=true`, CAM ports = `StorePipelineWidth` = 2, `numWDelay=2`, key `paddr[27:4]` (24 b) (RAW §0, LQSupport §3.2) | §7.3 "职责与组织" | ✅ exact |
| RAW kind-1 match: high 22 bits (`paddr[27:6]`) exact + low 2 bits wildcarded on `wlineflag` (LQSupport §3.3) | §7.3 `enableCacheLineCheck = true` | ✅ equivalent |
| `RollbackGroupSize=8`, `TotalSelectCycles = ceil(log2(56)/log2(8))+1 = 3`, `DelayN(storeIn.valid ∧ ¬store.tlbMiss, 3)`, oldest-wins + `selectOldestRedirect` + `mdpTrain` (RAW §3.3, §5) | §7.3 生命周期 3 | ✅ exact |
| LRQ three arrival kinds (new / reuse `schedIndex` / free); `scheduled`, `blocking`, `strict`, `blockSqIdx` per-cause keys; always-ready enqueue + overflow-is-an-error (LRQ §2/§3.1) | §7.4 表项字段 + 生命周期 1 | ✅ exact |
| **LRQ == VLQ capacity rationale** "只要一条 Load 持有 LQ 表项，它就一定能进入 LRQ" (LRQ §3.6, Block I12) | §3.3 乱序窗口 | ✅ verbatim |
| `C_FF` / `C_RAR` wake formulas (LRQ §3.2) | §7.4 运行时解除阻塞 table | ✅ exact |
| Forwarding: youngest single match, no multi-store merge, `dataInvalid`→`C_FF`, `forwardInvalid`→`C_SMF`, non-zero CBO → replay, age window `[deqPtr, sqIdx)` clamped (PSQ §3.3/§5) | §8.2 + §8.4 + the "与 V2 的重要差异" note | ✅ exact, incl. the v3-dropped-merge rationale |
| SSIT 1024 direct-mapped `{valid, ssid, strict}`; LFST 64; SSIT@Decode / LFST@Rename staging; `StoreSetEnable`/`LFSTEnable`; LWT uninstantiated (StoreSetCL §2/§5) | §11.1 + §11.2 | ✅ exact (deviation from the staging correctly recorded) |
| RAR/RAW queries issued at Load **s2** (LoadUnit §0 adjudication) | §9.1 Nack note: "RAR / RAW 的查询在 Load s2 发出" | ✅ confirms LoadUnit, contradicts spec-set card 9's "s1 … + forward query" |

**S4 — Deviations from XS are recorded, not smuggled.** Single-stage PA-based
forwarding (PSQ §5), no banking (LRQ §5, LQSupport §5), no cooldown/`specialMode`
(LRQ §5), no wakeup-cancel scoreboard (LRQ §5), index-based `revoke` replacing
`revokeLastCycle`/`revokeLastLastCycle` (RAR §5, RAW §5), single-pass oldest-wins
replacing the `RollbackGroupSize` age matrix (RAW §5), no `MisalignBuffer`
(LoadUnit §5), park-instead-of-`C_DM` with a recorded fallback (LoadUnit §3.5),
`ldld_vio_check_enable` as config not CSR (RAR §5), no `HybridUnit`/`isLastElem`
(VectorLSQ §5). Each names what it replaces and why. This is exactly the
"differences vs previous version" discipline the spec-set asks for.

**S5 — The two hardest arguments in the set are correct and worth keeping as
models.** RAW §4's *matched-delay argument* (`num_w_delay = 2` and the 3-stage
detect pipeline are normative **as a pair**; shorten either alone and the
last-blocking-store case misses) and LRQ §3.6's *per-cause liveness argument*
(no cause's wake producer can be blocked by the LRQ itself) are the kind of
reasoning that makes a spec reviewable rather than merely descriptive.

**S6 — The I12 capacity argument is sound, including the misaligned case.** I
specifically checked whether a two-fragment access breaks the 1:1 LRQ↔VLQ
mapping: LoadUnit §3.6 #5 enqueues "the first-failing fragment's cause … once,
for the shared `lq_idx`", and VLQ §0/§2 give one entry per access with the
fragments sharing `lq_idx`. So `live(LRQ) ≤ live(VLQ)` holds. RAR's need for a
head+tail *pair* is correctly handled on the RAR side by the `2 × LoadPorts`
margin rather than by breaking the LRQ invariant.

---

## 3. HIGH findings (blocking)

### F-1 — The frozen execute ports cannot supply what the v2 pipelines require

**Where.** Block §3.1 (`execute_load`, `execute_store_addr` rows) vs LoadUnit
§1.1 and StoreUnit §1.1; LoadUnit §7 and VLQ §2 (retirement of the entry state).

**What.** Block §3.1 declares the v1 signatures unchanged, and they are — I
verified them against v1 `LSQ_Block_Spec.md` §1.2:
`execute_load(lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id)`,
`execute_store_addr(sq_idx, vaddr, tid, squashed, cluster_id, iq_local_id)`.

In v1 that was sufficient because the **LQ/SQ entry held everything else**: v1
§1.2 records that `size` and `is_lr` "are INSERT-time fields … and are NOT
execute args", and v1's ADR-0020 note requires entries to store `vaddr` for
re-translation. v2 deletes that store:

- LoadUnit §7: "the LQ data-path entry itself" is retired; "execution is four
  stage registers per pipeline instance".
- VLQ §2: the entry carries only `allocated / rob_idx / isvec / committed /
  vec_head / head_num / debug_paddr`.

Yet the pipelines now need far more than the frozen ports carry:

| Needed by LoadUnit §1.1 `execute_load` | On the frozen port? | Stored anywhere in v2? |
|---|---|---|
| `rob_idx`, `sre_id`, `pc` | ✗ | `rob_idx` only (VLQ §2) |
| `sq_snap` | ✗ | ✗ |
| `size`, `is_lr`, `is_amo_half` | ✗ | ✗ |
| `strictly_ordered`, `aq_class` | ✗ | ✗ |
| `ss_dep{valid, sq_idx, strict}` | ✗ | ✗ |

StoreUnit §1.1 `execute_store_addr` has the same problem for `size`, `rob_idx`,
`pc`, `flags{is_sc, is_atomic, is_release, barrier, is_cbo, cbo_type}` and `ssid`.

**Why it blocks.** `sre_id` is required by I13 (the ADR-0042 anchor law) and is
stored in the RAW entry (RAW §2) — but RAW gets it from `register`, which
LoadUnit fills from its `execute_load` payload. `ss_dep` is produced at
**dispatch** by StoreSetCL `check_inst` and consumed at **s2** by LoadUnit §3.3;
nothing carries it between. So either the ports change or a per-uop metadata
table comes back — and the latter contradicts the "stateless per pass" invariant
LoadUnit §2 asserts.

Note also that `ss_dep` and `sq_snap` must ride the uop **through the IQ**, so
this is a cross-block contract change (IEW/IQ/ReadOperand), not an LSQ-internal
edit — which is precisely why it needs an ADR.

**Fix.** Add **E5 — per-uop metadata on the execute ports** to Block §3.5, listing
the exact added fields per port and their producer (dispatch-time reservation
echo for `sq_snap`; `check_inst` for `ss_dep`; the ROB for `rob_idx`/`sre_id`),
then align LoadUnit §1.1 and StoreUnit §1.1 to it and record the decision in
plan-set §7. Per spec-set §0's authority order this must go to the plan-set
first, because plan-set §1.4 lists both ports as **frozen**.

### F-2 — `sq_idx` means two different things, and the StoreSet keys break on the difference

**Where.** VSQ §1.1 vs StoreUnit §1/§1.1 vs Block §3.5(c) vs Block §3 notation;
consumers: StoreSetCL §1.1/§2/§3.4, LoadUnit §3.3, LRQ §3.2, RAW §1.1, PSQ §3.3.

**What.** Two incompatible definitions are live:

- **Virtual.** VSQ §1.1: `enq_alloc` "Returns per-req `(virtual_pos, phys_start)`
  … `virtual_pos` is the caller-visible `sq_idx` echoed back at
  `commit_stores`/`insert` dependents." Block §3 notation: `SQIdxW =
  ceil(log2(VSQSize))` — i.e. virtual.
- **Physical.** StoreUnit §1: "Widths per Block §2 (`SQIdxW` **physical**)";
  §1.1 `execute_store_addr(…, sq_phys_idx, …)` = "the dispatch reservation
  (VSQ §1 echo)". Block §3.5(c): "pushes each active flow's element bytes to its
  PSQ slot (`sq_idx` = the flow's **physical** slot)".

The two diverge as soon as any earlier store has `req_num > 1` — i.e. on every
barrier placeholder (ADR 0041) and every vector store. They are not
interchangeable.

**Why it blocks.** The index space is load-bearing in three places that must
agree and currently cannot:

1. **StoreSetCL.** `alloc_store(tid, pc, sq_idx, rob_idx)` is called by the
   dispatch router (parent W1), which holds the **virtual** index; `updateLFST
   (sq_idx, …)` is called by StoreUnit STA s1, which holds the **physical**
   index. StoreSetCL §3.3 #1 does a `storeList` **CAM lookup by `sq_idx`** — the
   two calls will not match, so `addr_ready` is never set, `mdp_wakeup` names a
   slot no waiter recognises, and invariant §2 #1 (LFST liveness) plus the
   `clear_lfst` walk (§3.4) operate on keys that never coincide. This silently
   disables the mechanism V2-F2/F3/F4 exist to repair.
2. **Frontier comparisons.** LoadUnit §3.3 and LRQ §3.2 compare `ss_dep.sq_idx`
   and `block_ref` against `st_addr_ready_ptr`, which PSQ §3.8 derives from
   physical slots; `sq_snap` is physical by VSQ §7. A virtual `ss_dep.sq_idx`
   compared to a physical frontier is a category error.
3. **Nobody owns the mapping.** VSQ knows `virtual → phys_start` (§3.1 #2) but
   exposes no translation port; the parent's W-rows do not include one; PSQ is
   addressed physically. So even after picking a convention, the mapping step is
   unassigned.

**Fix.** In Block §3 notation, state one rule and two names:
`sq_virt_idx` = VSQ virtual position = the external frozen `sq_idx` returned by
`insert_store` and passed to `execute_store_addr`; `sq_phys_idx` = PSQ slot.
Give the owner of the translation a port (VSQ `phys_of(virt)` combinational read,
or have the parent router hand both to StoreUnit at issue). Then sweep
StoreSetCL/LoadUnit/LRQ/RAW/PSQ so every key and every frontier comparison names
the space it is in. The template's §2 guidance is directly on point: "name every
structurally shared or aliasing-prone state".

### F-3 — LRQ `C_MA` wake condition inverts a conjunction: MDP waiting is disabled

**Where.** LRQ §3.2, `C_MA` row. Contradicted by StoreSetCL §3.5.

**What.** LRQ §3.2 gives the wake as

```
is_after(st_addr_ready_ptr, block_ref) ∨ (¬strict ∨ st_addr_ready_vec[block_ref]) ∨ mdp_wakeup-hit ∨ sq_empty
```

XS §7.4 gives (verified):

```
stAddrReadySqPtr.isAfter(blockSqIdx) ∨ (¬strict ∧ stAddrReadyVec(blockSqIdx) ∧ blockSqIdx < physicalUpperSqIdx) ∨ sqEmpty
```

`∨` instead of `∧`. For any **non-strict** entry `¬strict` is true, so the
parenthesised disjunct is unconditionally true, so `blocking` never holds, so a
`C_MA` waiter is selectable the cycle after it enqueues. The predicted-dependency
wait — the entire point of MDP, and the mechanism V2-F4's strict mode extends —
does nothing.

StoreSetCL §3.5 states the correct rule ("a **strict** entry … waits the whole
older-store frontier; … drops the `st_addr_ready_vec` disjunct"), so the two
specs contradict each other and only one can be implemented.

**Why it matters beyond the bug.** This is the same failure mode the plan-set
calls **G1 (HEADLINE)** — "the predictor is right but useless" — reintroduced at
spec level by a single operator. It would also invalidate the acceptance gate
(Block §7: lrsc violations 1007/963 → near 0), and it would do so *silently*: the
tests in LRQ §6 `test_cause_wake_matrix.py` as written ("produce the wake →
selectable") would pass, because a non-blocking entry is trivially selectable.

**Fix.** `(¬strict ∧ st_addr_ready_vec[block_ref])`. Also disposition XS's third
conjunct `blockSqIdx < physicalUpperSqIdx` — PSQ §5 drops the
`physicalQueueUpper` register, so say so explicitly rather than silently losing a
bound check. And add a red test that a non-strict `C_MA` entry is **not**
selectable before its store's address lands (LRQ §6 currently has no such
negative assertion).

### F-4 — The vector execute ports exist in five specs and in no contract section

**Where.** Block §3.1/§3.5 (absent) vs Block §6.4, parent §1.2 W2, VectorLSQ
§1.0/§1.1, MergeBuffer §0/§1.1, TestbenchInjection §3.

**What.** `execute_vec_load` appears in five files; `execute_vec_store` in three;
`execute_vec_store_addr` in two — and **none appears in Block §3**, which is
declared the authority for the external surface ("§3 External interface contract
… the v1 house pattern: the block spec owns the interface chapter"). Block §6.4
uses `execute_vec_load` in a normative flow while §3.5 defines only (a) the
dispatch payload, (b) `vldout`, (c) VStd — so the port a flow walk depends on is
undefined.

Names and signatures also disagree:

| Source | Port | Signature |
|---|---|---|
| VectorLSQ §1.1 | `execute_vec_load` | `(tid, rob_idx, old_vd)` |
| TestbenchInjection §3 | `execute_vec_load` | `(lsq_idx_start, base_vaddr, index_data, tid, …)` |
| VectorLSQ §1.1 | `execute_vec_store` | `(tid, rob_idx)` |
| parent W2 / TB §3 | `execute_vec_store_addr` | unspecified |

`accept_vec_uop` (VectorLSQ §1.1, MergeBuffer §1.1) is likewise missing from the
parent's W1–W17 wiring table, although the parent claims to own every external
port and to be the sole router.

**Why it blocks.** These are the E4 ports Batch VEC-D and the TB stub are written
against. Plan-set §1.4 requires each extension to "need an ADR" and to have an
exact shape; spec-set §4 rule 2 makes Block §3.5(a) a hard predecessor of
VectorLSQ. Two different signatures for one port means the stub and the DUT
cannot both be right.

**Fix.** Add **§3.5(d) vector issue ports** to Block §3 with one name each, exact
signatures, and per-cycle bounds (`VLoadPorts` / `VStoreAddrPorts`); reconcile
with F-13 (the index operands have to arrive here, not at dispatch); add the
W-rows for `accept_vec_uop` and both execute ports to parent §1.2; align TB §3.

### F-5 — E4c vector store data: per-flow or per-uop?

**Where.** Block §3.1 (`execute_store_data` bound row) + §3.5(c) + spec-set card 12
+ TestbenchInjection §3 (**per flow**) vs StoreUnit §1.1 + §3.5 (**per uop**).

**What.** Block §3.5(c) is explicit: "Vector store data is delivered through the
frozen `execute_store_data` port — **once per flow, ≤ 64 bit per flow**", and
§3.1's bound column reads "`VStoreDataPorts`/cycle (**vector flows**, E4c)".
TestbenchInjection §3 agrees ("store data is delivered per flow via
`execute_store_data` from the VStd stub producer"). Spec-set card 12 §3 agrees
("delivers a uop's flows through the same STD interface, ≤ 64 bit per flow, once
per flow").

StoreUnit §1.1 defines the vector variant as `(tid, uop_id, vs_value, flow_map)`
— **one call per uop carrying the whole VLEN source register** — and §3.5 makes
the per-flow `≤64 bit` writes the *internal* PSQ `write_data` calls of the folded
VStd loop.

**Why it blocks.** The two are different external contracts with different
producers. Per-flow means ReadOperand/VStd outside the LSQ slices the register;
per-uop means the LSQ owns the register read and the slicing (which is what Q3
"VStdExeUnit folded into StoreUnit" implies, and what V12's "dedicated VStd
execution unit" was meant to be). Batch VEC-D cannot be stubbed until this is
picked.

**Note on authority.** Spec-set §0's order is *plan-set > spec-set > Block
§2/§3/§5 > sub-block*, which favours per-flow. But StoreUnit's per-uop form is
the one consistent with Q3 and with `vs_value` being a register read at issue
time — so this is a genuine design fork, not a typo, and it should be resolved in
plan-set §7 rather than by overriding StoreUnit.

**Fix.** Escalate; then make Block §3.1's bound row, Block §3.5(c), StoreUnit
§1.1/§3.5 and TB §3 say the same thing. Whichever wins, state where the ≤64-bit
per-flow bound is enforced (external port or internal `write_data`) — PSQ §3.2
asserts it on `write_data`, which only covers the StoreUnit reading.

### F-6 — Segment mode breaks `MaxFlowNum`, and its merge path is owned by nobody

**Where.** VectorLSQ §2 flow-count table + §3.4; Block §2.1 `MaxFlowNum`, §2.6
constraints, §3.5(a) #1; VLQ §0/§3.1 #4; MergeBuffer §1.1 `alloc_slot`, §2, §5.

**What — the capacity bug.** VectorLSQ §2 sets `SEGMENT(nf)` flow count to
`(nf+1) × (VLEN/EEW)`. Block §2.1 sets `MaxFlowNum = VLEN/8`. At VLEN=128:

| EEW | nf=1 | nf=3 | nf=7 |
|---|---|---|---|
| 8 | **32** | **64** | **128** |
| 64 | 4 | 8 | 16 |

`MaxFlowNum = 16`. So every segment uop with EEW < 64 and nf ≥ 1 exceeds it. That
trips three separate normative rules at once: VLQ §3.1 #4 hard-asserts
`num_ls_elem ∈ [1, MaxFlowNum]`; Block §3.5(a) #1 asserts `numLsElem ==
flowNum(uop)`; and Block §2.6 requires `VLQSize ≥ MaxFlowNum` so "a maximal uop
must fit without wrapping" — at nf=7/EEW=8 the range is 128 entries in a
**120**-entry VLQ, so the atomic reservation (I1) is impossible, not merely
asserted against.

**The source says otherwise.** Plan-set §0.5.3 records that `UopNumDecoder`
multiplies the **uop count** by `(nf+1)` for segments. XS's own `maxFlowNum = 16`
(plan §0.5.4) is only consistent with the `(nf+1)` factor living in the uop
count, not the per-uop flow count. So VectorLSQ §2 has moved the factor one level
down. Block §3.5(a) #1's parenthetical ("segment uops enumerate `(field, elem)`
pairs") repeats the same error.

**What — the ownership gap.** VectorLSQ §3.4 delegates the byte keying: "segment
flows key `(f, e)` to the destination field offset per the register layout
(**MergeBuffer §2**)". But MergeBuffer §5 puts "segment-field assembly beyond the
VectorLSQ §3.4 keying" **out of scope**, its §2 slot state has no field-offset
member, and its §1.1 `alloc_slot` payload carries no `nf`. So V8's normative
segment mode has no specified completion path: the load can be addressed and
issued, and its bytes have nowhere defined to land.

`reg_offset` compounds this. Spec-set card 14 §2 requires it as a slot field and
plan §0.5.1 names it as the destination byte offset; XS §7.4 carries it in
`vecReplay`. It appears in **neither** MergeBuffer §2 **nor** LRQ §2's
`vec_replay` (`{elem_idx, mb_index, elem_idx_inside_vd, vec_active, mask}` — 5 of
XS's 13 fields).

**Fix.** (i) Set `SEGMENT` flowNum to `VLEN/EEW` per uop, with the field selected
by `uopIdx` (matching plan §0.5.3 and keeping `MaxFlowNum = VLEN/8` valid); fix
Block §3.5(a) #1 to match. (ii) Add `nf` and `reg_offset`/field-offset to
`alloc_slot` and to the MergeBuffer slot state, and specify segment assembly in
MergeBuffer §3.2 — or, if segment assembly is genuinely deferred, move segment
out of V8 in plan-set §7 and update Block §1/VectorLSQ §0, because today three
specs assert it is in scope. (iii) Add the XS `vecReplay` field disposition to
LRQ §5 (see F-20).

### F-7 — Seven status inputs are consumed but never produced

**Where.** LRQ §1.2, LoadUnit §1.3, StoreUnit §3.5 #4, StoreSetCL §3.5,
MergeBuffer §1.2, VectorLSQ §1.1 — vs Block §3.1, parent §1.2, PSQ §1.2.

| Input | Consumed by | Declared producer | Actually specified? |
|---|---|---|---|
| `rob_head` | LoadUnit §1.3 (`C_SO` gate), LRQ §1.2/§3.2 (`C_SO` wake) | "Commit-side status (parent)" | **No** — absent from Block §3.1 status reads, from parent §1.2 W1–W17, and from every child. v1's equivalent information arrived via `nonSpecInstReady(rob_idx)` |
| `tlb_walk_done` (id set) | LRQ §1.2/§3.2 (`C_TM` wake) | "DTLB-side status (parent-routed)" | **No** — XS §7.4 uses a `tlb_hint.resp` pulse with a `replay_all` broadcast. The DTLBProbeCL addendum is scoped to E2 memoryType + probe-skip only (spec-set §6), so it does not cover this |
| `st_addr_ready_vec` | LoadUnit §1.3, LRQ §1.2/§3.2, StoreSetCL §3.5 | PSQ | **No** — PSQ §1.2 exports only the two *pointers* and a per-slot `slot_ctrl(phys_idx)` read. XS has the vector (verified §11.1/§7.4) |
| `st_data_ready_vec` | LRQ §1.2/§3.2, StoreUnit §3.5 #4 ("read PSQ's `st_data_ready_vec` export (PSQ §1.2)") | PSQ | **No** — same; StoreUnit cites a PSQ §1.2 row that does not exist |
| `sq_drain_ptr` | LRQ §1.2/§3.2 (`C_SMF`, `C_ST`), LoadUnit §1.3 | PSQ | **Name mismatch** — PSQ §1.2 exports `deq_ptr` inside `drain_status` |
| `sq_empty` | LRQ §3.2 (`C_FF`/`C_MA`/`C_ST` disjuncts) | PSQ | **Name mismatch** — PSQ exports `empty` inside `drain_status` |
| `mb_free_count` | MergeBuffer §1.2 → "dispatch router (W1 admission)" | MergeBuffer | **No parent side** — parent §1.2/§3.1 #3 never mentions it, though I1 all-or-nothing admission depends on it |

**Why it blocks.** `C_SO`, `C_TM`, `C_MA`, `C_FF`, `C_ST` and `C_SMF` — six of
the eight causes — have wake conditions expressed in terms of inputs no block
produces. LRQ §6's `test_cause_wake_matrix.py` ("one case per cause: … produce
the wake") cannot be written. `C_SO` is also load-bearing for ADR 0020 / GAP-4B
strictly-ordered semantics (LoadUnit §0), so this is not only a vector-path issue.

**Fix.** (i) Add `st_addr_ready_vec` / `st_data_ready_vec` rows to PSQ §1.2 with
widths and the same registered-edge timing as the pointers (RAW §4's matched-delay
argument depends on that registration, so the vectors must not be combinational
either). (ii) Rename or alias `sq_drain_ptr`→`deq_ptr`, `sq_empty`→`empty`, or add
both to `drain_status` under the consumed names. (iii) Add `rob_head` and the
TLB-hint response to Block §3.1 as inbound ports with parent W-rows — or redefine
`C_SO`'s wake in terms of `nonSpecInstReady`, which already exists, and say so.
(iv) Add `mb_free_count` to parent §3.1 #3's admission conjunction.

---

## 4. MEDIUM findings

### F-8 — I4 is falsified by the SC-release drain, and the anchor spec was not amended
Block §0 I4: "**no store leaves the LSQ before commit**". PSQ §3.5: an SC drains
on `sc_released ∧ sc_state ≠ pending`, explicitly "**release ≠ commit** … before
its ROB retirement ever reaches `set_can_wb_range`". The ruling is recorded in
plan-set R10, so it is not a silent contradiction of the *plan* — but the Block
spec is the stated authority for I4 (spec-set §0), and it still says the
unqualified version. VSQ §0 and §6 (`test_post_commit_only.py`) inherit the
unqualified form. **Fix:** restate I4 as "no store leaves the LSQ before it is
non-speculative at the ROB head — commit for ordinary stores, `sc_released` for an
SC — and `squash ∩ canWB = ∅`", then re-check PSQ §3.7's assert still follows (it
does: a released SC is at the ROB head, so it cannot be inside a cancel window —
but that reasoning should be written down, since §3.7 currently justifies the
assert from `committed` alone).

### F-9 — Block §3.5(a) omits the `mask` field the vector path cannot work without
Spec-set §3 card 1 lists the E4a bundle as
"`numLsElem`/`vl`/`vstart`/`sew`/`lmul`/`eew`/`nf`/`uopIdx`/`lsqIdxStart/End`/
**mask**/`vma`/`vta`", and plan §0.7 V15 requires "per-flow `vecActive`/mask
carried on the LQ entry and in `vecReplay`". Block §3.5(a)'s `VecLSQUop` has
`vma, vta` but **no mask**. Downstream, VectorLSQ §3.2 #2 computes
`vec_active = mask[elem_idx]` and MergeBuffer §3.2 needs the per-element mask to
apply `vma ? all-ones : old_vd` — but neither VectorLSQ §2's uop record nor
MergeBuffer's `alloc_slot` payload carries it, and MergeBuffer §2's Participation
note hand-waves it as "known per flow from the uop mask (carried on the uop record
via VectorLSQ)". Mask handling is one of the four V15 correctness-boundary
features. **Fix:** add `mask` to `VecLSQUop`, to VectorLSQ §2's record, and to
`alloc_slot` + the MergeBuffer slot state.

### F-10 — Capacity constraints are unsatisfiable above VLEN=128, and `MergeBufferSize` is undeclared
Block §2.6 requires `VLQSize ≥ MaxFlowNum` and `PSQSize ≥ MaxFlowNum`, with
`MaxFlowNum = VLEN/8`. Consequences:

| Config | VLEN=128 (16) | VLEN=256 (32) | VLEN=512 (64) |
|---|---|---|---|
| parity `PSQSize=64` | ok | ok | **zero slack** — one maximal vector store uop fills the entire PSQ; with post-commit-only in-order drain that stalls dispatch |
| scaled `PSQSize=16` | ok | **violates** | **violates** |
| scaled `VLQSize=24` | ok | **violates** | **violates** |

Spec-set card 1 requires config tests with a "VLEN=256/512 sweep" and Block §7
requires the parity suite in **both** configs, so the scaled-down config at
VLEN≥256 is a combination the plan explicitly asks to be run and Block §2.6
forbids. Separately, `MergeBufferSize = 16`/8 (Block §2.2) has no derivation and
no plan-set basis — plan §0.7/V7 sizes the merge buffer as "1 slot per in-flight
vector uop" and gives no number; XS's 16/8 are the *split* Vlmb/Vsmb values that
V7 explicitly rejects. There is also no constraint tying `MergeBufferSize` to the
in-flight-uop window even though MergeBuffer §1.1 makes the slot part of the I1
all-or-nothing dispatch reservation. **Fix:** state that the scaled-down config
is VLEN=128-only (or scale its sizes with `MaxFlowNum`); move `MergeBufferSize`
into §2 with a derivation or an explicit "assumed" tag; add a validation
constraint for the MB-slot admission path.

### F-11 — StoreSetCL's parameters are attributed to Block §2 but do not exist there (I2 acceptance fails)
StoreSetCL §0 cites "(Block §2)" for `SSITEntries = 1024`, `LFSTEntries = 64`
(SSID width 6) and `DependentBroadcastWidth`; §5 cites `StoreSetEnable` /
`LFSTEnable` "(Block §2)". **Block §2 defines none of these** — the six names
appear only in StoreSetCL (verified by grep across all 15 files). Worse:
`StoreSetClearThreshold` is used in §2, §3.2 #5 and §6 with **no value given
anywhere**, so the threshold-clear behaviour is unimplementable as specified; and
`state_storeList[SQSize]` is sized by `SQSize`, which Block §8 explicitly retires
("v1 `LQSize/SQSize = 32` params → §2.2 structure-specific sizes").

The values themselves are source-correct (XS §11.1: SSIT 1024 direct-mapped,
LFST 64, `StoreSetEnable`/`LFSTEnable` are real XS names), so this is a
*placement* failure, not an invention — but spec-set card 1's acceptance criterion
is literal: "no `LSQv2_*_SubBlock_Spec.md` contains a bare numeric capacity;
**grep audit clean**". It is not clean. Same class, lower stakes: LQSupport's
`free width = 4`, `num_read/num_write = 3`, `numWBank = 8`, `num_w_delay`
(RAR 1 / RAW 2); RAR's `2 × LoadPorts` margin (F-37); StoreSetCL's
`strictResetPeriod = 8192`, which §5 honestly flags as ASSUMED but then says is
"recorded here per the bare-constant rule" — the rule is that it must live in
Block §2, not locally.

**Fix.** Add a Block **§2.7 Predictor and support-library parameters** table
carrying all of the above with XS/gem5 provenance, give
`StoreSetClearThreshold` a value (gem5's `MemDepUnit` clear period is the natural
source, since StoreSetCL §2 already calls it "gem5 MDU clear counter"), replace
`SQSize` with `VSQSize`/`PSQSize`, and reduce the sub-block mentions to
references.

### F-12 — The parent's wiring table omits the read mesh, the snoop route, and two children
Parent §1.2 (W1–W17) is presented as "the internal wiring table (who calls whom)"
and the parent as "sole owner of the external ports", but:
- **No W-row for E1.** RAR §1.1 names the `release` caller as "Parent, E1 route
  (Block §3.2)"; the parent's table has no `snoop_inv → RAR.release` edge, though
  §1.3 does list `snoop_resp` as an output.
- **The combinational-read mesh is absent.** VLQ.`ld_wb_ptr`→RAR/LRQ,
  RAR.`rar_full`→LoadUnit/LRQ, RAW.`raw_full`→LoadUnit/LRQ, PSQ frontiers→RAW/
  LRQ/LoadUnit, VSQ.`phys_enq_ptr`→PSQ/VectorLSQ, MergeBuffer.`mb_free_count`→
  dispatch. RAR §1.3 and LRQ §1.2 both say "via parent", so the parent should
  enumerate them — it is also where an I5 audit would look.
- **§3.2's squash fan-out covers 9 of 11 children.** Orders 1–8 name VLQ, VSQ,
  PSQ, RAR, RAW, LRQ, MergeBuffer, VectorLSQ, StoreSetCL — but not **LoadUnit**
  or **StoreUnit**, which hold four stage latches plus `hold.frag0`/`hold.park`
  (LoadUnit §2) and `sta[]/std[]/vstd[]/xhold` (StoreUnit §2). W13 says "→ every
  child". Both pipelines describe a "kill filter" reading "the committed redirect
  register" (LoadUnit §1.1/§3.4 row 1, StoreUnit §1.1/§3.9) — a register the
  parent never says it publishes.

**Fix.** Add the snoop W-row; add a §1.4 combinational-read table; add
LoadUnit/StoreUnit rows to §3.2 (or state that pipelines self-flush via the
redirect register) and name that register plus its publisher and timing.

### F-13 — Vector indexed-mode address operands have no delivery path
VectorLSQ §3.4 `INDEXED`: "`base + index_operand[e]` … the index vector value
arrives with the uop's address operands". But the operands are only on
`accept_vec_uop` at **dispatch** (`base_addr_operands`), while
`execute_vec_load(tid, rob_idx, old_vd)` and `execute_vec_store(tid, rob_idx)`
carry none. Reading an index vector register at dispatch is not viable — operands
are read at issue. TestbenchInjection §3's stub signature *does* include
`index_data` at execute time, i.e. the harness spec has the answer the DUT spec
lacks. Indexed mode is normative under V8. **Fix:** put the address/index operands
on the execute-side vector ports (combine with F-4) and state that dispatch
carries only what the range reservation needs.

### F-14 — Two soundness arguments over-claim
**(a) RAW §3.1 #3** justifies optimistic `datavalid` + revoke by asserting
"XS registers at s3 and can [snapshot the outcome]". XS §7.3 registers at **s2**
with `datavalid := query.dataValid` (verified) — XS *does* know the outcome at s2,
because its data resolution sits earlier in its pipeline than v2's. The real
justification is v2's own s2/s3 split, and it should be stated that way; as
written the normative note mis-describes the reference design (exactly the drift
class the spec-set was created to stop).
**(b) RAW §3.1 #3** also claims "`willRevoke` same-cycle mask plus free-on-revoke
**guarantee** such an entry never reaches a matching P0". `willRevoke` is
same-cycle only (XS: "Wire（瞬态，不寄存）"), and P1's
`match[i] = need_check[i] ∧ …` does not re-check `allocated`, so a revoke landing
during P1–P3 can still fire a nuke. The outcome is benign — a conservative squash
of a load that was replaying anyway, with I13's SRE epochs cancelling a stale
anchor — but the guarantee as stated is false. **Fix:** correct the XS citation;
replace the guarantee with the benign-residual statement, or re-check `allocated`
at P3.

### F-15 — LRQ's "no spurious wake by construction" contradicts its own wake set
LRQ §5: "No wakeup-cancel scoreboard … v2 wakes poll **committed** frontiers — a
canceled store never advanced one, so a false wake **cannot happen by
construction**." But LRQ §3.2's `C_MA`/`C_FF` wakes include per-slot **vector**
disjuncts and an **event** disjunct (`mdp_wakeup`), which are not frontier polls;
LRQ §1.2 itself declares "every wake may be spurious". XS keeps
`storeIssueScoreBoard` + `og0/og1/s0/s1Cancel` precisely for those vector/event
wakes (verified §7.4). §1.2 and §5 cannot both be true. **Fix:** keep §1.2's
benign-spurious rule as the single normative statement, delete "cannot happen by
construction", and either drop the vec/event disjuncts (making §5's claim true) or
state that XS's cancel scoreboard is unnecessary *because* a spurious wake costs
one round-trip.

### F-16 — `retire_pos`'s index space is never defined
VLQ §3.5 hard-asserts `retire_pos < deq_ptr_after_this_pass`, where `deq_ptr` is
a **monotone extended VLQ allocation counter** (VLQ §1). VSQ §3.2 walks "virtual
positions from `state_deq_ptr` up to and including `retire_pos`" and then indexes
`entries[retire_pos]`. The frozen port is
`commit_loads/commit_stores(tid, youngest_seqnum, retire_pos)` (ADR 0010), and no
spec says whether `retire_pos` is a queue position, a ROB position, or a count —
if it is ROB-relative or wrapped, both uses are category errors, and VLQ's is a
*hard raise* in a normal path. **Fix:** state in Block §3.1 (and repeat in
VLQ §3.5 / VSQ §3.2) that `retire_pos` is in the receiving queue's extended,
never-wrapped position space — or give the conversion.

### F-17 — Address-generation ownership is stated three ways
LoadUnit §3.1 #1: "compute `vaddr` from the uop's address operands (**the AGU
role, v1 parity**)". StoreUnit §3.1 #1: "Compute `vaddr` from the address operands
(**the LSQ does not compute the EA — the AddressCalcFU does, v1 rule**)" —
self-contradictory within one sentence. v1 §1.2 (verified) is unambiguous: the EA
is `AddressCalcFU.compute()`'s `Result.eff_addr` delivered as `vaddr`; Block §2.3
labels `NumFUs_Mem` "AGU count (scalar)", i.e. outside the LSQ. VectorLSQ §3.4
*does* compute addresses, correctly (plan §0.5.6: XS has no AGU module; element
addresses are formed in the pipelines). Both LoadUnit §1.1 and StoreUnit §1.1
also rename the frozen arg to `vaddr_operands`. **Fix:** state that scalar
accesses arrive with a computed `vaddr` and only vector flows get address
arithmetic (in VectorLSQ); restore the frozen arg name.

### F-18 — Two v1 execute-time fast paths are silently dropped
v1 `execute_load` carries `squashed` (lazy-squash bypass, v1 §3.11: combinational
short-circuit to `execute_resp(squashed=True)` + `fu_or_lsq_done_idx`) and
`predicated` (GAP-R3-1 predicated-false fast path). Block §3.1 keeps both args as
frozen. LoadUnit §1.1's payload omits both, §3.4's decision table has no row for
either (row 1 uses the redirect-register kill filter instead), and §7's v1 delta
does not mention them. StoreUnit *does* keep `squashed=True` dropping (§3.3 #1,
§3.9), so the set is internally inconsistent about it. Per template checklist
item 12 and spec-set I7, nothing may be "new" without saying what it retires.
**Fix:** either add the two rows to LoadUnit §3.4 preserving the v1 combinational
bypass, or record the retirement in §7 and drop the args from Block §3.1.

### F-19 — VectorLSQ's uop-record table is unbounded and the `flow_map` lifetime is contradictory
VectorLSQ §2 declares `uops[rob_idx]` with "one per in-flight vector uop" and no
capacity parameter, no Block §2 reference, and no admission rule — unbounded
state, which template checklist item 13 rules out ("no unbounded loops … banking
feasible for the largest parameterization"). Separately, §3.3 #4 says the record
"may be freed at loop end" once all STA bundles are emitted, while §3.1 #3 and §5
say the `flow_map` "travels with the uop to the VStd trigger (E4c)" — and STD is
order-independent vs STA (ADR 0027, StoreUnit §3.7), so the data half can arrive
after the record is freed. StoreUnit §3.5 #1 expects `flow_map` on the
`execute_store_data` call; no spec says who puts it there. **Fix:** bound the
table with a Block §2 parameter; keep the record until both halves are delivered,
or state that `flow_map` is re-derivable as `phys_start + k` (StoreUnit §3.5
already hints at this) and delete the "travels with the uop" wording.

### F-20 — LRQ drops 8 of XS's 13 `vecReplay` fields without dispositioning them
LRQ §2's `vec_replay` = `{elem_idx, mb_index, elem_idx_inside_vd, vec_active,
mask}`. XS §7.4 (verified) carries `isvec / isLastElem / is128bit /
uop_unit_stride_fof / usSecondInv / elemIdx / alignedType / mbIndex /
elemIdxInsideVd / reg_offset / vecActive / is_first_ele / mask`. Dropping
`isLastElem` is correct and mandated (spec-set card 13: XS leaves it `DontCare`).
But `reg_offset` is required by spec-set card 14 and plan §0.5.1 (see F-6), and
`is128bit`/`alignedType` are what distinguishes the whole-chunk case that
LoadUnit §3.7 splices. Template checklist item 14 asks a v2 spec to disposition
every inherited interface. **Fix:** add a one-line table in LRQ §5 listing all 13
XS fields → kept / renamed / dropped-with-reason.

### F-21 — The v2 replay-cause priority reorders a deadlock-sensitive XS encoding without recording it
XS §9.1 (verified): "**编码即优先级：编码越小优先级越高（源码明确警告不可随意调整，
否则可能死锁）**". Restricted to v2's causes, XS order is
`C_SMF(1) > C_MA(2) > C_TM(3) > C_FF(4) > C_RAR(9) > C_RAW(10)`. LoadUnit §3.4
gives `C_TM > C_SO > C_ST > C_MA > C_RAW > C_RAR > C_FF > C_SMF` — `C_SMF` from
highest to lowest, `C_FF` moved below `C_RAR`/`C_RAW`, `C_TM`/`C_MA` swapped.
LRQ §0's 3-bit encoding is a third ordering again. The reorder is probably safe
(LRQ §3.6's liveness argument is per-cause and order-independent, and XS's
warning concerns its port-contention causes `C_UNCACHE`/`C_DM`/`C_BC`, which v2
drops) — but no spec says so, and Block §1 documents only the *cause-set*
reduction. Since `C_SMF`'s wake (store **drained**) is the slowest of all, v2's
order also maximises round-trips when `C_SMF` co-occurs with a space cause.
**Fix:** one deviation note in LRQ §0 or LoadUnit §3.4: the reorder is deliberate,
XS's warning does not apply because the contention causes are gone, §3.6's
argument is order-independent — and note the extra-round-trip cost.

### F-22 — Unbounded single-pass walks are declared as CL simplifications but never costed for hardware
Six structures rely on an unbounded walk in one `@update_once`: VLQ §3.3
(contiguous-completed-prefix free over 120 entries), PSQ §3.8 (two ready-frontier
walks over 64 slots), VSQ §3.2 (retire window), StoreSetCL §3.4 (`storeList`
walk), RAW §3.3 P1 (oldest-wins scan over 56), RAR §3.2 (release CAM scan over
96). Each correctly names the XS bound it drops (`CommitWidth=8`, XS's ≤4-step
frontier advance, `RollbackGroupSize=8`), which is good discipline — but none
states the hardware consequence, and template checklist item 13 requires
"no unbounded loops … banking feasible for the largest parameterization". As
written, an RTL reader cannot tell whether the CL model or XS's bound is the
timing contract. **Fix:** one shared note (Block §9, referenced from each §5)
giving the HW replacement bound per walk and stating explicitly that the CL
model's single-pass form is a simulation simplification, not a timing claim.

### F-23 — The forwarding byte-mask coordinate space is undefined, and the slot widths do not agree
PSQ §1: a slot holds "`ElemDataW`-based store data (≤ 64 bit per flow) plus
`ByteMaskW = VLENB` mask" — a **128-bit mask over a 64-bit data field**. PSQ §3.3
then computes `overlap = (Q.mask ∧ slot.mask) ≠ 0` and assembles "by byte rotation
against Q's offset". No spec says whether masks are absolute line offsets,
access-relative, or chunk-relative — without that, the overlap test and the
rotation are not implementable. LoadUnit §1.2's
`flow_data(mb_index, rob_idx, elem_idx_inside_vd, mask, data)` and MergeBuffer
§2's `data_bytes[VLENB]` keyed by `elem_idx_inside_vd` use a third space. PSQ §2's
`size` row also contains an ellipsis ("…store flows are ≤ `ElemDataW/8` = 8 B")
inside a normative table. **Fix:** define one coordinate space — recommend byte
offset within the 64 B line, since the PA is known at both the load's s2 and STA
s1 — in Block §2 or PSQ §1, and have LoadUnit/MergeBuffer reference it. Remove
the ellipsis.

---

## 5. LOW findings (editorial, traceability, hygiene)

| ID | Where | Finding |
|---|---|---|
| **F-24** | Block §4 vs spec-set §1 | Sub-block numbering diverges for three rows: Block §4 gives VSQ=9, PSQ=10, LoadUnit=11; the spec-set master inventory gives LoadUnit=9, VSQ=10, PSQ=11 (and its §3 cards are ordered to match). Cosmetic since cross-refs are by file+section, but it breaks "#" traceability between the two documents. |
| **F-25** | Block §3.1 | `snoop_inv` and `translate_result` are missing from the "frozen v1 ports" table, though §3.2 and §3.3 are *about* them and `snoop_resp` (the outbound half) is listed. Template §1 guidance requires a completeness sweep: "every wire/method that exists on the block boundary appears exactly once in §1". |
| **F-26** | Block §3.5(a) #2 | `lsqIdxEnd − lsqIdxStart == numLsElem` cannot hold for **stores**: VSQ §0/§3.1 allocate **one** virtual entry with `req_num = numLsElem` physical slots. The assertion's index space is unstated. Fix: state the space per load/store; for stores assert `phys_end − phys_start == numLsElem` and `virtual_end − virtual_start == 1`. |
| **F-27** | LoadUnit §0 | Claims its s2 stage-map "supersedes the looser 's1 … + forward query' wording of spec-set card 9 **and Block §6's scalar-load walk**". Block §6.1 step 4 already says "s2: the query bundle issues" — only card 9 is loose. XS §9.1 confirms s2. Drop the Block §6 half and the "editorial alignment is a cutover-gate item". |
| **F-28** | LoadUnit §3.6 #2 vs §2 | "if the head parks, the tail continues and holds at **its own s3 stage register** behind it (…no second hold slot)". §2 provides one `s3_l` per instance plus `hold.frag0`/`hold.park`. The mechanism works *via* `hold.park`; the wording implies a second stage register that does not exist. |
| **F-29** | StoreUnit §1.1 | No row for the vector store-address flow bundle that VectorLSQ §1.2 emits and StoreUnit §1.0 arbitration row 2 accepts. Template requires every boundary wire in §1. |
| **F-30** | StoreUnit §1.2 | "STA response → issue router (`accept`/`nack(tlb_miss)`/`fault`)" is in neither Block §3.1 nor Block §3.6's free-internal list; v1's equivalent is `fu_nack`. Also the "ready events → StoreSetCL/parent" row duplicates the PSQ-frontier mechanism that §3.3 #2 and §3.5 #4 say is the only one ("this block produces no separate vector"). |
| **F-31** | MergeBuffer §0, §1.2, §5 | Three dangling "**#22**" references ("recorded at #22", "#22 editorial", "#22's editorial pass"). Nothing in the doc set defines #22 — leftover task-tracker state, and it breaks the self-containedness rule (template requirement (a)). |
| **F-32** | StoreSetCL §1.1/§3.3 #4 | `updateLFST` normatively "**Does not write the LFST table**" (the write moved to `alloc_store`). XS's port of the same name *does* update the LFST (verified §11.1). A port named `updateLFST` that must not update the LFST is a maintenance trap precisely where the spec is trying to fix one. Recommend renaming (e.g. `mark_store_addr_ready`) and recording the XS name in §7. |
| **F-33** | StoreSetCL §2 | LFST modelled as `{valid, sq_idx, rob_idx}` per entry; XS §11.1 documents "64 组 × **2 位**". The wider entry is functionally necessary (it must name the producer for `ss_dep.sq_idx` and support invariant §2 #1) but the deviation and its area cost are not recorded in §5. |
| **F-34** | StoreSetCL §3.2 #2, §5 | SSID allocation policy is "implementation-defined (lowest-free/round-robin); the only contract is linkage". Behaviourally defensible, but it breaks det=1 reproducibility (I6): different policies give different SSID collisions, hence different predictions and cycle counts. Fix one policy as normative. |
| **F-35** | StoreSetCL §2/§3.1 | `clearCounter`/`strictCounter` increments are specified only in the §2 table and in a parenthetical inside §3.2 #5 ("`+= 1` per `alloc_store` — **not here**"); §3.1, which describes `alloc_store`, never mentions them. Move the increments into §3.1's step list. |
| **F-36** | PSQ §2 | `allocated` is described as "VSQ `enq_alloc` marks via the borrowed enq pointer", but VSQ §1.2 exposes no allocation output to PSQ — only `set_can_wb_range` and `redirect_ptr`. It is derivable (`allocated[i] ⇔ i ∈ [deq_ptr, phys_enq_ptr)`); say that instead of implying a write port. PSQ §1.2/§2 likewise never list the `retired_ptr` read that §3.4's "re-examined every cycle" depends on (VSQ §1.3 names PSQ as its consumer). |
| **F-37** | RAR §1.3/§3.5, LQSupport §1.1/§1.2/§5 | Local constants not referenced to Block §2: RAR's `2 ×` margin; LQSupport's `free width = 4`, `num_read/num_write = 3`, `numWBank = 8`, `num_w_delay` 1/2. All are XS-verified (S3) — they belong in Block §2.7 (F-11). |
| **F-38** | PSQ §3.7 | Thinking-out-loud left in normative text: "…this is acceptable because the canceled store never became visible-ordered… **no** — a canceled store's PA request must never have been issued: …". The final assert is correct; delete the abandoned reasoning. |
| **F-39** | RAR §3.1 #2 | The NC-exemption justification is self-contradictory: "harmless: … and **no future older-load query will match it**… a hash collision can still match it — accepted, §5". An *exact-key* older load to the same NC address matches too, not just collisions. The behaviour is XS-faithful (XS §7.2: NC loads "永不违例，直接置 `released`") and conservatively safe; only the stated reason is wrong. Replace with: "preset `released` makes an NC entry matchable by an older same-key query, yielding a conservative benign `flushAfter` — intended, since coherence tracking is unavailable for NC". |
| **F-40** | RAR §3.4 vs §5 | §3.4 calls XS's `ldld_vio_check_enable` "a config flag"; XS §7.4 gates it through a **CSR** ("经 CSR `ldld_vio_check_enable` 门控"), and §5 correctly records v2's choice as "a construction-time config flag … **not a CSR**". Align §3.4's description of XS. |
| **F-41** | Parent §3.4 | `bc_free_sq_entries[tid] = min(VSQ virtual-free, PSQ physical-free)` takes a minimum across two different units. A vector store needs 1 virtual **and** `req_num` physical, so the min is not a usable admission bound for the consumer (Dispatch). State the unit and the intended use, or export both counts. |
| **F-42** | Parent §2/§4.2 | `state_recovery[tid] ∈ {None, LQ_R, SQ_R, LQ_SQ_R}` but §4.2 only ever describes the serial `LQ_R → SQ_R` sequence; `LQ_SQ_R` is never entered or explained. There is no transition table, no same-cycle priority and no reset/first-cycle statement — template Appendix A item 6 permits omitting §6 only when the sub-block owns no FSM, and checklist item 8 requires the table. Related: VSQ §3.3 step 4 "waits for its ack to leave recovery" but no ack signal exists in VSQ §1.2 or PSQ §1.1. |
| **F-43** | spec-set §0/§8 vs plan-set R10 | The spec-set file is still marked "**Status:** PLANNED (S3) … **Authoring not started (Q9 = HOLD)**" and its §8 revision history ends at S3, while plan-set R10 says "All 15 LSQv2 specs authored (**spec-set S4**)". Block §3.7 and §3 both cite "spec-set S3" in the authority chain. Bump the spec-set to S4 with an R10-equivalent row, and update the two authority-order citations. |
| **F-44** | Block §6.1 step 1 | "allocates a VLQ entry (**VectorLoadQueue** §1)" — the block is *Virtual*LoadQueue everywhere else (Block §4 row 5, the filename, VLQ §0). Typo, but in the one flow a newcomer reads first. |
| **F-45** | VectorLSQ §1.1 | `accept_vec_uop` bound "≤ `VLoadPorts`**+1** / cycle" — the `+1` is unexplained, and a load-port parameter should not bound a store uop. Use `LoadInsertPorts`/`StoreInsertPorts` or a named vector dispatch width. |
| **F-46** | VectorLSQ §3.5 #2 | Paces the VStd store-data delivery loop with `FlowIssueRate`, which Block §2.3 defines as "flows issued into the **load** pipeline per cycle". The store-side knob is `VStoreDataPorts`. Two independent rates are being conflated. |
| **F-47** | VectorLSQ §1.3 vs §3.1 #3 | §1.3 says the `flow_map` is built from a `phys_enq_ptr` read; §3.1 #3 builds it from the `phys_start` returned by VSQ `enq_alloc`. Same intent, two mechanisms — pick one (the reservation echo is the correct one; the pointer read races a same-cycle allocation). |
| **F-48** | LQSupport §1.1 | `can_allocate(offset) = headPtr + prior_confirmed_this_cycle + offset < tailPtr` is a plain integer comparison, while §3.5 says "wrap uses modular arithmetic on non-power-of-two sizes". A bare `<` is wrong across a wrap. VLQ §1 does this properly ("internal pointers are **monotone extended counters** (never wrapped)"); LQSupport should say the same, since RAR/RAW/LRQ all inherit it. |
| **F-49** | LQSupport §3.3 kind 1 vs spec-set card 4 | Card 4 calls it "`violationMmask` w/ **optional cache-line check**", which reads as an extra (stronger) check; the spec implements XS's actual semantics (the low 2 bits are **wildcarded** for whole-line CBO writes — weaker/broader). The spec is right (verified §7.3); note the reading so a reviewer of the card is not misled. |
| **F-50** | TestbenchInjection §4.1/§4.3 | The memoryType oracle is self-fulfilling: §4.3 has the TB responder compute `memory_type = classify(paddr, pbmt)` importing "the same function" from the model package, and §4.1 then asserts the recorded value "equals the classification expected". Using the DUT's own function as the oracle cannot catch a `classify()` bug. Block §7 asks for a "truth table per PMA region × PBMT" — require hand-written expected values for that table and reserve the imported function for the responder's production path. |
| **F-51** | TestbenchInjection §0 vs spec-set §2 | The spec-set's mandatory I11 sentence is required in **§5**; TB carries it in §0 and its §5 is "Determinism and Scheduling Discipline". Content present, placement not per the rule. |
| **F-52** | I11 coverage | The spec-set's no-Uncache sentence appears in only 6 of 15 files (Block, LSQParentCL, LRQ, LoadUnit, PSQ, TestbenchInjection). Missing from **RAR** (whose NC/device exemption *is* its memoryType slice), **StoreUnit** (records memoryType at STA, drains NC/device), **VectorLSQ** (issues the accesses) and arguably RAW. |
| **F-53** | Six sub-block specs | Queue capacities are restated numerically in §0 of RAR (96/24), RAW (56/12), LRQ (120/24), VLQ (120/24), VSQ (128/32), PSQ (64/16) — each *alongside* a Block §2.2/§2.4 citation, so this is not an I2 violation, but it creates six copies of every number free to drift. Prefer value-free references. |
| **F-54** | Block §2.5 | `PMA_REGIONS` is "an ordered list … last match wins" with no bound on the number of regions and no `NumPMARegions` parameter. For a TB-injected table this is acceptable, but hardware needs a bounded, fixed-priority table; note the bound and that "last match wins" implies a reverse-priority encoder. |
| **F-55** | Hygiene (spec-set §0, Block §7) | "CRLF = 0 on every new file" is unmet: all 15 files are 100 % CRLF. So is every other file in `block_spec_cl/`, including the template and the v1 specs — the rule appears to have been written for `pymtl3/**`. Either scope it there or normalise the docs; as written, the acceptance line in Block §7 is false on the day it was authored. |
| **F-56** | Deliverables (spec-set §0, I8, Q7) | None of the referenced artifacts exist yet: no `pymtl3/o3/lsq_v2/` package, no `pymtl3/o3-block-tests/LSQv2_*/` directories (only v1 `LSQParent`), and no `docs/block_testplan/LSQv2_*_Test_Plan.md`. By I8's own wording ("a spec without red tests is not authored, only drafted") the set is **drafted**. This is consistent with plan-set R10's "Next: Batch-1 block tests", so it is a status fact rather than a defect — but it means spec-set §0's "det=1 for every test referenced by a spec" is currently unverifiable, and Q7 (per-block vs consolidated test plans) is still OPEN while 15 specs already name per-block directories. |

---

## 6. Plan-conformance matrix

Spec-set §3 cards → what was delivered.

| # | Card | Delivered | Card-specific obligations | Verdict |
|---|---|---|---|---|
| 1 | Block §2/§3/§5 (W0) + §1/§4/§6–§8 (W5) | ✅ all 9 sections | §2 no-local-constant rule **fails** (F-11); §3 missing `snoop_inv`/`translate_result`/vector ports (F-25, F-4); §3.5(a) missing `mask` (F-9); §5 encoding+predicates **source-exact** ✅ | ⚠️ partial |
| 2 | TestbenchInjection §1–§5 | ✅ all five, +§6/§7/§8 | RAR injector + negative case ✅; PMA + PBMT override ✅; uop stub ✅ but signature disagrees with VectorLSQ (F-4) and `index_data` only appears here (F-13); responder obligations ✅ but self-fulfilling oracle (F-50) | ⚠️ partial |
| 3 | LSQParentCL §1–§2 (W1) + §3–§5 (W5) | ✅ both passes | §1 "mirrors Block §3" — but Block §3 is incomplete, so the mirror inherits the holes (F-4, F-7); §2 wiring table missing the read mesh + snoop route (F-12); §5 staggering present but FSM incomplete (F-42); §7 wholesale replacement ✅ | ⚠️ partial |
| 4 | LQSupport §1–§5 | ✅ | FreeList (alloc/free width, prealloc on/off, `empty`) ✅; both hashes **source-exact** ✅; `LqMaskModule` `(q & e).orR` ✅; three match kinds ✅; "bit-identical match semantics" requirement honoured ✅; local constants (F-37); `can_allocate` wrap (F-48) | ✅ good |
| 5 | VLQ §1–§4/§7 | ✅ | Range reservation + wrap ✅; same-cycle enqueue-cancel ✅; completion-driven (not ROB-driven) dequeue ✅ with a normative "why" ✅; whole-range cancel ✅; `ldWbPtr` export ✅; **the named-semantics trap is stated verbatim in §0** ✅; unbounded walk (F-22); `retire_pos` space (F-16) | ✅ strong |
| 6 | RAR §1–§5 | ✅ | NC/device exempt with `released` preset ✅; E1 release/probe port ✅; younger-than filter vs `ldWbPtr` ✅; `flushAfter` from the violating load's own PC with the older result **preserved** ✅; 2-cycle detect ✅; cache-line-granularity false positives kept **and** documented ✅; injector dependency stated in §6 ✅; justification wording (F-39), CSR mislabel (F-40) | ✅ strong |
| 7 | RAW §1–§5/§7 | ✅ | `needEnqueue` = older un-translated store ✅; **oldest**-wins with a same-cycle determinism rule ✅; TLB-miss suppression ✅; `willRevoke` ✅; payload `rob_idx`+`sre_id` per ADR 0042 ✅; MDP train output ✅; §7 names `violation_check` ✅; optimistic-`datavalid` justification (F-14) | ✅ strong |
| 8 | LRQ §1–§4/§7 | ✅ | Always-ready enqueue ✅ + capacity/liveness arguments ✅; `vecReplay` fields ✅; priority "data-cause-first then oldest" ✅; **no `C_UNCACHE`** ✅; XS 2048-cycle mode not modelled, with the plan §0.2.3 rationale ✅; cause set **extended** with `C_RAR`/`C_SMF` — justified in-spec but not escalated (F-21, and see §7 below); `C_MA` operator bug (F-3); orphan wakes (F-7) | ⚠️ partial |
| 9 | LoadUnit §1–§5/§7 | ✅ | s0–s3 stage contract ✅; probe-skip slice ✅; misaligned two-fragment path ✅; completion decision table ✅ (6 rows, priority-ordered, exactly-one-fate asserted); vector flow = one pass at `FlowIssueRate` ✅; §7 replaces `LQCoreCL` §3.3 ✅; s2 stage-map adjudication is **correct against XS §9.1** but mis-cites Block §6 (F-27); execute payload (F-1); dropped fast paths (F-18) | ⚠️ partial |
| 10 | VSQ §1–§5/§7 | ✅ | `reqNum` = `numLsElem`, scalar = 1 ✅; barrier placeholders ✅; retire walk driven by ROB commit ✅; **no `preCommitPtr`** ✅; `squash ∩ canWB = ∅` invariant preserved and asserted ✅; snapshot-based physical restore ✅; 4-cycle recovery ✅; `EnsbufferWidth` early-release correctly scoped out with the reason ✅; recovery ack dangling (F-42) | ✅ strong |
| 11 | PSQ §1–§5/§7 | ✅ | STA/STD write paths ✅; forwarding = single youngest full-coverage match, incomplete → fail-and-replay, **no multi-store merge** ✅ (source-exact); **V2-F1 issued successful SC forwards, `sc_failed` never** ✅; drain in-order direct to `dcache_store_pa_req`, **no Sbuffer**, memoryType carried ✅; non-spec/fence gating ✅; `storesInFlight` cap ✅; §5 scopes out Sbuffer/NC-combining/UnalignQueue/CBO-FSM ✅; I4 wording (F-8); mask space (F-23); §3.7 residue (F-38) | ✅ strong |
| 12 | StoreUnit §1–§4/§7 | ✅ | STA/STD stages ✅; address writeback drives the RAW query ✅; **memoryType recorded at STA before the RAW query** ✅ (and pinned by a test in §6); data capture + `is_sc`/SC ✅; **V12 + folded VStdExeUnit** ✅ with `stDataReadyVec`-equivalent broadcast ✅; STA-before-STD ordering ✅; §7 replaces `SQStoreCL` §3.2 ✅; E4c contradiction (F-5); `sq_phys_idx` (F-2); vector bundle port missing (F-29) | ⚠️ partial |
| 13 | VectorLSQ §1–§7 | ✅ | uop accept per Block §3.5(a) ✅; per-flow allocation in VLQ/VSQ ✅; flow issue into the pipelines ✅; `vldout` ✅; readiness broadcasts ✅; `GenRealFlowNum` ⇒ `VLEN/EEW` ✅; unit-stride aligned whole-chunk = 1 flow ✅; **all four addressing modes** present ✅; per-flow lifecycle + per-uop completion ✅; `vecReplay` interlock ✅; `HybridUnit`/`isLastElem` correctly out ✅; **segment flow count breaks `MaxFlowNum`** (F-6); ports (F-4); index operands (F-13); unbounded uop table (F-19) | ⚠️ partial |
| 14 | MergeBuffer §1–§5/§7 | ✅ | one slot per in-flight vector uop ✅; per-flow record keyed by `mbIndex`/`elemIdxInsideVd` ✅; release on whole-register writeback ✅; **per-element valid bitmap** ✅; `vecActive`/mask/`reg_offset`/`vstart`/tail — `reg_offset` **missing** (F-6), mask not delivered (F-9); Mgu-equivalent single `vldout` ✅; **V16 first-fault partial success + `vl` truncation + trap** ✅ (and `fof`/`sext`/`old_vd`/`vl_new` contracts, per R10); `Vlmb`/`Vsmb` split correctly out ✅; segment assembly disclaimed (F-6) | ⚠️ partial |
| 15 | StoreSetCL §1–§6 | ✅ | unchanged ports + strict config + LFST wakeup → LRQ `C_MA` ✅; SSIT/LFST + `strict` + `strictResetPeriod` ✅; dispatch prediction / violation training / issue-store / squash ✅; **V2-F3 `clear_lfst` gating fix** ✅ (unconditional, with the `fsm=="idle"` root cause and the >0 acceptance counter); **V2-F4 strict mode** ✅; §6 carries the 2026-08-31 zero-net-effect evidence as the acceptance target ✅; params not in Block §2 and `StoreSetClearThreshold` valueless (F-11); `updateLFST` misnomer (F-32) | ⚠️ partial |

**Cross-cutting invariants (spec-set §5):**

| Inv | Status | Note |
|---|---|---|
| I1 per-flow allocation / atomic range / whole-range cancel | ✅ | Carried in Block §0, VLQ §0/§3.1/§3.4, VSQ §0, VectorLSQ §0/§4 #1, parent §3.2. Broken only for segments by F-6. |
| I2 VLEN-derived, no bare constants | ⚠️ | Formulas correct and `maxFlowNum=16` correctly *not* copied; the grep-audit acceptance criterion fails (F-11, F-37). |
| I3 memoryType in Block §5, slices only | ✅ | Best-executed invariant in the set. No sub-block restates the encoding; each names its slice and cites §5. Slice table (Block §5.3) matches what LoadUnit/StoreUnit/PSQ/RAR actually specify. |
| I4 post-commit drain, `squash ∩ canWB = ∅` | ⚠️ | The second half is enforced and asserted in both VSQ §3.3 and PSQ §3.7 ✅; the first half is contradicted by the SC-release drain (F-8). |
| I5 ≤1 call/interface/cycle | ✅ | Every §1 states a per-port bound; multi-entry payloads used throughout (`reqs: [...] ≤ LoadPorts`). Audit incomplete only because the parent's read mesh is missing (F-12). |
| I6 det=1 | ✅ | Asserted in every §0; iteration-by-entry-index stated where scans occur. Undermined only by F-34 (implementation-defined SSID allocation). |
| I7 §7 names what it replaces | ✅ | All 15 have a §7 with concrete v1 targets; the three "entirely new" specs (LQSupport, VectorLSQ, MergeBuffer) say so explicitly and name what they enable, per the card. |
| I8 §6 names real test files | ⚠️ | Files are *named* concretely and plausibly (≈90 across the set) but none exist (F-56). By I8's own definition the set is drafted, not authored. |
| I9 vector boundary = mask + tail + `vstart` + first-fault | ⚠️ | All four are specified — but mask has no transport (F-9) and segment assembly is homeless (F-6). |
| I10 no Sbuffer | ✅ | Uniform; the drain interface carries memoryType and nothing else; the PL2 future consequence is recorded in Block §1/§3.7 and PSQ §5. |
| I11 no Uncache queue | ⚠️ | Semantics correct and consistent everywhere (probe-skip + normal pipeline + LRQ replay; no MMIO ROB-head ordering; no bus side effects). The mandated §5 sentence is present in only 6/15 files (F-52). LoadUnit §0 additionally records the rejection of an earlier "memoryType bit1 ⇒ C_SO→C_ST" sketch — good discipline. |

**Authoring-order conformance (spec-set §4).** The five hard sequencing rules were
all honoured in spirit — Block §2/§3/§5 exist and are cited by every consumer;
Block §3.5(a) precedes VectorLSQ; RAR §6 states the injector dependency;
LSQParentCL §1–§2 precede the W2 children; Block §5 precedes every probe-skip and
memoryType test obligation. The DAG waves (W0→W5) are reflected in the file
mtimes and in R10. **One authority-order breach of process:** spec-set §0 says "a
spec may **not** silently contradict the plan-set; deviations go to the plan-set
§7 first". Four authoring-time deviations were taken in-spec instead — the cause-set
extension (F-21/LRQ §0), the SC release-vs-commit drain gate (F-8/PSQ §3.5), the
optimistic-`datavalid` protocol (F-14/RAW §3.1), and park-at-s3
(LoadUnit §3.5). R10 *does* list the middle three, so they are recorded at plan
level after the fact; the cause-set extension and the priority reorder are not
listed at all. All four are individually well-argued in-spec — this is a
bookkeeping breach, not a design one, and the remedy is to back-annotate
plan-set §7.

---

## 7. Hardware-implementation feasibility

**Structures and area — feasible.** The inventory is XS-scale and unremarkable:
VLQ 120 × (few bits), RAR 96 × 16-bit hashed CAM, RAW 56 × (24-bit CAM + 128-bit
mask CAM), LRQ 120 × uop record, VSQ 128 × snapshot, PSQ 64 × (64-bit data +
control), SSIT 1024 × ~8 bits, LFST 64 × (valid + `sq_idx` + `rob_idx`), merge
buffer 16 × (128-bit data + 128-bit `old_vd` + 16-bit valid bitmap + policy).
Nothing here is exotic; the twoCAMs in RAW and the 96-entry RAR CAM are the only
structures whose port counts need real floorplanning, and LQSupport §5 correctly
identifies banking as the hardware concern it is not modelling.

**Five genuine feasibility problems**, in priority order:

1. **Unbounded combinational walks (F-22).** Six structures perform a
   full-depth scan in one cycle. In hardware these are priority-encoder chains of
   depth 120/96/64/56 — the VLQ dequeue walk and the two PSQ frontier walks are
   the ones most likely to set the clock period. XS bounds all of them
   (`CommitWidth=8`, ≤4-step advance); v2 drops the bounds as "hardware artifacts"
   without stating the replacement. Until it does, no timing closure story exists.
2. **Capacity constraints unsatisfiable above VLEN=128 (F-10, F-6).** Adopting
   XS's sizes verbatim (V13) while claiming VLEN configurability (V6) is
   internally inconsistent: XS's sizes assume `maxFlowNum = 16`. At VLEN=512 a
   single maximal vector store consumes the whole 64-slot PSQ; with post-commit-only
   in-order drain (D1-R2) that is a dispatch stall, not a slowdown. And the
   segment formula (F-6) exceeds even the parity VLQ. Either bound the supported
   VLEN, or make the queue sizes functions of `MaxFlowNum`.
3. **Undefined data-path geometry (F-23).** A 128-bit mask over a 64-bit data
   field with no stated coordinate space is not synthesizable, and forwarding is
   the single most timing-critical datapath in the block (it is on the load's
   s2→s3 path). This must be pinned before any RTL.
4. **Unbounded vector uop table (F-19).** `uops[rob_idx]` with no capacity and no
   admission rule. In hardware this is either a ROB-sized CAM or a deadlock risk
   (a uop that cannot get a record while holding a reserved entry range).
5. **LRQ re-issue at 1/cycle vs `LoadPorts = 3` (LRQ §3.3, declared).** Correctly
   flagged as an assumed, architect-reversible decision, and XS's per-pipeline
   banking is honestly described as the alternative. But with `LRQSize = 120` and
   heavy replay, a 1/cycle drain against a 3-wide pipeline is a real throughput
   ceiling, and `1` is a bare constant not in Block §2 (F-11 class). Recommend
   promoting it to a `ReplayIssueRate` parameter so the parity runs can sweep it —
   it is the kind of knob that will be blamed for a parity regression and should be
   measurable.

**Deadlock review.** I traced the four circular-wait candidates and three are
clean: (a) LRQ always-ready — sound, and the misaligned two-fragment case does not
break the 1:1 LRQ↔VLQ mapping (S6); (b) merge-buffer admission — safe
back-pressure to dispatch, since an allocated slot's uop can always make progress
given a TB that always responds; (c) PSQ head-of-line blocking by a barrier —
safe, because a barrier at the head implies all older stores already drained.
(d) **The store TLB-miss loop is not covered.** StoreUnit §3.2 #3 nacks a
TLB-missing store back to the IQ with "no store replay queue in v2" (itself an
assumed decision), while LRQ §3.6's liveness argument asserts "`C_FF/C_MA` by the
older store's STA/STD execution (**stores never wait on loads to execute**)". A
nacked store *does* wait — on IQ re-issue. The argument still probably holds (the
store is already in the ROB, so IQ re-issue does not depend on LSQ capacity), but
it is an unstated assumption in the one place the spec claims a normative liveness
proof. **Recommend** adding it to LRQ §3.6 as an explicit premise, and adding the
store-nack-reissue loop to StoreUnit §6's obligations.

**What is genuinely HW-friendly and should be preserved:** every port has a
per-cycle bound (I5); every scan states its iteration order for determinism;
every `state_*` has a single named writer and a mutation-discipline callout;
registered vs combinational is stated per interface with a latency rationale;
same-cycle hazard ordering is given as a numbered intra-pass order in VLQ §4.1,
RAR §4, RAW §4, PSQ §4, LRQ §4, VSQ §4.1, StoreUnit §4 and parent §4.3; and the
multi-writer arbitration cases that do exist (RAW §3.3 #5 two-port merge, parent
W9 RAW>RAR violation arbitration, LoadUnit §3.4 row priority, MergeBuffer §3.2 #5
oldest-first completion) each state what happens to the loser. That last property
— the loser is never silently dropped — is the one most often missing from
hardware specs and it is consistently present here.

---

## 8. Recommended fix order

**Gate 1 — before any Batch-1 test is written (contract stability).**
F-1, F-2, F-4, F-5, F-7. These five change ports; every test in every §6 is
written against them. All five need a plan-set §7 entry first (spec-set §0
authority order), and F-1 needs an ADR because plan-set §1.4 lists both execute
ports as frozen.

**Gate 2 — before the vector batch (VEC).**
F-6, F-9, F-13, F-19. Segment mode and mask transport are V8/V15 scope; the
index-operand path and the uop-table bound are prerequisites for the four
addressing-mode test files.

**Gate 3 — correctness-of-reasoning edits (cheap, high value).**
F-3 (one operator, but it disables MDP — arguably belongs in Gate 1), F-8, F-14,
F-15, F-16, F-21.

**Gate 4 — parameter and config discipline.**
F-10, F-11, F-37, F-46, F-53 → one new Block §2.7 table, then re-run the I2 grep
audit **from inside WSL** (see the tooling caveat) until it is clean.

**Gate 5 — completeness and editorial.**
F-12, F-17, F-18, F-20, F-22, F-23, F-24…F-56. F-23 (mask coordinate space)
should not wait for this gate if any RTL reading is planned.

**Gate 6 — status bookkeeping.**
F-43 (bump the spec-set to S4), F-56 (create the `LSQv2_*` test directories and
decide Q7), F-55 (resolve the CRLF rule).

---

## 9. Summary

The set does what the spec-set was written to do: 15 files, one skeleton, every
ruling restated where it is consumed, every deviation from XiangShan recorded with
a reason, and — on everything I could check against
`xiangshan-lsq-spec.md` — faithful to the source down to individual formulas,
port counts and wake conditions. VLQ, RAR, RAW, VSQ and PSQ are ready to build.

The blocking work is all at the boundaries, and it is a single coherent theme:
**Block §3 was written as a frozen-v1 contract and then not updated for the three
things v2 actually changed** — the retirement of per-entry uop state (F-1), the
virtual/physical store-index split (F-2), and the vector issue surface (F-4, F-5).
Fixing those four plus the orphan status reads (F-7) is roughly one focused pass
over Block §3 and the parent's wiring table, and it unblocks everything else.

The one finding that would do silent damage if it shipped is **F-3**: a single
`∨`/`∧` inversion in LRQ §3.2 that disables MDP waiting and would reproduce, at
implementation level, the exact "predictor correct but inert" defect the whole
V2-F1…F4 programme exists to fix — and that the currently-specified tests would
not catch.
