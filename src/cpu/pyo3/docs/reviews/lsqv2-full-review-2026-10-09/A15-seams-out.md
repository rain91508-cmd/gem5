# A15 — Self-containment boundary (everything the 15 LSQv2 specs delegate outward, and everything that depends on them) — LSQv2 review 2026-10-09

Reviewer slice: seams **outward**. Read-only. HEAD `720fef444f`, branch `pycpu`. All line numbers below were
re-opened and verified in this session; no number is reused from a previous round.

## Verdict

**Direction 1 is materially better than the 2026-10-08 record claimed and materially worse than the
"resolved" tombstones claim.** The DTLBProbeCL E2 addendum **is** authored at HEAD — I measured it
(`memory_type` 19 lines, `tlb_hint` 28, `tlb_hint_id` 10, `atom_w` 7, `epoch` 26, `xlate_epoch` 2,
`tlb_walk_drain` 6, `DTLBPorts` 12), the `DTLBPorts = 7` census replaces the `≤ 5` bound at
`DTLBProbeCL_SubBlock_Spec.md:41`, and the pre-ADR-0022 tag form survives only as the superseded
left-hand column at `:21` and `:202`. `IQ_Block_Spec §4.6` carries `entry_id`/`mb_index`/`dest_vec_reg`
and the LSQ→IQ write-edge note, and `VectorLsIqSize` is declared at `:52`/`:1278`; ReadOperand carries
the ruled vector operand set (`:84`–`:107`, `§3.5`) and WriteBack carries the `create_vec_load` sink with
the G-15a split (`:62`–`:66`, `:283`, `:626`–`:631`). **But three obligations the 15 specs hand out are not
honoured anywhere**: the DTLBProbeCL in-flight tables are still keyed by the very tag its own §0 says
cannot identify a request; the vector-uop producer the whole E4a contract rests on (V9 = decode+rename)
has zero text in Decode/Rename/Fetch/Frontend/Dispatch; and G-5's dispatch echo has no way to learn the
`(cluster_id, iq_local_id)` it must address at the edge where it fires. **Direction 2 is dominated by a
dangling-authority problem**: ten outside specs still defer to `LSQ_Block_Spec.md`/v1 sub-blocks that
Block §8 declares deleted, while the five v1 files carry **0** occurrences of `LSQv2` and **0** of `0043`,
so nothing on the v1 side tells an implementer they are dead.

## Obligation ledger

| # | Obligation as handed out by the 15 files | Outside owner site (HEAD) | Verdict |
|---|---|---|---|
| 1 | E2 `memory_type` on `translate_result` (`Block:285`, `Block:321`) | `DTLBProbeCL:85`/`:87` | HANDED-OFF-AND-HONOURED |
| 2 | `translate_req.cmd ∈ {ld, st, atom_w}`, C-10 (`Block:295`) | `DTLBProbeCL:25`/`:39`/`:60` | HONoured |
| 3 | `tlb_hint` on both ports + `tlb_hint_id` miss arm (G-6/G-11, `Block:285`, `PSQ:91`) | `DTLBProbeCL:39`/`:89`/`:111`–`:117` | HONoured **at the port level only** — see F-01 |
| 4 | `epoch` stamped on the request, echoed on the response (G-20, `Block:295`) | `DTLBProbeCL:39`/`:88`/`:97` | HONoured |
| 5 | ADR-0022 tag re-spec + `ReqTagW` (`Block:133`) | `DTLBProbeCL:18`–`:21` | HONoured (matches ADR 0022:24 modulo `LQ`→`VLQ`) |
| 6 | `DTLBPorts = 7` census (ADR §15 R3) | `DTLBProbeCL:41`–`:49` | HONoured |
| 7 | `tlb_walk_drain(tid)` name (ADR §17 `g-P4`) | `DTLBProbeCL:147`–`:160` | HONoured (producer = parent, `Parent:99`/`:71`) |
| 8 | Per-**request** translate tracking for a multi-cflow uop (`Block:285`, `StoreUnit:66`, `LoadUnit:124`) | `DTLBProbeCL:97`/`:98`/`:107` | **CONTRADICTED** — F-01 |
| 9 | E3 `memory_type` on `VAProbeReq`/`VAProbePA` (`Block:298` census row) | `DTLBProbeCL:72`–`:73`, declined `:231` | **UNHANDLED** — F-02 |
| 10 | probe-skip `(tag, skip)` input (`LoadUnit:1.2`/`§3.2 #2`, `Block §5.3`) | declined at `DTLBProbeCL:231` | **UNHANDLED** — F-02 |
| 11 | §20 record split → IQ entry fields (`Block:383`) | `IQ:423`–`:425` | HONoured |
| 12 | G-5(i) dispatch echo addressed by `(cluster_id, iq_local_id)` (`Block:301`, `Parent:54`) | `IQ:427`; no carrier on `insert_*` (`Block:280`–`:281`) or `VecLSQUop` (`Block:332`–`:358`) | **HANDED-OFF-BUT-UNMET** — F-03 |
| 13 | G-5(ii) vector execute ports carry the pair (`Block:377`) | `ReadOperand:95` | HONoured |
| 14 | G-17 `VectorLsIqSize` (`Block:181`/`:272`) | `IQ:52`, `IQ:1278` (Configurable, no numeric — registered OPEN in `status.md`) | HONoured in form |
| 15 | G-7 five register operands (`Block:374`–`:377`, `MergeBuffer:47`) | `ReadOperand:84`–`:107`, `ReadOperand:417`–`:447` | HONoured |
| 16 | `execute_vec_store` payload shape, restated by the producer | `ReadOperand:91`–`:92` vs `Block:375`/`StoreUnit:54` | **CONTRADICTED** — F-07 |
| 17 | `old_vd` = the merge template (`MergeBuffer:68`, `Block:335`) | `ReadOperand:103`/`:105`; `Rename:67` | **HANDED-OFF-BUT-UNMET** — F-08 |
| 18 | G-8 `create_vec_load` sink + VLEN value write (`Block:393`, `Parent:70`) | `WriteBack:62`–`:66`, `:557`–`:580`, `:622` | HONoured |
| 19 | G-15a `squashed` (case ii) vs `isSquashed` (case i) (`Block:579`) | `WriteBack:283`, `:631` | HONoured (CONTEXT heading stale — F-13) |
| 20 | VLEN result must reach a `rf_write` port (`WriteBack:968`) | `WriteBack:108` declares `RegDataWidth` | **CONTRADICTED** — F-09 |
| 21 | G-7/G-8 "named owner + blocking batch" in `status.md` + `CONTEXT.md` (ADR:261) | `status.md` Open Issues: 0 entries; `CONTEXT.md:791`–`:792` are the **§14** G-7/G-8 | **UNHANDLED** — F-11 |
| 22 | PSQ reservation at dispatch, `reserve_credits` keyed by `vsq_id` (M2, `Parent:54`/`:112`) | `Dispatch:51`–`:64` carries neither `nsLsElem` nor `VecLSQUop` | **UNHANDLED** — folded into F-04 |
| 23 | `commit_loads`/`commit_stores`/`nonSpecInstReady` producer (`Block:287`–`:288`, G-21, `g-10`) | `Commit:334` defers to the **deleted** `LSQ_Block_Spec §1.13/§3.5`; no Commit interface row | **HANDED-OFF-BUT-UNMET** — F-05 |
| 24 | G-4 squash boundary = `(rob_idx, uop_idx)` (`Block:562`, `Parent:97`) | `ic_squash` payload `Block:289`; `uop_idx` = 0 hits in ROB/Commit/IEWControl/IQ/Dispatch | **UNHANDLED** — F-06 |
| 25 | Vector uop split = decode+rename (V9, `Block:24`; plan-set R7 §0.6) | 0 hits for `uopNum`/`vecMode`/`nsLsElem`/`VLEN` in Decode/Rename/Fetch/Frontend/Dispatch | **UNHANDLED** — F-04 |
| 26 | `bc_free_sq_entries` gate (ADR §19 g-7) | `Rename:200`–`:201`, `:333`–`:334` — gate present verbatim | HONoured (width symbols v1-named, F-15) |
| 27 | `mdu_wakeup`/`mem_deps_ready`, LSQ→IQ replay feedback | `IQ:231`/`:900` mark them ELIMINATED (ADR 0020) | clean — no live outward obligation |
| 28 | Entry free lists | `FreeList_Block_Spec` = physical-register pool; LSQv2's are `LQSupport`-owned; 0 cross-citations | clean |
| 29 | `mdp_wakeup(tid, vsq_ids)` | entirely in-set (`StoreSetCL:39`/`:56`, `Parent:69`, `LRQ:46`) | clean |

**Counts (26 verdict rows; rows 27–29 measured and found to be no live obligation):** HANDED-OFF-AND-HONOURED **14** · HANDED-OFF-BUT-UNMET **3** · UNHANDLED (no owner text) **6** · CONTRADICTED **3**.

## Findings

### F-01 [BLOCKER][C] DTLBProbeCL's in-flight tables are keyed by the tag its own §0 declares non-identifying
- Where: `DTLBProbeCL_SubBlock_Spec.md:97`, `:98`, `:107`, `:122`, `:132` (+ premise `:19`, `:39`; consumers `Block:285`, `StoreUnit_SubBlock_Spec.md:66`, `LoadUnit_SubBlock_Spec.md:124`, `PSQ:91`)
- Quote (`DTLBProbeCL:97`): `` | `state_in_flight[tag]` | dict | In-flight translations: `{vaddr, tid, cmd, epoch, tlb_hint, l1_probed, l1_hit, l1_data}` per tag ``
- Quote (`DTLBProbeCL:19`): "**Amended by ADR §20 G-11 (i) — routing is not identification.** The tag still *routes* a `translate_result` to its consumer, but it does **not** identify the entry the `C_TM` wake matches"
- Quote (`StoreUnit:66`): "`is_frag1` = the cross-line LINE INDEX … a single-line access presents `0`) — `idx` stays **the VSQ id** and is therefore **identical** for a cross-line pair's two requests"
- Why it is a defect: premise 1 — the store side presents `idx = vsq_id` with `is_frag1 = 0` for every single-line access (`StoreUnit:66`, `:117`), and the load side `idx = lq_idx` with `is_frag1` used only as the splice selector (`LoadUnit:124`); a vector uop emits up to `MaxFlowNum` (=16 at parity) cfows under one VSQ/VLQ entry, so **all its `translate_req`s carry one identical tag**. Premise 2 — §3.1 step 1 stores per-request state *by that tag*: `state_in_flight[tag] = {vaddr, tid, cmd, epoch, tlb_hint}`. Inference — the second cflow of one uop overwrites the first's `vaddr`/`epoch`/`tlb_hint`, and `dtlb_resp(tag,…)`/`dcache_va_probe_resp(tag,…)` (`:119`, `:130`) can only answer the surviving entry: one translate is silently destroyed, and `translate_result` (`:85`, one output per tag) mis-attributes a PA. Contradiction — this is exactly the collision ADR §20 G-11 was written for ("two cflows of one vector uop on different pages return indistinguishably"), and the file's own §0 line 19 states the tag cannot identify a request; the ruling added the hint to the **ports** but left the **key** as the tag. Supporting hedge: `:99` `state_next_tag | int | Round-robin tag allocation (if needed)` proposes a block-local tag, which §0 forbids because the same encoding "keys the D-Cache tag and every `translate_result`/`dcache_resp` routing decision" and `idx` must stay the VSQ id for `g-PE`'s swap-invariance.
- Restores: ADR 0043 §20 G-6 (the addendum) + G-11 (i)/(v) — the ruling is faithful at the ports and unapplied at the block's own state.
- Fix direction: key `state_in_flight`/`state_pending_pa` by the request identity `(tlb_hint, tag)` (hint unique per outstanding request on both sides by G-11 (ii)/(iii)), and delete `state_next_tag`; alternatively state the tag-collision resolution rule (merge/queue per tag) with its response-attribution consequence.
- `[gap]` — needs an architect decision on which key owns the in-flight entry; reported UP, not resolved.

### F-02 [MAJOR][A] E3 `memory_type` on the probe ports and the probe-skip port are handed to DTLBProbeCL, which formally declines both
- Where: `DTLBProbeCL_SubBlock_Spec.md:72`, `:73`, `:231` vs `Block:298` (census row) and `Block §5.3`
- Quote (`DTLBProbeCL:72`): `` | `dcache_va_probe_req(tag, vaddr)` | — | Speculative L1 probe with VA (cycle N, no refill) ``
- Quote (`Block:298`): `` `VAProbeReq(tag, vaddr, memory_type)` / `VAProbePA(tag, paddr, memory_type)` — E3 ``
- Quote (`DTLBProbeCL:231`): "Out of §20 G-6's scope lock — declared by a consumer, absent here, not realised by this pass. The `probe-skip decision` port `(tag, skip)` that LoadUnit §1.2/§3.2 #2 drives **to this block** (Block §5.3, the I3 zero-`VAProbeReq` check), and E3's `memory_type` on `VAProbeReq`/`VAProbePA` (Block §3.4). Both are ruled and consumed elsewhere; §20 G-6 names neither, so this file neither realises them nor supersedes them."
- Why it is a defect: Block §3.1 is declared the verbatim port census and `Parent:25` binds the parent to it ("All external ports are the Block §3.1 table verbatim"); DTLBProbeCL is the sole producer of `dcache_va_probe_req`/`dcache_va_probe_pa` (`:68`–`:73`) and the owner of the probe (§0 ADR-0015 bullet). The owner's table has two arguments where the census has three, and the file records the mismatch as an accepted outcome rather than a defect. `grep -c memory_type` on the probe rows = 0. Net effect: the E3 `memory_type` propagation and the I3 zero-probe invariant have a named consumer, a named producer, and no producer contract.
- Restores: ADR 0043 §11/E3 (Block §3.4) + Block §5.3 (probe-skip), both outside G-6's scope lock by the ADR's own wording.
- Fix direction: extend G-6's scope lock to the two probe signals and the `(tag, skip)` input, or move probe-issue out of DTLBProbeCL and name the new owner; either way the §8 entry must become a ruling, not a declination.

### F-03 [BLOCKER][A] G-5's dispatch echo is told to write into an IQ entry it has no way to address, and may not exist
- Where: `LSQv2_Block_Spec.md:301`, `:385`; `LSQv2_LSQParentCL_SubBlock_Spec.md:54`; `IQ_Block_Spec.md:427`; missing on `Block:280`–`:281`, `Block:332`–`:358`
- Quote (`Block:385`): "**the parent's W1 dispatch row must carry `{cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg}` for a vector uop** — the addressing half plus the three values — so the route it fans out to writes them into the IQ entry. Until that row carries them, ADR §20 G-5 (i) is **declared here and wired nowhere**."
- Quote (`Block:280`, the vector insert port): `` | `insert_load` | in | CalleeIfcCL | `(seqnum, tid, pc, strictly_ordered, is_atomic, mem_size, is_lr, is_data_prefetch, dest_phys_reg, is_signed, is_acquire, sq_idx, force_virt, rob_idx, alloc_no, dispatch_slot, sre_id)` **plus the vector payload `VecLSQUop`** ``
- Why it is a defect: W1 fires at the **dispatch** edge (`Parent:54`, `Parent:74` W18a "on each accepted insert"). G-5(ii) adds `cluster_id`/`iq_local_id` to the **vector execute** ports (`Block:377`), i.e. one or more cycles *later*, at issue — so the pair the echo needs is only guaranteed to exist on an edge that happens after the write. I grepped every candidate carrier into the dispatch edge: `insert_load`/`insert_store` (`Block:280`–`:281`) — no `cluster_id`; `VecLSQUop` in full (`Block:332`–`:358`, 18 fields) — no `cluster_id`; `Dispatch`'s `lsq_insert_load`/`lsq_insert_store` (`Dispatch:51`–`:54`) — no `cluster_id`. `IQ:427` states only that the pair "the LSQ's **scalar** execute ports already carry" reaches the entry, which is an *issue*-time statement, and adds the second unknown: the IQ's per-entry state is keyed by the instruction object/seqnum (`IQ:414`, `IQ:472` `state_seqnum_cam[SeqNumWidth → {cluster_id, cluster_iq_idx}]`) and `grep -c uopNum IQ_Block_Spec.md` = 0, so nothing in the owner declares whether a `uopNum`-way split occupies one entry or `uopNum` entries.
- Restores: ADR 0043 §20 G-5 (i) and the record-split bullet `ADR:238` ("the uop's own entry — the LSQ already addresses it by the `iq_local_id`/`cluster_id` every execute port carries") — whose premise is true only of the execute ports.
- Fix direction: either add `cluster_id`/`iq_local_id` to the vector `insert_*` payload (and to `VecLSQUop`), or move the write edge to the execute accept where the pair is already carried, and state in `IQ_Block_Spec §4.6` whether the entry is per-instruction or per-uop (if per-instruction the three per-uop fields need a different home, which §20 G-5 rejected).
- `[gap]` — the choice is a design decision (which edge owns the write, and IQ entry granularity); reported UP, not resolved.

### F-04 [BLOCKER][A] The vector-uop producer the entire E4a contract consumes is named but not authored in any owner spec
- Where: `LSQv2_Block_Spec.md:24`, `:332`–`:358`, `:363`, `:542`, `:550`; `LSQv2_TestbenchInjection_Spec.md:65`; owners `Decode_Block_Spec.md:369`, `Rename_Block_Spec.md`, `Fetch_Block_Spec.md`, `Dispatch_Block_Spec.md`
- Quote (`Block:24`): "**Vector uop split belongs to decode+rename (V9); the LSQ consumes VLEN-sized uops and owns the flows inside them** — and their runtime coalescing into cflows (ADR 0043 §1). `uopNum` uops per instruction (§2.1…"
- Quote (`Decode:369`): "**Description:** Decode does not perform micro-op expansion (happens in Fetch) or serialization handling (happens in Rename). Both pass through unchanged."
- Measured absence (grep run: `for f in Fetch Decode Rename Frontend Dispatch; do grep -c <token> $f; done` over `block_spec_cl/`): `uopNum` 0/0/0/0/0, `vecMode` 0×5, `nsLsElem` 0×5, `VLEN` 0×5, `uop` (word) 0×5, `vsetvl`/`vtype`/`vstart`/`LMUL`/`SEW`/`EEW` 0×4. Also `grep -c uopNum IQ_Block_Spec.md` = 0.
- Why it is a defect: the 15 files hand out, in the same paragraph, the split rule (`uopNum` per `Block:157`), per-uop `nsLsElem` (I15 / `Block:363`), `field_idx` per uop for SEGMENT (`Block:339`, `VectorLSQ:126`), the instruction-level `vl`/`vstart` **decode-time CSR snapshot** (`Block:335`, G-13) and `vma`/`vta`/`fof`/`sext` (`Block:346`–`:348`) — and the owner side states the opposite for at least the expansion site (`Decode:369` disclaims it; `Fetch` carries no vector text). The plan-set admits this: `2026-10-02-plan-set-lsq-v2.md:295` "The decode/rename work is **required but not an LSQ-v2 file change**; it tracks as a coordinated batch". Supersession check before calling the plan a defect: nothing in §12–§20 re-assigns the split, so the delegation stands and the owner is empty. `TestbenchInjection:65` confirms the LSQ is currently tested only against a stub that "emits the decode-side split itself".
- Restores: ADR 0043 Consequences (V9) + plan-set R7 §0.6.
- Fix direction: name the producing block and give it the contract — `uopNum` formula, the `VecLSQUop` field list, the per-uop `nsLsElem` derivation, the CSR snapshot point, and the `field_idx`/`chunk_idx` assignment — as a row in `Decode`/`Rename`/`Dispatch`, or move V9 into the LSQ's own input contract and re-open the ruling.
- `[gap]` — an architect decision about block ownership; reported UP, not resolved. What an implementer must otherwise invent: all five of those derivations.

### F-05 [MAJOR][C] The LSQ's three frozen Commit-side inputs have no producer in Commit's own spec; the only statement names a deleted file
- Where: `LSQv2_Block_Spec.md:287`–`:288`, `:308`, `:574`, `LSQv2_LSQParentCL_SubBlock_Spec.md:153`, `:168`, `:265`, `:275`; owner `Commit_Block_Spec.md:334`
- Quote (`Commit:334`): "`nonSpecInstReady`→`non_spec_release`, never by `commit_stores` (LSQ_Block_Spec §1.13/§3.5)."
- Measured: `grep -rn 'non_spec_release|commit_stores|commit_loads' block_spec_cl/*.md | grep -v ^LSQv2_` returns exactly that one line plus the **v1** `LSQ_Block_Spec.md:67`–`:77` rows. `Commit_Block_Spec.md`'s interface sections (`§1`) contain no Commit→LSQ call row for any of the three.
- Why it is a defect: the LSQv2 set declares all three as external in-ports and pins them to v1 semantics ("`violation_ack`/`ic_squash`/`nonSpecInstReady` semantics unchanged", `Block:308`), and two ruled mechanisms bottom out on them: ADR §19 `g-10` makes `nonSpecInstReady` the resolver that fires `set_barrier_processed` (`Parent:275`, `VSQ:39`), and §20 **G-21**'s "FREE/DEALLOC follows RETIRE" rests on the rob-keyed retire walk driven by `commit_stores` (`Parent:67` W12). The only producer text lives in `LSQ_Block_Spec.md`, which `Block:638` declares "**deleted** — replaced by this spec", so the pointer is dangling in both directions: Commit never learns it must call, and a reader following Commit's citation lands on a deleted authority.
- Restores: ADR 0043 §13 R5 / §19 g-10 / §20 G-21 (all read through these ports).
- Fix direction: add the three Commit→LSQ callee calls to `Commit_Block_Spec §1` with payload and cadence, and repoint `Commit:334` at `LSQv2_Block_Spec §3.1`/`Parent §3.3` instead of the deleted v1 sections.

### F-06 [MAJOR][A] G-4's squash boundary pair `(rob_idx, uop_idx)` has no producer: the port that carries it has no `uop_idx` field, and no outside spec mentions one
- Where: `LSQv2_Block_Spec.md:289`, `:562`, `LSQv2_LSQParentCL_SubBlock_Spec.md:36`, `:97`, `:119`–`:131`; owners `IEWControl_Block_Spec.md:34`–`:37`, `:523`; `Block:296` (`violation_signal`)
- Quote (`Block:289`): `` | `ic_squash` | in | CalleeIfcCL | `(squashed_num, tid=0, boundary_pos=None)` | 1/cycle | ``
- Quote (`Block:562`): "**The boundary this port hands down is the architectural pair `(rob_idx, uop_idx)` — one boundary key for the whole fan-out.**"
- Measured: `grep -c 'uop_idx'` over every non-LSQv2 `block_spec_cl/*.md` = 5 in `ReadOperand` (its restatement of the execute payload) and **0 everywhere else** — ROB, Commit, IEWControl, IEW, IQ, Dispatch, Rename all carry none. `IEWControl:523` lists the squash bundle as `ic_squash`, `ic_squash_seqnum`, `ic_squash_rob_idx`, `ic_squash_sre_id`: a rob_idx (instruction-granular under D-1=B) and an SRE id, no uop ordinal.
- Why it is a defect: the LSQ's own out-port that originates a sibling-selective redirect also has no uop half — `Block:296`: `` `violation_signal` … `(tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind)` `` — so a RAW nuke raised by the LSQ leaves with the uop ordinal it holds, and the squash that comes back on `ic_squash` cannot restate it. Inference: the pair the whole §3.2 fan-out keys on (`Parent:119`–`:131`, "a `rob_idx`-only read has no producer and is a hard raise") is constructible only when the TB injects it (`TestbenchInjection:64`–`:65`), never in the integrated core. That converts G-4's fix into a block-test-only fix.
- Restores: ADR 0043 §20 G-4 (BLK-5).
- Fix direction: add the uop ordinal to `ic_squash`'s payload and to `violation_signal`'s, and state in ROB/Commit/IEWControl which structure owns the boundary uop's ordinal (the ROB cannot, under D-1=B); or scope G-4 to the LSQ-internal view and rule that external squashes are always instruction-granular (which must then be written down, because §3.2's rows currently forbid a `rob_idx`-only read).

### F-07 [MAJOR][B] ReadOperand restates the ruled `execute_vec_store` payload without `field_idx`/`chunk_idx`, which Block and StoreUnit call uncomputable without
- Where: `ReadOperand_Block_Spec.md:84`–`:93` vs `LSQv2_Block_Spec.md:375`, `:377`; `LSQv2_StoreUnit_SubBlock_Spec.md:54`; `LSQv2_LSQParentCL_SubBlock_Spec.md:55`
- Quote (`ReadOperand:91`–`:92`): ```execute_vec_store(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN],
                  vma_mask[VLEN], vecMode, eew, nf, vl, vstart, nsLsElem, cluster_id, iq_local_id)```
- Quote (`Block:375`): `` | `execute_vec_store` | in | CalleeIfcCL | `(…, nsLsElem, **field_idx, chunk_idx**, cluster_id, iq_local_id)` | `VStoreAddrPorts`/cycle | ``
- Why it is a defect: `ReadOperand:84` introduces the block above as "**The ruled payload shapes** (Block §3.5(a) E4a — the same field spellings LoadUnit §1.1, StoreUnit §1.1, VectorLSQ §1.1 and the parent's W2 carry)", asserting identity with a row that has two more fields; `StoreUnit:54` is the consumer and does carry them, and `Block:377` gives the reason — "**without them the Vector-STA cannot address a SEGMENT store's field group or an INDEXED-with-chunking store's chunk, so the SEGMENT/INDEXED store address is uncomputable at the only stage that computes it**". ADR §20 M4 also enumerates `(…, nsLsElem, field_idx, chunk_idx)` for both ports (`ADR:226`). This is a restatement drift in the file G-7 made the normative producer of the vector payload. (In-set twin, for the consolidator: `Parent:55`'s W2 rendering of `execute_vec_store` drops the same two fields.)
- Restores: ADR 0043 §20 M4 + G-7.
- Fix direction: make the two restatements copy `Block §3.5(a)`'s row exactly, and add the standing rule that a port payload is quoted, not paraphrased, by the producer.

### F-08 [MAJOR][A] `old_vd` is handed to ReadOperand with a source that cannot hold the value MergeBuffer merges against
- Where: `ReadOperand_Block_Spec.md:103`, `:105`; consumers `LSQv2_MergeBuffer_SubBlock_Spec.md:47`, `:68`; `LSQv2_Block_Spec.md:335`; owner `Rename_Block_Spec.md:67`
- Quote (`ReadOperand:103`): `` | `old_vd` | `VLEN` | RO → LSQ | **Pre-write value of the uop's destination vector register `dest_vec_reg`** — the template the MergeBuffer assembles against (`vma`/`vta`/`< vstart`, MergeBuffer §3.2 #2) ``
- Quote (`Rename:67`): "**`prev_phys_reg` removed from `rename_to_iew` (ADR 0005 + review 2026-07-05):** `prev_phys_reg` is no longer forwarded to IEW. … Rename still computes `(newPhys, prevPhys)` internally to derive `allocated_new = (newPhys != prevPhys)`, but discards `prevPhys` after the comparison."
- Why it is a defect: `dest_vec_reg` is the **newly allocated** physical register — it arrives on the frozen insert port as `dest_phys_reg` (`Block:280`) and is the same value MergeBuffer is told to write back (`WriteBack:64` "the uop's ONE destination vector physical register"). Under renaming the old architectural `vd` lives in the previous mapping, `prev_phys_reg`, which the owner states is discarded and not forwarded. Inference: a Phase-A read of `dest_vec_reg` returns a free-list register's residue, not the undisturbed template; and `MergeBuffer:68` uses it as exactly that ("Undisturbed-byte source"), with `ADR:266`/§15 R2 re-committing it on the zero-participation path. So the merge/`vma`/tail/`vstart` semantics are fed by a value whose producer cannot produce it.
- Restores: ADR 0043 §1 B-6/Q39 operand-delivery ruling (the gather/scatter enabler) + §15 R2.
- Fix direction: define `old_vd`'s source as the uop's `vd` **source** mapping — either add the vector destination's `prev_phys_reg` to the execute hand-off (requires reversing `Rename:67` for the `Vec` class) or read the architectural old value from the source list and state which `srcRegSpecs` entry it is.

### F-09 [MAJOR][B] WriteBack declares `rf_write_data` at `RegDataWidth` while its own parameter table says VLEN sizes it — the G-8 value write is one beat short
- Where: `WriteBack_Block_Spec.md:108` vs `:968`, `:65`, `:562`; consumer `LSQv2_Block_Spec.md:153` (`VLEN` = 128), `PhysRegFile_Block_Spec.md:57`
- Quote (`WriteBack:108`): `` | `rf_write_data[class][WritePorts[class]]` | Σ_c (WritePorts[class] × RegDataWidth) | Result data per (class, port) pair (…or — on the vector path — from `create_vec_load.data`, which is `VLEN` bits and routes to `class = VecReg`, §1.2; ADR 0043 §20 G-8) | ``
- Quote (`WriteBack:968`): `` | `VLEN` | — (ISA/config vector register width, LSQv2 Block §2) | Vector register width in **bits** — sizes `create_vec_load.data` (§1.2) and therefore `rf_write_data[VecReg]` (§1.5) | ``
- Why it is a defect: the same interface is given two widths in one file, and the narrower one is what an implementer wires (the width column is the normative cell; `RegDataWidth` is declared unvalued at `:958`). The consumer side pushes one full value through it: `:562` `result_data: [{valid: 1, data: c.data}]  # VLEN bits — the whole write`. PhysRegFile's write port is per-class `DataWidth[class]` with `VecDataWidth` 512–2048 (`PhysRegFile:57`, `:424`), so the receiving end is wide; the sending wire is declared at a scalar width. The seam ADR §20 G-8 exists to close — "the VLEN load result reaches no `rf_write`" (`ADR:261`) — is closed in control flow and left unresolved in width.
- Restores: ADR 0043 §20 G-8; also ADR 0010 per-class write ports.
- Fix direction: make §1.5's width column `DataWidth[class]`/`MaxDataWidth` per PhysRegFile §2.2 (or state `RegDataWidth` as the per-class symbol), and add the cross-check that `WritePorts[VecReg] × value width` admits a `VLEN` beat.

### F-10 [MAJOR][C] Outside specs still defer LSQ authority to files Block §8 declares deleted — including the two G-7/G-8 owner files
- Where: `ReadOperand_Block_Spec.md:4`, `:74`, `:449`; `WriteBack_Block_Spec.md:7`, `:51`, `:624`; `Dispatch_Block_Spec.md:6`, `:47`; `IEW_Block_Spec.md:6`, `:125`, `:185`, `:283`, `:390`; `FUPool:4`; `IQ:6`; `IEWControl:6`; `PhysRegFile:5`; `MemDepUnit:5`; and the deletion rows `LSQv2_Block_Spec.md:638`–`:642`
- Quote (`ReadOperand:74`): "Authoritative LSQ-side timing is [LSQ_Block_Spec.md](LSQ_Block_Spec.md) §4.1."
- Quote (`WriteBack:624`): "> Authoritative timing is LSQ §4.1. The IEW summary previously omitted the `DTLB_HIT_CYCLES` component — WriteBack defers to LSQ §4.1 for memory result timing."
- Quote (`Block:638`): `` | `LSQ_Block_Spec.md` | **deleted** — replaced by this spec | ``
- Why it is a defect: the two files that ADR §20 G-7/G-8 made the LSQv2 set's named outward owners both route their memory-timing authority to a spec the set retires, and `Dispatch:47` routes the LSQ consumer contract there too ("the LSQ is the consumer (see [LSQ_Block_Spec.md] §3)"). The v1 §4.1 has no cflow, merge-buffer, replay or `create_vec_load` timing at all, so a v2-timing reader is sent to a document that cannot answer. Evidence rule 3 respected: I also grepped the alternative spellings — `LSQv2_Block_Spec`, `LSQv2 §` — in these files: `ReadOperand` 1 hit (`:779`, a `VLEN` parameter note), `WriteBack` 3 (`:63`, `:108`, `:968`), `Dispatch`/`IEW`/`FUPool`/`IQ`/`PhysRegFile` 0.
- Restores: ADR 0043 §20 G-7/G-8's homes (the owner files are supposed to be current), and Block §8's disposition.
- Fix direction: repoint every live deferral above at `LSQv2_Block_Spec` §4 / `LSQv2_LSQParentCL` §1.2b, and keep the v1 links only inside "superseded" prose.

### F-11 [MINOR][A] G-7/G-8's required registration — "a named owner and a blocking batch in `status.md`, `CONTEXT.md`" — does not exist on either surface
- Where: `status.md` `## Open Issues / TODOs` (section starts `:2643`); `status.md:17`; `superpowers/o3_execute/CONTEXT.md:791`–`:792`; ADR `:261`
- Quote (`ADR:261`): "**RULED:** both are registered with a **named owner and a blocking batch** in `status.md`, `CONTEXT.md` and this ADR's homes list, **and authored in a dedicated pass before Batch-1**. Recording them as bare ADR debt lines with no owner is **rejected** — that is the pattern every review just faulted. **Homes:** … status.md (**two new Open Issues**)."
- Measured: `grep -n 'ReadOperand' status.md` → lines 17, 2571, 2572 only; none is an Open Issues entry. The Open Issues list (25 items enumerated from `:2643`) contains no ReadOperand or WriteBack item, and `grep -rn 'dedicated pass' status.md CONTEXT.md` → 0 hits (the phrase exists only in the ADR). `CONTEXT.md:791`–`:792` use the ids `G-7`/`G-8` for the **§14** rulings (the `tlb_walk_done` split; `promoted()` folds into visibility), so the ids that would register the §20 pair are already occupied by a different mechanism — the very case-collision class ADR §20 line 232 ruled about, in a new instance.
- Why it is a defect (minor, not major): the *content* half of the ruling did land (F-07/F-08 notwithstanding), so no implementer is blocked; what is unmet is the registration half, which is the only mechanism the ruling gave for tracking the "authored in a dedicated pass before Batch-1" gate. An implementer reading the status surfaces today would find the pair recorded solely as past-tense prose in the header blurb (`status.md:17`).
- Restores: ADR 0043 §20 G-7/G-8.
- Fix direction: either add the two Open Issues rows (owner + batch) or, if the pass is genuinely complete, record the closure where the ruling's own homes list points — `status.md` — rather than only in the header sentence.

### F-12 [MINOR][C] The supersession of the v1 LSQ set is one-directional: the five v1 files carry no marker at all
- Where: `LSQv2_Block_Spec.md:638`–`:642` (the only statement), and the v1 files themselves
- Measured (grep run over `block_spec_cl/`): `LSQ_Block_Spec.md` `LSQv2`=0 `0043`=0; `LQCoreCL_SubBlock_Spec.md` 0/0; `SQStoreCL_SubBlock_Spec.md` 0/0; `LSQParentCL_SubBlock_Spec.md` 0/0; `StoreSetCL_SubBlock_Spec.md` 0/0. Each still opens with `> **Parent spec:** [LSQ_Block_Spec.md]…` (`LQCoreCL:4`, `SQStoreCL:4`, `LSQParentCL:4`, `StoreSetCL:4`) with no retirement banner.
- Why it is a defect: BRIEF blind-spot 4 verified at HEAD. A reader who lands on a v1 file — through F-10's live deferrals, through `block_spec_cl/` directory order, or through a code comment — has no signal on that page that it is superseded, and the five files are mutually self-citing.
- Fix direction: a one-line status banner at the top of each v1 file pointing at its v2 successor row in `Block §8` (banner text is the owning pass's job, not mine).

### F-13 [NIT][E] CONTEXT.md's term heading still asserts the superseded G-15 form
- Where: `superpowers/o3_execute/CONTEXT.md:911`
- Quote: "**`create_vec_load.squashed` covers both skips (ADR §20 G-15)**:" — the body immediately after corrects it: "**(G-15a NARROWED it:** `squashed` carries the **below-`vstart` case only** …"
- Why it is a defect: the heading is the skimmable term; `WriteBack:283`/`Block:579` both state the narrowed split. Low impact, but it is the registration surface for the ruling and its first line says the opposite of the ruling.
- Fix direction: retitle to the G-15a form.

### F-14 [NIT][E] `DTLBProbeCL` keeps a round-robin tag allocator "if needed" that its §0 forbids
- Where: `DTLBProbeCL_SubBlock_Spec.md:99`, vs `:18` and `Block:133`
- Quote (`DTLBProbeCL:99`): `` | `state_next_tag` | int | Round-robin tag allocation (if needed) | ``
- Why it is a defect: §0 pins `tag` to the requester-supplied ADR-0022 field with `idx` = the queue entry id, and `g-PE`'s swap-invariance depends on it; "if needed" is a hedge that leaves the block's tag ownership undecided and is one of the two keys available for F-01's fix. Evidence: 1 occurrence, no other mention.
- Fix direction: delete it, or rule it as the F-01 key and state the request/response remapping.

### F-15 [NIT][B] `bc_free_sq_entries` keeps v1 width symbols for a quantity §19 g-7 recomputed over v2 pools
- Where: `Rename_Block_Spec.md:200`–`:201`, `:333`–`:334`; producer `LSQv2_Block_Spec.md:305`, `LSQv2_LSQParentCL_SubBlock_Spec.md:94`
- Quote (`Rename:201`): `` | `bc_free_sq_entries[MaxThreads]` | log2(SQSize+1) | IEW | Free store queue entries | ``
- Quote (`Block:305`): "fills `bc_free_lq_entries[tid]`, `bc_free_sq_entries[tid] = min(VSQ-free, floor(free_credits / 2))` (**RULED, ADR §19 `g-7`** …)"
- Why it is a defect: the gate itself is faithfully present (`Rename:334`: `if inst.isStore/atomic and bc_free_sq_entries[tid] <= 0: break`), but the field is sized from `SQSize`, a v1 symbol the v2 set replaces with `VSQSize`/`PSQSize + ORBSize`; the ruled value is a min over both, so the width claim is unresolvable from Rename. Numerically the parity value (min(128, 40) = 40) fits `log2(64+1)`, so this is a naming/derivability defect, not a truncation.
- Fix direction: restate the width in v2 symbols and name the owning width row (`Block §2.1`).

## Checked and clean

- **DTLBProbeCL E2 addendum is authored and present at HEAD** — this refutes the "never written" claim. Per-identifier line counts (`grep -c` on `DTLBProbeCL_SubBlock_Spec.md`): `memory_type` 19, `tlb_hint` 28, `tlb_hint_id` 10, `atom_w` 7, `epoch` 26, `xlate_epoch` 2, `tlb_walk_drain` 6, `DTLBPorts` 12, `ReqTagW` 7, `is_frag1` 9, `cmd` 15. `DTLBPorts = 7` with the 3+2+1+1 census at `:41`–`:49`; the `≤ 5` bound occurs only as the superseded left column (`:41`, `:176`, `:205`) — `grep -n -E 'DTLBPorts *(=|≤|<=) *5'` returns only those. All five `is_load` lines are "retired in favour of `cmd`" statements (`:25`, `:39`, `:188`, `:200`, `:201`), never a live field. `translate_result` is eight fields at `:85` and matches `Block:285` verbatim in name and order; `translate_req` at `:39` matches `Block:295`. ADR-0022 respected: `ReqTagW = IdxW(max(VLQSize, VSQSize)) + 2` (`:18`) = `Block:133` = ADR 0022:24 modulo the v2 renames. ADR-0039 respected: `fault` is a `FaultInfo` descriptor on both `dtlb_resp` (`:66`) and `translate_result` (`:85`), and `force_virt` rides the request (`:39`).
- **`IQ_Block_Spec §4.6` carries the record split** — `entry_id` (`:423`), `mb_index` (`:424`), `dest_vec_reg` (`:425`) and the LSQ→IQ write-edge note (`:427`), which cites `Block §3.1`'s `iq_dispatch_echo` row — and that row **does exist** (`Block:301`), so IQ:427 is not a phantom citation. `VectorLsIqSize` is declared at `IQ:52` and `IQ:1278` as "an interface the LSQ REQUIRES of the IQ", matching G-17's homes.
- **WriteBack's G-8 sink is real, not a stub**: the `create_vec_load` row `:63`, `dest_vec_reg`/`data`/`vl_new` rows `:64`–`:66`, the `resp.is_vec` branch `:557`–`:580`, the timing row `:622`, the parameter row `:980`, and the three-class write/skip table `:626`–`:631`. The G-15a split is stated correctly and matches `Block:579` and `MergeBuffer`; both fields exist distinctly in the pending-queue record (`:282`–`:283`).
- **G-7's operand set is authored** at `ReadOperand:84`–`:107` and `§3.5` (`:417`–`:447`), with the unmasked `vma_mask = all-ones` producer contract matching `ADR:249` (a) and `MergeBuffer:47`, the "replay does not re-read" rule matching `Block`, and the Phase-A/`rf_read` port statement matching `PhysRegFile §1`.
- **No live LSQ→IQ replay obligation survives**: `IQ:229`/`:231`/`:900` mark `rescheduleMemInst`/`replayMemInst`/`retryMemInst`/`blockMemInst`/`deferMemInst` ELIMINATED (ADR 0020), and the LSQv2 set correctly declares none. Same for `mdu_wakeup`/`mem_deps_ready` (`IQ:429`).
- **`mdp_wakeup` never crosses the seam**: all three sites are in-set (`StoreSetCL:39`/`:56`, `Parent:69`, `LRQ:46`) and uniformly spell the payload `vsq_ids` per `ADR:234`; `grep -rn 'mdp_wakeup|mdu_wakeup'` over non-LSQv2 `block_spec_cl/*.md` returns only the v1-legacy `mdu_wakeup` lines already marked eliminated.
- **Free-list ownership does not collide**: `FreeList_Block_Spec.md:12` is the physical-register pool for Rename/Commit; LSQv2's entry free lists are `LQSupport`-owned with `free_width` restated as a drain rate (`Block:225`, `:242`); `grep -rn 'FreeList_Block_Spec' LSQv2_*.md` = 0, so no cross-dependency exists in either direction.
- **Scoreboard needs nothing new for E4b**: `Scoreboard:20` `setReg(phys_reg)` is per-dest over the flat index and the `Vec` class is in the same vector (`:60`), so the per-uop-destination ready-bit `Parent:70`/`Block:300` requires no owner text — the "vector-scoreboard variant" wording is a calling convention, not a missing interface. (Verified; nothing to file.)
- **g-7's Rename gate is present verbatim** (`Rename:333`–`:334`), exactly as `ADR:213` quotes it — only the width symbol is stale (F-15).
- **ADR supersession discipline observed for this slice**: I checked `## Status` lines and the 0020/0022/0028/0030/0033/0039/0041/0042 chain before treating any older ADR as live; ADR 0030 (`Accepted`) fires `eff_addr` FUPool→WriteBack, and the LSQv2 set's position is stated and self-consistent — `StoreUnit:112` "the LSQ does not compute the EA — the AddressCalcFU does, v1 rule" with `StoreUnit:15` sourcing STA from the AddressCalcFU through IQ issue — so there is no live LSQ←FUPool effaddr edge for the 15 files to hand out. `grep -rn 'fu_complete' LSQv2_*.md` = 0 confirms the set never consumes the FUPool completion bundle, which is why I do not file an effaddr-seam finding.

## Not covered / out of reach

- **In-set consistency (axes B/D within the 15 files)** — not my slice; I opened outside files only where an LSQv2 obligation pointed at them, and report in-set twins (e.g. `Parent:55`'s W2 payload) only as cross-references for the consolidator.
- **The two CL interface questions F-01/F-03 raise** were judged against the CL discipline (a handed-off obligation must be a callable/attributable datum at the edge where it is consumed), but I did **not** model or elaborate any component, ran no simulation, and ran no test.
- **`cl_checker`, `transport_census.py` and `homes_dependent_census.py` were not run** — the BRIEF assigns GATE 3 to another reviewer; my absence claims are all grep-measured and quoted instead.
- **Code was not read.** `pymtl3/o3/*.py` was not consulted for any claim above; per the spec-first rule every finding is a spec-level seam statement.
- **`top_spec/` audited only by grep**, not read: `HW_Friendly_O3_Architecture_Spec.md:1543`–`:1544` (`lsq_commit_load_seqnum`/`lsq_commit_store_seqnum`) and `:2217` (`mdu_non_spec_ready_notify`) show the top-level wiring still names the v1 Commit→LSQ seqnum pair and an MDU-side non-spec notify; I did not attempt a full reconciliation of the O3CoreCL composition against `Parent §1.2b`, so F-05's "no producer" is scoped to `Commit_Block_Spec`/`IEWControl`/`ROB` and the top spec is flagged for whoever owns composition.
- **`block_spec_gem5/`, `block_testplan/`, and the xiangshan references** were not reviewed.
- **`IEW_Block_Spec.md` and `O3_Execution_Spec.md` internals** were grepped for v1-LSQ citations and counted (5 and 1) but their sections were not read line by line; the citations are quoted in F-10 and their content not adjudicated.
- **Width resolution for `bc_free_sq_entries` (F-15)** was checked for truncation at parity only; I did not evaluate it at `MinimalLsqV2Config`.
