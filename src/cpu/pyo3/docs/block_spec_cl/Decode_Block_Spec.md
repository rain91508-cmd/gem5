# Decode Block — Block Specification

> **Parent spec:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [BAC_Block_Spec.md](BAC_Block_Spec.md), [FTQ_Block_Spec.md](FTQ_Block_Spec.md), [Fetch_Block_Spec.md](Fetch_Block_Spec.md), [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md), [Rename_Block_Spec.md](Rename_Block_Spec.md)
> **v2 delta (authoritative for v2 changes):** [FTQ_Fetch_Decode_CL_v2_Delta_Spec.md](FTQ_Fetch_Decode_CL_v2_Delta_Spec.md) §2.3/§3
> **gem5 reference:** `src/cpu/o3/decode.hh`, `src/cpu/o3/decode.cc`
>
> **Revision 2 (2026-10-30):** consolidated rewrite after the independent
> spec/CL review (`docs/reviews/review_2026-10-28-decode-spec-cl-independent-consolidated.md`).
> Every behavioral statement below is aligned to a ruling source: ADR-0012,
> ADR-0015 (+ 2026-08-26 addendum), ADR-0048 / resolve-training plan-set
> (2026-09-26, R1–R12), ADR-0052 D16/D17 (#101/#112/#114), the prediction-record
> law (plan-set 2026-09-24, 2026-09-25 grill, ruling 3), plan-set 2026-08-10
> (D1/D9, o3_control ADR-0007), plan-set 2026-08-12 (EXTENSION 2),
> plan-set 2026-08-13 (HYPERVISOR / DECISION 2), plan-set 2026-08-23
> (sfence.vma), and gem5 `decode.cc` parity. §9 lists the ruling index and the
> items that remain **open** (not ruled). The two pseudo-code defects of the
> previous revision (DR-buffer flush on decode mispredict; dropping the
> mispredicted branch) are corrected — the tested CL and gem5 were right.

---

## 1. Interfaces and Signals

### 1.1 Fetch → Decode: Per-Thread Availability + Data Interface

Internal Frontend interface. Fetch exposes per-thread instruction availability;
Decode pulls instructions from a selected thread. Instructions arrive already
pre-decoded (size, branch metadata, prediction pair, `bb_idx`).

**Availability signals (combinational, from Fetch's fetchQueue):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fd_tid_not_empty[MaxThreads]` | MaxThreads | Fetch → Decode | Per-thread: fetchQueue has ≥1 instruction available |
| `fd_tid_count[MaxThreads]` | log2(fetchQueueSize+1) × MaxThreads | Fetch → Decode | Per-thread fetchQueue occupancy (optional — selection balance only) |
| `fd_tid_not_full[MaxThreads]` | MaxThreads | Fetch → Decode | Per-thread fetchQueue has room (optional — no Decode consumer) |

**Data interface (registered, 1-cycle, pull model):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `fd_tid_sel` | log2(MaxThreads) | Decode → Fetch | Thread selected by Decode for this cycle's pull |
| `fd_tid_sel_valid` | 1 | Decode → Fetch | Decode is pulling instructions this cycle |
| `fd_valid[MaxWidth]` | MaxWidth | Fetch → Decode | Per-instruction valid signals (all from selected thread) |
| `fd_insts[MaxWidth]` | MaxWidth × DynInstWidth | Fetch → Decode | Dynamic instruction data |
| `fd_size` | log2(MaxWidth+1) | Fetch → Decode | Number of valid instructions |

> **Pull model:** Decode selects which thread to accept (`fd_tid_sel`). Fetch
> drains that thread's fetchQueue and presents the data on `fd_valid`/`fd_insts`.
> All instructions in one beat belong to the same thread — no sorting needed.
>
> **Transport (CL mapping):** the CL implements the pull as a request/response
> pair (`decode_drain_sel` request carrying `fd_tid_sel`; `fetch_from` response
> carrying the beat plus an availability snapshot). The normative availability
> fact is the combinational `fd_tid_not_empty[]`; a message-carried snapshot is
> an implementation transport, not a second semantics.
>
> **Drain selection is independent of decode selection (§3.1):** the thread
> being drained from Fetch this cycle need not be the thread being decoded this
> cycle. The CL may drain thread B while decoding thread A; the preload buffer
> (§2.1) decouples the two. `fd_tid_sel` addresses the **drain**.

### 1.2 Decode → Rename: `decode_to_rename` (Registered, 1-Cycle, Flat Bundle)

Frontend→Control boundary. **The normative contract is the flat registered
single-tid push bundle of Rename §1.1** — this section previously described a
StorageManager buffer with per-thread pop ports; that text is superseded
(the direction of the old [REVIEW 2026-07-05] note is now the ruling: Rename
§1.1 + `o3_core_cl.py` wiring `frontend.decode_to_rename //= control.decode_from`
are authoritative).

**Bundle (1-cycle registered pipeline register):**

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dr_valid[decodeWidth]` | decodeWidth | Decode → Rename | Per-instruction valid (false = dropped record, §3.8) |
| `dr_insts[decodeWidth]` | decodeWidth × DynInstWidth | Decode → Rename | Decoded instruction data (§1.3) |
| `dr_size` | log2(decodeWidth+1) | Decode → Rename | Number of slots presented (derivable from `dr_valid`) |

> **Single-tid-per-beat invariant (Rename §1.1):** all instructions in one beat
> share the selected thread's tid (Decode sends exactly one thread's work per
> cycle). `dr_inst_tid` is kept per-instruction for DynInst self-description.
>
> **Backpressure:** `bc_rename_block[tid]` / `bc_rename_unblock[tid]` (§1.6)
> only. Decode does not push to a blocked thread; Decode's own elastic storage
> (§2.1/§2.2) absorbs the Fetch delivery.
>
> **Internal decode-to-rename queue:** the CL keeps an internal per-thread
> queue between the decode batch and the registered bundle (§2.2). It is
> implementation scaffolding for elasticity; in RTL Rename's `insts[tid]`
> queue (Rename §1.6) can serve that role directly. `dr_pop`-style per-thread
> pop ports and `dr_tid_*` status signals are **removed from the contract**.

### 1.3 DynInst Fields at the Decode→Rename Boundary

Per-instruction field bundle. Provenance classes:
**(F)** = carried from Fetch (stamped by FTQ/Fetch pre-decode),
**(D)** = populated by Decode from the instruction encoding (§3.7),
**(R)** = reserved, constant in this design (kept for contract stability).

| Field | Width | Provenance | Description |
|--------|-------|------------|-------------|
| `dr_inst_seqnum` | SeqNumWidth (≥48) | (F) | Global instruction sequence number |
| `dr_inst_tid` | ThreadIdWidth | (F) | Thread ID |
| `dr_inst_pc` | AddrWidth | (F) | Instruction PC address |
| `dr_inst_pred_pc` | AddrWidth | (F) | Predicted next PC — **one half of the prediction record pair** |
| `dr_inst_pred_taken` | 1 | (F) | Branch predicted taken — the other half (pair law, §3.3) |
| `dr_inst_bb_idx` | BasicBlockIdxWidth | (F) | BB row index (v2 attach, delta §2.1); `None` = absent (never coerce to 0) |
| `dr_inst_fault` | FaultWidth (8–16) | (F) | Fault encountered during fetch/translation (0 = none) |
| `dr_inst_fault_addr` | AddrWidth | (F) | Faulting VA (mtval, plan-set 2026-08-13 DECISION 1) |
| `dr_inst_size` | InstSizeWidth (8) | (F) | Instruction byte size (2 or 4) |
| `dr_inst_fetch_tick` | TickWidth | (F) | Cycle timestamp when fetched (profiling) |
| `dr_inst_is_macroop` | 1 | (F) | Part of a macro-op sequence |
| `dr_inst_static_opcode` | 32 | (F) | **Raw machine encoding (`machInst`)** — the fetched instruction word; Decode uses it as its decode input (§3.7). (Historically mis-documented as "decoded opcode".) |
| `dr_inst_op_class` | 5 | (D) | Operation class for FU selection (O3_Execution_Spec opclass set) |
| `dr_inst_num_srcs` | log2(MaxSrcRegs+1) | (D) | Number of source operands (ISA + implicit, §3.7) |
| `dr_inst_num_dests` | log2(MaxDestRegs+1) | (D) | Number of destination operands (x0-discard applied, §3.7) |
| `dr_inst_flat_dest_reg[MaxDestRegs]` | RegId × MaxDestRegs | (D) | Architectural dest operands: `RegId{reg_class, index}` — register-class namespace INT/FLOAT/FFLAGS (O3_Execution_Spec §4.1) |
| `dr_inst_flat_src_reg[MaxSrcRegs]` | RegId × MaxSrcRegs | (D) | Architectural source operands (same namespace) |
| `dr_inst_can_issue` | 1 | (D) | No source operands (after implicit injection) |
| `dr_inst_is_branch` | 1 | (D) | Instruction is a branch (decode_branch_flag) |
| `dr_inst_is_call` | 1 | (D) | Call instruction |
| `dr_inst_is_return` | 1 | (D) | Return instruction (incl. MRET/SRET) |
| `dr_inst_is_uncond` | 1 | (D) | Unconditional control |
| `dr_inst_branch_type` | 3 | (D) | BranchType (NoBranch/Return/CallDirect/CallIndirect/DirectCond/DirectUncond/IndirectCond/IndirectUncond) |
| `dr_inst_is_load` | 1 | (D) | Load (encoding-derived, §3.7) |
| `dr_inst_is_store` | 1 | (D) | Store |
| `dr_inst_is_atomic` | 1 | (D) | Atomic RMW (AMO; LR is load-only, SC store-only) |
| `dr_inst_is_store_conditional` | 1 | (D) | Store-conditional (SC) |
| `dr_inst_force_virt` | 1 | (D) | hlv/hsv two-stage translation (plan-set 2026-08-13 HYPERVISOR) |
| `dr_inst_serialize_after` | 1 | (D) | Commit-time serialization point (§3.5 set table) |
| `dr_inst_is_non_speculative` | 1 | (D) | Must not execute speculatively (§3.5 set table); consumed at ROB insert / IQ gating (Rename §1.1) |
| `dr_inst_serialize_before` | 1 | (R=0) | Reserved — no RV64 instruction in the pyisa set carries `IsSerializeBefore` |
| `dr_inst_is_barrier` | 1 | (R=0) | Reserved — no RV64 instruction carries `IsBarrier` (LSQ fence/CBO barriers derive from `is_fence_store`/`cbo_type`, not this field) |
| `dr_inst_is_nop` | 1 | (R=0) | Reserved — always 0 in this design; NOP removal is exclusively the `dr_valid=False` channel (§3.8), so the old "NOP bypasses IQ" path is unreachable and MUST stay 0 (a 1 here would mark fences as executed and bypass the serialize-after squash chain) |

> **`branch_confidence_high` — OPEN, not part of this contract yet.** Rename
> §1.10 anticipates a per-instruction `dr_inst_branch_confidence_high`, but no
> block produces it (no BPU/Fetch attach rule exists) and the field is absent
> from the interface dataclass. It is **not** claimed here. Resolution (produce
> at attach vs. delete from Rename's contract) is tracked in §9 open items.

> **Note:** `decodeTick` (gem5's `inst->decodeTick = curTick() - inst->fetchTick`)
> is a software-only profiling field with no hardware equivalent. Omit in hardware.
>
> **Note:** `fd_inst_slot` / `fd_inst_is_member` (delta §2.1 attach facts) are
> Fetch-internal audit facts; they are consumed within the Frontend and are not
> part of the Decode→Rename contract ("confirm by absence", delta §2.1).

### 1.4 Decode → Fetch: Internal Frontend Squash Signals (`decode_squash_to_fetch`)

Internal Frontend signals for early recovery. These do NOT go through the
backward control bus. Decode has `decode_squash_to_fetch` CallerIfcCL; Fetch has
`decode_squash_to_fetch` CalleeIfcCL. FrontendCL wires:
`s.decode.decode_squash_to_fetch //= s.fetch.decode_squash_to_fetch`.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dec_squash_valid` | 1 | Decode → Fetch | Decode-initiated squash — redirect Fetch (any of: Case 1 control miss, Case 2 target/direction mispredict, §3.6 stream discontinuity) |
| `dec_squash_next_pc` | PCStateWidth | Decode → Fetch | Corrected PC (Case 2: actual target; Case 1: fallthrough; §3.6: `expected_next(a)`) |
| `dec_squash_seqnum` | SeqNumWidth | Decode → Fetch | SeqNum of the causing instruction |
| `dec_squash_tid` | ThreadIdWidth | Decode → Fetch | Thread being squashed |

> **Seqnum semantics.** For Case 1/2 the causing instruction itself is **not**
> squashed — it flows to Rename (§3.2); only younger instructions are wrong-path.
> For a §3.6 discontinuity the causing instruction `b` **is** the first discarded
> instruction and is never sent to Rename.
>
> **No block/unblock signals needed.** Backpressure is handled by buffer
> capacity: when the preload buffer for a thread is full, Fetch stops draining
> that thread's fetchQueue (`preload_not_full[tid]` is exposed to Fetch).

### 1.5 Decode → BAC: Internal Frontend BPU Correction Signals

Internal Frontend signals for BPU correction on early recovery. BAC consumes
these to correct branch predictor state immediately (does not wait for IEW
writeback). Payload per BPredUnit v2 §3.4-3.5 corrective contract.

| Signal | Width | Direction | Description |
|--------|-------|-----------|-------------|
| `dec_bpu_squash` | 1 | Decode → BAC | Any decode-initiated squash (incl. simple squashes) |
| `dec_bpu_tid` | ThreadIdWidth | Decode → BAC | Thread being squashed |
| `dec_bpu_branch_mispredict` | 1 | Decode → BAC | **Corrective vs. simple squash discriminator.** 1 = Case 2 (real branch mispredict → type-1 corrective); 0 = Case 1 control miss or §3.6 discontinuity (type-0 squash, BPU not trained) |
| `dec_bpu_branch_taken` | 1 | Decode → BAC | Corrective taken flag = `pred_taken ∨ is_uncond` (ADR-0015 Part 1, **for all decode-origin squashes**). Consumed as `bpu_squash_taken` (gates the promote/BTB-update arm); only meaningful when `dec_bpu_branch_mispredict=1`. NOT a sampled "actual direction" for simple squashes |
| `dec_bpu_bb_idx` | BasicBlockIdxWidth | Decode → BAC | Squash anchor row = the causing instruction's own `fd_inst_bb_idx` (2026-09-25 anchor law; mandatory under BAC §1.4) |
| `dec_bpu_next_pc` | PCStateWidth | Decode → BAC | Corrected PC |
| `dec_bpu_pc` | AddrWidth | Decode → BAC | Causing branch PC (BPredUnit v2 §3.4 corrective payload) |
| `dec_bpu_branch_type` | 3 | Decode → BAC | BranchType of the branch (corrected class) |
| `dec_bpu_is_call` | 1 | Decode → BAC | Is call |
| `dec_bpu_is_uncond` | 1 | Decode → BAC | Is unconditional |
| `dec_bpu_inst_size` | 1 | Decode → BAC | BTB size encoding: 1 = 32-bit, 0 = 16-bit RVC |

> **Note:** internal Frontend signals (not backward bus). Only one thread can
> squash per cycle (Decode processes one thread per cycle; §3.3 single-correction
> law). `k_cnt` is not carried (derived at the BPU from the retained row — delta
> §3.2, "confirm by absence"). `dec_bpu_btb_miss` is DELETED (v2 delta §3.1 Case
> 3 deferred to resolve; ADR-0048: Decode keeps install authority and trains
> nothing).

### 1.6 Backward Bus Signals Consumed by Decode

Signals from Rename and Commit that affect Decode behavior. These arrive via the
backward control bus (Control → Frontend).

| Signal | Width | Source | Timing | Description |
|--------|-------|--------|--------|-------------|
| `bc_rename_block[tid]` | MaxThreads | Rename | Combinational (same-cycle) | Rename stall — Decode must not select this thread (**1-cycle pulse** on block transition; Decode latches it sticky) |
| `bc_rename_unblock[tid]` | MaxThreads | Rename | Combinational (same-cycle) | Rename unstall (**1-cycle pulse**; clears the latch) |
| `bc_commit_squash[tid]` | MaxThreads | Commit | Combinational (same-cycle) | Pipeline squash from Commit (`commitInfo[tid].squash`) |

> **Note:** Decode does NOT consume `robSquashing`. Backpressure is via buffer
> capacity and `bc_rename_block` only — there is no `dec_block_fetch` /
> `dec_unblock_fetch` protocol.

---

## 2. Internal Data Structures

### 2.1 Preload Buffer (Shared Pool, Per-Thread FIFO)

Decode-side elasticity between Fetch delivery and decode processing (replaces
gem5's `insts[tid]` + `skidBuffer[tid]`).

Shared DynInst slot pool with per-thread FIFO ordering (head/tail/count per
thread). Soft quota per Fetch §2.3 family pattern.

- **Total depth:** `preloadBufSize × numThreads` (shared pool)
- **Soft quota:** `preloadBufSize` entries per thread (may exceed if other
  threads are below quota; occupancy count width must therefore be
  `log2(total depth + 1)`)
- **Payload:** DynInst fields (same as fetchQueue)
- **Operations:**
  - `push_tail(tid, inst)`: append at thread tail
  - `pop_head(tid)`: remove oldest for thread (decode batch pops up to
    `decodeWidth` per cycle)
  - `restore_head(tid, inst)`: re-insert a popped-but-unsent instruction **at
    the head** (order-preserving; §3.2 DR-full rule)
  - `flush_all(tid)`: clear thread on squash — **O(1)** (head/tail reset,
    count=0) with background reclamation of valid bits (§8)
- **Status signals:**
  - `preload_not_empty[tid]` — for Decode thread selection (§3.1)
  - `preload_count[tid]` — selection balance
  - `preload_not_full[tid]` — Fetch backpressure

> **Role:** staging between Fetch and decode. A same-cycle bypass exists (a
> beat delivered this cycle is visible to this cycle's decode batch); the
> registered staging is the normative HW form at `decodeWidth > 2` (§8).

### 2.2 Internal Decode-to-Rename Queue (Implementation Elasticity)

The CL keeps a per-thread FIFO of decoded records between the decode batch and
the §1.2 registered bundle (drained into the bundle when the interface takes
the beat). Same shared-pool structure as §2.1, quota `decodeRenameBufSize`.
**The normative Decode→Rename contract is §1.2; this queue is not visible at
the boundary.** The §3.2 capacity rule is stated against this queue (or,
without it, against Rename's block state + remaining bundle slots).

### 2.3 Per-Thread State

| Variable | Type | Description |
|----------|------|-------------|
| `decodeStatus[tid]` | enum | FSM state (§6) |
| `stalls[tid].rename` | 1 | Rename backpressure latch (set/cleared by the §1.6 pulses) |
| `cont_valid[tid]` | 1 | Stream-continuity record valid (§3.6) |
| `cont_pc[tid]`, `cont_size[tid]` | AddrWidth, 8 | Last **sent-on** instruction's pc/size |
| `cont_pred_taken[tid]`, `cont_pred_pc[tid]` | 1, AddrWidth | Its prediction pair |

### 2.4 Global State

| Variable | Type | Description |
|----------|------|-------------|
| `rr_ptr` | log2(MaxThreads) | Round-robin arbitration pointer for thread selection |
| `wroteToTimeBuffer` | 1 | Activity flag: Decode produced output or drove signals this cycle |

---

## 3. Functionalities

### 3.1 Thread Selection (`selectThread`) and Drain Selection

**Description:** Select which thread to decode this cycle (round-robin), and —
independently — which thread to drain from Fetch. Decode processes exactly one
thread per cycle; all `decodeWidth` slots go to the selected thread.

**Input data:** `fd_tid_not_empty[tid]`, `preload_not_empty[tid]`,
`stalls[tid].rename`, decode-queue capacity (§2.2), `decodeStatus[tid]`, `rr_ptr`.

**Pseudo code:**
```
selectThread():
    start = rr_ptr
    for i in 0..MaxThreads-1:
        tid = (start + i) % MaxThreads
        has_data     = fd_tid_not_empty[tid] or preload_not_empty[tid]
        if has_data
           && !stalls[tid].rename
           && decodeQueue_has_room(tid)          # §3.2 capacity rule
           && decodeStatus[tid] != Squashing:    # §6: squashing threads are ineligible
            rr_ptr = (tid + 1) % MaxThreads
            return tid
    return -1
```

**Drain selection** (`selectDrainThread`) runs independently every cycle: pick
the first (round-robin from `rr_ptr`) thread with `fd_tid_not_empty[tid]`,
`!stalls[tid].rename`, `!preload_not_full[tid]`, `decodeStatus != Squashing`;
assert `fd_tid_sel`/`fd_tid_sel_valid` for it. The drained beat is pushed into
the selected thread's preload buffer on arrival (§4.1 phase 3).

> **Why `has_data` includes the preload buffer** (older §3.1 used
> `fd_tid_not_empty` alone — a stall hole whenever the fetchQueue is empty but
> the preload buffer holds leftovers). §2.1's `preload_not_empty` is a
> selection input as stated there.
>
> **Balance consideration (optional):** the arbiter may skip threads whose
> decode-queue occupancy exceeds a threshold; not required at `MaxThreads=1`
> (default).

### 3.2 Instruction Accept + Process (`decodeInsts`)

**Description:** Pop instructions from the selected thread's preload buffer in
order, populate (D) fields (§3.7), run the early-mispredict check (§3.3) and
the stream-continuity check (§3.6), and push surviving records to Rename
(§1.2). **Order preservation is a hard invariant: an instruction is either
sent in program order, discarded by a named rule (squashed flag, §3.6, §3.8),
or restored to the head of the preload buffer — never reordered, never
dropped.**

**Trigger:** `selectThread()` returned a valid tid.

**Pseudo code:**
```
decodeInsts(tid):
    count = 0
    while count < decodeWidth && preloadBuffer[tid].count > 0:
        # Capacity pre-check: never pop what cannot be pushed (DR-full rule)
        if !push_capacity_for(tid):
            break

        inst = preloadBuffer[tid].pop_head()
        if inst.squashed:                       # wrong-path straggler
            continue

        machInst = inst.static_opcode           # raw encoding (§1.3)
        flags = populate_d_fields(inst, machInst)     # §3.7 (BranchFlags or NONE)

        # Early mispredict check (§3.3). On mispredict the check itself
        # pushes the causing instruction (it flows to Rename), then the
        # batch STOPS. gem5 parity: decode.cc enqueues before checking.
        if flags != NONE && check_early_mispredict(inst, flags, machInst, tid):
            break

        # Stream-continuity check (§3.6). On violation the batch STOPS and
        # inst (b) is DISCARDED (not pushed).
        if continuity_violation(inst, tid):     # §3.6
            break

        is_true_nop = nop_predicate(inst)       # §3.8 (ADR-0012)
        dr_inst = convert_to_decode_rename(inst)
        push(RenameQueue, tid, dr_inst, valid = !is_true_nop)
        count += 1

        # Continuity anchor (§3.6 rule 5): only instructions actually sent
        # on anchor the record; true-NOP drops and faulting insts invalidate it.
        if is_true_nop || inst.fault != 0:
            cont_valid[tid] = false
        else:
            cont[tid] = {pc, size, pred_taken, pred_pc of inst}
            cont_valid[tid] = true
```

> **Mispredict-branch forwarding (corrects the previous revision).** The
> causing instruction of a Case-1/2 mispredict **is pushed to Rename** before
> the batch stops. It is correct-path and must retire; dropping it leaves a
> seqnum hole and stalls Commit (gem5 `decode.cc:696–700` pushes before the
> check; the CL forwards it at `decode_cl.py` decode loop). The batch breaks
> after the push — only the first (oldest) mispredict per thread per cycle is
> detected.
>
> **DR-full rule (corrects the previous revision, which was silent).** Decode
> never pops an instruction it cannot push (`push_capacity_for` accounts for
> in-flight pushes and pops of the cycle). If a push-back is nevertheless
> required, the instruction is restored at the preload-buffer **head**
> (`restore_head`), never the tail — a tail re-push reorders it behind younger
> entries, and a failed re-push drops it silently. Both are forbidden.
>
> **Fault and illegal encodings.** A faulting instruction (`inst.fault != 0`)
> flows through with its (D) fields populated best-effort; the fault rides the
> record to Rename/ROB and traps at Commit. An encoding the decoder rejects
> raises illegal-instruction at Execute (FUPool no-compute discriminator,
> plan-set Part B). `machInst == 0` leaves (D) fields at defaults (no valid
> decode); it is not a silent NOP (§3.8's whitelist excludes `No_OpClass`).
>
> **Same-cycle accept + process:** a beat pushed into the preload buffer this
> cycle is visible to this cycle's decode batch (bypass). In HW the registered
> staging of §2.1 is normative at `decodeWidth > 2` (§8).

### 3.3 Early Mispredict Detection

**Description:** For direct PC-relative control, compare the statically
computed target against the prediction record; for control miss, detect a
predicted-taken non-control instruction. On violation: squash to Fetch, correct
BAC, flush the preload buffer, and stop the batch (after forwarding the causing
instruction, §3.2).

**Prediction-record pair.** `{pred_taken, pred_pc}` is one record written
together at Fetch attach (plan-set 2026-09-24 ruling 3): `build_inst` may never
pair `pred_taken=True` with `pred_pc = pc+size`, and **Decode may not issue a
resteer against a prediction the resolver will not be compared against** —
the pair forwarded unchanged (§1.3) is exactly what the Execute resolver
compares (`fu_pool_cl.py` §3.4).

**Pseudo code:**
```
check_early_mispredict(inst, flags, machInst, tid):
    is_control = flags.isCondControl || flags.isUncondControl || flags.isBranch

    # Case 1: control miss — predicted taken but not a control instruction.
    # SIMPLE squash: no BPU training (dec_bpu_branch_mispredict = 0).
    # (v2 delta §2.3: exit-scoped prediction; only the FT exit can carry
    # pred_taken, so a predicted-NT leading member never fires here.)
    if inst.pred_taken && !is_control:
        corrected_pc = inst.pc + inst.size                 # fallthrough
        initiateDecodeSquash(inst, tid, corrected_pc, is_branch_mispredict=false)
        push_to_rename(inst)                               # §3.2 forwarding
        return true

    # Case 2: direct control mispredict. Gate (v2 delta §3.1, verbatim):
    #   isDirectControl && (isUncondControl || pred_taken)
    # A predicted-NT conditional NEVER enters Case 2 (no direction knowledge
    # at decode); its taken resolution is resolve-time.
    if flags.isDirectControl && (flags.isUncondControl || inst.pred_taken):
        actual_target = pc + sign_extend(branch_immediate(machInst))   # adder
        # An unconditional predicted NOT-taken is mispredicted in direction
        # even when its target coincides with the fallthrough — it is always
        # taken (ADR-0015: the uncond resteer owns its row/install). Hence:
        uncond_flush_ft = flags.isUncondControl && !inst.pred_taken
        if actual_target != inst.pred_pc || uncond_flush_ft:
            initiateDecodeSquash(inst, tid, actual_target, is_branch_mispredict=true)
            push_to_rename(inst)                           # §3.2 forwarding
            return true

    # Case 3 (BTB-miss conditional): DEFERRED TO RESOLVE (v2 delta §3.1;
    # ADR-0015/0023). No decode-time block; the instruction flows normally.
    return false
```

**`initiateDecodeSquash(inst, tid, corrected_pc, is_branch_mispredict)`:**
```
    # Fetch redirect (§1.4)
    dec_squash_valid   = 1
    dec_squash_next_pc = corrected_pc
    dec_squash_seqnum  = inst.seqnum
    dec_squash_tid     = tid

    # BAC correction (§1.5)
    dec_bpu_squash            = 1
    dec_bpu_branch_mispredict = is_branch_mispredict   # corrective vs simple
    dec_bpu_branch_taken      = inst.pred_taken || inst.is_uncond   # ADR-0015 Part 1
    dec_bpu_tid               = tid
    dec_bpu_bb_idx            = inst.bb_idx            # own-row anchor law
    dec_bpu_next_pc           = corrected_pc
    dec_bpu_pc                = inst.pc
    dec_bpu_branch_type       = inst.branch_type
    dec_bpu_is_call           = inst.is_call
    dec_bpu_is_uncond         = inst.is_uncond
    dec_bpu_inst_size         = (inst.size == 2) ? 0 : 1

    decodeStatus[tid] = Squashing

    # Flush the PRELOAD buffer only (young = wrong-path).
    preloadBuffer.flush_all(tid)
    # The decode-to-rename queue holds only OLDER, correct-path
    # instructions — it is NEVER flushed here (the previous revision of
    # this section was wrong; gem5 clears only the undecoded young queues,
    # decode.cc:354-362).
```

> **Why no backward bus broadcast?** The mispredicted branch is still in Decode
> — it has not reached Rename yet. All younger wrong-path instructions are in
> the Frontend. Nothing in Rename/ROB/IEW is wrong-path.
>
> **Single correction per cycle per thread:** the batch breaks at the first
> violation, and §3.6's check is only reached when Case 1/2 did not fire — so
> at most one `dec_squash_*` per thread per cycle.
>
> **Branch target adder:** one gated adder + 64-bit comparator per decode slot
> (`isDirectCtrl`-gated for power). All `decodeWidth` comparisons run in
> parallel — the first-mispredict search is a priority over parallel compares;
> sharing 1–2 adders would serialize detection and add recovery latency (see
> §8 for the trade-off; the parallel form is the default).
>
> **Consequence for the resolver (normative).** The forwarded record keeps the
> original (wrong) `pred_pc`; the Execute resolver will therefore see a
> mismatch on the same branch and raise a **second** (resolve-time) mispredict
> — its corrective/re-application path and the resolve-time training event
> (ADR-0048 / resolve-training plan R1: training fires at every resolve) run
> then. Whether this redundant second squash should be suppressed is **open**
> (§9); until ruled, Decode must NOT "fix up" `pred_pc` — the pair law
> (plan-set 2026-09-24 ruling 3) requires the resteer and the resolver to see
> the same prediction record.

### 3.4 Squash-from-Commit Processing

**Description:** When `bc_commit_squash[tid]` asserts, the thread enters
Squashing; both buffers flush (everything in flight for that thread is
wrong-path/young).

```
squashFromCommit(tid):
    decodeStatus[tid] = Squashing
    preloadBuffer.flush_all(tid)
    decodeQueue.flush_all(tid)          # committed squash kills ALL in-flight
```

> **Priority mechanism (commit squash > decode mispredict).** Commit squash is
> processed first (§4.1 phase 2); a thread in Squashing is ineligible for
> selection (§3.1), so a decode-initiated squash for the same thread cannot
> arise in the same cycle. As defense-in-depth, if both were ever raised, the
> BPU correction of the decode squash is suppressed (the wrong-path mispredict
> must not train). The rule: **same-tid commit squash suppresses the decode
> correction entirely.**

### 3.5 Micro-Op and Serialization

- **Micro-ops:** each micro-op is an independent `DynInst` with its own
  `seqNum` (micro-op expansion happens in Fetch); Decode treats them uniformly.
- **Serialization:** Decode **derives** the serialization set from the encoding
  (§3.7) and stamps it on the record; Rename detects `serialize_after` and
  handles serialization (serialize-stall / Commit squash-after chain). The set
  (normative — plan-set 2026-08-12 EXTENSION 2, plan-set 2026-08-23,
  EXTENSION 2's funct3=0 exclusion):

| Class | Encoding detect | `serialize_after` | `is_non_speculative` | Ruling |
|-------|----------------|-------------------|----------------------|--------|
| FENCE.I | 0x0F, funct3=1 | 1 | 1 | Mechanism A (pyisa `Fence_i`) |
| SFENCE.VMA | 0x73, funct3=0, funct7=0x09 | 1 | 1 | plan-set 2026-08-23 (PTE-ordering fence; Commit §3.8 squash-after re-runs younger) |
| CSR ops (csrrw/s/c, imm forms) | 0x73, funct3 ∈ {1,2,3,5,6,7} | 1 | 1 | EXTENSION 2 (2026-08-12 user grill) |
| FENCE (plain) | 0x0F, funct3=0 | 0 | 0 | Mechanism A (no `IsSerializeAfter`) |
| Trap/return family (ecall/ebreak/mret/sret/wfi, …) | 0x73, funct3=0 (excl. sfence.vma) | 0 | 1 | EXTENSION 2 exclusion — trap/syscall paths own these; double-marking conflicts |
| Everything else | — | 0 | 0 | — |

> **Conscious deviations from raw pyisa flags** (documented, not accidental):
> pyisa marks some trap-family ops (e.g. `C_ebreak`) `IsSerializeAfter=True`;
> the model routes them via the trap path instead (EXTENSION 2, "Do NOT fold
> funct3=0"). Conversely EXTENSION 2 serializes all six CSR instructions, which
> pyisa does not mark. The table above is the model's normative truth.
>
> **Implicit fflags writers do NOT serialize** (EXTENSION 2 grill answer):
> flag-raising FP ops reach fflags through the renamed D9 chain (o3_control
> ADR-0007) and are ordered by rename dependency, not by serialization.

### 3.6 Stream-Continuity Check (ADR-0052 D16 step 2, #101/#112/#114)

**Description:** With Fetch/assembly no longer judging ranges, Decode is the
only place a discontinuity in the instruction stream can be seen. For
consecutive instructions `(a, b)` that Decode **sends on**, `b` must sit where
`a` says the stream continues. A violation is not a branch mispredict — it says
"these bytes do not follow" — and is resolved as the **same pair of acts as
Case 1** (simple squash, no BPU training), with `b` the first discarded
instruction.

**Record.** Per-thread continuity record (§2.3) holds the last instruction
Decode actually sent on (`a`), valid only while anchored (rule 5).

```
expected_next(a) = a.pred_pc if a.pred_taken else a.pc + a.size

continuity_violation(inst, tid):        # inst = b
    if !cont_valid[tid] || inst.fault != 0:        # rules 3, 4
        return false
    return inst.pc != expected_next(cont[tid])
    # On true:
    #   initiateDecodeSquash(inst=b, tid, expected_next(a),
    #                        is_branch_mispredict=false)   # BPU not trained
    #   b is DISCARDED (not pushed to Rename)              # rule 2
    #   perf: decode_continuity_squashes += 1 (want 0)
```

**Rules (normative):**
1. **Pair law:** only consecutive *sent-on* instructions are compared;
   `expected_next` uses the prediction record (`pred_pc` if `pred_taken`, else
   `pc + size`).
2. **Act = Case 1's:** squash `b` and everything younger, resteer the front to
   `expected_next(a)`, `dec_bpu_squash=1` with `dec_bpu_branch_mispredict=0`
   (BPU not trained). `b` is the first discarded instruction and is **not**
   pushed to Rename (unlike Case 1/2, where the causing instruction flows).
3. **Invalidation:** any squash/redirect this cycle (Case 1/2, a continuity
   raise itself, commit squash) invalidates the record — a stale `a` must never
   fire twice on a re-steered stream.
4. **Fault exemption:** a fault riding either side skips the check — a faulting
   instruction ends the stream (its successor is the trap vector, not
   `pc+size`) and never anchors the record.
5. **Anchoring:** the record anchors on the last instruction Decode actually
   **sent on**; a true-NOP drop (§3.8) and a faulting instruction do not
   anchor (invalidate instead).
6. **One-correction-per-cycle:** Case 1/2 break the batch first; the continuity
   check is only reached when they did not fire.
7. **Want-0 counter:** `decode_continuity_squashes` (perf). Non-zero means
   Fetch's target stream is not well-formed (or the check found a real defect).

### 3.7 (D)-Field Population Rules

`populate_d_fields(inst, machInst)` — all (D) fields of §1.3, from the raw
encoding:

1. **opClass** — `decode_opClass(machInst)` → the opClass integer
   (O3_Execution_Spec set).
2. **Register operands** — `decode_srcRegIdx` / `decode_destRegIdx`; each
   operand is `(index, reg_class)` (INT/FLOAT per operand spec, not per
   opClass prefix — plan-set 2026-08-10 D1).
3. **x0-dest discard (RISC-V):** if dest[0] is `(INT, x0)`, set
   `num_dests = 0` — x0 is hardwired zero, writes are discarded, x0 is never
   renamed.
4. **Implicit fflags injection (D9, plan-set 2026-08-10; o3_control ADR-0007):**
   flag-raising FP opClasses (FloatAdd/Cmp/Cvt/Div/Mult/MultAcc/Sqrt — not
   FloatMisc) and fcsr-family CSR ops (csr_num ∈ {0x001,0x002,0x003}) get:
   - implicit source `(FFLAGS, 0)` appended **after** the ISA sources,
   - implicit dest `(FFLAGS, 0)` appended after the ISA dests (compacted into
     dest[0] if x0-discard left `num_dests=0`).
   `num_srcs`/`num_dests`/`flat_*_reg` are re-consistentized after injection.
   `can_issue` is computed **after** injection (`num_srcs == 0`).
5. **Memory classification (encoding-derived):** opcode 0x2F funct5 split —
   LR (funct5=2): `is_load`; SC (funct5=3): `is_store ∧ is_store_conditional`;
   other AMO: `is_load ∧ is_store ∧ is_atomic`. (Loads/stores proper come from
   the load/store opcodes via opClass.)
6. **`force_virt`:** hlv/hsv — SYSTEM 0x73, funct3=4, funct7 ∈ [0x30,0x37]
   (plan-set 2026-08-13 HYPERVISOR; carries into the DTLB request for the
   two-stage walker).
7. **Serialization set** — the §3.5 table (`serialize_after`,
   `is_non_speculative`).
8. **Branch flags** — `decode_branch_flag(machInst)` →
   `is_branch / is_call / is_return / is_uncond / branch_type`
   (BranchType mapping of §1.3).
9. **`is_nop`** — constant 0 (§1.3 reserved; §3.8 owns NOP removal).
10. **`machInst == 0`** — no valid decode; (D) fields stay at defaults.

### 3.8 True-NOP Elimination (ADR-0012)

A **true NOP** is architecturally invisible and is dropped without a
rename/ROB/IQ slot: it is pushed with `dr_valid=False` (the slot is presented,
Rename skips it — never renamed, never ROB-inserted, never dispatched).

```
is_true_nop =
    op_class ∈ {IntAlu, IntMult, IntDiv}   # NOT No_OpClass (illegal encodings trap)
    && num_dests == 0                       # x0 dest already discarded (§3.7.3)
    && fault == 0
    && !serialize_after
    && !is_branch
    && !is_return                           # MRET/SRET are control flow
```

> Seqnum gaps from dropped NOPs are safe by the ADR-0012 invariant set (linear
> ROB scans, `bc_done_seqnum` "≤ N" semantics, gap-tolerant squash walk). A
> `nop` with a non-x0 dest is **not** dropped (it renames and writes back).

### 3.9 Memory-Attribute Derivation (`mem_size`)

#### mem_size derivation ownership

**The decode layer owns mem_size derivation and derives it from the
instruction encoding.** `mem_size` is a (D)-class, encoding-derived field
(same family as `dr_inst_is_load` / `dr_inst_is_store`, §3.7): the Decode
block computes it from `machInst` at populate time and it rides the
decode → rename → dispatch record. Downstream blocks (Dispatch, LSQ, L1D)
consume it; they never re-derive or reinterpret the access width from the
raw encoding.

The hand-written helper `o3/decode_cl.py::_extract_mem_size(machInst)` is
the current decode-time derivation site.

#### Legal value domain

The legal mem_size domain is **{1, 2, 4, 8, 64}**:

| value | width | who produces it |
|-------|-------|-----------------|
| 1 | byte | lb/lbu/sb, hlv.b/hsv.b, RVC — none |
| 2 | halfword | lh/lhu/sh, hlv.h/hsv.h |
| 4 | word | lw/lwu/sw, flw/fsw, C.LW/C.LWSP/C.SW/C.SWSP, C.FLW/C.FLWSP (RV32), hlv.w/hsv.w |
| 8 | doubleword | ld/sd, fld/fsd, C.LD/C.LDSP/C.SD/C.SDSP, C.FLD/C.FLDSP/C.FSD/C.FSDSP, hlv.d/hsv.d |
| 64 | full cache block | CBO ops (cbo.zero/cbo.inval/cbo.clean/cbo.flush — plan-set DECISION 2, 2026-08-13) |

Notes:

- Hypervisor widths (hlv/hsv) are 1/2/4/8 only.
- 64 is legal **only** with CBO (`cache_maintenance`/`cbo_type != 0`); it is
  the cache-block access width for the cache-maintenance ops.
- For NON-memory instructions `_extract_mem_size` legitimately returns 0 —
  0 on a non-memory op is **not** malformed and carries no meaning; only a
  memory-classified op (is_load / is_store, encoding-derived §3.7 items 5)
  requires a legal-domain value.
- RVC COPCODE (quadrants 0/2, bits[15:13]) size mapping (standard RVC; see
  the follow-up note below): cop=1 → 8 (C.FLD/C.FLDSP), cop=2 → 4,
  cop=3 → 8, cop=4 → 4 (C.FLW/C.FLWSP, RV32), cop=5 → 8 (C.FSD/C.FSDSP),
  cop=6 → 4, cop=7 → 8.

#### Reserved-encoding boundary rule (value-range gate)

**Malformed size ⇒ illegal instruction.** A memory-classified instruction
whose derived mem_size is outside the legal domain {1,2,4,8,64} — including
the size-0 gap case — must NOT emit a request to the LSQ/L1D:

- Dispatch MUST NOT call `lsq_insert_load` / `lsq_insert_store` for it (no
  LQ/SQ entry, no downstream cache request; the L1D §11.2 decision-8 ingest
  contract assertion that a mem_size=0 request must never reach L1D stays
  as-is and remains the last-line invariant).
- The instruction takes **the illegal-instruction path**: it completes with
  `FAULT_TYPE_ILLEGAL_INSTRUCTION` (mcause=2 trap at Commit via the
  WriteBack → ROB FaultInfo route — the same trap path as the FUPool
  no-compute discriminator and compute()-raised `IllegalInstFault`).
  Implementation note (Dispatch value-range gate): the fault is stamped on
  the inst so ReadOperand's pre-exec fault short-circuit delivers it; a
  fetch fault already on the record (fc=12) is never overwritten (fc=2,
  Rob_insert DECISION 1).

This is a reserved-encoding boundary rule: an encoding the size decoder
cannot map to a legal width is treated as an illegal instruction, not as a
zero-width or unspecified-width access.

#### Follow-up (out of scope this round)

The hand-written `_extract_mem_size` shadows the generated pyisa
`compute()` mem_size semantics (`pyisa/out/riscv/isa_header.py`, e.g. the
generated `C_fld`/`C_fldsp`/`C_fsd`/`C_fsdsp` classes carry `mem_size = 8`);
a generator-emitted decode-time size table should become the single source
of truth — out of scope this round.

---

## 4. Timing

### 4.1 Per-Cycle Phase Ordering

| Phase | Action | Signals Read | Signals Written |
|-------|--------|--------------|-----------------|
| 1. Reset | Clear activity flag; seed next-state | — | — |
| 2. Backward bus | Latch block/unblock pulses; commit squash → Squashing + flushes | `bc_rename_block[]`, `bc_rename_unblock[]`, `bc_commit_squash[]` | `stalls[]`, `decodeStatus[]`, buffer flushes |
| 3. Fetch delivery | Push arriving beat into preload buffer (per-inst `fd_inst_tid`) | `fd_valid[]`, `fd_insts[]`, `fd_size` | preload buffer writes |
| 4. Un-squash | Committed Squashing → Running (1-cycle transient) | committed `decodeStatus[]` | `decodeStatus[]` |
| 5. Thread selection + decode | `selectThread()` + `decodeInsts(tid)` | preload buffer, queue capacity, `fd_tid_not_empty[]` | `rr_ptr`, bundle/queue writes, `dec_squash_*`, `dec_bpu_*`, continuity record |
| 6. Drain selection | `selectDrainThread()`; assert pull request | `fd_tid_not_empty[]`, `preload_not_full[]` | `fd_tid_sel`, `fd_tid_sel_valid` |
| 7. Squash dispatch | Suppression (§3.4); continuity invalidation (§3.6 rule 3); drive `dec_squash_*` / `dec_bpu_*` | `_commit_squash` tags | squash/BAC signals |
| 8. Status update | Running→Idle observation (stats only) | preload buffer | `decodeStatus[]` |
| 9. Activity + dispatch | Bundle/interface sends with rdy checks | — | `wroteToTimeBuffer` |

> The previous revision's phase table was circular (the pull wrote `fd_tid_sel`
> in a phase before the selection that produces it). The pull request (phase 6)
> is what reaches Fetch; the delivered beat is accepted in phase 3 of a
> **later** cycle (registered request/response, §4.2).

### 4.2 Pipeline Latency Summary

| Path | Latency | Notes |
|------|---------|-------|
| Fetch → Decode (pull round-trip) | ≥1 cycle | registered request/response; same-cycle bypass only for a beat already pending (§3.2) |
| Decode → Rename | 1 cycle | registered bundle (§1.2, Rename §1.1) |
| Rename → Decode (block/unblock) | Combinational (same-cycle) | 1-cycle pulses, latched sticky |
| Commit → Decode (squash) | Combinational (same-cycle) | |
| Decode → Fetch (squash/redirect) | Combinational (same-cycle) | `decode_squash_to_fetch` |
| Decode → BAC (correction) | Combinational (same-cycle) | `decode_bpu_correction` |

### 4.3 Early Mispredict Recovery Timeline

```
Cycle N:          Detect mispredict/discontinuity in decodeInsts()
                  Drive dec_squash_* / dec_bpu_* (same cycle)
                  decodeStatus[tid] = Squashing; preload buffer flushed
                  The causing instruction (Case 1/2) is on its way to Rename

Cycle N+1:        decodeStatus[tid] = Running
                  Fetch resumes from corrected PC; BAC corrected

Cycle N+1+FetchLatency:
                  First corrected-path instructions available to Decode
```

**Total mispredict penalty:** 1 cycle of Squashing + fetch latency. (Plus, for
Case 2, the later resolve-time second mispredict of §3.3's resolver note, whose
cost is folded into the branch's resolution — **open** whether it can be
suppressed.)

---

## 5. Major Data Flows

### 5.1 Normal Decode Flow

```
Fetch (fetchQueue) → fd_tid_not_empty[] → Decode selectThread()
    ↓ drain selection (independent) → Fetch beat → preload buffer
Preload buffer (bypass or staged) → decodeInsts()
    ↓ (D)-population (§3.7), mispredict (§3.3), continuity (§3.6), true-NOP (§3.8)
decode_to_rename registered bundle → Rename
```

### 5.2 Early Mispredict Flow

```
Decode detects Case 1 / Case 2 (or §3.6 discontinuity)
    → dec_squash_* to Fetch; dec_bpu_* to BAC (branch_mispredict: 1 only for Case 2)
    → causing instruction (Case 1/2) STILL flows to Rename
    → Fetch: redirect to corrected PC next cycle
    → BAC: type-0 (simple) or type-1 (corrective) squash; anchor = inst.bb_idx
    → Decode: flush PRELOAD buffer only (decode queue keeps older correct-path)
    → No backward bus broadcast
```

### 5.3 Backpressure Flow

```
Rename stalls → bc_rename_block[tid] (pulse) → stalls[tid].rename latched
    → Decode stops selecting the thread
    → Preload buffer accumulates until preload_not_full[tid] deasserts
    → Fetch stops draining that thread's fetchQueue (natural backpressure)

Rename unstalls → bc_rename_unblock[tid] → latch cleared → thread selectable
```

### 5.4 Commit Squash Flow

```
Commit squash → bc_commit_squash[tid]
    → decodeStatus[tid] = Squashing; BOTH buffers flush (all in-flight is young)
    → any decode correction for the same tid this cycle is suppressed (§3.4)
    → next cycle: Running
```

---

## 6. Control FSM States, Transitions and Actions

Two functional states per thread; the historical third state is a
statistics-only observation.

```
   ┌─────────┐  commit squash or   ┌───────────┐
   │ Running  │──decode mispr. or──→│ Squashing │
   │ (Idle =  │  §3.6 discontinuity └───────────┘
   │ stats)   │                          │ next cycle
   └─────────┘ ←─────────────────────────┘
```

| State | Encoding | Description |
|-------|----------|-------------|
| `Running` | 0 | Normal decode. Eligible for selection. |
| `Idle` | 1 | Stats-only: Running with empty preload buffer. Same code path as Running. |
| `Squashing` | 2 | Buffers flushed; not eligible for selection. One-cycle transient. |

| Current | Condition | Next | Actions |
|---------|-----------|------|---------|
| Running/Idle | `bc_commit_squash[tid]` | Squashing | `squashFromCommit(tid)` (§3.4) |
| Running/Idle | Case 1/2 mispredict (§3.3) | Squashing | `initiateDecodeSquash()` (preload flush only; branch forwarded) |
| Running/Idle | §3.6 discontinuity | Squashing | `initiateDecodeSquash(..., is_branch_mispredict=false)`; `b` discarded |
| Running/Idle | otherwise | Running | `selectThread()` + `decodeInsts(tid)` if selected |
| Squashing | next cycle | Running | Unconditional (selection still gates on stalls) |

> **Transition priority:** commit squash > decode-initiated squash (structurally
> exclusive per §3.4) > normal decode. The previous revision conditioned
> Squashing→Running on "no rename stall" (§4.3) while §6.3 said unconditional —
> the unconditional form rules; rename stalls gate *selection*, not the state.

---

## 7. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `decodeWidth` | 8 | Max instructions decoded per cycle (all from one thread) |
| `renameWidth` | 8 | Max instructions sent to Rename per cycle (bundle width) |
| `MaxWidth` | 8 | Pipeline width. `decodeWidth ≤ MaxWidth` |
| `MaxThreads` | 1 | Maximum hardware threads |
| `preloadBufSize` | 16 | Per-thread soft quota, preload buffer (pool depth `× numThreads`) |
| `decodeRenameBufSize` | 16 | Per-thread soft quota, internal decode queue (§2.2) |
| `fetchQueueSize` | 16 | Per-thread soft quota, Fetch fetchQueue (Fetch_Block_Spec) |

> Occupancy counts that may exceed the soft quota are sized
> `log2(pool depth + 1)` (the previous `log2(quota + 1)` widths could not
> represent an over-quota count).

---

## 8. Hardware Mapping Notes (normative guidance for RTL)

1. **Buffer structure.** Per-thread circular FIFOs over a shared slot pool with
   multi-pop pointer arithmetic (`decodeWidth` pops/pushes per cycle via index
   math, not pointer chasing). The CL's linked-list StorageManager is a modeling
   convenience; its per-pop `next[]` walk has no one-cycle RTL form at width 8.
   No CAM is required anywhere in Decode (free slots: free-list or bitmap;
   eligibility: small comparator banks).
2. **Flush = O(1) + background reclamation.** `flush_all` resets head/tail and
   count in one cycle; slot valid-bits are reclaimed by a background FSM (or the
   free-list is repaired incrementally). A synchronous "free all N entries"
   write burst is not the RTL form. Allocation accounting must tolerate the
   background window.
3. **Logic-depth balance.** The registered preload staging (§2.1) is normative
   for `decodeWidth > 2`; the fetch→decode→rename single-cycle bypass is
   permitted only for narrow (≤2-wide) configurations. The decode batch
   otherwise spans: 8× decode trees + operand injection + 8× (adder + 64-bit
   compare) + priority select + queue push in one stage.
4. **Branch target adders.** `decodeWidth` parallel `PC + sign_ext(imm)` adders
   with 64-bit comparators, gated by `isDirectCtrl` (power). Serializing the
   adders (1–2 shared) converts first-mispredict search into multi-cycle
   detection and lengthens the §4.3 penalty; only acceptable with an explicit
   frequency ruling (open — §9).
5. **Throughput / latency.** Sustained `decodeWidth`/cycle single-thread; one
   thread selected per cycle at SMT (whole-width allocation). Recovery = 1
   Squashing cycle + fetch latency (§4.3).

---

## 9. Ruling Index and Open Items

**Rulings applied in this revision:**

| Topic | Ruling source |
|-------|---------------|
| Mispredict-branch forwarding; preload-only flush | gem5 `decode.cc:354–362, 696–700` parity; CL decode loop |
| True-NOP predicate + `dr_valid=False` | ADR-0012 |
| Case-2 gate (leading members, uncond-in-non-branch-FT) | v2 delta §3.1 |
| Case-3 deferral | v2 delta §3.1; ADR-0015 Decision §1; ADR-0023 |
| `dec_bpu_branch_taken = pred_taken ∨ is_uncond`, all decode-origin squashes | ADR-0015 Part 1 (2026-08-26 addendum) |
| Corrective payload (pc/branch_type/is_call/is_uncond/inst_size); anchor = own `bb_idx` | BPredUnit v2 §3.4–3.5; 2026-09-25 anchor law |
| Prediction-record pair law | plan-set 2026-09-24 (2026-09-25 grill, ruling 3) |
| Decode installs, never trains; resolver double-compare consequence | ADR-0048; resolve-training plan R1/R8/R9 (2026-09-26) |
| Stream-continuity check | ADR-0052 D16 step 2 (#101/#112/#114); Fetch §3.4 |
| x0-dest discard | RISC-V ISA; ADR-0012 dependency |
| fflags implicit operands (D9) | plan-set 2026-08-10 (D9 grill consensus); o3_control ADR-0007 |
| Operand reg-class provenance (D1) | plan-set 2026-08-10 |
| CSR serialize-after (EXTENSION 2); no implicit-writer serialization | plan-set 2026-08-12 (user grill) |
| sfence.vma serialize-after | plan-set 2026-08-23 |
| `force_virt` for hlv/hsv | plan-set 2026-08-13 (Problem HYPERVISOR) |
| `fault_addr` (DECISION 1) | plan-set 2026-08-13 |
| Illegal encoding → Execute illegal-instruction | plan-set (Part B discriminator) |
| Flat `decode_to_rename` bundle | Rename §1.1; `o3_core_cl.py` wiring |
| `bb_idx` `None` sentinel | plan-set 2026-09-22 Fix 3 (I6) |
| RVC cop=1 → 8 (C.FLD/C.FLDSP), cop=5 = C.FSD/C.FSDSP label fix | plan-set 2026-11-11 P5, ruling Q6 |
| Legal domain {1,2,4,8,64-with-CBO} | plan-set 2026-11-11 P5, ruling Q6; CBO width: plan-set DECISION 2 2026-08-13 |
| Malformed ⇒ illegal instruction (no LSQ request) | plan-set 2026-11-11 P5, ruling Q6 |
| Illegal-trap convention (fault-flags → mcause=2) | FUPool §2.4 / ADR 0012 + pyisa ADR 0002 (unchanged) |

**Open items (NOT ruled — flagged still-open by the 2026-10-28 review):**

| # | Item | Why open |
|---|------|----------|
| O-1 | `branch_confidence_high` (produce at attach vs. delete from Rename §1.10 contract) | No producing mechanism or ruling exists; consumers (Rename checkpoint gating) reference a field nobody builds |
| O-2 | Suppress the redundant resolve-time mispredict squash on a decode-recovered branch (§3.3 resolver note) | Performance question; no ruling decides whether the second squash is wanted. Until ruled, `pred_pc` must stay stale (pair law) |
| O-3 | CL conformance items (spec-side ruled, implementation pending): order-preserving DR-full handling (§3.2 — current CL tail-repush can reorder/drop); populate `is_non_speculative` per §3.5 (current CL leaves it 0); dead-helper cleanup |
| O-4 | Adder serialization for very high frequency targets (§8.4) | Frequency/PPA decision, not a functional one |
| O-5 | Soft-quota sharing beyond `MaxThreads=1` in the CL (CL hard-caps per thread) | Equivalent at the default single-thread config; MT conformance unclaimed |

*End of specification.*
