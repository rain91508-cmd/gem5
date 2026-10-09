# R2 — parent-tier review: LSQv2 Block spec · LSQParentCL · LQSupport · TestbenchInjection

**Panel.** R2 of six (read-only). Scope: the parent tier only — `LSQv2_Block_Spec.md` (779 ln), `LSQv2_LSQParentCL_SubBlock_Spec.md` (297), `LSQv2_LQSupport_SubBlock_Spec.md` (166), `LSQv2_TestbenchInjection_Spec.md` (177) — reviewed for consistency, clarity, self-containment, logical coherence, and faithful application of ADR 0043 §12–§20 at their named homes. Sibling specs (PSQ/VSQ/VLQ/LRQ/RAR/RAW/…) were read **only as the other side of a seam**.

**Method.** Every §2 sizing identity recomputed at every named tier (parity, `MinimalLsqV2Config`, VLEN=256, VLEN=512); the parent's 28-row W-register cross-walked against each callee's own declared signature; every publication/frontier fact checked for a single producer and evaluability; ADR §12–§20 read and adjudicated against the text. Line numbers re-derived from content (WSL grep).

**Corpus state.** HEAD at `27a31556db` + the three `origin/pycpu` commits, with the 2026-10-08 five-review response applied. **Verified already-fixed at HEAD, not re-reported:** L9's `has_mask`×3 in Block (all three sites now `has_exec_context` with the ADR §20 deletion note — Block:56/:179/:402); the 12 mis-cites of `§15 R3` (Block now carries the correct `ADR:164` form at :212/:248 and the phantom `PSQ §3.1a` cite is gone from M1's homes); `ORBSize`'s "holds at every tier" claim (struck at Block:176/:196/:205/:232/:245); `ORBSize ≥ MaxFlowNum` at the minimal tier; `stale_epoch`'s store-side scope (`[g-P10]` struck at all three sites). **New live defects found: 13** (2 F1, 6 F2, 5 C1).

---

### F1-1 · The squash boundary pair has no named producer for its expansion into `alloc_pos` / the VSQ id
- **Severity:** F1
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:119` (preamble), `:122` (orders 2/3), `:128` (orders 7b/8/8b), `:135` (order 1), `:33`–`:46` (§1.2a mesh — no VSQ row); corroborating: `LSQv2_VirtualLoadQueue_SubBlock_Spec.md:21`/`:36`/`:107`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:140`
- **Quote** (parent:119):
  > **Boundary key and squash key — one statement for the WHOLE fan-out …** The boundary `ic_squash` hands this table is the architectural pair **`(rob_idx, uop_idx)`** … It is **one** boundary key; each row's squash key is **that boundary expanded once into the child's own key space** — never an independent claim of granularity, and never the `rob_idx` half alone
- **Defect:** The preamble promises an expansion and never names its mechanism, producer, or state. Six orders need a *resolved* key, not the pair: order 1 needs the boundary uop's VLQ **`alloc_pos`**; orders **2, 3, 7b, 8, 8b** need the boundary uop's **VSQ id** (`cancel_after(tid, boundary_vsq_id)`, `redirect_clean(tid, boundary_vsq_id)`, `squash(squashed_sq_idx, tid)`, `free_store(tid, vsq_id)`). The parent holds **no** VLQ-position state and **no** store-side pair→id table — its only per-uop record, `state_pending_lq`, is **load-only** ("one live record per in-flight load uop", parent:98) — and §1.2a's mesh, which the file calls "every cross-child read goes through the parent", contains **no VSQ row at all**, so the parent has no declared read path to any VSQ id. The VLQ assigns the resolution to the parent ("**The expansion is the PARENT's, at the fan-out edge; this structure performs no pair→position resolution of its own**", VLQ:21/§107), while the parent's own **W21** row bars the one candidate structure from being a lookup surface ("**no consumer performs a `(rob_idx, uop_idx)` lookup on the table**", parent:81). The store side *does* export `vsq_id_of(rob_idx, uop_idx)` (VSQ §1.3) — **cited by no parent row**. Each child therefore names the parent, the parent names nobody, and the two escape hatches are mutually exclusive.
- **Why it matters:** The whole squash fan-out is unwired: an implementer must invent a resolver or add parent state the parent explicitly disclaims, and a wrong guess mis-cancels (over-kill or under-kill) — the exact defect class ADR §20 G-4 was ruled to close. The load panel reported the order-1 half; from the parent side the defect is larger, because the five store-side/keyed orders have the same hole and `vsq_id_of` sits available-but-uncited.
- **Fix:** Name the resolver in §3.2's preamble. Either (a) the parent latches a `(rob_idx, uop_idx) → (alloc_pos, vsq_id)` map at the W1/W18a dispatch edge (a new §2 state row + a §1.2a mesh row for the VSQ half), or (b) orders 2/3/7b/8/8b cite `vsq_id_of` and order 1 is served by a declared parent-side scan of `state_pending_lq` — and W21's "not a read surface" clause must be re-scoped to name which read is forbidden (the issue-path echo) versus which is required (the squash boundary). Add the missing VSQ mesh row either way.

### F1-2 · LQSupport's "ONE invariant" for credits vs the free lists is arithmetically false
- **Severity:** F1
- **Where:** `LSQv2_LQSupport_SubBlock_Spec.md:43`–`:47` (the invariant), `:34`, `:153` (`test_psq_orb_freelist.py`), `:158` (§7); contradicted by `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:146` and `LSQv2_Block_Spec.md:64`
- **Quote** (LQSupport:43–:45):
  > the credit counter and the free lists are related by the **dynamic conservation form**, asserted **after every event** (admission reserve, STA release, entry alloc, drain free, cancel return):
  > > **`credits == psq_free_list.free_entries + orb_free_list.free_entries`**
- **Defect:** At the **admission reserve** event — the first event the sentence lists — the equality fails. `reserve_credits(−nsLsElem)` decrements `free_credits` at dispatch while **no free-list slot moves** (PSQ entries are allocated from the free list at STA, one per cflow: Block:64, PSQ:16), so for the entire dispatch→STA window `credits = PSQSize + ORBSize − Σ nsLsElem` while the free lists still total `PSQSize + ORBSize`. It fails a second time, in the opposite direction, for ORB **data-only** entries, which take an ORB free-list slot with no credit decrement — and the PSQ states exactly that: "**`free_credits` therefore never conserves against ORB *data-only* occupancy**" (PSQ:146). Two files thus assert and deny the same relation, and the parts library — which owns neither structure — is the one declaring it. `free_entries` is also not a declared symbol in this file (§1.1 declares `free_slot_cnt` / `valid_count`).
- **Why it matters:** This is presented as the set's only machine-checkable credit/free-list relation (H25/PT-H25, "ONE spelling" at §1.1a/§6/§7), required to hold "after every event", and it is the assertion the TB's `test_psq_orb_freelist.py` and the §4 #4 counter must drive. As written, **no correct implementation can pass it** — while the leak direction it exists to police (an over-counted counter) is a different inequality the equality does catch only when no reservation is outstanding. A checkable invariant that is false on the happy path is worse than no invariant: it trains implementers to relax the assert.
- **Fix:** Restate with the missing terms — `credits == psq_free_list.free_entries + orb_free_list.free_entries − Σ nsLsElem_resv (outstanding, pre-STA) − (ORB data-only slots)` — or split it into an equality that holds **only** when no reservation is outstanding plus the capacity corollary, and reconcile the text with PSQ:146. Declare `free_entries` as this library's `valid_count`. The TB row (`LSQv2_TestbenchInjection_Spec.md:153`'s cross-cite of "the ONE dynamic conservation invariant, in §1.1a's spelling") inherits the fix.

### F2-1 · `execute_vec_store` loses `field_idx` / `chunk_idx` in the parent's W2 and in the TB stub
- **Severity:** F2
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:55` (W2) and `:266` (`test_wrow_census.py`); `LSQv2_TestbenchInjection_Spec.md:67`; required by `LSQv2_Block_Spec.md:375` (port row) and `:377`
- **Quote** (Block:375):
  > | `execute_vec_store` | in | CalleeIfcCL | `(tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand[≤VLEN], vma_mask[VLEN], vecMode, eew, nf, vl, vstart, nsLsElem, **field_idx, chunk_idx**, cluster_id, iq_local_id)`
- **Defect:** Block §3.5(a) requires `field_idx` and `chunk_idx` on `execute_vec_store`, with a stated reason ("without them the Vector-STA cannot address a SEGMENT store's field group or an INDEXED-with-chunking store's chunk, so the SEGMENT/INDEXED store address is uncomputable at the only stage that computes it"). The parent's W2 — the row that routes that port's payload — writes the shape group and the addressing pair but **omits both fields** (parent:55), and its own `test_wrow_census.py` row enumerates the payload it expects (shape + `cluster_id`/`iq_local_id`, "on **both** vector execute ports", parent:266) without them, so the census guard would pass on the short payload. The TB stub's `execute_vec_store` call (TB:67) is short by the same two fields, so the harness **cannot supply them** and every SEGMENT/INDEXED store vector test is unconstructable.
- **Why it matters:** Two of the four addressing modes are uncomputable at Vector-STA, and the spec's own instrument for catching payload drift (the W-row census) is blind to exactly this one because it was written from the parent's row rather than from Block's port row.
- **Fix:** Add `field_idx, chunk_idx` to parent W2's `execute_vec_store` payload and to `test_wrow_census.py`'s field asserts; add them to TB §3's stub call. (Block:377 also leaves the *load* side's carrier for these two fields explicitly "reported, not settled" — that open question should be homed with an owner, not left inside a normative note.)

### F2-2 · TestbenchInjection still asserts the pre-G-10 `level ≠ stale_epoch` re-arm rule
- **Severity:** F2
- **Where:** `LSQv2_TestbenchInjection_Spec.md:124` and `:125`
- **Quote** (TB:125):
  > **`stale_epoch_sample`** (`tlb_walk_done`'s epoch level per cycle — the M4/G-7(ii) form: a stale entry re-arms on `≠`, so a test can assert no re-arm without a walk-drain event)
- **Defect:** ADR §20 **G-10** ruled the load-side re-arm fires **ON THE MARK** and that "**the epoch compare is removed from the wake condition entirely**" — a compare-based re-arm is the bug (a `tlbi_inv` with no outstanding walk produces no walk-drain event, the level never moves, and `tlbi_sync_comp` never asserts). The TB states the struck rule twice: at TB:124 ("the stale re-arm is 're-arms iff the published level ≠ its latched `stale_epoch`'") and in the `stale_epoch_sample` gloss above, which describes the sampler's purpose as proving the `≠` behaviour. The parent's own test obligation carries the corrected form ("a stale entry re-arms ON THE MARK (`≠` is not in the wake condition)", parent:261) and Block §6.7:566/+§7:586 state it too. The TB's carried-ruling header lists M2/M4/M5/M6/G-20 but not G-10, which is why the row was never re-scoped.
- **Why it matters:** This is a harness file describing a DUT rule the real path cannot produce — an implementer reading the TB as the harness contract would write the responder/sampler against a wake condition that no consumer may use, and `test_responder_memtype.py`'s counter row would arbitrate the wrong behaviour.
- **Fix:** Re-scope TB:124 and TB:125 to the G-10 form (level = generation tag carried on the re-issue; re-arm on the mark; the sampler exists to prove the tag is honoured, not the compare), and add G-10 to this file's carried-rulings header.

### F2-3 · `ls_insts_free` has no publication row and no mesh read surface in the parent
- **Severity:** F2
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:113` (the term in the load admission conjunction), `:159`–`:171` (the publication table), `:33`–`:46` (§1.2a mesh), `:257` (`test_insert_routing.py`); defined at `LSQv2_Block_Spec.md:64`/`:183`/`:364`/`:542`
- **Quote** (parent:113):
  > - **load uop:** VLQ-free ∧ MergeBuffer-slot-free ∧ `ls_insts_free` (`mb_free_count` is part of the admission conjunction — Block §3.5(a) #2; **`ls_insts_free` is the third term — Block §0 I1** …)
- **Defect:** The parent's §3.4 intro claims "**the F-7 orphan inputs all have a publisher now**" (parent:155), and the table publishes `mb_free_count` (parent:171) — the *other* term of the same load conjunction — with its producer named (MergeBuffer). `ls_insts_free` appears nowhere in the publication table and has **no §1.2a mesh row**, so the third term of a conjunction the parent itself evaluates has no declared producer path (VectorLSQ owns the table, per `LSQv2_VectorLSQ_SubBlock_Spec.md:100`, and is not a parent mesh reader). Its own value is fine (Block:183 defines `depth`, and the term is evaluable); what is missing is the transport.
- **Why it matters:** This is the F-7 orphan class recurring one tier below the fix: the admission gate cannot be wired from the parent's declared read surface, and §7 sweep (e)'s "zero orphans in either direction" cannot be evaluated for this term.
- **Fix:** Add `ls_insts_free` to the publication table (producer: VectorLSQ) and a §1.2a mesh row for the read, exactly as `mb_free_count` has; assert both in `test_insert_routing.py`.

### F2-4 · The parent's `st_addr_ready_frontier` consumer column re-routes `C_ST` / `C_SMF` / AMO-DRAIN onto `st_addr_ready`
- **Severity:** F2
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:163` (publication-table row), `:38` (mesh row); contradicted by `LSQv2_Block_Spec.md:80` (I17) and `:404` (§3.6's per-frontier split)
- **Quote** (parent:163):
  > | `st_addr_ready_frontier` | **the per-uop MDP/ordering gate** (`C_MA`, … — LRQ §3.2), the `C_ST`/`C_SMF`/AMO-DRAIN sites, StoreSet's strict gate (StoreSet §3.5 …), and RAW §1.3 as a **diagnostic read only** | …
- **Defect:** Block §0 I17 and §3.6 assign the operands explicitly: `C_MA` → `st_addr_ready` (plus "**`C_ST`'s residual address-visible half**"); **`C_ST`/AMO-DRAIN → `drain`**; **`C_SMF` → `drain ∨ visibility`** (Block:80, :404). The parent's row lists `C_ST`/`C_SMF`/AMO-DRAIN as consumers of `st_addr_ready_frontier` **with no qualifier**, and its mesh row repeats the list (parent:38). The dropped qualifier is load-bearing: I17's own text states the reason the split exists — "a `C_SMF`/AMO-DRAIN reader routed through `st_addr_ready` would clear its wait up to 3 cycles (RAW P0–P3) early; **that is exactly the divergence this split removes**" (Block:80). The parent's `drain_frontier` row separately lists the same three sites (parent:164), so the table names both frontiers for one gate and disambiguates neither.
- **Why it matters:** The publication table is the surface §7 sweep (e) cross-walks and the one an implementer reads to wire a gate's operand; a bare attribution here re-creates the mis-routing BLK-01 was ruled to strike, in the file that publishes the pointer.
- **Fix:** Restore Block §3.6's qualifier verbatim — `C_ST`'s *residual address-visible half* on `st_addr_ready`, with the AMO-DRAIN gate and `C_SMF`'s first disjunct named on the `drain` row and the second disjunct on the `visibility` row — in both parent:163 and parent:38.

### F2-5 · Block §0 I1's admission conjunction is not scoped to vector stores, but the scalar path and `bc_free_sq_entries`' contract depend on that scoping
- **Severity:** F2
- **Where:** `LSQv2_Block_Spec.md:64` (I1's *Check* line); `LSQv2_LSQParentCL_SubBlock_Spec.md:109` (scalar row), `:196` (rule 3), `:274` (`g-7` contract); reconciling note at `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:140`
- **Quote** (Block:64):
  > *Check:* admission is `VSQ-free ∧ (NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)` at the same edge (no within-bundle subtraction window) — **the second conjunct is the 2026-10-07 head-priority ruling**
- **Defect:** Read literally as the general admission rule, this three-term conjunction applies to **scalar** stores too — a scalar store would stall while the NSQ head is unfit. The parent's scalar row states the opposite ("a `free_credits` reading below `nsLsElem` stalls the scalar IQ path (the NSQ is vector-only)", parent:109), and the parent's `bc_free_sq_entries` contract — "**`== 0` ⟺ `rdy()` refuses one more scalar store**" (parent:274) — is only satisfiable if the scalar path has no NSQ term. The only text that scopes the conjunction to the vector-store form is a parenthetical inside the **PSQ** spec ("a scalar store needs no NSQ disjunct because it never parks", PSQ:140); neither Block nor the parent says so where the rule is stated.
- **Why it matters:** An implementer wiring `rdy()` from Block §0 I1 (the file that calls itself the single source) adds a head-priority stall to scalar stores that (a) the parent's scalar row and §3.6 rule 1 do not implement and (b) that breaks the backward-bus contract Rename relies on. The scoping is load-bearing and lives one tier away from the rule.
- **Fix:** Scope Block:64's *Check* line to the vector-store form ("for a vector store; a scalar store takes the two-term `VSQ-free ∧ credits ≥ nsLsElem`"), and cite it from the parent's scalar row and §3.6 rule 1 so the two homes name each other.

### F2-6 · LQSupport's false claim that the parent's W6a carries the struck `k ≤ LoadPorts` bound, and Block §7 still tests against it
- **Severity:** F2
- **Where:** `LSQv2_LQSupport_SubBlock_Spec.md:35`; `LSQv2_Block_Spec.md:591` (§7's R3 obligation); the correct form is at `LSQv2_LSQParentCL_SubBlock_Spec.md:60` and `LSQv2_Block_Spec.md:224`
- **Quote** (LQSupport:35):
  > The superseded "`k ≤ LoadPorts`" wording that ADR §12 R3 / LRQ §1.1 / **the parent's W6a** carry is **the `LoadPorts`-scalar-instance case only** … and is **superseded as the binding bound**
- **Defect:** The parent's W6a carries the **ruled** bound (`k ≤ MaxFlowNum (g-1/g-P6 RULED, ADR §16)`, parent:60), so the attribution is false at HEAD — and LQSupport:35 immediately instructs "**Witness rows (read them before changing any width): this §1.1 row, §3.5's consumer-stage bound, and Block §2.3's `FlowIssueRate` row**", so a future editor is sent to look for text that is not there. Separately, Block §7's Gate-2 R3 obligation still writes the struck scalar-instance bound as the test's subject: "the multi-generator case (`free_count ≥ k`, k = cflows generating this cycle ≤ **`LoadPorts`**) never trips the hard raise on a legal stream" (Block:591) — `g-1`/`g-P6` ruled the generation width `MaxFlowNum`, and LQSupport §3.5:118 states the LRQ's atomic `do_allocate(k)` must accept a maximal uop's whole set.
- **Why it matters:** The width's two homes disagree about which is binding, and the Block-level test obligation would pass a stream that a legal maximal-uop generation edge (k up to 16) fails.
- **Fix:** Correct LQSupport:35's witness list to the parent W6a's actual `MaxFlowNum` form, and re-derive Block:591's R3 obligation against `k ≤ MaxFlowNum` (the ruled generation width), keeping `LoadPorts` as the scalar-instance case only.

### C1-1 · Parent W21's `Block:383` citation is anchor drift
- **Severity:** C1
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:81` (W21)
- **Quote:** "**THE CARRIER IS THE PORT, NOT THE TABLE (Block:383 — `g-L15`'s ruling):** the `(rob_idx, uop_idx) → lq_idx` resolution and the `mb_index` echo are delivered to the coalesce stage on the **`execute_vec_load` payload**"
- **Defect:** `Block:383` is §3.5(a)'s "(d) The dispatch echo" paragraph. The `g-L15` carrier ruling lives at Block:380–:381 (`mb_index`/`lq_idx` ride the port), Block:389 (the H10/PT-H10 note recording the ruling) and Block:408 (§3.6's bullet).
- **Why it matters:** The set's own rule is that a citation which does not carry its quoted text is itself a finding (response §0's anchor-drift note); this one sends a reader to the wrong paragraph in the section that owns the ruling.
- **Fix:** Cite `Block §3.5(a)`'s `g-L15` bullet (Block:380–381) + the H10 note (Block:389) instead of the bare line number.

### C1-2 · Parent §3.7's heading duplicates a flag id
- **Severity:** C1
- **Where:** `LSQv2_LSQParentCL_SubBlock_Spec.md:201`
- **Quote:** "## 3.7 The Q-5′ dispatch-latched pending table (parent-owned — ADR §14 G-12; closes MC-12/PAR-1/**PAR-1**/LOD-6)"
- **Defect:** `PAR-1` twice; the second occurrence is presumably `PAR-1/LOD-6/PT-H9`'s other id (PT-H9 appears in the body at :203).
- **Fix:** One id per occurrence.

### C1-3 · The TB's `write_addr` probe shape is written as a list, the spelling §20 M6 struck
- **Severity:** C1
- **Where:** `LSQv2_TestbenchInjection_Spec.md:125`
- **Quote:** "its shape is the per-cflow §20 M6 form — `(tid, vsq_id, nsLsElem, slot: [(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc)])`, **one slot per call**"
- **Defect:** `slot: [(…)]` is the superseded whole-cflow-set list spelling; §20 M6 ruled `slot: (…)` — one tuple, one cflow — and the same sentence says so. The authoritative form is at parent:58 and `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.1.
- **Fix:** Write `slot: (…)` in the TB row.

### C1-4 · The TB's `redirect(boundary, rob_idx, tid=0)` carries two boundary parameters with no stated relation
- **Severity:** C1
- **Where:** `LSQv2_TestbenchInjection_Spec.md:104`
- **Quote:** "`redirect(boundary, rob_idx, tid=0)` — drive Block §3.1's frozen `ic_squash(squashed_num, tid=0, boundary_pos=None)` (**1/cycle**). `boundary` is expressed in the DUT's own terms: the **`rob_idx` boundary** and the **uop granularity** (`(rob_idx, uop_idx)` when a specific sibling uop is the boundary …)"
- **Defect:** The signature names two boundary-carrying parameters; the prose explains only `boundary` (which is itself already a pair). It is unclear whether `rob_idx` is redundant, the instruction-level half of the pair, or a separate field of the frozen port — and the parent's own restatement of the API (parent:119) repeats the same ambiguous form.
- **Fix:** State which frozen-port field each argument maps to (`squashed_num := boundary`), or drop the redundant one.

### C1-5 · LQSupport's invariant uses an undeclared symbol and an unexpanded abbreviation
- **Severity:** C1
- **Where:** `LSQv2_LQSupport_SubBlock_Spec.md:45`, `:9`, `:19`, `:141`
- **Quote:** "> **`credits == psq_free_list.free_entries + orb_free_list.free_entries`**"
- **Defect:** `free_entries` is not a declared symbol in this spec (§1.1 declares `free_slot_cnt` and `valid_count`; the FreeList's structure table at :77–:79 uses `state_free_list`/`state_fl_count`). `XS` is used throughout without expansion (the header names it only as a path prefix, "XS `LoadQueueData.scala`"), in a file that explicitly claims to make "NO self-containment claim" but still must resolve its own terms. (Also relevant to F1-2, where the same symbol is load-bearing.)
- **Fix:** Spell the invariant's operand as this library's own `valid_count` (or declare `free_entries := valid_count`), and expand `XS` once at first use.

---

## Severity tally

| Severity | Count |
|---|---|
| **F1** (blocks faithful implementation / logical hole) | **2** |
| **F2** (major clarity/consistency) | **6** |
| **C1** (minor/hygiene) | **5** |
| **Total** | **13** |

**F1:** F1-1 squash boundary pair has no named producer for its `alloc_pos`/VSQ-id expansion · F1-2 LQSupport's credit-vs-free-list equality is arithmetically false
**F2:** F2-1 `execute_vec_store` drops `field_idx`/`chunk_idx` (parent W2 + TB stub) · F2-2 TB keeps the pre-G-10 `level ≠ stale_epoch` re-arm · F2-3 `ls_insts_free` has no publication row or mesh read · F2-4 parent's `st_addr_ready` consumer column re-routes `C_ST`/`C_SMF`/AMO-DRAIN · F2-5 Block I1's admission conjunction unscoped for scalar stores · F2-6 LQSupport's false `W6a`-carries-`≤ LoadPorts` claim + Block §7's struck `k` bound
**C1:** C1-1 `Block:383` anchor drift · C1-2 duplicated `PAR-1` in §3.7's heading · C1-3 TB writes `write_addr`'s `slot` as a list · C1-4 `redirect(boundary, rob_idx, …)` ambiguity · C1-5 undeclared `free_entries` / unexpanded `XS`

**Clean (verified, no finding).** Every Block §2 identity and derived number checks out at all four named tiers (parity / scaled / VLEN=256 / VLEN=512: `PSQCredits` 80·20·160·320 ≥ `MaxFlowNum` 16·16·32·64; `ORBSize = PSQSize/4` 16·4·32·64; `NSQSize = MaxFlowNum`; `VSQIdW = n+2`, safe distance `2·VSQSize`; `DTLBPorts = 3+2+1+1 = 7`; `LRQSize % free_width == 0`; `LFSTEntries == 2^SSIDW`; `bc_free_sq_entries == 0 ⟺` one more scalar store refused). All 28 parent W-rows resolve to a declared callee with a matching payload in its sibling (the only mismatch is F2-1). Every frontier/fact has exactly one producer and an evaluable definition; no vacuous-true universal survives at HEAD (M1 applied at all five folds, G-2's `drained` conjunct + carve-out present, G-21's vacuous retire and G-3's settled escape both stated and non-contradictory). M3's two-trigger FREE/DEALLOC is applied at VSQ:104–:106 and PSQ:216 without overloading `uop_drained`. The four-mutator credit conservation closes on every path I traced (admission → STA release → drain free → cancel, including the G-1 third branch and the zero-participation coalesce release).
