# ADR 0052: The Fetch Target Is the Unit of the Front End's Byte Stream

**Status: ACCEPTED (user rulings 2026-10-10 and 2026-10-11). I1 (geometry derived from the dispatch
width), I2 (a width on the memory request, raw bytes back, the trace truncation fixed) and I3 (D8 —
Fetch's address dedup deleted, the prefetch-buffer depth and bound stated) are LANDED. D6's demand
deletion and D3/D4's two assemble stages are open as I4, together with the FIFO hygiene of I5 and the
spec/comment sweep of I6. D6a records why the peek's advance could not be tightened in I3, and what it
must be tightened *with*.**

This ADR supersedes **ADR-0051 C5 and C7** and retires **ADR-0018's** line-straddle machinery as a
mechanism rather than as dead code. ADR-0051's keying law (`key = pc + sz − 2`, the record slot *is*
the key slot, `end_pc = key + 2`, FT membership by key) is **not** changed by this ADR — everything
here is built on it, and the governance clause on that scheme still applies.

## Context

ADR-0051 C7 made the cache line a constraint on the fetch geometry: `cfg_cache_blk_size >= FT_SIZE`
became a construction-time raise, justified because "a line end is also a window end", which is what
made the peek's start-covering form correct and ADR-0018's tail-merge unreachable. That was a sound
argument about a design in which **the line was the fetch unit**.

While designing the next front-end increment, three measurements said the fetch unit should be the
fetch target instead, and that the line constraint falls away with it.

**A. The line was never the problem; a handover forfeits the cycle.** Command for every number in this
section:

```
PYO3_PYMTL3_COPY=$PWD/sa-ft-coupling-pymtl3 PYMTL3_DETERMINISTIC_SCHED=1 \
PYMTL3_SCHED_PERM_SEED=1 PYMTL3_SEED=0 PYTHONHASHSEED=0 \
/home/chenpeng/gem5/venv/bin/python /tmp/ft_census.py <elf> --max-cycles 60000
```

| program | cycles | insts/FT | insts/cycle | walk forfeited by a buffer miss | of which the line was already in hand | real byte waits | no-head | FT-boundary stop |
|---|---|---|---|---|---|---|---|---|
| `rv64ui-p-add` | 2453 | 9.24 | 2.48 | 901 (36.7%) | 365 (14.9%) | 536 (21.9%) | 298 (12.1%) | 55 (2.2%) |
| `rv64uc-p-rvc` | 1666 | 7.03 | 1.44 | 574 (34.5%) | 222 (13.3%) | 352 (21.1%) | 159 (9.5%) | 153 (9.2%) |
| `median` | 48249 | 4.30 | 0.92 | 19276 (39.9%) | 10295 (21.3%) | 8979 (18.6%) | 1650 (3.4%) | 4640 (9.6%) |
| `memcpy` | 37836 | 5.28 | 0.76 | 6329 (16.7%) | 1863 (4.9%) | 4466 (11.8%) | 179 (0.5%) | 2236 (5.9%) |
| `dhrystone` | 120000 (not halted) | 9.85 | 1.75 | 25526 (21.3%) | 13623 (11.4%) | 23526 (19.6%) | 8251 (6.9%) | — |

The instrument was proved inert before use: canonical and the instrumented copy produce **identical**
committed streams on `rv64ui-p-add` and `rv64uc-p-rvc`
(`tools/run_o3_trace.py … --no-ifc-trace --no-line-trace --seed 1`, normalized by dropping `seq=` and
the `(a3=P…)` annotations), and counters reproduce across processes under pinned seeds. Cycle figures
are this harness's base, not `run_o3_trace.py`'s (#57).

The largest single number is a **control artifact**: the pre-loop test (`per_thread_fetch_cl.py:1273`)
calls `_fetch_cache_line` and then `return`s *unconditionally*, so a cycle in which the shadow buffer
already held the wanted line — no request issued, nothing missing — still produces zero instructions.
5–21% of every program's cycles are lost that way. ADR-0051 C7's raise was built to make a line-sized
buffer adequate; the measurement says the line-sized buffer is adequate *and* forfeits cycles at its
own boundary.

**B. The one-FT-per-cycle coupling is second-order, not the dominant loss.** This ADR's plan set out to
lift it. The stop fires with budget left on 2.2–9.6% of cycles, and `add`/`dhrystone` average 9.2–9.9
instructions per fetch target — **above** `MaxWidth = 8` — so consuming one FT per cycle costs those
programs nothing. It binds on branch-dense code only (`median` 4.30, `memcpy` 5.28).

**C. An FT's range is normally its whole window, and never crosses one.** `bac_v2_cl.py:1258-1260` —
a terminal exists only when a member is *predicted taken*, and then `end_pc = wbase + 2*(offset+1)`;
`:1270-1274` — with no taken member the FT runs to the window edge, so a predicted-not-taken member is
interior and does **not** cut the FT. The successor's `start_pc` equals `end_pc` on fall-through, i.e.
the next window base. So the ranges of fetch targets and the ranges of windows coincide except after a
taken exit, where the FT is a *prefix* of its window and the path leaves the rest of it. That is the
fact that makes an FT-shaped fetch unit no more expensive than a window-shaped one, and in the taken
case cheaper, since the bytes after a taken branch are never fetched.

## Decision

**D1 — The fetch target is the fetch unit.** One FT in the FTQ corresponds to one entry in the
prefetch stream and one assemble stage. The delivery FIFO is therefore **1:1 with the FTQ**; the peek
cursor fills it, the head drains it.

**D2 — The request carries a WIDTH, the response carries that many raw bytes, and nothing on the interface names a fetch target** (amended 2026-10-11 after the cache model was read: the original form of this decision — "uniform window request, `ft_len` stamped on the entry" — is not what is built or ruled). `FetchToICacheReq.icache_req_size` says how many bytes are wanted at an address aligned to it, and `ICacheCL` answers with exactly those bytes on **both** the hit path (`:608`) and the memory-fill path (`:504`). The default is the whole line, so every existing caller is unaffected until I4 switches the front end's request width; the fetch target's own byte count is **not** an interface field, because Fetch already holds `start_pc`/`end_pc` for the FT it is assembling and the one it is prefetching, and computing `ft_len = end_pc - start_pc` locally avoids making an MSHR carry predictor state through a multi-cycle miss to return it for a target that may have been squashed.

Four consequences, all landed with I2:

- **Coalescing is by line *and* width.** One line, two widths, one MSHR would answer a waiter with bytes it never asked for, so the guard at `icache_cl.py`'s `_extract_vtag(m.vaddr) == vtag` gained `m.size == req.icache_req_size`.
- **The MSHR remembers the width** (`_MSHREntry.size`), because a miss is answered cycles after the request that set it.
- **A width must be a power-of-two divisor of the line, and a narrower-than-line request must be aligned to it** — `_extract_window` raises otherwise. That is what makes a sized read a shift and a mask instead of a byte gather, and it is the same property that lets the front end name a window without describing a range. **A full-line request is exempt**: it has no window to be aligned to, and the pre-existing semantics are "the stored line, whatever byte of it the caller named" (I-27 coalesces a waiter at `base + 4`). Making the law universal broke that test on the day this landed, which is the reason the exemption is written down rather than inferred.

**D8 — Fetch never coalesces: one request per fetch target, even inside one line** (ruled 2026-10-11). Each FTQ entry gets its own prefetch and its own PDB entry, **even when two fetch targets fall in the same cache line or in the same `FT_SIZE` window**. Stated as a deliberate trade: the cost is more requests on the I-cache port, the benefit is that the PDB is 1:1 with the FTQ, so no fetch-side structure has to reason about which of several fetch targets a stored payload belongs to.

Consequences of taking the cost:

- **Fetch's dedup is deleted, not repaired.** `_icache_buf_has_pending` and the fetch-buffer-presence check in `_issue_peek_icache_request` are exactly the coalescing this ruling forbids, so they go away with I3. This **inverts** the increment originally planned as "extend the dedup to `DataValid`": the hole where a `DataValid` entry was invisible to a re-request (`per_thread_fetch_cl.py:2695-2714`, and C6 above) becomes unreachable by construction rather than fixed, and `miss_no_slot == 0` stops being evidence about it.
- **Duplicate fetches of one window are legal traffic, not a bug**, including the self-window taken-jump case and the two-windows-of-one-line case. Any correctness argument that leaned on "we would never ask twice" is void.
- **Coalescing survives only inside the cache**, where the MSHR may merge same-line misses so a line is filled from memory once. That is a cache-internal optimization and does not contradict D8 — but it means the cache must answer each waiter with *its own* window, which is `_MSHREntry.waiter_vaddrs` and the reason `m.vaddr` alone was wrong for the fill response.
- **Port pressure is now a first-class budget.** At one FT per cycle consumed, the sustained request rate is one per cycle at `FT_SIZE = 32`, so the arbitration that D6 removes is what keeps this affordable at all.
- **Memory traffic stays line-granular.** The fill is a whole line; only the cache→fetch payload shrinks, so the extra requests a sub-line read implies are confined to the L1 port and do not multiply bus traffic.

**D3 — Two assemble stages `AB0`/`AB1`, each holding one FT, each stamped with its FT.** The walk reads
`AB0 ∪ AB1`. On `AB0`'s exhaustion `AB0 ← AB1` and `AB1 ←` the stream head — a register move, in the
same cycle, which is the direct answer to measurement A. **No carry register and no residue**: the
mechanism ADR-0051 D4 introduced, and the lifetime rule #89 pinned, are retired, not widened. A stage
is stamped *the FT it holds*, never *the address range it covers* — see Consequence C3 for why that
distinction is load-bearing.

**D4 — Attribution is the key against the stage, and the stage's stamp is the answer.** For each
assembled instruction, `key = pc + sz − 2` (BAC §0.2(1), unchanged); the owning FT is the stage whose
range holds the key. The straddling branch resolves as FT-A's last granule being `AB0`'s and its key
being `AB1`'s slot 0, so it takes the successor's `bb_idx` — the same answer ADR-0051 §0.2(6) demanded,
reached without waiting for the successor to become head. **No `bb_idx` is stored in a residue buffer,
and no FTQ lookahead is added.**

**D5 — Assembly consumes one fetch target per cycle.** B is the reason, stated rather than buried: this
ADR does **not** lift the one-FT-per-cycle cap. Multi-FT consumption would need a range read of the FTQ
chain, a bulk-retire release law, and the double-release risk that goes with them, to buy the 2.2–9.6%
of cycles measurement B attributes to the boundary. It is deferred, not rejected; if it is taken up it
is a separate ADR.

**D6 — One requester, driven by the FT stream.** The in-walk demand request (`:1278`, `:1568`, `:2414`)
and the demand-XOR-peek port arbitration (`:1925`) are deleted. The FT stream is the only thing that
names an address to the I-cache. This is a correctness requirement of D3, not an optimization: D1's
`AB1` must hold the *successor's* bytes during the predecessor's cycle.

**D6 lands in two steps, and the first step keeps demand.** Measured 2026-10-11 while building I3. The
requester cannot lose the demand site until the *store-to-fetch flush* has a re-arm rule, because
`flush_fetch_buffers` clears the fetch buffers and the prefetch buffer but never moves the request
cursor: the FT under the PC has been requested and forgotten, and only the demand site can ask again.
`fence.i` reaches the same state through `do_squash`, which *does* reset the peek, which is the
asymmetry that makes this invisible on most programs.

**D6a — the peek cursor's ADVANCE is decoupled from the ISSUE, and must stay so until the FTQ pop is
retriable.** The natural strengthening of D6 — the cursor advances *because* a request was granted, so
no fetch target can be passed without its bytes being asked for — was built and it deadlocks. Two facts
collide:

1. The storage manager may **refuse** a pop whose head is the peek cursor (`_next_read_stall`,
   `storage_manager_cl.py:820-828`), and it then clears the buffered pop request anyway
   (`up_storage_manager`, "Clear pending pop_fronts"). **A refused pop is a lost pop.**
2. Fetch's single-owner guard `_state_pop_owner_ft` holds the popped FT's `end_pc` for exactly one
   cycle, so a lost pop is retried at most one cycle later — against a head that may already have
   moved.

Under the old law (1) never fires, because the unconditional advance means head and peek are never
equal when a pop arrives. Under advance-on-issue it fires repeatedly, and the retry either strands the
FTQ head or double-pops it; the measured outcome is a hole in the FT stream — Fetch's PC left *behind*
the head's `start_pc` — and the thread parks in the lower-bound arm of `_fetch` until the arena
saturation forward-progress assert fires. `rv64uziccid-p-ziccid` went 204/204 → ERROR, and
`rv64ui-p-memcpy` stopped halting; restoring the decoupled advance returns both (`ziccid` PASS 7466,
`memcpy` HALTED EXIT=1 37839, `add` 2453 — the last two identical to pre-I3).

The consequence for I4 was stated here as a pairing — {advance-on-issue, retriable pop} must land
together — and **D9 answered it by removing the premise**: the pop is no longer refused at all, because
the cursor the read-stall existed to bound is gone. Where a refused pop used to be cleared anyway
(`up_storage_manager`'s "Clear pending pop_fronts"), that code path is now retired with the stall.

**D7 — `FT_SIZE` is derived from the dispatch width, and the cache line stops being a front-end
concept.** `FT_SIZE = next_pow2(MaxWidth * 4)`; `MaxWidth` is one parameter feeding fetch, decode and
dispatch and may be non-power-of-two. `cfg_cache_blk_size` becomes a fixed 64 B constant that Fetch
never reasons about. **ADR-0051 C7's construction raise is superseded by its opposite**: the check is
now `FT_SIZE <= CacheBlkSize` read as a bound on the *width* (MaxWidth ≤ 16), not on a tunable line
size.

**D9 — The FTQ head and the prefetch-buffer head are one pair, and the pair pops into a stage** (ruled
by the user 2026-10-12, after measurement refuted the plan's account of how `AB1` learns its fetch
target). This replaces D3's *storage* description and retires ADR-0017/0018's free-running peek as a
positioning law:

- **The PDB holds the bytes of the next N FTQ entries, in FTQ order.** Entry *k* corresponds to chain
  position *k*; requests are issued one per fetch target in that order (D8), so the alignment holds *by
  construction* and is never inferred. PDB depth matches the I-cache's outstanding capacity, since
  responses may land out of order.
- **`AB0`/`AB1` are the two consumption positions, not a second buffer tier.** Consuming the fetch target
  in `AB0` pops the FTQ head **and** the PDB head together into `AB1`; when `AB0` is empty (cold start,
  post-flush, post-redirect) the pair pops straight into `AB0`. Each stage carries the FT's stamp —
  `{bytes, fault, ft_start, ft_end, bb_idx, window_base, slots_valid, is_branch, branch_taken,
  pred_target}` — because it arrived with it.
- **The straddle stops being a mechanism.** `AB1` *is* the successor fetch target, so the instruction whose
  head is `AB0`'s last granule and whose key is `AB1`'s slot 0 assembles in the cycle it is reached, with
  the successor's row, with no carry, no merge register and no cursor to name it.
- **Consequence, accepted rather than discovered later: an FTQ entry cannot be released before its bytes
  have landed.** Memory latency therefore propagates into FTQ occupancy, and FTQ-full stalls BAC's
  finalize (delta §3.9). That is the honest behaviour — the FT stream and the byte stream are one stream
  — and it makes the **armed** configuration (`PYO3_L2=1`, L2 in the loop) part of this decision's gate.
- **The store-to-fetch flush keeps its asymmetry and the pairing survives it:** `flush_fetch_buffers`
  clears the data side and leaves the FTQ entries valid (the predictions did not change), and the request
  cursor **re-arms to the fetch target owning `_pending_pc`** — seating the cursor back on the head, which
  is what restores the *positional* alignment (ruled 2026-10-12: the pairing is positional and must hold;
  a target's name may only be consulted to assert it, never to select the entry to pop).

**What D9 retires:** the SM's read-stall and its pop refusal (`storage_manager_cl.py:820-828`, which
clears a buffered pop even when it refuses it — a refused pop is a lost pop), and with it D6a's deadlock
trigger, the {advance-on-issue, retriable pop} pairing, and open items #98 and #88. The FT carry trio
(`_hold_ft_carry`/`_carry_due`/`_complete_ft_carry`), `_prepare_merge` with the merge register and the
boundary rotation, and the address-compare handover in `_fetch_cache_line` all go as mechanisms, not as
dead code.

**Why the alternative failed, in one measured line:** stamping `AB1` from the free-running peek was built
first. On `rv64uc-p-rvc` the guard that refuses to guess fired 17,105 times and the straddle completed
**zero** times; the stuck state was `head=(0x80001ffe,0x80002000), key=0x80002000, peek=0x80002040` — the
peek cursor had drifted two entries past the head, because it advances once per cycle whatever
consumption does. A cursor that free-runs cannot be "the next fetch target".

**D9's build order, corrected before coding (2026-10-12).** The first draft of the step list put the pair
pop second and the single requester last. That order is impossible: `head <-> head` correspondence is
asserted *by construct*, and the construct is one allocator that requests each fetch target in FTQ order.
Today two sites allocate, and they do not produce FT order. The requester runs at the END of `tick()`
(after the walk), and it never names the head's own range — the unpositioned cursor seats itself and asks
for nothing, and afterwards it advances once per cycle whatever consumption does. So the entry for the FT
the walk is standing on is appended by the **demand** site, which can fire several cycles after the cursor
has already appended the entries of younger targets. The PDB FIFO is therefore in *request* order, which
this model does not guarantee to be FT order. The steps are:

1. **D9.1 — the entry names its FT, and delivery is ordered.** The stamp is created at allocation from
   the FTQ entry the requester names, and a response marks that entry and nothing else; only the head's
   response reaches a stage. This deletes the order-blind direct shadow write, which is I5's remaining
   content. No reader of the stamp yet.
2. **D9.2 — one requester** (LANDED 2026-10-12, in a form this list did not predict). The demand site
   stops allocating, the SM's read-stall and the pop's dependence on the cursor are retired — which is
   D6a's pairing, answered by deleting its premise — and the cursor advances only on a granted
   allocation. **What the list got wrong: the cursor alone is not a sufficient ledger.** The first cut
   asked exclusively for what the cursor names, and `rv64uc-p-rvc` stopped committing at 0x8000019c:
   the cursor had advanced off the end of the chain (its node's forward link is the free-list pointer
   once the node is recycled), and the only thing that could re-seat it was a new FTQ append — which
   cannot happen while the FTQ is full and BAC is waiting on fetch. So the requester keeps D6's
   head-first rule, and the test it applies is by NAME, not by position: *ask for the walk's own target
   when nothing covers it* — no entry in the ledger names it, and no stage holds its window. That is
   what replaces the deleted demand site, and the name test is what stops it issuing a second entry for
   one target. The cursor then does one more thing than the list allowed: it **steps over** a target the
   ledger already names, because staying there would be a livelock. **What this step claimed for itself —
   "PDB order == FTQ order after this step" — was an argument, not a result, and the instrument D9.3
   asked for found it false on one program** (see the D9.2 amendment below): one allocator and one target
   per grant is not sufficient, because the cursor can name a target the ledger has *forgotten*, and a
   forgotten target is one the requester will append again — behind its own successor.
   Also landed here, and not in the list: the re-seat is a **standing request** (raised by whoever
   destroys the prefetch buffer, honoured when a head exists to seat on). Issuing it on the spot lost a
   step-ordering race inside the storage manager — the FTQ clear it was meant to follow runs later in
   the same pass — and a second race on the reset buffer's depth, where a squash's own re-seat and
   Fetch's arrive together; the re-seat is now idempotent per thread.
3. **D9.3 — the pair pop and the stamped stages** (`AB0`/`AB1` hold `{bytes, fault, stamp}`), with
   attribution moving from the latched head to the stage's stamp. **Ruled 2026-10-12, correcting what
   this ADR said when D9.2 landed: the positional correspondence IS the mechanism.** The FTQ head and
   the prefetch-buffer head pop because they are the same target *by position* — the buffer holds the
   next targets in queue order, one per target — so preserving that is a demand on the request path, not
   something the release path may route around. The stamped name (`end_pc`) may be consulted to **assert**
   the correspondence and for debug, and nothing else: a mismatch is a request-path defect to fix where it
   is created. D9.2's head-first rule is the one place that could break the order (it can append an older
   target's entry after a younger one's), and its `not stageHoldsWindow` clause is what closes the window
   where that would happen — the assertion is how D9.3 finds out whether it does, rather than this ADR
   asserting it from the argument. So D9.3's first act is the check: pop positionally, compare against the
   name, and count a mismatch as a release-accounting failure in the same class as
   `release_accounting_mismatch`.

   **D9.3, built 2026-10-13 — the pair is the release, and the buffer is the store.** The step list says
   `AB0`/`AB1` hold `{bytes, fault, stamp}` and the pair "pops into `AB1`". The mechanism needed splitting
   differently, and the split came from a livelock, not from taste. The first build did what the words say:
   delivery records data in its entry, a stage is filled *only* by the pair pop, and the release waits until
   the successor's entry has its data. That livelocks `rv64ui-p-add` at the first release, and `rvc` and
   `memcpy` with it — 59,986 deferred releases out of a 60,000-cycle cap on all three. The trace names the
   hole: the successor's window was **requested, delivered, and then destroyed in the two stage slots** by a
   younger delivery, with no entry left that names it; and the only path that re-asks such a target is the
   head-first rule, which needs the target to *become* the head, which needs the release the gate is
   withholding. **A release that waits on bytes makes the release a precondition of the request that would
   supply them.** The model that does not:

   - an **entry is the store** for its target's bytes, and lives from allocation to the release of its
     target. Freeing it at delivery is what let a fetched-but-unreached target vanish from the ledger;
   - a **stage is a view**: `_load_stage_from_head(stage, window)` copies bytes *and* stamp from the FIFO
     head, refuses when the head is not the window the walk stands in (consuming a later target's entry
     would spend it on the wrong target), and leaves the entry where it was;
   - the **release is the pair pop**: `_release_head()` frees the FIFO head, positionally, and the stamped
     name is compared only to assert the correspondence, which is what the user ruled.

   D9's accepted consequence — "an FTQ entry cannot be released before its bytes have landed" — is
   satisfied without any wait, because a target's bytes landed in a stage *before* it began executing; what
   still waits is the walk, exactly as before this step. So memory latency does not propagate into FTQ
   occupancy and §3.9's `ftq_full` does not change, which is the prediction the gate measures.

   One asymmetry the flush keeps, now measured: a store-to-fetch flush (ADR 0011, every committed store)
   destroys the entries while the queue keeps its heads, so a later release of a flushed target finds no
   entry. That is counted as an **unpaired release**, not a mismatch — it says "no entry", not "the entries
   are out of order" — and on `memcpy` it is the common case (4054 of 5494 releases), which is the honest
   size of D9's claim on store-heavy code: the pairing holds between flushes and is rebuilt by the re-arm
   after one.
4. **D9.4 — the straddle** completes from `AB1`; the carry trio, `_prepare_merge`, the merge register, the
   boundary rotation and the address-compare handover are deleted.
5. **D9.5 — the geometry** (PDB depth vs the I-cache's outstanding capacity, FTQ = 2x PDB) with I6.

## Consequences

**C1 — ADR-0051 C7 is void and C5 is void with it.** C7's argument ("a line end is also a window end,
therefore the start-covering peek and the unreachable tail-merge") described a line-shaped fetch unit.
Once the fetch unit is the FT, no instruction is assembled by reading two lines in one cycle and the
line end has no role at all. The `remaining == 0` rotation, `_prepare_merge`, and the merge register
`_pending_fetch_buf_merge{,_valid,_len}` are deleted rather than proven unreachable.

**C2 — ADR-0018's line-attributed fetch fault must be re-homed or retired before I4 lands.** Its
`mcause` 12 rather than 2 rule for a straddle into an unmapped line rode the tail-merge arm. Under D1
the fault belongs to an **FT range**, which can be 2 bytes. That is a re-reading of ADR-0018, not a
re-run, and its named gate `rv64uc-v-rvc` **fails pre-existing** (`exit=5` @30707, byte-identical with
and without the 2026-10-10 option-2 change) — so I4 is blocked on that cause, not on this argument.
#87 stays open until it is settled.

**C3 — Wide-residue attribution is sound only under D4, and unsound under buffer regions.** An earlier
draft of this decision widened the carry to `FT_SIZE − 2` bytes carrying one `bb_idx`, and selected the
row by which *byte region* the key fell in. That is wrong in a way the measurement exposed: with
window-shaped regions, a window can hold two fetch targets (a taken exit mid-window, then a successor
also mid-window), so one region can name two rows and the scheme silently attributes an instruction to
a row that never named it — ADR-0051's rejected alternative (c). D1 removes the ambiguity by construction,
because a stage holds exactly one FT. The rule to keep is the one in D3: **stamp the FT, not the range.**

**C4 — BAC §0.2(6)/(7)'s obligation moves and its cost statement becomes false.** §0.2(6) assigns Fetch
the duty to hold the low halfword and complete the instruction "against the next FT's bytes"; §0.2(7)
states as a price that "predecode cannot emit that branch until the next FT's bytes arrive", counting
73 such branches over the 395 `riscv-tests` dumps, 16 dumps containing at least one, 3 in `memcpy` —
one inside its byte-copy loop. Under D3 the next FT's bytes are in `AB1` already, so the cost is paid
by the stream, not by the walk. §0.2(7) must be re-measured, not re-asserted.

**C5 — `dhrystone` did not halt in 120000 cycles** in the census harness, consistent with #80. The
dhrystone row is therefore a partial-run measurement and is quoted as one; no rate or ratio derived
from it should be treated as a whole-program figure.

**C6 — `miss_no_slot == 0` on all five programs.** The linked-buffer refusal path never fires under
this geometry, so the dedup defect I5 addresses (a `DataValid` entry for an address is invisible to
`_icache_buf_has_pending`, which matches only `Allocated`) is **unexercised**, not disproved. I5 cannot
claim a fix on the strength of these runs; it needs the I4 stage geometry, where several FTs per line
make a duplicate request reachable.

**C7 — A defect this ADR's own gate caught.** `s._pending_ftq_start_pc`, added with the carry's
named-owner rule (#89), was cleared per cycle but never in the `@update_ff` reset arm, so R17 flagged
it while the status board recorded `per_thread_fetch_cl.py` as violation-free. Fixed with I1. The
record's lesson is the general one: a checker that has not been re-run is not a green result.

**C8 — I1 is neutral, and proved so beyond the suites.** `rv64ui-p-add` 2453 cycles and `memcpy`
**37839 cycles exactly** (`tools/run_o3_trace.py riscv-tests/benchmarks/memcpy.riscv --no-ifc-trace
--no-line-trace --seed 1 --max-cycles 120000`) reproduce the pre-change figures, with `-p-` 204/204
dark and armed and every suite at its recorded count including `ICache` (53), which earlier gates had
never run.

## Rejected alternatives

**(a) Line-shaped buffers with a widened carry.** The original 2026-10-10 ruling — `FT_SIZE − 2` residue
plus key-vs-region attribution. Rejected per C3: the region test is ambiguous exactly where the FT law
is subtle, and the widening buys nothing a line buffer does not already have.

**(b1) `ft_len` as an interface field.** Ruled out. It looked like the natural way to say "the response
is the FT's bytes" — see D2's original wording — but the cache cannot know a fetch target, so the field
would have to be carried in the MSHR through a multi-cycle miss and returned for a target that may have
been squashed, and it would make a memory device's output depend on BAC. The width is the memory fact;
the FT's length is Fetch's, from the FTQ entry it already holds.

**(b2) A variable-length request per fetch target** (`[start_pc, end_pc)`, so a 2-byte FT asks the cache
for 2 bytes). Rejected: 2 bytes is below any plausible bus width, and the front end would be paying for
a byte-granular cache protocol to save bytes it can fetch anyway. D2's fixed power-of-two width keeps
the sized read a shift and a mask.

**(b3) Keep the line as the request width and let Fetch take a half.** The alternative actually put to
the user before this ADR was amended, and rejected on the ground that it leaves the fetch↔cache port
talking about a granularity no consumer uses. D2 as landed asks for the window and gets the window.

**(c) Three assemble stages with a leftover shift.** Proposed when the delivery unit (64 B) was twice
the buffer unit (32 B). D1 makes them equal, so the third stage and the shift both disappear.

**(d) Multi-FT consumption in this package.** Rejected for now on measurement B's numbers, not on
taste; see D5.

## Gates

**Landed (I1).** Every suite at its recorded count, one pytest session per directory (Trap #30): Fetch
204, BPredUnitV2 561 +1 xfail, BACV2 109, FTQ 167, FrontEnd 19, Decode 115, Commit 70, O3Control 45,
Testbench 115 +1 xfail, ICache 53. `-p-` 204/204 dark **and** armed. `memcpy` 37839 cycles exact.
`cl_checker --fv-strict`: `per_thread_fetch_cl.py` no violations (after C7), `bpred_unit_v2_cl.py`
39 errors / 3 warnings unchanged before and after the derivation. New pins in
`o3-block-tests/Fetch/test_fetch_v2_geometry.py`: the four geometry names agree on one derived number,
the `next_pow2` table across widths 1–17, and the sub-window line refused.

**Landed (I2 + I3).** I2: the I-cache request carries a width and the response returns that many raw
bytes; `_extract_window` on both the hit and the fill path; the trace serializer's `_u64` truncation of
fetch data fixed (`interfaces/types.py::_uLine`). ICache **63** (53 + 10 new sized-read pins). I3: Fetch's
address dedup deleted (D8), the peek line taken from the FT's start, the PDB depth derived and its bound
stated. Fetch **215** (8 new pins in `test_fetch_v2_peek_requester.py` — the first coverage of the
`icache_buf`/peek path the suite has ever had), BACV2 109, FTQ 167, FrontEnd 19, Decode 115,
`cl_checker --fv-strict` clean on `per_thread_fetch_cl.py`. `-p-` **204/204 dark and armed**; `memcpy`
37839 and `add` 2453 unchanged (D8 changes how many requests the front end makes, not what it emits).
Advance-on-issue, the part of D6 I3 also carried, was reverted — see D6a; the gate that killed it was
ziccid ERROR + memcpy non-halt, and the same two rows pass with the decoupled advance.

**Landed (D9.1 — the entry names its FT; delivery is ordered).** The prefetch buffer carries a
`FetchTargetStamp` created at allocation, from the FTQ entry the requester names (the latched head at the
demand site, the cursor's entry at the peek site); `_process_cache_completion` now marks that entry and
**nothing else**, and the direct shadow-buffer write is gone, so a stage's only writer is the head-ordered
pop. Nothing reads the stamp yet — that is D9.3's move — but the ordering law is already a behaviour
change, and it is measured as one.

Gate. `-p-` **204/204 dark** (armed recorded in `docs/status.md`); committed streams **byte-identical**
on `rv64uc-p-rvc` (1673 cycles both trees), `rv64ui-p-add` (2454 both), `median` (48187, the trace file
itself identical) and `memcpy` (all 28630 rows and seqs identical). Cycles move in exactly two places:
`memcpy` **37857 → 37859** and `rv64uziccid-p-ziccid` 7093 → 7095, both **+2**. The attribution is not
assumed: the control tree `sa-d91-neg-pymtl3` differs from this one *only* in that the order-blind shadow
write is restored, and it reproduces `memcpy` **37857** exactly — so the stamp costs nothing and the two
cycles are the price of no longer letting a later fetch target's bytes serve an earlier one. Suites: Fetch
**226** (+8 in `o3-block-tests/Fetch/test_fetch_v2_ft_stamped_pdb.py`), ICache 63, FTQ 167, BACV2 109,
FrontEnd 19, Decode 115; `cl_checker --fv-strict` clean on all three edited files. Non-vacuity: the
control tree fails **exactly one** pin — `test_a_later_fts_response_fills_no_stage` — which is the
delivery law itself; the stamp pins are new coverage whose only negative control is that the symbol does
not exist before this step.

**Landed (D9.2 — one requester, and the cursor is not the ledger).** `_fetch_cache_line` becomes
`_stage_holds_pc`: a pure test of whether the active stage holds the PC, with the swap. The demand
allocator, `_icache_buf_has_pending()` and the address-dedup scan it served are deleted, so one
mechanism asks for bytes. On the storage manager's side the pop no longer consults the cursor:
`_next_read_stall`, `get_read_stall`, `ftq_peek_read_stall` and `pt_ftq_peek_read_stall` are gone, the
refusal that dropped a buffered pop is gone, and `pop_front_rdy()` is now only a capacity test —
**D6a's pairing answered by deleting its premise**, and #98's retriable pop with it. A pop that takes the
entry the cursor sits on moves the cursor to the new head, because that node's forward link becomes the
free-list pointer and an immobile cursor would walk into the free list.

**The design claim that failed, measured.** The step list's rule — ask *only* for what the cursor names,
and advance only on a grant — deadlocked `rv64uc-p-rvc`: committing stopped at `0x8000019c` with the
cursor naming nothing, the prefetch buffer empty and eight fetch targets queued. A cursor that steps off
the end of the chain can only be re-seated by an append, and a full FTQ appends nothing while BAC waits
on fetch. So the requester asks for the **walk's own target first**, when nothing covers it — no ledger
entry names its `end_pc` and no stage holds its window — and the cursor, on finding its own target
already covered, steps forward rather than waiting. `end_pc` is a sound name because a thread's queued
ranges are strictly ordered. The consequence for D9.3 is stated there.

Two further bugs the gate caught, both structural: a re-seat issued in the cycle that raises it loses a
step-ordering race with the FTQ clear later in the same `_compute_next` pass, so it is a **standing
request** honoured when a head exists; and the one-deep reset buffer then asserted, because a squash's
re-seat and Fetch's re-arm land together — the re-seat is idempotent per thread, so the duplicate is
dropped.

Gate. `-p-` **204/204 dark AND armed**; committed streams byte-identical on `memcpy`, `median`,
`rv64ui-p-add`, `rv64uc-p-rvc`. Cycles: `median` **48187 → 48098 (−89)** — the first gain in this
package, and the one the single-port argument predicted; `memcpy` 37859 → 37853 (−6); `add` +1;
`rv64uc-p-rvc` +9; and `rv64uziccid-p-ziccid` **+384 dark / +317 armed**, which is the cost of D9 rule
(i) on the self-modifying path — every committed store destroys the bytes behind the cursor and the
prefetch depth rebuilds from the head. Open item, named not buried: have the flush clear the ledger by
name and leave the cursor's position alone. Suites: Fetch **228**, StorageManager **33** (+5), ICache 63,
FTQ 167, BACV2 109, FrontEnd 19, Decode 115, BPredUnitV2 561+1xf, Commit 70, O3Control 45, Testbench
115+1xf; `cl_checker --fv-strict` clean on the six edited files, 21 waivers, none new. New coverage:
`o3-block-tests/StorageManager/test_storage_manager_v2_request_cursor.py` is the first test of the peek
port anywhere. `test_fetch_v2_peek_requester.py` was rewritten rather than deleted — three pins asserted
the decoupled advance that D9.2 inverts, and two D8 pins had to give their second target a distinct
*range*, since a new `start_pc` under an old `end_pc` is the same target and is correctly refused a
second entry. One FrontEnd pin restated: it asserted Fetch's cached FTQ head is non-empty while the FTQ
holds entries, which turned out to be a sampling artifact of two registered copies; it now asserts
agreement where both name a head and no empty-cache streak longer than a cycle.

**D9.2 amendment (2026-10-13) — the order claim, tested, and false on one program.** D9.3 says its first
act is the check, so the check ran before the pair pop was written. The instrument (throwaway tree
`sa-d93-check-pymtl3`, `PYO3_D93_CHECK=1`, never to be merged) counts the one event that can put an older
target behind a younger one: **the requester appends the FTQ head's target while the live chain is
non-empty.** The head is the oldest live target and the cursor walks forward from wherever it is seated, so
that event is not a proxy for order — it is order breaking. It also walks the chain at every grant and
counts two live entries naming one target.

| program | appends of the head with a non-empty chain | two entries, one target |
|---|---|---|
| `-p-` 204 tests, **dark** | 0 (every row) | 0 |
| `-p-` 204 tests, **armed** | 0 (every row) | 0 |
| `rv64uc-p-rvc` / `rv64uziccid-p-ziccid` / `median` / `rv64ui-p-add` / `dhrystone` | 0 | 0 |
| **`memcpy`** | **10** | 0 |

All ten are one site, identical in shape:

```
head = (0x80002764 -> 0x80002780)   pc = 0x80002776   re-arm standing: no
chain already holds: [ (stamp 0x80002782, window 0x80002780) ]   <- the SUCCESSOR
stage 0 holds window 0x80002760, valid                          <- the head's bytes ARE in hand
```

**The mechanism, from the cycle-by-cycle dump rather than from the argument.** The cursor had walked ahead
and prefetched the successor; the head's own entry was then *delivered into a stage, which frees it*; and
the cursor came back to name the head. So the ledger — "does a live entry carry this target's name?" —
answered *never asked for* about a target the front end already holds, and the requester asked for it,
appending the oldest live target behind its successor. D9.2's head rule has a second half for exactly this
("and no stage holds its window"); the cursor rule had only the first half. The asymmetry was not cosmetic:
the head branch is guarded by `not head_covered`, so the cursor branch runs only when the head *is* covered,
and it can then still name the head.

**The fix is the ordering rule, not a bytes-in-hand rule.** The cursor passes over a target that is the
head's target, exactly as it passes over a target an entry names. Making the *stage* clause symmetric
instead was tried first and is wrong: it silences D8's two-fetch-targets-in-one-window, whose second entry
is wanted precisely because an entry carries a **stamp**, not because it carries data. That attempt is
recorded here because it also produced a false measurement of its own — see the correction below.

| program | before | after | committed stream |
|---|---|---|---|
| `memcpy` | 37853, 10 violations | 37853, **0** | identical |
| `rv64uc-p-rvc` | 1682, 0 | 1682, 0 | identical |
| `rv64uziccid-p-ziccid` | 7482, 0 | 7482, 0 | identical |
| `median` | 48098, 0 | **47953**, 0 | identical (cycle trailer excepted) |

Same tree, same diagnostics, one boolean differing (`PYO3_D93_FIX` unset / `=1`), so the four rows are a
matched pair: the ordering rule is free on three programs and gains 145 cycles on `median`, where the cursor
walks 6320 step-overs instead of re-asking for a target in hand. `-p-` re-gated after the change: **204/204
dark and 204/204 armed**, `i1_violation=0`, `assertion_a_violation=0`, `ziccid` armed 7670 (the D9.2 record
predicted 7351+317). Fetch **229** (+1 pin, `test_a_cursor_pointing_back_never_appends_behind_a_younger_target`,
and one existing pin strengthened to assert the step-over rather than only the absence of a request); both
pins **fail on a tree differing solely by this clause** and pass on canonical. `cl_checker --fv-strict` clean.

**Correction on the record, in my own name.** The first A/B of this amendment reported "the fix is
cycle-neutral; the −40 on median and the +2 on memcpy came from the tree, not the code". Both halves of
that were wrong, from one bug: the flag was read as `bool(os.environ.get("PYO3_D93_FIX"))`, and `"0"` is a
truthy string, so the off leg ran the fixed law too. The `memcpy` +2/−2 observations that motivated the
"tree-path sensitivity" claim were likewise fix-vs-fix. What survives: cycles for the *same* code were
reproducible at 37851 (canonical) and 37853 (a byte-identical copy) — a 2-cycle spread that no code change
explains, on `memcpy` only, so **cycle deltas below ~10 cycles are not attributable on this program even
with a pinned schedule**, and the earlier ±1/±2 attributions in this ADR (D9.1's "+2 is the price of ordered
delivery", D9.2's "+9 on rvc", "−6 on memcpy") should be read as *within* that band, not as measured costs.
Committed-stream equality is unaffected and remains the load-bearing gate.

**What D9.3 now builds on.** The positional pairing is asserted at every release and counted as a
`release_accounting_mismatch`-class failure; with this amendment the request path is measured clean on
`-p-` in both configurations and on the six benchmark/ISA programs above. It is not *proved* clean — the
residual way to append an older target is the head branch itself, when the head's entry has been delivered
and both stages have since been overwritten. That state has not been observed, and D9.3's pop pairing is
also what removes it by construction: under the pair pop an entry is freed when its **target** is released,
not when its bytes land, so the ledger can no longer forget a target the queue still holds.

**D10 — The ledger is the only coverage test, and `fence.i`'s squash is the whole of store-to-fetch
coherence** (two rulings, 2026-10-13 and 2026-10-14, both taken from measurement).

*Ruling 1 (name-only coverage).* The requester asks for a fetch target when **no live entry names it**, and
for nothing else. The clause that also treated "a stage holds this window" as coverage is deleted: an entry
carries a **stamp**, not data, so bytes cannot answer "was this target asked for?". Using them that way
coalesces two targets into one entry and breaks the declared model — one fetch target, one transaction, one
entry, PDB 1:1 with the FTQ. Measured as the pair-pop assertion: **157 name mismatches across `-p-`, 661 on
`median`** with the stage clause, **0 on every program** without it, cycles flat and committed streams
byte-identical. This is the same asymmetry D9.2's amendment hit from the other side, and the same wrong
repair (make the stage clause symmetric) fails the same pin, `test_two_fetch_targets_naming_one_line_yield_two_requests`.
Pinned by `test_a_stage_holding_the_windows_bytes_is_not_coverage`, which **fails on a tree that restores the
stage clause** and passes on canonical.

*Ruling 2 (ADR 0011 items 1 and 3 withdrawn).* A retired store no longer invalidates anything on the fetch
side. `icacheFlush` was raised on **any committed store in the commit batch**, which is stricter than the
ISA: without `fence.i`, RISC-V promises only that a store to the instruction stream is observed
*eventually* (Ziccid), not immediately.

The audit that made the removal safe is about what the flush actually did:

- **Its I-cache half never ran.** In the only configuration that executes the suite, the bare-metal
  testbench replaces the I-cache: `o3_core_bare_metal_tb_cl.py:236-304` intercepts `core.icache_req` and
  answers from `mem_read` — live memory, no tags, no stored lines — and `o3_core_cl.py` admitted of the flush
  port that "the bare-metal testbench leaves it unwired (fetch guards the call)". So the front end's only
  copy of instruction bytes is the prefetch buffer and the two stages.
- **Its fetch-buffer half was the over-specification.** `flush_fetch_buffers` cleared both stages, emptied
  the whole prefetch chain and re-armed the cursor, on every batch containing a store — destroying
  identities as well as bytes. That was the last path that broke PDB↔FTQ 1:1 without a squash.

What replaced it, and the evidence for each half:

| property | mechanism now responsible | measured |
|---|---|---|
| Ziccid eventuality (store visible without `fence.i`) | D8: every fetch target re-requests its bytes, and the instruction source is live memory, so a spin that re-executes a modified address reads it fresh within one iteration | `rv64uziccid-p-ziccid` **PASS, 7490 cycles**, 107 stores committed, no `fence.i` inside the spin |
| `fence.i` (immediate visibility) | serialize-after → `SquashAfterPending` → commit squash → BAC `_squash` → `ftq_squash(tid)` (every FT of the thread) **plus** Fetch `do_squash` (stages cleared, `_icache_buf_squash()` empties the chain and marks outstanding entries Discarded so their responses free them without delivering data, cursor re-armed) | `rv64ui-p-fence_i` **PASS**; its commit trace retires the *modified* instructions: `0x80002004` writes `a3=444` (111+333) and `0x8000200c` writes `a3=777`, values the pre-store bytes (`addi a3,a3,222` / `addi a3,a3,555`) cannot produce |

Case 3 of that test is the pointed one: `0x80002004` and `0x8000200c` lie in the **same** 32 B window
`0x80002000`, which case 1 had already fetched and executed before case 2 stored into it.

**A negative control that only partly isolates the question.** In a throwaway tree with the two halves of
`do_squash` separately gated off (`sa-fencei-audit-pymtl3`, `PYO3_KEEP_STAGES` / `PYO3_KEEP_PDB`), all four
legs on `rv64ui-p-fence_i`:

| stages survive the squash | chain survives the squash | result |
|---|---|---|
| no | no | PASS 1955 |
| yes | no | PASS 1955 |
| no | yes | TIMEOUT @8000 |
| yes | yes | TIMEOUT @8000 |

Read honestly, this does not prove the stage clear carries coherence — with the chain destroyed, the walk
re-loads from the ledger and the stale stage is simply never selected again. What it does establish is that
the **chain** clear is load-bearing, and that it breaks forward progress before it breaks freshness, so this
control cannot separate the two. The positive evidence is the commit trace above plus the 1:1 property: under
D9.3 an entry lives until its target is released, so between a store and the `fence.i` squash the front end
holds no copy of any window the queue has finished with.

**Withdrawn attribution.** The `pair_pop_stale_release` class (memcpy 4,052 / median 7,259 / ziccid 389) was
recorded as caused by the store flush, estimated arithmetically from invalidation counts. The direct A/B
refutes it: deleting the raise leaves the counter **exactly** where it was (fence_i 126 → 126, ziccid 389 →
389). The flush was not its cause and the cause is **open**.

**What the removal deleted**: `CommitInfo.icacheFlush`, commit's `_next_bc_icache_flush` and `_batch_has_store`,
`O3ControlCL`'s bus write, Fetch's `icache_flush` CallerIfcCL and its `FLUSH_INVALIDATE_ALL` request, the
`"flush_fetch"` control command, `PerThreadFetchCL.flush_fetch_buffers`, and the `icache_flush` alias on
Frontend and O3Core. `ICacheCL`'s flush ports and their block tests stay — the interface is the cache's own
contract; what is gone is a driver that fired it on every store. #55 (the BTB flush port with no driver) and
this port now share the same true statement: the event that would drive either is `fence.i`, and in this
configuration `fence.i` produces a squash and nothing else.

**D9.3c — a stage is consumed by the fetch target its bytes were fetched for, and that target is a range**
(ruled 2026-10-14, from the class D10 left open; **restated the same day** by the keying experiment this
section first implied, whose falsified form is recorded below rather than deleted).

D10 recorded `pair_pop_stale_release` as *not* the store flush, with no cause. Instrumenting the first event
(`sa-stale-first-pymtl3`, `PYO3_STALE=1`) gave the shape, and a second keying gave the cause. Counting at
every release the triple *(stage stamp's end_pc, latched head's end_pc, ledger empty)*, then adding the row:
of **5,505** releases on `memcpy`, the stage and the queue named the same **range** in **5,499** — so the
release was *not* firing against a stale latch, which was my first reading and it was wrong. But grouped by
**row**: 4,428 of the 4,576 unpaired releases were **same window, different row**.

**The mechanism.** BAC re-forms a loop's taken branch as a *new BB row over the same range* each iteration.
The active stage still held that range, stamped with the previous row; `_stage_holds_pc` compared addresses,
so the walk assembled the new target out of the old target's bytes. The ledger's name test keyed on `end_pc`
alone, so the requester judged the new target "already asked for" and never allocated its entry — and the
positional pair pop had nothing to free. The trace of the resulting state, taken after the gate below was
half-installed, is the whole story: queue head `(0x80002780→0x80002782, bb=1)`, FIFO head an entry naming
the same range under `bb=5`, and `bb=4`'s entry still behind it — a chain in **request** order, not
fetch-target order.

**Retracted: the (range, row) keying that first sentence suggested.** The obvious strengthening of the rule
— make the identity the FTQ *entry*, i.e. the pair (range, row), and use it in the ledger's name test, the
release's assertion and the stage gate alike — was built and measured (throwaway `sa-orphan-diag-pymtl3`,
`PYO3_STAGE_ROW_KEY=1`, the event ring in `o3/_evdiag.py` covering FTQ push, FTQ pop **applied** at
`storage_manager_cl.py:803-834`, SM clear, and every PDB allocate/free with its stamp). It deadlocks, and the
event log says exactly why. `bb_idx` is a **per-generation label, not a second half of an identity**: on
`memcpy`, 907 FTQ pushes carried only **89 distinct ranges**, one range pushed **49 times**, and the two-FT
loop body `0x80002724→0x80002740→0x80002742` was re-pushed **six times across cycles 998-1011 carrying rows
6, 1, 5, 3, 4, 7 with no squash between**. The bytes of a range do not change when its row does. Key the
stage gate on the row and the old generation's stage becomes unusable; key the ledger on the row too and the
new generation gets its own entry and everything pairs — but key **only** the gate, which is what the row
check inside a range-keyed requester amounts to, and the requester keeps calling the head covered by an entry
that can never load: `memcpy` froze from cycle 1012 (no event of any kind until the 20,003-cycle cutoff) with
`ledger count=8, free=0`, the FIFO head holding row 1 against a queue head on row 0. The half-installed ledger
state read the same way: queue head `(R, row 0)`, FIFO head `(R, row 1)`, which is not an orphan and never was
— it is one generation's entry waiting for a gate that refuses it. A second hypothesis about the same
appearance is also refuted: nothing edits an entry in place. `bb_idx` has exactly one writer in the FTQ,
`ftq_cl.py:286`, reached only when the entry is constructed, so "BAC pushed a fetch target and then changed
its row" cannot happen and did not need to — the queue simply holds another entry for the next generation of a
range it had before.

**Three laws, one ruling, all keyed by `end_pc`.**
1. **A stage is usable only when its stamp names the queue head** (`_stage_names_head`) — added to
   `_stage_holds_pc`'s pre-loop test and swap and to `_load_stage_from_head`'s window test. Naming is by
   `end_pc`, the keying boundary, the same name the ledger's coverage test and the release's assertion use.
   Refusing is a *wait for that target's own entry*, which the requester then allocates because the head is
   genuinely unnamed: not a stall, and not a hole to paper over by accepting the bytes because they happen to
   be right.
2. **A release retires the stages loaded for the target it releases** (`_retire_stages_for`), so a target's
   bytes cannot serve its successor. Without this, law 1 only postpones the error. Also matched by range:
   matching by (range, row) instead changes nothing measurable — `memcpy` 37,849 vs 37,851 cycles (inside the
   ±4 band), identical `releases` 5,498, `mismatch` 0 and `stale` 6 either way — so there is one key, not two.
3. **The row is not a pairing identity and must never become one.** It rides the stamp because the successor's
   row has to arrive with its bytes for the straddle (D9.4), and it is what attribution reads *while its
   generation is live*. It is not what the ledger, the release, or the gate compare, and it is not what a
   stage is held to. Measured with a probe at the walk's entry, the active stage's row disagreed with the
   latched head's row in **32** cycles of `memcpy`'s 37,849 (and 31 when the retire keyed on the range); on
   `median`, `structural`, `rvc`, `add` and `ziccid` it read **0**. D11 removed 2 of `memcpy`'s 32, so the
   remaining ~30 are stage age — a re-formed target still served by the warm stage its predecessor left — not
   a stale view. The row therefore tracks the *bytes*' generation, not the target being assembled, which is
   exactly why it cannot be the key and why attribution may not read it for the target in `AB0`.

**Measured as a matched pair, one harness per column.** "Before" is the merged-but-ungated tree, captured at
14:27-14:33 from a canonical that was not written until 14:40 — the mtimes are the proof, because a leg that
ran after the merge would compare a tree with itself and look like evidence. Census harness (counters): the
bare-metal testbench at `mem_latency=0`; trace harness (cycles + streams): `tools/run_o3_trace.py --seed 1`,
PC list only. Both legs of every row print which module they loaded and whether `_stage_names_head` is in it
(`TREE=`/`laws=`) — the check that was missing when a −40 and a +2 were last mis-attributed. The two harnesses
disagree on absolute cycles (#57), so each column is read only against itself.

| program | pair pops before → after | unpaired before → after | mismatch | cycles census | cycles trace | committed stream |
|---|---|---|---|---|---|---|
| `memcpy` | 928 → **5,498** | 4,576 → **6** | 0 → 0 | 37,849 → 37,851 | 37,854 → **37,854** | identical (42,860 lines) |
| `median` | 6,732 → **12,328** | 8,940 → **6** | 0 → 0 | 48,053 → 48,181 | 48,056 → 48,184 | identical (18,290 lines) |
| `rv64ud-p-structural` | — → 511 | — → **37** | 0 | — | 2,023 → 2,023 | identical (277 lines) |
| `rv64uziccid-p-ziccid` | 1,358 → 1,570 | 389 → **155** | 0 | — | 7,493 → 7,492 | identical (1,920 lines) |
| `rv64uc-p-rvc` | 400 → 405 | 30 → 29 | 0 | — | 1,682 → 1,682 | identical (505 lines) |
| `rv64ui-p-add` | 751 → 751 | 1 → 1 | 0 | — | 2,455 → 2,455 | identical (857 lines) |

`-p-` 204/204 **dark and armed** on the merged tree, with `stage_unstamped=0` and `pair_pop_mismatch=0` on all
204 in both configurations and `pair_pop_stale_release` reading 1 on 189 of them; per-directory suites
Fetch 231, ICache 63, FTQ 167, BACV2 109, FrontEnd 19, Decode 115, Commit 70, O3Control 45, Testbench 115,
BPredUnitV2 561.

Pair pops rise to meet consumption — every consumed target now has an entry to pair with — and the class goes
with it. The cost is one re-formed target per iteration now paying a request it used to steal: `memcpy` free
(identical cycles in the trace harness; +2 census, inside the band), `median` +128 (+0.27%).

**What survives laws 1+2 — `memcpy` 6, `structural` 37, `ziccid` 155, and 1 on 189 of the 204 — is a real
defect, and D11 closes it.** The shape was: a squash clears the queue and the ledger in the same cycle, the
walk's latched head is still the pre-squash one for one more cycle, and the PC the squash moved means
`pc >= end_pc` is true, so the arm that pops a head the walk never executed fires against a buffer that is
correctly empty and raises a pop the queue then drops. That arithmetic is what identified it —
**pop-requested minus pop-applied equalled this counter exactly** (`memcpy` 5,505−5,499=6, `structural`
548−511=37, `ziccid` 1,725−1,570=155), and per event `ledger_count == 0`, no valid stage, no pop applied in the
following two cycles, `ALLOC − FREE ≤ 1`. I read that as "the pop is harmless, so the counter is a note"; D11
found why the latch was stale at all — a head the FTQ had already destroyed being re-seated into Fetch's head
cache by the push in flight — and removed the events by fixing the commit order.

**Attribution stays on the FT stream, and an attempt to move it is recorded as falsified.** Pointing the
*release* at the stage's stamp (`sa-attrib-pymtl3`) is stream- and cycle-identical on `add`/`rvc`/`memcpy` and
then **hangs `median`** (no halt by 120k; `0x80002046/4a/4e` absent from the commit stream) and **deadlocks
`rv64uziccid-p-ziccid`** on the BPU arena-saturation assert. Reason: the stage's row can be *older* than the
head's (law 3), so releasing on the stage releases a target the queue has already released. The gate
*refuses* a mismatched stage; it does not make the stage the authority. The bytes' owner and the target being
assembled are different things, and only the second one names the instruction stream.

**One counted leniency.** A valid stage carrying no stamp is accepted by law 1 and counted as
`stage_unstamped`, because hand-built fixtures do it. It read **0 on every program and on all 204 `-p-` tests
in both configurations**, so in the machine the strict branch is the only one that runs; the counter is the
guard on that claim, and a nonzero value would mean the identity rule is being bypassed.

**The two keys cannot be re-derived wrong, and each pin fails on exactly the tree that violates it.**
`test_a_stage_that_names_another_fetch_target_is_refused` fails on `sa-gateneg2-pymtl3` (1 failed, 230 passed),
built from the merged tree by deleting the pre-loop gate arm and the retire call — note that the swap gate and
the stage-load gate stay in it, so the control is a PARTIAL removal: `median` runs 48,223 there against the
merged tree's 48,184, which shows the arm is load-bearing on a program and not only in a fixture, and is why
that control's cycles are not read as a before/after pair.
`test_a_re_formed_target_over_the_same_range_keeps_the_stage_usable` fails on the row-keyed tree
(`sa-orphan-diag-pymtl3`, `PYO3_STAGE_ROW_KEY=1`) and passes on the range-keyed one. Both throwaway trees are
left on disk because the numbers above are cited from them.

**Follow-on, from the same evidence (#101).** The pop-and-wait arms (`per_thread_fetch_cl.py:1311`,
`:1341`) rest on "BAC generates contiguous entries" and deliberately do not resteer. The stream law — an FT is
sequential fetch until a taken branch, and that branch's target is the next FT — is therefore assumed, not
checked. Decode is where it can be checked: it sees every PC and every encoding. That check, not more
fetch-side tolerance, is the right home for the next class of ill-formed stream.

**I4–I6 (open).** I4's gate is the strong one: **instruction stream identical, cycles move**, because
D3/D4 change *when* the straddling branch is emitted and never *what* is emitted. Non-vacuity comes
from the 73-branch class in C4 — `memcpy` (3, one in the copy loop) and `rv64uc-p-rvc`. It also owns
two prerequisites this ADR did not expect: D6's demand deletion (with the flush re-arms the cursor rule)
and D6a's retriable pop, which must land together. Expected new pins: a swap-and-continue emits
instructions in a cycle that today loses them; a late successor response waits and never mis-attributes;
the control-miss check uses the key-owning stage; the `§0.2(7)` class is still predicted by the successor.

**D11 — the cached FTQ head is a copy of a target that can die, and a squash's clear must dominate the push
in flight** (ruled and landed 2026-10-14, from the residual D9.3c left open).

D9.3c closed `pair_pop_stale_release` as "a note on the pop's arm". That was half-right: the mechanism was
right and the judgement was wrong. The walk was assembling and releasing against a fetch target the queue had
already destroyed, and the pop was dropped only because the queue happened to be empty when it arrived. The
cause is a commit order in `fetch_cl.py`'s `@update_ff`, found by logging the whole head pipeline — the FTQ's
push taken, the value it carried, the squash bit, Fetch's cache clear armed, and the latched head at the pop
(throwaway `sa-stalepop-pymtl3`):

```
cycle 8   FTQ-HEAD count=1 head_end=0x80000040   PUSH-TAKEN 0x80000040   PUSH 0x80000040
cycle 8   PT-SQUASH -> 0x80000050   CACHE-CLEAR-ARM
cycle 9   FTQ-SQUASH-BIT   FTQ-HEAD count=0 head=-1        (the queue is destroyed)
cycle 10  UPPER-POP head_valid=1 head=0x80000020..0x80000040 pc=0x80000050 ledger=0
```

Fetch's head view is a **cache**, not a read: the FTQ pushes and FetchCL commits the pushed entry at the edge.
The FTQ's push runs earlier in the cycle than Fetch's squash dispatch, so in the squash cycle the FTQ has
already pushed the head that cycle's squash destroys — and because the FF applies the clear *before* the
pending push (deliberately, so that a fresh head pushed by BAC's regeneration can override the clear), the
destroyed head re-seats the cache. The `rv64ud-p-structural` window above is the whole defect: the head is
destroyed at 9 and Fetch is still latching it at 10, so `pc >= end_pc` fires against a target that no longer
exists.

**The law.** A squash-triggered head clear consumes the in-flight push as well as the cache
(`fetch_cl.py`'s `@update_ff`): the clear and the push are both claims about the same edge, and the squash is
the later truth. What the clear does NOT do is cost Fetch its head — the FTQ re-pushes idempotently whenever it
holds a valid head (delta §1.4's re-delivery law, which exists precisely so a consumer that drops its copy is
re-supplied), so the surviving head arrives the next cycle. That is what the original comment's "so a fresh
head overrides the cleared state" was reaching for; the fresh head arrives by the re-push, while the push in
the squash cycle is by construction the dying one.

**Rejected first attempt, recorded because it looked right and did nothing.** Suppressing the FTQ's push in a
cycle where `_squash_or_reset_bits` names the thread was built and measured: `rv64ud-p-structural` 37 → **37**,
`rv64uziccid-p-ziccid` 155 → **155**, unchanged on every counter. It is aimed a cycle late — the squash bit is
set the cycle *after* the offending push, because `do_squash` dispatches after the FTQ's update block has
already run. Reverted; the fix is on the consumer's edge, where both claims actually meet.

**Measured** — "before" is the merged D9.3c tree, "after" is this fix; census and trace harnesses as in D9.3c,
every leg printing the module it loaded:

| program | stale releases before → after | pair pops before → after | cycles census | cycles trace | committed stream |
|---|---|---|---|---|---|
| `memcpy` | 6 → **0** | 5,498 → 5,469 | 37,849 → 37,853 | 37,854 → 37,856 | identical (42,860 lines) |
| `median` | 6 → **0** | 12,328 → 11,997 | 48,181 → 48,216 (+35) | 48,184 → 48,219 | identical (18,290 lines) |
| `rv64ud-p-structural` | 37 → **0** | 511 → 485 | 2,020 → 2,021 | 2,023 → 2,024 | identical (277 lines) |
| `rv64uziccid-p-ziccid` | 155 → **0** | 1,570 → 1,556 | 7,489 → 7,489 | 7,492 → 7,492 | identical (1,920 lines) |
| `rv64uc-p-rvc` | 29 → **0** | 405 → 391 | 1,679 → **1,667** (−12) | 1,682 → 1,670 | identical (505 lines) |
| `rv64ui-p-add` | 1 → **0** | 751 → 750 | 2,452 → 2,452 | 2,455 → 2,455 | identical (857 lines) |

The accounting is now what a 1:1 should be. In the event-ring tree (`sa-orphan-diag-pymtl3`, which logs every
pop request and every pop applied): `memcpy` went from **pop-requested 5,505 / pop-applied 5,499 / unpaired 6**
to **5,470 / 5,470 / 0**, and `rv64ud-p-structural` from **548 / 511 / 37** to **485 / 485 / 0** — no request is
ever raised against a head the queue does not hold, so nothing has to be dropped. The prefetch buffer balances
either way (`ALLOC`/`FREE` 5,741/5,740 before, 5,697/5,696 after — one entry still live at the cutoff in both),
and the clean tree's `memcpy` pair-pop count is 5,469 against the instrumented tree's 5,470, which is the one
cycle the probes add. `rv64uc-p-rvc` is 12 cycles **faster**: taking the stale-head pop parked the walk in
`FtqWait` for a cycle that the correct view spends waiting for the regenerated head instead. `median` pays +35
(0.07%). `pair_pop_mismatch` stays 0 and `stage_unstamped` stays 0 on all six programs, and
`pair_pop_stale_release` now reads **0 on all 204 `-p-` tests in both configurations** — 189 of them read 1
before this — so the counter's label is `want 0` and it holds.

**What this does NOT settle: the constraint D9.3c put on the attribution leg.** I recorded here that the
stage-row/latch-head disagreements D9.3c counted on `memcpy` (32) were this defect rather than stage age. That
was measured wrong — I read `rv64ud-p-structural`'s 0 and wrote it against `memcpy`'s 32. Re-run per program
with the fix in, on the tree as merged (retire by range): `structural`, `rvc` and `ziccid` read **0** and
`memcpy` reads **29**; on the row-retire variant the same set read 0 with `memcpy` at **30**, against 32 and 31
before the fix. So D11 accounts for two cycles of `memcpy`'s total and the remaining ~29 are genuinely a
re-formed target still served by the warm stage its predecessor left. The row therefore tracks the bytes'
generation, not the target being assembled: attribution may take the bytes, the window and the fault from a
stage, and must take the row for the target in `AB0` from the FTQ stream. The one exception is unchanged and is
the reason the row rides the stamp at all — the successor's row for D9.4's straddle, which is sound because a
target cannot be re-formed before its predecessor is released.

**This is the second half of F-40, and the half that session read backwards.** The 2026-09-21 record that
fixed the permanent-stall hole noted, as one of its two "my own wrong readings", that "the squash nulls the
head and the same-pass push propagates the null" is false *because* `ftq_from_method` does not buffer
invalid-head pushes. True as far as it went — but the same-cycle push that is **valid** and names a dying head
was never considered, and it is the case that mattered: the invalid-push filter made the clear look safe when
what it did was hide the one push that had to lose.


**Pins** (`o3-block-tests/Fetch/test_fetch_v2_head_cache_squash.py`, 3 new): the push and the clear in one
cycle leave the cache empty; a push with no clear still commits (so the fix cannot be read as dropping heads
in general); and a cleared cache is refilled by the next push (so it cannot be read as starving Fetch). The
first and third fail on a control with the consuming line removed (`sa-headcache-neg-pymtl3`: 2 failed).

**D12 — the prefetch ledger is registered state: built, gated, and REVERTED (2026-10-17/18; superseded by D13).**

The question that opened it was the right one — "did the pop release change state in `update_once`?
otherwise how can prefetch see the release?" — and the answer was modelling, not scheduling.
`per_thread_fetch_cl.py`'s own docstring described the prefetch data buffer as "a combinational working
copy, written by CalleeIfcCL methods only" while a `_state_icache_buf_*` mirror was committed every cycle
**and read by nobody**. The re-seed that used to sit between them (`_next_* = copy(_state_*)` right after
the commit) had been deleted in the 2026-09-15 fv-strict rename as "a redundant round-trip". It was the
register. Without one edge, a single cycle contained both the release that freed the head's entry and the
request decision that asked whether anything covered the head, so the requester re-asked the target its own
walk had consumed and appended it at the TAIL of a chain that already held its successors. That tail-appended
duplicate was the orphan, and the name ban, its two-cycle age, the walk skip and `pair_pop_stale`'s exemption
were all compensation for the missing edge.

D12 gave the ledger its register back (one buffered operation per act, a fixed apply order, `count` and the
free list re-derived rather than maintained by whoever last touched a slot) and deleted the compensations.
Gates: streams byte-identical on `add`/`rvc`/`structural`/`memcpy`, `ziccid` +253 cycles (3.4%, a real cost),
`pair_pop_*` 0 everywhere, four pins in `TestLedgerIsRegisteredState` proven non-vacuous. **And `median`
livelocked** — commits frozen at instruction 513 (`0x80002040`) while `tick()` kept running, the thread
cycling `0x8000203a → 0x80002040 → 0x8000205a → 0x80002060 → Squashing` with period exactly 10 cycles.
Tagging the squash source over 3,400 cycles gave **190 decode resteers to `0x8000203a`** against 42 commit
squashes, and every `LG-POP` freed the entry whose name equalled the released target: the defect was at the
fetch/decode boundary, not in the ledger.

Two claims about that blocker were produced by broken instruments and are retracted here rather than deleted:
`LG-ALLOC-DROPPED` firing 2,005 times came from a print sitting in an `elif` that re-read
`_pending_lg_alloc_idx`, a field never cleared after a grant, so it re-reported the last granted index every
following cycle — moved inside the branch, the count is **0**; and a `PAIR-DIVERGE` sighting at c=3307 did not
reproduce. The tree was reverted. What D13 later established is that D12 was aimed at the wrong component: the
state Fetch was consulting and calling a head was a **copy** of one, and a copy of a target the queue has
destroyed cannot be repaired by putting the copy behind a register.

**D13 — no cached FTQ head exists (ruled 2026-10-18, user): the front end is AB-only.**

The user's model statement was the directive — "in my model there should be no cached FTQ head, only the AB
(assembly buffer)" — and the reason it is a correctness ruling and not tidiness is D12's unresolved blocker:
`median`'s repeating resteer was this copy naming a target the queue had already destroyed. Rulings, in the
order they bind:

1. **No cached head.** Deleted: `FetchCL._state_ftq_head` and its pending buffer, `_pending_clear_ftq_head`,
   `FTQToFetchReq.ftq_head_valid/ftq_head_entry`, the `interfaces/ftq_fetch_ifc.py` module, the FTQ's
   `_state_head_reg`/`_head_valid`/`_sram_read_pending` and §1.4's idempotent head re-push (which is what D11
   made the clear consume), `PerThreadFetchCL._head_ft_stamp`, `_stage_names_head`, and the `_pending_ftq_*`
   head latch. `FTQHeadEntry` survives for BAC's own read port.
2. **The requester's only queue read is the peek cursor.** A squash is whole-thread — there is no "squash to an
   entry" — so Fetch carries no squash position and the cursor needs none: an unseated cursor names the head,
   which is cold start and post-squash recovery in one rule. Ruling 2's premise that "the only thing that
   un-seats the cursor is a clear" was **false and was falsified by measurement**: an advance from the tail
   lands on `nxt_ptr == INVALID`, which under "unseated names the head" re-names a target the ledger already
   backs, and under fill-pop that re-claim is a *second pop for one queue entry* (`ziccid` ran 32 pops against
   29 inserts and asserted on an empty queue at c=1074). The cursor therefore has THREE seat states:
   NEVER-SEATED names the head, SEATED names its node, PARKED names nothing and is re-seated by the next append
   that lands past it.
3. **The pair pop happens at the FILL, not at consumption.** Loading a stage removes the entry from the PDB
   *and* the FTQ together; the four release sites stop raising `pt_ftq_pop_req` and become AB motion. This
   ruling's parenthetical "(and the look-ahead `AB1`)" is what `memcpy` falsified; see D14.
4. **The row on an assembled instruction is the request-time row** (`AB0.stamp.bb_idx`), one row per fetch
   target that got requested. This overrides the plan's §1 narrowing that the row must come from the FTQ
   stream: when BAC re-forms the same range under a new row, Fetch assembles it with the row of the generation
   that was requested and does not notice. Accepted deliberately.
5. **`clear_head_history` is legacy and goes with the head view** (verified in code): `bpu_history_valid` was
   set `True` by every insert, its only reader was `pop_head`'s refusal branch, that refusal's `PopHeadResp`
   was read by nobody, and the clear was *defined* as same-cycle with the pop. A bit that only the event it
   gates can clear is not a protocol. The pop became unconditional, which also retires D6a's "a refused pop is
   a lost pop" hazard. One law is kept as a comment, not as code: delta §1.3's "clear ONLY
   `bpu_history_valid`, never `bb_idx`" existed because an earlier clear zeroed the row and silently trained
   row 0.

Step 1 gated clean (six streams byte-identical; FTQ suite 154 passed against 167; Fetch 62 failures against
the D9.4 baseline's 63 with zero new; checker identical). Step 2's gate was mixed and is recorded in full:
`add` 2455→2454, `rvc` 1670→**1708**, `structural` 2024→2024, `ziccid` 7492→**7219**, `median` 48219→**48116**
(all streams identical, `run_o3_trace.py --seed 1`) and **`memcpy` did not halt** (120,003 cycles, truncated at
instruction 192). The freeze was structural, not a bug in the usual sense: **under fill-pop, an entry that can
never be filled can never be freed** — consumption-pop had a release site for "the walk ran past this target",
and moving the pop to the fill deleted that act along with the pop. A claim the PC has overtaken is a permanent
head obstruction, and a taken-exit redirect at `pred_target` creates that state with no squash. `median`
showed the same class from the other side: eight live queue entries all naming `800027e4-800027fe`.

**A refuted reading of my own, kept:** I reported `memcpy`'s stall as D13 ruling 4 letting a *stale*
`pred_target` from an old-generation stage steer the PC. Measurement killed it — the straddle never fires on
that stretch (28 emits, 0 spent look-aheads) and the `[0x80002040,0x80002044)` stage stamp was an EFFECT of the
defect, not its cause.

**D14 — the two-slot assembly protocol, and the fill is the ONLY pop (ruled 2026-10-19, user).**

D13 ruling 3 as literally written was falsified by `memcpy`, not merely by argument: BAC's terminal law makes a
taken exit's successor a **one-granule** fetch target (`memcpy` at `0x8000277e`: a 4-byte branch whose key is
`0x80002780`, so `succ = [0x80002780, 0x80002782)`), and the straddle consumes that whole target as a *view*.
Under "only an `_AB0` fill frees", its claim has no removing act at all: the PC — owned by the straddle as
`start + 2 == succ.end_pc`, with no stop-and-jump — can never fall inside that range again, the queue fills to
eight re-forms, and BAC stalls on `sm_is_full()`. Census: `memcpy` 26 straddles / 1 such event, `rvc` 355/0,
`median` 58/0.

The user's replacement law, in its own terms:

1. **Per-slot stored state is only `E` or `V`.** `C` is not a state: it is a combinational condition meaning
   "this valid slot's target was used by the assembly in THIS cycle". `E|V → V` on a fill; `V → E` when the
   slot is `C` and no fill lands in it. An `E` slot holds no valid information. If assembly cannot continue for
   lack of bytes it **stalls** until enough bytes are filled — no third state, no bypass, and no carry buffer:
   "there's no carry buffer, only AB0/AB1".
2. **`C` includes abandonment, not only emission.** A resteer, a taken-exit redirect, a pass-over of a range
   the PC has left, or a retired fault all make the slot used in that cycle. Only `do_squash` forces slots to
   `E` directly. Load-bearing: a slot abandoned without being marked used stays `V`, the fill conditions then
   refuse a fresh `AB0`, and the target's claim — already popped at its fill — never re-appears.
3. **At most one fill per cycle, and it is the only pop.** The conditions are evaluated on cycle-entry states
   and are mutually exclusive (verified as a case table), so one pop per cycle is a consequence of the
   conditions rather than a budget: `shift AB1→AB0` iff (`AB0` is `E` or `C`) and (`AB1` is `V` and not `C`) —
   free, the successor's pair went when it was filled into `AB1`; `fill AB0` iff `AB0` is `E`, or (`AB0` is `C`
   and (`AB1` is `E` or `C`)); `fill AB1` iff `AB0` is not `E` and ((`AB0` is `C` and `AB1` is `V` and not `C`)
   — the refill after the shift — or (`AB0` is not `C` and `AB1` is `E`) — the pre-fill that makes the
   straddle's tail available in the predecessor's cycle).
4. **A per-thread assembly PC is the arbiter, not a stage-adjacency check.** Each cycle assembly starts at
   `AB0` (always the older bytes) and continues into `AB1`; the PC advances by the execution model of the
   instructions actually assembled. So a straddle that completes `AB1`'s one-granule target applies **that
   target's own terminal** — the stop-and-jump the ordinary walk has and the straddle bypassed.
5. **The PDB ledger checks against the FTQ only; `AB0`/`AB1` are self-managed**, and the fill protocol
   isolates the two.

`FtqWait` was deleted as a state in the same increment: its only load-bearing function at a release was to veto
the request port, so a thread-wide veto was closing the port on the one cycle the prefetch had, with one FT
consumed per cycle and one request slot per cycle. The refusal moved to the port, keyed by name, then by age,
then disappeared entirely under D15.

Three rulings the measurement forced, recorded because each contradicts something written earlier here:
**(a)** `ziccid`'s "18 lost instructions" was a **gate-criterion error on my part**, not a defect — `loop2` is
Ziccid's ordering property and line 63 `bnez a1, next_loop2` makes the new-image outcome an explicit legal
exit; the only forbidden outcome is `a0=1 ∧ a1=0` on the stale path. Gate it on PASS plus "the illegal
combination is never committed", and exempt the eviction stints from stream comparison.
**(b)** freeing a PDB entry whose transaction is still outstanding is unsafe *because the index IS the txn_id*:
a freed index re-allocated before its response lands makes the late response write the old target's bytes into
the new target's entry, so the pair pop is gated on delivery (`pair_pop_undelivered`).
**(c)** a request is never blocked by an outstanding or completed transaction: `IcacheAccessComplete` is set
*by* a response arriving, so closing the port on it was closing the port on the cycle a transaction finished;
the bound became "a free slot exists", and `count` had to be fixed to mean the live chain because
`_icache_buf_invalidate_after_head` left discarded entries' increments in it — a phantom occupancy that
starved the requester.

And one reordering that bought nothing: running the two-slot protocol *before* the requester (so a fill frees a
name before any act asks whether the ledger covers it) made `median` halt at 47,925 with a PC-stream identical
to canonical, and was then **superseded the same day** — the name itself is the defect, since coverage keyed on
`end_pc` matches a different live target that merely shares that boundary. The reorder only changed which entry
the false match found.

**D15 — the request is decided by protocol, not by signature (ruled and built 2026-10-19, user).**

The directive: "build the peek request based on protocol, not signature comparing. Does prefetch get a new peek
through the FTQ peek interface? Is the peaked entry requested? Only request if you get a new peek and not yet
requested" — together with the foundation statement "the prefetch should keep icache request 1:1 to the FTQ
entries". Rejected as bases for the request law, all of them signature tests: `end_pc` coverage (the law that
deadlocked `median`), the wider `(start_pc, end_pc)` signature, and the intra-tick reordering above.

The premise that made this a redesign rather than a tweak was that **the peek interface exposes no identity**
(`ftq_peek_peek_method` returns `_entry_to_head_entry(entry)`, and `FTQHeadEntry` carries only
`ft_bb_idx/start_pc/end_pc/pred_target/is_branch/branch_taken/window_base/slots_valid` — no queue position, no
serial), so "was THIS entry requested?" was inexpressible. A per-thread insert serial was designed for it
(`FTQEntry.ftq_serial`, minted at insert, unique among live entries, carried entry → peek response → ledger
stamp), with `bb_idx` rejected because it is a generation label that re-forms (measured: `memcpy` 907 pushes
over 89 distinct ranges, one range 6× under rows 6,1,5,3,4,7 with no squash between) and the SM slot index
rejected because slots recycle through the free list.

**The serial was not needed, and the measurement that said so** (probe `PEEKHS`, env `PYO3_PEEK_PROBE`, on
`add`/`memcpy`/`median`): presentations and distinct nodes are equal on all three (1859/1859, 6549/6549,
3867/3867) — no node is ever presented twice; the Step-5 pop-re-seat branch is **unreachable** (0 firings
against 1,651/5,886/2,133 pops); re-seat aliasing is 0; and **every** step-over the signature test performed
was a false positive (3/3 on `add`, 12/12 on `memcpy`, 53/53 on `median`). What the port genuinely cannot
express is the requester's actual question — a *newly created* node can carry an *old address* (17/169/526
post-clear presentations name a range seen before the clear, and `memcpy` k=1094 shows a re-form with a
byte-identical range) — but that case is handled by the cursor having already consumed the old presentation,
not by identity. So the law is the handshake itself:

> A seated cursor IS an unconsumed presentation. Request if presented, not vetoed, and a free ledger slot
> exists — and then **allocate, raise the I-cache request and raise the consume in the same cycle**. A cycle
> that cannot grant leaves the cursor on the node, so a presentation is held, never double-claimed. Asking is
> what moves the cursor, so it cannot be asked for twice.

`_icache_buf_names_ft` is deleted, not widened; the `end_pc` reporter survives only as a count. `_copy_stage` now
invalidates its source, because D14 rule 1 says a slot IS a fetch target and leaving `AB1` valid put one target
in two slots (measured 7 times on `median` as `shift=1, f1=0`), where the next overwrite would discard a live
claim whose pop had already been paid.

Gate (`run_o3_trace.py --seed 1`, canonical → D15): **`median` 48219 → halts at 47,935 with the stream
identical** — D14's last blocker, closed; `memcpy` 37856 → 37,795 identical; `add` 2455 → 2456; `rvc` 1670 →
1699; `structural` 2024 → 2026; `ziccid` 7492 → 7491.

**D15's pairing law — the 1:1 becomes three counted residuals (2026-10-19).** Counters per owning block:
FTQ `ftq_inserts / ftq_pops / ftq_pops_suppressed / ftq_pops_dropped / ftq_cleared / ftq_live` with residual
`inserts − pops − cleared − live`; Fetch `pdb_allocs / ab_fills / pdb_discarded / peek_consumes /
icache_requests / pdb_live` with residual `allocs − fills − discarded − live`; and `fill_pop_residual =
ab_fills − (pops + suppressed + dropped)`, evaluated in `FrontEndCL.get_perf()` because only the parent can see
both children — the fill is the queue's only pop, so those two counts are one act seen twice. `pc_below_stage`
counts D14's act-less row. Measured on all six programs (`_run_one_test_worker.py`, seed 0, det/perm pinned):
**every residual reads 0**, `ftq_pops_dropped` 0, `peek_consumes == pdb_allocs == icache_requests` exactly, and
`ab_fills` equals the independent `pair_pop_releases` on all six (1652/962/972/4035/5885/28947 — two counters at
two sites agreeing). Three consequences worth their weight:

- **`pop_name_mismatch` now reads 0 on all six**, against 87 on `median` under D13. The step-over D15 deleted
  was producing out-of-order claims; the ORDER invariant D13 claimed as the only one now has name-level
  corroboration it did not have.
- **`pc_below_stage` is 0 on all six**, which retires D14's act-less row as a live state. The instrument is
  proven to fire by a fixture (`test_a_pc_that_has_not_reached_the_range_stalls_without_abandoning` now asserts
  the counter increments), so the composed-model requirement that the row never happens measures something.
- **`ftq_pops_suppressed` is 0 on all six: unexercised, not disproved.** The arm is the law's one legal
  difference from one-pop-per-fill, and no program measured here ever takes it.

**The law's limit, stated so it is not over-read.** These counters count ACTS, not placement. Moving the pop
from the fill back to consumption — D13's rejected alternative — leaves every residual at 0, because one fill
still raises exactly one pop. They detect a leak, a double free, a skip and a silently dropped pop; whether the
pop belongs at the fill remains a reading of D14's case table.

**Checker fallout, fixed with the counters (2026-10-19).** `cl_checker --fv-strict` on the four front-end files
went from 2 errors to 0 (canonical: 0 errors / 0 warnings; the tree now 0 errors / 9 warnings, all R32 on the
throwaway diagnostic calls D15's strip removes). R15 was `pop_name_mismatch` written directly in `@update_once`
— buffered to `_pending_*` and committed in `up_ftq` like every registered counter. R20 was `pop_head`'s `rdy()`
guarding only `_pending_pop_tid` while the method also writes `_pending_pop_end_pc`: the pop is a one-slot
buffer whose slot is BOTH fields, so the guard now names both. Both changes are behaviour-neutral, proven by
re-measurement rather than by argument: `add` identical at 2453 cycles with every counter unchanged, and
`fill_pop_residual` still 0, which is the direct test that the stricter `rdy()` refuses no legitimate pop.


**D16 — the assembly pointer replaces the assembly PC (ruled 2026-10-21, user; step 1 LANDED 2026-10-21, step 2 LANDED 2026-10-21 with D17, the leg's far end LANDED 2026-10-22 as #116).**

The ruling has two halves, and the second is what makes the first safe. **(i) Predecode assembles; it does not
compute program counters.** "Fetch's decode uses part of the decode info, so it is a true predecode; only the
decode stage has full decode and target-PC calculation capability." So assembly carries a pointer into the two
assemble stages — a 16-bit granule of `AB0` or `AB1`, re-based when a shift moves one into the other, un-seated
when a squash empties them — and an instruction's address is a *description* of that position (the staged
target's base plus the granule), never a decision. **(ii) Assembly does not judge whether the FT ranges are
legal.** "That is left to Decode." The FT boundary is a limit it obeys, not a condition it verifies.

What that deletes, all of it address arithmetic in assembly: `is_exit = pc + size >= ftq_end_pc` (the terminal
is a fact BAC states, from `terminal_idx`, not something re-derived), the `pred_taken ∧ pred_target == 0`
demotion (its home is the producer — plan-set 2026-09-24 P4 ruling 3 already said so), the three-way settle
test in `_ensure_ab0` (assemble / abandon-forward / stall-below), and **the four PC-valued assignments that made
fetch a branch predictor of its own**: `_pending_pc = pred_target` at an ordinary taken exit and
`= ab1.pred_target` / `= ab1.end_pc` / `= next_pc` in the straddle. There is no jump because there is nothing
to jump to: the next target in the queue *is* the path BAC predicted when it moved its own front.
`do_squash` keeps no PC either — BAC takes the same event independently (`ftq_squash; _next_bacPC = new_pc`),
so the fetch-side copy was duplicate state whose only use was the arithmetic being removed.

**D14 rule 4 is revised, not rejected.** Its substance — a per-thread position is the arbiter, and the
assembly starts from `AB0` because that is where the older bytes are — survives; the unit changes from an
address to a slot. E/V + `C`, the case table, one fill per cycle and the fill-is-the-only-pop are untouched.
The consequence nobody predicted is welcome: with no range judgement, "the PC is below both stages" cannot be
stated, so **D14's act-less row and its owed rider (a) close by expressiveness**, and `pc_below_stage` is
deleted rather than retired at 0.

**The cost, stated rather than assumed.** `pt_bac_resteer_req_*` has exactly one producer, Fetch's control-miss
site, so the whole Fetch→BAC resteer leg goes — every front-end correction now originates in Decode or Commit.
That leg existed to stop a wrong path *before* it was fetched; without it the same event costs a decode squash
and the younger work it discards. It cannot be measured on the current workloads (`fetch_resteer_to_bac = 0`
on all six programs), so the honest claim is **ownership unified, cost unmeasured**, and the gate for this
change is (a) `get_pc()`/`pt_new_pc` becoming a computed view so every trace, status line and test consumer is
unchanged and "streams identical" still means something, and (b) **#101 — Decode's sequential-until-taken
check — landing in the same change**, because once assembly stops judging ranges, Decode is the only place a
discontinuity can be seen. #108 dissolves in the direction the ruling predicts: it was never a missing check
but a PC decision assembly should not have been making.


**D17 — a fetch fault is an exit, and it seals the assembly (ruled 2026-10-21, user).**
D16 removes every range judgement from assembly, including the one that was
accidentally keeping the front end alive after a synchronous fetch fault.
`_ensure_ab0` used to stall when `_pending_pc < ft.start_pc`; measurement on
`rv64ud-p-move` (analyzer copy `sa-pcbelow-pymtl3`, logs `/tmp/pcbelow/`) showed
that arm is reached on **seven `-p-` tests, 3,402 cycles in total — `move` 983,
`ma_data` 886, `ld_st` 749, `st_ld` 573, `xperm8` 139, `bset` 27, `bclr` 23 — and
every single occurrence follows a fault DynInst**: `_surface_faulted_line` emits
the fault and marks the slot used, but never advances the PC, so the post-loop
commit parks it at the faulting address while the end-of-cycle shift brings the
SUCCESSOR window into `_AB0` — a window carrying the same `mcause` 12. The state
is not self-healing; each occurrence ends only when an unrelated squash arrives.

Two consequences, both now ruled. **(1) Under the pointer law this is unsafe, not
merely different**: a position can only be placed by a stage, so the stale
successor seats the pointer at its own first granule and the walk emits a fresh
fault DynInst per window per cycle — wrong-path exceptions younger than the parked
fault, which is exactly what a synchronous exception must not permit. Decode's
continuity check is NOT the catcher (its correct redirect would land inside the
faulted window). **(2) So the law becomes explicit state**: a synchronous fault
DynInst is an exit; the cycle that surfaces or delivers one **seals** the thread,
the main walk does not run so no stage motion can seat the pointer, and only a
squash — the trap the fault provokes — unseals. The seal cannot be
`TrapPending`, because Priority 3a (`per_thread_fetch_cl.py:1221`) releases that
the very next cycle; it is its own per-thread flag, and the deferred-fault delivery
arm stays outside it or the held fault is never emitted. Counted as
`fetch_fault_seal_cycles`, which is expected to reproduce the 3,402 rather than
drive them to 0 — a stall that is a rule is worth more than a stall that is an
accident, and the numbers are the evidence the substitution is exact.

**What this exposes as still-open, and it is not D17's to fix**: the front end
starves for ~980 cycles after a fetch fault on tests that then PASS. The seal makes
that behaviour intentional and countable; it does not make it correct. The defect is
that a fault DynInst's path to a trap is not what re-anchors the front end promptly,
and it is filed separately.

**D16 step 1 — the terminal as stated data (BAC→FTQ→stamp), LANDED 2026-10-21.**
The first leg of D16 is the producer side, built alone because the assembly cannot
stop deriving a boundary until something states it. `TermKind`
(`interfaces/types.py`, alongside `BranchType`, which is the same
"one convention, no private numbering" rule) is `NO_TERMINAL` or `TAKEN`;
`term_slot` is the target's last granule in **absolute window slots** — the same
frame as the Key and the member bitmap — and BAC states both at the insert from
facts it already owns: the kind from `terminal_idx` (finalize-consume) or from the
response's terminal (one-cycle), and the slot by the one expression
`(end_pc - window_base)/2 - 1`, which is legal for BOTH end laws because a taken
exit ends at `key + 2` and an all-NT FT at the window edge, and both land the last
granule in the same place. `is_branch` survives as a separate fact ("a BTB record
was hit in this window"), which is what Decode's BTB-miss detection reads; the
fold's whole point is that it is not terminal-ness and never was.

**Three fields went, one per duplicate.** `ftq_branch_taken` → `term_kind`
(it stated the direction and was silent about the position, so every consumer
recomputed the position from `end_pc`); `BPUFinalizedRecord.branch_taken` →
deleted outright (it was `terminal_idx >= 0` written twice inside one message);
and `build_inst`'s `ftq_end_pc` argument → deleted (an address must not be a
second way of stating the boundary the stamp already states). The peek leg and the
`FetchTargetStamp` carry the same two fields, so terminal-ness now travels from
BAC to the assembly without any consumer touching an address to get it.

**The assembly-side demotion is deleted, and the reason is measured, not asserted.**
`pred_taken ∧ pred_target == 0` used to be repaired in `build_inst` as well as at
the producer. It is the producer's law alone now (BPU v2 §1.8 step 4b — already
pinned by `test_targetless_taken_terminal_is_demoted_at_the_producer`,
`test_empty_ras_return_terminal_is_demoted_too` and
`test_the_l2_triple_applies_step_4bs_demote_too`), and the licence for the deletion
is a want-0 counter at the one place every target passes through:
`ftq_term_taken_no_target`, which read **0 on all 204 `-p-` tests in both
configurations and on all six programs**. The deletion is falsifiable in both
directions — `test_a_taken_terminal_without_a_target_is_counted` proves the counter
is wired to the pair it names, and
`test_the_deleted_assembly_side_demotion_is_now_the_producers_law` proves the
consumer no longer repairs it, so if the producer ever regresses the ghost reappears
in the open rather than being silently fixed downstream.

**What this step did NOT do.** No behaviour change: six committed streams
byte-identical to canonical and every cycle figure unchanged, because the position
BAC states is the position `end_pc` already implied. D16's actual timing claims —
deleting the four PC-valued assignments, `_ensure_ab0`'s three-way range judgement,
`pc_below_stage`, and Fetch's control-miss resteer with the whole Fetch→BAC leg —
are step 2 (#112) with #101 (#114) in the same change.

**D16 step 2 / #116 — the Fetch→BAC leg, deleted at both ends (2026-10-22).** Step 2 (#112 with D17 and #114)
removed Fetch's request side and left BAC holding the other half: an input with no producer, a resteer buffer with
no writer, a 1-cycle ack pulse with no requester, and in Fetch a receiving port for that ack plus a `resteering`
flag that nothing could set. #116 deletes that remainder: BAC's `bac_resteer_from_fetch` CalleeIfcCL, `_resteer_slot_rdy`,
`bac_resteer`, the tick's P0 consume leg, the ack state (`_state_next_resteer_ack`, `_state_resteer_ack_output` and
their `_next_` pair, the pulse block, the `@update_ff` commit, `get_resteer_ack`), FetchCL's `bac_resteer_from_bac`
and its ack buffer, `PerThreadFetchCL._pending_resteering`/`_state_resteering` with `get_resteering()` and the
`_request_next_ft` veto that read it, `pt_new_resteering` on the per-thread response, and the message module
`o3/interfaces/fetch_bac_ifc.py` (it held only the request and its acknowledgment).

**The law the veto was protecting is unaffected.** "A squash outranks the same-cycle request" survives as the
re-arm check that precedes it; the veto added a second condition keyed on a flag whose only setter had been deleted,
so it could only ever read false. Deleting a guard that cannot fire changes no reachable state, which is why this
step's gate is streams-and-suites rather than a behaviour argument: nothing in the model could observe the
difference, and the burden is to show that claim rather than assert it.

**Behaviour-neutrality is proven by enumeration, not assumed.** In the pre-#116 tree every assignment to
`_pending_resteering` / `_state_resteering` in `per_thread_fetch_cl.py` is a literal `False` — construct, the
per-tick accumulator init, the reset arm, `do_squash`, `reset_stage`, and the `@update_ff` commit of one from the
other. There is no `= True` anywhere in the file, and the response field carried that constant to a parent that
stored it. So the `_request_next_ft` veto that read it could not fire, and deleting it removes no reachable state;
that is why this step's gate is streams-and-suites unchanged rather than a behaviour argument.

**A gate reading I got wrong, recorded because it changes how the cycle columns in this ADR must be read.** The
first `-p-` matched pair after #116 showed 6 of 204 dark rows moving cycles (illegal 4545→4541, `lrsc`
18240→17301, three `fcmp` variants, `fence_i` 1956→1952), each with proportionally fewer predicted FTs, pops and
row releases, while all 204 armed rows and the 13 compared streams held exactly. I concluded "reproducible per
tree, therefore caused by the edit", and held the merge. Both six streams are byte-identical, and the cause is
`@update_ff` order: `SimpleSchedulePass.schedule_ff` builds its list from a raw set of function objects ordered by
`id()`, the deterministic scheduler neither permutes nor sorts it, and `tools/sched_order.py` hashes only the
intra-cycle schedule, which excludes ff blocks. Pinning the FF order makes the candidate reproduce canonical's
rows to the counter; moving one unrelated FF block (`s.core.iew.lsq::up_clear`) in untouched canonical reproduces
all six candidate rows. **Consequence for this ADR, not just for #116: `perm=` plus `order=` does not identify a
run, so no cross-tree cycle figure recorded here — including the ±4 "attribution band" and every matched-pair A/B
— is evidence of a code effect unless the streams also moved. Streams are the oracle; the cycle columns are
draws.** The FF-order gap is filed separately (#118) and is a defect of its own, not a gate detail; the ruling that
came out of it — commit order stays unpinned, committed streams are the only cross-tree oracle, and
reproducibility is not causality — is **ADR-0053**.

**Why leaving it was not an option, stated as the rule it is.** A test can drive a port no component in the
machine can call, and the suite stays green while pinning an interface instead of a behaviour. That is the same
defect class `btb_flush_req` is filed under (#55), and the reason both BACV2's `test_no_deleted_ports_exist` and
Fetch's `TestResteerLegIsDeleted` now assert absence by name, on both sides of the boundary, including that the
message module itself is gone.

## D9.4 amendment 2026-10-25 (#124): what "the straddle stops waiting" actually means

D9.4's record said the two-deep load did not move `rvc` and that the binding dependency was a
ledger one. #124 instrumented every straddle wait and classified it; the ruling is to **retire the
claim** to its precise meaning rather than change the fill protocol.

**Classification**, 2,013 waited cycles across `memcpy` / `rv64uc-p-rvc` / `median`, default and
random I-cache (`PYO3_IC_RAND=1`, seeds 1 and 3), on the 2026-10-25 tree:

- **Always `AB1`-empty.** No wait was a wrong stamp (`start_pc != key`) or a base mismatch
  (`_pending_fetch_buf_pc != key`). Classes B and C are zero — C only because every straddle
  observed sits at the window's last granule (see the latent hazard below).
- **A2i — bytes absent.** The successor's claim exists but is `Allocated`; its response has not
  marked it `DataValid`. This is the only class that grows with I-cache latency:
  `memcpy` 849/906 waits under seed 1, with 98-cycle episodes tracking the 100-cycle memory
  class. No Fetch rule can remove it.
- **A3f — the fill→use cycle.** The successor is `DataValid`, but this cycle's single fill was
  scheduled to `AB0` and the `AB1` fill lands at end-of-cycle, after the walk. Exactly one cycle
  per straddle. The fill is the pop (D13 ruling 3 / D14), so this is the pop, not a missing
  mechanism. Default waits are almost entirely this class (26/21/34; measured counters
  626/26, 323/21, 55/34 versus D9.4's 624/24 etc. from an earlier tree).

**Ruling (user, 2026-10-25): retire the claim; do not change the fill timing.** "The straddle stops
waiting for a pop" means **no wait for consumption and no wait for the successor to become the
queue head**; it does not mean no wait for the fill that stages the successor, and it cannot mean
no wait for the bytes. The early-`AB1`-fill variant that would remove A3f (predicted A3f→0, waits
become A2i only, default cycles −27/−21/−34) is filed as optional #127; it would amend D14 rule 3
and add a shift-seating special case for a 0.07–1.2% gain, so it is not taken.

**Latent hazard found by the classification (#128).** `_complete_straddle` reads `_AB1` granule 0
and seats the pointer at `granules + 1`, which is correct only because the key is window-aligned in
every observed straddle (`pc & 31 == 30`, `term_slot == 15`). D16 permits mid-window targets, so a
future terminal law could make that read skip a byte. Filed, not patched.
