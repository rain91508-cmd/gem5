# External-owner dependencies (LSQv2 set → other blocks' specs) — LSQv2 review 2026-10-09
Verifier: V11 (Phase-2 adversarial). HEAD `720fef444f`, branch `pycpu`. All `file:line` verified by
`Read`/`awk NR==`/`grep -n` at HEAD during this session. Review-only: no file edited but this report.

## Verdict
Six of the eight claims are factually **sustained at HEAD**; one (**F-03**, the dispatch-echo
addressing) is **partly refuted** — the write edge and the IQ-side fields DO exist (`Block:301`,
`Parent:54`, `IQ:423-427`) — but the *address half* of that echo has no producer on the dispatch
edge, which is the real defect and is outside the 15 files. **F-04**'s "implementer must invent the
split" framing is **refuted** (the split formula, `field_idx`, `chunk_idx`, `nsLsElem` and the
`vl`/`vstart` granularity are all ruled in-set at `Block:157`/`Block:332-343`/`VectorLSQ:81`/
`TBInject:65`), but its factual core — decode/rename carry **zero** of the split vocabulary — is
confirmed, so it is an un-owned obligation, not an LSQ-side BLOCKER. The v1/v2 authority question
(F-10) resolves as: **both A15 and A16 are right and they are the same defect** — the composition
layer (`O3_Execution_Spec.md:3`, `top_spec/*`, `IEW_Block_Spec.md`) has **0** `LSQv2`/ADR-0043
markers and routes a reader to v1, while v1 itself still asserts "THIS spec is authoritative"
(`LSQ_Block_Spec.md:10`); the LSQv2 set's own retirement of those files is future-dated
("(cutover, Batch 8)", `Block:634-642`), so the deferrals dangle **after** cutover, not before it.
`status.md`/`CONTEXT.md` carry **no** §20 G-7/G-8 registration rows (ADR:261 required them).

## Findings

### F-01 (=A15 F-04) INSUFFICIENT-NEW-HOME-NEEDED [MAJOR][C,A] — V9's split delegation is un-owned at its named home
- Where: `Block:24` (V9); owner files `Decode_Block_Spec.md`, `Rename_Block_Spec.md`,
  `Fetch_Block_Spec.md`, `Frontend_Block_Spec.md`, `Dispatch_Block_Spec.md`. **Outside the 15 files.**
- Quote (`Block:24`): "**Vector uop split belongs to decode+rename (V9); the LSQ consumes VLEN-sized
  uops and owns the flows inside them** … decode/rename work (Batch VEC-D) proceeds in parallel
  against that frozen contract (V14)."
- Quote (`Decode:369`): "Decode does not perform micro-op expansion (**happens in Fetch**) or
  serialization handling (happens in Rename)." → Decode disclaims **and** re-delegates to Fetch,
  which is itself silent: grep below.
- Greps: `uopNum|vecMode|nsLsElem|VLEN|uop_idx|uop` → **0 in all five files** (`grep -o -i 'uop'`
  count 0/0/0/0/0; `vector` count 0 in Decode **and** Rename; `VEC_` 0 in both). Fetch's only
  micro-op text is `delayedCommit`/fault-NOP bookkeeping (`Fetch:209,906,920`), never RVV splitting.
- Claim refuted in part: the split is **not** left to invention. `Block:157` rules
  `uopNum = min(max(1, LMUL×EEW/SEW, LMUL) × (nf+1), 8)` + the `LMUL × (nf+1) ≤ 8` decoder
  contract; `Block:332-343` declares `nsLsElem`, `field_idx` ("decode splits the segment's (nf+1)
  fields across uops"), `chunk_idx`; `VectorLSQ:81` rules the SEGMENT `nsLsElem = VLEN/EEW`;
  `Block:335`+`VectorLSQ:70` (G-13) rule `vl`/`vstart` as the instruction-level decode-time CSR
  snapshot; `TBInject:65` has the harness **emit the decode-side split itself**.
- `VECTOR_LMUL_UOP_SPLITTING_REQUIREMENTS.md` is **NOT** the designated home: header line 1-3 =
  "# Vector LMUL uop Splitting — Requirements (Deferred) / **Status:** Deferred (not implemented in
  Round 3 FUPool CL) / Date 2026-07-05"; it *recommends* "Option A: decoder-level uop splitting"
  (:19-21, :59-61) but rules nothing, and the LSQv2 set never cites it —
  `grep -rn "VECTOR_LMUL_UOP_SPLITTING" docs/**/*.md` → only `superpowers/o3_execute/ROUND3_REVIEW.md:10,132`
  and `reviews/lsqv2-full-review-2026-10-09/A6-parent-vector-tb.md:385`. **Zero hits in the 15 specs.**
- Why it is still a defect: an obligation with a frozen consumer contract and **no producer-side
  requirement row** in the named owner's spec, plus a plan (`2026-10-02-plan-set-lsq-v2.md:529-533`)
  that schedules VEC-D as *code* work "against the frozen hand-off contract in E4(a)" — no plan item
  authors Decode/Rename text. Axis C.
- Fix direction: one requirement row each in `Decode_Block_Spec.md` (split factor = Block §2.1's
  `uopNum`, emission of `uopIdx`/`field_idx`/`chunk_idx`, `vl`/`vstart` snapshot as
  instruction-level, illegal-instruction rejection above the 3-bit range) and `Rename_Block_Spec.md`
  (`nsLsElem` computed per uop — `Block:334` already says "rename-computed", which Rename never
  mentions); or promote/replace the Deferred LMUL doc as the normative home and cite it from `Block:24`.

### F-02 (=A15 F-03) PARTLY REFUTED → INSUFFICIENT-NEEDS-ARCHITECT-RULING [BLOCKER][B,C,A] — G-5(i)'s echo exists but its address half has no producer
- Where: `Block:301`, `Block:383-385`, `Block:280-281`, `Block:273/276`, `Parent:54`, `IQ:423-427`,
  `Dispatch:47-60`. Producer side is **outside the 15 files** (Dispatch/IEWControl).
- Refutation of the claim as filed: the write edge is **not** "wired nowhere" any more, and the pair
  is **not** absent from the record split. `Block:301` declares the port:
  "| `iq_dispatch_echo` (W1's payload) | out | CallerIfcCL | `(cluster_id, iq_local_id, entry_id,
  mb_index, dest_vec_reg)` … the first two fields address the entry, the last three are what is
  written. **ADR §20 G-5 (i)**". `Parent:54` (W1): "**for a VECTOR uop the row carries `{cluster_id,
  iq_local_id, entry_id, mb_index, dest_vec_reg}` — this row IS the dispatch echo**". `IQ:423-425`
  declare the three written fields and `IQ:427` the addressing. So "IQ:427 + record split
  insufficient" is wrong as stated; `Block:385`'s "declared here and wired nowhere" is itself now
  stale prose against `Parent:54`, which is a *consistency* defect (axis B), not the claimed gap.
- Sustained core — the ordering problem is real and one level earlier than the claim puts it: the
  echo's **address half has no documented source on the dispatch edge.** `Block:280-281`
  (`insert_load`/`insert_store`, the only dispatch IN ports) carry
  `(… rob_idx, alloc_no, dispatch_slot, sre_id)` + `VecLSQUop` — **no `cluster_id`, no
  `iq_local_id`**; `VecLSQUop` (`Block:332-358`) likewise; `Dispatch:51-54` is
  `lsq_insert_load_*`/`lsq_insert_store_*` only. Greps: `grep -c cluster_id Dispatch_Block_Spec.md`
  = **0**, `grep -n 'cluster_id\|iq_local_id' IEWControl_Block_Spec.md` = **no output**, and
  `grep -rn "cluster_id" *.md | grep -i dispatch` returns only the LSQv2/IQ rows that *consume* it.
- Quote (`Block:273`): "the one exception is `cluster_id`/`iq_local_id`: **ADR §20 G-5 (ii) adds that
  pair to both vector rows** — §3.5(a) — so the IQ entry the pair names is addressable **at vector
  issue** too" — i.e. G-5(ii) is *issue*-time, one edge after the *dispatch*-time write. The ADR says
  the same (adr:238 "…the LSQ already addresses it by the `iq_local_id`/`cluster_id` every execute
  port carry", and adr:261 "`Block §3`'s own census says `iq_local_id`/`cluster_id` live on the
  scalar ports *'not on the vector ones'*").
- Consequence chain: premise (echo payload needs the pair at dispatch, `Block:301`) → inference (the
  only dispatch IN ports lack it, `Block:280-281`) → contradiction (`IQ:427` "the W1 echo writes
  these fields" is unsatisfiable; therefore `Block:181`/`VectorLSQ:70`'s "the IQ's own depth is the
  bound" is still not discharged). BLOCKER for G-5's sizing argument, not for the LSQ ports.
- Fix direction: name the producer — either append `cluster_id`/`iq_local_id` to `insert_load` /
  `insert_store` (Dispatch/IEWControl must supply them, i.e. an out-of-set edit), or have the IQ
  return the allocated `(cluster_id, iq_local_id)` on the insert and route it into the LSQ pending
  table (W18a), and delete the stale "wired nowhere" clause at `Block:385`.

### F-03 (=A15 F-06) INSUFFICIENT-NEEDS-ARCHITECT-RULING [MAJOR][C,A] — §20 G-4's `(rob_idx, uop_idx)` boundary has no producer
- Where: `Block:289`, `Block:562`, `Block:294`, `Parent:97/119-131/36`. Producer files
  `ROB_Block_Spec.md`, `Commit_Block_Spec.md`, `IEW_Block_Spec.md`, `IEWControl_Block_Spec.md` —
  **outside the 15 files.**
- Quotes: `Block:289` "| `ic_squash` | in | CalleeIfcCL | `(squashed_num, tid=0, boundary_pos=None)` |".
  `Block:562` "**The boundary this port hands down is the architectural pair `(rob_idx, uop_idx)` —
  one boundary key for the whole fan-out.** `boundary_pos` is that pair **expressed in the receiving
  queue's own key space**". `Parent:97` FF is declared "`(rob_idx, uop_idx)` … latched at the
  `ic_squash` edge as the **boundary pair**" — from a port that carries one scalar position and no pair.
- Greps (`grep -c` of `uop_idx`): ROB **0**, Commit **0**, IEW **0**, IEWControl **0**, Dispatch **0**,
  IQ **0** (`uopIdx` 0 everywhere; `grep -oic uop` → ROB/Commit/IEW/IEWControl/Dispatch = **0**).
  `Commit:39` is the boundary the real pipeline actually has: "| `ic_squash_rob_idx[MaxThreads]` |
  ROBIdxWidth | **ROB slot of the instruction the squash is anchored at**" — instruction granularity
  only, and under D-1=B one ROB entry = all siblings. `Block:294` `violation_signal`
  `(tid, load_seq, load_pc, load_rob_idx, load_sre_id, kind)` carries no uop half either, so the
  LSQ cannot name the violating sibling outward and get it back.
- §20 G-4 did **not** assign an external producer — quoting the ruling's homes (adr:258):
  "**Homes:** LRQ §3.5 (the free rule) and §1.3 (squash_cancel payload), RAR §3.3, RAW §3.2, LoadUnit
  §1.2 (the kill-filter payload), MergeBuffer §3 (stale-arrival filter), VectorLSQ §3 (record clear),
  Parent §3.2 — the **WHOLE squash/redirect fan-out table**, row by row … Block §6.6 (the boundary
  signature), Block §7 … · StoreUnit §1, VirtualLoadQueue §1/§3". Every home is in-set. Only the
  testbench invents the value: `TBInject:104` "the **`rob_idx` boundary** and the **uop granularity**
  (`(rob_idx, uop_idx)` when a specific sibling uop is the boundary)".
- Why MAJOR not BLOCKER: the set's in-side is coherent (`Parent:119-131` expands the pair row by row,
  `VectorLSQ:132` consumes the flushed set); the missing party is the ROB/Commit origin. Axis C.
- Fix direction: either a Commit/ROB obligation row (`ic_squash_*` gains the uop half, or
  `boundary_pos` is declared the authoritative form end-to-end and `Parent:97`'s pair is derived by a
  stated rule — e.g. `uop_idx = uopNum−1` of the boundary instruction from `ls_insts[rob_idx]`), or
  add the uop half to `violation_signal`/`Block:294` so an LSQ-originated nuke can name the sibling.

### F-04 (=A15 F-05) CLAIM SUSTAINED [MAJOR][C] — commit-driven retire/`nonSpecInstReady` has no Commit-side row and defers to a file the set deletes
- Where: `Block:287`, `Block:288`, `Parent:67`, `Parent:153`, `Parent:275`, `Commit:334`,
  `Block:634-642`. **Outside the 15 files** (Commit's interface tables).
- Greps: `grep -rn "commit_loads\|commit_stores\|nonSpecInstReady" docs/block_spec_cl/*.md` → in
  `Commit_Block_Spec.md` the **only** hit is line **334**; no interface-table row anywhere in Commit.
  IEW/IQ/Dispatch hits are the v1/IQ-MDU forms.
- Quote (`Commit:334`): "> `nonSpecInstReady`→`non_spec_release`, never by `commit_stores`
  (**LSQ_Block_Spec §1.13/§3.5**)." — and the actual definitions of all three ports live in the v1
  file at `LSQ_Block_Spec.md:67,75,76,77` ("### 1.3 IEW Control / Commit → LSQ: `commit_loads` /
  `commit_stores` / `ic_squash`"), which the v2 set declares dead: `Block:634` "## 8. v1 Delta and
  Retirement (**cutover, Batch 8**)", `Block:638` "| `LSQ_Block_Spec.md` | **deleted** — replaced by
  this spec |".
- Consumer side IS specified (so the gap is purely ownership): `Block:287`
  "`commit_loads` / `commit_stores` | in | CalleeIfcCL | `(tid, youngest_seqnum, retire_pos)`",
  `Block:288` "`nonSpecInstReady` | in | … `(rob_idx)`", `Parent:67` W12, `Parent:153`,
  `VLQ:37` `pop_by_retire_pos`.
- Consequence assessed: the claim **follows at trigger level, not as a contradiction**. §20 G-10's
  setter is routed on that signal (`Parent:275`: "**the rob-keyed ROB-head walk is the resolver** —
  … on a placeholder whose anchor `rob_idx` matches with **`nonSpecInstReady` asserted** it fires
  `set_barrier_processed(tid, vsq_id)`"), and G-21's "FREE/DEALLOC follows RETIRE" is delivered by
  `commit_stores` → the VSQ retire walk (`Parent:153`). Both mechanisms therefore have an external
  trigger whose only documentation is a pointer into a file the set marks deleted. MAJOR.
- Fix direction: give `Commit_Block_Spec.md` §1 rows for the three callees (timing + payload), and
  re-point `Commit:334`'s citation at `LSQv2_Block_Spec.md` §3.1/§6.5 + `Parent` §3.3.

### F-05 (=A15 F-08) CLAIM SUSTAINED [MAJOR][D,B] — `old_vd` reads the NEW physical register; the template is provably unreachable
- Where: `ReadOperand:103`, `ReadOperand:105`, `Rename:67`, `Rename:64`, `Block:351`, `MB:92/94/95`.
  **Outside the 15 files** (Rename/ReadOperand are not LSQv2-set members).
- Quote (`ReadOperand:103`): "| `old_vd` | `VLEN` | RO → LSQ | **Pre-write value of the uop's
  destination vector register `dest_vec_reg`** — the template the MergeBuffer assembles against …"
  and `:105` "All five are read on **§1.2's `rf_read`** … driven in the **Execute cycle**, i.e. inside
  Phase A … no LSQ block may re-read a register to recover it."
- Quote (`Rename:64`): "| `ri_inst_phys_dest_reg[MaxDestRegs]` | PhysRegIdWidth × MaxDestRegs | **New
  physical destination register IDs** |" — the only dest identity reaching IEW, hence
  `dest_vec_reg` = the newly allocated register (`Block:351`: "the uop's destination vector register").
- Quote (`Rename:67`): "**`prev_phys_reg` is no longer forwarded to IEW** … Rename still computes
  `(newPhys, prevPhys)` internally to derive `allocated_new = (newPhys != prevPhys)`, but **discards
  `prevPhys` after the comparison**."
- Chain: premise (the architectural template is in `prevPhys`) → `Rename:67` discards it and `Rename:64`
  forwards only `newPhys` → therefore the Phase-A `rf_read` of `dest_vec_reg` returns a
  free-list-recycled register's stale content (Rename:618 `Scoreboard.unset(new_phys)` confirms the
  new id is a freshly-allocated one), which `MB:92/94/95` then splice into the destination as the
  `< vstart`, masked-off and tail bytes. The read **cannot** return the right value for any
  `vma/vta` non-aggressive or `vstart>0` case. MAJOR (silent data corruption, mechanism as written is
  unsound) — not BLOCKER because it is fixable with one carrier decision.
- Fix direction: pick a carrier for the template and state it in both files — either re-forward
  `prev_phys_reg` for vector memory dests (Rename §1.2 exception), or declare vector loads
  dest-in-place (no rename of `vd`, so `dest_vec_reg == prevPhys`) and assert it.

### F-06 (=A15 F-09) CLAIM SUSTAINED [MAJOR][B] — `rf_write_data` width formula contradicts the same file's VLEN rulings
- Where: `WriteBack:108` vs `WriteBack:65`, `:561-562`, `:898`, `:968`, `:982`. **Outside the 15 files.**
- Quote (`WriteBack:108`): "| `rf_write_data[class][WritePorts[class]]` | **Σ_c (WritePorts[class] ×
  RegDataWidth)** | Result data per (class, port) pair (from … `create_vec_load.data`, **which is
  `VLEN` bits** and routes to `class = VecReg`, §1.2; ADR 0043 §20 G-8) |" — the Width cell and its own
  Description cell contradict each other **in one row**.
- Corroborating quotes: `:65` "`create_vec_load.data` | `VLEN` | … **This is the
  `rf_write_data[VecReg][p]` of §1.5**"; `:561` "result_data: [{valid: 1, data: c.data}] # **VLEN bits**
  — the whole write"; `:898` "`rf_write_data[VecReg][p] = data (VLEN bits)`"; `:968` "`VLEN` … sizes
  `create_vec_load.data` (§1.2) **and therefore `rf_write_data[VecReg]` (§1.5)**".
- Arithmetic (tiers from `Block:33`/`Block:156`: `VLEN = 128 / 256 / 512`): with
  `WritePorts[VecReg] = 1` (`:116` `min(WBWidth, IssueWidth_Vector + IssueWidth_Mem)`) the declared
  budget is `1 × RegDataWidth` = **64 bits** at RV64, against a required **128 bits** at the parity
  tier → a 2× shortfall; 4× at VLEN=256, 8× at VLEN=512. Nothing in the set re-derives the width
  (`grep -rn "RegDataWidth" docs/**/*.md` finds no per-class widening anywhere; the only LSQv2-side
  acknowledgement is the prose cell). So G-8 closed the **control flow** (`WriteBack:507` "one fired
  uop contributes exactly one `rf_write_req_valid[VecReg]`") and the **bound** (`:982`
  `assert(VLoadPorts <= WritePorts[VecReg])`) but not the **wire**.
- Fix direction: make the width per-class — `Σ_c (WritePorts[c] × DataWidth[c])` with
  `DataWidth[VecReg] = VLEN`, `DataWidth[else] = RegDataWidth` — at `WriteBack:108` (+ `PhysRegFile`
  write-port width). Out-of-set.

### F-07 (=A15 F-10, reconciled with A16) CLAIM SUSTAINED — future-dangling deferrals; the composition layer routes to v1 only
- All eight deferral cites verified at HEAD:
  `ReadOperand:74` ("ReadOperand drives the LSQ execute request to enter Phase B2 …"), plus
  `ReadOperand:4` sibling list `[LSQ_Block_Spec.md]` and `ReadOperand:718` "LSQ Phase B2 (EA calc +
  D-Cache access, **LSQ §4.1 timing**)"; `WriteBack:51` "**Authoritative timing is LSQ §4.1**";
  `WriteBack:624` "WriteBack defers to **LSQ §4.1** for memory result timing"; `Dispatch:47`
  "the LSQ is the consumer (see **[LSQ_Block_Spec.md] §3**)"; `IEW:125`
  "[**LSQ_Block_Spec.md**] (Phase B2)"; `IEW:185` "[**LSQ_Block_Spec.md §3.3**] (load_retry/load_block)";
  `IEW:283` "[**LSQ_Block_Spec.md §3.9**] (SC/AMO)"; `IEW:390` "[**LSQ_Block_Spec.md**] — Phase B2 memory access".
- Deletion declaration verified: `Block:634` "## 8. v1 Delta and Retirement (**cutover, Batch 8**)",
  `Block:638-642` = the five `| … | **deleted** |` rows.
- A16's leg verified: `O3_Execution_Spec.md:3` child list names `[LSQ_Block_Spec.md]` only;
  `grep -c "LSQv2" O3_Execution_Spec.md` = **0**, `grep -c "0043"` = **0**; same 0/0 for
  `IEW_Block_Spec.md` and both `top_spec/*.md` (`top_spec/HW_Friendly_O3_Architecture_Spec.md`
  carries v1 `lsq_insert_*`/`lsq_execute_*` signal tables at :1580, :2985, :3001); all five v1 files
  carry **0** `LSQv2` and **0** `0043` hits; and `LSQ_Block_Spec.md:10` still ends "Where a target
  model diverges from the current implementation, **THIS spec is authoritative**".
- **Adjudication: both reviewers are right; they are the same defect seen from two ends.** The v1
  files are not *yet* deleted (cutover = Batch 8), so no cite is a 404 today — the live hazard is
  **authority**, not resolution: a reader following the composition layer lands on v1, whose header
  self-declares authoritative and which contains no vector/cflow/PSQ/ORB/NSQ machinery at all. The
  files that DO point at v2 are `IQ_Block_Spec.md`, `WriteBack_Block_Spec.md`,
  `ReadOperand_Block_Spec.md`, `DTLBProbeCL_SubBlock_Spec.md` (grep-verified `LSQv2` hits) — i.e. the
  amendment layer is wired, the composition layer is not.
- Severity: MAJOR (axis C + E), fixable **only outside** the 15 files; the LSQv2 set itself is
  internally honest about the retirement plan.
- Fix direction: repoint `O3_Execution_Spec.md:3`, `IEW:125/185/283/390`, `Dispatch:47`,
  `WriteBack:51/624`, `ReadOperand:4/74/718` at `LSQv2_*`; and stamp the five v1 files with a
  "superseded by LSQv2 at cutover" header that overrides `LSQ_Block_Spec.md:10`'s self-declaration.

### F-08 (=A12 F-01 external leg + A11 F-06) CLAIM SUSTAINED [MINOR→MAJOR by ADR mandate][A] — §20 G-7/G-8 were never registered
- ADR mandate (`adr:261`, verbatim): "**§20 G-7 / G-8 — ReadOperand's vector operand set and
  WriteBack's `create_vec_load` sink each get an OWNER and a BLOCKING BATCH** … **RULED:** both are
  registered with a **named owner and a blocking batch** in `status.md`, `CONTEXT.md` and this ADR's
  homes list … Recording them as bare ADR debt lines with no owner is **rejected**".
- Greps: `grep -n "G-7\|G-8" docs/status.md` → :27 "(`G-1`…`G-19`, `G-7`/`G-8` share a bullet)",
  :17 prose, :1040/1064-1072 (the §14 G-batch), :2645, :2654 — **no Open-Issues registration row**,
  no owner, no blocking batch. `grep -n "G-7\|G-8" superpowers/o3_execute/CONTEXT.md` → **728/729/
  791/792 only**, and `CONTEXT:791-792` uses those ids for the **§14 pair**:
  "**G-7 `tlb_walk_done` splits** …" / "**G-8 `promoted()` folds into visibility** …".
  So the §20 pair has no CONTEXT entry, and a reader who greps the id lands on the wrong mechanism
  (the id-collision class ADR §20 itself rules must be disambiguated, adr:232).
- Note the substantive work **was** done: `ReadOperand:84-105` carries the five-field vector set
  ("ADR 0043 §1 … §20 G-7") and `WriteBack:64/65/507/555-570/968/982` carries the `create_vec_load`
  sink. The defect is the missing registration + the colliding ids, not the missing mechanism.
- Fix direction: two `status.md` Open-Issues rows with owner/batch, and CONTEXT entries keyed with a
  section prefix (`§20 G-7 ReadOperand vector operand set` / `§20 G-8 WriteBack vec sink`) so they
  cannot be read as the §14 pair.

## Checked and clean
- `Block:24,157,181,273,276,280,281,287,288,289,294,301,332-358,374,375,377,383,385,387,562,634-642,718,758`
  read at HEAD; `Parent:36,54,55,56,67,97,119-149,153,265,275`; `IQ:407,423,424,425,427,1278`;
  `VectorLSQ:70,81,132,173,183,235,245`; `TBInject:9,15,25,64,65,104,106,162`;
  `ReadOperand:4,74,84,95-107,718`; `WriteBack:51,64,65,108,116,507,555-570,624,896-898,968,982`;
  `Rename:64,67,81,164,618`; `Commit:39,40,51-63,334,338`; `Dispatch:47,51-60`; `IEW:125,185,283,390`.
- Confirmed present (not re-litigated, per A13/A15): `IQ:423-425` record-split fields + `IQ:427`
  write-edge note; `IQ:1278` `VectorLsIqSize`; `Block:301` `iq_dispatch_echo`; `WriteBack:65`
  `create_vec_load.data`; `ReadOperand:99-103` five vector operands; `Parent:54` W1's five-field echo.
- A13's point is corroborated: `Block:385` still asserts "Until that row carries them, ADR §20 G-5 (i)
  is **declared here and wired nowhere**" while `Parent:54` already carries them — a stale
  self-referential gate (axis B), reported inside F-02 rather than as a new finding.

## Not covered / out of reach
- DTLBProbeCL E2/G-6 sufficiency, and every in-set (non-external) finding: other slices.
- Whether `RegDataWidth`/`WritebackWidth`/`IssueWidth_*` numeric defaults exist anywhere: no
  definition row found in `block_spec_cl/` (`grep -rn RegDataWidth` returns only usage sites), so the
  64-bit RV64 assumption in F-06's arithmetic is a stated assumption, not a quoted constant.
- No CL model or test was run (brief §8). No file outside this report was modified.
- Items **outside the 15 files** and therefore not fixable by editing the LSQv2 set: all of F-01
  (Decode/Rename), F-02's address half (Dispatch/IEWControl), F-03's boundary producer (ROB/Commit),
  F-04 (Commit), F-05 (Rename/ReadOperand), F-06 (WriteBack/PhysRegFile), F-07 (composition layer),
  F-08 (status.md/CONTEXT.md). Only F-02's stale `Block:385` clause and F-03's `Block:294` carrier
  are editable inside the set.
