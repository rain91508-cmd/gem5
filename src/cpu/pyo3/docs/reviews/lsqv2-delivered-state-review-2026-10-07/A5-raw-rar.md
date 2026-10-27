# A5 — the violation detectors (RAW, RAR) and the support queue (LQSupport)

**Scope reviewed.** ADR 0043 §1 (call-shape), §4 (uniform key + intra-uop guard), §10 (AMO-DRAIN), §11 (violation register), §12 R1/R2, §13 R5, §14 G-1 (+ AMENDMENT), G-4, G-5, G-6, F1-B/[g-22], §15 R1, §16 g-1/g-P6, §17 g-11/g-L13, §18 g-store-pc-carrier, §20 M1 + the `W4a`/`W4b` reconciliation + the `nuke_out` re-key — homes in `LSQv2_LoadQueueRAW_SubBlock_Spec.md` (217), `LSQv2_LoadQueueRAR_SubBlock_Spec.md` (192), `LSQv2_LQSupport_SubBlock_Spec.md` (164); cross-checked against `LSQv2_Block_Spec.md`, `LSQv2_PhysicalStoreQueue_SubBlock_Spec.md`, `LSQv2_LSQParentCL_SubBlock_Spec.md`, `LSQv2_StoreUnit_SubBlock_Spec.md`, `LSQv2_LoadUnit_SubBlock_Spec.md`, `LSQv2_VirtualStoreQueue_SubBlock_Spec.md`, `LSQv2_LoadQueueReplay_SubBlock_Spec.md`.

**Method.** Read the ADR sections end to end (§1–§20, with §14/§20 read in full), extracted 29 normative requirements, then read each named home with `awk '/^## 3\./,/^## 4\./'` / `sed -n` windows (the lines are up to 3.3 KB), plus `grep -n` sweeps of the whole 15-file set for: `tlb_miss`, `rar_reg`, `pair_vsq_ref`/`vsq_ref`, `sc_released`/`non_spec_release`, `store_vsq_id`/`store_rob_idx`/`store_pc`, `raw_check_complete`/`sta_done`, `sticky`/`re-promot`/`re-fire`, `free_width`/`num_write`, `data_valid`/`is_nc_or_device`, `ld_wb_ptr`, `store_addr_writeback`, `W4a`/`W4b`. Every verdict below is read from live text; struck/tombstoned sentences were treated as history, not evidence.

---

## 1. Verdict tally

| Verdict | Count |
|---|---|
| APPLIED | 23 |
| PARTIAL | 3 |
| MISSING | 0 |
| CONTRADICTED | 2 |
| OVERCLAIM | 1 |
| N/A | 0 |
| **Total requirements** | **29** |

Unanticipated findings (brief step 4): **2 at S1, 6 at S2, 5 at S3** (some coincide with the PARTIAL/CONTRADICTED rows above; the full S1/S2/S3 list is §2–§4).

---

## 2. S1 findings (an implementer builds the wrong hardware)

### A5-1 RAW §3.4 still names `rob_idx` as *both* the guard and the age key — CONTRADICTED, S1

- **Requirement (ADR §14 G-1 AMENDMENT / MC-13):** the store-side age compare is re-keyed on `vsq_id`, and the intra-uop guard is `vsq_ref ≠ S.vsq_id`; `rob_idx` is retained only as the oldest-select tie-break and the anchor, never as the age or guard operand.
- **Home checked:** `LSQv2_LoadQueueRAW_SubBlock_Spec.md:118` (§3.4, the very section that explains the §20 re-key), against `:110` (P0), `:111` (P1), `:76` (§2 field row).
- **What the text says:** "`store_rob_idx` therefore does not survive on this payload either … it remains in `store_addr_writeback`, where the **guard and age keys use it** (§1.1/§3.3 P0)."
- **Consequence:** an implementer reading §3.4 builds P0 as `is_after(entries[i].rob_idx, S.rob_idx)` and P1's guard on `rob_idx` — the exact unformable compare G-1's amendment exists to kill, because the two PSQ-side fire sites hold no `rob_idx` at all; the TLB-miss path then never detects, and `raw_check_complete`/`visibility` release while a violation is in flight.
- **Suggested fix:** replace "the guard and age keys use it" with the actual read-set (age = `sq_snap` vs `S.vsq_id`; guard = `vsq_ref` vs `S.vsq_id`; `rob_idx` = oldest-select tie-break + `load_rob_idx` only), or delete the clause.

### A5-2 RAR answers ≤ `LoadPorts` queries per call but specifies one query per cycle — MISSING (capacity), S1

- **Requirement (derived from ADR 0043 §6a per-cflow registration + §11's "RAR never drops its own detections" + I5/I6):** every `alloc_and_query` request in a call gets its own `resp[slot].violation`, in the declared N+1 (s3) latency.
- **Home checked:** `LSQv2_LoadQueueRAR_SubBlock_Spec.md:108` (§3.4 Per-cycle bound) vs `:41` (§1.1 payload `reqs ≤ LoadPorts`), `:122` (§4 timing), `:116` (§3.5 "up to `LoadPorts` registrations in one call"), and `LSQv2_LoadQueueRAW_SubBlock_Spec.md:83` (the sibling that *did* solve this problem).
- **What the text says:** "the query evaluates the same `RARSize` entry table in one pass … with **irreducibly one query's worth of work per cycle**."
- **Consequence:** with `LoadPorts = 3` (`Block:205`) three *different* query keys can arrive in the one call, but only one full scan is budgeted — an implementer serializes (and 2 `resp[slot].violation` bits are undriven) or drops two queries, i.e. **missed `flushAfter` = a stale load retires**. The set's own support library declares `num_read = 3` (`LQSupport:59`) for exactly this, and RAW solved the same shape with the H16 `P0Slots` staging array (`RAW:83`); RAR has no analogue.
- **Suggested fix:** restate §3.4's bound as "`≤ LoadPorts` queries per call, `RARSize` entries each, in one cycle (LQSupport §1.2 `num_read = 3`)" — or state the staging that makes one scan correct, and reconcile §4's N+1 latency for reqs 2–3.

---

## 3. S2 findings

### A5-3 RAW §3.3 has no F1-B text, yet §0 cites it — PARTIAL, S2
- **Requirement (ADR §14 F1-B / [g-22]):** RAW §3.3 states once-per-(cflow, epoch), re-fire on re-promotion, and does **not** present sticky-vs-re-fire as an open choice.
- **Home checked:** `RAW:32` cites "`§3.3`'s 're-fired on re-promotion'", against §3.3 (`RAW:106–115`) — `grep -c 'F1-B|re-fired|re-promotion|sticky'` over that range = **0**; and `RAW:21` (§0 G-1) carries only the *deferred*-site "once per (cflow, epoch)".
- **What the text says:** `RAW:150` (test) carries "F1-B's once-per-(cflow, epoch) discipline"; §3.3's live normative body carries neither the rule nor a re-fire requirement.
- **Consequence:** a reader lands on the cited sentence and finds nothing; the RAW-side half of F1-B is unimplemented while every sibling (`PSQ:216`, `PSQ:315`, `VSQ:272`, `Block:639`) carries it. The good news: RAW presents no sticky-vs-re-fire choice anywhere, so the "open choice" half of the ruling is satisfied by silence.
- **Suggested fix:** add the F1-B sentence to `RAW §3.3` (or retarget `RAW:32`'s citation to `PSQ §3.6`).

### A5-4 RAW §7 carries the struck `W4a` attribution — CONTRADICTED, S2
- **Requirement (ADR §20 `W4a`/`W4b` reconciliation):** `W4a` keeps only the DTLB re-issue; **`W4b` owns BOTH PSQ-side RAW fires**; §17's "the PSQ's two RAW-fire port owners are `g-16`'s" is struck.
- **Home checked:** `RAW:209`, against `PSQ:216`/`PSQ:239`, `StoreUnit:82`, `parent:80` (W4b), `parent:58` (W4).
- **What the text says:** "`g-16`/`g-V4-adjacent`/`g-V4` (the two PSQ-side RAW-fire **port attributions** ride **W4a**; the **deferred re-query edge itself** … is the parent's **`W4b`**…)"
- **Consequence:** RAW's own §7 says both PSQ-side fires ride `W4a` — whose declared subject is the DTLB re-issue (`parent:80` says in terms "W4a does NOT own the PSQ's RAW fires") — so a reader following this row wires the fires onto the re-translation row and lands on no callee.
- **Suggested fix:** delete the "port attributions ride **W4a**" clause; keep only "the deferred re-query edge is `W4b`, distinct from `W4` (STA-s1)".

### A5-5 §20 M1's `sta_done` scoping never reaches RAW — PARTIAL, S2
- **Requirement (ADR §20 M1):** the `has_exception`/NC carve-out applies **at or after STA**, not pre-STA; both retire-gate facts carry an explicit `sta_done` conjunct.
- **Home checked:** `RAW:19`, `:65`, `:92`, `:102`, `:148`, `:167` — `grep -c 'sta_done'` over the whole file = **0**. Producer-side is correct: `PSQ:77`, `PSQ:163–167`, `Block:46`, `Block:81`.
- **What the text says:** `RAW:65` defines its key as "the oldest VSQ entry that is neither (PSQ-resident ∧ check-complete) nor drained, plus the barrier clause (**Block I18**)" — I18 does carry `sta_done`, so the *value* is right; but `RAW:19`, `:102`, `:167` restate the condition and the release rule in RAW's own words with no `sta_done`, and no site in RAW scopes the carve-out "at or after STA".
- **Consequence:** `RAW §3.2 #1` is the **release** site — the rule whose pre-STA failure is the unrecoverable-stale-load hole. A reader who implements the frontier's gloss from RAW (§1.4's table cell reads as a definition, not a citation) reproduces M1's predecessor. RAW is not the frontier's producer, so the shipped value is safe, but the file's self-contained definition is not.
- **Suggested fix:** add "`sta_done ∧`" to the four glosses, and one sentence in `§0`'s R5 bullet: "the `has_exception`/NC carve-out applies at or after STA (§20 M1)".

### A5-6 LQSupport's PSQ `alloc_width` reason predates §20 M6 — PARTIAL, S2
- **Requirement (ADR §16 g-1/g-P6, read against §20 M6):** the pacing pair lands at `alloc_width = MaxFlowNum` at Block §2.3, LRQ and LQSupport — and the *reason* must be the post-M6 one.
- **Home checked:** `LQSupport:34`, `:35`, `:117`, `:151` (four sites), against `PSQ:40` and `PSQ:132` (§1.1/§3.1 both state "ONE slot per call") and `Block:725`.
- **What the text says:** "`PSQ = **`MaxFlowNum`-derived** (STA-time cflow allocation: one `write_addr` call carries **one uop's whole cflow set**…`"; and §6: "STA-time **whole-uop multi-alloc up to `MaxFlowNum`** in one `write_addr` call (the H10/C1-9 bound …)".
- **Consequence:** §20 M6 struck that premise ("this structure then decided this question in the opposite direction"). An implementer sizing LQSupport's PSQ FreeList port builds a per-uop wide `do_allocate`, not the per-cflow one PSQ §1.1 actually specifies — a port-width/arity break between the library and its consumer.
- **Suggested fix:** re-reason the width as "one `write_addr` call allocates **one** slot (§20 M6), but a uop's `psLsElem ≤ MaxFlowNum` **calls** can land back-to-back, so the instance needs `alloc_width ≥ MaxFlowNum` to absorb a maximal uop without stalling the STA pipeline" — or state the width as `1` and let PSQ's call rate govern.

### A5-7 Three fire producers, one declared call per cycle, no arbiter — unanticipated, S2
- **Requirement (producer/consumer seam, brief step 4):** for every call, the producer's per-cycle bound ≤ the consumer's.
- **Home checked:** `RAW:44` ("Per-cycle bound | **1 call**"), `RAW:29` (I5 "≤ 1 call per interface per cycle"), `RAW:108` ("the promotion-time and §3.9-deferred fires are separate contributors on the same port, staged at P0"), `parent:58` (W4 site 1), `parent:80` (W4b sites 2–3), `PSQ:216`/`PSQ:239`.
- **What the text says:** three producers (StoreUnit at its s1; PSQ at promotion; PSQ at the deferred handler — the last two both at PSQ §4 step (8)) all drive `store_addr_writeback`, while the callee declares **one** call/cycle and no W-row, §3.3 intro, or §4 intra-pass names the cross-block arbiter that serializes site 1 against sites 2/3.
- **Consequence:** a cycle in which StoreUnit fires site 1 and PSQ fires site 2 delivers two calls to a one-call port; whichever is dropped is a missed `raw_check_complete`/nuke.
- **Suggested fix:** name the arbiter (the parent's W4/W4b merge, as §3.3's "merged call" implies) and state that the three producers are muxed into the single declared call.
- **Related:** `parent:80` (W4b) declares **no per-cycle bound at all**, while `RAW:44` declares `≤ MaxFlowNum + storeAddrPorts` slots/call. Sites 2–3 are unbounded in the producer row.

### A5-8 `nuke_out`'s sibling call: `W4b`'s payload ≠ `RAW §1.1`'s payload — unanticipated, S2
- **Requirement (brief step 4, payload shape identical on both sides).**
- **Home checked:** `parent:80` vs `RAW:44`.
- **What the text says:** `parent:80` declares `store_addr_writeback(vsq_id, paddr(line), byte_present, whole_line)` — **no `tid`, no `rob_idx`**; `RAW:44` declares `(tid, stores: [(rob_idx, vsq_id, paddr(line), byte_present, whole_line)] …)` and names that row as the callee for **all three** sites.
- **Consequence:** two declared shapes for one port. `tid` is required by RAW's per-thread `state_raw[tid]` and absent from the producer row; `rob_idx` is present on the callee but (per A5-1) unused.
- **Suggested fix:** make `parent:80`'s payload `RAW §1.1`'s (add `tid`), and drop `rob_idx` from `RAW §1.1` if A5-1's fix removes its last reader.

### A5-9 RAR's `data_valid` / `is_nc_or_device` have no named producer — unanticipated, S2
- **Requirement (brief step 4, producer declared).**
- **Home checked:** `RAR:41` (payload), `RAR:88` (the born-released fold — load-bearing), `LoadUnit:73` (consumer row: "RAR §1 payloads"), `LoadUnit:74` (the only `data_valid` mention in LoadUnit, and it is a *negative* for RAW: "no `data_valid` field"). `grep -rn 'data_valid'` outside RAR = 0 producers; `is_nc_or_device` = RAR-only.
- **What the text says:** `released₀ = is_nc_or_device ∨ (data_valid ∧ (release line-matches …))` — a formula that decides whether a same-cycle release is folded in, i.e. whether an entry is born matchable.
- **Consequence:** an implementer has no rule for when `data_valid` is true at s2 (the pass has not yet read the D-Cache — RAW explicitly refuses a `data_valid` field for exactly this reason, `RAW:50`), so the fold is guessed; too-true gives spurious `flushAfter`, too-false gives missed ones.
- **Suggested fix:** state the LoadUnit's derivation (e.g. "the s2 pass's forward/D-Cache source is already selected") or re-scope to a value RAW's `§3.1 #3` reasoning supports.

---

## 4. S3 findings (clarity / naming / citation / hygiene — one line each)

- **`free_width` is used and never defined** — `LQSupport:31` bounds `free`'s popcount by it; `grep free_width LSQv2_Block_Spec.md` = **0** (contrast `alloc_width`, which the pacing pair defines at three consumers).
- **`vsq_ref` vs `pair_vsq_ref`** — RAW spells the intra-uop guard operand `vsq_ref` (`RAW:43`, `:78`, `:93`); Block/LoadUnit/PSQ spell it `pair_vsq_ref` (`Block:517`, `LoadUnit:204`, `PSQ:42`). Same field, two names.
- **RAW's merged-call bound does not name `VStoreAddrPorts`** — `RAW:44` gives `MaxFlowNum + storeAddrPorts` while W4's `write_addr` sibling bound is `storeAddrPorts + VStoreAddrPorts` (`PSQ:40`); the vector pipeline's contribution is absorbed only because `storeAddrPorts(2) ≥ VStoreAddrPorts(1)` (`Block:206`,`:216`) — true at both sizing tiers, but by coincidence rather than by derivation.
- **LQSupport's `psLsElem ≤ nsLsElem` / `nsLsElem ≤ MaxFlowNum`** — `LQSupport:47` states both with a Block §2.6/I15 citation; **provenance is a citation, not a restated number** → no drift risk (recorded as a pass, not a defect).
- **RAR §2:72 cites "`test_rar_lifetime.py` case (d)"** — the case is defined at `LRQ:206`, not in RAR's own `RAR:155`; the cross-file citation resolves, but the reader of RAR alone cannot find it.

---

## 5. Three-fire-site seam table (brief step 4 — RAW's densest interface)

| | **Site 1 — STA s1** | **Site 2 — PSQ promotion** | **Site 3 — PSQ §3.9 deferred** |
|---|---|---|---|
| **Who fires** | StoreUnit §3.2 #1b (`StoreUnit:133`), routed `W4` (`parent:58`) | PSQ §3.6 C1-10a (`PSQ:216`), `W4b` (`parent:80`), PSQ §4 step (8) | PSQ §3.9 handler (`PSQ:239`), `W4b` (`parent:80`), PSQ §4 step (8) |
| **Discriminator** | the `write_addr` return id's type: `ps_idx` fires, `orb_idx` does not (`StoreUnit:82`, [g-19]) | a cflow that was ORB-routed and moves into the real PSQ | `no_valid_translation` cleared by a fresh epoch-stamped result |
| **Payload as declared** | `RAW §1.1:44` = `(tid, [(rob_idx, vsq_id, paddr, byte_present, whole_line)])`, ≤ `MaxFlowNum + storeAddrPorts` slots/call, **1 call/cycle** | `parent:80` W4b = `(vsq_id, paddr(line), byte_present, whole_line)` — **no `tid`, no `rob_idx`; no bound declared** | same as site 2 (`parent:80`) |
| **Key** | line PA + byte-present bitmap; `whole_line` for clean/flush/inval CBO (`RAW:111`, `LQSupport:105`) | entry's own translated fields, `vsq_id` from the entry ctrl (`PSQ:216`) | entry's own fields + the **stored** `xlate_epoch` (`PSQ:107`, `PSQ:241`) |
| **Age key** | `is_after(entries[i].sq_snap, S.vsq_id)` — **`vsq_id`, not `rob_idx`** (`RAW:110`) | same (`PSQ:241`: "the age key on this path is the VSQ-id pair … Stated in **both** files") | same (`PSQ:241`) |
| **Guard operand** | `entries[i].vsq_ref ≠ S.vsq_id`, **P1 only** (`RAW:111`) | "the I16-guarded … one payload slot per cflow" (`PSQ:216`) | not restated at `PSQ:239` (P1-side guard covers it) |
| **Where the fact is recorded** | `raw_check_complete` is PSQ-owned: `sta_done ∧` every slot presented `∧` P0–P3 closed (`PSQ:163–167`, `Block:46`) | promotion flips `cflow-resident` and settles site-2's presentation (`PSQ:163`) | settles **3 cycles after the fire** (`PSQ:256`) |
| **Verified?** | payload + age key + guard **agree** across StoreUnit/PSQ/RAW | **payload disagrees** with `RAW:44` (A5-8); bound undeclared (A5-7) | epoch stored (`PSQ:107`) and read (`PSQ:241`) — **correct**; bound undeclared (A5-7) |

**`raw_check-complete`: one definition, three glosses.** The canonical definition (`Block:46`) carries `sta_done` and is produced at `PSQ:163–167`; the consumer restatement `VSQ:125` and **all six RAW glosses** omit it (A5-5). Re-scoped R5 → G-1 → §20 M1; the definition itself has a single home — the *glosses* do not.

---

## 6. Full requirement checklist

| # | Requirement (ADR ref) | Verdict | Evidence (file:line) |
|---|---|---|---|
| 1 | §1 — `write_addr`/`store_addr_writeback` call-shape agreed at producer, callee and parent row | APPLIED | `PSQ:40` (`≤ storeAddrPorts + VStoreAddrPorts`, one slot), `StoreUnit:67`,`:133`, `parent:58`, `RAW:44` |
| 2 | §14 G-1 AMENDMENT — option **(b)** chosen, stated in **both** RAW and PSQ | APPLIED | `RAW:22` ("ADOPTED (the ADR's recommended form (b))"), `PSQ:241` ("Stated in both files … the rule here, and the consumer-side re-key in LoadQueueRAW §3.3") |
| 3 | §14 G-1(iii) — `tlb_miss` field + §3.3 #4 suppression struck; no live text depends on it | APPLIED | `RAW:21`, `:44`, `:113` (struck), `:153` (re-scoped test); set-wide grep = only strike notes |
| 4 | §14 G-5 — I16 site set is match-site-only; RAW §0:17 correct; narrowed list consistent | APPLIED | `RAW:17`, `RAW:93`, `RAW:111`, `Block:79` (two sites), `LoadUnit:26`,`:204`, `parent:56` (W3) |
| 5 | §14 F1-B / [g-22] — exactly-once per (cflow, epoch); re-fire required; no open "sticky vs re-fire" | PARTIAL | rule present `PSQ:216`,`:315`, `VSQ:272`, `Block:639`; **absent from `RAW:106–115`** while `RAW:32` cites it (A5-3). No open-choice text anywhere ✓ |
| 6 | §12 R1 — `sq_snap` pre-own-reserve; forwarding window `vsq_id < sq_snap` provably empty; no self-skip field | APPLIED | `Block:47`, `Block:517`, `RAW:18`,`:43`, `PSQ:147`, `LoadUnit:204` |
| 7 | §4 — uniform line+bitmap key; coverage ⊆ bitmap; single-entry youngest; **no merge**; uncovered incl. two cflows of one uop → `C_SMF`; RAW line-granular, one slot per cflow; guard = line ∧ overlap ∧ different VSQ uop | APPLIED | `PSQ:140–157` (`B ⊆ entry.bitmap`, `incomplete` incl. "two cflows of the same uop"), `RAW:16`,`:140`, `Block:79`, `LQSupport:140` |
| 8 | §10 — AMO-DRAIN: `aq_class` at dispatch from `is_atomic`; `C_ST` holds until `drain_frontier ≥ sq_snap` | APPLIED | `LoadUnit:204`-block (`§3.9`), `Block:517` |
| 9 | §10 — C-6 / C-7 / C-8 as ruled | APPLIED | `LoadUnit §3.9` (`set_reservation` 4-arg, `sc_eval` polled under `sc_rec.valid ∧ addrValid`, `¬isCacheable(memory_type)` fault); `StoreUnit:250` |
| 10 | §17 g-11 — `sc_released`/`non_spec_release` fully retired; no live role | APPLIED | 0 live occurrences; struck list `PSQ:116`, homes `VSQ:298`,`:313`, `StoreUnit:285`, `parent:261` |
| 11 | §11 — one payload register + RAW/RAR class-pending bits; detectors never drop; RAW always / RAR only vs older-or-equal; StoreSet per presented payload; ADR 0003 port untouched | APPLIED | `Block:399`, `parent:161–169` (#1–#5), `RAW:118` (RAW half), `RAR:23` (delegates to parent) |
| 12 | §13 R5 — nuke is **squash + refetch unconditionally**; both triggers redirect to the load's own PC via `rob_idx + sre_id + pc` | APPLIED | `RAW:56`,`:118`,`:159`,`:187`; `Block:76` (I13), `Block:77` (I14) |
| 13 | §14 G-6 — fresh dynamic instance; RAW §2's dangling `lrq_idx` fixed | APPLIED | `RAW:77` (`lrq_idx` = housing entry only, never a repair handle), `RAW:159` (test asserts no stored address) |
| 14 | §20 — `nuke_out` store operand = `store_vsq_id`; `store_rob_idx`/`store_pc` removed; parent routes `violation(store_vsq_id, load_pc)` | APPLIED | `RAW:56`,`:118`,`:156`; `parent:62` (W7), `parent:168` (#4); `StoreSetCL:47`,`:96` |
| 15 | §14 G-1 AM. corollary — no *live* text claims `rob_idx` is the guard/age operand | **CONTRADICTED** | `RAW:118` "the guard and age keys use it (§1.1/§3.3 P0)" vs `RAW:110`/`RAW:111` — **A5-1, S1** |
| 16 | §20 `W4a`/`W4b` reconciliation reaches RAW | **CONTRADICTED** | `RAW:209` "port attributions ride **W4a**" vs `parent:80`/`PSQ:216`/`StoreUnit:82` — **A5-4, S2** |
| 17 | §20 M1 — `sta_done` conjunct + carve-out scoped "at or after STA" reaches RAW's release text | PARTIAL | producer ✓ `PSQ:77`,`PSQ:163–167`,`Block:46`,`Block:81`; **`grep sta_done RAW` = 0**; six glosses omit it — **A5-5, S2** |
| 18 | §20 M1 — same scoping at the VSQ consumer | PARTIAL (recorded) | `VSQ:123–125` restates both facts without `sta_done`, but consumes them as one read of `retire_ready`, whose definition (`Block:46`) carries it — operationally safe |
| 19 | §18 `[g-store-pc-carrier]` — RAW §8 entry; PSQ-side fires present `vsq_id`, StoreSetCL resolves `store_pc` | APPLIED | `RAW:215` (closed + "verified in the sibling"), `StoreSetCL:68` (`storeList` carries `pc`), `StoreSetCL:96` (#0 resolver) |
| 20 | §12/§13 — `P0–P3` stages + `set_reservation`-style once-per-completion; third fire site; `has_exception`/NC vacuous-complete | APPLIED (stages/sites) / PARTIAL (scoping → #17) | `RAW:110–114`, `RAW:125` (N+3 per-contributor), `RAW:21`,`:44`,`:153`; carve-out at `RAW:21`,`:153` without the M1 scope |
| 21 | §14 G-4 — RAR owns the lifetime; born at s2 `alloc_and_query` (LF-4's form); freed by RAR's own law, never by the LRQ free | APPLIED | `RAR:20`, `RAR:100`, `RAR:170`; consumer side `LRQ:29`,`LRQ:110` |
| 22 | §17 g-L13 — `rar_reg` **deleted**; both files agree on DELETION (not the back-reference arm) | APPLIED | `RAR:21`,`RAR:72`,`RAR:100`,`RAR:157`,`RAR:177`; `LRQ:29`,`LRQ:94` (struck row), `LRQ:244`,`LRQ:253` — **both take the deletion arm** |
| 23 | §15 R1 — `flushAfter` is one of the two nuke triggers; a redirect, not a replay | APPLIED | `RAR:15`,`RAR:60`,`RAR:112`; `LoadUnit:157` (row 4), `Block:77` (I14) |
| 24 | §11 — RAR class-pending bit + "older-or-equal pending anchor" retry drop | APPLIED | `Block:399`, `parent:167` (#3), `RAW:118` (RAW half), `RAR:23` (delegated) |
| 25 | §20 — RAR's age key `rob_idx` → `lq_idx`, consistent set-wide | APPLIED | `RAR:19`,`RAR:71`,`RAR:73`,`RAR:110`; no stale `is_after(…rob_idx…)` age compare survives |
| 26 | `is_after` polarity correct at every RAR site (esp. `deq_not_block`) | APPLIED | `Block:58` defines `is_after(a,b) := is_before(b,a)`; `RAR:86` `is_after(lq, ptr)` = lq younger ✓; `RAR:100` `¬is_before(ptr, lq)` = ptr not strictly older = dequeued past ✓; `RAR:108` `is_after(entry.lq, Q.lq)` ✓; `RAR:116` `¬is_after(lq, ptr)` = became oldest ✓ |
| 27 | §12 R2 — LQSupport §1.1a re-worded "the PSQ's counter, read by the parent"; **no** parent credit FF | APPLIED | `LQSupport:43`,`LQSupport:20`,`LQSupport:139`; `parent:95` (`state_psq_credits` DELETED), `parent:45`, `PSQ:122` (single owner) |
| 28 | §16 g-1/g-P6 — `alloc_width = MaxFlowNum` at LQSupport (LRQ half) | APPLIED (LRQ) / PARTIAL (PSQ's stated *reason*) | `LQSupport:34`,`:35`,`:117`,`:160`; but the PSQ half's reason is pre-M6 at `:34`,`:117`,`:151` — **A5-6, S2** |
| 29 | §17 g-22 / Block §2 single-source — no locally restated number in my three files | APPLIED | `RAW:27`/`RAR:25` ("no local constants"), `LQSupport:16`; `psLsElem`/`nsLsElem` glossed **with** Block §0/§2.6 citations (`LQSupport:11`,`:47`). **Exception:** `free_width = 4` (`LQSupport:34`) has no Block §2 row → S3 |

---

## 7. Flags for the architect (spec gaps, open decisions)

1. **A5-2 is the largest unanticipated gap.** RAR's query engine is specified as one scan per cycle against a port that admits `LoadPorts` requests. The set already solved the identical problem for RAW (H16 `P0Slots`) and already declares `num_read = 3` in the shared library — so the fix is a restatement, not a design change. Someone should confirm whether the intended CL model merges the reqs or serializes them; if serializes, the §4 N+1 latency contract for reqs 2–3 is false.
2. **A5-7/A5-8 are one seam, two symptoms:** `store_addr_writeback` has **three producers, one declared call, and two incompatible declared payloads** (`parent:80` vs `RAW:44`), with no arbiter named. This is exactly the class the ADR's own closing note says the W-row seam matrix catches — worth adding a `W4`/`W4b` inbound-merge row or making `W4b` a merged-form row with `RAW §1.1`'s payload and an explicit bound.
3. **A5-1 is a one-line fix but a high-consequence residue.** It is the *third* instance of the `rob_idx`-as-age-key disease the ADR has now ruled on three times (G-1's amendment, §18, §20) — the fix landed in §0/§2/§3.3/§4/§5 and stopped one paragraph short of §3.4's own sentence. Recommend a set-wide `grep 'age.*rob_idx\|guard.*rob_idx'` gate.
4. **LQSupport's four pre-M6 `write_addr` premises (A5-6)** should be swept together with the PSQ's own (PSQ §1.1/§3.1 are already corrected); the library is the file an implementer reads *first* when sizing the FreeList port.
5. **Open-flag census for my three files:** clean. RAW §8:213 states "No open item"; RAR §8:192 is "None"; LQSupport §8:160/162/164 are all struck-then-tombstoned with the ruling named. No live "STILL OPEN" presentation for a ruled flag was found. (The §8 entries still carry long closure prose; hygiene only, per ADR §20's closing note that attestations are to be deleted rather than re-certified.)
