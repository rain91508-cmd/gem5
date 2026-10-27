# A6b — the testbench contract (`LSQv2_TestbenchInjection_Spec.md`, 176 lines)

**Scope reviewed.** ADR 0043 requirements homed in this file: §14 G-1/G-2(+E5)/G-3(+F1-A)/G-7(ii)/G-11/G-12, §15 R1(→§20 M2)/R2/R4/R5, §16 `g-1`/`g-P6`/`g-P5`/`g-L11`, §17 `g-17`/`g-22`/`g-P4`/`g-V4`/`g-frag1`, §18 `g-9`, §19 `g-7`/`g-10`, §20 M2/M4/M5/M6 + the `uops[]`→`ls_insts[]` split; plus the round-3 "load-side beat shape" fix, §5 determinism, the TB↔DUT port seam, §4-vs-§6 obligation coverage, §8 Open Items, and **every self-attestation in the file**.

**Method.** Read the file end-to-end in windows; extracted ADR 0043 §14–§20 normative statements; for each, read the named homes (`LSQv2_Block_Spec.md` §2.1/§2.5/§2.6/§3.1/§3.4/§3.5(a)/§5/§7, `LoadUnit §1.1`, `StoreUnit §1.1/§1.2/§6`, `VectorLSQ §2/§1.1/§3.1/§6`, `Parent §1.2b/§3.4/§6`, `PSQ §1.1/§3.0/§6/§8`, `LQSupport §1.1a`, `StoreSetCL §5/§6/§8`, `DTLBProbeCL_SubBlock_Spec.md`) and grepped the full 15-file set for each mechanism's key tokens; tested each `grep = 0` / "verified / matches / confirmed" claim in this file against the live text; cross-checked `pymtl3/o3-block-tests/Testbench/conftest.py`, `_run_one_test_worker.py`, `tools/run_o3_trace.py`, `tools/sched_order.py`.

---

## 1. Verdict tally

| Verdict | Count |
|---|---|
| **APPLIED** | 30 |
| **PARTIAL** | 7 |
| **MISSING** | 3 |
| **CONTRADICTED** | 3 |
| **OVERCLAIM** (false/unachievable self-attestation) | 4 |
| **N/A** | 2 |
| **Total requirement rows** | **49** |

Attestations tested separately: **17 true · 4 false · 5 unachievable (historical) · 2 mixed** (§6.1).

---

## 2. S1 findings (an implementer builds the wrong hardware)

### R-1 The vector uop stub's `VecLSQUop` payload omits `dest_vec_reg` (and five more fields Block declares) — CONTRADICTED, S1
- **Requirement (ADR §1 + Block §3.5(a) contract):** the stub's whole job is to "emit synthetic VLEN-sized vector uops conforming to Block §3.5(a)"; Block's `VecLSQUop` listing carries `isvec, nsLsElem, vl, vstart, sew, lmul, eew, nf, uopIdx, field_idx, chunk_idx, vecMode, vma, vta, fof, sext, entry_id, dest_vec_reg`.
- **Home checked:** `LSQv2_TestbenchInjection_Spec.md:64-65` (API row + decomposition row) and `:154` (`test_vec_uop_stub.py`); `LSQv2_Block_Spec.md:320-348`.
- **What the text says:** TB:65 — "each carrying its own `nsLsElem`, `vl`/`vstart` pre-slices, `uopIdx`, `vecMode`, `vma`/`vta`, `fof`, `sext`."
- **Consequence:** `grep -c dest_vec_reg` in this file = **0**; `chunk_idx` = 0; `sew` = 0; `lmul` = 0; `isvec` = 0; `eew` = 0 in the payload row (it appears only inside the derivation tuple). Block:337-344 marks `dest_vec_reg` "**REQUIRED on the load path**" — it feeds the MergeBuffer `alloc_slot` payload, `create_vec_load`, and `sb_setReg`'s vector variant, and "**nothing else feeds it in**". A stub built from TB:64-65 therefore emits vector-load uops with **no destination register**, so every vector-load completion / scoreboard-writeback assertion runs against a DUT that was never handed the destination: the test passes vacuously rather than failing. `chunk_idx` (Q-4, "LANDED" at VectorLSQ:251) is likewise unreachable, so the INDEXED-with-chunking path has no producer.
- **Suggested fix:** enumerate the payload as Block §3.5(a) does — state that the stub fills all fields of `VecLSQUop`, and add `dest_vec_reg`/`chunk_idx`/`field_idx` (and the `sew`/`lmul`/`eew`/`isvec` encoding fields) to §6's `test_vec_uop_stub.py` row as a hand-off assertion.

---

## 3. S2 findings

### R-2 The scalar stub passes `ssid` on `execute_store_addr` — a field its own authority deleted — CONTRADICTED, S2
- **Requirement (§20 / StoreUnit §1.1):** the v2 scalar store payload is `(tid, vsq_id, vaddr_operands, size, rob_idx, pc, flags{…}, cluster_id, iq_local_id)`.
- **Home checked:** `LSQv2_TestbenchInjection_Spec.md:80`; `LSQv2_StoreUnit_SubBlock_Spec.md:53`; `LSQv2_Block_Spec.md:275`.
- **What the text says:** TB:80 — "`(tid, vsq_id, vaddr_operands, size, rob_idx, pc, flags{…}, ssid)`"; Block:275 — "**`ssid` is REMOVED (RULED 2026-10-07)** — it was a dead field of this payload".
- **Consequence:** an implementer of `emit_scalar_store` supplies a field the port does not carry, and the row's claim that the field sets are LoadUnit §1.1's / StoreUnit §1.1's is false of its own named authority; the stub as written cannot be constructed. The row also omits `cluster_id`/`iq_local_id`, which both authorities carry.
- **Suggested fix:** delete `ssid`, add `cluster_id, iq_local_id` to both payload tuples.

### R-3 Two live assertions target `VecUopEntries`, a parameter ADR §20 DELETES — CONTRADICTED, S2
- **Requirement (§20, ADR:234):** "`uops[]` → `ls_insts[]`, and **`VecUopEntries` is DELETED**."
- **Home checked:** `LSQv2_TestbenchInjection_Spec.md:18` (G-11 bullet) and `:158` (`test_empty_participation_uop.py`); `LSQv2_VectorLSQ_SubBlock_Spec.md:3/:206/:235/:245`; `LSQv2_Block_Spec.md:177`.
- **What the text says:** TB:18 — "its `test_uop_record_free` counterpart asserts the **`VecUopEntries`** slot is released there"; TB:158 — "the **`VecUopEntries`** record + VLQ entry + MB slot all free".
- **Consequence:** VectorLSQ §6 renamed that test (`test_uop_record_free.py` now asserts "on the instruction record", VectorLSQ:187) and the parameter is struck from Block §2/§2.6; an implementer either re-creates a deleted per-uop table to satisfy the assertion, or the two §6 rows cannot be written. Both rows also restate the §15 R5 scope note while naming the wrong record (`uops[]` at TB:168; the *former* `uops[]` is correctly labelled only at TB:18).
- **Suggested fix:** replace both with `ls_insts[rob_idx]` (freed at the instruction's last uop — VectorLSQ:109), and state the R5 scope note against it.

### R-4 The stub never reflects the `uops[]`→`ls_insts[]` / IQ-entry split — MISSING, S2
- **Requirement (§20, ADR:235):** "`ls_insts[]` … holds **only** the cross-uop config (`vecMode/sew/eew/nf/fof/sext`, `vl/vstart/vma/vta`) … Each uop references it by `rob_idx`; the field is **not replicated per-uop**."
- **Home checked:** TB:18 (mentions `ls_insts[]` once, as R5's scope), TB:65/:67/:168 (`uops[]` live, `ls_insts[]` absent from §3 and §6); `VectorLSQ §2/:70/:101`.
- **What the text says:** TB:65 — "each carrying its own … `vl`/`vstart` pre-slices … `vma`/`vta`, `fof`, `sext`."
- **Consequence:** the stub presents the exact cross-uop config per uop that §20 moved into the per-`rob_idx` record, so a test built from §3 will look for a per-uop copy of `vl/vstart/vma/vta/fof/sext` that no longer exists; `emit_vec_instr` has no instruction-level record to write and `test_vec_uop_stub.py` (TB:154) has no assertion that two sibling uops observe one shared instruction record. The IQ-entry half of the split (`entry_id`/`mb_index`/`dest_vec_reg` riding the IQ entry) is likewise unmentioned.
- **Suggested fix:** state that `emit_vec_instr` writes one `ls_insts[rob_idx]` for the instruction and each emitted uop references it, and add an §6 assertion that a sibling uop reads (not re-declares) the config.

### R-5 `lifetime_beat_count` is declared and never tested — MISSING (own acceptance clause broken), S2
- **Requirement (§4 #4's own clause):** "…exposed to tests; **at least one test asserts each counter** (acceptance below)."
- **Home checked:** `LSQv2_TestbenchInjection_Spec.md:125` (declared) vs `:150-164` (§6 table).
- **What the text says:** TB:125 — "**`lifetime_beat_count`** (K = `DcacheWritePorts` in flight within one VSQ entry …)".
- **Consequence:** `grep -c lifetime_beat_count` = **1** (declaration only) — it appears in no §6 row, so the K-beat in-flight bound §4 #6 asks the responder to assert ("≤ `DcacheWritePorts` beats in flight within one VSQ entry", TB:127) has no test named for it; the file's own "acceptance below" is false for this counter. (PSQ §6 `test_drain.py:283` carries the equivalent, but this file claims the acceptance.)
- **Suggested fix:** add `lifetime_beat_count` to `test_responder_memtype.py`'s beat row, or drop the "each counter" claim.

### R-6 `cmd` intake is presented as ready-to-apply while its implementing port still declares `is_load` — PARTIAL / OVERCLAIM, S2
- **Requirement (ADR §10 C-10; §14 G-7(ii)):** `translate_req` gains the 3-valued `cmd ∈ {ld, st, atom_w}` and the responder keys its answer on it.
- **Home checked:** `LSQv2_TestbenchInjection_Spec.md:124` (§4 #3), `:155` (§6); `LSQv2_Block_Spec.md:286` (ruled); **`DTLBProbeCL_SubBlock_Spec.md:17`** (the responder that must implement it).
- **What the text says:** TB:124 — "the interface is ruled at Block §3.1 and StoreUnit §1.2, so this is an application, **not a new ruling**".
- **Consequence:** DTLBProbeCL:17 still declares `translate_req(tag, vaddr, tid, **is_load: bool**, force_virt)` and `grep -c cmd` in that file = **0**; the file also declares `translate_result(tag, paddr, fault, l1_hit, l1_data)` with no `memory_type`/`epoch`. So §4 #3's obligation — including §6's mandatory "`atom_w` fault case" and "a responder reading a 2-valued `is_load` fails this test" — has **no implementing artifact**, and §4 #3 does not say so (only the `g-P4` bullet at :175 flags an external artefact, and it flags the walk-drain *name*, not `cmd`). The `cmd` seam is the exact defect `status.md:2613` registers as OPEN ("blocks Batch MEM"), but this file presents it as applied.
- **Suggested fix:** add one sentence to §4 #3 naming the DTLBProbeCL E2 addendum as the unbuilt half of this obligation.

### R-7 ADR §17 `g-17` (the two-event ORB data-only free rule) is absent — MISSING, S2
- **Requirement (ADR §17, ADR:192):** "**g-17** — the two-event ORB data-only free rule (STA-consumed or squash) **confirmed + the test**."
- **Home checked:** TB — `grep -c` of `g-17` / `data-only` / `data_only` / `STA-consumed` / `two-event` / `STD-before-STA` = **0,0,0,0,0,0**; `LSQv2_TestbenchInjection_Spec.md:113-116` (the F-M9 capacity table — the file's own ORB surface); `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:351` (where the rule + test *are* recorded), `:279`/`StoreUnit:235` (the order tests).
- **Consequence:** the brief's premise that "the TB confirms it + supplies its test" is not borne out in this file. PSQ §6 owns the assertion, but the *construction* of an STD-before-STA delivery is a harness capability and §3's scalar stub has no order knob: `emit_scalar_store` is specified as "`insert_store` call and **then** `execute_store_addr` (+ `execute_store_data`)`" (TB:80), i.e. a fixed STA→STD order, with no way to deliver data first. A PSQ §6 `test_write_paths.py` row asserting the data-only free therefore has no declared producer here — the file whose §0 says "a sub-block that finds a §6 scenario unconstructible against these surfaces has found a defect **here**" has not checked its own ORB scenario.
- **Suggested fix:** add an ordering knob (`emit_scalar_store(..., std_first=True)`) or a §6 row, and a `g-17` tombstone in §8.

---

## 4. S3 findings (clarity / naming / citation / hygiene — one line each)

- **S3-1** `TB:93` cites "**Block §3.1:276**" for `nonSpecInstReady` — Block:276 is `execute_store_data`; the row is **Block:279** (wrong line cite).
- **S3-2** `TB:131` cites "**Block §3.1:279's** frozen `tlbi_inv(tid)`" — Block:279 is `nonSpecInstReady`; the row is **Block:282** (wrong line cite).
- **S3-3** `TB:175` says "see the **new inconsistencies below**" — no such section exists; `grep -n inconsistenc` in this file returns only `:175` itself (dangling cross-reference).
- **S3-4** `TB:125` declares "the frontier set is FIVE; **nothing in this file may present it as four**" and, in the same sentence, calls `retire_ready_frontier_sample` "the **fourth** VSQ-id prefix pointer"; `TB:18` ("gain the **fourth** sampler") and `TB:156` ("the parent's **fourth** pointer") repeat it — ordinal-of-addition vs cardinal, but it reads as the file contradicting its own rule.
- **S3-5** `TB:67`'s M4 justification says the shape's carrier record "is **freed at the very `execute_vec_load` accept** that needs it" — under §20 `ls_insts[]` frees at the **last** sibling's accept (VectorLSQ:109), and Block:367 carries an explicit ADR-§20 note correcting exactly this sentence; TB does not (stale reasoning, right conclusion).
- **S3-6** `TB:115` defines three knobs but never distinguishes `occupy_credits(k)` ("pre-occupy `k` of the PSQ's `free_credits`") from `prefill_psq(n)` (no gloss) — the third knob's semantics are undefined, so its reader cannot tell whether it duplicates the first.
- **S3-7** `TB:141-144` (§5) never names `PYMTL3_SCHED_PERM_SEED`, the project's actual schedule-order sweep knob (`tools/run_o3_trace.py:198`, `o3-block-tests/Testbench/test_o3_core_v2.py:18`); §6 `test_injection_determinism.py` ("same seed ⇒ identical injection trace across two det=1 runs", TB:164) is weaker than the house discipline. *(Not a wrong-env-var defect: §5 names `PYMTL3_DETERMINISTIC_SCHED=1`, which `_run_one_test_worker.py:55` reads, and the file never names the no-op `PYO3_SCHED_SEED`.)*
- **S3-8** §4 #6 defines the responder's obligations but never names the return ports it consumes (`dcache_load_resp` / `dcache_store_resp` / `dcache_va_probe_resp`, Block:283); `respond_after`/`respond_bytes` say "schedule a response" without a port.
- **S3-9** `TB:80`'s load tuple writes "`lq_idx/sq_idx`" for the **load** — LoadUnit §1.1 (`:58`) has `lq_idx` only; a slash-union invites a `sq_idx` on the load port.
- **S3-10** `TB:124` twice calls the epoch "the responder's epoch **counter**" while §4 #4/#10 and §8 #g-P4 correctly call it a **level**; mixed carrier language next to the level-sampler rule.
- **S3-11** `TB:168`'s §7 still writes "with **`squash`/`trap`/`mispredict` = 0 occurrences**" in a present-tense sentence about the A8 pass (they are now 12/0/5) — historical-measurement phrasing inside a delta section.
- **S3-12** `TB:16`/`:168` cite `conftest.py:209-219` — **verified true** (exactly the four monkey-patched memory callers: load/store PA + VA probe req/pa), recorded here only because every other line cite in the file was wrong.

---

## 5. Full requirement checklist

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| 1 | G-2: `StoreToDCacheReq` gains a `VLENB`-wide beat-data field + per-byte bank map | APPLIED | ADR:146; `Block:288`; `TB:127`; `TB:172` |
| 2 | G-2/E5: D-Cache read/write width aligns to `VLEN`; `LoadToDCacheReq` widens symmetrically | APPLIED | `Block:287`/`:315`; `TB:127` ("`VLEN-bank-parallel`", "`VLENB`-wide", "degenerate case") |
| 3 | **Round-3 finding: TB must carry the load-side beat shape `data`+`bank_map`+`idx`+`is_frag1`+`memory_type`** | **APPLIED (FIXED)** | `TB:127` — `LoadToDCacheReq(paddr, size, data, bank_map, idx, is_frag1, memory_type)`; `Block:287` — **identical** |
| 4 | **Round-3 finding: the TB's attestation that it matches Block must now be TRUE** | **APPLIED — attestation VERIFIED TRUE** | field-by-field equality TB:127 ↔ Block:287; `LoadUnit:72` also identical (it names `LoadUnit §1.2` as authority — `Block:287` defers to it, and both agree) |
| 5 | Responder asserts the load-side fields incl. `bank_map` as received + `idx`/`is_frag1`/`memory_type` | APPLIED | `TB:127` (i); `TB:155` §6 beat row |
| 6 | Responder records `bankaddr`-level placement so non-contiguous keys round-trip (H13) | APPLIED | `TB:127` (iii); `TB:154`/`:155` |
| 7 | G-7(ii) / `g-P4`: responder epoch advances at WALK-DRAIN, never on `tlbi_inv` | APPLIED | ADR:151/:194; `TB:124` (PAR-4); `TB:131`; `TB:162` |
| 8 | `g-P4`: TB samples `tlb_walk_done` as an epoch **LEVEL**, loss-latch stays with the consumer | APPLIED | `TB:125` ("epoch level per cycle"); `TB:137` ("**level**"); `TB:175` ("level sampler, not a pulse counter … loss-latch obligation stays with the consumer") |
| 9 | **Verify the "addendum is not-yet-authored" claim** (`DTLBProbeCL_SubBlock_Spec.md`) | **APPLIED — claim TRUE (still unauthored)** | that file: `memory_type`=0, `epoch`=0, `tlb_hint`=0, `atom_w`=0, `isCacheable`=0, `PMA`=0, `PBMT`=0, `cmd`=0; `:48` declares `translate_result` with **5** fields; `:17` still `is_load`; corroborated by `status.md:2613` (OPEN, 2026-10-08) |
| 10 | §15 R2: stub can emit a zero-participation uop | APPLIED | ADR:169; `TB:18`; `TB:70` (`vstart_resume`/`vstart ≥ vl`/mask knobs) |
| 11 | §15 R2: responder asserts NO beat / NO LRQ entry / NO cflow while `create_vec_load` fires | APPLIED | `TB:18`; `TB:158` (incl. the arrival-only wedge negative) |
| 12 | §15 R5: free-at-accept scoped to the VectorLSQ instruction record; stub must not assert coalesce-state loss | PARTIAL | scope sentence correct at `TB:18`, but records `uops[]` at `TB:168` and `VecUopEntries` at `TB:18`/`:158` (→ R-3) |
| 13 | §20 M2: knobs change the **watermark** only; no port added; no child state behind an unobserved port | APPLIED | `TB:115` — "they change the **watermark**, never the functional path — no port is added, no child state is written behind a port the DUT would not see" |
| 14 | §20 M2: the DUT's four mutators remain the only credit arithmetic the assertions observe | APPLIED | `TB:115` names all four verbatim ("admission `reserve_credits` keyed by `vsq_id`, the STA release, the drain free, the squash cancel return"); `TB:125` four-term form; `TB:155`/`:161` |
| 15 | §20 M2 knob descriptions match the amended mutator list (no pre-§20 key) | APPLIED | no `credit_return`-carrier text survives (`grep credit_return` = 0 in this file) |
| 16 | §20 M2: `prefill_psq(n)` is a distinct, described knob | PARTIAL | `TB:115` — no gloss; overlaps `occupy_credits(k)` (S3-6) |
| 17 | §17 `g-17`: TB confirms the two-event ORB data-only free rule + supplies its test | **MISSING** | `grep g-17|data-only|STA-consumed|two-event|STD-before-STA` = 0; rule+test homed at `PSQ:351` only; no STD-first knob in `TB:80` (R-7) |
| 18 | §16 `g-1`/`g-P6`: LRQ FreeList `alloc_width = MaxFlowNum`; LQSupport `alloc_width = MaxFlowNum` | APPLIED (no TB-side assumption) | `grep alloc_width` in this file = 0; `LQSupport:34-35`, `Parent:278`, `Block:580` carry the ruling; `TB:116` cites only `LQSupport §6 test_psq_orb_freelist.py` |
| 19 | §17 `g-22`: TB must **not** restate `SSITEntries`/`LFSTEntries`/`strictResetPeriod`/`StoreSetClearThreshold` | APPLIED | all four = **0** occurrences; values live at `Block §2.2` / `StoreSetCL:149` |
| 20 | §18 `g-9`: `slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0; no TB shadow | APPLIED | `TB:24`/`:174` agree with ADR:203 and `StoreSetCL:172`/`:220`; both legal drivers named; "no testbench-only shadow" |
| 21 | §1: stub emits a **legal** uop set per ADR §1 (LMUL uops, static flow counts) | APPLIED | `TB:65` (LMUL/nf/EEW slicing, `uopNum` cap); `TB:66` (`nsLsElem` from `(VLEN,EEW,vecMode,nf)`, never `vl`); `TB:154` invariance-under-`vl`-sweep test |
| 22 | §1/§3: stub `VecLSQUop` payload complete per Block §3.5(a) | **CONTRADICTED** | `TB:64-65` omits `dest_vec_reg` (REQUIRED, Block:337-344), `chunk_idx`, `field_idx` (as a payload field), `sew`/`lmul`/`eew`/`isvec` (R-1) |
| 23 | §20: stub presents cross-uop config **once per instruction**, not per uop (`ls_insts[]` / IQ split) | **MISSING** | `ls_insts[]` absent from §3/§6; `TB:65` replicates `vl/vstart/vma/vta/fof/sext` per uop (R-4) |
| 24 | G-11: the stub drives the accept edge and `test_uop_record_free` asserts the record release | **CONTRADICTED** | `TB:18` asserts "`VecUopEntries`", deleted by §20 (ADR:234); correct form at `VectorLSQ:187` (R-3) |
| 25 | G-12: stub carries **none** of the five ordering marks | APPLIED | `TB:18` — "the stub therefore **carries none of the five**"; consistent with `Block:394` |
| 26 | M4: uop shape rides **both** vector execute ports, on every emit | APPLIED | `TB:67` both ports verbatim `(vecMode, eew, nf, vl, vstart, nsLsElem)` + `mb_index`/`lq_idx`; matches `Block:364-365`, `LoadUnit:59`, `VectorLSQ:47-48` |
| 27 | M4: stub emits a self-consistent tuple; DUT asserts against the port's own fields | APPLIED | `TB:67` "emits a SELF-CONSISTENT tuple"; `TB:154` |
| 28 | M5: store translate responder keys on `(idx, is_frag1)` with `is_frag1` = line index | APPLIED | `TB:128`/`:83`/`:155`; matches `Block:139-140`, `StoreUnit:66`/`:116` |
| 29 | M5: scalar stub presents **ONE `idx`**, never two distinct `idx`s | APPLIED | `TB:83`; `TB:159` |
| 30 | M6: `write_addr` is per-cflow, one slot per call, ≤ `storeAddrPorts + VStoreAddrPorts` | APPLIED | `TB:125` states the exact per-cflow probe shape and the "must not assume a single call per uop" rule |
| 31 | §15 R4: two ordinary cflows, VSQ link-list order, each with its own `memoryType` | APPLIED | `TB:128`; `TB:20`; `TB:155` |
| 32 | F-25: one named stale-epoch injection makes `epoch_stale_drop_count` decidable | APPLIED | `TB:124` (`stamp_epoch`); `TB:136`; `TB:155` |
| 33 | §4 #4: frontier set is **FIVE** (`st_addr_ready`,`drain`,`visibility`,`retire_ready`,`data_ready`) | APPLIED | `TB:125`/`:155`/`:137`/`:168` — all three sites say five; matches `Parent:145`, `Block:389`. *(S3-4: "fourth pointer" coexists)* |
| 34 | G-3 + F1-A: `retire_ready_frontier_sample` asserts hold **and** settled escape | APPLIED | `TB:125`; `TB:156` (escape + barrier clause) |
| 35 | F-51: `visibility_frontier_sample` exists; RAW §6's three cases assertable | APPLIED | `TB:125`; `TB:157` |
| 36 | `g-L11`: `data_ready_frontier_sample` + `sq_empty_sample` complete the set | APPLIED | `TB:125`; `TB:155` |
| 37 | §19 `g-7`: `bc_free_sq_sample` = `min(VSQ-free, floor(free_credits/2))` | APPLIED | `TB:137` — **identical** to `Block:295` |
| 38 | PAR-19: `free_credits`/frontiers/epoch are test-only probes, off Block §3.1's Status surface | APPLIED — **attestation TRUE** | `TB:125`'s enumeration matches `Block:296` exactly (4 fields) |
| 39 | §4 #4's own clause: "**at least one test asserts each counter** (acceptance below)" | **MISSING** (false) | `lifetime_beat_count` declared `TB:125`, absent from §6 (`TB:150-164`) (R-5) |
| 40 | §4 #3 `cmd` intake is applicable (3-valued class at the responder) | **PARTIAL / OVERCLAIM** | `Block:286` ruled; `DTLBProbeCL:17` still `is_load`, `cmd`=0 there (R-6) |
| 41 | §3 scalar stub field sets = LoadUnit §1.1 / StoreUnit §1.1 | **CONTRADICTED** | `TB:80` carries removed `ssid`; omits `cluster_id`/`iq_local_id`; `StoreUnit:53`, `Block:275` (R-2) |
| 42 | §3 scalar `nsLsElem = 2` split law asserted, never stub-passed | APPLIED | `TB:82` — "`nsLsElem` value is a DUT-side reservation the TB asserts, never a number the stub passes in"; `TB:159` |
| 43 | §5 det=1 is the real deterministic flag; injector FIFO-by-cycle | APPLIED | `TB:141` `PYMTL3_DETERMINISTIC_SCHED=1` — read at `_run_one_test_worker.py:55`; `TB:141-143` |
| 44 | §5 seeds explicit/recorded/identical for A/B | PARTIAL | `TB:144` sound, but never names `PYMTL3_SCHED_PERM_SEED` (S3-7) |
| 45 | §5 must not name a no-op seed var | APPLIED | `grep PYO3_SCHED_SEED` in this file = 0 (it is a documented no-op — `docs/session_log.md:1754`) |
| 46 | I5/I6: ≤ 1 call/port/cycle; injection API must not perturb scheduling | APPLIED | `TB:17`; `TB:41`; `TB:85`; `TB:142` |
| 47 | **TB drives/samples vs DUT-declared ports** (snoop_inv/resp, nonSpecInstReady, ic_squash, tlbi_inv, both PA reqs, VA probe, `translate_result`, `bc_free_sq_entries`) | APPLIED | all present at `Block:279-295` with matching shapes; `stale_count`/`has_stale` are LRQ/PSQ/LoadUnit/StoreUnit internals via parent W16 (`LRQ:70`, `PSQ:54`) and the TB **does not claim them** → no seam defect |
| 48 | §8: no live "STILL OPEN" for a flag ADR has ruled | APPLIED | `grep 'STILL OPEN\|still open'` = **0**; §8's five bullets are all CLOSED/RULED; status line `TB:176` accurate |
| 49 | §6 tests all have obligations / obligations all have §6 tests | PARTIAL | every §6 row traces to a §3/§4 obligation; the one reverse gap is `lifetime_beat_count` (R-5). *Context: `pymtl3/o3-block-tests/LSQv2_*` = **0** directories, so **all** §6 rows in all 15 files currently dangle (systemic `F-56`, `status.md:2618`) — not a TB-specific defect.* |

---

## 6. Self-attestations — every one tested

### 6.1 Test results

| # | Claim (file:line) | Result |
|---|---|---|
| A1 | `:18` "`grep G-1\|G-3\|G-12` in this file returned 0 before it" | **UNACHIEVABLE** — historical; current count = 8, untestable at HEAD |
| A2 | `:22` "**No conditional or pending wording survives in this file**" | **TRUE** — 7 `conditional` hits, all inside the meta-clause "unconditional, not conditional" (`:18/:124/:127/:128/:168/:172`) |
| A3 | `:23` "`grep -n 'UnalignQueue\|uq_pending\|xhold'` returns deletion notes only" | **TRUE** — 6 `UnalignQueue` hits (`:20/:23/:128/:155/:168/:173`), all deletion/tombstone; `uq_pending`/`xhold` = 0 outside them |
| A4 | `:168` "`grep UnalignQueue\|uq_pending\|xhold` = deletion notes only" | **TRUE** (same sweep) |
| A5 | `:168` "**no surviving conditional phrasing, zero**" | **TRUE** |
| A6 | `:172` "**no surviving conditional phrasing here — zero**" | **TRUE** |
| A7 | `:127` "**No 'Block resolution pending' text survives in this file**" | **TRUE** — sole occurrence is inside the claim itself |
| A8 | `:172` "Block §2.1/§3.1 state the shape" | **TRUE** — `Block:159` (`ElemDataW` row), `Block:287`/`:288` |
| A9 | `:172` "This spec was the last file still presenting it as open (PAR-2/MC-7d)" | **UNACHIEVABLE** — historical |
| A10 | `:168` "with `squash`/`trap`/`mispredict` = **0** occurrences" | **UNACHIEVABLE as a current fact** — now 12/0/5; phrased as the A8 pass's past state but sits in a present-tense §7 (S3-11) |
| A11 | `:25` "11 constructable / 7 observe-only / 14 NOT constructable **of the 32** scenarios" | **UNACHIEVABLE** (11+7+14 = 32 ✓ internally consistent; measurement not re-derivable from the file) |
| A12 | `:125` "**at least one test asserts each counter (acceptance below)**" | **FALSE** — `lifetime_beat_count` has no §6 row (R-5) |
| A13 | `:125` PAR-19: Status surface "carries only `free_lq_entries`/`free_sq_entries`/`has_stores_to_wb`/`update_next_cycle`" | **TRUE** — `Block:296` is that exact list |
| A14 | `:124` "`translate_result` has **no `cmd`** field … row is `(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch)`" | **TRUE** — `Block:277` |
| A15 | `:124` "Block §3.1's `translate_req` row: `(tag, vaddr, tid, cmd, force_virt)`" | **TRUE** — `Block:286` |
| A16 | `:175` "the addendum itself is a separately-flagged, **not-yet-authored** artifact" | **TRUE** (independently re-verified — see §5 row 9) |
| A17 | `:175` "see the **new inconsistencies below**" | **FALSE** — no such section; `inconsistenc` occurs only at `:175` (S3-3) |
| A18 | `:24`/`:174` "`slvpredctl.VEC_LFST_ENABLE` = bit 9 of `0x5C2`, reset 0" | **TRUE** — ADR:203; `StoreSetCL:172`/`:220` agree |
| A19 | `:174` "`StoreSetCL`'s `test_vector_lfst_csr.py` … runs before and after parameterization" | **mixed** — file exists (`StoreSetCL:172`) = TRUE; parameterization claim **UNVERIFIED** (no implementation exists) |
| A20 | `:93` "`nonSpecInstReady` (Block §3.1:276 …)" | **FALSE** — `Block:276` = `execute_store_data`; actual = `Block:279` (S3-1) |
| A21 | `:131` "Block §3.1:279's frozen `tlbi_inv(tid)` port" | **FALSE** — `Block:279` = `nonSpecInstReady`; actual = `Block:282` (S3-2) |
| A22 | `:16`/`:168` "`conftest.py:209-219` (the four monkey-patched memory callers)" | **TRUE** — verified: load/store PA req + VA probe req/pa, 4 ports at 209-219 |
| A23 | `:84` "`bc_free_sq_entries[tid] = min(VSQ-free, floor(free_credits / 2))`" | **TRUE** — `Block:295` verbatim |
| A24 | `:71` "`lsqIdxEnd − lsqIdxStart` … retired with the range echo" | **TRUE** — `Block:348` |
| A25 | `:173` "`g-12` … was closed by the same R4 and is not this spec's item" | **TRUE** — `Block:316` closes `[g-12]` by construction |
| A26 | `:176` "**No flag in this file is open**, and no `[g-*]` id was created by any pass" | **TRUE** — §8 has 5 bullets, all CLOSED/RULED; 0 `STILL OPEN` |
| A27 | `:155` "the frontier set asserted as **FIVE** … a reader finding four is the defect Parent §6 names" | **TRUE** — `Parent:145`/`:245` |
| A28 | `:115` "the DUT's own mutators … ADR §20 M2's four … remain the only credit arithmetic" | **TRUE** — all four named, key `vsq_id` correct |
| A29 | `:67` "the ruled 10-field-plus-shape form, Block §3.5(a)" | **TRUE** — `Block:364-365` |
| A30 | `:127` "(mb_index, rob_idx, entry_id, keys, data) is NOT on this channel" | **TRUE** — `Block:287`/`:288` carry no such tuple; `LoadUnit §1.1`/`MergeBuffer §1.1` do |

### 6.2 Summary

**17 TRUE · 4 FALSE (A12, A17, A20, A21) · 5 UNACHIEVABLE/historical (A1, A9, A10, A11, + A19's second half) · 2 mixed (A16 handled as TRUE above, A19)** — i.e. of the 7 attestations presented as currently checkable and material, **5 are true, 4 are false, 5 are unachievable**; no attestation is *materially* false in the way the round-3 `bank_map` one was (that one, §5 rows 3-4, is now **verified true**).

---

## 7. Flags for the architect

1. **The DTLBProbeCL E2 addendum remains unauthored and now blocks a §6 test this file declares mandatory.** `TB:124`/`:155` require an `atom_w`-against-a-store-only-page fault case and a negative control "a responder reading a 2-valued `is_load` fails this test" — but `DTLBProbeCL_SubBlock_Spec.md:17` still declares `is_load: bool` and the file has 0 occurrences of `cmd`/`memory_type`/`epoch`/`tlb_hint`/`PMA`/`PBMT`. `Block §5.3:476` and `TB §8:175` both point at this artifact; `status.md:2613` registers it OPEN and "blocks Batch MEM". **This file presents the `cmd` application as "not a new ruling" without naming its unbuilt half.** Owner needed.
2. **The §20 `ls_insts[]`/IQ-entry split has no TB-side carrier.** §3/§6 of this file still speak in the pre-§20 vocabulary (`uops[]`, `VecUopEntries`), and the stub has no instruction-level record to write nor an IQ-entry notion for `entry_id`/`mb_index`/`dest_vec_reg`. `status.md:2615` already registers the IQ half as "unsatisfiable as ruled"; the harness half is not yet registered.
3. **`dest_vec_reg` is REQUIRED on the vector-load path and the TB's stub never supplies it** (R-1). Until this lands, every vector-load completion assertion in §6 of the dependent files is vacuously satisfiable. This is the highest-consequence single line in this review.
4. **`g-17`'s construction capability is undeclared.** PSQ §6 asserts the two-event data-only free; §3's scalar stub fixes STA→STD order with no knob, and this file is the declared sole external producer (`TB:28`).
5. **Systemic, not TB-specific:** `pymtl3/o3-block-tests/LSQv2_*` = 0 directories, so every §6 row in all 15 files dangles (`F-56`, `status.md:2618`). `Block §0 I8`'s "zero dangling test paths" reads as met. Not counted against this file.
