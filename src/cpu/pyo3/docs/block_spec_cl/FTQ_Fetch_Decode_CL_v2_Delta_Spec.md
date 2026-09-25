# FTQ / Fetch / Decode — v2 Delta Specification (combined-FT frontend)

> **Status:** Delta spec. **Authoritative for the v2 changes**; the three v1
> specs remain authoritative for everything not listed here.
> **Supersedes (in part):** [FTQ_Block_Spec.md](FTQ_Block_Spec.md),
> [Fetch_Block_Spec.md](Fetch_Block_Spec.md),
> [Decode_Block_Spec.md](Decode_Block_Spec.md)
> **Implements:** [ADR-0047](../superpowers/o3_core/adr/0047-ft-window-btb-combined-ft-prediction.md)
> (+ V2 amendment), [BAC v2 §1.1](BAC_CL_v2_Block_Spec.md),
> [BPU v2 §1.1–§3.3](BPredUnit_CL_v2_Block_Spec.md)
> **Why a delta, not a rewrite:** per plan decision **D10**, these three blocks
> are **edited in place** (not rebuilt like BTB/cPred/BPU/BAC), so their v1
> specs keep describing the bulk of their behaviour. This file states only what
> v2 changes, and is self-contained for those changes.

---

> **Member-set representation (normative, all three blocks).** The set of
> BTB-resident members of a window is carried as a **16-bit mask, one bit per 2B
> window slot, absolutely indexed** — `ftq_slots_valid` on the FTQ entry (this
> spec §1.1), and `ft_bitmap` on the BPU's BB row (BPU v2 §2.1). These are the
> **same integer**; no conversion, packing or re-indexing exists at any boundary.
> Per-slot `inst_size` rides beside it as a separate 2-bit-per-slot field
> (`ftq_slot_size`), because it cannot be implied by a presence bit.

## 0. What changes, and why (one-paragraph orientation)

In v1 the frontend's unit of work is a **one-branch FT**: `is_branch` means "this
FT exits on a branch", the FT's prediction applies to that single exit
instruction, and a branch-less FT inherits the previous branch's `bb_idx` through
FTQ propagation. In v2 an FT is a **combined FT** that may fold up to 16
BTB-resident members, only one of which is the *terminal*; the FT's prediction
facts still live at the FT level, but **interior members must be attachable and
auditable per instruction**, and **every FT — including a branch-less one —
carries its own BB row** (BAC §1.1), because the BPU returns the open row's index
for every FT. Three fields and one semantic flip carry that:
`window_base` + the `slots_valid`/`slot_size` pair on the FTQ entry, and
`is_branch` redefined as "this
FT **ends the BB**" rather than "this FT contains/exits on a branch".

---

## 1. FTQ v2 delta

### 1.1 Entry fields (delta on FTQ §3.1)

Three fields added (`window_base` + the `slots_valid`/`slot_size` pair); one
field's **meaning** changes.

| Field | Width | New/changed | Description |
|---|---|---|---|
| `window_base` | AddrWidth | **NEW** | `align_down(start_pc, FT_SIZE)`. Carried so Fetch needs no `FT_SIZE` and Decode can compute slot indices. |
| `slots_valid` | 16 bits | **NEW** | Member bitmap at 2B granularity of the window, indexed **absolutely**: bit *i* = a BTB-resident member's window slot is `2i` from `window_base`. Under BAC §0.2 that slot MUST become the member's **last-2-byte** slot (so the branch START is `2i − 2` for a 32-bit branch); the model still uses the branch start slot, and the §0.2 migration moves install, key and this slot atomically. **Bit-for-bit identical to the BPU row's `ft_bitmap` (BPU v2 §2.1)** — chosen deliberately so the whole v2 frontend has **one member-set representation and no conversion at any boundary**. Member `i` sets bit `records[i].offset`, which is **absolute**, not the FT-relative index `i`. |
| `slot_size` | 32 bits (2 bits × 16) | **NEW** | Per-slot instruction size for the set bits: field *i* = `0` (2 bytes) or `1` (4 bytes), BPU v2 §1.2's one convention. An **array of per-slot fields**, so it is *not* a bitmap — this is the one place a per-slot value survives, because `inst_size` cannot be implied by the presence bit. |
| `is_branch` | 1 | **MEANING CHANGED** | v1: "the exit instruction is a branch". v2: **"this FT ends the BB"** (BAC §1.1 R1). `is_branch=1` with `branch_taken=0` is **legal and common** — an all-not-taken member set ends the BB at the window edge, with no taken branch at all. |

Unchanged and still required: `start_pc`, `end_pc` (exclusive), `pred_target`
(`0` = no terminal, A-3 sentinel), `branch_taken`, `bb_idx`, `bpu_history_valid`.

**Control-miss fact.** An FT exit that is *predicted taken* but is **not** a
control instruction is a **control miss**: the FT-level prediction is
exit-scoped, so the fact is a single *pre-decode* property of the exit
instruction and needs no separate terminal bit (§2.3).



### 1.2 BB-row stamping (delta on FTQ §4.1 / §3.3)

**v1:** a non-branch FT **inherits** the most recent branch FT's `bb_idx` via
the per-thread `_next_last_anchor_bb_idx` propagation
(.

**v2: the inheritance machinery is DELETED.** Every FT carries the index the BPU
returned for it. `predict_ft` returns `cur_bb_idx` for `count=0` FTs too (BPU
§3.1), so a branch-less FT's `ftq_bb_idx` is **the open BB's row** and needs no
propagation. Consequences:

- `_next_last_anchor_bb_idx` / `_state_last_anchor_bb_idx` and both propagation
  branches are removed.
- The FTQ entry's `bb_idx` is **no longer unique per BB** — a BB's branch-less
  FTs and its ending FT all carry the **same** `bb_idx`. Two things follow:
  1. `get_oldest_bpu_anchor() = head.bb_idx` (FTQ §4.8) is **no longer a
     unique-row anchor** and **must not be used as a squash anchor**. BAC v2
     §1.3 deletes that read. It must **not** be replaced by
     `BPU.cur_bb_idx` either — that is the arena's newest row, and
     `hist_squash_to` frees only rows strictly younger than its anchor, so a
     newest-row anchor releases nothing. Per the 2026-09-25 anchor law each
     squash/resteer carries the row of **its own causing instruction**
     (`bc_bb_idx` / `dec_bpu_bb_idx` / `bac_resteer_req_bb_idx`), validated by
     BAC. The port is now uncalled; the FTQ documents the same retirement
     (FTQ §1.2).
  2. The per-thread `_entries_by_bb_idx` dict keyed on `bb_idx` collides across
     a BB's FTs (last insert wins). **`ftq_get_by_bb_idx` is deleted** (BAC §1.2
     already lists it as removed as v1-dead); nothing in v2 may key an FTQ
     lookup on `bb_idx`.

### 1.3 `clear_head_history` (delta on FTQ §4.5) — **behaviour change, load-bearing**

**v1:** clears `bb_idx` **and** `bpu_history_valid` on the head entry.

**v2:** clears **only `bpu_history_valid`**. `bb_idx` **must not be cleared.**

*Why this is not cosmetic:* in v1, clearing the head's `bb_idx` was benign
because a non-branch FT re-derived its index by inheritance and nothing
downstream re-read the head's field. In v2, **Fetch reads `head.ft_bb_idx` on
every FT to stamp every instruction** (§2.1 below). Clearing it would stamp
`bb_idx = 0` on that FT's instructions, and commit-walk training would then
target row 0 — a silent, systemic wrong-row train. The field is still *carried*
after the clear (it is needed for attach); only its "is this a fresh checkpoint"
role retires, which is what `bpu_history_valid` alone already expresses.

### 1.4 Head re-push — the FTQ re-supplies its head every cycle it is valid

**This is the delta's one behavioural addition to the v1 push protocol, and it
closes a permanent-stall hole.**

**v1's rule (retained for the head-change events):** the FTQ pushes its head to
Fetch on the five **head-change** events — squash, `reset_state`,
`clear_head_history`, `pop_head`, and insert-into-empty-queue.

**The hole.** Those are all *events*. A consumer that drops its cached copy
**after** the one push is never re-supplied: the FTQ holds a perfectly good head
while Fetch's cache is empty, and Fetch parks in `FtqWait` forever. Measured on
the composed frontend: a decode-squash redirect makes Fetch drop the head via its
own (required) pop + `clear_head_history` pair, whereupon

```
cyc | ftq_count ftq_head_valid ftq_head | fetch_cached | Fetch status
  6 |     4        True          0x1004   | 0x1004       | Squashing
  7 |     5        True          0x1004   | None         | FtqWait     <- dropped
  8 |     6        True          0x1004   | None         | FtqWait     <- stuck
  9 |     7        True          0x1004   | None         | FtqWait     <- stuck forever
```

The FTQ is ready and its count is *climbing* (BAC keeps inserting); only the
re-supply is missing.

**The rule (normative).** The FTQ pushes its head whenever it has a valid head to
offer, not only on the head-change events:

```
push if  _pending_push_to_fetch[tid]                 # the five v1 events
      or (_next_head_valid[tid] and _next_ftq_count[tid] > 0)
```

**The push is idempotent**, which is what makes the unconditional form safe:
Fetch caches the entry, and its `ftq_from_method` already **discards**
invalid-head pushes (`head_valid=False` or `head_entry=None`), so a repeat push
of an unchanged head causes no state change on the consumer side.

**The `_next_ftq_count > 0` guard** keeps the push off a genuinely empty FTQ.
**`_next_head_valid`** keeps it off a cleared cache — but note it is legitimately
`False` for one cycle after a **pop**, while `_next_sram_read_pending` refills
the head from the SRAM (the v1 read bubble). A re-push therefore does not fire
during that bubble, and consumers must not treat a single-cycle `False` as an
empty queue. With the guard, the frontend resumes: Fetch leaves `FtqWait` the
cycle the refilled head is available and PC advances (the head is available on the refill cycle, at
c=7 → `Running` at c=8 → PC `0x1008 → 0x1014 → 0x101c`).

### 1.5 Insert-path additions

- `bac_to_ftq` and the regular insert path copy `window_base`, `slots_valid`
  and `slot_size`
  verbatim from `FTQInsertReq`; no derivation, no filtering (BAC pre-filters
  sub-`start_pc` slots — BAC A-1).
- The single pending insert slot (`_pending_bac_insert`) is unchanged: BAC v2
  emits ≤1 FT/cycle structurally (`maxFTPerCycle = 1`).
- `slots[]` is **immutable** after insert (write-once, like the rest of the
  entry). No field of the entry is mutated post-insert except the two
  `clear_head_history` targets — and per §1.3 that is now one.

### 1.5 What is NOT changed

StorageManager list mechanics, peek port (ADR-0017) and its advance handshake,
`read_stall`, pop/squash/reset flows, `get_oldest_bpu_anchor`'s *mechanism*
(only its consumer changes), the FSM (2-state `Invalid`/`Valid`), and the
`end_pc`-exclusive convention.

---

## 2. Fetch v2 delta

### 2.1 Attach (delta on Fetch §3.5 `buildInst`)

Per instruction, two facts are derived and one mark is set:

```
slot      = (pc - window_base) >> 1           # ABSOLUTE window slot, 0..15
is_member = ftq_slots[slot].valid             # this inst starts a BTB-resident branch
is_exit   = (pc + inst_size >= ftq_end_pc)    # this is the FT's last instruction
```

**`is_exit` is a `>=` test, not an equality** (§5.2). It means "this is the
last instruction of this FT", so it is true for the instruction ending exactly on
`end_pc` **and** for one crossing it. The equality form could select no
instruction at all for a terminal-less FT (BAC ends those at the 32B-aligned
window edge, which the instruction stream need not tile), leaving the BB row
unreleased. `>=` and `==` select the same instruction whenever the FT has a
terminal (`end_pc = terminal + inst_size`, contiguous instructions); they differ
**only** for terminal-less FTs — the intended scope.

- **`slot` is the absolute window index**, NOT the FT-relative position. Fetch
  must use `(pc − window_base) >> 1`. This is the same absolute convention BAC
  §1.1 and BPU §2.1 use for the row bitmap's prefix popcount; a transposed
  (FT-relative) index silently mis-attributes members.
- **Mark ① requires `ftq_is_branch`.** In v1 it was `is_exit` alone. The
  conjunction is what keeps a branch-less FT's last instruction from releasing
  the BB row while the BB is still live (`is_branch` means "ends the BB", so an
  all-NT member FT — where the BB really does end — still marks).
- **Broadening `is_exit` to `>=` does not leak the prediction onto the crossing
  instruction.** For a terminal-less FT, `ftq_predicted_taken = 0` and
  `pred_target = 0`, so `pred_taken` and `pred_pc` stay at their fall-through
  values; the prediction-attach rule is unchanged.
- The per-instruction facts attached for interior members are
  `{bb_idx, is_member, slot}`. **The FT-level `pred_target` / `branch_taken`
  apply ONLY to the exit instruction**, unchanged from v1 — interior members
  must not inherit them (the v1 "non-branch instruction wrongly marked
  predicted-taken" behaviour, the exit-scoped prediction).

**No `k_cnt` field is attached.** It is derived at the BPU from the retained row
(BPU v2 §0, BAC §0) — there is no `fd_inst_k_cnt`, no `dr_inst_k_cnt`, no
`ri_inst_k_cnt`, and no ROB field. Confirm by absence.

### 2.2 Stop-and-jump (delta on Fetch §3.1)

Unchanged predicate `pred_target != 0` (A-3's sentinel). **An all-NT ending FT
has `is_branch=1` and `pred_target=0`**, so Fetch does NOT jump at its edge —
it continues to the next FT's `start_pc` (which equals this FT's `end_pc`). That
is the intended fall-through. Note this is the case v1 could not express
(`is_branch=1, pred_target=0`), so any v1-derived assertion that
"`is_branch ⇒ pred_target != 0`" must be retired.

### 2.3 Control-miss check (delta on Fetch §3.3)

**Control-miss trigger (normative):**

```
control miss  ⇔  inst is NOT a control instruction
                 AND the exit instruction of this FT carries pred_taken=1
```

i.e. **"a predicted-taken FT whose exit is not a branch."** The FT-level
prediction is already **exit-scoped**, so the trigger is one *pre-decode* fact
about the exit instruction — no terminal bit is required.

This is the model's **only** `bac_resteer` producer, and it names the exit
instruction's row as the resteer anchor (`fd_inst_bb_idx`; §1.4 of the BAC v2
spec makes that field mandatory).

### 2.4 FT pop (delta on Fetch §3.1)

Unchanged: consume while `pc >= end_pc` with the single-owner `pop_owner_ft`
guard. v2 adds no case — an all-NT FT pops by the same `>=` test once Fetch
walks to the window edge.

### 2.5 PC-below-range arm: the resteer is DELETED, Fetch waits (2026-09-25)

Fetch's lower-bound guard (`pc < ftq_start_pc`) used to pop the head *and* ask
BAC for a resteer to `pc`. Both actions were wrong, and the second is now
forbidden by the anchor law:

- **The resteer was a duplicate.** Measured on `rv64ui-p-add`: the corrective
  reached BAC at cycle 2346 (`type=1 anchor=2 pc=0x80000034 tgt=0x80000038`) and
  this arm fired at 2347 — the same event, already handled. Asking again would
  truncate history a second time.
- **It had no row to name**, which is what the anchor law refuses to paper over.
- **The pop discarded the wrong thing**: the FT BAC was about to build on.

The condition itself is *reachable* — the arm is not dead code, so an
assertion there would have failed the run. What it actually is: Fetch's PC was
redirected **backwards into a region whose FT had already been popped**, while
the squash that did it is still in flight (BAC `Squashing`, so no replacement FT
exists yet). The correct response is to **wait one cycle**:

```
if pc < ftq_head.start_pc:  status <- FtqWait        # no pop, no resteer
```

**Verified:** `o3-block-tests/Fetch` (208 green) including
`TestAssertionANoBBLeftUnmarked::test_rv64ui_p_add_leaves_no_bb_unmarked`, which
is the real-run guard that produced the trace above.

---

## 3. Decode v2 delta

### 3.1 Early mispredict detection (delta on Decode §3.3)

**The rule is unchanged; the input facts change.** v1 Case 1
(`inst.readPredTaken && !inst.isControl`) assumed only the FT exit could carry a
prediction. v2 introduces **predicted-not-taken leading members** as a
first-class state: a member is a BTB-resident branch with its own prediction,
and *more than one member per FT is normal*.

Consequences to state explicitly:

- **A predicted-NOT-taken leading member is not a control miss.** Case 1 must
  fire only when the instruction actually carries a taken prediction — which, per
  §2.1, only the FT's exit instruction can (interior members never inherit the
  FT-level `pred_taken`). So Case 1's predicate is correct *provided* attach
  keeps `pred_taken` exit-scoped.
- **Case 2 (direct branch, target mismatch)** is unchanged and still fires per
  instruction — now including leading members, which v1 could not have. It does
  **not**, however, detect a leading member predicted NT whose actual direction
  is taken: Case 2 is gated

  ```
  if branch_flags.isDirectControl and (
      branch_flags.isUncondControl or inst.fd_inst_pred_taken):
  ```

  and Decode has no direction knowledge for a *conditional* (its operands are
  not read until Execute), so a predicted-NT conditional never enters Case 2.
  An earlier draft of this section claimed the mismatch fires here; it does not.
  What Case 2 *does* cover for members is the unconditional case: an uncond
  direct member in a non-branch FT is always taken, so its actual target
  differs from the fallthrough `pred_pc` and Case 2 resteers. The predicted-NT
  *conditional* member's taken resolution is a **resolve-time** (IEW/commit)
  detection, unchanged from v1.
  **Verified:** L8, `Decode/test_decode_v2_members.py`
  `TestLeadingMemberTakenDetectedByCase2` (both arms pinned).
- **BTB-miss conditionals remain unchanged** (ADR-0015 defer/drop): no Case-3,
  no decode-time row, no `dec_bpu_btb_miss` producer. The former Case-3 block
  returns False and never squashes (in the Case-3 path); v2 keeps that and
  deletes the dead predicate's plumbing (BAC §1.5).

### 3.2 `dec_bpu_*` correction payload

`dec_bpu_bb_idx` is set from `fd_inst_bb_idx` (unchanged).
`k_cnt` is **deleted** from the correction signals (BAC §1.5). The BPU derives it
from the retained row.

### 3.3 What is NOT changed

The preload buffer, decode-to-rename buffer, thread selection, `decodeInsts`
ordering, single-mispredict-per-cycle-per-thread, the squash flows, and the
micro-op / serialization pass-through. Rename / ROB / Dispatch / FUPool / Commit
require **zero change** — the per-instruction fields already carry the whole
contract (verified by the 2026-09-19 A3 proof; **re-verify, do not assume** —
see §5.4).

---

## 4. Timing

| Cycle | FTQ | Fetch | Decode |
|---|---|---|---|
| N | BAC drives `bac_to_ftq` (≤1 FT) | — | — |
| N+1 | entry inserted; head register updated | read head; begin I-cache | — |
| N+2 | — | per inst: `slot=(pc−window_base)>>1`; attach `{bb_idx, is_member}`; mark ① on `is_exit ∧ is_branch`; stop-and-jump on `pred_target≠0` | receives insts next cycle |

Unchanged from v1 §4 of each spec except the two new entry fields riding the
existing path.

---

## 5. Rulings and TDD anchors

Each item: what was checked, against what, and the verdict.

### 5.2 Terminal-less FT ending instruction (ruled)

**Ruling (user):** *for a terminal-less FT, the ending instruction is
the one that ends at the last byte of the FT's aligned address, **or crosses** the
FT aligned end boundary.*

**Normative form.** `is_exit` becomes a **`>=` test, not an equality**:

```
is_exit   = (pc + inst_size >= end_pc)          # the FT's last instruction (§2.1)
```

This is semantically **"this is the last instruction of this FT"** rather than
"this instruction ends exactly on the FT boundary", and it covers all three
shapes: the instruction ending exactly at the edge, the instruction crossing it,
and (below) the mid-window terminal case.

**Why `>=`.** BAC ends a terminal-less FT at the window edge, an address no
instruction is guaranteed to end exactly on; the equality form would then select
**no** instruction at all, so the BB row would never be released.
