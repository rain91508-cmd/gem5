# 2026-11-06 Plan-Set — Sbuffer: L1D-owned cacheline write-merge buffer (grilled)

> **Grill status:** branches 1–6 locked by user decision (grill-with-docs session, 2026-11-06);
> branches 7–9 are the griller's recommended answers accepted by default (interactive dialog
> closed) — **object to any of 7–9 before implementation**.
> **Motivation:** user directive — a cacheline-size write merge buffer must exist, same-cacheline
> writes merge in program order, and the buffer must forward to the load/probe side. Instantiates
> the already-named §10 "Sbuffer" future item; reference model XiangShan `xiangshan-lsq-spec.md` §6.7/§6.8.
> **Baseline findings it resolves:** review 2026-11-06 F1 (R3 WAR-safety undocumented), G2/G3
> (merge paths untested), G4 (overlay overlap untested). It does NOT resolve G1 (OoO completion
> test) — that property is removed at the store-resp interface by D3 below and survives only on
> the load side and the PL2↔mem id channel.

---

## D1 — Goal (locked) — Early completion + merge bandwidth
Stores complete when the Sbuffer accepts them; same-line stores collapse into one cacheline write
to PL2. Classic Sbuffer value. Consequence: P1's "uniform completion = PL2 merge" is **amended**;
Commit's `has_stores_to_wb` must count the Sbuffer (the §10 fence-gate re-entry becomes mandatory).

## D2 — Placement (locked) — L1D-owned intake Sbuffer
The buffer sits at the L1D store port (absorbs at `lsq_dcache_store_pa_req` accept). Forwarding
hooks into L1D classification — the one point where load-hit, load-miss relay, VAProbe, and
`peek_line` all pass. P6 (probes L1D-internal) untouched. **The §10 note "Sbuffer = future PL2
enhancement" is re-owned to L1D** (both specs). L1D's scope statement changes: it is no longer a
pure pass-through slave; it owns one write-merge structure.

## D3 — Completion (locked) — complete at Sbuffer accept
`lsq_dcache_store_resp` fires at accept (+1 FIFO transit). Certifies: absorbed, byte-merged in
program order, will reach PL2/L1D-arrays. It does **NOT** certify "written into dcache/pl2" —
durability = the fence gate (`has_stores_to_wb` = SQ non-empty OR Sbuffer non-empty). NC/IO stores
bypass the buffer and complete at memory response (unchanged, G-44 one-shot). The store-resp
interface is now in-order at accept (1/cycle); the old OoO store-completion property (review Q1)
ceases to exist at this interface and survives only on the load channel and `pl2_mem_resp` ids.

## D4 — Merge & drain order (locked) — in-order merge, FREE/PLRU cross-line drain
- **Merge within a line:** arrival (= program; PSQ drains strictly in VSQ order) order,
  later-wins per overlapping byte. One entry per `line_addr`.
- **Drain across lines:** any drainable (non-ORDERED) entry may drain — free/PLRU victim
  (XiangShan §6.7 literal). TSO external-observer note: the L1D spec's "TSO issue cap" wording is
  relaxed to per-line program order; cross-line visibility order is not program order. Safe in
  this system because (a) the only external observers of cacheable memory are DMA (unmodeled) /
  other harts (none — private PL2, no snoop port), (b) device accesses are NC/IO and bypass the
  buffer (see D6), (c) barriers are enforced by D6 marks.
- **Consequence (accepted):** `resp_frontier`-based PSQ issue gates (2026-11-04 barrier ruling)
  no longer prove "store reached PL2" (resp = accept). Barrier ordering is re-pointed to the
  drain frontier via D6's ORDERED marks.

## D5 — Forwarding (locked) — parallel CAM, byte-level overlay, all four read paths
- Sbuffer CAM (per-entry `line_addr` + mask) compares in the SAME classification `@update_once`
  as the tag arrays (staged-refill pattern). No added latency (`L1_HIT_LAT = 1` unchanged).
- **Semantics = byte-level overlay, not hit-priority:** read result = array line (if hit)
  overlaid with the entry's `{mask, data}`; buffer bytes win where masked, array bytes fill the
  rest (words may be half/half). The buffer is strictly newer than the arrays for any byte it
  holds (arrays update only at drain; the entry frees only after that merge commits).
- Applied to ALL four paths: (1) load-hit extraction, (2) load-MISS response relay — **the R3
  merges-win overlay moves up from PL2 to L1D** (a stale fill can never bypass buffered writes),
  (3) VAProbe word extraction, (4) `peek_line` (TB freshness note becomes Sbuffer-first).
- **Hit rule:** hit iff arrays-hit OR buffer covers the whole queried span (arrays fill uncovered
  bytes); buffer-partial + line-absent-from-arrays = MISS, overlay applied at response.
- Same-cycle store intakes overlay like PL2's `_store_overlay`.
- **WAR invariant (F1, now normative in the L1D spec):** every buffered store entered via the
  retire-gated PSQ drain (`canWB`, ROB-head walk) ⇒ older than every unresponded load ⇒
  freshest-wins overlay is WAR-safe. This must be re-verified if the drain gate ever changes.

## D6 — CMO / fence / NC-IO (locked) — per-entry ORDERED marks
- One `ORDERED` bit per entry (barrier/release stores). ORDERED entries drain only when they are
  the **oldest live entry** — the "release store cannot become visible before the older stores it
  covers" ruling survives, re-pointed from `resp_frontier` to the drain frontier. Early completion
  is preserved even for barrier stores.
- `cbo.zero` absorbs as an ordinary full-line entry (`mask = all`, data = 0), then normal drain.
- `cbo.clean`/`cbo.flush` on a buffered line: the line's entry **drains first** (buffered bytes
  must survive the writeback), then the existing P8 dual-trigger reaction runs.
- `cbo.inval` on a buffered line: **drop** the entry (Zicbom-legal discard) + existing push
  suppression.
- NC/IO: bypass the buffer (one-shot unchanged) but issue only after all older live entries have
  drained (device-visible order).
- fence/Commit: `has_stores_to_wb` = SQ non-empty OR Sbuffer non-empty (PSQ/Commit spec change).
- `fence.i` unchanged: the peek read-through is Sbuffer-first (D5 path 4), preserving the
  2026-11-01 "fence.i needs NO D-side flush" ruling.

## D7 — Capacity / pressure (assumed; recommended — object if wrong)
`NumSbufLines = 16` (parameter; XiangShan parity), entry = `{line_addr, data(512), mask(64),
ORDERED, creation stamp}`. Absorb 1 store/cycle (`N_wr = 1` unchanged); drain 1 merged line
write/cycle (matches PL2's 1 store-accept/cycle). Work-conserving free/PLRU drain; ORDERED drains
when oldest. Full ⇒ `lsq_dcache_store_pa_req.rdy()` deasserts — backpressure, never drop (I10
discipline). No thresholds/timeouts in the CL model (liveness from work-conserving drain +
backpressure); record an RTL TODO for XiangShan's residency/replay timeouts.

## D8 — PL2 interface / what replaces P3 (assumed; recommended — object if wrong)
- **Drain unit = masked cacheline write**: `{line_addr, line_data(512), line_mask(64)}` on the
  L1D→PL2 store channel (new message form or extended `L1DPL2StoreReq`; scalar `size≤8` stores
  remain only for NC/IO and CMO beats). PL2 handling generalizes the R3 ZERO ruling:
  - `mask == all` ⇒ full-line overwrite (ZERO-form): install dirty, **no memory fetch**;
  - partial mask ⇒ byte-enabled merge on hit; on miss **one** STORE-class fetch-merge per line
    (the existing allocate-and-merge machinery — now per drain write instead of per store).
- **P3 (store-allocate via post-merge push) is retired** for Sbuffer-absorbed stores. The
  store-miss fetch-merge-push round trip disappears. L1D array install at drain: local masked
  merge if the line is valid in the L1D arrays; **no allocation** for absent lines (they live at
  PL2; later loads miss and fill with the normal load `want_refill` push, which is unchanged).
- The Sbuffer entry frees when the drain write is ACCEPTED by PL2 (handshake) and the local
  merge has committed. **`l1d_pl2_store_resp` is not emitted for drain writes** (fire-and-forget,
  like a writeback); a fetch-merge fill error has no architectural consumer (store completed at
  absorb) ⇒ sticky debug flag, same assumed decision as §3.9 writeback errors. CMO/NC
  `store_resp` unchanged. I10 is amended accordingly (drain writes = accept-then-effect inside
  PL2).
- PL2 §5.4 push-suppression policy: re-examined — store-driven pushes are gone entirely, so the
  policy retires with P3; load-driven pushes unchanged.

## D9 — Response/ack mapping (assumed; recommended — object if wrong)
Covered by D3/D8: per-store resp at absorb; no per-drain-write ack; CMO completions and NC/IO
resp unchanged. Out-of-order completion (old Q1) now exists only on the load channel and the
memory id channel (both key-matched, unchanged).

---

## Spec-change surface (implementation must edit specs FIRST, then code)

| Spec | Change |
|------|--------|
| `L1DCache_Block_Spec.md` | New §2.x Sbuffer structure + §3.x absorb/merge/drain/forwarding; P1 → "buffered write-through" (P1'); I10 store-resp timing = accept; §1.7 semantics; §1.16 peek = Sbuffer-first; F1 WAR invariant normative; §10 Sbuffer row → implemented, re-owned; §11.2 new assumed decisions (D4 TSO relaxation, D8 fire-and-forget) |
| `PL2_Block_Spec.md` | §0.2 P1/P3 text (P3 retired for stores); §3.5 gains masked-line-write form (mask=all ⇒ no fetch); §3.4 store-resp policy for drain writes (none); I8/§10 Sbuffer rows re-owned to L1D; shared peek note |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` | `has_stores_to_wb` += Sbuffer-empty; barrier issue gates re-pointed to drain frontier (ORDERED semantics live at L1D but the gate contract changes here) |
| `Commit_Block_Spec.md` | fence gate sees Sbuffer-empty (via `has_stores_to_wb`) |
| `o3_execute/CONTEXT.md` | Glossary: Sbuffer, absorb-completion, masked cacheline write, byte-level overlay, ORDERED entry (done this session) |

## Test-plan additions (block tests)

1. Absorb: N same-line stores ⇒ 1 entry, program-order later-wins on overlap; per-store resp at accept.
2. Drain: free/PLRU order across lines; ORDERED entry drains only when oldest; one line write/cycle.
3. Forwarding: all 4 paths (load-hit half-word overlay, load-miss response overlay on stale fill (= old G4), probe word overlay, peek overlay); hit rule matrix (arrays-only / buffer-full-span / buffer-partial+absent ⇒ miss).
4. CBO: clean/flush drain-first (bytes survive writeback); inval drops entry; zero absorbs as full-line.
5. NC/IO: issue gated on older-drained; one-shot semantics unchanged.
6. Backpressure: full ⇒ rdy deassert, no drop; PL2 backpressure ⇒ drain stalls, absorb continues until full.
7. Fence: has_stores_to_wb sees Sbuffer-empty; release-store ordering under free drain (D6).
8. PL2 side: masked line write hit-merge / mask=all no-fetch install / partial-mask fetch-merge; sticky fill-error flag; P3 store-push path removed (regression: no store-driven pushes).

## ADR offer

This decision set meets the ADR bar (hard-to-reverse: P1/I8/§10 ownership amendments; surprising:
accept-completion inverts the response semantics; real trade-offs: 3 placements, 3 completion
points, 3 drain orders were weighed). **Offered:** `docs/superpowers/o3_execute/adr/00XX-sbuffer-
l1d-write-merge-buffer.md`. Awaiting user go-ahead before creation.

---

## Gap ruling 2026-11-08 — span source for the §3.5 relay overlay (G-span)

**Gap (reported by the L1D implementer, stop-rule "spec ambiguous/contradictory"):** D5's relay
overlay needs the request's byte span to map the `L1DPL2LoadResp` payload onto line bytes, but the
response carried no address fields and the L1D clears the request at forward (I3: no miss tracking).
§1.6/§5.2 also still carried stale "relayed verbatim" prose (now fixed).

**Ruling (user, 2026-11-08): option 2 — span echo on the response.** `L1DPL2LoadResp` gains
`phys_addr`/`size`, echoed from the same record the response is built from (MSHR waiter / hit token /
NC slot — all already hold them), i.e. the existing `cflow_hint` echo pattern (G-41). Consequences:
I3 stays intact (nothing tracked at L1D — the span rides the response); D5 unweakened; rejected
options were the L1D span memo (mini-miss-tracking, conflicts with I3) and dropping the overlay
(reopens review gap G4/F1). Spec amendments landed: PL2 §1.2, L1D §1.9/§1.6/§3.5/§5.2.

---

## Acceptance-round rulings 2026-11-08 (gap-and-open-issues grill closure)

1. **Acceptance gate (Q1):** full cachehier riscv-tests regression (rv64ui/um/ua/ud/mi/si/uc) + the
   gap tests below. `rv64ua-p-lrsc` TIMEOUT = documented pre-existing flake (bounded triage only).
2. **Gap tests (Q2, all four):** (a) G3 — N same-line stores ⇒ one dirty line ⇒ exactly ONE
   writeback (PL2); (b) I11 tripwire — PSQ drain never issues before its entry's `canWB` (the
   retire-gate the overlay's WAR-safety depends on); (c) G1-remnant — two load misses may complete
   out of request order, key-matched (PL2); (d) free-drain order — a stalled entry may be overtaken
   (locks D4's deliberate non-FIFO).
3. **Dead paths (Q3): DELETE.** The PL2 legacy scalar store branch (former §3.5 kind 4), the
   scalar-ZERO legacy form, and `L1DPL2StoreReq.want_refill` are removed; a `line_mask == 0`
   cacheable store beat is now a protocol violation (PL2 §3.5 step 4 rewritten accordingly).
   `barrier` stays (spec'd for the LSQv2 PSQ producer; v1 ties `False`); `pyo3_cpu_cl.use_o3` dead
   path is pre-existing and outside ADR 0045 scope. Tests that drove scalar stores rewrite onto
   drain-write forms or delete as superseded by `TestP217`.
4. **Red triage (Q4): bounded, in the acceptance round** — lrsc: confirm the pre-existing signature
   (fix only if ADR-0045-caused); O3Control 6: confirm/refresh the stale-expectation baseline;
   IEW copy-tree artifact: record the workaround in `pyo3-debug/TRAPS.md` (run IEW on canonical via
   a verification agent — copy trees hit a pymtl3 class-identity split).
5. **Ratification + hygiene (Q5):** D7–D9 ratified exactly as implemented; `ResponseBufferDepth`
   inconsistency fixed to 4 (L1D §0.1/§2.5 were stale vs §7/code); re-entry hazards need no further
   action (I11's void condition normative; VLEN/`bank_map` vector-beat merge stays the §10
   follow-up).
