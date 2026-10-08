# A10 — the non-LSQ obligations ADR 0043 places outside the 15 `LSQv2_*` specs

**Scope reviewed.** ADR 0043's requirements on blocks that are **not** among the 15
`LSQv2_*` specs: §1 (B-6 vector operand delivery), §10 (C-10 atomic translate
command, C-2 RMW hook, VSQ-only placeholders vs ADR 0041), §11/E2 (the
DTLBProbeCL addendum), §12 R4 / §14 R4-AMD (ADR 0042's cyclic compare),
§14 G-2 (the 5th frozen-port extension), §15 R3 (`DTLBPorts = 7`), §17
`g-P4`/`g-frag1`, §19 `g-7`, §20 (the IQ-entry record split, M5's tag, the
`VecDispatchPorts` name). Files: `DTLBProbeCL_SubBlock_Spec.md`,
`ReadOperand_Block_Spec.md`, `IQ_Block_Spec.md`, `WriteBack_Block_Spec.md`,
`Scoreboard_Block_Spec.md`, `PhysRegFile_Block_Spec.md`,
`O3_Execution_Spec.md`, `docs/top_spec/HW_Friendly_O3_Architecture_Spec.md`,
`superpowers/plans/2026-10-02-plan-set-lsq-v2.md` §1.4,
`superpowers/plans/2026-10-03-plan-set-lsq-v2-refinement.md`, ADR 0041, ADR 0042,
plus every LSQv2-side claim that points at one of those blocks.

**Method.** Grep-and-window over the files above: for each obligation, find the
declared home (the ADR's own `Homes:`/owner clause, or the spec that names the
other block as producer/consumer), read the window, classify. Token censuses were
run on the producer side (`grep -c` per operand name), because the failure mode
in this area is a **one-sided seam**: the LSQ declares the requirement and names
an external producer, and the producer's spec has never heard of it. Evidence is
`file:line` from `grep -n`/`awk`; quotes are ≤2 lines. Line numbers are at HEAD
`27a31556db`.

---

## 1. Verdict tally

| Verdict | Count | Obligations |
|---|---|---|
| **MISSING** (absent from the spec set entirely — no home) | 5 | R-1, R-2, R-4, R-5, R-7 |
| **CONTRADICTED** (a live spec says something incompatible) | 4 | R-3, R-6, R-9, R-15 |
| **PARTIAL** (recorded in some homes, absent/weak in others) | 2 | R-8, R-10 |
| **APPLIED** | 4 | R-11, R-12, R-13, R-14 |
| **Total** | **15** | |

Severity: **7 × S1**, 2 × S2, 3 × S3 (the rest are APPLIED and carry no finding).

---

## 2. S1 findings (an implementer builds the wrong hardware)

### R-1 The DTLBProbeCL E2 addendum does not exist, so C-10's `cmd` has no home — MISSING, S1

- **Requirement (ADR §10 C-10):** "`translate_req`'s `is_load` becomes a 3-valued
  command (`ld`/`st`/`atom_w` …) so store-only pages fault with the store class;
  **owned by the DTLBProbeCL E2 addendum**." The same addendum owns `g-P4`'s
  walk-drain signal name (ADR §17 `:194`) and Block's E2 slice
  (`LSQv2_Block_Spec.md:311` "the addendum owns its E2 slice").
- **Home checked:** `block_spec_cl/DTLBProbeCL_SubBlock_Spec.md` (the only
  candidate — Block `:476`/`:612` name it "kept + amended"). Artifact search:
  `find` for `*addendum*` over the whole tree = **0 files**; `grep -r "E2
  addendum"` hits only the ADR, the two plan-sets, `status.md`, six `LSQv2_*`
  specs and prior reviews — **no authored artifact anywhere**.
- **What the text says:** `DTLBProbeCL:17` still declares
  "`translate_req` | `tag: int, vaddr: int, tid: int, **is_load: bool**, force_virt
  : bool = False`"; the same boolean runs through `:23` (`dtlb_req(tag, vaddr,
  tid, is_load)`), `:56` (`state_in_flight[tag] = {vaddr, tid, is_load, …}`) and
  `:64/:66/:67`. Token census over the file: `cmd` **0**, `atom_w` **0**,
  `memory_type` **0**, `epoch` **0**, `tlb_hint` **0**, `skip`/`isCacheable` **0**,
  `addendum` **0**.
- **The seam:** every caller has already been upgraded — `LSQv2_Block_Spec.md:286`
  declares `translate_req … cmd ∈ {ld, st, atom_w}` "C-10: supersedes `is_load`";
  `LSQv2_Parent:85`, `LSQv2_LoadUnit:69` and `LSQv2_StoreUnit:66/:116` all pass
  `cmd`. The callee's signature is a different type. The ADR names an owner file
  that was never written, so the ruling is **unowned**, not merely unapplied.
- **Consequence:** an implementer of DTLBProbeCL types the port `is_load: bool`,
  the three callers pass a 3-valued `cmd`, and — worse — an atomic's store half
  is presented with a boolean load class, so **a store-only page is granted as a
  load** instead of faulting with the store class: exactly the memory-protection
  hole C-10 exists to close (XS `TlbCmd.atom_write` parity).
- **Status:** tracked, unresolved — `status.md:2614` records it OPEN ("external
  artifact not authored … no in-set edit substitutes") and `status.md:25` lists it
  among "two dependencies [that] point outside the 15 files and are unmet".
  **No owner, no artifact, no date.**

### R-2 `DTLBPorts` = 7 vs 5 — the implementing block still says 5 — CONTRADICTED, S1

- **Requirement (ADR §15 R3, `:170`):** "`DTLBPorts = 7` (or re-derived to cover
  every requester: `LoadPorts`(3) + `storeAddrPorts`(2) + `VStoreAddrPorts`(1) +
  the entry-driven re-translation(1)) … update Block §2.2/§2.6."
- **Homes checked:** `LSQv2_Block_Spec.md:212` (§2.3) = **7** with the full
  derivation; `:248` (§2.6) = `LoadPorts + storeAddrPorts + VStoreAddrPorts + 1 =
  7`; `LSQv2_LSQParentCL_SubBlock_Spec.md:85` = "the shared DTLB service width is
  `DTLBPorts = 7` … The superseded `5` … undersized the wire by two requesters";
  `LSQv2_StoreUnit_SubBlock_Spec.md:284` "`g-cc-split` … `DTLBPorts = 7` holds".
  **All three LSQv2 homes agree.**
- **What the contradicting text says:** `DTLBProbeCL:17` — "the shared DTLB serves
  `min(DTLBPorts, count)/cycle` (`DTLBPorts` is a TRUE service width, **upper
  bound = 5 = `LoadPorts + storeAddrPorts`**)"; and `:108` — "Upper bound =
  `LoadPorts + storeAddrPorts` = 5." Both use the *exact* phrase ADR §15 R3
  supersedes. (The file's last edit was `6a4f945b70`, 2026-10-01 — before the
  2026-10-06 ruling; v1 `LSQ_Block_Spec.md:1226` also still says `| 5 |`, though
  Block §8 `:605` dispositions that file as "deleted".)
- **Consequence:** the DTLBProbeCL is the block Block `:212` names as owning "the
  arbitrated service" and Block `:277`/DTLBProbeCL `:85` couple the result-slot
  count to `≥ DTLBPorts` — so an implementer of that block builds a **5-wide
  arbiter and a 5-slot result register** against a legal same-cycle census of 7
  (`VStoreAddrPorts` and the entry-driven re-translation are the two the bound
  omits), and Block §2.6's machine-checkable equality is unsatisfiable by the
  subsystem as specified.

### R-4 ReadOperand does not produce the vector operand set — the B-6 producer is missing — MISSING, S1

- **Requirement (ADR §1, `:27`):** "the vector execute ports carry the full
  address-operand set — `execute_vec_load`/`execute_vec_store` gain `base_vaddr`,
  `stride` … `idx_operand[≤VLEN bits]` … `vma_mask[VLEN bits]` beside `old_vd` —
  **read by ReadOperand (Phase A)**, symmetric with the frozen vector
  `execute_store_data` producer." Also ruled in the plan-set grill:
  `2026-10-03-plan-set-lsq-v2-refinement.md:275` (Gate 1, `Q-5/E4a`, "THE
  gather/scatter blocker … read by ReadOperand (Phase A) | **Yes**").
- **Home checked — the producer:** `block_spec_cl/ReadOperand_Block_Spec.md`.
  Token census, whole file: `base_vaddr` **0**, `stride` **0**, `idx_operand`
  **0**, `vma_mask` **0**, `old_vd` **0**, `execute_vec*` **0**, `vector`
  (case-insensitive) **0**, `VLEN` **0**, `vs_value` **0**, `LSQv2` **0**.
- **What the text says:** its only LSQ-facing interface is the scalar
  `lsq_execute_req` (`:72` §1.4; rows `:78`–`:82` — `lsq_execute_base_data`
  and `lsq_execute_store_data`, both `MaxDataWidth`), driven by the scalar
  handoff at `:362` §3.5 ("For memory instructions (loads, stores, atomics, SC)
  … ReadOperand drives the LSQ execute request"). The spec never mentions a
  vector port family, and its own "authoritative timing" pointer is the deleted
  v1 `LSQ_Block_Spec.md`.
- **The seam (five consumer-side claims, zero producer-side declaration):**
  `LSQv2_Block_Spec.md:350` and `:377` ("All operands are read by **ReadOperand
  (Phase A)** — symmetric with the frozen vector `execute_store_data` producer"),
  port rows `:364`/`:365`; `LSQv2_LoadUnit_SubBlock_Spec.md:16`, `:59`, `:115`;
  `LSQv2_StoreUnit_SubBlock_Spec.md:16`, `:54`; `LSQv2_VectorLSQ_SubBlock_Spec.md:23`,
  `:125`, `:171`; `LSQv2_LSQParentCL_SubBlock_Spec.md:55` (W2: "full operand set,
  Block §3.5(a) E4a — ReadOperand Phase A") and `:195`.
- **The symmetry claim is also ungrounded:** the "frozen vector `execute_store_data`
  producer" it is symmetric with is itself only `lsq_execute_store_data`
  (`ReadOperand:82`) — a scalar, `MaxDataWidth` row with no `vs_value[VLEN]`.
- **Consequence:** an implementer of ReadOperand writes only the scalar Phase A
  handoff, so `execute_vec_load`/`execute_vec_store`'s five address operands have
  **no producer** — no gather/scatter address can ever be formed, which is the
  failure the refinement plan calls "THE gather/scatter blocker"
  (`:162/:168/:184`).

### R-5 The §20 IQ-entry record split has no home — IQ_Block_Spec.md declares none of it — MISSING, S1

- **Requirement (ADR §20, `:236`):** "`entry_id`, `mb_index`, `dest_vec_reg` and
  the reservation-echo validation ride the **IQ entry** … **This is an interface
  the LSQ requires of the IQ** (an external block; recorded as a requirement, not
  an edit here)."
- **Home checked:** `block_spec_cl/IQ_Block_Spec.md`. Token census: `mb_index`
  **0**, `dest_vec_reg` **0**, `entry_id` **0**, `reservation` **0**, `echo`
  **0**, `ls_insts` **0**, `uop` **0**, `LSQv2`/`ls_insts`/`VecLSQUop` **0**.
  Its §4.6 per-entry field table (`:409`–`:430`) lists only `valid`, `inst`,
  `src_ready[]`, `mem_deps_ready`, `can_issue`, the lifecycle flags, `inIQ`,
  `fu_idx`, `no_capable_fu`, `broadcast_wakeup_pending` — no vector, no LSQv2
  field, and no write port for one. `CONTEXT.md:171`'s "Combined IQ entry"
  record is likewise unchanged (`{inst, tid, phys_src_reg[], phys_dest_reg[],
  src_ready[], dependents_bitvector}`).
- **No write edge exists anywhere:** the LSQ's declared IQ-facing outputs are
  `fu_real_complete`/`sb_setReg`/`fu_early_complete`/`fu_nack` only
  (`LSQv2_Block_Spec.md` §3 scope note `:747`); `grep` finds no route by which
  the dispatch edge (W1) writes `entry_id`/`mb_index`/`dest_vec_reg` into an IQ
  entry, and no `CONTEXT.md` term record was added.
- **LSQ-side claims (all present, none load-bearing):**
  `LSQv2_Block_Spec.md:177` ("which **is an interface the LSQ requires of the
  IQ**"), `:726`, `LSQv2_VectorLSQ_SubBlock_Spec.md:6`, `:12`, `:70`, `:101`.
- **Consequence:** the per-uop dispatch→issue state was moved *off* the
  VectorLSQ record (its free edge at `execute_vec_load` accept, G-11) and *onto*
  an entry that does not carry it — so at issue the LSQ has no `dest_vec_reg` /
  `mb_index` / reservation echo for the uop, and the record-free argument ("its
  role is carried by the accept", Block `:247`) is false as wired.
- **Status:** registered but unowned — `status.md:25` ("record split has no home")
  and `status.md:2615` (OPEN: "cross-family requirement with no owner … Needs a
  ruling (owner + mechanism), not a spec edit"). The ADR's own framing
  ("recorded as a requirement, not an edit here") is precisely why no file owns it.

### R-6 The §20 addressing premise — "`iq_local_id`/`cluster_id` every execute port carries" — is false for the two vector ports — CONTRADICTED, S1

- **Requirement (ADR §20, `:236`, same bullet):** the IQ entry is "the uop's own
  entry — **the LSQ already addresses it by the `iq_local_id`/`cluster_id` every
  execute port carries**."
- **Home checked:** the two E4a vector port rows — `LSQv2_Block_Spec.md:364`
  `execute_vec_load | (tid, rob_idx, uop_idx, base_vaddr, stride, idx_operand,
  vma_mask, old_vd, mb_index, lq_idx, vecMode, eew, nf, vl, vstart, nsLsElem)` and
  `:365` `execute_vec_store | (…same minus old_vd/mb_index/lq_idx…)` — carry
  **neither** `cluster_id` **nor** `iq_local_id`. Same for the consumer-side
  declarations: `LSQv2_LoadUnit:59`, `LSQv2_StoreUnit:54`,
  `LSQv2_VectorLSQ:47/:48`. `grep -E "execute_vec.*(iq_local_id|cluster_id)"`
  over the 15 files = **0 hits**.
- **The scalar rows do carry them** (`LSQv2_Block_Spec.md:274/:275`, and v1
  `LSQ_Block_Spec.md:53`), so the claim is *specifically* false for vector.
- **Consequence:** even if the IQ entry gained the four fields (R-5), the LSQ
  could not name the entry at vector issue — the entire §20 mechanism ("the
  `mb_index` join", the reservation-echo validation, the load record's free-at-
  accept argument) has no addressing path, so the ruling is unsatisfiable as
  written rather than merely unhomed.
- **Status:** registered — `status.md:25` "vector ports carry no
  `iq_local_id`/`cluster_id`"; `status.md:2615` same.

### R-7 The `lsq_execute_resp` bundle gains `create_vec_load` — WriteBack's spec never hears of it — MISSING, S1

- **Requirement (ADR §6a / §11 E4b; plan-set-1 §1.4 E4(b) `:401` "vector
  writeback channel (`vldout` + merge)"):** the LSQ's completion bundle gains a
  per-uop vector variant.
- **LSQ side, declared:** `LSQv2_Block_Spec.md:284`
  "`lsq_execute_resp` | out | … **+ `create_vec_load(...)` per E4b — ONE per load
  uop, Q40**"; `LSQv2_MergeBuffer_SubBlock_Spec.md:19/:39/:56`
  `create_vec_load(seqnum, tid, dest_vec_reg, data, fault_info, vl_new)`;
  `LSQv2_LSQParentCL_SubBlock_Spec.md:70` **W15 = "MergeBuffer → WriteBack
  ports | per-uop `create_vec_load` … + per-uop-destination vector scoreboard set
  + `fu_real_complete`"**.
- **Home checked:** `WriteBack_Block_Spec.md` §1.2 (`:49`–`:60`) — the sole
  consumer of that bundle — declares only `lsq_execute_resp_{valid, seqnum,
  result, fault, is_sc, is_async}`, with `lsq_execute_resp_result` **`RegDataWidth`**
  ("Load data / AMO old value / SC result bit", `:57`). Token census:
  `create_vec_load` **0**, `dest_vec_reg` **0**, `vldout` **0**. `plan-set-1:389`
  lists `lsq_execute_resp` bundle among the **frozen** interfaces, so the E4(b)
  extension is not recorded in the frozen/register table either (see R-8).
  Block §8's v1-disposition table (`:605`–`:613`) names five LSQ artifacts as
  "kept + amended" and **does not mention WriteBack**.
- **Consequence:** an implementer of WriteBack builds a scalar-only result port
  with a `RegDataWidth` payload, so the VLEN per-uop gather result has **no
  declared sink** — `create_vec_load` arrives on a bundle variant the consumer
  has no field for, and the vector load's `dest_vec_reg` never reaches
  `rf_write`.
- **Scoreboard is NOT a defect** (checked, APPLIED): `setReg(phys_reg)` is one
  bit per physical register (`Scoreboard:19`–`:21`), whose caller change to
  FU/LSQ is already annotated stale there (`Scoreboard:23`, ADR 0033). A
  per-uop-destination vector set is an instance of that already-noted change and
  needs no signature edit — only WriteBack's bundle does.

---

## 3. S2 findings (ambiguous or incomplete — rework or a wrong test)

### R-8 E5 is not a row in the frozen-port register — PARTIAL, S2

- **Requirement (ADR §14 G-2, `:146`):** "**approve the 5th frozen-port
  extension** — `StoreToDCacheReq` gains a `VLENB`-wide beat-data field + the
  per-byte bank-address map … and align the D-Cache read/write data width to
  `VLEN`."
- **Home checked — the register:** `superpowers/plans/2026-10-02-plan-set-lsq-v2.md`
  §1.4 "Interface contract: frozen + approved extensions" (`:382`). The frozen
  list is `:384`–`:392` (includes `lsq_execute_resp` bundle, `:389`); the
  extension table is `:396`–`:401` and contains exactly four rows — **E1, E2, E3,
  E4** (verified by enumerating the table's ID cells). **There is no E5 row.**
- **What exists instead:** a bracket in the plan-set's *preamble* interface note,
  `:50`: "**[SUPERSEDED 2026-10-06: ADR 0043 §14 G-2 approves a FIFTH
  frozen-port extension E5** … the 'E1–E4, nothing else' freeze is lifted to
  E1–E5.**]" — i.e. the correction was appended to the prose above §0, not to
  §1.4's register. And the ADR that allegedly approves it **never mints the id**:
  `grep -c E5` in ADR 0043 = **0** (it says "the 5th frozen-port extension"),
  while `grep -c E5` in `LSQv2_Block_Spec.md` = **5** (`:159`, `:288`, `:315`,
  `:479`, `:557`) plus `PSQ:61/:184/:185/:267/:308` and `LoadUnit:72` — `E5` is
  a **live token used ~10× across the LSQv2 set that no authority defines**.
- **Consequence:** a reader of plan-set-1 §1.4 — which Block `:407` puts *first*
  in the authority order — sees four approved extensions and the rule "each needs
  an ADR", concludes the shipped `VLENB` beat / `VLEN` D-Cache width is an
  unapproved contract violation, and would revert it; conversely nobody can look
  up `E5` in the ADR and find its row. (Prior review `status.md:976` already
  flagged this; the preamble bracket was the response, the register table was
  not updated.)
- **Related, same class:** the frozen list (`:389`) still reads
  "`lsq_execute_resp` bundle" as untouchable while §1.4's E4 row (`:401`) does not
  mention the bundle it now extends (R-7).

### R-9 DTLBProbeCL's `tag` description is the pre-ADR-0022 additive scheme, and the store key is not the VSQ id — CONTRADICTED, S2

- **Requirement (ADR §16 `g-cc-split` `:184`, §20 M5 `:225`):** the two
  cross-line store requests take two ordinary ADR-0022 tags with **`idx` = the
  VSQ id** and are told apart by `is_frag1` = the line index.
- **Home checked:** `DTLBProbeCL:17` — "`tag` = **LQ index (loads) or LQSize+SQ
  index (stores)**." Token census: `is_frag1` **0**, `VSQ`/`vsq_id` **0**.
- **What it should say:** v1's own parent already states the current encoding —
  `LSQ_Block_Spec.md:155`: "`tag` uses the ADR 0022 bit-field scheme
  `[is_sq:1][is_frag1:1][idx:N]` … stores tag = `(1<<(N+1)) | idx`" — and under
  LSQv2 `LSQv2_Block_Spec.md:132` fixes `ReqTagW = IdxW(max(VLQSize, VSQSize)) + 2`
  with `:139` stating the store-side `is_frag1` line-index role.
  `LQSize+SQ index` is the *additive* scheme ADR 0022 superseded (it yields
  `32+idx` where the bit-field yields `64+idx` for the default config).
- **Consequence:** a responder or verifier written from DTLBProbeCL's own
  description decodes store tags with the wrong formula and never reads the
  `is_frag1` line index, so a cross-line store's two translations are keyed
  wrongly — the exact defect M5 fixed on the LSQv2 side
  (`LSQv2_TestbenchInjection_Spec.md:128` already requires keying on
  `(idx, is_frag1)`).
- **Status:** part-registered — `status.md:2614` notes "the pre-ADR-0022 tag
  formula" as one symptom of the missing addendum (R-1); no separate owner.

---

## 4. S3 findings (clarity / naming / citation / hygiene)

- **R-10 `VecDispatchPorts` — no ruling, and `status.md` and the Block disagree
  on whether it is still owed (PARTIAL).** `status.md:47` still lists it under
  "Four items registered … **one needs a ruling** … `VecDispatchPorts`' rename
  (no ADR section rules it)"; `LSQv2_Block_Spec.md:215` states "the
  `VecDispatchPorts` rename was proposed but has **no ruling** behind it and no
  usage anywhere in the set, so the symbol stays `VLoadPorts` (**resolved
  2026-10-07: proposal withdrawn**…)".
  **Good news first:** set-wide `grep VecDispatchPorts` = exactly those **2** hits
  — **no citation falsely claims an ADR ruling**, and the current name is
  unambiguously `VLoadPorts` (`LSQv2_VectorLSQ_SubBlock_Spec.md:46` cites the
  rewritten §2.3 row). Residue: the withdrawal lives only in Block prose with no
  ADR section behind it, so `status.md:47`'s "needs a ruling" and Block's
  "resolved" are both defensible readings of the same facts.
- **R-12 residual — "the ADR 0042 `extended`-counter form" is a token ADR 0042
  does not use.** ADR 0043 §14 R4-AMD (`:162`) and §20 (`:248`), Block `:82`,
  VSQ `:176`/`:319` and MergeBuffer `:83` all cite "the ADR 0042 **`extended`
  -counter** form" as the generation-tag alternative; `grep -c extended`
  in `0042-seqnum-age-keys-positions.md` = **0**. The mechanism *is* there under
  another name — `:81` "**HW shape:** 5-bit SQ index + **1 generation bit** = 6
  bits" — so the citation resolves only for a reader who equates the two terms.
  (Also: ADR 0042's back-reference `:5` names only "ADR 0043 §3/§10", not the
  later §14 R4-AMD/§20 citations of its half-range rule.)
- **R-15 DTLBProbeCL self-containment.** `:3` still names its parent as
  `[LSQ_Block_Spec.md]` — the file Block `:605` dispositions "**deleted** —
  replaced by this spec"; `:106` opens `## 5. Simplifications (TODO)` (a
  pre-ADR-0043 TODO heading) in a file Block `:612` attests as "**kept +
  amended**"; the parent attestation "the amended v1 DTLBProbeCL"
  (`LSQv2_LSQParentCL_SubBlock_Spec.md:9`) is false — **0** amendments landed
  (this file's last commit predates every ADR 0043 ruling). Block `:212` also
  leans on "the DTLBProbeCL addendum owns the arbitrated service" for the one
  obligation §15 R3 did not itself specify.

---

## 5. Full requirement checklist

| # | Requirement (ADR ref) | Home | Verdict | Evidence |
|---|---|---|---|---|
| R-1 | C-10: `translate_req.is_load` → 3-valued `cmd ∈ {ld, st, atom_w}` | DTLBProbeCL E2 addendum (ADR `:104`) | **MISSING** (no artifact) | `DTLBProbeCL:17/:23/:56/:64/:66/:67` (`is_load: bool`, `cmd`=0, `atom_w`=0); callers upgraded at `Block:286`, `Parent:85`, `LoadUnit:69`, `StoreUnit:116`; `find *addendum*` = 0; tracked `status.md:2614` |
| R-2 | E2 slice: `memory_type` + epoch stamp on `translate_result`, probe-skip, walk-drain signal name | same addendum (`Block:311/:476/:612`) | **MISSING** | `DTLBProbeCL:48` = 5-field `translate_result`; `memory_type`/`epoch`/`tlb_hint`/`skip` = 0 in file; consumers ready at `Block:277`, `LoadUnit:39`, `LRQ` |
| R-3 | §15 R3: `DTLBPorts = 7` (all specs agree) | Block §2.3/§2.6 + DTLBProbeCL | **CONTRADICTED** | `Block:212/:248` = 7; `Parent:85` = 7; `StoreUnit:284` = 7; **`DTLBProbeCL:17/:108` = "upper bound … 5"**; `LSQ_Block_Spec:1226` = 5 (dispositioned deleted, `Block:605`) |
| R-4 | §1 B-6: ReadOperand (Phase A) produces `base_vaddr`/`stride`/`idx_operand`/`vma_mask` | `ReadOperand_Block_Spec.md` | **MISSING** | 0 hits for all five names + `execute_vec*`/`vector`/`VLEN`; only scalar `lsq_execute_base_data`/`_store_data` (`:81/:82`, §3.5 `:362`); claims at `Block:350/:377/:364/:365`, `LoadUnit:16/:59/:115`, `StoreUnit:16/:54`, `VectorLSQ:23/:125/:171`, `Parent:55/:195`; plan-set `refinement:275` |
| R-5 | §20: `entry_id`, `mb_index`, `dest_vec_reg`, reservation-echo validation ride the IQ entry | `IQ_Block_Spec.md` ("requirement, not an edit") | **MISSING** | IQ census: all four = 0, `uop` = 0; field table `IQ:409`–`:430` has none; `CONTEXT:171` unchanged; claims at `Block:177/:726`, `VectorLSQ:6/:12/:70/:101`; tracked `status.md:25/:2615` |
| R-6 | §20: the entry is addressed by `iq_local_id`/`cluster_id` "every execute port carries" | the E4a vector port rows | **CONTRADICTED** | `Block:364/:365` carry neither; `LoadUnit:59`, `StoreUnit:54`, `VectorLSQ:47/:48` same; scalar rows `Block:274/:275` do; `grep` = 0 |
| R-7 | §6a/§11 E4b + plan-set E4(b): `create_vec_load` bundle variant reaches WriteBack | `WriteBack_Block_Spec.md` §1.2 | **MISSING** | `Block:284`, `MergeBuffer:19/:39/:56`, `Parent:70` (W15) declare it; `WriteBack:49`–`:60` has `lsq_execute_resp_result : RegDataWidth`, `create_vec_load` = 0; plan-set `:389` still lists the bundle frozen; Block §8 does not disposition WriteBack |
| R-8 | §14 G-2: the 5th frozen-port extension recorded in the interface contract | plan-set-1 §1.4 (`:382`–`:401`) | **PARTIAL** | table rows = E1–E4 only (`:396`–`:401`); correction lives in preamble `:50`; `grep E5` in ADR 0043 = 0 while `Block` = 5 (+ PSQ/LoadUnit) |
| R-9 | §16 `g-cc-split` / §20 M5: store tag = `idx`(=VSQ id) + `is_frag1` line index | DTLBProbeCL's tag description | **CONTRADICTED** | `DTLBProbeCL:17` additive "LQSize+SQ index"; `is_frag1` = 0 in file; correct forms at `LSQ:155`, `Block:132/:139` |
| R-10 | `VecDispatchPorts` rename — a ruling exists, or none claims one | status / Block §2.3 | **PARTIAL** | exactly 2 set-wide hits; **no citation claims a ruling**; current name `VLoadPorts` (`Block:215`, `VectorLSQ:46`); `status.md:47` still says "needs a ruling" |
| R-11 | §10: supersede ADR 0041's PSQ-slot placeholder shape (marker + no live spec) | `adr/0041-…md` + the LSQv2 set | **APPLIED** | `ADR 0041:12` full supersession block ("Superseded (partial) by ADR 0043 §10"); no live PSQ-slot placeholder text — struck at `Parent:18`, noted at `PSQ:200`, `Block:298/:539/:688`, `VSQ:190/:254`, `StoreUnit:117`, `TB:92` |
| R-12 | §14 R4-AMD/§20: ADR 0042's cyclic half-range is consistent with the VSQ discipline | `adr/0042-…md` | **APPLIED** (S3 residue) | `ADR 0042:5` "Extended by ADR 0043 §3/§10"; `:81`–`:82` `0 < ((sq_snap − store_sq_alloc) mod 2·SQSize) < SQSize` ≡ `Block:58` `is_before`; direction verified identical (store older ⇒ older than the snapshot); `VSQ:30/:155/:159` cite it correctly; residue = the `extended`-counter token (S3) |
| R-13 | §10 C-2: `amo_old_value(sq_phys_idx, data, size)` + Q-5′ pair transport need **no** external change | LSQ-internal | **APPLIED** | caller `LoadUnit:84/:206`, callee `StoreUnit:57/:101/:147`, route `Parent:73` (W18) + `:74/:75` (W18a/W18b) + `:98/:189`–`:193`; `Block:387/:519`; 0 hits in WriteBack/ReadOperand/PhysRegFile/Scoreboard/IQ/O3_Execution (WriteBack's "AMO old value" at `:57` is the unrelated `lsq_execute_resp` payload) |
| R-14 | Top/execution specs' LSQ-facing text (`O3_Execution`, `PhysRegFile`, `Scoreboard`, `top_spec`) | — | **APPLIED / N-A** | `O3_Execution`: 0 × `LSQv2`/`execute_vec`/`base_vaddr` (v1 `insert_load`/`executeLoad` rows are pre-existing v1 content, not ADR 0043 obligations); `PhysRegFile:383/:406` and `Scoreboard:23/:114` are ADR 0033 notices untouched by 0043; `top_spec` has no DTLB/ReadOperand/Phase-A text (0 hits) |
| R-15 | Self-containment of the one live non-LSQv2 LSQ child | `DTLBProbeCL_SubBlock_Spec.md` | **CONTRADICTED (hygiene)** | `:3` parent = the file `Block:605` deletes; `:106` "Simplifications (TODO)" in a file attested "kept + amended" (`Block:612`, `Parent:9`); 0 amendments landed |

---

## 6. Flags for the architect — obligations with **no home at all**

These are the most serious: not "unapplied in a named file", but **no file owns
the work**. Each names where the obligation *should* live and why nothing does.

1. **The DTLBProbeCL E2 addendum (R-1 + R-2 + R-9, one artifact, three
   obligations).** The ADR names the owner four times — §10 C-10 `:104` ("owned
   by the DTLBProbeCL E2 addendum"), §17 `g-P4` `:194` (walk-drain name),
   §14-E2 (`Block:311` "the addendum owns its E2 slice"), plan-set refinement
   `:64`/`:60` ("after the DTLBProbeCL E2 addendum (M13) is written") — and the
   artifact does not exist (`find`/`grep` = 0). The file it should amend
   (`DTLBProbeCL_SubBlock_Spec.md`) still carries the pre-ruling `is_load`,
   the 5-wide `DTLBPorts`, the pre-ADR-0022 tag formula, a 5-field
   `translate_result`, and a deleted file as its parent. **Registered** in
   `status.md:2614` as OPEN with "blocks Batch MEM"; **no owner, no plan-set row
   that schedules authoring it, no date.** This is a *documentation-debt* claim
   (`LSQv2_TestbenchInjection_Spec.md:175`, `Parent:156`) used to discharge
   obligations that are in fact load-bearing (C-10's fault class, `C_TM`'s wake,
   the arbitrated service width).
2. **ReadOperand's vector operand production (R-4).** Required by ADR §1,
   by the refinement plan's Gate-1 "primary vector deliverable" (`:162`–`:168`),
   and asserted by five LSQv2 specs — yet **no `Homes:`-style list anywhere
   includes an edit to `ReadOperand_Block_Spec.md`**: the plan-set's own home
   list for B-6 ("Block §3.1, LoadUnit §1.1/§2/§3.10, StoreUnit §2/§3.8,
   DTLBProbeCL addendum", `:64`) omits it; plan-set-1 never mentions ReadOperand
   at all; `CONTEXT.md` has no B-6 or vector-operand term record; `status.md`
   has **no** entry for it (grep = 0). **This is the only one of the three
   no-home items that is not even registered as open** — it is invisible to
   every register in the repo.
3. **The §20 IQ-entry record split (R-5 + R-6).** Recorded "as a requirement, not
   an edit" in the ADR and repeated at `Block:177/:726` and `VectorLSQ:6/:70`,
   but no file implements or schedules it: `IQ_Block_Spec.md` has 0 of the four
   fields, no write edge exists, and the two vector ports lack the
   `iq_local_id`/`cluster_id` the addressing argument assumes. Registered
   (`status.md:25`, `:2615`) as needing "**a ruling (owner + mechanism), not a
   spec edit**" — i.e. the architect must decide whether the IQ gains four
   fields plus a dispatch write edge and two vector-port id fields, or §20's
   three-way split is re-designed. Until then VectorLSQ's per-uop record-free
   argument (G-11) rests on a carrier that does not exist.
4. **(New, R-7)** `lsq_execute_resp`'s E4(b) `create_vec_load` variant has no
   sink declaration in `WriteBack_Block_Spec.md`, and plan-set-1 §1.4 still
   lists that bundle as frozen (`:389`) with no E-row naming the WriteBack edit;
   Block §8's disposition table does not list WriteBack as "kept + amended".
   Add WriteBack §1.2 (and an E4/E5-row note in plan-set-1 §1.4) to the obligation.

**Not a flag (checked and clean):** ADR 0041's supersession marker and every
LSQv2 placeholder site (R-11); ADR 0042's half-range consistency with the VSQ
discipline (R-12); C-2's `amo_old_value`/pair transport needing no external edit
(R-13); `O3_Execution`/`PhysRegFile`/`Scoreboard`/`top_spec` carrying no
LSQv2-facing obligation (R-14); and no citation anywhere claiming a ruling for
`VecDispatchPorts` (R-10).
