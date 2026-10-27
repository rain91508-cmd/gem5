# BLOCK family review — LSQv2 spec set (2026-10-06, post-grill)

**Files reviewed:** `block_spec_cl/LSQv2_Block_Spec.md` (720 lines, read in full — §0–§9 heading
structure intact, 34 H2/H3, CRLF = 0). Cross-checked line-by-line, as the Block file itself requires,
against the 14 sibling `LSQv2_*` specs for every claim this file makes about them (RAW:37, RAR:35,
PSQ:33/§3.8, VSQ:30/§3.2, VectorLSQ:78/§3.1/§8 #6, StoreUnit §3.1a:119, LoadUnit §3.1a:113/§1.1:59,
parent §3.4:145–160 / W18a/W18b/W20/W21, StoreSetCL:30).

**Authority read:** `adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md` §1–§19 in full (incl. the §14
amendments G-1/G-3/G-10/G-12 + F1-B + the R4/R3 amendments, §15 R1–R5, §16, §17, §18, §19 and the
Status line) · `adr/0042-seqnum-age-keys-positions.md` (the half-range "HW shape", lines 70–125) ·
`CONTEXT.md` (grep of `is_before`/frontier/`data_ready`/`reader_guard`/`uop_drained`/`barrier_processed`
records, :578/:680/:684/:800–812/:823) · plan-set 2026-10-03 §3.1a/§3.1b · `adr/0041`/`0042` supersession
notes · `xiangshan/xiangshan-lsq-spec.md` §4.3.1/§4.3.2 (the `uopNum`/`numLsElem` provenance) ·
claims: `fixlog_2026-10-06-{grill,grill-final-two,fixpass,textpass}-block.md`,
`lsqv2-comprehensive-review-2026-10-06/01_block.md` + `00_MAINAGENT_REVIEW.md`.

## Verdict

1. **FAITHFULNESS — good but not clean.** Every §12 R1–R4, §13 R5/R6, §14 G-1…G-13 (+ the G-1/G-3/G-10/G-12,
   F1-B, R4/R3 amendments), §15 R1–R5 and the §16/§17 grill rulings with a Block site are present at a real
   site; the §18/§19 rulings landed at §2.3 (`g-9`), §3.1 (`g-7`) and §6.5 (`g-10`). Two ruled things have
   no Block text although §8 claims they do: the `uop_drained` event edge (g-P5, BLK-10) and the cancel
   credit-return step in the squash flow (§15 R1, BLK-08). The admission conjunction still omits the
   `VecUopEntries` table that every vector uop must occupy (BLK-09).
2. **SUPERSESSION — the family is where §18/§19 were applied only *partially*.** The grill-pass text at
   §0:48, §3.6:385 and §7 (f):584 still presents `g-7`/`g-9`/`g-10` as **open**, in three places, in the same
   file whose §2.3/§3.1/§6.5 state them RULED. This is the fourth cross-file divergence the brief asks for:
   §19 edited Block §3.1 + §6.5 and never reached §0, §3.6 or §7 (f). §7 (c)/(d) and §8 also keep three
   "sibling still stale" claims that the sibling passes have since fixed (BLK-05, BLK-15).
3. **CONSISTENCY — one BLOCKER.** §0:57 is the set's self-declared **only** definition of
   `is_before`/`is_not_before` (~114 occurrences set-wide) and its formula is the **mirror** of its own prose
   and of ADR 0042's HW shape (BLK-01). The shared-name contract is otherwise clean: `uop_id` has exactly one
   composition (8 sites, all `(entry_id, uop_idx)`), `sq_phys_idx` ≡ VSQ id everywhere, `ps_idx`/`orb_idx`
   are entry ids only, `sq_snap` is pre-own-reserve.
4. **SELF-CONTAINMENT — the census has a hole again.** `snoop_inv` — a v1-frozen **in** port that §8:602
   claims is a "§3.1 port" and that the §3.1 `snoop_resp` row cites — is not enumerated in §3.1 (§7's H11
   note says the census is what the parent binds "verbatim"). Plus the undefined `SSIDW` symbol, the E1–E4/E5
   count, and two dead `PSQ §3.1a`/`PSQ §2` section pointers.
5. **COHERENCE — the ruled numbers all check out.** Every ADR-fixed value verified at HEAD (banks = VLENB,
   `BankAddrW = log2(64/VLENB)`, one beat per cflow, `PSQCredits = PSQSize + ORBSize`,
   `PSQSize = 4·MaxFlowNum`, `ORBSize = PSQSize/4`, `NSQSize = MaxFlowNum`, `VecUopEntries = uopNum_max = 8`,
   `LRQSize ≥ MaxFlowNum`, `MB ≥ 8`, `K = DcacheWritePorts`, `DTLBPorts = 7`, `FlowIssueRate = 1`,
   `LFSTEntries = 64 = 2^6`, scalar store `nsLsElem = 2` / load `= 1` — **no stale-`nsLsElem` residue of the
   class the ADR Status line confesses for the parent**). The I18/ORB-no-drain monotonicity argument and the
   §6.3 `sq_snap` proof both state their preconditions. The `uopNum` `{1,2,4,8}` "clamp" that three sizes are
   derived from is attributed to XS decoders the XS behavior source says are **not wired** (BLK-11).

## Ruling → spec coverage table

| Authority ruling | Home in spec (file:line) | Applied as ruled? | Note |
|---|---|---|---|
| §1 banks = `VLENB`; `bankaddr = log2(64/VLENB)`; **one dcache beat per cflow**; bank-conflict split | `:33` (§0 Cflow), `:145`, `:151` | Yes | MC-7b's "beats-per-cflow unstated" is closed — one beat per cflow is now normative at `:33` and `:280` |
| §2 free-list PSQ, dispatch `nsLsElem` reserve, STA release; masked-off flows allocate nothing; born-`vec_inactive` deleted | `:37`, `:38`, `:63` (I1), `:238` | Yes | |
| §2 (B-10) uop table "bounded by a Block §2 parameter with admission folded into the W1 echo" | `:171`, `:239`; **absent from the admission conjunction** `:63`/`:345` | **Partial** | BLK-09 — `VecUopEntries` is not an admission term and no text states the table-full case |
| §2a drain in VSQ program order; K = `DcacheWritePorts` beats in flight; `storesInFlight` = allocated cflows | `:205`, `:495` | Yes | |
| §3 age matrix over VSQ ids; PSQ entry carries its VSQ id; link head | `:40`, `:411` | Yes | |
| §4 uniform line+bitmap key; `BytePresentW`; intra-uop guard | `:33`, `:152`, `:78` (I16) | Yes | `ByteMaskW` struck `:154` |
| §5 ORB full bidirectional swap + visibility frontier + reader-guard; free-counter init = PSQ+ORB | `:50`, `:48`, `:39`, `:167` | Yes | g-PE (PSQ-internal guard) correctly declared no-Block-site `:646` |
| §6 NSQ vector-only; backpressure = negation of I1 | `:51` | Yes | |
| §6a VLQ per-uop / LRQ per-cflow / no load NSQ-ORB / `LRQSize` independent | `:74` (I12), `:160`, `:163`, `:241` | Yes | |
| §7 one address per entry; vector unaligned raises; UQ scalar-only | `:56`, `:87`, `:105` | Yes **as amended by §15 R4** | UQ deleted, see below |
| §8 D-1=B + R1/R2/R3 + vstart three-case + STD routing/STD-before-STA | `:34`, `:49`, `:59`, `:370`, `:524` | Yes | |
| §9 StoreSet under cflows, CSR-gated vector LFST entries, per-uop | `:213`, `:416` | Yes | |
| §10 VSQ-only placeholders + six companions; VSQ-id frontiers; AMO-DRAIN; retention package | `:528`, `:48`, `:500–508`, `:293` | Yes | §19's setter ruling present at `:528` but contradicted at `:48`/`:385` (BLK-02/03) |
| §11 TLBI stale+epoch; violation register class-pending; CBO real entries; scalar misaligned; admission edge; Nack retry; `fu_early_complete`; credit-metered sizing; publication table + `st_data_ready_vec` retired; exec-context; per-uop `create_vec_load` | `:536`, `:388`, `:105`, `:56`, `:227`, `:386`, `:236` | Yes | |
| §12 **R1** `sq_snap` pre-own-reserve; empty window *proven* | `:47`, `:502–506` | Yes | |
| §12 **R2** PSQ owns `PSQCredits`; parent reads, no FF | `:39`, `:167`, `:235` | Yes | |
| §12 **R3** LRQ allocates at GENERATION; s3 = replay re-enqueue | `:74`, `:163`, `:550` | Yes (cross-ref) | |
| §12 **R4** RETIRE vs FREE/DEALLOC | `:58`, `:494`, `:496`, `:671` | Yes | |
| §13 **R5** + R1 amended + row-6b park replaced + liveness invariant | `:49`, `:80`, `:66`, `:514`, `:523` | Yes | |
| §13 **R6** `SEGMENT ∧ nf = 0` hard raise | `:565`, `:659` | Yes (cross-ref) | |
| §14 **G-1** (+ amendment: re-key on `vsq_id`) three fire sites, once per (cflow, epoch), `has_exception` carve-out | `:45`, `:521`, `:555`, `:694` | Yes | The amendment's *re-key* half is RAW/PSQ-side; Block §4 row 7 carries the three-site route |
| §14 **G-2** (g-5) `VLENB` beat + bank map, D-Cache width `VLEN` | `:153`, `:279`, `:280`, `:306` | Yes | |
| §14 **G-3** + **G-3 AMENDMENT** (settled escape) | `:48`, `:49`, `:236`, `:381`, `:496` | Yes | |
| §14 **g-P5** (ADR §16) `uop_drained(tid, vsq_id)` = the escape's carrier, an **event edge** | claimed `:646` ("§6.2 step 6/§3.6"); **no Block text** | **No** | BLK-10 — `uop_drained` occurs 0× in this file; §6.2 step 6 states a *condition*, not the ruled edge |
| §14 **G-5** I16 = two match sites | `:78`, `:546` | Yes | |
| §14 **G-6** nuke = squash + refetch; two replay kinds | `:366`, `:486`, `:514` | Yes | |
| §14 **G-7** two `tlb_walk_done` carriers | `:302`, `:382`, `:536` | Yes | |
| §14 **G-8** `promoted()` deleted; `C_SMF` = `drain ∨ visibility` | `:79`, `:688`, `:700` | Yes | |
| §14 **G-9** ORB data-only entry draws from the reserved pool | `:370`, `:704` ("stands unchanged") | Yes (cross-ref) | |
| §14 **G-10** + **§15 R1 override** (PSQ computes; no `credit_return` field) | `:39`, `:235`, `:620` | Yes for the override | The **flow** narration omits it — BLK-08 |
| §14 **G-11** (+ §15 R5 scope) load record frees at `execute_vec_load` accept, VectorLSQ `uops[]` only | `:239`, `:558`, `:624` | Yes | |
| §14 **G-12** (+ amendment: PARENT owns the table) | `:383`, `:508`, `:702` | Yes | parent W18a/W18b/W21 + `state_pending_lq` confirm MC-12 closed |
| §14 **G-13** + **§15 R4 supersession** (UQ deleted, `xhold` gone) | `:56`, `:306`, `:661`, `:686`, `:704` | Yes | retired-term grep clean (all hits are notes) |
| §14 **F1-B / [g-22]** once per (cflow, **epoch**) | `:521`, `:628` | Yes | |
| §14 **R4 AMENDMENT** ring-distance bound | `:57`, `:81`, `:496`, `:564`, `:626` | Yes | |
| §14 **R3 AMENDMENT** `generation_alloc` returns `lrq_idx` | `:364` (need stated), `:627` | Partially (by design) | `:627` still says "the VLQ-export-vs-pending-table choice **is flagged**" — superseded by §16 g-L15 at `:364`/`:383` |
| §15 **R1** PSQ computes the return | `:39`, `:235`, `:620` | Yes | |
| §15 **R2** zero-participation completes vacuously | `:35` (`vl_eff`), `:561`, `:612` | Yes | |
| §15 **R3** `DTLBPorts = 7` + census | `:206`, `:240` | Yes | g-cc-split's "two translates across cycles, not same-cycle" is *not* in §2.3 although `:646` routes it there |
| §15 **R4** cross-line scalar store = two cflows; UQ DELETED; **scalar store `nsLsElem = 2`** | `:32`, `:37`, `:56`, `:60`, `:63`, `:77`, `:87`, `:130`, `:135`, `:306`, `:491`, `:562`, `:623`, `:686` | Yes | load side correctly keeps the pipeline splice (`:32`, `:56`) |
| §15 **R5** G-11 scoped to `uops[]` only | `:624` | Yes (cross-ref) | |
| §16 `g-1`/`g-P6` `FlowIssueRate = 1` pacer | `:212`, `:569` | Yes | |
| §16 `g-15` map builder = StoreUnit STA | `:413`, `:414`, `:522` | Yes | |
| §16 `g-16` W4a entry-driven re-issue | `:206` (the +1 requester), `:646` | Yes (cross-ref) | |
| §16 `g-L15` `mb_index` + `lq_idx` on `execute_vec_load` | `:355`, `:358–360`, `:364`, `:377` | Yes | LoadUnit:59 confirms the sibling carries both |
| §16 `g-V6` below-`vstart` re-issue skips the value write | `:368` ("no-access semantics") | Yes | |
| §16 `g-L11` **fifth** frontier `data_ready` + `C_FF` re-key | `:48`, `:79`, `:378–380`, `:556`, `:638` | Yes | CONTEXT:802 records "(with store bytes)" + sole consumer, so the fixlog's "my inference" caveat is not a fidelity defect |
| §17 sizing `g-2`/`g-3`/`g-V3`/`g-4`/`S1a` | `:166`, `:168`, `:171`, `:177–193`, `:131` | Yes | all tombstoned; ratios self-declared as derivations |
| §17 `g-22` four StoreSet rows | `:172–175`, `:231`, `:568` | Yes | values verified: `params.py:125 = 250000` ✓; `LFSTSize = 64 ⇒ SSID 6` ✓ |
| §17 `g-11`/`g-13`/`g-17`/`g-19b`/`g-L13`/`g-L14`/`g-V4`/`g-V5`/`g-P4`/`g-P7`/`g-P2`/`g-P9`/`g-frag1`/`g-21`/`g-testplan` | `:528`(g-13 `:524`), `:135`, `:213`, `:344`, `:556`, `:421` | Yes | `rar_reg`/`sc_released` = 0 hits ✓ |
| §18 **`g-9`** `slvpredctl.VEC_LFST_ENABLE` bit 9, `0x5C2`, reset 0, static config input | `:213` | Yes | contradicted by `:584` (BLK-04) |
| §18 `accept_vec_uop` naming convention | `:215` (L10 note) | Yes | |
| §18 `g-store-pc-carrier` re-key on `vsq_id` | `:408` (§4 row 7) | Yes (cross-ref) | RAW-side |
| §19 **`g-7`** `min(VSQ-free, floor(free_credits/2))` | `:286` | Yes | ADR §19 names **Block §2.3** as the home; the value sits in §3.1 and §2.3 has no such row (BLK-14) |
| §19 **`g-10`** setter = the parent's rob-keyed head walk | `:528` | Yes at §6.5 | **contradicted at `:48` and `:385`** (BLK-02/03) |

## Findings

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| `BLK-01` | **BLOCKER** | `block_spec_cl/LSQv2_Block_Spec.md:57` | §0's `is_before`/`is_not_before` row — self-declared "the set's ONLY definition" — states `is_before(a, b)` ≡ `0 < ((a − b) mod 2·N) < N` "— `a` is strictly **older** than `b`", which computes the **opposite**: with monotone ids, `(a−b) mod 2N ∈ (0,N)` means *b* is older. Example from the row's own usage (`N = VSQSize`, frontier = 3, `sq_snap` = 5, frontier strictly older ⇒ prose wants TRUE): `(3−5) mod 16 = 14` ⇒ FALSE, so every `is_not_before(frontier, sq_snap)` gate clears one full window early. | ADR 0042:82 (`0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize` = "store older than the load"); ADR §10; the row's own prose at `:57` | Keep the prose (which matches ADR 0042 and every consumer) and correct the formula to `is_before(a, b) ≡ 0 < ((b − a) mod 2·N) < N`; then re-check the sentence "`is_not_before(a, a)` is **true**" (unchanged) and add the worked example. |
| `BLK-02` | HIGH | `:48` | The canonical vocabulary row for the frontiers still says the `barrier_processed` setter is unruled: "The flag's producer is still `[g-10]` — ADR 0043 names `barrier_processed` but not its setter". §19 ruled exactly that producer (the parent's rob-keyed ROB-head walk fires `set_barrier_processed`) and names **Block §6.5** as a home, which this file states correctly at `:528`. | ADR §19 `g-10`; CONTEXT `barrier_processed`'s setter record:823 | Rewrite the clause to the §19 ruling (or delete it) and point at §6.5/parent W-row, as `:528` already does. |
| `BLK-03` | HIGH | `:385` | Second live occurrence of the same superseded statement: "**and** `visibility` carries the same clause … the flag's producer is `[g-10]` (ADR 0043 names `barrier_processed` but not its setter)" — inside §3.6's publication-table bullet, i.e. the family's interface home. | ADR §19 `g-10` | Same edit; one supersession note ("§19 closed the setter; producer = the parent's head walk") instead of an open flag. |
| `BLK-04` | HIGH | `:584` | §7 sweep (f)'s re-measured status asserts the opposite of §18/§19: "**`g-7`, `g-9`, `g-10`, `g-13` remain open** — each is an id whose *mechanism home is another spec*", in the same breath as "the unregistered-id count is 0 and **the pass condition is met for the first time**", and while `:213`/`:286`/`:528` in this very file state `g-9`/`g-7`/`g-10` as RULED. The grill fixlog's "Not applied" row is the source of this pre-§18/§19 text. | ADR §18 (`g-9`), §19 (`g-7`, `g-10`), §17 (`g-13`) | Re-measure (f): all four ids are ruled and tombstoned; state that the Block carries **zero** open flags, which is what the ADR Status line claims for the set. |
| `BLK-05` | MEDIUM | `:581` (and `:682`) | §7 (c)'s "Residual" is a false live-text claim about two sibling files: "the sub-block strike notes at **RAW:34/RAR:32** still say 'its row is not yet in Block §2's width table' and are stale as of this pass". At HEAD those lines are **blank**; the notes moved to `RAW:37`/`RAR:35` and now read "**that row NOW EXISTS in Block §2's width table** … The former … note is STALE and is struck". The same row's `StoreSetCL:29` citation is also off by one (the widths line is `StoreSetCL:30`). | ADR §14 MC-18/BLK-03; `fixlog_2026-10-06-grill-block.md` | Delete the residual (or restate as "closed by the RAW/RAR passes") and refresh the three line citations. |
| `BLK-06` | MEDIUM | `:262–288` (§3.1 census) vs `:298`, `:602` | The interface census omits **`snoop_inv`**, a v1-frozen **in** port: §3.2 says "`snoop_inv(addr, is_resp)` keeps the v1 call surface but its semantics are replaced", §3.1's `snoop_resp` row is defined as "same-cycle ack of `snoop_inv`", and §8:602 claims "every §3.1 port maps 1:1 (unchanged signature); **E1 re-semantics `snoop_inv`**" — a port the table never lists. `:269` establishes that a missing census row is the defect class ("this row was missing from the census… the whole response path was unrouted"). The `insert_load`/`insert_store` rows likewise show no `VecLSQUop` argument although §3.5(a):310 puts it there. | Block `:269` (the census rule it applies to itself); ADR 0043 §3.2/E1 | Add the `snoop_inv` row (in, CalleeIfcCL, `(addr, is_resp)`, routed to RAR, 1/cycle + same-cycle `snoop_resp`) and mark the vector payload on the two insert rows. |
| `BLK-07` | MEDIUM | `:582` | Sweep (d)'s "corrected" provenance measurements are wrong at HEAD: `"bank map"` is stated as "**44** across **ten files** (Block 8, LoadUnit 15, MergeBuffer 6, PSQ 3, VectorLSQ 3, LRQ 2, parent 1, TestbenchInjection 1, StoreUnit 1)" — the breakdown sums to **40**, only **nine** files carry the term, and the per-file split is wrong in four entries (Block 9, MergeBuffer 7, LRQ 1, TestbenchInjection 4; total lines 44). `LqIdxW` is stated as "**4** set-wide (Block:130/581/585 + `VirtualLoadQueue:188`)" — measured **7 occurrences in 3 files** (Block `:137/:582/:677/:684`, `StoreSetCL:30`, `VirtualLoadQueue:192`; VLQ:188 is a different line). `st_addr_ready_ptr` is stated as "all **7** surviving tokens … (StoreSetCL:119/159/174/175, **Block:519**)" — measured 8 tokens in 2 files, at `StoreSetCL:123/166/182/183` and `Block:582`; **Block:519 is a blank line**. | Block §7 sweep (d)/(c) ("measured status"); brief §1.5/§3.7 (adversarial on positive claims) | Re-run the three counts and re-cite; the "zero live normative uses" *conclusion* survives, the numbers and pointers do not. |
| `BLK-08` | MEDIUM | `:532` vs `:620` | §8 cites "§6.6 (the squash flow)" as the Block home of ADR §15 R1's cancel-return, but §6.6 narrates the squash without it: it lists the LRQ/ORB/PSQ entry effects and "`PSQ clears addrValid/dataValid/has_exception`" and never mentions the credit the cancel returns — while §2.6:235 counts "the cancel increment" as one of the four mutators and §0:39 says its AMOUNT is PSQ-computed. The flow an implementer reads for cancel behavior is the only place the mutator is missing. | ADR §14 G-10 + §15 R1; ADR §12 R2 ("the cancel increment rides the parent's existing PSQ squash-fan-out row") | Add the step to §6.6: on `redirect_clean(tid, boundary_vsq_id)` the PSQ adds the outstanding credit (whole `nsLsElem` for not-yet-STA'd, `+1`/entry for STA'd — never a re-release of the STA delta). |
| `BLK-09` | MEDIUM | `:63` (I1 *Check*), `:345` (§3.5(a) #2), `:51` | No admission term covers the VectorLSQ `uops[]` table. I1's check is `VSQ-free ∧ (credits ≥ nsLsElem ∨ NSQ-slot-free)`, §3.5(a) #2 adds `mb_free_count`, and §2.2:171 bounds the record table at `VecUopEntries = 8` — but nothing states the accept-edge behavior when the table is full, although `:239` says a store record lives until STA ∧ STD-delivery and warns that 8 stale records "wedge vector-load dispatch". The parent's §3.1 #2 conjunction carries the same four terms and no `uops[]` term, so the omission is set-wide. | ADR 0043 §2 (B-10: "the VectorLSQ uop table is bounded by a Block §2 parameter with admission folded into the W1 reservation echo") | State the term in I1's conjunction (`∧ uops-table-free`, or an explicit hard raise) and name the owner; or state why the accept/STA pacing provably bounds it below 8. |
| `BLK-10` | MEDIUM | `:646` vs `:496`, `:381` | §8's census claims `g-P5` "land[s]" at "§6.2 step 6/§3.6", but `uop_drained` occurs **0 times in this file** and §6.2 step 6 states FREE only as a condition ("the VSQ entry **frees** at its separate condition — whole cflow link list drained ∧ freed"), not as ADR §16's ruled **event edge** ("An event edge (not a combinational read) — it matches R4's 'FREE is a distinct event'"). The parent carries W20 and the VSQ consumes it (`VSQ:48`, `VSQ:84`), so the Block — the family's vocabulary + flows authority — is the one file whose narration still reads as a scan. | ADR §16 `g-P5`; ADR §14 G-3 AMENDMENT | Name the edge in §6.2 step 6 and in §3.6's settled-escape bullet ("the PSQ's drain pop fires `uop_drained(tid, vsq_id)` on parent W20; that edge *is* the settling event"). |
| `BLK-11` | MEDIUM | `:147`, `:148`, `:553` | The `uopNum` row derives the `{1,2,4,8}` **clamp** — the stated basis for `uopNum_max = 8`, hence `VStdEntries`, `VecUopEntries` and the `MergeBufferSize ≥ 8` floor — from "`UopNumDecoder`/`UopNumSegDecoder` … re-encode[s] into the same `{1,2,4,8}` … the field clamps". The cited source (`xiangshan-lsq-spec.md` §4.3.1:165, 170) says the split is done by `UopInfoField.genUopSeqImpl`, that `UopNumModule.scala`'s decoders are **未接入流水线** (not wired into the pipeline), and that over-cap (`maxSplitUopNum = 8`, `uopNumWidth = 3`) is judged an **illegal instruction** — a reject, not a clamp. `:148` therefore asserts "Valid **because** the `uopNum` row carries the clamp", and §7:553 asks a test to assert "the clamp is total". | ADR 0043 §1 ("up-to-`uopNum` uops … per XS §4.3.1"); XS spec §4.3.1 | Rest the ceiling on what the source states (a 3-bit `uopNum` field capped at 8, over-cap = illegal instruction at decode) and re-word §7:553's assertion as "no legal encoding yields > 8 uops (else illegal)"; the value 8 needs no change. |
| `BLK-12` | LOW | `:231`, `:568` | The machine-checkable constraint is written `LFSTEntries == 2^SSIDW`, but §2's width table declares the symbol as `SSID` (`:128`) and never defines `SSIDW`; §2.2:173 states the same rule as "must equal `2^SSID`" and §7:568 as "`SSID` width `== log2(LFSTEntries)`". `StoreSetCL:30` copies the `SSIDW` form citing "Block §2.6", so the vocabulary authority propagates an undefined identifier into a swept constraint. | Block `:113` ("single source of every constant"); ADR §17 `g-22` | Use `2^SSID` (or add an `SSIDW` row and say which is the width of which); then align StoreSetCL in its pass. |
| `BLK-13` | LOW | `:48`, `:687`, `:46` | Three section pointers into the PSQ do not resolve at HEAD: `:48` and `:687` both put the `st_addr_ready` barrier clause at "**PSQ §3.1a**", but the PSQ has no §3.1a (its frontiers are §3.8, `PSQ:201`/`:205`, where the clause is carried verbatim); `:46` says "`PsIdxW`/`OrbIdxW` … **PSQ §2** defines those widths", but they appear in the PSQ's §1 width line (`PSQ:33`), not in §2 Internal State. | Block §7 sweep (e)/(g) (its own citation-integrity obligations); ADR §14 G-3 | Point at PSQ §3.8 and PSQ §1; add a §-pointer check to sweep (g), which today only checks file targets (verified: 38/38 resolve). |
| `BLK-14` | LOW | `:13` vs `:280` | The preamble bounds the frozen-surface changes: "keeping the v1 external interface frozen except for the approved extensions **E1–E4 (§3.2–§3.5)**", but §3.1 introduces and applies **E5** ("E5 (ADR §14 G-2, the 5th frozen-port extension)") and §3.4/§5.3/§7 cite it as E5; there is no §3.x heading for it. ADR §19 also names **Block §2.3** as `g-7`'s home while the ruled quantity sits only in §3.1's `bc_contribution` row (`:286`) — §2.3 has no `bc_free_sq_entries` row (and the §19 fixlog repeats the §2.3 claim). | ADR §14 G-2 ("approve the **5th** frozen-port extension"); ADR §19 `g-7` | Write "E1–E5" at `:13` and give E5 a heading or a §3.4 alias; either move the ruled `bc_free_sq_entries` formula to §2.3's ports table or correct the ADR-side home note in the next status pass. |
| `BLK-15` | LOW | `:215` | The L10 note keeps a stale sibling claim as a residual: "**Residual flag:** VectorLSQ's §8 #6 still labels this 'ruling pending'; that label is stale". At HEAD `VectorLSQ:231` reads "**[L10 — CLOSED: the `+1` is struck.]**" and no file in the set contains "ruling pending" except this Block sentence describing it. | ADR §18 (`accept_vec_uop` naming convention) | Drop the residual sentence (the convention note is the ruling's home). |
| `BLK-16` | EDITORIAL | `:135` vs `:275`, `:280` | The `is_frag1` note asserts the D-Cache copies of the bit are untouched because they are "**live on the load path**", but the same census lists `is_frag1` on the **store** rows — `StoreDCacheResp(idx, is_frag1, fault)` (`:275`) and `StoreToDCacheReq(…, is_frag1, memory_type)` (`:280`) — and no text states what the store path now presents there (the §7 `g-frag1` obligation, `:572`, asserts only the `translate_req` tag). | ADR §15 R4 (the store has no fragment concept); ADR §16 `g-frag1` | Extend §7's obligation to the store D-Cache request/response (`is_frag1 = 0` on every store beat), or scope the parenthetical to "the load rows of §3.1". |

**Counts:** BLOCKER 1 · HIGH 3 · MEDIUM 8 · LOW 3 · EDITORIAL 1 (16).

## Supersession grep audit

Retired terms re-grepped across **all 15** specs; classified for the Block file (the family under review).

| Retired term | Hits in family | Classification | File:line |
|---|---|---|---|
| `UnalignQueue` | 12 | supersession note / struck-row text — **no live use** | `:56`, `:87`, `:105`, `:306`, `:413`, `:546`, `:562`, `:623`, `:661`, `:683`, `:686`, `:704` |
| `uq_pending` / `xhold` | 3 / 4 | note only (`:56`, `:661`, `:686`, `:704`) | — |
| `paddr2` / `memory_type2` | 3 / 4 | note only (`:56`, `:306`, `:661`) | — |
| `ByteMaskW` | 1 | `~~ByteMaskW~~` SUPERSEDED row | `:154` |
| `vec_inactive` (born- convention) | 2 | notes (`:63`, `:661`) | — |
| `st_data_ready_vec` | 3 | RETIRED note + dead-name warning; correctly distinguished from the live `data_ready` | `:386`, `:582`, `:661` |
| `numLsElem` as a live count | 3 | `~~…~~` + `[SUPERSEDED]` + the "XS's `numLsElem` repurposed" gloss | `:11`, `:19`, `:37` |
| `set_can_wb_range` | 0 | clean (only `set_can_wb`) | — |
| `promoted(` as a predicate | 0 live | only the §8 G-8 delta row naming the deleted term | `:700` |
| `reg_offset` | 2 | "retired — B-5" notes | `:32`, `:338` |
| `flowNum` as a runtime count | 7 | all the **static** function (= `nsLsElem`); different, still-valid referent | `:19`, `:37`, `:77`, `:344` |
| `is_fence_store` dual-class | 1 | the frozen v1 `insert_store` argument list, **not** the dual-class encoding; `:293` states no `fence_store` bit is produced — see BLK-15-adjacent nit (unflagged vestigial, unlike `predicated`) | `:265` |
| `tlb_miss` RAW payload field | 0 | clean | — |
| `LRQSize == VLQSize` tie | 4 | all supersession rows/notes | `:74`, `:163`, `:241`, `:661` |
| `rar_reg` / `sc_released` / `non_spec_release` / `possible_load_violation` | 0 / 0 / 0 / 2 | last = ADR 0016 retirement note | `:10`, `:298` |
| `reqNum` | 4 | `~~reqNum~~` SUPERSEDED + "carry no `reqNum` skew" + struck list | `:60`, `:79`, `:623`, `:661` |
| `lsqIdxStart`/`lsqIdxEnd` | 2 | supersession notes | `:61`, `:341` |
| "parked uop holds its entry" (visibility) | 1 | `:487` — the **fault/park** case (still-valid referent), not the struck visibility park | `:487` |
| role-6b load park | 8 | every occurrence is a "STRUCK / replaced" note or the D-Cache-wait park (`:657`, `:661`) | `:80`, `:387`, `:412`, `:514`, `:559` |
| `[g-20]` VSQ-computes form | 2 | `:620` records the §15 R1 **override** ("supersedes G-10's 'the VSQ computes'"); no live VSQ-computes text | `:620`, `:704` |
| `W6` (nonexistent cited row) | 0 | clean | — |
| `sq_phys_idx` as a PSQ/ORB entry id | 0 | all uses are the VSQ id, each with the `ps_idx`/`orb_idx` disclaimer | `:46`, `:292`, `:376`, `:508`, `:669` |
| `st_addr_ready_ptr` | 1 line | mention inside sweep (d)'s own audit text (a strike note, not a spelling) — see BLK-07 for the count error | `:582` |
| `LqIdxW` / `"bank map"` | 2 lines / 9 lines | **live deprecated spellings in this file's own audit rows**; the L4 sweep's acceptance test is not met by Block either | `:137`, `:582`, `:677`, `:684` |
| Near-miss spellings (`Unalign`, `unalign_queue`, `uq`, `data_valid`, `check_complete`) | — | `unalign` occurs only inside "vector unaligned raises" prose (a still-valid referent); no `unalign_queue`/`uq_` residue; `data_valid` 0 hits | `:87`, `:105` |

## Prior-review findings: fixed or not

`lsqv2-comprehensive-review-2026-10-06/01_block.md` (BLK-01…07) + the Block-side rows of
`00_MAINAGENT_REVIEW.md` (MC-*).

| Prior finding ID | Claimed fixed by | Still live at HEAD? | Evidence |
|---|---|---|---|
| BLK-01 (I17 single-frontier operand for `C_SMF`/AMO-DRAIN) | `62797e0b89` (ADR §14 G-8/§15) | **Fixed** | `:79` now splits per gate: `C_MA`→`st_addr_ready`, `C_ST`→`drain`, `C_SMF`→`drain ∨ visibility`, `C_RAW`→`visibility`, `C_FF`→`data_ready`; restated at `:379` |
| BLK-02 (`is_before`/`is_not_before` defined nowhere) | `62797e0b89` + ADR §14 MC-11 | **Fixed but new defect** | The row exists at `:57` — and its formula is inverted (this report's **BLK-01**) |
| BLK-03 (`RarIdxW`/`RawIdxW`/`ROBIdxW`/`SSID` unhomed; (c) unmeetable) | `62797e0b89` (width rows) | **Fixed** | rows at `:125`–`:128`; `ROBIdxW`/`SSID` declared not-LSQv2-owned; the "Residual" it left behind is now itself stale (**BLK-05**) |
| BLK-04 (sweep (c)/(d) measured counts stale) | `0443565e1c` (grill pass) | **Partially — still live** | the restated numbers are wrong again: `:582` (**BLK-07**) |
| BLK-05 (`hasException` sole divergence) | `62797e0b89` | **Fixed** | `grep hasException` = 1 hit set-wide, at `:681` (the struck-row record naming it); no live use |
| BLK-06 (barrier clause on two different frontiers) | `62797e0b89`/`0443565e1c` (ADR §10 companions 2+3) | **Fixed** | `:48`, `:80`, `:385`, `:528` now state "one predicate on two frontiers"; parent `:149`/`:151` and PSQ `:205` agree |
| BLK-07 (`SsIdxW` dead / `SSID` unhomed) | `0443565e1c` | **Fixed** | `:128` adds the `SSID` row and calls out BLK-07; `SsIdxW` = 0 occurrences set-wide |
| MC-4 (frontier names diverge; "one Block §0 row fixing the canonical symbols") | `62797e0b89` | **Fixed** | `:45` (fact spellings) + `:48`/`:582` (five frontier symbols + near-miss exclusions) |
| MC-5 (`Block §1.2` dead citation) | family passes | **Fixed** | `VectorLSQ:231` now cites §2.3 and records the fix as "MC-5 FIX" |
| MC-7b (beats-per-cflow unstated) | `62797e0b89` | **Fixed** | `:33` "**One dcache beat per cflow**"; `:280` one call per cflow; §7:557 asserts the call count |
| MC-7c (`data`/`bank_map` untyped) | `62797e0b89` | **Fixed** | `:280` types both (`VLENB`-wide beat + per-byte bank-address map); `:151`/`:153` |
| MC-9 (no test for the split law) | `62797e0b89` | **Fixed** | `:546` states the multiplicity equality + three adversarial cases + the `psLsElem ≤ nsLsElem` assert |
| MC-12 (G-12's table owned by no file) | `62797e0b89` (ADR §14 amendment) | **Fixed** | `:383` names the parent's table; parent `:74`/`:75`/`:81` (W18a/W18b/W21) + `state_pending_lq` |
| MC-13 (G-1's fire unformable) | ADR §14 G-1 amendment + §18 | **Fixed (Block side)** | `:408`, `:521`, `:694` carry the re-keyed three-site rule; RAW/PSQ carry the mechanism |
| MC-14 (`[g-20]` composition unimplementable) | `edcbfe4d96` (ADR §15 R1) | **Fixed** | `:39`, `:235`, `:620` — PSQ computes, payload stays `(tid, boundary_vsq_id)`; the flow-side gap is BLK-08 |
| MC-17 (15 test plans required, 0 exist) | `0443565e1c` (ADR §17 `g-testplan`) | **Fixed as a stated deferral** | `:421`; `docs/block_testplan/` still holds only BAC/BPredUnit/Fetch/FTQ (verified) |
| MC-18 / MC-19 (§2 rows missing; sweep (c) unmeetable) | `62797e0b89` | **Fixed**, with residual text stale | rows added; `(c)`'s residual is **BLK-05**, its "0 live local definitions" claim is **BLK-07**-adjacent (PSQ:33 restates `PsIdxW = ceil(log2(PSQSize))`, `OrbIdxW = …`, `BytePresentW = 64`; VSQ:30 restates `VsIdxW = …` with no "per Block §2" attribution) |
| Prior report's "no live stale text in the Block spec" | `01_block.md` §Verdict.2 | **Overturned for §18/§19 text** | `:48`, `:385`, `:584` (**BLK-02/03/04**) — the prior review predated §18/§19 |

## Cross-family claims this family makes about another family's spec

| Claim (file:line) | About | True at HEAD? | Evidence |
|---|---|---|---|
| `Block:581` "the sub-block strike notes at **RAW:34/RAR:32 still say** 'its row is not yet in Block §2's width table'" | RAW / RAR | **No — false** | `RAW:34`/`RAR:32` are blank lines; the notes at `RAW:37`/`RAR:35` read "that row **NOW EXISTS** in Block §2's width table … The former … note is STALE and is struck" |
| `Block:215` "VectorLSQ's §8 #6 **still labels this** 'ruling pending'" | VectorLSQ §8 | **No — false** | `VectorLSQ:231` = "**[L10 — CLOSED: the `+1` is struck.]**"; `grep 'ruling pending'` in all 15 specs hits only this Block sentence |
| `Block:646` "`g-P5` … the PSQ's drained fact routes to the VSQ on a new parent W-row — the missing carrier the G-3 settled escape needed, **§6.2 step 6/§3.6**" | parent / VSQ / PSQ + its own §6.2 | **No — the Block site does not carry it** | `uop_drained` = 0 hits in Block; the edge lives at parent `:78` (W20), VSQ `:48`/`:84`/`:198`, PSQ `:175` |
| `Block:627` (R3 AMENDMENT row) "This spec states the *need*, not the carrier — **the VLQ-export-vs-pending-table choice is flagged**" | its own §3.5(a)/§3.6 | **No — self-contradictory** | `:364` says "H10/PT-H10 — the LOAD-side bridge: **CLOSED by ADR §16 `g-L15`**… the ruling picked **the port payload**"; `:383` repeats the supersession; `:637` records H10 as "(**closed**, the carrier chosen)" |
| `Block:48`, `:687` "PSQ **§3.1a**" carries the `st_addr_ready` barrier clause | PSQ section map | **No — dead section pointer** | PSQ headings are 3.0–3.8 with no 3.1a; the clause is at `PSQ:205` under **§3.8** |
| `Block:46` "`PsIdxW`/`OrbIdxW` — **PSQ §2** defines those widths" | PSQ §2 | **No** | they appear in the PSQ's §1 width line `PSQ:33`; `PSQ §2` (64–107) contains neither token |
| `Block:286` "`bc_free_sq_entries[tid] = min(VSQ-free, floor(free_credits / 2))` (**RULED, ADR §19 `g-7`**)" | parent §3.4 + Rename's gate | **Yes** | parent `:143` fills the same expression; ADR §19's contract (early-indication, `== 0 ⟺ rdy() refuses a scalar store`) is restated verbatim |
| `Block:48`/`:385` "the parent's `st_addr_ready_frontier` row carries the barrier clause verbatim" | parent §3.4 | **Yes** | parent `:149` "Holds at a barrier VSQ entry until `barrier_processed`"; parent `:150` adds it to `drain`, `:151` to `visibility` — Block's two-frontier reading matches |
| `Block:359`/`:364` "**LoadUnit §1.1** already lists `mb_index` on this port" (`execute_vec_load`) | LoadUnit §1.1 | **Yes** | `LoadUnit:59` payload includes `mb_index` and `lq_idx`; `LoadUnit:107` keys `state_coalesce` on `(entry_id, uop_idx)` |
| `Block:344` #1 "`nsLsElem == flowNum(uop)` per the **VectorLSQ spec §2** formula", incl. `UNIT_STRIDE_WHOLE = VLENB/8` with `EEW = 64` REQUIRED | VectorLSQ §2/§3.4 | **Yes** | `VectorLSQ:78` "the whole-chunk uop — `VLENB/8` flows of 8 B each" "**requires `EEW = 64` (VEC-1 fix)**"; `:146` "whole-chunk is load-only, and is `EEW = 64`" |
| `Block:562` (R4 obligation) "**no UnalignQueue exists** — `grep UnalignQueue` in live code = 0" | the `.py` tree | **Not checked (out of scope)** — no CL code was read in this review; the *spec-side* half is verified (`uq`/`xhold` = note-only in all 15 specs) | — |
| `Block:681`/`:684` set-wide counts (`has_exception` siblings, `LqIdxW` = 4, `"bank map"` = 44) | 9 sibling files | **No** — see BLK-07 | measured: `hasException` 1 ✓; `LqIdxW` 7 occurrences in 3 files; `"bank map"` 44 lines across **9** files, per-file split wrong in 4 entries |

## Items checked and found clean

- **§0–§9 structure** 10 H2 / 34 H2+H3, **CRLF = 0**, 720 lines — the grill fixlog's hygiene claims all hold.
- **§7 sweep (g) dead links**: 38 unique `*.md` targets, **all resolve**.
- **Every ADR-fixed number** (§Verdict 5 list) matches the ruled value at every Block occurrence — including
  the `reqNum` row `:60` and I1 `:63`, which both carry **scalar store = 2**, so the class of stale number the
  ADR Status line confesses for the parent does **not** occur here. `bc_free_sq_entries`'s `/2` is consistent
  with `nsLsElem = 2` (`:286`).
- **Shared-name contract**: `uop_id` = `(entry_id, uop_idx)` at all 8 definitional sites (`:24`, `:34`, `:41`,
  `:268`, `:346`, `:362`, `:668`, `:678`); `grep 'uop_id := (rob_idx'` = 0; the architectural
  `(rob_idx, uopIdx)` pair is always labelled as the *ports'* identity with the `*_id_of()` bridge named;
  `sq_phys_idx` ≡ VSQ id at `:36`, `:46`, `:292`, `:376`, `:508`; `sq_snap` pre-own-reserve at `:47`, `:502`.
- **Frontier count** is stated as **five** consistently (`:48`, `:79`, `:236`, `:378`, `:582`, `:556`); the
  ordinals ("fourth" for `retire_ready`, "FIFTH" for `data_ready`) are used correctly; `data_ready` vs
  `dataValid` vs the retired `st_data_ready_vec` are explicitly disambiguated (`:386`, `:582`) and match
  CONTEXT's `data_ready_frontier` record and parent `:153`.
- **§12 R2 / §15 R1 credit axis**: one storage site, no parent FF, four mutators named consistently at `:39`,
  `:167`, `:235`; `PSQCredits` arithmetic checks at both configs (80 ≥ 16 parity, 20 ≥ 16 scaled).
- **§13 R5 / I18 liveness argument**: the ORB-no-drain + promote-oldest monotonicity chain is stated with its
  base case (`:80`, `:494`, `:523`), and the G-3 settled escape is carried consistently at `:48`, `:236`,
  `:381`, `:496`, `:524`, `:556`.
- **§6.3 AMO-DRAIN non-deadlock proof**: both preconditions stated (`:503`–`:506`), `pair_vsq_ref`/I16 kept as
  the general rule per §12 R1's last sentence.
- **§5 memoryType**: 5-value encoding, derived predicates (`isCacheable = ¬bit0 ∧ ¬bit1`) and the `classify()`
  pseudocode are mutually consistent, incl. the PMA-non-cacheable → `memoryPbmtIo` case; §5.3's slice table
  assigns each owner.
- **StoreSet provenance values** spot-checked in-tree: `pymtl3/o3/params.py:125 = store_set_clear_period
  250000` ✓; `LFSTSize = 64 ⇒ SSID 6 bits` ✓ and `LFSTEntries == 2^SSID` numerically ✓ (only the symbol name
  is wrong — BLK-12).
- **§4 sub-block map**: 14 rows = exactly the 14 sibling `LSQv2_*` files on disk; `:13`'s "14 sub-block /
  injection specs" claim verified.

---

# Addendum — independent second pass over the same file (same review batch)

**Why this section exists.** I was assigned this path and the Block file by the same brief. When I came
to write my report, a complete 237-line report by a *different* reviewer was already here. I did **not**
overwrite it (it is the stronger report on nine of its sixteen findings, several of which I did not
reach). Instead this addendum records (A) my **independent re-derivation** of its load-bearing findings,
(B) the **new defects** my brief's hunt list required and this report does not carry, and (C) two
**corrections to this file's own "Items checked and found clean" list**, which the main agent relies on to
avoid redoing work. The skeleton above is satisfied; nothing here replaces it.

**Method (independent of the report above):** `LSQv2_Block_Spec.md` read in full (721 lines, 10 H2 /
34 H2+H3, CRLF = 0); ADR 0043 §1–§19 read in full; ADR 0042's "HW shape" (`:81–82`, `:120`); every
`sibling §N` pointer cited by Block resolved against the sibling's own heading set; the retired-term list
and the ADR-fixed number list re-grepped; `S…`/`B…` counts taken twice, once as lines and once as tokens.

## A. Independently re-derived — corroboration (no change to the findings above)

| This file's ID | My independent result | What I checked |
|---|---|---|
| **BLK-01** (BLOCKER — the `is_before` formula is inverted) | **Confirmed, and it is the report's most important finding.** I derived it before reading this report. | `Block:57` states `is_before(a, b) ≡ 0 < ((a − b) mod 2·N) < N` "— `a` is strictly **older** than `b`". Worked with the row's own usage (`N = VSQSize = 8`, frontier = 3, `sq_snap` = 5, i.e. the frontier has **not** reached the snapshot ⇒ the row's prose wants TRUE): `(3−5) mod 16 = 14 ∉ (0,8)` ⇒ **FALSE**. `ADR 0042:82` instantiates the same expression as `0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize` and reads it as "*the store* is the older candidate", i.e. the same mirror. Consumers (`RAW:93` register-while-`is_before`, `RAW:100` release-at-`is_not_before`, `I17`, `I18`) all follow the **prose**, so the formula is the sole outlier — and it is the set's self-declared only definition. |
| BLK-02 / BLK-03 / BLK-04 (`g-7`/`g-9`/`g-10` presented **open** at `:48`, `:385`, `:584`) | Confirmed verbatim | `:48` "The flag's producer is still `[g-10]` — ADR 0043 names `barrier_processed` but not its setter"; `:385` repeats it; `:584` "**`g-7`, `g-9`, `g-10`, `g-13` remain open**" — while `:213`/`:286`/`:528` in the same file state all three RULED. ADR §18/§19 + §17 rule them. |
| BLK-05 (RAW:34/RAR:32 residual) | Confirmed | `RAW:37` / `RAR:35` both read "**that row NOW EXISTS in Block §2's width table** … The former … note is STALE and is struck"; `RAW:34`/`RAR:32` are blank. |
| BLK-07 (the §7 (d) measured counts) | Confirmed — re-measured independently | `"bank map"` = **44 lines / 51 tokens across nine files** (Block 9/10, LoadUnit 15/16, MergeBuffer 7/8, PSQ 3/4, VectorLSQ 3/3, LRQ 1/1, parent 1/1, TestbenchInjection 4/7, StoreUnit 1/1). The row's "**44** across **ten** files" mixes the two units (its parenthetical lists nine files and sums to 40), so both the unit and the file count are wrong. `LqIdxW` = **7 tokens in 3 files** (Block `:137/:582/:677/:684`×2, `StoreSetCL:30`, `VLQ:192`), not "4 (Block:130/581/585 + VLQ:188)". Conclusion (zero **live** deprecated spellings) survives; every number and pointer in the row does not. |
| BLK-10 (`uop_drained` = 0 in Block) | Confirmed | `grep uop_drained LSQv2_Block_Spec.md` = 0; the edge lives at parent `:78` (W20), VSQ `:48`/`:84`. §6.2 step 6 states a *condition*, not ADR §16's ruled **event edge**. |
| BLK-13 (dead `PSQ §3.1a` / `PSQ §2` pointers) | Confirmed | PSQ headings run §3.0–§3.9 (no §3.1a); the `PsIdxW`/`OrbIdxW` widths are on the PSQ's §1 line (`PSQ:33`), not in §2. |
| BLK-15 (VectorLSQ §8 #6 stale residual) | Confirmed | `VectorLSQ:231` = "**[L10 — CLOSED: the `+1` is struck.]**"; `grep 'ruling pending'` set-wide hits only the Block sentence that describes it. |
| Five-frontier counts at `:48`, `:79`, `:236`, `:378`, `:556`, `:582`; `data_ready` vs `dataValid` vs `st_data_ready_vec` | Confirmed five and correctly disambiguated | — |
| The ADR Status line's four self-confessed defect classes | No recurrence in Block | No stale `nsLsElem` (scalar = 2 at `:37`, `:60`, `:63`); no `rar_reg`; no `credit_return` field; `W6a`/`W6b` both exist as parent rows. |

**My severity agreement:** BLK-01 (BLOCKER) and BLK-02/03/04 (HIGH) are correctly graded. BLK-04 is arguably
**BLOCKER-adjacent** rather than HIGH — it is the file's own *acceptance assertion* for the flag census
declaring four ruled ids open, in the file the other fourteen cite for vocabulary; I would not downgrade
the report's grading, only note that a reader who trusts §7 (f) will re-open four closed ids.

## B. New findings (not in the table above)

| ID | Sev | File:line | Finding | Authority ref | Recommended resolution |
|---|---|---|---|---|---|
| `BLK-17` | LOW | `block_spec_cl/LSQv2_Block_Spec.md:49` | **A stale frontier count word survives in the §0 vocabulary row — the exact class the grill pass swept.** The `R1-amended (store retire ⇒ the load-side hold)` row reads "Its facts are published by the parent as the **fourth frontier `retire_ready`** … so the walk reads a published prefix pointer and ANDs its own `executed` conjunct, **exactly as the other three frontiers are consumed**". Since ADR §16 `g-L11` added the **fifth** frontier, the others number **four**; "the other three" is the pre-`g-L11` remainder and contradicts `:48` (the frontier row, same table) which states **five**. The ordinal "fourth" is itself correct (`retire_ready` is 4th, `data_ready` 5th) — only the count word is stale. | ADR §14 G-3 (the 4th) + §16 `g-L11` (the 5th); analogous to `:380` ("for the other four") which is correct | Change to "exactly as the other **four** frontiers are consumed". Also confirms `:380` and `:48` as the correct phrasings to copy. |
| `BLK-18` | EDITORIAL | `:128` | The `SSID` row's closure note retains the set's only `SsIdxW` token — "the pairing row BLK-07 asked for in place of the (non-existent) `SsIdxW` definition it reported". `grep -o SsIdxW` set-wide = **1**, here. Sweep (c)'s pass condition is "the set of *declared* `IdxW` symbols equals the set of *used* ones"; a symbol the file itself calls non-existent is a token a mechanical join will match, and StoreSetCL `:30`'s "the deprecated `LqIdxW` spelling means Block §2's `LQIdxW`" shows the family already carries this convention. | Block `:113`/`:581` (its own width-home assertion) | Either write the mention as `~~SsIdxW~~` (the treatment the file uses for every other retired symbol, e.g. `:61`, `:154`) or drop the parenthetical. No mechanism change. |

**Net effect on the report's counts:** BLOCKER 1 · HIGH 3 · MEDIUM 8 · LOW 4 · EDITORIAL 2 (18).

## C. Corrections to this file's own "Items checked and found clean"

The main agent is told to trust that list so it "does not redo the work", so its two false entries matter:

1. **"Frontier count is stated as five consistently … the ordinals … are used correctly" — false at `:49`**
   (see `BLK-17`). The six sites it names (`:48`, `:79`, `:236`, `:378`, `:582`, `:556`) are indeed
   consistent; `:49` is the seventh site and is not.
2. **"`SsIdxW` = 0 occurrences set-wide" — false; it is 1** (see `BLK-18`). The conclusion ("no live
   definition") is right; the measurement is not.

Everything else in that list that I spot-checked held: §7 (g)'s 38 unique `*.md` targets all resolve;
the ADR-fixed number sweep is clean in Block; the shared-name contract (`uop_id` = `(entry_id, uop_idx)`
at all definitional sites, `sq_phys_idx` ≡ VSQ id, `sq_snap` pre-own-reserve); §2.2/§2.4's config
arithmetic; §6.3's two stated preconditions; §5's classifier and derived predicates; `hasException` = 1
mention set-wide (the strike record).

## D. The hunts my brief assigned that resolve **clean** (so the main agent need not re-run them)

- **`W6` bare** — the brief's premise is "cited 4 times set-wide … decide whether each Block-side use is
  legitimate shorthand or stale". Measured: **4 bare `W6` tokens on 3 lines in 2 files, and 0 in Block** —
  LRQ `:28`×2 (both, in the sentence recording that the W-table now carries `W6a`, i.e. the split record)
  and parent `:60` (W6a's own row, quoting the retired note) + `:250` (the delta note "W6 SPLIT"). Every
  use is a legitimate "W6 = the split pair" shorthand or the record of the split. **No Block-side use
  exists, so nothing to fix in this family.**
- **I19's ring-distance bound vs the older "free rule" derivation** — correct: the free-rule form appears
  only as an explicitly-labelled *necessary-but-NOT-sufficient* claim (`:81` I19, `:496` §6.2 step 6,
  `:626` §8), with the sufficient condition (`span < VSQSize/2`) and the hard assert named. Matches
  `VSQ §3.3b:146–148`. No finding.
- **`is_before`/`is_not_before` "defined nowhere" (MC-11)** — IS now defined (`:57`), as the brief
  anticipated; the definition is defective for other reasons (`BLK-01`), which is the same conclusion the
  report above reaches. No separate finding.
- **§8 struck-row table** — every row names a real, now-struck predecessor; no row cites a mechanism that
  is still live. No finding.
