# Main-agent cross-cutting review — LSQv2 spec set (2026-10-06)

**Role:** this file holds the findings the five family reviewers cannot make,
because they span families or belong to the record layer rather than to any
one spec. Everything here was verified by the main agent directly against the
working tree; the command or grep is stated for each.

**Artifact under review.** `f06637c911` (the 2026-10-06 closure-review text
pass + ADR 0043 §14 G-1…G-13) on top of `343ccf84b6` and `edcbfe4d96`.
Verified: `git diff --stat f06637c911..HEAD -- block_spec_cl/ superpowers/`
is **empty**, so the working tree is byte-identical to `f06637c911` and is the
artifact under review.

---

## 1. Record layer

### MC-1 — `status.md`'s Current Focus still describes the pre-pass state of the very sections the pass edited. **HIGH**

`docs/status.md` `## Current Focus` (the 2026-10-06 entry) ends by recording,
as the pass's own outstanding finding:

> the **parent's publication table** (parent §3.4) still lists the three old
> frontiers and names no `retire_ready` row, and its `st_addr_ready_frontier`
> row does not carry the barrier clause.

**This is false at HEAD.** `LSQv2_LSQParentCL_SubBlock_Spec.md:140` carries the
`retire_ready_frontier` row, `:137` carries the barrier clause, and `:222`
records the G-3 addition. Verified by reading parent §3.4 (`sed -n '129,147p'`).
The status board was not refreshed after the parent family landed its fixes —
the same "the record lags the artifact" failure the closure reviews diagnosed
twice (`response_2026-10-06-lsqv2-closure-reviews.md` §1/§4).

**Resolution:** refresh `status.md`'s Current Focus against HEAD; it is the
first thing the next session reads.

### MC-3b — `[g-22]` is **doubly** allocated — and `[g-21]` too. The gap-ID space is not safe. **HIGH**

Verified, independently of the Block reviewer (which found the same on `g-22`):

| ID | allocation A | allocation B |
|---|---|---|
| `g-21` | `LSQParentCL:234` — frontier **advance conditions not proven monotone** (matches the register) | `PhysicalStoreQueue:296` + `VirtualStoreQueue:238` — **"the parent's side of G-3/G-1 is unedited"** |
| `g-22` | `PhysicalStoreQueue:294` — the **RAW once-per-entry fire guard** (matches the register, `audit…consolidated.md:77`) | `StoreSetCL:185` — the **four StoreSet predictor sizes' Block §2 home** (matches `fixlog_2026-10-06-textpass-P-parent-support.md:70`) |

Both collisions are between **different families** in the **same wave**, and in
each case the register recorded only one side — so the register silently
absorbs the other. An ID is the handle every review, ruling and fixlog passes
around; one that resolves to two unrelated gaps makes the trail unusable, and
it is the **second** wave in which the ID space has been corrupted (the first
was the `g-8` tombstone retraction in the same file's CORRECTIONS section).

**Resolution:** renumber the four colliding uses into distinct IDs, add a
tombstone row per rename to the register, and add a register-level invariant
(no ID used for two statements) to the LSQv2 record convention.

### MC-3 — `[g-21]` denotes two unrelated things. **HIGH** (record-layer collision)

| Site | What `[g-21]` denotes |
|---|---|
| `LSQv2_LSQParentCL_SubBlock_Spec.md:234` | the three frontiers' **advance conditions are stated but not proven monotone** (PAR-21; a test obligation) |
| `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:296` | **"the parent's side of G-3/G-1 is unedited"** |
| `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:238` | the same — **"the parent's side of G-3/G-1 is unedited"** |

Verified: `grep -n "g-21" block_spec_cl/LSQv2_*.md` returns exactly these three
sites. The consolidated register (`reviews/audit_2026-10-04-gate2-consolidated.md`
§"GAP REGISTER — post-2026-10-06") lists **one** `g-21` ("frontier monotonicity
asserted not proven"), so it matches the parent's use and silently absorbs the
PSQ/VSQ use. The prior record already retracted a gap-ID defect of this shape
(the `g-8` tombstone). An ID that resolves to a *routing gap* in one file and a
*test obligation* in another is not a usable handle.

---

## 2. Cross-family seams

### MC-3 — the "parent is unedited" residue: **stale flags contradicting the parent file, three waves after the fix**. **HIGH**

`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:296` and
`LSQv2_VirtualStoreQueue_SubBlock_Spec.md:238` both state, as live text:

> the **parent's publication table** (parent §3.4) still lists the three old
> frontiers and names no `retire_ready` row, and its `st_addr_ready_frontier`
> row does not carry the barrier clause … the parent spec **must** add the
> `retire_ready` row, extend its frontier list to four, and state the barrier
> clause on the `st_addr_ready` row. **Also:** the parent's §3.6 `[g-R5-facts]`
> note still describes the carrier as unflagged, which G-3 resolves.

Every clause is false at HEAD:

| Claim | Reality (file:line) |
|---|---|
| parent lists three frontiers | parent `:195` — "The **four** ordering frontiers — `st_addr_ready`, `drain`, `visibility`, `retire_ready`"; `:140` carries the `retire_ready_frontier` row |
| parent's `st_addr_ready_frontier` row has no barrier clause | parent `:137` carries it ("and it also holds at a barrier VSQ entry until `barrier_processed`") |
| parent's `[g-R5-facts]` note still flags the carrier | parent `:169` — "**[g-R5-facts — CLOSED (ADR §14 G-3)]**" |

The two specs are in the **same family (S)** and were edited in the **same wave
as the parent** (`f06637c911`); the parent row landed and the two flags that
pointed at it were not struck. This is exactly the defect class the closure
reviews named as pattern (c) — *retired text surviving in the sibling file the
fix wave did not visit* — recurring one wave later, in the sibling the wave
*did* visit. It is the third consecutive wave with a "verification: confirmed
fixed" claim that a direct grep falsifies.

**Resolution:** strike both notes; the parent's G-3/G-7 half is landed. Keep
only the residual that is genuinely open (`[g-dealloc-source]`'s W-row, and
parent `[g-21]`'s monotonicity test) and say so.

### MC-4 — the frontier **name** diverges across the set. **MEDIUM**

ADR 0043 §11 and the Block §0 row are careful that the four frontiers are
**VSQ-id prefix pointers**. The canonical spellings as *Block §0* states them
are the short forms `st_addr_ready`, `drain`, `visibility`, `retire_ready`;
the `_frontier` suffix appears in Block's own prose and in the parent's
publication table. Occurrence counts (`grep -c`, per file):

| name | Block | Parent | RAW | LRQ | PSQ | StoreSet |
|---|---|---|---|---|---|---|
| `st_addr_ready_frontier` | 0 | 2 | 7 | 0 | 1 | 3 |
| `st_addr_ready` (bare) | 5 | 5 | 0 | 7 | 7 | 0 |
| `retire_ready_frontier` | 0 | 5 | 0 | 0 | 0 | 0 |
| `retire_ready` (bare) | 13 | 2 | 1 | 0 | 13 | 0 |

Not a defect on its own — the terms are recognisably the same — but the set
has no stated equivalence rule, and RAW (which R5 makes the *primary* consumer
of the visibility key) mentions `visibility_frontier` 19 times while never
mentioning `st_addr_ready` at all after the R5 re-key. An RTL author grepping
one spelling misses the other three files.

**Resolution:** one row in Block §0 — "the four frontier symbols are
`st_addr_ready` / `drain` / `visibility` / `retire_ready`; the `_frontier`
suffix and the `_ptr` legacy form denote the same pointer" — then normalize.
(The `set_canWB` → `set_can_wb` normalization in `343ccf84b6` is the precedent.)

### MC-5 — every cross-spec `§N` citation resolves. **clean (verify)**

Re-ran the mechanical check the earlier waves did not: extract every
`<Doc> §<n.m>` citation from the 15 specs, resolve `<Doc>` through the Block
§3.7 alias table, and test `<n.m>` against the target file's heading set.
**One** unresolvable citation:

- `LSQv2_VectorLSQ_SubBlock_Spec.md:205` cites "Block §1.2's `VLoadPorts` row".
  `LSQv2_Block_Spec.md` §1 is "Scope and Role" with no subsections; the
  `VLoadPorts` row is in **Block §2.3**. **EDITORIAL** — and note it is a
  citation the fix wave itself introduced (the L10 note).

### MC-6 — `allValid` is defined set-wide. **clean (verify)**

The closure review's finding F ("`allValid` is defined nowhere … grep: 0")
is **fixed**: Block §0 now carries the row `allValid := addrValid ∧ dataValid`
with both conjuncts, their owners and setters, and the drain-eligibility
expression it gates. Verified by reading Block §0.

---

## 3. Ports, geometry and sizing

### ~~MC-7 — G-2's 5th frozen extension is recorded but not specified.~~ **RETRACTED by the main agent — this finding was WRONG. Corrected to MC-7c.**

**Retraction.** The main agent first read Block §2.6's cross-reference to "the
frozen 64-bit `StoreToDCacheReq.data`" and a `[g-5] CLOSED` marker as evidence
that the extension had been *declared* closed but never *specified*. That was a
mis-read: Block §2.1's `ElemDataW` row (`LSQv2_Block_Spec.md:146`) specifies it
in full — "`StoreToDCacheReq` gains a **`VLENB`-wide beat-data field** plus the
per-byte bank-address map (the byte-key set) … the **D-Cache read/write data
width aligns to `VLEN`** … At VLEN=128 the beat field is 16 B; the scalar field
stays 64 bit" — and Block §3.1's `dcache_store_pa_req` row (`:250`) carries the
same in the port payload. The bank geometry is likewise homed: `BankAddrW`
(Block §2.1), `VLENB` = "the dcache bank count" (Block §2.1), `BytePresentW`
(Block §2.1). The ADR's §1 geometry is therefore **faithfully translated**; the
`[g-5] CLOSED` marks are correct. No action.

Recorded here rather than deleted, because the whole point of this review is
that "verified" claims must survive an adversarial re-read — including the main
agent's own.

### MC-7c — Block §3.1's `StoreToDCacheReq` row does not type its two changed fields. **LOW**

The only surviving grain of MC-7. Block `:250`'s payload row names `data` and
`bank_map` and explains them in prose, but this is the **frozen-interface port
table** — the row that the D-Cache/TB side is built against — and it gives no
type or width for either (`data`: `VLENB` bytes? bits? `bank_map`: a
`BytePresentW`-wide bitmap? a per-byte `BankAddrW` vector?). Block §2.1 types
the width and `BankAddrW` types the element; the port row should cite them.
**EDITORIAL/LOW.**

### MC-7d — the TB is the one file still calling `[g-5]` unresolved. **MEDIUM**

`LSQv2_TestbenchInjection_Spec.md:104` and `:74` both still say `[g-5]` is
**"flagged … The Block resolution (none stated — flagged there) governs"**,
while Block §2.1/§3.1, parent §8, PSQ §8 and StoreUnit §8 all mark it
**CLOSED by G-2**. So the set asserts both "approved" and "none stated" about
the same port. The TB is in the **P family** — edited in the same wave that
applied G-2 elsewhere — and it is a genuine miss (the parent reviewer reached
the same file for the `tlb_walk_done`/epoch issue, PAR-4).

### MC-7b — the beat **byte count** is where the set, not the ADR, is silent. **HIGH**

I first framed this as an ADR self-contradiction (one 64 B line cflow vs a
`VLENB`-byte beat at VLEN=128 ⇒ 16 B). **That framing was wrong and is
withdrawn:** `VLENB` at VLEN=128 *is* 16, so one cflow beat = 16 B is the ADR's
own arithmetic, and the bank's 4 line-positions at `BankAddrW=2` are covered by
the 4 beats the *drain* issues. There is no contradiction in the ADR.

What survives is a **spec-side silence with a real downstream consequence:** no
spec states **how many beats a cflow takes** (`VLENB` bytes per beat ⇒ 64/`VLENB`
beats per 64 B line: 4 at VLEN=128, 2 at 256, 1 at 512). ADR §2a and PSQ §3.5
bound "up to K = `DcacheWritePorts` beats in flight **within one VSQ entry**",
and the whole point of the `K`-beat discipline, the `test_drain.py` assertion
("K = `DcacheWritePorts` beats in flight within one VSQ entry") and the Q-8
window re-baseline is to let several of one entry's cflows be in flight. If a
cflow is itself multi-beat at VLEN ≤ 256, that bound needs a second dimension
(beats-per-cflow × cflows-in-flight) or it is violated by a single cflow; if it
is not, the spec should say so. The set also never states the D-Cache **line
ownership / port sharing** rule the G-2 width change implies (Block §2.1 and §7
state the width, not the port).

**Resolution:** state the beats-per-cflow count (and its VLEN dependence) in
Block §2.1 beside `ElemDataW`/`BankAddrW`, and make §2.6/the K-beat assertion
explicit about which dimension `K` bounds.

**Why MC-7c/d/b are not `[g-*]` items:**
an ADR-silent point. Here the ADR is *not* silent — it rules the extension — but
the ruling never became a port row or a geometry row, and the gap note that
used to carry it was struck as closed. The store-drain path therefore has an
approved interface it cannot be built against, and the closure reviews' own
"g-5 is the one that gates the whole store datapath" is left half-resolved.

**Resolution:** add the two rows — a `StoreToDCacheReq`/`LoadToDCacheReq`
beat-field row with the `VLENB` data field + bank-key set, and a Block §2.1
bank-geometry row (`banks = VLENB`, `bankaddr` width, the line-offset relation,
`K = DcacheWritePorts`) — then re-point the `[g-5] CLOSED` notes at them.

### MC-8 — `RAWSize`/`RARSize` sizing: `343ccf84b6` supersedes the plan-set's numbers; the plan-set does not say so. **MEDIUM**

ADR §11 (credit-metered sizing) rules: *"no instruction-level PSQ constraint;
RAR/RAW are throughput knobs (occupancy ≤ LRQSize), hard rule ≥ 2"*. Block §2.6
implements exactly that (`RARSize ≥ 2` / `RAWSize ≥ 2`, "the only hard rule").

The plan-set still carries the **superseded** numbers as its Gate-2 rows:
- §5 Gate 2: `B-11` → *"`RAWSize ≥ MaxFlowNum`; `RARSize ≥ 2·MaxFlowNum`"*
- §3.4's capacity table (RAW aligned 56 vs 64 at VLEN=512 → ✗, etc.)

The plan-set's Status line claims the 2026-10-06 pass is applied and ADR 0043 is
binding, so a reader is told the table is superseded — but §3.4's table is not
struck and §5's `B-11` row is not marked, which is precisely the failure mode
the ADR's own Consequences asks for ("Naming sweep at Gate 2"). The Gate-4 row
(`B-11 (sizing)`) and §3.4 read as live instructions to an implementer choosing
a parameter value.

**Resolution:** strike §5 Gate 2's `B-11` row and §3.4's table with a note that
ADR §11's `≥ 2` rule supersedes them; or state in §3.4 that the table is
historical. (The plan-set's own header already declares the *vector* sections
historical — this is the same treatment applied to the sizing sections.)

---

### MC-11 — `is_before` / `is_not_before` is the set's core ordering primitive and is defined nowhere. **MEDIUM**

Verified independently of the Block reviewer: `grep` for any definition of
`is_not_before` / `is_before` across the 15 specs, ADR 0043 and CONTEXT.md
returns **nothing** — no `:=`, no "defined as", no row. It is used as the sole
comparison in the ordering rules the whole cflow era rests on: `is_not_before(drain,
block_ref)`, `is_not_before(visibility_frontier, sq_snap)`, `¬is_before(ld_wb_ptr,
lq_idx)`, the `C_SMF` disjunction, the AMO-DRAIN gate, the RAR free law. Total
~42 occurrences (RAW 10, LRQ 10, Block 6, others 1–3).

The semantics are *inferable* from ADR 0042's age-key anchor law and the
`sq_snap` / `sq_phys_idx` rows (it is a cyclic half-range comparison over VSQ
ids), but a spec set whose every ordering gate is written with an undefined
predicate is not self-contained, and the read direction (`is_not_before(x, y)`
= "x is older-or-equal to y"?) is exactly the kind of thing an implementer gets
backwards.

**Resolution:** one Block §0 row defining both forms, their direction on the
cyclic VSQ-id space, and their relation to ADR 0042's anchor law.

## 4. Mechanisms the set asserts but does not prove

### MC-12 — G-12's carrier is owned by **no file**: the Q-5′ ordering-mark table. **BLOCKER**

Confirmed independently (and found by the parent reviewer as its PAR-1). ADR §14
G-12 rules that the vector uop's ordering marks — `sq_snap`,
`ss_dep{valid, sq_idx, strict}`, `aq_class`, `strictly_ordered`, `pc` — ride
"the **Q-5′ dispatch-latched pending table**". At HEAD:

| File | What it says | Verified |
|---|---|---|
| Block `:337` | "latched by **the parent's** Q-5′-class pending table (keyed `lq_idx`) at `insert_load`/`insert_store`" | yes |
| Parent `:71` (W18) | the table rides "**Block §3.6**" (i.e. defers to Block) | yes |
| Parent — every other site | **no** W-row, **no** §2 state row, **no** §1.2a row names the table; `grep ss_dep\|strictly_ordered` in the parent = **0/0** | yes |
| LoadUnit | reads `ss_dep`/`sq_snap` from the table at its per-uop gate | yes |

So Block says the parent owns it, the parent says Block owns it, and neither
specifies it. LoadUnit §3.3 #1's per-uop gate — which ADR §11 Q21/Q38/A-4 makes
the replacement for the retired `st_data_ready_vec` — reads a table with no
producer. Unlike a `[g-N]` flag, this is a **ruled** mechanism (G-12) with a
circular ownership statement, so it is a defect rather than an open item. It is
BLOCKER-class for the same reason the closure reviews rated the unhoused-data
seams: the scalar Batch-1 path does not need it, but vector dispatch is
unimplementable until it is homed.

**Resolution:** rule the home (the parent's W1 path is what G-12's own text
says), then add the parent state row, the `insert_load`/`insert_store` fire
sites, and the LoadUnit read site's citation.

### MC-9 — the bank-conflict split has no "no two cflows per (uop, line, bank-address)" test. **MEDIUM**

ADR §1's geometry is a *coalescing law*: cflows-per-(uop,line) = max bank
multiplicity, worst-case cflows per uop = the flow count. Block §7's test
obligations (verified) include the coalesce count and the peak/credit assertions
for `MaxFlowNum` and `PSQCredits`, but not the bank-multiplicity equality itself
— the property that makes `psLsElem ≤ nsLsElem` hold in the first place, which
is what the entire credit-conservation argument (G-9/G-10/g-20) rests on. If
the split law is wrong, the free list goes negative, which ADR §11 says "can
never" happen.

**Resolution:** add the assertion (cflows per (uop,line) == max bank
multiplicity; `psLsElem ≤ nsLsElem` per uop, adversarially over the bank
patterns) to Block §7 and to the PSQ/VectorLSQ test tables.

### MC-10 — the `[g-22]` RAW exactly-once question has a named correctness owner but no owner. **MEDIUM**

`LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:294` states the problem precisely:
ADR §5 legalizes `STA (site i) → evict to ORB → re-promote (site ii)`, and no
ruling says whether the second RAW fire is intended or whether
`raw_check_complete` is sticky. The note says the two candidate rules are stated
and **neither adopted**. But R1-amended's retire gate reads
`raw_check_complete` and `canWB` is squash-immune — so under rule (B) a re-fire
could arrive at an entry whose `canWB` is already set. The spec flags this
correctly and then takes no position, leaving a ruled mechanism (the retire
gate) with an unowned precondition.

**Resolution:** route `[g-22]` into the next grill as a *blocking-for-Batch-1*
item, not a throughput note — it is on the retire path.

---

## 4b. Family findings the main agent independently re-verified

Each of these was reported by a family reviewer and then re-checked directly by
the main agent against the working tree, so the consolidated verdict can carry
them without a second pass.

### MC-13 — **STO-1 (BLOCKER): the G-1 deferred fire cannot be formed by the structure that fires it.**

Ruling: ADR §14 G-1(i) — PSQ §3.9's fresh epoch-stamped-result handler ALSO
fires `store_addr_writeback` with the now-valid PA. Verified at HEAD:

- `PhysicalStoreQueue:208` — "this structure **fires `store_addr_writeback` for the entry's cflow slot**", "the payload carries the entry's now-**valid PA** (and its byte-present/`whole_line` fields, §3.6's payload shape)". So the PSQ is the fire site.
- `LoadQueueRAW:41` — the payload is `(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] …)`.
- `LoadQueueRAW:102` — P0's filter is `need_check[i] = … ∧ is_after(entries[i].rob_idx, S.rob_idx) ∧ …`. **`rob_idx` is load-bearing in RAW's own age compare.**
- `PhysicalStoreQueue` — `grep -c rob_idx` = **0**. The PSQ entry's `write_addr` slot tuple (`:40`) is `(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch, has_exception, cbo_class, is_sc)` — **no `rob_idx`** — and the §2 field tables carry `vsq_id`/`link_next` only. The VSQ exports the forward `vsq_id_of` but no reverse `rob_idx_of`.

**Consequence:** the closure reviews' #1 blocker is closed as a *rule* and
re-opened as a *payload*. The PSQ cannot populate the payload RAW dereferences.
**Resolution:** either widen the PSQ entry (or the §3.9 handler's inputs) with
`rob_idx`, or re-key RAW's age compare on `vsq_id` for this fire site and say
which.

### MC-14 — **STO-2 (HIGH): the `[g-20]` conserving composition asks the VSQ for a quantity it cannot compute.**

Verified at HEAD:
- `PhysicalStoreQueue:191` and `VirtualStoreQueue:129` both require `credit_return`
  to be, for a uop that reached STA, "**one per allocated `psLsElem` entry**".
- The VSQ's callee port list is `enq_alloc`, `retire_walk`, `cancel_after`,
  `set_barrier_processed`, `set_executed`, `set_can_wb` — **no STA-ack /
  `psLsElem` notification** — and its entry field table (`:75–:81`) has
  `nsLsElem` but **no `psLsElem`** field.
- Both files nevertheless forbid the PSQ to re-derive it ("this structure only
  adds it").

**Consequence:** a different asymmetry from STO-2's stated one, but the same
defect — the VSQ cannot distinguish a STA'd uop from a not-yet-STA'd one, so the
conserving composition is **unimplementable as homed**. On a post-STA cancel the
set returns either the whole `nsLsElem` (over-return by `Σ psLsElem`) or nothing
(under-return).

**Resolution:** the PSQ already knows `psLsElem` per entry at pop/clean time —
either let the PSQ compute the STA'd half (splitting the carrier), or add the
absent link (a VSQ `psLsElem` field written at STA).

### MC-15 — **STO-4 == MC-3.** The store reviewer reached the same two live
"the parent never published `retire_ready`" notes (`PSQ:296`, `VSQ:238`) as the
main agent's MC-3 and confirmed them false against `LSQParentCL:140/:137/:169`.
Two independent passes, same conclusion.

### MC-16 — the `[g-21]`/`[g-22]` collisions are what MC-3/STO-4 are *labelled* with.
See MC-3b. Worth noting together: the two false notes and the two double-allocated
IDs are the **same two lines** of the same two files.

## 5. What I verified clean (so it is not re-done)

| Check | Result |
|---|---|
| Working tree == `f06637c911` for the 15 specs | **clean** (`git diff --stat` empty) |
| CRLF / bare CR on all 15 specs | **0 / 0** on every file |
| Dead relative `.md` links from the 15 specs + ADR + plan-set | **0** |
| Cross-spec `§N` citations resolve | **1** exception (MC-5), 1 file:line |
| Every `[g-*]` in the specs also appears in the consolidated register | **clean** (0 unreferenced) |
| `allValid` defined | **clean** (Block §0 row) |
| CRLF/`test_strikes` — `st_data_ready_vec` has 0 readers (retired) | **clean** on the parent table (`:146` struck); residual mentions in RAW/LRQ/LoadUnit/PSQ/StoreSet/StoreUnit are supersession notes — family reviewers to confirm (see brief §4.5) |
| Block §7's `LSQv2_<Block>_Test_Plan.md` requirement | **0 of 15 exist** — `docs/block_testplan/` holds BAC/BPredUnit/Fetch/FTQ only. Confirmed still open (the closure review's item N was never actioned). **MEDIUM** |
| `RarIdxW` / `RawIdxW` / `ROBIdxW` / `LqIdxW` home rows | **absent from Block §2** while other specs cite Block §2 for them (Block reviewer BLK-03) — confirmed; the values are derivable, so MEDIUM |
| Block §7 sweep (c)'s pass condition | measured against a **stale** "six files" count (now 0) — confirmed; a §7 sweep whose pass condition cannot be met is the same class of defect the pass just fixed elsewhere |
| plan-set §1's eight cross-fix surfaces | resolved — §1 resolves them itself (one edit / serialized order / single author), and the fixes landed; no action |
| plan-set §3.1a's B-14/B-15/B-16 | **B-14 applied** (Block §3.5(a) #1 — "capped by `vl`-derived participation" deleted), **B-16 applied** (no live runtime-count text found), **B-15** is the P family's (TestbenchInjection) — reviewer to confirm |
| ADR §12 R2 single-owner credit contract | implemented consistently: `free_credits` in PSQ; `state_psq_credits` struck; parent reads combinationally (parent §2/§3.1/§3.4; LQSupport §1.1a) |
| 9-site reader-guard list | identical in ADR §5 and PSQ §3.3 (`:187`) — **clean** |

---

## 6. Severity roll-up (main-agent findings only)

| Sev | IDs |
|---|---|
| BLOCKER | MC-12 (G-12's Q-5′ table owned by no file) |
| HIGH | MC-1 (status.md stale), MC-3 (stale "parent unedited" ×2), MC-3b (`[g-21]`/`[g-22]` doubly allocated), MC-7b (beats-per-cflow never stated) |
| MEDIUM | MC-4 (frontier naming), MC-8 (plan-set superseded sizing live), MC-9 (no bank-conflict-split test), MC-10 (`[g-22]`-RAW unowned on the retire path), MC-11 (`is_not_before` undefined), MC-7d (TB still calls `[g-5]` unresolved), `block_testplan` absence, Block §2 width-home rows absent, Block §7 sweep (c) unmeetable |
| LOW | MC-7c (port row untyped) |
| EDITORIAL | MC-5 (`Block §1.2` citation) |
| RETRACTED | MC-7 (main agent's own mis-read — see §3) |
