# BAC-CL_v2 (Branch Address Calculation, combined-FT frontend) — Block Specification

> **Implements:** [ADR-0047](../superpowers/o3_core/adr/0047-ft-window-btb-combined-ft-prediction.md) (+ its V2 amendment). **Replaces:** [BAC\_Block\_Spec.md](BAC_Block_Spec.md); **no v1 back-compat required.**
> **Parent spec:** [Frontend\_Block\_Spec.md](Frontend_Block_Spec.md) · **Companion:** [BPredUnit\_CL\_v2\_Block\_Spec.md](BPredUnit_CL_v2_Block_Spec.md) · **Siblings:** [FTQ\_Block\_Spec.md](FTQ_Block_Spec.md), [Fetch\_Block\_Spec.md](Fetch_Block_Spec.md)
> This document is self-contained: all rules it depends on are stated here (or in the companion BPU v2 spec it names); "v1 §x" cites are provenance only.

**Model files:** `pymtl3/o3/bac_v2_cl.py` (new); types in `o3/interfaces/`
(`bpu_predict_ifc_v2.py`, `bpu_btb_ifc_v2.py`, `ftq_ctrl_ifc.py` extended).

## 0. Concepts (normative; shared with BPU v2 spec §0)

- **FT** (fetch target) = byte span `[start_pc, end_pc)`, ≤ 1 aligned window
  per FT. **Terminal** = first BTB-resident branch predicted taken (any type).
  **Member** = BTB-resident branch record inside the FT; **leading members** =
  direct conditionals predicted not-taken (they precede the terminal).
  **Ending FT** = FT with ≥1 member. **BB** = its leading branch-less FTs +
  exactly one ending FT.
- **BB row** (`bb_idx`) = the single predictor history row of one BB: one
  hist_buf entry + one cPred checkpoint, allocated by the BB's first
  `predict_ft` call via the BPU's `alloc_new_bb` (ANB) state; every FT of the
  BB — branch-less included — stamps the same `bb_idx`.
  The row also carries the BB's **member bitmap** `{ft_wbase, ft_bitmap[16]}`
  (BPU v2 §2.1), written by the BB's **ending FT** at its predict cycle.
- **H₀(BB)** = live GHR on the BB's first cycle = the image every branch of
  the BB looks up and trains with (BPU invariant I1).
- **H₀ reader rule.** The row is retained after its BB's predicts (it frees at
  the BB-end commit, BPU v2 §3.3), and by then the register has moved on. Every
  consumer of a *retained* row therefore takes **H₀ of the BB that row bounds**
  — `row.ckpt.ghr` — never the live register. This is what makes the corrective
  train (BPU v2 §3.4-1) reproduce the corrected branch's own lookup image.
- **FT exit and BB termination.** `is_exit = pc + inst_size >= end_pc`
  identifies the instruction at the FT's exclusive end. `end_pc` is `l2b + 2` for
  a member-bearing FT (§0.2(2)) and the window edge for a fall-through FT — and
  **the window edge is not necessarily an instruction boundary**, so the two tests
  can select an instruction that *crosses* it; §0.2(6) rules which FT owns such an
  instruction and §0.2(5) which FT reads the row that contains it.
  **`ftq_is_branch` means "this FT ends the BB"**, NOT "this FT contains a
  branch": an FT whose members are all predicted not-taken *is* its BB's ending
  FT and terminates the BB at the aligned window edge (§3.3). Whether the exit
  instruction is itself a control transfer is known to Fetch from its own
  pre-decode of that instruction, and does not depend on BTB residency.
  **No end-of-BB bit exists** (see §0.1 requirement 3).
- **k_cnt** — **not an interface field; a BPU-derived local.** The BPU computes
  it from the BB row's bitmap at the corrective (BPU v2 §3.4-2):
  `ft_off = (l2b − row.ft_wbase) >> 1` — the **key**, not the start, because
  §0.2(1) makes the bitmap's bit position the key slot, and a start-derived index
  is one slot low for every 32-bit branch and two slots low for a 32-bit branch
  that straddles its window. `l2b = pc + sz − 2` is formed from the resolve's own
  `pc`/`inst_size`, so nothing new is carried. Guarded: 0 when
  `align_down(l2b, FT_SIZE) ≠ row.ft_wbase`, which for a BTB-resident member of
  the row is unreachable and for a straddling branch **holds only by accident on
  the start form** — `pc` is in the previous window there, so the start-derived
  guard fires and returns 0, and the value happens to match because the straddler
  is its BB's only member (§0.2(8)). Deriving from the key makes the agreement
  structural instead of lucky, then
  `k_cnt = popcount(row.ft_bitmap[0 : ft_off])`. Width
  `ceil(log2(cfg_ft_max_branches + 1))` = **5 bits** at the default cap of 16.
  BAC neither computes nor carries it; the definition lives here only so the
  bitmap contract is complete. No `k_cnt` field exists on any BAC port.

### 0.1 Aligned requirements (user decision, 2026-09-22)

These four are one coordinated change; 1–3 are worthless without 4.

1. **A squash frees the BB row and its 1:1 cPred checkpoint together.**
   Rows are truncated by `hist_squash_to` (§3.4-5), checkpoints by the matching
   checkpoint truncation, and both are keyed to the **same anchor** so neither
   pool can outlive the other. RAS and iPred are corrected in the same squash.
2. **The commit path releases head rows up to the last committed `bb_idx`.**
   A commit names its row; the release walks the head while it disagrees with
   that retained target (`L`), bounded per cycle by `max_releases_per_cycle` and
   resumed on later cycles. (2026-09-25: the former "one head row per commit"
   rate fell behind allocation and pinned the arena.) The walk stops AT `L` —
   that row is still under commit.
3. **There is no end-of-BB discriminator.** The release of requirement 2 is
   keyed solely on the `bb_idx` disagreement: no bit on the ROB entry, on the
   commit-to-BAC interface, or on the BPU update request participates, and no
   mark has to be produced at fetch, at commit, or at a mispredict.
4. **Every ROB commit carries a valid `bb_idx` (a hard requirement).** This is
   what makes requirement 2 safe: the release assumes every row's commits carry
   that row's own `bb_idx` — **assertion A**, the strong form "a commit carries
   its row's own `bb_idx`", enforced as a should-never-fire property.

**Assertion A is a producer obligation plus a liveness check, not an identity
check (C-06, 2026-10-31).** With the release keyed on `commit_bb_idx != head`,
a violated A frees a row that is still live. The model enforces the producer's
requirement 4 (every commit event carries a non-`None` `bb_idx`) and the
consumer's liveness predicate (`is_reachable`), and treats a violation as a
should-never-fire count. It does **not** prove that the named row belongs to the
committing instruction: a live-but-wrong row passes. No identity token is added;
the strong form is the producer's obligation.

**Assertion A.** The normative predicate is
`not is_reachable(tid, ev.bb_idx)` — *the commit names a row no longer reachable
from the hist head*, i.e. no longer live. It is evaluated **per commit event**
(BPU v2 §3.3 states it in full), is **should-never-fire**, and must read 0 on a
correct run.

Because the `hist` list is in **age order**, `commit_bb_idx != head` proves the
commit named a **younger** row — the proof §3.3's release rule relies on. `bb_idx`
alone is only a **pool slot**, and a pool that reuses slots means **slot
magnitude is never an age test**: list reachability is.

The predicate tests the **weak** form ("the named row is still live").
Requirement 4 is the **strong** form — *a commit carries its row's own `bb_idx`*.
A weak-form pass therefore does not certify the strong form; it certifies that
the release cannot free a non-live row. Identity remains a producer obligation
and a named residual risk.

**Assertion B (the commit `bb_idx` is at the head) holds except on the release
cycle itself** — the cycle where the disagreement is observed and the head is
freed is exactly the exception.

## 0.2 The last-2-byte addressing convention (normative; user ruling 2026-09-22)

**This section is the base of how BAC works. Any change to the identifier, to the slot a record
occupies, to the FT membership law or to the Fetch/Decode carry that follows from them requires
the user's audit — it is not a local parameter of the BTB, the counter table or the fetch
geometry, and it may not be amended as a side effect of a package that touches one of them.**
The FT-boundary consequences of that ruling — an FT may begin on an instruction's tail, the
two-fetch carry, and the cost of a straddling branch — are ruled 2026-10-09 and stated as
**(5)–(8)** below. The audit that found the nine contradicting statements they replaced is
`../superpowers/plans/2026-10-09-plan-set-last2byte-keying.md` §2, the ruling's authority is
ADR-0051, and `test_spec_last2byte_keying.py` scans this file plus its two dependents so a
start-slot formulation cannot re-enter silently.

**The BTB is indexed, tagged, allocated and installed at the branch's LAST
2-byte address, not its start.** One rule, stated once, consumed everywhere:

```
l2b(pc, inst_size) = (pc + sz - 1) & ~1        # sz = 4 if inst_size else 2
                                               #     = pc + sz - 2  (both sizes)
```

**Consequences, all of them normative:**

1. **The record's `offset` IS the last-2-byte window slot**:
   `offset = (l2b(pc, inst_size) − window_base) >> 1`, and `l2b = window_base +
   2*offset`. The previously stated derivation `pc = window_base + 2*offset`
   (branch **start**) is **superseded** — it is off by one slot for a 32-bit
   branch and for a 16-bit branch on a 4-byte boundary.
   *Start recovery* (only needed where a consumer wants the start, which after
   this ruling is **nowhere in BAC** — see (6): Decode does recover it, from the
   instruction bytes and never from a BTB field): `pc = l2b − (sz − 2)`, i.e.
   `l2b` for 16-bit and `l2b − 2` for 32-bit.
2. **An FT's `end_pc` is the record's exclusive end, computed uniformly as
   `window_base + 2*offset + 2`,** for every branch class and both sizes. This
   is the property that makes the convention worth having: **the FT end needs
   no `inst_size` at all**, so the end cannot disagree with the key, and the
   16-bit `c.j` / 32-bit `j` split cannot be mis-specified at an end-pc site.
   Equivalence to the start-based form is exact: `2*offset_l2b + 2 = pc + sz`.
3. **All predictor keys and counter indices are computed at `l2b`** —
   `_last2byte_key(pc, inst_size)` (ADR-0018). Direction-counter training,
   gshare/cPred lookups, and BTB indexing/tagging therefore all agree on one
   address. A key computed at the branch start is a **different key**, and the
   fact that both fit 16 bits is what hides the error.
4. **The row bitmap stays absolute-indexed at 2B granularity and keys on the
   record's `offset`** (`ft_bitmap` / `ftq_slots_valid`, §1.1). With (1) the
   bit position is the **last-2-byte** slot. Leading members below an offset
   push 0 (invariant I-B) unchanged.
5. **An FT is a fetch range for raw bytes, and its members are exactly the
   records whose `l2b` falls in that range**: `l2b ∈ [start_pc, window_base +
   FT_SIZE)`. The range and the row's slot space are the same 16 slots, which is
   what makes **one** window read name the complete member set. There is no
   exception for a branch whose bytes leave the window, because the branch is not
   in the window that reads it — see (6).
6. **A window edge is not necessarily an instruction boundary, so an FT may
   begin on an instruction's tail bytes.** (2) makes every *terminal* end
   (`l2b + 2`) a boundary, but a fall-through FT ends at the window edge, and a
   32-bit instruction starting in the window's last slot runs past it. **BAC
   neither knows nor needs this** — it emits byte ranges, and the address the
   following pipeline assigns to an instruction is outside its scope. The
   obligation belongs to Fetch/Decode, and since ADR-0052 D9.4/D14 Fetch performs
   it **in the predecessor's cycle**: the head half is in `AB0` and the tail half in
   `AB1`, both are read in one assembly step, and nothing is held across the
   boundary — the half-instruction register this clause used to assign to Fetch is
   deleted with the FT carry. Fetch assigns the instruction's **start**
   as `fd_inst_pc` from those bytes (never from a BTB field — this is where an
   earlier reading of (1) was wrong: start recovery *is* needed, in Decode, not in
   BAC), and attaches the **key-owning FT's** `bb_idx` so the resolve names the
   row that predicted the branch. The two FTs share that index by §1.3 (a
   member-free FT carries the index the BPU returned), so the duty is precisely
   *not to re-derive it from the FT that fetched the head*. **The part of the duty this
   clause called "not yet met" is closed by removal, not by a new check** (ADR-0052 D16,
   2026-10-21). What it described was an *asymmetry*: the ordinary walk compared a taken
   prediction against the instruction it actually predecoded and raised the Fetch→BAC
   resteer when they disagreed — that leg was deleted end to end by #116 (§1.4) — while
   the crossing-instruction path did not, so a BTB false hit on a
   straddling terminal was assembled before any correction (the open defect D15 recorded,
   task #108). The asymmetry is gone because **both** halves of it are: Fetch no longer
   compares predictions with pre-decode at all, and the correction — a predicted-taken
   instruction that is not a control — is Decode's Case 1 alone, reached identically
   whether the instruction came from the ordinary walk or from the straddle. #108
   dissolved exactly as the ruling predicted: it was never a missing check but a PC
   decision a predecode stage should not have been making. **The consequence is still a
   lost cycle, not a wrong architecture state**: Decode squashes to `pc + size` with
   `is_branch_mispredict=False`, so the path is repaired one stage later at the cost of
   discarding the younger work. That cost is **unmeasured, not saved**: the Fetch leg it
   replaces counted 0 on all six programs, so no workload ever exercised the early repair
   this clause used to credit Fetch with. Reachable mainly through #55: a BTB
   taken record for a branch that self-modifying code removed is invalidated
   by BAC itself — see §3.4, serialize-after BTB invalidation. The earlier
   statement that "the flush port has no producer" is superseded: BAC is
   the producer, pulsing `btb_flush_req` at the serialize-after redirect.
   Do not re-open #55 on that ground.
7. **The cost is one FT, and it is stated rather than discovered.** A 32-bit
   *branch* in a window's last slot is fetched by two FTs and predicted by the
   second, whose whole byte range is its 2-byte tail: +1 FTQ entry, +1 predict
   access, +1 read of a row its successor reads again. **The fourth cost this
   clause used to state — "predecode cannot emit that branch until the next FT's
   bytes arrive" — is gone (ADR-0052 D9.4/D14): the branch is emitted in the
   predecessor's cycle from the look-ahead stage, and it no longer waits for a
   queue position or for the successor to be consumed. Two waits remain, and
   #124 measured both: the successor's **bytes** while its claim is not yet
   `DataValid` (the only class under I-cache lateness), and the single **fill**
   that stages the successor into `AB1` — the fill is the pop, so that class is
   exactly one cycle per straddle on the zero-latency TB. Measured on this
   tree: `straddle_emitted` 624 (`memcpy`), 322 (`rv64uc-p-rvc`), 55
   (`median`), of which `straddle_waited` 24 / 21 / 34 — the honest residue
   (#124 re-measured on the 2026-10-25 tree: 626/26, 323/21, 55/34; every
   default wait is that fill→use cycle). Static population of the class
   across the 395 `riscv-tests` dumps: 73 conditional branches whose `l2b` leaves
   their own window, 16 dumps containing at least one, 3 in `memcpy` — one of them
   inside its byte-copy inner loop.
8. **What the convention does *not* change: the row's member vectors.** Invariant
   I-A ("BB = its leading member-free FTs + exactly one ending FT", BPU §2.1) is a
   consequence of **termination**, not of placement — an FT holding any
   BTB-resident member ends its BB even when every member is predicted not-taken
   (§0) — so a BB never has members in two FTs, BPU §3.1 step 6 keeps writing
   `ft_bitmap` / `sat_bitmap` by full-vector overwrite, and a straddling branch is
   simply slot 0 of the FT that ends its BB, with `k_cnt = 0`.

**Superseded by (6)** (2026-10-09): the `FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` §5.2
ruling that "the instruction crossing the FT's aligned end boundary is *that* FT's
ending instruction". Its **`>=` form of `is_exit` is kept** — it is still what
releases the BB row for a terminal-less FT — but the *attribution* moves to the FT
holding the key, per (5)/(6). The two disagreed only for the straddling case, and
only the newer ruling can say which FT owns it.

**Why this matters for requirement 4 (the BB boundary).** BAC has no
instruction-byte access, so it cannot itself decide where a branch ends. Under
this convention it does not need to: **the record's `offset` already states the
branch's end slot**, so a BTB-resident branch yields its FT boundary by
arithmetic alone. This is the mechanism by which the BTB controls hist-row
allocation (ruling I3), and it is why an FT can end at the first control
transfer without any pre-decode in BAC.

**Assumed not tightened here** (see §6): the BTB's *capacity* accounting
(`_wants_slot`, the per-set shared pool) is a BTB-internal concern; this
convention fixes the *address* a record occupies, not how many pool slots it
consumes. Any change to slot consumption is a separate spec decision.

## 1. Interfaces and Signals

### 1.1 BAC_v2 → FTQ: `ftq_insert(FTQInsertReq)` (registered, 1-cycle; as v1 §1.1)

| Signal             | Width                 | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| ------------------ | --------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ftq_entry_valid`  | 1                     | FT inserted this cycle (≤1 per cycle)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `ftq_tid`          | ThreadIdWidth         | Thread                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `ftq_start_pc`     | AddrWidth             | FT start (= held `_bacPC`)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `ftq_end_pc`       | AddrWidth             | Exclusive FT end. **Computed from the record's LAST-2-BYTE slot (§0.2), never from `inst_size`:** `window_base + 2*offset + 2`, where `offset` is the record's absolute window slot. Window edge (edge FT) remains `window_base + FT_SIZE`. There is no over-cap truncation case (A-2: lowering the cap is unsupported), so no third end-pc form exists. **This is the single formula for all four branch classes and both instruction sizes** — `terminal_pc + inst_size` is the same address (`(pc+sz-1)&~1 = pc+sz-2`, so `2*offset_l2b + 2 = pc + sz`), but the last-2-byte form needs no `inst_size` at the end-pc site and cannot disagree with the keying convention                                                                                                                                                                                                                                                                                         |
| `ftq_window_base`  | AddrWidth             | `align_down(start_pc, FT_SIZE)` — carried so downstream needs no FT_SIZE                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ftq_pred_target`  | AddrWidth             | Terminal's predicted target; **0 = no terminal** (A-3 sentinel; equal to `term_kind == TAKEN` because the producer demotes a taken terminal with no target. It is **payload, not a Fetch decision input** — the stop-and-jump that read it as a predicate is retired by ADR-0052 D16 (§0.2(6), Fetch §3.1))                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ftq_is_branch`    | 1                     | **This FT ends the BB** (≥1 member; an all-NT member set still ends the BB at the window edge). Attach derives mark ① from it                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `ftq_term_kind` | 2                     | ADR-0052 D16: how this FT ends — `NO_TERMINAL` or `TAKEN` (the granule at `ftq_term_slot` is predicted taken). Replaces `ftq_branch_taken`, which stated the direction but left the position to be re-derived from `ftq_end_pc`. `TAKEN` requires a non-zero `ftq_pred_target`: §3.1 step 4b demotes a target-less taken terminal at the producer, and FTQ §1.1 counts an entry that arrives with the forbidden pair (`ftq_term_taken_no_target`, want 0) |
| `ftq_term_slot` | 4                     | ADR-0052 D16: `(ftq_end_pc - ftq_window_base) / 2 - 1`, the FT's last granule in absolute window slots. Both end laws land there: a taken exit ends at `key + 2`, an all-NT FT at the window edge                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ftq_bb_idx`       | BBRowIdxWidth         | The BB row idx from `predict_ft` (shared across the BB's FTs; never a per-FT value)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `ftq_slots_valid`  | 16 bits               | **Member bitmap at 2B granularity of the window**, indexed **absolutely**: bit *i* = a BTB-resident member's **LAST-2-BYTE address** is at byte offset `2i` from `window_base` (§0.2(1)) — so the member's *start* is `2i` for a 16-bit branch and `2i − 2` for a 32-bit one, and a bit can name a member whose first two bytes were fetched by the previous FT (§0.2(6)). **This is bit-for-bit the same encoding as the BPU row's `ft_bitmap` (BPU v2 §2.1) — one representation for the whole frontend, no conversion.** Member `i` of the prediction request sets bit `records[i].offset`, where `offset = (l2b − window_base) >> 1 ∈ 0..15`; **this is NOT the FT-relative index `i`** (`records[]` is FT-relative 0..count−1). BAC pre-filters bits whose **key** is below `start_pc` (A-1, §0.2(5)). Leading members are not-taken direct conds by construction → per-slot type/pred redundant; terminal facts are the FT-level fields above. Absolute indexing is **required**, not merely convenient: the row bitmap's prefix popcount (BPU v2 §3.4-2) must be absolute because two FTs can share one window (the §0.2(6) straddle) and each row must mark only its own members |
| ~~`ftq_slot_size`~~ | — | **DELETED by ADR-0051's OQ-2 ruling (2026-10-09).** The field existed because `inst_size` cannot be implied by a presence bit, and it died for the reason §0.2 gives: after §0.2(2) no range endpoint reads a size, after §0.2(1) no key does, and Fetch's attach takes the length from its own pre-decode of the instruction (delta §2.1). The audit that settled it is blunt — the payload was carried by four files and read by none.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |


Notes: `bpu_history_valid` implicit 1 at insert (as v1). Non-branch FTs carry
the same `ftq_bb_idx` (no inheritance machinery needed — BPU returned the
open row's idx), i.e. **duplicate `bb_idx` across a BB's FTs is expected** —
consequently `head.bb_idx` is NOT a reliable "oldest live row" and is not used
as a squash anchor (§1.3).

### 1.2 BAC_v2 → FTQ: control (callee-comb; names/semantics as v1 §1.2)

`ftq_squash(tid)` clears **every** queued FT of the thread (the interface carries no PC; the full clear is correct for a redirect); `ftq_reset_state(tid)`.
**`ftq_read_head` DELETED (task #109, 2026-10-26):** it was wired and never called; the port
also mixed the live chain (`sm_peek_front`) with a committed count, so it disagreed with itself
in the cycle a pop or insert applied. The head is read by the FTQ pop and the request cursor.
**Not present in v2:** `ftq_read_head`; `ftq_get_by_bb_idx`; and as of 2026-09-25 two further
caller ports — `ftq_oldest_bb_idx` → `FTQ.get_oldest_bpu_anchor()`, left with no
consumer by the §1.4 anchor law (the FTQ method itself stays; only its anchor
*role* is retired), and `ftq_invalidate`, whose only stated reason was the drain
path deleted with P5 below. v1's `invalidate_ftq` resteer flag never landed in v2, and
the resteer it would have served is deleted (§1.4): every squash flushes through
`ftq_squash`, so `FTQ.invalidate_ifc` has no BAC-side
consumer.

### 1.3 FTQ → BAC_v2: status (combinational; as v1 §1.3)

`ftq_full[tid]` → FTQFull; `ftq_ready[tid]` (status valid) gates generation.
**No anchor is read from this port.** It carries `ftq_full`/`ftq_ready` only.
**The ban is on head/oldest-derived anchors, not on every FTQ read.** v1's
`ftq_anchor_idx` is deleted: a branch-less FT duplicates its BB's `bb_idx`
(§1.1), so `head.bb_idx` identifies no unique row — and
`get_oldest_bpu_anchor()` is likewise **not** a permitted anchor (BPU v2 §1.4
anchor law, 2026-09-25: FT entries pop at fetch while rows free at commit,
so on a wrong-path burst it names a near-tail row whose strictly-younger
set is empty). The FTQ method itself stays, but it has **no BAC caller**
and must not be reintroduced as a fallback: the former rung-3 fallback to
it was removed from the decode cascade below.
**Sole FTQ-read exception: the covering query.** The decode type-0 anchor
may be read from the FTQ through exactly one port,
`ftq_bb_idx_covering` (§1.6) — not through this status port and not
through the head/oldest ports. It returns the `bb_idx` of the queued FT
entry whose `[start_pc, end_pc)` contains the correcting branch's PC:
that row *is* the squash's flush point (BPU v2 §1.4), never the live
in-flight row and never the queue's oldest row. Its hardware form is an
8-entry range compare (`FTQEntries = 8`, walked from the FTQ's committed
head, first match wins); the CL walks it serially.
The squash anchor is specified in BPU v2 §1.4: it is the **flush point** of the
squash — never the live in-flight row — and BAC resolves it from the squash's
own source: the commit latch, or for decode the stamped row, else the
covering row above, else it fails (§3.2 cascade).

### 1.4 Fetch → BAC_v2: `bac_resteer` — **DELETED** (ADR-0052 D16 #116, 2026-10-22)

The leg is gone at both ends. Deleted: Fetch's request fields and its caller
(Fetch §1.7/§3.4/§3.7); BAC's `bac_resteer_from_fetch` input, its resteer buffer, and
the tick's P0 consume leg that read it; the registered `bac_resteer_ack` pulse and
Fetch's receiving half of that acknowledgment; and
`o3/interfaces/fetch_bac_ifc.py`, which carried nothing else.

**Why the port died rather than sleeping.** BAC moves its own front when it predicts
taken, so the queue's next target already *is* the predicted path, and after ADR-0052
D16 the assembly neither computes a PC nor judges one — it cannot notice the
disagreement that used to raise a resteer. Every front-end correction now originates in
Decode (Case 1 control miss, Case 2 target mismatch, the §2 stream-continuity check) or
in Commit, each with a causing instruction to anchor on. An input whose only producer
has been deleted is not a dormant protocol: it is a surface a later reader mistakes for
one, and its test suite keeps it green while pinning an interface instead of a
behaviour. That is the same defect class as an unwired flush port, and the same remedy —
delete the pair.

**Where the laws this section carried live now.**

- *Buffer unconditionally, merge oldest-wins, retry never drop* (§1.4 R9, §3.1, §3.2):
  unchanged, and now exercised by the two surviving sources — Commit's `bc_bb_idx` latch
  and Decode's `dec_bpu_bb_idx`.
- *The anchor law*: a type-0 squash must name the row of its own causing instruction,
  and BAC **fails the run** on an absent, negative or unreachable value rather than
  substituting one (§1.3, BPU v2 §1.4). The covering rung is not a
  substitution under this law: the covering row *is* the causing
  instruction's FT row, so the fail law applies **after both decode rungs**
  (stamped row unreachable/absent *and* covering row absent/unreachable
  → fail, no oldest fallback). Commit type-0 has no covering rung at
  all: a bad `bc_bb_idx` latch fails outright. The request that carried
  the field is gone; the law is not, and it is pinned by
  `TestType0AnchorSourcing` and `TestSquashAnchorFreesTheFlushedRows`
  on the commit and decode arms.
- *The 2-cycle resteer latency* (N request → N+1 consume + ack → N+2 Running) is no
  longer a protocol and needs no acknowledgment to define. Decode's correction is a
  squash on the backward-control bus with its own latency, stated in delta §3.

**One day on the record.** Written 2026-10-21, this section said "the port below exists,
is wired, and is specified in full — this is not a deletion notice", and left the removal
open. The half-deletion was the problem: it is what made BAC's input undriven. Recording
the sequence because the honest reading of a deletion is that the second half was not
optional.

**Backpressure rule (R9, applies to all squash sources).**
`squash_req.rdy() == False` means **RETRY, never drop**. v2's corrective writes
the register from its own `H₀`, so a discarded corrective cannot be
reconstructed later (unlike v1, whose restore reads the live anchor row).
A squash request under back-pressure must be **retried, never dropped** (§1.4 R9).

**One winner per cycle, retried to completion.** BAC keeps a single pending
squash slot per tid (v1's `_pending_bac_resteer` buffer, DELETED with the Fetch→BAC leg in #116,
  generalized to all
sources; after #116 the sources are Commit and Decode only — §1.4)
plus a per-tick issue budget. The slot holds the **oldest** outstanding squash;
it is retried until `rdy()` returns, and it is the cycle's winner while
occupied. A squash arriving in the same cycle or while the slot is occupied
**merges into the older one** rather than queueing as a second issue (§3.2's
"Squash merge"). The redirect, FTQ flush and status transition are applied
immediately on the winner — only the `squash_req` *issue* waits for `rdy()`.

### 1.5 Backward control bus → BAC_v2 (via `tick_req` bundle, registered inputs)

**Commit → BAC (as v1 §1.5, one row removed):**

| Signal                                                                                        | Width         | Description                                                                                                                              |
| --------------------------------------------------------------------------------------------- | ------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| `bc_commit_squash[tid]`                                                                       | 1             | Commit-initiated squash (mispredict or trap)                                                                                             |
| `bc_commit_pc[tid]`                                                                           | AddrWidth     | Corrected PC                                                                                                                             |
| `bc_mispredict_inst[tid]`                                                                     | 1             | Non-null → corrective (type=1); null → trap/simple (type=0)                                                                              |
| `bc_bb_idx[tid]`                                                                              | BBRowIdxWidth | Row of the squashing / correcting instruction, latched at squash-set — **anchors both squash types** (§3.2 P1). Distinct from the commit head's row below.                                                                             |
| `bc_commit_bb_idx[tid]`                                                                       | BBRowIdxWidth | Retiring instruction's **BB row** idx — walks/updates (§3.6) **only**. **Not a squash anchor.** It is the commit head's row, which can sit at the list tail while the causing instruction's row is older; anchoring a corrective at it freed almost nothing and stranded every flushed row (measured defect F-73, 2026-09-23 ruling). Never use it for `squash_req.bb_idx`. |
| `bc_branch_taken / bc_target / bc_pc / bc_br_type / bc_inst_size / bc_is_uncond` | —             | Corrective payload forwarded to `squash_req`. `bc_inst_size` is a **raw byte count** on the bundle and the **0/1 enum** on `squash_req`; the conversion is at the one boundary. **There is no `bc_is_call` field**: call-ness is recovered from `branch_type` (if the producer populates `CallDirect`/`CallIndirect`). A future consumer must not treat the commit leg's hardcoded `False` as a real call bit. **`bc_k_cnt` is deleted** — the BPU derives `k_cnt` from the BB row's bitmap (§0) |
| `bc_serialize_after_squash[tid]`                                                             | 1             | **Level**, copied from `BackwardCtrlBus`. High while Commit sits in `SquashAfterPending`, i.e. on the cycle it fires the redirect. Does not itself redirect anything; it gates BAC's BTB flush pulse in §3.4. It rides the same beat as `bc_commit_squash` — it is not a separate event and must not be queued. |
| `train_presentation` | `IssueWidth_Branch` slots | **Training presentation (ADR-0057, landed 2026-11-26).** ONE machine-wide array of `IssueWidth_Branch` shared slots per cycle — the width is machine-wide, not per-thread, because the branch FUs are shared. Each slot is `{valid, tid, resolve}`: an occupied slot carries its **owner tid** and one `BranchResolve`. Commit's round-robin arbiter fills the slots from the per-thread backlogs; BAC takes the slots whose `tid` names the thread, in slot order (§3.2 training intake). This array, not a per-thread resolve field, is how ordinary trainings reach BAC. |
| `bc_train_companion[tid]` | `BranchResolve` or none | **Companion carriage (ADR-0057 ride-along, 2026-11-26).** The winning branch's resolve, riding the squash beat itself. Valid **exactly** on beats whose commit squash for that thread is set — the corrective arm and the fence-bulk arm (a companion absorbed by `SquashAfterPending` rides the fence's emitted beat) alike. BAC's squash leg (P1) is its **single receipt site** (§3.2 ride-along); it never enters `train_presentation` or the train buffer. |

**Decode → BAC:** `dec_bpu_squash{tid, next_pc, branch_mispredict, bb_idx, …}`
— Decode's own type-mismatch correction, on v1's priority-3a leg. (`k_cnt`
deleted, as above.)
**Not present in v2:** `dec_bpu_btb_miss` and the whole PlaceholderOnly path
(priority 3b), `_pending_placeholder_squash`, `get_last_valid_bb_idx`
(no producer in v2).

**Drain:** **deleted (2026-09-25)** with P5 — see §3.2. No producer sets
`stalls_drain` in any composed run, and the leg carried no anchor of its own, so
BAC no longer reads `bc_drain_stall`. The signal stays on the bundle (its
producer `IEWControl.stalls_drain` is live) until a consumer is specified; the
squash/flush paths, not a drain leg, are what truncate the FTQ.

**Anchor contract (every source, both types).** `squash_req.bb_idx` names the
**flush-point row of the causing instruction** (BPU v2 §1.4) — never
`BPU.cur_bb_idx` (the list tail), never an FTQ head/oldest-derived row
(§1.3), and for commit origin never `bc_commit_bb_idx` (the commit walk
signal, §3.6). The decode covering query is the sole FTQ-read exception
to that ban (§1.3/§1.6): it returns the *containing* FT's row, not a
head/oldest row.
Commit origin anchors at `bc_bb_idx`: type-1 directly, type-0 via the
`_type0_anchor` rule in §3.2 (latch only — no covering rung, fail if
absent/unreachable). Decode origin anchors at `dec_bpu_bb_idx`: type-1
directly, type-0 via the §3.2 cascade (stamped row if reachable, else
the covering row if reachable, else fail). (The companion BPU v2 spec
§1.4 states the same rule: type-1 via `bc_bb_idx`, type-0 via the
latch/covering cascade above.)
**BAC is the validator**: an absent (`None`), negative or unreachable value FAILS the run
naming the origin stage, because a newest-row anchor frees the empty set and
strands every row whose instructions the flush discarded. There is deliberately
**no `valid=0` escape** and no repair-only mode: a stage that owes a truncation
has a row to name — `bb_idx` identifies an FT's row, not a branch's, so even a
non-control exit supplies one — and a stage that cannot name one owes no
truncation and must not issue. The withdrawn fallbacks (`cur_bb_idx`,
FTQ-oldest, and the anchor-less arm of the resteer leg deleted by #116 — §1.4)
are the measured cause of the `rv64ua-p-lrsc` strand.

### 1.6 BAC_v2 ↔ BPredUnit_v2 (callee-comb; one pair per FT)

| Port                                                                                                                        | Type                      | Timing           | Notes                                                                                                                                                                                                                |
| --------------------------------------------------------------------------------------------------------------------------- | ------------------------- | ---------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `btb_window_req(BTBWindowReq{start_pc, tid}) → BTBWindowResp{window_base, records[16], count}`                              | BAC→BTB_v2 via BPU wiring | same-tick callee | Exactly ONE window read per FT; raw window records; consumer filters. `rdy()` = MRU slot free (structurally always)                                                                                                  |
| `predict_ft(BPUPredictFTReq) → BPUPredictFTResp`                                                                            | BAC→BPU                   | same-tick callee | Called once per FT **including count=0**; fields in BPU v2 §1.1. Performs ANB entry-allocation; `hist_full` ⇒ side-effect-free reject                                                                                |
| `update_req{valid, tid, bb_idx[, train_*]}`                                                                                 | BAC→BPU                   | same-tick callee | Commit event (§3.6); rdy = train slot free (commit mode) else always                                                                                                                                                 |
| `squash_req{type 0/1, tid, bb_idx, pc, target, taken, br_type, inst_size, is_call, is_uncond} → squash_resp{valid, bb_idx}` | BAC→BPU                   | same-tick callee | One port (v1's separate `bpu_squash_to` bulk port folded into type=0); ≤1 outstanding/tid, `rdy` False ⇒ **retry, never drop** (R9). `bb_idx` = **the flush point of the squash's own source** (BPU v2 §1.4) — never |
| `BPU.cur_bb_idx` and never the FTQ's oldest queued row; BAC validates it                                                    |                           |                  |                                                                                                                                                                                                                      |
| (`_anchor_or_fail`) and fails the run if it is absent/negative/unreachable                                                  |                           |                  |                                                                                                                                                                                                                      |
| (2026-09-25 anchor law; the former "cur_bb_idx for both types" was the defect                                               |                           |                  |                                                                                                                                                                                                                      |
| that stranded one row per replay). No `k_cnt` field                                                                         |                           |                  |                                                                                                                                                                                                                      |
| `resolve_req(BranchResolve) → ()`                                                                                       | BAC→BPU                   | resolve leg, before the §3.2 chain legs | One per resolved branch per cycle (ADR-0048). Payload carries the mandatory anchor `bc_resolve_bb_idx` plus the actual direction/target/type (BPU v2 §1.4, `backward_ctrl_ifc.BranchResolve`). `rdy` is checked: a full resolve slot **fails the run**, it is never silently dropped — a dropped resolve is lost training no correctness test can see. **ADR-0057 (landed 2026-11-26):** delivery into this port is now metered by BAC's train buffer (§3.2), and the readiness BAC's drain consults is the per-thread `resolve_rdy_tid` below, not an all-threads reduction. |
| `train_filter_query(BranchResolve) → {counter_write_owed, install_owed, tage_work_owed}` | BAC→BPU | same-tick callee | **Train filter query (ADR-0057, landed 2026-11-26).** The BPU evaluates the ADR-0050 D6 predicate against the **live row** the resolve names and reports what the event still owes. A pure read; BAC calls it at training presentation and at companion receipt (§3.2). The BPU's drain-time re-application of the predicate inside `resolve()` remains authoritative (BPU v2 §3.8). |
| `released_rows_tid(tid) → set of bb_idx` | BAC→BPU | same-tick callee, **pulled** | **Released-rows pull (2026-11-26).** Returns the per-thread set of history rows the BPU has freed since BAC's last pull and clears the record — **consume-on-read**. The record is **held state** in the BPU, not a one-cycle pulse: an unconsumed record survives arbitrary cycles. BAC pulls it at the head of training intake, before the drain (§3.2). |
| `resolve_rdy_tid(tid) → 1` | BAC→BPU | same-tick callee, **pulled** | **Per-thread resolve readiness (ADR-0057).** True when that thread's depth-1 arrival skid in the BPU is free. One thread's occupied skid no longer blocks another thread's drain; the pre-ADR-0057 all-threads reduction is superseded. |
| `ftq_bb_idx_covering(tid, pc) → bb_idx \| None`                                                                           | BAC→FTQ                   | same-tick callee | The §1.3 covering rung as a port, not an internal read: the `bb_idx` of the queued FT entry covering `pc` (`start_pc <= pc < end_pc`), or `None` when no entry covers it, the queue is empty, or the covering entry's own `bb_idx` is absent. Walks at most `cfg_ftq_entries` entries from the FTQ's committed head, so the covering row and the flush set cannot disagree. Used by the decode type-0 anchor (§3.2) as rung 2. When it returns `None`, the anchor **fails** in `_anchor_or_fail` — there is no oldest fallback: the former rung 3 to `get_oldest_bpu_anchor` was removed, and that method has no BAC caller. Hardware form: 8-entry range compare (see §1.3). **C-09 (2026-10-31):** the two associative queries are frozen as follows — this covering query is a small 8-entry range compare (fine as hardware), while `hist_is_reachable` is **assertion-only** in RTL, with the ordered-ring head/tail form if the arena is an age-ordered ring; the CL list walk must not be copied into RTL as a functional unit. |
| `bpu_void_inflight(tid) → ()`                                                                                             | BAC→BPU                   | transport void step, multi-cycle only | Called when BAC discards an in-flight window record (the §4.6 void/retry path): the BPU drops that window's in-flight slot. Crosses a connected port pair (BAC caller rung → BPU `void_inflight` callee); it is not a direct child call. |
| `bpu_notify_ftq_full(tid, ftq_is_full) → ()`                                                                              | BAC→BPU                   | top of tick, multi-cycle only | Level notification, driven every tick while `L2Enable` is set (gated on the transport: with L2 dark this call does not happen). Carries the current FTQ-full value for the thread; the BPU uses it to gate finalize-side progress. |
| `bpu_retry_pending(tid) → {in_flight_id, window_base} \| None`                                                            | BPU→BAC, **pulled**       | top of tick, before generation, multi-cycle only | BAC reads it — it is not pushed. The composition edge `U(bac.up_tick) < U(bpu.up_process)` is what makes the pull timely: a level the BPU raises during its own pass is readable by BAC ahead of generation in the next cycle, where §4.6's rewind belongs; a push would land after BAC's tick and could not rewind the front before that cycle's window was issued. One-cycle lifecycle: a committed-PC reset in the same tick **supersedes** it (the squash's restore reaches strictly further), counted under the census law `retry_total == retry_consumed + retry_superseded` (BPU v2 §1.8). |
| `btb_flush_req(BTBFlushReq{valid}) → ()`                                                                                  | BAC→BPU→BTB               | redirect cycle (§3.4) | Serialize-after BTB flush pulse, one per serialize-after redirect. `rdy` is the AND over the L1 banks and L2 (when enabled); False only when a flush is already buffered this cycle, which is safe because that pulse already flushes the same global array. See §3.4 for timing. |

### 1.7 Other BAC_v2 ports (completeness vs v1 implementation)

`tick_req_ifc` (input bundle: all §1.2–§1.5 signals per tick);
`updatepc` **does not exist in v2** — it is a v1 port name carried in this
section by mistake and must not be used. Thread start and committed-PC
reload in v2 are via `clear_states(tid, committed_pc)` (§3.5), a plain
accessor that in the composed core is called only by block tests, never
by a composed stage; and the bus field `bc_committed_pc` (§1.5) is
carried on the tick bundle but **read by no code** — it is not a reload
path and must not be described as one. `deactivate_thread_ifc`;
`get_last_valid_bb_idx` **deleted**; `update_predecode` **deleted**
`bpu_drain_complete(tid)` retained (quiescence).

## 2. Internal Data Structures

### 2.1 Per-thread state

| Structure                   | Width          | Description                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| --------------------------- | -------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `bacPC[tid]`                | AddrWidth      | Next FT start pc; updated by §3.3, redirected by a commit or decode squash (§3.2)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `bacStatus[tid]`            | 2b enum        | `Idle / Running / Squashing / FTQFull` — same 4 states as v1 §6 (reject-stall is NOT a state; see §3.3)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `stalls_drain[tid]`         | 1              | Drain request latch                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| ~~`_next_resteer_ack[tid]`~~ | — | **DELETED** (ADR-0052 D16 #116, 2026-10-22; §1.4) — was the registered ack pulse of the removed Fetch→BAC resteer leg; no pulse, no getter, no consumer                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `pending_squash[tid]`       | struct or None | **REGISTER state** (`_state_`/`_next_`, committed by `@update_ff`), holding the oldest **un-issued** squash `{anchor, squash_type, payload, rc_pc, source}` where `source ∈ {commit, decode}` (C-02). While occupied it is the cycle's single same-origin squash winner; a commit event may replace an un-issued decode event (§3.2), and a decode may never replace a commit. It **must be a register**: it has to survive an arbitrary number of back-pressured ticks, and `pending_*` buffers are a same-cycle hand-off (they do not cross cycles) while a per-tick local has no defined lifetime — either would silently **drop** the squash, which §1.4/R9 forbids. Cleared when it issues, and by `set_pc`/`clearStates`/deactivate (§3.5). `up_tick` seeds `_next_` from `_state_` each tick unless the reset clear flag is set (§2.2). |
| `issued_tick[tid]`          | 1              | **Per-tick issue budget** (§1.4), a plain per-tick local (v1 keeps the analogous `num_taken` a local: set when this tid's one `squash_req` issues, cleared at the top of every tick. Must be an explicit budget — deriving "already issued?" from the register's occupancy fails, because the retry clears it before the priority chain runs and a later chain source would then issue a second squash.                                                                                                                                                                                                                                               |
| ~~`_pending_bac_resteer[tid]`~~ | — | **DELETED** (ADR-0052 D16 #116, 2026-10-22; §1.4) — the interface, this buffer and the tick's consume leg are gone end to end. The buffering law it carried (buffer in any state, merge oldest-wins into `pending_squash`, R9 retry-never-drop) is unchanged and now has exactly two sources: Commit's `bc_bb_idx` and Decode's `dec_bpu_bb_idx`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `_num_taken` (per tick)     | 1b local wire  | `max_taken_pred_per_cycle = 1` budget. **Not a register**: it is re-seeded to 0 at the top of every tick and is structurally 0..1 (one FT/cycle implies at most one taken terminal). The stale spec row that listed it as state is deleted in favour of the code comment. |
| `lookaheadPC[tid]`          | AddrWidth      | **Multi-cycle only (§4.6).** The speculative FT PC: advanced by provisional responses, restored to `bacPC` on retry. In the one-cycle configuration it is asserted equal to `bacPC` at the generation gate; with the transport armed, divergence from `bacPC` is legal **only** while `windows_in_flight > 0` — a split with nothing in flight is a run failure (lost consume / PC skew). Committed `bacPC` advances only on finalized records — no provisional value ever enters it. |
| `windows_in_flight[tid]`    | count          | **Multi-cycle only (§4.6).** Windows accepted and not yet inserted: incremented when a provisional response is accepted, decremented when a finalized record is consumed, zeroed (not decremented) on retry/void — a residue would strand the parity assert above. Bounded by the in-flight bound; exceeding it is a run failure, not a stall. |
| `consumed_record[tid]`      | record or None | **Multi-cycle only (§4.6).** The finalized record BAC has already consumed: used to recognise a record the BPU's skid still holds as already-consumed, so the consume leg does not re-insert it. Overwritten when a new finalized record is taken. |
| `ready_hold_cycles` (global) | count         | **Multi-cycle only (§4.6).** Cycles spent held because `ready` was deasserted (finalize stall); diagnostic, not control — it never gates anything. |
| `retry_consumes / retry_superseded` (global) | counts | **Multi-cycle only (§4.6).** The §1.6 retry census: every retry pulse BAC was given is either consumed (rewound the lookahead front) or superseded (a same-tick committed-PC reset already restored a strictly further front). `retry_total == retry_consumed + retry_superseded` must hold; a pulse that reached nobody is a number, not a silent gap. |
| `_void_tick[tid]` (per tick) | 1             | **Multi-cycle only (§4.6).** Per-tick local marking that this tick already voided the in-flight front (committed-PC reset / squash). Read by the retry leg in the same tick to classify a retry pulse as superseded rather than consumed. Cleared at the top of every tick. |

No BTB scan state, no placeholder/pending-squash buffers, no predictor state
lives in BAC_v2. **No row state either:** BAC carries a BB row idx on its FTQ
insert (§1.1) but never *maintains* one — the squash anchor is queried from the
BPU (§1.3), so there is no `_last_valid_bb_idx`-equivalent register. The
transport books above are the exception that proves that rule: they are
lookahead/in-flight bookkeeping for §4.6, not row state, and they are all
dark (zero/`None`) in the one-cycle configuration.


### 2.2 BPU structures visible to BAC (reference; defined in BPU v2 §2)

`bb_idx` → **BB row** {ckpt pointers}; cPred/RAS/iPred checkpoint SRAMs;
window BTB. BAC touches none directly — it only carries row idx (§1.1) and
branch-fact slots.

## 3. Functionalities

### 3.1 Per-cycle tick

```
tick():
  for each active tid:
    checkSignalsAndUpdate(tid)          (§3.2)
    if bacStatus == Running: generateFetchTarget(tid)   (§3.3, ≤1 FT)
  updateBACStatus()   // global Active/Inactive
```

**Numbering convention (normative, read this before §3.2).** There are
two different numbering schemes in this spec and they must not be
confused. (1) **Priority-leg labels** `P1, P2, P3a, P6–P10`, plus
`P8` and the retry leg `P0a`: these are the legs of the §3.2 priority
chain, inherited from v1 §3.2 with retired numbers (P3b, P4, P5) never
re-assigned. They are labels, not a sequence — the execution order is
**resolve → P8 → P0a → P2 → P1 → P3a → P6/P7/P9/P10** (§3.2), and
generation (§3.3) runs after the chain. (2) **Pipeline phases** in
§4.1, now labelled `Phase A / B / C` (formerly P0/P1/P2): the
combinational check, the combinational generation, and the
`@update_ff` latch within one cycle. A §4.1 phase is not a §3.2 leg,
and §4.6's provisional/finalize steps are described in words, not by
P-numbers, for the same reason. Any other P-number in this spec
refers to a §3.2 leg unless it explicitly says otherwise.

v1's Phase-0 placeholder retry deleted; the fetch-resteer consume that held the P0 slot
here was deleted by ADR-0052 D16 #116 (§1.4), and no number is re-assigned.
(The retry leg that survives is §3.2's `P0a`, the R9 squash retry — a
different leg from the deleted v1 Phase-0 placeholder retry.)

### 3.2 Signal checking (`checkSignalsAndUpdate`)

> **ADR-0048 — the resolve is checked FIRST, above every leg that can truncate
> a row.** Per tid, `commit_info[tid].resolve` (BPredUnit v2 §1.7) is validated
> through the same `_anchor_or_fail` a corrective uses and handed to
> `resolve_req` **before** the squash legs run, because a branch's own
> train must see its anchor row and its `H₀` image alive. Two things follow,
> and both are load-bearing:
>
> 1. **Training is never deferred or dropped by status.** A squash may be
>    retried (R9) and an install may be abandoned (§3.5 condition 6), but a
>    *dropped resolve is lost training that no correctness test can detect*.
>    So `resolve_req.rdy() == False` is a hard error naming the condition as a
>    plan gap, not a stall to absorb.
> 2. **It runs even while the thread is `Squashing`.** The resolve is not a
>    redirect; suppressing it during a squash would silently re-create the
>    mispredict-only training regime ADR-0048 removes.
>
> **Supersession note (2026-11-26):** ADR-0057 supersedes the direct-delivery
> form stated in this quote. BAC no longer hands each resolve directly to
> `resolve_req` at the head of the chain: Commit presents on the machine-wide
> array, and BAC anchor-validates, filter-checks, buffers and drains the
> presentations — the passage following this quote states the landed form.
> The resolve leg's position, above every leg that can truncate a row, and
> the §6 raise at intake are unchanged.

**Training intake, buffer and census (ADR-0057, landed 2026-11-26 — this
passage restates the training path in its landed form and supersedes the
direct-delivery reading of the blockquote above).** The resolve leg is now
an **intake**, ordered above every leg that can truncate a row, as before.
Its order within the tick is fixed: **released-rows pull → companion
delivery → buffer drain → presentation intake**.

- **Presentation and filter.** Commit presents trainings on the machine-wide
  `train_presentation` array (§1.5). BAC anchor-validates each presented
  resolve for its thread (the §6 raise stands at intake) and checks it **in
  parallel** through the train filter query (§1.6), which evaluates the
  ADR-0050 D6 predicate against the live row. An event owing **nothing** —
  no counter write, no install, no TAGE work — is dropped at BAC, counted in
  the **filtered** class: BAC is the second legitimate drop site, for this
  counted class only. An **install-owing** event is delivered even when its
  counter write is filtered. Under a TAGE configuration the filter drops
  nothing (pass-through: TAGE work is always owed). The BPU's drain-time
  re-application of the predicate inside `resolve()` is **authoritative**;
  the BAC-side query is a metering decision, not the training decision.
- **Buffer and drain.** A passing event enters a **per-thread** buffer of
  depth `IssueWidth_Branch × CPredTrainBufDepth` (= 4), draining **1 per
  thread per cycle** into the BPU's depth-1 per-thread skid, gated on the
  per-thread `resolve_rdy_tid`. A head whose anchor row is no longer
  reachable is a **stale** drop (counted, never a raise): a release can
  legitimately overtake a buffered entry, so the intake raise is not
  re-applied at drain.
- **Drop-oldest is fenced.** When the buffer is full, the victim is the
  oldest by `bc_resolve_alloc_pos` — the absolute allocation-position
  snapshot Commit stamps on the resolve at assembly (arrival order is not
  age order) — among residents whose **sole owed work is a counter write**.
  Mispredict, install-owing and TAGE-owing entries are **pinned**: never
  evicted. An arrival that can displace nothing (buffer full, all residents
  pinned) is itself dropped in the **drop_arrival** class, whatever its own
  class. A dropped mispredict train is a real, counted loss — a mispredict's
  training is **not** redundant with its corrective (ADR-0048 made
  `resolve()` the sole training site; the corrective writes no counter and
  installs nothing).
- **Squash selective clear (Decision 15).** At squash **issue** — the squash
  issues in its arrival cycle, in priority, and never waits on the buffer —
  BAC clears exactly the buffer entries **younger than the squash
  boundary**, counted **stale**; older and at-boundary entries remain and
  drain afterward.
- **Release invalidation (2026-11-26).** At the head of intake, **before**
  the drain, BAC pulls the BPU's released-rows record (§1.6) and removes
  every buffered entry — and any held companion (below) — anchored to a
  freed row, counted **once** into the stale class. The pull must precede
  the drain because a freed row can be reallocated, and the drain-time
  reachability check cannot distinguish a freed row from the same slot
  reallocated; that check remains as backstop, not as the mechanism.
- **Census (asserted, six-term).**
  `presented = filtered + drop_oldest + drop_arrival + stale + delivered + buffered_now`,
  where `buffered_now` includes the companion hold below.

**The ride-along companion (2026-11-26; stated here, at its P1 receipt
site).** On receipt of a carrying squash beat (§1.5), BAC counts the
companion `presented` **once** and applies the filter query: owing-nothing
→ counted **filtered**, no hold entry (the one such configuration — non-TAGE
predictor, conditional branch, mispredicted not-taken, not resident — is an
exact drop, not a loss, since its `resolve()` would be a no-op). Otherwise
the companion is held on the **squash side**: **one slot per thread**, keyed
to the pending squash's lifecycle — it rides the pending-squash state
through back-pressure retries — and flips to awaiting-delivery on the
**successful squash issue** of its carrying beat (any squash type,
including via the retry leg). The squash's issue condition never consults
the hold. At the head of intake the held companion is checked against the
shared released-rows pull (stale-counted on a hit, nothing delivered), then
delivered **ahead of the buffer drain**, gated on per-thread resolve
readiness — in the first drain pass after its squash's pass. It **never
enters the train buffer**, so no buffer drop class can reach it.

Priority chain identical to v1 §3.2 **minus P3b (btb-miss placeholder)**,
listed below **in the order it executes** (leg numbers are labels, not
the execution order — see the numbering note in §3.1). The resolve leg
in the ADR-0048 blockquote above runs before every leg below. Two
legs run before the chain itself and are therefore listed first:

```
P8  Squashing → Running (auto), evaluated BEFORE the chain: if it ran
    after a same-cycle squash it would immediately undo the `Squashing`
    set by P1 and the cycle's generation would not be cancelled.
    P8 is gated on the pending squash slot being empty (see below).
P0a squash retry (R9): re-issue a pending `squash_req` before the chain,
    so a retained retry keeps single ownership of this tid's one
    outstanding squash. A retry that lands restores `Running` via P8 on
    the cycle AFTER it lands, not on the cycle it lands.
P2  bc_commit_bb_idx valid:  update_req(bb_idx)
    (unconditional and non-exclusive; falls through to P1). P2 is ordered
    ABOVE P1 deliberately: a commit event arriving on a `bc_commit_squash`
    cycle must not be dropped by P1's early return. Under BPU v2 §3.3's
    catch-up release rule a row frees only when a later commit names a
    different row, so suppressing the commit event on its own squash cycle
    would strand that row (one row per mispredict). Pinned by
    `TestBACV2CommitEventSurvivesCommitSquash`. There is no `!P1` guard
    on P2: the earlier `&& !P1` form contradicted both this paragraph
    and the implementation, and must not be restored.
P1  bc_commit_squash:                       squash pipeline:
      ftq_squash; bacPC ← bc_commit_pc; status ← Squashing
      if mispredict_inst: squash_req(type=1, bc_bb_idx, full payload)
      else:               squash_req(type=0, bc_bb_idx, pc)
    P1's anchor is `bc_bb_idx` (§1.5), never `bc_commit_bb_idx` (§3.6).
    Commit type-0 has NO covering rung: `_type0_anchor` returns the
    latch when it names a live row and otherwise fails the run in
    `_anchor_or_fail` (§1.5). When P1 fires it ends the chain for
    this cycle (its squash cancels generation); P3a is reached only
    when P1 did not fire.
P3a decode squash (type mismatch): as P1 with dec_ fields
    (`dec_bpu_bb_idx` as its anchor source), except for the type-0
    cascade below. Type-1 anchors directly at `dec_bpu_bb_idx`.
    Type-0 cascade (`_decode_type0_anchor`, normative, in order):
      1. the decode bundle's stamped row `dec_bpu_bb_idx` — the row
         of the FT that fetched the correcting branch, stamped by
         Fetch as `fd_inst_bb_idx` — when it names a live
         (`hist_is_reachable`) row;
      2. else the FTQ entry covering the branch PC, via
         `ftq_bb_idx_covering(dec_bpu_pc)` (§1.6) — the row of the
         FT that *contains* the branch — when it names a live row;
      3. else FAIL the run in `_anchor_or_fail`. There is no third
         rung: the former FTQ-oldest fallback was removed, and
         `get_oldest_bpu_anchor` has no BAC caller (§1.3). Fetch
         is not a source here — its resteer leg is deleted (§1.4);
         the only decode source is this P3a leg.
P5  DELETED (2026-09-25): was "stalls_drain → type-0 squash + ftq_squash →
    Idle". No producer ever sets stalls_drain/bc_drain_stall, and the leg had
    no causing instruction from which to name a row, so it could only anchor
    on the newest row. Number is retired, not re-assigned.
P6  !ftq_ready → Idle       P7  !ftq_full ∧ FTQFull → Running
P9  ftq_full → FTQFull   P10 Idle+ready → Running
```

Executed order, in one line: **resolve → P8 → P0a (retry) → P2 →
P1 → P3a → P6/P7/P9/P10**, then deactivate, then (multi-cycle only)
the §4.6 finalize-consume and retry-consume legs, then generation
(§3.3). The old listing order (P1, then P2, then P8 between P7 and
P9) was not the executed order and must not be used. When P1 runs
with `bc_serialize_after_squash` set, §3.4's BTB flush pulse rides
the same `_squash` step as the redirect — it is not a separate leg.

Status write = priority encoder (v1 §6.3 rule unchanged). **The FSM has no
"retry" state** — the 4-state encoding is unchanged — but a back-pressured
squash **holds** the status it set: P8's `Squashing → Running` transition is
gated on the pending slot being empty, so an un-issued squash keeps `Squashing`
and generation cannot run through it. This is load-bearing, not cosmetic (§3.2).
Latency is per BPU v2 §4.4: commit N signal → N+1 squash + FTQ flush → **N+2
Running**; a retry restores `Running` the cycle *after* it lands, not the cycle
it lands.

**Squash priority over prediction (normative).** A squash taken at P1 or P3a
sets `status ← Squashing`, so **generation's `if bacStatus == Running`
(§3.1/§3.3) is false that cycle** — the current cycle's prediction is cancelled by construction, and the
first post-redirect FT forms on the next cycle at the corrected PC (§4.4). No
separate "cancel" mechanism exists or is needed.

**Squash merge (normative — one issue per cycle; same-origin oldest wins,
commit supersedes an un-issued decode; R9/§1.4).**

Per tid, **exactly one `squash_req` issues per cycle**. The winner is:

- a **commit** event over any pending **decode** event: commit's causing
  instruction is older, and the decode event has not issued, so the decode
  event is replaced (the superset-freeing premise below);
- otherwise the **pending** event, if the slot is occupied (it is un-issued and
  older than anything of the same origin the chain can see this cycle); else
- the **oldest event** the priority chain selects this cycle.

**C-02 held-commit case (2026-10-31).** A commit event can arrive in the cycle
a decode event already used the tick's one issue (P0a retried it). The commit
cannot unsend that BPU event, so it is **held in the pending slot** with its
redirect applied immediately and issues next cycle. It is never dropped.

**Every other squash in that cycle merges into the winner** — same-cycle
multiple sources, and a chain event arriving while a retry is pending. Nothing
is lost: same-origin events fuse into the older squash; a cross-origin commit
replaces the un-issued decode event.

- **Same-cycle ordering** (when the slot is empty and several sources fire):
  commit (P1) > decode (P3a). Resteer (P4) is deleted (ADR-0052 D16 #116, §1.4) and
  drain (P5) is deleted
  (2026-09-25, §3.2), so two sources remain. The leg markers present in the code are P8, P0a,
  P2, P1, P3a, P6, P7, P9, P10, in that execution order (see the chain above).
  The priority chain
  encodes this — it does not fall through to a second squash source. This
- **Why the older squash dominates.** Two sources may fire in one cycle, but
  §1.4 allows only one squash per `tid` per cycle; the higher-priority (older)
  source wins and its event is retained. The retained event's anchor must free a
  **superset** of what the discarded event's anchor would free — otherwise
  dropping the younger event would strand the rows it was going to free. **Why
  commit-over-decode satisfies it:** a commit event names an instruction that
  retired, so it is architecturally older than every decoded instruction on the
  wrong path; its anchor is at-or-before the decode anchor, hence its
  `hist_squash_to` set contains the decode event's. This is a stated premise,
  not a history-list comparison in the merge path.
- **The per-cycle budget must be an explicit flag, NOT slot occupancy.** The
  retry empties the pending slot when it succeeds, and the retry runs *before*
  the priority chain; if "already squashed this cycle?" were derived from slot
  occupancy, a later chain source would see a free slot and issue a **second**
  squash. Implementations must set the budget in the single issue choke point
  and clear it at the top of every tick.
- **Dropping a *younger* corrective's training is safe** where a merge
  supersedes it: its branch is wrong-path (that is why a newer event exists),
  so it never retires and never trains at the commit walk; it re-fetches and
  trains on the correct path. `row.ckpt.ghr` remains the training authority
  (§2.1).

**The redirect is applied immediately; only the BPU-side request waits.** On the
cycle its event is seen, the winner performs `ftq_squash`, `bacPC ← pc` and the
status transition at once — all three are unbuffered (a `CalleeIfcCL` pending
bit and register writes, no `rdy`), so §3.2's "the squash cancels this cycle's
prediction" holds from that cycle. Only the `squash_req` *issue* defers to a
later cycle when `rdy()` is False (§1.4).

**The status HOLDS `Squashing` while a squash is un-issued** — and this is
load-bearing, not cosmetic. P8's auto-transition is gated on the pending slot
being empty, so an un-issued squash keeps the status in `Squashing` and
generation cannot form an FT through a redirect that has not taken effect. **Latency
follows BPU v2 §4.4**: commit 2 cycles (N signal → N+1 squash + FTQ flush →
**N+2 Running**), decode 1; the figure this line carried for the fetch resteer
is deleted with the leg (§1.4). The retry does **not** shorten this — a
retried squash restores `Running` via P8 on the cycle after it lands, not on the
cycle it lands.

**No dropped squash (R9).** Every squash that becomes the winner is **retried**
until issued, never discarded. The two rules compose: one winner per cycle, and
that winner is retried to completion.

### 3.3 FT generation (`generateFetchTarget`) — one FT per cycle, replaces v1 §3.3 scan

```
if ftq_full[tid]:                  # ENTRY TEST: no FT this cycle
    status ← FTQFull; return       #   (v1 §3.3 P9 equivalent; P7 re-arms)
wbase = align_down(bacPC, FT_SIZE)
resp  = btb_window_req(bacPC, tid)
recs  = [r ∈ resp.records | wbase + 2*r.offset ≥ bacPC]   # KEY filter (§0.2(5)): the slot
                                                           #   address IS the key, so this
                                                           #   reads "key ≥ start". Equality is
                                                           #   a real member — the 32-bit branch
                                                           #   whose head the previous FT fetched
                                                           #   (§0.2(6)) — not an artifact.
presp = predict_ft(start=bacPC, wbase, recs, len, tid)    # NO truncation branch:
                                                           # len(recs) ≤ cfg_ft_max_branches always (A-2)
if not presp.valid:                     # hist_full reject = TRUE backpressure
    # emit NOTHING; bacPC unchanged; end generation; retry next cycle.
    # Rejecting is required: letting a fall-through FT through a rejected
    # predict would continue the BB while its allocation is still pending.
    return
term = presp.terminal_idx
if term ≥ 0:
    end_pc = wbase + 2*recs[term].offset + 2               # exclusive = l2b+2 (§0.2(2))
    next_pc = presp.pred_target
    is_branch, term_kind = 1, TAKEN
else:
    end_pc = wbase + FT_SIZE                # edge, all-NT, or branch-less (A-2)
    next_pc = end_pc
    is_branch = (len(recs) > 0); term_kind = NO_TERMINAL; pred_target = 0
assert ftq_insert.rdy()                    # C-05: a refusal is a LOST FT
ftq_insert(§1.1 bundle with slots(recs))   # INSERT (predicted program order)
bacPC = next_pc
if ftq_full[tid]: status ← FTQFull          # AFTER the insert; pending-inclusive
```

**Order is normative: entry test → window read → predict → INSERT → advance
`bacPC` → FTQFull check.** The insert MUST precede the fullness check: the
fullness observed is post-insert, and an FT produced by an accepted prediction
is always inserted. **C-01 (2026-10-31):** the FTQ's `ftq_full` answer includes
the insert buffered in the same pass, so the cycle that fills the queue latches
`FTQFull` in that cycle. **C-05:** the call is guarded by
`assert ftq_insert.rdy()`; the FTQ refuses an insert only when the SM has no
slot, and that is a lost FT, not a condition to absorb. Dropping an insert
instead would break the §4.5/§3.3 invariant that a rejected predict is never
followed by a fall-through FT, and would desynchronize `bacPC` from the emitted
FT stream. Insert order across cycles is predicted program order per thread.

Invariant: exactly one BTB read + one predict call per FT; `bacPC` advances
over `[start, end_pc)` only; FT never crosses a window; an FT is emitted **iff**
its prediction was accepted (R9's no-drop rule, formation side).

### 3.4 Squash handling

As v1 §3.5 minus type=2: one `squash_req` carries anchor + corrective
payload; `squash_to` on predictor SRAMs is BPU-internal (BAC never calls it
directly — v1's second port deleted). Latencies unchanged (v1 §4.4 table).

**Serialize-after BTB invalidation (normative; closes #55).** When the
commit squash leg (§3.2 P1) runs on a cycle where the
`bc_serialize_after_squash` level is set (§1.5), BAC pulses
`btb_flush_req` **once**, at the redirect cycle, as part of the same
`_squash` step that issues the redirect — not as a later cleanup. The
pulse is global: it flushes **both** BTB levels (L1 banks and, when
enabled, L2), because a serialize-after means the fetched stream may be
stale in either level. Timing: the pulse is issued while the redirect
is taken, the bank latches it this cycle and commits the flush at the
next clock edge, so the first post-redirect BTB read sees an empty
array while a read in the redirect cycle itself still answers committed
state. The pulse's `rdy` is the AND over the L1 banks and L2 (when
enabled): it is False only when a flush is already buffered this
cycle, which is safe because a second thread's pulse in the same cycle
already flushes the same global array. This is the only BTB flush
producer in the design: there is no separate flush port or flush
scheduler, and §0.2(6)'s old "flush port has no producer" statement
must not be restored.

### 3.5 Reset (`clearStates`)

`bacStatus ← Running; bacPC ← committed_pc; ack/pending cleared` (+
`ftq_reset_state`); BPU resets separately (BPU v2 §3.7/§6.3: ANB←1,
`cur_bb_idx ← invalid`, `_ghr ← 0`). **C-03 (2026-10-31):** `clearStates`,
`set_pc` and deactivate also clear the **pending squash slot** before P0a can
retry it. The clear is a same-tick flag consumed by `up_tick`'s seed, because a
reset can run before the seed; the old squash must never be re-issued against
the new front. The v1 state references in this sentence (`_next_resteer_ack`,
`_pending_bac_resteer`) are deleted.

### 3.6 Commit update trigger

On chain leg P2 (§3.2), BAC fires `update_req{bb_idx}` — a *per-retiring-event* trigger; the
release decision and any train-mode event handling live in BPU v2 §3.3. BAC
keeps no walk state of its own. **C-04 (2026-10-31):** the port is
**single-thread scoped** (`MaxThreads = 1` is the validated configuration), and
BAC checks `rdy()` before the call. A refused update is a lost release (the
commit event is one cycle), so it raises rather than being absorbed.

`bc_commit_bb_idx` is the retiring instruction's BB row. In commit mode the same
event carries the per-member train fields (BPU v2 §1.3).

## 4. Timing Information

### 4.1 Phases within a cycle (all inside cycle N)

| Phase | Content (cycle N)                                                                                                                                   | Becomes visible                                          |
| ----- | --------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| Phase A | `checkSignalsAndUpdate` (§3.2); combinational, writes `_next_*` — the resteer-buffer consume formerly paired in this phase is deleted (§1.4)                                                       | immediately — Phase B reads the `_next` view (same-tick rule) |
| Phase B | `generateFetchTarget`: `btb_window_req` → filter/slice → `predict_ft` callee chain (BPU v2 §4.1) — ONE combinational chain, no intermediate latches | FT payload complete within N                             |
| Phase C | `@update_ff`: `FTQInsertReq`, `bacPC`, `bacStatus` latch                                                                                            | cycle N+1 (FTQ insert/attach per §4.2)                   |


Structural statement: window SRAM read, ≤8 batch counter reads, terminal
select and target mux all fit in Phase B — v1's repeated-probe accumulation is
gone. **The single-stage shape above is the one-cycle configuration.** The
multi-cycle (L1/L2) configuration is specified in BPU v2 §1.8/§3.9/§6.1
(ADR-0049) and changes BAC's generation loop as §4.6 states.

### 4.2 Enqueue-to-Consumption (2 cycles, as v1 §4.3)

| Cycle | BAC_v2                         | FTQ          | Fetch (attach)                                                                                                                                      |
| ----- | ------------------------------ | ------------ | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| N     | produce FT, drive `bac_to_ftq` | —            | —                                                                                                                                                   |
| N+1   | —                              | insert entry | read head; begin I-cache access                                                                                                                     |
| N+2   | —                              | —            | per inst: `slot = (key(pc, inst_size) − window_base)>>1` (absolute window index, key = last-2-byte); branch insts get `{pred, size, bb_idx}`; the exit carries the stated terminal (`term_kind`/`term_slot`); no jump — assembly steers with no address (ADR-0052 D16) |

### 4.3 BB-Boundary Walk (BAC view; BPU-internal detail in BPU v2 §4.1–4.2)

| Cycle | BAC                                | BPU                                                                       |
| ----- | ---------------------------------- | ------------------------------------------------------------------------- |
| N     | forms ending FT of BB_n            | lookups at H₀(BB_n); k pushes issued; **ANB←1**                           |
| N+1   | forms next FT (may be branch-less) | entry-allocates row\_{n+1} with ckpt = live `_ghr`; FT stamped row\_{n+1} |
| N+2…  | branch-less FTs keep forming       | no pushes; ANB unchanged; same row stamped                                |
| N+j   | ending FT of BB\_{n+1} forms       | cycle repeats                                                             |

### 4.4 Squash Redirect Latency

| Source                 | Latency | Sequence                                                                                                        |
| ---------------------- | ------- | --------------------------------------------------------------------------------------------------------------- |
| Commit                 | 2       | N: `bc_commit_squash` → N+1: `squash_req` + FTQ flush, `bacPC ← pc` → N+2: Running, first FT of redirect target |
| Decode (type mismatch) | 1       | N: `dec_bpu_squash` → N+1: Running                                                                              |
| ~~Fetch `bac_resteer`~~    | —       | **DELETED** (§1.4, ADR-0052 D16 #116, 2026-10-22). The request, its buffer, the consume leg and the ack pulse are gone, so there is no latency to specify; Decode's correction is the squash row above.           |

Corrective add-on: `squash_resp` is same-tick O(1); the redirected BB's row
allocates at the first post-redirect predict (BPU §4.2), which observes the
`set_ghr` value committed at S+1.

### 4.5 Reject (hist_full) Timeline — one-cycle configuration

```
Cycle N:   predict_ft → {valid=0, hist_full=1}   (side-effect-free)
           BAC: emit nothing, hold bacPC, status stays Running, generation
           ends for the tick. No FT ⇒ no lookup ⇒ no push ⇒ _ghr frozen.
Cycle N+1: retry identical call; on pools-cover, entry-allocates and the FT
           emits with the fresh row idx. (v1 §3.4 protocol violation rule —
           "never emit a fall-through FT through a rejected predict" —
           carries over verbatim.)
```

### 4.6 Generation loop under the multi-cycle (L1/L2) configuration (ADR-0049)

Everything above stays the normative one-cycle specification; these are its deltas
when `L2Enable` is set (message shapes in BPU v2 §1.8, finalize law in §3.9):

| Mechanism             | One-cycle (specified above)                           | Multi-cycle                                                                                                                                                                                                                                      |
| --------------------- | ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Prediction answer     | same-tick callee return                               | accepted bit + **provisional** response                                                                                                                                                                                                          |
| `bacPC` advance       | from the callee response, same cycle                  | from the **finalized record only**; the **lookahead PC** advances on provisional responses                                                                                                                                                       |
| FTQ insert            | post-`predict_ft`, at the latch step of the same tick | the finalized record's `FTQInsertReq` shape, inserted verbatim                                                                                                                                                                                   |
| Row identity `bb_idx` | returned by the callee                                | present **only** on finalized records; a provisional response carries none                                                                                                                                                                       |
| Pools short           | `hist_full` reject: emit nothing, hold `bacPC` (§4.5) | **finalize stall** deasserting `ready`. The reject protocol does not apply: a window that cannot finalize never touches committed state, so the hazard "never emit a fall-through FT through a rejected predict" existed to prevent cannot arise |
| FTQ full              | checked **after** the insert, and the answer includes the buffered insert (§3.3's post-insert rule; C-01) | checked at **finalize**; a full FTQ stalls finalize and transitively `ready`                                                                                                                                                                     |
| Retry                 | n/a                                                   | BAC restores `lookaheadPC` and discards its younger in-flight window records. `bacPC`, the FTQ and committed history are untouched — nothing younger than the retry point had finalized. The restore TARGET is `bacPC`, not the signal's `window_base`: rule 1 plus "retries target the oldest in-flight window only" is what makes them the same window, so `window_base` is validated against the committed front rather than acted on, and a same-tick squash or committed-PC reset SUPERSEDES the signal (its own restore is strictly further-reaching) — counted, never dropped |
| Squash              | §3.2 P1 / P3a                                         | law unchanged; the anchor names a **finalize-created** row                                                                                                                                                                                       |
| `ready`               | always True (backpressure was `hist_full`)            | **the** stall signal; `generateFetchTarget` is gated by it                                                                                                                                                                                       |

**Lookahead state set (new, per thread).** BAC owns exactly one new view:
`lookaheadPC`. The other speculative views (direction GHR, path history, RAS tos,
iPred history) belong to the predictor. Two rules follow from that split and are
load-bearing:

1. **No provisional value ever enters the committed PC.** Committed `bacPC`,
   `bacStatus`, the FTQ and `_state_*` history advance only on finalized records —
   which is what makes `lookahead ← front` on retry an *exact* restore rather than
   an argument.
2. **BAC holds no row concept for a window in flight.** `bb_idx`, ANB and
   `cur_bb_idx` are finalize-domain state (BPU §3.9), so nothing provisional can
   be stamped, released or anchored.

**Consequence for §3.1 and §4.2.** The per-tick phase order keeps its shape; what
changes is which message drives each phase: the provisional step issues `predict_req` and consumes a
provisional response for an **older** window; the finalize step latches `bacPC`/FTQ insert from a
finalized record; the retry signal is consumed **before** generation. Because
finalize can stall, §4.2's "enqueue-to-consumption = 2 cycles" becomes a **floor**
in this configuration, not a fixed latency.

## 5. Major Data Flows

### 5.1 Normal FT generation (one BB boundary)

| Cycle | BAC_v2                                       | BPU_v2                                                                                                                 |
| ----- | -------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| N     | window read; `predict_ft(recs k)`            | batch lookups at H₀(BB_n); terminal; k pushes issued; RAS/iPred; **row_n.bitmap ← recs**; **ANB←1**; returns row_n idx |
| N+1   | forms next FT (`count` may be 0)             | entry sees ANB: **allocates row\_{n+1}, ckpt ← live `_ghr` (=H₀(BB\_{n+1}), I3)**; stamps row\_{n+1}                   |
| N+1…  | branch-less FTs: same row idx, `is_branch=0` | no pushes, no ANB set                                                                                                  |
| later | ending FT of BB\_{n+1}…                      | cycle repeats                                                                                                          |

### 5.2 Squash/corrective

Commit/decode signal → §3.2 P1/P3 → FTQ flush + `squash_req` (BPU v2 §3.4/§3.5) →
`bacPC` ← corrected pc → Running.

### 5.3 Commit release

Retiring inst → P2 `update_req(bb_idx)` →
BPU v2 §3.3 frees the row once.

### 5.4 BTB-miss branch lifecycle

```
Z (no BTB entry, no slot) fetches in a branch-less FT or interior to an
ending FT: pred=NT, end flag per position rule, bb_idx = its BB row.
resolve taken → the RESOLVE event (§1.7, BPU v2 §3.8) trains Z at its row's ckpt
image (H₀, I1) and arms the BTB install. The corrective that follows (P1)
overwrites the history register (`k` derived from the row bitmap — there is no
`k_cnt` field), sets ANB←1, truncates younger rows. Z is **promoted to inherit
its BB and become its BB end** (R2), so Z retires marked ② and that commit
releases its row (BPU v2 §3.3/§3.4).
resolve not-taken → the resolve is still delivered and writes nothing: a branch
that was never in the BTB and resolved not-taken has no counter to strengthen
(BPU v2 §3.8's predicate), and no redirect follows — the only redirect left is
a commit or decode squash (§3.2).
```

## 6. Control FSM

Identical to v1 §6.1 four-state FSM (Idle/Running/Squashing/FTQFull),
transition table T1–T9 minus **T2b (placeholder)**; priority encoder rule
(v1 §6.3) unchanged; global Active/Inactive unchanged. Reject-stall is
modeled in the transition table as "Running + predict reject → Running
(no emit)" — deliberately not a state (v1 lesson: the status FSM stays
2² bits).

## 7. Assumed decisions (grill-reversible, localized)

- **A-1** BAC pre-filters slots below `start_pc` **by key** (`l2b >= start_pc`,
  §0.2(5)); attach = pure index. Slots are
  **absolute window indices**, not FT-relative (§1.1) — required by the row
  bitmap's prefix popcount. The equality case is not an artifact: it is the branch
  whose bytes straddle into this window, and it **is** a member of this FT
  (§0.2(6)) — under the superseded start-slot reading the same equality was a
  false member and had to be filtered away.
- **A-2** there is no over-cap case, and lowering the cap is **unsupported**.
  `cfg_ft_max_branches = 16 = FT_SIZE/minInstSize` is structural, not a knob:
  a window holds at most 16 two-byte slots, so `len(recs) ≤ cap` always and
  the §3.3 pseudocode has no truncation branch. The CL's assert
  `n <= cfg_ft_max_branches` (`bac_v2_cl.py:1219`) is by design, not a
  missing path — lowering the cap trips it, and that is the correct
  behaviour. A lowered cap would not be a BAC-only change: the BPU's bitmap
  widths are hardcoded for 16 (it asserts `slot_count == 16`) and its bucket
  arrays are sized `cap + 1`, so a real lowered-cap configuration would
  require re-deriving the BPU's masks and buckets first. Do not restore a
  `trunc` branch, and do not describe the cap as "retained for other
  configurations": the earlier wording that did so is superseded by this
  paragraph. The no-terminal FT therefore always ends at the window edge
  (`wbase + FT_SIZE`); the "last included member's exclusive end" form
  died with the truncation branch.
- **A-3** `pred_target = 0` sentinel for no-terminal FTs (the
  predicate Fetch used to steer with is retired by ADR-0052 D16; the sentinel itself
  stands, and equals `term_kind == TAKEN` because the producer demotes a targetless
  taken terminal).
- **A-4** the squash anchor is never sourced from an upstream bundle
  (§1.3/§1.4); it is the squash's **flush point** (BPU v2 §1.4), which BAC
  resolves from the squash's own source.
- **A-5** ~~FTQ keeps `bpu_history_valid` semantics (implicit 1 at insert).~~
  **RETIRED by ADR-0052 D13 ruling 5**: the bit, `clear_head_history` and the
  pop's refusal are deleted; the pop is unconditional.
- **A-6** `ftq_is_branch` means "this FT ends the BB" — a BTB record was hit in
  the window — and is NOT terminal-ness (ADR-0052 D16): the terminal is
  `ftq_term_kind` + `ftq_term_slot`. An exit instruction that is *not* a branch
  but carries `term_kind = TAKEN` is a **control miss**.

## 8. Delta vs v1 BAC (interface-disposition summary)

| v1                                                                               | v2                                                                                                                                                                                 |
| -------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `bpu_predict_req` per branch; direct `bpu.btb.access_req` probe loop (≤16/cycle) | `predict_ft` per FT + one `btb_window_req`                                                                                                                                         |
| `bpu_squash_req` + separate `bpu_squash_to`                                      | single `squash_req` (type 0/1)                                                                                                                                                     |
| (new, ADR-0048)                                                                  | `resolve_req` — BAC→BPU, one call per resolved branch, the model's only predictor-training site (§3.8). Validated by `_anchor_or_fail` like a corrective; a dead anchor **raises** |
| type-2/PlaceholderOnly + retry buffer + `get_last_valid_bb_idx`                  | deleted                                                                                                                                                                            |
| `ftq_get_by_bb_idx`, `update_predecode`                                          | deleted (dead)                                                                                                                                                                     |
| `bc_commit_end_of_bb` (FT-exit)                                                  | **no counterpart** — no end-of-BB bit exists (§0.1-3)                                                                                                                              |
| FT entry `{start,end,pred_target,is_branch,term_kind,term_slot,bb_idx}`                 | + `window_base`, `slots_valid` (16-bit member bitmap, **same encoding as the BPU's `ft_bitmap`**); `bb_idx` = BB row                                   |
| ≤1 branch/FT, FT end = `start+32` unaligned or branch end                        | ≤16 members/FT; ending FT: terminal exclusive end; edge FT: aligned window edge                                                                                                    |
| `k_cnt` carried on the decode/commit squash bundles                              | **deleted** — BPU derives it from the row bitmap (§0)                                                                                                                              |
| type-0 anchor = BAC's `_last_valid_bb_idx` / FTQ head                            | the squash's **flush point** (BPU v2 §1.4) — never the live in-flight row                                                                                                          |
| squash may be dropped on backpressure                                            | **retry, never drop** (R9)                                                                                                                                                         |
| hist_full → in-cycle break                                                       | same mechanism, cause = ANB allocation pending                                                                                                                                     |

## 9. Design Parameters

| Parameter                      | Default          | Description                                                                                                                                                                                                                                                           |
| ------------------------------ | ---------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `FT_SIZE`                      | `next_pow2(MaxWidth*4)` → 32 | **Derived (ADR-0052 D7), not a literal.** Window = max FT bytes, from the dispatch width; shared with BPU_v2 and replaces v1 `fetchTargetWidth`. The only geometry raise is `FT_SIZE <= cfg_cache_blk_size` (a window never exceeds a cache line), and `cfg_cache_blk_size` is NOT a Fetch concept any more — the cache line stopped being a front-end unit (delta §2.1a) | `minInstSize`                                                                                                                                                     |
| `minInstSize`                  | 2                | RVC granularity (16-bit); slot count = FT_SIZE/2 = 16                                                                                                                                                                                                                 |
| `cfg_ft_max_branches`          | **16**           | Slice cap = `FT_SIZE/minInstSize` (all FT slots may be NT members) = max corrective shift. No 4-bit `k_cnt` field exists; the BPU-derived local is **5 bits** = `ceil(log2(cap+1))`. `len(recs) ≤ cap` always, so there is no over-cap split (A-2: lowering the cap is unsupported) |
| `maxFTPerCycle`                | 1                | Asserted (v1 CL kept ≤1 too)                                                                                                                                                                                                                                          |
| `L2Enable` / `predict_latency` | false / 2        | Multi-cycle configuration; BAC's only coupling to them is the `ready` gate (§4.6). No BAC-local parameter — see BPU v2 §7.1                                                                                                                                           |
| TAGE (phase 2B)                | `L2Enable = true`, `predict_latency = 4` | The only L2 engine with a non-default latency: the TAGE's four-stage read requires 4, and the BPU construct rejects any other value. In-flight bound = 4. Selectable now; the composed transport is the remaining phase-2B increment. BAC's only coupling is the `ready` gate (§4.6) |
| `maxTakenPredPerCycle`         | 1                | Unchanged                                                                                                                                                                                                                                                             |
| `FTQSize`                      | 8                | Sizing relation as v1 §7                                                                                                                                                                                                                                              |
| `BBRowIdxWidth`                | log2(BBRowDepth) | Row idx width; depth from BPU sizing §7                                                                                                                                                                                                                               |
| `MaxThreads`                   | 1                | Per-thread state everywhere                                                                                                                                                                                                                                           |
