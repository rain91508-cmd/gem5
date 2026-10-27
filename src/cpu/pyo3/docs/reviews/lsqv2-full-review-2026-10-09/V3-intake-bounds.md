# Per-cycle intake bounds vs producer rates (I5 / ADR §20 M6 / bundle credit admission) — LSQv2 review 2026-10-09

Phase-2 ADVERSARIAL verification of the cluster A10 F-02/F-02b, A4 F-02/F-04, A14 F-06…F-10,
A17 F-05, A8 F-01, A3 F-07. HEAD `720fef444f`, branch `pycpu`. Every line number below was
re-verified at HEAD by `grep -n` on the exact phrase or by reading the line.

## Verdict

The cluster is **REAL as a class and overstated as a blocker**. I5 is one law stated in three
different registers (set-wide unqualified, per-file unqualified, and — in only 2 of 15 files —
"per instance"), and **no** spec sentence carves ADR §20 M6 out of it, so ≥ 6 named callees carry
a row-level bound their own §0 invariant forbids and ≥ 6 more carry an intake the widest legal
config exceeds. But M6 is *not* "forbidden by I5" in the sense of being unimplementable: the
adjacent `write_data` row already carries an explicit per-caller-port carve-out
(`PSQ:42`), so the defect class is an unreconciled invariant bullet plus six unnamed merge owners
(**MAJOR**, axis B/C), not a BLOCKER. **One** claim in the cluster is genuinely BLOCKER-grade —
the bundle credit-admission over-draft (`A8 F-01`), which I re-derived independently and which
reproduces `A17`'s 22 > 20 — and it is **not a spec defect**: the spec is *faithful* to ADR 0043,
which lists the obvious fix as a **Rejected alternative** (`ADR:316`). That item needs the
architect, not a spec edit. The `free`-mask wedge leg (`A4 F-04`) is refuted.

## 1. I5 — every phrasing at HEAD (grep `one call per interface|per instance|I5`)

All 15 files carry it. Four distinct registers:

| # | phrasing (verbatim, abridged) | sites |
|---|---|---|
| P1 set-wide law, no instance qualifier | `- **I5 (one call per interface per cycle)** — multi-entry payloads, never repeated calls. *Check:* per-port call counters in block tests.` | `Block:68` |
| P1b same law as a wiring rule | `\| Calls to peers \| Layer 2–4 only, point-to-point, ≤ 1 call per interface per cycle (I5) \|` | `Block:773` |
| P2 callee-side, unqualified | `**I5/I6:** ≤ 1 call per interface per cycle; det=1.` (and `**I5:** …` variants) | `PSQ:28`, `RAR:28`, `RAW:29`, `LRQ:27`, `MB:26`, `StoreSet:24`, `VectorLSQ:27`, `VSQ:25`, `TB:17`, `VLQ:18`, `LQSupport:17`, `Parent:15` ("everywhere, including parent↔child edges") |
| P3 caller-side **per instance** | `≤ 1 call per interface per cycle per pipeline instance` / `per instance` | `LoadUnit:28`, `StoreUnit:25` only (2 of 15) — restated at `LoadUnit:32`, `LoadUnit:251` |

**One law or two?** One law, two registers, and the set has silently started using the second.
P3 is the register the *replicated* producers need: `StoreUnit:11` says the STA pipeline is
"`storeAddrPorts` + `VStoreAddrPorts` **instances**", so 1 call/instance/cycle = 3 calls/cycle on
the callee's single interface. P1/P2 forbid exactly that ("never repeated calls").
**Carve-out?** One exists, and only for `write_data` — `PSQ:42`:

> `**1 call per caller port ⇒ ≤ `storeDataPorts + VStoreDataPorts` calls/cycle** (the aggregate this
> row's payload already states; the former bare `1 call` under-stated it and contradicted both that
> payload and StoreUnit §3.5 #2's per-cflow loop)`

`write_addr` (`PSQ:41`) states only the aggregate (`≤ storeAddrPorts + VStoreAddrPorts calls/cycle`)
and never the per-port framing; the two adjacent rows therefore reconcile the same ADR ruling in
two different ways, and neither §0 bullet nor `Block:68` was amended. Nothing anywhere says
"I5 is scoped per instance" — grep for `I5` co-occurring with `M6|calls/cycle|caller port|instance|
except|carve|amend` returns only `LoadUnit:28/32/251`, `StoreUnit:25` and `RAW:109`.

## 2. §20 M6 verbatim (ADR 0043:228)

> `- **§20 M6 — `write_addr` delivers ONE cflow per call (superseding an inference, not just a
> bound).** `PSQ §1.1` bounds `write_addr` at **1 call** with a single `(tid, vsq_id, nsLsElem,
> slots[…])` payload, while `storeAddrPorts = 2` … **RULED:** `write_addr` is a **per-cflow** call —
> … **one slot per call**, bound `≤ storeAddrPorts + VStoreAddrPorts` calls/cycle — because the STA
> feeds **1 cflow/cycle per pipeline** (`FlowIssueRate = 1`, ADR §16 `g-1`/`g-P6`) … (d) a uop
> occupies its STA pipeline for `psLsElem` cycles …`

Permitted count: **3 calls/cycle** at every tier (`storeAddrPorts 2` + `VStoreAddrPorts 1`;
`Block:232`/`RAW:109` — "Block §2.4 scales no port"). Scope: the `write_addr` callee signature and
its consequences (a)–(d) only, plus the homes list, which explicitly charges
`LQSupport §1.1 (the FreeList alloc_width justification) / §3.5 / §6 (test_psq_orb_freelist.py)`.
M6 says nothing about I5 and grants no exception to it.

## 3. Producer max vs intake bound vs mergeability (config values in the header row)

Config used (Block §2.3/§2.2/§2.4/§2.6): `LoadPorts=3` (`:211`), `storeAddrPorts=2` (`:212`),
`storeDataPorts=2` (`:213`), `LoadInsertPorts/StoreInsertPorts=4/4` (`:214`), `DcacheWritePorts=1`
(`:217`), `VStoreAddrPorts=1` (`:222`), `VStoreDataPorts=1` (`:223`), `FlowIssueRate=1` (`:224`),
`free_width=4` (`:225`), `MaxFlowNum=16` (`:156`), `uopNum_max=8` (`:158`),
`MinimalLsqV2Config = PSQSize 16, ORBSize 4, PSQCredits 20, VSQSize 32, NSQSize 16, LRQSize 24`
(`:232`), parity `PSQCredits 80` (`:240`).

| callee (bound site) | producer max calls/cycle (derivation) | stated intake | payload mergeable? | verdict |
|---|---|---|---|---|
| PSQ `write_addr` `PSQ:41` | 3 = `storeAddrPorts 2`+`VStoreAddrPorts 1` × `FlowIssueRate 1` (`ADR:228`, `StoreUnit:11/68`) | row 3; `PSQ:28`/`Block:68` 1 | **No** — M6: "ONE slot per call", `Parent:58` "the slot is ONE tuple, not a list" | **MISMATCH** vs the I5 bullet; PER-MITTED vs the row |
| PSQ `write_data` `PSQ:42` | 3 = `storeDataPorts 2`+`VStoreDataPorts 1` | row 3, "1 call per caller port" | n/a (per-port framing stated) | **PER-MITTED** — the carve-out exists in text |
| LQSupport `do_allocate` (PSQ instance) `LQSupport:30` | 3 (one per `write_addr`; `LQSupport:34` "sees **`count = 1`** on every call", `:118`, test row `:153` "one `do_allocate(1)` per `write_addr` call") | **1/cycle** | Yes — `allocate_slot(offset)` + one `do_allocate(k)`, `k ≤ 3 ≤ alloc_width 16`; **no combined-allocate step is declared for the PSQ** (`:118` declares one for the LRQ only) | **MISMATCH** (1 vs 3, same file, same cycle) |
| LQSupport `do_allocate` (LRQ instance) | 1 (atomic combined `do_allocate(k)`, `k ≤ MaxFlowNum 16`) | 1/cycle | already merged | **PER-MITTED** |
| LQSupport `free` (LRQ instance) `LQSupport:31` | 2 same-cycle producers: squash step (1) + s3 complete-fate step (2) (`LRQ:158`, `LRQ:192`) | 1 call/cycle, mask ≤ size bits | Yes (one combined mask) — merge owner not named | **UNDER-SPECIFIED** (axis C; the leak/wedge claim is refuted — `LQSupport:84` "buffer into pending lists", `:79` "writes the accepted bits") |
| PSQ `forward_query` `PSQ:43`; RAR `alloc_and_query` `RAR:41`; RAW `register` `RAW:43` | 3 = `LoadPorts 3` instances (incl. the park-loop re-query, `LoadUnit:147/171`) | 1 call; payload `≤ LoadPorts` | Yes — the payload is sized exactly 3; `LoadUnit:145` still says "one call each (I5)" per pass and names no assembler | **UNDER-SPECIFIED** (merge owner unnamed; the "fed at 3–4" count is **refuted**: 3 = `LoadPorts`, and `Block:218` denies `VLoadPorts` as a separate requester) |
| PSQ `reserve_credits` `PSQ:39` | 2 edges/cycle: dispatch W1 + NSQ promotion (`Parent:195` rule 2; rule 0 admits younger arrivals when the head fits, so both fire together) | row bound column "**1 call**", same row's semantics "**Two-call**" | Yes (`≤ StoreInsertPorts 4`) — no W-row for the promotion edge in the self-declared exhaustive 28-row census (`Parent:50`, `Parent:266`) | **MISMATCH** (row-internal) + **UNDER-SPECIFIED** (no transport row) |
| VSQ `enq_alloc` `VSQ:36` | 4 = `StoreInsertPorts` | 1 call, `reqs ≤ StoreInsertPorts` | merged by construction | **PER-MITTED** (and the credit half of this row is §4 below) |
| VSQ `set_executed` `VSQ:40` | ≥ 3: 5 arms (scalar `write_addr` edge ×2 STA pipelines, vector delivery ×1 VStd, AMO RMW, SC resolution, `G-12` coalesce arm) — `VSQ:40`, `StoreUnit:11/68/71` | "**≤ 1/cycle**", payload single `uop_id` | **No** — no list form; `Parent:48` heading "each row ≤ 1 call/port/cycle" gives W19 no multi-entry mark | **MISMATCH**; a dropped fire leaves `executed` clear ⇒ the VSQ retire walk never covers the entry ⇒ head hold |
| VSQ/PSQ `set_can_wb` `VSQ:46`, `PSQ:44` | up to 8 = `uopNum_max` retire edges/cycle, from VSQ's own `VSQ:104` "trigger (b) ≤ `uopNum_max` entries/cycle" (`Block:158`) | "≤ 1/cycle … **Fired per retired uop**" | single `vsq_id`, no list | **MISMATCH** (found by me; same class, set-wide ⇒ the repair is not M6-specific) |
| StoreSet `alloc_store` `StoreSet:46`, `mark_store_addr_ready` `StoreSet:48` | 4 (`Block:214`, `Parent:54` W1) / 3 (`Parent:58` "per-uop, never per-cflow") | **no bound column at all** (`StoreSet:42–48`); only `StoreSet:24` I5 | single record each; the **output** is merged at `StoreSet:114` ("payloads from multiple STA instances completing in one cycle are batched up to `DependentBroadcastWidth`") | **MISMATCH** + the asymmetry (input single, output batched) is the strongest evidence the omission is an oversight |

## 4. The bundle credit-admission test — worked at `MinimalLsqV2Config`

The deciding sentence is `VSQ:96`, which applies the credit term **per request** while applying the
entry term **to the bundle**:

> `NACK unless `not recovering` AND `vsq_free ≥ |reqs|` AND — the parent's **vector-store**
> conjunction … — `(NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧ (PSQ credits ≥ nsLsElem ∨
> NSQ-slot-free)` **per store req**`

`vsq_free ≥ |reqs|` is a sum test over the bundle; `free_credits ≥ nsLsElem` is tested per req with
`nsLsElem` singular. Three sites then close the door on a running total: `Block:64` "at the same
edge (no within-bundle subtraction window)", `Parent:112` "(no within-bundle subtraction window;
A-6's fix direction subsumed)", `PSQ:140` "no within-bundle subtraction window; A-6's direction is
not adopted". And `Parent:114`: "**The admission read is combinational on the PSQ's `free_credits`**
(a read of committed child state …) — it is **not** a latched parent value, so the edge the credits
are tested at is the edge they are taken at." Under CL discipline `free_credits` is `state_*`,
mutated only at `@update_ff` (`PSQ:98`, `LQSupport:84`), so **all four reqs of one bundle read the
same committed value**: per-request against one combinational read ⇒ **over-draft**, not the
"against a registered value" reading.

Arithmetic (all conjuncts shown, `MinimalLsqV2Config`):

* Bundle at the reset edge, `free_credits = PSQSize+ORBSize = 16+4 = 20` (`Block:232`), NSQ empty
  (head-priority conjunct vacuous), `VSQ-free`: VSQSize 32 ≥ 4.
  Reservations `16 + 2 + 2 + 2` (1 maximal vector uop + 3 scalar stores, `nsLsElem = 2` per
  `ADR §15 R4`/`Parent:109`; per-req tests 16≤20, 2≤20 all pass) → **Σ = 22 > 20**,
  `free_credits → −2`. **This reproduces A17's 22 > 20.**
* Worst legal bundle: 4 × `nsLsElem = MaxFlowNum = 16` (`VSQ:98` assert `nsLsElem ∈ [0, MaxFlowNum]`),
  admissible whenever `free_credits ≥ 16` → Σ = 64, over-draft = `64 − 16 = `**48**, i.e. 2.4 × the
  tier's whole `PSQCredits`. At `F = 20` the same bundle under-flows by 44. So a legal cycle drives
  the counter **further negative than its own capacity**.
* Consequences fire on a legal stream: `PSQ:140` "Assert: `free_credits ≥ 0` always";
  `PSQ:39` "a reserve that would drive `PSQCredits` below zero is a **hard raise** (tripwire,
  ADR 0043 §11)"; `Block:64` "TB asserts per-uop entry counts and credit conservation after every
  dispatch/STA/redirect"; `LQSupport:45` `credits == psq_free_list.free_entries + orb_free_list.free_entries`.
* The two defences do not cover it: `PSQ:98` "Never negative (`psLsElem ≤ nsLsElem` by
  construction)" and `Block:240` `PSQCredits = PSQSize + ORBSize ≥ MaxFlowNum` — "the **per-uop**
  bound, **and the ONLY liveness constraint on the ORB's size**". Both are single-uop statements;
  neither bounds Σ over a ≤ 4-req bundle. `Block:240` even says the scalar `nsLsElem = 2` is
  "subsumed by this bound (2 ≤ MaxFlowNum)" — subsumption of the *worst single* uop, not of the sum.

**Authority check (this is why it is not a spec defect).** `ADR:115`: "**Store admission: credit
edge + NSQ slack** (closes A-6): admission = VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free),
credits at the admission edge; the free list can never go negative (psLsElem ≤ nsLsElem)." And
`ADR:316`, under **Rejected alternatives**: "**Within-bundle admission subtraction (A-6's fix)** —
subsumed by credit-at-edge + NSQ slack." The specs restate that rejection faithfully. So the
over-draft is **real** but its home is the ADR's reasoning, not the spec set: a spec that added the
sum test would *contradict a recorded ruling* and must go through the architect.

## 5. Verdict table

| finding | verdict | decisive evidence |
|---|---|---|
| A10 F-02 (I5 forbids M6's ≤3 calls) | **PARTIAL → MAJOR** (was BLOCKER) | `Block:68`/`PSQ:28` vs `PSQ:41`; `PSQ:42` proves the carve-out form exists and was applied to `write_data` only |
| A10 F-02 (widths no longer derived) | **REFUTED** | `LQSupport:34` "the **DECLARED width, retained as an over-wide safe bound; the justification that derived it is STRUCK (ADR §20 M6)** … the width stays and needs no re-derivation" — M6 already applied at HEAD |
| A10 F-02b (`do_allocate` 1/cycle vs 3) | **CONFIRMED — MAJOR** | `LQSupport:30` vs `:34`/`:118`/`:153`; no PSQ combined-allocate step (`:118` declares one for the LRQ only) |
| A4 F-02 (same, `count=1` each) | **CONFIRMED — MAJOR** | identical evidence; `StoreUnit:11` "instances" is the producer derivation |
| A4 F-04 (`free` 1/cycle, mask leak/wedge) | **PARTIAL — MINOR**; wedge/leak **REFUTED** | two same-cycle producers `LRQ:158`+`LRQ:192` vs `LQSupport:31`; but `LQSupport:84` "buffer into pending lists (Layer 1)" and `:79` "writes the accepted bits" make loss non-derivable; the G-16 deferral is a *later cycle*, expressly provided for (`LRQ:158`) |
| A14 F-06 (I5 per instance in 2/15; fed at 3–4) | **CONFIRMED on the register** — MAJOR; **"3–4" PARTIAL** | `LoadUnit:28`/`StoreUnit:25` vs `Block:68`/`Parent:15`; 3 = `LoadPorts` (payload admits it), 4 not derivable (`Block:218`) |
| A14 F-07 (two `reserve_credits` edges, merge owner unnamed) | **CONFIRMED — MAJOR** | `PSQ:39` "1 call" vs same cell "**Two-call**"; `Parent:195` rule 2; no promotion W-row (`Parent:50` "census is EXHAUSTIVE — the table holds 28 rows") |
| A14 F-08 (= F-02b) | **CONFIRMED — MAJOR** | as A10 F-02b |
| A14 F-09 (StoreSet no bound; 4 and 3 fed) | **CONFIRMED — MAJOR** | `StoreSet:42–48` (no bound column) vs `StoreSet:24`; `Block:214`; `Parent:58`; output batched at `StoreSet:114` |
| A14 F-10 (`set_executed` ≤1 vs 5 arms / 3 pipelines) | **CONFIRMED — MAJOR** | `VSQ:40` "≤ 1/cycle" + single `uop_id`; `StoreUnit:11` instances; `Parent:48` heading. **Extension found here: `set_can_wb` `VSQ:46`/`PSQ:44` ≤1/cycle vs `VSQ:104` "≤ `uopNum_max` entries/cycle" (8) — same class, non-M6** |
| A17 F-05 (`reserve_credits` Two-call; census) | **CONFIRMED — MAJOR** (same text as F-07; the cross-edge caveat is valid) | `PSQ:39`, `Parent:195`, `Parent:50/266` |
| A8 F-01 (bundle over-draft) | **CONFIRMED — BLOCKER**, but routed as `[gap]`, not a spec edit | `VSQ:96` "**per store req**" + `Parent:114` combinational read; 22 > 20 and 48 > 20 derived above; `ADR:115`/`ADR:316` make the spec faithful |
| A3 F-07 (`StoreSet:24` I5 vs batching + 4-wide) | **CONFIRMED — MAJOR** (F-09's substance; `StoreSet:24` is the `I5/I6` bullet, `StoreSet:114` the batched emit, `Block:214` the 4-wide insert) | as F-09 |

## 6. Repair form

**Both.**
1. *One ruling closes the whole call-bound class*: amend `Block:68` to the register the set already
   uses — "I5 is **per interface instance** per cycle; where N caller instances share one callee
   interface the callee's row states the aggregate and names the merging owner" — and then name the
   owner per row for the six sites with none: PSQ `write_addr` (declare the ≤ 3-slot receive — note
   the PSQ declares **no** `pending_*` Layer-1 buffer anywhere: grep `pending_` returns 0 hits in
   `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`, while `LoadUnit:32`/`Parent:101` do), LQSupport
   `do_allocate`-PSQ (one atomic combined `do_allocate(k)`, k ≤ `storeAddrPorts+VStoreAddrPorts`),
   LQSupport `free`-LRQ (one combined mask per cycle), the load query bundle (`LoadUnit:145`
   assembler), `reserve_credits` (one call carrying dispatch ∧ promotion, plus a W-row for the
   promotion edge), `set_executed`/`set_can_wb` (list payload, `≤ uopNum_max`), and StoreSet
   `alloc_store`/`mark_store_addr_ready` (bound column + batched payload).
2. *Architect decision `[gap]`*: the bundle credit test. Any spec-side fix (Σ test, or a
   registered running `free_credits`) overturns `ADR:316`'s Rejected alternative and `ADR:115`'s
   "the free list can never go negative" premise. Route through the grill; per
   `.qoder/skills/pyo3-debug/IMPORTANT.md` do not patch around it.

## Checked and clean (same evidence rules)

* `write_data`'s widened bound is internally consistent (`PSQ:42` + `StoreUnit:3.5 #2`); no finding here.
* RAW reconciles its own three fire sites by keeping ONE call with a multi-slot payload and a
  declared receive array: `RAW:44` "`≤ MaxFlowNum + storeAddrPorts slots per call`", `RAW:109`
  "one call per cycle — I5 … THE PER-CALL CENSUS … `3·(storeAddrPorts + VStoreAddrPorts) +
  DcacheWritePorts + 1` = `3·3 + 1 + 1` = **11** … `P0Slots = MaxFlowNum + storeAddrPorts` =
  `16 + 2` = **18 ≥ 11**". That is the model the `write_addr`/PSQ rows should follow; arithmetic
  re-checked: 3·3+1+1 = 11, 18 ≥ 11, both tiers.
* `Block:64`'s head-priority conjunct and `Parent:192-193` rule 0 are consistent with each other
  (both `free_credits ≥ head.nsLsElem`); the over-draft is not caused by that term.
* LRQ `enqueue` (`LRQ:39`), `generation_alloc` (`LRQ:40`), `set_early_fired`, VLQ `mark_committed`
  (`VLQ:34`), `enq_alloc` (`VSQ:36`) — all 1 call with `≤ LoadPorts`/`≤ MaxFlowNum`/`≤
  StoreInsertPorts` list payloads: PER-MITTED, no finding.
* `free_width` is a drain rate, not an accept cap (`Block:225`, `LQSupport:31/118`) — the Phase-1
  reading that `free` is throughput-bound at 4/cycle would be wrong; it is not claimed, checked anyway.

## Not covered / out of reach

DTLBProbeCL and IQ addenda (`Block` §7 blind spot 3) were not re-audited for intake bounds;
the StoreUnit-side per-instance call counts (site-1 `store_addr_writeback`, `mark_store_addr_ready`)
were taken from `Parent:58`/`StoreUnit:68-72` rather than re-derived stage by stage; no model or
test was run (review-only). Whether `MinimalLsqV2Config` is the intended gate for §7's TB suite was
not verified beyond `Block:232`.
