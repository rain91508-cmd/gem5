# LSQv2 STE100 spec set — independent consolidated review

- **Date:** 2026-12-07
- **Reviewer:** WorkBuddy (GLM-5.4 main agent), single pass, no sub-agents
- **Subject:** `src/cpu/pyo3/docs/block_spec_cl_ste100/LSQv2*.md` (15 files, 4,193 lines, 0.99 MB)
- **Supporting files read for context only:** `block_spec_cl_ste100/REQUIREMENTS.md` (head), `PROJECT_DICTIONARY.md` (head), and three lines of `block_spec_cl/Commit_Block_Spec.md` (the non-LSQ commit-gate note, to check one cross-spec claim). The `COVERAGE_LEDGER.md` was not opened.
- **Independence:** no other reviewer report in `docs/reviews/` was opened. Only file names were listed to locate the folder. The source set `block_spec_cl/LSQv2*.md` was not read.
- **Scope note:** line numbers are those of the STE100 files at review time; spot-check with a keyword grep before acting on them.

---

## 0. Executive summary

| Question asked | Answer |
|---|---|
| Consistent? | **Mostly, with two HIGH cross-file contradictions** (H-1, H-2) and about ten MEDIUM ones. Sub-block mechanics (credits, squash, TLBI, LR/SC) agree across files. |
| Clear? | **Improved over a history-carrying spec, still not "direct"**: 309 "No … exists" statements, 548 uses of "never", 97 "v1/frozen" mentions, 21 provenance words (ADR / source form / strike note / ledger), 130 decision labels `I1…I20`. Much of the text says what the design is *not*. |
| Self-contained? | **Largely**. Gaps: the ROB/IQ contracts that the retire walk and vector completions depend on live in neighbor specs and are not in the §9 dependency list (H-1, M-7, M-9). |
| Logically coherent? | The retire-gate story is coherent **as a story** (Block §0 I4/I18), but the mechanism that is supposed to hold the ROB head is not the mechanism the Commit side reads (H-1). The vector-trap sibling rule does not match the `vstart` resume rule for segment kinds (H-2). |
| Functionally correct? | Scalar cacheable path: yes on paper. RAW/RAR detection, credit conservation, squash/recovery, TLBI serialization all check out by my reading. Not correct as written for: (i) a store at the ROB head whose RAW check is still in P0–P3, (ii) segment loads/stores with `LMUL ≥ 2` that trap, (iii) AMO atomicity toward other harts (deferred, not listed). |
| Hardware friendly? | **Mixed.** Queues, free lists, credit counters, and entry formats are RTL-shaped. Less friendly: seven combinational prefix folds over 128 entries per cycle, issue ports carrying about 4 × VLEN bits, FreeList drain at 4/cycle behind a 120-entry mask, wide "one call per cycle" vectors, and a combinational read mesh between all children. |
| Improvable? | Yes. Twelve concrete suggestions in §6, ordered by value/cost in §7. |

**Verdict:** the set is implementable as a CL model and is close to a usable RTL spec. Two correctness items must be ruled on before implementation: the ROB-head hold (H-1) and the segment trap sibling rule (H-2).

---

## 1. Scope and method

1. Read all 15 files end to end (Block, Parent, PSQ, VSQ, VLQ, LRQ, RAW, RAR, LoadUnit, StoreUnit, MergeBuffer, VectorLSQ, LQSupport, StoreSetCL, TestbenchInjection).
2. For each mechanism, traced the statement chain across files and checked that the definitions agree: writer set, timing, candidate set, and consumer.
3. For each safety claim ("no younger load retires inside the window", "no credit leaks", "no stale response is consumed"), tried to construct a counterexample cycle by cycle.
4. Census of history/legacy residue with a regex pass (counts in §3).

On-disk state at review time: no `pymtl3/o3/lsq_v2/` implementation directory; two test files under `pymtl3/o3-block-tests/LSQv2/` (`test_w0_frozen_ports.py`, `test_wrow_census.py`). All correctness statements in this report are paper assessments.

---

## 2. Findings

Severity: **HIGH** = wrong architectural result or permanent wedge as written; **MEDIUM** = contradiction, under-specified mechanism, or a real performance/hardware cost; **LOW** = clarity.

### 2.1 HIGH

#### H-1. The ROB commit gate is weaker than the store retire gate, so the ROB head does not stay where the spec says it stays

**What the set promises.** A store holds the ROB head until its cflows are PSQ-resident *and* its RAW check is complete, so no younger load can retire in the 3-cycle RAW pipeline window:

- Block §0 `Store retire` row (Block:42): "The check-complete conjunct covers the RAW check's P0–P3 latency. Without it, a younger load could retire inside the 3-cycle window between PSQ residency and the nuke."
- Block I4 (Block:61) and I18 (Block:84): the store "holds the ROB head"; Block:626 repeats it for the replay-limbo case.
- VSQ §3.2 #2 (VSQ:154): "An un-executed, un-resident, or check-pending head uop holds the walk at the ROB head."

**What the set implements.** The only thing that gates the ROB head is `psq_cmt_ptr`, and that fold is residency only:

- Parent §3.4 (Parent:217): "ROB commit is gated past `psq_cmt_ptr`."
- PSQ §3.8 (PSQ:314) and VSQ §2 (VSQ:82): the commit pointer "never holds on STD data arrival", "does not wait on RAW check completion".
- The retire walk is keyed on the *current* `rob_head`: VSQ §3.2 #1b (VSQ:136) walks "while `rob_idx` matches the retiring head instruction" and "stops at the first entry failing conjuncts 1–3 or outside the retiring instruction". There is no catch-up path; meeting a hole or a `retired` entry at the walk head is a hard raise.
- TestbenchInjection §3 (TB:123): "The published `rob_head` advances in the model exactly as these calls land."
- The Commit-side note (`Commit_Block_Spec.md` line 329, read only to confirm) names `psq_cmt_ptr` as the whole gate and says the gate "adds no term to any conjunction this block evaluates".

**Cycle-level counterexample.** Store `S` is at the ROB head, younger load `L` executed early and is RAW-registered against the same line.

| Cycle | Event |
|---|---|
| N | `S` STA s1: `write_addr` lands; `store_addr_writeback` latches RAW P0 |
| N+1 | `S` cflows resident; `psq_cmt_ptr` published past `S` |
| N+1 … N+2 | ROB commits `S`; `commit_stores` → VSQ walk stops at `S` (conjunct 3 false: check pending). `rob_head` → `L` |
| N+2 … N+3 | ROB may commit `L` |
| N+3 | RAW P3: `nuke_out` anchored at `L` |

The nuke lands 1–2 cycles after `L` can have committed. Two consequences:

- **(a) Memory-ordering violation.** A younger load commits with a stale value. A nuke cannot repair a retired instruction. This is exactly the case the `sta_done`/`retire_ready` text says must not happen.
- **(b) Permanent wedge.** `S` was committed by the ROB but never retired by the VSQ walk. When its check settles at N+3, `rob_head` is `L` or younger, so the walk sees `S` as "outside the retiring instruction" and stops forever. `S` never gets `canWB`, never drains, `state_retire_ptr` sticks, and the VSQ fills.

With `commitWidth = 1` the tie at N+3 may be rescued by Commit's "a squash in the same cycle truncates the batch" rule, but only for that one timing. If Commit acts on the N+1 publication, `L` commits at N+2 and is not rescued.

The same wedge (b) exists for a vector store whose VStd delivery has not landed when the ROB reaches it: `executed` is not set, the walk stops, the ROB has moved on.

**Why it was not caught earlier.** The mechanism that holds the head is described only in prose about the walk ("holds the walk at the ROB head"). No file states a wire or a term by which the walk holds anything in Commit.

**Fix (needs a ruling).**
1. Make the commit of a store instruction a handshake: `commit_stores` is the request, the VSQ walk answers "retired" (fires `set_can_wb`) or "withheld". Commit does not advance the head past a store instruction while any of its store uops is withheld. This is the role gem5 gives to the store-ready check at commit.
2. Independently, make the walk tolerant for catch-up: an entry whose `rob_idx` is older than `rob_head` has already committed; treat conjunct 4 as satisfied and retire it when conjuncts 1–3 hold. This closes (b) even if the handshake is later relaxed.
3. Add the handshake to Block §9's external-dependency list and to Parent §3.3; they currently list only `psq_cmt_ptr`.
4. Performance note: the cost is zero for stores that reach the head later than STA + 4 cycles, which is the common case. It is bounded by the RAW pipeline for a store that is already at the head when its address lands.

#### H-2. For segment kinds, the trap-time sibling rule uses register order while `vstart` uses element order

**The three statements that do not fit together.**

- Sibling order is `uopIdx`, which for segment kinds is field-major: Block §3.5(a) #3 (Block:438): "For a segment instruction the group is laid out field by field … a first-fault truncation's younger siblings are exactly the higher indices."
- At a store trap: VSQ §3.2 #3 (VSQ:155): "the head walk fires `set_can_wb` for every older sibling uop below the faulting uop", and "#4 the trap cancels younger siblings' VSQ entries and undrained cflows pre-drain." Block §6.4a step 5 (Block:693–695) repeats it. For loads, the trap squash kills every uop of the instruction (MergeBuffer §3.3, instruction-granular).
- Trap `vstart = chunk_idx·(VLEN/SEW)`, the faulting uop's first element (VSQ:155, VectorLSQ §3.5 #3 at VectorLSQ:171). "On re-execution from `vstart`, uops strictly below `vstart` are no-access no-ops" (VSQ:156).

**Counterexample (store).** `vs2.v.v` style segment store, `SEW = 32`, `EEW = 32`, `LMUL = 2`, `VLEN = 128`, `nf = 1`. `uopNum = (nf+1)·LMUL = 4`:

| `uopIdx` | field | chunk | elements (per field) |
|---|---|---|---|
| 0 | 0 | 0 | 0–3 |
| 1 | 0 | 1 | 4–7 |
| 2 | 1 | 0 | 0–3 |
| 3 | 1 | 1 | 4–7 |

Fault in `uopIdx 1` (field 0, element 4):
- grant `canWB`: uop 0 only;
- cancel: uops 2 and 3, so **field 1, elements 0–3 are not stored**;
- `vstart = 1·(VLEN/SEW) = 4`;
- resume: uop 2 has chunk 0, its range `[0,4)` is "strictly below `vstart`" → no-access no-op. **Field 1 elements 0–3 are never stored.** Architecturally wrong.

The same shape applies to a non-`fof` segment load: uop 2's destination is killed at the trap and re-initialized from `old_vd` at resume, so its elements are never loaded.

The hole needs all of: segment kind, `LMUL ≥ 2` (more than one chunk per field), a fault in a chunk `≥ 1` of a field that is not the last field. Narrowing/widening splits keep one chunk per field at `LMUL = 1`, so they are safe.

**Fix.** Define "older/younger sibling" relative to the faulting *element*, not to `uopIdx`: a sibling is older iff its chunk is below the faulting chunk; siblings in the same chunk as the fault re-execute (idempotent for stores, harmless for loads); siblings in later chunks are younger and are cancelled. Equivalently, order siblings by `(chunk_idx, uop_idx)` for trap handling only. One sentence in Block §3.5(a) #3, VSQ §3.2 #3/#4, and MergeBuffer §3.3/§3.4.

### 2.2 MEDIUM

**M-1. `C_SMF` wakes on `visibility`, which is already past a resident supplier, so the replay spins until drain.**
PSQ §3.3 rule (d) returns `incomplete` for a resident supplier that covers part of the byte set, and (a) returns `cbo_blocked` for a CBO. LRQ §3.2 (LRQ:146) wakes `C_SMF` on `is_not_before(drain, block_ref) ∨ is_not_before(visibility, block_ref)` with `blocking` initialized "True unless wake already holds". For a resident supplier or a CBO, `visibility` is already past `block_ref`, so the entry is selectable next cycle, re-issues, gets the same answer, and repeats every pipeline round trip until the store drains. Each spin occupies a LoadUnit instance for four cycles. Suggested: wake on `drain` when the blocking entry is resident; keep the `visibility` arm for the replay-limbo case only.

**M-2. The LRQ-full squash-breaker fires with no patience and over a broad class.**
LRQ §3.9 (LRQ:226–230): as soon as `free_count == 0` and the stalled thread owns any `blocking` entry not at the head, it squashes from that entry. Class 2 covers all eight blocking causes. Only `C_SO`, `C_ST`, IO/device and "become-oldest" `C_RAR` waiters depend on head progress; `C_FF`/`C_MA`/`C_SMF`/`C_RAW`/`C_TM` waiters release on events that the squash does not accelerate. A store whose data operand is late, with 120 `C_FF` waiters behind it, produces a breaker per refill. `breaker_pending` clears at the next squash, so there is no cooldown. Suggested: a bounded patience (for example 16 cycles at full) and restrict Class 2 to head-dependent causes.

**M-3. STD-before-STA park reuse is under-specified for multi-cflow uops.**
PSQ §2 (PSQ:131, PSQ:92, PSQ:204) and StoreUnit §3.5 #2 (StoreUnit:205): the first cflow "reuses the park in place with no element-set write", and "parked bytes route out after `write_addr` writes the other entries' element sets". The reused entry then holds raw register bytes and no `elem_set`, so the routing loop has no key by which to place those bytes at their bank positions. For a cross-line scalar store or a vector uop, one park serves `psLsElem ≥ 2` cflows; which cflow reuses the park, and how the others' bytes are extracted from it, is not stated. The "read-out-and-free" path (PSQ §4 step 4) would cover this, but its rule is not written either. Suggested: state that STA re-presents `elem_set` for the reused entry on the first routing pass, or that the loop derives the reused entry's set as the complement of its siblings' sets.

**M-4. The vacuous RAW arm has two definitions.**
PSQ §3.4 (PSQ:249) and Block §2.6 (Block:322): the vacuous arm "is the `has_exception` flag alone", "memory-type-independent"; NC stores do fire at site 1 (RAW §0: no detection suppression). Block §6.2 step 4 (Block:636) and I18 (Block:82) say the vacuous case "has two arms", the second being an NC store "ordered by the head discipline … rather than the RAW query". If an implementer follows Block §6.2, an NC store passes `visibility` before its check and the RAW nuke for a younger speculative NC-adjacent load is missed. Suggested: delete the NC arm from Block §6.2 and I18; PSQ §3.4 governs.

**M-5. The RAW key has a deterministic alias and every false positive also trains StoreSet.**
LQSupport §3.2 (LQSupport:111) states it: "a structural alias is an address pair that differs in both bit `j` and bit `j+22`" (4 MB apart). RAW §3.4 (RAW:164): "No exact-PA confirmation gate exists or is added", and "a line-granular or fold false-positive nuke therefore also trains its pair". A false nuke costs a squash and a wrong SSIT link. Storing 6 more line bits (or the full line number, 44 bits, in a 56-entry table) and comparing on match costs almost nothing. The text also notes "No Block parameter row names the PA width" (assumed 50 bits); add the row.

**M-6. RAR/RAW do not scale with the VLEN tiers although LRQ does.**
Block §2.2 tier table (Block:227, Block:233): `LRQSize = 8·MaxFlowNum` (256/512 at VLEN 256/512) but `RARSize`/`RAWSize` are "unchanged" at 96/56. Every load cflow behind an invisible older store needs a RAW entry (RAW §3.1) and every cflow registers in RAR while older loads are unfinished. One VLEN = 512 load uop has 64 cflows, more than `RAWSize = 56`, so that uop can never register whole and is forced into `C_RAW` replays. `LRQSize ≥ MaxFlowNum` is a validation constraint; the analogous `RAWSize ≥ MaxFlowNum`, `RARSize ≥ MaxFlowNum` is missing. Correctness is saved by Nack replay; performance is not.

**M-7. Trap-time destination results: two statements, one missing owner.**
MergeBuffer §3.4 #2 (MB:159): "Partial destination writes die with the trap." Block §3.5(b) (Block:469) and Block §0 `vstart` case 2 (Block:52): "the faulting instruction's destination commits at trap entry. So resume-time `old_vd` is the committed pre-trap partial result." Both cannot hold. RVV requires elements below `vstart` to be done at resume, so the Block statement must be the operative one, which means Commit partially commits the rename map for the faulting instruction's destinations at a vector trap. That Commit-side obligation is not in Block §9's ten-item dependency list. Without it, a resumed load re-initialises below-`vstart` elements from the *old* architectural `vd` and the pre-trap elements are lost.

**M-8. StoreUnit §3.2 #4 fault arm has an undefined term.**
StoreUnit:161: "If the faulting cflow's mask is non-empty, its slot carries `has_exception:0` and `nack:0` and counts as a Hit landing for #1c. In the degenerate empty-mask case … issue `write_addr(has_exception=True)`". Which mask (element mask, `vma` slice, byte key set?) is not stated, nor why a faulting cflow should ever allocate a normal, forwardable, RAW-checkable entry. StoreUnit §3.6 #2 adds "A faulting line takes the degenerate `has_exception=True` form". Pick one rule.

**M-9. VectorLSQ says it keeps no per-uop record and keeps one; and the IQ entry "residence end" leaves later completions unaddressed.**
- VectorLSQ:13 "this block produces no record of its own", :32 "No LSQ-side per-uop record exists", but VectorLSQ:84 declares "iq-idx latch — the per-uop tracking entry … Live entries ≤ VLQSize + VSQSize". It is a per-uop table.
- VectorLSQ:135: a load uop's IQ entry "frees at its `execute_vec_load` accept". After that edge the uop still receives `fu_nack`, a kill real via `kill_cflow`, and `fu_real_complete` from the MergeBuffer, all addressed by `(cluster_id, iq_local_id)` (Block:366–367, LRQ:80). What the IQ does with a completion for a freed or recycled entry is not stated anywhere in the set; Block §9 item (7) covers only the dispatch echo.

**M-10. Two small cross-file mismatches.**
- Parent §3.7 (Parent:284–290) is numbered 1, 2, 3, 4, 5, 7, 8. Item 6 is missing.
- StoreSetCL §3.2 (SS:115): "trains only on `raw_nuke` and `rar_flush_after`", but `violation(tid, store_vsq_id, load_pc)` (SS:52) needs a store id that a RAR presentation does not carry (RAW §1.3 has one for `nuke_out` only). State what a RAR presentation trains, or that it trains nothing.

**M-11. Seven combinational prefix folds over the whole VSQ per cycle are an RTL timing hazard.**
Block §0 `VSQ-id frontiers` (Block:36): "Each frontier is a combinational prefix fold … recomputes in one cycle … The timing and area budget … is a separate derivation, not stated here." PSQ §3.8 (PSQ:301) and VSQ §4.2 (VSQ:255) fix the bound at `VSQSize` entries per cycle for six frontiers plus `psq_cmt_ptr`. A 128-entry prefix scan is a long AND chain; seven of them per cycle, feeding admission, IQ scheduling, LRQ wake polls, and the ROB gate, is unlikely to close a cycle at a competitive frequency. The CL model needs the one-cycle form for determinism; the spec should state that a cached pointer advanced by events is the intended RTL form and that the one-cycle fold is an observable-equivalence device.

**M-12. AMO is not atomic toward other harts, and this is not in the future-consequences list.**
The AMO is a speculative read at the `C_ST` pass (LoadUnit §3.3, StoreUnit §3.3 #3) and a write that leaves the LSQ at post-commit drain (Block §6.3). Another hart can write the line between the two. With the single-hart testbench responder this is invisible. Block §3.7 lists three future consequences (PL2 buffer-empty, O3↔PL2 wiring, real snoop); the AMO needs a fourth: either a cache-side atomic RMW, or a reservation held from read to write-ack. Vector AMOs (`vamoswap`, the `ordered` indexed form) are not supported at all; the set should say that decode rejects them.

### 2.3 LOW (clarity and conformance to REQUIREMENTS.md)

- **L-1. History and legacy residue (REQUIREMENTS #3 says none).** Census over the 15 files: 309 "No … exists" sentences, 548 "never", 97 "v1"/"frozen", 71 "rejected/older head/banned/retired", 21 "ADR / source form / strike note / ledger / ruling / twin", 130 `I1…I20` decision labels (there is no `I7`). Examples that are pure history: Block:64 (I8 reports the on-disk test files), Block:92 ("A strike note can still record what a banned head retires"), Block:166 ("The literal 8 is recorded here only so the external value is not re-derived"), Block:168–170 (the `is_frag1` notes), Block:331–338 ("v1-frozen baseline", "predicated is vestigial"), Block:335–340, PSQ:158 ("in the source form"), PSQ §5 ("No `waitStoreS2`", "No `preCommitPtr`", "No `MisalignBuffer`" — names a reader of this set has never met). Block §3.7 is explicitly "not built here". Each of these tells an implementer what *not* to build. The useful content (one positive rule) can be kept; the rest should move to the ledger.
- **L-2. `age_matrix` is a comparator, not a matrix.** VSQ:67 calls it a "pre-computed age relation over `m = SQIdxW + 2` extended VSQ ids"; the Block text says "pre-computed age matrix". Every consumer uses `is_before`/`is_not_before` (sign of subtraction). Name it `vsq_age_compare` and say no storage exists.
- **L-3. Names that carry history.** `VLoadPorts` ("The name is historical", Block:255, and it also accepts stores), `ORBSize`/`IORN`/`eorn` ("No ORB array exists" appears six times), `NSQ`, `LoadQueueReplay`, `PSQCredits`. The dictionary registers them, so they are usable, but each needs a "despite the name" sentence, which is history.
- **L-4. Thread count `T = 2` is hard-coded in one place.** MB:163 ("`T` is the thread count (`T = 2`, Block §2.4a)") while the stated configuration is `MaxThreads = 1`.
- **L-5. Settle-pair push is not qualified by outcome arm.** PSQ:186: "The presenting call pushes the pair (slot, `alloc_gen`)" — all three arms? A Nacked or faulting `write_addr` pushing a pair sets `raw_check_settled` three cycles later without a check having fired. Residency masks it today, but it is undefined.
- **L-6. `eorn` is specified but not motivated.** PSQ:178 gives the debit/credit rules. The objective (throttle admission after a PSQ-full retreat) is not stated; an implementer cannot tell if a change preserves intent.
- **L-7. Cross-block intra-pass order is not collected anywhere.** Each sub-block has its own step list (RAW §4, PSQ §4, LRQ §4, StoreUnit §4, RAR §4, VLQ §4.1, VSQ §4.1). Parent §4.3 has one line. A set-wide event matrix (who reads whose output in the same pass) would remove the "step (3a) before step (4)" style of cross-reference.
- **L-8. `data_ready` and `retire_ready` are each stated in four or more places** (Block §3.6, PSQ §1.2/§3.8, Parent §3.4, VSQ §1.2, TestbenchInjection §4) with slightly different candidate-set wording ("live entries only", "(with store bytes)", "`retired == False`"). They agree in substance; the repetition is where drift starts (M-4 is one such drift).
- **L-9. "One call per interface per cycle" (I5) forces very wide payloads.** `kill_cflow` carries up to `LRQSize` elements; `fu_real_complete` is an `IQSize`-wide mask; `reserve_credits` a 4-pair vector. Fine for CL, awkward for RTL, where a valid + count + data stream is normal.

---

## 3. Consistency, clarity, self-containedness

### 3.1 Where the set agrees (checked, no finding)

| Mechanism | Files | Check performed | Result |
|---|---|---|---|
| Credit conservation | Block I1/§2.6, PSQ §3.0/§3.7, Parent §3.6 | five mutators, scalar −2/+1/+1 and −2/0/+1/+1, replay-free residual, cancel-return three branches | closes for every path I traced |
| `sta_done` birth clear | Block §0, PSQ §2/§3.0, VSQ §2 | cleared at `reserve_credits` (admission), set at `write_addr` | consistent; closes the recycled-id hole |
| RAW settle attribution | RAW §1.3, PSQ §2 (`settle_record`, `alloc_gen`) | replay-freed slot re-allocation ticks `alloc_gen`; 3-bit counter over a 3-cycle line | sound; a slot cannot be reallocated 8 times in 3 cycles |
| RAW release vs detection | RAW §3.2 #1/§4 | release reads the committed `visibility`; settle precedes frontier advance | no race |
| Squash mark-and-drain | Parent §3.2 orders 1–8c, all children | one-cycle mark, forward-only allocation, echo holds before physical free | consistent |
| TLBI freshness | LRQ §3.6, PSQ §2/§3.9, LoadUnit §3.10, StoreUnit §3.8 | per-entry serialization load side; `invalidated` slot flag store side | consistent; no stamp needed |
| NSQ admission | Parent §3.1 #2, §3.6 rules 0–6, Block I1 | running `avail`, own-head-empty, global park | consistent |
| `sq_snap` pre-own-reserve | Block §0, VSQ §3.3a, RAW §0, LoadUnit §3.3 | AMO own half at `vsq_id ≥ sq_snap` | the AMO-DRAIN cycle is broken as claimed |
| Liveness gate | VSQ §3.3b, LRQ §3.2, StoreSet §3, RAR §3.3, LoadUnit §3.3 | every compare site named | complete |

### 3.2 Clarity

The STE rewrite has removed the struck/ruled layers and made sentence structure regular. What remains hard for an implementer:

1. **Negative definitions.** Many objects are defined by what they are not. An implementer has to invert 5–10 sentences to learn one rule.
2. **Long single lines.** Lines up to 2.9 k characters (six lines over 2,000 characters; 233–333 characters per line on average). Tables with 1,500-character cells are not reviewable in a diff.
3. **Prose restating tables.** PSQ §3.8's six frontier bullets, Parent §3.4's publication table, and Block §3.6 say the same six things in three formats.
4. **Decision labels.** `I4`, `I18`, `R5`, `M1` style labels carry no meaning to a reader of this set alone.

### 3.3 Self-containedness

- **Dependencies on neighbor specs that are not in the §9 list of ten:** the ROB/IQ completion rule for stores (H-1), partial rename-map commit at a vector trap (M-7), IQ behaviour for a completion after entry free (M-9), DTLB `miss(tlb_hint_id)` (cited as DTLBProbeCL §3.1; that file is in the folder), `excl` monitor semantics (LoadUnit §3.9).
- **Widths and sizes:** fully self-contained in Block §2. One gap: the PA width (M-5).
- **Reset behaviour:** Block §0 covers it set-wide.

---

## 4. Functional correctness walk-through

| Path | Assessment |
|---|---|
| Scalar load, L1 hit, forward hit, miss-and-park | Coherent. s0→s3, park loop at s3 with `requery`, `C_DM` for NC non-accept. |
| Scalar store, aligned and cross-line | Coherent. Two ordinary cflows, per-line PA and type, high line is link head. Park Nack → replay search → NSQ replay is a long chain but each step has an owner. |
| RAW detection and nuke | Sound (fail-safe hash, per-cflow slots, same-pass bypass, release keyed on `visibility`, in-pipe annulment on squash/revoke). The 3-cycle settle record is a sound addition. |
| RAR | Sound for the single-hart core with an injected release stream. Release at the same cycle as the query is covered by the park arm. The snoop producer is a future consequence. |
| Retire and drain | **Not sound as written** (H-1): the gate that holds the ROB head is residency only. |
| Vector load, no trap | Coherent: participation formula, LRQ generation under partial accept, MergeBuffer byte-key writes, `fof` partial success and truncation squash. |
| Vector trap | **Not sound for segment kinds with `LMUL ≥ 2`** (H-2). Resume `old_vd` needs the Commit obligation (M-7). |
| Vector store | Coherent for the non-trap path. Fault arm wording (M-8). |
| LR/SC | Cacheable verdict at head with reservation-set granularity; NC via monitor. `same-hart` store does not clear the reservation, which RVWMO permits. Coherent. |
| AMO | Coherent for own-hart ordering (drain all older stores first). Not atomic toward other harts (M-12). |
| Squash / redirect | Coherent: range start by frontier in own key space, no `uop_idx` anywhere, marks skip in frontiers, asynchronous frees. |
| TLBI | Coherent and refreshingly simple (no epoch): per-entry serialization load side, slot flag store side, retired stores exempt. |
| IO/device and NC loads | Coherent. The design choice (retire first, access once post-commit, faults as asynchronous records) is stated and consistent across LoadUnit, LRQ, Parent. |
| StoreSet | Coherent after the storeList insert on hit and miss. `strict` set rule and decay are clear. |

---

## 5. Hardware implementation friendliness

### 5.1 Storage inventory (parity, VLEN = 128, rough, from the §2 tables)

| Structure | Depth × width | Notes |
|---|---|---|
| PSQ entry | 64 × ≈ 350 b | `data` VLEN (two-tenant with `elem_set`), `vaddr` (~40 b, only for Nack retry), `line_paddr` (~44 b), `bank_map` 32 b, `byte_present` 64 b, `memory_type`, `fault_priv`, ctrl. ≈ 22 Kb. |
| PSQ per-(tid, vsq_id) records | 6 arrays × 128 × small | `nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`, `sta_done`, `link_head`. |
| RAW entry | 56 × ≈ 160 b | 24-bit key CAM and 64-bit mask CAM, each with 4 match ports; `pc` per entry for the redirect target. |
| RAR entry | 96 × ≈ 100 b | 16-bit CAM, 4 match ports. |
| LRQ entry | 120 × ≈ 200 b | `uop` with `pc`, `resolved_addr` with VA and PA, `cflow`, `mb_link`. Banked selection, breaker scan. |
| MergeBuffer slot | 16 × 338 b | plus `old_vd[VLEN]` and `mask[VLEN]` (256 b per slot). |
| NSQ | 128 × instruction reference | one holder for every live store uop, parked or admitted. |
| Pending table | 120 × ≈ 100 b | one record for every live load uop. |
| storeList | 128 × ≈ 80 b | StoreSet CAM, partitioned. |
| Execute port `execute_vec_load` | ≈ 4·VLEN + shape bits | `old_vd`, `vma_mask`, `idx_operand` are register *values* on the issue port. |

### 5.2 What is friendly

- Free-list plus credit counter with a small named mutator set.
- Per-entry ctrl tables with "set / cleared by" columns (the I20 discipline) — directly writable as a table of next-state equations.
- Clear single owners: `free_credits` in PSQ, `canWB` on VSQ, `committed` on VLQ, `tlb_txn` in PSQ.
- Sign-of-subtraction ordering on `(n + 2)`-bit keys everywhere; one predicate, one definition.
- Deterministic, bounded operations (per-cycle bounds on every port).

### 5.3 What is unfriendly

1. **Seven per-cycle prefix folds over 128 entries** (M-11).
2. **Issue-port width.** `old_vd[VLEN]`, `vma_mask[VLEN]`, `idx_operand[≤VLEN]` are read by ReadOperand and carried through the IQ issue path into LoadUnit and (for `old_vd` and mask) stored again in the MergeBuffer slot. A register number plus a dedicated read in the Vector-LDU (the way VStd handles store data) would cut the port by about 3·VLEN bits and the slot by 2·VLEN bits.
3. **FreeList drain.** `free_width = 4` with a 120-bit pending mask: a squash of the LRQ takes 30 cycles to recycle; one thread's burst delays the other (LQSupport §3.5 says so). A ring (LIFO id stack) or `free_width = size / 8` is the usual form.
4. **Multi-writer fields across blocks.** `link_head` lives on the VSQ entry and is written by the PSQ; `resp_pending` set by PSQ, cleared by the D-Cache path. In RTL these are compiled into one module's ports; the spec's ownership sentences are about CL modules, not RTL.
5. **The combinational read mesh.** Parent §1.2a lists 19 cross-child combinational reads, including `free_credits` into admission, six frontiers into four consumers, `translate_result` into three consumers. A long path exists from PSQ entry bits to LRQ selection to LoadUnit s0 in one cycle.
6. **Wide one-call vectors** (L-9).
7. **Two-tenant data buffer.** The `elem_set` in the `data` buffer saves 8 bytes per entry at the price of a read-before-write rule on every STD path and a park-reuse exception that is not fully specified (M-3).
8. **`vaddr` in every PSQ entry.** Needed only for Nack and TLBI re-translation. One copy per VSQ entry would do for the common case.

---

## 6. Suggestions (performance and cost)

| # | Suggestion | Where | Expected effect |
|---|---|---|---|
| P-1 | Fix the ROB-head hold as a handshake (H-1 fix 1) and keep the walk tolerant (fix 2). | Parent §3.3/§3.4, VSQ §3.2, Block §9 | Correctness. No steady-state cost. |
| P-2 | Reorder trap-time siblings by `(chunk_idx, uop_idx)` (H-2). | Block §3.5(a) #3, VSQ §3.2, MergeBuffer §3.3/§3.4 | Correctness for segment kinds. |
| P-3 | Store 6 more line-tag bits (or compare the full line) on a RAW match. | LQSupport §3.2, RAW §3.3 | Removes deterministic false nukes and the SSIT pollution they cause. Cost: 56 × 6 FFs. |
| P-4 | `C_SMF` wake on `drain` for a resident blocker; `visibility` for limbo only (M-1). | LRQ §3.2, PSQ §3.3 | Removes a one-instance spin per incomplete forward. |
| P-5 | Breaker patience and cause restriction (M-2). | LRQ §3.9 | Fewer squash storms under LRQ pressure. |
| P-6 | Tier `RAWSize`/`RARSize` with `MaxFlowNum` (M-6). | Block §2.2 | Removes guaranteed `C_RAW` replays at VLEN ≥ 256. |
| P-7 | Scalar reservation of 1 credit; let the cross-line second cflow draw on the over-reserve. | Block I1/I15, PSQ §3.0 | Doubles the number of pre-STA scalar stores that fit (40 → 80 at parity, `PSQCredits = 80`); the dispatch-bundle bound and the `eorn` rules must be re-derived. |
| P-8 | Lazy NSQ holders (allocate on park or replay, not for every store). | Parent §3.6 rule 1, Block §2.2 | Saves about 100 entries of instruction reference. |
| P-9 | `free_width` 8 or a ring free list. | Block §2.3, LQSupport §3.5 | Squash recovery 30 → 15 or fewer cycles. |
| P-10 | `FlowIssueRate = 2` and `DcacheWritePorts = 2` at VLEN ≥ 256. | Block §2.3 | A 64-cflow uop otherwise takes 64 cycles to generate and 64 to drain. |
| P-11 | Vector LFST on by default; default `VEC_LFST_ENABLE = 1` after A/B. | StoreSetCL §5 | With it off, vector stores never train and every vector load behind an unknown store relies on RAW nukes. |
| P-12 | Register once per (uop, line) in RAW/RAR for vector loads. | RAW §3.1, RAR §3.1 | Cuts RAW/RAR occupancy for unit-stride vector loads by up to `MaxFlowNum` per uop. |
| P-13 | Carry vector-register *numbers* on `execute_vec_load`; read `old_vd`/mask in the Vector-LDU. | Block §3.5(a), MergeBuffer §1.1 | Issue-port and slot savings (§5.3 item 2). |
| P-14 | State the cached-pointer form of the six frontiers as the RTL form. | Block §0, PSQ §3.8 | Removes the seven-scans-per-cycle timing problem. |

---

## 7. Prioritized action list

| Priority | Item | Type |
|---|---|---|
| 1 | H-1 ROB-head hold: handshake plus tolerant walk; add to Block §9 and Parent §3.3 | Correctness |
| 2 | H-2 segment trap sibling ordering | Correctness |
| 3 | M-4 remove the NC arm of the vacuous RAW case from Block §6.2 and I18 | Consistency, correctness-adjacent |
| 4 | M-7 add the Commit partial-destination obligation at a vector trap | Correctness (vector resume) |
| 5 | M-3 park reuse rule; M-8 fault-arm rule; L-5 settle push rule | Under-specified |
| 6 | M-5 RAW tag; M-6 RAR/RAW tiers; P-4 `C_SMF`; P-5 breaker | Performance |
| 7 | M-9/M-10/L-2/L-4 wording; M-12 future consequence; M-11/P-14 RTL form | Clarity, hardware |
| 8 | L-1 history residue: move "does not exist / never / v1 / strike note / I-label" sentences to the ledger | Conformance to REQUIREMENTS #3 |
| 9 | P-7 … P-13 | Performance, after measurement |

---

## Appendix A. File census

| File | Lines | Bytes | Role |
|---|---|---|---|
| LSQv2_Block_Spec.md | 764 | 254,681 | Concepts, widths, ports, flows |
| LSQv2_LSQParentCL_SubBlock_Spec.md | 342 | 80,651 | Wiring (60 W-rows), squash fan-out, publication table, NSQ, pending table |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | 384 | 93,674 | Store body, credits, forwarding, drain, frontiers, TLBI |
| LSQv2_VirtualStoreQueue_SubBlock_Spec.md | 265 | 43,408 | Store ledger, retire walk, placeholders |
| LSQv2_VirtualLoadQueue_SubBlock_Spec.md | 223 | 43,977 | Load ledger |
| LSQv2_LoadQueueReplay_SubBlock_Spec.md | 277 | 43,661 | Per-cflow entries, retry scheduler, breaker |
| LSQv2_LoadQueueRAW_SubBlock_Spec.md | 192 | 55,745 | RAW |
| LSQv2_LoadQueueRAR_SubBlock_Spec.md | 187 | 45,038 | RAR |
| LSQv2_LoadUnit_SubBlock_Spec.md | 305 | 56,137 | Load pipeline, coalesce, signals |
| LSQv2_StoreUnit_SubBlock_Spec.md | 285 | 51,071 | STA/STD, VStd, SC, AMO |
| LSQv2_MergeBuffer_SubBlock_Spec.md | 198 | 36,894 | Vector return, first-fault |
| LSQv2_VectorLSQ_SubBlock_Spec.md | 208 | 56,845 | Flow counts, addressing, free edges |
| LSQv2_LQSupport_SubBlock_Spec.md | 168 | 29,389 | FreeList, hashes, match kinds |
| LSQv2_StoreSetCL_SubBlock_Spec.md | 192 | 39,363 | MDP |
| LSQv2_TestbenchInjection_Spec.md | 203 | 61,202 | Harness |
| **Total** | **4,193** | **991,736** | |

## Appendix B. Residue census (regex, approximate)

| Pattern | Count |
|---|---|
| `does not exist` / `do not exist` | 18 |
| `No … exists` | 309 |
| `never` | 548 |
| `v1` / `frozen` | 97 |
| rejected / older head / banned / retired | 71 |
| ADR / source form / strike note / ledger / ruling / twin | 21 |
| `I1…I20` labels | 130 |
| `§` cross-references | 4,143 |
| `W##` row references | 516 |

## Appendix C. Statement-level ledger of the two HIGH findings

| Finding | Supporting text (file:line) | Contradicting text (file:line) |
|---|---|---|
| H-1 | Block:42, Block:61, Block:84, Block:626, VSQ:154 | Parent:217, Parent:229, VSQ:82, VSQ:136, TB:123 |
| H-2 | Block:438 (field-major `uopIdx`, younger = higher index) | VSQ:155–156, Block:693–695, VectorLSQ:171, MergeBuffer §3.3 (instruction-granular kill) |
