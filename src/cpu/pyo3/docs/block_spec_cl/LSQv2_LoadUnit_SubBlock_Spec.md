# LSQv2_LoadUnit — the s0–s3 load pipeline + Vector-LDU cflow coalescing — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (ports/sizes), §3.3–§3.4 (E2/E3 memoryType), §5 (memoryType authority), §3.5 (vector uop), §3.6 (publication table / internal interfaces)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W2/W3/W5/W6/W8/W11/W16
> **Consumes:** VLQ (`mark_committed`), RAR (`alloc_and_query`/`revoke`), RAW (`register`/`revoke`), LRQ (`enqueue`/`reissue_out` — the cflow's home), PSQ (`forward_query` + the parent-published VSQ-id frontiers), StoreSet (dependency mark, dispatch-time), MergeBuffer (cflow return-beat scatter sink)
> **Behavioral reference:** XS `NewLoadUnit.scala` (XS spec §5.1–§5.4, §8.3)
> **v1 reference:** `LQCoreCL_SubBlock_Spec.md` §3.3 (the execution path this replaces)
> **Implementation:** `pymtl3/o3/lsq_v2/load_unit_cl.py`
> **ADRs carried:** ADR 0005 (two-fragment split — now line-granular, ADR 0043 §11), ADR 0015 (VIPT probe — consumed, not owned), ADR 0020/GAP-4B (strictly-ordered re-execution → `C_SO`/`C_ST`), ADR 0022 (req tag), ADR 0024 D3 (LQ+SQ pair), ADR 0033 §10/§12 + Q13 (completion signals; entry-deduped compensation per Q36), ADR 0039 (FaultInfo), E2/E3 (memoryType slices), **ADR 0043 §1/§6a/§10/§11 (cflow coalescing, per-uop gates, AMO-DRAIN + C-2, TLBI stale-on-entry, fu_early_complete dedupe — the authority for this spec's vector/cflow mechanisms; Block I12/I16/I17 in their rewritten Wave-1 forms)**

The LoadUnit is the load execution pipeline: `LoadPorts` independent scalar instances (Block §2.3) plus the **Vector-LDU coalesce stage** (§3.1a) that turns a vector uop's active flows into cflows. Every pass runs four stages — arbitrate at **s0**, translate at **s1**, query at **s2**, decide at **s3** — and is *stateless per pass*: the v1 per-entry load FSM is gone; everything a pass needs rides its stage latches, and everything it decides lands exactly once in an external structure (writeback, LRQ entry, or a violation signal). The cflow — not the flow — is the runtime access unit on BOTH sides: **one translation + one dcache beat per cflow; a 64 B line never crosses a 4 K page** (ADR 0043 §1). One sentence: **coalesce, gate, translate, query, decide — one cflow per pass, one LRQ entry per cflow.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **Stage-map adjudication (normative):** RAR `alloc_and_query`, RAW `register`, and PSQ `forward_query` are **s2** calls; their responses are registered and consumed at **s3** (parent W3; PSQ §1.2/§4; RAR §1.2/§4). This supersedes the looser "s1 … + forward query" wording of spec-set card 9 and Block §6's scalar-load walk (editorial alignment is a cutover-gate item; the behavior is as stated here). Rationale: v2 forwarding is single-stage **PA-based** (PSQ §3.3) — no PA exists before the s1 translate result — and the s2→s3 pairing aligns the forward response with RAR's 2-cycle detect.
- **ADR 0043 §1 (cflow form of the pipeline):** the vector execute ports carry the full address-operand set (`execute_vec_load(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` — Block §3.5(a)) read by **ReadOperand (Phase A)**; VectorLSQ/LoadUnit never reads a register and never uses a dispatch-time register value for addressing (Q-2). **A replayed cflow re-translates and re-queries from its LRQ entry's stored resolved address (line + bank map) — the operand group is never re-read on replay.**
- **ADR 0005 (misaligned split) as amended by ADR 0043 §11 — line granularity, scalar only:** in-line misalignment (any bank pattern, incl. 16 B-crossing) = ONE cflow **natively** (the per-byte bank map represents it); line-crossing = one cflow + its high-side completion (the `hold.frag0` splice **generalized to line granularity**). **Vector unaligned raises at s0** (§3.1 #5 — ADR 0043 §7; the F-61 misaligned-vector-flow fragment machinery is deleted from the vector path).
- **ADR 0015 (VIPT probe):** the probe channel and its mechanics belong to DTLBProbeCL (E2 addendum; plan-set R9). LoadUnit owns exactly two slices (Block §5.3): the **probe-skip decision** (`isCacheable == false` ⇒ zero `VAProbeReq`, the I3 check) and the `l1_hit` consumer for ADR 0033 §12 speculation. **NC cflows never probe, never early-complete** (I11/Q36).
- **ADR 0020 / GAP-4B:** strictly-ordered re-execution stays LSQ-owned; in v2 it is causes `C_SO` (wake = the parent-published `rob_head`, a rob_idx — Block §3.6) and `C_ST` (wait older-store drain), evaluated at the **per-uop** ordering gate (§3.3). **The mark is uop-carried** (dispatch-time, v1 semantics); it is never derived from memoryType.
- **I11 (no Uncache queue) — adjudication:** NC/MMIO/device load cflows take the normal pipeline with probe-skip and replay through the LRQ on ordinary causes; **no MMIO ROB-head ordering, no bus side-effect modelling** (R9/I11, frozen). `C_SO`/`C_ST` therefore never gate a memoryType-classified access; they gate only uop-marked strictly-ordered / `aq`-class loads. This explicitly rejects the earlier "memoryType bit1 ⇒ C_SO→C_ST" sketch. **NC/MMIO atomics FAULT (C-8, §3.9), never drain-gate.**
- **ADR 0022:** request tag `[is_sq:1][is_frag1:1][idx:N]`; D-Cache responses route by tag (W11). Translate responses additionally carry an **epoch stamp** (Block §3.3 — a re-issue can never consume the pre-invalidation result).
- **ADR 0033 §10/§12 + Q13, as amended by ADR 0043 §11/Q36:** the LSQ owns the LDA completion/wakeup signals (§3.8); `fu_early_complete` is **entry-deduped** — early on the s2 L1-probe hit, ONE compensating `fu_real_complete` at final completion OR kill, deduped by the LRQ entry's `early_fired` bit (§3.8).
- **ADR 0024 D3 (LQ+SQ pair shape) + ADR 0043 §10 (AMO-DRAIN):** the AMO's load half is marked `aq_class` at dispatch (from the frozen `is_atomic`) → `C_ST` holds its PA read until `drain_frontier ≥ sq_snap` (**VSQ ids**); at pass the forward window is provably empty; the `amo_old_value(sq_phys_idx, data, size)` internal call (C-2 RMW hook) fires at the `is_amo_half` cflow's **final completion** (same once-per-completion discipline as `set_reservation`); the pair transport reaches LoadUnit via the **Q-5′ dispatch-latched pending table keyed by `lq_idx`** (Block §3.6).
- **E2/E3:** `memory_type` arrives on `translate_result` (E2); it rides `LoadToDCacheReq` (E3); Block §5 is the encoding authority.
- **I12 (rewritten) / Block §6a:** every load cflow — scalar or vector — allocates ONE LRQ entry at **generation**; LRQ-full stalls cflow generation at the source (no load-side NSQ, no load-side ORB). **MDP/ordering gates are per-uop** (Q21): `ss_dep`/C_MA (block_ref = the predicted VSQ entry), C_SO, C_ST apply at UOP granularity — the whole uop's cflow generation is held until the gate passes (§3.3).
- **I16 (intra-uop match guard):** the LoadUnit's query bundle is one side of the three guarded match sites (forward CAM, RAW query, RAW registration eligibility) — same-uop cflow pairs never match (a *load* uop vs a *store* uop of the same instruction are different VSQ/VLQ identities — the guard is a store-side match rule, PSQ §3.3; noted here so the query bundle never bypasses it).
- **Q40 (per-uop `create_vec_load`):** the MergeBuffer's fire — uop k's `create_vec_load` fires when uop k's bitmap fills. **LoadUnit just feeds bytes** (the cflow return-beat scatter, §3.1a/§3.7); MergeBuffer internals are MergeBuffer §3's.
- **I5/I6:** ≤ 1 call per interface per cycle per pipeline instance; det=1.

## 1. Interfaces

Widths per Block §2 (`LQIdxW`, `SQIdxW`, `ReqTagW`, `BankAddrW`, `BytePresentW`, address widths). All CalleeIfcCL inputs buffer into `pending_*` (Layer 1) and apply in the LoadUnit's `@update_once`; per-instance per-cycle call bounds are I5.

### 1.0 Stage contract (normative)

| Stage | Function (one pipeline instance, one pass) |
|---|---|
| **s0** | Source arbitration (table below); vaddr + byte-set computation; **alignment three-way with the vector term** (aligned / misaligned-head / **vector-unaligned → raise**, §3.1 #5); `translate_req` issue (ADR 0022 tag); misaligned head marks high-side-pending. |
| **s1** | `translate_result` (3-way: hit(`paddr, memory_type, l1_hit, epoch`) / fault(`FaultInfo`) / miss(`tlb_hint_id`) — the encoding is DTLBProbeCL's); classification consumed (Block §5); probe-skip asserted for `¬isCacheable`; fault latched (skips s2); `C_TM` latched on miss; high-side (frag1) injected to s0 for a misaligned head whose s1 did not fault; TLBI-stale re-translate (§3.10). |
| **s2** | **Per-uop ordering gate** (`C_SO`/`C_ST`/`C_MA` at UOP granularity, §3.3); gate-passed passes issue the query bundle — RAR `alloc_and_query`, RAW `register`, PSQ `forward_query` — and the D-Cache PA read; park-loop re-entry (§3.5). |
| **s3** | Responses: `forward_resp` (PSQ), RAR `resp`, tag-matched `LoadDCacheResp` (W11); the §3.4 decision table → exactly one fate: complete / park / replay-enqueue (W6); misaligned splice against the frag0 hold; ADR 0033 signals; VLQ `mark_committed` (scalar, per-uop — W5); **cflow completion → LRQ entry free + (vector) MergeBuffer byte scatter**. |

**s0 source arbitration (fixed priority, high → low; XS §5.2 reduced to the v2 source set):**

| Priority | Source | Interface |
|---|---|---|
| 1 | Misaligned high side (frag1) of this instance's in-flight head | internal (deadlock avoidance, ADR 0005) |
| 2 | LRQ re-issue | LRQ `reissue_out` (LRQ §1 — departs from the entry's stored resolved address) |
| 3 | Vector cflow issue | Vector-LDU coalesce stage (§3.1a; generation-gated by LRQ `free_count`, I12) |
| 4 | New scalar load | `execute_load` (W2) — a scalar load is 1 flow = 1 cflow (uniform, Block §6a) |

Losing sources stay pending (never dropped); priority 1 is normative — a stalled high side with a holding head would deadlock the instance (XS rationale verbatim).

### 1.1 CalleeIfcCL

| Port | Caller (parent row) | Payload | Bound | Semantics |
|---|---|---|---|---|
| `execute_load` | Issue router (W2) | load uop: `(tid, rob_idx, sre_id, pc, lq_idx, sq_snap, vaddr_operands, size, is_lr, is_amo_half, strictly_ordered, aq_class, ss_dep{valid, sq_idx (a VSQ id), strict}, cluster_id, iq_local_id)` | 1 call / instance | New scalar load cflow into s0 (row 4). `lq_idx` = the uop's ONE VLQ entry (per-uop ledger); `sq_snap` = a VSQ id (I17). `ss_dep` = the StoreSet predicted dependency (dispatch `check_inst`, W1). |
| `execute_vec_load` | Issue router (W2) | `(tid, rob_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], old_vd[VLEN])` — Block §3.5(a) | ≤ `VLoadPorts` / cycle | One vector load uop into the coalesce stage (§3.1a) with its full operand set (ReadOperand Phase A — never a dispatch-time register value). The `vec_exec_context(tid, mb_index, vma_mask, old_vd)` call rides it (B-4, Block §3.6). |
| `lrq_reissue` | LRQ `reissue_out` (LRQ §1) | the LRQ entry's cflow payload (incl. its stored resolved address — line + bank map) + cause echo | 1 call / instance | Re-executing cflow into s0 (row 2). The cause echo is informational; the pass re-derives everything EXCEPT the address — it departs from the entry's `resolved_addr` (no operand re-read). |
| `amo_pending` | Q-5′ dispatch-latched pending table (Block §3.6) | `(lq_idx → sq_phys_idx)` | combinational read | The AMO pair transport: dispatch allocated the SQ half first and stamped its position into the LQ half's pending record; the `is_amo_half` cflow reads its `sq_phys_idx` here (§3.9). |
| `tlbi_inv` | TLBI router (W16) | `(tid)` | 1 call | Mark in-flight passes stale (§3.10 — the LRQ entry carries the durable mark; this handles the pass-in-flight window). |
| (redirect kill filter) | global redirect (W13 context) | flushed `rob_idx` set | — | Not a call: the kill filter reads the committed redirect register every pass (§3.4 row 1). |

### 1.2 CallerIfcCL outputs

| Port | Consumer (row) | Payload | Fired |
|---|---|---|---|
| `translate_req` | DTLBProbeCL (shared, v1 path) | `(tag=ADR 0022, vaddr, tid, cmd = ld)` | s0; s1-stale re-issue (§3.10); replay re-issue departs from the LRQ entry's stored vaddr |
| probe-skip decision | DTLBProbeCL (E3 / Block §5.3) | `(tag, skip)` | s1, with the classification — `skip = ¬isCacheable`; zero `VAProbeReq` observable for skipped accesses (I3 check) |
| `dcache_load_pa_req` | D-Cache (TB) | `LoadToDCacheReq(paddr, size, idx, is_frag1, memory_type)` (E3) — **one beat per cflow** | s2 issue; park-loop re-issue (§3.5) |
| RAR `alloc_and_query` / `revoke` | RAR (W3) | RAR §1 payloads | s2 / s3 |
| RAW `register` / `revoke` | RAW (W3) | RAW §1 payloads (no `data_valid` field — RAW §3.1 #3) | s2 / s3 |
| PSQ `forward_query` | PSQ (W3) | PSQ §1 payload — the uniform line+bitmap key (a cflow's bank map expands combinationally, Block §0) | s2 (and park loops) |
| LRQ `enqueue` | LRQ (W6) | `(cflow, cause, block_ref, tlb_hint_id)` | s3 — **exactly once per replaying pass** (§3.4, hard assert); generation of every cflow is the coalesce stage's allocate (§3.1a) |
| VLQ `mark_committed` | VLQ (W5) | `(tid, lq_idx, rob_idx)` | s3 of a completing **scalar** cflow (the scalar uop's single entry — once per `lq_idx`; the misaligned pair marks once, §3.6); vector uops never mark here (the MergeBuffer's per-uop mark, Q40) |
| `violation_req` | parent (W8) | `(kind='rar_flush_after', payload=rob_idx+sre_id, target=own pc)` | s3, sticky until ack-or-kill (W9) |
| `lsq_execute_resp` | WriteBack | scalar `ldout` bundle (v1 surface, incl. `FaultInfo` on fault) | s3 completing scalar cflow |
| vector return-beat scatter | MergeBuffer (MergeBuffer §1.1) | `(mb_index, rob_idx, byte-key set from the reverse bank map, data)` | s3 completing vector cflow — the beat's bytes scatter into the uop's slot via the **reverse bank map** (§3.1a; re-issued cflows re-write idempotently) |
| vector `flow_fault` | MergeBuffer (MergeBuffer §1.1) | `(mb_index, rob_idx, fault_info, faulting element set)` | s3 faulting vector cflow (V16) |
| `fu_early_complete` / `fu_real_complete` / `fu_nack` / `sb_setReg` | IQ / scoreboard (ADR 0033) | v1 payloads | §3.8 (early is s2, entry-deduped by the LRQ's `early_fired` bit — Q36) |
| `set_reservation` | StoreUnit | `(tid, paddr, size)` | s3 of an LR completing with data (§3.9) |
| `amo_old_value` | StoreUnit (C-2 RMW hook — Block §3.6 internal interface) | `(sq_phys_idx, data, size)` | s3 **final completion** of the `is_amo_half` cflow (§3.9 — same once-per-completion discipline as `set_reservation`) |
| `has_stale` | parent (W16) | bool per `tid` | combinational, every cycle (§3.10 — OR over in-flight pass marks AND the LRQ's entry marks feed the same aggregation via the LRQ) |

### 1.3 Combinational reads (committed child state, via parent)

`rob_head` (C_SO gate — a rob_idx, Block §3.6), the `drain` and `st_addr_ready` **VSQ-id frontiers** (C_ST/C_MA/AMO-DRAIN gates — Block §3.6; **`st_data_ready_vec` is RETIRED**, Q38), `forward_resp.block_ref` echo (LRQ `block_ref` for `C_FF`/`C_SMF` — a VSQ id), the committed redirect register (kill filter), LRQ `free_count` (the coalesce stage's generation hold — I12). Layer-1-legal reads only (committed state).

**Latency rationale:** s0→s1→s2→s3 are edge-separated (four stage registers) because each stage's outputs are full-structure reads (TLB result, CAM registrations, forward scan) whose consumers are next-stage decisions; the s2→s3 query/response pairing is the PSQ/RAR registered-response discipline (their §4s); the s3 decision is combinational over latched state + this cycle's responses so every external effect fires exactly once in one cycle.

## 2. Internal State

Per-thread per-pipeline-instance: `state_pipe[tid][inst] = { s0_l, s1_l, s2_l, s3_l, hold }`; plus the shared coalesce stage: `state_coalesce[tid]`.

| Field | Reset | Written by | Meaning |
|---|---|---|---|
| `s0_l` | invalid | s0 accept | cflow + `vaddr` + byte set + misalign-head flag + high-side-pending |
| `s1_l` | invalid | edge s0→s1 | + translate outcome `{kind: hit/fault/miss, paddr, memory_type, l1_hit, fault_info, tlb_hint_id, epoch}` + probe-skipped flag + `stale` (§3.10) |
| `s2_l` | invalid | edge s1→s2 | + ordering-gate verdicts `{c_so, c_st, c_ma}` (**per-uop**) + query bookkeeping `{rar_alloc_id, raw_alloc_id, lrq_entry_id}` (None on Nack/skip) |
| `s3_l` | invalid | edge s2→s3 | + everything the decision table needs (§3.4 inputs) |
| `hold.frag0` | invalid | s3 of a completed misaligned head | `{data}` waiting for the high side's splice (XS s4 analog — **line granularity**, §3.6) |
| `hold.park` | invalid | s3 deciding park (§3.5) | the parked pass's full context incl. held `{rar_alloc_id, raw_alloc_id, lrq_entry_id}` (it re-executes s2 internally; s1/s0 are not re-executed) |
| `early_fired` | False | s2 sets on `fu_early_complete` (probe hit); **final completion or kill clears — the LRQ entry's dedupe bit is authoritative (Q36)** | ADR 0033 §12 bookkeeping — mirrored on the LRQ entry; ONE compensating `fu_real_complete` per early (§3.8) |
| `stale` | False | `tlbi_inv` while translated-but-unresponded | §3.10 (the pass-in-flight window; the durable mark is the LRQ entry's) |
| `state_coalesce[tid]` | idle | `execute_vec_load` latches; the coalesce pass advances; squash/loop-end frees | The active uop's operand set + the coalesce cursor + the computed cflow set (line-membership grouping + bank-conflict splits — §3.1a) |

**Mutation discipline:** stage latches are written only by their producing stage at the pass edge; `hold.*` only by s3; no per-entry FSM exists (the v1 `state_lq` FSM is retired — LRQ §7): a pass carries everything it needs (the stateless-per-pass invariant); the cflow's durable state (resolved address, replay, RAR registration, `stale`, `early_fired`) lives on its **LRQ entry**.

## 3. Functionalities

### 3.1a Vector-LDU coalesce stage (ADR 0043 §1 — from the execute-port operand set to cflows)

1. **Compute the uop's active flows from the operand set**: `base_vaddr`, `stride` (signed, STRIDED), `idx_operand` (INDEXED — one register slice), `vma_mask` — all read by ReadOperand (Phase A), never dispatch-time values (Q-2/B-6). Participation = `[vstart, min(vl, vl_eff)) ∩ mask`; masked-off flows generate **no cflow and no LRQ entry** (Block I1).
2. **Coalesce by line into cflows**: all active-flow bytes of the uop that fall into ONE 64 B line form one cflow (coalescing by **line membership**, not address contiguity), up to one byte per dcache bank per beat. A bank conflict within a line (two active bytes, same bank, different `bankaddr`) SPLITS into a new cflow — cflows-per-(uop,line) = max bank multiplicity; worst-case cflows per uop = the flow count. **One translation + one dcache beat per cflow; a 64 B line never crosses a 4 K page** (one PA per cflow suffices).
3. **Generation gating (two kinds, both at the source — I12/Q21):** (i) **LRQ-full** — the coalesce stage holds cflow generation (polls LRQ `free_count`; a stalled generator holds no LRQ entry and blocks no wake producer); (ii) **the per-uop MDP/ordering gate** (§3.3) — the whole uop's cflow generation is held until the gate passes. Each generated cflow allocates its LRQ entry AT GENERATION (scalar loads are uniform — the scalar s0 accept IS a 1-flow cflow generation).
4. **Return-beat scatter:** a completing cflow's beat scatters its bytes into the MergeBuffer slot via the **reverse bank map** (byte *n* of the cflow's data → the bank/bankaddr position → the uop's `mb_index` slot byte key); re-issued cflows re-write idempotently (MergeBuffer unchanged in shape — Block §6a). Per-uop `create_vec_load` timing is the MergeBuffer's fire (Q40) — this block just feeds bytes.

### 3.1 s0 — arbitration, address, alignment, translate issue

1. Arbitrate per §1.0. On accept (scalar row 4 / re-issue row 2): compute `vaddr` from the uop's address operands (the AGU role, v1 parity), the byte set from `size`, and the alignment three-way: aligned (single cflow) / misaligned head (crosses the 64 B line boundary — §3.6) / **vector-unaligned → raise** (#5).
2. Issue `translate_req(tag, vaddr, cmd = ld)` with the ADR 0022 tag (`is_sq=0`, `is_frag1` per side, `idx=lq_idx`).
3. Misaligned head (scalar): set high-side-pending; the high side (frag1: next-line vaddr, remaining byte set) is injected at this instance's s0 the next cycle at priority 1 and re-translates independently (page-crossing correctness, ADR 0005 at line granularity).
4. Vector cflow (row 3): the coalesce stage's cflow — **one translation + one dcache beat per cflow**; the pass mechanics are the ordinary §3.1–§3.5 with the cflow's byte set (not a per-flow `size`).
5. **Vector unaligned raises (the s0 alignment three-way's vector term — ADR 0043 §7):** a vector element/flow whose address is not naturally aligned to its EEW raises address-misaligned. **No fragment machinery on the vector path** — the F-61 misaligned-vector-flow split/merge rules are deleted (unreachable: the raise fires first). The raise is delivered per-uop through the MergeBuffer fault channel (V16).
6. **Scalar misaligned is native in-line (ADR 0043 §11):** an in-line misaligned scalar access (any bank pattern, incl. 16 B-crossing, within one 64 B line) is **ONE cflow** — the per-byte bank map represents it natively (no second translate, no splice); only **line-crossing** engages the high-side completion (§3.6).

### 3.2 s1 — translate result, classify, probe-skip, fault/miss latch

1. `translate_result` arrives (3-way, E2): **hit** `(paddr, memory_type, l1_hit, epoch)` / **fault** `(FaultInfo, ADR 0039)` / **miss** `(tlb_hint_id)`.
2. Probe-skip: assert `skip = ¬isCacheable(memory_type)` to DTLBProbeCL (Block §5.3 slice; observable zero `VAProbeReq`, I3). `l1_hit` feeds §3.8 speculation only when not skipped (**an NC cflow never probes, never early-completes** — I11/Q36).
3. Fault: latch; the pass skips all s2 work (no valid PA) and completes-with-exception at s3 (§3.4 row 2). A misaligned head's fault suppresses the high-side injection (§3.6).
4. Miss: latch `C_TM` + `tlb_hint_id` (LRQ polls the walk id — LRQ §3.2); the pass skips s2 work and enqueues at s3.
5. TLBI-stale re-translate: §3.10.

### 3.3 s2 — the per-uop ordering gate and the query bundle (Q21)

1. **Ordering gate — PER-UOP (ADR 0043 §6a/Q21; uop-marked only — never memoryType-derived, §0/I11):** the gate is evaluated once per uop (the coalesce stage holds the whole uop's cflow generation on a gate hit; a scalar uop's single cflow is the same rule at cflow granularity):
   - `strictly_ordered ∧ rob_idx ≠ rob_head` → verdict `C_SO` (the access must not touch memory until the load IS the oldest instruction — wake = the parent-published `rob_head`, Block §3.6);
   - else `aq_class ∧ ¬is_not_before(drain_frontier, sq_snap)` → verdict `C_ST` (older stores not yet drained past this load's dispatch snapshot — **VSQ ids**, I17). **AMO-DRAIN (§3.9) rides this cause:** the `is_amo_half` cflow's `aq_class` (dispatch-marked from the frozen `is_atomic`) holds its PA read until `drain_frontier ≥ sq_snap`.
   - else `ss_dep.valid` (StoreSet-predicted dependency) → verdict `C_MA` when the wait condition holds: **strict and non-strict alike** wait on the uop-granular `st_addr_ready` frontier — `¬is_not_before(st_addr_ready, block_ref)` with `block_ref` = the predicted **VSQ entry** (`ss_dep.strict` entries: the load's own `sq_snap` — wait for ALL older stores' addresses). The single-slot `st_data_ready_vec` disjunct is RETIRED (Q38 — XS's shortcut dropped for the stricter uniform rule). W14's `mdp_wakeup` event and the frontier polls wake either form (LRQ §3.2).
   A gate-hit uop issues **no** PA read and **skips the query bundle entirely** — no registrations, nothing to revoke: it never reads data this pass, so no violation can concern it; the re-execution re-registers (RAW §3.1/§4).
2. **Query bundle (gate-passed passes):** RAR `alloc_and_query`, RAW `register` (condition per RAW §3.1 #1), PSQ `forward_query` — one call each (I5), all keyed by the s1 PA. **A cflow's query presents the uniform line+bitmap key** (its bank map expands combinationally — Block §0/I16; same-uop cflow pairs never match — the guard is the PSQ's match-side rule). Nacks latch (`C_RAR` / `C_RAW`).
3. **PA read:** `dcache_load_pa_req` issued when the gate passes (cacheable or not — I11: the PA channel is the only data path for probe-skipped accesses; no ordering gate applies to them).
4. Park-loop: §3.5 (a parked pass re-executes s2 each cycle with a fresh forward query + PA-read attempt; registrations are **not** repeated).

### 3.4 s3 — the decision table (exactly one fate per pass)

Evaluated in priority order; the first matching row wins. Inputs: latched stage state + this cycle's `forward_resp` / RAR `resp` / tag-matched `LoadDCacheResp` (W11, ADR 0022).

| # | Condition | Fate |
|---|---|---|
| 1 | uop flushed by the committed redirect (kill filter) | **Drop silently**: no marks, no signals, no enqueues; **the LRQ entry frees with cause=killed — its `early_fired` bit's compensating `fu_real_complete` fires here (Q36, §3.8)**. Guarantees VLQ §3.2's "kills precede s3"; a same-cycle redirect loses to nothing. |
| 2 | latched fault (s1; incl. the fault-OR of §3.6 and the **vector-unaligned raise**, §3.1 #5) | **Complete with exception**: scalar → `lsq_execute_resp` with `fault_info`; `fu_real_complete` + `sb_setReg` (v1's translation-fault completion site, ADR 0033); VLQ `mark_committed`; the LRQ entry frees; no violation. Any RAR `resp` this cycle is dropped (no read happened). A **vector cflow** fault instead delivers `flow_fault(mb_index, rob_idx, …, fault_info)` to the MergeBuffer (V16) and nothing else (no `lsq_execute_resp`, no `mark_committed`; the LRQ entry frees; a C-8 NC/MMIO atomic's load half completes here with the access-fault FaultInfo — §3.9). |
| 3 | any latched replay cause: `C_TM` (s1); `C_SO`/`C_ST`/`C_MA`/`C_RAR`/`C_RAW` (s2); `C_FF`/`C_SMF` from this cycle's `forward_resp` (`data_invalid → C_FF`; `incomplete ∨ cbo_blocked → C_SMF`, PSQ §3.3) | **Replay**: LRQ `enqueue` **exactly once** (arbitration below; `block_ref` from `forward_resp.block_ref` for `C_FF`/`C_SMF` — a VSQ id); the cflow **reuses its LRQ entry** with the new cause; revoke this pass's RAR/RAW registrations (incl. held park entries, §3.5); `fu_nack` iff `early_fired`; no marks. Any RAR `resp` this cycle is dropped (the re-execution re-queries). The replay departs from the entry's stored resolved address (§1.1). |
| 4 | RAR `resp.violation` (this cycle's response; pass reached s3 without rows 1–3) | **Fire + continue**: assert `violation_req(rar_flush_after, payload=rob_idx+sre_id, target=own pc)` sticky until parent ack-or-kill (W8/W9); the RAR entry is NOT revoked (frees by `deq_not_block`, RAR §3.3). Then, independently: data available → complete per row 6 (the older load's result is architecturally newer-and-correct — RAR §3.4); not available → park per row 5 (the fire already happened; it is not re-fired on exit). |
| 5 | data needed from the D-Cache not yet arrived (forward `miss`; PA read issued or retried; no tag-matched resp this cycle) | **Park** (§3.5): hold at s3; `fu_nack` iff `early_fired`. Not an LRQ cause. |
| 6 | data available | **Complete**: source select `forward hit data > cbo_zero (zeros) > D-Cache resp data` (v2's reduced XS §5.3 source list); splice if line-crossing (§3.6); scalar → `lsq_execute_resp` + `mark_committed`; **vector → the return-beat scatter to the MergeBuffer via the reverse bank map (§3.1a #4)**; `fu_real_complete` + `sb_setReg`; LR ⇒ `set_reservation` (§3.9); **`is_amo_half` ⇒ `amo_old_value(sq_phys_idx, data, size)`** (§3.9); the LRQ entry frees at this final completion (its `early_fired` bit's compensating real-complete fires with it if set — Q36). |

**Cause arbitration (row 3, when several latch):** `C_TM > C_SO > C_ST > C_MA > C_RAW > C_RAR > C_FF > C_SMF`. Earlier-stage and ordering causes first (the later conditions may vanish once ordering passes — re-execution re-evaluates everything); data-class causes last (most specific). Exactly one enqueue per replaying pass is a hard assert (a double-enqueue is a protocol bug).

**What is NOT here:** the RAW nuke — store-driven, asynchronous, naming an already-completed load via W7; a nuke landing on a pass still in this pipeline arrives through the redirect register and row 1. Same-cycle RAW-winner/RAR-loser at the parent is W9's arbitration; this block's `violation_req` simply stays sticky until ack-or-kill.

### 3.5 Park at s3 (the D-Cache wait — deliberate divergence)

A row-5 pass holds at s3 and re-executes **s2 only** each cycle: a fresh `forward_query` (a store that lands during the park can still forward — the fresh hit completes the load) and a fresh PA-read attempt until the TB accepts, then waiting for the tag-matched response. Registrations persist (NOT re-registered): the RAW entry must live across the whole park so that a landing older store nukes this stale-forwarded pass (RAW §3.1 #3); the RAR entry persists likewise. The cflow's **LRQ entry** persists through the park (it is the cflow's residency — a parked pass is housed, never orphaned; this is what dissolves the parked-pass problem, Block §6.7). During a park the fresh `forward_resp` re-evaluates: `hit` → row 6; `miss` → keep parking; `data_invalid`/`incomplete`/`cbo_blocked` → leave park into row 3 (`C_FF`/`C_SMF`), revoking the held registrations. A landing RAW nuke arrives via the redirect (row 1). Structural cost: the parked instance blocks its s2→s3 handoff, so its s0/s1 stall behind it (one instance only; the other instances proceed).

Rationale (normative): (i) v1 waited in-entry for the D-Cache — park is the v1 wait semantic with the entry replaced by the stage hold + the LRQ entry's residency; (ii) the 8-cause set has no D-Cache cause by design (LRQ §5); (iii) TB D-Cache latency is short and bounded, so the pipe-stall cost is small. **Fallback (recorded, not implemented):** a 9th cause `C_DM` + LRQ retry, converting park into replay — take it if parity work shows the stall dominating.

### 3.6 Scalar misaligned path (ADR 0005 at line granularity — ADR 0043 §11)

1. **In-line misalignment (any bank pattern, incl. 16 B-crossing, within one 64 B line) = ONE cflow natively** — the per-byte bank map represents the misalignment; one translate, one beat, **no splice, no second fragment** (§3.1 #6).
2. **Line-crossing:** the head (frag0) passes s0–s3 normally; its high side is injected at s0 priority 1 the cycle after the head's s1 — the pair overlaps in the pipe one stage apart, re-translating independently (page-crossing; each side carries its own E2 classification, Block §3.4).
3. The head's completing s3 latches `hold.frag0 = {data}` (the XS s4 analog — **the `hold.frag0` splice generalized to line granularity**) instead of writing back; if the head parks, the high side continues and holds at its own s3 stage register behind it (deterministic stall; no second hold slot).
4. The high side's s3 with `hold.frag0` valid: splice (shift-merge the two beats per the line offset — the ADR 0005 mechanics at line granularity) → **one** completion for the shared `lq_idx`: single `mark_committed` (the uop's single VLQ entry), single writeback, single ADR 0033 set. **ONE LRQ entry for the pair** (one cflow: the low side is the cflow; the high side is its completion — the cflow's entry frees at the spliced final completion).
5. Fault merge (XS 异常取或): a head fault **or any s1-latched replay cause (`C_TM`)** at s1 suppresses the high-side injection; a head fault completes with the head's FaultInfo. A high-side fault with `hold.frag0` valid completes with the high side's FaultInfo (head data discarded).
6. Replay: the first-failing side's cause is enqueued (once, for the cflow's LRQ entry); the whole pair re-executes on re-issue. (XS merges per-bit replay vectors; the single-cause reduction is §5.)
7. RAR/RAW: the pair registers its own keys (the head+tail entry pair of RAR §3.5); revokes name both.
8. **Head replays after the high side was injected** (any row-3 cause decided at s3 — `C_SO`/`C_ST`/`C_MA`/`C_FF`/`C_SMF`): the high-side pass is **dropped at its next stage boundary** — no enqueue, no marks, no signals (a high-side hit would splice against no `hold.frag0`, and a high-side replay would double-enqueue the cflow's LRQ entry); the whole pair re-executes on re-issue (#6). The drop is an instance-internal signal from the head's s3 decision to the high-side pass.

### 3.7 Vector cflow pass (I1/V10 in the cflow era — ADR 0043 §1/§6a)

One cflow = one pass through §3.1–§3.5 with the coalesce stage's byte set: the cflow's **LRQ entry** (generation-allocated, §3.1a #3) carries its RAR registration and replay identity. A completing cflow's return beat scatters into the MergeBuffer via the **reverse bank map** (§1.2) — **not** to `lsq_execute_resp`; a faulting cflow delivers `flow_fault` (V16) and sets no completion marks anywhere. A vector cflow's s3 does **not** call `mark_committed`: the per-uop VLQ mark is the MergeBuffer's `mark_committed` at **per-uop completion** (Q40 — the uop's bitmap fills; W5, MergeBuffer §3). The per-flow `vec_flow` transport of the superseded model is retired — the coalesce stage consumes the uop's whole operand set at `execute_vec_load` and emits cflows. **Vector unaligned raises** (§3.1 #5) — the misaligned-vector-flow split/merge rules (F-61) are deleted from the vector path. The coalesce stage's cflow generation is gated by LRQ `free_count` and the per-uop ordering gate (§3.1a #3) — the `FlowIssueRate` pacing question is Block §2.3's [g-1] gap, not resolved here.

### 3.8 ADR 0033 §10/§12 signal discipline (entry-deduped compensation — Q36/ADR 0043 §11)

- `fu_early_complete(cluster_id, iq_local_id, seqnum=0)`: fired at **s2** when the probe reports `l1_hit` (not skipped). Speculative wakeup; consumers issue against the predicted data arrival. **The LRQ entry's `early_fired` bit is set with it** — the dedupe point (Q36).
- `fu_nack`: fired at **s3** iff `early_fired` and the pass does NOT complete with data this cycle (park or replay — the replay keeps the bit SET: the compensation is still owed; only final completion or kill clears it). Never fired for probe-skipped passes (no early was fired — I11 accesses never speculate).
- `fu_real_complete` + `sb_setReg`: fired at **s3** of every final completion — data (row 6), forward hit, splice, and **fault** (row 2, v1's translation-fault completion site) — but NOT on replay (the operation is not complete; the IQ entry must survive to the re-execution's completion) and NOT on park (not final).
- **Q36 entry-deduped compensation:** ONE compensating `fu_real_complete` per early — fired at the cflow's **final completion OR kill**, **deduped by the LRQ entry** (the `early_fired` bit; the entry's once-per-completion discipline is the mechanism). A replayed or re-translated cflow does not re-early; a killed pass with `early_fired ∧ ¬real_fired` fires the compensation on the kill path (row 1; no `sb_setReg` — no dest write on the squashed fast path — exactly the v1 Q13 narrowing, now entry-housed). NC cflows never probe, hence never early (I11).

### 3.9 LR / AMO (AMO-DRAIN — ADR 0043 §10; the LQ+SQ pair kept, ADR 0024 D3)

- **LR** (`is_lr`): an ordinary pass; on a row-6 completion it additionally calls StoreUnit `set_reservation(tid, paddr, size)` (the reservation registers live there — §0). Replay/fault/park: no call.
- **AMO load half** (`is_amo_half`): marked `aq_class` at dispatch (from the frozen `is_atomic`), so the existing **`C_ST` cause holds its PA read until `drain_frontier ≥ sq_snap`** (VSQ ids — AMO-DRAIN, scope **AMO+LR+SC**; one drain wait per atomic). At pass, the forward window is provably empty (subsumes v1's AMO self-skip — no self-skip field; the intra-uop guard I16 plus the empty window covers C-1's forwarding half) and the RMW hook fires exactly once (no post-gate replay cause can fire): LoadUnit fires the internal **`amo_old_value(sq_phys_idx, data, size)`** call at the `is_amo_half` cflow's **final completion** (same once-per-completion discipline as `set_reservation`; §1.2) → StoreUnit `amo_rec[sq_phys_idx]` completes → the slot's ONE `write_data` with `f(old, rs2)` (C-2/C-3 — StoreUnit §3.6). The AMO's `sq_phys_idx` reaches LoadUnit via the **Q-5′ dispatch-latched pending table keyed by `lq_idx`** (§1.1 — dispatch allocates the SQ half first and stamps its position into the LQ half's pending record).
- **NC/MMIO atomics FAULT (C-8 — never drain-gated, per I11):** the predicate is `¬isCacheable(memory_type)`; the load half completes with the access-fault `FaultInfo` (§3.4 row 2); applies to LR/SC alike. A **misaligned AMO/SC raises** `addr_misaligned` (C-9 — no fragment split, no second translate; the scalar §3.6 line-crossing path does not serve atomics).
- Strictly-ordered / `aq` marks arrive on the uop (dispatch, v1 ADR 0020 classes); this block only consumes them (§3.3).

### 3.10 TLBI (W16 — stale-on-entry + epoch, ADR 0043 §11/Q30)

On `tlbi_inv(tid)`: (i) every **in-flight pass** of `tid` that already consumed a translate result (s1-latched and beyond) is marked `stale` — the pass-in-flight window; (ii) every **LRQ entry** of `tid` that already carries a translation is marked stale — the durable mark (the LRQ is the cflow's housing; every translated thing is housed — Block §6.7). A stale pass may not complete, enqueue, fire violations, or register; it re-issues `translate_req` from its current stage (the LRQ-resident path re-issues **replay-shaped from the entry's stored resolved address** — no operand re-read) and waits for the fresh result before any further effect. Translate responses carry an **epoch stamp** (ADR 0022 tag + epoch, Block §3.3) so a re-issue can never consume the pre-invalidation result; the fresh result clears the mark (stale-clear = the fresh result). Passes not yet translated (s0) simply translate after the invalidation. `has_stale(tid)` = combinational OR over in-flight stale marks (the parent's `tlbi_sync_comp` asserts at zero stale entries across LRQ/PSQ/ORB — Block §6.7).

## 4. Timing

| Operation | Latency |
|---|---|
| s0 accept → s1 (stage edge) | 1 cycle |
| `translate_req` (s0) → `translate_result` (s1) | 1 cycle (registered; v1's same-cycle surface is retired — §7) |
| s1 → s2 → s3 | 1 cycle each |
| RAR/RAW/PSQ s2 calls → registered responses | consumed at s3 (their §4s) |
| D-Cache: `dcache_load_pa_req` accept (s2 or park loop) → `LoadDCacheResp` | TB-bounded; consumed at the s3 that finds the tag match (W11) |
| s3 completing pass → `mark_committed` visible / writeback bundle | edge of the s3 cycle / same cycle |
| s3 replaying pass → LRQ entry (reuse) live | edge of the s3 cycle (W6) |
| LRQ `reissue_out` → s0 re-entry | next cycle (arbitration row 2; departs from the stored resolved address) |
| `violation_req` assert → parent ack | ≥ 1 cycle, sticky (W8/W9) |
| coalesce stage: `execute_vec_load` → first cflow at s0 | the coalesce pass (same cycle at the earliest; generation held on LRQ-full or a per-uop gate hit) |

**Minimum first-pass latency:** accept→complete = 4 cycles (s0…s3) when the D-Cache responds in the pass's first s3. **Intra-instance order (det=1):** the s3 decision evaluates rows 1→6 in order against latched state + this cycle's responses; external calls fire in the order: revokes (RAR/RAW) → LRQ enqueue → `violation_req` → `mark_committed`/writeback/ADR 0033 signals → `set_reservation`/`amo_old_value`/MergeBuffer scatter. The instance's `@update_once` reads only committed child state + its own pending buffers (Layer 1); stage edges commit at `@update_ff`.

## 5. Simplifications and Explicitly Out of Scope

- **No fast-replay loop** (XS §9.3): every retry goes through the LRQ — one path, deterministic (LRQ §5); the s3 stage never re-enters s0 directly except the misaligned high side.
- **No `MisalignBuffer`** (XS v3 parity): in-pipe line-crossing pair with the s3 hold; in-line misalignment is native in the bank map (no structure at all).
- **Misaligned replay-cause merge reduced:** first-failing side's cause (XS merges 13-bit vectors; the observable difference is which cause a double-failure reports — performance-only).
- **No data-source merge beyond §3.4 row 6** (XS §5.3's SQ > Uncache-bypass > Sbuffer > MSHR > TL-D > DCache reduces to forward > cbo_zero > D-Cache; I10/I11 remove the rest).
- **No MMIO ordering / side-effect modelling** (I11): device accesses never see `C_SO`/`C_ST`; the §3.3 gate reads uop marks only. NC/MMIO **atomics** fault (C-8) instead.
- **Park instead of a D-Cache replay cause** (§3.5 — recorded divergence with the `C_DM` fallback).
- **Park-window RAR staleness (accepted, recorded):** the RAR violation query runs at the first s2; a release+younger-load sequence landing entirely inside a park window is not re-queried (the TB injector is the only release producer in v2 — RAR §5; tests pin the accepted window). Fallback: re-query on park exit.
- **No bank/MSHR/WPU/prefetch modeling** (XS s0 sources 5/8 are closed in v2). The coalesce stage's bank geometry is the ruled VLENB mapping (Block §0), not a bank-arbitration model.
- **Probe mechanics out of scope** (DTLBProbeCL addendum): only the skip decision and `l1_hit` consumption live here.
- **MergeBuffer internals out of scope** (MergeBuffer §3): this block feeds bytes via the reverse-bank-map scatter; per-uop `create_vec_load` timing (Q40) and the bitmap-fill completion are the MergeBuffer's.
- Out of scope: RAW nuke production (RAW §3.3), StoreSet prediction/training (StoreSetCL), LRQ scheduling/selection (LRQ), SC verdict storage (StoreUnit), the `amo_rec` write side (StoreUnit §3.6 — this block only fires `amo_old_value`).

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_LoadUnit/`

| File | Obligation |
|---|---|
| `test_stage_contract.py` | Accept→complete = 4 cycles on immediate D-Cache response; each stage's latch contents; I5 per-instance call bounds; det=1 repeatability. |
| `test_s0_arbitration.py` | Priority order high-side > LRQ > vector cflow > scalar (all pair orderings); losers persist; high-side starvation impossible (head holding + high side injected same cycle → high side wins). |
| `test_coalesce.py` | **§3.1a:** line-membership coalescing (not contiguity); bank-conflict splits (same bank, different bankaddr → two cflows); one translation + one beat per cflow; a 64 B line never crosses a 4 K page (single PA per cflow); masked-off flows generate no cflow and no LRQ entry; return-beat scatter via the reverse bank map into the right MergeBuffer byte keys; idempotent re-write on a re-issued cflow. |
| `test_generation_gates.py` | **I12/Q21:** LRQ-full holds cflow generation (the coalesce stage stalls; in-flight cflows complete; no mid-pipeline NACK); the per-uop ordering gate holds the WHOLE uop's cflow generation (a gate hit blocks cflow #1..n together, not per cflow). |
| `test_decision_table.py` | Every §3.4 row driven to its fate; row-1 kill suppresses all effects AND fires the entry-deduped compensation if `early_fired`; row priority on multi-condition passes (fault+violation → fault; C_FF+violation → replay). |
| `test_replay_causes.py` | Each of the 8 causes: latched at the right stage, exactly one LRQ enqueue (double-enqueue assert), arbitration order on pairs, registrations revoked, `fu_nack` iff early fired; **the replay departs from the stored resolved address — no operand re-read** (assert no execute-port fetch on re-issue). |
| `test_forward_outcomes.py` | The PSQ §3.3 rule table mapped to fates: hit→complete (forwarded data), miss→D-Cache, data_invalid→C_FF, incomplete/cbo_blocked→C_SMF, cbo_zero→zeros, sc_failed not visible (PSQ §3.3); **the cflow's query presents the uniform line+bitmap key**. |
| `test_violation_rar.py` | Row 4: fire-then-complete (result preserved) and fire-then-park (no re-fire on exit); sticky req until ack; kill-drops-req; entry not revoked; scalar `mark_committed` fires. |
| `test_park.py` | Park entry/exit on a late response; s2 re-execution (a fresh forward query completes a store-landing-during-park); `data_invalid` during park → C_FF leave; RAW registration persists and a landing store nukes the parked pass (with RAW); the cflow's LRQ entry persists through the park; instance blocking (s0 stalls) while the other instance proceeds. |
| `test_misaligned.py` | **§3.6 line granularity:** in-line misalignment (incl. 16 B-crossing) = ONE cflow, no splice; line-crossing pair: independent translates (a page-crossing pair), high-side priority, splice correctness across line offsets, head/high-side fault merges, first-failing-cause replay, single `mark_committed` (the uop's ONE entry), ONE LRQ entry for the pair (freed at the spliced final completion), head+high-side RAR pair; head `C_TM` ⇒ high-side injection suppressed; head s2-class replay ⇒ high side dropped at the next stage boundary with zero side-effects; head/high-side D-Cache resp same-cycle routing (park-retry scenario). |
| `test_vector_cflow.py` | Cflow pass with the LRQ entry's `mb_link` identity; bytes to the MergeBuffer scatter channel (not `ldout`); NO cflow-side `mark_committed`; per-uop `create_vec_load` fires on the MergeBuffer side when the uop's bitmap fills (Q40 cross-assert); **vector unaligned raises at s0** (no fragment split — F-61 deleted); a uop's cflows complete out of order; re-issued cflow re-writes idempotently. |
| `test_adr0033_signals.py` | early/nack/real/sb_setReg truth table across the §3.4 fates; probe-skipped passes never early/nack; **Q36 entry-deduped compensation: one per early at final completion OR kill (deduped by the LRQ entry); a replayed cflow does not re-early; kill-after-early fires real without sb_setReg**. |
| `test_probe_skip.py` | `¬isCacheable` ⇒ zero `VAProbeReq` on the probe channel + `memory_type` present on `LoadToDCacheReq` (I3/E3, with the TB responder). |
| `test_ordering_gate.py` | uop-marked strictly-ordered: no PA read before the load IS the head (the C_SO replay loop on `rob_head`, then proceed); `aq_class`: C_ST until `drain_frontier ≥ sq_snap` (VSQ ids); `ss_dep`: C_MA until the predicted VSQ entry is covered by the `st_addr_ready` frontier — **strict and non-strict identical (Q21 — no `st_data_ready_vec` path exists)**; **memoryType-classified (device) accesses take NO gate** (the I11 pin). |
| `test_amo_drain.py` | **§3.9:** the `is_amo_half` cflow's PA read held by C_ST until `drain_frontier ≥ sq_snap`; at pass the forward window is empty (no self-skip field); `amo_old_value` fires exactly once at final completion (same discipline as `set_reservation`); `sq_phys_idx` read from the Q-5′ pending table by `lq_idx`; NC/MMIO atomic load half faults (C-8); misaligned AMO raises (C-9 — no second translate). |
| `test_tlbi.py` | Stale marking of translated-unresponded passes AND LRQ entries; re-translation replay-shaped from the entry; effect suppression while stale; epoch-stamped responses (a re-issue never consumes the pre-invalidation result); `has_stale` truth; s0 passes unaffected; `tlbi_sync_comp` reaches zero. |
| `test_lr_amo.py` | LR completion calls `set_reservation` once (and not on replay/park/fault); an AMO half passes per §3.9. |

## 7. v1 Delta (what this retires)

- **Replaces `LQCoreCL_SubBlock_Spec.md` §3.3's whole execution path:** the per-entry FSM (`state_lq` valid/fsm/completed/stalled/`pending_producers`/`stalling_store_seq`) is gone; execution is four stage registers per pipeline instance, and every wait became either an LRQ cause (long waits: TLB, ordering, forward-data, queue space) or the s3 park (the short D-Cache wait, §3.5). The cflow's durable state lives on its LRQ entry (resolved address, replay, RAR registration, `stale`, `early_fired`).
- **v1 `violation_check` full-LQ scan at store translate → RAW registration/CAM** (RAW §7); the load-side `older_stores_scanned` materialization is gone (RAW §7; VLQ §3.5 migration note).
- **v1 in-entry D-Cache retry + `fu_nack` re-issue loop → LRQ** (LRQ §7); the ADR 0033 signals are retained with the same fire sites (§3.8) — the early-complete compensation is now **entry-deduped by the LRQ** (Q36).
- **Translate staging:** v1's same-cycle translate request/response surface becomes s0-request / s1-registered-result (stage cleanliness; one extra cycle vs v1 on the first pass — recorded for parity).
- **Retired v1 load-entry state:** the LQ data-path entry itself (address/data/fault live per-pass in stage latches); `possible_load_violation` (RAW §7); snoop re-issue bookkeeping (RAR §7).
- **Retired v2-draft mechanisms (ADR 0043, struck at Gate 2 — do not re-introduce):** the per-flow `vec_flow` transport (→ the coalesce stage's cflows — Block §8); the F-61 misaligned-vector-flow fragment split/merge on the vector path (→ vector unaligned raises at s0); the 8 B-bank-granular misaligned two-fragment split as the ONLY misaligned shape (→ in-line is native in the bank map; the pair machinery survives only for scalar line-crossing); the AMO self-skip (→ AMO-DRAIN's provably-empty window + I16); `st_data_ready_vec` consumption at the C_MA gate (→ Q21's uniform per-uop rule); pass-in-flight-only TLBI state (→ the LRQ entry is the durable stale mark's home).
- **New:** the RAR/RAW register+revoke discipline, the ordering gate's LRQ causes (**per-uop**), the Vector-LDU coalesce stage + reverse-bank-map scatter, the AMO-DRAIN gate + `amo_old_value` (C-2), the Q-5′ AMO pending-table read, the entry-deduped early-complete compensation (Q36), TLBI stale-on-entry + epoch, park, the fire-then-complete/park RAR fate (v1 had no RAR).

## 8. Open Items

- **[g-1 → cross-ref] `FlowIssueRate` (Block §2.3 gap g-1):** whether cflow generation from the coalesce stage is parameter-rate-limited is ADR-silent (the ADR rules only LRQ-full stalling and the per-uop gates). This spec states the two ruled gates (§3.1a #3) and leaves pacing to the Block-level knob pending a ruling.
- **[g-11 → cross-ref] `C_FF` wake key:** the LRQ spec's §8 gap (the `st_data_ready_vec` retirement's effect on C_FF's data-ready wake) — this block's `forward_resp.block_ref` production is unaffected, but the LoadUnit-side cause latch should be re-checked when the architect rules g-11.
