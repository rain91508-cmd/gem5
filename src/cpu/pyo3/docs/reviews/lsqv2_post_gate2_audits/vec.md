# Fresh clause-by-clause audit — VectorLSQ / MergeBuffer / StoreSetCL / TestbenchInjection

Repo `/home/chenpeng/gem5_workspace2`, HEAD `ad9903b463`, docs-only. Authority: ADR 0043 §1–§13.
All line cites verified against live text at HEAD. Fixlogs/prior reviews used only as candidate lists.

Legend: FID = fidelity defect · CON = contradiction · SC = self-containment · GAP = ADR-silent gap.

---

## H

**H1 · FID/SC · `VectorLSQ:47,48,55` + `MergeBuffer:79,44,45` + `LoadUnit:59,106,117` + `Block:307–310`**
The M18 selector and the whole `uop_id` key exist, per `Block:310`, because "without it neither the `sta_issued`
marking nor the **`mb_index` join** can address a specific uop mid-instruction". The join does not exist in any
payload. `VectorLSQ:55` (the `alloc_slot` echo) is the only statement of how `mb_index` enters the system; the
record holds it (`VectorLSQ:70`); the parent's W2a `vec_exec_context(tid, mb_index, …)` needs it (`Block:323`,
`MB:45`); the cflow return beat and the LRQ `mb_link` carry it (`LoadUnit:79`, `MergeBuffer:46`, `LRQ:81`). But
`execute_vec_load` carries neither `mb_index` nor any `lq_idx` (`Block:307`, `VectorLSQ:47`, `LoadUnit:59`, parent
`W2:52`), and `mb_index` occurs nowhere in the LoadUnit's state or `§3.1a` (`LoadUnit:94,106,112–117`). The
Vector-LDU therefore cannot learn which MergeBuffer slot to scatter into, and neither can the parent's W2a — the
one datum `uop_idx` was added for is unreachable.

**H2 · FID/CON · `VectorLSQ:47,48,70,97,102,109` vs `Block:41`**
The record is keyed `uop_id := (entry_id, uop_idx)` — stores `(vsq_id, uop_idx)`, loads `(lq_idx, uop_idx)`
(`Block:41`; `VectorLSQ:70`). The execute payloads carry `(rob_idx, uop_idx)` only, and `VectorLSQ` says three
times that the uop "is addressed by `(rob_idx, uop_idx)`" (`:47`, `:48`, `:102`, `:109`). Those are two different
pairs, and `rob_idx` is exactly the field `:28` declares useless as a discriminator. No `lq_idx_of(rob_idx,
uop_idx)` lookup is declared anywhere (the store side has `vsq_id_of(rob_idx, uop_idx)`, `VSQ:58`; the load side
has no analogue and `VectorLSQ` never cites one). "the `mb_index` join" (`:47`) and "the addressed sibling"
(`:166`) are therefore operations the spec defines but gives no way to perform. Same root as H1.

**H3 · FID/CON · `MergeBuffer:95,44,174`**
`§3.2 #6` orders same-cycle completions by "oldest `(rob_idx, uop_idx)` first — ascending `uop_idx` breaks the tie
among siblings of one instruction … The slot carries its `uop_idx` **implicitly via `entry_id`** (the VLQ entry id
— allocated in program order per uop)". The stated key and the actual carrier are different fields. Worse, the
*dominant* collision case is not siblings at all: R1-load per-uop writeback means a uop's slot completes on a
bitmap fill, and a single uop's two cflows therefore can never be simultaneously complete (`VectorLSQ:143`:
cflows of one uop complete out of order but only the bitmap defines completion). Hence every same-cycle
completion pair is either two *cflows of one uop* — which share **both** `rob_idx` and `entry_id`, so the stated
key orders them arbitrarily — or two uops of one instruction, undecomposable from `entry_id` (VSQ/VLQ entry ids
are allocated per uop in program order, so ordering *is* decidable from `entry_id` *if* the slot stores it, which
it does — `MB:64`). The spec asserts a key it cannot compute and mis-names the pair that would work.

**H4 · FID · `MergeBuffer:79,92,99` (with `VectorLSQ:70`)**
The stale filter is `rob_idx == slots[mb_index].rob_idx` alone. `MB:79` scopes the only live window to "the non-fof
fault discard": a non-`fof` fault completes the slot while other cflows of the same uop are still in flight
(`§3.4 #4`, `:108`). Freeing is "available for `alloc_slot` from the next cycle" (`:92`, `:127`), and under D-1=B
the **next allocation can be a sibling uop of the same instruction, hence the same `rob_idx`** (`VectorLSQ:28`).
A late beat of the discarded uop then passes the filter and writes its bytes into the new uop's `data_bytes` /
`elem_valid[MaxFlowNum]` (`:68,69`). The idempotence rule (`§3.1 #3`) does not cover it — the bytes belong to a
different uop and the value-equality assert will fire, or (worse, if asserts are off) the sibling completes with
foreign bytes. The `uop_id` is on the slot's own record but not on the beat (`:46`), so the filter cannot be fixed
as written.

---

## M

**M1 · FID/CON · `VectorLSQ:111` vs `ADR:29`** — VectorLSQ declares the record free condition to be "STA completion
∧ STD trigger delivered" and strikes "frees at loop-end ∧ all-STA-acked". ADR §2 (line 29) states the latter
verbatim as the mechanism ("frees at loop-end ∧ all-STA-acked (the entry-driven Nack retry of §11 makes loop-end
safe)"). `Block:204`/`:542` and (per their own text) the response doc carry the strike; ADR 0043 itself was never
amended, and ADR §12's ruling list does not cover it, so the authority text and the spec disagree on a
correctness-relevant free point (early free drops the `elem_to_cflow` map the VStd loop routes through).

**M2 · CON · `VSQ:41` + `StoreUnit:69,159` vs `VectorLSQ:1.1`** — VSQ names **VectorLSQ** as one of the two
producers of `set_executed(tid, uop_id)`, and states `executed` is one of R1-amended's three retire-gate
conjuncts (§13 R5). `StoreUnit:159` claims the same fire for vector stores ("a vector store uop's VSQ `executed`
fires when its delivery completes"). VectorLSQ's §1 CalleeIfcCL/CallerIfcCL tables declare no such output. Either
a missing port (an unset `executed` holds the ROB head forever) or an unwanted second writer; the spec does not
say which.

**M3 · SC · `StoreSetCL:24,65`** — `state_storeList[SQSize]` uses `SQSize`, a symbol from the retired
`LSQ_Block_Spec.md`; `LSQv2_Block:116` names the store entry id `SQIdxW = IdxW(VSQSize)` and there is no `SQSize`
row in Block §2. The same sentence hand-copies `DependentBroadcastWidth` as "= 4" where Block §2.3 owns the value.
(Also present in `VectorLSQ:177`.)

**M4 · SC · `StoreSetCL:24,63,66,67,121`** — `SSITEntries=1024`, `LFSTEntries=64`, `SSID=6`, `StoreSetClearThreshold`,
`strictResetPeriod` are defined only here, though `:24` claims "Sizes: … (Block §2)" and the file header cites
"Parent spec: Block §2 (sizes)". They appear in **no** LSQv2_Block §2 row (verified by grep), so the "single source
of every constant" (`Block:107`) is violated for the whole predictor-config surface. `strictResetPeriod=8192` is
at least flagged as assumed (`:121`).

**M5 · FID/CON · `TestbenchInjection:74` vs `MergeBuffer:46` + `LoadUnit:79`** — TB requires "**`uop_id` (not bare
`rob_idx`) is the per-uop key in every beat/return record**". The MB beat row carries `(mb_index, rob_idx, …)`, the
LoadUnit beat row carries `(mb_index, rob_idx, …)`, and `MB:47`'s fault row likewise. `mb_index` is not the
`uop_id` pair (Block §0 defines `uop_id` as `(entry_id, uop_idx)`), so the TB's own test obligation
(`test_vec_uop_stub.py`, `:93`) cannot be met against the declared beat. (Note this is the *opposite* half of the
M16/M18 fix from H1: the WB side now demands a key the beat sender does not have.)

**M6 · FID/CON · `LoadUnit:59` vs `Block:310`** — `execute_vec_load` in LoadUnit's CalleeIfcCL table is the only
vector execute signature in the set without `uop_idx` (`Block:307`, `StoreUnit:53`, parent `W2:52`, `TB:59` all
have it). `Block:310` states the standing rule: "any `(tid, rob_idx)`-only payload in a sub-block spec is a defect
to align." `LoadUnit:16` repeats the stale signature in its §0.

**M7 · FID · `VectorLSQ:78`** — the `UNIT_STRIDE_WHOLE` row gives no `≤ MaxFlowNum` obligation, while every other
row (and `Block:296`, `TestbenchInjection:58,93`) treats `≤ MaxFlowNum` as per-mode universal. Arithmetic check:
the row is safe and trivially so — `VLENB/8 = VLEN/64 ≤ VLEN/8 = MaxFlowNum` at every VLEN; when it *exceeds* the
element-mode count (`VLEN=128, EEW=8`: 16 flows of 8 B vs 16 element flows — equal; `EEW=32`: 2 vs 4) the
`uopNum` escape that `Block:296` relies on is unavailable because whole-chunk unit-stride fixes `EEW` and forbids
a separate `SEW`. So the invariant holds, but the row neither states it nor says why, and its closing clause "The
mode is fixed by the instruction form at decode — alignment never selects it (B-16)" offers a B-16 argument where
a `MaxFlowNum` bound is asserted by every other row. `test_flow_count_table.py` (`:163`) asserts the missing
invariant unilaterally.

**M8 · CON · `MergeBuffer:183`** — "the `K`-beat/multi-beat store-side drain and the load-side **multi-beat
return**" merges two different notions: `K = DcacheWritePorts` counts *simultaneously in-flight beats within one
VSQ entry* (`Block:174`, `ADR:33`), not beats per cflow — ADR §1 is explicit that a cflow is "**One dcache beat**".
No "load-side multi-beat return" mechanism exists anywhere else in the set; the phrase invents one in a gap note.

**M9 · CON · `VectorLSQ:143` + `TestbenchInjection:74`** — both cite `K = DcacheWritePorts` (and the TB's
`lifetime_beat_count`, `:72`) as a Block §2 (LSQv2) parameter. `DcacheWritePorts` appears in **no** LSQv2 file
except as these cross-references; it is defined in the superseded v1 `LSQ_Block_Spec.md:136`. `Block:174` does
define it, so the symbol resolves — but VectorLSQ's header `:32` declares "Widths per Block §2 (`NsLsElemW`,
`ElemDataW`, `BankAddrW`)" and never lists it, and the TB's counter set is built on it.

**M10 · GAP · `MergeBuffer:133,152,180`** — `g-V7` (whole-chunk × first-fault) is open *and* self-contradictory:
whole-chunk decomposes as `VLENB/8` **8 B slice flows** (`VectorLSQ:78`), so a slice *is* a flow and "the first
faulting **slice's** first element" has no referent for EEW > 8. The mapping is carried from the pre-cflow draft
and now contradicts the cflow model it is embedded in.

**M11 · CON · `Block:449`** — `§6.4` step 2 repeats the `execute_vec_load` signature without `uop_idx` (the second
instance of M6), so the same defect is stated twice inside the authority block spec, not only in LoadUnit.

**M12 · CON · `LoadUnit:80` vs `MergeBuffer:47`** — the return-fault payload is `(mb_index, rob_idx, fault_info,
faulting element set)` at the sender and `(mb_index, rob_idx, faulting byte-key set / faulting element set,
fault_info)` at the receiver, which hedges over which field is real; `MB:105` then *derives* the element from "the
faulting beat's byte-key set". H13's byte-key-set form is asserted for the beat (`MB:80`) but not for the fault
channel at its producer.

**M13 · CON · `VectorLSQ:129` + `MergeBuffer:99` vs `ADR:76` (R3)** — MB and VectorLSQ squash on
`flushed_rob_idx_set` (whole-slot / whole-record; "a flushed `rob_idx` frees **every** sibling uop's record",
`VectorLSQ:128`), while ADR §8 states "Squash itself is uop-granular (no ranges to split)" and R3 cancels
"younger siblings' VSQ entries and undrained cflows pre-drain". `StoreUnit:181` already uses "the full `uop_id` …
not `rob_idx`" for exactly this reason (VStd kill filter). The VectorLSQ/MB records of R3-cancelled siblings have
no stated free path (the `rob_idx`-set squash cannot name them).

**M14 · FID · `VectorLSQ:22` vs `:143,177` + `Block:181`** — `FlowIssueRate` is "retained as a cflow-generation
pacing knob pending a ruling" in §0 while §4 #6 and §7 call the "order-freedom-at-`FlowIssueRate` rule"
superseded, and the pointer "Block §2.3 gap g-1" is dead (`Block:181` carries `[GAP g-1]` itself, not a `2.3`
label).

---

## L

**L1 · SC · `VectorLSQ:3` / `StoreSetCL:3`** — headers say "§2 (`VecUopEntries`, V-ports, `MaxFlowNum`,
`NsLsElemW`)" and "§2 (sizes)", but the capacities live in **§2.2** and the ports in **§2.3**; if a reader takes
"§2" literally the resolution is ambiguous (Block §6.4a's `VStdEntries` pointer, `:458`, says "§2" for a §2.2 row).

**L2 · SC · `Block:178`** — the `VLoadPorts` row still asserts in the present tense: "The `accept_vec_uop` bound is
`VLoadPorts+1` in VectorLSQ §1.1". VectorLSQ now states `≤ VLoadPorts` (`:46`) and `§8 #6` (`:202`) flags the `+1`
as needing a ruling; the L10 note (`Block:184`) is written against the struck form. A reader entering through
Block §2.3 gets the retracted bound.

**L3 · SC · `MergeBuffer:183`** — attributes `[g-5]` to "Block §2.1"; the `ElemDataW`/[g-5] row is Block **§2.2**
(`Block:142`). Similarly `MB:150`/`MB:74` cite "LoadUnit §1.2/§3.1a #4" for the byte-key set and "LoadUnit
§3.7-class" for the beat; §3.7 is *Vector cflow pass* (correct for the beat), while the byte-key set's generation
is stated in `LoadUnit:117` (§3.1a #4) — the "§1.2" half is wrong (LoadUnit §1.2 is the outputs table; the row is
`§1.2`'s `vector return-beat scatter`, so this is arguably right; the "§3.1a #4" half is the one to cite).

**L4 · SC · `VectorLSQ:170` vs `MergeBuffer:149`** — `test_per_uop_writeback` is claimed by both test-obligation
tables with non-identical contents; one will be the orphan.

**L5 · SC · `TestbenchInjection:56`** — the stub API takes `seqnum` and the payload does not carry one
(`Block:272–292`); `MergeBuffer:181` `[g-V8]` flags the same hole from the receiving side. Two specs flag one gap.

**L6 · SC · `VectorLSQ:32`** — declares widths "`NsLsElemW`, `ElemDataW`, `BankAddrW`"; the block uses
`NsLsElemW` only, never `ElemDataW` or `BankAddrW` (no local use in the file). Dead import.

**L7 · SC · `VectorLSQ:26,170`** — `vec_replay` survives as a live identity name for the MB/LRQ return identity
that `LRQ:81` calls `mb_link` (`{mb_index, bank_map}`) and `Block:0` calls the Merge-buffer slot. §5's own text
("the identity stamped at generation") no longer names it; the only other occurrence is a test filename.

**L8 · SC · `StoreSetCL:7,22`** — cites `review_2026-08-31-lrsc-storeset-effectiveness.md` and a "v1 reference"
`StoreSetCL_SubBlock_Spec.md` that `:175` says is deleted at cutover; both are deliberate but leave the file's
evidence chain outside the spec set.

---

## Cleared (checked, no defect)

- **R6** is landed exactly as ruled in **all four** files: hard-raise in `VectorLSQ:95`/§3.1 #1, rationale in
  `§2 :85–89`, contract in `§3.1 #1`, closure note `§8 #8 :204`, test `test_nf_encoding.py :171`; TB covers it via
  the assertion contract (`TB:63,93`). No `SEGMENT ∧ nf=0` neutrality survives.
- **R5 `st_addr_ready_frontier` fix**: `StoreSetCL:119,159,174` are the *only* occurrences of the frontier spelling
  in the set; `st_addr_ready_ptr` is reported retired but appears nowhere live, and `st_addr_ready_vec` appears
  nowhere at all. The M12/F3-2 fix is textually real (its self-description "a reader grepping it now finds nothing"
  is accurate — no live survivor).
- **`uops[rob_idx]` is gone**: the four live record references (`VectorLSQ:28,70,97,183`) all key `uop_id`; the
  only `rob_idx`-as-key text is inside struck-mechanism tables. D-1=B consistency holds.
- **LFST/F-32 rename discipline**: `updateLFST(vsq_id, ssid, storeSetHit)` agrees verbatim across
  `StoreSetCL:46`, `StoreUnit:68`, `StoreUnit:128`, parent `W4:55`; `alloc_store` is called only by the dispatch
  router (`StoreSetCL:5` "Consumes"), and its one gap (`is_vector_uop?` has no declared producer) is local to the
  file's own abstraction boundary.
- **TB `numLsElem` derivation** (`TB:58`): `(VLEN, EEW, vecMode, nf)`, `vl` explicitly excluded as a term, `SEGMENT`
  pinned to `VLEN/EEW` per uop, test pins invariance under `vl`/`vstart`/mask sweeps (`TB:93`) — matches
  `VectorLSQ §2` and `Block §3.5(a) #1` exactly.
- **TB responder shape/knobs**: one beat per cflow, ≤ K in flight, VSQ program order, byte-key-set form with
  bankaddr recording, epoch stamping, CBO maintenance actions, UnalignQueue low→high order (`TB:19,62,71,72,74–76`)
  — all consistent with ADR §1/§2a/§11.
- **`create_vec_load` per-uop (Q40)** is consistent across `VectorLSQ:25,47,134,139`, `MB:19,54,92,94`,
  `TB:59,61`, `Block:311,449`.
- **`vec_exec_context` single producer** is now coherent: `MB:20,45` (parent W2a, ONE producer), `VectorLSQ:47,56`
  (explicitly struck), `LoadUnit:16,59` (references the parent's), `TB:59,99` (drives, does not add an edge),
  `Block:323`, parent `W2a:53`.
- **`nf` domain, `field_idx`/`chunk_idx`**: `Block:279–283` now lists `field_idx` and `chunk_idx`; `VectorLSQ §8 #9`
  (`:205`) is accurate and the `[FLAG]` inside `§3.4` (`:122`) is now false (the field is present at `Block:279`).
- **Superseded-mechanism survivors**: `flow_map`, `reg_offset`, `elem_idx_inside_vd`, `old_vd_write`, `reqNum`,
  `lsqIdxStart/End`, `mark_range_committed`, `flow_data` occur only inside explicit strike/retirement text
  (grep-verified). `vec_replay` (L7) is the sole exception.

## Counts

H 4 · M 14 · L 8.
