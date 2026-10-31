# FTQ (Fetch Target Queue) — Block Specification

> **Parent spec:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **gem5 reference:** `src/cpu/o3/ftq.hh`, `src/cpu/o3/ftq.cc`

---

## 1. Interfaces and Signals

### 1.1 BAC → FTQ: `bac_to_ftq` (Registered)

Carries finalized fetch target entries from BAC to FTQ for enqueue. One entry per cycle, registered (1-cycle latency).

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_entry_valid` | 1 | Fetch target entry is valid this cycle |
| `ftq_tid` | ThreadIdWidth | Thread ID |
| `ftq_start_pc` | AddrWidth | Start PC of the fetch target |
| `ftq_end_pc` | AddrWidth | End PC of the fetch target |
| `ftq_pred_target` | AddrWidth | Predicted target PC. Always populated by BAC's `finalize()`. Fetch keys on the **A-3 sentinel** (`pred_target != 0` means "this FT has a terminal"), not on `is_branch`: an all-not-taken ending FT carries `is_branch=1` with `pred_target=0` and Fetch does not jump at its edge (delta §2.2) |
| `ftq_is_branch` | 1 | Fetch target ends the BB (v2 delta §1.1 semantic flip: `is_branch=1` with `term_kind=NO_TERMINAL` is legal and common). NOT terminal-ness |
| `ftq_term_kind` | 2 | ADR-0052 D16: how the FT ends — `NO_TERMINAL` (nothing predicted taken, the target runs out at its last granule) or `TAKEN` (the granule at `ftq_term_slot` jumps to `ftq_pred_target`). Replaces `ftq_branch_taken`. `TAKEN` with `ftq_pred_target == 0` is illegal at the producer (BPU v2 §1.8 step 4b) and counted here if it ever arrives (`ftq_term_taken_no_target`, diagnostic only — and **not** reset by global reset: the CL `up_ftq` reset branch leaves that counter standing while it resets the other perf counters) |
| `ftq_term_slot` | 4 | ADR-0052 D16: the FT's last granule in absolute window slots, `(end_pc - window_base)/2 - 1`; `-1` = no boundary |
| `ftq_bb_idx` | BasicBlockIdxWidth | The BB row the BPU returned for this fetch target (`None` = no known row). **Not** a unique-row anchor and **not** a key for any lookup — every FT of a BB carries the same row (delta §1.2) |
| `ftq_window_base` | AddrWidth | `align_down(start_pc, FT_SIZE)`, copied verbatim |
| `ftq_slots_valid` | 16 | Member bitmap at 2B granularity, absolutely indexed; the BPU row's `ft_bitmap` verbatim |

Notes:
- `end_pc` is always valid at insertion (BAC finalizes before inserting); `nullptr` encoded as `MaxAddr`.
- There is no `bpu_history_valid` on this interface and none in the entry. The field was deleted outright by
  ADR-0052 D13 (ruling 5); nothing is "implicitly 1 at insertion" because there is nothing to be 1 (§4.5).
- `bb_idx` semantics (v2 delta §1.2, replacing v1's inheritance): **every** FT carries the index the BPU
  returned for it — `predict_ft` returns the open row's index for a branch-less FT too — so no propagation,
  no "most recent branch entry's `bb_idx`", and no `-1` fallback. The consequence the v1 note drew ("this
  ensures `get_oldest_bpu_anchor()` = head entry's `bb_idx`") was about a uniqueness that does not exist.
- The entry is **immutable after insert**: D13 (ruling 5) deleted `clear_head_history`, which was the only
  post-insert mutation, so every field written at insertion is the value the entry dies with (delta §1.5).
- All signals are registered (1-cycle pipeline latency between BAC and FTQ).

### 1.2 FTQ → Fetch: the peek port (Combinational)

**There is no head delivery to Fetch.** ADR-0052 D13 (ruling 1, 2026-10-18) deleted the FTQ's head register, the
`ftq_to_fetch` delivery, and Fetch's copy of the head, together with §1.4's pop response and delta §1.4's
idempotent re-push. The reason is not tidiness: the copy named a fetch target the queue had already destroyed,
and the request-side devices that hid that disagreement (an in-flight name ban with an age, a walk skip, a
clear-that-consumes-a-push) were compensations for it. With no copy, a destroyed target cannot be named.

Fetch's only view of the queue is the request cursor's position, read through the peek port:

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_peek_peek[MaxThreads]` | FTQHeadEntry | The fetch target at the cursor's position — 0-cycle from committed SM state, converted from the stored entry. Valid when `ftq_peek_valid == 1`. This is the port the §2.1 diagram calls `ftq_peek_peek`; there is no separate `ftq_peek_entry` / `FetchTarget`-typed peek port |
| `ftq_peek_valid[MaxThreads]` | MaxThreads | The cursor is positioned on an entry. **One observable, three cursor seat states** (ADR-0052 D13 ruling 2, amended by its own measurement): NEVER-SEATED names the current head (cold start and post-clear recovery, one rule); SEATED names its node; PARKED — an advance that fell off the tail of a non-empty queue — names NOTHING, and is re-seated by the next append that lands past it. PARK is deliberately not folded into "empty": a cursor that re-names the head from the tail would claim a target the ledger already backs, and under fill-pop that is a second pop for one queue entry |
| `ftq_peek_advance[MaxThreads]` | MaxThreads | Consume the presented entry and move the cursor. Under ADR-0052 D15 the advance is raised **only** in the same cycle as the allocation and the I-cache request for the target it names: a seated cursor is an unconsumed presentation, so the advance is the handshake's accept, never a step-over |
| `ftq_peek_reset[MaxThreads]` | MaxThreads | Re-seat the cursor on the current head (squash / reset). Idempotent per thread |
| ~~`ftq_peek_read_stall[MaxThreads]`~~ | — | **Deleted (ADR-0052 D9.2):** the pop no longer consults the request cursor, so there is no stall to report |

BAC's old head-read port (`read_head`) is **DELETED** (task #109, §4.2): it had no model-side caller and mixed
the live chain with a committed count. The queue still has one head, and it is the chain's front; the pop and
the peek read it.

### 1.3 Fetch → FTQ: Control Signals (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `pop_head_req_valid` | 1 | Request to pop the head entry. Raised by exactly one event — an assemble-stage **fill** (ADR-0052 D13 ruling 3, D14 rule 3) — and never by the walk's consumption, release or abandonment |
| `pop_head_req_tid` | ThreadIdWidth | Thread ID of the FTQ partition to pop from |
| `pop_head_req_end_pc` | AddrWidth | **Report only.** The keying boundary of the target the fill claims. The pop is positional; this field is compared with the queue head to count disagreements (`pop_name_mismatch`) and may not choose, refuse or retry anything — a fetch target's endpoints are not identities (a redirect moves `start_pc`; a re-form under a newer prediction moves `end_pc`), so ORDER is the invariant and the name only says whether it held. A mismatch is counted only when a name was actually reported (`pop_name != 0`); a `0` report is no name, not a disagreement |

### 1.4 FTQ → Fetch: Pop Response — DELETED (ADR-0052 D13 ruling 5)

The pop response (`pop_head_resp_valid/success/fail_reason`) no longer exists, because the pop has no failure
case left to report. Its one refusal was "history not yet cleared for the head", and that condition was
self-gating: `bpu_history_valid` was set by every insert, `clear_head_history` was *defined* as same-cycle with
the pop, and the only reader of the refusal was the pop itself. A bit that only the event it gates can clear is
not a protocol, so the bit, the clear and the response were deleted together and the pop became unconditional —
which also retires ADR-0052 D6a's "a refused pop is a lost pop" hazard and the retriable-pop machinery that
hinged on it.

### 1.5 BAC → FTQ: Control Signals (Combinational)

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_squash[MaxThreads]` | MaxThreads | Squash all entries for this thread. Clears all entries and restores `Valid` state |
| `ftq_anchor_req[MaxThreads]` | MaxThreads | **DELETED (G10f, 2026-10-30).** The queue's side of this was the `get_oldest_bpu_anchor(tid)` callee (§4.8, deleted); nothing in the composed front end called it, and the port is deleted with the callee, not kept as a query |

### 1.5a Fetch → FTQ: `clear_head_history` — DELETED (ADR-0052 D13 ruling 5)

The signal, the entry bit it cleared and the pop branch that read it are gone. See §4.5 for what was removed,
what replaced it and why the law it carried (never clear `bb_idx`) still stands as a prohibition.

### 1.5b BAC → FTQ: `reset_state` (CalleeIfcCL)

`reset_state` is a CalleeIfcCL on FTQ, called by BAC's `ftq_reset_state` CallerIfcCL. Clears all entries for tid and sets VALID status. Processed in @update_ff via `_pending_reset_state[tid]`. (There is no longer a head register to invalidate alongside the entries — §3.3.)

### 1.6 FTQ → BAC: Status Signals (Combinational)

Queue status feedback to BAC for flow control (full/ready).

| Signal | Width | Description |
|--------|-------|-------------|
| `ftq_full[MaxThreads]` | MaxThreads | Per-thread queue full (`count[tid] >= FTQSize`) |
| `ftq_ready[MaxThreads]` | MaxThreads | Per-thread FTQ is ready (`ftqStatus != Invalid`) |
| ~~`ftq_anchor_idx`~~ | — | **DELETED (G10f, 2026-10-30).** The `bb_idx` of the oldest queued entry, obtained by walking the chain, is no longer a signal: it had no consumer, and since v2 a BB's FTs share one row, so it never identified a unique FTQ target even when it was read. The anchor law is stamp → covering (§4.8a) → fail (§2.2, BAC §1.4) |

---

## 2. Major Data Flows

### 2.1 Normal Enqueue-Dequeue Flow

The primary data path: BAC produces fetch targets → the FTQ buffers them → Fetch requests their bytes and
assembles them. **One fetch target corresponds to one prefetch-buffer entry, one I-cache request and one
assemble-stage fill** (ADR-0052 D1, D8), and the queue's side of that correspondence is released by the fill
(D13 ruling 3, D14 rule 3). The queue itself never delivers a head to anyone: Fetch reads it only through the
request cursor's presentation (§1.2).

```
BAC                    FTQ                         Fetch
 │                      │                            │
 │  bac_to_ftq          │                            │
 │  (registered)        │                            │
 │─────────────────────▶│                            │
 │  ftq_entry_valid=1   │                            │
 │  start_pc,end_pc,    │  ftq_peek_peek / _valid    │
 │  pred_target,        │◀───────────────────────────│  (the cursor's presentation)
 │  is_branch,taken,    │───────────────────────────▶│
 │  bb_idx,window_base, │  the entry at the cursor   │
 │  slots_valid         │                            │
 │                      │                            │  allocate a prefetch entry,
 │                      │                            │  stamp it with THIS target,
 │                      │                            │  issue one I-cache request
 │                      │  ftq_peek_advance          │◀── (raised in the same cycle)
 │                      │◀───────────────────────────│
 │                      │                            │
 │                      │                            │  bytes land in the entry
 │                      │                            │  (the response marks only it)
 │                      │                            │
 │                      │  pop_head (positional)     │◀── THE FILL moves bytes+stamp
 │                      │◀───────────────────────────│    into AB0 or AB1 and frees
 │                      │  reports end_pc           │    the ledger's FIFO head
 │                      │                            │    (the pair pop)
```

**What each participant does per cycle (no SRAM read bubble exists — ADR-0052 D13 ruling 1 deleted the head
register whose job was to hide one):**

| Step | BAC | FTQ | Fetch |
|------|-----|-----|-------|
| Produce | Drive `bac_to_ftq` with one finalized FT | — | — |
| Enqueue | — | Insert the entry into the thread's SM chain (registered, §1.1) | — |
| Ask | — | Present the entry at the request cursor (`ftq_peek_peek`) | Allocate the prefetch entry + stamp, raise the I-cache request, raise `ftq_peek_advance` — all in the same cycle, or none of them (ADR-0052 D15) |
| Answer | — | — | The response marks the entry its `txn_id` names and nothing else (D9.1) |
| Fill | — | Apply the positional `pop_head` the fill raised | `_service_stages` copies bytes **and** stamp from the ledger's FIFO head into a slot and frees that head — this is the queue's only pop (D13 ruling 3, D14 rule 3) |
| Assemble | — | — | The walk reads `AB0 ∪ AB1`; consumption is slot motion only and raises no pop (D14 rule 3) |

There is no "pop, then wait one cycle for the next head" step: with no head register, the head is the chain's
front, which the peek port and the pop read from the same place.

### 2.2 BB-Row Lifecycle Flow

The `bb_idx` checkpoint flows through the FTQ from creation to squash. It is a **label carried by the entry**,
not a permit, not a key, and not a second identity.

```
predict_ft() → the BPU's open row → bb_idx
    │
    ├── FTQ.insert(): bb_idx stored in the entry, verbatim, and never written again.
    │     Every FT of the BB carries the SAME row (delta §1.2), so an FTQ lookup must
    │     not be keyed on it — the `_entries_by_bb_idx` dict and `ftq_get_by_bb_idx`
    │     are deleted (§4.8, delta §1.2).
    │
    ├── Normal consumption path:
    │     the fetch target is released by its FILL (§2.1), and the row an assembled
    │     instruction carries is the row of the generation that was REQUESTED — the
    │     stage's stamp (ADR-0052 D13 ruling 4). There is no clear event on this path:
    │     `clear_head_history` is deleted (§4.5), so nothing detaches a row from a
    │     live entry and the entry itself dies at the fill.
    │
    └── Squash path:
          BAC anchors the squash at ITS OWN causing instruction's row
          (`bc_bb_idx` / `dec_bpu_bb_idx`; Fetch's resteer anchor was deleted with its leg — BAC §1.4), validated by BAC
          against the BPU (2026-09-25 anchor law, delta §1.2) — NOT at the FTQ's oldest
          queued row, and never at `BPU.cur_bb_idx` (the arena's newest row frees
          nothing). `ftq.squash(tid)` then discards EVERY FT of the thread.
```

### 2.3 Squash Recovery Flow

Two distinct recovery paths, all ending with BAC calling `ftq.squash()`.

**Path 1: BAC-initiated squash** (Commit/Decode mispredict, Drain)

```
Commit/Decode ──▶ BAC ──▶ BPU squash at the CAUSING ROW ──▶ ftq.squash(tid)
                              │                                 │
                              │ anchor = the row of the         │ count=0, status=Valid
                              │ instruction that caused the     │
                              │ squash (bc_bb_idx /             │
                              │ dec_bpu_bb_idx),                │
                              │ validated by BAC (2026-09-25    │
                              │ anchor law, delta §1.2)         │
                              ▼                                 ▼
                         BPU freed from its own          FTQ empty, ready
                         flush point                     BAC resumes next cycle
```

A squash is **whole-thread**: the queue has no "squash to an entry" and carries no squash position, which is
the fact that lets Fetch's request cursor be re-seated by a reset alone and lets Fetch hold no position of its
own (ADR-0052 D13 ruling 2). The fetch-side consequences of the same event are the two slots forced to `E`
(`do_squash` is the only thing that does that directly, D14 rule 2) and the ledger discarded with a cursor
re-arm (Fetch §2.6).

**Path 2 — DELETED (ADR-0052 D13 ruling 5).** There used to be a second recovery path: a `popHead()` that failed
because the head's BPU history had not been cleared drove `ftqStatus = Invalid`, and BAC recovered by squashing
its histories and the queue on the next cycle. The refusal is gone with the bit that caused it, so the FTQ has
one recovery path and one status meaning. What the path was actually protecting — a pop that could not proceed —
now cannot occur, and the pairing it would have broken is a counted residual instead
(`ftq_pairing_residual`, `fill_pop_residual`).

### 2.3 Back-Pressure Flow

```
FTQ full (count[tid] >= FTQSize)
    │
    ▼
ftq_full[tid] = 1 (combinational from counter)
    │
    ▼
BAC reads ftq_full → enters FTQFull state → stops producing FTs
    │
    ▼
Fetch FILLS a stage → the fill's pair pop frees the head → count decreases
    │
    ▼
ftq_full[tid] = 0 → BAC exits FTQFull → resumes prediction
```

Key: FTQ fullness does NOT directly stall the walk. Two things are true at once under ADR-0052 D13/D14, and
the second is the accepted cost of the ruling rather than a bug:

- The walk is starved by an empty **stage**, not by an empty queue: a cycle whose `AB0` is `E` and does not
  serve the PC ends without writing a status (Fetch §3.1, ADR-0052 D14 rule 1 — no `FtqWait` state exists).
- A fetch target's queue entry is freed by its **fill**, so an entry whose bytes never land never frees
  (ADR-0052 D9's accepted consequence, stated as law by D13 ruling 3 / D14 rule 3). Memory latency therefore
  propagates into FTQ occupancy, and FTQ-full stalls BAC's finalize (delta §3.9). D14 rule 2 exists to stop
  this becoming permanent: a target the walk cannot use is marked **used** (abandonment counts), so the slot
  that held it can be replaced instead of obstructing the queue head forever.

---

## 3. Internal Data Structures

### 3.1 FTQ Entry (FetchTarget)

| Field | HW Width | Description |
|-------|----------|-------------|
| `start_pc` | AddrWidth | Start address of the fetch target |
| `end_pc` | AddrWidth | End address, **exclusive**. `MaxAddr` encodes null/invalid (BAC always finalizes before inserting, so this never appears in normal operation) |
| `pred_target` | AddrWidth | Predicted target. Always populated by BAC's `finalize()`; the `!= 0` sentinel is what says "this FT has a terminal", not `is_branch` |
| `is_branch` | 1 | v2: **this FT ends the BB** (delta §1.1). `is_branch=1` with `term_kind=NO_TERMINAL` is legal and common |
| `term_kind` | 2 | ADR-0052 D16: `NO_TERMINAL` / `TAKEN` — the FT's terminal as BAC stated it, in place of `branch_taken` |
| `term_slot` | 4 | ADR-0052 D16: absolute window slot of the FT's last granule |
| `bb_idx` | BasicBlockIdxWidth (`Optional`) | The BB row the BPU returned for this FT. `None` = no known row (a `-1` on the wire would collide with a legal index). Shared by every FT of a BB, so it is never a lookup key and never a pairing identity |
| `window_base` | AddrWidth | `align_down(start_pc, FT_SIZE)` — the one window this FT lies inside (BAC §0.2(3)) |
| `slots_valid` | 16 | Member bitmap at 2B granularity, absolutely indexed within the window |
| ~~`bpu_history_valid`~~ | — | **DELETED (ADR-0052 D13 ruling 5).** The bit was set by every insert, its only reader was the pop's refusal branch, that refusal's response was read by nobody, and the only event that cleared it was `clear_head_history`, which was *defined* as same-cycle with the pop. A bit that only the event it gates can clear is not a protocol (§4.5) |

Note: `tid` field is **omitted** in HW — thread identity is implicit from per-thread StorageManager head/tail pointers.

**Every field is written once.** `clear_head_history` was the only post-insert mutation and it is deleted, so
after insert the entry is immutable until it is freed (delta §1.5, ADR-0052 D13 ruling 5).

### 3.2 StorageManager (Shared with BPU Structures)

The FTQ uses the same StorageManager linked-list design as the other four frontend structures (hist_buf, cPred checkpoint, RAS checkpoint, iPred checkpoint). See Frontend_Block_Spec Section 2.2 for full details.

```
data[N]      : payload SRAM (width = FTQ entry width)
next[N]      : log2(N)-bit link SRAM
valid[N]     : 1-bit valid flag per entry

Per thread:
  head[tid]  : log2(N) bits — index of oldest valid entry (INVALID if empty)
  tail[tid]  : log2(N) bits — index of newest valid entry (INVALID if empty)
  count[tid] : log2(N)+1 bits — number of valid entries
```

SRAM port requirements: 1 write port (BAC enqueue) + 1 head read port + 1 **request-cursor read port**.

- The **head read** answers every reader of "what is the queue's front" from the chain itself: the pop's own
  positional apply in `pop_head` and the request cursor's `ftq_peek_peek` both take it from the same place, so a
  head and a peek can no longer name different entries (ADR-0052 D13 ruling 1 deleted the register that made the two
  distinguishable).
- The **request-cursor port** is not optional for this instance and is no longer "a second read of the next
  line": since D13 ruling 2 it is the front end's *only* read of the queue by Fetch. It is a second read
  position over the chain with three seat states (§3.3), advances only when the requester consumes a
  presentation (ADR-0052 D15), and is re-seated by the next append that lands past a parked cursor.
- The pop is a **positional free of the chain head** and consults neither the cursor nor a register
  (ADR-0052 D9.2 deleted the read-stall coupling).

### 3.3 Per-Thread State

| State Variable | Type | Description |
|----------------|------|-------------|
| `ftqStatus[tid]` | 1-bit enum | FTQ status: `Invalid=0`, `Valid=1`. (`Full` and `Locked` states from gem5 are dead code — omitted; use counter comparison for full, squash for mismatch recovery) |
| `head[tid]`, `tail[tid]`, `count[tid]` | log2(N) / log2(N)+1 | The thread's StorageManager list state. **This is the head**: the queue holds no second copy of it, so the pop and the cursor all read the chain (ADR-0052 D13 ruling 1; #109 deleted the `read_head` port) |
| ~~`ftq_head_reg[tid]`~~ | — | **DELETED (ADR-0052 D13 ruling 1).** A registered copy of the head entry, whose stated purpose was to present a head one cycle before the SM's commit made it peekable and to give Fetch a combinational read. What it actually was is in the glossary as **Head view**: a name the queue could no longer honour — the queue pushes earlier in the cycle than Fetch dispatches a squash, so the copy could name a target the queue had already destroyed (ADR-0052 D11 patched the copy, D12 could not fix it, D13 removed it). Nothing replaces the register; Fetch's assemble stage carries the stamp of the target it holds, and that is the only head view it has |
| ~~`ftq_head_valid[tid]`~~ | — | **DELETED with `ftq_head_reg`.** Every condition it distinguished (pop availability, the "1-cycle SRAM read bubble", "empty vs. Invalid") is now answered by `count[tid] > 0` and `ftqStatus[tid]` against the chain, so the 1-cycle bubble the flag marked no longer exists |
| `_pending_reset_state[tid]` | 1 bit | Pending reset_state request, processed in @update_ff |
| `peek_head[tid]` | log2(N) bits | **Request-cursor position** (the SM 2nd read port): the node the presenter is seated on. INVALID means either NEVER-SEATED or PARKED, which are distinguished by the flag below and name different things |
| `peek_parked[tid]` | 1 bit | **ADR-0052 D13 ruling 2, third seat state.** PARKED = the cursor advanced off the tail of a non-empty queue; it names NOTHING and is re-seated by the next append that lands past it. The state is not the same as "empty": reading the head from a parked position would re-name a target the ledger already backs, and because the fill is the only pop, that re-claim is a second pop for one queue entry (measured on `ziccid`: 32 pops against 29 inserts). NEVER-SEATED (INVALID and not parked) names the head — cold start and post-clear recovery in one rule |
| ~~`read_stall[tid]`~~ | — | **Deleted (ADR-0052 D9.2).** It refused a pop whose entry was the cursor, and the SM then cleared the buffered pop anyway — a refused pop is a lost pop (ADR-0052 D6a's deadlock). Replaced by one directional rule: a pop that takes the cursor's entry moves the cursor to the new head, since the popped node's forward link becomes the free-list pointer |

### 3.4 FTQ Status State Machine (Summary)

Full transition table and actions: see [Section 5](#5-control-fsm--states-transitions-and-actions).

```
    ┌───────────┐                                    ┌──────────────┐
    │  Invalid  │◀─── invalidate_ifc (no caller) ────│    Valid     │
    │ (cannot   │                                    │  (normal     │
    │  consume) │──── ftq_squash / reset_state ─────▶│  operation)  │
    └───────────┘        (both → Valid)              └──────────────┘
```

- `ftq_squash` / `reset_state` transitions from **any** state to `Valid` (empty).
- No `Locked` state — mismatch recovery uses squash directly.
- **The `Valid → Invalid` arrow no longer has a protocol reason.** In v1 a failed `popHead()` drove the queue
  Invalid and BAC recovered by squashing (§2.3 Path 2, deleted). ADR-0052 D13 ruling 5 made the pop
  unconditional, so the only writer of `Invalid` is the `invalidate_ifc` callee, which nothing in the composed
  front end calls. `Invalid` is therefore reachable only through a test fixture today; the state, its queries
  (`ftq_ready`) and its port are kept as the block's contract, not as a live condition.
- **The head register has no row in this diagram.** Updates that used to be listed as
  "ftq_head_valid / ftq_head_reg" are gone; the visible state after any event is `count[tid]` and the chain's
  front (§3.3).

---

## 4. Functionalities

### 4.1 Insert (Enqueue from BAC)

**Description:** Append a finalized fetch target at the tail of the per-thread FTQ.

**Trigger:** `bac_to_ftq.ftq_entry_valid == 1` (registered, arrives 1 cycle after BAC produces).

**Pre-condition:** `count[tid] < FTQSize` (BAC gates prediction on `ftq_full`); `ftqStatus[tid] != Invalid` (BAC gates on `ftq_ready`).

**Input data:** All fields from `bac_to_ftq` bundle, copied verbatim (`window_base`, `slots_valid` included —
delta §1.4). Nothing is derived here and no field is defaulted to a history flag: `bpu_history_valid` does not
exist (§3.1, §4.5).

**Output data:** Updated `ftq_full[tid]`, `ftq_ready[tid]`, the chain's `head/tail/count`, and — since
ADR-0052 D9.2/D13 — the **request cursor's seat**: an insert that lands on a PARKED cursor re-seats the cursor
on it, because a parked position names nothing and the requester must be able to see the new target.

**Pseudo code:**
```
insert(tid, fetchTarget):
    free_idx = priority_encoder(~valid)
    valid[free_idx] = 1
    data[free_idx] = fetchTarget            // immutable from here on (§3.1)
    if count[tid] > 0:
        next[tail[tid]] = free_idx
    else:
        head[tid] = free_idx                // the chain's front IS the head: no register to forward into
    next[free_idx] = INVALID
    tail[tid] = free_idx
    count[tid]++
    if peek_parked[tid]:                    // D13 ruling 2: the append past a parked cursor re-seats it
        peek_head[tid] = free_idx
        peek_parked[tid] = false
```

**Timing:** 1 entry/cycle. The entry is visible to a reader of the chain as soon as the StorageManager's commit
makes it part of the list — there is no "insert forwards the head register, other cases wait one SRAM read
cycle" split, because there is no register (§3.3).

### 4.1a Plain `insert` port — TEST-ONLY (G8, 2026-10-30)

The CL has a second insert port, plain `insert(tid, req)`, alongside the composed `bac_to_ftq` port. **It is
test-only: no live composed producer may be wired to it.** In composition only `bac_to_ftq` is wired
(`bac_v2_cl.py:355`); plain `insert`'s only callers are tests. Both ports buffer one pending request each, and
both are consumed in a single `up_ftq_sm` pass, plain `insert` first and `bac_to_ftq` second.

**Arbiter / backpressure.** Each port's `rdy` is false while *either* pending slot is occupied and while the
shared SM is full (`sm_is_full`, i.e. the global free list is exhausted). A caller that respects `rdy`
therefore never has both ports pending at once, and never overwrites a pending request. **A buffered pop is
not room for a same-pass insert:** the SM commits `push_back` before `pop_front`, so `rdy` stays false until
the pop applies. Each pending request is then independently gated at apply time on `ftqStatus != Invalid` and
on no same-cycle squash/reset for its tid.

**Refused-insert visibility (C-01/F-03).** The queue counts both ways a consumed insert can fail to become an
entry: `ftq_inserts_refused` increments when `sm_push_back` returns `INVALID` (capacity lost at apply), and
`ftq_inserts_dropped_control` increments when the request is consumed under `Invalid` status or a same-cycle
squash/reset (G8's test-only contract). A caller that respects `rdy` should never produce a capacity refusal;
the counter is the witness if one does. The queue still does not repair a refused insert; C-05 makes BAC's
call `rdy`-checked and loud instead.

### 4.2 ReadHead — DELETED (task #109, 2026-10-26)

**What was removed.** The `read_head` CalleeIfcCL, `ReadHeadResp` and `ReadHeadReq`. It had no
model-side caller: BAC's `ftq_read_head` was wired and never called, `FrontendCL.get_ftq_head`
was a test/diagnostic wrapper, and the FTQ block tests were the only callers. It also mixed
views — `head_valid`/`head_entry` from the live chain (`sm_peek_front`) with
`entry_count`/`head_ready` from the committed `_state_ftq_count` — so the surface disagreed
with itself in the cycle a pop or insert applied.

**What reads the head now.** The pop (`pop_head`) and the request cursor (`ftq_peek_peek`)
read the SM chain directly; the block tests read the same `sm_peek_front` and the live
`sm_count` through a test-only helper. `FTQHeadEntry` survives as the peek response type
(the interface module was renamed `ftq_read_head_ifc.py` to `ftq_head_entry_ifc.py` when #109
removed the port; the old module name is gone). Every later sentence that listed "`read_head`, the pop and the cursor"
means "the pop and the cursor"; the port is gone.

### 4.3 PopHead (Dequeue Remove)

**Description:** Free the queue's **head position**. The pop is **unconditional** and **positional**: it removes
the entry at the front of the thread's chain, whoever asked.

**Trigger:** `pop_head_req_valid == 1`. That request has exactly **one** producer: an assemble-stage **fill**
(ADR-0052 D13 ruling 3, D14 rule 3 — the fill is the only pop). The walk's consumption, a release, an
abandonment and a terminal stop all raise nothing; they are slot motion.

**Pre-condition:** the thread has a head. This is now an **assertion, not a refusal**: the raise side sees the
entry the fill took from the ledger's FIFO head, and D13 made the pop unconditional, so popping a target the
queue does not hold is a caller bug (§1.4, §4.5).

**Input data:** `pop_head_req_tid`, and `pop_head_req_end_pc` as a **report only** (§1.3).

**Output data:** none — there is no pop response (§1.4, DELETED).

**Pseudo code:**
```
popHead(req):                    // request buffered, applied in the SM-op phase
    assert peek_front(req.tid) != None      // no refusal path exists
    head = chain head for req.tid
    report_mismatch_if(head.end_pc != req.ft_end_pc && req.ft_end_pc != 0)   // counts, never chooses (§1.3)
    head[tid] = next[head[tid]]
    valid[old] = 0
    count[tid]--
    if count[tid] == 0: tail[tid] = INVALID
    if cursor was seated on the popped node: re-seat it on the new head
                                             // the popped node's forward link becomes the
                                             // free-list pointer (ADR-0052 D9.2)
```

**The only suppression left.** A pop whose thread has a squash or reset pending in the same cycle is
**suppressed** (counted as `ftq_pops_suppressed`) rather than applied: the squash already cleared the queue, so
the entry the fill named is already gone and applying the pop would drive `count` negative. ADR-0052 D15's
pairing law notes this is the one legal difference from "one pop per fill", and it reads **0 on all six
measured programs — unexercised, not disproved**. A pop that reaches the apply phase and finds no head is
counted `ftq_pops_dropped`, and that must be 0 too.

**Timing:** The request is buffered and applied in the queue's SM-operation phase; the entry is gone when the
StorageManager's commit lands. Nothing waits on the pop, and no reader sees an intermediate "head invalid while
the next entry is being fetched from SRAM" state, because that state was a property of the deleted register
(§4.2).

### 4.4 Squash

**Description:** Full invalidation of all fetch targets for a thread. Called by BAC as part of its squash, after BAC has issued its own BPU squash at the causing row (§2.2).

**Trigger:** `ftq_squash[tid] == 1` from BAC.

**Pre-condition:** None of the queue's own. A squash never names an entry, which is *why* the request cursor needs no squash position and Fetch carries none (ADR-0052 D13 ruling 2). BAC's ordering of its own BPU squash against this call is BAC's contract, not the queue's.

**Input data:** `tid` (from signal index).

**Output data:** `ftqStatus[tid] = Valid`, `count[tid] = 0`, and the cursor re-seated on the (now absent) head.

**Pseudo code:**
```
squash(tid):
    head[tid] = INVALID
    tail[tid] = INVALID
    count[tid] = 0
    ftqStatus[tid] = Valid
    peek_reset(tid)      // re-seat the request cursor on the current head (0-cycle,
                         // independent of the SM clear's commit latency)
    // Background: clear valid[] bits of the destroyed entries
```

**Timing:** 1 cycle (pointer reset). Background clearing frees `valid[]` bits. Highest priority control signal —
a pop buffered in the same cycle is **suppressed**, because this already destroyed the entry the fill named
(§4.3, `ftq_pops_suppressed`).

**Recovery latency (BAC-initiated squash):**

| Cycle | Event | FTQ State |
|-------|-------|-----------|
| N | BAC asserts `ftq_squash` | Valid (empty) |
| N+1 | BAC transitions to Running | Valid (empty) |
| N+2 | First new FTQ enqueued via `bac_to_ftq` | Valid (1 entry) |

### 4.4a Squash-flush record — function statement + getter contract (G6, 2026-10-30)

On every squash the FTQ records, before the clear destroys the queue, exactly which BPU rows the flush
discards, so the BPU can pair the flush with its history truncation and find rows the flush stranded.

- **Trigger:** a pending `ftq_squash[tid]` only, in `up_ftq_sm` Phase 2, before `sm_clear(tid)`. A
  `reset_state` for the same tid does **not** record a flush (the CL's record arm is inside the
  `_pending_squash` branch, not the reset branch).
- **Payload:** two per-thread values. (1) A bitmask of the **distinct** `bb_idx` values of the entries the
  squash discards: bit `1 << bb_idx` is set for each queued entry, walked from the SM's committed head for
  up to `count[tid]` entries. (2) A per-thread sequence number, incremented by 1 on every squash, so a
  consumer can tell a new record from one it already consumed.
- **Width:** the CL carries the bitmask as an unbounded Python int (`1 << bb_idx`, one bit per row value) and
  the sequence as a plain counter; no fixed HW width is stated here. A HW port for the mask must cover the
  full `bb_idx` range (8-bit rows, §6).
- **Consumer:** BPU v2, which pairs the flush set against its own squash-pair set to compute stranded
  (orphan) history rows. The record is overwritten on each squash, not accumulated.
- **Skip rule:** an entry whose `bb_idx` is `None` (no known row) is **not** a row and sets no bit.
- **Getter interface (landed, F-09/G6 2026-10-31).** `get_sq_flush(tid)` returns
  `(flush_bits, flush_seq)` from committed state. It is the **only** supported view: BPU v2's
  squash-orphan evaluator calls it and no longer reads `_state_sq_flush_bits` /
  `_state_sq_flush_seq` directly. The returned values are exactly the record the trigger above
  wrote; `reset_state` records nothing and leaves the previous pair unchanged.

### 4.5 Clear Head History — DELETED (ADR-0052 D13 ruling 5)

`clear_head_history`, the entry field `bpu_history_valid`, and the pop's "history not yet cleared" failure case
are gone. The bit was set by every insert, the clear was defined as same-cycle with the pop that was the bit's
only reader, and the refusal's response was read by nobody — so the refusal was unreachable by construction and
the whole cycle was not a protocol (§1.4).

**The law this section used to carry, kept as a warning rather than as code.** Delta §1.3 insisted that a clear
may clear ONLY the history bit and NEVER `bb_idx`, because an earlier version zeroed the row and the entries
then trained against BB row 0 silently — a wrong-attribution defect with no symptom. The field that bit protected
no longer exists, so the constraint is moot; it is recorded here so that nobody reintroduces a per-entry permit
while chasing a row-attribution bug. The row of an assembled instruction is the row of the fetch target that was
*requested* (the stage's stamp), and no clear event is involved in it.

### 4.8 Get Oldest BPU Anchor — DELETED (G10f, 2026-10-30)

`get_oldest_bpu_anchor(tid)` / `ftq_anchor_idx` are deleted from this spec as live definitions: the signal,
the callee, and the walk are gone, not kept as a no-consumer query. The v1 purpose — finding the oldest entry
with `bpu_history_valid == True` for a bulk BPU squash — died twice over: the bit does not exist (§4.5), and
the anchor role was withdrawn by the 2026-09-25 anchor law. The anchor law that replaces it is
stamp → covering (§4.8a) → fail: BAC's type-0 cascade reads the causing instruction's own row and, as a
second rung, `bb_idx_covering_pc`, and on absence it **fails** rather than falling back to the oldest queued
row (the oldest row is near the arena's tail on a wrong-path burst and frees nothing). The CL callee and test
callers are deleted by a separate step, not by this spec edit; until that step lands, the callee in the CL is
stale, not a contract.

### 4.8a `bb_idx_covering_pc` — the anchor read that IS wired

`bb_idx_covering_pc(tid, pc)` returns the `bb_idx` of the queued entry whose range contains `pc`
(`start_pc <= pc < end_pc`, `end_pc` **exclusive**), or `None` when no entry covers it, when the queue is empty,
and when the covering entry's own row is `None`. BAC calls it as rung 2 of the type-0 DECODE anchor (delta
§1.2, BAC §1.4). It walks the chain from the SM's committed head — the same source the squash-flush record
walks (§4.4a) — so the covering row and the flush set cannot disagree, and it never coerces an absent value to `-1` or `0`.

### 4.9 Query Operations

| Operation | Output | Logic |
|-----------|--------|-------|
| `isFull(tid)` | `ftq_full[tid]` | `count_eff[tid] >= FTQSize` |
| `isEmpty(tid)` | `ftq_empty[tid]` | `count[tid] == 0` |
| `isReady(tid)` | `ftq_ready[tid]` | `ftqStatus[tid] != Invalid` |
| `isHeadReady(tid)` | `ftq_head_ready[tid]` | `ftqStatus[tid] != Invalid && count[tid] > 0` — the v1 "Fetch's primary gating signal". **It gates nothing any more:** Fetch holds no head, so a head-ready read would tell it about an entry it cannot see (§1.2). The query is kept as the block's contract; the front end's wait today is the assemble stage's, not the queue's |
| `numFreeEntries(tid)` | — | `FTQSize - count_eff[tid]` |
| `size(tid)` | `ftq_entry_count` | `count[tid]` |

`count_eff[tid] = _state_ftq_count[tid] + pending inserts for tid` (both the plain
`insert` slot and the composed `bac_to_ftq` slot). **`isFull` and `numFreeEntries`
are the two pending-inclusive queries (C-01, 2026-10-31):** the cycle whose
buffered insert reaches `FTQSize` must latch `FTQFull`, or the next consume leg
hands the SM an entry it cannot take. A buffered **pop is deliberately not
subtracted**: the SM's apply pass commits `push_back` (its Step 1b) before
`pop_front` (Step 5), so a pop buffered for this pass cannot make room for an
insert in the same pass. The pop's capacity appears after it applies; a caller
that respects `rdy` waits that one cycle.

The remaining count/status queries (`isEmpty`, `isHeadReady`, `size`) read
committed state only: `_state_ftq_count[tid]` or `_state_ftq_status[tid]` as of
the last clock edge. Inserts, pops, squashes and resets buffered in `_pending_*`
and computed into `_next_*` by `up_ftq_sm` become visible to them only when
`up_ftq` commits them. (Contrast §4.8a: the covering query likewise walks the
SM's committed chain.)

> **`get_by_bb_idx_ifc` raises on call.** The v1 by-row lookup is deleted (delta §1.2): a BB's FTs share one
> `bb_idx`, so the dict collapsed them and no FTQ lookup may be keyed on a row. The callee exists only to make
> a resurrected caller loud.

### 4.10 Reset State

**Description:** Full reset of FTQ state for a thread. Called during initialization and thread removal. `reset_state` is a CalleeIfcCL on FTQ, called by BAC's `ftq_reset_state` CallerIfcCL. Clears all entries for tid and sets VALID status. Processed in @update_ff via `_pending_reset_state[tid]`.

**Trigger:** BAC's `clearStates()` / `resetStage()`.

**Pseudo code:**
```
reset_state(tid):
    head[tid] = INVALID
    tail[tid] = INVALID
    count[tid] = 0
    ftqStatus[tid] = Valid
    peek_reset(tid)     // the request cursor re-seats on the (absent) head, i.e. becomes
                        // NEVER-SEATED, which names the head whenever one exists
```

**Timing:** 1 cycle. After reset, FTQ is Valid and empty, ready to accept new entries.

---

## 5. Control FSM — States, Transitions, and Actions

The FTQ control FSM is per-thread (`ftqStatus[tid]`). It has 2 states with well-defined transition rules.

### 5.1 State Definitions

| State | Encoding | count | ftq_ready | head presented (`ftq_head_ready` / `readHead`) | Description |
|-------|:---:|:---:|:---:|:---:|-------------|
| **Valid** | `1` | ≥ 0 | 1 | `count > 0` | Normal operation. BAC can insert; the pop and the cursor read the chain's front |
| **Invalid** | `0` | ≥ 0 | 0 | no | Frozen. No insert accepted. **No live producer** (§3.4): entries may still exist in SRAM awaiting a squash |

There is no `ftq_head_valid` column in this table any more, and no state in which the queue "has entries but no
visible head for one cycle": that combination was a property of the deleted head register and its SRAM read
bubble (ADR-0052 D13 ruling 1, §3.3, §4.2). The "head presented" column is the `head_ready` view only: the
request cursor's `ftq_peek_peek` is a separate view with no status gate and remains OK in Invalid (§5.4, U3).

### 5.2 Complete Transition Table

| # | Current State | Event / Condition | Next State | Actions | Source |
|---|:---:|---|:---:|---|---|
| T1 | Valid | `ftq_squash[tid]` | Valid | head=INVALID, tail=INVALID, count=0; background clears valid[] bits; request cursor re-seated | BAC |
| T2 | Invalid | `ftq_squash[tid]` | Valid | as T1 | BAC |
| T3 | Valid | `pop_head` from an assemble-stage **fill** | Valid | Free the chain's head position (§4.3). No failure case exists: the pop is unconditional (ADR-0052 D13 ruling 5) | Fetch |
| T4 | Valid | `pop_head` **and** a same-cycle squash/reset for this tid | Valid | Pop **suppressed** (`ftq_pops_suppressed`) — T1 already destroyed the entry | Fetch + BAC |
| T5 | Invalid | `pop_head` | Invalid | Frees the chain front — the pop has **no status gate** (§4.3), so a pop in Invalid behaves as in Valid and does not change status. `ftq_pops_dropped` does **not** mean "pop in Invalid": it counts only a pop that reaches the apply phase and finds no head (any state), which must be 0 | Fetch |
| T6 | Valid | `reset_state()` | Valid | head=INVALID, tail=INVALID, count=0; cursor NEVER-SEATED | BAC init |
| T7 | Valid | insert() && count==0 | Valid | head=tail=new_idx; if the cursor is PARKED it is re-seated on the new node | BAC |
| T8 | Valid | insert() && count>0 | Valid | tail link updated; chain front unchanged | BAC |
| T9 | Valid | `invalidate_ifc[tid]` | Invalid | status=INVALID only. **No caller in the composed model** (§3.4). A pending invalidate is **not** cleared, and not applied, in a cycle where a squash/reset for the same tid is pending: it persists across the apply phase and applies in a later cycle once the squash/reset bit is clear — i.e. after a squash has restored Valid, a still-pending invalidate would set Invalid again (fixture-only, no live caller) | test fixture |

### 5.3 Transition Priority (Same-Cycle Arbitration)

When multiple control signals arrive in the same cycle:

```
Priority: reset_state > ftq_squash > popHead > insert
```

| Concurrent Signals | Winner | Result |
|---|---|---|
| ftq_squash + popHead | ftq_squash | → Valid (empty); the pop is **counted as suppressed**, not silently dropped |
| ftq_squash + insert | ftq_squash | → Valid (empty), insert ignored |
| popHead + insert | Both | popHead frees the chain front; insert adds at tail (independent) |
| popHead + peek_advance (same tid) | Pop's re-seat wins | The pop re-seats the cursor on the new head, and the SM **suppresses** the same-cycle peek-advance (it must not advance past the re-seated cursor — the popped node's successor link is gone). The cursor ends on the new head, not one entry past it |
| plain insert + `bac_to_ftq` insert | Both, plain first | `up_ftq_sm` applies plain `insert` before `bac_to_ftq` in one pass (§4.1a); each is independently gated on status/squash, and if the first fills the SM the second's `push_back` fails and its request is consumed and dropped (see §4.1a) |
| reset_state + any | reset_state | → Valid (empty), all other signals ignored |
| ftq_squash + peek_reset | peek_reset follows the squash | The cursor re-seats on the post-clear head; a squash issued on the spot loses a step-ordering race with the clear, which is why the re-seat is a **standing request** honoured when a head exists (ADR-0052 D9.2) |

### 5.4 State-Dependent Behavior Summary

| Operation | Valid | Invalid |
|-----------|:---:|:---:|
| insert() | OK | Blocked (BAC gates on ftq_ready) |
| readHead() | OK (returns the chain front, `None` if empty) | `head_valid = 0` |
| popHead() | Always frees the chain front (unconditional, ADR-0052 D13 ruling 5); suppressed when a same-cycle squash already cleared the queue | Always frees the chain front — **no status gate** (§4.3, G10l); suppressed only when a same-cycle squash/reset already cleared the queue |
| ~~clear_head_history()~~ | — **deleted** (§4.5) | — |
| ~~get_oldest_bpu_anchor()~~ | — **DELETED** (G10f, §4.8) | — |
| ftq_peek_peek() (cursor) | OK — NEVER-SEATED names the head, SEATED names its node, PARKED names nothing | OK — the peek port has no status gate: it reads the chain under the same seat rules as Valid, so entries awaiting a squash remain peekable |
| ftq_full output | count >= FTQSize | count >= FTQSize |
| ftq_ready output | 1 | 0 |
| ftq_head_ready output | count > 0 | 0 |

### 5.5 Recovery Sequences

**Valid → (empty) → Valid** (the only recovery the live model uses):
```
Valid ──[BAC: BPU squash at its own causing row]──▶ Valid ──[BAC: ftq_squash]──▶ Valid (empty)
```
Squash and clear are 1 cycle each for the queue; BAC resumes prediction the cycle after its own squash lands
(§4.4's recovery table). There is **no queue state to recover from**: ADR-0052 D13 ruling 5 deleted the pop
refusal that used to drive `Invalid`, and with it §2.3 Path 2.

**Invalid → Valid** (must go through BAC squash; unreachable in the composed model, §3.4):
```
Invalid ──[BAC: ftq_squash]──▶ Valid (empty)
Any ──[reset_state()]──▶ Valid (empty)
```
Latency: 1 cycle.

---

## 6. Design Parameters

| Parameter | Default | Description |
|-----------|---------|-------------|
| `FTQSize` | 8 | Total FTQ entries (shared across threads via StorageManager). Practical range: 4–16. Sizing formula: `FTQSize >= BPU_latency * maxFTPerCycle` |
| `MaxThreads` | 1 | Maximum hardware threads |
| `PCStateWidth` | 64 | Fixed-width PC encoding (RV64) |
| `BasicBlockIdxWidth` | 8 | Universal checkpoint index width (`log2(StorageManagerDepth+1)`) |
| `fetchTargetWidth` (`FT_SIZE`) | `next_pow2(MaxWidth × 4)` = 32 at `MaxWidth = 8` | Bytes in one fetch window, hence the largest fetch target (ADR-0052 D7 — **derived from the dispatch width, not stated**; the cache line stops being a front-end concept and the bound is `FT_SIZE <= CacheBlkSize`, i.e. `MaxWidth <= 16`). The queue stores one such target per entry and never names the width itself |
| `maxFTPerCycle` | 4 | Maximum fetch targets produced per cycle by BAC (the v2 BAC bound is 1 — see BAC v2 §0 and delta §1.5) |
| `maxTakenPredPerCycle` | 1 | Maximum taken predictions per cycle |

---

## 7. FTQ Entry Lifecycle

```
BAC creates FetchTarget(start_pc, end_pc, bb_idx, window_base, slots_valid, …)
    │
    │ BAC finalize() + insert()   (registered, §1.1)
    ▼
┌─────────────────────────────────────────────────────┐
│  Enqueued (in FTQ) — immutable from here (§3.1)     │
│                                                     │
│   the front end's requester sees it at the cursor   │
│        │                                            │
│        │ one I-cache request, one prefetch entry,   │
│        │ one stamp (ADR-0052 D8, D9.1)              │
│        ▼                                            │
│   its bytes land in the entry the txn_id names      │
│        │                                            │
│        ▼                                            │
│   THE FILL: bytes + stamp move into AB0 or AB1      │
│     └─▶ THE PAIR POP: this entry is freed, and the  │
│         ledger's FIFO head with it, in one act      │
│         (D13 ruling 3, D14 rule 3)                  │
│                                                     │
│   ── or ──                                          │
│                                                     │
│   ftq_squash(tid): every entry of the thread is     │
│   discarded at once (§4.4); nothing is released     │
│   individually and no entry ever becomes "stale     │
│   but kept" — the v1 branches (clear_head_history,  │
│   popHead failure) are deleted (§1.4, §4.5)         │
└─────────────────────────────────────────────────────┘
        │                              │
        ▼                              ▼
   Entry removed at its fill      All entries cleared (squash)
```

**The one release act.** An entry has exactly one removing event other than a squash: the fill of the stage
that takes its bytes. Consumption, release, abandonment and a terminal stop are all slot motion and free nothing
(ADR-0052 D14 rule 3). The pairing is a counted number, not an inference:
`fill_pop_residual = ab_fills − (ftq_pops + ftq_pops_suppressed + ftq_pops_dropped)` and the
inserts/pops/cleared/live residual must both read 0 (ADR-0052 D15's pairing law).

**Insert-drop counters.** `get_perf()` reports `ftq_inserts_refused` (an apply-pass
`sm_push_back` refusal; **want 0** on the composed path, where C-05 makes the
caller check `rdy`) and `ftq_inserts_dropped_control` (the G8 test-only
contract: `Invalid` or a same-cycle squash/reset consumed the request). A
non-zero control drop must be attributable to the plain test-only port; a
non-zero refusal is an FT lost by the capacity rule, not by policy.

---

## 8. Head Register Update Truth Table — DELETED (ADR-0052 D13 ruling 1)

The table below is retained in its old shape only to say what is gone; it has no subject.

**What was removed:** `ftq_head_reg[tid]`, `ftq_head_valid[tid]`, `_sram_read_pending`, and the priority chain
"squash > popHead failure > popHead success > insert" that wrote them — including the two forwarding rules that
only make sense for a copy (insert-into-empty forwards `bac_to_ftq` data; a successful pop with entries
remaining deasserts validity for one SRAM read cycle).

**What replaced it:** nothing. The chain *is* the head, and the pop and the request cursor all read
the same committed front (§3.2, §4.2). The "1-cycle SRAM read bubble" is not a state a reader can observe any
more.

**Why the register had to go rather than be repaired:** it was a **copy of a target the queue could destroy**.
The FTQ's push ran earlier in the cycle than Fetch's squash dispatch, so in a squash cycle the delivered head was
the one the squash destroyed; ADR-0052 D11 fixed that by making the clear consume the in-flight push, and
D12's registered ledger then livelocked `median` on the same class from the other side. ADR-0052 D13's ruling
states the law the other way round: "in my model there should be no cached FTQ head, only the AB (assembly
buffer)". With no copy, a destroyed target cannot be named, and the in-flight name ban and the two-cycle age rule
that existed to hide the disagreement are gone with it (Fetch §2.6).

| ~~squash~~ | ~~popHead success~~ | ~~popHead fail~~ | ~~insert~~ | ~~count_next~~ | ~~ftq_head_valid_next~~ | ~~ftq_head_reg_next~~ |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| — | — | — | — | `count` is the only head-adjacent state left | does not exist | does not exist |

Key rules that survive, restated without a register:
- A successful pop with entries remaining leaves the next entry **immediately** readable from the chain — there
  is no bubble (ADR-0052 D13 ruling 1).
- A successful pop that empties the queue leaves `count = 0`; a reader sees "no head", not "head register
  invalid".
- Insert into an empty queue just makes the new node the chain's front. There is nothing to forward data into.
- ~~A `popHead()` failure deasserted `ftq_head_valid` and left the entry.~~ **No failure case exists** (§1.4,
  §4.3): the pop is unconditional since ADR-0052 D13 ruling 5.

---

## 9. Critical Paths

1. **Request cursor's presentation → the I-cache request.** The cursor's entry is read, stamped and turned into
   an allocation plus a request in one cycle (ADR-0052 D15), so the path is the chain read → stamp build →
   allocate → raise, not a head-register read. The v1 claim that "`start_pc` from `ftq_head_reg` must be
   available early, and the registered head buffer avoids SRAM read latency" is void: the register is deleted
   (§3.3, §8) and nothing consumes a head read on the fetch path.
2. **The fill → the pair pop → `ftq_full`.** A release is raised at the fill and applied in the queue's SM-op
   phase, so BAC sees the freed slot no later than the cycle after the fill; because the fill is the queue's only
   pop, this is also the path by which memory latency reaches FTQ occupancy (§2.3).
3. **ftq_full → BAC FTQFull transition** — Full signal must be available before BAC begins next prediction
   (combinational from counter).

---

## 10. Clock Gating

| State | Clock Gate? | Rationale |
|-------|:---:|-----------|
| Valid + count == 0 | Yes | No active entries |
| Valid + count > 0 | No | A reader (the cursor, the pop) may reach the chain at any time |
| Invalid + count > 0 | No | Entries must remain readable until the squash frees them. **Unreachable in the composed model** — nothing drives `Invalid` (§3.4) — so this row is the contract, not a measured state |
| Invalid + count == 0 | Yes | No active entries |

Control: `gate_clock[tid] = (ftqStatus == Valid && count == 0) || (ftqStatus == Invalid && count == 0)`

The v1 rationale for keeping the array alive in `Invalid + count > 0` — "SRAM entries needed by
`squashBpuHistories()`", which read the oldest anchor through the queue — no longer holds: that read is
DELETED (G10f, §4.8) and BAC anchors a squash at the causing instruction's own row. The row is kept because the state
it describes is still the queue's contract, not because a BPU walk needs the bytes.
