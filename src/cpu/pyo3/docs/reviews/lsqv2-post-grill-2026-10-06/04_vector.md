# V-vector family review — LSQv2 spec set (2026-10-06, post-grill)

> **Authorship note.** The assigned vector reviewer died to repeated transient API
> errors (four attempts, `400 All target providers failed`) leaving only a skeleton.
> This report is a **main-agent** pass over the two vector files, covering the
> brief's vector hunts and the prior `VEC-1…VEC-13` list. It is shorter than a full
> family pass and does not claim the exhaustive coverage the other family reports
> have. Every row below was verified against the working tree.

**Files reviewed:**
- `block_spec_cl/LSQv2_VectorLSQ_SubBlock_Spec.md` (235 lines)
- `block_spec_cl/LSQv2_MergeBuffer_SubBlock_Spec.md` (227 lines)

**Authority read:** ADR 0043 §1, §2, §6a, §7, §8, §11(Q40), §12 R6, §14 G-11/G-12,
§15 R2/R5, §16 `g-V4`/`g-V5`/`g-V6`/`g-V7`…`g-V10`/`g-P9`, §17 `g-V3`.

## Verdict

1. **FAITHFULNESS — clean.** Every vector ruling with a site in these two files is
   present at a real site: the coalescing + bank-split law (§2/§3.1/§3.1a), the
   `SEGMENT ∧ nf = 0` hard raise (R6), the zero-participation vacuous completion
   (R2), per-uop `create_vec_load` + the below-`vstart` value-write skip (Q40/`g-V6`),
   the `g-V7`…`g-V10` corner rulings, `g-V4`/`g-V5`'s call shapes, the G-11 free
   condition with R5's scope, `dest_vec_reg`/`reg_offset`, and the `uop_id` key.
2. **SUPERSESSION — clean except the §8 register.** No retired term survives as live
   normative text in either file (`vec_inactive`, `vec_active`, `reg_offset`,
   `old_vd_write`, `range_echo`, `flow_map`, `lsqIdxStart/End`, `mark_range_committed`,
   `ByteMaskW` are all strike notes). The one defect is the **`§8` header/row
   wording** (`[g-V6]…[g-V10]` presented as "the OPEN …" — VEC-14 below).
3. **CONSISTENCY — clean.** The byte→bank→`bankaddr`→line-offset mapping and its
   **reverse** (the return beat's `line + bankaddr → element byte` key set, MB:48/83/165)
   are stated consistently and in the right direction.
4. **SELF-CONTAINMENT — good.** `uopNum` is clamped to `{1,2,4,8}` with `uopNum_max = 8`
   as the stated basis for `VecUopEntries`/`VStdEntries`/`MB ≥ 8`; `mb_index`/`lq_idx`
   have producers (`execute_vec_load`); `seqnum`'s producer is ruled (`g-V8`). Residual
   known-open: MB §8 #6's `seqnum` upstream leg (self-declared, cross-file).
5. **COHERENCE — clean.** The VEC-1 falsifier is closed by the natural-alignment
   invariant (MB:87): every flow is naturally aligned to its own byte extent, so no
   flow straddles a line and `cflow_count ≤ issued flows` holds.

## Findings

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| `VEC-14` | MEDIUM | `LSQv2_MergeBuffer_SubBlock_Spec.md:209`–`213`, `:216` | §8's table presents five items each as "**the OPEN …**" (`the OPEN Q40 re-write-vs-skip pin` … `the OPEN "wrong-value / reasoning resume" note`) and its header still reads `## 8. Open Items (flagged — ADR-silent; for the architect)` — while the same rows' second cells rule all five (ADR §16/§17), and §8's own body at `:218` says "**The `[g-*]` grill closed this file's open list**". A reader who trusts the header/first-cell sees five open architect questions. (Same defect as the systemic MA-8; reported here as the family's home.) | ADR §16/§17 (`g-V6`…`g-V10`) | Restate the first cells as struck (`~~the … pin~~`) or "(formerly open)", and amend the §8 header (the body already carries the closure). |

**Counts:** MEDIUM 1. No BLOCKER/HIGH/LOW/EDITORIAL in this file-specific pass.

## Ruling → spec coverage table (vector rulings)

| Authority ruling | Home | Applied? | Note |
|---|---|---|---|
| §1 cflow coalescing by line membership + bank-conflict split; banks = `VLENB` | VectorLSQ §2:78–87, §3.1:99, §3.4:121–128 | Yes | split law = max bank multiplicity |
| §1 byte *n* → bank *n*; `bankaddr = log2(64/VLENB)`; reverse map for the return | MB:48, :83, :165; VectorLSQ §2 | Yes | direction verified both ways |
| §12 R6 `SEGMENT ∧ nf = 0` hard raise | VectorLSQ §3.1 #1 | Yes | derived-from-`nf` rationale present |
| §15 R2 zero-participation vacuous completion | MB:89, :155, :203 | Yes | predicate = `[vstart, min(vl,vl_eff)) ∩ mask` |
| §11 Q40 per-uop `create_vec_load`; `g-V6` below-`vstart` skips the write | MB:19, :56, :66; VectorLSQ | Yes | |
| §16 `g-V7`/`g-V8`/`g-V9`/`g-V10` | MB:108, :110, :114, :116 | Yes | all four ruled + test rows |
| §16 `g-V4`/`g-V5` call shapes; `g-V4-adjacent` split | MB:36, :46; VectorLSQ §8 | Yes | |
| §14 G-11 + §15 R5 record-free scope | VectorLSQ §2, §8 | Yes | scope note present |
| §14 G-12 owner = the PARENT; `VecLSQUop` shape-only | VectorLSQ §3.3 #2 | Yes | VectorLSQ disclaims the computation |
| §1 B-5 `dest_vec_reg`; `reg_offset` retired | MB, VectorLSQ §7 | Yes | strike notes only |
| §17 `g-V3` `VecUopEntries = uopNum_max = 8`; `g-P9` EEW=64 | VectorLSQ §2:78, §3.1:99, §3.4:123, §4:146, §7; MB §2 | Yes | **VEC-1 fixed at five sites + the alignment invariant at :87** |

## Prior-review findings (VEC-1…VEC-13)

| Prior ID | Fixed at HEAD? | Evidence |
|---|---|---|
| `VEC-1` (HIGH — `UNIT_STRIDE_WHOLE` 8 B slice with no EEW domain ⇒ a flow can straddle a line) | **Fixed** | VectorLSQ §2:78 "**requires `EEW = 64` (VEC-1 fix)**"; §3.1:99; §3.4:123; §4 #5:146 (whole-chunk is load-only); and the **natural-alignment invariant** at :87 states the property `cflow_count ≤ issued flows` rests on |
| `VEC-2` (HIGH) | Fixed | whole-chunk `EEW=64`/load-only stated at three sites; `§4 #5:146` |
| `VEC-3`…`VEC-7`, `VEC-9`…`VEC-13` | Not individually re-verified in this shortened pass | see `04_vector.md` skeleton for the assigned list |
| `VEC-8` (a mutually-stale cross-file flag) | Superseded | the flag pair is tombstoned in §8 |
| `VEC-10` (the byte-key struct's fields never defined) | **Fixed** | MB:83 defines the key set (`line + bankaddr → element byte`), and :48 types the beat payload |
| `VEC-11` (G-11's rationale) | **Fixed** | VectorLSQ §2 carries the free-at-accept rule with the scope note |

## Items checked and found clean

- `uopNum` `{1,2,4,8}` clamp stated once (Block §2.1) and cited; `uopNum_max = 8` is
  the stated size basis for `VecUopEntries`, `VStdEntries`, and `MB ≥ 8`.
- The reverse bank map is stated in the correct direction at MB:48/83/165 with a
  dedicated test row (`test_reverse_bank_map.py`).
- `vec_exec_context`'s ONE producer (parent W2a) — VectorLSQ §1.2 states it is **not**
  the producer (consistent with MB:20/47).
- The `four` vs `five` frontier question does not touch these two files' own text
  (their frontier references are consumer-side and cite Block).
- No live use of `reg_offset`, `vec_inactive`, `vec_active`, `old_vd_write`,
  `range_echo`, `flow_map`, `lsqIdxStart`/`lsqIdxEnd`, `mark_range_committed` — all
  hits are strike/tombstone notes.
