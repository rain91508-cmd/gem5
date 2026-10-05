# ADR 0043: LSQv2 True Gather/Scatter — Cflows, Free-List PSQ, ORB, NSQ, Vector-Partial-Drain Commit

## Status: Accepted (rulings from three grill sessions 2026-10-04, Q1–Q37; spec edits not yet applied — Gate 1/2 of plan-set `2026-10-03-plan-set-lsq-v2-refinement.md` supersede their vector sections)

Plan-set: `docs/superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md` (§3, Rev S3).
Terms recorded in `docs/superpowers/o3_execute/CONTEXT.md` (the 30+ term records under "LSQv2 gather/scatter" and the 2026-10-04 rulings, Q1-Q40 across three sessions + the audit round).
Builds on: V5/R5/I1 (per-flow worst-case reservation), Q-2/Q-3/Q-10 (§8 rulings), ADR 0042 (positions as age keys), I4 (post-commit drain), I10 (no Sbuffer).

## Context

The LSQv2 spec set commits to true gather/scatter (ruling V8: all four addressing modes) while XS kunminghu-v3 **implements none of it** (spec §4.3.5: strided/indexed run as a single 16 B access at `rs1` with silently wrong results; `Rename.scala:367` sets `numLsElem := 1.U`; `GenRealFlowNum` has zero call sites). The architect proposed a store-side re-architecture to make per-element scatter efficient and keep the PSQ (the scarce resource) at high occupancy. The 2026-10-04 grill session ruled the following mechanism set.

## Decision

### 1. Split hierarchy: instruction → LMUL uops (decode) → flows (static) → cflows (runtime)

A vector load/store instruction splits at decode into up-to-`uopNum` uops (one per VLEN register slice, per XS §4.3.1). Each uop's **flow count** (`numLsElem`) is a static function of (vecMode, VLEN, EEW, nf) — adversarially verified across every legal RVV mode (plan-set §3.1a). **NEW: the Vector-STA coalesces the uop's active flows that fall into one 64 B line into one cflow** — coalescing by *line membership* (not address contiguity), up to one byte per dcache bank per beat.

**Bank geometry:** banks = VLENB always (16/32/64 at VLEN=128/256/512). A PSQ entry's data buffer is VLEN-sized; buffer byte *n* is hard-aligned to dcache bank *n*; per-byte `bankaddr` = `log2(64/VLENB)` bits (2/1/0) = which of the bank's line-positions the byte occupies (line offset = n + VLENB·bankaddr[n]). **One dcache beat per cflow.** A bank conflict within a line (two active bytes, same bank, different bankaddr) splits into a new cflow — so cflows-per-(uop,line) = max bank multiplicity, and worst-case cflows per uop = the flow count. **Symmetric on the load side**: Vector-LDU coalesces the uop's active flows into cflows (one translation + one dcache beat per cflow; a 64 B line never crosses a 4 K page), and the return beat scatters to the MergeBuffer via the reverse bank mapping.

**Operand delivery (the B-6 fix, cflow form):** the vector execute ports carry the full address-operand set — `execute_vec_load`/`execute_vec_store` gain `base_vaddr`, `stride` (signed, STRIDED), `idx_operand[≤VLEN bits]` (INDEXED, one register slice), and `vma_mask[VLEN bits]` beside `old_vd` — read by **ReadOperand (Phase A)**, symmetric with the frozen vector `execute_store_data` producer. VectorLSQ never reads a register and never uses a dispatch-time register value for addressing; dispatch carries only what the range reservation needs (Q-2). A replayed cflow re-translates and re-queries from its **LRQ entry's stored resolved address** (line + bank map) — the operand group is never re-read on replay.

### 2. PSQ: free-list managed, dispatch reservation, STA-time release

The PSQ is free-list-managed. At dispatch a vector store uop reserves its worst-case `nsLsElem` credits (free-counter decrement); at STA the cflows are computed and the over-reservation released (`free += nsLsElem − psLsElem`); actual entries are allocated from the free list at STA, one per cflow. Each uop allocates ONE VSQ entry at dispatch, in order. ORB sizing is for the dispatch→STA window only (constant, independent of PSQSize).

**Masked-off/skipped flows allocate nothing** (the Q-2(b) marker-bundle rule retires): under STA-time cflow allocation, only participating, mask-active flows form cflows — a masked-off flow takes no PSQ entry, no credit is consumed for it beyond the worst-case reservation released at STA, and the born-`vec_inactive` PSQ convention is deleted (the entry simply does not exist). Load-side symmetry: a masked-off flow generates no cflow and no LRQ entry; its MergeBuffer bytes are covered by the exec-context call (B-4) and the completion rule (participating = `[vstart, min(vl,vl_eff)) ∩ mask`).

**Store-side B-mechanics carried forward:** `dest_vec_reg` rides the MergeBuffer `alloc_slot` payload (B-5; `reg_offset` is retired by construction — one uop writes exactly one VLEN register); STD delivery pacing is `VStoreDataPorts` with a named Block §2 bound `VStdEntries` (one per in-flight vector store uop in delivery, Q-3-amended, B-9); the VectorLSQ uop table is bounded by a Block §2 parameter with admission folded into the W1 reservation echo (B-10), and frees at loop-end ∧ all-STA-acked (the entry-driven Nack retry of §11 makes loop-end safe).

### 2a. Drain order (Q5)

Cflow entries drain in **VSQ program order**; within one VSQ entry, up to K beats may be in flight simultaneously (K = DcacheWritePorts). A VSQ entry retires/frees only when its whole cflow link list is drained AND freed (and its ORB residency empty). `storesInFlight` counts **allocated cflow entries**, not reserved credits. I4 holds at uop granularity: "no store leaves the LSQ before its VSQ entry is non-speculative at the ROB head".

### 3. Age for forwarding: VSQ id + pre-computed age matrix; linked entries

Physical slot order is not program order under free-list allocation, so store-to-load youngest-match uses a **pre-computed age matrix over VSQ ids**; each PSQ entry carries its VSQ id. Entries of one VSQ are linked; the VSQ entry holds the link head (usable for events such as whole-uop PSQ release).

### 4. Forwarding and RAW: uniform line+bitmap key; intra-uop guard at all match sites

Every PSQ entry presents one uniform forwarding key `{line PA, 64-bit byte-present bitmap}` — a cflow's bank map expands combinationally, a scalar store's mask is already one. Coverage = requested ⊆ entry bitmap, single-entry youngest match, no merge; uncovered (incl. two cflows of the same uop) → `C_SMF`, wake on promote-or-drain. RAW at line granularity — one payload slot per cflow (conservative, XS §7.3 parity; collapses F-59/F-60's per-fragment slots). **Intra-uop guard:** cflow-vs-cflow matching (forward CAM, RAW query, RAW registration eligibility) requires line match ∧ bitmap overlap ∧ **different VSQ uop** — one rule replacing v1's AMO self-skip, A's HD-2, and C-1's forwarding half.

### 5. ORB: smart PSQ extension, full bidirectional swap, visibility frontier

The ORB (over-reserve buffer) is a smart extension of the PSQ: free-list + linked-list managed per-thread with age order; entries lacking address or data prefer to stay; the oldest-best entry promotes into PSQ; a new issue may replace the youngest PSQ entry into ORB (PSQ keeps a youngest record); moves keep the PSQ in best use. **Full bidirectional swap is allowed, including addr-ready evictions** — correctness rests on the **visibility frontier**: the address-ready frontier never passes a VSQ entry that has any cflow outside the real PSQ; a younger load may not complete until every older VSQ entry is PSQ-visible or drained, woken on promote-or-drain. **Reader-guard:** a swap stalls while any reader is mid-flight on the target entry (forward query, RAW P0–P3, `C_SMF` block_ref, frontier advance, drain comparator, LFST walk). The free counter's init = PSQ + ORB entries. ORB entries never forward and never translate.

### 6. NSQ: vector-only non-scheduling queue

When the free counter cannot admit a vector store uop's worst case, its STA/STD halves park in a **vector-only NSQ** (scalar stores stall their separate scalar IQ instead). Promotion is in VSQ order when the counter covers the head uop's worst case; STA+STD halves promote together. A symmetric VLD-side NSQ was considered and **withdrawn** — the load side needs none (see §6a). Dispatch's vector-store backpressure = VSQ full OR NSQ full.

### 6a. Load-side redesign: VLQ per-uop, LRQ as the load's PSQ+ORB

The grill extended the architecture to the load side with a deeper unification than first proposed:

- **VLQ = per-UOP ledger** (mirrors the VSQ): one entry per load uop at dispatch, freed at uop completion (scalar load = 1 uop = 1 entry). Retires the per-flow range reservation and whole-range marking (per-uop mark instead); closes A-2 (both queues share the uop-granular retire space) and B-13 (no ranges to split).
- **LRQ = the load's per-CFLOW physical structure** (the PSQ+ORB analog): EVERY load cflow — scalar or vector — allocates one LRQ entry at generation and frees it at completion, out of order; replay reuses the same entry with a cause code; RAR registration rides the entry. **LRQ-full stalls cflow generation at the source** — hence no load-side NSQ and no load-side ORB (loads need no CAM visibility). LRQSize is an independent Block §2 throughput parameter (I12's LRQ==VLQ tie superseded). No-cycle: a stalled generator holds no LRQ entry and blocks no wake producer. **Scalar loads are uniform**: 1 flow = 1 cflow = 1 LRQ entry.
- **Load commit mirrors R1–R3**: per-uop MergeBuffer writeback at the ROB head; parked/failing uops hold the entry open; the load's own fault (or vleff's vl truncation) plays the R2/R3 role (Spike VI_LD leaves vd[0..i-1] dirty at traps).
- **MDP/ordering gates are per-uop** (ss_dep/C_MA with block_ref = the predicted VSQ entry, C_SO, C_ST): the uop's whole cflow generation is held until the gate passes.
- **MergeBuffer unchanged in shape**: one slot per uop, per-element byte bitmap; cflow return beats write their bytes via the reverse bank map; re-issued cflows re-write idempotently; the exec-context call (mask+old_vd) rides the uop-level execute call.

### 7. PSQ entry: single address + UnalignQueue (scalar only; vector unaligned raises)

The PSQ keeps **one address per entry** (XS-style; drops v1's in-entry `paddr2`/`cross`). The UnalignQueue serves **SCALAR cross-page stores only** — **vector unaligned access is unsupported in LSQv2**: a vector element/flow whose address is not naturally aligned to its EEW raises address-misaligned (the LoadUnit/StoreUnit s0 alignment check gains a vector term). This supersedes the F-61 misaligned-vector-flow merge rules (unreachable; deleted at Gate 2) and the F-62 `memory_type2` fix direction.

### 7a. Naming: nsLsElem / psLsElem

nsLsElem (non-scheduling) = the static worst-case credit count reserved at dispatch (XS's `numLsElem` repurposed); psLsElem (post-scheduling) = the actual allocated entry count, known at STA. The E4a payload, admission checks, and free-counter arithmetic switch to these names at Gate 2.

### 8. Vector commit: D-1=B + R1 head-early per-uop drain + R2 drain-then-trap + R3 post-vstart cancel

One ROB entry per vector **instruction** (XS parity), with three companion rules (Spike-grounded; `riscv/v_ext_macros.h` VI_ST_INDEX:1328 / VI_LD:1245 / VI_LDST_FF:1377 write each element immediately, set `vstart` before each access, and never roll back):

- **R1 Head-early per-uop drain** — at the ROB head, each EXECUTED (fault-resolved) uop's VSQ entry retires and its cflows drain immediately in uop order, freeing PSQ credits. This is the liveness mechanism that feeds NSQ/ORB and closes the B-3 deadlock without the 8× ROB cost.
- **R2 Drain-then-trap** — a later uop's fault waits until every older sibling uop's cflows have drained, then traps with `vstart = uop_idx·(VLEN/EEW) + elem`. Memory state at trap is byte-exact Spike: elements < vstart in memory, ≥ vstart not written.
- **R3 Post-vstart cancel** — the fault cancels younger siblings' VSQ entries and undrained cflows pre-drain; re-execution from `vstart` treats uops fully below vstart as no-access no-ops.
- **vstart three-case semantics** — (1) redirect/RAW-nuke: vstart=0 at re-execution by invariant (vstart is set only by a taken trap; R2 computes it at trap time at the head, never speculatively — assertable); (2) trap-resume: vstart IS the R2/R3 mechanism (Spike `VI_ELEMENT_SKIP` shape); (3) interrupt mid-R1-drain: drain-then-interrupt (the interrupt waits for the head's full drain + commit — R2's shape, latency invisible, no interrupt-resume bookkeeping). Squash itself is uop-granular (no ranges to split).
- **STD routing** — STD stays uop-granular (`vstd[uop]` latch); a per-cflow `write_data` loop routes bytes via the STA-computed element→cflow map (on the uop record / VSQ link head); ORB entries carry their own data bytes. **STD-before-STA**: early STD data is temp-stored in an ORB entry (data-only, no line yet) and read out + routed when STA computes the cflows.

An earlier "partial drain at head is unsound" claim was **rejected as wrong**: a head-of-ROB instruction cannot be squashed by younger-path events under I4; its own later-uop fault is the only cancel, which is the ISA-blessed partial-completion case.

### 9. StoreSet/MDP under cflows

Vector stores DO get LFST entries (reversing the no-vector-MDP posture), **CSR-gated** by a custom register controlling whether vector stores get LFST entries. Entries are per-uop (not per-cflow — the SSIT is PC-indexed and per-cflow entries would thrash the 64-entry LFST); vector-load SSIT query/training stays at instruction PC. Correctness remains backstopped by the per-cflow RAW query (Q-1's ruling generalizes); the LFST path is performance-only for vectors.

### 10. aq/rl/FENCE ordering under cflows (grill session 2, 2026-10-04)

- **VSQ-only barrier placeholders** (supersedes ADR 0041's PSQ-slot shape for pure placeholders): FENCE and aq-load anchors occupy ONLY a VSQ entry — no PSQ slot, no free-list credit, never NSQ/ORB. Six companions: `barrier_processed` on the VSQ entry ctrl; the addr-ready frontier holds at `barrier ∧ ¬processed`; the visibility frontier gains the barrier clause (a zero-cflow entry would otherwise be vacuously passed); the drain gate holds/skips on the VSQ flag (a processed barrier retires with its rob_idx — no pop exists); H1's no-op-pop classes lose the barrier class; placeholders are scalar-only (RVV vector memory carries no aq/rl). rl-stores/aq-AMOs keep real PSQ entries.
- **VSQ-id ordering frontiers** (fixes C-5/F-7; dissolves A-4): st_addr_ready, drain, and visibility are VSQ-id prefix pointers published by the parent; `sq_snap` becomes a VSQ id; C_ST/C_SMF/C_MA/AMO-DRAIN arithmetic is `is_not_before(frontier, sq_snap)` over VSQ ids — the age matrix's space.
- **AMO-DRAIN, scope AMO+LR+SC** (G-1 i + G-2 b): the atomic's load half is marked `aq_class` at dispatch (from the frozen `is_atomic`), so the existing C_ST cause holds its PA read until `drain_frontier ≥ sq_snap`. At pass, the forward window is provably empty (subsumes C-1's forwarding half — no self-skip field) and the RMW hook fires exactly once. NC/MMIO atomics fault (C-8) instead of draining. The SQ half is a real PSQ entry (one cflow) holding the frontiers as an ordinary store.
- **Retention package** (G-5/G-6/C-12/C-11): XS's blanket NoSpec+BlockBack is **rejected** (recorded with its per-atomic full-drain cost); v2 keeps per-instruction aq/rl marks + placeholders. The ROB-head aq-disable timing is kept with the delta recorded (younger loads held longer; Q-8 absorbs). A placeholder VSQ entry carries the anchor's rob_idx (an aq-load anchor shares the load's rob_idx — what makes `nonSpecInstReady` routing work). The squash fan-out gains LoadUnit/StoreUnit rows (rsv clear via the rob_idx boundary; redirect-register publisher named). C-6 (SC verdict = `valid ∧ same-line ∧ LR-older`) and C-7 (`sc_eval` armed-intent, polled under `sc_rec.valid ∧ addrValid`) ride along unchanged from Analyzer C.

**The AMO mechanism package** (Analyzer C's C-2/C-3/C-9/C-10, riding under AMO-DRAIN):

- **C-2 RMW hook**: LoadUnit §1.2 gains an internal `amo_old_value(sq_phys_idx, data, size)` call fired at the completing `is_amo_half` cflow's final completion (same once-per-completion discipline as `set_reservation`); StoreUnit keeps an `amo_rec[sq_phys_idx] = {rs2, amo_op, size, old, fired}` written at STD accept and completed by that call, then issues the slot's ONE `write_data` with `f(old, rs2)`. Pair transport: the AMO's `sq_phys_idx` reaches LoadUnit via the Q-5′ dispatch-latched pending table (keyed by `lq_idx`); dispatch allocates the SQ half first and stamps its position into the LQ half's pending record.
- **C-3 single-write discipline**: STD accept for an `is_atomic` slot does NOT call PSQ `write_data`; the RMW result is the slot's only data write (PSQ §3.2's double-write hard assert holds by construction).
- **C-4 retired by R1**: the retire-but-never-`committed` hang is closed by R1's executed-gated per-uop retire (an AMO's VSQ entry retires only when executed — the RMW has landed — so the head drain can never pass an un-`allValid` slot).
- **C-9 misaligned AMO raises**: an AMO/SC whose address is not aligned to its size (2/4/8 B) completes with `FaultInfo(addr_misaligned)` — no fragment split, no second translate.
- **C-10 atomic translate command class**: `translate_req`'s `is_load` becomes a 3-valued command (`ld`/`st`/`atom_w`, XS `TlbCmd.atom_write` parity for non-LR atomics) so store-only pages fault with the store class; owned by the DTLBProbeCL E2 addendum.
- **C-8 NC/MMIO atomics fault** (not executed, no drain wait): the predicate is `¬isCacheable(memory_type)`; the load half completes with the access-fault FaultInfo, the store half takes `write_addr(has_exception=True)` + no-op drain; applies to LR/SC alike.

### 11. Remaining v1 carry-overs closed (grill session 3, 2026-10-04)

- **TLBI: stale-on-entry + epoch** (closes A-20, SG-1/2/3, HD-4/5): stale marks live on LRQ (load cflows) / PSQ+ORB (store cflows) entries — every translated thing is housed; both frontiers hold at stale entries; per-entry re-translation; epoch-stamped translate responses (ADR 0022 tag + epoch) so a re-issue can never consume the pre-invalidation result; `tlbi_sync_comp` = zero stale entries across the three structures. The parked-pass problem dissolves — no unhoused pipeline passes exist.
- **Violation register: class-pending bits** (closes A-21/HD-1): one payload register + RAW/RAR class-pending bits; detectors never drop their own detections; same-class retry dropped only when its window is covered (RAW always — inclusive-squash anchor law; RAR only vs an older-or-equal pending anchor); StoreSet trains per presented payload. ADR 0003's frozen port untouched.
- **Addressed CBOs are real PSQ entries** (closes A-12/HD-3): cbo.zero = a real cflow of zero bytes; clean/flush/inval = real entries with whole-line bitmaps and no data, drain issues the maintenance action; a FENCE and a CBO are never the same VSQ entry — the dual-class encoding dissolves. Addressless ops stay VSQ-only.
- **Scalar misaligned: in-line native, cross-line UnalignQueue** (refines the Q15 note; supersedes v1's `paddr2`): in-line misalignment is one bank-mapped entry (the per-byte map represents it natively); line-crossing = one entry + second PA in the UnalignQueue, drain issues both sides in order; loads symmetric (high-side completion splice at line granularity). The UnalignQueue engages ⟺ line crossing.
- **Store admission: credit edge + NSQ slack** (closes A-6): admission = VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free), credits at the admission edge; the free list can never go negative (psLsElem ≤ nsLsElem).
- **Cflow translate Nack: entry-driven retry** (closes B-7): a Nacked cflow keeps its mark in the PSQ/ORB entry (same machinery as TLBI stale) and drives its own re-translation; the VectorLSQ uop record frees at loop end — the entry is the retry producer.
- **fu_early_complete: entry-deduped compensation** (closes SG-6): one compensating real-complete per early, deduped by the LRQ entry (early_fired bit); fired at final completion or kill; replays don't re-early; NC cflows never probe.
- **Credit-metered sizing** (closes B-11 + D-6): correctness constraints are per-uop bounds only (PSQCredits = PSQ+ORB ≥ MaxFlowNum; LRQ ≥ MaxFlowNum; MB ≥ 8); no instruction-level PSQ constraint (credit metering + NSQ replace it); RAR/RAW are throughput knobs (occupancy ≤ LRQSize), hard rule ≥ 2; XS sizes at VLEN=128 parity, VLEN-tiered above.
- **Parent status publication table** (audit round, Q38; closes the F-7 residuals): rob_head (C_SO wake — a strictly-ordered load completes only when it IS the head) and tlb_walk_done (an epoch/event pulse re-arming stale entries' re-translation, Q30) join the publication table; mb_free_count joins the admission conjunction; **st_data_ready_vec is RETIRED** (its only consumer, the non-strict C_MA single-slot disjunct, is superseded by Q21's per-uop gate — XS's shortcut dropped for the stricter uniform rule).
- **Exec-context call ratified** (B-4's fix, normative): `vec_exec_context(tid, mb_index, vma_mask, old_vd)` fired with `execute_vec_load`; the MB slot gains mask/has_mask; completion counts `[vstart, min(vl,vl_eff)) ∩ mask`.
- **Per-uop create_vec_load** (Q40, ratified as what R1-load implies): uop k's `create_vec_load` fires when uop k's bitmap fills (not the instruction's); the vector scoreboard ready-bit is per-uop-destination; vstart-resume uops below vstart re-issue with no-access semantics.

## Consequences

- Analyzer B's B-1/B-3/B-5/B-6/B-8/B-9/B-11 findings are superseded or re-scoped by this ADR (see plan-set Gate re-sequencing at S3); **B-13 closes by construction** (per-uop queues, no ranges); **A-2 closes** (one retire space); F-61/F-62 are superseded (vector unaligned raises; single-address entries). **Q-2(b)'s marker-bundle rule and the born-`vec_inactive` PSQ convention are superseded** by STA-time cflow allocation (masked-off flows simply never allocate; H1's `vec_inactive` no-op-pop class is deleted with it). **SG-5 closes** (the `non_spec_release` precondition is R1's executed-gate: a VSQ entry retires at the head only when executed — for SC/fence placeholders, "executed" = `barrier_processed`); **SG-7 closes** (no CBO/fence dual-class exists — §11); **SG-8 closes** (§11's credit-metered sizing replaces the identity-as-capacity claim).
- PSQ `write_addr`/forwarding/RAW spec sections are rewritten at cflow granularity; the dual-address store model (v1 carry-over, F-62) is superseded by the scalar-only UnalignQueue.
- **The load side is restructured**: VLQ per-uop (mirrors VSQ), LRQ as the per-cflow physical structure holding every load cflow (scalar-uniform), I12's LRQ==VLQ sizing superseded by an independent throughput knob; VLD-NSQ withdrawn (generation-side backpressure replaces it).
- MergeBuffer stays byte-keyed per-uop (cflow returns write their bytes); the B-4 exec-context fix rides the uop-level execute call.
- `vstart` becomes a first-class architectural state on BOTH sides (R2/R3 + the load mirror), with the three-case semantics; interrupts use drain-then-interrupt.
- The Q-8 ±10% window must be re-baselined after implementation (multi-beat drain, NSQ park latency, ORB swap churn).
- Naming sweep at Gate 2: `numLsElem` → `nsLsElem` (worst-case credits) + `psLsElem` (actual allocated).
- Gate-0 note: this ADR lands **before** the twelve unapplied §8 edits are applied (plan-set §0); the Gate-2 vector edits must be re-authored against the cflow model, not the per-flow PSQ text.

## Rejected alternatives

- **D-1=A (one ROB entry per uop)** — closes the deadlock by construction but costs ≤8× ROB entries and diverges from XS's shared-robIdx.
- **Strict global FIFO cflow drain** — simplest ordering proof, serializes every multi-line scatter.
- **Two-rule forwarding CAM (scalar vs cflow)** — same information, more rules.
- **ORB as credit slack only (no physical entries)** — reduces to a delayed dispatch stall; the IQ entry is as precious as the PSQ.
- **Bounded swap (evict non-visible only)** — rejected in favor of full swap with the frontier carrying all correctness.
- **Vector misaligned via UnalignQueue / F-61 fragment merge** — rejected; vector unaligned raises (scope cut).
- **VLD-NSQ** — withdrawn during the grill; the LRQ's generation-side backpressure replaces it.
- **Whole-instruction-only load commit** — rejected; loads mirror R1–R3 (a head entry held open by a parked uop would block all younger commits).
- **PSQ-slot barrier placeholders (ADR 0041 shape)** — superseded for pure placeholders by VSQ-only entries (no PSQ credit under the free list).
- **PSQ-position ordering frontiers** — superseded by VSQ-id prefix pointers (a position is not an age under the free-list PSQ).
- **AMO-only drain gate / speculative-RMW recompute** — rejected in favor of AMO+LR+SC scope; NC/MMIO drain-gating rejected (fault, per I11).
- **XS blanket NoSpec+BlockBack** — rejected (G-5): deletes the aq/rl information the frozen ports carry, needs ROB/Dispatch machinery, per-atomic drain+refetch cost, blows the Q-8 window.
- **Within-bundle admission subtraction (A-6's fix)** — subsumed by credit-at-edge + NSQ slack.
- **IQ re-issue for cflow translate Nacks** — rejected in favor of entry-driven retry (unifies with TLBI stale; frees the VectorLSQ record).
