# Block+PSQ panel — LSQv2 final review (2026-10-06)

Panel 1 of 6. Object: `LSQv2_Block_Spec.md` (618 lines) + `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` (297 lines) at HEAD (verified byte-identical to f06637c911 via `git diff f06637c911 HEAD -- block_spec_cl/` = empty). Authority read in full: ADR 0043 §1–§14; response doc rows A–O + §5b. Every claim below was checked in the text, not in the fix logs.

## 1. Resolved-verification table

| Item | Verdict | Evidence |
|---|---|---|
| [B] `visibility` definition carries R5's check-complete conjunct | RESOLVED | PSQ:200 — "never passes a VSQ entry that (a) has any cflow outside the real PSQ … or (b) whose RAW check has not completed … and is not drained"; Block:48, Block:79 (I18), Block:339 all state "(PSQ-resident ∧ its RAW check complete)"; the old "near-equivalent" claim is withdrawn (PSQ:200, test differential PSQ:254) |
| [H] `st_addr_ready` barrier clause | RESOLVED | PSQ:197 "and it also holds at a barrier VSQ entry until `barrier_processed`"; Block §6.5 companion (2) :478; parent :137. Residue: Block's own §0 definition site (:48) omits it — C2-2 below |
| [F] `allValid` defined | RESOLVED | Block:42 `allValid := addrValid ∧ dataValid`, conjuncts PSQ-owned (PSQ:94/:96); uses consistent (PSQ:157 eligibility, PSQ:246) |
| [E] `uop_id` single definition | RESOLVED | Block:41 the ONE record key `(entry_id, uop_idx)`; :24/:34/:309/:321/:464/:472 consistent; architectural pair `(rob_idx, uopIdx)` kept distinct and bridged by `vsq_id_of`/`lq_idx`; struck table :582 records the merge. No surviving `(rob_idx, uopIdx) = uop_id` claim |
| [K] Block §3.5(a) `field_idx`/`chunk_idx` | RESOLVED | Block:290–294, both fields with the Q-4 rationale; :307 SEGMENT row uses them |
| [N] Block testplan obligations | PARTIAL | §7 no longer cites the test-plan docs, but §4 :371 still says "Test plans: `docs/block_testplan/LSQv2_<Block>_Test_Plan.md`" — the directory does not exist (verified) and no flag marks the promise |
| G-1(i) deferred RAW fire at §3.9 | RESOLVED | PSQ:208 fires `store_addr_writeback` with the now-valid PA, new-epoch-tagged, replacing (not duplicating) the pre-TLBI slot, once per (cflow, epoch); three-site enumeration PSQ:183, Block:471, Block:505 |
| G-1(ii) "outcome OR vacuous" carve-out | RESOLVED | PSQ:149/:208 (vacuous for `has_exception`/NC; "mark is set regardless of has_exception" :145); Block:45/:444/:505; fault path retires + no-op pop with no RAW call — no head stall |
| G-2 the 5th frozen-port extension | RESOLVED | Block:146 (ElemDataW row closes [g-5]), :249–250 (VLEN data width; `VLENB` beat + `bank_map`); PSQ:60/:159–160; one beat per cflow, PSQ:234; tombstone PSQ:284 |
| G-3 `retire_ready` fourth frontier | RESOLVED (with F1-1 below) | Block:48/:335/:444/:474/:207; PSQ:52/:149/:199/:225; parent :140 now carries the row (PSQ §8 [g-21] flag is stale — C2-1) |
| G-9 data-only ORB credit | RESOLVED | PSQ:112 (no fifth mutator; four-mutator list exhaustive :110), :122 (both "and its credit" clauses deleted), :191 (cancel frees it with no separate credit) |
| G-10 cancel credit carrier | RESOLVED | PSQ:44 payload `(tid, boundary_vsq_id, credit_return)`; :191 conserving composition (outstanding at cancel); cross-pointing sentences deleted; [g-20] honestly flags the arithmetic for ratification :293 |
| R1-amended three-conjunct gate | RESOLVED | Three conjuncts counted at PSQ:43/:145(i–iii), Block:57/:65/:444/:474; Block:49 names the G-3 carrier |
| R4 RETIRE vs FREE/DEALLOC | RESOLVED | PSQ:56/:167 (drained∧freed∧ORB-empty = FREE; retire never clears `allocated`), :271; Block:444 ("The entry stays `allocated` — retire does not clear it")/:446/:501 |
| Liveness invariant (ADR §13) | RESOLVED | Block:79/:473; PSQ:21/:155/:175–178; the no-deadlock chain is actually argued from stated mechanics (ORB no D-Cache interface, promote-oldest/evict-youngest, drain frees slot ⇒ promotion) — two clarity caveats, L1-2 |
| Reader-guard 9-site list | RESOLVED | PSQ:187 enumerates 9 (forward query, RAW P0/P1/P2/P3, C_SMF block_ref, frontier advance, drain comparator, LFST walk); Block:79 carries the identical set (RAW P0–P3 grouped) |
| ADR §1 bank geometry | RESOLVED | Block:33, PSQ:15 (banks=VLENB; bankaddr=log2(64/VLENB); offset = n + VLENB·bankaddr; conflict split; worst case = flow count) |
| ADR §2 credits / masked-off | RESOLVED | Block:62/:206; PSQ:16/:74–75/:110; born-`vec_inactive` appears only in struck/superseded text (grep-verified) |
| ADR §2a drain order | RESOLVED | PSQ:153 (VSQ order, K= DcacheWritePorts, storesInFlight = allocated cflows); Block:178/:445 |
| ADR §5 ORB | RESOLVED | PSQ:173 (full swap incl. addr-ready evictions; never forwards/never translates); free-counter init PSQ+ORB Block:39/:160, PSQ:74 |
| ADR §7/§11 scalar UQ, vector raises | RESOLVED | Block:56/:86/:104/:276; PSQ:19/:161/:233; vector unaligned raises stated both files |
| ADR §8 STD routing | RESOLVED | Block:327/:472 (vstd[uop], element→cflow map, STD-before-STA data-only entry); PSQ:23/:41/:122 |
| ADR §10 six companions | RESOLVED | Block:478 lists all six; PSQ:171 supersession note; struck PSQ barrier/vec_inactive classes :102/:165 |
| ADR §11 TLBI/CBO/credit-edge | RESOLVED | PSQ:25/:204–210; Block:486; CBO real entries PSQ:116/:162; credit-edge + NSQ slack Block:62/:470 |
| ADR §14 G-13 boundary | RESOLVED (non-contradiction) | Block:56/:276 and PSQ:161 keep the UQ = high-side-PA sequencing home; xhold/re-inject stays in StoreUnit; neither file claims more |

## 2. New findings

### F1 (blocker)

**F1-1 — `retire_ready`/`cflow-resident` have no drained/retired escape: the amended R1 gate wedges after the first store drain.**
- Where: Block:48 ("`retire_ready` = the oldest VSQ entry not yet (all cflows PSQ-resident ∧ RAW check complete)"); PSQ:199 (same); PSQ:148 (`cflow-resident: true ⟺ every cflow linked to the VSQ entry holds a real PSQ entry (allocated, ps_idx-housed)`); corroborated by parent:215 ("`retire_ready_frontier` is `visibility_frontier` minus the drain conjunct").
- Quote (PSQ:148): "`cflow-resident`: true ⟺ every cflow linked to the VSQ entry holds a **real PSQ entry**".
- Why it breaks the seam: R1 head-early retires the head, then its cflows drain and are freed (`allocated` cleared, PSQ:92/:167). After the pop, the ⟺ definition makes `cflow-resident` **false** for that VSQ entry (freed cflows hold no real PSQ entry) and names no event that re-sets it ("flips true on the promotion event … or on the fresh epoch-stamped result" — :148). A drained entry is therefore "not (all cflows PSQ-resident ∧ check-complete)" forever, so `retire_ready` — which, unlike `visibility` (:200 "and is not drained") and `st_addr_ready` (:197 "PSQ-resident or drained"), has **no drained escape** — holds at every drained head, and the retire walk can never fire `set_can_wb` for the next uop. The parent's own test formula ("minus the drain conjunct") formalizes exactly the wedging reading. Every retired store drains, so this is the gate's main path, not a corner.
- Fix direction (text-level): give the fact family the same escape the sibling frontiers carry — either (a) `retire_ready` never holds at a retired or drained entry (add "or drained/already retired" to Block:48/PSQ:199), or (b) declare `cflow-resident` **sticky once reached** (pop and cancel are its only clearers), which also serves [g-22]'s stickiness need. One sentence in each of Block §0, PSQ §3.4, PSQ §3.8.

### C1 (broken seam)

**C1-1 — the frontier facts are vacuously true before STA (zero cflows): `st_addr_ready` passes a not-yet-STA'd store.**
- Where: Block:48 ("`st_addr_ready` = the oldest VSQ entry (with store bytes) not yet fully address-visible (all its cflows PSQ-resident or drained)"); PSQ:197; fact definitions PSQ:148–149, Block:45.
- Quote (Block:48): "(all its cflows PSQ-resident or drained)".
- Why: a pre-STA store has an empty cflow set, so "all its cflows PSQ-resident or drained" is vacuously satisfied and the only other guard, "(with store bytes)", does not exclude a store whose bytes are still in `vstd`/the register. `visibility` and the retire gate are saved only by their *other* conjuncts (check-incomplete defaults false / `executed`) — but `raw_check_complete`'s own definition ("every one of its cflow slots has been presented to RAW", PSQ:149) is the same empty-set universal and reads vacuous-true pre-STA unless the G-1 carve-out is read as exclusive, which the text does not say. This is the exact vacuous-pass shape the barrier clause was added for (placeholders); the not-yet-STA'd store is the remaining instance. Consumer impact: `C_MA` and StoreSet's strict gate (parent:137) release against a store whose address does not exist yet (correctness backstopped by RAW, but the gate is vacuous — the class the closure reviews were about), and the parent's own "advances on the cflow's STA-complete" (:137) contradicts its parenthetical.
- Fix direction (text-level): add an existence conjunct to the per-entry facts — "`addr-visible`/`cflow-resident` are **false until the uop has STA'd** (its cflow set exists, or its `has_exception`/Nack mark is written)" — at Block:45/:48 and PSQ:148/:197.

**C1-2 — `write_addr` is a 1-call, single-uop port but `storeAddrPorts = 2` (+ `VStoreAddrPorts = 1`): the second STA of a cycle has no transport.**
- Where: PSQ:40 (payload `(tid, vsq_id, nsLsElem, slots[…])` — one `vsq_id`, bound "1 call"); Block:173 (`storeAddrPorts = 2`), Block:184, Block:66 (I5 "one call per interface per cycle — multi-entry payloads, never repeated calls").
- Why: two scalar STAs (or scalar + vector) can reach s1 in one cycle (DTLBPorts = 5 exists for exactly that), each needing its own `write_addr` with its own `nsLsElem`/release — repeated calls violate the port's own bound and I5, and the payload cannot carry the second uop. The RAW-side twin of this mismatch is acknowledged at PSQ:118 ("the RAW spec's bound to fix"); this file's own side is not. `reserve_credits` (:39) already shows the set's convention: a `[…] ≤ ports` list in one call.
- Fix direction (text-level): widen `write_addr` to a per-uop list — `[(vsq_id, nsLsElem, slots[…])] ≤ storeAddrPorts + VStoreAddrPorts`, one call — mirroring `write_data` (:41); or rule the STA-s1 result drain 1/cycle and say so in StoreUnit/Block §2.3.

### C2 (minor text)

- **C2-1 — PSQ §8 [g-21] is stale** (PSQ:296): claims the parent "still lists the three old frontiers and names no `retire_ready` row" and lacks the barrier clause; the parent at HEAD carries `retire_ready_frontier` (:140), the barrier clause (:137) and the closed [g-R5-facts] note (:169). Delete or tombstone the flag.
- **C2-2 — Block §0's `st_addr_ready` definition (:48) omits the barrier clause** that §6.5 companion (2) (:478), PSQ:197 and parent:137 all state — the definition site should carry it.
- **C2-3 — Block:48 "`visibility` subsumes `st_addr_ready` for its consumers" overstates**: PSQ:200 explicitly says they are NOT equivalent, and `st_addr_ready` keeps live consumers (C_MA, the strict gate — parent:137). Scope the subsumption to the RAW consumer, as PSQ:200 does.
- **C2-4 — PSQ:202 "Both ordering frontiers hold at stale/Nacked entries"**: there are four frontiers now; name them (st_addr_ready and drain directly; visibility via clause (a); retire_ready via `cflow-resident` false-while-stale).
- **C2-5 — reader-guard "target entry" is singular but a swap moves two entries** (PSQ:185–187): state the guard covers **both** participants (the promoted ORB entry and the evicted PSQ entry).
- **C2-6 — the flip-event enumeration omits the primary case**: PSQ:148 and Block:207 ("`cflow-resident` … flips true only at the promotion/translation-clear event") — a straight-to-PSQ store's fact becomes true at `write_addr`; the §2.6 assert as worded fires on every normal store. Independent of F1-1's fix.
- **C2-7 — Block's eviction test presupposes [g-22] rule (B)**: Block:79 (*Check*: "when the store promotes its deferred RAW check nukes the load") and :508 assert a promotion-time fire for an addr-ready-evicted entry, while PSQ:294 adopts neither once-per-entry rule "until ruled". Align the obligation to the flag.
- **C2-8 — [N] residue**: Block:371 still promises `docs/block_testplan/LSQv2_<Block>_Test_Plan.md` (0 exist, no flag).

### L1 (clarity)

- **L1-1 — `C_FF`'s wake and `block_ref` space diverge across the seam**: PSQ:53 offers `entry_ctrl` "C_FF per-entry wake polls" and PSQ:137 says "block_ref = that entry … wake on its data"; the LRQ (consumer, :85/:124) keys `block_ref` as a **VSQ id** and wakes on `is_not_before(drain, block_ref) ∨ sq_empty`, carrying the open item as [g-L11] — the PSQ side states the poll form as fact with no flag and never says `block_ref` = the entry's `vsq_id`. One aligning sentence needed (both forms are conservative; no correctness risk).
- **L1-2 — promote-oldest is "oldest *eligible*" but the liveness sentence says "the PSQ holding the oldest in-flight cflows"** (PSQ:175–178, Block:79/:473): a data-less oldest ORB entry prefers to stay (PSQ:173) and is not promotable until its STD lands, so the hold is "oldest among promotable entries, bounded by STD arrival". One clause making that explicit keeps the monotonicity claim airtight.
- **L1-3 — Block:309's arbitration gloss** "oldest-`rob_idx`-first, tie-broken by ascending `uopIdx`) all key on `uop_id`" mixes the order key and the record key; harmless but worth rewording.

### Credit-ledger end-to-end (audited; conserves on every path)

dispatch −nsLsElem (mutator 1) · STA +(nsLsElem − psLsElem), net −psLsElem = entries (2) · drain +1/entry (3) · cancel pre-STA +nsLsElem whole, no entries (4) · cancel STA'd +psLsElem — sound **because** a canceled uop can have no popped entry (pop needs `canWB`; `canWB` in a canceled range is a hard raise, PSQ:191/I4), so outstanding = full psLsElem, countable from the VSQ's link head · G-9 data-only: slot-only movements, zero credit events at allocation/consumption/squash · NSQ park: no event (admission never happened); promote = the admission edge then · fault path: entry allocated with the mark, releases delta, no-op pop +1 · TLBI: zero credit events. One caveat already flagged: the ADR's G-10 amendment parenthetical ("via the normal per-entry free") reads as a per-entry-free + pre-STA-only `credit_return` composition, while the specs implement the single-total form; PSQ:293 [g-20] records exactly this — properly flagged, not counted as a new defect. Note the VSQ needs each canceled STA'd uop's psLsElem (link-list count); state it when ratifying [g-20].

## 3. Clarity / self-containedness notes

- Both files are exceptionally self-contained on the ADR mechanisms: every §14 ruling that homes here is restated with its own rationale (PSQ:149's "why the carve-out is load-bearing" and :208's "why it must exist" are model text), and the §7/§8 ruling-application tables (PSQ:266–279, Block:543–601) make the delta auditable.
- Density is the main readability cost: several Block §0 rows (I18 :79, `uop_id` :41, `canWB` :57) run 15+ lines with nested parentheticals; the F1/C1 fixes above should be one clause each, not new paragraphs.
- The [g-*] discipline is real: [g-16]/[g-17]/[g-20]/[g-21]/[g-22]/[g-V4-adjacent] (PSQ §8) each state the exact open decision and adopt nothing. The only rot found is C2-1 ([g-21] now false).
- PSQ §3.3's two-class supplier/blocker presentation with the `cbo_blocked` reachability note (:126–141) is clear and testable (PSQ:247).
- Cross-references spot-checked: Block↔PSQ section cites (§3.5/§3.6/§3.8/§3.9, §2.6) all resolve; no dead relative links encountered in the audited paths.

## 4. Verdict paragraph

The text pass did its job on every item this panel was assigned: all prior seam defects homing in Block/PSQ ([B] [E] [F] [H] [K] and the G-1/G-2/G-3/G-9/G-10 mechanisms, R1-amended, R4, the reader-guard list, the liveness invariant) are verifiably in the text at the cited lines, and the credit ledger now conserves end-to-end on all ten paths I could trace. What remains is one genuine blocker and two seams, all in the frontier-fact family and the port shapes rather than the mechanisms: the amended R1 retire gate's published carrier (`retire_ready` + `cflow-resident`) is defined without a drained/retired escape, which by the specs' own ⟺ wording wedges the retire walk after the first drained store (F1-1); the same fact family is vacuously satisfiable before STA, letting `st_addr_ready` pass a store whose address does not exist yet (C1-1); and `write_addr`'s 1-call single-uop shape cannot carry the second STA of a cycle that `storeAddrPorts = 2` admits (C1-2). All three are one-clause text fixes needing no new ruling; none reopens a settled mechanism. With F1-1/C1-1/C1-2 applied and the eight C2s swept, Block + PSQ are implementation-ready. Verdict: **CONDITIONAL PASS** — mechanisms faithful and live, frontier-fact definitions and the STA transport not yet implementable as literally written.
