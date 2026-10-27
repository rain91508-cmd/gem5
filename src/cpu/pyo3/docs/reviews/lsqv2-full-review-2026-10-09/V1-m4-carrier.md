# V1 adversarial verification — ADR 0043 §20 M4 carrier cluster (`field_idx` / `chunk_idx`)

## Verdict

**The cluster is REAL, and its root cause is a false statement about the ADR.** M4 ruled an
**8-field** tuple onto **both** vector execute ports; the specs at HEAD carry it on the **store**
port at only two sites and on **no** load site, and `Block:377` justifies the asymmetry by
asserting that "M4's own tuple does not enumerate" `field_idx`/`chunk_idx` — which the ADR text
contradicts verbatim — then declares the load-side carrier "not ruled here … reported, not
settled". That is the brief §2 highest-class defect (a ruled item presented as open), and it was
introduced in the *same* commit (`1d3c55aaca`, 2026-10-08) that wrote M4's tuple into the ADR.
Consequence is not cosmetic: `VectorLSQ §3.4`'s SEGMENT formula is declared "consumed by
Vector-STA/**LDU** at cflow formation", needs `field_idx`, has no load-side carrier, and the two
sites that would close the gap are struck as forbidden. Two sub-claims are refuted or narrowed
below. I found no fabricated quote among the six Phase-1 citations except one wrong line number
(`A6 F-03`'s `VecLSQ:16`).

## 1. What M4 actually ruled (verbatim, ADR 0043:226)

> "**RULED:** the shape fields ride the **two vector execute ports** — `execute_vec_load` and
> `execute_vec_store` each gain `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`.

Same bullet, its diagnosis: "`execute_vec_load`/`execute_vec_store` carry the operand set and
`uop_idx` only". Same bullet, its `Homes:`: "**Homes**: Block §3.5(a), LoadUnit §1.1, StoreUnit
§1.1, VectorLSQ §1.1 · IQ_Block_Spec §4, Parent §1/§2, LRQ §2, MergeBuffer §5/§1, PSQ §1/§2,
StoreSetCL §5, VirtualStoreQueue §0, ReadOperand_Block_Spec §1". So: **both** ports, **8** fields,
and `field_idx`/`chunk_idx` are inside the ruled tuple, not adjacent prose.

Amending bullets — none scopes M4 to the store side. `ADR:268` (G-13) says only
"**§20 M4 rules only that the shape rides the port**, never its granularity" (it settles
`vl`/`vstart` granularity and *reaffirms* both ports: "on `execute_vec_load`/`execute_vec_store`").
`ADR:272` (G-17) is about `LsInstEntries` depth and touches nothing here. `grep -no "§20 M4" <ADR>`
→ `226`, `268` only: M4 is referenced nowhere else, so no later bullet narrows it.
`field_idx`/`chunk_idx` occur **once** in the whole ADR — inside M4's own ruled tuple (`ADR:226`).

## 2. Census (run at HEAD `720fef444f`)

`grep -rn "field_idx\|chunk_idx" docs/block_spec_cl/` → **36 occurrences on 18 lines in 4 files**:
`LSQv2_VectorLSQ_SubBlock_Spec.md` 9 lines · `LSQv2_Block_Spec.md` 7 · `LSQv2_StoreUnit_SubBlock_Spec.md` 1 (`:54`)
· `LSQv2_TestbenchInjection_Spec.md` 1 (`:66`). **Zero** in `LoadUnit`, `LSQParentCL`, `ReadOperand`,
`MergeBuffer`, `LRQ`, `LQSupport`, `VirtualLoadQueue`, `VirtualStoreQueue`, `PhysicalStoreQueue`,
`StoreSetCL`, `RAW`, `RAR` (per-file `grep -c` loop, all 16 files listed in the brief).
Reference volume: `execute_vec_load` 109 occurrences / 89 lines; `execute_vec_store` 35 / 33 lines.

Every site that restates a **payload tuple** (12 lines, 13 tuple instances), read line by line:

| # | site | port | `field_idx`/`chunk_idx` |
|---|---|---|---|
| 1 | `Block:374` | load | **NO** |
| 2 | `Block:375` | store | **YES** (`…**field_idx, chunk_idx**…`) |
| 3 | `LoadUnit:59` (§1.1, named home) | load | **NO** |
| 4 | `LoadUnit:16` (§0) | load | **NO** |
| 5 | `StoreUnit:54` (§1.1, named home) | store | **YES** |
| 6 | `Parent:55` (W2, named home §1/§2) | load + store | **NO / NO** |
| 7 | `VectorLSQ:47` (§1.1, named home) | load | **NO** |
| 8 | `VectorLSQ:48` (§1.1, named home) | store | **NO** |
| 9 | `TBInject:67` (§4) | load + store | **NO / NO** |
| 10 | `ReadOperand:87` (§1.4, in named home §1) | load | **NO** |
| 11 | `ReadOperand:91-92` | store | **NO** |

Field-*listing* sites that are not full tuples (`Block:255/276/377/551/587`, `Parent:266`,
`LoadUnit:108/116`, `StoreUnit:16/260`, `TBInject:154/169`, `VectorLSQ:107/186`) add 10 more lines;
of the 22 field-listing lines total, **3** mention `field_idx` (`Block:375`, `Block:377`,
`StoreUnit:54`). So the tuple is on **2 of 13 payload restatements** (3 of 22 field lists), both
store-side, and on **no** load declaration anywhere in the set. `chunk_idx` appears on 7 lines and
**no addressing formula consumes it** (see refutation R-2).

The named homes of the 6-field shape group *mis-attribute* it to M4, which is what propagates the
short form: `LoadUnit:59` — "The SHAPE rides this port — `(vecMode, eew, nf, vl, vstart, nsLsElem)`
(ADR §20 M4…)"; `Parent:55` — "the `(vecMode, eew, nf, vl, vstart, nsLsElem)` shape fields are ADR
§20 M4"; `TBInject:154` — "(ADR §20 M4; **the ruled 10-field-plus-shape form, Block §3.5(a)**)"
while its own store tuple on the same line omits the two fields. `TBInject:67` — "**The port
payload is now the 10-field-plus-shape form (ADR §20 M4 — the ruled form is Block §3.5(a)'s…**".

## 3. The three questions

### (a) Is M4 applied at its named homes? — **PARTIALLY APPLIED (1 of 4 clean)**

- **Block §3.5(a)** — PARTIAL. Record rows carry both fields (`Block:339` "`field_idx: int  #
  SEGMENT: this uop's field group within the element…`", `Block:342` "`chunk_idx: int`"); the store
  row carries them (`:375`); the load row does not (`:374`).
- **StoreUnit §1.1** — **APPLIED** (`:54`, both fields inside the payload).
- **LoadUnit §1.1** — **NOT APPLIED** (`:59`, 18-field list ending `…nsLsElem, cluster_id,
  iq_local_id)`).
- **VectorLSQ §1.1** — **NOT APPLIED on either row** (`:47` load, `:48` store — the store row says
  "the Block §3.5(a) operand set **with … the same ADR §20 M4 uop-SHAPE group**" and thereby
  contradicts the row it cites).
- Named dependents: **Parent §1/§2 NOT APPLIED** (`:55`); **ReadOperand §1 NOT APPLIED**
  (`:87`, `:91-92`, under the heading "The ruled payload shapes (Block §3.5(a) E4a — the same field
  spellings LoadUnit §1.1, StoreUnit §1.1, VectorLSQ §1.1 and the parent's W2 carry)", which is
  false of Block §3.5(a)'s store row).

### (b) Can an implementer compute the four addresses? — **store SEGMENT yes; load SEGMENT NO; both chunked-INDEXED: no formula exists**

SEGMENT **load**, walking `VectorLSQ:126` term by term — `base + (e × (nf+1) + field_idx) ×
(EEW/8)`:
`base` ← `base_vaddr` (on `execute_vec_load` ✓) · `e` ← `uop_idx` + `VLEN/EEW` range (✓, `:374`) ·
`nf` ← ✓ · `EEW` ← `eew` ✓ · **`field_idx` ← ABSENT — first missing input.** No load carrier
exists: `execute_vec_load` (`Block:374`, `LoadUnit:59`, `Parent:55`, `VecLSQ:47`, `ReadOperand:87`)
omits it; the per-instruction record `ls_insts[rob_idx]` field list (`VecLSQ:70`: `{valid, tid,
rob_idx, vecMode, sew, eew, nf, fof, sext, vl, vstart, vma, vta, uopNum}`) omits it and is
per-**instruction** while `field_idx` is per-**uop**; the three per-uop fields that moved to the IQ
entry are `{entry_id, mb_index, dest_vec_reg}` (`Block:383`, ADR §20 G-5 (i)) — not `field_idx`;
the dispatch `VecLSQUop` that does hold it is not on the execute path and `Block:368` assigns
"flow addressing from the **execute-port** operand set". Derivation from `uop_idx` is textually
barred: `VectorLSQ:126` "`field_idx` is an explicit payload field (Q-4's ruling — no `mod`
arithmetic in the LSQ)" and the strike row `VectorLSQ:208` (superseded: "The addressing-row
enumeration `f = k mod (nf+1)`, `e = k div (nf+1)`" → "`field_idx` per uop as an explicit payload
field"). Scope is not in doubt: `VecLSQ:118` "consumed by Vector-STA/**LDU** at cflow formation",
restated at `VecLSQ:20` and `VecLSQ:24`. **LoadUnit §3.1a #1** lists exactly the shape it believes
arrives — "`vecMode`, `eew`, `nf`, `vl`, `vstart`" — i.e. the load spec has internalised the short
group and never asks for the term its own §3.4 source requires. **SEGMENT load address is
uncomputable as written → BLOCKER.**
SEGMENT **store**: computable at `StoreUnit:54`/`Block:375`, but `Parent:55`, `VecLSQ:48`,
`ReadOperand:91` and the TB driver `TBInject:67`/`:154` declare the *same port* without the field —
so the set contains two normative `execute_vec_store` payloads, and the stub that must *drive* the
port omits it (`TBInject:67` "the ruled form is Block §3.5(a)'s"), which makes the SEGMENT store
path untestable as injected. Axis B, MAJOR — **not** "uncomputable at every site".
INDEXED-with-chunking (either direction): **no formula in the set consumes `chunk_idx`** —
`VecLSQ:125` is `base + index_operand[e]` with no chunk term, and `chunk_idx` is declared as
"INDEXED-with-chunking / decode-supplied chunk ordinal **where applicable**" (`Block:342`) with
zero normative consumers. So its absence blocks nothing computable; it is a ruled-but-undelivered
field with no stated consumer (see R-2).

### (c) Is a ruled item presented as unsettled? — **YES. One site.**

`Block:377` verbatim: "They ride `execute_vec_store` alone (**the load side's carrier is not ruled
here — the load port row above is deliberately unchanged and the question is reported, not
settled**)." Settled against it, `ADR:226` verbatim: "`execute_vec_load` **and** `execute_vec_store`
**each gain** `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`". And the same
`Block:377` sentence carries the false premise: "The STORE port carries two more members of the
same `VecLSQUop` record — `field_idx` and `chunk_idx` … **which M4's own tuple does not
enumerate**". It does enumerate them. `grep -rn "not settled"` over the 15 files hits only
`Block:377` (and `Block:81`, an unrelated `visibility`/G-2 item), so this is one site, not a
pervasive open-marker.

## 4. Verdict table

| Phase-1 item | Verdict | Evidence (verified line) |
|---|---|---|
| A6 F-03 | **CONFIRMED** (store-restatement divergence; `VecLSQ:16` cite wrong) | `Block:375` ✓ / `StoreUnit:54` ✓ vs `Parent:55`, `TBInject:67`, `TBInject:154`, `VecLSQ:48` all ✗; "the ruled form is Block §3.5(a)'s" `TBInject:67` |
| A10 F-01 [BLOCKER] | **CONFIRMED** | `Block:377` "reported, not settled" + "which M4's own tuple does not enumerate" vs `ADR:226` "`execute_vec_load` and `execute_vec_store` each gain `(… nsLsElem, field_idx, chunk_idx)`"; `Block:374` load row omits |
| A12 F-01 [BLOCKER] | **CONFIRMED** except the "INDEXED" half (see R-2) | 2 of 13 payload restatements (`Block:375`, `StoreUnit:54`), 0 of 7 load declarations; `VecLSQ:126` formula + `VecLSQ:118` "STA/LDU"; `VecLSQ:126`/`:208` bar derivation; `identifiers()` at `tools/diag/homes_dependent_census.py:171-174` — reproduced: extraction of the tuple yields `['each gain', '. Precedent:']`, `field_idx`/`chunk_idx` never emitted, so gate 3 reports "M4 ok (6 ids)" |
| A14 F-05 | **CONFIRMED** (load side has no carrier at any layer) | `Block:374/377`, `LoadUnit:59`, `Parent:55`, `VecLSQ:47/70/118/126`, `ReadOperand:87` |
| A15 F-07 | **CONFIRMED** | `ReadOperand:91-92` store tuple omits both fields under the header claiming "the ruled payload shapes … the same field spellings LoadUnit §1.1, StoreUnit §1.1, VectorLSQ §1.1 and the parent's W2 carry" |
| A6 gap-C (ADR §8 `elem_to_cflow` on the deleted uop record / VSQ link head) | **CONFIRMED as an ADR-internal item, but NOT part of this cluster** | `ADR:85` "routes bytes via the STA-computed element→cflow map (**on the uop record / VSQ link head**)". Root cause = ADR's own §8 not tombstoned; the specs are correct and ahead of it (`StoreUnit:99` "the element→cflow map is NOT here … The former record-resident claim … is STRUCK by ADR §20"; `VecLSQ:237`). Different ruling (`§20`'s *second* bullet), different repair site; consolidate separately |
| A18 related item (SEGMENT load "presented as landed" vs "unsettled") | **PARTIALLY-CONFIRMED — scope mismatch, not contradiction** | `VecLSQ:251` §8 #9 and `VecLSQ:126` close "**Q-4 payload carry**" against the `VecLSQUop` **record** listing, which is factually landed (`Block:339/342`); `Block:377` speaks about the execute **port**. They are different propositions, so there is no direct self-contradiction — but §8 #9's "No cross-family edit remains on this item" does over-close an implementer-visible gap, since §3.4's formula is the LDU's source and the port lacks its term |

## Refutations

- **R-1 (A6 F-03 cite `VecLSQ:16`)** — wrong line. `VecLSQ:16` is the ADR §2/I1 per-uop
  allocation-and-credit bullet and states no port payload. The intended site is `VecLSQ:5`
  ("`execute_vec_load`/`execute_vec_store`, W2 — the full Block §3.5(a) operand set **including the
  per-uop selector `uop_idx`**") or `VecLSQ:48`. Line drift, not fabrication — the finding survives
  on the other four sites.
- **R-2 (the `chunk_idx` "uncomputable" half, as applied to INDEXED)** — not demonstrable. No
  formula anywhere consumes `chunk_idx`; its only declared use is a "decode-supplied chunk ordinal
  **where applicable**". So omitting it cannot make an address uncomputable. What remains true is
  that M4 ruled it onto both ports and it is on neither load port — a delivery gap with no
  demonstrated consumer, which the repair must resolve by **either** carrying it **or** recording
  that M4's field has no LSQ consumer (that is an architect statement, not a spec edit).
- **R-3 ("the load half was genuinely never ruled")** — refuted by `ADR:226` verbatim ("**each
  gain**", 8 fields) and reinforced by `ADR:268` G-13, which re-asserts the pair "on
  `execute_vec_load`/`execute_vec_store`" without ever removing a field. No ADR bullet scopes M4 to
  the store port.

## 5. Minimal repair (functional)

1. **Port**: `execute_vec_load` gains `field_idx` and `chunk_idx`, positioned **inside the M4 shape
   group beside `nsLsElem`** and ahead of the `cluster_id`/`iq_local_id` pair, exactly as
   `execute_vec_store` carries them (`Block:375`, `StoreUnit:54`) — i.e. the load row becomes
   M4's 8-field tuple, 20 fields total. **Cycle**: read at the **`execute_vec_load` accept /
   coalesce-stage s0**, by the Vector-LDU, as an input to `VectorLSQ §3.4` flow-`k` address
   formation — the same cycle the shape group is already consumed (`LoadUnit §3.1a #1`), and the
   same cycle G-11 frees the record, so the field cannot come from the record.
   **Owner**: producer = the vector issue router (Parent **W2**, `Parent:55`) sourcing both fields
   from the uop's own `VecLSQUop` (`Block:339/342`) as a **dispatch-latched echo** on `g-18`'s
   precedent — M4's own words; consumer = LoadUnit §3.1a #1, and the participation/address
   derivation stays LoadUnit's.
2. **Restatements to move with it** (all 13 tuple instances + the 3 "the ruled … form"
   attributions): `Block:374`, `Block:377` (delete the "not ruled here / reported, not settled"
   clause **and** the false "which M4's own tuple does not enumerate"), `LoadUnit:16/59`,
   `Parent:55` (W2, both tuples), `VectorLSQ:47/48`, `TBInject:67/154`, `ReadOperand:87/91-92`,
   and the shape-group shorthand at `Block:255/276/551`, `StoreUnit:16`, `VecLSQ:5`, `LoadUnit:59`'s
   "(ADR §20 M4)" attribution — every site that says M4 ruled 6 fields must say 8.
3. `VectorLSQ §8` #9 / `§3.4:126` "[LANDED]": restate the closure as **record-landed, port
   half-landed** so it stops reading as "no edit remains".
4. `ADR §8:85` `elem_to_cflow` parenthetical (A6 gap-C) — separate ADR-tombstone action, not this
   repair.
5. Gate 3: `identifiers()` cannot see any ruled tuple, so "GATE 3 PASS / M4 ok (6 ids, 12 listed
   files)" is not evidence for this class. Recommend the consolidator record that **gate (iii) is
   blind to rulings whose payload is a parenthesised tuple** — I verified this for M4 only and did
   not count how many of §20's 45 parsed rulings are tuples, so treat the breadth as unmeasured.
   An owner/tooling item, `[gap]` in process terms.

**Does it need an architect ruling?** **No** for item 1 — the tuple, both ports, and the precedent
(`g-18`) are already ruled text in M4; the specs must be brought to it, which is an application, not
a decision. `[gap]` **only** if the architect chooses to *keep* the load port short: that would
overturn an explicit §20 ruling and simultaneously require (i) a stated `uop_idx → field_idx`
derivation (today barred by "no `mod` arithmetic") and (ii) a declared consumer for `chunk_idx`.
Both directions are decision-level, so the consolidator should route item 1 as an application fix
and open `[gap]` only for `chunk_idx`'s missing consumer (R-2).

## Checked and clean

- `ADR:226` read whole; tuple, `Homes:`, "each gain" verified verbatim; `field_idx`/`chunk_idx`
  occur nowhere else in the ADR (grep → 1 line).
- `ADR:268` (G-13) and `ADR:272` (G-17) read whole: neither amends M4's field list; G-13's
  "Rejected: carrying both under distinct names (adds two fields to a frozen group M4 just ruled…)"
  concerns a *per-uop `vl`/`vstart` pair*, not `field_idx`/`chunk_idx` — checked and does **not**
  rescue `Block:377`.
- `Block:339/342/363/374/375/377/383/594/710`, `StoreUnit:16/44/54/120`, `LoadUnit:58/59/§3.1a #1`,
  `Parent:54/55/56/57`, `TBInject:65/66/67/154/169`, `VecLSQ:5/16/20/24/47/48/70/§3.2 #2/§3.4
  118-128/207/208/216/237/251`, `ReadOperand:84-103` — all read at HEAD `720fef444f`.
- No spec site states that `field_idx` is store-only by design; the only such text is
  `Block:377`'s "not ruled here" hedge (`grep -rn "field_idx" | grep -i "store port|load side|…"`
  → 1 line, `Block:377`).
- Provenance: `git log -S"the load side's carrier is not ruled here"` and
  `git log -S"vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx"` both → `1d3c55aaca`
  (2026-10-08) — the item is **live at HEAD** and not closed by a later pass (brief §4 rule 5).

## Not covered / out of reach

Not reviewed: whether `chunk_idx` has any meaning in the ISA encodings this set scopes (would need
the pyisa/RVV encoding reference); whether decode's `uopNum` split order
(`Block §2.1`) makes `field_idx` arithmetically recoverable from `uop_idx` — the specs forbid the
derivation, so I did not adjudicate it; no CL model or test was run (review-only); other §20
clusters (credits, `sta_done`/FENCE, age-space) untouched by instruction.
