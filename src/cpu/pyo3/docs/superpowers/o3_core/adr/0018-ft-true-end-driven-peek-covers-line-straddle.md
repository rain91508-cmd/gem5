# ADR 0018: FT True-End-Driven Peek Covers the Line Straddle (supersedes reactive R5/R6)

**Status: SUPERSEDED by ADR-0052 (ruled 2026-10-12, final at D13/D14/D15 on 2026-10-19).** Its *subject*
survives — the front end prefetches one fetch target ahead of the one it is assembling, through a second
position the storage manager owns, advanced only on a granted request (D15) — and the ADR's whole reason
for existing does not: the line straddle it was designed to cover is deleted (I4), the end-covering
geometry it argued for is void (claim 1 below), and its fault granularity was restated at the window by
ruling (claim 2). It is NOT edited into agreement: the body below is the 2026-09 reasoning, kept because
the supersession notice and ADR-0052's history both cite it, and the gate it named (`rv64uc-v-rvc`) is
still open as #90. Status was "Proposed (pending the verification gates in §Gates)"; those gates were
overtaken by the rulings above rather than passed.

**SUPERSESSION NOTICE (2026-10-12) — two of this ADR's three claims no longer hold, and neither is
silently rewritten.**

1. **The end-covering peek is void.** It exists because an FT could reach past its window into the next
   line, so the trailing bytes needed a second line. ADR-0051 made that reach impossible (an FT lies
   inside one window) and ADR-0052 D1 made the window the fetch unit, so the peek now requests
   `window(peek_start_pc)` — the START, not `end_pc − 1`. The line-straddle machinery this ADR built
   (the merge register, the reactive R5/R6 arms) is deleted by ADR-0052 I4 rather than proved
   unreachable; see ADR-0052 C1.
2. **The fault granularity is restated at the window, by the user's ruling of 2026-10-12.** This ADR
   attributed a fetch fault to *the line* an instruction straddles into, with `mcause` 12 rather than 2
   for that case. Since ADR-0052 I4.1 the fetch buffer IS a window, so a fault is now reported once per
   **faulted-window encounter**: a faulted line yields two faulted windows, and the trap fires at the
   first of them the walk reaches. No line concept survives inside Fetch (D7). **What this does not
   settle:** the named gate for the straddle-into-unmapped-region case, `rv64uc-v-rvc`, fails
   pre-existing (#90, `exit=5` @30707) and `-v-` is not run locally, so the ruling closes #87 by
   argument — granularity follows the buffer — and leaves #90 as the missing evidence.

## Context

ADR 0017 replaced the blind linear I-cache prefetch with a second FTQ peek read
port; the peek prefetches `line(peek_start_pc)` — the *start* line of the next
FT. Under the BAC geometry this under-fetches:

- An FT is exactly `fetch_target_width` **32 bytes** (`bac_cl.py`:
  `cfg_fetch_target_width=32`, "a single FTQ entry covers exactly
  fetch\_target\_width bytes").

- A cache line is **64 bytes** — so one FT is **half a cache line**, and two
  consecutive FTs live on the SAME line.

- The peek is bounded to ONE FT ahead and gated by
  `align(peek_start_pc) == current_line → skip duplicate` (ADR 0017 §3;
  `per_thread_fetch_cl.py:1603-1609`).

Consequence: when the FT's **last instruction straddles the cache-line
boundary** (a 32-bit inst at byte offset 62 → tail bytes 64-65 on the next
line), the tail line (line B) is never prefetched:

- head `[0x4fc0,0x4fe0)`, peek `[0x4fe0,0x5000)` both align to line A → peek
  skipped as "duplicate";

- the peek cannot advance to `[0x5000,...]` until the `[0x4fe0,...]` FT is
  popped, which cannot happen while the straddle waits on line B.

The fetch then livelocks at the straddle (the `-v-` Sv39 case `rv64uc-v-rvc` /
`rv64uziccid-v-ziccid`). The working-tree fix addressed this **reactively** in
the fetch merge path:

- **R5** — a bounded on-demand fetch for the straddled line in
  `_prepare_merge()` (only when the shadow lacks it).

- **R6(1)** — a one-shot fetch-fault DynInst surfacing for the straddled line
  when it faults (unmapped page).

- **R6(2)** — shadow-slot ownership / full-VA dedup for the sign-extended-VA
  current-line re-demand race.

These are correct but reactive: the fetch must wait for line A, decode `hw` and
re-issue. This proposal removes the reactive machinery at the root.

## Decision

**Make the FT/FTQ entry carry the TRUE END of fetch — the last byte of the FT's
last instruction (2-byte granularity) — and drive the peek from that end so the
straddle line is part of the FT's legitimate fetch claim.**

### 1. FTQ entry: `end_pc` becomes the true last byte (extent)

BAC sets `end_pc` today as an exclusive upper bound (`search_addr`) or the branch
*start* PC. Change it (or add an `end_extent` field) so `end_pc` = address of the
last fetched byte:

- no-branch FT: the boundary instruction may be 4 bytes at offset 62 → last byte
  extends into line B; `end_pc = start + width + straddle_remainder`.

- branch FT: `end_pc = branch_pc + inst_size - 1` (the BTB already stores
  `btb_access_inst_size`, used in `bac_cl.py:834`), not `branch_pc`.

### 2. Peek: prefetch the line covering the FT's true end

`_issue_peek_icache_request` prefetches `line(peek_end_pc)` instead of
`line(peek_start_pc)`. For FT `[0x4fe0,0x5000)` whose last inst reaches
`0x5001`, `line(0x5001) = 0x5000` = line B. The "skip duplicate" gate compares
against the END-covering line (so it no longer suppresses a genuinely needed
line-B fetch).

### 3. Exit detection / redirect

With `end_pc` as the last reported byte, exit detection adjusts from
`pc == ftq_end_pc` to `pc < end_pc and pc + inst_size >= end_pc` (i.e. the
instruction that contains the FT's last byte). Not-taken fallthrough stays
`end_pc + 1` (or equivalently `end_last_inst + inst_size`).

## BAC / predictor changes (required detail)

Today BAC (`_generate_fetch_targets`, `bac_cl.py`) probes the BTB at every 2-byte
slot (`search_addr += cfg_min_inst_size`), and on a hit sets `end_pc =
search_addr` — the branch **start** PC. BC branches are trained on their **start**
PC. Under ADR 0018:

1. **BTB / predictor training index → the branch's last 2-byte-aligned byte:**
   `I = (branch_pc + inst_size - 1) & ~1`. Trained on resolve/decode/commit with
   this `I`, not `branch_pc`.
2. **Lookup (chicken-and-egg-free):** BAC's inline 2-byte scan is unchanged — a
   branch is detected when `search_addr == I`. Predict-not-taken on no hit;
   train + squash on mispredict. On hit, `end_pc = I + 1` (the branch's last
   byte, **inclusive**), and the recovered start `branch_pc = I - inst_size + 2`
   (the BTB entry already carries `inst_size` via `btb_access_inst_size`).

   - Example: a 4-byte branch at `0x4ffe` → `I = 0x5000`, FT `end_pc = 0x5001`.

   - Example: a 2-byte branch at `0x4ff0` → `I = 0x4ff0`, FT `end_pc = 0x4ff1`.
3. **`end_pc`** **convention (uniform for the peek's** **`align(end_pc)`):**

   - branch-found FT: `end_pc = I + 1` (last byte) — so `align(end_pc)` lands on
     the straddle-trail line when the exit branch straddles.

   - no-branch FT: `end_pc` stays the **exclusive** upper bound
     (`start_addr + fetch_target_width`) — `align(end_pc)` already lands on the
     straddle-trail line (e.g. FT `[0x4fe0,0x5000)` → `align(0x5000)=0x5000`).
4. **Exits / fallthrough built on** **`end_pc`** **(last byte):**

   - not-taken `next_pc = end_pc + 1` (2-byte aligned, first byte after the FT).

   - the FTQ's `pred_target`/fallthrough and the fetch exit test
     (`pc < end_pc && pc + inst_size >= end_pc`) use the last-byte convention.
5. **Peek prefetch line (the actual fix):** `_issue_peek_icache_request` builds
   `peek_line = align_to_buffer(peek_end_pc)` (was `align(peek_start_pc)`). The
   duplicate / behind gates compare this end-covering line against the current
   fetch line.

> No-branch scope note: the observed `-v-` livelock (`addi` at `0x4ffe`, a
> non-branch) is fixed by item 5 alone, because the peek FT is a no-branch
> `[0x4fe0,0x5000)` whose exclusive `end_pc=0x5000` makes `align=0x5000` = line B.
> Items 1-4 (the BTB last-byte indexing + `end_pc` last-byte for branch FTs) are
> required for **branch**-exit straddles and keep lookup/training consistent.

## Fault address (Spike-validated, directive 2026-08-31)

Spike fetches instructions as 2-byte parcels and translates each parcel
independently (`insn_parcel_t`=uint16, `refill_icache` loops `pos=2..<length`;
`fetch_insn_parcel` → `fetch_slow_path(addr)` → `translate(...,FETCH)` →
`trap_instruction_page_fault(virt, addr,0,0)`). For a 4-byte instruction at
`0x4ffe` straddling into an unmapped page:

- **mepc =** **`0x4ffe`** — the spanning/faulting instruction PC.

- **mtval =** **`0x5000`** — the VA of the second 2-byte parcel, translated
  separately; the page the trap handler must map.

- **mcause = 12** (instruction page fault).

Rule for the model's fetch-fault DynInst: fault on the **spanning PC** (`0x4ffe`)
carrying **mtval = the straddled VA** (line B, `0x5000`). This is R6/1's
surface-the-straddle-fault behavior, now validated against Spike. Combined with
item 5 (peek prefetches `align(peek_end_pc)` = line B) it makes the fetch
FT-directed and fault-surfacing without R5's on-demand re-request.

## Implementer guidance — the decoupled peek advance (READ FIRST)

The peek-advance is driven **exclusively by the I-cache prefetch (FT-driven)**,
decoupled from pre-decode pop. The StorageManager's read-stall is the intended
"pop head may not pass the peek head" back-pressure — it is NOT a bug. It
self-frees as soon as the peek advances; therefore **the prefetch must keep the
peek ahead of the head at all times**. Concretely:

1. **Advance the peek for EVERY peeked FT the prefetch processes — including
   when it issues NO new line request.** Do NOT early-return on
   "line already pending" / "line is the current line (duplicate)" / "line
   behind" / "peeked FT fully covered" without advancing. If the peek only
   advances when a request issues, it lags the head, pops reach
   `head == peek_head`, and the SM read-stall has nothing to clear → hang.
   This is the exact bug found 2026-08-31 (AMO/si/mi -p- TIMEOUTs).
2. **Seed:** when the peek is INVALID but a head FT exists, issue ONE
   peek-advance (SM positions `peek = next(head)`).
3. **Read-stall:** when `peek_read_stall` is set (pop blocked, peek on head),
   issue a peek-advance so the peek moves off the head and frees the stall.
4. **StorageManager (2 changes):**
   (a) REMOVE the pop\_front assert — a persistent read-stall is legal; it
   resolves once a prefetch advance fires;
   (b) in the peek-advance step, clear `_next_read_stall[tid]` so a standalone
   prefetch advance frees a stalled pop (not just a pop-paired advance).
5. **Pop sites do NOT advance the peek** (removed). A pop pairs with whatever
   peek-advance the prefetch issued that same cycle (`peek_adv_pending` in the
   SM pop step), so pops proceed and the stale read-stall clears.

Antipattern (what NOT to do): gating the peek-advance on the `_issue_peek_icache_request`
successfully issuing a new line request, or returning early without advancing.

## Why this supersedes R5/R6 (the alignment claim)

The straddle line becomes reachable through the **normal peek → line-fetch →
normal fault-surfacing** path, not the special merge path:

- **R5 removed:** line B is prefetched proactively by the peek before the fetch
  parses offset 62 — no reactive demand, no bubble.

- **R6(1) removed:** when line B genuinely faults (unmapped page, the `-v-`
  demand-paging case), its fetch is a **normal FT line fetch**, so the fetch's
  existing line-fault handling surfaces it as a fetch-fault DynInst for the
  spanning PC (fetch→fault→map→sret→re-fetch), exactly as R6(1) did manually.
  Because the FT now legitimately claims line B, the fetch does not discard the
  fault as a speculative prefetch.

## Gates (must pass before R6 code is deleted)

The removal is conditional; verify all three:

1. **Peek fires on the fault path.** The peek is suppressed in
   `FtqWait`/`TrapPending`/`QuiescePending` (`per_thread_fetch_cl.py:1580`) and
   needs a valid non-stalled peek entry. Confirm that with the corrected extent
   the peek issues line B during the trap→map→sret→re-fetch recovery, not only
   in steady state.
2. **A peek-prefetched line's fault is surfaced when consumed**, not discarded
   as a speculative prefetch. This is the crux of removing R6(1).
3. **R6(2) is orthogonal** — the sign-extended-VA current-line re-demand race /
   shadow-slot ownership is a *separate* fetch-buffer bug. It is likely still
   required regardless of this change.

Until gates 1-2 hold, keep R5/R6 as the correctness net (they are verified) and
treat this as the proactive/performance completion.

## Spec / ADR impact

- Extends ADR 0017 (`line(peek_start_pc)` → `line(peek_end_pc)`; skip-duplicate
  gate scope). Does not overturn it.

- BAC: `end_pc` semantics (§ 2.3) branch-start/exclusive → true last byte;
  carries the BTB-provided `inst_size`.

- Fetch exit detection: `pc == end_pc` → `pc < end_pc && pc + size >= end_pc`.

- Not-taken BTB: on no-hit predict not-taken; on mispredict train+squash → no
  lookup chicken-and-egg (the inline 2-byte BAC BTB scan walks each slot).

## Status

**VERIFIED (2026-08-31): ADR 0018 (FT-driven peek advance) DOES fix the** **`-v-`
livelock WITHOUT R5/R6** — in the **additive** form that will be landed:

- Keep the pop-site peek advances; `_issue_peek_icache_request` additionally
  seeds/advances the peek (FT-driven) and covers the peeked FT's end line
  (`align(peek_end_pc)`), plus the Spike-parity mtval fix
  (`_pending_icache_buf_vaddr[idx]`).

- Result: `rv64uc-v-rvc` **PASS** (110432–115612); `-p-` sweep (supported set)
  **174 PASS / 1 TIMEOUT (`rv64ua-p-lrsc`, known higher-cap) / 0 FAIL**;
  `rv64uziccid-p-ziccid` PASS.

**DECOUPLED variant — diagnosis (2026-08-31, in** **`sa-adr0018dec-pymtl3`).** Two
distinct fetch-livelocks surfaced, only the first resolved:

1. **rvc-v /** **`rv64ud-p-move`** **deadlock — FIXED:** the peek was parked on the head
   (`peek==head`) during wait states, so the pop to advance read-stalled and,
   in `FtqWait`/`st=11`, the then-gated prefetch could not advance the peek →
   deadlock. Fix: the prefetch's peek-advance must fire **even in wait states**
   (keep the peek ahead of the head), gating only the line REQUEST. After this,
   `rv64ud-p-move` passes (2485 cyc).
2. **`rv64ua-p-*`** **AMO stall — REMAINING (deep).** Instrumented probe: the fetch
   requests **line** **`0x3000`** every other cycle (`icreq=True icv=0x80003000`) yet
   both fetch buffers stay invalid — the line's **response never arrives**. A
   request-handshake / response-drop (MSHR/buffer) issue under the always-ahead,
   always-advancing peek — not a dedup problem (removing the decode-line dedup
   did not change it), and not the wait-state deadlock. Requires tracing the
   demand↔peek request-slot/MSHR interaction. Not yet resolved.

Conclusion: the additive form (pop advances kept) remains the verified,
regression-clean landing candidate. Full SM pop/peek decoupling needs resolving
both livelocks above + implementer guidance below before it can replace it.

mtval note (Spike-validated): the fallback `_pending_pc` is replaced by the
requested line's VA (`_pending_icache_buf_vaddr[idx]` = `0x5000`) so the trap
handler maps the straddled page.

## Related

ADR 0017 (FTQ-peek-driven I-cache request); plan-set
`2026-08-31-plan-set-vv-sv39-fetch-fault-livelock.md` (R5/R6 reactive fix);
`bac_cl.py` `_generate_fetch_targets`.
