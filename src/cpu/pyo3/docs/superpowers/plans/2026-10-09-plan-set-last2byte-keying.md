# Plan-set: last-2-byte keying as the base of BAC (2026-10-09)

**Status: WP0 (spec resync) LANDED 2026-10-09, with ADR-0051 and a doc-scan guard.
WP1 (BPU/BAC re-keying) is next and is the first code package. OQ-1 and OQ-3 are closed (§6);
OQ-2 (field deletion) and OQ-4 (deferral timing) remain and are not blocking.**

**Governance.** The last-2-byte keying scheme is the base of how BAC works. Any change to
it — the identifier, the slot an record occupies, the FT membership law, or the Fetch/Decode
carry — requires the user's audit. It is not a local parameter of the BTB, the counter table
or the fetch geometry, and it must not be amended as a side effect of a package that touches
one of them. This document is the single place the scheme is stated as a whole; the block
specs state each consequence at its own boundary and cite back here.

**Ruling of record (2026-10-09).** FTs are fetch ranges for raw bytes, an FT may start
mid-instruction, and a branch belongs to the FT that contains its **key**. This supersedes
the "instruction crossing the FT's aligned end boundary is *that* FT's ending instruction"
ruling in `FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` §5.2, and it completes `BAC_CL_v2_Block_Spec.md`
§0.2, which stated the addressing convention but left the FT boundary and the Fetch/Decode
consequences unstated.

---

## 1. The scheme, stated once

**S1 — Identifier.** A branch is identified by the low address of its last 2 bytes:
`l2b(pc, inst_size) = (pc + sz − 1) & ~1 = pc + sz − 2` (both sizes). Injective over any real
instruction stream: for a 32-bit branch `l2b = pc + 2` lies *inside* that instruction, so it is
never another instruction's start. Measured 0 aliases in 44,659 branch records across 395
`riscv-tests` dumps.

**S2 — Placement.** A BTB record occupies the window slot of its **key**:
`offset = (l2b − window_base) >> 1`, `l2b = window_base + 2*offset`. `pc` is not stored. Start
recovery, where a consumer needs it, is `pc = l2b − (sz − 2)` — and WP0 amends §0.2's "nowhere in
the frontend" clause, which is false as written: the correct scope is **nowhere in BAC**, because
Decode must produce the start address as `fd_inst_pc`, and it recovers it from the instruction
bytes, never from a BTB field.

**S3 — Ranges need no size.** An FT's exclusive end is `l2b + 2 = window_base + 2*offset + 2`
for every branch class and both sizes; the not-taken successor and the RAS return address are
the same expression. `l2b + 2` is always an instruction boundary. A window edge is not.

**S4 — Membership.** An FT is a fetch range for raw bytes, at most `FT_SIZE` = 16 two-byte
slots, starting where the previous FT ended (`l2b + 2`) or at a resteer target. Its members are
exactly the branches with `l2b ∈ [start_pc, window_base + FT_SIZE)`. One window read names all
of them — this is the property that makes the read complete and that retires the "17th cell"
question entirely.

**S5 — The overhang lives at the start, not the end.** A 32-bit branch in a window's last slot
has its key in the next window, so the previous FT falls through the whole window and the next
FT **begins on that branch's tail bytes** and predicts it as its own terminal. Fetch keeps the
low half, continues with the next FT, decodes the completed instruction, assigns its **start**
byte as `fd_inst_pc`, and marks it with the **key-owning FT's `bb_idx`** so the resolve names
the row that predicted it. BAC owns none of this: it never needs an instruction's size to
produce a range, and it never sees a half-instruction.

**S6 — Cost, stated before implementing it.** One straddling-branch prediction costs one extra
FT (a tail FT whose entire content is 2 bytes), one extra predict access, and one read of a row
its successor reads again; and predecode cannot emit that instruction until the next FT's bytes
arrive. Static population of the class: 73 conditional branches over 395 dumps whose key leaves
its own window, 16 dumps with at least one, 3 in `memcpy` — one of them (`0x8000227e`) inside the
byte-copy inner loop, which is why armed `memcpy` is the non-vacuity case.

---

**S7 — What the scheme does *not* change: the row's member vectors.** Invariant I-A is recorded
as "BB = its leading branch-less FTs + exactly one ending FT" (BPU §2.1 `:501`), and *branch-less*
there means **no BTB-resident members** — an FT whose member set is non-empty ends its BB even
when every member is predicted not-taken (BAC §0 `:31–38`). I-A is therefore a consequence of
*termination*, not of placement: a BB never has members in two FTs under either convention, so
§3.1 step 6 keeps writing `ft_bitmap` and `sat_bitmap` by full-vector overwrite and I-E's
fresh-row argument is untouched. A straddling branch is simply slot 0 of the FT that ends its BB,
and its `k_cnt` is `popcount(bitmap[0:0]) = 0` — the same value it has today, because it is that
BB's only member either way. (This is the closure of the question this plan first raised as OQ-1;
see §6.)

## 2. Audit result: is it clearly specified?

**No — the addressing half is clear and the boundary half does not exist, and nine normative
statements in three specs still describe the start-slot model as the law.**

### 2.1 Clear

`BAC_CL_v2_Block_Spec.md` §0.2 (lines 95–142, "normative; user ruling 2026-09-22") states S1,
S2, S3, the key law and the row-bitmap consequence, each with its reason, plus an explicit
non-goal (pool-slot capacity is separate). §0.2's "why this matters" paragraph is the correct
argument: BAC has no instruction-byte access, so the record's slot must state the branch's
*end* or BAC cannot compute an FT boundary at all. As a naming/placement ruling it is
sufficient.

### 2.2 Specified as a pending migration, not as operating law

A reader cannot tell from the specs whether §0.2 is in force:

| Ref | Text | Effect |
|---|---|---|
| BPU v2 `:123–124` | "BAC §0.2 rules it **MUST become** the LAST-2-BYTE slot … must move **together** (§0.2's atomic migration)" | aspirational; also a stray `; ;` typo |
| BPU v2 `:239` | "Where a slot is **already** last-2-byte addressed (BAC §0.2), the key is that slot directly" | conditional, implies it is not |
| BPU v2 `:596–602` | "**MIGRATION (BAC §0.2)** … **Do NOT make that substitution while `offset` is still the start slot**" | forbids the very substitution this plan performs |
| FTQ delta `:53` | "**the model still uses the branch start slot**, and the §0.2 migration moves install, key and this slot atomically" | says the model is elsewhere |

### 2.3 Contradicted by text that looks equally normative and cites nothing

| Ref | Contradiction with §0.2 |
|---|---|
| BAC §1.1 `:159` | `ftq_slots_valid`: "bit *i* = a BTB-resident member **starts** at byte offset `2i`" and "`offset = (pc − window_base) >> 1`" — start-slot, 60 lines after §0.2 says the bit position is the last-2-byte slot |
| BAC §3.3 `:454`, `:458` | `end_pc = recs[term].pc + size(recs[term])` — §0.2 consequence 2 says the end is computed "never from `inst_size`" |
| BAC §0 `:31` | `is_exit = pc + inst_size >= end_pc` "identifies the instruction at the FT's exclusive end" — true, but the FT end it names is the start-derived one |
| BAC A-1 `:644` | "BAC pre-filters **slots** below `start_pc`" — the filter is on the key, and its equality case changes meaning (it becomes the straddle, not a false member) |
| BAC `:43–45` | `ft_off = (pc − row.ft_wbase) >> 1`, `k_cnt = popcount(ft_bitmap[0:ft_off])` — start-slot index into an end-slot bitmap |
| BPU §1.1 `:100` | "each record's `offset` is the **absolute** window slot **(BAC §1.1)**" — cites the contradicting row, not §0.2 |
| BPU §1.6.2 `:237` | the window read is "every 2-byte slot in the **window range**" — the range's meaning (head slots vs key slots) is never defined in this section |
| FTQ delta §2.1 `:188–190`, `:202–205` | Fetch's attach law: `slot = (pc − window_base) >> 1`, `is_member` = "this inst **starts** a BTB-resident branch", and an argument that absolute-start indexing is *required* by the row bitmap's prefix popcount |
| FTQ delta §5.2 `:360–375` | **user ruling** that the instruction **crossing** the FT's aligned end boundary is *that* FT's ending instruction — the exact opposite attribution from S5 |

### 2.4 Absent from every spec

S4 (membership law), S5 (the two-fetch carry, `fd_inst_pc` from the bytes, `bb_idx` attribution
to the key-owning FT), S6 (the cost), the census columns that measure it, and ADR-0018's
relationship to the same 2 bytes (its `end_pc`-is-the-true-last-byte machinery becomes one
case — the line edge — of a single carry rule). Also absent: any statement that the scheme is
the base of BAC and requires the user's audit to change.

---

## 3. Work packages

Each is landable and gated on its own; WP0 precedes all code because the contradictions in §2.3
are the reason a re-keying attempt would be half-done.

**WP0 — spec resync (no code).** Make §0.2 the operating law and finish it.
- BAC §0.2: add S4/S5/S6; amend the "nowhere in the frontend" clause to "nowhere in BAC;
  Decode recovers the start from the instruction bytes"; add the governance line.
- BAC §1.1 `:159`, §3.3 `:454`/`:458`, A-1 `:644`, §0 `:43–45`: rewrite to the key form and cite
  §0.2 rather than restating it.
- BPU `:123–124` (fix the typo too), `:239`, `:596–602`, §1.1 `:100`, §1.6.2 `:237`: replace
  "MUST become / MIGRATION / do not substitute" with the law, and define the window read's range
  as key slots.
- FTQ delta `:20–24`, `:53`, `:188–190`, `:202–205`: key-slot attach, and **supersede §5.2**
  explicitly — keep its `>=` `is_exit` form (it still releases the BB row for terminal-less FTs)
  but move the attribution to the key-owning FT, with the reason recorded.
- New ADR `0051-last2byte-keying-ft-boundaries.md`: the ruling, what it supersedes (delta §5.2,
  and ADR-0018's machinery as a deferred consequence), and the S6 cost as measured-expected.

*Exit:* one definition of slot/`pc`/end/membership across the four documents, zero "the model
still uses the start slot" sentences, and every local restatement replaced by a citation.

**LANDED 2026-10-09, and the exit criterion is a test rather than a claim.**
`o3-block-tests/BPredUnitV2/test_spec_last2byte_keying.py` scans the three v2 frontend specs for
start-slot arithmetic and pending-migration language, and asserts the clauses of the new law are
present where a reader of that block would look. Measured with it:

```
$ cd src/cpu/pyo3/pymtl3/o3-block-tests/BPredUnitV2 && ../../../venv/bin/python -m pytest \
      test_spec_last2byte_keying.py -q
21 passed, 1 warning in 0.75s

# the same forbidden-phrase scan applied to the pre-WP0 text (git show HEAD:<file>):
BAC_CL_v2_Block_Spec.md            5 forbidden instances
BPredUnit_CL_v2_Block_Spec.md      3
FTQ_Fetch_Decode_CL_v2_Delta_Spec.md  2
working tree                       0
```

**10 phrase instances at HEAD ↔ the nine statements in §2.3's table** (two of the three BPU
instances are one statement: `:596` and `:601` are the two halves of the same migration comment).
The guard is therefore non-vacuous by measurement and not by argument — which is the property that
matters here, because a doc-scan that can only pass proves nothing. One correction found by writing
it: the first draft's `"MIGRATION (BAC §0.2)"` pattern could never match, because `§` survives
normalization while the pattern dropped it; the pattern is now `MIGRATION (BAC`, and it scores the
HEAD hit it was supposed to catch.

**WP1 — re-keying inside BPU/BAC** (the items audited in §2.3, in code).
1. BTB record `offset` → key slot; §1.2's derived `pc` → derived `l2b`.
   **The install path is one address pair, and it is `btb_bank_v2_cl.py`:** the row is
   `_win_index(_align_down(inst.pc))` / `_win_tag(_align_down(inst.pc))` (`:952-953`) and the slot is
   `_cell_off(inst.pc)` (`:956-964`, consumed at `:994` and by the admission/eviction arithmetic).
   Both derive from the **start** today, so item 1 is: form `l2b(inst.pc, inst.inst_size)` once at
   the top of the install path and feed *that* to `_align_down` **and** `_cell_off`.
   **The half-migration hazard is silent, not loud.** `_cell_need` (`:986-1000`) contains
   `if off >= s._cfg_slots: return 0` with the comment "a record outside the window (offset >=
   cfg_slots) costs nothing because it is never written at all". If `_cell_off` moves to the key and
   `_align_down` does not, a straddling branch computes slot 16 and **that guard drops the install
   without any error** — a lost BTB entry, not an exception. The guard is unreachable today precisely
   because both halves use the same base. So WP1 must (i) change both together, and (ii) convert that
   `return 0` into an assertion, because after the re-keying a value of 16 means a caller forgot to
   convert, not an out-of-range record. A pin on the pair (`row(pc) == row(l2b(pc, sz))` and
   `off(pc, sz) < cfg_slots` for both sizes at every slot) is what makes a future half-migration
   fail loudly.
2. Range arithmetic: the four `pc + _size_bytes(inst_size)` sites (`bpred_unit_v2_cl.py:2090`,
   `:2607`, `:3214`, `bac_v2_cl.py:1275`) become `l2b + 2`.
3. Key derivation: `_last2byte_key(wbase + 2*offset, inst_size)` (`:2547`, `:3156`) is deleted —
   the slot *is* the key.
4. FT filter (`bac_v2_cl.py:1215`, `bpred_unit_v2_cl.py:3144`) — **the expression does not change**;
   `wbase + 2*offset >= start_pc` already compares the slot address, and item 1 changes what that
   address *is*. What changes behaviorally is the equality case: it becomes a real member (the branch
   straddling into this window) instead of the false member the filter was written to exclude.
5. Slot vectors — `ft_bitmap`/`slots_valid`, `slot_dir`, `sat_mask`, `terminal_slot`, `ft_off`,
   the `k` histogram — become key-slot indexed, together on the L1 and L2 legs. **These follow from
   item 1 alone:** each is already indexed by `record.offset`, so changing what a slot *is* moves all
   of them at once, which is the reason they are one package and not five.
6. **RESCOPED out of WP1 (2026-10-09).** `taken_mask`/`sat_mask` are indexed by *member-list
   position*, and `_slot_dir_of` bridges that to the *slot* position the L2 leg reads. The ruling is
   about **which slot a bit names** (item 5), not about which of these two index spaces a mask is
   keyed in, and that duality survives the re-keying unchanged. Folding it in would turn WP1's diff
   into a contract change on `batch_lookup_req`/`window_at` with no stake in placement — the same
   mixing of two decisions that produced the nine contradictions WP0 removed. File separately after
   WP2.
7. `inst_size` leaves the BTB record once 2–3 land (it survives only in the resolve's incoming
   message, which already computes `l2b` at `:4287`).
8. §3.9's triple becomes `(terminal key slot, l2b+2, target)`.

*Exit:* block tests green with `cfg_l2_enable` both dark and armed; no `IndexError` on armed
`memcpy` (this is where **#81 closes as a consequence**, not as a patch); the 16-slot counter
window read provably covers every member of its FT.

**WP1 status 2026-10-09: production change landed, BTB-level tests green, composed gate
blocked on WP2 by measurement, not by guess.** Landed: the contract owns `last2byte_key` /
`start_from_key` (one definition for BTB, BPU and both engines; gshare's public
`last2byte_key` now delegates); `BTBUpdateReqV2.pc` and `BTBInstallV2.pc` are renamed **`key`**,
converted once at each producer and never re-derived inside the array, so the ROW and the SLOT
cannot come from different addresses; `_cell_off` is `_slot_of_key` and its
`off >= cfg_slots -> return 0` silent drop is an assertion (that guard was unreachable only
because both halves shared a base — a half-migration would have lost records silently);
`_end_pc_of`, the vet leg's `end_pc`, both RAS pushes and BAC's FT end are `key + 2` with
`_size_bytes` deleted from the BPU and BAC; the vet leg selects by the record's own slot with an
assertion where #81's `IndexError` was; `_member_ft_off`/`kcnt_of` take the key; `inst_size` has
no consumer left in range arithmetic.

Verified, with commands in `docs/status.md`: `rv64ui-p-add` (0 straddling branch records) runs
dark to **HALTED=True EXIT=1 CYCLES=2456** — the pre-change number; `test_btb_v2_cl.py`
(45 passed), `test_btb_v2_ports.py`, `test_ifc_btb_v2.py` (10), `test_bpu_v2_btb_install.py` and
`test_bpred_unit_v2_cl.py` (81) are green after restating their fixtures to the law. **memcpy
dark and armed now stop at `0x8000277e`** — its first executed straddling branch, one of the
three found statically — on the forward-progress assertion: the branch's head is fetched by one
FT and predicted by the next, so the DynInst carries the fetching FT's (absent) prediction and
mispredicts forever. **That is WP2's attribution and carry, arriving exactly where the plan said
it would**; WP1 is therefore not independently gateable on a program containing a straddle, and
the `-p-` sweep cannot pass until WP2 lands. Remaining fixtures in `test_bpu_v5/v6/v7/v8*` are
the same pc-versus-key restatement class.

**WP1 tests LANDED 2026-10-09 — and the fixtures were the last place the two conventions
coexisted.** `BPredUnitV2` went 42 failures → **560 passed / 1 xfailed** in one session, `BACV2`
**108 passed**, `FrontEnd` **19 passed**. Every one of the 42 was the same arithmetic at a different
site: a helper holding a record's **slot address** and running it through `last2byte_key` a second
time, so the array armed the member one slot **above** the `mk_rec` payload beside it. Fixed by naming
the two things what §0.2(1) calls them — v6/v7 now export `KEY_*` (the slot address, for arming and for
the counter hash) *and* `PC_*` (the start, for a resolve or corrective), v8c gained `KEY = wbase +
2*SLOT` with `PC = KEY - 2`, and the three shared installers (`arm_records`,
`_arm_scripted_window`, `FrontendV2Driver.install_member`) take a **key** through a new
`install_at_key`/`BTBUpdateReqV2(key=…)` path instead of inventing a length. No pin was relaxed: two
were *restated because the ruling changed what they can mean*, and one passed vacuously until it was
re-paired.

Two consequences belong in the record, not only in the diff:

1. **§3.9's triple has no independent `end_pc` producer any more.** With `end = key + 2` for both
   sizes and no length stored, two arrays that agree on the terminal slot cannot disagree about the FT
   end. `test_the_shape_reason_names_end_pc_too` (which built a `retry_shape` out of exactly that
   disagreement) is now `test_end_pc_cannot_differ_where_the_terminal_slot_agrees` and asserts **0**.
   `end_pc` stays in the triple because Fetch needs the FT's end; if a future package lets the stages
   end the same FT differently, that pin is the one that must change, together with the claim that the
   triple subsumes every trigger.
2. **The residency conjunct was untested, not true.** `test_a_stably_not_taken_member_pulls_its_counter_down`
   reached `_do_resolve` with `arms = taken = False`, so the *only* thing that could train it was
   `_btb_resident` — the predicate the inbound-conversion audit had just keyed. With the fixture's
   mispaired slot it failed, which is the first time this session a pin measured the fix rather than
   working around it. The taken leg could never have caught it: `arms` bypasses residency entirely.

**WP2 leg 1 LANDED (the attach index).** `per_thread_fetch_cl.py` now computes
`slot = (key_from_bytes(pc, bytes) - window_base) >> 1`, the delta §2.1 law, with the raw-byte producer
added to the contract beside the enum one so the two conversions sit next to each other and the
no-chaining rule stays visible. Before it, the composed `FrontEnd` stamped `fd_inst_is_member=False`
for every 32-bit member — the same off-by-one-slot the audit found inside the BPU, at the pipeline's
end of the same address space.

**WP2 leg 2 LANDED (the carry, and the reason `memcpy` deadlocked).** `per_thread_fetch_cl.py` gained
a one-halfword FT carry: the walk stops at the granule before an instruction whose last 2 bytes are
past `end_pc` (`_hold_ft_carry`), the successor FT assembles and emits it under **its own** `bb_idx`,
member bit and prediction (`_complete_ft_carry`), and the walk then resumes at `start_pc + 2` because
the carried instruction *occupies* that first granule. Three facts came out of implementing it:

1. **The successor's walk must not decode at its own `start_pc`.** Doing that emitted
   `pc=0x80002780 mach=0x4501fed7` — the `bne`'s tail halfword plus the next instruction's head — and
   the decoder classified it as a `vsetvl`, which then died in the functional unit. So a due carry is
   either completed or stalls the walk; it is never skipped. The delta §2.1 now states this.
2. **The carry must survive `flush_fetch_buffers` (ADR 0011).** The first implementation dropped it
   there, and `memcpy` — which has 591 carries in one run and commits stores constantly, so the flush
   fires during a pending carry all the time — lost the instruction and produced the garbage decode
   above. Keeping the halfword is what took `memcpy` to `HALTED=True EXIT=1 CYCLES=37839`
   (`tools/run_o3_trace.py riscv-tests/benchmarks/memcpy.riscv --no-ifc-trace --no-line-trace
   --seed 1 --max-cycles 120000`). **What is NOT settled is the freshness of that halfword when the
   store rewrote the code itself.** No `-p-` test reaches it: that code is 4-byte-aligned, so no FT
   ever overruns and no carry is ever created, which is exactly why the 204/204 gate proved nothing
   about this path. Recorded as an open question in ADR-0051; `rv64uziccid-p-ziccid`-shaped code with
   a 2-mod-4 store is the test that would decide it.
3. **`is_exit`'s `>=` is now load-bearing in the other direction.** The two F-29 pins that used the
   crossing instruction as the FT's exit are restated (`test_fetch_v2_window.py`): a member-free FT
   whose last granule begins a 32-bit instruction legitimately has **no** exit, which is ADR-0051 C1's
   claim and now has a pin. The successor-attribution pin (plan §5 pin 5, at the fetch level) asserts
   `bb_idx` = the successor's row, `is_member` at key slot 6 and the prediction riding the carried
   instruction.

Fetch 198 / FrontEnd 19 / BACV2 109 / BPredUnitV2 561(+1 xfailed) / FTQ 167 / Decode 115 / Commit 70
/ O3Control 45 after the carry; `-p-` dark and armed re-run in progress. **Still open in WP2:** the
`per_thread_fetch_cl.py` guard that needs the "FT's first member-by-key" exception, and the resolve-
level statement of the attribution (plan §5 pin 5's composed half) on a program that straddles.

**WP2 — Fetch/Decode carry.** The S5 law: keep the low half, complete on the next FT, emit
`fd_inst_pc` from the bytes, attach the **key-owning FT's** `bb_idx`.
*Exit:* the `-p-` ISA set green armed and dark; `memcpy` halts and its commit stream is
Spike-comparable; a pin that the straddling branch's resolve names the tail FT's row.

**WP3 — measurement.** New columns `straddle_carries` (instructions completed by a carry) and
`straddle_extra_fts`; `bench_gate.sh` gains the `memcpy`/`mt-memcpy` non-vacuity assertion and
the `L1 ⊆ L2` law re-checked over key rows.

**WP4 — deferred, separate.** Delete ADR-0018's end-covering-peek machinery once WP2 proves the
single carry rule, gated on `rv64uc-v-rvc` and `rv64uziccid-*` (the cases that found the
original livelock). Do not fold into WP2.

---

## 3a. Plan verification 2026-10-10 — what has moved since this plan was written

Re-read against the tree. Three of this plan's own statements are now stale, and one package the
plan never listed has landed.

**Done, and done as specified:** WP0, WP1 (code + every fixture), WP2 in full — the keyed attach,
the FT carry with its `bb_idx` attribution, and the carry's lifetime as a named-owner rule (§89).
`memcpy` halts (`HALTED=True EXIT=1 CYCLES=37839`); `-p-` is 204/204 dark **and** armed with all of
it in.

**Stale in this plan:**

1. **WP3's list is mostly already landed.** `bench_gate.sh` already runs
   `PROGS=(median dhrystone memcpy mt-memcpy)` and `transport_census.py` already checks
   `l1_subset_violation == 0` over key rows — both landed with 2A.6/2A.8, not with WP3. What is
   actually left is the two columns `straddle_carries` / `straddle_extra_fts`, plus one new fact:
   the non-vacuity program is **`rv64uc-p-rvc`**, which latches 77 carries and completes 67
   (`rv64ui-p-add`: 0). It is in the `-p-` set, so the carry path has a local, per-test gate that
   this plan did not know it had.
2. **WP4's premise has been overtaken by a ruling, and its gate is blocked by something nobody has
   looked at.** Ruled 2026-10-10 (option 2, landed in the tree, not yet in ADR-0051/delta §2.1):
   an FT's byte range is Fetch's **entire fetch claim**; `cfg_cache_blk_size >= FT_SIZE` is a
   construction raise; the peek asks for `line(peek_start_pc)`; the tail-merge arm raises as a
   should-never-fire. That covers WP4's §2. But `rv64uc-v-rvc` — WP4's named gate — **fails right
   now, pre-existing**: `exit=5 cycles=30707`, byte-identical with and without the option-2 change
   (measured by swapping the file, so the equivalence is the change being inert on that path, not a
   pass). So the `-v-` verdict WP4 asked for cannot be read until that failure has a cause, and the
   merge register's ADR-0018 fetch-fault attribution stays exactly where it is: unreachable and
   untested.
3. **§5's pins: 1, 2 and 7 landed; 3 landed only on the fetch side; 4 and 5 did not.** Pin 3's
   BPU-side half (the row whose window read holds the tail member is the one that predicts it) has
   no pin; pin 4 (the counter window read covering every member, #81's shape) and pin 5 (the
   straddling branch's *resolve* naming the key-owning row) are open, and pin 5 is the one whose
   absence the `-p-` gate would not currently notice.

**Also carried in §4 but not redone since the carry:** the 7-ELF trace re-baseline. It was expected
to move, and it now has a reason to move that the plan did not list — `rv64uc-p-rvc` executes this
path 77 times, and per #57 a cycle figure is only meaningful against a byte-stable source, which
this one is not.

---

## 4. Verification

- One pytest session per directory (Trap #30): `BPredUnitV2`, `BACV2`, `FTQ`, `Commit`,
  `FrontEnd`.
- `cl_checker --fv-strict` on both engines from `pymtl3/`, against the recorded baseline
  (gshare 39 errors / 3 warnings as of `7627e4d2f7`), adding no R14a/R14b/R_VAR/R_FV02 findings.
- `-p-` riscv-tests 204 dark **and** armed. The `-v-` set stays with the remote farm.
- 7-ELF trace gate: `tools/run_o3_trace.py <elf> --no-ifc-trace --no-line-trace --seed 1`.
  **Expect the streams to move** — attribution of a straddling branch shifts by one FT on the
  16 affected programs — so this is a re-baseline with a named cause per ELF, not a confirmation.
  Cycle figures carry #57's caveat: a cycle claim is valid only against a byte-stable source.
- Every number in the record ships with the command that produced it.

---

## 5. Pins to add

1. `test_a_record_slot_names_the_branch_end_not_its_start` — S2, both sizes, at the group boundary.
2. `test_the_ft_end_of_a_32_bit_branch_in_the_last_slot_is_its_successor_window_plus_two` — S3/S4.
3. `test_an_ft_may_begin_on_a_branch_tail_and_predict_it_as_its_first_member` — S5, the tail FT.
4. `test_the_counter_window_read_covers_every_member_of_its_ft` — non-vacuity over 16 slot
   positions × both sizes; this is the pin that would have caught #81, and it must fail on the
   pre-migration code.
5. `test_the_straddling_branchs_resolve_names_the_key_owning_rows_bb_idx` — WP2's attribution.
6. `test_bmap_and_sat_bitmap_bit_positions_are_the_same_slot_key_on_both_legs` — §3.9's compare.
7. Negative: `test_no_spec_file_states_a_member_set_by_start_slot` — a doc-scan pin so §2.3
   cannot silently reappear.

**Status 2026-10-09.**

* **1 ADDED** as `test_btb_v2_cl.py::test_a_record_slot_names_the_branch_end_not_its_start`: a
  2-byte and a 4-byte branch at ONE start occupy granules 4 and 5 of the same 4-byte group, and
  `count == 2` is the non-vacuity (the start-keyed code read 1 — the second install overwrote the
  first). Pin 7 was landed with WP0 as `test_spec_last2byte_keying.py` (21 passed, 10 forbidden
  instances at HEAD → 0).
* **2 ADDED** as `test_bac_v2_cl.py::test_the_last_slot_of_a_window_and_the_first_of_the_next`, in
  both halves: slot 15 ends the FT at the window edge (`0x1020`), and slot 0 of the successor window
  ends it at `0x1022`. It is written as arithmetic because that is all BAC can know — the composed
  form of the same shape is pin 3 and needs the carry.
* **6 DISCHARGED by two pins, not by a new one.** The write leg is
  `test_bpu_v8c_sat_shadow.py::test_the_sat_bit_is_keyed_by_window_slot_not_list_index`; the read leg
  is `test_a_stably_not_taken_member_pulls_its_counter_down`, which after today's fixture re-pairing
  is the first pin whose ONLY route to a train is `_btb_resident` (on the taken leg `arms = taken`
  bypasses residency, which is why the mispaired fixture passed). A third file asserting the same
  identity would add a maintenance surface, not a guarantee.
* **4 DEFERRED to WP2 with a reason.** Its second axis — "× both sizes" — does not exist: a record
  stores no length, so a slot is a key for both sizes and sweeping sizes would sweep nothing. What
  remains is the composed claim, and it can only be pinned on a program that contains a straddle,
  which is WP2's. Today's substitute evidence is the direct one: `memcpy` no longer raises
  `IndexError` at `_vet_l2_members`, which is where #81 died.
* **3 and 5 are WP2's** (the tail FT and the key-owning row's `bb_idx`), and are the reason WP1's
  green suites are not yet a gate on a straddling program.

---

## 6. Questions raised by this plan: two closed, two open

**OQ-1 — CLOSED 2026-10-09 as a phantom raised by this plan, not a defect of the scheme.** I-A is
recorded at `BPredUnit_CL_v2_Block_Spec.md:501` as "**BB = its leading branch-less FTs + exactly
one ending FT**", and *branch-less* there means **no BTB-resident members**, not "no branches
executed": BAC §0 `:31–38` rules that an FT whose members are all predicted not-taken still ends
its BB. So an FT containing any member is by construction its BB's last FT, every earlier FT of
that BB is member-free, and **a BB cannot have members in two FTs under either placement.** The
`memcpy` case: `FT_A = [0x27c,0x280)` has zero members (the `bnez`/`j` keys at `0x278`/`0x27a` are
behind `start_pc`; the straddler keys at `0x280`, outside the range) → a leading branch-less FT;
`FT_B = [0x280,…)` holds the straddler at slot 0 → member-bearing → ends the BB. Therefore §3.1
step 6's **full-vector overwrite is unchanged**, I-E's fresh-row argument is untouched, and
`k_cnt` for the straddler is `popcount(bitmap[0:0]) = 0` — the same value it has today, because
the beq is that BB's only member either way, so the history-SM corrective does not move.
*What the closure does require:* Fetch must attach the index of the FT that **completed** the
instruction. That index is the open BB's (`BAC §1.3`: a branch-less FT carries the index the BPU
returned, so `FT_A` and `FT_B` share it), which makes the attribution correct by inheritance
rather than by a special case — the duty is to not re-derive it from the head's FT.

**OQ-3 — CLOSED with OQ-1:** the tail FT is an ordinary member-bearing FT, so it arms the row. No
exemption, no new rule, no straddle-dependent allocation.

**OQ-2 — RULED 2026-10-09: remove them. Half-executed, and the half that failed is informative.**
`ftq_slot_size` is **gone**: the builder in BAC and its copy in the BPU, the FTQ entry field, the
`FTQInsertReq`/head-view/finalized-record payload and the fetch request field — 23 sites across
nine files, with the specs carrying a DELETED note each. The audit that justified it is one grep:
the payload was produced by two files, carried by four, and **read by none**.
`inst_size` on the BTB record **is going too** — ruled 2026-10-09, after I reported the two
consumers and the user rejected both: it leaves `_record_agrees` (LANDED: the comparison is now
class + target, and the pin's seventh parameter is deleted with it, because a same-key install
differing only in size is no longer a repair), and it leaves the predict path by **keying the iPred
on the same key** (LANDED: `_make_ipred_req(tkey, tid)` at the lookup and `last2byte_key(z_pc,
z_size)` at the §3.4 corrective — both, because the corrective writes the tags the lookup reads, and
a split would cost only indirect hits and never a wrong answer). The stored field and the request
field are the remaining step (WP1b): `BTBWindowRecord.inst_size`, `BTBInstallV2.inst_size` and
**`BTBUpdateReqV2.inst_size`** all go, since the BPU already converts at the resolve edge — which is
what makes the "two producers, never chained" rule structural instead of documented: with no size on
the message, no producer *can* feed a slot address through `last2byte_key`. `inst_size` survives only
on the messages that name an instruction by its start from outside BAC — `BranchResolve`,
`squash_req`/`dec_bpu_*` — where the one conversion happens.
**Unmeasured consequence to close with the gate:** the iPred's index is `addr >> 2`, so a 32-bit
branch starting at `≡ 2 (mod 4)` moves index/tag group. `rv64ui-p-add` is unchanged (2456 cycles,
same as before), which shows nothing because it exercises no indirect; the indirect-heavy legs
(`median`, `rv64ui-p-jalr`) are the measurement, and they come with the re-baseline.

**OQ-4 — Timing of the `-v-` line-straddle machinery.** WP4 defers the ADR-0018 deletion. If you
want it inside the same package, say so; the risk is that a `-v-` regression then has two
candidate causes.

---

## 7. Files

- `docs/block_spec_cl/BAC_CL_v2_Block_Spec.md` (§0.2 completed; §1.1, §3.3, A-1, §0 restatements)
- `docs/block_spec_cl/BPredUnit_CL_v2_Block_Spec.md` (`:123`, `:239`, `:596–602`, §1.1 `:100`, §1.6.2, §2.1, §3.9)
- `docs/block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` (`:20–24`, `:53`, §2.1, §5.2 supersession)
- `docs/superpowers/o3_core/adr/0051-last2byte-keying-ft-boundaries.md` (new)
- `pymtl3/o3/btb_bank_v2_cl.py`, `btb_v2_cl.py`, `bpred_unit_v2_cl.py`, `bac_v2_cl.py`,
  `gshare_v2_cl.py`, `bimodal_v2_cl.py`, `fetch_cl.py`/`per_thread_fetch_cl.py`, `decode_cl.py`
- `o3-block-tests/BPredUnitV2`, `BACV2`, `FTQ`, `FrontEnd`
- `tools/diag/transport_census.py`, `tools/diag/bench_gate.sh`, `docs/status.md`
