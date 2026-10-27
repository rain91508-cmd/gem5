# ADR 0043 §20 — the `M*` bullets and the id-less bullets — LSQv2 review 2026-10-09

Reviewer A10 (Phase-1, read-only). Scope: §20 `M1`–`M6` plus every id-less `- **§20 — …**` bullet
(lines 223–253 of the ADR; §20 begins at 219, `## Consequences` at 291). `G-*` bullets left to other
reviewers; only their interactions with my bullets are recorded. All line numbers below were read or
`grep -n`'d at HEAD `720fef444f` in this session.

## Verdict

My slice is **largely faithful**: 18 of the 24 bullets are applied at their named homes with the ruled
identifiers present, and the two claims left as "confirmed consequences" last round are **both dead**
at HEAD (§ *Re-derived claims* below). Four defects are live, however, and two are BLOCKER-class: (1)
`M4`'s ruled load-side half (`field_idx`, `chunk_idx` on `execute_vec_load`) is **not in the spec set**
and Block §3.5(a) presents it as an *unsettled* question, which a SEGMENT/INDEXED-chunked vector load
cannot survive; (2) `M6`'s per-cflow multi-call interface still collides with the set-wide `I5`
invariant ("one call per interface per cycle"), which Block §0 and PSQ §0 restate unamended and which
Block §0 turns into a *test obligation*. Two MAJORs: `M1`'s `sta_done` conjunct is missing from RAW,
where §13 R5's pre-M1 vacuous form is still offered as "equivalent"; and `NSQ HEAD PRIORITY` was never
applied at its own named home (VectorLSQ), which still states the superseded two-term gate. The
`ORBSize` bullet is applied but propagates a citation to **ADR §2.3, which does not exist** — 8 spec
sites lean on that phantom authority. `Homes:` over-reach (named homes with no rule to change) is
pervasive in the id-less bullets and is reported as one grouped MINOR.

## Bullet ledger

ADR text quoted from `docs/superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md`.
Spec aliases per `00-BRIEF.md` §1.

### `M1` — pre-STA vacuity of the retire facts (ADR:223)
- Quote: "**RULED:** both facts gain an explicit **`sta_done`** conjunct — the PSQ sets `sta_done` on
  the VSQ entry at the `write_addr` edge … and both facts read **false** until it is set."
- Homes: Block §0 fact rows · PSQ §1.2/§2/§3.1/§3.4/§3.8 · parent §3.4. Dependents (`·`): RAW §1,
  LRQ §6/§0, StoreSetCL §8, StoreUnit §1/§4, VSQ §1/§2.
- Grep: `sta_done|staDone|"STA done"|STA-done` over all 15 → Block 26, PSQ 34, Parent 7, VSQ 5,
  StoreUnit 4, LRQ 1, LoadUnit 1, TBInject 2; **RAW 0, StoreSetCL 0, LQSupport 0, MergeBuffer 0,
  StoreSet/VecLSQ/VLQ/RAR 0**.
- Sites verified: `Block:45` (`sta_done` row incl. the phantom-`PSQ §3.1a` correction), `Block:46`,
  `Block:49`, `Block:524` (§6.2 step 4 — "Both carry the `sta_done` conjunct, and it is the FIRST
  thing to read (ADR §20 M1)"), `PSQ:54` (§1.2 facts), `PSQ:81` (§2 record), `PSQ:140` (§3.0 admission
  clear — `G-3`), `PSQ:150` (§3.1 set edge), `PSQ:183-187` (§3.4/§3.8 three cases),
  `PSQ:250/251/253` (§3.8 rows), `Parent:164-166` (§3.4 frontier rows), `VSQ:105/117/135/282`,
  `StoreUnit:143/210`.
- Verdict: **APPLIED** at every home and at all dependents except **RAW** → F-03. `StoreSetCL §8` and
  `LRQ §6` have no rule of this kind to change (LRQ's stake is the I17 cross-ref, present at
  `LRQ:25`) → grouped in F-09.
- Interaction: `G-2` (drained conjunct) and `G-3` (clear at admission) both re-state `M1`; both are
  applied (`PSQ:140`, `PSQ:251`, `Block:45`, `VSQ:105`), and `PSQ:255` explicitly forecloses the
  `psLsElem = 0`-carve-out re-opening the hole ("a **pre-STA** entry whose STA is still in flight has
  **no settled count**, so it is **not** excluded and is HELD by `sta_done`").

### `M2` — pre-STA cancel credit return has no key (ADR:224)
- Quote: "**RULED:** **key `reserve_credits` by `vsq_id`** — the payload becomes
  `(tid, [(vsq_id, nsLsElem)] ≤ StoreInsertPorts)`".
- Homes: PSQ §1.1/§2/§3.0/§3.7 · VSQ §1.1 · parent W1. Dependents: Block §2/§3, LQSupport §5/§1,
  RAW §0, LoadUnit §1, StoreSetCL §5, StoreUnit §1/§3, VectorLSQ §1/§2.
- Grep: `reserve_credits` → PSQ 15, Block 9, Parent 8, VSQ 7, StoreSetCL 1, StoreUnit 1, TBInject 1;
  **RAW 0, LoadUnit 0, VectorLSQ 0, LQSupport 0**.
- Sites: `PSQ:39` (§1.1 keyed payload + "Keyed by `vsq_id` (ADR §20 M2)" + single-owner `free_credits`),
  `PSQ:140` (§3.0 admission latch), `PSQ:242` (§3.7 mutator 4, "the keyed term per uop kind (§20 M2)"),
  `VSQ:9/36/78`, `Parent:54/95/112/195` (W1), `Block:662/755` (§8 ledger), `LQSupport:140/158`.
- Verdict: **APPLIED.** RAW §0 / LoadUnit §1 / VectorLSQ §1-§2 have no `reserve_credits` site; RAW's
  only credit sentence (`RAW:32`) correctly disclaims a port → grouped in F-09.
- Interaction: `G-1` amends `M2`/`R1` with the third branch; `psLsElem_latched` present (PSQ 11,
  Block 2, Parent 1) at `PSQ:150`/`PSQ:242`.

### `M3` — zero-cflow placeholder never fires its free edge (ADR:225)
- Quote: "the FREE/DEALLOC advance (§3.2 #1a) takes **two triggers** … **and the retire edge for an
  entry with no cflow link list** … **`uop_drained` keeps its strict meaning … and is NOT overloaded**".
- Homes: VSQ §3.2 #1a/§3.6 #4 · PSQ §3.5. Dependents: Block §2/§3, Parent §1/§3, RAW §7, LRQ §0,
  StoreSetCL §1.
- Grep: `uop_drained` → VSQ 20, PSQ 11, Parent 9, StoreSetCL 9, Block 4, StoreUnit 1, RAR 1, RAW 1,
  TBInject 1; **LRQ 0**.
- Sites: `VSQ:104` ("TWO triggers, ADR §20 M3", per-cycle bound `≤ 1 + uopNum_max`), `VSQ:105`
  (trigger a), `VSQ:106` (trigger b + the G-12 second member), `VSQ:108` ("Why `uop_drained` is NOT
  overloaded"), `VSQ:203` (§3.6 #4), `PSQ:216` (§3.5 the same three clauses), `PSQ:309` (§6 test),
  `Block:526` (§6.2 step 6 "The advance takes TWO TRIGGERS").
- Verdict: **APPLIED.** LRQ §0 carries no `uop_drained` statement (the edge is store-side) → F-09.
- Soundness checked: the trigger choice is discriminated by `link_head`/`sta_done`, and a pre-STA entry
  cannot retire (§0 I18 + `Block:524`), so the two triggers cannot fire for the same entry in the same
  cycle. Clean.

### `M4` — the uop shape has no carrier into either cflow component (ADR:226)
- Quote: "**RULED:** the shape fields ride the **two vector execute ports** — `execute_vec_load` and
  `execute_vec_store` each gain `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`."
- Homes: Block §3.5(a), LoadUnit §1.1, StoreUnit §1.1, VectorLSQ §1.1. Dependents: IQ §4, Parent §1/§2,
  LRQ §2, MergeBuffer §5/§1, PSQ §1/§2, StoreSetCL §5, VSQ §0, ReadOperand §1.
- Grep: `field_idx|chunk_idx` → VectorLSQ 9, Block 7, StoreUnit 1, TBInject 1; **LoadUnit 0, Parent 0,
  PSQ 0, MergeBuffer 0, LRQ 0, StoreSetCL 0, VSQ 0, VLQ 0, RAR 0, RAW 0, LQSupport 0**.
- Sites: `Block:375` (`execute_vec_store` carries `**field_idx, chunk_idx**`), `Block:374`
  (`execute_vec_load` row: shape group present, **no `field_idx`/`chunk_idx`**), `Block:377` (declares
  the load half unruled), `Block:342` (`chunk_idx: int` on `VecLSQUop`), `StoreUnit:54` (port row with
  both), `LoadUnit:16` and `LoadUnit:59` (no both), `VectorLSQ:47`/`VectorLSQ:48` (no both),
  `VectorLSQ:107` (§3.2 #2 lists six fields only).
- Verdict: **APPLIED-WRONG / PARTIAL** — six of the eight ruled fields on both ports, two only on the
  store port, and the load-side half of a *ruled* item is presented as open → **F-01**.
- The "three role-discharged claims" sub-clause is corrected at `Block:255`, `Block:377`,
  `VectorLSQ:107`/`LoadUnit:119` ("the role is **CARRIED BY THE ACCEPT**").

### `M5` — a cross-line scalar store's two translations (ADR:227), scoped by `G-9` (ADR:262)
- Quote: "**RULED:** **reuse the dead store-side `is_frag1` bit as the line index** — `is_frag1 = 0` ⇒
  low line, `is_frag1 = 1` ⇒ high line, `idx` unchanged."
- Homes: StoreUnit §3.1 #3/§3.6 #2, Block §2.1 `g-frag1` row (+ `G-9`'s `PSQ §1.3/§2/§3.9/§5/§6/§7` and
  `parent W4a`). Dependents: DTLBProbeCL §1/§3, RAW §7, LRQ §1/§2, LoadUnit §1/§4.
- Grep: `is_frag1` → Block 21, PSQ 15, StoreUnit 13, TBInject 9, Parent 7, LoadUnit 5, RAR 2, RAW 2,
  LRQ 1. `line_idx` → PSQ (§2 row 122, §1.3 63, §3.9 261, §5 292, §6 312).
- Sites: `StoreUnit:66/117/176/182/211/223/246/295/305`, `Block:141/143` (§2.1 two-role note; §3.1 #3's
  "distinct `idx`" claim **STRUCK** at `StoreUnit:182`), `PSQ:63` (§1.3), `PSQ:122` (§2 `line_idx`),
  `PSQ:261` (§3.9 re-issue), `PSQ:292` (§5), `PSQ:312` (§6 assert "it is NOT hard-wired 0 on this
  path, while the §3.5 drain request still is"), `Parent:79` (W4a). Drain-side 0s correctly retained
  at `PSQ:29`, `PSQ:63`, `PSQ:204/206`, per `G-9` (ii), whose reason is stated rather than asserted.
- Verdict: **APPLIED** at all six `G-9` sites and both original homes. One ungrounded ordering
  assertion found → F-08 (MINOR).

### `M6` — `write_addr` delivers ONE cflow per call (ADR:228)
- Quote: "**RULED:** `write_addr` is a **per-cflow** call — … **one slot per call**, bound
  `≤ storeAddrPorts + VStoreAddrPorts` calls/cycle".
- Homes: PSQ §1.1/§3.1/§3.2, StoreUnit §1.2/§3.1a/§3.2, parent §1.2b W4, Block §0/§2.6/§6.2 step 4/§7/§8,
  LQSupport §1.1/§3.5/§6. Then the id-less bullets parse into it.
- Grep: `write_addr` → PSQ 62, StoreUnit 54, VSQ 21, Block 30, Parent 9, TBInject 8, RAW 5,
  StoreSetCL 4, LQSupport 4, LoadUnit 1, VectorLSQ 1.
- Sites: `PSQ:41` (per-cflow row), `PSQ:152` ("One call, one cflow — the interface form"), `PSQ:154`
  (the struck `~~slots~~` bound + the struck `[g-5-adjacent]` inference), `PSQ:275/286` (§4 timing and
  intra-pass step 4), `StoreUnit:68` (caller row verbatim), `StoreUnit:236`, `Parent:58` (W4),
  `Block:39`, `Block:522` (§6.2 step 2), `LQSupport:34/118/153`, `RAW:44` (the same premise struck for
  `store_addr_writeback`).
- Verdict: **APPLIED at every named home**, and the multi-call bound is consistently stated. **But the
  ruling collides with the set-wide `I5` invariant**, which `Block:68` and `PSQ:28` restate unamended
  → **F-02** (BLOCKER); and the same bound is unresolvable against `LQSupport §1.1`'s `do_allocate`
  1/cycle row → **F-02b**.

### `§20 — W4a/W4b attribution` (ADR:229)
- Quote: "**`W4a` keeps only the DTLB re-issue** … **`W4b` owns BOTH PSQ-side RAW fires**".
- Grep: `W4a` → PSQ 12, StoreUnit 9, Parent 8, VSQ 7, Block 2, TBInject 2, RAW 1, StoreSetCL 1;
  `W4b` → PSQ 9, Parent 7, VSQ 7, StoreUnit 7, RAW 2, StoreSetCL 1 (Block 0 — Block is not a home).
- Sites: `Parent:50/58/79/80`, `StoreUnit:9/66/83/276/287/289`, `PSQ:9/63`, `VSQ:8` register.
  §17's struck sentence is struck in the ADR too (`ADR:197`: "~~the PSQ's two RAW-fire port owners are
  `g-16`'s~~ **STRUCK at §20**").
- Verdict: **APPLIED.**

### `§20 — ORBSize formula vs §2's sentence` (ADR:230)
- Quote: "**`ORBSize = PSQSize/4` is the size** (§17), and §2.3's independence claim is corrected to
  name the **rationale** … so Block §2.2/§2.4's claim that it 'holds at every tier' is struck."
- Sites: `Block:176`, `Block:196` (tier table), `Block:205` (§2.2 note), `Block:232` (§2.4, `ORBSize=4 <
  MaxFlowNum=16` stated explicitly), `Block:240/245` (§2.6, `PSQCredits` as the only liveness bound),
  `Block:676/754` (§8 ledger), `PSQ:27`, `PSQ:99`/`PSQ:374` (§8 `[g-2]` tombstone + §2 `orb_free_list`).
- Verdict: **APPLIED** — but see **F-05** (the 8-site phantom "ADR §2.3" citation) and **F-09**
  (`Block §2.3` is the Ports section and carries no `ORBSize` rule; the ADR names it as a home).

### `§20 — UnalignQueue tombstone` (ADR:231)
- Three ADR homes: `ADR:69/71` (§7 heading + body marker), `ADR:114` (§11 bullet), `ADR:159` (§14 G-13
  head: "[SUPERSEDED by §15 R4 … The text below describes the deleted model.]"), plus
  `ADR:294` (Consequences). The G-13 *boundary note* itself stays in present tense but sits under that
  bullet-level marker — home satisfied.
- Spec dependents: `LoadUnit:123` (class (d) raise; "no fragment machinery at all"),
  `StoreUnit:9/19/176/177/223`, `Block:57/665/729`. Grep `UnalignQueue|uq_pending|xhold` → all
  occurrences are deletion/struck text.
- Verdict: **APPLIED** (spec side was already right; the ADR is the corrected party).

### `§20 — case-collision ids` (ADR:232)
- Quote: "**Standing rule: `G-n` = the §14 closure-review batch; `g-n` = the `[g-*]` grill.** The Status
  line's '55 flags (36 open / 15 closed / 3 double-booked)' is also arithmetically inconsistent
  (36+15+3 = 54) and is corrected in place."
- ADR home verified: `ADR:178` "**[CORRECTED 2026-10-07: the sentence said "55"; 36+15+3 = 54…**".
- Spec greps: `§14 G-13` / `§20 G-13` / `§14 G-10` / `§20 G-10` are used inline (e.g. `Block:57`,
  `Block:704`, `LoadUnit:16`, `Parent:42`, `PSQ:242`, `VSQ:38/47/149`); but the **standing rule itself
  appears in no spec** (`grep -o "standing rule"|"\`G-n\`"|closure-review batch` over 15 files → 0),
  and bare collided ids remain: `G-10` unqualified Block 11/15, Parent 10/18, VSQ 4/8, PSQ 6/7
  (LRQ 15/15 and LoadUnit 7/7 are fully qualified). → **F-07** (MINOR; the §14-vs-§20 reuse of `G-10`
  is `G-10`'s own ID NOTE and is left to that reviewer).

### `§20 — mdp_wakeup payload = vsq_ids` (ADR:234)
- Sites: `LRQ:46` (`(tid, vsq_ids ≤ DependentBroadcastWidth)` + "spelling here is superseded"),
  `Parent:69` (`mdp_wakeup(tid, vsq_ids …)` + the `sq_idxs` strike), `StoreSetCL:19/236` (producer,
  normative spelling). Grep `sq_idxs` → 3 hits, all strike notes.
- Verdict: **APPLIED.** Block §2/§3, StoreUnit §1/§2, VSQ §1/§5 carry the payload nowhere (internal
  edge) → F-09.

### `§20 — VectorLSQ uop record split by LIFETIME` (ADR:236–239)
- Quote: "**`uops[]` → `ls_insts[]`, and `VecUopEntries` is DELETED** … the sizing question … is
  discharged **if and only if** §20 G-5's two halves exist".
- Grep: `ls_insts` → Block 32, VectorLSQ 18, MergeBuffer 9, LoadUnit 7, TBInject 5, Parent 4, VLQ 3,
  LRQ/PSQ/StoreUnit/VSQ 1 each; `VecUopEntries` → Block 14, VectorLSQ 13, LoadUnit/MergeBuffer/PSQ 1.
- Sites: `Block:181` (§2.2 record row + the category-error explanation + `LsInstEntries`),
  `Block:182` (`VectorLsIqSize` IQ-sourced row), `Block:183`, `VectorLSQ:70` (§2 `ls_insts[rob_idx]`
  field set — the ten cross-uop fields, **no `nsLsElem`**), `VectorLSQ:73-81` (per-uop `nsLsElem`),
  `VectorLSQ:106/109/113/115`, `IQ_Block_Spec:423-425` (§4.6 the three per-uop fields, "WRITTEN BY THE
  LSQ's dispatch echo"). All 27 surviving `uops[]` occurrences are deletion/strike text.
- Verdict: **APPLIED**, conditionality stated from both sides (`Block:383`, `IQ §4.6`).

### `§20 — elem_to_cflow reuses the PSQ/ORB data buffer` (ADR:240)
- Sites: `PSQ:23`, `PSQ:73` (§2 preamble "housed HERE, per entry"), `PSQ:111` (§2 `data` row with the
  VLEN=128/512 sizing — checked arithmetically: 16 idx × 4 b = 8 B of 16 B; 64 idx × 6 b = 48 B of
  64 B), `PSQ:150/158` (§3.1 write, §3.2 routing reads only its own entry), `Block:181/254/365/544/552`,
  `VectorLSQ:114`, `StoreUnit:9/278`.
- Verdict: **APPLIED.** Checked against `§17 g-L12` ("the map is **re-derived** from `mb_index` +
  `bank_map`, not a stored set", normative at `LRQ:89/252/260`): the two rules are side-scoped (load
  return-beat scatter vs store entry tenancy) and no spec conflates them — **not** a contradiction.

### `§20 — xlate_epoch stored on the PSQ entry` (ADR:242)
- Sites: `PSQ:41` (§1.1 payload + "is STORED on this entry"), `PSQ:121` (§2 ctrl row, producer
  `write_addr`, re-written by §3.9), `PSQ:134` (ORB shares it), `PSQ:232/261/263` (§3.6/§3.9 compare),
  `StoreUnit:97` (§2 latch) and `StoreUnit:134` (§3.x compare), `Parent:58` (W4 payload).
- Verdict: **APPLIED**; Parent §3 (named home) carries no `xlate_epoch` statement — its transport is
  §1.2b W4, which does → F-09. Block carries 0 occurrences and is not a home.

### `§20 — PSQ EXPORTS stale_count[tid]/has_stale[tid]` (ADR:243)
- Sites: `PSQ:56` (§1.2 export row, with the "the store half had NO producer" rationale and "the
  parent's read-mesh row for this export is the parent spec's edit"), `Parent:71` (W16 "AND the PSQ's
  (PSQ §1.2; the pair was added at ADR §20 …)"), `Block:302` (§3.1 `tlbi_sync_comp` row: "asserts at
  zero stale entries across LRQ/PSQ/ORB"), `Block:566` (§6.7), `LRQ:70/164/221/244`.
- Verdict: **APPLIED**, and the ADR's own "NOT a dependent" notes (StoreUnit, VSQ) match what I found.

### `§20 — the cflow LINK LIST is explicit state` (ADR:244)
- Quote: "each **PSQ/ORB entry gains a successor pointer** (named `link_next` …), each **VSQ entry gains
  `link_head`**, and each PSQ/ORB entry's **parent link is its existing `vsq_id` (re-documented as the
  parent pointer, not only the age key)** … threaded **incrementally in arrival order**".
- Sites: `PSQ:120` (§2 `vsq_id`/`link_next` row), `PSQ:75` (§2 `link_head` paragraph), `PSQ:134` (ORB
  carries `vsq_id`/`link_next`/`canWB`), `PSQ:150` (§3.1 incremental threading), `VSQ:80` (§2
  `entries[i].link_head`, "written by the PSQ … read by nothing in this structure"), `VSQ:90/248/263`,
  `StoreUnit:127`, `LRQ` none (not a home).
- Verdict: **PARTIAL** — head, successor and incremental threading all landed; the **parent-pointer
  re-documentation did not**: `PSQ:120` still reads "The owning VSQ entry (the age key) and the
  link-list next", and `grep -o "parent link|not only the age key"` over 15 files → 0 → **F-06**.

### `§20 — entries[i].fault KEPT and gains its producer` (ADR:245)
- Sites: `VSQ:82` (§2 row: producer `set_executed`'s `fault` leg; "NOT redundant with `has_exception`"),
  `VSQ:40` (§1.1 callee), `VSQ:137/194/251/263/294`, `Parent:76` (W19 `set_executed(tid, uop_id, fault)`),
  `StoreUnit:71/124`, `Block:654`. Grep `set_executed(` shows the 3-arg form at Parent/VSQ/StoreUnit.
- Verdict: **APPLIED** at the owner and both transport rows; Block §2/§3, RAW §1, LRQ §6 (named homes)
  carry no site — Block §3.6 (`Block:399-415`) does not census `set_executed` at all → F-09.

### `§20 — mark_store_addr_ready SHRINKS to (vsq_id); ssid deleted` (ADR:246)
- Sites: `StoreSetCL:19/48/109` (the "handler reads only `vsq_id`" reason, the *separate*-LRQ-path
  reason as the ADR requires, `storeSetHit` = derivable CAM miss), `Parent:58`, `Block:283`
  (`ssid` REMOVED from `execute_store_addr`), `Block:522/689`, `RAW:218`. Grep `ssid` → only strike
  text plus `ss_dep.sq_idx` (a different field, correctly untouched).
- Verdict: **APPLIED**, including the ADR's "the reason is the handler's read set, NOT 'the LRQ wake
  doesn't need it'" clause, restated verbatim in sense at `StoreSetCL:19` and `Parent:58`.

### `§20 — NSQ HEAD PRIORITY closes starvation` (ADR:247)
- Quote: "vector-store admission gains `∧ (NSQ empty ∨ the head's promotion fits this cycle)`".
- Homes: Block §3, Parent §1.2b W1/§3, VSQ §1, **VectorLSQ §1**.
- Grep: `NSQ-empty ∨ free_credits ≥ head.nsLsElem` → Block 3, Parent 5, PSQ 4, VSQ 2; `head.nsLsElem`
  → **VectorLSQ 0**; StoreUnit 0 (not a home).
- Sites present: `Block:64` (I1), `Block:550` (§6.4a), `Block:52` (§0 NSQ row), `Parent:112` (§3.1 #2),
  `Parent:191-196` (§3.6 rule 0), `VSQ:18/96`, `PSQ:39/140`.
- Sites absent: `VectorLSQ:16` and `VectorLSQ:100` state the **two-term** gate → **F-04**.

### `§20 — LRQ `scheduled` set at GENERATION, cleared at the s3 fate` (ADR:248)
- Sites: `LRQ:31` (§0), `LRQ:86` (§2 field row "set at generation, cleared at the s3 fate"),
  `LRQ:71/75` (§1.2/§1.3), `LRQ:§3.1/§3.3/§3.5/§3.7` cross-refs, `LoadUnit:2`, `Parent:2`.
  Grep `scheduled` → Block 0, RAR 0, StoreUnit 1, TBInject 2, VSQ 1 (VSQ's is `set_can_wb`-adjacent).
- Verdict: **APPLIED** at the mechanism home; Block §8 and RAR §0/§6 (named homes) have no site — RAR's
  only "two passes" text (`RAR:18`) is about registrations, not the LRQ bit → F-09.

### `§20 — MergeBuffer `has_mask` is not a second field; loser re-arbitrates` (ADR:249)
- Sites: `MergeBuffer:20` ("latched **as one context behind ONE flag `has_exec_context`** — there is
  **no second field**"), `MergeBuffer:12/47/69/70/90/96/99/113/148`, `Block:56` ("`has_mask` name is
  DELETED"), `Block:402`. Grep `has_mask` → 8 hits, all deletion statements; `has_exec_context` →
  MergeBuffer 15, Block 3.
- Verdict: **APPLIED**, including (b) "the slot IS the holding state / no pending-fire queue"
  (`MergeBuffer:96/148`, `grep "pending-fire"` → MergeBuffer only, all as refusals) and the §15 R2
  zero-participation branch as an explicit arbiter input (`MergeBuffer:90`).

### `§20 — the R4 ring-distance bound CONSTRUCTED` (ADR:250)
- Sites: `VSQ:154-182` (§3.3b: (i) live-reference enumeration, (ii) Lemma R + Lemma V, (iii) residual
  classes), `VSQ:182` (class (b) WITHDRAWN by `G-21`), `VSQ:328` (§8 `[ring-distance-sizing]`, "the
  KEY and the GATE are RULED (ADR §20 G-18)"), `Block:160-162` region + I19. The ADR's honest
  self-correction ("they do NOT make the assertion fully derived") is matched: `VSQ:158` states the
  bound as derived from the **live window** with the gate, not from headroom, and `VSQ:172` adds the
  RAR registration as the fifth carrier `G-18` requires.
- Verdict: **APPLIED** (and `G-18`'s later re-base to `< VSQSize` is consistently carried at
  `VSQ:158/160`, so the `R4` bullet's weaker `< VSQSize/2` no longer survives anywhere).

### `§20 — nuke_out's store operand is `vsq_id` (ADR:252)
- Sites: `RAW:56` (`(valid, load_rob_idx, load_sre_id, load_pc, store_vsq_id)`), `RAW:22/44/116/120/218`,
  `StoreSetCL:10/19/47/93/97` (`violation(store_vsq_id, load_pc)` + resolve from `storeList`),
  `Parent:58/262`. `store_rob_idx` survives only as struck text and inside `store_addr_writeback`'s
  slot tuple, exactly as the ruling scopes it.
- Verdict: **APPLIED** (StoreUnit §4/§1 dependents mention the nuke via W7 without the id — the ADR's
  own scoping; no defect).

### `§20 — write_data's signature is PSQ §1.1's` (ADR:253)
- Sites: `PSQ:42` ("**This signature is AUTHORITATIVE set-wide (ADR §20)**"), `PSQ:158` (§3.2),
  `StoreUnit:148/150/159/170/241/244` — `grep -o "write_data\((entry_id|vsq_id|data|byte_lanes)"` over
  the set → **0** reversed-order sites.
- Verdict: **APPLIED.**

## Re-derived claims from last round

**(a) "`M6`'s struck single-call premise still derives two hardware widths (`LQSupport` and `RAW`)"** —
**the claim as framed no longer holds; a harder sibling defect does.** Both files now strike the
justification explicitly. `LQSupport:34`: "**PSQ = `MaxFlowNum`-derived** — the **DECLARED width,
retained as an over-wide safe bound; the justification that derived it is STRUCK (ADR §20 M6)** …
Post-M6 no `MaxFlowNum`-sized call ever reaches this instance". `RAW:44`: "that is the premise ADR
§20 M6 struck for `store_addr_writeback` … **It is struck now.** The bound is re-derived from the
**per-call census over all three fire sites** … the NUMBER is retained unchanged as the capacity §2's
`P0Slots` sizes". So neither width is any longer *derived* from the single-call premise. **However**,
`M6`'s replacement bound is not reconcilable as written — see F-02 (I5) and F-02b (`do_allocate`).

**(b) "`M5`'s `is_frag1` line index is hard-wired back to `0` at re-translate sites (`PSQ`, `Parent`)"** —
**DOES NOT HOLD at HEAD.** `PSQ:63` (§1.3): "`is_frag1` = the cross-line LINE INDEX, vaddr, tid,
cmd ∈ {st, atom_w}, epoch, tlb_hint)". `PSQ:261` (§3.9): "`is_frag1` = this entry's §2 `line_idx`, …
**`is_frag1` here is the cross-line LINE INDEX (`0` low, `1` high), ADR §20 M5/G-9, NOT the "always 0"
of ADR §15 R4**". `Parent:79` (W4a): "**`is_frag1`** here is `0` for the low line and `1` for the high
line (ADR §20 M5/G-9), carried by the PSQ entry's §2 `line_idx` field; it is NOT the `is_frag1=0` of
ADR §15 R4, which governs the DRAIN only." The only remaining 0s are drain/response sites (`PSQ:29`,
`PSQ:63` first clause, `PSQ:204`, `PSQ:206`, `PSQ:292`, `PSQ:309`, `Parent:66`), which `G-9` (ii)
rules safe and the specs state the reason for.

## Findings

### F-01 [BLOCKER][A] `M4`: the ruled `field_idx`/`chunk_idx` half never reached `execute_vec_load`, and the spec presents a ruled §20 item as unsettled
- Where: `LSQv2_Block_Spec.md:377` (+ `Block:374`, `Block:752`, `LSQv2_LoadUnit_SubBlock_Spec.md:16`,
  `LoadUnit:59`, `LSQv2_VectorLSQ_SubBlock_Spec.md:47`, `VectorLSQ:107`)
- Quote (ADR 0043 `:226`): "the shape fields ride the **two vector execute ports** — `execute_vec_load`
  and `execute_vec_store` each gain `(vecMode, eew, nf, vl, vstart, nsLsElem, field_idx, chunk_idx)`"
- Quote (spec, Block:377): "They ride `execute_vec_store` alone (the load side's carrier is not ruled
  here — **the load port row above is deliberately unchanged and the question is reported, not
  settled**)."
- Why it is a defect: premise 1 — Block:374's `execute_vec_load` row ends
  `… vecMode, eew, nf, vl, vstart, nsLsElem, cluster_id, iq_local_id)`, i.e. six of the eight ruled
  fields; `grep -o "field_idx|chunk_idx"` returns **0 in LoadUnit** and **0 in the load rows of
  VectorLSQ (47/107)**. Premise 2 — the fields are not optional for the load path:
  `VectorLSQ:118` titles §3.4 "flow `k` ↦ address (**consumed by Vector-STA/LDU at cflow formation**)"
  and `VectorLSQ:126` computes `SEGMENT(nf)` as `base + (e × (nf+1) + field_idx) × (EEW/8)` with
  "`field_idx` is PER UOP … decode splits the segment's fields across uops" and "`field_idx` is an
  explicit payload field (Q-4's ruling — **no `mod` arithmetic in the LSQ**)". Inference — a `vlseg*`
  / INDEXED-with-chunking **load** uop therefore has no carrier for its field/chunk ordinal: the
  per-instruction `ls_insts[]` record cannot supply it (`VectorLSQ:70` holds only cross-uop config,
  `field_idx` is per uop) and deriving it from `uop_idx` is the forbidden `mod`. Contradiction —
  `Block:752`'s own §8 ledger row asserts the ruling as "**both port rows gain `(vecMode, eew, nf, vl,
  vstart, nsLsElem)`**", silently dropping two of M4's eight fields, and Block:377 asserts that "M4's
  own tuple does not enumerate" them, which the ADR quote above falsifies (BRIEF §4.7: quote the ADR;
  here the spec's characterisation of the ADR is simply wrong). Compounding: a §20-**ruled** matter is
  presented as open, which BRIEF §2 calls the highest-class faithfulness defect.
- Restores: ADR 0043 §20 `M4` (load-port half), and `Q-4`/`H1-B-2` which `M4` rides.
- Fix direction: append `field_idx, chunk_idx` to the `execute_vec_load` row at Block §3.5(a),
  LoadUnit §1.1 + §1.2 (W2) and VectorLSQ §1.1/§3.2 #2; delete Block:377's "not ruled here / reported,
  not settled" clause and correct Block:752's ledger tuple to the ADR's eight fields.

### F-02 [BLOCKER][B/A] `M6`'s multi-call interface collides with the unamended set-wide `I5`, which is also a stated test obligation
- Where: `LSQv2_Block_Spec.md:68` (+ `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:28`)
- Quote (Block:68): "**I5 (one call per interface per cycle)** — multi-entry payloads, **never repeated
  calls**. *Check:* per-port call counters in block tests."
- Quote (PSQ:28): "- **I5/I6:** ≤ 1 call per interface per cycle; det=1."
- Quote (the rule they forbid, PSQ:41): "`write_addr` … **≤ `storeAddrPorts + VStoreAddrPorts`
  calls/cycle** (ADR §20 M6 — **ONE slot per call**)"; `Block:212`/`Block:222` give
  `storeAddrPorts = 2`, `VStoreAddrPorts = 1` → 3 calls/cycle on one interface; `PSQ:42` does the same
  for `write_data` (`storeDataPorts + VStoreDataPorts` = 3).
- Why it is a defect: premise 1 — `M6`'s rationale is that "`storeAddrPorts = 2` … legalizes two scalar
  STAs completing in one cycle" (`PSQ:152`), i.e. repeated same-cycle calls on one callee are the
  designed operating point. Premise 2 — Block §0's I5 says the opposite in the same set, without a
  per-instance qualifier, and PSQ §0 restates it as an inherited frozen decision. Inference — an
  implementer who honours I5 must re-fuse `write_addr` into one multi-slot call, which is exactly the
  form `PSQ:154` strikes ("~~one `write_addr` call carries one uop's whole cflow set.~~ **STRUCK**"),
  and the Block §0 *Check* clause turns it into a per-port call counter test that the ruled interface
  fails by construction. Contradiction — `LSQv2_StoreUnit_SubBlock_Spec.md:25` already carries the
  reconciling qualifier ("≤ 1 call per interface per cycle **per instance**"), so the same invariant is
  stated twice with different content across three §0 lists. `M6`'s `Homes:` name Block §0 and PSQ §0's
  neighbours but no file amended I5.
- Restores: ADR 0043 §20 `M6` (and the `write_data` signature bullet, same multi-call form).
- Fix direction: amend I5 wherever it is normatively stated (Block §0, PSQ §0) to the per-instance /
  per-pipeline form StoreUnit already carries, and name the ports exempt from the "one call" reading in
  the Block §0 row itself; the *Check* clause must then count calls per interface **per instance**.

### F-02b [MAJOR][B/D] `M6` left the PSQ→`LQSupport` free-list edge unresolved: 3 per-cflow allocations/cycle against a `do_allocate` bound of 1/cycle
- Where: `LSQv2_LQSupport_SubBlock_Spec.md:30` (+ `LQSupport:34`, `LQSupport:118`, `PSQ:41`, `PSQ:286`)
- Quote (LQSupport:30): "| `do_allocate` | CalleeIfcCL | `(count)` — confirm; `headPtr += count` at
  `@update_ff` | **1/cycle**, `count ≤ alloc_width` |"
- Quote (LQSupport:34): "the PSQ instance's `do_allocate` sees **`count = 1`** on every call and
  `psLsElem` is the **number of calls**".
- Why it is a defect: premise 1 — `PSQ:41`/`PSQ:152` allow up to three `write_addr` calls in one cycle,
  each allocating one entry from the free list (`PSQ §3.1`: "allocate the slot's entry from the free
  list … and return the one entry id"; `PSQ:286` intra-pass step 4 "per-cflow calls, §20 M6 —
  allocation per call"). Premise 2 — the shared primitive accepts **one** `do_allocate` per cycle, and
  the head advance is committed only at `@update_ff`, so a second same-cycle call would re-read the same
  committed `headPtr`. Inference — either (i) three `do_allocate(1)` calls fire in one cycle, violating
  LQSupport's own bound, or (ii) the PSQ must coalesce the cycle's arrivals into one atomic
  `do_allocate(k)`, which is the LRQ's declared mechanism only ("the generation site issues one
  **atomic combined** `do_allocate(k)`", `LQSupport:34`; `grep "atomic combined"` → LQSupport only, 0 in
  PSQ), and which LQSupport:34 affirmatively denies for the PSQ. On top of that, each call returns
  **its own distinct entry id** combinationally, which needs same-cycle offset bookkeeping that no
  section declares. Contradiction — the two per-cycle bounds are both normative and cannot hold at the
  legal 2-scalar-STA (+1 vector) cycle. Note this is the real residue of last round's claim (a).
- Restores: ADR 0043 §20 `M6` at its own named home `LQSupport §1.1 (the FreeList `alloc_width`
  justification)`.
- Fix direction: state the PSQ's per-cycle allocate step explicitly (either one combined
  `do_allocate(k)` with `k` = the cycle's accepted cflow count, as the LRQ instance does, and then
  `alloc_width` is load-bearing rather than "over-wide"; or a per-cycle preview/offset rule for
  `allocate_slot(offset)` inside step 4), and re-type `do_allocate`'s bound to match.

### F-03 [MAJOR][A/B] `M1`: RAW still offers the pre-`sta_done` per-entry visibility form as "equivalent"
- Where: `LSQv2_LoadQueueRAW_SubBlock_Spec.md:19`
- Quote: "The two forms are equivalent only for stores that reach the PSQ at STA … A per-entry VSQ check
  (`entry.psq_resident ∧ entry.raw_check_complete ∨ entry.drained` over all VSQ entries `< sq_snap`) is
  **equivalent** to the published frontier"; earlier in the same bullet: "an **addr-unknown store has NO
  PSQ entry yet** (allocation is at STA) and is therefore *outside the PSQ*, exactly like an
  ORB-resident store: one condition covers **both** the TLB-miss store and the ORB-evicted store".
- Grep: `sta_done` → **0 occurrences in RAW** (and 0 in §0 lines 13–34 and §1); RAW is an `M1`-named
  dependent ("· RAW §1, …").
- Why it is a defect: premise 1 — the quoted subsumption sentence is `§13 R5`'s, which the ADR itself
  brackets as "**[SUPERSEDED IN PART by §20 M1: both facts this ruling rests on are empty-set universals
  and read TRUE for a pre-STA store]**". Premise 2 — `M1` states the falsification: "a store that has
  not reached STA has **zero** cflows, so both read **TRUE** … **a retired load reading stale memory,
  unrecoverable**". Inference — RAW's alternative form has no `sta_done` term, so read as written it
  passes precisely the entry `M1` exists to hold, and it is offered as *equivalent* to a frontier whose
  published form does carry the conjunct (`Block:49`, `PSQ:253`). Contradiction — two rules for the same
  cycle: RAW §3.1/§3.2 register/release on the frontier (correct) while §0 line 19 licenses the
  unguarded per-entry variant, and RAW:21's `G-1(ii)` "vacuously complete" carve-out is stated without
  the "at or after STA only" limit that `StoreUnit:143` and `PSQ:187` both carry.
- Restores: ADR 0043 §20 `M1` at the RAW §0/§1 dependent site.
- Fix direction: add the `sta_done` conjunct to RAW's per-entry form (or delete the form as a
  non-normative paraphrase), and mark §13 R5's subsumption sentence in RAW as superseded-in-part, as the
  ADR does.

### F-04 [MAJOR][A/B] `NSQ HEAD PRIORITY` was never applied at its own named home (VectorLSQ), which still states the superseded two-term admission gate
- Where: `LSQv2_VectorLSQ_SubBlock_Spec.md:16` (+ `VectorLSQ:100`)
- Quote (VectorLSQ:16): "a vector store uop additionally reserves its worst-case `nsLsElem` PSQCredits at
  the admission edge (admission = `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`)".
- Quote (VectorLSQ:100, §3.1 #2): "stores — ONE VSQ entry (in order) + `nsLsElem` PSQCredits at the
  admission edge (`VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`, I1 / ADR 0043 §11 …)".
- Quote (the ruled form, `Block:64`): "`VSQ-free ∧ (NSQ-empty ∨ free_credits ≥ head.nsLsElem) ∧
  (credits ≥ nsLsElem ∨ NSQ-slot-free)` … **the middle conjunct is the 2026-10-07 head-priority term**".
- Why it is a defect: premise — `ADR:247` rules "vector-store admission gains `∧ (NSQ empty ∨ the head's
  promotion fits this cycle)` — a parked head has **first claim** on freed credits", with
  `Homes: … VirtualStoreQueue §1 …, VectorLSQ §1 (the vector-store admission gate)`. Grep
  `head.nsLsElem|head-priority|NSQ empty ∨` → **0 in VectorLSQ**. Inference — VectorLSQ is the block
  that owns dispatch accept and its NACK decision (`VectorLSQ:100` is the step that decides
  admit/NACK); stated with two terms it admits a younger vector store whenever credits cover it while a
  parked head cannot promote — the exact unbounded starvation the ruling closes. Contradiction — the
  same conjunction is stated three-term at `Block:52/64/550`, `Parent:112/191/193/196`,
  `VSQ:18/96`, `PSQ:16/39/140`, and two-term at `VectorLSQ:16/100`; and the ADR's own home for the
  ruling is empty.
- Restores: ADR 0043 §20 `NSQ HEAD PRIORITY` (and I1's ruled conjunction) at VectorLSQ §0/§1/§3.1.
- Fix direction: give VectorLSQ §3.1 #2 the three-term conjunction (citing Block §0 I1 / Parent §3.6
  rule 0) and correct §0's inherited-decision restatement; `ls_insts_free`/`mb_free_count` terms in the
  same row show the file already knows how to state a conjunction.

### F-05 [MINOR][C] `ORBSize`: 8 spec sites attribute the rationale to "ADR §2.3", a section ADR 0043 does not have `[gap]`
- Where: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:99` (+ `Block:176`, `Block:196`, `Block:205`,
  `Block:240`, `Block:245`, `Block:676`, `Block:754`, `PSQ:374`)
- Quote (PSQ:99): "What **ADR §2.3** says does not scale with `PSQSize` is the **dispatch→STA window** —
  the *rationale* — **not** the number".
- Quote (ADR:230, the source): "**§2.3** says the ORB's sizing is 'for the dispatch→STA window only
  (constant, independent of `PSQSize`)' … ADR §17 `g-2` (where `ORBSize = PSQSize/4` was ruled — **the
  ADR has no §2.3**, so the former 'this section' pointer was phantom)".
- Why it is a defect: premise — ADR 0043's section list (verified by `grep -n "^### "`) runs §1, §2,
  §2a, §3 … and has no §2.3; the sentence the specs quote lives in **ADR §2** (`ADR:31`: "The ORB serves
  the dispatch→STA window — that window, not the resulting size, is what does not scale with `PSQSize`").
  Inference — the §20 bullet names §2.3 in its own premise *and* simultaneously declares it phantom, then
  hands the name down; the specs cite it as the authority for a claim that was struck at one tier, so
  "no citation to a section that does not exist" (axis C) fails at 8 sites. `Block §2.3` — also listed as
  a Home — is the Ports section and carries no `ORBSize` rule at all.
- Restores: ADR 0043 §20 `ORBSize` bullet, `Homes` (a) correction. `[gap]` — the ruling's own text is
  self-inconsistent about its source section; the reviewer cannot resolve it (report UP, with both
  quotes above).
- Fix direction: re-cite as ADR §2 (the §2 ORB sentence), and drop `Block §2.3` from the ruling's home
  list; the substantive rule (`ORBSize = PSQSize/4` size / `PSQCredits ≥ MaxFlowNum` liveness) needs no
  change.

### F-06 [MINOR][A] Link-list bullet: "`vsq_id` re-documented as the **parent pointer**, not only the age key" has no site
- Where: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:120`
- Quote (spec): "| `vsq_id` / `link_next` | — | allocation | **The owning VSQ entry (the age key) and the
  link-list next.**"
- Quote (ADR:244): "each PSQ/ORB entry's **parent link is its existing `vsq_id` (re-documented as the
  parent pointer, not only the age key)**".
- Why it is a defect: the ruling is explicit that this is a *re-documentation* obligation, and greps
  `parent link` / `not only the age key` / `as its parent` over all 15 files return 0. The other three
  legs of the same ruling (successor pointer, `link_head`, incremental threading) are applied
  (`PSQ:75/120/150`, `VSQ:80`). Functionally the parent link is never dereferenced, so this is a
  documentation-level faithfulness gap rather than a mechanism hole — hence MINOR.
- Fix direction: state the parent-pointer role in `PSQ §2`'s `vsq_id` row (and mirror it in `VSQ §2`'s
  `link_head` row), noting it is not dereferenced by any path.

### F-07 [MINOR][E/A] Case-collision bullet: the ruled standing id convention is stated nowhere in the 15 specs
- Where: `LSQv2_Block_Spec.md:586` (+ `Block:763`, `LSQv2_LSQParentCL_SubBlock_Spec.md` ×10,
  `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md` ×6, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md` ×4 unqualified `G-10`)
- Quote (ADR:232): "**Standing rule: `G-n` = the §14 closure-review batch; `g-n` = the `[g-*]` grill.**"
- Quote (spec, Block:586): "**G-10 / the load-side stale re-arm fires ON THE MARK; the epoch level is a
  generation tag, not a trigger (ADR §20)**" — a bare `G-10` naming §20's, while `PSQ:337/338/385` use
  bare `G-10` for §14's credit carrier.
- Why it is a defect: greps `"standing rule"`, `` "`G-n`" ``, `"closure-review batch"` over all 15 files
  → 0 hits; the convention exists only implicitly, per-site. Under the rule as written a bare `G-10`
  denotes §14's, so `Block:586` inverts it, and the ADR's `G-10` ID NOTE (left to that reviewer) says a
  bare `G-10` is simply ambiguous. Registers do carry §14/§20 qualifications in most files (LRQ 15/15
  and LoadUnit 7/7 are fully qualified), so impact is localised → MINOR.
- Fix direction: state the standing rule once (Block §0's vocabulary or §3.7's authority order) and
  qualify the remaining bare collided ids.

### F-08 [MINOR][D] `M5`/link-list: "the low line is the VSQ link head" is asserted from arrival order, which no rule guarantees
- Where: `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md:152` (+ `LSQv2_StoreUnit_SubBlock_Spec.md:176`)
- Quote (PSQ:152): "A **line-crossing scalar store** is therefore **two calls, one slot each** …
  **linked in arrival order so the low line is the VSQ link head** — the drain then issues them in VSQ
  link-list order".
- Quote (StoreUnit:176): "PSQ's link order preserves the payload order, so the lower line's cflow is the
  VSQ link head"; against `StoreUnit:182`: "the **one STA pass issues both requests across cycles and
  collects their results as they return**".
- Why it is a defect: the two `write_addr` calls are emitted as the translations return, and nothing in
  the set orders `translate_result` arrivals — ADR §20 `G-11`/`G-16` are built on responses arriving in
  arbitrary order ("a transaction id routes correctly regardless of arrival order"), and
  `PSQ:90` repeats it ("arrival order, and the `epoch` stamp still reports 'asked in era N'"). Inference
  — the head can be the high line, so the asserted consequence is not derivable. No rule consumes
  low-before-high within one uop (`§2a` already permits K beats in flight per VSQ entry), so the effect
  is a false guarantee, not a mis-ordering → MINOR.
- Fix direction: either state that the STA re-orders the two slots before the first `write_addr` (making
  the claim derivable) or drop the "so the low line is the head" consequence and state only that the two
  entries are linked in arrival order.

### F-09 [MINOR][A] `Homes:` over-reach: named homes with no rule to change, across six id-less bullets
- Where: `Block:207-229` (§2.3 has no `ORBSize` row — ORBSize homes), `Block §3.6` (`Block:399-415` has
  no `set_executed` census row — `entries[i].fault` home "Block §2/§3"), `Block §8` + `RAR:§0/§6` (0
  `scheduled` — `LRQ scheduled` home), `Parent §3` (1 `xlate_epoch`, at W4 only), `Block §2/§3` (0
  `mdp_wakeup`), `RAW §1` + `StoreSetCL §8` (0 `sta_done` — the first is F-03, the second has no such
  rule), `LRQ §0/§6` for `M3` (0 `uop_drained`).
- Quote (representative, ADR:245): "**Homes:** Block §2/§3, Parent §1/§3, RAW §1, LRQ §6, PSQ §1/§2,
  StoreUnit §1/§2, VirtualStoreQueue §1/§2".
- Why it is a defect: BRIEF §7.1 predicts exactly this (`Homes:` under-scoping / mis-scoping dependents)
  and gate (iii) validates the checklist itself. Each of these is a *false positive* rather than a
  missing change — the substantive rule is present at its true owner — but a per-ruling checklist that
  sends an implementer to a section with no stake degrades the gate's signal and hides real omissions
  (compare F-04, where the named home genuinely lacks the rule).
- Fix direction: for each ruling, prune the homes that have no rule of that kind, or state why the file
  is a non-dependent, in the same style §20 already uses for its "**NOT a dependent**" notes.

## Checked and clean

- `M1` at Block §0/§2.6/§6.2 step 4 (`Block:45/46/49/524`), PSQ §1.2/§2/§3.0/§3.1/§3.4/§3.8
  (`PSQ:54/81/140/150/183-187/246/250-253`), Parent §3.4 (`Parent:164-166`), VSQ, StoreUnit; the
  ADR's own phantom-`PSQ §3.1a` correction is carried at `PSQ:143`/`StoreUnit:143`; `M1`'s
  "pre-STA HOLDS vs drained LEAVES" distinction is stated verbatim at `Block:45` and `PSQ:187`.
- `M1`×`G-12` interaction: the `psLsElem = 0` carve-out cannot re-open the vacuity — `PSQ:255`
  evaluates it as `executed ∧ ¬sta_done ∧ link list empty` and forbids reading it onto a pre-STA entry.
- `M2` end-to-end (`PSQ:39/140/242`, `VSQ:9/36/78`, `Parent:54/95/112/195`, `Block:662/755`), including
  the ADR's "single `free_credits` owner; §12 R2 stands — no parent-side credit FF" leg (`PSQ:39`,
  `LQSupport:140`).
- `M3` both triggers + the non-overloading of `uop_drained` + a derived per-cycle bound
  (`≤ 1 + uopNum_max`) and a named resume state (`VSQ:104-110`, `PSQ:214-216`, `Block:526`).
- `M5`/`G-9` at all six hard-wiring sites; the drain-side 0s are now *argued* rather than asserted
  (`PSQ:292`: `dcache_store_pa_req` carries its own `phys_addr`, `dcache_store_resp` is FIFO'd, two
  ordinary entries each with its own `in_flight`); Block §2.1 carries the two-role `is_frag1` note and
  §3.1 #3's "distinct `idx`" claim is struck at `StoreUnit:182`.
- `M6` at PSQ §1.1/§3.1/§3.2 (including the struck `[g-5-adjacent]` inference at `PSQ:154` and the
  `[g-5a]` tombstone correction), StoreUnit §1.2/§3.1a/§3.2, Parent W4, Block §0/§2.6/§6.2/§7/§8, and
  the accepted cost M6(d) at `PSQ:152`, `StoreUnit:68/135/208`.
- W4a/W4b (13 formerly split citing sites now consistent, `Parent:50/58/79/80`, `StoreUnit:83/276/287/289`,
  `PSQ:9/63`, `VSQ:8`); UnalignQueue (ADR's three live mentions marked; spec set needed no edit and
  carries none as live); `mdp_wakeup` → `vsq_ids`; VectorLSQ lifetime split (incl. `ls_insts[]`
  deliberately omitting `nsLsElem`, the `LsInstEntries`/`VectorLsIqSize` defaults, and the conditional
  IQ-depth argument from both sides at `Block:181/383` and `IQ §4.6:423-425`); `elem_to_cflow`
  per-entry housing and its sizing arithmetic; `xlate_epoch`; `stale_count`/`has_stale` with the
  parent's W16 aggregation reading both; `entries[i].fault` kept with a single named producer and the
  non-redundancy argument against `has_exception`; `mark_store_addr_ready` shrink with the *correct*
  stated reason and `ssid` deleted from `execute_store_addr`; `LRQ scheduled`; MergeBuffer `has_mask`
  collapse + slot-as-holding-state; the R4 ring-distance enumeration/lemmas with the honest residual;
  `nuke_out` → `store_vsq_id`; `write_data`'s single callee signature with 0 reversed-order sites.
- Cross-checked `§17 g-L12` (re-derived byte-key map) against `§20`'s stored element set: side-scoped,
  no conflation anywhere in the 15 files.

## Not covered / out of reach

- All `G-1`…`G-22` bullets except where they re-state or re-scope one of mine (`G-1`/`G-2`/`G-3` on
  `M1`/`M2`, `G-9` on `M5`, `G-12`/`G-21` on `M3`/`M4`, `G-13` on `M4`'s granularity, `G-16`/`G-18`
  where quoted above). Verdicts on those belong to their reviewers; where I quoted an ADR note
  (e.g. `G-16`'s "arrival order", `G-11`'s hint routing) it was only as a premise for my own ruling.
- The `§8` open-flag census, the `is_before`/`is_after` frontier gate, and the v1-vs-v2 authority
  question (BRIEF §7.4/§7.6) — outside my slice.
- Plan-set conformance for my bullets was not separately audited: every §20 bullet here post-dates the
  plan-sets and the ADR text is the authority I tested against.
- External files were checked only for obligations §20 places there and that my bullets name:
  `IQ_Block_Spec.md` §4.6 (record split, `G-5`), `DTLBProbeCL_SubBlock_Spec.md` (G-6/G-9/G-11/G-20
  scope). No line-by-line review of those two specs.
- I did not run `tools/diag/homes_dependent_census.py`, the CL model, or any test (BRIEF §8); all
  evidence is grep + line reads at HEAD `720fef444f`.
