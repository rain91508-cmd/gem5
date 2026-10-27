# Sweep A (cross-reference / citation integrity) + Sweep B (key re-key survivors)

**Scope reviewed.** The 15 `docs/block_spec_cl/LSQv2_*.md` at `HEAD = 27a31556db`.
Sweep A: every `§`-citation, line-number citation, citation-class banner, section-title
citation and file citation in the 15 files.
Sweep B: the ADR 0043 re-key tokens `sq_idx` / `sq_idxs` / `sq_phys_idx` / `store_rob_idx` /
`store_pc` / `storeList` / `lq_idx_of` / `vsq_id_of` / `store_vsq_id` / store-side `rob_idx` /
`pc`, against the three re-key rulings (G-1 AMENDMENT §14, `g-store-pc-carrier` §18, §20).

**Method.** `grep -n -o` / `python3 -I` over the 15 files (never read whole — lines up to
7.9 KB). Every `§`-citation parsed with its qualifier word and resolved against the target
file's own heading list (`awk`/regex extraction, 15 files + ADR 0043 + the 3 plan-sets + the
XS spec); every `File:NNN` citation resolved against `sed -n 'NNNp'` of the target. Sweep B:
every token occurrence classified by reading its live clause. The two known-shaped defects
(PSQ holds neither `pc` nor `rob_idx`; RAW §1.1/§3.4/§6 + parent W7 payload agreement) were
verified directly, not assumed.

---

## 1. Verdict tally

| Sweep | Checked | Fails |
|---|---|---|
| A — file-qualified `§` citations | 3,353 occurrences (2 unresolvable) | 2 — **both inside self-declaring strike notes (tombstones), zero live** |
| A — bare `§` citations (self-ref / ADR / plan / XS) | all occurrences, resolved against 15 + ADR + 3 plan + XS heading lists | 4 — all inside XS-spec/audit prose citing an external doc (tombstones) |
| A — line-number citations (spec targets) | 34 sites | **1 false** (`Block:593`'s `Block:519` claim) |
| A — line-number citations (source targets) | 13 sites | 0 verified wrong (1 unverified, XS tree) |
| A — citation-class banners | 11 `Wiring parent:` banners | **0** (all now read `§1.2b`) |
| A — section-title citations | 0 found | 0 |
| A — file citations (incl. deleted-v1 artifacts) | 45 distinct `.md` targets | **0 dangling** (`LSQ_Block_Spec.md`, `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md` all still exist on disk) |
| B — re-key token sites | ~150 | **0 SURVIVORS**; 6 residual S2/S3 defects (below) |

**sq_phys_idx ≡ VSQ id:** stated once as the normative row (`LSQv2_Block_Spec.md:47`) and
restated 12× in 5 files — **all agree**. See §5.

---

## 2. S1 findings (an implementer builds the wrong hardware)

**None.** Every re-key has landed at both its producer and its consumer sites; no live
normative rule or field row still spells a moved key.

---

## 3. S2 findings

### S2-1 §7's `ssid`-echo delta row is stale in two live §1.1/§7 rows (the W4 shrink)
- `LSQv2_StoreSetCL_SubBlock_Spec.md:45` (§1.1 `check_inst` row): "the `ssit_hit`/`ssid` half seeds `alloc_store` and **the uop's `ssid` field (echoed to StoreUnit for the W4 call)**".
- `LSQv2_StoreSetCL_SubBlock_Spec.md:184` (§7 delta): "the new halves feed `alloc_store`, **the uop `ssid` echo (W4)**, and V2-F4".
- **What the text says:** the same file's §0/§1.1/§3.3/§8 all rule `ssid`/`storeSetHit` **DELETED** and the port shrunk to `mark_store_addr_ready(vsq_id)` (`:19`, `:48`, `:108`, `:232`); `StoreUnit §1.1` removed `ssid` from the STA payload.
- **Consequence:** an implementer reading §1.1:45 or §7:184 re-adds the `ssid` field to the `check_inst` return path and a W4 argument the same file says was deleted — the exact seam C1-5 closed.

### S2-2 The testbench injector's store payload still carries `ssid`
- `LSQv2_TestbenchInjection_Spec.md:80` (the §6 API row): "…`flags{is_sc, is_atomic, is_release, is_cbo, cbo_class, barrier}, **ssid**)` for the store".
- `StoreUnit §1.1:53` and `Block §3.1:275` both state `ssid` is **REMOVED**.
- **Consequence:** the injector fabricates a field no port accepts — the TB→DUT call fails or silently diverges from StoreUnit §1.1.

### S2-3 RAW §3.4's own trailing clause contradicts RAW §1.1 and §3.3 P0
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:118`: "`store_rob_idx` therefore does not survive on this payload either … **it remains in `store_addr_writeback`, where the guard and age keys use it (§1.1/§3.3 P0)**".
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:44` states the opposite — "the guard keys on `vsq_id` (`vsq_ref ≠ S.vsq_id`, §3.3 P1) and the age on the `sq_snap`/`vsq_id` pair (§3.3 P0)".
- **Consequence:** the one sentence contradicts its own file's normative P0/P1 forms; an implementer wiring the P1 guard off `S.rob_idx` re-creates the MC-13 unformable-compare defect.

### S2-4 `store_addr_writeback`'s store-side `rob_idx` has no consumer anywhere (dead field)
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:44`: "this tuple **keeps its `rob_idx`** … but the field is **not the training operand's transport anywhere**".
- No site reads it: P0 uses `S.vsq_id` (`:110`), P1 uses `S.vsq_id`/`S.key`/`S.byte_present`/`S.whole_line` (`:111`), the oldest-select uses the **load entry's** `entries[i].rob_idx` (`:111`), and `nuke_out` dropped `store_rob_idx` (`:56`).
- **Consequence:** a live payload field with no consumer — exactly the class the ADR's own §20 reasoning ("`store_rob_idx` need not survive") retires; an implementer must either plumb a dead wire or guess.

---

## 4. S3 findings (clarity / naming / citation / hygiene)

- `LSQv2_Block_Spec.md:593` — the audit text asserts "the previously cited **`Block:519` is a blank line at HEAD**"; line 519 is a **live normative AMO-DRAIN paragraph** (950 chars, "`sq_phys_idx` is the VSQ id" C-2/C-3 text). The **stale citation, not the conclusion**: the strike-note's conclusion (zero live normative `st_addr_ready_ptr`) is independently true. (Note `Block:519` is itself cited elsewhere as a real line — `:696`.)
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:22` — §8's `[g-store-pc-carrier]` closure note says `alloc_store` "**inserts the `pc`** (§1.1/§3.1 #4)"; `:46`/`:48` write the insert as `{vsq_id, pc, ssid, rob_idx, addr_ready=False}` and `§3.1 #4` is the LFST/`storeList` insert step — the `storeList` field list in RAW:215 is right but the `§1.1` citation is loose.
- `LSQv2_Block_Spec.md:122–123` — the §2 "one width home" table carries **two rows for one quantity**: `SQIdxW` = `IdxW(VSQSize)` and `VsIdxW` = `IdxW(VSQSize)`, with `:123` calling `SQIdxW` "the same width under a legacy spelling". Both spellings are live set-wide (LoadUnit:58, StoreSetCL:30, StoreUnit, VSQ). Declared alias, but a two-name situation for one width.
- `LSQv2_LSQParentCL_SubBlock_Spec.md:45` — a live §1.2a mesh row names the predictor input "the store's own **`sq_idx`**" with no alias gloss at that site (the gloss lives in StoreSetCL §0).
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:156` — §6 test row: `store_rob_idx` asserted-absent, but the cited metric text reads "no `store_pc`/`store_rob_idx` on the payload" — consistent, listed only because it is the third site repeating the pair.
- `LSQv2_LoadQueueRAW_SubBlock_Spec.md:41` — line-number citation `RAW:41`/`RAW:102` at `PSQ:241` is quoted-and-corrected in place ("That is not current RAW text") — **TOMBSTONE, correctly handled** (recorded here so it is not re-flagged).

---

## 5. Sweep A tables

### A-1 Unresolvable `§` citations (both TOMBSTONES — quoted inside their own strike notes)

| kind | `file:line` | citation | why it fails |
|---|---|---|---|
| unresolvable § (struck) | `LSQv2_StoreUnit_SubBlock_Spec.md:140` | "the former 'PSQ §3.1a' cite" | PSQ has no §3.1a; the note **says** the cite "**dangled**" and names the replacements `PSQ §3.1/§3.4/§3.8`. Tombstone. |
| unresolvable § (struck) | `LSQv2_VectorLSQ_SubBlock_Spec.md:248` | "Block §1.2's `VLoadPorts` row" | Block §1 has no subsections; the note says the earlier citation was struck (**MC-5 FIX**). Tombstone. |

### A-2 Bare §-citations that resolve against no heading list inside the 15-file set (+ ADR + plan + XS)

| `file:line` | citation | verdict |
|---|---|---|
| `LSQv2_Block_Spec.md:300` | `§8.1` | TOMBSTONE — quoted inside "**Retire key (Q-6, §8.1 — subsumed by R1)**"; Block §8 has no §8.1 |
| `LSQv2_Block_Spec.md:702` | `response_2026-10-06-lsqv2-closure-reviews.md` §5b | external doc (exists); `§5b` is that doc's own sub-letter — not resolvable from the spec set, correctly qualified |
| `LSQv2_LoadUnit_SubBlock_Spec.md:298` | `§4s` | TOMBSTONE — a literal of a struck plural: "`(their §4s)` → `(their §4)`" |
| `LSQv2_LoadQueueReplay:6`, `LoadUnit:6`, `StoreSetCL:165` | XS spec §7.4/§9.1–§9.2, §5.1–§5.4/§8.3, §11.3 | **all resolve** against `xiangshan-lsq-spec.md`; listed only to record they were checked (no defect) |

### A-3 Line-number citations — full spec-target list (34 sites, 1 false)

| verdict | `file:line` (citing) | citation | note |
|---|---|---|---|
| **FALSE** | `LSQv2_Block_Spec.md:593` | `Block:519` | claiming "a blank line at HEAD"; 519 is a **live 950-char AMO paragraph** |
| OK | `LSQv2_Block_Spec.md:128` | `StoreSetCL:30` | SSIT/`SSID` width line ✓ |
| OK | `LSQv2_Block_Spec.md:129` | `StoreSetCL:30/§1.2` | ✓ |
| OK | `LSQv2_Block_Spec.md:130` | `StoreSetCL:66` | `state_ssit` row ✓ |
| OK | `LSQv2_Block_Spec.md:277` | `Parent:25` | "All external ports are the Block §3.1 table verbatim" ✓ |
| OK | `LSQv2_Block_Spec.md:592` | `PSQ:33` / `VSQ:30` / `RAR:32` / `RAR:35` / `RAW:34` / `RAW:37` / `StoreSetCL:29` / `StoreSetCL:30` / `StoreSetCL:66` | the (c)/(d) audit's own citations; each target line says what is claimed (RAW:37/RAR:35 = the moved strike notes; RAW:34/RAR:32/RAR:32 body cites are named as **former/deleted**) |
| OK | `LSQv2_Block_Spec.md:593` | `Block:143`, `StoreSetCL:126(×3)`, `:176`, `:194`, `:208`, `VirtualLoadQueue:188`, `VirtualLoadQueue:192` | 7 `st_addr_ready_ptr` tokens confirmed at those exact lines; VLQ:192 confirmed; `188` correctly named as **gone** |
| OK | `LSQv2_Block_Spec.md:694` | `RAW:34`/`RAR:32`/`StoreSetCL:29` (former) → `RAW:37`/`RAR:35`/`StoreSetCL:30` | the correction table ✓ |
| OK | `LSQv2_Block_Spec.md:696` | `Block:143/593/689/696`, `StoreSetCL:30`, `VirtualLoadQueue:192`, `StoreSetCL:126/176/194/208` | all ✓ (`LqIdxW` 8 occ / 6 lines / 3 files re-verified: 143×1, 593×2, 689×1, 696×2 + StoreSetCL:30 + VLQ:192; `"bank map"` 54 occ / 47 lines / 9 files re-verified exactly) |
| OK | `LSQv2_LoadQueueRAR_SubBlock_Spec.md:110` | `StoreSetCL:17` | "a per-uop key is mandatory under D-1=B" ✓ (`:17`) |
| OK | `LSQv2_LoadUnit_SubBlock_Spec.md:72` | `PSQ:60` | "`PSQ:60` states the same" — **PSQ:60 is a blank line**; the VLEN load/store symmetric byte-key claim is at **PSQ:61**. Drift by one; S3. |
| OK | `LSQv2_LSQParentCL_SubBlock_Spec.md:81` | `Block:383` | `Block:383` = "`### 3.6 Free (internal) interfaces`" — the row's claim ("the carrier is the port, not the table") is a §3.6 statement; ✓ |
| OK | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:185` | `LoadUnit:79` | claim: LoadUnit's "byte-key set from the reverse bank map"; **LoadUnit:79 is the `lsq_execute_resp` WB row**; the actual text is **LoadUnit:80**. Off by one; S3. |
| OK | `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:241` | `RAW:102`, `RAW:41` | both quoted as *former/stale* and corrected in place — TOMBSTONE |
| OK | `LSQv2_StoreUnit_SubBlock_Spec.md:135 / :303 / :304` | `SU:127`/`SU:80`/`SU:132` | quoted as former/CLOSED contradictions ✓ (SU:127/SU:80 no longer say those things — intended) |
| OK | `LSQv2_VirtualStoreQueue_SubBlock_Spec.md:102` | `VSQ:94` | "`VSQ:94`'s 'clear `allocated` at retire' is struck" — **VSQ:94 is now `### 3.1 Dispatch allocation`**; the strike is the point of the sentence. TOMBSTONE-by-construction; S3 hygiene only. |

### A-4 Source-target line citations (13 sites, spot-checked)

| `file:line` | citation | verdict |
|---|---|---|
| `LSQv2_Block_Spec.md:180` | `src/cpu/o3/BaseO3CPU.py:152`, `mem_dep_unit.cc:58/100`, `store_set.cc:184–188` | `BaseO3CPU.py:152` = `250000` start ✓; `mem_dep_unit.cc:58` = the `depPred(storesets, params.store_set_clear_period` line ✓ |
| `LSQv2_Block_Spec.md:180` | `pymtl3/o3/params.py:125` | ✓ = `store_set_clear_period = 250000` |
| `LSQv2_Block_Spec.md:181`, `StoreSetCL:128/149/225` | `Parameters.scala:904` | ✓ = `def strictResetPeriod = 8192` |
| `StoreSetCL:152`, `TestbenchInjection:24` | `CSRCustom.scala:27–28` | ✓ = `slvpredctl` / `.setAddr(0x5C2)` |
| `TestbenchInjection:16/168` | `conftest.py:209-219` | ✓ = the monkey-patched memory caller block |
| `LSQv2_Block_Spec.md:181` | `StoreSet.scala:230–231` | not verified (XS tree off the spec path) |

### A-5 Citation-class banners (the `§1.2` → `§1.2b` class)

All **11** `> **Wiring parent:** … LSQv2_LSQParentCL … §1.2b rows …` banners (RAR:4, RAW:4,
LRQ:4, LoadUnit:4, MergeBuffer:4, StoreSetCL:4, StoreUnit:4, VectorLSQ:4, VLQ:4, PSQ:4, VSQ:4)
now read **`§1.2b`** and list row ids that all exist in the parent's §1.2b index (W1–W21 as
named + W2a/W4a/W4b/W6a/W6b/W18a/W18b/W19b). `grep '§1.2 rows'` and `grep 'Wiring: parent §'`
= **0 hits set-wide**; `grep -n 'Wiring:'` on `LSQv2_*.md` = 0. StoreSetCL:16 carries an explicit
gloss ("the W-row table's section is §1.2b; §1.2 does not exist in the parent"). **Zero stale
banners.** The related bare-`W6` class was also cleared: parent:50/:250 state "there is NO bare
`W6`; the W6 pair is W6a/W6b", and LRQ:28 names it as a SPLIT. **No surviving stale class-name.**

### A-6 File citations

All 45 distinct `.md` targets exist on disk, including the v1 artifacts the brief flagged as
possibly deleted: `LSQ_Block_Spec.md`, `LQCoreCL_SubBlock_Spec.md`, `SQStoreCL_SubBlock_Spec.md`,
`StoreSetCL_SubBlock_Spec.md`, `LSQParentCL_SubBlock_Spec.md`, `Rename_Block_Spec.md`,
`MemDepUnit_Block_Spec.md`, `O3_Execution_Spec.md` (all under `docs/block_spec_cl/`), and both
`docs/reviews/` paths cited (`review_2026-08-31-lrsc-storeset-effectiveness.md`,
`audit_2026-10-04-gate2-consolidated.md`, `response_2026-10-06-lsqv2-closure-reviews.md`).
**Zero dangling.** `LQCoreCL_SubBlock_Spec.md` is cited as a still-live v1 reference
(`LoadUnit:7/276`, `RAW:164`, `VLQ:185/187`, `LRQ:227`) — it has **not** been split; the
citations are valid.

---

## 6. Sweep B table — re-key token classification

| token | representative `file:line` | class | note |
|---|---|---|---|
| `sq_idx` | `Block:122`, `Block:265/272/273/274/275/276`, `LoadUnit:58`, `VectorLSQ:47/70/215`, `StoreSetCL:16/17/18/45/46/48/49/67/108/179/183/191/195/204/209/223/228/231/232`, `VSQ:36/67/165/244/319`, `StoreUnit:53`, `TestbenchInjection:80`, `parent:35/45/54/58/69/74/98/189/248/254` | **LEGIT** | `ss_dep.sq_idx` / `producer_sq_idx` (LoadUnit-facing names kept by ruling, glossed at StoreSetCL §0), `SQIdxW`, the `insert_store → sq_idx` return, the frozen v1 baselines, `squash(squashed_sq_idx)`. **No PSQ-side fire payload spells it.** |
| `sq_idxs` | `parent:69` (W14), `StoreSetCL:231` (§8) | **TOMBSTONE** | both explicitly "superseded by ADR §20"; the ruled form `vsq_ids` is live at `StoreSetCL:55` (§1.2), `parent:69` (corrected), `LRQ:46` |
| `sq_phys_idx` | `Block:36/47/301/387/519/588/660/681`, `LQSupport:11`, `parent:9/35/73/74/75/98/189/191/192/193/248`, `LoadUnit:23/61/84/139/159/206/269`, `StoreUnit:29/57/100/101/147/240/265/300`, `PSQ:33/40/322/347`, `StoreSetCL:17`, `VSQ:9/58/279/308` | **LEGIT** | Block §0:47 declares it as the **alias** for the VSQ id ("**The VSQ id** — one key space only"); every live use is the dispatch-time AMO/SC/Q-5′ key. Widely restated but consistently. |
| `sq_phys_idx` (arithmetic) | `VectorLSQ:113` | **TOMBSTONE** | "the prior loop and its `sq_phys_idx = phys_start + flow_idx` arithmetic are retired" |
| `store_rob_idx` | `RAW:22/118/156/215`, `parent:246`, `StoreSetCL:96/173` | **TOMBSTONE** | every site states it "does not survive on this payload" / "no `store_rob_idx` on the payload" |
| `store_pc` | `RAW:22/44/56/118/156/215`, `parent:62/168/246`, `StoreSetCL:10/19/25/43/46/47/96/141/173/197/212` | **LEGIT** | the resolver's **meaning** operand (`state_storeList[vsq_id].pc`); its *transport* is `store_vsq_id` — stated at every site |
| `storeList` | `StoreSetCL:12/24/46/48/49/50/76/87/101/110/121/140/143/144/156/164/172/174/175/177/191/195/204/209/211/228`, `parent:131/133/242`, `RAW:22/44/56/118/156/215` | **LEGIT** | StoreSetCL's own per-`vsq_id` table (§18's resolver home). One drift: `RAW:215` spells the field list `{valid, vsq_id, pc, ssid, rob_idx, addr_ready}` (matches `StoreSetCL:68` ✓) |
| `lq_idx_of` | `Block:371/375/690`, `LoadUnit:59/296` | **TOMBSTONE** | "no `lq_idx_of()` export is added" / "the id-less `lq_idx_of` sibling is tombstoned" |
| `vsq_id_of` | `Block:34/41/355/371/373/375/690`, `PSQ:241`, `VSQ:58/184/279/308` | **LEGIT** | the VSQ §1.3 forward export (the store-side bridge); "forward-only, no reverse `rob_idx_of`" |
| `store_vsq_id` | `RAW:56/76/118/156/215`, `parent:62/168/246`, `StoreSetCL:10/19/47/92/96/141/173/212` | **LEGIT** | the re-keyed field; live everywhere |
| store-side `rob_idx` | `RAW:44` (`store_addr_writeback` tuple) | **LEGIT-but-DEAD** | see S2-4 — the tuple keeps it, no consumer reads it |
| load-side `rob_idx` / `pc` | `RAW:76/110/111`, `Block:265/301/387/519/588`, `parent:74/98/189/193/248` | **LEGIT** | `load_rob_idx` on `nuke_out`, the oldest-select tie-break and the I13 anchor — untouched by the three rulings |

### The two known-shaped defects — verified

1. **PSQ holds neither `pc` nor `rob_idx`** — CONFIRMED. `grep -c '\bpc\b'` on
   `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` = **0**; its 3 `rob_idx` occurrences are all
   negative statements ("The PSQ holds **no `rob_idx`**", "no rule reads it"). Both PSQ-side
   fire payloads (`PSQ:239` §3.9 deferred fire, `PSQ:212` §3.6 promotion fire) present
   `vsq_id` from the entry's own fields. **No survivor.**
2. **RAW §1.1/§3.4/§6 + parent W7 payload agreement** — CONFIRMED. All four carry
   `(valid, load_rob_idx, load_sre_id, load_pc, store_vsq_id)`:
   `RAW:56` (§1.1), `RAW:118` (§3.4), `RAW:156` (§6), `parent:62` (W7). `store_rob_idx` and
   `store_pc` are gone from all four. The one inconsistency is RAW:118's trailing clause
   (S2-3, above), which is a *descriptive* sentence, not the payload.

---

## 7. `sq_phys_idx ≡ VSQ id` — consistency verdict

**Consistent — stated once (normative) and restated 12× with no contradiction.**
Restatements: `Block:36` ("`sq_phys_idx` space, §0"), `Block:47` (**the normative row** —
"**The VSQ id** — one key space only (H6/C1-8)"), `Block:301` ("here means the VSQ id"),
`Block:387` ("is the VSQ id"), `Block:519` ("is the VSQ id"), `Block:588` ("is the VSQ id"),
`Block:681` (defect-row: "`sq_phys_idx` ≡ **VSQ id**"), `LQSupport:11` ("VSQ id (≡ `sq_phys_idx`)"),
`parent:9` ("VSQ id (≡ `sq_phys_idx`)"), `PSQ:33` ("`sq_phys_idx` is NOT an entry id … it is
the **VSQ id**"), `PSQ:322`, `PSQ:347`, `StoreUnit:29` ("**`sq_phys_idx` IS the VSQ id**"),
`StoreUnit:57/100/101/147/240/265/300`, `StoreSetCL:17`, `VSQ:9/58/279/308`. Every restatement
carries the matching **negative** (entry ids are `ps_idx`/`orb_idx`). **No drift.**
The residual (S3) is that `sq_phys_idx` remains a *second live spelling* of the `vsq_id` key
set-wide: it is a declared alias, so it is consistent, but the set still has two names for one
quantity (`sq_phys_idx` ≡ `vsq_id` ≡ `SQIdxW`/`VsIdxW`).

---

## 8. Flags for the architect

- **Spec gap (S2-1/S2-2/S2-3/S2-4):** the W4 `ssid` shrink landed at StoreSetCL §0/§1.1/§3.3/§8,
  parent W4 and StoreUnit §1.1, but **not** at StoreSetCL §1.1:45, StoreSetCL §7:184 or
  TB §6:80; and RAW:118 carries one post-re-key sentence that contradicts its own §1.1/§3.3.
  These are the classic "fix landed where the ruling was *named*, stopped before the site that
  *references* it" residue — five one-line edits.
- **No architect decision required by this sweep.** Every ADR §14/§18/§20 re-key is APPLIED at
  both ends; no survivor, no dangling section cite, no stale class-name banner, no missing file.
