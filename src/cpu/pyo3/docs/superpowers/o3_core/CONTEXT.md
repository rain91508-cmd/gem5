# O3 Core Composition — Review Resolution Context

Glossary of terms sharpened during the o3_core_cl.py refactoring grilling session (2026-07-14). Covers FrontendCL, O3ControlCL, IEWCL composition into O3CoreCL.

## Language

### Top-level Composition

**O3CoreCL**:
The top-level O3 CPU component. Composes 3 sub-components: FrontendCL (BAC + Fetch + Decode), O3ControlCL (Rename + Commit + ROB), IEWCL (Dispatch + IQ + FUPool + LSQ + WriteBack + PhysRegFile + Scoreboard). Per ADR 0010 (2026-07-15), ScoreboardCL moved inside IEWCL as a peer of PhysRegFileCL — IEW now maintains register-busy state (via WriteBack) and exposes a scoreboard service to Rename via `sb_unset`/`sb_set`/`sb_query` CalleeIfcCL bundle ports at its boundary. Stateless beyond what sub-components own. Exposes primarily cache, TLB/MMU, and interrupt interfaces. See ADR 0001, ADR 0010.
_Avoid_: "O3CoreCL owns pipeline state", "top-level PC", "top-level arch reg file", "O3CoreCL has Scoreboard sub-component"

**FrontendCL**:
Composes BACCL (FTQ + BPredUnit), FetchCL, DecodeCL. I-Cache is NOT instantiated (Fetch goes directly to external I-Cache/memory via `icache_req`/`icache_resp`). Exposes `icache_req`/`icache_resp` (alias from Fetch), `decode_to_rename` (alias from Decode), `backward_ctrl` (CalleeIfcCL input — single BackwardCtrlBus). Derives `BACBackwardCtrlBus` internally from `BackwardCtrlBus` + Decode BPU correction; no external `bac_backward_ctrl` input. See ADR 0002, ADR 0003.
_Avoid_: "FrontendCL has I-Cache child", "bac_backward_ctrl external input", "CalleeIfcCL sink for outputs"

**O3ControlCL**:
Composes RenameCL, CommitCL, ROBCL. Owns the merged backward bus construction (`up_backward_bus` @update_once). Aliases: `cpu_trap` ← Commit, `rename_to_iew` ← Rename, `nonSpecInstReady` + 5 LSQ pass-throughs ← Commit. Fires merged bus to 3 consumers: Rename (via `call_rename_bc`), Frontend (via `backward_ctrl_out`), IEW (via new `iew_backward_ctrl`). No `trace_request` stub. See ADR 0009.
_Avoid_: "Type=None CallerIfcCL stubs", "trace_request at top level"

**IEWCL**:
Composes DispatchCL, IQCL (5 clusters), ReadOperandCL (5 variants), FUPoolCL, WriteBackCL, LSQParentCL, PhysRegFileCL, and (per ADR 0010) ScoreboardCL as a peer of PhysRegFileCL. Exposes single `backward_ctrl_in` CalleeIfcCL (takes BackwardCtrlBus) — internally decodes `bc_iew_squash`/`stalls_drain` from the bus. Single `nonSpecInstReady` CalleeIfcCL that internally fans out to IQ clusters + LSQ. Per ADR 0010, exposes 3 scoreboard-service CalleeIfcCL bundle ports at its boundary (`sb_unset`/`sb_set`/`sb_query`, aliased from `scoreboard.unset_req`/`set_req`/`query_req`) for Rename to query IEW's register-busy state. The WriteBack→Scoreboard `wb_set_req` path is internal IEW wiring (`s.write_back.sb_setReg //= s.scoreboard.wb_set_req`); the prior `wb_sb_setReg` external port is dropped. See ADR 0005, ADR 0006, ADR 0010.
_Avoid_: "IEW per-signal CalleeIfcCL for bc_iew_squash/stalls_drain", "scheduleNonSpec separate from nonSpecInstReady", "iew.wb_sb_setReg external port"

### Front-End Addressing

**Key (last-2-byte address)**:
The one address a branch is known by inside the front end: the low address of its last 2 bytes. A
fetch window's slot is the key's slot, so the record, the member bitmap, the saturation bitmap and the
counter index of one branch are all the same number — there is no second address to keep in step. An
instruction outside the front end is still named by its first byte, so crossing that boundary is a
conversion, and one conversion only. See ADR 0051, BAC §0.2(1).
_Avoid_: "the branch's PC identifies it in the BTB", "the record's slot and the branch's address",
"re-keying a value that is already a key"

**Straddle ownership**:
An instruction that begins in one fetch target and ends in the next belongs to the target holding its
LAST bytes — its row, its member bit, its prediction — and is named outside the front end by its first
byte. This is a consequence of the key, not a mechanism, and ADR 0052 D9 does not touch it.
_Avoid_: "straddling branch" (that names the branch, not who owns it), "the previous FT emits the branch
tail"

**FT carry** _(retired by ADR 0052 D9, 2026-10-12; the mechanism is DELETED by D14, 2026-10-19)_:
The name of the two-byte register and the latch/complete/drop cycle that used to realize straddle
ownership: the predecessor stopped before the instruction, kept its low halfword, and the successor
completed it when it became the head. Retired because the successor's bytes AND its stamp are already in
hand one fetch target early (see **Fill**), so ownership needs no residue to carry it. D14 rule 1 states it
as a law rather than an optimization: **"there's no carry buffer, only AB0/AB1"** — a carried halfword was a
third place bytes lived, and the two slots hold everything the walk reads. Straddle ownership itself is
unchanged. _Avoid_: using "carry" for the ownership rule — say straddle ownership; "the carry is still there,
just narrower".

**Assemble stage** (`AB0`, `AB1`):
The two positions a thread assembles instructions from, with **fixed roles**: `AB0` always holds the older
bytes — the target being assembled — and `AB1` always holds the successor whose first granule completes a
straddle. A stage is not a byte buffer with a label: it holds one fetch target's bytes AND that target's
**FT stamp**, and a stage IS a fetch target (ADR 0052 D14 rule 1). Nothing in the front end may infer a
stage's target from a position in a prefetch queue, and nothing may ask a stage whether it "names the head":
since D13 there is no head copy to name. What governs a stage is the two-slot protocol, not an identity test —
`E` or `V` as stored state, `C` ("used by this cycle's assembly") as a combinational condition, and one
**Fill** per cycle at most. The **Assembly pointer** is the arbiter: each cycle starts at `AB0` and continues into
`AB1`, and a straddle consumes the successor's first granule without ever deciding where
execution goes next.
_See_: ADR 0052 D3/D9/D13/D14, **Fill**, **FT stamp**, **Fetch claim**. _Avoid_: "front/shadow buffer" (a
storage fact, not the ownership fact), "the active slot" (D14 deleted the rotating index — say `AB0`), "the
window says which target this is" (the stamp does), "a stage must match the queue head to be consumed"
(deleted surface, and the reason `median` and `memcpy` deadlocked while it existed)

**Ledger**:
The prefetch data buffer read as the record of **which fetch targets have been asked for and are not yet
staged**. Since ADR 0052 D15 that question is not asked of the ledger at all: the ledger holds the claims, and
**coverage is a protocol fact about the cursor** (see **Presentation**), not a lookup. One meaning, one
lifetime: an entry carries its target's stamp from allocation until that target is staged or destroyed, so the
ledger is simultaneously the byte store and the outstanding-request record, and nothing else is either. Bytes
in hand are not ledger entries — the opposite is now equally true: a staged target has NO entry, because the
**Fill** freed it. _See_: ADR 0052 D9/D10/D15, **FT stamp**, **Presentation**, **Fetch target generation**,
**Prefetch cursor**.
_Avoid_: "the prefetch buffer" when the question is about identity (it is a storage name), "the stage covers
it" (a stage holds bytes; only an entry names a target, and a staged target names nothing), "ask the ledger
whether this target was requested" (D15 deleted the name test — measured 3/3, 12/12 and 53/53 false positives
on `add`/`memcpy`/`median`, i.e. it had no correct use)

**Prefetch cursor**:
The front end's position *inside the queue*, owned by the storage manager and read through the peek port. It is
a position, never a record of what has been asked for, and it has **three seat states, not two**: NEVER-SEATED
names the queue's head (which is cold start and post-clear recovery in one rule), SEATED names the node it sits
on, and PARKED names nothing. PARK is not empty: an advance from the tail parks the cursor, and a cursor that
parked on a non-empty queue would otherwise re-name a target the ledger already backs — which, once the
**Fill** is the only pop, is a second pop for one queue entry. The cursor advances only on a granted request,
and the next append past a parked node re-seats it. A squash is whole-thread, so the cursor needs no squash
position and Fetch carries none. _See_: ADR 0052 D13 ruling 2 (and its falsification), D15,
**Presentation**. _Avoid_: "the prefetch pointer runs ahead every cycle" (it runs ahead on a grant), "unseated
means no target" (it means the head), "parked is empty", "the cursor is the outstanding list" (the ledger is).

**Presentation** (the peek handshake):
One fetch target offered to the requester by the **Prefetch cursor**, answered in the same cycle or held. A
seated cursor IS an unconsumed presentation: the seat only leaves a node when the requester consumes it, and
consuming — allocation, I-cache request and cursor advance — happens together or not at all. That is the whole
of the front end's request law, and it replaces every signature test: a *newly created* queue node can carry
an *old address* (measured: 17, 169 and 526 post-clear presentations name a range seen before the clear), so
no widening of `(start_pc, end_pc)` separates a re-form from a fresh claim, and `end_pc` alone matches a
different live target that merely shares the boundary. _See_: ADR 0052 D15. _Avoid_: "a new peek" (say what
is seated), "request it if the ledger doesn't name it" (deleted), "the cursor runs ahead by one every cycle"
(it advances only on a grant), "parked means empty" (PARKED names nothing on a non-empty queue; EMPTY has
nothing to name — one observable today, two states)

**Assembly pointer**:
The position assembly is filling next, expressed **within the two assemble stages and nowhere else** — a
16-bit granule of `AB0` or of `AB1`, which is a slot of the stage, not an address. It advances by the width of
what was just assembled and is **seated** — placed at the staged target's own first granule — by every act that
makes a new target the `AB0` content (a fill, or a shift of a target the assembly had not entered); a shift of a
target it HAD entered (the straddle) instead translates it by one stage, preserving the position. It is un-seated
when a squash forces both stages empty, and it is never touched by a **fault seal**. It never names where execution continues: the target's own terminal facts say that, and only
Decode decides whether they are right. An instruction's address is a **description** of a pointer position
(the staged target's base plus the granule), not a decision, and nothing in assembly may branch on it.
_See_: ADR-0052 D16, **Assemble stage**, **Fill**. _Avoid_: "assembly PC" (D14 rule 4's wording, revised by
D16), "the pointer says which target is next" (the queue does), "Fetch checks the FT range" (Decode does).

**Terminal** (a fetch target's), and **terminal kind** / **terminal slot**:
The granule a fetch target ends on, and what the prediction says about it. The
target always has a **position** — its last granule, the **terminal slot**, in the
same absolute window slots as the **Key** and the member bitmap — and a **kind**:
`TAKEN` (execution leaves at that granule, to the predicted target) or
`NO_TERMINAL` (the target simply runs out, at the window edge). Both end-of-target
laws put the position in one expression, `(end_pc - window_base)/2 - 1`, which is
why the position is a *statement* the producer makes once rather than something
every consumer recomputes from an address. `is_branch` is a third fact and is not
terminal-ness: it says a BTB record was hit in this window, and an all-not-taken
window has records and no taken terminal. `TAKEN` with no target is not a
prediction — the producer demotes it — so nothing downstream has to repair the
pair. _See_: ADR-0052 D16, **FT stamp**, **Assembly pointer**, **Key**.
_Avoid_: "branch_taken" (one field naming both the direction and a branch
property, and silent about the position — deleted by the fold), "the exit is
where `pc + size == end_pc`" (a consumer deriving the position instead of
reading it), "interior member" for the terminal (members are the records hit in
the window; the terminal is one of them, chosen by direction).

**Fault seal**:
The state a thread is in from the cycle a synchronous fetch fault enters the instruction stream until a squash
re-anchors the front end. While sealed the assembly does not run, so no stage motion can seat the **Assembly
pointer** — which is the point: a fault is an exit, and the target that shifts in behind it is a window the
execution stream can no longer reach (it often carries the same fault). Only a squash un-seals; the delivery of a
held fault is not blocked by the seal, or the fault it is waiting for would never arrive. Counted by
`fetch_fault_seal_cycles`, which is NOT a want-0 number — it replaced a stall that used to be an accident of
comparing addresses and is now a rule.
_See_: ADR-0052 D17, **Assembly pointer**, **Assemble stage**. _Avoid_: "the PC is below the staged target" (the
address form of the same fact, deleted with the arm that tested it), "the seal is `TrapPending`" (that status is
released one cycle later by design).

**Fill**:
The event that moves a ledger entry's bytes and stamp into an **Assemble stage** — and the front end's ONLY
pop. One fill per cycle, its conditions mutually exclusive, so "one pop per cycle" is a consequence of the
case table rather than a budget added on top. A fill frees the entry from the ledger and releases the queue's
head positionally in the same act, which is what makes the queue and the buffer one pairing instead of two
structures that must be kept in agreement. _See_: ADR 0052 D13 ruling 3, D14 rule 3, **Pair pop**.
_Avoid_: "pop when the walk finishes the target" (D13/D14 moved that; a target that can never be filled could
then never be freed), "a stage is filled when the response arrives" (a response marks its own entry; only the
head's entry reaches a stage), "the look-ahead is filled without popping" (both stages' fills pop — the
one-granule successor `memcpy` proved it)

**FT stamp**:
The identity a stage or a prefetch entry carries for the fetch target it belongs to: `{start_pc, end_pc,
bb_idx, window_base, slots_valid, is_branch, term_kind, term_slot, pred_target}` plus the fault of that target's
bytes. It is created at request time, from the target the request was made for, and travels — never
re-derived from whichever entry a cursor happens to point at. **It is not a coverage test**: since ADR 0052
D15 nothing asks "has this target been asked for?" of the stamps, because the name in that question was the
target's keying boundary `end_pc`, and `end_pc` is shared by live targets that are not the same claim. The
keying lesson survives, and it is about *identity*, not lookup: a target's range is shared with every later
**generation** of itself, and the bytes of a range do not change when its BB row does, so the row is a label
carried by the name, never half of it — keying anything on the pair (range, row) deadlocks the front end,
because the requester calls the new generation covered by the old one's entry while a row-gated stage calls
that entry unusable (D9.3c, falsified form). What the range name could not answer for on its own was a *stage*
holding those bytes: 4,428 of `memcpy`'s 4,576 unpaired releases were a re-formed target assembled out of its
predecessor's stage, and the answer was the stage gate plus name-only coverage, not a second key — a sequence
D10 then D15 each replaced in turn. _See_: ADR 0052 D9/D9.2 amendment/D9.3c/D10/D15, **Presentation**,
**Fetch target generation**.
_Avoid_: "the peek's target", "stamp the address
range" (stamp the target, not the range — see ADR 0051 C3's window ambiguity), "the cursor says what is
outstanding" (the cursor is a position; the stamps are the record), "no entry names it, so ask" (under D9.3 the
ledger's name is what stops it, not a separate positional rule), "identity is (range, row)" (the row is a
generation label), "ask the stamp whether the target is covered" (D15: coverage is a protocol fact)

**Fetch target generation**:
A fetch target as BAC re-issues it: the same range, a fresh BB row, whenever control flow returns to that
range — one loop iteration is one generation. The instructions are identical across generations and so are
their bytes; what differs is the row the downstream attribution records them under, which is why the row
arrives with a target's data but is not what identifies the request for it. Measured on `memcpy`: 907 fetch
targets entered the queue over 89 distinct ranges, one range re-entered 49 times. _See_: ADR 0052 D9.3c,
**FT stamp**, **BB row**. _Avoid_: "a new fetch target" (the range is what makes it the same target for
fetch, the row is what makes it new for attribution), "stale target" (nothing is stale; the generation just
changed), "replayed fetch" (no bytes are re-fetched unless the entry was released)

**Pair pop**:
The one event that releases a fetch target from the queue and from the ledger together — and it is a **Fill**,
not a consumption (ADR 0052 D13 ruling 3, D14 rule 3). The two heads are a pair **by position**: the ledger
holds the next targets in queue order, one per target, so the head of each is the same target. That positional
correspondence is the mechanism, and it is a law the request path must preserve, not something the release path
may work around; the request path preserves it by protocol (**Presentation**), not by checking addresses.
A target's stamped name (`end_pc`) may be consulted only to *report*: a fetch target's two endpoints are not
identities — `start_pc` moves across a redirect and `end_pc` moves when BAC re-forms the range under a newer
prediction — so the ORDER is the invariant and the name only says whether it held. Its accepted cost is that an
FTQ entry cannot be released before its bytes have landed, so memory latency propagates into FTQ occupancy and
FTQ-full stalls BAC's finalize. The pairing is now a number rather than an inference: `ftq_pairing_residual`,
`pdb_pairing_residual` and `fill_pop_residual` must all read 0. _See_: ADR 0052 D9/D9.2/D13/D14/D15, **Fill**.
_Avoid_: "pop the FTQ when the data arrives" (the data filling an entry is not a release), "pop on consumption
of the bytes" (D13 deleted that, and an entry that can never be filled then could never be freed), "look up the
entry by name and pop that" (the name is a report, not the mechanism), "the look-ahead pops nothing" (both
stages' fills pop)

**Pending-inclusive fullness**:
The FTQ's `isFull`/`numFreeEntries` answer includes the insert requests buffered for the current pass, so the cycle
whose insert reaches capacity latches `FTQFull` in that cycle. A buffered pop is **not** subtracted: the storage
manager applies `push_back` before `pop_front`, so a pop cannot make room for a same-pass insert; its slot appears
after it applies. _See_: ADR 0056, **FTQ full**. _Avoid_: "count committed entries only" (that is the C-01 bug),
"a pending pop is free capacity" (the SM cannot use it until the next pass).

**Squash source precedence**:
A commit-origin squash supersedes an un-issued decode-origin squash, because the committing instruction is
architecturally older and its anchor frees a superset. Same-origin events keep oldest-wins. A commit arriving
after the decode already issued this cycle is **held**, not dropped, and issues next cycle. _See_: ADR 0056,
**Squash**. _Avoid_: "oldest arrival wins across origins", "drop the younger commit" (the held case retries it).

**Head view** _(retired by ADR 0052 D13, ruling 1, 2026-10-18)_:
The copy of the queue's current fetch target that Fetch used to assemble against — not the queue's own head, and
not a read of it. Retired because of what it was: a name the queue could no longer honour. The queue hands its
head over and kept handing it over, so the two could cross in one cycle, when the handover carried the very
target a redirect was destroying; and the fix that kept the copy honest (D11's "the clear consumes the push")
still left the copy able to name a target a *later* cycle had destroyed, which is what D12's `median` deadlock
was. With no copy, a destroyed target cannot be named, and the in-flight ban that existed to hide it is gone.
_The law it taught survives as a prohibition_: a fetch target's identity lives in the queue and in the stamp
that was created when it was requested, and no third place may hold "the current one". _See_: ADR 0052 D11
(retired by D13), D12 (built and reverted), D13 ruling 1. _Avoid_: "Fetch reads the FTQ head" (Fetch reads the
peek cursor and its own stages), "the newest push wins" (the path wins), re-introducing any cached head "just
for the requester".

**Fetch claim**:
The set of bytes a fetch target entitles Fetch to read — nothing more, nothing less. The target's range
is the whole claim, and the unit of the claim is the aligned window, not the cache line (ADR 0052 D1/D7:
the line stopped being a front-end concept). Under D9 the successor's claim is also fetched one target
early, by the pair that fills `AB1` — so the claim bounds what a target entitles Fetch to read *for it*,
not what may be in hand. _Avoid_: "a line may be requested only for a byte inside it" (true of the old
line-shaped fetch, misleading now), "fetch what the next prediction will need" (the claim is the next
target's own range, not a guess)

**Fetch target (FT)**:
A range of raw bytes offered to instruction fetch — `[start_pc, end_pc)`, at most one aligned window
(BAC §0) — with endpoints at 2-byte granularity. Its end is therefore not always an instruction
boundary, and an FT that ends inside an instruction is not malformed: it is the ordinary consequence of
the key. An FT whose first byte is not an instruction start is the same fact seen from the other end.
See ADR 0051.
_Avoid_: "instruction-aligned fetch range", "FT end = last instruction's end" (true only when the last
instruction is a 16-bit one or completes exactly at the boundary)

**Alias pattern**:
Exposing a sub-component's CallerIfcCL/CalleeIfcCL at parent level via direct assignment `s.x = s.sub.x` (not `//=`). Caller-side aliases propagate Type from the sub-component. Callee-side aliases share the same method/rdy. Preferred over CalleeIfcCL sink + re-fire pattern for pass-through wiring. See ADR 0002.
_Avoid_: "CalleeIfcCL sink that discards inputs", "re-declared CallerIfcCL with Type=None"

**Single source multi-consumer bus**:
The merged `BackwardCtrlBus` is built once in `O3ControlCL.up_backward_bus` and fired to 3 CallerIfcCL outputs (`call_rename_bc`, `backward_ctrl_out`, `iew_backward_ctrl`). Each consumer extracts only the fields it needs. IEW's contribution flows separately to Commit via `call_backward_ctrl_in` (Commit only needs `bc_iew_has_stores_to_wb`). See ADR 0004.
_Avoid_: "per-consumer bus construction", "decode-then-fire pattern at top level"

**Bundle port (Scoreboard)**:
A CalleeIfcCL on ScoreboardCL that accepts a structured bundle (`RenameScoreboardUnsetReq` or `PhysRegId`) and internally dispatches to the per-slot `pending_unset[]`/`pending_wb_set[]` arrays. Coexists with per-slot CalleeIfcCL ports for backwards compat. Per ADR 0010, 3 of the 4 bundle ports (`unset_req`, `set_req`, `query_req`) are aliased to IEW's boundary as `sb_unset`/`sb_set`/`sb_query` for Rename to call; the fourth (`wb_set_req`) is internal IEW wiring from WriteBack. See ADR 0007, ADR 0010.
_Avoid_: "Scoreboard per-slot-only interface", "external adapter to dispatch bundles to per-slot", "iew.wb_sb_setReg external port"

### Backward Bus

**BackwardCtrlBus (with bc_bb_idx)**:
The single per-thread backward control bus. Fields cover: commit_info, stalls_drain, rename/IEW/ROB signals, free IQ/LQ/SQ/ROB entries, non-spec seqnum, strictly-ordered load info, and `bc_bb_idx` (per-thread BAC buffer index, default 0 — supersedes the separate `BACBackwardCtrlBus.bc_bb_idx` field). Frontend derives its `BACBackwardCtrlBus` internally from `BackwardCtrlBus` + Decode BPU correction. See ADR 0004.
_Avoid_: "two separate backward bus types at top level", "bac_backward_ctrl external input"

### External Interfaces (on new O3CoreCL)

**Cache interfaces**:
- I-side: `icache_req` (CallerIfcCL, alias from Frontend.Fetch), `icache_resp` (CalleeIfcCL, alias from Frontend.Fetch)
- D-side VA probe (VIPT speculative load): `lsq_dcache_va_probe_req`, `lsq_dcache_va_probe_pa`, `dcache_va_probe_resp`
- D-side PA load/store: `lsq_dcache_load_pa_req`, `lsq_dcache_store_pa_req`, `lsq_dcache_load_resp`, `lsq_dcache_store_resp`

**TLB/MMU interfaces**:
- `lsq_dtlb_req` (CallerIfcCL) → external DTLB
- `dtlb_resp` (CalleeIfcCL) ← external DTLB
- (No ITLB exposed — I-Cache skipped; Fetch's `icache_req` carries VA directly to external memory system, which handles translation in pyo3_cpu_cl.py)

**Invalidation interfaces (CalleeIfcCL inputs)**:
- `tlbi_inv` — TLBI broadcast (alias from IEW.LSQ)
- `snoop_inv` — cache snoop invalidation (alias from IEW.LSQ)

**Interrupt/trap/fault interfaces (CallerIfcCL outputs)**:
- `cpu_trap` — aliased from Commit via O3Control
- `wb_fault` — aliased from WriteBack via IEW
- `wb_csr_write` — aliased from WriteBack via IEW

**Architectural state queries**:
- `get_pc(tid)` method (not a port; direct API call) — aliased from Commit via O3Control
- (No arch reg queries — deferred per ADR 0009)

### Commit → LSQ Pass-through Ports

**5 LSQ pass-through CallerIfcCLs on CommitCL**:
`commit_stores`, `commit_loads`, `nonSpecInstReady`, `fence_complete`, `violation_ack`. Aliased through O3ControlCL, wired at O3CoreCL to IEW's matching CalleeIfcCL inputs. See ADR 0008.
_Avoid_: "IEW internally generates these signals", "Commit→LSQ signals routed via backward bus"

## Scheduling Vocabulary

Two orderings exist in the CL model and using one name for both is how a
measurement got misread as a behavioural change (ADR 0053).

**Intra-cycle order**:
The sequence in which the combinational blocks run inside one cycle — `@update_once`
bodies and the buffered operation applies. It is **pinned** by the deterministic
scheduler, and a run names it (`order=`). Constraints between blocks are statements
about this ordering and nothing else.
_See_: ADR-0053, `tools/sched_order.py`. _Avoid_: "the schedule" (ambiguous with
**Commit order**), "block order" for a constraint that was meant across the edge.

**Commit order**:
The sequence in which the state blocks are applied at the clock edge —
`@update_ff` bodies. Hardware has no such sequence: every flip-flop takes its new
value on the same edge. The model inherits one from the runtime's list order and it
is **deliberately unpinned**, because order sensitivity here is a property to fix in
the model, not a setting to choose. Measured: committed instruction streams are
invariant to it, cycle counts are not (ADR 0053).
_See_: ADR-0053, **Cross-edge read**, task #122. _Avoid_: "ff scheduling order" used
as if it named a stable run property, "the schedule is pinned" (only
**Intra-cycle order** is).

**Cross-edge read**:
A block at the clock edge observing another component's state before that
component's edge has committed it. The only mechanism by which **Commit order** can
change a cycle count, so a cycle count that moves when the commit order is
re-perturbed is evidence of one — and the model's rule is to order the *methods*
that read across the boundary, never the blocks that commit across it.
_See_: ADR-0053 Consequences, task #122. _Avoid_: "fix it by sorting the blocks".
