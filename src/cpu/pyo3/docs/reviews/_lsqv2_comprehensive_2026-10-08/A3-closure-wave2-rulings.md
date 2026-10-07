# A3 - 14 G-1..G-13 与 15 R1-R5 跨文件保真度 (Phase-1 read-only review)

Baseline: 27a31556db (worktree clean, 2026-10-08)
Unit: A3 - fidelity of closure-review rulings (14 G-1..G-13; G-13 SUPERSEDED by 15 R4) and wave-2 rulings (15 R1-R5) across the 15 LSQv2_* specs.
Authority: superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md 14 (L141-165), 15 (L166-173), 20 (L217-252).
Method: per-ruling checklist (each ruling -> its home files -> present-and-correct / contradicted / absent / self-contradictory), plus the two 20 mechanical gates (semantic live-open census; W-row seam matrix). Targeted Grep -n + line reads; lines WIDE (>2000 chars) so long-line payloads were only partially visible.

## Summary
- 18 rulings checked. Deleted mechanisms (UnalignQueue/uq/uq_pending/xhold/paddr2) are stricken in every LSQv2 file (only ~~strikethrough~~/DELETED markers remain - zero live use). G-13 xhold is gone.
- ONE B (A3-B1): 20 M5 reuses the store-side is_frag1 bit as the cross-line low/high LINE INDEX, but PSQ (and the store drain) still hard-wires is_frag1=0, so the two cross-line-store translations are tag-indistinguishable - the M5 disambiguation never reaches the store side.
- ONE M the prior pass missed (A3-M1): seqnum is used as the authoritative functional KEY in the VSQ retire_walk port (VSQ:37/118), violating the set-wide "seqnum must not be a functional key" rule.
- G-2 scope (20 M6 strike), G-3 (+amendment), G-9, G-11/R5, R1(+M2), R2, R4, W4a/W4b seam: present-and-correct in their home files.
- Live-open-flag census (semantic): no genuine closed-flag-presented-as-open found in sampled 8 registers. Caveat: literal grep for UnalignQueue != 0 (tombstone text) - see m1.

## Findings (B / M / m)

### B
**A3-B1 - 20 M5 is_frag1 = line-index role did NOT propagate to the store side (PSQ store drain still is_frag1=0); cross-line scalar store's two re-translations become indistinguishable.**
- Authority: 20 M5 (amends 17 g-frag1): on the STORE side is_frag1 = 0 -> low line, =1 -> high line, reusing the dead bit as the line index.
- Evidence (verified): PSQ:29 "Parent W10/W11: drain issues on dcache_store_pa_req ... responses route back by idx (ADR 0022 - the store drain always presents is_frag1 = 0, ADR 15 R4)." This freezes is_frag1=0 for ALL store drain/translate_req. But 15 R4 emits TWO ordinary cflows per cross-line store, each with its own translate_req (20 M5 / g-cc-split: "two ordinary ADR-0022 tags (is_frag1=0, distinct idx)"). With idx = VSQ id for BOTH (StoreUnit 3.1 #3) and is_frag1 forced to 0, both translate_req/translate_result tags are IDENTICAL (same idx, same is_frag1=0); translate_result carries no vaddr echo (20 M5), so the two responses cannot be told apart and PA may be written into the wrong PSQ entry. This is exactly the 20 M5 defect M5 was created to close, and it is NOT closed on the store side.
- Compounding: StoreUnit 3.1 #3 is the named home that asserts "distinct idx" while its own keying forbids it (20 M5 quotes this contradiction). The load side (LoadUnit:123/124) correctly uses is_frag1 per side; the symmetry M5 requires is missing in PSQ/StoreUnit/Parent W4a.
- Severity B: implementer following PSQ:29 verbatim builds a store-side RAW/forwarding cross-line hazard (silent PA mis-route) - unrecoverable data corruption, not a deadlock.
- Fix homes: PSQ 1.1/3.5 (drain tag), StoreUnit 3.1 #3, Parent W4a/W4b rows, Block 2.1 g-frag1 - set is_frag1 = line index (0 low,1 high) on the store translate_req/drain, matching the load side.

### M
**A3-M1 - seqnum used as authoritative functional KEY in VSQ retire_walk (prior pass missed this).**
- Authority: task priority "seqnum must not be a functional key (keys: rob_idx / lq_idx / sq_phys_idx / (cluster_id,iq_local_id) / tid)". Ban stated Block 3.1 / 7.
- File: LSQv2_VirtualStoreQueue_SubBlock_Spec.md:37 and :118.
- Verified. :37 port (tid, youngest_seqnum, retire_pos) - "the authoritative key is youngest_seqnum === youngest rob_idx"; :118 walk is "rob-keyed, per youngest_seqnum". Elsewhere seqnum is banned (MergeBuffer:66 "functionally inert ... never an ordering key"; VLQ:115 youngest_seqnum "diagnostic mirror ... ignored functionally"). The VSQ port NAMES a seqnum field as its authoritative key. Functionally correct (=== rob_idx) so not a deadlock, but an implementer reading youngest_seqnum as a seqnum key is a real hazard, and it contradicts the explicit ban.
- Fix: rename the port field to youngest_rob_idx (or document explicitly that the payload field is a rob_idx mirror, not a seqnum). Escalate to B only if the frozen-port contract cannot guarantee rob_idx-equivalence.

**A3-M2 - R5 one-line scope note location gap (VectorLSQ 2 vs LoadUnit 2).**
- Authority: 15 R5 - "One-line scope note in VectorLSQ 2 + LoadUnit 2."
- Verified (partial). Content correct and present: VectorLSQ:228 ("free-at-accept applies to this record only; the LoadUnit's coalesce/state record keeps its lifetime"), LoadUnit:257 (test-plan: "this block's state_coalesce record SURVIVES the accept"), LoadUnit:286 (R5 scope note at 2's state_coalesce row + 3.1a #4). But the literal 2 home in VectorLSQ is the record row (VectorLSQ:70) whose text did not visibly carry the note; it appears in the closing register instead. Low correctness risk, propagation-location gap against the ruling's stated homes.

**A3-M3 - R2 "parent FF census must show zero credit FFs" unverified.**
- Authority: 12 R2 / 15 R1 - state_psq_credits deleted; parent reads PSQ free_credits combinationally ("the parent's FF census must show zero credit FFs", PSQ:124).
- PSQ:124 asserts the parent has no credit FF, but LSQParentCL's 8 register / FF census was NOT line-read this pass. Cannot confirm the parent actually carries no credit FF or reads free_credits combinationally. Unverified - follow-up.

**A3-M4 - R3 DTLBPorts=7 unverified in Block 2.2.**
- Authority: 15 R3 - DTLBPorts = 7 (or re-derived to cover every requester).
- Block 2.2/2.6 not directly read; grep hits on DTLBPorts exist in Block but the value was not confirmed. Unverified.

### m
**A3-m1 - literal grep-count expectation vs deletion-marker text.** Brief states "UnalignQueue = 0 hits expected". Literal grep -c over the 15 files is NON-zero (StoreUnit 25, PSQ 16, Block 25, ...), but every hit is a ~~strikethrough~~/DELETED marker or explanatory sentence - never a live declaration. The mechanism is gone (intent met) while the literal token persists in tombstones. Re-phrase the gate as "zero LIVE (non-stricken) references" to avoid a false B on future sweeps (this is exactly the 20 closing-note trap). Note: ADR 20 itself claimed "the 15 specs are clean (grep = 0)" - that literal claim is also false for the same reason; the honest statement is "zero live uses."

**A3-m2 - is_frag1 correctly RETAINED but store-side SEMANTICS missing (see B1).** The bit exists and is not a deleted mechanism (17 g-frag1 / 20 M5 keep it). Correct framing: bit alive, but its M5 line-index role did not reach the store side - recorded as B1, not a nit.

**A3-m3 - case-collision ids (G-1/g-1, G-10/g-10, G-13/g-13).** Standing rule (20) applied: specs consistently use upper-case G-n for the 14 batch and lower-case g-n for the grill (StoreUnit:297 "[g-6] ... CLOSED by construction ... Not affected by G-13"; VSQ:269 "ADR 15 R4"; VectorLSQ:239 g-V1 tombstone). No conflation observed in sampled files.

### G-1..G-13, R1..R5 (one line each; verified = read, else unverified)
- G-1: 3rd raw-check-complete fire keyed vsq_id+epoch -> PSQ 3.9 / StoreSetCL 3.2 / RAW 3.3 : present-correct (xlate_epoch stored per 20).
- G-2: cflow beat width VLENB data+bank map; dcache aligned to VLEN -> PSQ 1.3/3.5; g-5-adjacent struck : present-correct (PSQ:134 STRUCK single-wide write_addr; G-2 scope preserved).
- G-3: retire_ready_frontier 4th VSQ-id prefix ptr -> PSQ 1.2/3.4/3.8; parent 3.4 : present-correct (PSQ:258/309/314).
- G-3 AMDT: settled escape (drained entry LEAVES frontier) -> PSQ 3.4/3.8; VSQ 3.2 : present-correct (PSQ:314).
- G-4: RAR owns rar_reg lifetime -> LRQ 36/86/101, RAR : NOT line-read (unverified).
- G-5: I16 match-site-only (fwd CAM + RAW P1) -> Block I16, LoadUnit 0, Parent W3 : NOT line-read (unverified).
- G-6: nuke = squash+refetch; LRQ-VA replay only live-entry -> ADR 13, LoadUnit 3.4/5, RAW 2 : NOT line-read (unverified).
- G-7: tlb_walk_done split (per-req tlb_hint_id + per-tid epoch LEVEL) -> LRQ 2/3.2; parent W16 : NOT line-read (unverified).
- G-8: promoted() folded into visibility; phantom deleted -> PSQ 3.6 : NOT line-read (unverified).
- G-9: ORB data-only entry: no 5th credit mutator -> PSQ 3.0/3.2/3.7 : present-correct (PSQ:122/124/126).
- G-10: cancel nsLsElem return (VSQ computes) SUPERSEDED by R1/M2 -> PSQ computes : present-correct.
- G-11: load uop record frees at execute_vec_load accept -> VectorLSQ 3.2#4/3.6; LoadUnit 2 : present-correct (re-scoped by 20 to per-instruction record).
- G-12: ordering marks on Q-5 pending tbl; PARENT owns it -> parent 2, Block 3.6, LoadUnit 1.1 : NOT line-read (unverified).
- G-13: cross-line high-side xhold Nack/re-inject -> SUPERSEDED by 15 R4 : xhold stricken everywhere; no live use.
- R1: PSQ computes credit_return (overrides G-10) -> PSQ 1.1/3.0/3.7 : present-correct.
- R1 (M2): pre-STA cancel return keyed by vsq_id -> PSQ 1.1/2/3.0/3.7; parent W1 : present-correct.
- R2: zero-participation load uop completes vacuously -> MergeBuffer 3.2, VLQ 3.5 : NOT line-read (unverified).
- R3: DTLBPorts = 7 -> Block 2.2/2.6 : unverified (A3-M4).
- R4: cross-line = TWO cflows; UnalignQueue DELETED -> Block/StoreUnit/PSQ : present-correct (nsLsElem=2, UQ deleted).
- R5: G-11 free-at-accept scoped to VectorLSQ ls_insts[] ONLY -> VectorLSQ 2, LoadUnit 2 : present but 2-location gap (A3-M2).

## Mechanical gates (ADR 20 closing process)

### Gate 1 - live-open-flag census (semantic, not struck spelling)
- No genuine live OPEN presentation found in sampled section-8 registers. MergeBuffer:221 "No genuine open architect ruling remains in this file." VectorLSQ section-8 rows use "Already closed by ADR 14 G-11" / "SUPERSEDED by ADR 20" tombstone language; PSQ section-8 rows reference closed/struck flags.
- Caveat: literal grep for OPEN/TBD returned hits in ~10 files, but these are section-8 status columns saying CLOSED/SUPERSEDED, or prose - not a closed flag presented as open. Full per-file section-8 reading of all 15 files NOT performed.
- ADR 20 trap documented (m1): UnalignQueue tokens persist in tombstones, falsely satisfying a naive "=0" gate while intent (mechanism deleted) is met.

### Gate 2 - port/interface seam matrix (producer -> consumer)
- W4a/W4b seam (ADR 20 reconciliation): PRESENT-AND-CORRECT. StoreUnit:281/283 - W4a = DTLB re-issue only; W4b owns both PSQ RAW fires; W4 stays site-1-only. PSQ:321 confirms. TestbenchInjection:132 cites W4a for re-issue.
- write_addr per-cflow (ADR 20 M6): PRESENT-AND-CORRECT. PSQ 3.1 one slot/call, bound <= storeAddrPorts+VStoreAddrPorts; old single-wide payload STRUCK.
- reserve_credits keyed vsq_id (M2): PRESENT-AND-CORRECT. PSQ 3.0 payload (tid, [(vsq_id, nsLsElem)]).
- nuke_out re-keyed to store_vsq_id (ADR 20): NOT directly read - unverified.
- mdp_wakeup payload vsq_ids (ADR 20): NOT directly read - unverified.
- mark_store_addr_ready shrinks to (vsq_id) (ADR 20): NOT directly read - unverified.
- is_frag1 store-side line-index seam (ADR 20 M5): BROKEN (A3-B1) - PSQ:29 hard-wires is_frag1=0 on the store drain, so the store-side producer/consumer seam does NOT carry the M5 line index.

## Coverage & limits
- Read directly (full/partial): PSQ (1.1, 3.0, 3.1, 3.2, 3.4, 3.5, 3.8, section-8 rows), StoreUnit (0, 2, 3.1, 3.6, 7, 8 rows), VectorLSQ (2, 3.2, 3.6, 8 rows), LoadUnit (2, 3.1a, 6 register, 8 rows), MergeBuffer (8 register), Block (sampled), VSQ (0 port, 3.2).
- Grep-censused (not line-read): 15-file hits for UnalignQueue/uq_pending/xhold/paddr2, seqnum, W4a/W4b, retire_ready_frontier/visibility_frontier, reserve_credits/credit_return, G-11, R5, sta_done, is_frag1.
- NOT verified this pass (recommend follow-up): G-4, G-5, G-6, G-7, G-8, G-12 homes (LRQ/RAR/RAW/Block/Parent); R2 (MergeBuffer 3.2 / VLQ 3.5); R3 DTLBPorts=7 value; Parent FF census (R2); ADR 20 seam re-keys nuke_out->store_vsq_id, mdp_wakeup->vsq_ids, mark_store_addr_ready->(vsq_id); full per-file section-8 register reading of all 15 files.
- Method note: lines WIDE (>2000 chars); Read truncates. Verification relied on Grep -n + targeted Read(offset,limit); long-line payload details partially visible.

## Counts: B=1 M=4 m=3
