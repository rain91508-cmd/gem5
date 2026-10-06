# LSQv2 spec set — main-agent review (2026-10-06)

**Artifact under review.** `f06637c911` (the 2026-10-06 closure-review text
pass + ADR 0043 §14 G-1…G-13) on top of `343ccf84b6` and `edcbfe4d96`.

**Verified precondition.** `git diff --stat f06637c911..HEAD -- block_spec_cl/
superpowers/` is **empty** — no spec byte has changed since `f06637c911`, so the
working tree *is* the artifact under review. Every finding below was established
by direct read or grep against that working tree; the check is stated for each.

**Scope of this report.** This is the **main agent's own review** — the
cross-cutting, record-layer and whole-set checks that no single family owns.
It is deliberately not a merge of the five family reports. Provenance is marked
per finding: `[own]` = found and established by the main agent; `[own, also
reported by <family>]` = the main agent reached it independently *and* a family
reviewer did, which is noted as corroboration, not as the source.

**Findings: 2 BLOCKER · 5 HIGH · 9 MEDIUM · 1 LOW · 1 EDITORIAL** (18), plus
one finding **retracted** by the main agent on re-read (MC-7) and recorded in
place.

---

## 1. Verdict

| Question | Verdict |
|---|---|
| **1. Faithful to ADR 0043 + the plans?** | **PASS.** Every mechanism I checked has a normative home with the ruled content, and the rules that earlier reviews found missing are genuinely landed — `allValid` is defined (Block §0), `st_data_ready_vec` is retired from the publication table, the R2 single-owner credit contract is consistent, the nine-site reader-guard list matches ADR §5 verbatim. |
| **2. Consistent?** | **FAIL.** Live contradictions survive across families, and the record layer certifies a consistency it does not have. |
| **3. Clear / self-contained / coherent?** | **FAIL at the margins.** One ruled mechanism has no owning file, one ruling's payload cannot be formed by the block told to fire it, and two of the set's most-used primitives (`is_not_before`, the beats-per-cflow count) are defined nowhere. |

**The single most important result.** This is the **third consecutive wave** in
which a "consistent end-to-end / ALL confirmed FIXED" certification did not
survive a direct grep. Both prior waves retracted the same class of claim in
their own CORRECTIONS sections, and the diagnosis recorded there — *the sweeps
are keyed on struck identifier spellings, while the residues are superseded
semantics under surviving names* — is still the correct one. This review adds a
second, distinct root cause:

> **The fix waves edit per-file and never re-read the sibling files that cite
> them.** The parent family added the `retire_ready` row in `f06637c911`; the two
> notes *pointing at that row* were written in the same wave and never revisited.

That one sentence accounts for MC-3, MC-1 and half of MC-3b, and it is why the
recommendation in §5 is to change the verification unit, not to run a fifth
text pass.

---

## 2. Findings — BLOCKER

### MC-12 `[own, also reported by parent]` — G-12's carrier table is owned by **no file**. 🔴

ADR §14 G-12 rules that the vector uop's ordering marks — `sq_snap`,
`ss_dep{valid, sq_idx, strict}`, `aq_class`, `strictly_ordered`, `pc` — ride
"the **Q-5′ dispatch-latched pending table**". Verified:

| File | What it says |
|---|---|
| Block `:337` | "latched by **the parent's** Q-5′-class pending table (keyed `lq_idx`) at `insert_load`/`insert_store`" |
| Parent `:71` (W18) | the table rides "**Block §3.6**" — i.e. defers to Block |
| Parent, every other site | **no** W-row, **no** §2 state row, **no** §1.2a row names it; `grep ss_dep\|strictly_ordered` in the parent = **0/0** |
| LoadUnit | reads `ss_dep` / `sq_snap` from the table at its per-uop gate |

Block says the parent owns it; the parent says Block owns it; neither specifies
it. LoadUnit §3.3 #1's per-uop gate — the replacement ADR §11 makes for the
retired `st_data_ready_vec` — reads a table with no producer.

This is **not** a `[g-*]` gap: G-12 *ruled* the carrier, so a circular ownership
statement is a defect. BLOCKER-class for the same reason the closure reviews
rated the unhoused-data seams — scalar Batch-1 does not need it, but vector
dispatch is unimplementable until it is homed.

**Resolution.** Rule the home (the parent's W1 path is what G-12's own text
says), then add the parent state row, the `insert_load`/`insert_store` fire
sites, and LoadUnit's citation.

### MC-13 `[own, also reported by store]` — G-1's deferred RAW fire cannot be formed by the block told to fire it. 🔴

ADR §14 G-1(i) rules that PSQ §3.9's fresh epoch-stamped-result handler ALSO
fires `store_addr_writeback` with the now-valid PA. Verified:

- `PhysicalStoreQueue:208` — "this structure **fires `store_addr_writeback` for
  the entry's cflow slot**", carrying "the entry's now-**valid PA**". The PSQ is
  the fire site.
- `LoadQueueRAW:41` — the payload is `(tid, stores: [(rob_idx, vsq_id,
  paddr(line), byte_present, whole_line)] …)`.
- `LoadQueueRAW:102` — P0's filter is `need_check[i] = … ∧
  is_after(entries[i].rob_idx, S.rob_idx) ∧ …`. **`rob_idx` is load-bearing in
  RAW's own age compare.**
- `PhysicalStoreQueue` — `grep -c rob_idx` = **0**. The `write_addr` slot tuple
  (`:40`) is `(vaddr, line_paddr, bank_map, size, memory_type, xlate_epoch,
  has_exception, cbo_class, is_sc)` — **no `rob_idx`** — and the §2 field tables
  carry `vsq_id`/`link_next` only. The VSQ exports the forward `vsq_id_of` but no
  reverse `rob_idx_of`.

**Consequence.** The closure reviews' #1 blocker is closed as a *rule* and
re-opened as a *payload*: the PSQ cannot populate the field RAW dereferences, so
the ordinary TLB-miss path still has no satisfiable `raw-check-complete`.

**Resolution.** Either widen the PSQ entry (or the §3.9 handler's inputs) with
`rob_idx`, or re-key RAW's age compare on `vsq_id` for this fire site — and say
which in both files.

---

## 3. Findings — HIGH

### MC-1 `[own]` — `status.md`'s Current Focus is false about the sections the pass edited. 🟠

`docs/status.md` `## Current Focus` (the 2026-10-06 entry) records, as the pass's
own outstanding finding:

> the **parent's publication table** (parent §3.4) still lists the three old
> frontiers and names no `retire_ready` row, and its `st_addr_ready_frontier`
> row does not carry the barrier clause.

**False at HEAD.** `LSQv2_LSQParentCL_SubBlock_Spec.md:140` carries the
`retire_ready_frontier` row, `:137` carries the barrier clause, `:222` records
the G-3 addition (read of parent §3.4, `sed -n '129,147p'`). The board was not
refreshed after the parent family landed its fixes — the same
record-lags-artifact failure diagnosed twice before.

**Resolution.** Refresh `status.md`'s Current Focus against HEAD; it is the first
thing the next session reads.

### MC-3 `[own, also reported by store]` — two live "the parent never published it" notes, contradicted by the parent. 🟠

`PhysicalStoreQueue:296` and `VirtualStoreQueue:238` both state, as live text,
that the parent's publication table "still lists the three old frontiers and
names no `retire_ready` row … the parent spec **must** add the `retire_ready`
row". Every clause is false:

| Claim | Reality |
|---|---|
| parent lists three frontiers | parent `:195` — "The **four** ordering frontiers"; `:140` carries the row |
| parent's `st_addr_ready_frontier` row has no barrier clause | parent `:137` carries it |
| parent's `[g-R5-facts]` note still flags the carrier | parent `:169` — "**[g-R5-facts — CLOSED (ADR §14 G-3)]**" |

Both files are in the same family and were edited in the **same wave** as the
parent. An implementer following them is sent to the direct PSQ→VSQ interface
**that G-3 explicitly rejects**. This is the defect class the closure reviews
named pattern (c) — *retired text surviving in the sibling the wave did not
visit* — recurring in the sibling the wave *did* visit.

**Resolution.** Strike both notes; keep only the genuinely open residual
(`[g-dealloc-source]`'s W-row, and parent `[g-21]`'s monotonicity test).

### MC-3b `[own]` — `[g-21]` and `[g-22]` are each allocated to two unrelated gaps. 🟠

| ID | allocation A | allocation B |
|---|---|---|
| `g-21` | `LSQParentCL:234` — frontier **advance conditions not proven monotone** (matches the register) | `PhysicalStoreQueue:296` + `VirtualStoreQueue:238` — "the parent's side of G-3/G-1 is unedited" |
| `g-22` | `PhysicalStoreQueue:294` — the **RAW once-per-entry fire guard** (matches the register, `audit…consolidated.md:77`) | `StoreSetCL:185` — the **four StoreSet predictor sizes' Block §2 home** (matches `fixlog_2026-10-06-textpass-P-parent-support.md:70`) |

Both collisions are cross-family, same wave, and in each case the register
recorded **one** side and silently absorbed the other. An ID is the handle every
review, ruling and fixlog passes around; this is the **second** wave in which the
ID space has been corrupted (the first was the `g-8` tombstone retraction in the
same file's CORRECTIONS section). Note the two false notes of MC-3 and the two
double-allocated IDs here are the **same two lines** of the same two files.

**Resolution.** Renumber the four colliding uses; add a tombstone row per rename
to the register; add the register-level invariant *no ID is used for two
statements*.

### MC-7b `[own]` — the beats-per-cflow count is never stated, and the K-beat discipline depends on it. 🟠

I first mis-framed this as an ADR self-contradiction; **that framing is
withdrawn** (see MC-7). What survives is spec-side silence with a real
consequence. No spec states **how many beats a cflow takes**: `VLENB` bytes per
beat ⇒ `64/VLENB` beats per 64 B line — 4 at VLEN=128, 2 at 256, 1 at 512.
ADR §2a and PSQ §3.5 bound "up to K = `DcacheWritePorts` beats in flight
**within one VSQ entry**", and `test_drain.py` asserts exactly that; the whole
point of the K discipline and the Q-8 re-baseline is to let several of one
entry's cflows be in flight. If a cflow is itself multi-beat at VLEN ≤ 256 that
bound needs a second dimension (beats-per-cflow × cflows-in-flight) or a single
cflow violates it. The D-Cache **line-ownership / port-sharing** rule the G-2
width change implies is likewise unstated (Block §2.1 and §7 state the width,
not the port).

**Resolution.** State the beats-per-cflow count and its VLEN dependence in Block
§2.1 beside `ElemDataW`/`BankAddrW`, and make the K assertion explicit about
which dimension `K` bounds.

### MC-14 `[own, also reported by store]` — the `[g-20]` conserving composition asks the VSQ for a quantity it cannot compute. 🟠

ADR §14 G-10 was **amended** after the S family caught that the literal
`Σ nsLsElem` over-returns; `PhysicalStoreQueue:191` and `VirtualStoreQueue:129`
now both require the conserving form — a **not-yet-STA'd** uop contributes its
whole `nsLsElem`, a uop that **reached STA** contributes "**one per allocated
`psLsElem` entry**". Verified:

- The VSQ's callee port list is `enq_alloc`, `retire_walk`, `cancel_after`,
  `set_barrier_processed`, `set_executed`, `set_can_wb` — **no STA-ack /
  `psLsElem` notification** — and its entry field table (`:75–:81`) has
  `nsLsElem` but **no `psLsElem`** field.
- Both files then forbid the PSQ to re-derive it ("this structure only adds it";
  "never a local re-derivation").

So the VSQ cannot distinguish a STA'd uop from a not-yet-STA'd one, and the
conserving composition is **unimplementable as homed**: on a post-STA cancel the
set returns either the whole `nsLsElem` (over-return by `Σ psLsElem`) or nothing.
The one ruling whose applied form contradicts its own authority's intent is
therefore also the one whose arithmetic does not conserve in hardware.

**Resolution.** The PSQ already knows `psLsElem` per entry at pop/clean time —
either let the PSQ compute the STA'd half (splitting the carrier), or add the
absent link (a VSQ `psLsElem` field written at STA).

---

## 4. Findings — MEDIUM / LOW / EDITORIAL

### MC-4 `[own]` — the frontier **name** diverges set-wide with no equivalence rule. 🟡

`grep -c`, per file:

| name | Block | Parent | RAW | LRQ | PSQ | StoreSet |
|---|---|---|---|---|---|---|
| `st_addr_ready_frontier` | 0 | 2 | 7 | 0 | 1 | 3 |
| `st_addr_ready` (bare) | 5 | 5 | 0 | 7 | 7 | 0 |
| `retire_ready_frontier` | 0 | 5 | 0 | 0 | 0 | 0 |
| `retire_ready` (bare) | 13 | 2 | 1 | 0 | 13 | 0 |

Recognisably the same pointers, but the set states no equivalence, and RAW —
which R5 makes the *primary* consumer of the visibility key — mentions
`visibility_frontier` 19 times while mentioning `st_addr_ready` **zero** times
after the re-key. An RTL author grepping one spelling misses three files.
**Resolution:** one Block §0 row fixing the four canonical symbols and declaring
the `_frontier` / legacy `_ptr` forms equivalent, then normalize (the
`set_canWB`→`set_can_wb` sweep in `343ccf84b6` is the precedent).

### MC-7d `[own]` — the Testbench is the one file still calling `[g-5]` unresolved. 🟡

`TestbenchInjection:104` and `:74` both still say `[g-5]` is **"flagged … The
Block resolution (none stated — flagged there) governs"**, while Block
§2.1/§3.1, parent §8, PSQ §8 and StoreUnit §8 all mark it **CLOSED by G-2**. The
set asserts both "approved" and "none stated" about the same port. The TB was
edited in the same wave.

### MC-8 `[own]` — the plan-set still carries ADR-superseded sizing as live instruction. 🟡

ADR §11 rules RAR/RAW "throughput knobs … hard rule ≥ 2"; Block §2.6 implements
exactly that. But the plan-set still carries the superseded numbers unmarked:
§5 Gate 2's `B-11` row (`RAWSize ≥ MaxFlowNum`; `RARSize ≥ 2·MaxFlowNum`) and
§3.4's capacity table. The plan-set's Status line declares the pass applied, so
a reader is told it is superseded — while both sections read as live instructions
to an implementer choosing a parameter value.
**Resolution:** strike them with a supersession note, as the plan-set's own
header already does for its vector sections.

### MC-9 `[own]` — no test for the bank-conflict **split law**. 🟡

ADR §1's geometry is a coalescing law — cflows-per-(uop,line) = max bank
multiplicity, worst case = the flow count. Block §7's obligations cover the
coalesce count and the `MaxFlowNum` / `PSQCredits` peaks, but **not** the
multiplicity equality, which is the property that makes `psLsElem ≤ nsLsElem`
hold — and that invariant is what the entire credit-conservation argument
(G-9/G-10/g-20) rests on. If the split law is wrong the free list goes negative,
which ADR §11 says "can never" happen.
**Resolution:** add the adversarial assertion to Block §7 and the PSQ/VectorLSQ
test tables.

### MC-10 `[own]` — the `[g-22]` RAW exactly-once question sits on the retire path, unowned. 🟡

`PhysicalStoreQueue:294` states it precisely: ADR §5 legalizes `STA (site i) →
evict to ORB → re-promote (site ii)`, no ruling says whether the second fire is
intended or whether `raw_check_complete` is sticky, and the note adopts neither
rule. But R1-amended's retire gate *reads* `raw_check_complete` and `canWB` is
squash-immune, so under the re-fire rule a second fire reaches an entry whose
`canWB` is already set. The spec flags this correctly and then takes no
position, leaving a ruled mechanism with an unowned precondition.
**Resolution:** route it into the next grill as **blocking-for-Batch-1**, not a
throughput note.

### MC-11 `[own, also reported by block]` — `is_before` / `is_not_before` is defined nowhere. 🟡

`grep` for any definition across the 15 specs, ADR 0043 and CONTEXT.md returns
nothing — no `:=`, no "defined as", no row. It is the sole comparison in the
ordering rules the cflow era rests on: `is_not_before(drain, block_ref)`,
`is_not_before(visibility_frontier, sq_snap)`, `¬is_before(ld_wb_ptr, lq_idx)`,
the `C_SMF` disjunction, the AMO-DRAIN gate, the RAR free law — ~42 occurrences
(RAW 10, LRQ 10, Block 6, rest 1–3). The semantics are inferable from ADR 0042's
anchor law, but the **read direction** is exactly what an implementer gets
backwards.
**Resolution:** one Block §0 row defining both forms, their direction on the
cyclic VSQ-id space, and their relation to ADR 0042.

### MC-17 `[own]` — Block §7 requires 15 test plans; 0 exist. 🟡

Block `:371` requires `docs/block_testplan/LSQv2_<Block>_Test_Plan.md`. **0 of 15
exist** — the directory holds BAC/BPredUnit/Fetch/FTQ only. The closure review
raised this and it was never actioned.

### MC-18 `[own, also reported by block]` — Block §2 is cited for width rows it does not carry. 🟡

`RarIdxW` / `RawIdxW` / `ROBIdxW` / `LqIdxW` are cited to Block §2's "one width
home" table by sibling specs, and the table has no rows for them. The values are
derivable, so the impact is an authority-role gap rather than a wrong number.

### MC-19 `[own, also reported by block]` — Block §7 sweep (c)'s pass condition cannot be met. 🟡

Sweep (c) is measured against a stale "six files" count (now 0), and its
condition references the missing §2 rows of MC-18 — so the sweep that exists to
catch exactly that defect cannot pass as written. Same class as the seven false
sweeps the pass just replaced.

### MC-7c `[own]` — Block §3.1's port row does not type its two changed fields. 🔵

`Block:250` names `data` and `bank_map` in prose but gives no type or width —
and this is the **frozen-interface port table** the D-Cache/TB side is built
against. Block §2.1 types the width and `BankAddrW` types the element; the port
row should cite them.

### MC-5 `[own]` — one cross-spec `§N` citation does not resolve. ⚪

I ran the mechanical check: extract every `<Doc> §<n.m>` citation from the 15
specs, resolve `<Doc>` through the Block §3.7 alias table, test `<n.m>` against
the target's heading set. **One** failure —
`VectorLSQ:205` cites "Block §1.2's `VLoadPorts` row"; Block §1 has no
subsections and the row is in **§2.3**. Introduced by the fix wave itself (the
L10 note).

---

## 5. Retraction — recorded, not deleted

### ~~MC-7 — G-2's 5th frozen extension is recorded but not specified.~~ **RETRACTED: this finding was wrong.**

I first read Block §2.6's cross-reference to "the frozen 64-bit
`StoreToDCacheReq.data`" plus a `[g-5] CLOSED` marker as evidence that the
extension had been declared closed but never specified. That was a mis-read:
Block §2.1's `ElemDataW` row (`:146`) specifies it in full — "`StoreToDCacheReq`
gains a **`VLENB`-wide beat-data field** plus the per-byte bank-address map (the
byte-key set) … the **D-Cache read/write data width aligns to `VLEN`** … At
VLEN=128 the beat field is 16 B" — and Block §3.1's `dcache_store_pa_req` row
(`:250`) carries it in the port payload. The bank geometry is homed too
(`BankAddrW`, `VLENB` = "the dcache bank count", `BytePresentW`). **The ADR's §1
geometry is faithfully translated; the `[g-5] CLOSED` marks are correct; no
action.** Retained because a review that demands "verified" survive adversarial
re-reading must apply that bar to itself.

---

## 6. What I verified clean (so it is not re-done)

| Check | Result |
|---|---|
| Working tree == `f06637c911` for the 15 specs | **clean** (`git diff --stat` empty) |
| CRLF / bare CR on all 15 specs | **0 / 0** every file |
| Dead relative `.md` links from the 15 specs + ADR + plan-set | **0** |
| Cross-spec `§N` citations resolve | **1** exception (MC-5) |
| Every `[g-*]` used in a spec also appears in the consolidated register | **clean** (0 unreferenced) |
| `allValid` defined | **clean** — Block §0 row `allValid := addrValid ∧ dataValid`, both conjuncts, owners, the drain-eligibility expression it gates |
| ADR §12 R2 single-owner credit contract | **clean** — `free_credits` in the PSQ; `state_psq_credits` struck; parent reads combinationally with no credit FF |
| Nine-site reader-guard list | **clean** — identical in ADR §5 and `PhysicalStoreQueue:187` |
| `st_data_ready_vec` retired from the publication table | **clean** — parent `:146` struck; residual mentions elsewhere are supersession notes |
| plan-set §1's eight cross-fix surfaces | **clean** — §1 resolves them itself; the fixes landed |
| plan-set §3.1a's B-14 / B-16 | **clean** — B-14's "capped by `vl`-derived participation" deleted; no live runtime-count text found |
| `[g-*]` honesty overall | **clean** — 37 IDs, all genuine ADR-silent points, none invented (two are double-allocated: MC-3b) |

---

## 7. Severity roll-up

| Sev | IDs |
|---|---|
| **BLOCKER** | MC-12 (G-12's table owned by no file), MC-13 (G-1's fire cannot be formed) |
| **HIGH** | MC-1 (`status.md` false), MC-3 (two live "parent unedited" notes), MC-3b (`[g-21]`/`[g-22]` doubly allocated), MC-7b (beats-per-cflow unstated), MC-14 (`[g-20]` composition unimplementable) |
| **MEDIUM** | MC-4, MC-7d, MC-8, MC-9, MC-10, MC-11, MC-17, MC-18, MC-19 |
| **LOW** | MC-7c |
| **EDITORIAL** | MC-5 |
| **RETRACTED** | MC-7 (main agent's own mis-read) |

---

## 8. Recommendation

1. **The two BLOCKERs are unhoused producers, not design questions.** Home
   G-12's pending table in the parent (state row + fire sites + the LoadUnit
   read citation). Give G-1's deferred fire its age key — either widen the PSQ
   entry with `rob_idx` or re-key RAW's compare on `vsq_id` for that site.
2. **Then MC-14**, the one ruling whose applied form contradicts its own intent.
3. **Then the HIGH/MEDIUM list**, with one rule added to the wave discipline:
   *when you edit file X, re-grep every file that cites X.* That single rule
   closes MC-3, MC-1, MC-7d, MC-18 and half of MC-3b — the entire "sibling not
   revisited" class, which is the class that has survived three waves.
4. **Change the verification unit — the systemic fix.** Four waves of
   file-scoped sweeps have produced four "clean" certifications and four
   retractions. The unit should be the **W-row / producer→consumer seam**, and
   the check mechanical: *for every published or consumed name, assert a
   producer row exists, and that every field the consumer dereferences is in the
   producer's payload.* MC-12, MC-13, MC-14 and MC-7d are all found by that one
   assertion, and all four survived every prose audit to date.
5. **Re-verify the record layer against the artifact before any further
   "closed" claim** — `status.md` (MC-1), the ADR/plan-set Status lines (MC-8),
   the ID space (MC-3b), and delete the "consistent end-to-end" sentence from
   `status.md` and the `f06637c911` message until items 1–2 land.
6. **Do not re-open any settled mechanism.** None of these 18 findings is a
   mechanism disagreement; the fidelity verdict stands.
