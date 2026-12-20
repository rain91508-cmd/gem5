# LSQv2 (STE100) Spec Set — Independent Consolidated Review

*Reviewer: GLM-5.4 (main agent, single reviewer, no sub-agents). Started 2026-12-19, completed 2026-12-20.*
*Reviewed set: `block_spec_cl_ste100/LSQv2_*.md` (15 files, 4,232 lines, ~1.0 MB).*
*Independence: no other reviewer's report was opened. `block_spec_cl/LSQv2_*` (the original copy) was not opened.*

## Summary

**Scope.** All 15 `LSQv2_*.md` files of `block_spec_cl_ste100/` were read in full (4,232 lines, about 1.0 MB), with `REQUIREMENTS.md`, `PROJECT_DICTIONARY.md` and a keyword search of `DTLBProbeCL_SubBlock_Spec.md`. The review is static: no model run and no testbench run supports it. Each finding cites the file section that it is based on, so an author can check it against the text in a few minutes.

**Independence.** No other reviewer's report was opened. The original set in `block_spec_cl/` was not opened. The review was done in one agent, without sub-agents.

**Verdict on the five questions.**

| Question | Verdict | Main evidence |
|---|---|---|
| Is the spec consistent? | **No.** | 18 cross-file consistency findings. Three rules have files on both sides: the credit-starved store at dispatch (VSQ-01), the cross-line link order (PSQ-01), and the "one call per interface" rule against five ports that take several calls per cycle (C-1). |
| Is the spec clear? | **Partly.** | The field tables and the per-port bounds are precise. The prose carries proof text, cost arguments and about 250 negative existence statements ("No X exists", "does not exist") that `REQUIREMENTS.md` bans. `committed` has two opposite meanings on the load side (VLQ-03). The first-fault logic has no state table (MB-03). |
| Is the spec self-contained? | **Mostly.** | It depends on an IQ entry interface that no file states (VLSQ-01), on `ROB`-stored snapshots and Commit behavior that are outside the set, and on DTLBProbeCL, which is outside the `LSQv2_*` name pattern (DTL-01). Six external premises are not stated (Part B.3). |
| Is it logically coherent? | **The core is. Three places are not.** | The core model holds together: VSQ-id age space, monotone frontiers, post-commit drain, credit reservation, RAW and RAR registration. The three breaks are the monotone frontier that must "hold" a store again (F-1), `cancel_return` outside the cancel case (F-2), and the one-call rule (C-1). |
| Is the architecture functionally correct? | **For the cacheable scalar and vector paths, yes as far as the text shows. Four items need a ruling before that claim can cover the whole design.** | F-1 (TLBI), F-2 (credit return), F-7 (ordered-store forwarding tie), F-8 (NC LR). |
| Is it hardware implementation friendly? | **Not as written.** | The set is a cycle-accurate specification of the Python model. It has unbounded per-cycle scans, same-edge step orders, linked-list walks and six keyed records for one store uop (Part B.2). An RTL contract layer is missing. |

**Finding counts in Part D.** 154 findings: 4 High, 58 Medium, 92 Low. By category: 46 clarity, 38 hardware cost, 22 performance, 18 cross-file consistency, 13 editorial, 7 self-containment, 10 functional-correctness questions. The architecture-level findings F-1 to F-10 and the proposals P-1 to P-14 are in Parts B and C and are not included in these counts.

**Items to resolve first.**

| Rank | ID | Sev | Item |
|---|---|---|---|
| 1 | F-1 | High | A TLBI-staled store is invisible to younger loads after the `visibility` frontier has passed it. A younger load can read memory without the store's bytes. |
| 2 | F-2 | High | The PSQ reservation record of a parked store is unwritten until promotion, and `cancel_return` has no stated value at a normal free. The literal text can create or lose credits. |
| 3 | F-3 | High | Cross-line scalar link and drain order is stated in three ways (Block §0, PSQ §3.1 against four other files). |
| 4 | F-4 | High | A LoadUnit instance is occupied until the D-Cache responds, so memory-level parallelism is capped at `LoadPorts = 3` (LDU-01). |
| 5 | F-5 | Med | Block I5 forbids repeated calls on one interface. Five ports need several calls per cycle. |
| 6 | F-6 | Med | The VSQ dispatch carve does not write `sew` and `ordered`. |
| 7 | F-7 | Med | Two cflows of one ordered store in one line have no tie-break in forwarding or RAW. |
| 8 | F-8 | Med | An NC LR issues without a drain term. |
| 9 | F-9 | Med | Store fault and Nack arms are unclear: first-call Nack and `sta_done`, the mid-cflow fault arm, the TLB slot lifetime on a Nack, the self-replay after an empty search. |
| 10 | F-10 | Med | Unstated premises: the trap grant, the first faulting element of a store, and the squash of a never-promoted store. |

## Part A — Review questions

### A.1 Consistency

The contradictions that change behavior, with the files on each side:

| Rule | Statement A | Statement B | ID |
|---|---|---|---|
| Credit-starved store at dispatch | VSQ §3.1 #1: `enq_alloc` NACKs unless the admission conjunction holds | Parent §3.1 #2, §3.6: the store gets a VSQ entry and an NSQ holder, takes 0 credits, and draws at promotion | VSQ-01 |
| Cross-line scalar link order | PSQ §3.1, PSQ §3.5, Block §0: high line is `link_head` | Parent §5, VSQ §2, PSQ §0, StoreUnit §3.6: low line is `link_head` | PSQ-01 |
| Calls per interface | Block I5, PSQ §0, VSQ §0, StoreSetCL §0: one call per cycle | `set_can_wb` (commit width), `mark_store_addr_ready` (4), `set_executed` (5), `free_store`, `replay_free` | C-1 |
| Empty replay search | PSQ §3.1, Parent §3.6, StoreUnit §3.5: the store returns to the NSQ | StoreUnit §3.2 #1a: the store "waits STA-side" | STU-01 |
| `stale_count` | PSQ §1.2: combinational owner-filtered count | PSQ §3.9: the fresh result "decrements" it | PSQ-10 |
| Liveness gate at RAW | VSQ §3.3b, RAR §3.3, LRQ §3.2: the gate stands at RAW §3.3 | RAW §3.2 #4, §3.3: no gate read at RAW | RAW-03, RAR-04 |
| NC LR drain term | LRQ §3.3: `¬committed` alone | LoadUnit §3.3 #1: orphan release tests `drain` | LRQ-01 |
| Zero-participation settled test | TestbenchInjection §0: `psLsElem > 0` | PSQ §3.8: `executed ∧ ¬sta_done ∧ link list empty` | TBI-02 |
| Number of RAW fire sites | TestbenchInjection §0: three | PSQ §0, RAW §0, dictionary: two | TBI-01 |
| Frontier count in the PSQ | "six" (§1.2, §3.8), "fifth frontier" (§1.2), seven folds (§3.8) | same file | PSQ-18 |

Five more are in Part D (BLK-14, BLK-20, PAR-06, PAR-09, TBI-03).

### A.2 Clarity

1. **Banned text stays in the twins.** `REQUIREMENTS.md` bans history, rationale and proof sketches. The set keeps liveness proofs (PSQ §3.6, VSQ §3.3b), cost paragraphs (VSQ "Cost note", VLQ §5), timing proofs (RAW §4, RAR §4) and the names of designs that were replaced (PSQ §3.6 and §5, LRQ §5, LQSupport §5, StoreUnit §5, VectorLSQ §5). The header row of PSQ-17 lists the sites.
2. **Negative statements dominate.** A text search of the 15 files finds about 250 forms of "No X exists", "does not exist" and "never ... exist" in 155,000 words. They are densest in PSQ, StoreUnit, RAW, RAR and MergeBuffer. A reader who does not know the replaced designs gets no information from them.
3. **One idea, many copies.** The `sta_done` vacuity rule is stated at least ten times in the Block spec (BLK-09). "The per-uop record is the IQ entry" appears more than eight times in VectorLSQ (VLSQ-06). VSQ §0, §3.2 and §3.5 state the retire rule three times (VSQ-12).
4. **Terms with two meanings.** `committed` means "executed" in the VLQ and "retired at the ROB" in the LRQ (VLQ-03). "Admission" covers the VSQ allocation, the credit draw and the NSQ promotion (BLK-03). A frontier "holds" at an entry that it has already passed (PSQ §3.8, F-1). `ordered`, `cflow-arrived`, `overlay`, `limbo` and `convoy` are not in the dictionary (PSQ-20, STU-09).
5. **No state tables.** The first-fault logic (MergeBuffer §3.4) and the PSQ-full replay (PSQ §3.1) are the two hardest mechanisms. Both are written as rules over flags, with no state list and no flow.
6. **Size.** The set has about 1.0 MB for one implemented configuration. Block §2.2 states that no tier above VLEN = 128 is implemented or tested.

### A.3 Self-containment

The set states most of its own mechanisms. It is not self-contained in these places:

| Dependency | Where the set uses it | ID |
|---|---|---|
| IQ entry fields `{entry_id, mb_index, dest_vec_reg}` and the iq-index pair | VectorLSQ §1.1, §3.1 | VLSQ-01 |
| ROB entries that store `vsq_snap` and `lq_snap` | VSQ §3.3a, VLQ §3.4 | Block §2, §6.6 (cited) |
| Commit behavior: destination release custody, drain-then-interrupt, held-dest list | StoreUnit §3.4, Parent §3.4 | STU-07 |
| TLBI controller: when `tlbi_inv` fires, and what happens to completed younger loads | Block §6.7 | F-1 |
| DTLBProbeCL `translate_result` contract | Block §3.1, all translation paths | DTL-01 |
| Physical address width | LQSupport §3.2 (50 bits implied) | LQS-03 |

### A.4 Logical coherence

The core is coherent and has five good properties:

- One age space. Every store-side comparison uses the VSQ id with two wrap bits. No age matrix is stored.
- Monotone frontiers. Six published pointers and one commit pointer drive every wait on the load side and the store side.
- Post-commit drain. No store byte leaves the LSQ before commit, so a squash has no memory repair.
- Credit reservation at dispatch. A store always holds the credits for its worst case.
- Structural freshness. Settle pulses with `alloc_gen` and transaction-slot flags replace every epoch counter.

Three rules do not fit the model:

1. **The monotone frontier and the stale store (F-1).** A frontier can hold an entry that it has not passed. It cannot hold an entry again.
2. **`cancel_return` on every free (F-2).** The computation is defined for a cancel mark. It also runs at the free of a drained uop and at the free of a store that never held credits.
3. **The one-call rule against multi-call ports (C-1).** I5 says that a multi-call case is resolved by one call with a multi-entry payload. Five ports are specified with several calls per cycle.

### A.5 Functional correctness

Paths for which the text gives a complete and sound argument:

- Scalar and vector load and store, cacheable, aligned and misaligned in line.
- Cross-line scalar store (two cflows, one VSQ entry). The order of the two lines does not affect the architectural result.
- RAW violation and nuke, with the same-pass bypass and the matched-delay pair.
- PSQ-full liveness, through the head grant, the replay search and the drain.
- VSQ-id reuse without aliasing (VSQ §3.3b).
- LL/SC reservation and the three-term verdict.

Items for which the text as written does not establish correctness: F-1 to F-10 in Part B.

### A.6 Hardware implementation friendliness

See Part B.2.

## Part B — Architecture-level findings

### B.1 Functional correctness and completeness

**F-1 (High, FC) A TLBI-staled store does not block younger loads.** Source: PSQ-02, with Block §6.7, LRQ §3.2, RAW §3.1 and §3.2.

- A store `S` becomes address-visible and RAW-complete. The `visibility` frontier passes `S`.
- An SFENCE.VMA that is younger than `S` executes. `mark_stale` marks `S` (PSQ §3.9).
- A load `L` that is younger than `S` executes. Its `forward_query` gets no candidate, because a stale entry "is not a forwarding candidate while its mark stands" (PSQ §3.3). Rule 1 returns `miss`. The PA read proceeds.
- `L` does not register in RAW: the registration condition is `is_before(visibility_frontier, sq_snap)`, and the frontier is a monotone pointer that has passed `S`.
- `S` re-translates and fires the deferred RAW presentation. No registration names `L`. `L` keeps a value that does not contain the bytes of `S`.

Block §6.7 says "Both ordering frontiers hold at stale entries". A monotone fold cannot do that for a store that it has passed. The design is safe only with one of these additions:

1. A stale PSQ entry is a *blocker* in the forward CAM. It keeps its old line and bitmap, and a matching query returns `incomplete` until the fresh result lands.
2. RAW keeps a registration while any store of the thread is stale: release needs `is_not_before(visibility, sq_snap) ∧ ¬has_stale_store[tid]`.
3. The load side gates PA issue on `¬has_stale[tid]` until `tlbi_sync_comp`. This is the simplest form and costs a stall of the thread's loads for the re-translation time.

A second point is open in the same area. `tlbi_inv` marks load cflows "in their LRQ entries" only. A load that is younger than the SFENCE.VMA and has already completed has no LRQ entry. The set does not say that the TLBI controller squashes it, or why its old translation is correct.

**F-2 (High, FC) Credit return outside the cancel case.** Source: VSQ-02, TestbenchInjection §4 #4.

- A parked store holds no reservation record until promotion, because PSQ §3.0 writes `nsLsElem_resv` only at `reserve_credits`.
- If the store is squashed before promotion, `cancel_return` runs and PSQ §3.7 branch (a) returns `nsLsElem_resv`, which no edge wrote for this key.
- `cancel_return` also runs at the normal free of a drained uop. For that uop branch (c) returns `psLsElem_latched − k` with `k = 0`. The accept-pops have already returned the same credits.

The fix needs two statements: the value at a normal free is zero, and the record of a key is carved at VSQ allocation (or a `reserved` bit selects the branch).

**F-3 (High, CS) Cross-line link order.** Source: PSQ-01. Four files agree on a low-line head. PSQ §3.1 and PSQ §3.5 give the high line as the head. Block §0 agrees with them. One sentence in PSQ §3.1 and one in Block §0 need a correction.

**F-4 (High, PF) Load pipeline occupancy.** Source: LDU-01. This item is a performance item. It is ranked with the correctness items because it bounds the memory-level parallelism of the core at 3.

**F-5 (Med, CS) The one-call rule.** Source: VSQ-04, SSC-01, and Block I5.

**F-6 (Med, CS) The VSQ dispatch carve.** Source: VSQ-03. `sew` and `ordered` are in the §2 table as `enq_alloc` fields and are not in the §3.1 #2 list.

**F-7 (Med, FC) Forwarding tie for an ordered store.** Source: STU-04. Two cflows of one uop can be in one line with overlapping bytes. PSQ §3.3 selects the youngest match by VSQ-id age, and both cflows have the same age. The drain uses the link order, and forwarding must use the same order: the later link node supplies the overlapping bytes.

**F-8 (Med, FC) NC LR ordering.** Source: LRQ-01, PAR-08, LDU-10. An NC LR issues its read at commit. An older NC store to the same address can still be in the PSQ. The IO/device class in the same list has a drain term.

**F-9 (Med, CL and FC) Store fault and Nack arms.**

| Item | Source |
|---|---|
| `sta_done` and `psLsElem_latched` when the first `write_addr` of a batched store is the Nack arm | PSQ-05 |
| The mid-cflow fault arm sets `has_exception = 0` and also says "no beat drains" | STU-03 |
| One Nacked translation holds two of the 16 shared TLB slots | STU-06 |
| After an empty replay search the store returns to the NSQ and executes STA again until a slot is free | STU-01, STU-02 |

**F-10 (Med, CL) Unstated premises.** The set is correct if each of these holds, and it states none of them:

1. A trap is presented only after every sibling uop of the instruction completed (trap grant, PSQ-03, VSQ-06).
2. The first faulting element of a multi-cflow store is the minimum over its faulting cflows (PSQ-04).
3. A store's instruction completes only after its STD data is delivered, so a committed store can always drain.
4. A D-Cache beat is accepted in finite time and its response arrives in finite time (PSQ §3.6 names this premise).
5. The IQ and the ROB provide the interfaces of A.3.
6. The TLBI controller behavior of F-1.

### B.2 Hardware implementation friendliness

**What helps an implementer.** Every state field has a reset value and a "set / cleared by" column. Every port has a per-cycle bound. The scalar and vector paths share one cflow model and one forwarding key. The squash is one mark cycle in every structure. No epoch counter exists in the set.

**What blocks a direct RTL implementation.**

| Theme | Where | ID |
|---|---|---|
| **Unbounded work in one cycle.** Seven prefix folds examine up to `VSQSize` entries and pass any number of them. The VLQ dequeue frees the whole passable prefix. A squash marks and compares up to 128 entries in one pass in the VSQ, the StoreSet `storeList` and the VLQ. `lq_free_edge` is a scan over the LRQ per freed entry and per flushed position. | PSQ §3.8, VLQ §3.3, VSQ §3.3, StoreSetCL §3.4, LRQ §3.5 | PSQ-06, VLQ-05, SSC-03, LRQ-04 |
| **Same-edge step orders.** Each block has an intra-pass order of 6 to 10 steps, and later steps read the writes of earlier steps in the same cycle. | PSQ §4, LRQ §4, RAW §4, StoreUnit §4, VLQ §4.1 | PSQ-12 |
| **Matched timing pairs.** RAW correctness depends on `num_w_delay = 2` against the 3-stage pipeline and against the committed frontier read. | RAW §4 | RAW-02 |
| **Linked-list walk with a stored cursor.** The PSQ drain cursor validates each hop, stops at a mismatch and restarts to revisit deferred nodes. | PSQ §3.5 | PSQ-07 |
| **Keyed records beside the queues.** A store uop has a VSQ entry, an NSQ holder, a `storeList` record and six PSQ per-key records. A load uop has a VLQ entry, LRQ entries, a RAW entry, a RAR entry, a pending-table record, a MergeBuffer slot and a fault record. | PSQ §2, Parent §3.6, StoreSetCL §2, VectorLSQ §2, LoadUnit §2 | PAR-03, PSQ-11, SSC-02, VLSQ-02, LDU-03 |
| **State with no reader.** `rob_idx` and `addr_ready` in `storeList`; `isvec`, `dst_initialised`, `retired` and `debug_paddr` in the VLQ; `datavalid` in RAW; `data_valid` in RAR; `seqnum` in the MergeBuffer; `l1_data` on `translate_result`; the retire pointers and the `pop_by_retire_pos` sink. | Part D | SSC-02, VLQ-02, RAW-04, RAR-06, MB-07, BLK-06 |
| **Sizes that are not powers of two.** `VLQSize = 120` and `LRQSize = 120` need a modulo for each entry access and each free-list access. | VLQ §1, LQSupport §3.5 | VLQ-04, LQS-02 |
| **Multi-thread logic at one thread.** Round-robin arbiters, per-thread partitions and owner filters exist for the configuration `MaxThreads = 1`. | PSQ §3.5, LRQ §3.3, StoreSetCL §3.1 | PSQ-07 |

**Storage at parity (from the spec tables).** VSQ 128 entries, NSQ 128 holders, PSQ 64 data entries of `VLEN` bits plus control, `storeList` 128, VLQ 120, LRQ 120 with about 22 fields, RAR 96, RAW 56, MergeBuffer 16 slots, fault records 120, completion queue 120. The VSQ, the NSQ and `storeList` are three arrays of 128 records for a store population that the credit pool limits to 40 scalar stores (VSQ-11).

**What the set needs for RTL.** An implementation contract for each block with four items: a bound on the entries that one cycle can pass, a list of the reads that must be registered, the set of state bits that a reader uses, and the list of same-cycle compositions that an implementation must keep. The model specification can then stay as the executable reference.

### B.3 External premises

See F-10 and A.3.

## Part C — Improvement proposals

Each proposal names the findings that it addresses. "Cost" is a judgement from the spec text, not a synthesis result.

| ID | Proposal | Expected benefit | Cost and risk | Findings |
|---|---|---|---|---|
| P-1 | **Issue the PA read from the LRQ, not from the pipeline instance.** At s2 the pass writes its query results into the LRQ entry and leaves the instance. The D-Cache response returns the cflow to s3. | Memory-level parallelism rises from 3 loads to the LRQ size. This is the largest scalar performance limit in the set. | One LRQ state, one return path into s3, and a response arbitration. The RAR park loop (re-query in each park cycle) needs a replacement. | LDU-01, LDU-02 |
| P-2 | **Re-issue a stored-address replay at s2, and select a woken entry in the pass of its wake.** | 2 cycles less on each `C_FF`, `C_MA`, `C_SMF` and `C_RAR` replay. | Small. | LRQ-02 |
| P-3 | **Set the reset value of `VEC_LFST_ENABLE` to 1.** | Removes the nuke of each vector load that follows a vector store in program order. | None. The mechanism is specified. | SSC-04 |
| P-4 | **Raise `MergeBufferSize` to 32 and `VLoadPorts` to 2.** | Four vector load instructions in flight instead of two. Completion of an 8-uop instruction in 4 cycles instead of 8. | About 5.4 kbit for the slots, and one more completion port. | MB-01, MB-04 |
| P-5 | **Hold the `lq_idx` of an AMO in a small register instead of the VLQ entry.** | `ld_wb_ptr` moves at load completion. RAR registrations and `C_RAR` waiters are not stopped for the AMO's drain. | A register file with a few entries and an age compare. | VLQ-01, RAR-01 |
| P-6 | **Register a vector load once in RAW and in RAR.** One entry for one uop, with the uop's line set. | A 16-cflow vector load takes 1 entry instead of 16. Fewer `C_RAW` and `C_RAR` replays. | A wider key or a small line list in the entry. | RAW-01, RAR-01 |
| P-7 | **Store the full line tag in the RAR entry, or use the 24-bit RAW key.** | Removes the pipeline flush that each 16-bit collision on a released entry causes. | About 30 bits for each of 96 entries. | RAR-02, LQS-05 |
| P-8 | **Decide whether RAR is required by the target ISA.** RAR exists to keep load-to-load order to the same line. | If it is not required, one structure (96 entries, 4 read ports), one release port and one squash source are removed. | An architecture decision, not a design change. | RAR-01, RAR-02 |
| P-9 | **Replace the PSQ-full replay with an allocation wait.** The waiting store holds one wait entry and takes freed slots in order. | Removes the replay search, the window cancel, the `psq_resv_ptr` retreat, `eorn`, the W34 fan-out and the STA re-execution loop. | The head-of-line case needs a check: the head grant and the victim free are the two exits of the present design (PSQ-08). Make a data-only park consume one reserved credit so that slot accounting and credit accounting agree. | PSQ-08, PSQ-09, PSQ-13, STU-02 |
| P-10 | **Keep the store uop in the IQ until STA completes, and remove the NSQ.** | Removes 128 holders and the park, the global park and the one-grant-per-cycle promotion. Cross-thread blocking by one thread's parked store ends. | IQ entries are held for the STA latency. Replay re-issues from the IQ. | PAR-03, PAR-04, PAR-05, VSQ-11 |
| P-11 | **Compute the vector store cflow plan in one cycle and stream it from a plan buffer.** | A vector store holds an STA instance for 1 cycle instead of 16. Scalar STA is not delayed. | A plan buffer of `MaxFlowNum` entries for each vector lane. | STU-05 |
| P-12 | **Translate once per page for a vector uop.** | A strided or indexed uop makes 1 or 2 DTLB requests instead of up to 16. | A small page-number compare in the vector STA and LDU. | VLSQ-04 |
| P-13 | **Use the L1 probe data, or remove the data leg.** The VIPT probe returns the line with the translation. | If the data is used, an L1 hit completes one stage earlier and needs no PA read. If it is not used, the response buffer loses a line-wide field. | Use: a tag check before the data is used. Remove: none. | BLK-06, LDU-08, DTL-02 |
| P-14 | **Hold the commit of an NC SC until the verdict.** | Removes the held-dest list, `dest_release_pending` and the W47 and W48 edges. The destination is written before commit. | The SC stays at the ROB head for the monitor round trip. | STU-07 |

Two more performance items have no separate proposal: `DcacheWritePorts = 1` drains one cflow in each cycle, and a FENCE waits for `resp_frontier` (BLK-13, PSQ-15). `free_width = 4` returns freed LRQ slots over several cycles after a squash (LQS-01).

### C.1 Verification log for the first-pass items

| Item | Status after the full read | Evidence |
|---|---|---|
| BLK-03 credit-starved store | Resolved in favor of the Parent. The VSQ text is stale. | VSQ-01 |
| BLK-10 `old_vd` before the first arrival | Closed. The MergeBuffer slot latches it at issue. | MergeBuffer §1.1, §2 |
| BLK-11 IO/device load against an older store | Closed. The IO/device commit gate has a drain term past `sq_snap`. | LRQ §3.3 |
| BLK-15, BLK-17, BLK-18, BLK-19, BLK-20 | Open. No later file changed them. | Part D.1 |
| PAR-08, LDU-10 NC LR | Open. | LRQ-01, F-8 |
| PAR-09 cross-line order | Open, and now four files against two. | PSQ-01, F-3 |
| PAR-03 NSQ and VSQ duplication | Open. | P-10 |
| LDU-01 pipeline occupancy | Open. | P-1 |
| H-1 ROB commit gate (earlier review) | Closed in this set. `psq_cmt_ptr` holds at check-pending entries. | PSQ §3.8, VSQ §2 |
| H-2 segment-kind trap (earlier review) | Closed in this set. Siblings are classified by chunk. | VSQ §3.2 #3 |

## Part D — Per-spec findings (working notes, written while reading; findings are finalized by Part B)

### D.1 `LSQv2_Block_Spec.md` (773 lines)

*Status: first-pass notes. Items marked "verify →" are re-checked against the sub-block specs in Part C.*

| ID | Sev | Cat | Finding |
|---|---|---|---|
| BLK-01 | Low | CL | Contents line lists §0–§6 and §9 only; §7 and §8 do not exist, and the invariant list skips I7 (I6 → I8). Harmless, but a reader assumes missing content. |
| BLK-02 | Low | CS | §2 width table, `MaxThreads` row: "value = 1 … It is the only configuration this set is parameterized for." §2.4a defines a multi-thread configuration "parametric in `NumEnabledThreads`" and §2.2 defines per-tid structures. The row is stale. |
| BLK-03 | Med | CL | "Admission" is overloaded. I1: "One VSQ entry for each store uop … at dispatch" and admission = `VSQ-free ∧ (own-head-empty ∧ avail ≥ nsLsElem) ∧ NSQ-slot-free` (+ global park). §0 NSQ row: "Every dispatched store creates an NSQ holder entry at dispatch … An entry is admitted with credits sufficient and no parked head in its own thread." §6.4a step 1: "Every dispatched store creates its NSQ holder at dispatch … A parked uop takes its credits at that promotion edge, not at dispatch." It is not decidable from the Block spec whether a credit-starved store holds a VSQ entry while parked, what `VSQ-free` guards, or whether the IQ ever sees the uop before promotion. verify → Parent §3.1 #2, §3.6. |
| BLK-04 | Low | CL | Three names for two things: `ORBSize` (§2.2), `IORN = ORBSize` (§2.2, §2.6), and the counter `eorn` (§2.2, §2.6). `IORN`/`eorn` are never expanded. |
| BLK-05 | Low | CL | §2.2 VLEN tier table has ambiguous cells: `RAWSize` at VLEN=512 reads "unchanged / `MaxFlowNum` = 64" (is RAWSize 56 or 64?); `MergeBufferSize` is 16 at parity but "8 (floor)" in both scaled columns, i.e. the table shows a smaller value at larger VLEN; `LRQSize` jumps 120 → 256 for a 2× VLEN. |
| BLK-06 | Med | HW | Vestigial/dead payload fields are retained "for compatibility": `l1_data` on `translate_result` ("LoadUnit does not consume the field … Disposition: reserved"), store-side `is_frag1` ("presented as `0` on every store-side request"), `squashed`/`predicated`, `youngest_seqnum`/`retire_pos` ("never read as keys"), `boundary_pos=None`, and five frozen `insert_store` fields "carried, not read". `translate_result` is a FIFO (`ResponseBufferDepth`) at `DTLBPorts` width, so `l1_data` alone costs (port width × depth × line width) flops for no consumer. verify → width of `l1_data` in LoadUnit/DTLBProbeCL. |
| BLK-07 | Med | HW | §0 "VSQ-id frontiers": six frontiers are each "a combinational prefix fold over the PSQ entry set (PSQ §3.8) … recomputes in one cycle … The timing and area budget of the combinational fold is a separate derivation, not stated here." Per-entry facts ("all cflows PSQ-resident", "RAW check complete") are universals over a linked cflow list. A single-cycle fold over up to `VSQSize` entries × 6 frontiers, each needing an aggregate over linked PSQ entries, is a long path unless per-VSQ-entry summary counters exist. verify → PSQ §3.8. |
| BLK-08 | Low | HW | `retire_ready` and `visibility` "aggregate near-identical predicates" (§3.6) and are deliberately not de-duplicated; `st_addr_ready`, `data_ready` fold the same `sta_done`/store-bytes terms. Six parallel folds where three shared per-entry summary facts would serve. |
| BLK-09 | Med | CL | The `sta_done` / empty-set-vacuity rationale is restated at least ten times (§0 `sta_done`, `cflow-resident`, `retire_ready`, `visibility`, `drained`, `canWB` rows; I4; I17; I18; §2.6; §3.6; §6.2 step 4). Each copy is a divergence risk and a readability cost. One normative statement plus cross-references would be cleaner. |
| BLK-10 | Med | FC? | §3.5: "`old_vd` on `execute_vec_load` is consumed at the first cflow arrival", and the first arrival may be many cycles (miss, replay, StoreSet gate) after the accept that ends the IQ-entry lifetime. §3.6 says only "The MergeBuffer slot gains the mask and `has_exec_context`", and §3.5 says the slot is "~`VLEN + MaxFlowNum`". Where `old_vd` (VLEN bits) is held between accept and first arrival is not stated here. verify → MergeBuffer §2, §3.1 #2, §3.5. |
| BLK-11 | Med | FC? | I11: an IO/device load is commit-gated and "the LRQ release[s] the entry to issue exactly one access" once `committed` is set. The store-retire gate only requires older stores to be PSQ-resident and RAW-checked, not drained (drain is post-commit). Nothing in I11 says the IO/device pass waits for `drain` or forwards from the PSQ, so a committed device load can reach memory ahead of an older same-address store still sitting in the PSQ. verify → LoadUnit §3.2 #6, §3.3 #3. |
| BLK-12 | Low | CL | §6.6: "A credit exists if and only if a slot is free." False as written: `PSQCredits = PSQSize + ORBSize` over-reserves, and a parked or reserved-not-yet-STA store holds credits without a slot. |
| BLK-13 | Low | PF | Accepted serialization: `FlowIssueRate = 1`, `VLoadPorts = 1`, `VStoreAddrPorts = 1`, `VStoreDataPorts = 1`, `DcacheWritePorts = 1` ("A maximal uop of `MaxFlowNum` = 16 cflows takes 16 drain cycles"). One maximal store uop owns the only drain port for 16 cycles, and `has_stores_to_wb`/fence latency inherits that. |
| BLK-14 | Low | CS | §2.2 "Shared-queue restatement": "VLQ and VSQ stay per-thread", while the same section and §2.4a define them as one array "statically partitioned among the enabled threads"; the NSQ is "one shared structure with per-thread heads" (§0) and also listed among the "single shared instances". Terms are used in two senses. |
| BLK-15 | Low | ED | §4 row 6 ends with a dangling "entry."; §1 "A page-crossing NC/device load takes the second-page rule (LoadUnit §3.2 #7)" vs I11 "page-crossing NC load takes the split pair (LoadUnit §3.6)" cite different homes for the same case. verify → LoadUnit. |
| BLK-16 | Med | HW | §3.5 vector issue transport: `execute_vec_load` carries `vma_mask[VLEN]`, `idx_operand[≤VLEN]`, `old_vd[VLEN]` plus the shape tuple, and the same mask/`old_vd` are delivered again on `vec_exec_context(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])`. Three VLEN-wide operands per vector load issue is a large read-operand/issue-slot payload; `vma_mask` is carried at VLEN bits although a uop has at most `MaxFlowNum` elements. |
| BLK-17 | Low | CL | §2.6 calls the bundle bound `PSQCredits ≥ MaxFlowNum + 2·(StoreInsertPorts−1)` a liveness constraint, but with running-balance admission and NSQ parking a short pool only parks a request; non-negativity no longer depends on the bound. It is a dispatch-stall bound, not a liveness one. verify → Parent §3.1 #2. |
| BLK-18 | Low | SC | The Block spec cites DTLBProbeCL as sub-block 16 of 16, but it is not an `LSQv2_*` file; the seven-field `translate_result`, `classify()` input contract and `l1_data` width are owned there. The LSQv2 set is not self-contained without it. |
| BLK-19 | Low | CL | §6.6 "No mid-instruction boundary exists" (squash is instruction-granular) coexists with trap-time partial cancel of a vector store "in the faulting chunk and above it" (§6.4a step 5) and first-fault truncation of younger uops (§3.5(b)). The two mechanisms are different, but the Block text never states that trap/truncation, not squash, is where uop-granular cancel happens. |
| BLK-20 | Low | CS | §0 NSQ row: "No parked head in any thread waits for credits." Parent §3.6 rule 6 says the opposite ("any thread's NSQ head parked waiting for credits" activates the global park). The sentence has no reading consistent with the rest. |

### D.2 `LSQv2_LSQParentCL_SubBlock_Spec.md` (349 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| PAR-01 | Low | CL | §1.2a read mesh: row 3 is missing and rows 15–19 are numbered twice (two different datums each carry numbers 15–19). A cross-reference to "mesh row 15" is ambiguous. |
| PAR-02 | Low | CL | §1.2b wiring table: W30 is missing; W4a/W4b/W21–W48 continue after W20, out of numeric order. The stated count ("60 rows") is correct. |
| PAR-03 | Med | HW | The NSQ duplicates the VSQ. Parent §3.1 #2: "Dispatch proceeds if and only if `VSQ-free ∧ NSQ-slot-free`"; §3.6 rule 1: "Every dispatched store creates its NSQ holder at dispatch"; rule 4: "No holder outlives its VSQ entry"; rule 5: "The entry holds the full Instruction object reference … Register ids are held." A parked store therefore holds both a VSQ entry and an NSQ holder, `NSQ-slot-free` is implied by `VSQ-free`, and the holder is a second full store-issue record (operand ids for STA/STD re-issue) living as long as the VSQ entry. |
| PAR-04 | Med | PF | §3.6 rule 2: "One grant exists per cycle. The arbiter grants a single promotion head per cycle", while dispatch admits up to `StoreInsertPorts` = 4 per cycle and `psq_resv_ptr` gates IQ scheduling. After any credit starvation the parked convoy re-enters at one store per cycle. |
| PAR-05 | Med | PF | §3.6 rules 0 and 6: "Small arrivals do not flow while a head is parked"; "Under the park all following store dispatches park too, in all threads." One thread's large vector store parks every thread's later stores (cross-thread head-of-line blocking). |
| PAR-06 | Med | CS | Commit gating is specified twice with separately worded predicates: Commit's gate on `psq_cmt_ptr` (§3.4 "ROB commit is gated past `psq_cmt_ptr`") and the VSQ retire walk on `retire_ready_frontier` (§3.3). They must agree cycle-by-cycle or a store either commits without `canWB` or never commits. The `psq_cmt_ptr` row is also internally inconsistent: "The pointer advances only over two entry classes" (no RAW-check term) and then "Five entry classes hold the pointer … check-pending entries"; Block §0 requires the check complete. |
| PAR-07 | Low | CL | §3.4 `retire_ready_frontier`: the name says ready, the value is "the oldest VSQ entry with store bytes and an unpassed retire gate" (the oldest not-ready entry). Same row: "The two folds coincide in value on every entry. The two folds must not be deduplicated." |
| PAR-08 | Med | FC? | §3.8 NC-LR row: "The commit mark alone gates the load. No drain term exists (LRQ §3.3)." The IO/device row requires "The drain frontier passes its `sq_snap`"; the NC LR is diverted at s1, before the s2 `forward_query`, and issues one post-commit PA read. An older same-address NC store that has `canWB` but whose beat is not yet accepted can be bypassed. verify → LRQ §3.3, LoadUnit §3.9. |
| PAR-09 | Med | CS | Cross-line store drain order: Block §0 says "the high side's cflow is the link head, and the low side's cflow follows"; Parent §5 says "The cflows link with the low line as the head … The pair drains low line first." verify → StoreUnit, PSQ. |
| PAR-10 | Low | HW | §2/§3.7 pending table `state_pending_lq[tid][lq_idx]`: "A record lives from its insert-latch edge until the named VLQ entry frees." It is a second VLQ-indexed array, cancelled by `rob_idx` membership (order 7c, `VLQSize`-wide walk) while the VLQ itself is cancelled by the `lq_snap` range. |
| PAR-11 | Med | HW | §3.4 "Load-side companion (skip-and-release)": Commit's destination-free compare "also ranges over the hart's live commit-gated LRQ entries", i.e. a search of the LRQ by `dest_phys_reg`, plus a `release_owed` mark and the W48 push. verify → LRQ §2, §3.3. |
| PAR-12 | Low | ED | §3.7 numbering is 1, 2, 3, 4, 5, 7, 8 (no point 6). |
| PAR-13 | Low | CL | §2 `state_free_sq`: the row gives a "tight count" `min(VSQ_free, ⌊free_credits/2⌋)` and a "looser minimum" `min(VSQ_free, free_credits)` for one published field; §3.4 publishes the looser one. With vector stores in flight the published figure over-reports admissible scalar stores. |

### D.3 `LSQv2_LoadUnit_SubBlock_Spec.md` (310 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| LDU-01 | High | PF | A pipeline instance is occupied for the whole D-Cache latency. §3.5: "A pass with an accepted request holds in s3 until its `LoadDCacheResp` lands"; §4: "Minimum first-pass latency: 4 cycles (s0–s3) when D-Cache answers in the first s3"; §3.5: "Parked passes stall only their own instance". With `LoadPorts = 3`, at most three loads can wait for memory at once (three more while parked on request acceptance is not possible: the park precedes acceptance). Memory-level parallelism is capped at `LoadPorts`, not at `LRQSize`. |
| LDU-02 | Med | CL | Two different treatments of one event (D-Cache does not accept the PA read): cacheable passes park inside the pipeline (row 5, §3.5) and re-run `forward_query` and RAR `requery` every cycle; plain-NC passes take `C_DM` and replay from the LRQ (§3.3 #3). The park blocks the instance and burns a CAM port per cycle; the replay does neither. |
| LDU-03 | Med | HW | §2 `state_coalesce[(tid, entry_id, uop_idx)]` holds an "Active vector uop's operands" (`idx_operand[≤VLEN]`, `vma_mask[VLEN]`, base, stride) and is "Bounded by per-thread VLQ partition depth with no accept stall". That is a VLQ-deep (120) operand store of roughly 2·VLEN bits per entry, with no row in Block §2.2, which says every capacity is listed there and that no per-uop LSQ record exists. |
| LDU-04 | Med | HW | §1.2 `dcache_load_pa_cancel`: "PL2 drops the tracked access. PL2 issues no response for the access." A real cache cannot abort an access, and a cacheable read needs no abort: the late beat is already dropped by the `cflow_hint` mismatch. The port is an extra D-Cache interface with no hardware need. |
| LDU-05 | Low | HW | Side arrays indexed by another structure's index: `state_split_dest`, `state_split_done`, `state_split_head_type` keyed `(tid, lq_idx)` (VLQ-deep, used only by line-crossing scalar loads), and `state_early_fired` keyed by `lrq_idx` ("LRQ holds no early-fired bit"). In hardware these are fields of the VLQ or LRQ entry. |
| LDU-06 | Low | ED | Header "Wiring parent: Parent §1.2b rows W2, W3, W5, W6b, W8, W11, W16" lists a small subset of the rows the file uses (W6a, W18/W18b, W23, W25–W29, W32, W35, W38–W40, W43, W44). |
| LDU-07 | Low | ED | §3.4 table: a row "5e — — Deleted." is kept; rows run 5, 5c, 5d, 5e, 6, 6b with no 5a/5b. |
| LDU-08 | Low | HW | The VIPT probe (§0, §3.2 #2) is issued on every access "regardless of `memory_type`" and returns `VAProbeResp(tag, hit, data)`, but "only `l1_hit` is consumed here" (§5). The returned line data is dead payload, as is `translate_result.l1_data` (BLK-06). |
| LDU-09 | Low | HW | §3.8 early-complete speculation: blind shift-register pops, a per-uop vector countdown with pre-pop re-push and pop-cycle correction, and a `fu_nack` protocol whose correctness depends on IQ and ReadOperand having "no read-side readiness gate". Consider making this feature optional behind one parameter so a first silicon pass can ship without it. |
| LDU-10 | Med | FC | §3.9 NC LR: "Issues `excl = 1` read only post-commit", with no forwarding step and no drain term (see PAR-08). The IO/device class in the same section waits for `drain` past `sq_snap`; the NC LR does not. verify → LRQ §3.3. |

*Session note: the review resumed on 2026-12-20 from D.4 onward. The header date stays 2026-12-19 (start date).*

### D.4 `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (390 lines)

*Status: first-pass notes. Items marked "verify →" are re-checked in Part C.*

| ID | Sev | Cat | Finding |
|---|---|---|---|
| PSQ-01 | High | CS | Cross-line scalar link and drain order is stated three ways. §0: "the low side is the link head. The issuing pass presents the high line first." §3.1: "links in reverse arrival order by prepend. The low line lands first, and the high line lands second as `link_head`. Drain walks the VSQ chain from `link_head` (high line, then low line)." §3.5: "Formation builds the list in ascending element order (StoreUnit §3.1a)." The §0 and §3.1 sentences disagree on which line arrives first and on which line is the head. Block §0 and Parent §5 take opposite sides (PAR-09). The order is architecturally benign (both lines drain post-commit and a crossing NC/device store is rejected), but the StoreUnit issue order, the drain order, and every test oracle depend on it. One statement must win. verify → StoreUnit §3.1a. |
| PSQ-02 | Med | FC? | A stale or Nacked store entry "is not a forwarding candidate while its mark stands" (§3.3), and a query with no candidate returns `miss`, so the D-Cache read proceeds (rule 1). The `visibility` frontier is a monotone pointer and has in general already passed that store, so it cannot hold the load again. The younger load then reads memory without the store's bytes. The design is safe only if (a) the load side gates PA issue on `has_stale[tid]`, or (b) the §3.9 deferred RAW fire re-checks every completed load against the re-translated line and nukes it. The PSQ states neither. verify → LRQ, RAW, Block §6.7. |
| PSQ-03 | Med | FC? | Trap grant sets `canWB` "without the four conjuncts" (§3.4). §3.5 then defines "a data-not-arrived head" as a per-thread drain stall. If a trap-granted uop never receives its STD data (its source operand was not ready when the sibling faulted), the thread's drain stops and commit behind the trap stops with it. The spec does not state that STD completion is guaranteed for every trap-granted uop. verify → VSQ §3.2 #1b, Block §6.4a. |
| PSQ-04 | Med | FC? | A translation retry fault reports "that cflow's first element" as the faulting element (§3.9). Any element of the cflow can be the faulting one, and with two or more faulting cflows the instruction's first-faulting element is the minimum over them. The PSQ does not say how the minimum is kept, and it "holds no `rob_idx`" (§3.9). verify → StoreUnit, Block §3.8. |
| PSQ-05 | Med | CL | `sta_done` on a first-call Nack arm. §2 and §3.1 set `sta_done` at the `write_addr` edge, on the allocation-beginning call. §3.4 says "A Nacked uop's `sta_done` waits for its re-issue to land (§3.9)", but the §3.9 fresh-result handler writes only the address fields, `addrValid`, and `stale_count`. For a batched store whose first call is the `nack:1` arm, the line split is not translated, so the value of `psLsElem_latched` at that call is also not stated. |
| PSQ-06 | Med | HW | Seven per-thread prefix folds (six frontiers and `psq_cmt_ptr`) are recomputed every cycle and "examine at most `VSQSize` entries per cycle" with no bound on the number of entries one cycle can pass (§3.8). The per-entry fact `cflow-resident` quantifies over a linked list ("every cflow of the uop has a real PSQ entry, none stale or Nacked", §1.2), and `addr_arrived_cnt` "cannot see that loss". A direct implementation is a `VSQSize`-long priority chain whose cells contain a list walk. |
| PSQ-07 | Med | HW | The drain cursor is stored state with a follow-validation protocol: on each hop it checks that the node is `allocated` and that its `vsq_id` matches, treats a mismatch as end-of-list, and later "restarts from `link_head` to revisit deferred nodes" (§3.5). It also reads a per-uop ordered bit and arbitrates round-robin across threads, which is dead logic at `MaxThreads` = 1. |
| PSQ-08 | Med | PF | The PSQ-full path costs a lot for a rare event. One empty free list starts `replay_search`, a retreat of `psq_resv_ptr`, a window cancel of every younger granted store, a victim chain free with W34 fan-out, and a re-promotion and STA re-execution of every cancelled uop (§3.1). After the retreat no younger store can be granted, so the waiting store `W` blocks all younger stores in any case. The valve is needed because reservations may exceed `PSQSize` by `ORBSize` and because a data-only park "allocates a slot without a reservation" (§3.0). |
| PSQ-09 | Med | CL | `eorn` reads as a second copy of the credit bound. With the §2 invariant, `outstanding ≤ PSQSize + eorn` is the same test as `free_credits ≥ IORN − eorn` (§3.0). The two counters separate at a cancel return (credits come back, `eorn` does not) and at the `sq_empty` reset. The text does not say that `eorn` is an anti-thrash throttle that shrinks the admission window after an overflow. An implementer can remove it as redundant, or can implement it as a derived value. |
| PSQ-10 | Med | CS | `stale_count[tid]` has two incompatible definitions. §1.2: "an owner-filtered count over the shared PSQ array ... read combinationally". §3.9: the fresh result "decrements `stale_count[tid]`". A combinational fold cannot be decremented. |
| PSQ-11 | Low | HW | Six per-uop records live in the PSQ and are keyed by `(tid, vsq_id)`: `nsLsElem_resv`, `sta_nsLsElem`, `psLsElem_latched`, `addr_arrived_cnt`, `replay_freed`, `sta_done` (§2). They are a `VSQSize`-deep array or CAM beside the PSQ. Block §2.2 lists no such array and states that no per-uop LSQ record exists. |
| PSQ-12 | Low | HW | The intra-pass order has ten steps in one `@update_once` pass, and several steps see the writes of earlier steps in the same edge (replay-free credit visible to a reserve in cycle N, cancel mark at step 1 visible at step 6, settle pulses tested before step 4 ticks `alloc_gen`) (§4). The order is a valid cycle-model contract. As an RTL specification it is one long combinational chain with no register-cut statement. |
| PSQ-13 | Low | HW | `replay_search` is a "single-cycle combinational selection" over the VSQ-id window, and several STA lanes "serialize in pass order so later searches see earlier frees" (§3.1). That is up to `storeAddrPorts + VStoreAddrPorts` chained selections in one cycle. |
| PSQ-14 | Low | PF | Forwarding selects one entry, the youngest match. Rule (d) returns `incomplete` when that entry covers only part of the byte set, also when older suppliers cover the remaining bytes (§3.3). A word load that follows two byte stores to one line waits for a post-commit drain. |
| PSQ-15 | Low | PF | `has_stores_to_wb` = "(SQ not empty) OR (Sbuffer not empty)" (§3.5). "SQ not empty" includes uncommitted entries. Block §6.2 uses the retired-not-drained `stores_to_wb` export for the backward-bus aggregate, so the loose form matters only where the Block-level signal is consumed. verify → Block §3.1 `has_stores_to_wb[tid]` consumer. |
| PSQ-16 | Low | SC | §3.6 proof step L3 cites "Block §7". The Block file has §0 to §6 and §9, and no §7. The other Block citations of the PSQ (§3.1, §3.8) resolve. |
| PSQ-17 | Low | CL | The file keeps text that `REQUIREMENTS.md` bans in a twin: a liveness claim and a five-step proof (§3.6), a section title that describes a replacement ("Replay replaces the over-reserve buffer"), an "absence statement" paragraph, "The `st_data_ready_vec` surface is retired" (§3.8), and about ten "No X exists" bullets in §0 and §5. The absence list names designs that the reader never sees. |
| PSQ-18 | Low | CL | Stale ordinals: §1.2 names "the **fifth** frontier" `data_ready` in the same row that counts six; §3.8 counts six frontiers and seven folds. |
| PSQ-19 | Low | ED | Header "Wiring parent: Parent §1.2b rows W1, W3, W4, W10, W11, W13, W16, W17" omits W1f, W4a, W4b, W12, W19, W20, W27, W34, W41 and W42, which the body uses. |
| PSQ-20 | Low | CL | "overlay" (§3.5), "limbo node" and "replay-limbo entries" (§3.5, §3.8) are not in `PROJECT_DICTIONARY.md`, which states that every coined term is registered once. |

### D.5 `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` (267 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| VSQ-01 | High | CS | The set does not agree on what a credit-starved store holds after dispatch. VSQ §3.1 #1: `enq_alloc` "NACK unless ... Parent §3.1 #2's admission conjunction holds per store request", and #2 reserves credits for every request. Parent §3.1 #2 and §3.6 rules 1 and 5: every dispatched store gets a holder and a VSQ entry ("The VSQ entry already exists. No second VSQ allocation occurs"), takes 0 credits, and draws its credits at promotion. The Parent form is the one the ordering needs (VSQ ids must stay in program order). The VSQ text is stale. Resolves BLK-03 in favor of the Parent. |
| VSQ-02 | High | FC? | The PSQ reservation record of a parked store is unwritten until promotion, and `cancel_return` is defined for the cancel-mark case only. (i) PSQ §3.0 writes `nsLsElem_resv` and clears `sta_done` only at `reserve_credits`. A parked store that is squashed before promotion frees its VSQ entry, Parent order 8c fires `cancel_return`, and PSQ §3.7 branch (a) "pays its whole `nsLsElem_resv`", a value that no edge wrote for this key. (ii) `cancel_return` "fires on every VSQ FREE/DEALLOC" (PSQ §1.1), also at the normal free of a fully drained uop. For that uop branch (c) reads "per entry, plus `psLsElem_latched − k`" with `k = 0`, so the literal text returns the cflow count a second time after the accept-pops already returned it (mutator 3). The PSQ needs a statement of the value at a normal free (zero) and a carved record for a never-promoted key (for example a `reserved` bit that branch selection reads). |
| VSQ-03 | Med | CS | The dispatch carve omits two fields. §3.1 #2 writes "all 10 admission fields" and clears "all 10 lifecycle fields". The §2 table also has `sew` and `ordered`, both "written by `enq_alloc` (only)". `sew` sets the trap `vstart` and `ordered` sets the PSQ drain order. An implementer who follows §3.1 #2 leaves both fields at their previous values. The count is 12 written and 10 cleared. |
| VSQ-04 | Med | CS | Call-rate bound. §0: "At most one call per interface per cycle" (PSQ §0 has the same sentence). §1.2 `set_can_wb`: "1 vec call per `retire_walk` firing (up to commit width per cycle)". The two agree only at commit width 1. |
| VSQ-05 | Med | HW | Two VSQ reads have no declared surface. (a) `vsq_id_of(rob_idx, uop_idx)` (§1.3) is a lookup by ROB index, used by RAW, VectorLSQ and StoreUnit: a CAM over `VSQSize` entries for each consumer. (b) The liveness gate of §3.3b makes LRQ, RAW, StoreSetCL, RAR and LoadUnit read the `allocated` and `marked` bits of an arbitrary VSQ entry "before any age comparison". The §1.3 combinational-read table lists neither. Each compare site needs its own read port on the VSQ entry array. |
| VSQ-06 | Low | CL | The trap grant has an unstated premise. §3.2 #3 and PSQ §3.4 grant `canWB` to every below-fault sibling "without the four conjuncts". The design is safe only if every below-fault sibling is `executed` and cflow-resident when the trap is presented. If a granted sibling is not resident, its FREE/DEALLOC has no trigger: trigger (a) needs a drain pop and trigger (b) is for link-less placeholders and zero-participation stores. Its VSQ entry then never frees. The spec must state that the trap is presented only after every sibling uop completed. |
| VSQ-07 | Low | CL | Store trap `vstart` is chunk-granular, `chunk_idx·(VLEN/SEW)` (§3.2 #3). #3 also says "Resume re-executes the entire faulting uop from its first cflow", and #4 says that the faulting chunk's sibling "re-executes from `vstart`" with "uops strictly below `vstart` ... no-access no-ops". The three sentences agree only if `vstart` is read as the start of the faulting chunk. The text should also say that the ISA permits a `vstart` below the first faulting element. |
| VSQ-08 | Low | HW | Landing (c) paces the free of a cancel-marked entry on `clear_resp_pending` (§3.2 #1a). A cancel-marked entry never has `canWB` (I4), `canWB` gates beat issue, so `resp_pending` is always clear and the free always lands in the next pass. The pacing is dead logic. |
| VSQ-09 | Low | HW | Dead or duplicated payload: `entries[i].nsLsElem` is a "dispatch record only" copy of the PSQ `nsLsElem_resv`; `youngest_seqnum` is a "diagnostic pass-through echo" and `retire_pos` an "advisory assertion watermark" on `retire_walk` (§1.1). |
| VSQ-10 | Low | CL | Proof and cost text stays in the twin, against `REQUIREMENTS.md`: "Pinning lemmas", "Lemma R", "Lemma V", "Residual classes (gate-enforced, no proof claim)" (§3.3b), "Cost note" (§3.2). |
| VSQ-11 | Low | PF | `VSQSize = 128` and `NSQSize = 128` against `PSQCredits = 80` at parity (§0, Parent §3.6 rule 4). At most 40 scalar stores can hold credits. The other 88 VSQ entries and their NSQ holders can hold only placeholders, parked stores and zero-participation stores. |
| VSQ-12 | Low | CL | §3.5 "Uop retire walk" restates §3.2 in one paragraph and adds one fact (`set_executed` is the single writer). The §0 bullets "Post-commit per-uop drain", "Retire precondition", "Retire and FREE/DEALLOC are distinct" repeat §3.2 a third time. |
| VSQ-13 | Low | CS | §2 `link_head` row: "(low line first for cross-line scalar)". This agrees with PSQ §0, Parent §5 and the VSQ row, and disagrees with PSQ §3.1 and Block §0. See PSQ-01. |

*PSQ-01 addendum (after StoreUnit):* StoreUnit §3.6 #2 says "The high line arrives first and the low line prepends as `link_head`. The pair drains low line first." Four files (Parent §5, VSQ §2, PSQ §0, StoreUnit §3.6) agree on a low-line head. PSQ §3.1 and PSQ §3.5 ("high line, then low line") are the outliers, and Block §0 is on their side.

### D.6 `LSQv2_StoreUnit_SubBlock_Spec.md` (289 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| STU-01 | Med | CS | After an empty replay search, the waiting store is handled two ways. PSQ §3.1: "`W` replays itself" (the `replay_freed` mark is set on `W`, the STA pass "tests it and dies"). Parent §3.6 "Retreat removal": "The NSQ holder survives and re-promotes fresh". StoreUnit §3.5 #4 (vector): "the parking uop replays into the NSQ". StoreUnit §3.2 #1a (scalar STA): "this store self-replays and waits STA-side until drain frees room for its run". The scalar sentence keeps the pass alive in the pipeline. The others send the uop back to the NSQ. |
| STU-02 | Med | PF | The empty-search result makes the store spin through re-execution. `W` returns to the NSQ, re-promotes, re-translates, and allocates again. If the PSQ is still full, the search is empty again and the loop repeats until a drain pop frees a slot (PSQ §3.1, StoreUnit §3.2 #1a). Each turn costs a DTLB transaction slot, a translate, and an STA pass. A one-entry allocation-wait state in the StoreUnit, or a PSQ-side wait bit, gives the same liveness with no re-execution. |
| STU-03 | Med | CL | §3.2 #4 (fault arm) contradicts itself for a "mid-cflow fault". The slot "carries `has_exception:0` and `nack:0` and counts as a Hit landing for #1c", and the same paragraph says "No beat of the uop drains", "No faulting entry is a forwarding supplier or a check key", and "Fire no RAW or LFST call". An entry with `has_exception = 0` is a supplier by PSQ §3.3 and passes retire conjuncts 2 and 3. The text also does not say that translation and fault granularity is the cflow (one `translate_req` per cflow). |
| STU-04 | Med | FC? | Tie between cflows of one uop. An ordered uop can place two or more cflows in one line (§3.1a: "A line entered again after the enumeration moved on starts a new cflow"), and their bytes can overlap. PSQ §3.3 selects "the youngest matching entry" by VSQ-id age. Every cflow of one uop has the same age. The drain resolves the overlap by link order (PSQ §3.5). The forward CAM and the RAW violation query have no stated tie-break, so a load that forwards before the drain can receive the bytes of either run. |
| STU-05 | Med | PF | A vector store uop holds one of the three shared STA instances for `psLsElem` cycles, up to 16 (§3.7), and vector STA has fixed priority over scalar STA on that instance (§1.0). The issue payload also carries `idx_operand[≤VLEN]` and `vma_mask[VLEN]` for every uop (§1.1, BLK-16). The cflow plan can be computed in one cycle and streamed from a small per-uop plan buffer, which frees the instance after s0a. |
| STU-06 | Med | CL | Lifetime of the TLB transaction slot on a translate Nack. StoreUnit §3.2 #3: "Keep the `tlb_txn` slot held until its walk response lands", and PSQ §3.9 "issues its own retry on a separate slot". PSQ §2: "A Nack does not free the slot ... The freeing landing is the walk's own `translate_result`. That result matches the slot's `location` and drops." One Nacked cflow then holds two of the 16 shared slots, and the text does not say how the walk result reaches the first slot. While the table is full, "Stage s0 then holds and retries" (§3.1 #3), so every store STA lane stops. |
| STU-07 | Low | HW | The NC SC writes its destination register after commit. `set_executed` fires without the verdict, the beat issues post-commit, and `sb_setReg(dest)` follows `nc_sc_verdict` (§3.4 #2). The design needs the held-dest list, `dest_release_pending`, and the W47 and W48 edges (VSQ §2, Parent §3.4). The SC is already at the ROB head when the beat issues. A hold of the SC's commit until the verdict removes the three mechanisms. |
| STU-08 | Low | CL | The PSQ deferred fire is called "site 3" (§1.2, §3.2, §4). PSQ §0 and the dictionary define exactly two fire sites. The `write_data` row cites "Parent §1.2b W2/W4", but W4 is the `write_addr` and RAW row, and PSQ §1.1 fixes no W-number for `write_data`. |
| STU-09 | Low | CL | The `ordered` bit decides the enumeration order, the link order, and the drain order (§3.1a, PSQ §3.5). No file states which uops set the bit and why the order matters (the later link node must win an overlapping byte). The term is not in the dictionary. `cflow-arrived` and `convoy` are also unregistered. |
| STU-10 | Low | HW | The StoreUnit reads other blocks' internals every cycle: the PSQ `tlb_txn[hint].invalidated` flag, a PSQ `data` buffer by `entry_id` (AMO `rs2`), and the `link_head` / `link_next` / element-set chain for every STD accept and every SC poll cycle (§1.3). These reads are not in the Parent read mesh for this file (W2, W4, W16). |
| STU-11 | Low | ED | Header "Wiring parent: Parent §1.2b rows W2, W4, W16". The body also uses W4a, W4b, W14, W19, W19b, W27, W42 and W45. |
| STU-12 | Low | CL | §5 names designs that the reader never sees: "No UnalignQueue", "No `youngCrossHead` kill", "No AtomicsUnit block", "No `mmioStout` commit-time store writeback", "No `staNukeQueryReq` broadcast". |

### D.7 `LSQv2_StoreSetCL_SubBlock_Spec.md` (193 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| SSC-01 | Med | CS | Call-rate statement is wrong for three ports. §0: "Every interface takes at most one call per cycle ... except `mark_store_addr_ready`". `free_store` fires once per VSQ FREE/DEALLOC, and that step frees up to `MaxThreads + uopNum_max` entries and all landed marked frees in one cycle (VSQ §3.2 #1a). `replay_free` fires "once per replay-freed uop in the free pass", and one pass frees the victim and every window-cancelled uop (PSQ §4 step 5). `violation` fires once per RAW presentation. The handlers are written for one call per pass (for example "Two same-SSID ... repairs apply in call order"). |
| SSC-02 | Med | HW | `state_storeList` is a fourth `VSQSize`-deep per-uop record for each in-flight store, beside the VSQ entry, the NSQ holder and the PSQ per-key record. It is a CAM that holds the PC. Two of its six fields are dead: `rob_idx` ("No rule in this file reads the field") and `addr_ready` ("definitional-only, no operational reader"). Its only live use is the `store_vsq_id` to `store_pc` lookup at a violation (§3.2 #0). A `pc` field on the VSQ entry gives the same lookup with no CAM, no slice, and no squash walk. |
| SSC-03 | Med | HW | A squash runs "one pass over the squashing thread's slice (`VSQSize / NumEnabledThreads` entries)" and then up to `2·LFSTEntries` slot clears and pointer repairs in the same cycle (§3.4 #2). At parity that is 128 CAM comparisons and 128 slot tests in one cycle, with no resume state. |
| SSC-04 | Med | PF | Vector stores have no LFST entry by default (`VEC_LFST_ENABLE` reset 0, §1.0, §5). A vector load that follows a vector store is predicted independent, issues at once, and is nuked by RAW on every real dependence. The set targets a lower squash count, and this is the largest remaining squash source for vector code. The mechanism for per-uop vector LFST entries is already specified. The reset value can be 1. |
| SSC-05 | Low | HW | `state_ssid_recency` keeps a full total order: on every `alloc_store` hit and every training, "higher-ranked SSIDs shift down by 1" (§2). That is an `LFSTEntries`-wide rank update per event. A circular pointer or age bits give the same LRU choice. |
| SSC-06 | Low | CL | The `squash` argument is still named `squashed_num`, and the text has to explain that "whose payload is the boundary VSQ id" (§0, §1.1). |
| SSC-07 | Low | CL | The file keeps rationale and history that `REQUIREMENTS.md` bans: the "Stage mapping" paragraph (§5), "No `reader_guard` port ... The guard does not exist", and a twelve-rule "same-cycle composition" paragraph (§4). |
| SSC-08 | Low | ED | Header lists "W1, W4, W7, W9, W13, W14, W20". The body uses W34 (`replay_free`), which the header omits, and does not use W9. |
| SSC-09 | Low | CL | §3.3 step 4 ends with "A `has_exception = True` call never fires it, while a faulting cflow's hit landing counts as completing." The sentence depends on the mid-cflow fault arm of StoreUnit §3.2 #4, which is itself unclear (STU-03). |

### D.8 `LSQv2_VirtualLoadQueue_SubBlock_Spec.md` (223 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| VLQ-01 | Med | PF | Each AMO stops the load completion frontier. An AMO load half keeps `amo_hold` until the paired store *drains* (W38, §3.3), and the dequeue scan cannot pass a held entry. `state_deq_ptr` is also `ld_wb_ptr`, which RAR uses to release registrations and the LRQ uses to unblock `C_RAR` (§1.2). From AMO execution to the store's post-commit drain and response, no younger completed load releases its RAR registration and no `C_RAR` waiter unblocks. The file accepts the stall and names "RAR NACK and `C_RAR` replay" as the backstop (§3.3). In an atomic loop this is a stall of tens of cycles for every younger load. The only purpose of the hold is to keep the `lq_idx` alive across a store replay-free (§3.4). A small AMO-hold register, or a reference count on the `lq_idx`, gives that without a stop of the in-order pointer. |
| VLQ-02 | Med | HW | Most of the VLQ state has no reader. Of the entry fields, `isvec` is "for statistics and debug", `dst_initialised` is "record-only here: no VLQ rule gates on this bit" (a copy of a MergeBuffer bit), `retired` is "record-only: no mechanism gates on this bit", and `debug_paddr` is a debug aid (§2). The port `pop_by_retire_pos` is a "compatibility sink" that keeps a watermark, a per-entry bit and a hard-raise assertion but frees nothing (§3.5). The functional entry is `allocated`, `committed`, `amo_hold` and the `rob_idx` match. |
| VLQ-03 | Med | CL | `committed` means "executed, with the result valid" in this file (§0), and the port is `mark_committed`. The dictionary defines commit as "to make one instruction's effects architectural at the ROB head". The LRQ entry field `committed` has the dictionary meaning (LRQ §2). One name, two opposite meanings on the load side. |
| VLQ-04 | Low | HW | `VLQSize = 120` is not a power of two. The slot is "the position `mod (VLQSize / NumEnabledThreads)`" (§1, §2, §3.3), so every entry access needs a modulo. `VSQSize = 128` and `PSQSize = 64` do not have the problem. |
| VLQ-05 | Low | HW | The dequeue scan frees "the maximal contiguous prefix" of the window and "examines at most the valid window", 120 entries at parity (§3.3, §5). The echo-hold condition for each window entry is the LRQ `lq_free_edge(lq_idx)`, which the LRQ computes with a scan over its own entries (LRQ §3.5). The VLQ scan therefore needs a 120-entry priority chain whose cells read an LRQ-wide condition. |
| VLQ-06 | Low | ED | §3.5 item 2 asserts "`retire_pos < deq_ptr_after_this_pass`" for each position; the position is the missing subject. §3.3 compares the scan with "the PSQ drain cursor [that] frees at most `DcacheWritePorts` entries", but the scan has no width cap. §5 "dequeue walk bound" is a cost argument. |
| VLQ-07 | Low | CL | Compatibility text stays in the twin: the frozen `commit_loads` port, the note on the "frozen `ic_squash` port's third argument" (§1.1), and "`youngest_seqnum` is a diagnostic mirror". |

### D.9 `LSQv2_LoadQueueReplay_SubBlock_Spec.md` (279 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| LRQ-01 | Med | FC? | NC LR has no drain term. The commit gate for an NC LR is "`¬committed` alone, with no drain term" (§3.3). The IO/device class in the same list waits for `drain` past `sq_snap`. An older committed NC store to the same address can still be in the PSQ when the LR reads memory. The LoadUnit clears `excl_in_flight` on an "orphan release" that does test `drain` (LoadUnit §3.3 #1), so the two files do not agree on whether `drain` matters here. Resolves PAR-08 and LDU-10 as still open. |
| LRQ-02 | Med | PF | Each wake costs a full pipeline round trip. A woken entry is "first selectable in the next pass" (§4), selection sends it to LoadUnit s0, and it runs s0 to s3 again, 4 cycles at minimum, although its line PA is already stored (§0 "Stored-address replay"). The wake sources are `data_ready`, `drain`, `st_addr_ready` and `ld_wb_ptr`. A stored-address replay with a resolved PA can enter at s2 and skip s0 and s1. A wake that is polled at step (3) can be selected at step (4) of the same pass. Both steps save 2 cycles on every `C_FF` and `C_MA` replay. |
| LRQ-03 | Med | HW | The LRQ entry carries about 22 fields for each of 120 entries, and `uop` alone holds ten, with `pc` and `dest_phys_reg` (§2). Three scans run every cycle: the blocking poll over all blocking entries against four frontiers (§3.2), the two-stage banked selection with a per-thread partition and round-robin state (§3.3), and the free-edge scan (next row). |
| LRQ-04 | Med | HW | `lq_free_edge(lq_idx)` "uses a same-pass scan (no counter): it fires when ... no remaining allocated entry matches `(tid, lq_idx)`" (§3.5). Each free of a pass then needs a search of the LRQ by `(tid, lq_idx)`. At a squash the LRQ also "delivers `lq_free_edge(lq_idx)` vacuously for every `lq_idx` in the flushed range that has no allocated LRQ entry", which is a search per position of a range that can be as long as the VLQ partition. A per-VLQ-entry count of live cflows removes both scans. |
| LRQ-05 | Low | PF | The squash-breaker turns a full LRQ into a pipeline flush (§3.9). It is the liveness valve for a head instruction that needs an LRQ entry while every entry is blocked. The file gives no bound on how often it fires and no counter for it. Blocked loads hold their entries for the whole wait, so a burst of loads behind one slow store can fill the queue. |
| LRQ-06 | Low | CL | "A forward-hit completion frees the entry with this bit set [echo_pending]. ... The slot rebirth waits two cycles after the free" (§2 `echo_pending`). The late response is dropped by `cflow_hint`, so the response can arrive later than two cycles. The rule does not say what the two cycles protect. |
| LRQ-07 | Low | ED | Header "Wiring parent: Parent §1.2b rows W6a, W6b, W13, W14". The body also uses W8, W16, W34, W35, W39, W40, W43 and W44. |
| LRQ-08 | Low | CL | §5 names replaced designs: "No 2048-cycle `specialMode`. Replaced by ...", "No wakeup-cancel scoreboard", six cause names that do not exist. |

*PSQ-02 verification (Block §6.7, LRQ, RAW):* not closed. Block §6.7 says "Both ordering frontiers hold at stale entries: a stale store cflow is not address-visible." The folds are monotone (PSQ §3.6 L5, §3.8) and in general have already passed the store when the TLBI mark lands, so they cannot hold it again. LRQ has no load-issue gate on `has_stale`. RAW §3.1 registers only while `is_before(visibility_frontier, sq_snap)` and releases on the negation, so a load that issues after the mark does not register. The hole is confirmed and is carried to Part B as finding F-1.

### D.10 `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (190 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| RAW-01 | Med | PF | RAW registers per cflow, and a registration stays until `visibility` passes `sq_snap`. A vector load with 16 cflows takes 16 of the 56 entries (§0) and keeps them until every older store is visible. A few vector loads behind an unresolved store fill the table. Each further load cflow then takes a Nack, a `C_RAW` replay and a full pipeline round trip (§3.1 #4). A per-uop registration (one entry, one line range or one bit per line) reduces the count by up to `MaxFlowNum`. |
| RAW-02 | Med | HW | Correctness depends on a matched timing pair. §4: "`num_w_delay = 2` and the 3-stage pipeline are a pair ... If either delay alone is shortened, the last-blocking-store case misses." The release rule reads the committed `visibility` frontier, and the store that advances it is still in the detection pipeline (§3.2 #1 "the correctness keystone of the release-versus-detection race"). In RTL this ties the RAW CAM write latency, the PSQ frontier fold and the VSQ publication to one timing relation. A release rule that is safe by construction removes the coupling: keep the entry until the frontier has passed for longer than the detection latency, or until no presentation with `vsq_id < sq_snap` is in the pipe. |
| RAW-03 | Low | CS | VSQ §3.3b lists "RAW §3.3" as a site of the liveness gate. RAW §3.2 #4 and §3.3 P0 say the opposite: "No liveness-gate bit-read runs at P0", because `sq_snap` is a frontier bound. |
| RAW-04 | Low | HW | Inert state and payload: `datavalid` is "always True while the entry is allocated" and "the P0 match gate does not read it" (§2); the store slot's `rob_idx` "is unread on this port" (§1.1); the `st_addr_ready_frontier` read is "reserved (inert)" (§1.4); `lq_idx` is "(debug)" (§2); the key's bits `[1:0]` are stored and never compared by kind 1 (§0). |
| RAW-05 | Low | CL | The PSQ deferred fire is "Site 3" (§0, §1.1, §3.3), and the dictionary defines two sites. The file keeps long rationale passages that `REQUIREMENTS.md` bans: the "matched-delay pair" paragraph, "Why no compare may be the wake", "That re-arming is the proof that the mark suffices", "No `RollbackGroupSize` constant exists in this set". |
| RAW-06 | Low | ED | Header "Wiring parent: Parent §1.2b rows W3/W4/W7/W9/W13/W14". W14 is the `mdp_wakeup` row and is not used in the body. |

### D.11 `LSQv2_LoadQueueRAR_SubBlock_Spec.md` (187 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| RAR-01 | Med | PF | A registration lives until `ld_wb_ptr` passes its VLQ position (§3.3 #1), that is until every older load has completed. Registration is per cflow (§0). A vector load with 16 cflows takes 16 of the 96 entries while any older load is unfinished. One older cache miss then pins the whole set. When the table is full, each new load cflow takes a Nack and a `C_RAR` replay. The AMO hold of VLQ-01 stops `ld_wb_ptr` for the AMO's whole drain and pins every registration for that time. |
| RAR-02 | Med | PF | The CAM key is a 16-bit hash of the line address (§0, LQSupport §3.1). A key collision with a `released` entry gives "a spurious, benign flushAfter" (§5), and a flushAfter is a pipeline squash of every instruction younger than the querying load. The cost of one collision is one flush. RAW uses a 24-bit key. The RAR table is small, so a full line tag beside the hash costs little and removes the flush. |
| RAR-03 | Low | HW | Arm #4 of the release law makes every entry read the `allocated` bit of a VLQ entry, "one bit-read for each compare", every cycle (§3.3 #4). That is an indexed read of a 120-entry array by each of 96 entries. The VLQ §1.2 read table does not list this surface. Same class as VSQ-05. |
| RAR-04 | Low | CS | VSQ §3.3b, RAR §3.3 and LRQ §3.2 list "RAW §3.3" as a site of the liveness gate. RAW states that it has no such read (RAW-03). RAR §3.3 also lists "LoadUnit §3.3", and LRQ lists "LoadUnit §3.3" twice under two roles. |
| RAR-05 | Low | CL | The file keeps rationale and proof text: the "release mechanism, composed" table (§3.2), the "visibility matrix" and its two "load-bearing delays" (§4), "A writer must not re-introduce a `rar_reg` name", "No age-windowed `revokeLastCycle` ... register exists" (§5). §3.3 #1 spends four sentences on the scope of the word "only". |
| RAR-06 | Low | HW | `data_valid` is "reserved and inert (always `False`)" on the request and in the fold (§1.1, §3.1 #3). `uop_idx` is "consumed by no squash test in this file" and is stored as a pass-through (§2). |
| RAR-07 | Low | ED | Header "Wiring parent: Parent §1.2b rows W3, W8, W9, W13". The body also uses W17 for `rar_full` and `free_count`. |

### D.12 `LSQv2_LQSupport_SubBlock_Spec.md` (168 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| LQS-01 | Low | PF | Freed slots return late. A slot "accepted at cycle N is allocatable at N+2 at the earliest" (FL-2), and the pending-free set drains "at most `free_width` entries in each cycle", with `free_width = 4` (§1.1, §3.5). After a squash of 40 in-flight loads the LRQ gets its slots back over 10 cycles, and loads refetched after the squash can be refused at generation in that time. The PSQ free list uses the same primitive. |
| LQS-02 | Low | HW | Free-list access "indexes by the extended counter modulo `size`" (§3.5). `size` is 120 for the LRQ instance, so each access has a modulo. The counters "never wrap" in the model and need `IdxW(size) + 2` bits in hardware (§1.1). |
| LQS-03 | Low | SC | §3.2 derives the RAW key from an implied 50-bit physical address and states that "No Block parameter row names the PA width". |
| LQS-04 | Low | CL | The file describes the history of the model code: "The ORB name survives only as the over-reserve depth parameter", "No ORB policy home remains", "Banking (`numWBank = 8`) is a hardware floorplanning concern", "`LqVAddrModule` is not built", "The `LqRawDataModule` ... is collapsed" (§5). None of it is a requirement. |
| LQS-05 | Low | CL | §3.3 calls every false positive of the three match kinds benign. For kind 2 and kind 3 the false positive is a RAR flushAfter, which is a pipeline squash (RAR-02). |

*BLK-10 verification (MergeBuffer):* closed. `old_vd[VLEN]` and the mask are delivered by `vec_exec_context` on the `execute_vec_load` edge and are latched in the slot behind `has_exec_context` (§1.1, §2). An arrival before the context is a hard raise (§3.1 #2). The cost is `2·VLEN` bits for each of the 16 slots.

### D.13 `LSQv2_MergeBuffer_SubBlock_Spec.md` (202 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| MB-01 | Med | PF | `MergeBufferSize = 16` limits vector loads to 16 in-flight *uops*. A slot is held from dispatch to the last write grant (§0, §3.2 #3). One vector instruction has up to `uopNum_max = 8` uops, so two whole-register or segment instructions fill the buffer, and `mb_free_count` then stops dispatch (§1.2). Each slot holds about 340 sized bits (§2), so 32 slots cost about 5.4 kbit more. |
| MB-02 | Med | SC | `instr_fault_state` is a per-instruction table "of depth `VLQSize`" with a `(tid, rob_idx)` key (§2). Block §2.2 lists no capacity for it, and it states that §2 is the single source of every constant. The same table sizes `state_completion_q` at `VLQSize` (120) records, although at most `MergeBufferSize` slots can produce a record in one cycle and records leave at `VLoadPorts` per cycle. |
| MB-03 | Med | CL | The slot has six flags (`valid`, `has_exec_context`, `dst_initialised`, `has_fault`, `complete_pending`, `done`) and no state encoding. The first-fault rules then read as flag combinations with four gates (finality gate, `vl_new` carrier gate, segment hold, fault guard) in §3.4 #1 to #8 and #6a. This is the densest mechanism in the set and the one with no state table or flow. |
| MB-04 | Med | PF | `VLoadPorts = 1` lets one vector uop complete in each cycle (§3.2 #6). An 8-uop instruction takes 8 cycles to wake its consumers, one register at a cycle, after its last beat has arrived. |
| MB-05 | Low | CL | The first-fault partial success with `vta = 0` makes MergeBuffer emit a squash of all younger instructions (§3.3 "Truncation squash source") while the load is still speculative. If an older instruction later redirects, the squash was not needed. The squash count of the set includes these events. The file does not name a counter for them. |
| MB-06 | Low | ED | The storage table gives the completion record as "20 / 18" bits, and the text above it says "21 / 19 bits" (§2). The fault-record row excludes its `(tid, rob_idx)` key, so the totals at the bottom of the table are lower than the real values. |
| MB-07 | Low | HW | Slot fields with no reader: `seqnum` is "functionally inert" (§2), and `nsLsElem` is a latched copy of a store-reservation quantity on a load uop (§2). `dst_initialised` is stored in the slot and copied to the VLQ, where nothing reads it (VLQ-02). |
| MB-08 | Low | CL | About twenty "no X" statements name designs that the reader never sees: "no `reg_offset`", "no `has_mask` flag", "No per-beat mask rides the beat", "No completion-time assembly exists" (three times), "No `VlMergeBufferSize` / `VsMergeBufferSize` split", "No register-side MGU micro-architecture". |
| MB-09 | Low | CL | Header "Wiring parent: Parent §1.2b rows W2a, W5, W13, W22, W46". `alloc_slot` arrives from VectorLSQ with no W-number, and the truncation squash goes out on W13, a Parent-owned fan-out row. |

*STU-09 addendum:* VectorLSQ §4.1 #6 says that the `ordered` bit is "set by decode from the mop" and that it governs the store side only. The reason for the order and the dictionary entry are still missing.

### D.14 `LSQv2_TestbenchInjection_Spec.md` (204 lines)

*This file specifies the test harness, not LSQ behavior. It has no hardware content. The findings are consistency findings only.*

| ID | Sev | Cat | Finding |
|---|---|---|---|
| TBI-01 | Low | CS | §0: "The DUT's three RAW fire sites are observable". PSQ §0, RAW §0 and the dictionary define two sites. |
| TBI-02 | Low | CS | §0 states the zero-participation settled test as "the settled `psLsElem > 0` test (PSQ §3.8)". PSQ §3.8 states it as "`executed ∧ ¬sta_done ∧ link list empty`". |
| TBI-03 | Low | CS | §4 #4 repeats the claim of VSQ-02: a not-yet-STA'd store "returns through the cancel return. That return's reservation is latched at the admission edge and keyed by `vsq_id`". For a parked store nothing is latched before promotion. |
| TBI-04 | Low | CL | §0 has 31 bullets, and most of them restate DUT mechanisms (zero-participation completion, cross-line link order, RAW fire sites, the retire gate). The file opens with "This spec specifies the harness, not LSQ behavior". |
| TBI-05 | Low | SC | The harness is written for the Python model: "monkey-patch surface", "No `id()`-keyed state", "No testbench behavior may depend on GC timing". The file is the clearest sign that the set is a cycle-model specification and not an RTL specification. |

### D.15 `DTLBProbeCL_SubBlock_Spec.md` (183 lines, outside the `LSQv2_*` name pattern)

*Read by keyword search only, for the Block §3 interface contract.*

| ID | Sev | Cat | Finding |
|---|---|---|---|
| DTL-01 | Low | SC | Block §0 cites DTLBProbeCL as the sixteenth sub-block and Block §3.1 makes its seven-field `translate_result` the set's translation contract. The file is not named `LSQv2_*`. A reader who takes the set by that name pattern does not get the contract. |
| DTL-02 | Low | HW | `translate_result` carries `l1_data` from the VIPT probe (§3.3 step 1). LoadUnit consumes only `l1_hit` (LoadUnit §5), so the line data travels from the L1 probe through the response buffer and is dropped (BLK-06, LDU-08). |

### D.16 `LSQv2_VectorLSQ_SubBlock_Spec.md` (208 lines)

| ID | Sev | Cat | Finding |
|---|---|---|---|
| VLSQ-01 | Med | SC | The set needs an IQ interface that no file of the set states. The IQ entry of each vector uop must carry `{entry_id, mb_index, dest_vec_reg}`, written by Parent W1 at dispatch and presented again on `execute_vec_load` (§1.1, §3.1 #3 "a required interface of the IQ"). IQ has no twin in this set. The LSQ set is not self-contained without that interface. |
| VLSQ-02 | Med | HW | The file says "The per-uop record is the uop's own IQ entry: this block produces no record of its own" (header) and also holds an "iq-idx latch ... FF entry per accepted uop {cluster_id, iq_local_id, rob_idx, tid}, keyed by the uop's own id", with "live entries ≤ `VLQSize + VSQSize`" (§2). `set_store_delivery_done(tid, uop_id)` resolves through it, so it is a 248-entry CAM keyed by `(tid, vsq_id, uop_idx)`. Only store uops need it: a load uop's latch is set at accept and dropped at the next edge. The VSQ entry can hold the two iq-index fields for store uops. |
| VLSQ-03 | Med | CL | INDEXED mode with a wide index. "A wider index takes successive beats in element order ... The pass issues no element cflow before the element beat lands" (§3.4). But `execute_vec_load` carries `idx_operand[≤VLEN]` in one call and ends the uop's IQ entry residence at that accept (§1.1, §3.2 #4). The file does not say where the later index beats come from, or which structure holds them. One example is `idx_eew = 64` with `EEW = 8` at VLEN = 128, which needs 8 register beats for one uop. |
| VLSQ-04 | Low | PF | Every cflow has its own `translate_req` (§3.2 #2 "one translation and one dcache beat for each cflow"). A strided or indexed uop with 16 elements in 16 lines of one page makes 16 DTLB requests on a port bank of `DTLBPorts = 7`, and the vector STA lane issues them at one per cycle. A per-uop page-number reuse (translate once per page touched by the uop) cuts this to one or two. |
| VLSQ-05 | Low | PF | Vector uop accept is limited to `VLoadPorts = 1` per cycle, shared by loads and stores (§1.1, §4). An 8-uop whole-register instruction takes 8 dispatch cycles and 8 issue cycles before the first cflow returns. |
| VLSQ-06 | Low | CL | One idea is restated many times: "The per-uop record is the uop's own IQ entry" and its equivalents appear more than eight times, and "the store's post-issue state is empty" four times (header, §0, §1.1, §2, §3.2, §3.3, §3.6). |
| VLSQ-07 | Low | CL | §5 keeps model history: "No `HybridUnit`. The scalar and vector pipelines stay separate. `isLastElem` is not modeled." |
| VLSQ-08 | Low | ED | Header "Wiring parent: Parent §1.2b rows W1/W2/W2a/W13". The body also uses W19b and W33. |
