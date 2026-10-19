# ADR 0051: Last-2-Byte Keying Is the Front End's Only Address, and FT Boundaries Follow From It

**Status: ACCEPTED (user ruling 2026-10-09). Spec resync (WP0) landed with this ADR; WP1 (BPU/BAC)
and WP2's Fetch carry + keyed attach (D4/D5's pipeline half) are LANDED, measured in
`docs/superpowers/plans/2026-10-09-plan-set-last2byte-keying.md` §3 and on the board in
`docs/status.md`. WP4's premise is likewise landed as C7 (2026-10-10): the fetch-claim rule, the
`blk >= FT_SIZE` construction invariant and the should-never-fire merge arm are in the model; only
the merge body's deletion is outstanding, and it is blocked by C7's own gate.**

**SUPERSESSION NOTICE (2026-10-11): C5 and C7 are VOID — see ADR-0052.** Both argued from a
*line-shaped* fetch unit ("a line end is also a window end"). ADR-0052 makes the **fetch target** the
fetch unit: the cache line stops being a front-end concept, the `blk >= FT_SIZE` invariant becomes a
bound on dispatch width instead of on a tunable line size, and the merge/carry machinery is deleted
rather than proven unreachable. **D1–D4 here — the last-2-byte key, the record slot as the key slot,
`end_pc = key + 2`, and FT membership by key — are unchanged and are the foundation ADR-0052 builds
on.** The governance clause below still binds, and ADR-0052's attribution law reads it.

**CLOSED BY ADR-0052 D10 + D14 (2026-10-19) — the question below no longer has a subject, and it was
closed by ruling, not by measurement.** Two things removed it. (i) **D10 deleted the store-to-fetch
invalidation itself**: ADR 0011's per-committed-store flush (`CommitInfo.icacheFlush`, commit's
`_batch_has_store`, Fetch's `icache_flush` port and `flush_fetch_buffers`) is gone, so there is no
invalidation event that could leave a carried halfword alive over rewritten bytes — the audit that made
removal safe is in ADR-0052 D10 (the bare-metal responder reads live memory; the front end's only
instruction copies are the prefetch ledger and the two assemble stages; the only event that destroys them is
a squash, which is exactly what `fence.i` produces), evidenced by `rv64uziccid-p-ziccid` PASS and
`rv64ui-p-fence_i` PASS with a commit trace showing the *modified* instructions retiring (`a3=444`, then
`a3=777`). (ii) **D14 deleted the carry**: there is no halfword to keep fresh — the crossing instruction is
assembled in one cycle from `AB0`'s head half and `AB1`'s tail half, and `do_squash` forces both slots empty
with their payload, which is a strictly larger invalidation than the carry's drop ever was. The shape this
block worried about — "a flush that clears the buffer now destroys another FT's bytes" (#89) — is dissolved
rather than resolved: the stage that holds the successor's bytes holds them under the successor's own stamp,
and its claim left the queue when it was filled, so destroying it destroys nothing the accounting still
owes. What survives here untouched is the **keying** (D1–D4's identifier, slot, `end_pc = key + 2`,
membership) and the governance clause at the bottom, which ADR-0052 reads rather than replaces. **#55 is
unaffected and still open**: `btb_flush_req` has no producer, so after `fence.i` the predictor keeps a
record — target, class and key slot — for a branch that no longer lives there.

**One question remains, and it was narrowed rather than answered by measurement.** The carried
halfword (D4) survives a store-to-fetch invalidation (ADR 0011, `flush_fetch_buffers`) and is dropped
by a squash, and the FT it belongs to is **named** at latch time (`carry_next_ft`): the merge happens
only when the current head IS that FT. Ruled 2026-10-09 as "pin the ordering before anything else",
with three pins each verified against the mutation it forbids. **The first version of the rule was
wrong and a program caught it**: dropping the carry whenever the head merely *differs* from the owed FT
destroyed legitimate carries, because at that instant the head is still the FT that latched it (the pop
has not landed) — `rv64uc-p-rvc` failed with exit 5 at cycle 1046 and passes at 1666 once the drop is
moved to the only moment that is safe, an FT emitting the instruction itself. Two lessons, both
recorded where they hurt: the owed-FT name is a guard for the merge, not a licence to discard; and
`-p-` does exercise this path (rvc latches 77 carries, `add` zero), so a claim that it cannot is not a
detail but the difference between a gate and a guess.

What is genuinely unresolved is the halfword's **freshness** when the invalidating store rewrote those
bytes. That is permitted-by-omission rather than analysed: without `fence.i` a hart may run stale code,
and a 4-byte branch at a 2-mod-4 address straddles two 4-byte fetch units, which is the case Ziccid
exists to describe. The programs that DO create carries never write code: `rv64uc-p-rvc` latches 77 and completes
67 (measured: `PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SCHED_PERM_SEED=1 python3
_run_one_test_worker.py rv64uc-p-rvc`), `memcpy` 591; `rv64ui-p-add` creates none. So `-p-`'s
204/204 verifies the carry path but not this question. The adjacent gap that DOES bite after `fence.i` is
#55: `btb_flush_req` is wired BPU→BTB and has no producer anywhere in the tree, so the fetch bytes are
coherent while the predictor keeps a record — target, class and key slot — for a branch that no longer
lives there.

**Governance: this scheme is the base of how BAC works.** Any change to the identifier, to the
slot a record occupies, to the FT membership law, or to what the carry became — the assembly of a
crossing instruction from two assemble stages and the FT stamp that decides which target's row,
prediction and fault its DynInst carries — requires the user's audit. It is not a local parameter of the BTB, the counter table or the
fetch geometry, and it must not be amended as a side effect of a package that touches one of them.
The clause is recorded at `BAC_CL_v2_Block_Spec.md` §0.2, which is the scheme's home.

## Context

ADR-0018 chose the branch's **last 2-byte address** as the predictor's index so that an FT's true
end — the last byte of its last instruction — drives the fetch of a straddled cache line. The
choice was made for the *counter* and the *training index*, and `BAC` §0.2 (user ruling
2026-09-22) extended it to the BTB's placement: the record occupies the slot of its key. That
extension was written as a **pending migration** — the specs said in four places that "the model
still uses the branch start slot" — while nine other statements in three specs, including the FTQ
delta's Fetch attach law and BAC's own §1.1, described start-slot arithmetic as the law. The
result was not a wrong model so much as two models with one name, which is how `#81` arrived: an
`IndexError` on armed `memcpy` at `bpred_unit_v2_cl.py:3164`, where a 32-bit branch in a window's
last slot selects a counter cell one granule outside the 16-slot window read. Its two code
comments asserted the impossible — "no member can select a cell this read did not fetch" (`:3116`)
and "a member's own key … is always one of these slots" (`:2558`) — and both were consistent with
what the specs said in the places that were never reconciled.

The audit that produced this ADR is §2 of the plan document; it is the reason WP0 precedes code.

## Decision

**D1 — One identifier, and it is injective.** `key = (pc + sz − 1) & ~1 = pc + sz − 2`. For a
32-bit branch `key = pc + 2` lies inside its own instruction, so it is never another instruction's
start: no alias exists or can exist. Measured 0 key aliases across 44,659 branch records in the
395 `riscv-tests` dumps. Any earlier argument that last-2-byte keying "creates collisions" was
wrong and is recorded as wrong here rather than edited out.

**D2 — The record's slot IS the key** (§0.2(1)). `offset = (key − window_base) >> 1`. `pc` is not
stored and, inside BAC, not derived: the FT end, the not-taken successor and the RAS return
address are all `key + 2`, which is an instruction boundary for both sizes. `inst_size` therefore
leaves range arithmetic entirely; its only remaining job is the conversion at the two domain edges
where an event arrives naming an instruction by its start (resolve, commit, corrective).

**D3 — An FT is a fetch range for raw bytes, and membership is by key** (§0.2(5)). `key ∈
[start_pc, window_base + FT_SIZE)`. This is what makes **one 16-slot window read complete**: the
range and the row's slot space are the same 16 granules, so there is no 17th cell, no exception
path, and no per-member extra access. `#81` is closed by the definition, not by a patch, and the
two comments above are retired by it.

**D4 — Consequently an FT may begin on an instruction's tail bytes** (§0.2(6)). *Superseded in its mechanism by ADR-0052 D14: the tail half is not held — it is
assembled in the predecessor's cycle from `AB1`, and the FT carry this decision created is deleted (see
the closure notice above).* The overhang that
D2 removes from the FT's **end** reappears at its **start**: a 32-bit instruction beginning in a
window's last slot is fetched across two FTs, and the branch belongs to the FT holding its key.
Fetch used to hold one half-instruction across the boundary, emitting the completed instruction while
consuming the next FT, assigns `fd_inst_pc` from the **bytes** (not from a BTB field — the address
BAC deliberately no longer computes), and attaches the **key-owning FT's `bb_idx`** so the resolve
names the row that predicted it. The two FTs share that index under §1.3 (a member-free FT
carries the index the BPU returned), so the duty is to *not* re-derive it from the FT that fetched
the head.

**D5 — The cost is one FT per straddling branch, stated before implementing it.** A 32-bit branch
in a window's last slot is predicted by a tail FT whose entire byte range is 2 bytes: +1 FTQ
entry, +1 predict access, +1 read of a row its successor reads again, and predecode cannot emit
that branch until the next FT's bytes arrive. Static population: 73 such conditional branches over
395 dumps, 16 dumps with at least one, 3 in `memcpy` — one inside its byte-copy inner loop, which
is why armed `memcpy` is the non-vacuity case for WP2's gate.

## Consequences

**C1 — FTQ delta §5.2's attribution is superseded; its `>=` form stands.** §5.2 (an earlier user
ruling) held that the instruction *crossing* the FT's aligned end boundary is that FT's ending
instruction. Under D4 a crossing branch is never emitted by the FT holding its head, so the
crossing case no longer reaches the test. The `>=` predicate is kept because it is what an
all-not-taken member FT still satisfies, and the BB-row-release guarantee it was written to
protect now rests on a different and stronger argument: the FT that ends a BB always *completes*
its own terminal member, for which `pc + sz == end_pc` by D2. The one shape that now selects no
ending instruction — a **member-free** FT whose last slot begins a 32-bit instruction — is correct,
because no BB ends there.

**C2 — No invariant is amended.** I-A ("BB = its leading member-free FTs + exactly one ending FT")
is a consequence of *termination*, not of placement: an FT holding any BTB-resident member ends its
BB even when every member is predicted not-taken. So a BB never has members in two FTs, §3.1 step
6's full-vector overwrite of `ft_bitmap`/`sat_bitmap` stands, I-E stands, and the straddling branch
is simply slot 0 of the FT that ends its BB with `k_cnt = 0` — the value it has today. This was
raised as this plan's OQ-1, and the user closed it by pointing at I-A's own justification.

**C3 — Every slot-indexed vector changes meaning together.** `ft_bitmap`/`slots_valid`, `slot_dir`,
`sat_mask`, `terminal_slot`, `ft_off`, Fetch's attach `slot`, and §3.9's triple are key-slot
indexed. Half of them changing while the other half stays start-indexed is the failure mode that
made this ADR necessary, so WP1 is one package for all of them and §3.9's L1/L2 compare is inside
it, not after it.

**C4 — The counter table does not change.** `_counter_index(key, ghr)`, the S21 slot fold, the
R10 bank field and the D3 buffer/bypass pair are all defined on the key, which is the one thing
this ruling does not move. ADR-0050 R10's window-read sizing therefore survives, and its claim that
the member set lies inside the read becomes *true* rather than approximately true.

**C5 — ADR-0018's line-straddle machinery is a special case of D4's carry** and becomes deletable
once the carry is proven (WP4). It is deliberately deferred so that a `-v-` regression has one
candidate cause: `rv64uc-v-rvc` and `rv64uziccid-*` are the cases ADR-0018 was written for, and
they gate the deletion. The carry *is* now proven (§2.1's pins, and rvc executing it 77 times), so
the deletion's blocker is no longer this ADR's argument but that gate's own health — see C7.

**C6 — §3.9's triple keeps `end_pc`, and can no longer disagree about it.** D2 makes the FT end
`key + 2` for both sizes and WP1b's ruling deletes the record's length, so `end_pc` is a pure
function of the terminal's key slot (or of the window edge when there is no terminal). Two stages
that name the same terminal slot therefore cannot name different ends, and `test_the_shape_reason_names_end_pc_too`
— which built a `retry_shape` out of exactly that, by installing L2's terminal as a 2-byte record
against L1's 4-byte one — describes a state the model can no longer represent. It is restated as
`test_end_pc_cannot_differ_where_the_terminal_slot_agrees` and asserts **no** retry. `end_pc` stays
in the finalized payload because Fetch needs the FT's range; what it no longer contributes is a
compare term. Anyone who later gives the two stages a way to end the same FT differently is amending
this consequence, and that pin is where the claim surfaces.

**C7 — C5's "special case" is now an enforced claim, and the merge arm is a should-never-fire
(LANDED 2026-10-10, user ruling "option 2").** Three statements, each of which was previously a
convenience:

- *Fetch's claim is the FT's byte range, and nothing else.* A line may be requested only for a byte
  inside `[start_pc, end_pc)`. This is only sound because D4 deleted the FT's reach past its window —
  before that ruling the range *under-described* the walk and the peek had to compensate.
- *`cfg_cache_blk_size >= FT_SIZE` (32B) is a construction-time raise, not a default.* At or above one
  window every window lies inside one line, so a line end is also a window end. That single fact is what
  makes the end-covering peek (ADR-0018 §2) and a start-covering peek select the same line for every FT
  the model can emit — the model now asks for `line(peek_start_pc)`, the form that states the reason —
  and it is what makes C5's crossing instruction unreachable *within* an FT, since a 4-byte instruction
  crossing a line end crosses a window end and so belongs to the successor by §0.2(1)/(3). RVC is not
  what killed the merge; a 4-byte instruction crossing a 64B line arrives at offset 62, i.e. `2 mod 4`,
  so RVC was always the precondition of the old shape. The owner of that boundary is now the carry.
- *The tail-merge arm raises.* It is retained-but-unreachable rather than deleted, because
  ADR-0018's **line-attributed fetch fault** (`mcause` 12, not 2, for a straddle into an unmapped line)
  rides on that arm and its gate is the `-v-` set. C5 deferred the deletion for exactly this reason.
  `rv64uc-v-rvc` — that gate — **fails today for a cause independent of this change** (`exit=5`,
  byte-identical with and without the arm converted), so the deletion stays blocked on a root cause, not
  on the argument. Sub-window line sizes are refused at construction precisely because below one window
  both halves of the claim above fail and the merge path becomes live again.

## Rejected alternatives

**(a) Keep head-slot placement and widen the counter read to 17 cells.** Correct, and the shape
`#81` originally proposed: the head range of a fetch granule is 16 slots while its key range is 17,
so a head-placed table always needs the extra cell. Rejected because it keeps two address
conventions alive at once — which is what produced the defect — and because it either charges every
FT for a case that fires on a few, or reintroduces a conditional per-member access.

**(b) Place records by key but keep instruction-granular FTs.** Then a straddling branch's FT
spans two windows and the predict path needs two window reads, doubling the access R10 sized for
one. Rejected: it pays a port price to avoid a fetch obligation.

**(c) Declare the straddling branch a member of the FT that fetched its head.** Cheapest on
paper and incoherent in the model: that FT's row does not contain the record, so the branch would
be predicted by a table read that never named it, and every straddling branch would mispredict by
construction. This is the shape C1's superseded ruling implied, and it is why the attribution had
to be ruled explicitly.

## Gates

WP0 is doc-only: the exit is that the four documents state one definition of slot / `pc` / FT end /
membership, that "the model still uses the start slot" appears nowhere, and that each local
restatement cites §0.2 instead of repeating it. A doc-scan pin keeps that from regressing.

WP1/WP2 are gated on: the five block-test suites one pytest session per directory (Trap #30);
`cl_checker --fv-strict` on both engines against the recorded baseline, adding no R14a/R14b/R_VAR/
R_FV02 findings; `-p-` 204 dark **and** armed (the `-v-` set stays with the remote farm); and the
7-ELF trace gate. **Streams are expected to move** — attribution of a straddling branch shifts by
one FT on the affected programs — so the deliverable is a re-baseline naming which ELF moved, by
how much, and which column explains it, with every number carrying the command that produced it.
Cycle figures inherit #57's caveat and are valid only against a byte-stable source.
