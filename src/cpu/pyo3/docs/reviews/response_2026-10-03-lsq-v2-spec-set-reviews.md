# Response to the Two 2026-10-03 LSQv2 Spec-Set Reviews

**Date:** 2026-10-03
**Responding to:**

- **Review A** — `docs/reviews/LSQv2_Spec_Set_Review_2026-10-03.md` (H1–H3, M1–M13, L1–L12; verdict "APPROVE WITH REQUIRED FIXES")
- **Review B** — `docs/reviews/review_2026-10-03-lsq-v2-spec-set.md` (F-1…F-56; verdict "approve with required fixes", 7 blocking)

**Response method.** Both reviews were read in full. Before answering, every claim that
(a) the two reviews disagree on, (b) contradicts a fact I established while authoring, or
(c) drives a "blocking" verdict, was **re-verified mechanically** against the files on disk
(byte-level where needed). Section 0 lists what was verified and what the measurement was.
Verdicts use three values:

| Verdict | Meaning |
|---|---|
| **ACCEPT** | The finding is correct as stated; the defect is real and will be fixed. |
| **ACCEPT-IN-PART** | The concern is real but the finding over-states it, or only one of several sub-claims holds. |
| **REJECT** | The finding is factually wrong against the files on disk, or is a status fact rather than a defect. |

---

## 0. Verification baseline (what I measured, not what I assumed)

| Check | Result | Bearing on |
|---|---|---|
| CRLF/CR count, all 15 `LSQv2_*.md` + `_TEMPLATE_CL_Block_Spec.md` | **CRLF = 0, CR = 0** for all 16 files | **F-55 is wrong** (Review A's "all 15 clean" is right) |
| `DTLBProbeCL_SubBlock_Spec.md` occurrences of `memory_type` / `memoryType` / `LSQv2` | **0 / 0 / 0** (7737 B) | **M13 confirmed** — addendum does not exist |
| spec-set file header / §7 Q9 | still `**Status:** PLANNED (S3) … Authoring not started (Q9 = HOLD)`; §8 ends at S3 | **F-43 confirmed** — an earlier status patch was reverted externally; must be re-applied |
| Block §2 section headings | 2.1–2.6 only; **no §2.7** | **M3 / F-11 confirmed** |
| StoreSetCL §0 sizes | `SSITEntries=1024`, `LFSTEntries=64`, `storeList = SQSize-class` — all local, no Block §2 rows | **M3 / F-11 confirmed** |
| `StoreSetClearThreshold` | appears in §2 table + §6 test list; **never given a value** anywhere | **M3 / F-11 confirmed** |
| `strictResetPeriod` | **is** given a value (8192) and labelled ASSUMED in §5 | F-11's second half is already satisfied |
| LRQ §3.2 `C_MA` wake row (line 91) | `is_after(st_addr_ready_ptr, block_ref) ∨ (¬strict ∨ st_addr_ready_vec[block_ref]) ∨ mdp_wakeup-hit ∨ sq_empty` | **F-3 confirmed — and it is my own edit from this session** |
| Block §3.1 frozen `execute_load` | `(lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id)`; LoadUnit §1.1 payload = `(tid, rob_idx, sre_id, pc, lq_idx, sq_snap, vaddr_operands, size, is_lr, is_amo_half, strictly_ordered, aq_class, ss_dep{…}, …)` | **F-1 confirmed** |
| Block §3.1 vector execute ports | **none** — no `execute_vec_load` / `execute_vec_store` row | **F-4 / M6(c) confirmed** |
| VSQ `enq_alloc` return | `(virtual_pos, …)`; StoreUnit names the same thing `sq_phys_idx`; StoreSet is keyed on `sq_idx`; LoadUnit/LRQ compare against **PSQ physical** frontiers | **H3 / F-2 confirmed** (three names, two spaces, no conversion stated) |
| parent occurrences of `rob_head` / `sq_drain_ptr` / `tlb_walk_done` / `mb_free_count` | **0** | **F-7 confirmed** — orphan status inputs |
| PSQ §3.5 gate vs §3.5 bullets vs §3.6 | gate `allocated ∧ allValid ∧ ¬has_exception ∧ (...)`; bullets pop `has_exception`/`sc_failed`/`vec_inactive`; §3.6 "barrier born `addrValid=False`" vs §3.1 "`write_addr` sets `ctrl.addrValid`" | **H1 confirmed in all three classes + the compounding contradiction** |
| VectorLSQ §2 `SEGMENT(nf)` row | `(nf+1) × (VLEN / EEW)` per uop, vs `MaxFlowNum = VLEN/8` (Block §2.1) | **H2 / F-6 confirmed** |
| `reg_offset` in MergeBuffer | **0 occurrences** | **F-6(b) confirmed** |
| `VecLSQUop` payload (Block §3.5(a)) | has `vma`/`vta` (policy bits) but **no mask value field** | **F-9 confirmed** |
| Block §2.2 `MergeBufferSize` | present: 16 parity / 8 scaled, with organization column | **F-10's "no source" half is wrong** |
| Block §3.1 inbound rows | `snoop_resp` present, **`snoop_inv` and `translate_result` absent** | **F-25 confirmed** |
| PSQ §3.7 | contains abandoned reasoning verbatim ("…this is acceptable… **no** — a canceled store's PA request must never have been issued…") | **F-38 confirmed** |
| VectorLSQ §1.1 `accept_vec_uop` bound | `≤ VLoadPorts+1 / cycle`, on a port that also accepts **store** uops | **F-45 confirmed** |
| Block §2.3 `FlowIssueRate` | "flows issued into the **load** pipeline per cycle" — reused in VectorLSQ §3.5 #2 for the VStd store-data loop | **F-46 confirmed** |
| Block §2.3 `DependentBroadcastWidth` | still described as "dependents-broadcast rate limit" | **M9 confirmed** |

---

## 1. Verdict roll-up

| Review | Items | ACCEPT | ACCEPT-IN-PART | REJECT | Status (not a defect) |
|---|---|---|---|---|---|
| A | 28 (H×3, M×13, L×12) | **26** | 2 (L5, L7) | 0 | 1 (L12) |
| B | 56 (F-1…F-56) | **53** | 1 (F-10) | **1 (F-55)** | 1 (F-56) |
| **Total** | **84** | **79** | **3** | **1** | **2** |

**Headline.** Both reviews are substantially correct. I accept **79 of 84 findings**. The
single rejection (F-55) is a measurement error in Review B. The three part-accepts are cases
where the concern is real but the wording over-states it.

**The most important finding in either review is F-3**, and Review A missed it entirely
(its scorecard gives LRQ only "B+ (M12) … cause table complete"). F-3 is a one-operator
defect that makes the StoreSet predictor inert — reproducing, at specification level,
precisely the "predictor correct but no net effect" failure mode that the whole
V2-F1…V2-F4 programme exists to eliminate, and that the currently-specified tests would not
catch. It was introduced by my own edit in this session. I own it.

**Second is H1** (PSQ drain gate): three slot classes that can deadlock the write engine.
Confirmed in all three classes, plus a fourth, unreported contradiction between PSQ §3.1
(`write_addr` sets `addrValid`) and §3.6 (barrier born `addrValid=False`).

---

## 2. Where the two reviews conflict — resolved

| # | Conflict | Resolution |
|---|---|---|
| 1 | **CRLF.** A §1: "CRLF check (all 15 clean, 0 CR bytes)". B F-55: "all 15 files are 100 % CRLF". | **A is correct.** Measured: all 15 files **and** the template have `CRLF = 0` and `CR = 0`. F-55 is **REJECTED**. (B's secondary point — that the "CRLF = 0" rule was written for `pymtl3/**` and should be scoped there — is reasonable and is accepted as an editorial clarification, F-55b.) |
| 2 | **LRQ severity.** A rates LRQ B+ and misses the `C_MA` operator entirely; B rates it a blocking F-3. | **B is correct.** See §4.1 F-3. |
| 3 | **`MergeBufferSize` provenance.** B F-10 says it has no source. | Block §2.2 line 109 defines it (16 / 8, with organization). That half of F-10 is **wrong**. The other half (VLEN > 128 capacity tension) is valid. |
| 4 | **Coverage complement.** A found M13 (DTLB addendum), M7 (violation loser), M8 (STD guarantee), L9 (mask deviation) — none appear in B. B found F-3, F-20, F-21, F-50, F-55-class detail — none appear in A. | Both reviews are needed; neither subsumes the other. The union is the working list. |

---

## 3. Review A — item-by-item

### 3.1 HIGH

**H1 — PSQ drain-eligibility gate contradicts its own no-op-pop rules.** **ACCEPT** (all three classes + the compounding point).

Verified verbatim. PSQ §3.5 gate is `allocated ∧ allValid ∧ ¬has_exception ∧ (is_sc ? … : committed)`;
the same section's bullets then no-op-pop `has_exception`, `sc_failed`, `vec_inactive`, and
`barrier`. Per class:

1. `has_exception` — §3.4 sets `committed` **regardless of `has_exception`**, so a faulted store
   *does* become `committed`; but the gate requires `¬has_exception`, so it is never eligible.
   Faulted store HOL-blocks the drain forever. Real deadlock.
2. `vec_inactive` — §2 declares it "born transparent (ready-frontier and drain)", but `allValid`
   requires `addrValid ∧ dataValid`, and StoreUnit §3.5 #2 delivers no STD for masked-off flows.
   `dataValid` never sets ⇒ `committed` never sets ⇒ never popped. Real deadlock.
3. `barrier` — no STD ever arrives ⇒ `dataValid` never sets ⇒ `committed` never sets ⇒ the
   "no-op pop once committed" rule is unreachable. Real deadlock.
4. **Compounding (confirmed):** §3.1 "`write_addr` sets `ctrl.addrValid`" vs §3.6 "a barrier slot
   is born `addrValid=False`". As written the §3.1 sentence makes barriers frontier-transparent
   at birth, destroying the ADR-0041 hold.

**Fix (I prefer a two-level split over the review's flat disjunction, because "eligible" is
being asked to mean two different things):**

```
pop_eligible(i) = allocated ∧ ( committed
                              ∨ has_exception
                              ∨ vec_inactive
                              ∨ (barrier ∧ barrier_processed) )
issue_vs_noop(i) = if (has_exception ∨ sc_failed ∨ vec_inactive ∨ barrier) then NO-OP_POP
                   else ISSUE dcache_store_pa_req
```

plus: (a) §3.1 carve-out — `write_addr(barrier=True)` does **not** set `addrValid`;
(b) §3.1 — a `vec_inactive` slot is born `addrValid = dataValid = True` (it is *resolved*, not
*pending*); (c) §3.4 — placeholder/exception slots become `committed` on retirement without
`allValid`. Add `test_drain_deadlock.py` covering all three classes at head-of-line.

**H2 — SEGMENT flow-count violates `MaxFlowNum` and the one-register writeback contract.** **ACCEPT** (all four sub-claims).

Verified: VectorLSQ §2 `SEGMENT(nf)` = `(nf+1) × (VLEN/EEW)` per uop; Block §2.1
`MaxFlowNum = VLEN/8`. At VLEN=128, EEW=8, nf=1 ⇒ 32 > 16 — a **legal** RVV configuration trips
a hard raise at `accept_vec_uop` (§3.1 #1). Also breaks E4b (one `create_vec_load` writes one
VLEN-bit register, but a segment writes `nf+1`), and **silently contradicts plan-set §0.5.3**
(decode splits ×`(nf+1)`), which per spec-set §0 authority order should have gone to plan-set
§7 first. `test_mode_segment.py` as specified would encode the contradiction.

**Fix** (as the review proposes, plus the escalation): per-uop `flowNum = VLEN/EEW`; field index
`f` derived from `uopIdx`; address `base + (e×(nf+1)+f)×(EEW/8)`; `elem_idx_inside_vd = e×(EEW/8)`;
Block §3.5(a) gains the field-index derivation and per-uop `vl`/`vstart` slicing (see M4).
**Requires a plan-set §7 revision entry** — this is an authority-order breach, not just a typo.

**H3 — MDP `sq_idx` conflates VSQ-virtual and PSQ-physical spaces.** **ACCEPT** (with a note that the intended space is recoverable).

Verified the mixed usage: VSQ `enq_alloc` returns `virtual_pos`; StoreUnit names the identifier
`sq_phys_idx` on `execute_store_addr`/`write_addr`/`write_data`; StoreSet's ports are keyed on
plain `sq_idx`; and both consumers (LoadUnit §3.3 `is_after(st_addr_ready_ptr, ss_dep.sq_idx) ∨
st_addr_ready_vec[ss_dep.sq_idx]`, LRQ §3.2 `C_MA`) compare against **PSQ physical** frontiers.
The divergence is real as soon as any `req_num > 1` entry exists — i.e. any vector store.

**Note on severity:** the *intent* is almost certainly physical throughout — VectorLSQ §3.1 #3
builds its `flow_map` from the `phys_start` that VSQ `enq_alloc` returns, and every consumer is
physical. So this is a **naming/statement defect, not a wrong computation** — which is exactly
why it is dangerous: it will be implemented inconsistently by different authors.

**Fix:** pin StoreSet's key space to the PSQ **physical** start (`phys_start`, already available
at dispatch from the VSQ return). Concretely: (a) rename StoreSet's `sq_idx` → `sq_phys_idx`
throughout (also resolves F-2 and part of F-32); (b) one normative sentence in Block §3.1
and §5 stating that **every** `sq_idx` crossing a spec boundary outside VSQ is physical; (c) define
the W13-row-8 squash boundary as a physical boundary sourced from VSQ's restored `redirect_ptr`.

### 3.2 MEDIUM

| ID | Verdict | Response |
|---|---|---|
| **M1** I4 lacks the SC release carve-out | **ACCEPT** | PSQ §3.5 drains an SC at ROB-head `sc_released`, before retirement; Block §0 I4 says "no store leaves the LSQ before commit". The invariant as stated is false. Add the carve-out to I4 and to every D1-R2 restatement. (= F-8) |
| **M2** position-space conversions unspecified | **ACCEPT** | Both halves real. (a) VLQ §3.5 asserts `retire_pos < deq_ptr_after_this_pass` where `retire_pos` is instruction-granular and `deq_ptr` is flow-granular (VLQ entries are per-flow in v2). (b) `cancel_after(boundary_pos)`'s space is never defined and no spec says who translates a ROB/IEW redirect into VLQ flow positions and VSQ virtual positions. v1 leaned on 1:1 entries; v2 cannot. Fix: state `retire_pos` is in the receiving queue's extended, never-wrapped position space (Block §3.1 annex), and name the parent as the translator in §3.2. (= F-16) |
| **M3** StoreSet constants: no Block §2 home, two constants valueless | **ACCEPT** | Verified: `SSITEntries=1024` / `LFSTEntries=64` / `storeList = SQSize-class` are local; no Block §2.7 exists; `StoreSetClearThreshold` has **no value** anywhere; `SQSize` is a v1 parameter Block §8 **deletes**. This fails spec-set §0's Numbers rule and its own grep-audit acceptance test. Fix: new Block §2.7 predictor-parameter table (SSIT/LFST sizes, `StoreSetEnable`/`LFSTEnable`, `StoreSetClearThreshold`, `strictResetPeriod`), then re-run the I2 grep audit. **Correction to the finding:** `strictResetPeriod = 8192` *is* given a value and labelled ASSUMED in StoreSet §5 — only `StoreSetClearThreshold` is valueless. |
| **M4** `vl`/`vstart` undefined for multi-uop (LMUL>1) | **ACCEPT** | Block §3.5(a) #4's own wording ("`vl ≤ LMUL × VLEN/SEW` (VLMAX of the uop)") is the *instruction's* VLMAX mislabelled as the uop's. VectorLSQ §2 participation and MergeBuffer §3.2 both read `e` as uop-local. For LMUL=2 with `vstart=5`, uop 2's local elements 0..3 map to global 4..7 and the local test mis-skips. Fix: decode pre-slices `vl`/`vstart` per uop (V9/V14 already put the split in decode) and say so explicitly in §3.5(a) #4 and in VectorLSQ §2 / MergeBuffer §3.2. |
| **M5** indexed-mode index-operand delivery unspecified | **ACCEPT** | `base + index_operand[e]` with no count, width, or chunking; Block §3.5(a) has no index-operand field at all. With data EEW ≠ index width, one uop needs up to `MaxFlowNum × indexEEW` bits — more than one register chunk. `test_mode_indexed.py` is unauthorable as written. (= F-13, which sharpens this by pointing out that TI §3's stub *does* carry `index_data` at execute time — the harness spec has the answer the DUT spec lacks.) |
| **M6** TI stub signatures contradict the block specs; E4 issue ports absent from Block §3 | **ACCEPT** (all three) | (a) TI §3 `execute_vec_load(lsq_idx_start, base_vaddr, index_data, tid, …)` vs VectorLSQ §1.1 `execute_vec_load(tid, rob_idx, old_vd)` — different shape *and* different operand-timing model. (b) `execute_vec_store_addr` (parent W2, TI §3) vs `execute_vec_store` (VectorLSQ §1.1). (c) Verified: Block §3.1's frozen-port table contains **no** vector execute port. Fix: add the two issue-side ports to Block §3.5 with canonical signatures, and make TI §3 mirror them. |
| **M7** parent violation-loser disposition contradicts itself | **ACCEPT** | §3.5 "a second violation before `violation_ack` is dropped (v1 rule)" vs W9 "re-asserts next cycle (sticky state, not dropped)". A held RAR loser is simultaneously both. Fix (as proposed): the held loser asserts as soon as the sticky register frees; the v1 drop rule applies only to *newly detected* violations while sticky. |
| **M8** PSQ commit scan relies on an unstated "STD always delivered" invariant | **ACCEPT** | §3.4 asserts "a retired-but-incomplete store cannot happen", which holds only if faulted stores still receive STD. Neither StoreUnit §3.2 #4 nor PSQ says so. Fix: state it normatively in StoreUnit §3.2 #4, add to `test_sta_miss_fault.py` and `test_commit_scan.py`. **This is a genuinely useful find that B missed.** |
| **M9** stale "dependents broadcast" wording | **ACCEPT** | Verified: parent W14 still says "dependents broadcast (v1 mechanism retained, `DependentBroadcastWidth` rate limit)" and Block §2.3 still describes `DependentBroadcastWidth` as "dependents-broadcast rate limit". StoreSetCL §7 **retires** the dependents model in favour of `ss_dep` + `C_MA` + `mdp_wakeup`. Fix: three texts — parent W14, Block §2.3's gloss, and (if named) the parent §3.5 prose. The parameter now bounds only `mdp_wakeup` payloads. |
| **M10** LoadUnit §0 stale about Block §6 | **ACCEPT** | Block §6.1 as delivered already matches (query bundle at s2, responses at s3). Note: I patched Block §6.1 into that state earlier in this session, so the note became stale *after* it was written. Drop the "and Block §6's scalar-load walk" half and the cutover-gate item. (= F-27) |
| **M11** frozen-v1 surface not self-contained after cutover | **ACCEPT** (scope decision required) | Real: `LSQExecuteRespBundle` field lists and `FaultInfo` (ADR 0039) live only in v1 documents that Block §8 deletes. Recommendation: **exempt the v1 interface chapter from deletion** rather than duplicating it into a Block §3 annex — duplication creates a second copy to drift, whereas the exemption keeps one source. Either way the "reader needs no v1 spec" claim must be qualified. |
| **M12** LoadUnit instantiation model ambiguous; `VLoadPorts`+1 unexplained | **ACCEPT** | LoadUnit §1 says "`LoadPorts` scalar instances **plus** the vector-flow path", while §1.0 makes vector flows priority-3 *competitors for the same instances*. The two readings give different LRQ `enqueue` bounds (≤ `LoadPorts` vs ≤ `LoadPorts + VLoadPorts`). Fix: state the model (I recommend **shared instances**, making `VLoadPorts` a dispatch/issue admission rate and keeping LRQ's bound at `LoadPorts`), and replace VectorLSQ §1.1's `VLoadPorts+1` with `LoadInsertPorts`/`StoreInsertPorts`-derived bounds (see F-45). |
| **M13** DTLBProbeCL memoryType addendum missing | **ACCEPT** | Re-verified: `DTLBProbeCL_SubBlock_Spec.md` has **zero** occurrences of `memory_type`, `memoryType`, `LSQv2`. The E2 producer side — the three-way `translate_result` encoding with `memory_type`, the probe mechanics, and the skip hook — has no normative home. Blocks Batch MEM. Fix: write the addendum into the v1 DTLB spec (no `LSQv2_` prefix, per the S3 ruling). **A found this and B did not.** |

### 3.3 LOW

| ID | Verdict | Response |
|---|---|---|
| **L1** inventory numbering mismatch | **ACCEPT** | Cosmetic; align Block §4 to spec-set §1 (LoadUnit=9, VSQ=10, PSQ=11). (= F-24) |
| **L2** RAW §1 lacks the template's "CallerIfcCL Outputs" heading | **ACCEPT** | Letter-not-spirit; align the heading. |
| **L3** RAW §1.1 `sq_alloc` never consumed | **ACCEPT** | Age comparison is by `rob_idx` (I13). Delete the field. |
| **L4** Block §2.6 `VLQSize ≥ MaxFlowNum` rationale wrong | **ACCEPT** | VLQ §3.1 #2 shows physical wrap is legal and handled by extended arithmetic. Keep the constraint, replace the reason with "a maximal uop's reservation must be allocatable without a mid-uop admission failure". |
| **L5** PSQ §2 `size` note garbled; frontier names misaligned | **ACCEPT-IN-PART** | The garbling is real. The name-misalignment half is weaker than stated: PSQ §3.8 does export ready frontiers, and LRQ §1.2 lists them — the gap is that PSQ §1.2/§3.8 does not use the names `st_addr_ready_vec` / `st_data_ready_vec` that LoadUnit §1.3 and LRQ §1.2 consume. Fix: one canonical name set in Block §2/§3, referenced by all three. |
| **L6** TI §4 #5 reads as if NC loads inherently replay | **ACCEPT** | Reword to "when an NC load does replay, its re-issue is visible at the responder". |
| **L7** I11 verbatim sentence | **ACCEPT-IN-PART** | Substance everywhere, verbatim nowhere. Accept as noted; I will fix the verbatim placement as part of F-51/F-52 rather than treat it as its own defect. |
| **L8** parent §2 lacks the "committed redirect register"; §3.2 order 3 duplicates VSQ §3.3 | **ACCEPT** | Verified: the parent has **zero** textual occurrences of `rob_head`; the redirect register that LoadUnit §1.1 and StoreUnit §1.1 kill filters read has no owner, publisher, or timing. Fix: publish it in parent §2 + a W-row, and make VSQ §3.3's `redirect_ptr` route authoritative for the PSQ clean. (Overlaps F-12.) |
| **L9** unrecorded deviation: mask not carried on the LQ entry (plan §0.7 / V15) | **ACCEPT** | Functionally equivalent (mask rides the flow/uop record and `vec_replay`); the authority-order breach is real. Back-annotate to plan-set §7. |
| **L10** Block §1 points to "§3 of the LRQ spec" for the cause set; it lives in §0/§3.2 | **ACCEPT** | Verified — LRQ §0 line 18 carries the locked cause set. Pointer fix. |
| **L11** Numbers rule over-broad for behavioral latencies | **ACCEPT** | Agreed and worth doing: narrow spec-set §0's rule to *configuration* constants, or add a Block §2.7 behavioral-latency table. XS-algorithm latencies (`num_w_delay` 1/2, RAW P0–P3, RAR 2-cycle detect, 3/4-cycle recovery) sensibly live in their owning specs. |
| **L12** no `pymtl3/o3-block-tests/LSQv2_*/` yet | **ACCEPT (status, not defect)** | Consistent with plan-set R10 ("Next: Batch-1 block tests"). By I8's strict letter the set is "drafted"; I accept that characterisation and will not claim "authored" until Batch-1 lands. (= F-56) |

---

## 4. Review B — item-by-item

### 4.1 HIGH (F-1…F-7)

**F-1 — frozen execute ports do not carry the v2 fields.** **ACCEPT.** Verified: Block §3.1
`execute_load (lq_idx, vaddr, tid, squashed, predicated, cluster_id, iq_local_id)` vs LoadUnit §1.1
`(tid, rob_idx, sre_id, pc, lq_idx, sq_snap, vaddr_operands, size, is_lr, is_amo_half,
strictly_ordered, aq_class, ss_dep{…}, …)`. `rob_idx` (I13), `sre_id` (I13/ADR 0042), `sq_snap`
(strict mode) and `ss_dep` (MDP) are all v2-new. Since plan-set §1.4 lists both execute ports as
frozen, **this needs a plan-set §7 entry and an ADR** before the Block §3.1 table is amended.
Gate 1.

**F-2 — `sq_idx` virtual/physical conflation.** **ACCEPT.** Same defect as H3, plus the
intra-StoreUnit split (`sq_phys_idx` on the data path vs `sq_idx` on the StoreSet/ready-event
rows). Fix with H3's rename + the Block §3.1 normative sentence.

**F-3 — LRQ `C_MA` wake: `∨` should be `∧`.** **ACCEPT — and it is my error.** Verified LRQ §3.2
line 91 reads:

```
is_after(st_addr_ready_ptr, block_ref) ∨ (¬strict ∨ st_addr_ready_vec[block_ref])
                                        ∨ mdp_wakeup-hit ∨ sq_empty
```

For every **non-strict** entry the second disjunct is `¬strict` = True, so the wake fires
immediately and unconditionally: a non-strict `C_MA` entry never waits for its predicted store.
MDP is inert for the entire non-strict population — reproducing, at spec level, exactly the
"predictor correct but inert" defect the V2-F1…F4 programme exists to fix, and which the
currently-specified tests would not catch (they assert the predictor's *prediction*, not the
*wait*). Introduced by my `fix_strict_mode2.py` edit in this session; I own it.

**The finding is also understated**: the strict half is wrong too. As written, strict uses
`st_addr_ready_vec[block_ref]` where `block_ref` for a strict entry is the load's **own**
`sq_snap` — which is not a store position and carries no meaning. A strict entry must wait for
the whole older-store frontier to cover its `sq_snap`. Corrected form:

```
C_MA wake = ( ¬strict ∧ ( is_after(st_addr_ready_ptr, block_ref)
                          ∨ st_addr_ready_vec[block_ref]
                          ∨ mdp_wakeup-hit ) )
         ∨ (  strict  ∧ is_not_before(st_addr_ready_ptr, uop.sq_snap) )
         ∨ sq_empty
```

**Test added to the obligation set:** `test_mdp_wait_is_real.py` — a non-strict `C_MA` entry
must **not** re-issue before its predicted store's address is ready, and a strict entry must not
re-issue before the frontier covers `sq_snap`. Without this the whole StoreSet acceptance
target (StoreSetCL §3.6) is unverifiable. Gate 1.

**F-4 — vector execute ports not in Block §3; signatures conflict.** **ACCEPT.** = M6(b)+M6(c).
Verified: no vector execute row in Block §3.1; `execute_vec_store_addr` vs `execute_vec_store`.

**F-5 — E4c per-flow vs per-uop `vs_value`.** **ACCEPT.** StoreUnit §1.1 declares
`execute_store_data` vector = `(tid, uop_id, vs_value, flow_map)` (a whole-register payload per
uop) while PSQ §3.2 and V12/E4c specify delivery **per flow, ≤ 64 bit per flow**. These are two
different designs. **This is a design fork, not an editorial fix** — it needs a plan-set §7 entry.
My recommendation: keep the port per-uop (`vs_value` arrives once) and make the *delivery* into
PSQ per-flow at `VStoreDataPorts`, with `flow_map` giving `flow k ↦ sq_phys_idx`; state the
pacing explicitly (see F-46).

**F-6 — SEGMENT capacity + merge-buffer `reg_offset`.** **ACCEPT.** = H2, plus (b): verified
`reg_offset` has **zero** occurrences in MergeBuffer, although spec-set card 14 and plan §0.5.1
require it and Block §3.5(a)'s "Flow" concept line already names it. Segment assembly is
currently homeless.

**F-7 — orphan status inputs.** **ACCEPT.** Verified: the parent spec has **zero** occurrences
of `rob_head`, `sq_drain_ptr`, `tlb_walk_done`, `mb_free_count`, while LRQ §1.2 names all four
as "PSQ" / "Commit-side status (parent)" / "DTLB-side status (parent-routed)". Fix: add a
parent §1.4 status-publication table naming producer, space, and timing for each; children cite it.
Gate 1.

### 4.2 MEDIUM (F-8…F-23)

| ID | Verdict | Response |
|---|---|---|
| **F-8** I4 lacks the SC release carve-out | **ACCEPT** | = M1. |
| **F-9** mask not in `VecLSQUop` | **ACCEPT** | Verified: `VecLSQUop` carries `vma`/`vta` (policy bits) but no mask **value**. MergeBuffer's `flow_data(…, mask, …)` carries a per-flow mask at *arrival*, but VectorLSQ needs it at *issue* time to decide `vec_inactive` (PSQ §2). The mask vector has no transport. Fix: add the mask operand to the vector execute port (combine with F-13/F-4) and reference it from Block §3.5(a). Gate 2. |
| **F-10** capacity constraints unsatisfiable above VLEN=128; `MergeBufferSize` has no source | **ACCEPT-IN-PART** | **Wrong half:** `MergeBufferSize` **is** sourced — Block §2.2 line 109 (16 parity / 8 scaled, with organization). **Right half:** V13 (XS sizes verbatim) and V6 (VLEN-configurable) are in tension: at VLEN=512, `MaxFlowNum = 64` ≥ `PSQSize = 64`, so one maximal vector store fills the PSQ; with post-commit in-order drain that is a dispatch stall, not a slowdown. "Unsatisfiable" over-states it (the parity config is VLEN=128), but the constraint must be stated. Fix: either bound supported VLEN in Block §2.1, or make `PSQSize`/`VLQSize` functions of `MaxFlowNum`. |
| **F-11** StoreSet params not in Block §2; `StoreSetClearThreshold` valueless | **ACCEPT** | = M3 (including the correction that `strictResetPeriod = 8192` *is* recorded). |
| **F-12** parent wiring omits the read mesh, the snoop route, and two children | **ACCEPT** | Verified there is no E1/snoop W-row and no combinational-read table; the squash fan-out names 9 of 11 children. Also: the "committed redirect register" that LoadUnit §1.1 / StoreUnit §1.1 read has no publisher (see L8). Fix: add the snoop W-row, a §1.4 read-mesh table, LoadUnit/StoreUnit rows to §3.2 (or state that the pipelines self-flush via the redirect register and name its publisher + timing). |
| **F-13** indexed-mode address operands have no delivery path | **ACCEPT** | = M5, sharpened by the observation that TI §3's stub *does* carry `index_data` at execute time — the harness spec has the answer the DUT spec lacks. Fix: put address/index operands on the execute-side vector ports (combine with F-4/F-9); dispatch carries only what the range reservation needs. |
| **F-14** two soundness arguments over-claim | **ACCEPT** (both) | (a) The XS citation is wrong — XS registers at **s2**, not s3; the real justification is v2's own s2/s3 split and must be stated that way. (b) `willRevoke` is same-cycle only and `match[i] = need_check[i] ∧ …` does not re-check `allocated`, so a revoke landing during P1–P3 can still fire a nuke — the guarantee as stated is false. Outcome is benign (conservative squash of an already-replaying load, with I13 SRE epochs cancelling a stale anchor). **I prefer re-checking `allocated` at P3** over merely softening the sentence: it is cheap and makes the claim true rather than merely honest. |
| **F-15** LRQ §1.2 vs §5 contradict each other on spurious wakes | **ACCEPT** | §1.2 "every wake may be spurious" vs §5 "a false wake **cannot happen by construction**". With per-slot vector disjuncts and the `mdp_wakeup` event disjunct in §3.2's `C_MA`/`C_FF` rows, §5's claim is false. Fix: keep §1.2 as the single normative rule, delete "cannot happen by construction", and state that XS's cancel scoreboard is unnecessary *because* a spurious wake costs one round-trip. |
| **F-16** `retire_pos` index space never defined | **ACCEPT** | = M2(a). Fix: state in Block §3.1 (repeated in VLQ §3.5 and VSQ §3.2) that `retire_pos` is in the receiving queue's extended, never-wrapped position space, or give the conversion. VLQ's use is a **hard raise** in a normal path, so this is not cosmetic. |
| **F-17** address-generation ownership stated three ways | **ACCEPT** | LoadUnit §3.1 #1 "compute `vaddr` … (the AGU role, v1 parity)" vs StoreUnit §3.1 #1 "the LSQ does not compute the EA — the AddressCalcFU does" — self-contradictory within one sentence. Both §1.1s also rename the frozen arg to `vaddr_operands`. VectorLSQ §3.4 correctly computes addresses (plan §0.5.6: XS has no AGU; element addresses are formed in the pipelines). Fix: scalar accesses **arrive** with a computed `vaddr`; only vector flows get address arithmetic, in VectorLSQ; restore the frozen arg name. |
| **F-18** two v1 execute-time fast paths silently dropped | **ACCEPT** | Verified: Block §3.1 keeps `squashed` and `predicated`; LoadUnit §1.1's payload omits both; §7 does not mention them; StoreUnit keeps `squashed=True` dropping. Set is internally inconsistent. Per spec-set I7 nothing may be "new" without saying what it retires. Fix: add the two rows to LoadUnit §3.4 preserving the v1 combinational bypass (lazy-squash + predicated-false), or record the retirement in §7 and drop the args from Block §3.1. |
| **F-19** VectorLSQ uop table unbounded; `flow_map` lifetime contradictory | **ACCEPT** | `uops[rob_idx]` with no capacity parameter, no Block §2 reference, no admission rule — and template checklist 13 bars unbounded state. Separately §3.3 #4 frees the record at loop end while §5 says the `flow_map` travels with the uop to the VStd trigger, and STD is order-independent vs STA (ADR 0027). Fix: bound the table with a Block §2 parameter; keep the record until **both** halves are delivered, or state that `flow_map` is re-derivable as `phys_start + k` and delete the "travels with the uop" wording. I prefer the re-derivable form — it removes the lifetime problem entirely. |
| **F-20** LRQ drops 8 of XS's 13 `vecReplay` fields without dispositioning them | **ACCEPT** | `isLastElem` is correctly dropped (spec-set card 13: XS leaves it `DontCare`). But `reg_offset` is required by card 14 / plan §0.5.1 (see F-6), and `is128bit`/`alignedType` distinguish the whole-chunk case that LoadUnit §3.7 splices. Fix: a one-line table in LRQ §5 mapping all 13 XS fields → kept / renamed / dropped-with-reason. |
| **F-21** replay-cause priority reorders a deadlock-sensitive XS encoding without recording it | **ACCEPT** | Verified: LRQ §0 encodes `C_FF=0, C_TM=1, C_MA=2, C_ST=3, C_SMF=4, C_SO=5, C_RAR=6, C_RAW=7`; LoadUnit §3.4 gives `C_TM > C_SO > C_ST > C_MA > C_RAW > C_RAR > C_FF > C_SMF`. Two orderings, neither recorded as a deviation. XS §9.1 warns its encoding is priority-ordered and must not be rearranged. The reorder is probably safe (LRQ §3.6's liveness argument is per-cause and order-independent; XS's warning concerns the port-contention causes `C_UNCACHE`/`C_DM`/`C_BC`, which v2 drops) — but "probably safe" must become "argued". Fix: one deviation note in LRQ §0, plus note the extra-round-trip cost when `C_SMF` (the slowest wake) co-occurs with a space cause. |
| **F-22** unbounded single-pass walks never costed for hardware | **ACCEPT** | Six structures (VLQ §3.3, PSQ §3.8 ×2, VSQ §3.2, StoreSetCL §3.4, RAW §3.3 P1, RAR §3.2). Each names the XS bound it drops — good discipline — but none states the hardware consequence, so an RTL reader cannot tell whether the CL form or XS's bound is the timing contract. Fix: one shared note (Block §9, referenced from each §5) giving the HW replacement bound per walk and stating that the single-pass form is a simulation simplification, **not** a timing claim. |
| **F-23** forwarding byte-mask coordinate space undefined; slot widths disagree | **ACCEPT** | Block §2.1 gives `ByteMaskW = VLENB` (128-bit mask at VLEN=128) over `ElemDataW = 64` (8 B/flow); PSQ §3.3 computes `overlap = (Q.mask ∧ slot.mask) ≠ 0` and assembles "by byte rotation against Q's offset" with no stated coordinate space; LoadUnit §1.2 / MergeBuffer §2 use a third space. Not synthesizable, and it is on the load's s2→s3 critical path. Fix: define **one** space — byte offset within the 64 B line (the PA is known at both the load's s2 and STA s1) — in Block §2/PSQ §1, with LoadUnit/MergeBuffer referencing it. Remove the ellipsis in PSQ §2's `size` row. Should not wait for Gate 5 if any RTL reading is planned. |

### 4.3 LOW (F-24…F-56)

| ID | Verdict | Response |
|---|---|---|
| **F-24** inventory numbering | **ACCEPT** | = L1. |
| **F-25** `snoop_inv` / `translate_result` missing from the frozen-ports table | **ACCEPT** | Verified — §3.1 lists `snoop_resp` (outbound) and `translate_req` (outbound) but neither inbound half, although §3.2/§3.3 are *about* them. Template §1 requires a completeness sweep. |
| **F-26** §3.5(a) #2 assertion cannot hold for stores | **ACCEPT** | VSQ §0/§3.1 allocate **one** virtual entry with `req_num = numLsElem` physical slots (verified), so `lsqIdxEnd − lsqIdxStart == numLsElem` is false in virtual space. Fix: state the space per load/store; for stores assert `phys_end − phys_start == numLsElem` **and** `virtual_end − virtual_start == 1`. |
| **F-27** LoadUnit §0 mis-cites Block §6 | **ACCEPT** | = M10. |
| **F-28** LoadUnit §3.6 #2 wording implies a second s3 register | **ACCEPT** | The mechanism works via `hold.park`; §2 has one `s3_l` per instance. Wording fix. |
| **F-29** StoreUnit §1.1 lacks the vector store-address bundle row | **ACCEPT** | The bundle VectorLSQ §1.2 emits and StoreUnit §1.0 arbitration row 2 accepts has no §1 row. |
| **F-30** STA response router not in Block §3; "ready events" row duplicates the PSQ frontier | **ACCEPT** | Both halves. The `accept`/`nack(tlb_miss)`/`fault` router (v1's `fu_nack`) is undocumented at the block surface, and the ready-events row restates a mechanism that §3.3 #2 / §3.5 #4 say is PSQ-frontier-only. |
| **F-31** three dangling "#22" references in MergeBuffer | **ACCEPT** | Confirmed (3 matches). Leftover task-tracker state; breaks self-containedness. Remove. |
| **F-32** `updateLFST` does not update the LFST — misnomer | **ACCEPT** | XS's port of the same name does update it (§11.1). A port named `updateLFST` that must not update the LFST is a maintenance trap at exactly the place the spec is fixing one. Rename to `mark_store_addr_ready` and record the XS name in §7. Good catch. |
| **F-33** LFST entry width deviates from XS's "64 组 × 2 位" | **ACCEPT** | The wider entry is functionally necessary (it must name the producer for `ss_dep.sq_idx` and support §2 invariant #1), but the deviation and its area cost are unrecorded. Record in §5. |
| **F-34** SSID allocation policy is implementation-defined, breaking det=1 | **ACCEPT** | Different policies give different SSID collisions ⇒ different predictions and cycle counts ⇒ det=1 (I6) is not reproducible across implementations. Fix **one** policy as normative — I choose **lowest-free index**, which is deterministic and cheapest to model. |
| **F-35** `clearCounter`/`strictCounter` increments absent from §3.1 | **ACCEPT** | They appear only in the §2 table and a parenthetical in §3.2 #5; §3.1, which describes `alloc_store`, never mentions them. Move into §3.1's step list. |
| **F-36** PSQ `allocated` implies a write port VSQ does not have; `retired_ptr` read unlisted | **ACCEPT** | `allocated` is derivable (`allocated[i] ⇔ i ∈ [deq_ptr, phys_enq_ptr)`) — say that instead of implying a write port. Likewise list the `retired_ptr` read that §3.4's "re-examined every cycle" depends on. |
| **F-37** RAR / LQSupport local constants not in Block §2 | **ACCEPT** | RAR's `2 ×` margin; LQSupport's free width 4, `num_read/num_write = 3`, `numWBank = 8`, `num_w_delay` 1/2. Belong in the new Block §2.7 (F-11) — or, per L11, in a behavioral-latency sub-table. |
| **F-38** abandoned reasoning left in PSQ §3.7 | **ACCEPT** | Verified verbatim: "…this is acceptable because the canceled store never became visible-ordered… **no** — a canceled store's PA request must never have been issued…". The final assert is correct; delete the abandoned chain. |
| **F-39** RAR NC-exemption justification self-contradictory | **ACCEPT** | Only the *stated reason* is wrong ("no future older-load query will match it" — an exact-key older load to the same NC address matches too, not just collisions). Behaviour is XS-faithful and conservatively safe. Replace with the "preset `released` makes an NC entry matchable by an older same-key query ⇒ conservative benign `flushAfter`" statement. |
| **F-40** RAR §3.4 mislabels XS's CSR as a config flag | **ACCEPT** | XS gates `ldld_vio_check_enable` through a CSR; §5 correctly records v2's choice as construction-time config. Align §3.4's description of XS. |
| **F-41** `bc_free_sq_entries = min(VSQ virtual-free, PSQ physical-free)` mixes units | **ACCEPT** | A vector store needs 1 virtual **and** `req_num` physical, so the min is not a usable admission bound for Dispatch. Fix: export both counts (or export virtual-free plus a "largest `req_num` allocatable" figure). |
| **F-42** parent `LQ_SQ_R` never entered; no FSM table; VSQ recovery ack dangling | **ACCEPT** | `state_recovery[tid] ∈ {None, LQ_R, SQ_R, LQ_SQ_R}` but only the serial `LQ_R → SQ_R` path is described; no transition table, no same-cycle priority, no reset statement. VSQ §3.3 step 4 "waits for its ack to leave recovery" names an ack that exists in neither VSQ §1.2 nor PSQ §1.1. Fix: add the transition table (template checklist 8) and either define the ack or remove the step. |
| **F-43** spec-set still marked PLANNED (S3) / Q9 = HOLD | **ACCEPT** | Re-verified: header says "**Status:** PLANNED (S3)… Authoring not started (Q9 = HOLD)"; §8 ends at S3; Block §3.7 and §3 cite "spec-set S3". **Note:** a status patch was applied earlier in this session and has since been reverted externally — it must be re-applied. Fix: bump to S4 with an R10-equivalent row, resolve Q9 to RESOLVED, update the two authority-order citations. |
| **F-44** Block §6.1 "VectorLoadQueue" typo | **ACCEPT** | Block is *Virtual*LoadQueue everywhere else (§4 row 5, filename, VLQ §0). Fix — it is in the first flow a newcomer reads. |
| **F-45** VectorLSQ §1.1 `VLoadPorts+1` unexplained; a load-port param bounds a store uop | **ACCEPT** | Verified: `accept_vec_uop` bound is `≤ VLoadPorts+1 / cycle` on a port whose payload includes `is_load`. Fix: use `LoadInsertPorts`/`StoreInsertPorts` or a named vector dispatch width. |
| **F-46** VStd loop paced by `FlowIssueRate` (a **load** rate) | **ACCEPT** | Verified: Block §2.3 defines `FlowIssueRate` as "flows issued into the **load** pipeline per cycle"; VectorLSQ §3.5 #2 reuses it for the store-data delivery loop. Two independent rates conflated. Fix: broaden Block §2.3's definition to "flows issued into the access pipeline per cycle" **or** add `VStoreFlowIssueRate`. I prefer the latter — it makes the two rates independently sweepable for parity. |
| **F-47** `flow_map` built two ways (`phys_enq_ptr` read vs `phys_start` echo) | **ACCEPT** | §1.3 vs §3.1 #3. Use the reservation echo (`phys_start`); the `phys_enq_ptr` read races a same-cycle allocation. |
| **F-48** LQSupport `can_allocate` bare `<` is wrong across a wrap | **ACCEPT** | VLQ §1 does it properly ("monotone extended counters, never wrapped"); LQSupport must say the same, since RAR/RAW/LRQ all inherit it. |
| **F-49** RAR §3.3 kind 1 vs spec-set card 4 wording | **ACCEPT** | Card 4 reads as a *stronger* optional check; the spec implements XS's actual *broader* semantics (low 2 bits wildcarded for whole-line CBO writes). The spec is right; note the reading so a card-reviewer is not misled. |
| **F-50** TB memoryType oracle is self-fulfilling | **ACCEPT** | §4.3 has the responder compute `memory_type = classify(paddr, pbmt)` importing "the same function" from the model package, and §4.1 then asserts the recorded value equals the classification expected. Using the DUT's own function as the oracle cannot catch a `classify()` bug. Fix: require **hand-written** expected values for Block §7's truth table (PMA region × PBMT), and reserve the imported function for the responder's production path. |
| **F-51** I11 sentence in §0 instead of §5 | **ACCEPT** | Placement rule; move to §5. |
| **F-52** I11 sentence missing from RAR / StoreUnit / VectorLSQ (and arguably RAW) | **ACCEPT** | Present in only 6 of 15. Add to the four named. |
| **F-53** capacities restated numerically in six §0s | **ACCEPT** | Not an I2 violation (each sits beside a Block §2 citation) but six copies free to drift. Prefer value-free references. |
| **F-54** `PMA_REGIONS` unbounded, no `NumPMARegions` | **ACCEPT** | "Last match wins" implies a reverse-priority encoder; hardware needs a bounded fixed-priority table. Note the bound. |
| **F-55** "all 15 files are 100 % CRLF" | **REJECT** | **Factually wrong.** Measured: all 15 `LSQv2_*.md` **and** `_TEMPLATE_CL_Block_Spec.md` have `CRLF = 0` and `CR = 0`. Review A's independent check agrees ("all 15 clean, 0 CR bytes"). No action on the defect claim. **F-55b (accepted):** the "CRLF = 0 on every new file" rule was written for `pymtl3/**` and should be scoped there (or the docs normalised) so the Block §7 acceptance line is unambiguous. |
| **F-56** deliverables do not exist; by I8 the set is "drafted" | **ACCEPT (status)** | No `pymtl3/o3/lsq_v2/`, no `LSQv2_*` test dirs, no test plans. Consistent with plan-set R10's "Next: Batch-1 block tests". I accept the "drafted" characterisation and will not claim "authored" until Batch-1 lands. Q7 (per-block vs consolidated test plans) remains OPEN while 15 specs already name per-block directories — resolve before Batch-1. |

---

## 5. Consolidated fix plan

**Gate 1 — contract stability (before any Batch-1 test is written).**
F-1, F-2 (=H3), F-3, F-4, F-5, F-7, H1, H2 (=F-6), F-58 (§8.3).
F-58 first: it is one operator (`min`) on the recovery path and it is the only finding that
would silently miss a RAW violation after a flush.
(F-57 was withdrawn from Gate 1 by the Q-10 ruling, §8.4: no tag-width change is needed;
its re-scoped flow-granularity fix lives in Gate 2.)
F-3 first: it is one operator plus a strict-half restructure, and it is the only finding that
would ship a silently inert predictor. All of these change ports or drain semantics, so every
§6 test in every spec is written against them.
*Escalation required:* F-1 (frozen ports → ADR + plan-set §7), F-5 (design fork → plan-set §7),
H2/F-6 (contradicts plan §0.5.3 → plan-set §7).

**Gate 2 — vector batch (VEC) prerequisites.**
F-6(b) `reg_offset`, F-9 mask transport, F-13 index operands, F-19 uop-table bound, M4
`vl`/`vstart` slicing, M5, F-45/F-46/F-47, F-61 (misaligned vector flow fragment merge, §8.5).
F-57 (re-scoped by Q-10, §8.4: whole-chunk uop =
`VLENB/8` aligned ≤8 B flows; whole-chunk splice special case deleted across VectorLSQ §2–§6,
LoadUnit §3.1/§3.7/§6, MergeBuffer §2/§5/§6, Block §2.1/§3; ADR 0022 tag unchanged).
F-10 capacity re-list per VLEN tier (element-count formulas per §8.4) and F-23 VLEN/8 mask
coordinate space land here (A-10 ruling, §8.3; capacity accounting corrected in §8.4).

**Gate 3 — correctness-of-reasoning edits (cheap, high value).**
F-3 (if not already done), F-8/M1, F-14, F-15, F-16/M2, F-21, F-17, F-18, F-26, F-39, F-41,
F-59 (misaligned head-outcome × tail-disposition matrix, §8.5 — the load half is one
suppression clause + one drop rule; the store half is one drop rule),
F-62 (cross-store second-fragment memory_type lost in the single-phase write_addr, §8.6 —
add `memory_type2` paired with `paddr2`; drain per-fragment types; E3/Block §5 encoding).
These are where a spec *says* something false rather than merely incomplete.

**Gate 4 — parameter and config discipline.**
F-10, F-11/M3, F-37, F-60 (dual cross-store RAW slot budget arbitration, §8.5) → one new
Block §2.7 table (configuration) plus a behavioral-latency
sub-table per L11; then re-run the I2 grep audit **from inside WSL** until clean.

**Gate 5 — completeness and editorial.**
F-12, F-20, F-22, F-23, F-24…F-54 (except F-55), plus L1–L12. F-23 must not wait for this gate
if any RTL reading is planned.

**Gate 6 — status bookkeeping.**
F-43 (bump spec-set to S4, resolve Q9 — **re-apply, an earlier patch was reverted**),
F-56/L12 (create `LSQv2_*` test dirs, resolve Q7), F-55b (scope the CRLF rule), M13 (write the
DTLBProbeCL addendum — blocks Batch MEM).

---

## 6. Escalations this response cannot close at spec level

Per spec-set §0 authority order (plan-set > spec-set > Block §2/§3/§5 > sub-block), the
following must land in **plan-set §7 (revision history)** before or with their spec edits:

1. **H2 / F-6** — segment per-uop decomposition contradicts plan §0.5.3. This is an
   authority-order breach: the deviation should have gone to plan-set §7 *before* authoring.
2. **F-1** — the frozen `execute_load` / `execute_store_addr` signatures must gain `rob_idx`,
   `sre_id`, `sq_snap`, `ss_dep`. Plan §1.4 freezes both; needs an ADR as well as a §7 entry.
3. **F-5** — E4c per-flow vs per-uop `vs_value` is a genuine design fork, not an editorial fix.
4. **L9 + F-21 + the three R10-authoring deviations** — the mask-on-LQ-entry deviation, the
   cause-set extension and priority reorder, and (already listed in R10) the SC release gate,
   optimistic-`datavalid`, and park-at-s3. R10 lists the last three; **the first two are not
   listed at all** and must be back-annotated.
5. **F-10** — either bound supported VLEN or make queue sizes functions of `MaxFlowNum`; this
   changes a V13/V6 parameter relationship, i.e. plan-level.

---

## 7. What I dispute, in one place

- **F-55** (CRLF) — rejected on measurement; the sub-point about scoping the rule is accepted.
- **F-10** — "unsatisfiable" over-states it (it is a dispatch stall at non-parity VLEN, and
  `MergeBufferSize` *is* sourced in Block §2.2); the underlying tension is accepted.
- **M3 / F-11** — one half is already satisfied (`strictResetPeriod = 8192` is recorded and
  labelled ASSUMED); only `StoreSetClearThreshold` is valueless.
- **L5** — the frontier-name half is a PSQ §1.2 listing gap, not a cross-spec name mismatch of
  the severity implied.
- **L12 / F-56** — status facts, not defects; I accept the "drafted" characterisation.

Everything else — **79 of 84 findings** — is accepted and will be fixed.

---

## 8. Questions pending architect ruling (the grill list, 2026-10-03)

These are the points where the two reviews (or this response) leave a **decision**, not a
defect. Each needs a ruling before its gate's edits are authored. IDs are stable for reference.

| ID | Question | Gate |
|---|---|---|
| **Q-1** | Is the `C_MA` wait (post-F-3-fix) a *performance* mechanism (correctness backstopped by violation→squash) or is strict mode load-bearing for ordering anywhere? If load-bearing, the spurious disjuncts (`mdp_wakeup`, `sq_empty`) are correctness hazards, not benign. | 1 |
| **Q-2** | Should masked-off vector flows occupy PSQ physical slots at all? A: occupy, born-resolved (current spec, H1 fix as drafted). B: no slot for masked-off flows — saves capacity at VLEN=512 but rewrites I1 range arithmetic, VSQ snapshot restore, and redirect cancel. | 1 |
| **Q-3** | E4c fork: per-uop `vs_value` + StoreUnit-side per-flow splat (my rec) — but then `vstd[u]` buffers a whole VLEN-bit value, the same "unbounded table" F-19 condemns in VectorLSQ. Or scope `vs_value` to VStd only and let StoreUnit see flows only — redraws the VStd fold boundary. | 1 |
| **Q-4** | SEGMENT field index: `f = uopIdx mod (nf+1)` (no payload growth, welds the enumeration order into arithmetic) vs an explicit `field_idx` field in `VecLSQUop`. And: is Indexed+Segment (Zvlsseg indexed base) in v2 scope at all? | 2 |
| **Q-5** | F-1 remedy: unfreeze `execute_load`/`execute_store_addr` (ADR + plan §7) vs keep frozen and add a paired v2 uop-descriptor sideband (keyed by `cluster_id`+`iq_local_id`, zero IQ churn, but a new "must arrive as a pair" constraint). | 1 |
| **Q-6** | ADR 0010 `retire_pos`: one number, two queues, two granularities, and nobody outside the LSQ knows LSQ positions. Since VLQ/VSQ entries all carry `rob_idx`, should we petition to demote `retire_pos` to an assertion-only watermark (or delete it) rather than build a converter? | 3 |
| **Q-7** | M11 self-containedness: duplicate frozen surface into a Block §3 annex (drift risk) vs exempt the v1 interface chapter from deletion (two sources of truth) vs a 16th file `LSQv2_Frozen_Ports.md` (violates the 15-spec inventory ruling; needs a spec-set revision). | 5 |
| **Q-8** | F-22 methodology: does v2 promise cycle parity with XS in replay-heavy regimes? If yes, the bounded walks must be implemented day one and the 2026-08-31 StoreSet acceptance numbers (measured on the v1 model) cannot be inherited. If no, Block §9 must say so and StoreSetCL §3.6's acceptance target must be re-baselined after Batch-1. | 4 |
| **Q-9** | F-50 generalises: the PMA/PBMT *table itself* is the oracle. Should "test truth tables are hand-written; importing the model's classifier as an oracle is forbidden" be a cross-cutting invariant (Block §0) rather than a TI §4 wording fix? | 4 |
| **Q-10** | VLEN roadmap. If 256/512 are real targets, there is a **new hard blocker neither review caught**: ADR 0022's request tag is `[is_sq:1][is_frag1:1][idx:N]` — `is_frag1` is 1 bit, and whole-chunk loads need 4 fragments at VLEN=256 / 8 at VLEN=512. LoadUnit §3.7's "splice into two 8 B fragments" is VLEN=128-hard-wired. Protocol-encoding problem, deeper than F-10's capacity tension. If VLEN=128-only for v2.0, both close as documented limits. | 1 |
| **Q-11** | Batch-1 start policy: A's scorecard calls six queues "ready to build", but Gate-1 edits touch every §6 test surface. Start the strong queues' tests now (betting Gate-1 is renames) or hard-gate everything? If parallel: what do the first test files stub? | 1 |
| **Q-12** | F-55 rebuttal strengthened by a wider measurement: **all 33 v1 specs are also CRLF=0**, so Review B's claim is wrong about the entire directory, not just the 15. Worth formally asking Review B's author which tree they measured (commit hash / mtime) — if a divergent tree exists, F-43 (the reverted patch) may be a symptom of the same phenomenon, and other findings could have been measured against stale state. | 6 |
| **Q-13** | New invariant candidate (surfaced while preparing this list): every dispatch-time **physical** reference captured on a surviving uop (`ss_dep.sq_idx`, `sq_snap`) must provably refer to a position ≤ `redirect_ptr`, so VSQ's snapshot rollback can never reuse it. The closure argument exists (producer is always older; canceled range is younger) but **no spec states it**. Make it a normative invariant in Block §0 / VSQ §3.3? | 3 |

### 8.1 Rulings — Q-1…Q-7 (architect, 2026-10-03; Q-8…Q-13 remain open)

| ID | Ruling | Immediate consequences |
|---|---|---|
| **Q-1** | **MDP wait = performance mechanism only**; correctness is backstopped by violation→squash. **Strict mode = defensive anti-bug mechanism, and "stricter is desired".** | (a) The F-3 corrected formula stands. (b) Strict entries wake **only** on the frontier poll (`is_not_before(st_addr_ready_ptr, uop.sq_snap)` ∨ `sq_empty`) — **no `mdp_wakeup` shortcut**, cost ≤ 1 cycle. (c) Non-strict keeps the event disjunct. Final `C_MA` wake: `(¬strict ∧ (is_after(st_addr_ready_ptr, block_ref) ∨ st_addr_ready_vec[block_ref] ∨ mdp_wakeup-hit)) ∨ (strict ∧ is_not_before(st_addr_ready_ptr, uop.sq_snap)) ∨ sq_empty`. (d) New test: a strict entry must **not** wake early on `mdp_wakeup`. |
| **Q-2** | **Plan A confirmed — Plan B impossible**: the mask register (v0) is not readable at dispatch, so masked-off-ness is unknowable when VSQ reserves. Per-flow slots for **all** flows stand (`req_num = numLsElem`). | (a) F-9's mask transport moves to the **execute/issue side** (merge with F-4/F-13); dispatch carries only what the range reservation needs. (b) Refines H1's fix: **every** reserved store flow emits an STA bundle; masked-off/vstart-skipped flows carry `vec_active=False` (no address) → PSQ sets `vec_inactive` and is born resolved. PSQ §2's current setter "write_addr (from VectorLSQ dispatch info)" is **superseded** — there is no dispatch-time info. (c) VectorLSQ §3.3 #3's "masked-off flows issue no bundle" is superseded by the marker-bundle rule. (d) Loads unchanged: skipped flows complete via the whole-range mark. |
| **Q-3** | Storage is **per-flow**: one PSQ physical slot per flow (≤ 64-bit data + `ByteMaskW` mask) at the flow's own address; one uop = `numLsElem` slots under **one** VSQ virtual entry. Addresses are also per-flow (each flow issues its own STA). | (a) Forwarding stays per-slot and scalar-shaped: PA-overlap CAM over `allocated ∧ addrValid ∧ ¬vec_inactive` in the age window; youngest full-coverage match forwards; incomplete coverage (incl. a load spanning two flows of the *same* uop) → `C_SMF` replay — no merge. (b) The transient whole-VLEN `vs_value` stays in StoreUnit `vstd[u]` **with a named bound** (one entry per in-flight vector store uop in delivery; new Block §2 parameter, delivery back-pressure defined) — closes F-5 and the F-19-style criticism. |
| **Q-4** | Background provided (RVV 1.0 segment forms, per-mode address formulas, spike-as-gold framing). Decision: **explicit `field_idx` + `chunk_idx` in `VecLSQUop`** (decode's choice; no `mod` arithmetic in the LSQ). Indexed+Segment is legal RVV → **in scope** (it falls out of the per-flow formulas; only element sequencing differs). | Block §3.5(a) payload gains `field_idx`, `chunk_idx`; VectorLSQ §3.4 segment formulas written per mode; vlseg<sup>ff</sup> semantics per spike (V16 truncation). |
| **Q-5** | Sideband "pairing" **withdrawn** — the architect's note (vector already has separate insert/execute interfaces) plus a field audit dissolves F-1 more cheaply: of the quoted v2-new fields, `pc`/`rob_idx` already ride frozen `insert_load`; `sq_snap` is the VSQ dispatch return; `sre_id` is RAW-internal (RAW allocates the anchor); only `ss_dep` is genuinely new. | **VLQ entry gains dispatch-latched fields** (`pc`, `sq_snap`, `ss_dep{valid, sq_idx, strict}`) — internal state (Block §3.6, free), written by `enq_alloc` at dispatch; LoadUnit reads them via `lq_idx` at execute (v1 got `pc` the same way — the frozen execute port never carried it). **No frozen-port change, no ADR.** F-1 shrinks to an entry-state addition + one internal read. VSQ entry likewise (already has `rob_idx`). Vector uops unaffected (separate interfaces). |
| **Q-6** | Background provided (v1 commit-driven free vs v2 completion-driven VLQ + VSQ-only real consumer). Decision: **`youngest_seqnum` becomes authoritative; `retire_pos` demoted to advisory assertion watermark.** VSQ's retire walk re-keys on `rob_idx` (entries already carry it; program-order prefix walk, same cost). | Frozen signature unchanged (no ADR 0010 amendment); one semantic delta recorded in Block §7; VSQ §3.2 step 1 re-worded rob-keyed; closes F-16 / M2(a) for the VSQ half. VLQ §3.5 unchanged (already assert-only). |
| **Q-7** | **Delete v1 at cutover** (Block §8 stands). The response's "exempt v1 interface chapter" recommendation is **withdrawn**. | M11 fix = **Block §3 annex** restating the full frozen surface: `LSQExecuteRespBundle` field lists (`create_load`/store/AMO/SC variants), `FaultInfo` (ADR 0039), ADR 0022 tag scheme, per-port semantics. One source of truth survives cutover. |

### 8.2 Amendments — second-round answers (architect follow-ups, 2026-10-03)

| ID | Amendment | Basis / consequence |
|---|---|---|
| **Q-3 (amended)** | The STD delivery loop's pacing knob is **`VStoreDataPorts`**, not `FlowIssueRate`. Two independently-triggered loops exist: (STA) VectorLSQ flow cursor → store-addr flow bundle → StoreUnit STA s0, paced by `FlowIssueRate` (the flow-*issue* rate into the pipelines); (STD) `execute_store_data` (one call per uop, ReadOperand path) latches `vstd[u]`, then the StoreUnit delivery loop calls PSQ `write_data` **one flow per cycle**, serialized to respect `write_data`'s bound `storeDataPorts + VStoreDataPorts`. This is the F-46 fix concretely: re-pin the StoreUnit §3.5 #2 wording from `FlowIssueRate` to `VStoreDataPorts`. The `vstd` bound becomes a named Block §2 parameter (one entry per vector store uop in delivery; back-pressure = the ReadOperand-path call stalls). PSQ accepts each flow's STA and STD in either order (`test_write_paths`). | Closes F-46; makes the Q-3 "named bound" concrete. |
| **Q-5 (amended — ruling revised)** | The dispatch-latched prediction must **not** fatten VLQ entries. New home: a **LoadUnit-internal pending table** `{pc, sq_snap, ss_dep{valid, sq_phys_idx, strict}}` keyed by `lq_idx`, written by the dispatch router at W1 via a free internal interface (Block §3.6), consumed at the s0–s3 verdict, freed at complete/squash. VLQ untouched. **What ss_dep does:** it is the per-load instance of the dispatch-time MDP prediction — at the load's access gate, if valid and the predicted producer store's address is not ready, the load must not touch memory: it replays `C_MA` with `block_ref` = the producer position, and the LRQ entry then waits (frontier poll ∨ `mdp_wakeup`; strict = frontier-only per Q-1). **"Isn't MDP part of the LSQ?"** — yes, everything is inside the block; the problem is *time*, not space: predicted at dispatch, consumed at first execute. The alternative "StoreSetCL tracks its waiters" is exactly v1's **dependents model** (store issue fans out to per-entry dependent lists) which StoreSetCL §7 retires — v2's replacement piggybacks on the universal replay path (LRQ waiters self-describe by cause + `block_ref`; StoreSetCL fires only a coarse bounded `mdp_wakeup`). **CL-vs-HW note (§5):** hardware would carry `ss_dep` in the uop through the IQ (XS-style); the LSQ-side table is the CL model's substitute because the IQ surface is frozen. | Respects VLQ thinness (see Q-6); `pc` rides the same table (RAR's `flushAfter` needs the load's own PC at s2; the frozen `execute_load` never carried it — v1 read it from the LQ entry). |
| **Q-6 (answered + strengthened)** | **XS verified (xiangshan-lsq-spec.md §VLQ, lines 316–342): completion is out of order, free is IN order, and free is completion-driven (NOT ROB-commit-driven)** — `deqLookup(i) = allocated && committed`, scanned from `deqPtr` bounded at `CommitWidth = 8` per cycle; `ldWbPtr := deqPtr` handed to RAR/LRQ. v2's VLQ §3.3 matches except the dropped ≤8 bound (F-22). **VLQ thinness confirmed verbatim:** XS says "VLQ 不存数据、不判违例，它只维护一本 Load 程序序账本" — with RAR/RAW as separate CAMs (their entries capture `lqIdx`/pc/paddr at the s2 query), the VLQ holds no violation-check state, unlike v1. Also verified: XS PSQ *skips* vector-inactive entries at deq (line 232) — supports H1. | Strengthens the rob-keyed retire walk; motivates the Q-5 revision. |
| **NEW RULING (from Q-6): seqnum must not appear in functional code** | Normative constraint, set-wide: **all functional logic (matching, walks, arbitration, payload keys) keys on `rob_idx` (uops), `lq_idx`/`sq_phys_idx` (positions), `(cluster_id, iq_local_id)` (FU completion), `tid`; `seqnum` is a frozen-signature pass-through only — never a match key.** Verified: the XS spec contains **zero** occurrences of `seqNum` (it keys on robIdx/lqIdx/pointer arithmetic); v1's `insert_load` carries both `seqnum` and `rob_idx` as distinct args, so they are not the same identifier. Consequences: (a) the commit ports' `youngest_seqnum` is redefined semantically as *youngest `rob_idx`* (signature unchanged — one §7 delta line; the rob-keyed VSQ walk of Q-6 already assumes this); (b) `create_load(seqnum, …)` / `fu_*(…, seqnum)` carry it only as a pass-through for the v1 consumer; (c) add a set-wide audit line to Block §7: "grep seqnum in functional code = 0 matches". | New Gate-3-style edit + acceptance criterion. |

## 8.3 Third-round rulings (Q-8 / Q-9 / A-10 / Q-12 / Q-13 / Q-5-XS) — 2026-10-03

Architect rulings received in round 3; consequences recorded here. New self-found findings **F-57** (triggered by A-10) and **F-58** (triggered by Q-13) enter the Gate plan.

### Ruling table

| # | Question | Ruling (architect) | Direct consequences |
|---|---|---|---|
| Q-8 | Must v2 cycle counts match v1? | Not guaranteed equal; **expected within ±10%**; deviation beyond that requires further investigation (not auto-fail) | Block §7 adds a report-only perf-window gate: same-ELF v1/v2 cycle diff per benchmark module, tolerance ±10%; over-window ⇒ open investigation ticket (no merge block) with counter evidence (frontier-walk frequency, replay rate, drain bandwidth). StoreSetCL acceptance (F-11) re-worded from "cycle-equivalent" to window form. New test: `perf_window_v1.py` (report-only). |
| Q-9 | Where does PMA come from in tests? | **Module-level tests cover the truth table with a hand-written oracle; core-level ELF tests obtain PMA from the ELF** | Module TB: PMA responder = explicit address→(NC/MMIO/cacheable) truth table, det=1 oracle. Core TB: ELF loader parses segment/linker-script attributes → builds the PMA table fed to the TB responder. This data path is written into the M13 DTLBProbeCL addendum. |
| A-10 | VLEN range | **VLEN ∈ {128, 256, 512}** (parameterized 128–512) | See F-57 below: ADR 0022 `is_frag1` 1-bit encoding cannot express whole-chunk fragmentation at VLEN=256/512 ⇒ **Gate-1 blocker**. F-10 capacity tables re-listed per VLEN tier (worst case 64 STA flows/uop, from EMUL·nf ≤ 8 ⇒ ceil(VLEN/64)·nf ≤ 8·8). F-23 mask coordinate space = VLEN/8 bits, parameterized. LoadUnit §3.7 "two 8B fragments" (VLEN=128 hard-code) reworded. |
| Q-12 | F-55 (CRLF) follow-up | Reasoning accepted ⇒ formally demand Review B state its measurement baseline | §4 F-55 REJECT row now records: measured 15/15 LSQv2 specs + 33/33 v1 specs + templates with CRLF=0 and CR=0 (scripts chk_review_claims/chk5); Review B asked to disclose commit hash / mtime / tooling behind its CRLF claim; absent a baseline, REJECT stands. |
| Q-13 | Recovery-path physical references | Requested detail (below) | Dispatch-period reference inventory + alias-safety argument + **new F-58** (PSQ §3.7 re-base unsound) + proposed Block §0 invariant INV-RECOVER. |
| Q-5' | XS stall/wakeup mechanism | Informational (answered below from XS spec evidence) | Confirms F-3 fixed form is XS-isomorphic, not an invention; v1-style in-queue dependency-vector stall has no v2 counterpart. |

### F-57 (new, self-found; triggered by A-10): ADR 0022 fragment tag cannot express VLEN>128

ADR 0022 PSQ/LoadUnit routing tag `[is_sq:1][is_frag1:1][idx:N]` encodes fragmentation as a single bit. At VLEN=128, whole-register chunks are ≤2 flows (`is_frag1` suffices). At VLEN=256/512 a whole-chunk (64 B) register group yields 4/8 fragments per register ⇒ the flag space is exhausted; the encoding does not exist for a legal configuration in the now-confirmed VLEN range.

**Fix (Gate-1 blocker):** widen to `[is_sq:1][frag_idx:4][idx:N]` — `frag_idx=0` = not a fragment, `1..8` = fragment ordinal (covers the VLEN=512 worst case of 8 chunks/register). ADR 0022 revised accordingly; both consumer sides (PSQ drain §3.5, LoadUnit §3.7) switch from boolean to ordinal matching. Status: ACCEPT as new finding; added to Gate 1.

### F-58 (new, self-found; triggered by Q-13): PSQ §3.7 frontier re-base is unsound

PSQ §3.7 (L130) currently: canceled range `(redirect_ptr, old_phys_enq)` is cleared, and `addr_ready_ptr`/`data_ready_ptr` **re-base to `redirect_ptr`**.

**Counterexample:** a surviving older store S ∈ [deq_ptr, redirect_ptr) whose STA has not issued (S's uop survived the flush, still queued in IQ, `addrValid=False`). The re-based frontier jumps past S. Consumers then misjudge:

1. RAW-queue release (`is_not_before(st_addr_ready_ptr, ref)`): a surviving younger load already RAW-registered is released although S's address is unknown; when S's STA finally issues, its violation query finds no registration ⇒ **missed RAW violation**.
2. Strict waiters (LRQ §3.2 strict branch `is_not_before(st_addr_ready_ptr, uop.sq_snap)`): woken although an older store address is pending ⇒ missed protection (violates Q-1's "stricter is desired" principle).

**Fix (one line):** `frontier := min(old_frontier, redirect_ptr)` on redirect, for both addr and data frontiers. Soundness: if no un-ready surviving store exists, the old frontier's prefix already stopped at the first cleared (canceled-range) slot — which is exactly `redirect_ptr` — so `min` coincides with current behavior; if an un-ready surviving store exists, `min` parks the frontier in front of it. The re-base remains the only legal way to jump the cleared canceled range (un-allocated slots have `addrValid=False` and naturally stop the §3.8 prefix walk).

**XS cross-check:** XS L571 literally also "jumps to redirectPtr" at VSQ-recovery P4, but guards frontier advance with the `redirectNeedClean` freeze window (L619/L621: advance gated by `¬redirectNeedClean ∨ committed`). Our min-rule deliberately does not depend on freeze-window timing — Q-1 spirit: prefer strictness over exploiting a timing window. Status: ACCEPT as new finding; PSQ §3.7 edit + new test obligation `test_frontier_rebase_min.py` (surviving older store with un-issued STA + flush kills younger uops + surviving younger load RAW-registered ⇒ assert load not released early, S's STA arrival still rolls back the load).

### Q-13 detail: dispatch-period physical reference inventory & alias-safety

References a uop carries out of dispatch (all must remain dereferenceable across redirect):

| Reference | Written by | Points at | Redirect fate |
|---|---|---|---|
| `ss_dep.sq_phys_idx` | dispatch router (StoreSetCL) | LFST-recorded newest store's SQ slot at dispatch | LFST entry is unconditionally cleared by `clear_lfst` on redirect ⇒ the reference is dead-by-owner, never dereferenced post-redirect |
| `sq_snap` | dispatch (per-uop SQ-tail snapshot) | SQ enq frontier at dispatch | Used only by *surviving* loads (strict waiters); surviving ⇒ valid window |
| `flow_map.phys_start` | dispatch (vector uop PSQ flow base) | PSQ slot block for the uop's flows | Slots for canceled uops are freed; surviving uop's slots are in the surviving range |
| `VSQ entry.end_sq_idx` | VSQ enqueue | uop's last SQ slot | Entry itself canceled or surviving as a unit |
| LFST entry | dispatch (StoreSetCL train path) | — | `clear_lfst` unconditional clear on redirect |
| storeList | execution (RAW register) | — | cleared with squash by redirect walk |

**Alias-safety argument:** per-thread dispatch order ≡ ROB order ⇒ every surviving uop's references are ≤ the redirect-time dispatch landmark; freed slots lie strictly above it (only the canceled range is freed). New enqueues allocate from the freed region only, so a new uop can never be assigned a slot that a surviving reference points at — no aliasing. Wrap-around cannot silently alias either: surviving uops number < SQ depth by construction (in-flight bound), and a debug assert `(new_enq − ref) mod N < N/2`-class distance check is added as a hard-raise.

**Proposed Block §0 invariant (INV-RECOVER):**
> After redirect, every physical reference carried by a surviving uop (`sq_phys_idx`, `sq_snap`, `phys_start`, `end_sq_idx`) denotes a slot that is either still allocated, or lies in the surviving range `[deq_ptr, redirect_ptr)` (data intact, reference dereferenceable). Newly allocated slots never alias a surviving reference. Ready-frontier re-base must not skip any surviving un-ready slot: `frontier := min(frontier, redirect_ptr)`.

### Q-5': how XiangShan stalls and wakes loads (evidence from xiangshan-lsq-spec.md)

v1: dependency vector — a load stalls **inside the queue** (not issued) until its dependency bits clear; wakeup is a broadcast over those bits.

XiangShan uses a fundamentally different shape — **optimistic execute + replay**:

1. **Load issues optimistically.** On failure it takes a 13-bit replay-reason vector (s2) and is **admitted into LRQ** (LoadQueueReplay, L414: "失败收容所 + 重试调度器"); the load pipeline is not held (L156/167-169: replayHiPrio / fastReplay / replayLoPrio lanes).
2. **Wake is per-reason-code**, not a dependency-vector broadcast (L297/307-309):
   - `C_DM`/`C_TM`: event broadcasts (`loadWakeup` / `l2_hint` / `tlb_hint`, each internally delayed 1 cycle to align);
   - `C_MA`/`C_FF`: **SQ ready-frontier pointer + single-slot vector** — L462: `stAddrReadySqPtr.isAfter(blockSqIdx) ∨ (¬strict ∧ stAddrReadyVec(blockSqIdx) ∧ blockSqIdx < physicalUpperSqIdx) ∨ sqEmpty`;
   - `C_RAR`/`C_RAW`: `lqFull`-class conditions.
3. **XS has the same strict bit we do** (L428: `strict := uop.loadWaitStrict` on C_MA enqueue) — the strict branch deliberately forgoes the single-slot-vector shortcut. Our F-3 fixed form `(¬strict ∧ (is_after ∨ slot-vec ∨ mdp-hit)) ∨ (strict ∧ is_not_before(frontier, sq_snap)) ∨ sq_empty` is term-by-term isomorphic to XS L462; F-3 was a transcription bug, not a design difference.
4. **Issue-side mesh:** `storeIssueScoreBoard` — one 4-bit shift register per store port (`LoadDependenceScoreBoardWidth=4`, L437): store wakeup loads the low bits, otherwise shifts left, cleared when no dependence. This is a **rolling 4-deep window**, not v1's whole-queue bit vector.
5. **Wakeup cancellation** (L473): if the waking store uop is canceled (`og0/og1/s0/s1Cancel`), `storeAddrWakeupCancelVec`/`storeDataWakeupCancelVec` hold or restore the block — no ghost wakeups.
6. **MDP injection path** (L840-851): SSIT read at Decode, rides the uop to Rename; LFST read at Rename by SSID → Dispatch sets `loadWaitBit` / `waitSqIdx` / `loadWaitStrict`; at execute, `storeSetHit ∧ awaited-store-address-invalid` ⇒ C_MA ⇒ LRQ. Training: STA s1 `updateLFST`; RAW violation `mdpTrain`. This is exactly the dispatch-time-snapshot idea our `ss_dep.sq_phys_idx` + `sq_snap` + LoadUnit pending-table design implements (Q-5 round-2 ruling).

**Consequence for v2:** the v2 LRQ already adopts the replay paradigm (loads park in LRQ with a reason code), so v1's in-queue dependency-vector stall has **no counterpart to preserve**; wake-side design is frontier-pointer + slot-vector + reason codes, as fixed by F-3. No spec change needed; this section stands as the design-provenance record.

### Batch-1 background (Q-11 answer)

Batch-1 = the per-spec test files listed in §6 (red-first, I8 discipline). The true prerequisite is not a spec fix but the **TestbenchInjection shared harness**: dcache/DTLB responder stubs, PMA injection point (Q-9 truth-table form), det=1 scheduler. Three-lane sequencing:

- **Lane A (startable now):** LQSupport, VLQ, RAR, RAW — tests + harness slices.
- **Lane B (after small fixes):** VSQ (awaits Q-6 rob-key walk landing), LRQ (awaits F-3 formula + F-7).
- **Lane C (blocked):** PSQ (awaits H1 marker-bundle), vector LSU (awaits Gate-2 / ADR 0022 encoding fix, i.e. F-57), StoreSetCL (awaits F-11 + Q-8 window acceptance wording).

Recommendation: spin the shared harness out as **Batch-0** — it has no spec dependency and unblocks all three lanes.

## 8.4 Fourth-round rulings (Q-10 / Q-11) — 2026-10-03

### Q-10: fragment count — F-57 re-adjudicated

**Architect challenge:** "each queue entry only has one flow, so each may only cross one page. why do you need so many frags?"

**Verdict: F-57's original fix is REJECTED; the finding is re-scoped.** The challenge exposes that the *premise* of F-57 — a `whole_chunk` flow being one access of `VLENB` bytes — is itself the bug, not the tag width. Widening `is_frag1` into `frag_idx:4` would have institutionalized an over-wide flow granularity (N-fragment splice, N-slot hold, N-way fault merge) to serve a flow size that should not exist.

**Evidence trail (current spec state):**
- VectorLSQ §2 (L77): `UNIT_STRIDE_WHOLE` = **1 flow of `VLENB` bytes**; LoadUnit §3.7 (L167): "`whole_chunk` = one access of `VLENB` bytes = two 8 B fragments"; LoadUnit §3.1 #4 (L112) same.
- The two-fragment mechanics (ADR 0005) are sound **only for accesses ≤ 16 B**: an ≤8 B-aligned access crosses at most one page boundary (⇒ frag0/frag1) and at most one 16 B bank boundary when misaligned (⇒ frag0/frag1). At VLEN=256/512 the whole-chunk access is 32/64 B — spanning 3–5 sixteen-byte banks (D-Cache read port is 8 B; "no 16 B D-Cache read is modeled") — beyond any two-fragment machinery. The spec is self-inconsistent at VLEN>128 regardless of tag width.

**Adopted fix (per Q-10 ruling) — flow granularity, not tag width:**
> **Unified rule: any flow (load or store) carries ≤ 64 bit of data.** A `UNIT_STRIDE_WHOLE` uop is **`VLENB/8` aligned ≤8 B flows** (one per 8 B slice), each an ordinary §3.1–§3.5 pass; the whole-chunk special case (single VLENB access + two-fragment splice) is deleted. ADR 0005 two-fragment splitting remains exclusively for misaligned / page-crossing accesses, where frag0+frag1 is provably sufficient ⇒ **ADR 0022's `is_frag1` 1-bit tag is final; no encoding change.**

**Consequent edits (all in Gate 2 now, not Gate 1):**

| # | Location | Change |
|---|---|---|
| 1 | VectorLSQ §2 flowNum table (L77) | `UNIT_STRIDE_WHOLE`: 1 → `VLENB/8` (parameterized) |
| 2 | VectorLSQ §3 addressing table (L112) | same; whole-chunk = `VLENB/8` flows of 8 B at `base + 8·slice` |
| 3 | LoadUnit §3.1 #4 (L112) | delete "one access of VLENB bytes … splits into the two 8 B fragments" — a whole-chunk flow is an ordinary ≤8 B flow |
| 4 | LoadUnit §3.7 (L167) | delete the whole_chunk special case sentence; keep per-flow VLQ/RAR/LRQ/MergeBuffer mechanics unchanged |
| 5 | LoadUnit §6 `test_vector_flow.py` (L227) | "whole-chunk 128-bit two-fragment splice" → "whole-chunk uop = `VLENB/8` aligned flows, no splice" |
| 6 | MergeBuffer §2 (L75) | delete "the whole-chunk flow arrives as its two spliced fragments … element bit covers the whole-chunk element set"; flows key their own byte ranges |
| 7 | MergeBuffer §5 (L118) | whole-chunk element-bit granularity special case **deleted**; the "per-element precision inside a whole-chunk flow is NOT modeled" recorded limitation is **lifted** (fault precision becomes flow/8 B level) |
| 8 | MergeBuffer §6 `test_whole_chunk.py` (L135) | rewrite: per-slice flows set element bits per their byte range; fault truncation per flow |
| 9 | Block §2.1 L218 & §3 L340 | `numLsElem` formula: "the whole-chunk unit-stride uop is 1 flow" → `VLENB/8` flows |
| 10 | PSQ | no change (store path has no whole-chunk, V12; flows were already ≤8 B) |

**Performance note:** a whole-chunk uop's flow-issue serialization goes 1 → `VLENB/8` cycles at `FlowIssueRate=1` (8 at VLEN=512). This is exactly what the Q-8 ±10% window gate must watch for vector whole-register benchmarks; if the window busts there, the fallback is a `VLoadPorts` increase (Block §2), not a flow-size increase.

**Capacity accounting correction (amends the §8.3 A-10 row):** the "worst case 64 STA flows/uop" figure was derived under the retired chunk model. Under the unified ≤64-bit-flow rule, flows/uop = element count: `(VLEN/EEW)·EMUL` for element modes, `nf·(VLEN/EEW)·EMUL_seg` with `EMUL_seg = LMUL·nf ≤ 8` for segments. F-10's per-VLEN-tier capacity re-list (Gate 4) must use these formulas, not per-chunk arithmetic.

### Q-11: Batch-0 adopted

**Architect: "follow your recommendation."** The TestbenchInjection shared harness is spun out as **Batch-0** — a standalone work package with no spec-fix dependency, executed before/alongside Batch-1:

- **Batch-0 contents** (owned by `LSQv2_TestbenchInjection_Spec.md`): dcache responder (store PA req → write + resp; load PA req → data/latency injection; ADR 0022 tag routing), DTLB responder (3-way `translate_result`; the **PMA truth-table injection point**, Q-9 form), det=1 scheduler (`@update_once` ordering, multi-driver arbitration), shared module-level oracle plumbing (expected-value tables), and the harness attachment points the Lane-A tests plug into.
- **Lane A (start immediately, against Batch-0):** LQSupport, VLQ, RAR, RAW.
- **Lane B (after their small fixes land):** VSQ (Q-6 rob-key walk), LRQ (F-3 + F-7).
- **Lane C (gated):** PSQ (H1 marker-bundle), vector LSU (F-57 re-scope edits above), StoreSetCL (F-11 + Q-8 window wording).
- Gate 1 shrinks accordingly: F-57 leaves Gate 1 (no encoding blocker), F-58 stays.

## 8.5 Q-10 follow-up: how frag0/frag1 actually work (scalar load/store), and remaining gaps

Architect asked: "can you state how the frag0/1 actually work for scalar load/store? are there any more issues unresolved?"

### The mechanism as specified (evidence-checked)

**Common basis (ADR 0005 + ADR 0022):** a scalar access ≤ 8 B that crosses a 16 B bank boundary (misaligned) or a page boundary splits into two fragments: frag0 = the part at/below the boundary, frag1 = the remainder (next-bank/next-page vaddr, remaining mask). Tags: `[is_sq:0/1][is_frag1:0/1][idx]` — the two fragments share the same `idx` (lq_idx / sq_phys_idx) and differ only in the `is_frag1` bit; D-Cache responses route by tag (W11). Alignment three-way at s0: aligned (single fragment — no split) / misaligned head / (tail injected next cycle at **priority 1** — deadlock avoidance, above LRQ re-issue). An access cannot span more than two fragments: ≤ 8 B crosses at most one bank boundary and at most one page boundary.

**Scalar load (LoadUnit §3.6, per-fragment pass model):**

| Cycle | head (frag0) | tail (frag1) |
|---|---|---|
| N | s0: vaddr/mask compute, alignment three-way, `translate_req(is_frag1=0)` | — |
| N+1 | s1: translate result; fault ⇒ **suppress tail injection** (§3.6 #4) | s0: injected at priority 1, `translate_req(is_frag1=1)` — **independent translation** (page-crossing correctness) |
| N+2 | s2: ordering gate (C_SO/C_ST/C_MA) + RAR/RAW/forward queries + PA read | s1: translate result |
| N+3 | s3 decision: on complete, latch `hold.frag0 = {data}` instead of writing back (the XS s4 analog) | s2: gate + queries |
| N+4 | (held) | s3: splice — shift-merge the two 8 B pieces per bank offset → **one** completion for the shared lq_idx: single `mark_committed`, single writeback, single ADR 0033 set (§3.6 #3) |

- Fault merge (§3.6 #4): head fault at s1 ⇒ tail suppressed, complete with head's FaultInfo; tail fault with `hold.frag0` valid ⇒ complete with tail's FaultInfo (head data discarded).
- Park interaction (§3.6 #2): if the head parks (row 5), the tail continues and holds at its own s3 stage register behind it — deterministic stall, no second hold slot.
- Replay (§3.6 #5): the first-failing fragment's cause is enqueued **once** (shared lq_idx); the **whole pair** re-executes on re-issue (idempotent — s0 re-splits).
- RAR/RAW (§3.6 #6): each fragment registers its own keys (the RAR §3.5 head+tail entry pair); revokes name both.

**Scalar store (StoreUnit §3.6, in-entry two-fragment model — deliberately different shape):**

1. Head and tail translate as two STA passes (§3.6 #1; tail injected at s0 next cycle, priority 1, §3.1 #3); the head's hit result waits in `xhold` (§2 state table).
2. **Both hit → one single-phase `write_addr(paddr=frag0, paddr2=frag1, cross=True)`** (§3.6 #2, PSQ §3.1) — the second-fragment PA lives **in the PSQ entry** (`paddr2` valid iff `cross`, PSQ §1 field table; frag1's mask derived from size/vaddr at use). This replaces XS's `UnalignQueue` (§5).
3. The RAW call carries **two payload slots** (frag0 key+mask, frag1 key+mask, same rob_idx), counted against the `storeAddrPorts` width (§3.6 #2).
4. Either fragment faults → one `write_addr(has_exception=True)`, no RAW call (§3.6 #3).
5. Drain of a cross slot (PSQ §3.5): issue `dcache_store_pa_req(paddr, …, is_frag1=0)` → resp → issue frag1 (`paddr2`, `is_frag1=1`) → resp → **pop on the final resp** (§3.5: "on the final resp of a slot"). The slot holds one ≤8 B data payload; the fragments are an addressing split, not a data split.
6. Forwarding matches **both** fragments (PSQ §5: "forwarding matches both fragments"; `test_forwarding.py` pins "frag1 matches") — the XS "UnalignQueue hit → forwardInvalid" case does not exist.
7. No `youngCrossHead` kill needed (§5): the in-entry model + deterministic per-instance staging make XS's young-cross-head hazard unreachable.

**Why two shapes (load = per-fragment passes, store = in-entry):** the load's two fragments read different D-Cache locations and must each ride the 8 B read port, then merge in-pipe; the store's data is one ≤8 B blob written once per fragment location at drain — the queue entry can simply carry both PAs.

### Remaining unresolved issues (three new gaps; evidence-checked)

**F-59 (medium — both sides): the head-outcome × tail-disposition matrix is incomplete.**
- Load, s1-latched C_TM: §3.6 #4 suppresses the tail only for **fault**. A head TLB miss latches C_TM at s1 (§3.2) and replays at row 3 — the tail is injected at N+1 **before** the head's row-3 verdict at N+3. Specified behavior: none. If the tail proceeds: a tail hit completes with no `hold.frag0` to splice (half a load written back — architectural corruption), and a tail miss double-enqueues the shared lq_idx (violates the §3.4 "exactly once per replaying pass" hard assert).
- Load, s2-class head replay (C_SO/C_ST/C_MA/C_FF/C_SMF): the tail is already mid-pipe (at s2 when the head decides at s3). No drop rule exists — same two bad endings.
- Store, head Nack (TLB miss = Nack-and-reissue, §5): the tail injects at head-s0+1 (i.e., during head s1) — **before** the Nack decision; a tail hit then waits on an `xhold` that never merges. Unspecified.
- **Fix (three sentences):** (i) §3.6 #4 load: "a head fault **or s1-latched replay cause** at s1 suppresses the tail injection" (covers C_TM); (ii) §3.6 new rule: "if the head replays (row 3) after the tail was injected, the tail pass is dropped at its next stage boundary — no enqueue, no marks, no signals; the whole pair re-executes (§3.6 #5)"; (iii) §3.6 store: "a head Nack or fault drops the tail and its pending state; re-issue restarts the pair." Tests: `test_misaligned.py` adds head-C_TM (tail suppressed), head-C_SO-replay (tail dropped mid-pipe), store head-Nack (tail dropped) rows; plus a head/tail D-Cache resp same-cycle routing case (park-retry scenario).

**F-60 (light): same-cycle dual cross-store RAW budget.** Two instances each issuing a cross-store RAW call in one cycle produce **4 payload slots** against a `storeAddrPorts = 2`-derived budget (§3.6 #2 "counted against the storeAddrPorts width"). The deferring arbitration (which instance's STA s1 RAW call waits a cycle, and how that interacts with the V2-F2 edge-timing of the addr-ready event) is unspecified. Fix: one sentence in §3.6 — the RAW call defers to the next cycle when the slot budget is exceeded, with the addr-ready event firing at the deferred call's edge; `test_raw_drive.py` adds a dual-cross same-cycle row.

**F-61 (light, vector): per-fragment fault/data merge for misaligned vector flows.** Q-10's unified ≤8 B flow rule means indexed-mode element flows can be misaligned and split into two fragment passes. Scalar has the frag-OR fault merge (§3.6 #4); the vector side does not: two fragment passes of one flow each reaching s3 would deliver `flow_fault`/`flow_data` **twice** under the same `(mb_index, rob_idx, elem_idx_inside_vd)` key (§3.4 row 2, §3.7) — breaking the once-per-flow semantics MergeBuffer assumes. Fix: one sentence in §3.7 — a misaligned vector flow's fragments merge exactly as the scalar path (first-failing cause, single `flow_fault` or spliced single `flow_data` delivery); `test_vector_flow.py` adds a misaligned indexed-element row.

**What is *not* broken (checked, for the record):** the two-fragment mechanics themselves are sound under the Q-10 unified ≤64-bit-flow rule — ≤8 B accesses span at most one bank + one page boundary, so frag0/frag1 and the 1-bit `is_frag1` tag are provably sufficient (F-57's re-scope stands); store drain sequencing (frag0 resp → frag1 → pop on final resp), redirect-safety of a committed cross slot (I4: never canceled; frag1 still issues), dual-fragment forwarding, the single-phase in-entry `write_addr`, and store tail-fault merging are all specified and test-pinned.

**Gate placement:** F-59 → Gate 3 (correctness-of-reasoning: the spec is silent where it must speak); F-60 → Gate 4 (interface budget discipline); F-61 → Gate 2 (vector batch).

## 8.6 Q-10 follow-up 2: single entry vs two addresses — how address checking works

Architect asked: "If unaligned load/store occupy only 1 queue entry, how is address checking working (for data bypass and etc) as each entry only has one address slot? is this a design issue?"

**Short answer: not a design issue — the premise ("one address slot") is dissolved by two deliberate shapes (store: two PAs in one slot; load: two pipeline passes), and the data-bypass algebra works because store data is never split. The audit did surface one real bug (F-62: second-fragment memory_type), below.**

### The address-checking matrix, path by path

**Store side — one slot, two PAs (in-entry model, PSQ §1/§3.1):** the slot is not a single-address slot. `write_addr` delivers `(paddr, paddr2, cross)` in one single-phase call (PSQ §1 field table: "paddr2 valid iff cross"); `addrValid` is one bit covering both fragments — there is no half-ready state by construction. Consumers:

| Path | How two addresses are handled | Evidence |
|---|---|---|
| Forwarding (data bypass) | overlap computed **over frag0 or frag1 byte ranges**; cover judgment is **slot-level** (both fragments together) | PSQ §3.3: "`overlap` = (Q.mask ∧ slot.mask) ≠ 0 over frag0 or frag1 byte ranges"; §5 "forwarding matches both fragments" |
| RAW violation query | **two payload slots** in the `store_addr_writeback` call (frag0 key+mask, frag1 key+mask, same rob_idx) | StoreUnit §3.6 #2; `test_raw_drive.py` |
| Ready frontiers / C_FF block_ref | per-slot (one bit, both fragments written same cycle) | §3.1 single-phase |
| Drain | frag0 req (`is_frag1=0`) → resp → frag1 req (`paddr2`, `is_frag1=1`) → pop on final resp; `frag1_pending` is an explicit ctrl bit | §3.5, §2 state table |
| StoreSet / LFST wakeup | per-slot (`sq_idx`) — fragment-independent | §3.2 #c |

**Why data bypass works with one data blob:** the fragments are an *addressing* split, not a *data* split — the slot holds the full ≤8 B value. So when the youngest candidate slot covers the load's byte range R **fully across its two fragments**, the `hit` assembles data "by byte rotation against Q's offset" (§3.3 #2) from one contiguous blob — the PA discontinuity at the boundary is invisible to the assembly algebra. When the slot covers R only partially, v2 does **not** byte-merge: `incomplete` → `C_SMF`, wake on the slot's **drain**, then the load re-executes and reads the merged bytes from the TB memory. Multi-store partial overlap also never merges (§3.3: "no multi-store merge in v2, XS v3 rule"). This is a recorded, XS-parity simplification — correctness comes from replay, cost is one re-execution per partial overlap (a Q-8-window performance item, not a bug).

**Load side — one entry, two passes:** the fragments never squeeze two addresses into one entry. The tail is an independent pipeline pass with its own translate, own `forward_query`, own RAR `alloc_and_query`, own RAW `register` (LoadUnit §3.6 #6: "each fragment registers its own keys"). The entry layer (VLQ) is a program-order ledger only — one `lq_idx` shared by both passes, with the merge semantics living in the pipeline (splice, fault-OR, once-per-lq_idx replay) — which is exactly why F-59's head×tail matrix matters. Load-side `memory_type` is per-pass (`LoadToDCacheReq` rides each fragment's own classification, E3) — no loss there.

### F-62 (new, real bug): the second fragment's memory_type is lost on a cross-page store

**Where:** PSQ §3.1 (L90) writes `memory_type` as a **single value** per slot in the single-phase `write_addr`; drain issues frag1 as `dcache_store_pa_req(paddr2, …, memory_type, is_frag1=1)` (§3.5 L118) — carrying the **frag0** classification. The two STA passes each receive their own E2 classification (Block §5), but the merge into one `write_addr` has no field for the second one.

**Failure:** a store straddling a page boundary whose two pages have different PMA attributes (cacheable + NC/device — architecturally legal, PMP/PMA is per-page) drains frag1 with frag0's memory_type; the TB responder then applies the wrong device/NC semantics to the second write (I11 puts device semantics in the responder, so the wrong type is observable behavior, not just bookkeeping). Load-side is immune (per-pass types). Scalar aligned, CBO (line-aligned), and SC/AMO (alignment-required) cannot straddle — the gap is exactly misaligned/cross-page scalar stores.

**Fix:** `write_addr` payload's slot struct gains `memory_type2` (paired with `paddr2`, valid iff `cross`); StoreUnit §3.6 #2 carries the tail pass's classification into it; drain uses `memory_type` for frag0 and `memory_type2` for frag1. Block §5 (E3 encoding authority) updates the request encoding accordingly. Test: `test_drain.py` adds a cross-page mixed-attribute store (frag0 cacheable, frag1 NC) asserting the two requests carry their own types; `test_misaligned.py` asserts the merge keeps both classifications.

**Status:** ACCEPT as new finding; **Gate 3** (the spec is wrong-by-omission at a boundary the E2 classifier already crosses). Audit note: this closes the address-checking matrix — every other consumer of the two-address state (forwarding, RAW, frontiers, drain, bypass assembly) is specified and test-pinned.

## 8.7 Q-10 follow-up 3: is the XS queue entry single-address? how does XS handle unaligned?

Architect asked: "is XS queue entry dual address slot or single slot? if single, how does it handle unaligned?"

**Answer: XS is a SINGLE-address slot — it compensates with address derivation, an external 2-deep queue, symmetric match rules, and outright forwarding refusal. v2's in-entry `paddr2` is a consolidation of exactly those four mechanisms, and F-62 is the field-completeness tax that consolidation owes.**

### XS evidence (xiangshan-lsq-spec.md)

**The slot is single-address.** SQ data-entry fields (L588-589): `vaddr` ("低 12 位兼作物理页内偏移", `paddr = Cat(paddrHigh, vaddr[11:0])`) and `paddrHigh` ("STA s1（**跨页第二地址除外，见 UnalignQueue**）"). There is no second-PA field; one slot yields exactly one PA.

**How unaligned is handled — three layers:**

1. **Load: split in the pipeline, not in the entry** (§5.4, L183-193; v3 has **no MisalignBuffer** — L715 `C_MF` is constantly false with a `TODO: remove` in the source; L1031 records this as a v2-doc correction):
   - s0 marks `crossBank` (crosses a 16 B bank, *including* crossing a 4 KB page) as `unalignHead`;
   - s1 generates the tail request (next-bank address, remaining mask, **forced TLB re-query** — that is what makes page-crossing translation correct) and injects it to s0 at the **highest priority** (`unalignTail`, L166 — the same deadlock-avoidance priority v2 copied);
   - head and tail each walk the whole pipeline independently; the head holds one cycle in **s4** and returns to s3 to splice with the tail (data shift-merge, exception OR, replay-reason merge, wakeup/writeback AND — L189, L158);
   - if the tail cannot be injected, the head degrades to fast-replay (L190);
   - LRQ capacity is deliberately conservative: an unaligned replay occupies a **head+tail pair of entries** (L377) — v2's single shared-`lq_idx` LRQ entry is a simplification here.
2. **Store, same page crossing a 16 B boundary:** the `cross16Byte` flag (L605) — no second address is stored anywhere; at drain the slot splits into two Sbuffer writes with port1's PA **derived** as `16B-aligned address + 16` (L634).
3. **Store, page crossing:** the second page's PA lives in the **UnalignQueue** — a depth-2 FIFO of `{paddrHigh, sqIdx}` (L258, L640), admitted only at the address-ready head in order (`ready = ¬full ∧ addrReadyPtr === req.sqIdx ∧ ¬redirect`); the drain dequeues it to build the second Sbuffer write. Full ⇒ slow-replay feedback (L260). Ordering is guarded by `youngCrossHead` (L216: a young cross-page head not at the SQ address-ready head is **killed**).

**How address checking works with one address slot:**

- **Forwarding matches by VA relative coordinates, extended symmetrically**: s1 virtual match = "same 16 B (`vaddrPageTag ∧ vaddrPageOffset` equal) ∨ **the next 16 B of a cross-16B store** ∨ CBO whole line", with byte-overlap compared in 16 B-relative coordinates (shifted when the load falls in the next 16 B) — L647. The "next 16 B" clause is how one slot matches a store whose bytes span two banks: the second range is a *rule*, not a *field*.
- **s2 physical verification backstops it**: "same 16 B ∨ cross-16B next word", reporting `matchInvalid` for both "virtual-match-but-physical-mismatch" and "virtual-mismatch-but-physical-match" (L648) — wrong-forwarding is converted into a replay.
- **Page-crossing stores are excluded from forwarding entirely**: a load hitting an older cross-page store's second page gets `forwardInvalid` (L260, L687) → replay with `C_SMF`, woken when that store **dequeues** (`C_SMF: blockSqIdx.isNotAfter(sqDeqPtr)`, L469). "v3 不支持跨页前递" (L260) — the one case the slot genuinely cannot represent is refused and replayed.

### The v2 ↔ XS correspondence (why both are sound)

| Mechanism | XS (single slot) | v2 (in-entry model) |
|---|---|---|
| Second-fragment PA | derived (`+16`) for same-page; external UnalignQueue (depth 2) for cross-page | `paddr2` field in the slot, valid iff `cross` |
| Cross-16B/fragment match | symmetric "next 16 B" match rule + `matchInvalid` backstop | overlap over "frag0 or frag1 byte ranges" (§3.3) — PA-exact, no `matchInvalid` |
| Page-crossing forwarding | **refused** (`forwardInvalid` → C_SMF replay) | **supported** (slot-level cover over both fragments → `hit`; partial → `C_SMF`, same wake-on-drain semantics as XS's dequeue wake) |
| Split-request ordering | `youngCrossHead` kill + UnalignQueue head-only admission | single-phase `write_addr` — no ordering hazard, mechanism not needed (already recorded, StoreUnit §5) |
| Split-pair replay | head+tail **pair** of LRQ entries | one LRQ entry under the shared `lq_idx` (F-59's once-per-pass assert guards it) |
| Second-fragment classification | N/A (refused forwarding; per-request types at drain) | per-pass E2 types at STA — **but the merged `write_addr` had no field for the second type ⇒ F-62** |

**Design verdict:** both representations are self-consistent solutions of the same equation "one entry, up to two PAs, forwarding must never be wrong". XS pays with four extra mechanisms (UnalignQueue, `youngCrossHead`, `matchInvalid`, cross-page forwarding refusal) and keeps the slot narrow; v2 pays with one wider slot and gets exact forwarding plus cross-page forward support — and must keep the merged slot's fields complete, of which `memory_type2` (F-62) is the first and currently only outstanding installment. No new finding this round: v2's lack of UnalignQueue/`youngCrossHead` is already a recorded §5 simplification with rationale, and the XS LRQ pair-of-entries vs v2 single-entry difference is covered by the F-59 test additions.

## 8.8 Application record — aligned-issue edits applied to the spec set (2026-10-03)

Architect: "OK, let's update the LSQv2 Spec for the aligned issues." All alignment-related rulings (Q-10 unified ≤64-bit-flow rule, F-59, F-60, F-61, F-62) are now **applied to the spec files** — 26 edits across 6 specs, every replacement uniqueness-asserted, all files verified CRLF=0 / CR=0 after write:

| Spec file | Edits | What landed |
|---|---|---|
| LSQv2_VectorLSQ_SubBlock_Spec.md | 6 | flowNum `UNIT_STRIDE_WHOLE`: 1 → `VLENB/8` (§2 table + §3.4 addressing row `base + 8·slice`); byte-key rule per-slice; §4 #5 load-only rationale refreshed (V12 bound obsolete; `EEW=8` unit-stride store expresses it); test row; `whole_chunk` bit retired from the `vec_flow` payload |
| LSQv2_LoadUnit_SubBlock_Spec.md | 7 | §3.1 #4 / §3.7: whole-chunk special case retired (ordinary ≤8 B slice flows; §3.6 two-fragment machinery only for misaligned/page-crossing); §3.6 #4 extended to s1-latched `C_TM` (F-59); new §3.6 #7 head-replay ⇒ tail dropped at next stage boundary (F-59); §3.7 misaligned vector-flow fragment merge — one `flow_fault`/`flow_data` per key (F-61); payload bit retired; `test_misaligned.py` / `test_vector_flow.py` rows extended |
| LSQv2_MergeBuffer_SubBlock_Spec.md | 3 | §3.1 #2 per-slice byte-range write; §5 whole-chunk pin rewritten — per-element precision limitation **lifted**; `test_whole_chunk.py` rewritten (out-of-order slice arrival) |
| LSQv2_Block_Spec.md | 3 | §3.5(a) #1 numLsElem formula (`VLENB/8`); §6.4 #2 flow addressing; §3.4 E3 cross-store per-fragment types normative sentence (F-62) |
| LSQv2_PhysicalStoreQueue_SubBlock_Spec.md | 3 | §1 `write_addr` payload gains `memory_type2` (paired with `paddr2`, valid iff `cross`); field table gains the per-fragment classification row; §3.5 drain frag1 rides `memory_type2` (F-62) |
| LSQv2_StoreUnit_SubBlock_Spec.md | 4 | §3.6 #2 carries both E2 classifications + RAW dual-cross same-cycle deferral (F-60); new §3.6 #5 head Nack/fault ⇒ tail dropped (F-59 store half); `test_misaligned.py` / `test_raw_drive.py` rows extended |

**Deliberately not touched here (not alignment issues):** F-58 (PSQ §3.7 frontier re-base `min` rule — redirect semantics, Gate 1, still open), F-10 per-VLEN capacity re-list + I2 grep audit (Gate 4), F-11 StoreSetCL window wording (Gate 4), H1/F-1/F-3 family (Gate 1 contract edits already planned). The alignment audit's spec surface is closed.
