# Fix log — `[g-*]` grill pass, load family `L-rar-raw` (2026-10-06, Wave-3, spec-fix implementer)

**Scope:** `docs/block_spec_cl/LSQv2_LoadQueueRAR_SubBlock_Spec.md` and `docs/block_spec_cl/LSQv2_LoadQueueRAW_SubBlock_Spec.md` **only** (LSQv2_Block, LRQ, PSQ, Parent, StoreSetCL, StoreUnit, VSQ, LoadUnit read; none edited).

**Authority:** ADR 0043 **§16** (batches 1–2) + **§17** (batches 3–4 + singletons; "the grill list CLOSED"), plus the referenced **§15 R4**, **§15 R1**, **§14 G-1 (and its AMENDMENT / MC-13)**, **§14 G-4**, **§14 G-5**, **§14 G-6**. Normative homes used as the citation targets: **RAR §0/§2 for `g-L13`**, **Block §2.1 for `g-frag1`**, **§15 R4 for `g-12`**, **PSQ §3.6 / LSQParentCL §1.2a for `g-PE`**.

**Hygiene evidence (measured after the final write):**

| File | Lines (HEAD → now) | `grep -c $'\r'` | bare-CR bytes | Headings | Diff |
|---|---|---|---|---|---|
| `LSQv2_LoadQueueRAR_SubBlock_Spec.md` | 178 → **192** | **0** | **0** | **19 = HEAD (same set, same order)** | +23 / −9 |
| `LSQv2_LoadQueueRAW_SubBlock_Spec.md` | 199 → **217** | **0** | **0** | **18 = HEAD (same set, same order)** | +28 / −10 |

Pipe-count check: every contiguous `|`-row block in both files has a **uniform** pipe count (scripted check over all tables — `MIXED` never fired). CRLF convention preserved (repo convention CRLF = 0).

---

## 1. Rulings applied

| Ruling (ADR §) | File | § | What changed | How verified |
|---|---|---|---|---|
| **`g-L13` — DELETE `rar_reg`; RAR's `lrq_idx` carries the association (NORMATIVE HOME = RAR)** | RAR | §0, §2, §3.3, §6, §7 | **§0 gains the dedicated `g-L13` bullet** stating the ruling outright (deletion arm taken; the association is this file's `entries[i].lrq_idx`; the LRQ cites it by name; "do not re-introduce a `rar_reg` name"). **The old §0 G-4 bullet's back-reference clause is STRUCK in place** — it read "the LRQ's `rar_reg` field is a back-reference, not an owner", which cannot stand once the field is deleted. **§2's `lrq_idx` row rewritten as *THE* association carrier** (its premise is now the deletion, not "`rar_reg` declared not load-bearing"; adds the liveness note that the field is a provenance name, never a pointer the free path follows). **§3.3 #1** now reads "There is no LRQ-side handle to consult". **§6**: `test_rar_association_field.py` (iii) inverted to assert the **absence** of `rar_reg` on both sides; `test_registration_lifetime.py`'s "assert the LRQ's free of `rar_reg`" re-worded so the test does not read as obligating a deleted field. **§7**: new delta bullet + a new §16/§17 table naming this file the normative home. | `grep -n rar_reg` on RAR → **4 hits, all strike/deletion/tombstone records** (was 6, three of them live-descriptive). LRQ §2/§1.1/§3.1/§3.5/§7 already assert the deletion — no sibling reads it as live (see §4 below). |
| **`g-frag1` — KEEP the dead store-side `is_frag1` in `ReqTagW` (NORMATIVE HOME = Block §2.1)** | RAR, RAW | §0/§7 (RAR), §7 (RAW) | Cited, **not restated**: both files' only claim is that `is_frag1` is the **load-only live bit** (sole setter = the load's two-pass splice, LoadUnit §0) and that **nothing on either structure's path reads or writes it**. RAR's §0/§7 R4 bullets carry `[g-frag1]` **CLOSED** with "Block §2.1 is the normative home"; RAW's §7 R4 row carries the same. **Neither file shrinks nor re-derives the bit.** | Block §2.1's `ReqTagW` row + the note below the width table read (read-only): the KEEP ruling and the "do not tidy the bit away" warning are intact there. Neither of my files previously claimed the store-side bit was removed — **verified clean** (`grep is_frag1` → no "removed"/"shrunk" claim in either). |
| **`g-12` — closed by construction by §15 R4 (TOMBSTONE; re-verify, not re-litigate)** | RAR, RAW | RAR §0/§7, RAW §7 | Both R4 bullets re-labelled **`[g-12]` CLOSED / TOMBSTONE** with the reason ("ADR §15 R4 is the normative home; this file states only its own half — there is no load-side high-side producer to remove"). RAW's row additionally keeps the §1.1 payload-slot / §3.3 P1 consequences. | **No residual UQ/high-side producer model in either file** — a scripted `grep` for the four UQ/producer tokens (`UnalignQueue`, `xhold`, `uq`, `uq_pending`) on both files returns **only** RAW:194's R4 row (which *records* the deletion) and RAR's two R4 bullets (which strike the reading). **Clean.** |
| **`g-PE` — `reader_guard` is PSQ-internal; the nine reader sites read the PSQ's per-entry bit through the parent mesh row** | RAW (read half); RAR (negative half) | RAW §0, §6, §7; RAR §0, §7 | **RAW §0 gains a dedicated bullet**: RAW's **P0–P3 are four of the nine sites**; the guard is the **PSQ's** (set on a swap targeting a mid-flight reader, cleared when that reader's cycle completes), **published nowhere**, and RAW's obligation is **the read half only** — assert on entry at each of P0–P3, drop on retire, read combinationally through **LSQParentCL §1.2a**'s mesh row against **PSQ §3.6**'s bit (the `free_credits` discipline). States it adds **no port, no field, no publication**. **§6 gains `test_reader_guard_readers.py`** (the stall window + a negative control that RAW owns no part of the guard). **RAR §0 gains the mirror bullet**: RAR is **none of the nine**, reads no PSQ/ORB entry slot, takes no guard — "a tenth site must not be added here". | RAW `grep -c reader_guard` = **3** (was **0** — this is the previously-missing port/route the brief flagged). PSQ §2/§3.6 and LSQParentCL §1.2a read (read-only): both name RAW P0–P3 as sites 2–5 of the nine and place the setter/clearer in the PSQ with **no parent row** — my text matches them verbatim in substance. |
| **`g-1`/`g-P6`, `g-2`/`g-3`/`g-4`/`S1a`/`g-V3`/`g-22`, `g-P5`, `g-16`, `g-V4`, `g-L11`/`g-L12`/`g-L14`/`g-L15`, `g-11`/`g-13`/`g-17`/`g-19b`, `g-V5`…`g-V10`, `g-18`, `g-15`, `g-cc-split`, `g-21`, `g-testplan`, `g-P2`/`g-P4`/`g-P7`/`g-P9`** | RAR, RAW | §7 (both) | **No mechanism site in either file** — recorded as an explicit census line in each file's new §16/§17 table ("registered, not invented"), so a reader of either spec knows they were ruled and are not debts of this structure. | `grep` per id on both files: no site. The two exceptions worth a cross-ref were handled: `g-16`/`g-V4-adjacent` (the PSQ-side RAW-fire port attribution rides **W4a** — the *rules* were already stated on RAW §1.1's `store_addr_writeback` row) and `g-cc-split` (Block §2.2/ADR 0022's). |
| **Stale Block-width citation closed (Block §7 sweep (c) names these two files as the residue)** | RAR §1, RAW §1 | §1 | RAR:35 and RAW:37 said "`RarIdxW`/`RawIdxW` — its row is **not yet in Block §2's width table** … flagged, not invented here". **Block's pass of this wave added both rows** (§2.1) and explicitly names these lines as stale. **Both notes rewritten to cite the existing Block §2.1 row and tombstone the flag.** Not an ADR §16/§17 ruling — a *stale-citation* fix the Block spec's own sweep requested, done because these are my files. | Block §2.1 read (read-only): `RarIdxW` and `RawIdxW` rows ARE present. |

---

## 2. The two verification checks the brief asked for

### 2a. The `vsq_id` re-key (ADR §14 G-1's AMENDMENT / MC-13) — **was NOT applied; a genuine carried defect. NOW CLOSED.**

**Finding.** ADR §14 G-1's AMENDMENT rules form **(b)**: RAW's age compare is re-keyed on `vsq_id` (the PSQ cannot form a `rob_idx`-keyed payload — `grep rob_idx` in the PSQ = 0, no `pc` either, and the VSQ exports no reverse `rob_idx_of`). The PSQ pass landed its half (`PSQ §3.9`: "the consumer-side re-key in LoadQueueRAW §3.3" — **naming this file as the other half**). **The RAW half never landed.** At the start of this pass RAW still read, in three live places, the pre-amendment `rob_idx` form:

- `RAW §2` field row: "`entries[i].rob_idx` — **Age key** (`is_after(entry.rob, store.rob)` …)"
- `RAW §3.3 P0`: `need_check[i] = … ∧ is_after(entries[i].rob_idx, S.rob_idx) ∧ …`
- `RAW §5`: "RAW's age is the cyclic `rob_idx` compare, **unchanged**."

So the ADR's #1-blocker amendment was **half-applied set-wide**: the PSQ shipped `vsq_id` as the age key and the consumer still demanded `rob_idx`. `grep MC-13` on RAW = **0** before this pass.

**Closed as follows (RAW only — the PSQ half was already correct):**

- **§0** gains the dedicated bullet "ADR 0043 §14 G-1's AMENDMENT (MC-13) — the age operand is `vsq_id`, NOT `rob_idx`. **THIS SPEC IS THE CONSUMER-SIDE HOME of the re-key, and the wave-2 pass did NOT land it here (it landed in the PSQ only) — this pass closes it.**" — with the formability argument, the adopted form (b), the explicit rejection of form (a), and the equivalence argument (VSQ ids are program-order).
- **§3.3 P0** rewritten: `need_check[i] = allocated[i] ∧ **is_after(entries[i].sq_snap, S.vsq_id)** ∧ datavalid[i] ∧ …`, with the reading (`= is_before(S.vsq_id, entries[i].sq_snap)`), the note that it is the **same operand the §3.1 #1 registration and §3.2 #1 release tests already use** (one VSQ-id position per load entry serving age as well as release — which is precisely what makes the PSQ-side fires formable), the per-uop/D-1=B note (same-uop exclusion is the **P1 guard**'s job, not the age filter's), and the space check.
- **§2** field rows re-scoped: `rob_idx` demoted to "**oldest-select tie-break and anchor source — NOT the age operand**" with the pre-amendment form marked **struck**; the `sq_snap` row gains the age role alongside release.
- **§1.1** `store_addr_writeback` row gains the positive statement (`vsq_id` **is** what makes the two PSQ-side fires formable) — plus the residual flag below.
- **§4** matched-delay argument restated over the VSQ-id pair, with the note that the P0 age test and the release test now read one key space.
- **§5** age-matrix cross-ref re-worded (no longer "unchanged").
- **§6** `test_detection_pipeline.py` gains the re-key obligation — assert a payload carrying **no usable `rob_idx`** (the PSQ-side fire's shape) still detects, that a store with `vsq_id ≥` the load's `sq_snap` is not a candidate, and a **negative assert that a bare-`rob_idx` P0 would have no operand to compare** on that payload (formability, not merely arithmetic).
- **§7** G-table gains an **MC-13 row** naming this file the consumer-side home.

**Does RAW now state the `vsq_id`-keyed compare and nowhere still require a `rob_idx` age compare? — YES.** `grep -n "is_after(entries\[i\]\.rob_idx, S\.rob_idx)"` → **0 hits** (the form survives only inside §2's explicit `struck` record). `grep -c vsq_id` on RAW: **8 → 17**. The remaining `rob_idx` hits are: the anchor payload (§0 I13/I14, §1.3 `nuke_out`, §3.4), the W13 squash key (§0/§3.2 #2), the load entry's own identity (§2/§3.1 #2), and §3.3 #2's oldest-wins selection — **all correct uses, none an age compare**.

### 2b. The `rar_reg` / guard-port residuals — **`rar_reg` fully gone from both my files; RAW now reflects the guard routing.**

- **`rar_reg`:** at pass start RAR had **6** live-descriptive hits (including "the LRQ's `rar_reg` is a **back-reference**, not an owner" and `test_registration_lifetime.py`'s "assert the LRQ's free of `rar_reg` does NOT free the RAR entry"). After this pass: **4 hits, every one a strike/deletion/tombstone record** (§0's `g-L13` bullet, §2's row premise, §7's delta bullet, §7's table row). RAW had **0** hits at pass start and **0** now (`grep -c rar_reg RAW` = 0) — RAW's P0–P3 age compare was **`rob_idx`-keyed, not `rar_reg`-keyed**, so the `g-L13` deletion never touched it (the brief's hypothesis that RAW might reference `rar_reg` was checked and is **negative**; the fix RAW actually needed was the MC-13 re-key, 2a).
- **Guard port:** RAW had **no** `reader_guard` occurrence at all (`grep -c` = **0**), despite PSQ §3.6 and LSQParentCL §1.2a both naming "RAW P0–P3" as four of the nine sites. RAW §0 now carries the bullet, §6 the test obligation, §7 the ruling row (see §1). **RAW = 3 hits, all routing/citation, none claiming ownership.**

---

## 3. Not applied (deliberate)

| Item | Why |
|---|---|
| **`g-P5`** (the new W20 `uop_drained` row), **`g-16`/`g-V4-adjacent`** (the PSQ-side RAW-fire W-row attribution), **`g-V4`** (`set_store_delivery_done`) | Each is the **parent's or the PSQ's** row, not a mechanism in either of my files. RAW §1.1's `store_addr_writeback` row already carries the *rules* (three arrival sites, one payload slot per cflow); `g-16`'s ruling adds only the formal W-row name (**W4a**), which is the parent/PSQ's to carry. Recorded in each file's §16/§17 census line. |
| **`g-1`/`g-P6`** (the pacing pair: `FlowIssueRate = 1`, `alloc_width = MaxFlowNum`) | The `alloc_width` sites are **LRQ + LQSupport**; the pacer is **Block §2.3**. Neither of my structures paces cflow generation or owns a `FlowIssueRate`-adjacent parameter. **Registered, not invented.** |
| **`g-2`/`g-3`/`g-4`/`g-V3`/`S1a`/`g-22`** (the sizing rows) | All **Block §2.2/§2.4/§2.6**. My two files carry only `RARSize`/`RAWSize`, which ADR §11 already classes as **throughput knobs** (`§0` carries it) — no new number. |
| **`g-L11`/`g-L12`/`g-L14`/`g-L15`**, and `g-L13`'s LRQ-side text | LRQ's mechanisms. `g-L13` is *homed* in RAR (§1 above) and *cited* by LRQ — I did not edit LRQ. |
| **`g-11`/`g-13`/`g-17`/`g-19b`** / **`g-V5`…`g-V10`** / **`g-18`** / **`g-15`** / **`g-cc-split`** / **`g-21`** / **`g-testplan`** / **`g-P2`/`g-P4`/`g-P7`/`g-P9`** | VSQ / StoreUnit / MergeBuffer / Block / parent / StoreSet mechanisms. `grep`-verified: no site in either of my files. |
| **The F-59/F-60 per-fragment payload slots' supersession** (a §4/§5 item, not a `[g-*]` flag) | Already applied in the wave-2 pass and re-verified intact; no edit needed. |
| **`g-frag1`'s *field* strike in StoreUnit** | Explicitly the **StoreUnit** family's ("the **bit in the tag** survives; the **store-side producer** does not" — Block §2.1). Neither of my files carries a store-side `is_frag1` producer. |

---

## 4. New inconsistencies / flagged items

1. **NEW, live cross-file contradiction — the parent's W6a row still carries `rar_reg` as a `generation_alloc` payload member.** `LSQv2_LSQParentCL_SubBlock_Spec.md:60`: *"Payload: the cflow + its generation-time fields (`uop`, `resolved_addr` = VA + line PA + bank_map, **`rar_reg = None` at birth**, `mb_link`, per-cause initial `blocking`)"*. But **LRQ §1.1 explicitly rules the opposite in the same pass** — *"**`rar_reg` is DELETED (ADR §17 `g-L13`) and is therefore not a payload member**"* — and the LRQ's own §2 row / mutation discipline / §6 tests were all re-written to assert the **absence**. So the LRQ family's `g-L13` edit reached LRQ but **not** the parent's W-row that describes LRQ's own birth call. **Not edited (not my file — flagged for routing).** Impact: a reader of the parent constructs a birth payload carrying a field the callee's spec says does not exist. **One-clause fix: delete `` `rar_reg = None` at birth, `` from W6a's payload list** (the parent's §8 already has a `g-L13` "no site here" census row, which is now inaccurate for W6a).
2. **NEW — `nuke_out`'s `store_rob_idx`/`store_pc` are unformable at the two PSQ-side fire sites (left OPEN in RAW §8 as `[g-store-pc-carrier]`).** G-1's AMENDMENT resolves the **age key** (form (b), closed in §1/§2a). It does **not** cover the payload's other two store fields: RAW §3.4 (b) needs `store_pc` for the MDP training call `violation(store_pc, load_pc)` (W7 / StoreSetCL §1.1) and §1.3 carries `store_rob_idx`, but the **PSQ holds neither** (`grep rob_idx` in the PSQ = 2, both prose describing the absence; `grep pc` = **0** — verified this pass) and the `write_addr` slot tuple carries neither. A nuke originating at **PSQ promotion** (§3.6) or the **§3.9 deferred fire** therefore cannot populate the training call as declared. **The ADR does not rule this**, and the two resolutions (widen the PSQ entry/`write_addr` tuple with the store's `rob_idx`+`pc` — the shape the closure reviews' **STO-1** already proposed for `rob_idx` — or re-key the MDP call on `vsq_id`) are an **architect choice**. Left open, flagged in RAW §8 with the impact stated: **the nuke itself is unaffected** (squash + refetch rides the *load* entry's `rob_idx`/`sre_id`/`pc`); the loss is the **MDP training call** for PSQ-side-fired nukes — a predictor-quality gap, not a correctness one.
3. **`g-L13`'s cross-references in Parent/VSQ/PSQ are already correct as *cross-refs*, not contradictions.** `LSQParentCL:274`, `VSQ:260`, `PSQ:310` all state "`rar_reg` is DELETED (RAR's `lrq_idx` carries the association); no site here". **These are consistent and need no edit** — recorded so the coordinator does not re-open them alongside item 1 (which is a *payload* claim in Parent's **W6a row**, a different sentence from Parent's `:274` census row).
4. **`g-frag1`'s Block-side note and my two files now agree without duplication.** Block §2.1 owns the ruling; RAR/RAW cite it by name and state only their own half (nothing reads/writes the bit). **No residual.** Recorded because the defect class this pass exists to prevent is exactly a second copy of a shared ruling — verified **absent**.
5. **The `[g-store-pc-carrier]` id is NEW and invented here.** It is **not** an ADR id — it is this spec's registration of a cross-file gap the ADR's amendment left open, named in the `[g-…]` style so the register's next pass can join it. It is explicitly **open** in RAW §8 (not tombstoned), with the reason and the resolution options stated. **If the coordinator prefers, it can be renamed to a non-`g-` form** so it cannot be mistaken for a grill id — one-line change.

---

## 5. Headline result

| | RAR | RAW |
|---|---|---|
| Flags applied & tombstoned | **`g-L13`** (normative home: deletion + `lrq_idx` association), **`g-frag1`** (cited), **`g-12`** (tombstone re-verified), **`g-PE`** (negative half: none of the nine) | **`g-frag1`** (cited), **`g-12`** (tombstone re-verified), **`g-PE`** (read half: P0–P3 = four of the nine), **plus MC-13 / G-1's AMENDMENT** — a **real carried defect closed** (§2a) |
| Flags left open | none | **`[g-store-pc-carrier]`** (new, stated with reason + resolution options) |
| Hygiene | 192 lines, CR = 0, 19 headings = HEAD | 217 lines, CR = 0, 18 headings = HEAD |
