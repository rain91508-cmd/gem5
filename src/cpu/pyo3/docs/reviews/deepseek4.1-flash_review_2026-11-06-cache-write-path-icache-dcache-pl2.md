# Review 2026-11-06 — ICache / L1DCache / PL2 write-path evaluation (design + testbench)

> **Scope:** `docs/block_spec_cl/L1DCache_Block_Spec.md`, `PL2_Block_Spec.md`, `ICache_Block_Spec.md`
> (format/fill side), the CL implementations `o3/l1dcache_cl.py`, `o3/pl2_cache_cl.py`, and the block
> testbenches `o3-block-tests/{L1DCache,PL2,ICache,ICacheV2}/`. Cross-checked against the consumer contract
> (`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` §3.4/§3.5) where the cache specs delegate ordering.
> **Questions evaluated (user):** (1) can the dcache write interface complete out of order;
> (2) can same-cacheline writes merge into one write (a cacheline-size write merge path);
> (3) does the write response mean the write is completely written into dcache/pl2;
> (4) does the load/probe side bypass the accepted write.
> **Method:** spec-first (iron rule), then code, then tests. Test suites re-run this session (all green).

---

## Q1 — Can the dcache write interface complete out of order?

**YES — out-of-order write completion is the designed behavior, end to end.**

Evidence chain:

1. **Matching is by key, never by sequence.** `l1d_pl2_store_resp{idx, is_frag1, fault}` (PL2 §1.4)
   and `StoreDCacheResp{idx, is_frag1, fault}` (L1D §1.7) carry no seqnum (ADR 0022 routing). The
   PSQ consumer attributes responses via the outstanding-beat table (`idx` → `(tid, vsq_id)`) —
   PSQ §3.5 "Response consumption and the outstanding-beat table".
2. **Completion latency is path-dependent**, so reorder falls out naturally: PL2 store **hit** responds at
   exactly `accept + L2_HIT_LAT` (I7, §4.2); store **miss** responds at
   `max(fill_or_merge_complete + 1, accept + L2_HIT_LAT)` and, when `want_refill`, additionally gated on
   refill-push ACCEPT (§3.4). A later hit store completes long before an earlier miss store. The load
   channel states it explicitly (§1.2: "responses may arrive out of request order"); the store channel uses
   the identical response-pipeline-token / MSHR-waiter machinery.
3. **L1D passes completion order through — it does not reorder.** Every store completion transits the
   response FIFO in `l1d_pl2_store_resp` arrival order (L1D §2.5: per-channel FIFO order = enqueue order;
   §3.5 relay). Crucially, a store hit at L1D **never self-completes** (P1: completion only after PL2's
   merge), so there is no second, request-ordered completion point anywhere.
4. **Only intra-MSHR order is fixed**: coalesced waiters respond FIFO within one MSHR entry
   (PL2 §11.2 assumed decision). Cross-entry / cross-line / hit-vs-miss is unordered.
5. **The consumer is built for it**: the PSQ drain engine pops at accept-completion and keeps the `idx`
   reserved until the response drops the outstanding-beat record; ordering-sensitive operations (CBO,
   barrier/release stores) are gated on a `resp_frontier`, not on in-order responses (PSQ §3.5 issue gates,
   2026-11-04 rulings). Accept width `DcacheWritePorts = 1` serializes only the **accept** side (needed for
   merge order), not the completion side.

**Testbench gap (G1, medium).** No directed test asserts cross-store completion reorder (e.g., store A miss +
store B hit accepted later ⇒ `rec.store` delivers B first). Existing checks are per-store floors only
(`test_p2_9a/9b/9c`, `test_p2_3a`; `test_p2_8b`'s `by_idx` map is order-agnostic). The L1D `StubPL2`
(`L1DCache/conftest.py`) drains `out_store_resp` FIFO but can script any order — unused for reorder.
*Suggested:* one PL2 test (miss-then-hit ⇒ resp order reversed vs accept order) and one L1D test
(scripted out-of-order `L1DPL2StoreResp` through the FIFO, matched by `idx`).

---

## Q2 — Can same-cacheline writes merge into one write (cacheline-size write merge path)?

**PARTIAL — there is no merge at the L1D→PL2 store-request interface; merging exists at three interior
points and culminates in one cacheline-size writeback at the memory boundary. No proactive
write-combine buffer exists (Sbuffer = future work).**

| Level | Merge? | Mechanism | Tested |
|---|---|---|---|
| LSQ→L1D store req | **No** | one `StoreToDCacheReq` per store, `N_wr = 1` accept/cycle | — |
| L1D→PL2 store req | **No** | P1/I1: every store forwarded unconditionally, one resp per store | `test_ld_301`, `test_p2_8b` (2 same-line stores ⇒ 2 resps) |
| L1D data array | **Yes** | update-on-hit byte merge (I5) into the hit line or the staged refill (P4) | `test_ld_302`, `test_ld_501` |
| PL2 data array | **Yes** | byte-enabled hit-merge + `dirty=1` (§3.5); STORE-class MSHR coalescing: same-line store misses share ONE memory fetch, arrival-order waiter merge at install (I3/I5) | hit: `test_p2_4a/4b`; store+store coalesce: **NOT directly tested** (G2) |
| PL2 refill-push queue | **Yes — the literal "merge into one write"** | upsert by `line_addr` (§2.3): N pushes for one line collapse to ONE push carrying the newest post-merge content | `test_p2_8b` (2 stores ⇒ 1 push, merged bytes), `test_ld_504` |
| PL2→memory | **Yes, implicitly** | write-back dirty line: N partial same-line stores ⇒ exactly ONE `is_write, size=64` writeback per dirty eviction (I1) | per-victim only: `test_p2_5a`; "N stores ⇒ 1 writeback with all bytes" **NOT tested** (G3) |

The only explicit **cacheline-size write request** forms are (a) the dirty-victim writeback (§2.4) and
(b) the `ZERO` block form — `size == CacheBlkSize`, full-line overwrite **with no memory fetch**
(R3 ruling 2026-11-01, §3.5/§3.7; tested `test_p2_15a`, `test_ld_708`).

**Overlapping-lane rule:** same-line coalesced stores merge in arrival (program) order with later-wins on
overlapping bytes (§3.2) — sound because the PSQ drains in VSQ program order (PSQ §3.5).

**Open item:** the Sbuffer (write buffering / line merging / forceWrite) is explicitly future work
(PL2 §10, L1D §10); when it lands, I8's "no write buffering" census flips and Commit's
`has_stores_to_wb` gate must also see PL2/Sbuffer empty (LSQv2 §3.7(i)).

**Testbench gaps.** G2: STORE+STORE same-line coalescing into one MSHR with arrival-order overlapping
merge is not directly tested (`test_p2_2a` is load+load; `test_p2_2b` is load+store cross-class).
G3: "two same-line stores then dirty eviction/flush ⇒ exactly one 64B writeback carrying both byte sets"
is not tested.

---

## Q3 — Does the write response mean the write is completely written into dcache/pl2?

**YES for the cache hierarchy (both the PL2 copy and the L1D copy hold the bytes when the LSQ sees the
response). NO for memory — and there are four documented caveats.**

Normative chain:

1. **P1 (uniform completion = PL2 merge):** `lsq_dcache_store_resp` fires only after PL2's
   `l1d_pl2_store_resp`; early-complete-on-L1-hit is documented future work, not built (L1D §10).
2. **PL2 §1.4/§3.4:** the store resp is issued only after (a) the **merge commit** into `state_data`
   (hit merges commit at N+1; the I7 floor `resp ≥ accept + L2_HIT_LAT = accept+10` makes
   "merged before resp" exact) and (b) — when `want_refill` — the refill push has been **ACCEPTED** by
   L1D (the P3 gate). So at `l1d_pl2_store_resp` time the bytes are committed in the PL2 arrays with
   `dirty=1`.
3. **L1D copy at LSQ-response time:** store hit → update-on-hit committed at accept+1, ten cycles before
   the response arrives; store miss → the post-merge push is accepted (staged into `pending_refill`) before
   the resp gate opens, and the L1D response FIFO adds ≥1 delivery cycle, so `lsq_dcache_store_resp`
   fires at/after the edge that commits the staged line. P4 staged-refill forwarding makes the data
   observable even in the residual window. (Spec wording: the requester may observe completion once L1D
   "has been offered the post-merge line" — §1.4.)

Tested: `test_ld_303` (resp strictly after `l1d_pl2_store_resp`), `test_p2_3a` (resp ≥ push tick, exact
cycle `max(fill+1, A+L2)`), `test_p2_3b`/`test_p2_9c` (resp stalls until push ACCEPT under backpressure),
`test_p2_4a` (merge committed N+1, resp at exactly N+L2).

Caveats (all documented, none hidden):

1. **Not memory.** PL2 is write-back: the write sits dirty in PL2 until a later writeback/flush.
   (NC/IO are the exception — their resp follows the single memory transaction, §3.8.)
2. **Push gate is ACCEPT, not commit.** At the exact `l1d_pl2_store_resp` instant, L1D's array commit can
   still be one edge away; at the LSQ boundary the FIFO transit makes it committed. P4 covers the window.
3. **cbo CLEAN/FLUSH completion** (ack / store resp) = writeback **ACCEPTED** on `pl2_mem_req`
   (writeback-buffered), NOT the memory response (PL2 §1.9/§3.7).
4. **Fault:** a fill error on an allocate-and-merge store returns `fault=1` and installs nothing
   (§3.9) — a response arrived, but the write did **not** land anywhere.

---

## Q4 — Does the load/probe side bypass the accepted write?

**NO — accepted writes are visible to loads/probes via explicit merge/forwarding paths. Same-cycle
windows exist where an accepted-but-unmerged write is invisible, but they are spec-sanctioned
(LSQ owns cross-channel order) — with one documentation gap (F1) and one precision nit (F2).**

Forwarding / merge paths (write visible):

1. **L1D staged-refill forwarding (P4/I9):** a store accepted the same cycle as a `pl2_refill_push`
   merges into `pending_refill.line_data`; same-cycle loads/probes classify as staged hits and read the
   **merged** staged content. Tested: `test_ld_502` (load), `test_ld_503` (probe),
   `test_peek_staged_refill_same_cycle_store_merge`.
2. **L1D update-on-hit (I5):** the merge commits at accept+1; every later load/probe reads the merged
   arrays. Tested: `test_ld_302`, `test_peek_update_on_hit_incl_staged_merge`.
3. **PL2 merges-win-at-response-time (R3, 2026-11-01):** load waiter responses and refill-push payloads
   are computed from the **freshest merge state at response/send time** — `pl2_cache_cl.py` `_fresh_line`
   / `_store_overlay` overlay STORE-class MSHR waiters, staged intake hit-merges, and pending intake
   stores over fill data (used at `_resolve_fill` install base and `up_once_resp` waiter data). A load
   whose fill returns stale memory therefore can NOT bypass pending/committed writes. This was landed as
   bug fix R3 in the 2026-11-01 cachehier round (status.md).
4. **Probes never reach PL2 (P6)** — the probe side is L1D-only and covered by paths 1–2.

Same-cycle windows where the write is NOT yet visible (sanctioned):

- **L1D:** a load/probe classified in the same cycle as a store to a *committed* line reads pre-merge
  arrays (the merge is `next_store_merge`, committed at the cycle edge — §4.3 tick walk).
- **PL2:** hit loads capture data into the response token at S0; a same-cycle store merge commits at N+1
  and is invisible to that capture (§4.4(b)).
- Both are delegated explicitly: "cross-channel program ordering is LSQ-owned (RAW checks/replay)"
  (PL2 §2.6/§4.4(b)).

### Findings

- **F1 (documentation gap, medium — recommend a spec sentence).** R3's overlay is **unconditional**:
  `_store_overlay` merges every STORE-class waiter for the line regardless of program order relative to
  the responding load. An OLDER load racing a YOUNGER same-line store would therefore observe the
  younger store's bytes (a per-location coherence violation). This is currently unreachable **only**
  because the LSQv2 PSQ drain is retire-gated: `canWB` is set by the ROB-head retire walk and
  "drain consults the retire mark, never commit" (PSQ §3.4/§3.5), so a store cannot reach L1D/PL2 before
  every older load has already responded (loads retire with their data). Neither the L1D nor the PL2
  shared contract (§0.3 / §0.2, §5.1 R3) records this dependency — they cite only "RAW checks".
  **Risk:** the Sbuffer (PL2 §10) and any future non-retire-gated drain would break the assumption
  silently. **Recommendation:** add one normative sentence to the shared contract: "R3's merges-win
  overlay is WAR-safe only under retire-gated store drain (LSQv2 PSQ `canWB`); revisit before any
  write-buffering (Sbuffer) or speculative store drain is introduced."
- **F2 (precision, low).** L1D §4.3's same-cycle hazard list covers refill-staged content, cbo
  suppression, and "two stores cannot occur", but not the load/probe-vs-store-to-committed-line case
  (the sanctioned pre-merge read is stated only on the PL2 side, §4.4(b)). One sentence in L1D §4.3
  would make the L1D side self-contained.

### Testbench gaps (Q4)

- **G4:** the R3 stale-fill + pending-store overlay is never tested with **overlapping** bytes:
  `test_p2_2b` places the load at offset 0 and the store at offset 8 and asserts only the push content,
  not the load response data. The §5.2 claim ("a coalesced load that fills from stale memory must answer
  post-merge bytes") has no direct test. *Suggested:* load waiter + overlapping STORE-class waiter on a
  slow fill ⇒ load resp bytes == merged.
- **G5:** no L1D test pins the same-cycle store+load-to-committed-line window (the sanctioned pre-merge
  read) — worth a characterization test so a future forwarding optimization changes it deliberately.
- The integrated **cachehier** TB (real LSQ→L1D→PL2→mem, rv64ui-p 54/54) exercises the RAW/forwarding
  interplay implicitly, but no directed case targets the R3 window or WAR ordering.

---

## ICache side (context)

The icache is read-only from the core; its only write is the **line fill** — a full-line
tag/valid/data install from a coalescing MSHR (ICache §2.3/§3.6; synonym misses merge into one fill).
Q1–Q4 do not apply to a store interface that does not exist. The relevant cross-block write-path item is
the TB out-of-band fill read: `_ic_fill_read` / `_itlb_walk_mem_read` use the peek cascade
(`l1d.peek_line` → `pl2.peek_line` → mem) with the **L1D-before-PL2** freshness rule (shared §0 note) —
correct because every store travels L1D→PL2 (write-through), so L1D's copy is never older. Tested:
`test_peek_freshness_order_l1d_before_pl2` (L1DCache) + `test_pl2_peek_*`. ICacheV2's flush-epoch fill
rule (stale-epoch fills answer their waiters but never install — 2026-11-03 fixes) is orthogonal to the
write path and covered by its 27 tests.

## Testbench status (re-run 2026-11-06, project venv)

| Suite | Result |
|---|---|
| `o3-block-tests/PL2` | **55 passed** |
| `o3-block-tests/L1DCache` | **56 passed** |
| `o3-block-tests/ICacheV2` | **27 passed** |
| `o3-block-tests/ICache` | **63 passed** |

Structural note: L1D block tests stub PL2 (`StubPL2` scripted responder), PL2 block tests stub L1D —
the shared contract (P1–P8) is only exercised with both blocks real in the cachehier TB. The cross-block
behaviors this review asked about (OoO completion through the L1D FIFO, response ⇒ both copies, R3
overlay) have no dedicated joint block-level tests; G1/G4 are the highest-value additions.

## Summary answers

1. **OoO write completion: YES, by design** (key-matched responses, path-dependent latency, accept-side
   serialization only). Untested (G1).
2. **Same-cacheline merge: YES at the line/push/writeback level** (byte merges, STORE-MSHR coalescing,
   push-queue upsert ⇒ one push, dirty line ⇒ one 64B writeback), **NO at the store-request interface**
   (write-through: one request + one response per store). No write-combine buffer to memory (Sbuffer =
   future). Partially untested (G2, G3).
3. **Write response = fully written into dcache/pl2: YES** (PL2 merge commit + push-accept gate; L1D copy
   committed at/before the LSQ response) — **but not to memory** (write-back), and with the four caveats:
   push-accept≠L1D-commit (covered by FIFO transit + P4), cbo CLEAN/FLUSH = writeback-accepted,
   fill-fault ⇒ nothing landed.
4. **Load/probe bypass of accepted writes: NO** — staged-refill forwarding, update-on-hit, and PL2's
   R3 merges-win overlay make accepted writes visible; the same-cycle pre-merge windows are sanctioned
   by the LSQ-ownership ruling. One medium documentation gap (F1: R3's WAR-safety silently depends on
   the PSQ retire-gated drain) and untested overlay-overlap (G4).
