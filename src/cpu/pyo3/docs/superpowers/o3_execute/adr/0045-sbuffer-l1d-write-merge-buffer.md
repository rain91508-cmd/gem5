# ADR 0045: Sbuffer — L1D-Owned Cacheline Write-Merge Buffer with Read Forwarding

> **Status:** Implemented (code landed 2026-11-08 in three verified merges: PL2 drain-write + interfaces,
> L1D Sbuffer, fence-gate wiring; grilled 2026-11-06, branches 1–6 explicitly chosen by the user,
> 7–9 accepted by default; **G-span gap ruled 2026-11-08** — `L1DPL2LoadResp` echoes `phys_addr`/`size`
> for the relay overlay, see the plan-set's gap-ruling section).
> **Decides:** the §10 "Sbuffer (write buffering, line merging, forceWrite)" future item is
> implemented as an **L1D-owned intake write-merge buffer** with absorb-completion, free/PLRU
> cross-line drain, and byte-level overlay forwarding on all read paths.
> **Decision record (authoritative detail):**
> [`plans/2026-11-06-plan-set-sbuffer-write-merge-buffer.md`](../plans/2026-11-06-plan-set-sbuffer-write-merge-buffer.md).
> **Related:** [ADR 0018 (cbo as store)](0018-cbo-as-store.md),
> [ADR 0022 (bit-field tag scheme)](0022-bit-field-dcache-dtlb-tag-scheme.md),
> [ADR 0043](0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §14 G-2/E5,
> `docs/block_spec_cl/L1DCache_Block_Spec.md` (P1/I5/I8/I10/§10/§11.2),
> `docs/block_spec_cl/PL2_Block_Spec.md` (P1/P3/I8/§3.4/§3.5/§5.4/§10),
> `docs/reviews/review_2026-11-06-cache-write-path-icache-dcache-pl2.md` (F1),
> reference model: `docs/xiangshan/xiangshan-lsq-spec.md` §6.7/§6.8.

## Context

The 2026-11-06 write-path review established that the current write path completes writes out of
order, merges same-cacheline writes only implicitly (dirty line + push-queue upsert), ties the
store response to the PL2 merge (P1), and has no write-buffer forwarding (loads/probes rely on
array updates, staged-refill forwarding, and PL2's R3 merges-win overlay — whose WAR-safety
(F1) depends silently on the PSQ retire-gated drain). The user directed a **cacheline-size write
merge buffer** in which same-cacheline writes merge **in order** and which **forwards to the
load/probe side**. Both block specs already name an "Sbuffer" as future work but place it at
**PL2** — which cannot forward to probes (P6: probes are L1D-internal), and the XiangShan
reference (§6.7) places it next to the StoreQueue with forwarding-source status, merging same
lines in arrival order.

## Decision

1. **Placement: L1D-owned intake Sbuffer** (absorbs at `lsq_dcache_store_pa_req` accept). The
   §10 note "Sbuffer = future PL2 enhancement" is **re-owned to L1D**. P6 stays intact.
2. **Absorb-completion:** `StoreDCacheResp` fires at buffer accept. It certifies absorption +
   program-order merge, NOT presence in the arrays/PL2. P1's "uniform completion = PL2 merge" is
   **amended**; durability moves to the fence gate (`has_stores_to_wb` = SQ non-empty OR Sbuffer
   non-empty). NC/IO keep one-shot semantics and complete at memory response.
3. **Merge/drain order:** same-line stores merge in arrival (= program) order, later-wins per
   overlapping byte; cross-line drain is **free/PLRU** (XiangShan literal). Cross-line visibility
   order to PL2 is therefore NOT program order — a deliberate TSO relaxation, safe here because
   cacheable memory has no external order-sensitive observer (private PL2, no snoop port; devices
   are NC/IO, which bypass the buffer and issue only after older entries drained).
4. **Forwarding = byte-level overlay, all four read paths** (load-hit extraction, load-miss
   response relay — the R3 overlay moves up from PL2 to L1D —, VAProbe word extraction,
   `peek_line`): parallel CAM lookup in the classification pass; buffer bytes win where masked,
   array bytes fill the rest (not a hit-priority mux). Hit iff arrays-hit OR the buffer covers
   the whole queried span. **WAR invariant made normative:** buffered stores entered via the
   retire-gated PSQ drain are older than every unresponded load (F1 dependency is now stated).
5. **Ordering marks:** `ORDERED` entries (barrier/release stores) drain only when oldest — the
   successor to the `resp_frontier` issue gates, which provably weaken under absorb-completion.
   `cbo.clean/flush` on a buffered line drain that entry first (data must survive writeback);
   `cbo.inval` drops the entry (Zicbom-legal discard); `cbo.zero` absorbs as a full-line entry.
6. **Drain unit = masked cacheline write** `{line_addr, 512-bit data, 64-bit mask}`:
   `mask == all` ⇒ full-line overwrite (generalized ZERO form, no memory fetch); partial ⇒
   byte-merge / one fetch-merge MSHR if PL2 lacks the line. Fire-and-forget (no drain resp;
   fill-error = sticky debug flag, §3.9 pattern). **P3 (store-allocate via post-merge push) is
   retired** for absorbed stores; the L1D merges locally at drain if it holds the line and never
   allocates.
7. **Capacity:** 16 lines (parameter), 1 absorb + 1 drain per cycle, full ⇒ backpressure
   (never drop). No CL-model thresholds/timeouts (RTL TODO: XiangShan residency/replay timeouts).

## Considered Options

- **PL2-owned Sbuffer** (the old §10 wording) — rejected: probe forwarding is impossible under
  P6 without a cross-block query channel (schedule-loop risk) or an L1D shadow (coherence
  duplication).
- **LSQ/PSQ-side Sbuffer** (XiangShan literal placement) — rejected: probes/loads are
  cache-side; the forwarding view would still have to reach L1D, splitting the structure.
- **Complete at drain-to-PL2** — rejected: forfeits early completion; the buffer becomes a
  traffic compressor only.
- **Strict FIFO cross-line drain** — rejected for fidelity to the XiangShan reference and HOL
  avoidance; its ordering duty is transferred to ORDERED marks instead.
- **Force-drain-all (flushSb) for barriers/CMOs** — rejected: per-entry marks preserve early
  completion even for barrier stores with less drain traffic.

## Consequences

- Spec edits land **before** code (plan-set's spec-change table): L1D (new Sbuffer sections,
  P1', I10, peek note, F1 invariant, §10/§11.2), PL2 (P3 retired, masked-line-write form,
  drain-write policy, §10 re-ownership), PSQ (`has_stores_to_wb` += Sbuffer-empty; barrier gate
  re-pointed to drain frontier), Commit (fence gate).
- The old OoO store-completion property (review Q1) ceases to exist at the store-resp interface
  (accept is in-order); it survives on the load channel and `pl2_mem_resp` ids. Review test-gap
  G1 shrinks accordingly; G2/G3/G4 are covered by the new test plan (plan-set §Test-plan).
- Re-entry hazard recorded: if the PSQ drain gate ever stops being retire-gated (speculative
  store drain, or a differently-fed buffer), D5's freshest-wins overlay becomes a WAR coherence
  hole and must be re-designed with age-qualified merging or load replay.
