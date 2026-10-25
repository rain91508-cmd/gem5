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

**Assertion A must be ENFORCED, not assumed.** With the release keyed on
`commit_bb_idx != head`, a violated A frees a row that is still live. A is
therefore a should-never-fire assertion in the model; requirement 4 is what
makes it pass.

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
Requirement 4 is the **strong** form — *a commit carries its row's own `bb_idx`* —
so a weak-form pass alone does not satisfy requirement 4; both must hold.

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
   this clause used to credit Fetch with. Reachable mainly through #55: the BTB keeps a
   taken record for a branch that self-modifying code removed, because the flush port has
   no producer.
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
| `ftq_end_pc`       | AddrWidth             | Exclusive FT end. **Computed from the record's LAST-2-BYTE slot (§0.2), never from `inst_size`:** `window_base + 2*offset + 2`, where `offset` is the record's absolute window slot. Window edge (edge FT) remains `window_base + FT_SIZE`; over-cap truncation (§6 A-2) uses the last included member's slot the same way. **This is the single formula for all four branch classes and both instruction sizes** — `terminal_pc + inst_size` is the same address (`(pc+sz-1)&~1 = pc+sz-2`, so `2*offset_l2b + 2 = pc + sz`), but the last-2-byte form needs no `inst_size` at the end-pc site and cannot disagree with the keying convention                                                                                                                                                                                                                                                                                         |
| `ftq_window_base`  | AddrWidth             | `align_down(start_pc, FT_SIZE)` — carried so downstream needs no FT_SIZE                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ftq_pred_target`  | AddrWidth             | Terminal's predicted target; **0 = no terminal** (A-3 sentinel; equal to `term_kind == TAKEN` because the producer demotes a taken terminal with no target. It is **payload, not a Fetch decision input** — the stop-and-jump that read it as a predicate is retired by ADR-0052 D16 (§0.2(6), Fetch §3.1))                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ftq_is_branch`    | 1                     | **This FT ends the BB** (≥1 member; an all-NT member set still ends the BB at the window edge). Attach derives mark ① from it                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| `ftq_term_kind` | 2                     | ADR-0052 D16: how this FT ends — `NO_TERMINAL` or `TAKEN` (the granule at `ftq_term_slot` is predicted taken). Replaces `ftq_branch_taken`, which stated the direction but left the position to be re-derived from `ftq_end_pc`. `TAKEN` requires a non-zero `ftq_pred_target`: §3.1 step 4b demotes a target-less taken terminal at the producer, and FTQ §1.1 counts an entry that arrives with the forbidden pair (`ftq_term_taken_no_target`, want 0) |
| `ftq_term_slot` | 4                     | ADR-0052 D16: `(ftq_end_pc - ftq_window_base) / 2 - 1`, the FT's last granule in absolute window slots. Both end laws land there: a taken exit ends at `key + 2`, an all-NT FT at the window edge                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `ftq_bb_idx`       | BBRowIdxWidth         | The BB row idx from `predict_ft` (shared across the BB's FTs; never a per-FT value)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| `ftq_slots_valid`  | 16 bits               | **Member bitmap at 2B granularity of the window**, indexed **absolutely**: bit *i* = a BTB-resident member's **LAST-2-BYTE address** is at byte offset `2i` from `window_base` (§0.2(1)) — so the member's *start* is `2i` for a 16-bit branch and `2i − 2` for a 32-bit one, and a bit can name a member whose first two bytes were fetched by the previous FT (§0.2(6)). **This is bit-for-bit the same encoding as the BPU row's `ft_bitmap` (BPU v2 §2.1) — one representation for the whole frontend, no conversion.** Member `i` of the prediction request sets bit `records[i].offset`, where `offset = (l2b − window_base) >> 1 ∈ 0..15`; **this is NOT the FT-relative index `i`** (`records[]` is FT-relative 0..count−1). BAC pre-filters bits whose **key** is below `start_pc` (A-1, §0.2(5)). Leading members are not-taken direct conds by construction → per-slot type/pred redundant; terminal facts are the FT-level fields above. Absolute indexing is **required**, not merely convenient: the row bitmap's prefix popcount (BPU v2 §3.4-2) must be absolute for an over-cap split, where two FTs share one window and each row must mark only its own members |
| ~~`ftq_slot_size`~~ | — | **DELETED by ADR-0051's OQ-2 ruling (2026-10-09).** The field existed because `inst_size` cannot be implied by a presence bit, and it died for the reason §0.2 gives: after §0.2(2) no range endpoint reads a size, after §0.2(1) no key does, and Fetch's attach takes the length from its own pre-decode of the instruction (delta §2.1). The audit that settled it is blunt — the payload was carried by four files and read by none.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |


Notes: `bpu_history_valid` implicit 1 at insert (as v1). Non-branch FTs carry
the same `ftq_bb_idx` (no inheritance machinery needed — BPU returned the
open row's idx), i.e. **duplicate `bb_idx` across a BB's FTs is expected** —
consequently `head.bb_idx` is NOT a reliable "oldest live row" and is not used
as a squash anchor (§1.3).

### 1.2 BAC_v2 → FTQ: control (callee-comb; names/semantics as v1 §1.2)

`ftq_squash(tid)` flush ≥ `squash_pc`'s FT; `ftq_reset_state(tid)`.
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
**No anchor is read from the FTQ.** v1's `ftq_anchor_idx` is deleted: a
branch-less FT duplicates its BB's `bb_idx` (§1.1), so `head.bb_idx` identifies
no unique row — and `get_oldest_bpu_anchor()` is likewise **not** a permitted
anchor (BPU v2 §1.4 anchor law, 2026-09-25: FT entries pop at fetch while rows
free at commit, so on a wrong-path burst it names a near-tail row whose
strictly-younger set is empty).
**No anchor is read from this port.** It carries `ftq_full`/`ftq_ready` only.
The squash anchor is specified in BPU v2 §1.4: it is the **flush point** of the
squash — never the live in-flight row — and BAC resolves it from the squash's
own source (the commit latch, or the `bb_idx` of the FTQ entry covering the
correcting branch / resume PC).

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
  substituting one (§1.3, BPU v2 §1.4). The request that carried the field is gone; the
  law is not, and it is pinned by `TestType0AnchorSourcing` and
  `TestSquashAnchorFreesTheFlushedRows` on the commit and decode arms.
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
| `bc_commit_bb_idx[tid]`                                                                       | BBRowIdxWidth | Retiring branch's **BB row** idx — walks/updates (§3.6) and anchors type-1 squash                                                        |
| `bc_branch_taken / bc_target / bc_pc / bc_br_type / bc_inst_size / bc_is_call / bc_is_uncond` | —             | Corrective payload forwarded verbatim to `squash_req`. **`bc_k_cnt` is deleted** — the BPU derives `k_cnt` from the BB row's bitmap (§0) |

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
`BPU.cur_bb_idx` (the list tail), never an FTQ-derived row (§1.3). **BAC is the
validator**: an absent (`None`), negative or unreachable value FAILS the run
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

### 1.7 Other BAC_v2 ports (completeness vs v1 implementation)

`tick_req_ifc` (input bundle: all §1.2–§1.5 signals per tick);
`updatepc` (thread start/commit pc reload); `deactivate_thread_ifc`;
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
| `pending_squash[tid]`       | struct or None | **REGISTER state** (`_state_`/`_next_`, committed by `@update_ff`), holding the oldest **un-issued** squash `{anchor, squash_type, payload, rc_pc}`. While occupied it is the cycle's single squash winner; younger events merge into it (§3.2). It **must be a register**: it has to survive an arbitrary number of back-pressured ticks, and `pending_*` buffers are a same-cycle hand-off (they do not cross cycles) while a per-tick local has no defined lifetime — either would silently **drop** the squash, which §1.4/R9 forbids. Cleared when it issues. `up_tick` seeds `_next_` from `_state_` each tick, like every other shadow (§2.2). |
| `issued_tick[tid]`          | 1              | **Per-tick issue budget** (§1.4), a plain per-tick local (v1 keeps the analogous `num_taken` a local: set when this tid's one `squash_req` issues, cleared at the top of every tick. Must be an explicit budget — deriving "already issued?" from the register's occupancy fails, because the retry clears it before the priority chain runs and a later chain source would then issue a second squash.                                                                                                                                                                                                                                               |
| ~~`_pending_bac_resteer[tid]`~~ | — | **DELETED** (ADR-0052 D16 #116, 2026-10-22; §1.4) — the interface, this buffer and the tick's consume leg are gone end to end. The buffering law it carried (buffer in any state, merge oldest-wins into `pending_squash`, R9 retry-never-drop) is unchanged and now has exactly two sources: Commit's `bc_bb_idx` and Decode's `dec_bpu_bb_idx`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `_num_taken` (per tick)     | 1b             | `max_taken_pred_per_cycle = 1` budget                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |

No BTB scan state, no placeholder/pending-squash buffers, no predictor state
lives in BAC_v2. **No row state either:** BAC carries a BB row idx on its FTQ
insert (§1.1) but never *maintains* one — the squash anchor is queried from the
BPU (§1.3), so there is no `_last_valid_bb_idx`-equivalent register.


### 2.2 BPU structures visible to BAC (reference; defined in BPU v2 §2)

`bb_idx` → **BB row** {ckpt pointers}; cPred/RAS/iPred checkpoint SRAMs;
window BTB. BAC touches none directly — it only carries row idx (§1.1) and
branch-fact slots.

## 3. Functionalities

### 3.1 Per-cycle tick

```
tick():
  for each active tid:
    P1  checkSignalsAndUpdate(tid)          (§3.2)
    P2  if bacStatus == Running: generateFetchTarget(tid)   (§3.3, ≤1 FT)
  updateBACStatus()   // global Active/Inactive
```

v1's Phase-0 placeholder retry deleted; the fetch-resteer consume that held the P0 slot
here was deleted by ADR-0052 D16 #116 (§1.4), and no number is re-assigned.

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

Priority chain identical to v1 §3.2 **minus P3b (btb-miss placeholder)**:

```
P1  bc_commit_squash:                       squash pipeline:
      ftq_squash; bacPC ← bc_commit_pc; status ← Squashing
      if mispredict_inst: squash_req(type=1, bc_commit_bb_idx, full payload)
      else:               squash_req(type=0, flush_point_row, pc)
P2  bc_commit_bb_idx valid && !P1:  update_req(bb_idx)
                                    (non-exclusive; falls through)
P3a decode squash (type mismatch): as P1 with dec_ fields
P5  DELETED (2026-09-25): was "stalls_drain → type-0 squash + ftq_squash →
    Idle". No producer ever sets stalls_drain/bc_drain_stall, and the leg had
    no causing instruction from which to name a row, so it could only anchor
    on the newest row. Number is retired, not re-assigned.
P6  !ftq_ready → Idle       P7  !ftq_full ∧ FTQFull → Running
P8  Squashing → Running (auto)   P9  ftq_full → FTQFull   P10 Idle+ready → Running
```

Status write = priority encoder (v1 §6.3 rule unchanged). **The FSM has no
"retry" state** — the 4-state encoding is unchanged — but a back-pressured
squash **holds** the status it set: P8's `Squashing → Running` transition is
gated on the pending slot being empty, so an un-issued squash keeps `Squashing`
and P2 cannot generate through it. This is load-bearing, not cosmetic (§3.2).
Latency is per BPU v2 §4.4: commit N signal → N+1 squash + FTQ flush → **N+2
Running**; a retry restores `Running` the cycle *after* it lands, not the cycle
it lands.

**Squash priority over prediction (normative).** A squash taken at P1 or P3a
sets `status ← Squashing`, so **P2's `if bacStatus == Running` is false that
cycle** — the current cycle's prediction is cancelled by construction, and the
first post-redirect FT forms on the next cycle at the corrected PC (§4.4). No
separate "cancel" mechanism exists or is needed.

**Squash merge (normative — one issue per cycle, oldest wins; R9/§1.4).**

Per tid, **exactly one `squash_req` issues per cycle**, and it is the **oldest**
outstanding squash. The cycle's squash is therefore:

- the **pending** one, if the pending slot is occupied (it is un-issued and
  older than anything the chain can see this cycle); else
- the **oldest event** the priority chain selects this cycle.

**Every other squash in that cycle merges into it** — same-cycle multiple
sources, and a chain event arriving while a retry is pending. Nothing is queued
and nothing is lost: they fuse into the single older squash.

- **Same-cycle ordering** (when the slot is empty and several sources fire):
  commit (P1) > decode (P3a). Resteer (P4) is deleted (ADR-0052 D16 #116, §1.4) and
  drain (P5) is deleted
  (2026-09-25, §3.2), so two sources remain. The leg markers present in the code are P2, P1, P3a,
  P6, P7, P9, P10. The priority chain
  encodes this — it does not fall through to a second squash source. This
- **Why the older squash dominates.** Two sources may fire in one cycle, but
  §1.4 allows only one squash per `tid` per cycle; the higher-priority (older)
  source wins and its event is retained. The retained event's anchor must free a
  **superset** of what the discarded event's anchor would free — otherwise
  dropping the younger event would strand the rows it was going to free.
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
being empty, so an un-issued squash keeps the status in `Squashing` and P2
cannot form an FT through a redirect that has not taken effect. **Latency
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
trunc = len(recs) > cfg_ft_max_branches
recs  = recs[:cfg_ft_max_branches]                          # slice
presp = predict_ft(start=bacPC, wbase, recs, len, tid)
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
    if trunc:      end_pc = wbase + 2*recs[-1].offset + 2  # A-2, same key form
    elif len(recs):end_pc = wbase + FT_SIZE                # edge, all-NT
    else:          end_pc = wbase + FT_SIZE                # branch-less
    next_pc = end_pc
    is_branch = (len(recs) > 0); term_kind = NO_TERMINAL; pred_target = 0
ftq_insert(§1.1 bundle with slots(recs))   # INSERT (predicted program order)
bacPC = next_pc
if ftq_full[tid]: status ← FTQFull          # AFTER the insert
```

**Order is normative: entry test → window read → predict → INSERT → advance
`bacPC` → FTQFull check.** The insert MUST precede the fullness check: the
fullness observed is post-insert, and an FT produced by an accepted prediction
is always inserted. Dropping it instead would break the §4.5/§3.3 invariant
that a rejected predict is never followed by a fall-through FT, and would
desynchronize `bacPC` from the emitted FT stream. Insert order across cycles is
predicted program order per thread.

Invariant: exactly one BTB read + one predict call per FT; `bacPC` advances
over `[start, end_pc)` only; FT never crosses a window; an FT is emitted **iff**
its prediction was accepted (R9's no-drop rule, formation side).

### 3.4 Squash handling

As v1 §3.5 minus type=2: one `squash_req` carries anchor + corrective
payload; `squash_to` on predictor SRAMs is BPU-internal (BAC never calls it
directly — v1's second port deleted). Latencies unchanged (v1 §4.4 table).

### 3.5 Reset (`clearStates`)

`bacStatus ← Running; bacPC ← committed_pc; ack/pending cleared` (+
`ftq_reset_state`); BPU resets separately (BPU v2 §3.7/§6.3: ANB←1,
`cur_bb_idx ← invalid`, `_ghr ← 0`).

### 3.6 Commit update trigger

On P2, BAC fires `update_req{bb_idx}` — a *per-retiring-event* trigger; the
release decision and any train-mode event handling live in BPU v2 §3.3. BAC
keeps no walk state of its own.

`bc_commit_bb_idx` is the retiring instruction's BB row. In commit mode the same
event carries the per-member train fields (BPU v2 §1.3).

## 4. Timing Information

### 4.1 Phases within a cycle (all inside cycle N)

| Phase | Content (cycle N)                                                                                                                                   | Becomes visible                                          |
| ----- | --------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| P0    | `checkSignalsAndUpdate` (§3.2); combinational, writes `_next_*` — the resteer-buffer consume formerly paired in this phase is deleted (§1.4)                                                       | immediately — P1 reads the `_next` view (same-tick rule) |
| P1    | `generateFetchTarget`: `btb_window_req` → filter/slice → `predict_ft` callee chain (BPU v2 §4.1) — ONE combinational chain, no intermediate latches | FT payload complete within N                             |
| P2    | `@update_ff`: `FTQInsertReq`, `bacPC`, `bacStatus` latch                                                                                            | cycle N+1 (FTQ insert/attach per §4.2)                   |


Structural statement: window SRAM read, ≤8 batch counter reads, terminal
select and target mux all fit in P1 — v1's repeated-probe accumulation is
gone. **The single-stage shape above is the one-cycle configuration.** The
multi-cycle (L1/L2) configuration is specified in BPU v2 §1.8/§3.9/§6.1
(ADR-0049) and changes BAC's generation loop as §4.6 states.

### 4.2 Enqueue-to-Consumption (2 cycles, as v1 §4.3)

| Cycle | BAC_v2                         | FTQ          | Fetch (attach)                                                                                                                                      |
| ----- | ------------------------------ | ------------ | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| N     | produce FT, drive `bac_to_ftq` | —            | —                                                                                                                                                   |
| N+1   | —                              | insert entry | read head; begin I-cache access                                                                                                                     |
| N+2   | —                              | —            | per inst: `slot = (pc−window_base)>>1` (absolute window index); branch insts get `{pred, size, bb_idx}`; the exit carries the stated terminal (`term_kind`/`term_slot`); no jump — assembly steers with no address (ADR-0052 D16) |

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
| FTQ insert            | post-`predict_ft`, at P2 of the same tick             | the finalized record's `FTQInsertReq` shape, inserted verbatim                                                                                                                                                                                   |
| Row identity `bb_idx` | returned by the callee                                | present **only** on finalized records; a provisional response carries none                                                                                                                                                                       |
| Pools short           | `hist_full` reject: emit nothing, hold `bacPC` (§4.5) | **finalize stall** deasserting `ready`. The reject protocol does not apply: a window that cannot finalize never touches committed state, so the hazard "never emit a fall-through FT through a rejected predict" existed to prevent cannot arise |
| FTQ full              | checked **after** the insert (§3.1's P2 rule)         | checked at **finalize**; a full FTQ stalls finalize and transitively `ready`                                                                                                                                                                     |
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
changes is which message drives each phase: P1 issues `predict_req` and consumes a
provisional response for an **older** window; P2 latches `bacPC`/FTQ insert from a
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
- **A-2** over-cap truncated FT ends at last included member's exclusive end;
  plain edge FT ends at the window edge. **DEAD at the default**
  (`cfg_ft_max_branches = 16 = FT_SIZE/minInstSize` ⇒ `len(recs) ≤ cap` always,
  so `trunc` never fires). Retained for other configurations; do not implement
  or test the truncation path unless the cap is lowered.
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
| `cfg_ft_max_branches`          | **16**           | Slice cap = `FT_SIZE/minInstSize` (all FT slots may be NT members) = max corrective shift. No 4-bit `k_cnt` field exists; the BPU-derived local is **5 bits** = `ceil(log2(cap+1))`. At this default `len(recs) ≤ cap` always, so A-2's over-cap split is unreachable |
| `maxFTPerCycle`                | 1                | Asserted (v1 CL kept ≤1 too)                                                                                                                                                                                                                                          |
| `L2Enable` / `predict_latency` | false / 2        | Multi-cycle configuration; BAC's only coupling to them is the `ready` gate (§4.6). No BAC-local parameter — see BPU v2 §7.1                                                                                                                                           |
| `maxTakenPredPerCycle`         | 1                | Unchanged                                                                                                                                                                                                                                                             |
| `FTQSize`                      | 8                | Sizing relation as v1 §7                                                                                                                                                                                                                                              |
| `BBRowIdxWidth`                | log2(BBRowDepth) | Row idx width; depth from BPU sizing §7                                                                                                                                                                                                                               |
| `MaxThreads`                   | 1                | Per-thread state everywhere                                                                                                                                                                                                                                           |
