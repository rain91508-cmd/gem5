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
> **The slot a bit marks is the member's LAST-2-BYTE granule, not its start**
> (BAC §0.2(1)), so the block that tests a bit and the block that set it agree on
> one address — and an instruction may therefore be marked valid in a window that
> fetched only its trailing half (§0.2(6)). That is why Fetch's attach index is
> derived from the same key (§2.1) rather than from the instruction's start.
> Per-slot `inst_size` rode beside it as a separate 2-bit-per-slot field
> (`ftq_slot_size`) — DELETED by ADR-0051's OQ-2 ruling: nothing downstream read it.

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
`window_base` + the `slots_valid` field on the FTQ entry, and
`is_branch` redefined as "this
FT **ends the BB**" rather than "this FT contains/exits on a branch".

---

## 1. FTQ v2 delta

### 1.1 Entry fields (delta on FTQ §3.1)

Two fields added (`window_base` + `slots_valid`); one
field's **meaning** changes.

| Field | Width | New/changed | Description |
|---|---|---|---|
| `window_base` | AddrWidth | **NEW** | `align_down(start_pc, FT_SIZE)`. Carried so Fetch and Decode can compute slot indices from the stated base. It does **not** remove Fetch's need for `FT_SIZE`: Fetch still aligns to, requests, and sizes by `FT_SIZE` windows (§2.1a; CL `_cfg_fetch_window = FT_SIZE_BYTES`, window-aligned request in `_align_to_buffer`). |
| `slots_valid` | 16 bits | **NEW** | Member bitmap at 2B granularity of the window, indexed **absolutely**: bit *i* = a BTB-resident member's **last-2-byte** granule is at offset `2i` from `window_base` (BAC §0.2(1)), so the member's START is `2i` for a 16-bit branch and `2i − 2` for a 32-bit one. A member can therefore be marked in a window that fetched only its trailing half — BAC §0.2(6) rules which FT owns such an instruction, and §2.1 states Fetch's side of it. **Bit-for-bit identical to the BPU row's `ft_bitmap` (BPU v2 §2.1)** — chosen deliberately so the whole v2 frontend has **one member-set representation and no conversion at any boundary**. Member `i` sets bit `records[i].offset`, which is **absolute**, not the FT-relative index `i`. |
| ~~`slot_size`~~ | — | ~~NEW~~ **DELETED (ADR-0051 OQ-2).** **DELETED by ADR-0051's OQ-2 ruling (2026-10-09).** The field existed because `inst_size` cannot be implied by a presence bit, and it died for the reason §0.2 gives: after §0.2(2) no range endpoint reads a size, after §0.2(1) no key does, and Fetch's attach takes the length from its own pre-decode of the instruction (delta §2.1). The audit that settled it is blunt — the payload was carried by four files and read by none.
| `is_branch` | 1 | **MEANING CHANGED** | v1: "the exit instruction is a branch". v2: **"this FT ends the BB"** (BAC §1.1 R1) — at least one BTB record was hit in the window. It is NOT terminal-ness: `is_branch=1` with `term_kind=NO_TERMINAL` is **legal and common**, an all-not-taken member set that ends the BB at the window edge with no taken branch at all. |
| `term_kind` | 2 | **NEW (ADR-0052 D16)** | How the FT ends, as ONE stated fact: `NO_TERMINAL` (the target runs out at its last granule, nothing predicted taken) or `TAKEN` (the granule at `term_slot` is predicted taken to `pred_target`). It replaces `branch_taken`, which was the same fact in a field named for a branch property and left "which granule is last" to be re-derived from `end_pc` by every consumer. `TAKEN` is legal only with a non-zero `pred_target`: the producer demotes a target-less taken terminal (BPU v2 §1.8 step 4b), and the FTQ counts any entry that arrives with the forbidden pair (`ftq_term_taken_no_target`, want 0). |
| `term_slot` | 4 | **NEW (ADR-0052 D16)** | The FT's LAST granule in **absolute window slots** — the same keying as `slots_valid` and the DynInst's `slot`: `(end_pc - window_base) / 2 - 1`. Both end-of-FT laws put the last granule there (a taken exit at `key + 2`, an all-NT FT at the window edge), so one expression serves both and the assembly never re-derives a position from an address. `-1` = no boundary in view. |

Unchanged and still required: `start_pc`, `end_pc` (exclusive), `pred_target`
(`0` = no terminal, A-3 sentinel), `bb_idx`. Deleted since this table was first
written: `branch_taken` (folded into `term_kind`, ADR-0052 D16) and
`bpu_history_valid` (ADR-0052 D13 ruling 5).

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
     squash carries the row of **its own causing instruction**
     (`bc_bb_idx` / `dec_bpu_bb_idx`), validated by
     BAC — the third name this list used to carry, `bac_resteer_req_bb_idx` from Fetch,
     was deleted with the resteer leg by ADR-0052 D16 #116 (§2.3), so the law stands with
     two sources. The port no longer exists rather than merely standing uncalled; the FTQ
     documents the same retirement (FTQ §1.2).
  2. The per-thread `_entries_by_bb_idx` dict keyed on `bb_idx` collides across
     a BB's FTs (last insert wins). **`ftq_get_by_bb_idx` is deleted** (BAC §1.2
     already lists it as removed as v1-dead); nothing in v2 may key an FTQ
     lookup on `bb_idx`.

### 1.3 `clear_head_history` (delta on FTQ §4.5) — **DELETED (ADR-0052 D13)**

**This section is no longer normative.** `clear_head_history` and the
`bpu_history_valid` bit it cleared are deleted outright (FTQ §4.5,
ADR-0052 D13 ruling 5). There is no `clear_head_history` method, port,
or caller in the CL, and no `bpu_history_valid` field on the FTQ entry.

**What this section used to say, and why it is gone.** v1 cleared
`bb_idx` **and** `bpu_history_valid` on the head entry; an earlier v2
form cleared only `bpu_history_valid`, on the grounds that Fetch
stamped every instruction from the head's `bb_idx` and clearing it
would stamp row 0. That whole mechanism is now moot: the pop is
unconditional, and its only failure case was `bpu_history_valid` —
a bit whose only clearing event was `clear_head_history`, itself
defined as same-cycle with the pop, so a refusal was unreachable by
construction. The surviving law is in FTQ §1.1/§3.1: an entry's
`bb_idx` is **never cleared while it lives**, and (see §1.5 below)
no entry field is mutated post-insert at all.

### 1.4 Head re-push — **DELETED (ADR-0052 D13)**

**This section is no longer normative.** There is no head push protocol
in the implementation: no FTQ head register, no `_head_reg` /
`_head_valid` / `_sram_read_pending`, no `_pending_push_to_fetch`, and
no Fetch head cache or `ftq_from_method` to re-supply. All of those
appear in the CL only in deletion comments (FTQ §1.2, FTQ §4.2).

**What this section used to say, and why it is gone.** v1 pushed the
FTQ head to Fetch on five head-change events (squash, `reset_state`,
`clear_head_history`, `pop_head`, insert-into-empty-queue); this delta
added a re-push "whenever it has a valid head to offer" to close a
hole in which Fetch, having dropped its cached head, parked in
the now-deleted `FtqWait` state forever because no further push arrived. That hole is moot
under D13: Fetch holds no cached head copy to drop, `FtqWait` is
itself deleted (D9.4 ruling 1), and the D11 in-flight-delivery race
was a rule about a copy arriving after the original was destroyed —
with no copy, there is no such race.

**What replaced it (the law today).** The FTQ's one head view is the
StorageManager chain head, presented through the peek cursor
(`ftq_peek_peek` / `ftq_peek_advance` / `ftq_peek_reset`, FTQ §1.2).
Fetch's only head view is the stamp latched into the assembly stage
at fill (Fetch §3.10 / §4.2, ADR-0052 D9.1): the stamp created when
the target was requested travels into the stage with the entry's
bytes. A squash or reset re-seats the peek cursor (never-seated, so
it names the head) rather than re-pushing a head, and the requester
— not a head read — is what raises the next I-cache request for the
presented target (Fetch §3.10, ADR-0052 D15).

### 1.5 Insert-path additions

- `bac_to_ftq` and the regular insert path copy `window_base`, `slots_valid`
  (the `slot_size` field is gone — ADR-0051 OQ-2)
  verbatim from `FTQInsertReq`; no derivation, no filtering (BAC pre-filters
  sub-`start_pc` slots — BAC A-1).
- The single pending insert slot (`_pending_bac_insert`) is unchanged: BAC v2
  emits ≤1 FT/cycle structurally (`maxFTPerCycle = 1`).
- `slots[]` is **immutable** after insert (write-once, like the rest of the
  entry). No field of the entry is mutated post-insert. The
  `clear_head_history` exception that used to follow this sentence is
  deleted with §1.3 (ADR-0052 D13): that clear was the only post-insert
  mutation, and it no longer exists.

### 1.5 What is NOT changed

StorageManager list mechanics, pop/squash/reset flows, `get_oldest_bpu_anchor`'s
*mechanism* (only its consumer changes), the FSM (2-state `Invalid`/`Valid`), and the
`end_pc`-exclusive convention.

**One item in this list stopped being unchanged.** As first written this section also
listed the peek port (ADR-0017) and its advance handshake, and `read_stall`. ADR-0052
D9.2 deleted both: the request cursor is now advanced only by Fetch's requester, and the
storage manager's pop no longer consults it, so there is no stall to report. See Fetch
§3.10 and ADR-0052 D6a/D9.2.

---

## 2. Fetch v2 delta

### 2.1 Attach (delta on Fetch §3.5 `buildInst`)

Per instruction, two facts are derived and one mark is set:

```
key       = pc + inst_size - 2                # the branch's LAST-2-BYTE address (§0.2)
slot      = (key - window_base) >> 1          # ABSOLUTE window slot, 0..15
is_member = ftq_slots[slot].valid             # this inst IS a BTB-resident branch
is_exit   = (key_slot >= term_slot)           # this is the FT's last instruction — a
                                              # POSITION against the stated terminal, not
                                              # an address against ftq_end_pc (ADR-0052 D16)
bb_idx    = the index of the FT that COMPLETED this instruction (§0.2(6))
```

**`slot` is keyed on the same address as the bit it tests.** `ftq_slots[i]` marks the member
whose last-2-byte granule is `2i` (BAC §0.2(1), §1.1), so Fetch must form `key` first; testing
at `pc` reads a slot one position low for **every 32-bit member** and would report a resident
branch as not-resident — the failure the BPU's own `ft_off` note calls out from the other side.

**A member may be completed by the FT that did not fetch its head** — and now in the same cycle. When a
32-bit branch starts in a window's last slot, the FT covering that slot fetched its two leading bytes and
ends at the window edge; the instruction's key is the *next* FT's slot 0, so that FT is also the one whose
window read holds the member's bit (§0.2(5)) and whose `bb_idx` and prediction the instruction carries. Under
ADR-0052 D9.4/D14 the two halves are assembled together: the head is in `AB0`, the tail is in `AB1`, and the
instruction is emitted **in the predecessor's cycle with the successor's facts**, because the key is what the
BTB record, the row and the prediction are indexed by. Nothing is held across the boundary, so the earlier FT
supplies **no ending instruction**: `is_exit` fires only where the instruction is completed. That is sound,
not lucky: mark ① is `is_exit ∧ is_branch`, and the FT that ends a BB is by construction the FT holding its
members (§0.2(8)).

**The FT carry — DELETED (ADR-0052 D9.4, final at D14 rule 1).** The mechanism this section used to describe
was a 2-byte register plus a latch/complete/drop cycle: the predecessor stopped before the instruction, kept
its low halfword, and completed it once the successor became the queue head. It is gone, with
`_hold_ft_carry`/`_complete_ft_carry`/`_carry_due`, and the user's ruling states the replacement as a
constraint on the storage, not an optimization: **"there's no carry buffer, only AB0/AB1"**. A carried
halfword was a third place bytes lived, and the two slots hold everything the walk reads.

**The walk continues at the successor's second granule — because the position was translated, not because a
terminal was obeyed** (restated for ADR-0052 D16, which supersedes D14 rule 4's address form of the same law, and
which in turn supersedes the "two granules past `start_pc`" carry rule). The crossing instruction's key *is* the
successor's first granule, so its four bytes spend that granule and a walk that resumed at the successor's first
granule would decode the tail half of an instruction it had already emitted — the shape that made `memcpy` die in
the functional unit. What the assembly does next is not a special rule attached to the crossing instruction and not a
jump: the emission has **entered** the look-ahead, so the **Assembly pointer** seats on the successor's second
granule, and the end-of-cycle shift **translates** that position by one stage rather than re-seating it. The
straddled instruction is therefore emitted exactly once.

**The successor's terminal is a statement, not a steering input** (D16). This section used to say that when the
emission *spent* the look-ahead's whole target — an address test, `next_pc >= AB1.end_pc` — the successor's own
terminal "applied": jump to its `pred_target` if taken, else to its `end_pc`. That was the ordinary walk's
stop-and-jump reached by a second route, and it is **retired with the first route** (§2.2 below): a terminal says the
target is finished, and the next target in the queue IS the path BAC chose. The positional form of "the emission
spent the look-ahead" survives for one purpose only — saying the look-ahead is finished-with: `term_slot == 0`, the
successor's stated last granule *is* its first. That marks the slot used so the cycle's fill may replace it; it
moves nothing. The old "a carry that is DUE is either completed or stalls the walk; it is never skipped" survives as
the look-ahead's refuse condition: if `AB1`'s stamp does not begin at the key, nothing is emitted and the walk stops
— a WAIT, never a guess and never a mis-attribution.

**The lifetime question has no subject, and the squash law replaced it.** A carry used to have a lifetime to
reason about: it survived a store-to-fetch invalidation and was dropped by a squash (amended 2026-09 and again
2026-10-14 when ADR-0052 D10 removed the store arm entirely, together with ADR 0011's per-committed-store
flush). With no residue there is nothing to drop: the event that destroys fetch-side bytes is a squash, and it
forces **both slots** `E` with their payload (`TestOnlySquashForcesEmpty`), which is a strictly larger
invalidation than the carry's drop was. The three pins this section used to name
(`test_a_squash_drops_the_carry_with_the_path_that_owed_it`,
`test_a_carry_is_dropped_by_an_ft_that_does_not_owe_it`,
`test_a_store_flush_leaves_the_carry_intact` — the last already deleted for having no subject) are replaced by
`test_the_look_ahead_completes_the_crossing_instruction_with_its_own_row` and
`test_an_instruction_overrunning_the_ft_end_waits_for_the_look_ahead`
(`o3-block-tests/Fetch/test_fetch_v2_window.py`, `test_fetch_v2_d14_two_slot_fill.py`).

**The freshness question this block left open closes with it.** Its worry was a store rewriting the two
carried bytes while the carry lived. Without `fence.i` that is permitted (Ziccid promises eventual
visibility, and a 4-byte branch at a 2-mod-4 address straddles two fetch units — the case Ziccid exists to
describe). With `fence.i` it cannot happen, because `fence.i` *is* a squash, and a squash drops the carry
along with the path; the successor is then a freshly formed FT over freshly fetched bytes. #55 (the BTB's
flush port, which has no driver at all) stays open on its own merits.

**Superseded ahead of D9.4.** The carry itself is deleted when the straddling branch assembles from the two
stamped stages in the cycle it is reached (ADR-0052 D3/D4, plan step D9.4); this section then describes a
mechanism that no longer exists.

**`is_exit` is a `>=` test, not an equality** (§5.2). It means "this is the
last instruction of this FT", so it is true for the instruction ending exactly on
`end_pc` **and** for one crossing it. The equality form could select no
instruction at all for a terminal-less FT (BAC ends those at the 32B-aligned
window edge, which the instruction stream need not tile), leaving the BB row
unreleased. `>=` and `==` select the same instruction whenever the FT has a
terminal (whose `end_pc` is `key + 2`, BAC §0.2(2) — contiguous instructions); they differ
**only** for terminal-less FTs — the intended scope. One shape is now expected to select
nothing: a **member-free** FT whose last slot begins a 32-bit instruction has no instruction
satisfying `>=` among the bytes it completed, because the crossing instruction belongs to the next
FT. That is the correct reading of §0.2(5)/(6), not a hole — no BB ends there.

- **`slot` is the absolute window index**, NOT the FT-relative position, and it is derived from
  the **key**: `(pc + inst_size − 2 − window_base) >> 1`. This is the same absolute convention BAC
  §1.1 and BPU §2.1 use for the row bitmap's prefix popcount; a transposed (FT-relative) index
  silently mis-attributes members, and a start-derived one mis-attributes 32-bit members.
- **Mark ① requires `ftq_is_branch`.** In v1 it was `is_exit` alone. The
  conjunction is what keeps a branch-less FT's last instruction from releasing
  the BB row while the BB is still live (`is_branch` means "ends the BB", so an
  all-NT member FT — where the BB really does end — still marks).
- **Broadening `is_exit` to `>=` does not leak the prediction onto the crossing
  instruction.** For a terminal-less FT, `term_kind = NO_TERMINAL` and
  `pred_target = 0`, so `pred_taken` and `pred_pc` stay at their fall-through
  values; the prediction-attach rule is unchanged.
- The per-instruction facts attached for interior members are
  `{bb_idx, is_member, slot}`. **The FT-level `pred_target` / `term_kind`
  apply ONLY to the exit instruction**, unchanged from v1 — interior members
  must not inherit them (the v1 "non-branch instruction wrongly marked
  predicted-taken" behaviour, the exit-scoped prediction). Exit-ness itself is
  `slot >= term_slot` (ADR-0052 D16), the `>=` of §5.2's F-29 ruling restated in
  positions instead of addresses.

**No `k_cnt` field is attached.** It is derived at the BPU from the retained row
(BPU v2 §0, BAC §0) — there is no `fd_inst_k_cnt`, no `dr_inst_k_cnt`, no
`ri_inst_k_cnt`, and no ROB field. Confirm by absence.

### 2.1a The fetch claim, and the geometry that retired the line concept (restated 2026-10-19 for ADR-0052 D7/D9.4/D14)

**An FT's declared byte range is Fetch's entire claim, and the unit of the claim is the window.**
Fetch requests the `FT_SIZE`-aligned window its target starts in, one request per target, and may not
request bytes on the theory that they will be needed later. This is a restriction, not an expansion.
Before ADR-0051 an FT could reach past its window edge into the next line, so its range
*under-described* what Fetch would decode and ADR-0018's peek compensated by covering the last byte the
walk might reach. ADR-0051 made the reach impossible (an FT lies inside one window, BAC §0.2(3)) and
ADR-0052 D1/D7 made the **window** the fetch unit, so the range describes the claim exactly and the
request is uniform: the I-cache always sees a `FT_SIZE` window and stamps nothing, because the byte
count that belongs to the target lives on the FT stamp, not on the response.

**`cfg_cache_blk_size` is not a Fetch concept, and there is exactly one geometry raise.** The
2026-10-10 version of this section argued that `cfg_cache_blk_size >= FT_SIZE` must hold *because* "a
line end is also a window end", and used that coincidence to justify both the end-covering peek and a
should-never-fire tail merge. **That whole argument is void.** A window end is a line end only while
the window is no wider than a line and happens to be line-aligned; the model no longer asks anything of
a line. What remains is one bound in the opposite direction — `FT_SIZE <= cfg_cache_blk_size`, because
a cache will not hand over more than a line — raised at construction, binding at
`MaxWidth <= 16` for a 64 B line, with `FT_SIZE = next_pow2(MaxWidth * 4)` derived from the dispatch
width (ADR-0052 D7). Two stages readable at once give a span of `2 * FT_SIZE`, which the derivation
already covers, so no second bound exists and the earlier `MaxWidth <= 15` figure double-counted the
bytes a single delivery must supply.

**Two consequences the old section drew, and where they actually stand.**

1. *The two peek rules select the same line* — moot rather than true. The peek never selects a line:
   the request names `window(peek_start_pc)`, the start form, and it is the **presentation** that
   decides whether a request is raised at all (ADR-0052 D15). Selecting by the FT's last claimed byte
   would be a second, address-derived coverage test, which is precisely the signature law D15 deleted
   after measuring it wrong 3/3, 12/12 and 53/53 times.
2. *No instruction an FT claims can cross a line, so the tail-merge arm is unreachable* — the arm is
   **gone**, not unreachable. `_prepare_merge`, the merge register, the line rotation and the 2-byte FT
   carry are all deleted (I4.1/I4/D14), and the crossing instruction is assembled in one cycle from
   `AB0`'s head half and `AB1`'s tail half under the successor's stamp (§2.1). So the sentence "a
   4-byte instruction crossing a line end crosses a window end, therefore it belongs to the successor"
   is still the reason a line cannot split an instruction — but there is no longer any line-shaped code
   path left to be dead about.

**The fault-attribution reason the arm was kept alive is closed by ruling, not by re-homing.**
This section used to defer the deletion because ADR-0018 attributed a fetch fault to the *line* an
instruction straddled into, and the arm was the only place that attribution could be made. The user
ruled it instead at the **window** (#87, 2026-10-12): a fault is a property of the faulted window the
walk reaches, a faulted line yields two faulted windows, and the trap fires at the first one the walk
reaches — which is why `mcause` 12 vs 2 no longer depends on a stitch. ADR-0018 carries the
supersession. **What the ruling does not supply is evidence:** the named gate for the
straddle-into-unmapped-region case, `rv64uc-v-rvc`, still fails pre-existing (#90, `exit=5` @30707) and
`-v-` is not run locally, so #90 stays open on its own merits and this section states the law without
claiming the gate read it.

### 2.2 The terminal is a stated position; Fetch steers with nothing (delta on Fetch §3.1)

**Retired: the stop-and-jump.** This section used to state the rule as Fetch's predicate — `pred_target != 0` at the
target's edge means jump there. **No row of that form survives** (ADR-0052 D16, 2026-10-21): a predecode stage that
computes no program counter has nothing to jump with, and the jump was never needed. A fetch target's terminal says
the target is **finished**; the next target in the queue IS the path the predictor chose, because BAC moved its own
front when it predicted taken. Where the path is wrong, Decode says so (§2.3).

**What the stated facts are for.** `term_kind`/`term_slot` are the terminal in the producer's own vocabulary — a kind
(`TAKEN` / `NO_TERMINAL`) and a position in the absolute window frame — and they travel to the DynInst, where they
scope the prediction to the exit instruction (Fetch §1.4/§3.5, §2.1 above). The equivalence this section drew between
`pred_target != 0` and `term_kind == TAKEN` still holds as a statement about the **producer** (A-3's sentinel; the two
are equal because a taken terminal with no target is demoted at the producer, counted
`ftq_term_taken_no_target`, want-0), but nothing consumes it as a Fetch decision any more, and `pred_target` is now
purely instruction payload.

**An all-not-taken ending FT still has `is_branch=1` and `pred_target=0`.** It ends at its terminal slot with kind
`NO_TERMINAL`, and the queue's next target is simply the next target — the intended fall-through. Note this is the
case v1 could not express (`is_branch=1, pred_target=0`), so any v1-derived assertion that
"`is_branch ⇒ pred_target != 0`" must be retired, and so must any assertion that `is_branch` is terminal-ness: it
means "a BTB record was hit in this window" (CONTEXT.md **Terminal**).

### 2.3 Control-miss check (delta on Decode §3.3 Case 1 — was Fetch §3.3)

**Control-miss trigger (normative):**

```
control miss  ⇔  inst is NOT a control instruction
                 AND the exit instruction of this FT carries pred_taken=1
```

i.e. **"a predicted-taken FT whose exit is not a branch."** The FT-level
prediction is already **exit-scoped**, so the trigger is one *pre-decode* fact
about the exit instruction — no terminal bit is required.

**Who owns it (ADR-0052 D16, 2026-10-21).** This section called Fetch's pre-decode the model's **only**
`bac_resteer` producer. That producer no longer exists: Fetch raises no resteer at all (Fetch §1.7/§3.4/§3.7), and
the check lives where the full decode does — Decode's Case 1, which compares exactly this pair of facts and resolves
it as a squash anchored on the causing instruction with `is_branch_mispredict=False`, so the BPU is not trained. The
**trigger is unchanged**; only the owner moved, and the row it names as its anchor (`fd_inst_bb_idx`, mandatory under
BAC §1.4's anchor law) is the same row on either side of the transfer. BAC's leftover input is
gone with it: task #116 (2026-10-22) deleted the rest of the leg end to end — BAC's
`bac_resteer_from_fetch` input, its resteer buffer, the tick's consume leg and the ack pulse,
Fetch's receiving half, and the `o3/interfaces/fetch_bac_ifc.py` module (BAC §1.4).

### 2.4 FT pop (delta on Fetch §2.6 — was "consume while `pc >= end_pc`")

**Rewritten by ADR-0052 D13/D14/D16.** The rule this section stated — the queue position is freed as Fetch consumes a
target past `pc >= end_pc`, under a single-owner `pop_owner_ft` guard — is gone in all three of its parts. The pop
belongs to the **fill**: freeing the ledger entry and releasing the queue's head position are one act, in one cycle,
at the moment the target's bytes and stamp move into a stage, whichever stage it is (Fetch §2.6, D13 ruling 3, D14
rule 3). Consumption marks the slot used and touches the queue never again. There is no `pop_owner_ft` guard because
there is no consumption-time pop left to arbitrate, and there is no `pc >= end_pc` test because the walk stops at the
target's **stated terminal position**, not at an address (D16). An all-not-taken target pops by the same fill as any
other; its terminal slot is the window's last granule, which is the position the old edge test derived from `end_pc`.

### 2.5 PC-below-range arm: deleted as a state, replaced by the fault seal (2026-09-25 → ADR-0052 D16/D17)

Fetch's lower-bound guard (`pc < ftq_start_pc`) used to pop the head *and* ask
BAC for a resteer to `pc`. Both actions were wrong; the second is now deleted outright
with the leg (ADR-0052 D16 #116, BAC §1.4) and was already forbidden by the anchor law:

- **The resteer was a duplicate.** Measured on `rv64ui-p-add`: the corrective
  reached BAC at cycle 2346 (`type=1 anchor=2 pc=0x80000034 tgt=0x80000038`) and
  this arm fired at 2347 — the same event, already handled. Asking again would
  truncate history a second time.
- **It had no row to name**, which is what the anchor law refuses to paper over.
- **The pop discarded the wrong thing**: the FT BAC was about to build on.

**What replaced the 2026-09-25 ruling's "Fetch waits".** This section's answer was to park the thread in `FtqWait`
for a cycle — a state that ADR-0052 D9.4/D13 had already deleted (a cycle that cannot proceed writes **no status**,
§Fetch 3.1/6.1), and an address comparison that ADR-0052 D16 deletes outright: the guard asked whether a PC had
reached a staged range, and under the pointer law the assembly's position cannot be below the stage it names, so the
condition is no longer statable rather than merely unfired. The counter that watched it, `pc_below_stage`, is deleted
rather than retired at 0.

But the arm had a second, unnoticed job, and deleting it was not free. The stall was reached on seven `-p-` tests for
3,402 cycles in total (983 `rv64ud-p-move`, 886 `rv64ui-p-ma_data`, 749 `ld_st`, 573 `st_ld`, 139 `xperm8`, 27
`bset`, 23 `bclr`) — and **every one of those occurrences followed a synchronous fetch fault DynInst**: surfacing
the fault marks the slot used but moves no position, so the end-of-cycle shift brings the SUCCESSOR window into the
assembled stage, a window that very often carries the same instruction-page fault. With the address guard gone, the
pointer would simply be seated on that stale successor and the walk would emit a fresh fault DynInst per window per
cycle — wrong-path exceptions younger than the fault already in the stream, which is exactly what a synchronous
exception must not permit. Decode's continuity check is not the catcher, because its correct redirect lands inside
the faulted window.

**The law that replaces it is the fault seal (ADR-0052 D17).** A synchronous fetch fault DynInst is an exit: the
cycle that surfaces or delivers one seals the thread, the assembly does not run while sealed, and only a squash
un-seals. It is counted `fetch_fault_seal_cycles`, and it is **not a want-0 number** — it is the same stall with a
rule behind it instead of an accident in front of it, and the substitution is cycle-for-cycle exact against the
figures above (983 on `rv64ud-p-move`, 886 on `rv64ui-p-ma_data`). The seal is deliberately **not** the
`TrapPending` status, which the priority chain releases the very next cycle; and the delivery of a held fault is not
blocked by the seal, or the fault it waits for would never arrive. See Fetch §3.9.

The wait this section described as one cycle is now bounded only by the trap the fault provokes, and that is the
honest description of the change. The ~980-cycle starvation on tests that then **pass** is filed as a separate
defect: a fault DynInst's path to a trap is not what re-anchors the front end promptly.

**Verified:** `o3-block-tests/Fetch` (208 green at the time of the 2026-09-25 ruling) including
`TestAssertionANoBBLeftUnmarked::test_rv64ui_p_add_leaves_no_bb_unmarked`, which is the real-run guard that produced
the trace above. The seal's own anchors are the `fetch_fault_seal_cycles` reading and the fault-seal tests shipped
with D17.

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
| N+1 | entry inserted; presented via the peek cursor (no head register) | requester presents the target: allocate a ledger entry, raise the I-cache request, and consume the presentation in one cycle (Fetch §3.10, ADR-0052 D15) — no head read | — |
| N+2 | — | per inst: `slot=(pc+inst_size−2−window_base)>>1` (key slot, §2.1); attach `{bb_idx, is_member}`; mark ① on `is_exit ∧ is_branch`; the exit carries the target's stated terminal (`term_kind`/`term_slot`) and **nothing else happens at the edge** — no jump, because assembly steers with no address (§2.2, ADR-0052 D16) | receives insts next cycle |

Unchanged from v1 §4 of each spec except the two new entry fields riding the
existing path.

---

## 5. Rulings and TDD anchors

Each item: what was checked, against what, and the verdict.

### 5.2 `is_exit` — positional (ruled G3)

**Normative form (G3, DECIDED 2026-10-29).** `is_exit` is a **position**
test against the producer-stated terminal, not an address test against
`end_pc` — the same definition delta §2.1 already states:

```
key_slot  = (pc + inst_size - 2 - window_base) >> 1   # slot of the
                                                      # instruction's LAST-2-BYTE
                                                      # key (§2.1, BAC §0.2(1))
is_exit   = (key_slot >= term_slot)                   # this is the FT's last
                                                      # instruction
```

`is_exit` is evaluated only for instructions the FT **completes** (§2.1).
`term_slot` is the FT's stated last granule in absolute window slots: a
taken exit's key slot (BAC forms the end as `key + 2`, §0.2(2)), or the
window's last granule for a terminal-less FT.

**Why `>=`, not `==`.** BAC ends a terminal-less FT at the window edge,
a position the instruction stream need not tile exactly; the equality
form would then select **no** instruction at all, so the BB row would
never be released. `>=` and `==` select the same instruction whenever
the FT has a taken terminal; they differ only for terminal-less FTs —
the intended scope. One shape still legitimately selects nothing: a
**member-free** FT whose last slot begins a 32-bit instruction has no
completed instruction satisfying `>=`, because under §0.2(5)/(6) the
crossing instruction belongs to (and is completed by) the next FT, not
this one. That is the correct reading of §0.2(5)/(6), not a hole — no
BB ends there.

**Gate (G1 consequence).** The CL today writes the guard as
`is_exit = stamp_term_slot >= 0 and slot >= stamp_term_slot`
(`per_thread_fetch_cl.py:2434`, `build_inst`). Under G1 (delete the
`-1` sentinel, keep `term_slot` at 4 bits) that `>= 0` guard is
retired: a DynInst with no FT boundary in view carries
`term_kind=NO_TERMINAL` with an **inert** `term_slot`, and that
pairing — not a `-1` value — is what suppresses `is_exit`; the
comparison is not run against an inert slot. Note the pairing, not
`term_kind` alone, is the gate: a genuine terminal-less FT also
carries `term_kind=NO_TERMINAL`, but with a real `term_slot` (the
window's last granule), and it **does** select an exit at
`key_slot >= term_slot`. The G1 sentinel-deletion edit itself (spec
tables, CL defaults/guards) is a separate step and has not been made
here; this section states the gate in `term_kind` terms so that edit
has a stated target.

**Superseded — not normative.** §5.2's former normative form,
`is_exit = (pc + inst_size >= end_pc)`, is **rejected under G3** and
must not be used as a live definition. It selects the crossing
instruction as this FT's exit, contradicting §0.2(6) ownership (the
crossing instruction belongs to the FT holding its last-2-byte
granule — the next FT) and §2.1's positional definition. Its one
surviving intent — that a terminal-less FT must still release its BB
row — is carried by the `>=` positional form above, not by the
address form. The earlier F-29 ruling's `>=` (not equality) survives
in that positional restatement; its address phrasing does not.
