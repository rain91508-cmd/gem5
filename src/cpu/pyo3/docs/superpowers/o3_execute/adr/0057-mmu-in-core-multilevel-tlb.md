# ADR 0057: In-Core Multilevel TLB/MMU — One MMU, Shared L2 TLB, Shared Walker Pool

> **Status:** Accepted (2026-11-10)
> **Date:** 2026-11-05
> **Related:** [ADR 0039](0039-mmu-interface-outside-core.md) (superseded for walker/TLB placement — see §1), [ADR 0043](0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §20 G-6/G-11/G-16/G-29 (D-side interface consumers, unchanged), C-C09 (two-stage walk, 2026-10-24), [MMU_Block_Spec.md](../../../block_spec_cl/MMU_Block_Spec.md) (normative home — created by this landing, uncommitted), Arm Cortex-X/A TLB research `~/workspace/research_notes/arm-cortex-x-a-tlb-mmu-20261102-1702/report.md` (rationale only, not normative)
> **Baseline:** repo `~/workspace/gem5`, branch `pycpu`, HEAD `6dbcb1366a` (2026-11-05). All tree claims below were verified against that baseline. No code has been changed under this ADR; no spec file other than the new MMU spec has been edited under it.

## Status: Accepted — 2026-11-10

Accepted by the architect on 2026-11-10. The design in §2 (Decisions 1–18, ruled Q1–Q18) together with the amendment chain recorded in §4 (Q20(a)–Q31(b)) is landed and gold-verified: MMU_Test_Plan increments 0–9 executed TDD, Spike gold traces zero-mismatch across the full walk surface (single-stage, nested two-stage, guest faults, Svadu), the frozen W0 ports contract green, and the cachehier TB serving both sides through the in-core MMU (Q28(a)). The follow-up-work disposition in §5 stands as the record of what this ADR superseded and what remains routed. Original acceptance conditions follow.

All eighteen design decisions in §2 are ruled by the architect (TLB/MMU Q1–Q18, 2026-11-02 – 2026-11-04, recorded in `~/MEMORY.md`). This ADR records them. It does not by itself authorize any spec edit beyond the new MMU spec it accompanies, and it does not authorize any code change: the TB walker retirement, the DTLBProbe re-homing, and the ITLB extension are follow-up work listed in §5.

## 1. Supersession of ADR 0039

ADR 0039 (Status: Accepted, 2026-08-14) placed the MMU outside the core: the core was interface-only, the testbench walked, and the core was forbidden to walk or cache translations. That placement is **superseded**. The MMU is **in the core** (Q1).

Superseded, in ADR 0039's own terms:

- **Placement.** "The MMU is OUTSIDE the core" and "the core does NOT implement the page-table walker or translation logic" are struck. The walker, the TLB arrays, and the walk cache live in the core.
- **The TB walker.** The testbench as MMU — `up_tlb_resp` performing the Sv39 3-level and two-stage walks, and the TB I-Cache responder walking — is retired and replaced by the in-core MMU. The DTLBProbe TB-walker interface is retired in the same move: `dtlb_req` / `dtlb_resp` keep their wire form (DTLBProbeCL §1.2/§1.3) but their producer is the in-core MMU, not the TB responder.
- **"The core must NOT walk, cache translations, or encode faults."** Struck. The core walks, caches translations in four structures, and the walker produces the fault descriptor.
- **"sfence.vma / hfence are not MMU events."** Struck. Fences are MMU events (Q8/Q9): they drain in-flight walks and sweep all four structures.
- **The `csr_program` rejection rationale, insofar as it assumed outside placement.** The event-based port stays rejected, but on the Q17 ground instead: the per-request context is latched at acceptance, so no reprogram event is needed (see Decision 17).

Preserved from ADR 0039, unchanged:

- **The per-request self-contained VM context (F1).** The D-side request carries `size`, `cur_priv`, `mprv`, `mpp`, `sum`, `mxr`, `v`, `force_virt`, `satp`, `vsatp`, `hgatp`, `hade_m` / `hade_h`; the MMU derives the translation regime purely from the request. The I-side carries its `cur_priv` / `satp` / `mxr` / `sum` / `v` / `force_virt` context likewise. No reprogram events.
- **The fault descriptor.** `fault` on both `dtlb_resp` and `translate_result` is a `FaultInfo` descriptor (`fault_code` / `fault_addr` / `fault_addr2` / `fault_inst`), never a bare int; codes 12/13/15 single-stage, 0x14–0x17 two-stage; the descriptor flows `dtlb_resp → translate_result → set_phys_addr → … → ROB → Commit → cpu_trap` as ADR 0039 states.
- **The two-stage walk shape (C-C09, ruled 2026-10-24).** A forced request (`force_virt`, hlv/hsv) takes the GVA→GPA→SPA walk. Decision 13 states what the walker caches from that walk; it does not re-decide the walk itself.
- **F2/F3.** Store translation faults trap (no silent drop); memory faults carry the fault VA (mtval is not always 0).

ADR 0039's text is not deleted. Its Status line stands as Accepted for the preserved parts; this ADR records the supersession for the struck parts. A future edit to ADR 0039's Status line, if the project wants one, is follow-up work (§5), not part of this landing.

## 2. Decisions

Each decision names the ruling, the option taken, and the options not taken. Option letters are the grill's letters.

### Decision 1 — One MMU (Q1, ruled 2026-11-02, option (a))

Split L1 ITLB + new DTLB, **shared L2 TLB + shared walker pool**: one MMU serving both sides. Not adopted: (b) shared walker pool only, (c) split MMUs, (d) keep ADR 0039 for the D-side.

### Decision 2 — Leaf-only L2, separate walk cache (Q2, ruled 2026-11-03, option (c), overrode the (a) recommendation)

A unified **leaf-only** L2 TLB plus a **separate walk cache (MMUTC)** holding intermediate pointer entries only. The L2 holds leaves/blocks only; the walk cache holds non-leaf PTEs. Not adopted: (a) flagged intermediates in the L2 array, (b) level-split L2 arrays, (d) no walk cache.

### Decision 3 — Four walkers, coalescing, round-robin (Q3, ruled 2026-11-03, option (a) with amendment)

**4 walkers** with **duplicate-miss coalescing** (same-page / same-intermediate waiters attach to the in-flight walk and fan out under each waiter's own key), **work-conserving round-robin** between I and D, excess misses wait in the miss queue, no drop. Amendment, in the architect's words: the number of walkers is "a build time configuration parameter and default to 4", not a taped constant. Not adopted: (b) 8 walkers + coalescing, (c) 4 walkers with no coalescing, (d) walker pool sized by the outstanding-translate bound with no fixed N of its own.

### Decision 4 — Both wire forms kept (Q4, ruled 2026-11-03, option (a))

**Keep both wire forms at the MMU boundary** over one common internal walker/L2/walk cache: the D-side `translate_req` / 8-field `translate_result` with `tlb_hint` + `epoch` (G-16 hold), and the I-side `txn_id`-keyed late/out-of-order responses. Coalesced waiters fan out under their own keys. Not adopted: (b) unify on the D-side form, (c) unify on the I-side form, (d) a new third common form.

### Decision 5 — Walk cache holds both pointer levels (Q5, ruled 2026-11-03, option (a))

The walk cache caches **both pointer levels** (L2/root + L1), filling each pointer the walker reads; a later walk resumes from either level, best case one table read. Not adopted: (b) L1 pointer only, (c) L2 pointer only, (d) last-pointer-before-leaf only.

### Decision 6 — Native large pages in both L1s (Q6, ruled 2026-11-03, option (a) as posed)

**Native large pages in both L1s** — an entry carries its size, the match masks the VA by size, one entry covers the whole 2M/1G block. Not adopted: (b) 4K-only L1s with L2 blocks splintered on fill, (c) hybrid ITLB 4K-only / DTLB native, (d) native 2M only with 1G splintered. The fully-associative qualifier from the latency investigation was not a ruled amendment at the time; Decision 14 pins it.

### Decision 7 — ASID + VMID + global tags everywhere (Q7, ruled 2026-11-03, option (a))

Tag **all levels** — ITLB, DTLB, shared L2, walk cache — with **ASID + VMID + global**; match on VA + size + ASID/VMID/global; a `satp` / `hgatp` change never flushes, only sfence/hfence invalidate. Not adopted: (b) tag L2 + walk cache only / flush L1s on switch, (c) ASID tags with no VMID, (d) keep the landed I-side-only asymmetry.

### Decision 8 — RISC-V fence forms only (Q8, ruled 2026-11-03, option (b))

**RISC-V fence forms only** — `sfence.vma` (VA+ASID / VA-all-ASID / ASID-only / all), `hfence.vvma` (same for the guest stage), `hfence.gvma` (GPA+VMID / GPA-all-VMID / VMID-only / all) — applied to **all four structures**; a walk-cache pointer dies when the fenced address falls inside its covered range. Not adopted: (a) Arm-style full set including range and last-level-only forms, (c) coarse only, (d) VA-only + all.

### Decision 9 — Drain-then-sweep (Q9, ruled 2026-11-03, option (c))

**Drain-then-sweep**: a fence waits for all in-scope outstanding walks to complete, then sweeps all four structures once; fills landing during the drain are killed by that sweep; consumers' stale/re-lookup discipline covers waiters answered by pre-fence walks. Not adopted: (a) cancel in-flight walks, (b) complete + discard at fill, (d) generation check on fills.

### Decision 10 — Walker reads through PL2 (Q10, ruled 2026-11-03, option (a))

The walker reads PTEs **through PL2**, cacheable, shared MSHRs — the walker is another PL2 requester class, PTE lines are cached in PL2 like data lines, the walker **stalls at read issue when no MSHR is free, never drops**. Not adopted: (b) dedicated bypass port, (c) reserved MSHR slice, (d) separate paging-structure cache.

### Decision 11 — Hardware A/D update, ADUE-gated (Q11, ruled 2026-11-03, option (a), ADUE-gated)

Hardware A/D update (Svadu): the walker **sets A on any access, D on store/AMO**, leaf-only **atomic compare-and-set through PL2**; A updates may be speculative, D updates exact/non-speculative in program order; the update is globally visible before the causing access; a store to a read-only page faults; a PMA/PMP-violating PTE store raises an access fault. **ADUE=0** (`menvcfg` bit 61 single-stage and G-stage, `henvcfg` bit 61 VS-stage) behaves as Svadu unimplemented — fault behavior. **PL2 coherent-write amendment** (architect, verified against PL2 spec P1/I1/I5): the walker update is a **PL2 STORE-class write** — merged like LSQ stores — no bypass write path. Not adopted: (b) fault-on-clear, (c) A-only, (d) lazy-D.

### Decision 12 — Walker faults as responses (Q12, ruled 2026-11-03, option (a))

Walker faults are delivered as **responses on the existing wire forms** with the `FaultInfo` descriptor (fault_code 12/13/15 single-stage, 0x14–0x17 two-stage; `fault_addr` / `fault_addr2` / `fault_inst`), **no fill, no TLB entry**; the requester takes the fault at its normal point. Not adopted: (b) direct trap, (c) re-read-once, (d) discard-partial-fills.

### Decision 13 — Nested walk, one combined entry (Q13, ruled 2026-11-03, option (a))

**Nested walk, one combined VA→PA entry** tagged (ASID, VMID), the two stages' permissions folded at fill; **one lookup on a hit**; both `hfence.vvma` (VS scope) and `hfence.gvma` (G scope) must kill it. Worst case nine dependent table reads, mitigated by the walk cache and L2 hits on both stages. Not adopted: (b) separate per-stage entries, (c) a second G-stage walker, (d) combined L1 / separate L2 hybrid.

### Decision 14 — Sizes are build-time parameters, Arm-scale defaults (Q14, ruled 2026-11-04, option (a))

**All sizes are build-time parameters** with Arm-scale defaults: ITLB 16 (landed), **DTLB 64 fully-associative true-LRU**, shared **L2 2048 entries 8-way PLRU**, walk cache **64 fully-associative true-LRU**. The **L1 fully-associative organization is pinned** (settles the organization point owed under Decision 6). Defaults are starting points, not performance claims; the walk-cache default is a judgment starting point (no public size). Not adopted: (b) minimal defaults, (c) Arm-matched large, (d) taped constants.

### Decision 15 — Overlap illegal (Q15, ruled 2026-11-04, option (d))

**Overlap is illegal**: a fill evicts every existing entry (same tags) whose range overlaps the new entry's range; an invariant asserts **no two valid entries ever match one lookup**; the hit path stays single-hit, no priority tree. Not adopted: (a) largest wins, (b) smallest wins, (c) most-recently-filled wins.

### Decision 16 — MMU-owned identity fast path (Q16, ruled 2026-11-04, option (a))

**MMU-owned identity fast path, both sides**: Bare / M-mode returns VA as PA on the existing wire form, **no walk, no walker occupancy, no fill**; the regime is derived from the per-request VM context. Ratifies the landed ITLB code behavior, extended to the D-side. Not adopted: (b) identity entry filled and cached, (c) consumer bypass of the MMU, (d) walk of identity tables.

### Decision 17 — Snapshot at acceptance (Q17, ruled 2026-11-04, option (a))

**Snapshot at acceptance**: the VM context (root, ASID, VMID, privilege) is **latched with the request at the MMU boundary**; the walk uses the latched context even if the CSR changes mid-walk; fills are tagged with the latched ASID/VMID and killed by the mandatory fence after a `satp` change under Decision 9. Not adopted: (b) read the current CSR at walk start, (c) squash + re-issue, (d) a `satp` write implies drain-then-sweep.

### Decision 18 — L2 caps at 2M (Q18, ruled 2026-11-04, option (a))

The **L2 caps at 2M**: a 1G leaf fills the L1s natively; the L2 is filled only with the **2M unit containing the requested address**, derived from the same leaf, **on demand** (no eager 512-entry splinter); uniform L2 index from bits above the 2M offset, one probe. Settles the cap/breakdown point owed under Decision 6. Not adopted: (b) native 1G L2 entries, hash-indexed.

## 3. Vendor rationale (not normative)

The decisions above were checked against modern Arm Cortex-X/A IP and against AMD and Intel practice (research report cited in the header; the vendor facts below are rationale, not requirements):

- **Two levels, split fully-associative L1s, one shared L2, walker on L2 miss** is the common Arm pattern (X4/X925/A710/A720/A725); the MMUTC walk cache is named on X4/X925/A710 with no public size.
- **L2 at 2M (Decision 18).** AMD Zen: the L1 DTLB is fully associative and caches all sizes including 1G; the set-associative L2 DTLB caches 4K and 2M only and does not map 1G pages. Intel: a separate small 1G array at L1, and the shared second-level TLB (STLB) holds 4K and 2M only. Arm X925 is the dissent: its 8-way L2 holds all sizes including 1G and breaks blocks down for the L1 — but its set-index function is not publicly disclosed. Decision 18 follows the AMD/Intel shape because its index rule is statable in one line.
- **Native large pages in fully-associative L1s (Decisions 6, 14).** Arm A72/X925 and AMD Zen 4/5 all cache mixed sizes natively in fully-associative L1s; Intel avoids the mask by splitting L1 by size. The fully-associative choice is what keeps the masked match at one extra level of parallel compare with no priority tree (Decision 15).

## 4. Owed items and their disposition

| Owed item | Disposition |
|-----------|-------------|
| VMID width (Decision 7) | **Resolved by derivation at landing.** `VMIDWidth = 14` at RV64: the `hgatp` VMID field as implemented in the tree's own Spike (`riscv-isa-sim/riscv/encoding.h` `HGATP64_VMID` mask `0x03FFF00000000000` = bits 57:44 — the earlier "53:40" transcription was off by one field, corrected 2026-11-09; `triggers.cc` `VMIDMAX(HSXLEN)` = 14 at HSXLEN 64, 7 at 32). `ASIDWidth = 16` stands (`satp` bits 59:44, ITLB code). The width is a build-time parameter only in the sense that an RV32 build takes 7; no default was invented. |
| Walk-cache keying per stage (Decision 13) | **Resolved in the spec.** Walk-cache key is `(stage, level, VA-prefix, ASID, VMID, global)`: stage is VS or G, level is root/L2 or L1, the prefix is the VA/GPA bits above the level's offset, tags per Decision 7. A VS pointer and a G pointer for the same address are distinct entries. MMU spec §2.4/§3.4. |
| New misses after a fence mark must not coalesce onto pre-fence walks (Decision 9) | **Ruled Q21(a), 2026-11-06.** Each fence carries a generation; the miss queue and the coalescing table are stamped with the generation current at the miss's acceptance. A post-fence miss (new generation) never attaches to a pre-fence in-flight walk; it waits for its own walk. This is **not** Decision 9's rejected (d): nothing is killed at fill by generation — the generation gates attachment only, and fills are killed by the sweep. MMU spec §3.9. |
| VA-scoped fence kills a larger covering entry (Decision 8) | **Resolved by Decision 15.** Fill-time overlap eviction and fence-time overlap kill are the same rule stated twice: a fence whose address falls inside a larger entry's range kills that entry, at all four structures. MMU spec §3.9. |
| L2 tag scope for 4K entries (Decision 18 / spec §2.3) | **Ruled Q22(a), 2026-11-08.** The L2 match is the **exact size-masked block-base VA** (spec §3.1's rule restated for the L2) plus the Decision 7 tag triple; the entry holds the block-base VA (`vtag`). The drafted 10-bit `VA[38:29]` tag left `VA[20:12]` of a 4K VPN uncovered — two 4K entries sharing a set aliased (false-hit on the wrong paddr), so it was a correctness gap, not just a single-match ambiguity. Uniform index `VA[28:21]` and the 2M cap stand unchanged; the landed Inc 2 code is ratified. Not adopted: (b) L2 restricted to 2M-only entries, (c) re-index for full-VPN tag+index coverage (destroys the uniform index). MMU spec §2.3/§3.3. |
| T19 same-tags overlap stimulus (Decision 15 / spec §3.10) | **Ruled Q23(a), 2026-11-08.** The literal T19 sequence (a 4K fill landing inside a still-cached 2M entry, same tags) is **unreachable end-to-end on Sv39 request paths**: the size-masked match makes the covering entry answer the inner lookup first, a 2M leaf cannot coexist with inner 4K leaves in one page table, and a stale covering entry after a PTE rewrite keeps answering until the fence kills it (T09's surface). The overlap sweep is fill-path defensive hardware over every fill source and is pinned **helper-level** (both directions, scope rules, ITLB/DTLB symmetry); D15's single-match invariant is pinned end-to-end via the reachable different-tag-scope case. Landed Inc 4 tests ratified. Not adopted: (b) an architect-provided end-to-end stale-entry mechanism (none exists under the RISC-V fence discipline), (c) dropping the same-tags stimulus (loses direct guard coverage). MMU spec §3.10/§6.2 T19. |
| Combined vs single-stage tag scope (Decisions 7/13 / spec §2, §3.10) | **Ruled Q24(a), 2026-11-08.** "Same tag scope" is redefined as an **intersection test: two entries are the same scope iff some request's tag triple would match both** (`global` intersects every ASID; a single-stage entry's VMID 0 intersects every VMID; a combined entry's VMID — including VMID 0, a legal `hgatp` value — intersects only its own). The drafted "same ASID + VMID" test let a single-stage VS entry and a combined entry (same ASID, overlapping range) coexist and jointly match a VS request — a reachable D15 multi-hit under legal fence discipline (`hfence.gvma` correctly leaves VS-scope entries alive) — and could not tell a combined VMID-0 entry apart from a single-stage one. With the intersection rule every co-matchable pair is same-scope and overlap eviction forbids coexistence, so D15 is structural with zero new fields. Not adopted: (b) a stage/regime field on all entries with a regime-gated match (stronger coexistence, more hardware), (c) deferring to the Inc 7 grill (leaves D15 unsound meanwhile). MMU spec §2/§3.1 step 3/§3.10. |
| Walker-leg memory faults: access-fault codes (Decisions 12 / spec §3.7/§3.8) | **Ruled Q25(a), 2026-11-08.** A walker-leg memory fault (PTE-read access fault at the PL2 leg, PTE-store CAS PMA/PMP fault) carries the RISC-V **access-fault mcause of the original access type — 1 instruction, 5 load, 7 store/AMO** — added to the `FaultInfo` code family alongside the page-fault codes 12/13/15 and the two-stage 0x14–0x17; the AD-write fault is reported **immediately as a walker fault** and never folded into the CAS-mismatch retry (a CAS failure is a mismatch; a faulting write is not). Closes the Inc 6 F2 finding (spec §3.7 step 6 said "access fault" but §3.8's code list could not express one; the code's 4-retry-then-page-fault folding was wrong on both axes). Two-stage guest access faults (VS-stage analogues) are Inc 7 scope. Not adopted: (b) mapping walker-leg memory faults onto the page-fault codes 12/13/15 (software cannot distinguish access faults; conformance tests check mcause), (c) deferring the ruling to the Inc 7 grill. MMU spec §3.7 step 6/§3.8 steps 1+4. |
| Combined-entry VMID match (Decisions 7/13 / spec §3.1) | **Ruled Q26(a), 2026-11-09.** Combined-entry lookups enforce the **strict §3.1 rule: a combined entry matches only when `vmid == request VMID`** (a single-stage entry's VMID 0 matches on VMID not at all, unchanged); the landed T18 test stimulus — which pinned a vmid=3 combined entry answering a VMID-0 lookup, contradicting its own spec row ("the same VA **under the same VMID**") — is corrected to look up under the seeded VMID. Closes the Inc 7 plan gap: VMID-agnostic combined lookups let same-ASID different-VMID combined entries (legal cohabitants under Q24(a)) jointly match one lookup, a D15 hole that would need a priority rule to resolve — forbidden by Decision 15. Not adopted: (b) amending §3.1 to VMID-agnostic combined lookups, (c) collapsing all combined scopes per-ASID in overlap eviction. MMU spec §3.1 step 2. |
| G-sub-walk leaf fills on outer-walk fault (Decisions 12/13 / spec §3.8) | **Ruled Q27(a), 2026-11-09.** When a two-stage walk faults at the outer (VS) level after G sub-walks completed, those **GPA→PA leaf fills stand** — same rationale as §3.8 step 2's partial pointer fills (valid translations read successfully; §3.5: the G walk is a walk in its own right); only the faulting translation fills nothing and its pointer is never cached. Ratifies the landed Inc 7 interpretation. Not adopted: (b) rolling back / deferring G-leaf fills until the outer walk succeeds (loses caching benefit, needs deferral machinery). MMU spec §3.8 step 2. |
| Same-cycle PL2 response handling (Decision 10 / spec §1.6) | **Ruled Q29(a), 2026-11-10.** The walker is **latency-agnostic including latency 0**: an unclaimed `mmu_pl2_resp` is **held** until the issuing walker can claim it (the response FIFO stops dropping — pop only when deliverable / stage-aware delivery consults the staged walker state); a response is never dropped. Found by the Inc 9 Spike-gold step: the cachehier TB serves walker PTE-reads same-cycle (peek read-through), and `up_pl2_collect` popped the response before the staged `wait_resp` committed, dropping it — **every full-core walk wedged at the first real page-table walk** while the block harness's 3-cycle response floor masked it. §1.6's "the walker does not assume a fixed latency" is the governing law; the `L2_HIT_LAT = 10` figure does not license a minimum-latency requirement. Pinned by a same-cycle-serve walk-completion test. Not adopted: (b) TB-side-only fix (register the serve tap to ≥1 cycle — leaves the model fragile to any faster serve/bypass), (c) both (TB realism of the serve's latency is a separate routed timing item). MMU spec §1.6. |
| AD write-back implicit G-store permission + tinst taxonomy (Decisions 11/13 / spec §3.7/§3.8) | **Ruled Q30(a), 2026-11-10.** On a two-stage walk the Svadu A/D write-back is an **implicit STORE to the VS page table** and is permission-checked as one: before the CAS, the walker checks **G-stage write permission** for the VS-PT GPA (Spike re-translates the PTE GPA as a store first); a denial is a **walk fault (no fill)** with the **guest code of the original access** (0x14/0x15/0x17), `fault_addr2` = AD-target VS-PTE GPA >> 2, and **`fault_inst` = 0x3020 (write-back) / 0x3000 (implicit PTE fetch) / 0 otherwise** — fixed pseudoinstructions for implicit VS-page-table accesses, derived from walk context alone (Spike `mmu.cc` tinst formula; VS-stage fails, final-access G fails, single-stage faults, and hit-time faults keep 0/0). Closes the Inc 9 gold findings F1 (in-core MMU never populated `fault_inst`) and F2 (the permission check was missing entirely — the denial surfaced later at hit-time with a wrong descriptor and a wrongly-filled combined entry). Not adopted: (b) hit-time descriptor enrichment only (the walk fills an entry Spike never creates — TLB content diverges architecturally), (c) defer. MMU spec §3.7 step 2/§3.8 step 1. |
| `itlb_resp` carries the full `FaultInfo` (Decisions 4/12 / spec §1.4) | **Ruled Q31(b), 2026-11-10.** The I-side fault response census is **extended to the full `FaultInfo` descriptor** (`fault_code`/`fault_addr`/`fault_addr2`/`fault_inst`) — the bare code+addr pair structurally lost `fault_addr2`/`fault_inst` although §3.8 step 3 says the descriptor rides `itlb_resp` (an I-side two-stage fault could not attribute its stage). An authorized frozen-census change: ICache §1.6 + the W0 frozen-ports contract + the fetch/TWB consumers update with it. Not adopted: (a) routing the I-side descriptor gap to a later I-side round (nothing gold-covered mismatches today, but the interface stays wrong). MMU spec §1.4; ICache_Block_Spec §1.6. |
| Faulting pointer never cached; stage attribution in the descriptor (Decision 12) | **Resolved in the spec.** A pointer whose read faults is never filled into the walk cache; the fault descriptor attributes the stage by its code range (VS-stage fail vs G-stage fail) with `fault_addr2` carrying the faulting-PTE GPA on a G-stage fail, per ADR 0039. MMU spec §3.8. |
| Hit latencies, `DTLBPorts` re-derivation (Decision 4) | **Parameters with carried defaults, flagged as starting points.** L1 hit 1 cycle nominal (D-side; I-side 2-cycle request→response per ICache §4.1/§4.2); `DTLBPorts = 7` carried from Block §2.3 (ADR §15 R3 census), not re-derived. MMU spec §4. |
| Quantitative performance evaluation | **Deferred post-implementation**, as with ADR 0044's Q20: the size defaults in Decision 14 are starting points, and no net saving or hit-rate claim is made here. |

## 5. Consequences and follow-up work (not done by this landing)

- **New normative home.** [MMU_Block_Spec.md](../../../block_spec_cl/MMU_Block_Spec.md) carries the whole design: interfaces, state, walker FSM, fence discipline, parameters, test rows, rules. This ADR records the decisions; the spec states the mechanism.
- **Not done here, explicitly out of scope:** conforming edits to DTLBProbeCL (re-home `dtlb_req` / `dtlb_resp` to the in-core MMU; retire the TB-walker interface text), ICache (ITLB extension to native large pages: size field, masked match, Decision 15 eviction; `itlb_invalidate` pulse → Decision 8 fence forms), LSQv2 Block/Parent (no interface change — `translate_req` / `translate_result` are unchanged — but the DTLBProbe §1.2/§1.3 producer note and the `DTLBPorts` census home move with the DTLBProbe edit), and any code (`pymtl3/o3/itlb_cl.py`, `dtlb_probe_cl.py`, TB responders). The TB walker code stays in place, uncalled, until the code landing removes it. **TB-MMU disposition (ruled Q28(a), 2026-11-09):** "the code landing" applies to the **MMU-integrated cachehier TB only** — its translations come from the in-core MMU on both sides (the D-side `dtlb_req`/`dtlb_resp` producer is re-homed to the MMU there) and its TB walk path is never consulted. The **bare-metal TB keeps its TB-side MMU** (`up_tlb_resp` / `_sv39_walk` / `_sv39_walk_fetch` / `_two_stage_walk`) as its **permanent** translation source: it does not instantiate the in-core MMU's translation path and its harness-contract rows (the 1-tick `dtlb_resp` contract) stand unchanged. The TB walker is therefore dead code nowhere; the "zero live call sites" exit gate is scoped to the cachehier TB path.
- **Numbering note.** The next ADR number after the highest non-superseded ADR in the tree (0056, Accepted) is 0057. Two o3_execute files already share the number 0044 (the census ADR and the ORB-elimination ADR) — a pre-existing collision this landing does not repair.
- **Gates.** Gates 1–4 and `id_collision` are LSQv2/ADR-0043-scoped; the new spec matches no target glob and this ADR is not parsed by them. They were run as a regression check only: see the landing report.
