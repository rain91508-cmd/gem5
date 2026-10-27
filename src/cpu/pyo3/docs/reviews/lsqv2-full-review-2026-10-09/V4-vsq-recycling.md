# VSQ-id recycling + §20 G-18 age-key / liveness gate — LSQv2 review 2026-10-09 (Phase-2 adversarial verifier V4)

Scope: re-derive from the primary text at HEAD `720fef444f` (branch `pycpu`) whether the Phase-1
recycling cluster (A2 F-01/F-02/F-08/F-09, A14 F-02) and the §20 G-18 cluster (A17 F-06, A5 F-09,
A11 F-04, A8 F-04) are REAL. Every `file:line` below was opened and read in this session; no line
number is reused from Phase-1. Aliases per `00-BRIEF.md` §1.

## Verdict

The recycling cluster is **real and independently confirmable from a single sentence**: `VSQ:97`'s
carve writes exactly five fields, and no rule anywhere in the 15 files clears `executed`,
`barrier_processed`, `fault` or `link_head` (exhaustive grep in §2 below). The spec *itself* demands
those fields be empty at allocation (`VSQ:248`, `VSQ:251`), so this is an internal
obligation-without-a-producer, not a reviewer inference — and the same defect class was already
ruled once for the PSQ-side bit by ADR §20 G-3 (`ADR:257`), which is the precedent, not a
coincidence. A17 F-06 is **real**: the gate's operand is a per-slot bit and is satisfied by a
recycled occupant, so the case the gate is normative for gets the silent inversion it exists to
prevent; the sound operand (live-window membership) is stated at `VSQ:162` only as a derivation and
is never adopted as the gate nor exported (`VSQ §1.3`, `VLQ §1.2` — A5 F-09's export gap is real,
its "VLQ:73 forbids" half is not). A2 F-01 is **real** (credit mis-return on a recycled id, with the
selector spelled out at `PSQ:142`). A11 F-04 is **partial**: the assert is genuinely vacuous under
one reading and self-contradictory between two readings, but not unfalsifiable simpliciter.
A2 F-08 and A8 F-04 are **refuted**; A2 F-09 is a real but MINOR under-specification.

## 1. Authority text, verbatim

§20 **G-3** (`ADR:257`) — the precedent ruling, quoted in full at the load-bearing part:

> clear `sta_done[vsq_id]` **at the admission edge**, symmetric with the `nsLsElem_resv` latch, so a
> recycled id is refreshed at birth **regardless of which free path the previous occupant took**
> (drain pop, M3's placeholder retire-edge, or cancel). FREE/DEALLOC-clear is rejected: it depends on
> three paths reaching it, one of which (the placeholder) never had the bit set. A §7 obligation
> drives **two successive occupant uops of one VSQ id**.

§20 **M3** (`ADR:225`) — the wedge that was closed:

> A **placeholder** (FENCE, aq-load anchor) has **no cflow link list**, so no pop ever occurs, while
> §3.6 #4 asserts its free "completes in the same cycle the retire fires". Nothing fires it:
> `allocated` sticks and `vsq_free` never returns — **128 FENCEs wedge dispatch permanently.**

§14 **G-3** (`ADR:149`) — the retire-fact carrier the walk reads:

> the parent publishes them — a **fourth VSQ-id prefix pointer `retire_ready_frontier`** … the VSQ
> retire walk reads it and ANDs its own `executed` conjunct.

§20 **G-18** (`ADR:279`), part (1) the key and part (2) the gate:

> Let the entry id be `n` bits (`VSQSize = 128` → `n = 7`) and extend it with **`e = 2` extra high
> bits** … a modulo-`2^m` sequence number with `m = n + e = 9` … `a is older than b ⇔ MSB((a − b) mod
> 2^m) == 1` … **Safe distance is `2^(m−1) = 2^(n+1) = 256` ids at `VSQSize = 128`** … (2) A stale id
> can sit **beyond** `2^(m−1)`, and then the sign test silently inverts the age relation … **a
> reference is never compared unless its target is live**: the dependent reads the target's
> `allocated`/valid bit first, and a **stale target RESOLVES the dependency** …

§20 **G-18a** (`ADR:279`, same bullet):

> the assert becomes **`surviving-reference span < VSQSize`**, derived from the liveness gate — only
> live targets are compared, live entries form a **contiguous allocation window of length ≤
> `VSQSize`**, so `128` is the structural bound and the key's `2^(m−1) = 256` supplies **2x margin**.
> Asserting against `2^(m−1)` itself was rejected: it would assert the hardware's own tolerance,
> which can never fail and therefore checks nothing …

§17 text G-18 amends (`ADR:192`, the sizing bullet that owns `VSQSize`) and its predecessor assert
(`ADR:164`, §14's R4 AMENDMENT): "a hard assert that the surviving-reference span < `VSQSize/2`".
G-18 re-bases that `/2` to `< VSQSize`; Block `:199` carries the consequence ("`VSQSize` scaling is
a correctness-adjacent knob"). **ADR-internal cite defect found while checking:** G-18 cites
"`ADR:248` adds the predicted-store carriers (`block_ref`, `ss_dep.sq_idx`)" — `ADR:248` is the LRQ
`scheduled` ruling and contains neither token; the carriers are added at `ADR:250`.

## 2. VSQ entry field-lifecycle table

`grep -rn` per-name counts across the 15 `LSQv2_*.md` (whole-word where the token is not an
identifier fragment; `fault` and `executed` counted as whole words, so `set_executed` is excluded):

| name | VSQ | PSQ | Block | Parent | StoreUnit | LRQ | RAR | RAW | VLQ | VectorLSQ | MB | LQSupport | StoreSet | TB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `executed` (word) | 31 | 15 | 18 | 8 | 16 | 2 | 1 | 1 | 2 | 6 | 1 | 0 | 2 | 2 |
| `barrier_processed` | 20 | 9 | 9 | 9 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 |
| `link_head` | 7 | 11 | 2 | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `link_next` | 2 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `sta_done` | 5 | 34 | 26 | 7 | 4 | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 2 |
| `data_only` / `data-only` | 0 | 18 | 2 | 0 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `scheduled` (LRQ-owned) | – | – | – | – | – | see LRQ §2 | – | – | – | – | – | – | – | – |

Clear-ownership result (writer / clearer / reader, each line opened):

| field | writer (set) | clearer | reader | verdict |
|---|---|---|---|---|
| `entries[i].allocated` | `enq_alloc` `VSQ:97` | FREE/DEALLOC `VSQ:110`; `cancel_after` `VSQ:147` | walk/free/`vsq_free` `VSQ:57,121` | OK |
| `rob_idx`,`uop_idx`,`nsLsElem`,`barrier` | `enq_alloc` `VSQ:97` (rewritten per occupancy) | n/a (overwritten at carve) | `VSQ:121,147` | OK |
| **`executed`** | `set_executed` / placeholder via `set_barrier_processed` `VSQ:81` | **NONE** | `VSQ:125` conjunct 1; `VSQ:46` | **no clearer** |
| **`barrier_processed`** | `set_barrier_processed` only `VSQ:79` | **NONE** | `VSQ:135` ("its retire gate is exactly `barrier_processed`"), `PSQ:250`, `Block:410` | **no clearer** |
| **`fault`** (`entries[i].fault`) | `set_executed`'s `fault` leg `VSQ:82` | **NONE** | `VSQ:137` R2 `vstart` | **no clearer** |
| **`link_head`** | PSQ `write_addr`, first call only `VSQ:80`/`PSQ:150` | **NONE** (`PSQ:142`: the G-12 edge "takes … neither `link_head`") | PSQ drain cursor `PSQ:198` | **no clearer** |
| `link_next` | "allocation" `PSQ:120`; §3.1 says "later calls only extend the `link_next` chain" `PSQ:150` | drain pop / redirect clean (`PSQ:242` clears ctrl) | `PSQ:198,206` | writer stated twice, inconsistently; no tail handle |
| `drained` | derived fact, not a field (`PSQ:54`/`PSQ:251`) | inherits `sta_done`, cleared at admission `PSQ:81,140` | `PSQ:253`, VSQ free | recycling-SAFE via G-3 |
| `eligible` | derived `PSQ:225` = `allocated ∧ addrValid ∧ ¬no_valid_translation ∧ ¬data-only` | its `data_only` operand has **no setter and no clearer anywhere** | `PSQ:225` | see new finding F-V4-02 |
| `scheduled` (LRQ) | `generation_alloc`, **the birth edge** `LRQ:86` | any s3 fate `LRQ:86,108` | `LRQ:146` | recycling-SAFE — this is the model the VSQ four fields lack |

Two grep attestations required by `00-BRIEF.md` §4.3: `grep -nE "clear[^.]{0,60}(executed|barrier_processed|link_head|entries\[i\]\.fault)|(executed|barrier_processed|link_head)[^.]{0,40}clear" LSQv2_*.md` → **1 hit, and it is the TestbenchInjection placeholder-injection row** (`TB:161`), which states that a placeholder fires "no `write_addr`, no `set_executed`" — not a clear. And `grep -nE "\btail\b|link_tail|tail_ptr"` → no link-list tail handle exists in any of the 15 files (the only `tail` hits are `vta` tail-policy, "the tail id retracts", "the tail short").

## 3. The recycle walked concretely (id 7: store A → free → FENCE B)

1. `enq_alloc` id 7 → carve writes `allocated/rob_idx/uop_idx/nsLsElem=2/barrier=0` (`VSQ:97`); first occupant ⇒ reset columns apply, all four suspect fields clean.
2. A: `write_addr` sets `sta_done[7]`, `link_head[7]=e1` (`PSQ:150`); `set_executed` sets `executed[7]=1` (`VSQ:81`). A retires (`VSQ:121`), drains, `uop_drained` fires (`PSQ:214`) → FREE clears **only `allocated`** (`VSQ:110`). Residue: `executed[7]=1`, `link_head[7]=e1` (naming a slot the free list may hand to a different uop).
3. `enq_alloc` id 7 for FENCE B → carve rewrites 5 fields; `executed[7]` is still `1`. `set_barrier_processed` has not fired.
4. `retire_walk` (`VSQ:121`): the walk is keyed on `rob_idx`, **which the carve rewrote**, so B is legitimately "covered by the head instruction's retire". Conjunct 1 = "the entry's own bit … a placeholder's 'executed' = `barrier_processed`" (`VSQ:125`) → reads **1**. Conjuncts 2∧3 are vacuous for a placeholder (`VSQ:135`). ⇒ **B retires un-processed**; `set_can_wb`/`stores_to_wb`/fence.i fire (`VSQ:132`) and `I18`'s barrier clause (`PSQ:250`, `Block:410`) releases `visibility`/`st_addr_ready` at a FENCE whose `nonSpecInstReady` never fired. Symmetrically for `barrier_processed`: once ≥ 128 further allocations put a *processed* FENCE's residue on the id, the second FENCE is born processed.
5. `link_head`: for a store it is overwritten at the first `write_addr`, so the stale value is read by nothing in that window (the drain needs `canWB`, which needs retire, which needs `sta_done`) — **the store-visibility half of A2 F-02's consequence chain is overstated**: `PSQ:255` holds a pre-STA store — "a **pre-STA** entry whose STA is still in flight has **no settled count**, so it is **not** excluded and is HELD by `sta_done`". `link_head`'s damage is the other path: `VSQ:106` defines free trigger (b) as firing for "an entry with **no cflow link list**" and the set never says how that predicate is evaluated. If it is `link_head == none` — the only per-entry evidence of "has a list" — then a recycled placeholder **and** a recycled zero-participation store (`PSQ:142`: that edge "takes … neither `link_head`") look like they own a stale chain: trigger (a) can never fire (no pops), trigger (b) is not applicable ⇒ `allocated` sticks ⇒ **M3's wedge reopens per id**, which is A14 F-02's exact claim and is *conditionally* right.
6. **First missing rule:** `VSQ:97`'s carve list. **Nearest rule that should have covered it:** `VSQ:90` "entries are **write-once-per-occupancy** (except `barrier_processed`/`executed`, single-writer each) — **and `link_head`, whose writer is the PSQ's first `write_addr`**" — it names per-occupancy discipline without arranging per-occupancy reset; and `VSQ:248` (`test_alloc.py`) already demands "**assert the field is empty at allocation**", while `VSQ:251` (`test_r2_r3.py`) demands "drive a completion with `fault = none` and assert `entries[i].fault` **stays empty**". Two §6 obligations with no producing rule = the defect is internal to the spec, not an inference.

## 4. G-18 gate, modulus arithmetic, G-18a falsifiability

Widths as the spec gives them: `VsIdxW = ceil(log2(VSQSize))` = `n` = 7 at 128 (`VSQ:30`, `Block:123`); `VSQIdW = IdxW(VSQSize)+2` = `m` = 9 (`Block:124`); predicate `is_before(a,b) ⇔ MSB((a − b) mod 2^m) == 1` (`Block:58`); safe distance `2^(m−1) = 256 = 2·VSQSize` (`Block:124`, `VSQ:158`); legal live window ≤ `VSQSize` = 128 (`VSQ:162`, `Block:199`).

**Is the safe distance ≥ the legal live window? Yes, 256 ≥ 128, with 2x margin, at every tier** — because `e = 2` is a *relative* widening: 128→m=9→256; 256→m=10→512; 512→m=11→1024 (`Block:199` columns), and `VSQSize` is a power of two so `ref mod VSQSize` lines up (`VSQ:30`). So the *width* is sound and the A17 premise that the width is not the problem is correct.

**The gate's operand is a single-slot bit, not a window test.** Every one of the five gate sites says so: `VSQ:59` ("the consumer reads the target VSQ entry's `allocated` bit first"), `VSQ:164`, `LRQ:142`, `StoreSetCL:87`, `RAR:104` ("the target **VLQ** entry's valid/`allocated` bit is read first"), and the §7 test obligation `Block:582` ("a reference whose target is **not** `allocated`/valid is never compared"). No site states serial equality or window membership as the gate.

**Can a recycled occupant satisfy it? Yes — and that is exactly the band the gate exists for.** Let `d = dealloc − ref` in serial space, `S = ref mod VSQSize`:

- `d < 128`: ref names the current occupant; gate says live, correctly.
- `128 ≤ d < 256`: the target is dead and slot `S` has necessarily been re-occupied (`enq > ref+128`); `allocated[S] = 1` ⇒ the gate **misreports live**. The compare is still arithmetically exact in this band, so an *id-only* compare (`is_not_before(frontier, ref)`) still answers correctly; a consumer that dereferences the target entry's fields is silently retargeted onto the new occupant.
- `d ≥ 256`: the sign test **inverts** — the very case part (2) names. `allocated[S]` is still 1 whenever the current occupant of `S` is live, which is the ordinary steady-state case, so the gate admits it. Worked example (`m=9`): `F − S_ref = 300` ⇒ `is_before(F, ref) ⇔ MSB(300) = 1` ⇒ TRUE ⇒ `is_not_before(visibility_frontier, sq_snap)` = FALSE forever ⇒ a RAW registration that never releases (a wedge); with `F − ref = 200` the inverted sense instead reads the dead reference as younger ⇒ a dependency released early. Both are the "wrong answer" G-18 promises to convert into "a defined resolution".

So the gate's sound coverage is `{d < 128} ∪ {d ≥ 128 ∧ slot currently free}`, and it **fails in a strict superset of the band it was ruled for**. The sound operands are (a) `entries[ref mod VSQSize].serial == ref` — impossible as written, because **the entry table declares no id/era field** (VSQ §2's table: `allocated, rob_idx, uop_idx, nsLsElem, barrier, barrier_processed, link_head, executed, fault` + three pointers; no serial), or (b) window membership `dealloc_ptr ≤ ref < enq_ptr`, which needs **no new state** (both pointers exist, `VSQ:71`) and is exact because the window ≤ 128 < 256. Option (b) is what `VSQ:162` already asserts as a fact — "the live entries are exactly the **contiguous allocation window between the dealloc frontier and the allocation frontier**" — but that sentence derives the *assert*, is never adopted as the *gate*, and is not exported.

**Export half (A5 F-09):** `VSQ §1.3` lists `vsq_free`, `vsq_id_of(rob_idx,uop_idx)` / `entry fields`, `age_matrix(a,b)`, `frontier facts`, `empty/recovering` — no `allocated`-by-VSQ-id read, and its listed consumers (RAW/VectorLSQ/StoreUnit) do not include the gate consumers, yet `LRQ:142` claims the bit is "**the VSQ's §1.3 export**". On the load side `VLQ §1.2` (heading "read by parent W17 / RAR / LRQ / dispatch") exports only `ld_wb_ptr`, `free_count`, `valid_count/empty/full`, `recovering` — no per-entry `allocated`. The "forbids" half is **not** supported: `VLQ:73` is a *mutation-discipline* line ("nothing outside the VLQ ever touches `entries`") whose **same sentence** instructs "readers must check `allocated` first"; read as a read-forbid it contradicts itself.

**G-18a falsifiability — answer: yes, it is vacuous under the derivation reading, and the section carries a second, contradictory reading.** `VSQ:160` states the assert as "max over **live references** of (dealloc frontier − the reference's `sq_snap`) < `VSQSize`", and `VSQ:162` derives it from "the gate admits only **live** targets". If the max ranges over references whose *target* is live, then `sq_snap ≥ dealloc_ptr` ⇒ every term is ≤ 0 ⇒ the assert **cannot fail**, which is verbatim G-18a's own stated reason for rejecting `2^(m−1)` ("can never fail and therefore checks nothing", `ADR:279`). But `VSQ:166`/`:175` define the operand set the other way — "**every surviving carrier** … whose compare can be evaluated **after the referenced entry might have deallocated**", checked "on **every cycle** against each live carrier's `dealloc frontier − sq_snap`" — under which the span is **unbounded** (a carrier that survives ≥ `VSQSize` allocations fires the assert) and the assert would fire on states §3.3b(iii) says the *gate* is supposed to handle, contradicting `VSQ:250`'s "assert the hard assert **never fires** over an adversarial stream". So: not unfalsifiable simpliciter; **the assert has no pinned operand set, and one of the two readings makes it vacuous.** The reason G-18a gives for rejecting `2^(m−1)` is exactly what makes its own form vacuous under its own derivation — A11 F-04's core is correct; its one-word claim "unfalsifiable" is correct only under that reading.

## 5. Four vs five frontiers — adjudication

Sites that state a count: `Block:49` "**The **five** ordering frontiers** — st_addr_ready, drain, visibility, retire_ready, data_ready"; `Block:80` (I17, five, no count word but lists five); `Block:687` ("the **five frontiers'** advance/min-rule"); `VSQ:19` I17 "**FIVE** pointers — four per ADR §14 G-3, the fifth per ADR §16 `g-L11`"; `VSQ:60` "derives the **FIVE** prefix pointers"; `VSQ:263` "**five pointers**"; `Parent:261` "the **five** frontiers as VSQ ids — … **a consumer reading the set as closed at four is a defect**"; `PSQ:54` "the **FIVE** VSQ-id prefix pointers"; `PSQ:248` "the per-entry facts driving the **five** pointers"; `PSQ:246` "The **four** ordering frontiers — st_addr_ready, drain, visibility, retire_ready … (**A fifth sibling, … `data_ready`, is the same pattern over this structure's per-entry `dataValid` fact — it is enumerated with its producer/consumer at §1.2; this section's four are the ones this structure's *residency, drain, check-complete* facts drive.**)".

`PSQ:246`'s "four" is **section-scoped and self-reconciled in the same line**, and it is the count ADR §20 G-2 itself preserves (`ADR:256`: "`PSQ §3.8`'s 'All four' sentence is corrected to state what each of the four actually carries") — §3.8 defines exactly four bullets and `data_ready`'s producer is `dataValid`, not the residency/drain/check-complete family. **A8 F-04 REFUTED** as a contradiction; at most a NIT that a bare "The four ordering frontiers" heading reads set-wide when I17 reads five (and `Parent:261` warns against that reading). Per I17/§1.2 the set-wide number is **five**, and every file already says five.

## 6. Verdicts and minimal repair

| item | verdict | evidence line | minimal repair |
|---|---|---|---|
| **A2 F-02** [BLOCKER] four fields survive the recycle | **CONFIRMED** (store-visibility half of the consequence **overstated** — `PSQ:255` holds a pre-STA store) | `VSQ:97` / `VSQ:79,80,81,82` / `VSQ:110,147` clear only `allocated` / `VSQ:125,135` / obligation `VSQ:248,251` | add `executed := False`, `barrier_processed := False`, `fault := none`, `link_head := invalid` to the carve write set at `VSQ:97` (the admission edge is the one edge every occupant passes — G-3's own argument), and re-word `VSQ:90`. No new port, edge or width. |
| **A14 F-02** [BLOCKER] same four, "M3's wedge reopens" | **CONFIRMED** for the barrier/fault/wedge-by-class-test paths; the **wedge** half is conditional on how "no cflow link list" is evaluated (undefined — see §3.5) | `VSQ:106`, `VSQ:135`, `PSQ:142`, `Block:410`, `PSQ:250` | as A2 F-02, **plus** state the class predicate for `VSQ:106` trigger (b) explicitly (recommend `barrier ∨ psLsElem = 0` — both already published), never `link_head == none`. |
| **A2 F-01** [BLOCKER] cancel-return records clear at an edge the PSQ never receives | **CONFIRMED** | `PSQ:71`/`PSQ:77` "cleared at the uop's free/dealloc"; `PSQ:59`/`PSQ:214` that event is **fired by** the PSQ (and never exists for a placeholder); `PSQ:242` clears on cancel only; `PSQ:142` "**§3.7 picks its branch by *which* record is written**" | two consistent options: (a) clear `sta_nsLsElem`/`nsLsElem_resv`/`psLsElem_latched` at the admission edge exactly as G-3 does for `sta_done` (`PSQ:81,140`); or (b) re-key §3.7's branch selector on `sta_done[vsq_id]`, which G-3 already guarantees fresh. Both close the leak: a pre-STA successor would otherwise take the STA'd arm and return the *previous* occupant's `psLsElem_latched`. |
| **A2 F-09** [MINOR] predecessor-`link_next` writer + tail handle | **PARTIAL** — "only declared writer is allocation" is **false** (`PSQ:150` "later calls only extend the `link_next` chain"), but `PSQ:120`'s row does say "Set / cleared by: allocation" only, and **no tail handle exists** (grep §2) | `PSQ:120` vs `PSQ:150`; `ADR:244` "each subsequent arrival links its predecessor's `next`" | reconcile the two rows and state the handle: either add a `link_tail[vsq_id]` written at the first call and updated per call, or state that the predecessor is found by walking `link_head → link_next` (bounded by `psLsElem ≤ MaxFlowNum`, survives §3.6 swaps since both arrays carry `link_next` per `PSQ:134`). Text fix; the *choice* is **[gap]** (a new field vs a bounded walk). |
| **A2 F-08** [MINOR] `youngest_psq_record` includes ORB entries | **REFUTED** | `PSQ:69` fixes `ctrl[i]` to `i ∈ [0, PSQSize)`; the ORB array is `orb[j]`, `j ∈ [0, ORBSize)`; the definition is `max over i of ctrl[i].vsq_id` (`PSQ:100`) ⇒ PSQ-array only by index domain. `PSQ:134`'s "the two tables above, indexed `j`" is the source of the misreading | none required; optional NIT — restate the index domain inside `PSQ:100`'s definition so the ORB mirror paragraph cannot be read into it. |
| **A17 F-06** [BLOCKER] gate reads a per-slot bit, entries declare no id/era, sound window test not adopted/exported | **CONFIRMED** (derivation §4) | `VSQ:59,164`; `Block:582`; `RAR:104`; `LRQ:142`; `VSQ:162`; `VSQ §2` table (no serial field) | redefine the gate operand as **live-window membership** `is_not_before(state_dealloc_ptr, ref) ∧ is_before(ref, state_enq_ptr)` (no new state; exact because the window ≤ `VSQSize` < `2^(m−1)`), export it (`VSQ §1.3` / `VLQ §1.2` rows), and restate it at all five sites + `Block:582`. **[gap]** if the alternative (a per-entry `serial`/era field, equality test) is preferred — that is new state. |
| **A5 F-09** [MAJOR] gate operand has no declared export at either structure | **PARTIAL** — export gap CONFIRMED (`VSQ §1.3`, `VLQ §1.2` list no `allocated`-by-id read; `LRQ:142` cites a VSQ §1.3 export that does not carry it); "VLQ:73 **forbids**" REFUTED (mutation-discipline line; the same sentence tells readers to check `allocated`) | `VSQ:58-61`; `VLQ:39-46`; `VLQ:73`; `LRQ:142` | add one read row to each §1.2/§1.3 (`target_alive(id)`), and fix `LRQ:142`'s citation to point at it. |
| **A11 F-04** [MAJOR][gap] G-18a assert unfalsifiable | **PARTIAL** — vacuous under `VSQ:158/160/162`'s reading and self-contradictory with `VSQ:166/175`'s; not unfalsifiable simpliciter | `ADR:279`; `VSQ:158,160,162,166,175`; `VSQ:250` | pin the quantifier: state that the max ranges over **carriers whose target is not live** (else the assert checks nothing), and re-home the "live-target" case to the gate; then `VSQ:250`'s "never fires over an adversarial stream" must be replaced by the resolution contract. **[gap]** — the choice of operand set is a design decision, not prose. |
| **A8 F-04** [MAJOR] `PSQ:246` four vs five | **REFUTED** (see §5) | `PSQ:246` in-line reconciliation; `ADR:256` preserves "the four"; `PSQ:54,248` say five | none; optional NIT to retitle the §3.8 lead as "the four frontiers this section's facts drive". |

### New items this verification surfaced (report up)

- **F-V4-01 [MAJOR][B/C][gap]** — `VSQ:106`/`VSQ:135`'s class predicate "**an entry with no cflow link list**" (ADR §20 M3's free trigger (b), and the whole G-12 zero-participation class) is never defined in terms of declared state. Nearest: `VSQ §2`'s `link_head` row (reset `none`, no clearer) and `entries[i].barrier`. Under-specified as the only rule separating M3's liveness fix from the residue bug of §3.
- **F-V4-02 [MAJOR][B/C]** — `data_only` (PSQ/ORB) is **declared and read but has no setter and no clearer**. `PSQ:134` adds it as "one ORB-only discriminator, `data_only`, which is the `¬data-only` term §3.6's `eligible` test already reads"; `PSQ:225` uses it in `eligible`; grep `data[-_]only` over all 15 files gives exactly one occurrence of the identifier form (`PSQ:134`) — every other hit is prose "data-only". So `eligible` is unevaluable as written, and an ORB slot recycled from a data-only entry to a full post-STA cflow inherits the kind bit ⇒ never promoted ⇒ ORB promotion stall. Same defect class as the VSQ four fields, in the ORB array.

## Checked and clean

- `sta_done` recycling: `PSQ:81` + `PSQ:140` clear it at the admission edge with the three named free paths enumerated; `VSQ:282` correctly records "no site here" for the VSQ. G-3 is **landed** at both named homes.
- `allocated` clear ownership: `VSQ:110` (1a) + `VSQ:147` (cancel) + `VSQ:75` row — consistent, and the source of ADR §20 G-21's "no rule re-sets `allocated` after a cancel" argument (`ADR:285`), which I confirm holds.
- `drained` / `visibility` / `retire_ready` placeholder carve-outs: `PSQ:251,252,255` and `VSQ:106,135` agree; `PSQ:252`'s "do NOT implement the carve-out by granting a placeholder `sta_done`" is consistent with `PSQ:81`'s meaning clause.
- `scheduled` recycling (`LRQ:86,108,146,182`): set at the birth edge, cleared at every s3 fate — recycling-safe; quoted here because it is the model the four VSQ fields lack.
- The age-key **width** chain (`Block:58`, `Block:123/124`, `VSQ:30`, `VSQ:158/162`, `Block:199`): internally consistent at all three `VSQSize` tiers; the quadrant-form sentence at `Block:58` matches `ADR:279`.
- `VSQ:250`'s carrier enumeration matches `ADR:279`'s five carriers (`sq_snap`, `block_ref`, `ss_dep.sq_idx`, `mdp_wakeup` `vsq_ids`, the RAR registration), and `Block:82` I19 carries the fifth.

## Not covered / out of reach

- I did not re-check A14 F-01 (`link_head` written by the PSQ over an edge absent from every interface table) or A14 F-03 (`psLsElem_latched`'s declared clear vs §3.7) — both are adjacent to this cluster and my §3/§6 material supports them, but they are their owners' items.
- No model run, no test execution (per brief §8). Line numbers are for HEAD `720fef444f` only.
- `data_only`'s intended setter (StoreUnit §3.5's early-STD path vs PSQ §3.2's "Early form") was not adjudicated here — I established the absence of a declaration, not which site should carry it.
