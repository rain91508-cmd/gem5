# R5c — Self-containment review (per file: could a competent implementer build this sub-block from this file + ADR 0043 alone?)

Scope: `LSQv2_LQSupport`, `LSQv2_StoreSetCL`, `LSQv2_TestbenchInjection`, `LSQv2_VectorLSQ` sub-block specs.
Test applied per finding: is the missing item a **declaration** that does not exist (undefined term, unstated carrier, width with no home, or state whose home is another block with no interface between them)?
Excluded from re-report per coordinator: the VLQ `boundary_pos` producer gap; `execute_vec_store`'s missing `field_idx`/`chunk_idx` in the parent's W2; `ls_insts_free`'s store-side scope; the TB's pre-G-10 `level ≠ stale_epoch` re-arm rule; LQSupport's credit-vs-free-list arithmetic falsehood.

---

**File legend (all paths absolute):**
- LQSupport = `Z:\home\cp\gem5\src\cpu\pyo3\docs\block_spec_cl\LSQv2_LQSupport_SubBlock_Spec.md`
- StoreSetCL = `Z:\home\cp\gem5\src\cpu\pyo3\docs\block_spec_cl\LSQv2_StoreSetCL_SubBlock_Spec.md`
- TB = `Z:\home\cp\gem5\src\cpu\pyo3\docs\block_spec_cl\LSQv2_TestbenchInjection_Spec.md`
- VectorLSQ = `Z:\home\cp\gem5\src\cpu\pyo3\docs\block_spec_cl\LSQv2_VectorLSQ_SubBlock_Spec.md`
- Block = `Z:\home\cp\gem5\src\cpu\pyo3\docs\block_spec_cl\LSQv2_Block_Spec.md`

---

# LQSupport — shared parts library (FreeList + partial-PA hash CAM + mask CAM)

### R5c-F1 · `free_entries` — the ONE invariant's quantity has no declared accessor and no definition
- **Severity:** F2
- **Where:** LQSupport:32 / 45 / 78 / 153
- **Quote:** `\| \`empty\` / \`valid_count\` \| combinational read \| \`free_slot_cnt == 0\` / \`size − free_slot_cnt\` \| any \|` … `> **\`credits == psq_free_list.free_entries + orb_free_list.free_entries\`**`
- **Defect:** The invariant the file calls "ONE invariant, ONE spelling" (repeated at §1.1a, §6 and §7) names a property `free_entries` that appears in **no** interface row, **no** state row and **no** other file of the set (grep: `free_entries` occurs only at LQSupport:45/47/153/158). The file's own vocabulary is `free_slot_cnt` (semantics, §1.1) and `state_fl_count` (state, §2). There is also no definitional sentence tying the quantity to §2's `state_free_mask`: a slot already accepted by `free(mask)` but not yet popped by the drain is **not** allocatable (FL-2), so whether it counts as "free" changes the invariant's value in every cycle between a free burst and its drain completion.
- **Why it matters:** The invariant is the block's single testable obligation and the only guard against the credit/free-list leak class; an implementer must guess both the accessor name and, more importantly, whether "free" means "allocatable now" or "not currently allocated". The two readings differ by up to `size` pending bits after any squash, i.e. the invariant is untestable as written.
- **Fix:** Declare the accessor once in §1.1's table (`free_slot_cnt` as the exported name of `state_fl_count`) and add one definitional sentence: "`free_slot_cnt` counts drained, allocatable slots only; entries pending in `state_free_mask` are not free until their own drain step pops them (FL-2)". Then respell the invariant and the §6 test row to that name.

### R5c-F2 · The conservation invariant and its test reach into PSQ-owned state with no declared read interface
- **Severity:** F2
- **Where:** LQSupport:43–47 (invariant) / 153 (`test_psq_orb_freelist.py`)
- **Quote:** `| \`test_psq_orb_freelist.py\` | a FreeList instance at PSQ size + one at ORB size behave identically to the RAR instance … the credit counter (PSQ-owned, read by the parent — R2) and the free lists never disagree — assert the ONE dynamic conservation invariant …`
- **Defect:** The invariant's three summands are `credits` (ADR §12 R2: the PSQ's own `free_credits` FF, owned by another block), plus two FreeList instances (§1.1a) whose *instantiation* site is the PSQ's STA-time allocation. The test that must assert the relation is assigned to **this** block's test directory, but this file declares no read surface for either: unlike the TB spec (which states the PAR-19 test-only-probe convention, TB §4 #4, for reading `psq.free_credits`), LQSupport declares no probe, no CallerIfcCL output, and §1.4 asserts "**None** — LQSupport is purely reactive".
- **Why it matters:** A sub-block test that must read another block's FF with no declared observability is exactly the "state whose home is another block with no interface between them" case; the test as written cannot be constructed, and the missing declaration will be invented twice (once by the LQSupport test, once by the PSQ test).
- **Fix:** Cite the existing home explicitly — the same PAR-19 test-only probe the TB spec declares for `free_credits`, plus the instantiation names of the PSQ's and ORB's FreeList instances as declared in PSQ §2 — or move the cross-block assertion into PSQ §6, leaving this file's `test_psq_orb_freelist.py` to the two same-size-instance equivalence claim only.

### R5c-F3 · `XS` is used ten times and never expanded (and is expanded nowhere in the corpus)
- **Severity:** C1
- **Where:** LQSupport:5, 7, 19, 31, 59, 118, 135 (10 uses of the token `XS`)
- **Quote:** `> **Reference (logic relocated from):** XS \`LoadQueueData.scala\` / \`FreeList.scala\` (XS spec §7.6); …`
- **Defect:** "XS" is a bare abbreviation in a spec that otherwise glosses every first-use term in §0's vocabulary list ("XS spec §7.6", "XS `mem/lsqueue/FreeList.scala`", "XS §7.2"). The file says "this structure set is XiangShan-specific" (line 5) but never binds the abbreviation; a corpus-wide grep finds **zero** expansions of `XS` anywhere in `docs/` (Block uses it 25 times, also unexpanded). The repository does contain the referent (`docs/xiangshan/xiangshan-lsq-spec.md`), so a reader can infer it, but the reference is not declared.
- **Why it matters:** The correctness requirement of this file is "bit-identical match semantics to XS"; an implementer who does not know that XS = the XiangShan RTL (and which file/section "XS spec §7.6" is) cannot verify the hard requirement, and the hash/CAM golden tests cite the same abbreviation.
- **Fix:** Add a first-use gloss in the header or §0: "**XS** = the XiangShan reference implementation (`docs/xiangshan/xiangshan-lsq-spec.md`; 'XS spec §N' cites its §N)"; apply the same gloss in Block §0, which carries 25 unexpanded uses.

### R5c-F4 · `prior_confirmed_this_cycle` is used in the exact-form formula and defined nowhere
- **Severity:** C1
- **Where:** LQSupport:28
- **Quote:** `\| \`can_allocate\` \| combinational read \| \`(offset) → bool\` — \`headPtr + prior_confirmed_this_cycle + offset < tailPtr\` (exact, non-prealloc)`
- **Defect:** The term appears exactly once in the whole corpus (grep: LQSupport:28 only). It is not in §2's state list, not in §3's functionality text, and no producer is named (it reads as "the count of allocations already confirmed earlier this same cycle", but nothing says whether it comes from this instance's `pending_do_allocate` list, from the consumers' calls, or from a shared-cycle accumulator).
- **Why it matters:** It is a term inside the normative fullness judgment for the RAR/LRQ/PSQ admission path, so an implementer must model it exactly to reproduce the hard-raise behaviour §1.1's pacing bullet depends on.
- **Fix:** Define it in one sentence at §1.1 (its source — this instance's Layer-1 pending `do_allocate` list for the current pass — and its width), or replace it with the mechanism name that already exists in the file's own state-mutation discipline.

### R5c-F5 · Local numeric constants restated in a file whose §0 I2 forbids local constants
- **Severity:** C1
- **Where:** LQSupport:16 (I2 "sizes reference Block §2 … no local constants") vs 34 (`free_width` = 4) and 59 (`num_read`/`num_write` = 3)
- **Quote:** `- **I2:** sizes reference Block §2 (\`RARSize\`, \`RAWSize\`, …); no local constants.` / `**\`free_width\`** = 4 (XS) — the **drain rate** …`
- **Defect:** `free_width = 4` is restated here although Block §2 owns the row (Block:225, "`free_width` | 4 | LRQ FreeList free DRAIN RATE"), and `num_read`/`num_write` = 3 have no Block row at all, so a reader cannot tell whether they are parameters, constants or XS provenance notes.
- **Why it matters:** The I2 rule is the set's single-source guarantee; a second restatement of a Block-owned rate is exactly the drift path the rule exists to close, and the two `3`s look like parameters with no home.
- **Fix:** Cite Block §2.2's `free_width` row instead of restating "= 4", and state `num_read`/`num_write` as "XS `LoadQueueNWriteBanks` port counts, recorded for timing provenance only (§5) — not modelled".

---

# StoreSetCL — MDP predictor

### R5c-F6 · `xor_fold_hash(pc)` — the SSIT index function is named but never specified
- **Severity:** F2
- **Where:** StoreSetCL:66 (§2 state row), 84 (§3.1 #1)
- **Quote:** `1. \`ssit_idx = xor_fold_hash(pc) & (SSITEntries-1)\`; read \`state_ssit[ssit_idx]\` (FF state, combinational).`
- **Defect:** The index function appears exactly twice in the corpus (both in this file) and nowhere else: no formula, no output width, no XS function name (contrast LQSupport, which specifies its two hashes bit-for-bit at §3.1/§3.2). §5 says only "**PC hash** = XOR fold, direct-mapped SSIT (XS §11.1); no advanced hashing". The masking `& (SSITEntries-1)` additionally presupposes that `SSITEntries` (a Block §2.2 row this file deliberately does not restate) is a power of two — unstated.
- **Why it matters:** The SSIT index decides which prediction a load reads, so a different-but-plausible fold changes predictor behaviour and breaks the byte-exact ON/OFF A/B acceptance (§3.6) and the v1-suite migration test (§6). An implementer cannot reproduce v1/gem5 MDU indexing from this file.
- **Fix:** State the fold (operand slices, XOR depth, output width — or cite the exact XS `StoreSet.scala`/gem5 `MDU` expression and function name) and add the power-of-two precondition on `SSITEntries` (or the general modulo form if it is not).

### R5c-F7 · `alloc_store`'s `is_vector_uop?` — an optional-marked argument with no carrier anywhere in the set
- **Severity:** F2
- **Where:** StoreSetCL:46 (§1.1 port row), 193 (§7)
- **Quote:** `\| \`alloc_store\` \| \`(tid, pc, vsq_id, rob_idx, is_vector_uop?)\` \| — \| Store dispatch (W1). …` / `\`alloc_store\` gains the \`is_vector_uop\` gate`
- **Defect:** The token `is_vector_uop` occurs in exactly two places in the whole corpus — both in this file (grep). The parent's W1 dispatch-router row (`enq_alloc(uop)`, parent §1.2b) names no such field, Block §3.1's `insert_store` payload does not carry it, and StoreUnit/LoadUnit do not mention it. The argument is written with a `?` in a normative signature table, so even its presence in the call is undetermined.
- **Why it matters:** The gate this argument feeds is normative behaviour, not an optimisation: §3.1 #4's rule "vector stores get LFST/`storeList` entries **only** when `VEC_LFST_ENABLE` = 1" requires the handler to know whether the uop is vector. With no producer and an undecided arity, that rule is not implementable and the two call paths (scalar `insert_store` vs the vector route) cannot be told apart at the callee.
- **Fix:** Drop the `?`, declare the argument and its producer (the parent's W1 row for both the scalar and the vector store-dispatch call sites, or a stated derivation), and add the parent-side text that sets it, so §3.1 #4 has a carrier.

### R5c-F8 · The file declares itself a pure citor and then restates all four Block values
- **Severity:** C1
- **Where:** StoreSetCL:24 ("**no number is restated here**"), 152 (§5, same rule) vs 121 (§3.4 #2 "(128 + 64 at parity)"), 208 (§7.1 "(`SSITEntries = 1024`, `LFSTEntries = 64`, …, `strictResetPeriod = 8192`)"), 230 (§8 `g-22` row, all four values)
- **Quote:** `every use cites a Block row and **no number is restated here**` / `**The four StoreSet predictor sizes are Block §2.2's rows**, with XS/gem5 provenance (\`SSITEntries = 1024\`, \`LFSTEntries = 64\`, \`StoreSetClearThreshold\`, \`strictResetPeriod = 8192\`)`
- **Defect:** Direct internal contradiction: the declared rule (stated twice, normatively) forbids exactly what §3.4 #2's derived-bound note, §7.1's current-rules list and §8's closure row all do. These are not strike notes — they are live prose in sections a reader consults for current rules.
- **Why it matters:** A reader cannot tell which values are normative here; if Block §2.2 ever changes one (config sweep), this file has three more places to drift, which is the specific failure the citor rule was written to prevent.
- **Fix:** Restate the rule as "values appear only in the §7 history / §8 closure notes, never in §0–§6", and convert §3.4 #2's "(128 + 64 at parity)" to a citation, or delete the numerals there.

### R5c-F9 · `StoreSetEnable` — a named parameter with no Block §2 row and no value
- **Severity:** C1
- **Where:** StoreSetCL:155 (§5)
- **Quote:** `XS's \`LVPRED_DISABLE\`/\`STORESET_WAIT_STORE\`/\`STORESET_NO_FAST_WAKEUP\` and the \`EnableMdp\` runtime record collapse into the **\`StoreSetEnable\`** param plus the Block §2.3 row **"Vector-store LFST enable"** …`
- **Defect:** `StoreSetEnable` occurs once in the corpus, in this sentence, and Block §2.3 carries no such row (its StoreSet-related row is "Vector-store LFST enable"). The claim that the XS controls "collapse into" this param is therefore a collapse into a name with no home, no value and no producer.
- **Why it matters:** It is the block's enable; without a declared parameter home a constructor cannot wire it, and the §0 sizing rule ("Block §2 is the declared single source") is silently violated for exactly this parameter.
- **Fix:** Either add the `StoreSetEnable` row to Block §2.3 and cite it here, or restate the sentence as "the XS runtime MDP controls are out of scope for v2; only `VEC_LFST_ENABLE` is modelled (Block §2.3's row)". Also fix the same sentence's "the former `LFSTEnable` spelling here was a name Block does not carry" — the same objection applies to `StoreSetEnable`.

---

---

# TestbenchInjection — harness injection surface

### R5c-F10 · The PBMT-override injector declares a field the frozen `translate_result` does not carry
- **Severity:** F1
- **Where:** TB:53 (§2 PMA injection) vs TB:124 (§4 #3) and Block:285
- **Quote:** `\| PBMT override \| \`pbmt_map(list_of_{vaddr_or_pte_tag, pbmt})\` — the TB MMU walker returns the given PBMT value in \`translate_result\` for matching translations; … (Block §5.2).` / `\`translate_result\` has **no \`cmd\` field** (Block §3.1's row is \`(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch, tlb_hint)\` — eight fields, \`tlb_hint\` last, echoed from the request)`
- **Defect:** Block §3.1's `translate_result` row (Block:285) is eight fields — `(tag, paddr, fault, l1_hit, l1_data, memory_type, epoch, tlb_hint)` — with **no `pbmt` field**, and the TB's own §4 #3 reproduces that eight-field list verbatim. Block §5.2's classifier does take a `pbmt` operand, but "carried in the DTLB response path" is the only carrier statement, and no field exists on either the request (`(tag, vaddr, tid, cmd, epoch, tlb_hint, force_virt)`, Block:295) or the response. The same file therefore declares an injection surface (§2's `pbmt_map`) whose data has no transport.
- **Why it matters:** Every Block §5.2 truth-table row that needs `PBMT ≠ 0` ("PBMT ≠ 0 overrides PMA", the NC/IO PBMT rows, the "PBMT=NC over a device PMA region" rows) is only constructible if the harness can deliver a non-zero PBMT. With no carrier the only remaining route is to inject `memory_type` directly, which (a) makes the harness supply the classifier's *answer*, so the DUT's own precedence logic is never exercised and the test passes vacuously, and (b) contradicts §4 #3's own rule that the responder computes `memory_type = classify(paddr, pbmt)` and "the TB never re-implements classification".
- **Fix:** Decide the carrier and state it in one place: either Block §3.1's `translate_result` gains a ruled `pbmt` field (a frozen-port change — architect's call, and the TB §2 row then has a real transport), or §2's PBMT row is restated to drive the responder's `classify()` input through a PTE-tagged walker output that the DUT consumes, with the expected table kept hand-written per Q-9. Until one lands, mark §2's PBMT-override row and Block §5's PBMT rows as **not constructible** rather than constructible.

### R5c-F11 · The capacity/watermark knobs have no stated mechanism, timing or host for state the file says has no port
- **Severity:** F2
- **Where:** TB:115 (§3's Capacity/watermark table)
- **Quote:** `\| API \| \`occupy_credits(k)\` — pre-occupy \`k\` of the PSQ's \`free_credits\`; \`prefill_orb(m)\` — fill the ORB to \`m\` residents; \`prefill_psq(n)\`. **Test-only initial-state knobs**: they change the **watermark**, never the functional path — no port is added, no child state is written behind a port the DUT would not see …`
- **Defect:** All three knobs target state this file itself locates in other blocks: `free_credits` is the PSQ's own FF and the parent holds no credit FF (ADR §12 R2); the ORB's resident set is PSQ-internal (PSQ §3.6). The file states what the knobs must **not** do (add a port, write child state behind a port) but never states what they **do** instead: no timing (construction-time initial state vs mid-run), no PSQ-side reset-time override parameter, no probe/override convention — and PAR-19 (TB §4 #4) covers *reads* only.
- **Why it matters:** Three §6 test classes depend on these knobs (`test_capacity_injection.py`: NSQ park/promotion, ORB swap under the nine-site `reader_guard`, `mb_free_count` exhaustion, plus LQSupport's `test_psq_orb_freelist.py` per §3's "Covers" row). With no mechanism declared, the harness half of the credit-shortfall conjunct and of the four-term conservation assertion's initial condition are both undefined.
- **Fix:** State the mechanism and its home: a PSQ-declared construction-time initial-state parameter (e.g. `free_credits_init`, `orb_prefill`) read at reset, cited to PSQ §2, with the four-term conservation assertion restated in delta form if the initial value is perturbed — or a PAR-19-style test-only write probe whose name, scope and per-cycle discipline are declared.

---

# VectorLSQ — uop → flows → cflows (instruction-record agent)

### R5c-F12 · The latched `uopNum` formula drops Block §2.1's power-of-two requirement, breaking the record-free test
- **Severity:** F1
- **Where:** VectorLSQ:70 (§2 record row, O-6), 109/115 ("LAST is `uop_idx == uopNum − 1`") vs Block:157
- **Quote:** `it is Block §2.1's \`uopNum\` = \`min(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), 8)\`, evaluated **at \`accept_vec_uop\`**` / (Block §2.1) `**\`min(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), 8)\`** for segments (widening \`WVV/WVW/VVW/VWREDU/VVREDO\`: \`LMUL×2\`), the result required to be a **power of two**`
- **Defect:** Block §2.1's row carries two qualifiers this file omits: (i) the result is **required to be a power of two**, and (ii) the widening forms take `LMUL×2`. VectorLSQ quotes only the arithmetic, so the value it latches is the un-rounded count. The latched `uopNum` is the only discriminator of the block's central lifetime rule — "the instruction's LAST uop" is `uopIdx == uopNum − 1` — so if decode's split count is the power-of-two-rounded value, the record's LAST test names a `uopIdx` that is never emitted (record never frees, and dispatch wedges — precisely the leak G-11 exists to prevent), or, if the widening case applies, the rounded value is wrong in the other direction and the record frees while siblings still read it.
- **Why it matters:** This is a self-contained arithmetic dependency: the "LAST uop" property is claimed to be "declared, not undefined" (§3.2 #4) precisely because `uopNum` is latched, but the latched value is computed by a formula that is not Block's.
- **Fix:** Quote Block §2.1's row verbatim (including the power-of-two requirement and the widening `LMUL×2` case) and state which form the record latches and which the LAST test uses, so `uopIdx == uopNum − 1` is evaluated against decode's actual split count.

### R5c-F13 · `set_store_delivery_done` — the store record's whole free condition rests on an interface its cited normative home does not declare
- **Severity:** F2
- **Where:** VectorLSQ:64 (§1.3), 115 (§3.3 #3) vs Block:397 (§3.6)
- **Quote:** `**Normative homes: Block §3.6** (the free-interface class) **+ LSQParentCL \`W19b\`** (the StoreUnit VStd → VectorLSQ routing row); this file states only its consumer half.`
- **Defect:** Block §3.6 is this file's first-cited normative home, but Block §3.6's own enumeration of free (internal) interfaces does not include `set_store_delivery_done`: it lists `amo_old_value`, `vec_exec_context`, the status publication table (five frontiers), the violation register's class-pending bits, and the ORB/NSQ spec homes. The only place the interface is actually named is the parent's W19b row. Block §3.6's closing rule ("These may change without an ADR as long as sub-block specs are updated in the same batch") presumes the list is complete.
- **Why it matters:** The notification is the sole carrier of both flags (`sta_acked`, `std_trigger_delivered`) that free the `ls_insts[]` record, and of the zero-participation store's vacuous completion (ADR §20 G-12). An implementer reading Block §3.6 as the class home finds no such interface; a change to it would not be caught by the batch rule.
- **Fix:** Either add the interface to Block §3.6's enumeration (name, signature, producer, per-cycle bound), or demote Block §3.6 in this file to "the free-interface class rule" and name parent W19b + ADR §17 `g-V4` as the declaring home, so the citation resolves to the file that actually carries it.

### R5c-F14 · `uopIdx` vs `uop_idx` — two spellings of the field the record-free test and the squash filter both consume
- **Severity:** C1
- **Where:** VectorLSQ:46 (`accept_vec_uop`) vs 47–48 (`execute_vec_load` / `execute_vec_store`)
- **Quote:** `\| \`accept_vec_uop\` \| Dispatch router (W1) \| the full \`VecLSQUop\` (Block §3.5(a)) + \`(tid, rob_idx, uopIdx, pc, is_load)\`` / `\`execute_vec_load\` … \`(tid, rob_idx, **uop_idx**, base_vaddr, …\`)`
- **Defect:** The same per-uop selector is spelled `uopIdx` on the dispatch port and `uop_idx` on both execute ports, with no alias note (contrast StoreSetCL §0's `g-P2` key-space gloss, which declares exactly this class of alias). The record's LAST-uop test is stated as `uopIdx == uopNum − 1` (§2) while the notification `set_store_delivery_done` addresses a sibling by `uop_id = (vsq_id, uop_idx)` (§1.3) — so the two spellings meet in one rule.
- **Why it matters:** Field-name drift between the port that latches and the ports that free is a classic wiring defect; here it also makes the LAST test's operand ambiguous at the point where it matters (the free edge).
- **Fix:** Declare the alias once (as StoreSetCL does for `sq_idx`/`vsq_id`) or normalise both ports to one spelling and fix the LAST-test formula accordingly.

---

## Severity tally

| Severity | Count | Ids |
|---|---|---|
| **F1** | 2 | R5c-F10, R5c-F12 |
| **F2** | 6 | R5c-F1, R5c-F2, R5c-F6, R5c-F7, R5c-F11, R5c-F13 |
| **C1** | 6 | R5c-F3, R5c-F4, R5c-F5, R5c-F8, R5c-F9, R5c-F14 |
| **Total** | **14** | |

Per file: LQSupport 5 (F1/F2 ×2, C1 ×3) · StoreSetCL 4 (F2 ×2, C1 ×2) · TestbenchInjection 2 (F1 ×1, F2 ×1) · VectorLSQ 3 (F1 ×1, F2 ×1, C1 ×1).

**Ids:** R5c-F1, R5c-F2, R5c-F3, R5c-F4, R5c-F5, R5c-F6, R5c-F7, R5c-F8, R5c-F9, R5c-F10, R5c-F11, R5c-F12, R5c-F13, R5c-F14

**Cross-checks performed (verified, not findings):** `snoop_inv`/`snoop_resp` (TB §1) exist at Block §3.1:303–304; `nonSpecInstReady`/`ic_squash`/`tlbi_inv` exist at Block §3.1:288/289/291 with the TB's signatures; `free_width` has a Block §2.2 row (Block:225); `SSID`/`SSIDW` resolve to Block §2.1's rows (Block:130–131); `iq_dispatch_echo = (cluster_id, iq_local_id, entry_id, mb_index, dest_vec_reg)` is declared at Block §3.1:301 and landed in IQ §2, so VectorLSQ's IQ requirement has a host; `VecLSQUop` carries `sew, lmul, eew` (Block §3.5(a):336); the VSQ entry's `executed` FF exists (VSQ §2:81); `vl_eff` is defined at Block §0:35; the TB scalar stub's field set matches LoadUnit §1.1's `execute_load` row (`sq_snap`/`aq_class`/`ss_dep` ride the execute port, LoadUnit:58).

