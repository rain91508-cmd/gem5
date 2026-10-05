# Analysis B — LSQv2 multi-flow-per-uop gather/scatter: mechanism verification and completion

**Scope:** verify/complete the committed "true multi-flow-per-uop" scheme replacing XiangShan's unwired
per-element gather/scatter (`xiangshan-lsq-spec.md` §4.3.5). **Inputs:** all 15 `LSQv2_*_SubBlock_Spec.md`,
`xiangshan-lsq-spec.md` §3.4/§4.3/§5.5/§6.9/§7.1–7.8/§9.1, `response_2026-10-03-…-reviews.md` §8 (all
rulings), XS Scala (`VecCommon.scala`, `UopNumModule.scala`, `Rename.scala`, `VirtualLoadQueue.scala`,
`VirtualStoreQueue.scala`, `LoadQueueReplay.scala`, `NewLoadUnit.scala`, `NewStoreUnit.scala`,
`StdExeUnit.scala`, `VStdExeUnit.scala`, `mem/Bundles.scala`, `FuConfig.scala`, `LSQBundle.scala`).

## 1. Executive verdict

**Architecturally sound; not yet a spec.** No design fork found where the flow model is the wrong shape.
The architect's core worry — "the flows number may be unknown at insertion time" — is **false for element
modes in the committed design**: every `flowNum` row is static in (vecMode, EEW, VLEN, nf); none depends
on vl/mask/index/alignment. XS's own `GenRealFlowNum` (`VecCommon.scala:88-122`) is likewise static.

What is missing is **wiring, not model**: five §8 rulings (Q-2(a) execute-side mask transport, Q-2(b)
marker bundles, Q-3-amended `VStoreDataPorts` pacing + named `vstd` bound, Q-4 `field_idx`, F-13 index
delivery) are **ruled but unapplied**, and the unapplied state is not inert. Three genuine deadlocks and
one unsound key, none caught by Review A/B or the rulings:

| # | Hole | Class | Why it was missed |
|---|---|---|---|
| **B-4** | Mask never reaches the **MergeBuffer** (alloc at dispatch; mask only exists at execute) ⇒ masked loads **never complete** | **DEADLOCK** | F-9/Q-2(a) dispositioned mask to "the execute port"; MB is a third consumer whose `alloc_slot` fires at dispatch |
| **B-3** | A maximal vector **store instruction** needs ≤512 PSQ slots vs 64; slots free only post-commit ⇒ becomes a **deadlock** iff instruction uops share a `rob_idx` | **DEADLOCK (conditional)** | Q-10 §8.4's *instruction-level* formula re-exposes it; F-10 was routed as a capacity re-list, not a liveness question |
| **B-1** | `uop_id := rob_idx` (VectorLSQ §0) asserted "unique per in-flight uop by ROB construction" — false for vector (XS §4.3.1: all uops share one `robIdx`) ⇒ `vstd[u]` collides | **UNSOUND KEY** | F-19 questioned the table's *size*, not its *key* |
| **B-5** | `create_vec_load(…, dest_vec_reg, …)` has **no producer**; MB carries neither `dest_vec_reg` nor `reg_offset` | **BROKEN** | F-6(b) recorded `reg_offset`; v2 needs `dest_vec_reg` instead |
| **B-6** | No vector execute call carries **any address operand**; the store bundle's `vaddr` has no producer | **BROKEN** | Q-2(a)/F-13 ruled "execute side"; port tables never updated |
| **B-7** | STA TLB-miss Nack re-issue has **no producer** once VectorLSQ frees the record | **BROKEN** | F-19 asked about lifetime, not the producer |
| **B-11** | `RAWSize=56 < MaxFlowNum=64` @512 (aligned); with F-61's per-fragment pair, RAW breaks ≥256, RAR @512 | **CAPACITY VIOLATION** | F-10 scoped to VLQ/VSQ/PSQ/MB |
| **B-12** | §8.4's `(VLEN/EEW)·EMUL` is **instruction**-level; per-uop it is `VLEN/EEW`. Gate-4 would be 8× wrong | **SPEC-WRONG** | Ruling over-corrected at the wrong granularity |
| **B-13** | A nuke/redirect boundary **inside** a vector range = **permanent hang** (MB waits for flows that never re-issue), not merely an assert risk | **INVARIANT GAP** | M2/F-16 treated it as bookkeeping |

Counts: **4 SOUND / 3 SOUND-BUT-UNSPECIFIED / 2 BROKEN**; 13 new mechanisms; 6 grill decisions (2 hard).

## 2. Checklist

### Item 1 — Flow-count knowability — **SOUND-BUT-UNSPECIFIED** (one row broken)
Spec: VectorLSQ §2 (L74-80) table + L82 ("`numLsElem` counts **all** flows regardless of participation —
masked-off/skipped flows occupy entries but issue no access"); VSQ §0-I1 `req_num == num_ls_elem`; VLQ
§1.1 all-or-nothing. **Verified:** every row is static; no runtime value enters I1 arithmetic or VSQ
`req_num`. **B-2:** the `SEGMENT(nf)` row `(nf+1)×(VLEN/EEW)` is still live — legal RVV configs give
32/128 at VLEN=128/EEW=8 (nf=1/nf=7), breaching `MaxFlowNum=16` and `VLQSize=120`; H2 was ACCEPTed
(response §8.3 escalation #1) but §8.8's edit table lists only the `UNIT_STRIDE_WHOLE` change.
**Mechanism B-2:** `numLsElem = VLEN/EEW` for `SEGMENT` too, `field_idx` per Q-4 (owner: Block §3.5(a) #1
+ VectorLSQ §2/§3.4; no ports; static; unaffected by I5).
Runtime-*occupancy* terms that DO exist (correctly not reservations, but they need capacity margins):
per-fragment RAR/RAW registration (LoadUnit §3.6 #6 — 2 entries per misaligned flow), runtime
`need_enqueue` eligibility (RAR §3.1 #1 / RAW §3.1 #1), LRQ occupancy, `vstd` occupancy.

### Item 2 — Index/stride operand delivery (F-13) — **BROKEN**
VectorLSQ §3.4 L114 says the index value "arrives with the uop's address operands", but the execute calls
are `execute_vec_load(tid, rob_idx, old_vd)` / `execute_vec_store(tid, rob_idx)` (§1.1 L44-45) — **no
address fields**. `base` is latched at `accept_vec_uop` (dispatch-time register read — unsound; contrast
the scalar path: `fu_complete_eff_addr` from `AddressCalcFU`, FUPool §1.2; `LSQ_Block_Spec.md` L61; pyisa
ADR 0002). The **store** side is worse: the bundle's `vaddr` (VectorLSQ §1.2) has no producer for any mode.
Q-2(a) and F-13 were both ACCEPTed and unapplied; `TestbenchInjection` §3 L56 still calls
`execute_vec_load(lsq_idx_start, base_vaddr, index_data, tid, …)` (M6(a)).
**Mechanism B-6:** callee calls gain `base_vaddr`, `stride` (signed), `idx_operand[≤VLEN]`, `vma_mask[VLEN]`
beside `old_vd`. Reader = **ReadOperand (Phase A)**, symmetric with the frozen vector
`execute_store_data` producer (Block §3.5(c)); scalar analogue `lsq_execute_base_data`/`_store_data`
(ReadOperand §1.3 L82/L383). Width bound: a v2 uop carries `VLEN/EEW_data` elements, so the index group is
`(VLEN/EEW_data)×EEW_idx ≤ VLEN` bits and the mask exactly `VLEN` — **one register slice, one cycle, no
chunking** (XS's `LduCfg`/`StaCfg` read vl/v0/vtype, `FuConfig.scala:465-508`). **Replay: the LRQ carries
the resolved per-flow `vaddr`** (LRQ §2 `entries[i].uop` already has `vaddr, byte_mask, size`; §1.3
`reissue_out`) — an indexed flow re-translates from the stored address and re-reads nothing (the LRQ has no
vector-RF access; this is a soundness point). Index sign-extension to XLEN must be stated. CL-compatible:
plain data on an existing Layer-1 buffer, per-uop state already latched; no new port or pacing domain.
F-17's ownership split is right (VectorLSQ computes flow addresses); only the port table is stale.

### Item 3 — Out-of-order STA/STD — **SOUND-BUT-UNSPECIFIED**
STA: SOUND (VectorLSQ §3.3 #2, StoreUnit §1.0 row 2, §3.7 order-independent; `sq_phys_idx = phys_start+k`).
STD: **B-9** — StoreUnit §3.5 #2 still says "one flow per cycle (`FlowIssueRate = 1`)", Block §2.3 still
glosses `FlowIssueRate` as load-only, and Q-3's "named Block §2 parameter" for `vstd` is **absent** (verified
§2.2/§2.3 have no row). Fix: `VStdEntries` in Block §2 + re-pin pacing to `VStoreDataPorts` + ReadOperand
`rdy()` back-pressure.
**B-1:** VectorLSQ §0 L24's uniqueness claim is false for vector — XS §4.3.1: one `robIdx`, independent
per-uop `lqIdx`/`sqIdx`. Two store uops of one instruction collide in `vstd[rob_idx]` (shared `delivered`
bitmap = corruption); two load uops collide on `mb_index`. Fix: key on the **VSQ virtual position**
(`virtual_pos`, VSQ §1.1; already the frozen `insert_store` return and already in the IQ — `VStdExeUnit.scala:28`
reads `in.uop.bits.sqIdx.get`), with `phys_start` resolved by a combinational VSQ snapshot read; or pin one
ROB entry per uop (D-1).
PSQ interleavings: **SOUND**. Independent `addrValid`/`dataValid` single-writer bits (PSQ §2, §3.1/§3.2,
§3.7); data-before-address leaves the addr frontier holding (§3.8) while data-ready advances (RAW
registration keeps firing, `C_FF` wakes, `C_MA` waits) — no mechanism needed; STA-nack leaves
`dataValid ∧ ¬addrValid`, correct once the re-issue producer exists (B-7).
**B-8:** the marker-bundle rule is unapplied and three sites contradict: VectorLSQ §3.3 #3 ("no bundle"),
VectorLSQ §3.1 #4 (assumes a dispatch-time setter), PSQ §2 `vec_inactive` "written by `write_addr` (from
VectorLSQ dispatch info)" — explicitly superseded by Q-2(b) — and the bundle has no `vec_active` field
(StoreUnit §1.1's `vec_echo?` is an undefined placeholder, F-29 unfixed). Fix: exactly `numLsElem` bundles
per uop in `flow_idx` order; inactive ones carry `vec_active=False` with no `translate_req` (StoreUnit §3.1
short-circuit); PSQ §3.1 sets `vec_inactive` from the payload and (per H1) born resolved; VStd skips
inactive flows via the transported mask (D-4).

### Item 4 — Per-flow violation semantics — **SOUND**
RAW runs one query per STA flow (StoreUnit §3.2 #1b; RAW §1.1/§3.3), so two flows of a scatter hitting two
loads are two independent queries — the two-port merge (RAW §3.3 #5) only handles vector-vs-scalar across
instances, and with `VStoreAddrPorts = 1` vector flows never collide same-cycle. Re-derived the merge:
each port's P1 picks its own **oldest** match, so oldest-wins over the two is the globally oldest detected
violator, whose inclusive-squash window covers every younger one — sound. W9 RAW>RAR unaffected (loser
sticky). Anchor = the **load's** `rob_idx+sre_id+pc` (RAW §3.4); the shared store `rob_idx` is never the
anchor; a vector load's whole VLQ range cancels (I1) — correct, with B-13's widening rule needed.
**AMO-vs-vector: confirmed non-existent** (ADR 0024 D3 LQ+SQ scalar pair; StoreUnit §3.3 #3; no vector AMO
in RVV; `vecMode` has no ATOMIC). StoreSet: `storeSetHit=False` on every store flow, `mdp_wakeup` emitted
regardless (StoreSetCL §3.3 #3), ≤1 per cycle so `DependentBroadcastWidth` is never stressed, `storeList`
uninflated (SSIT hit only, and no vector MDP). Vector stores contribute zero prediction value; per-flow RAW
is the whole safety argument — verified sufficient.

### Item 5 — Gather-load completion — **SOUND** (+B-5)
V15 identity, the ONE `create_vec_load`, and the whole-range mark compose: VLQ §3.2 #2 is atomic (one edge,
no intermediate state), a mid-uop squash fires no mark (MergeBuffer §3.3) and VLQ §4.1 applies cancel
before the dequeue scan (§3.3), and a replaying flow always finds its slot (MergeBuffer §0; LRQ §3.4).
First-fault composes (MB §3.4 min-element regardless of arrival order; `vl_eff` truncation; late arrivals
dropped by the `rob_idx` filter; the whole range still marks — correct, the uop is finished).
**B-4 (DEADLOCK):** MB §2's participation test is `mask[e]` "carried on the uop record", and §3.2 #1's
completion is "every participating element valid" — but `alloc_slot` fires at **dispatch** with only
`vma`/`vta` **policy bits** (Block §3.5(a) L211), the mask is unreadable at dispatch (Q-2), and masked-off
elements **never arrive** (VectorLSQ §3.2 #3). Any uop with a masked element in `[vstart,vl)` never
completes ⇒ no `mark_range_committed` ⇒ VLQ fills ⇒ dispatch Nacks ⇒ hang. Fix: extend `old_vd_write` into
one `vec_exec_context(tid, mb_index, vma_mask[VLEN], old_vd[VLEN])` fired with `execute_vec_load`; MB §2
gains `mask/has_mask`; completion counts `[vstart, min(vl,vl_eff)) ∩ mask`; §3.2 #4's wait generalizes to
`has_exec_context`. One call, no new port/domain (the call already exists).
**B-5:** Block §3.5(b)/MB §0/§1.2 require `dest_vec_reg`, but `alloc_slot` and MB §2 lack it and
`reg_offset` has **zero** MB occurrences (F-6(b) still true). Under Q-10 each uop writes exactly one VLEN
register (decode spends EMUL into `uopNum`, XS §4.3.1), so `reg_offset ≡ 0 by construction` — but the uop's
**destination register identity** must be carried. Fix: add `dest_vec_reg` (decode-computed slice from the
frozen vector `insert_load`'s `dest_phys_reg`) to `alloc_slot` + §2, and write down that `reg_offset` is
retired by construction. Also serves the vector-scoreboard set.
**B-13:** VLQ §3.4 #1 asserts the boundary never splits a range; RAW's anchor names a **single flow** of a
vector load, whose position lies strictly inside the range. Fix: the parent (already named the boundary
translator by M2/F-16) widens any boundary to a whole-range boundary (`range_start − 1`), so all flows
cancel and re-execute together — required by MB per-uop completion and E4b's single register write.

### Item 6 — Drain of multi-slot store ranges — **SOUND** (perf cost real, no correctness hole)
VLEN=512/EEW=8 scatter = 64 PSQ slots = `PSQSize` exactly. Verified: the fired range is the uop's whole
physical span by the snapshot chain (VSQ §3.2 #2, §5), so all 64 become `committed` at one edge; per-slot
issue at `storesInFlight ≤ DcacheWritePorts = 1` = 64 rounds, `stores_to_wb = 64` holding the fence.i
constraint (parent §3.4) — the documented cost, correct; `C_SMF` wakes in bounded cycles (drain is
unconditional and in-order), no starvation; barrier HOL wait just extends; Q-8's report-only ±10% window
already acknowledges the serialization (`DcacheWritePorts` is the symmetric lever to §8.4's `VLoadPorts`
note). **Correctness rider:** PSQ §3.5's gate excludes `has_exception`/`vec_inactive`/`barrier` while the
same section no-op-pops them (H1, accepted, unapplied) — for a masked scatter this is vector-critical: a
`vec_inactive` slot at the drain head HOL-blocks the uop and every younger store **forever**. §3.1's
"`write_addr` sets `addrValid`" vs §3.6's "barrier born `addrValid=False`" contradiction also stands.

### Item 7 — Capacity — see §3 table
**B-11:** `RAWSize=56` cannot hold one maximal aligned load uop at VLEN=512 (64 flows registered per pass,
RAW §3.3 P0); with F-61's per-fragment pair RAW also breaks at 256 (64 > 56) and RAR at 512 (128 > 96).
Block §2.6 names only `VLQSize`/`PSQSize`. **B-12:** §8.4's `(VLEN/EEW)·EMUL` is instruction-level (EMUL is
already spent into `uopNum` by `UopNumDecoder`: `uopNum = (1.0 max iEmul max dEmul).toInt`,
`UopNumModule.scala:112-127`; XS §4.3.1) — per uop EMUL = 1 and flows = `VLEN/EEW`; using §8.4 per-uop
overstates by up to 8×. Both granularities must be labelled in F-10's Gate-4 table.

### Item 8 — `uops[rob_idx]` table + `flow_map` lifetime (F-19) — **SOUND-BUT-UNSPECIFIED**
Table unbounded (no Block §2 row, no admission, F-19 unapplied). `flow_map = phys_start + k` is
**true** (VSQ §1.1/§3.1 carve contiguous slots per virtual entry) but **not written down**, and §5
("travels with the uop") contradicts §3.3 #4 ("may be freed at loop end"). F-19 did not answer **where the
STD trigger gets `phys_start`** at execute time. Fix (**B-10**): bound the table with a Block §2 parameter
and fold admission into W1's combinational echo; free-condition = loop end ∧ all STA acks ∧ STD trigger;
`phys_start` resolved by a combinational VSQ snapshot read keyed on the uop's `virtual_pos`
(`entries[vpos−1].entry_end_sq_idx`, one read/cycle at `VStoreDataPorts=1`). The "freed at loop end" half
is broken for re-issue — **B-7** (D-5).

### Item 9 — XS designed-but-unwired paths — **SOUND**
Field-by-field (`VecReplayInfo` `LoadQueueReplay.scala:97-110`; `LqWriteBundle` `mem/Bundles.scala:53-88`):
`elemIdx` — not needed for iteration (VectorLSQ's flow cursor supersedes XS's per-element LRQ iteration),
kept as the MB byte key ✓. `isLastElem` — correctly dropped (card 13 `DontCare`; `NewLoadUnit.scala:1591`
writes DontCare, LRQ never reads it) ✓. `alignedType` — not needed (v2 carries the resolved
`size`/`byte_mask`/`vaddr`; XS needs it only to avoid recomputing `genVWmask`, §7.4 L590) ✓. `vecActive` —
v2 ahead (XS writes `true.B // TODO`, `NewLoadUnit.scala:1601`), but the store side still needs B-8 ✓.
`is128bit`/`uop_unit_stride_fof`/`usSecondInv`/`is_first_ele` — correctly dropped (Q-10 retired whole-chunk;
`fof` rides the payload) ✓. `mbIndex`/`elemIdxInsideVd` — kept ✓. **`reg_offset` — the requirement is real
but the field is wrong: v2 needs the uop's destination register (B-5).** XS's address generation
(`NewLoadUnit.scala:182`, `rs1 + SignExt(imm)`) and the `DontCare // TODO` at LDU s3 (§4.3.5 notes ①/②)
confirm v2's VectorLSQ §3.4 is precisely the unwired path — nothing wired in XS is being left behind.

## 3. Capacity table

**3.1 Per-uop flows** (`MaxFlowNum = VLEN/8`; `uop = one VLEN slice`)

| mode | 128 | 256 | 512 |
|---|---|---|---|
| UNIT_STRIDE/STRIDED/INDEXED, EEW=8 / 16 / 32 / 64 | 16/8/4/2 | 32/16/8/4 | 64/32/16/8 |
| UNIT_STRIDE_WHOLE (`VLENB/8`) | 2 | 4 | 8 |
| **SEGMENT as written** `(nf+1)·(VLEN/EEW)` EEW=8 nf=1 | **32 ✗** | **64 ✗** | **128 ✗** |
| **SEGMENT as written** EEW=8 nf=7 | **128 ✗✗** | **256 ✗✗** | **512 ✗✗** |
| SEGMENT post-B-2 (`VLEN/EEW`) | ≤16 ✓ | ≤32 ✓ | ≤64 ✓ |

✗ exceeds `MaxFlowNum` (hard raise, VectorLSQ §3.1 #1); ✗✗ also exceeds `VLQSize=120`.

**3.2 One maximal uop vs the queues**

| structure | need | 128 | 256 | 512 |
|---|---|---|---|---|
| VLQ | `VLEN/8` | 16≤120 ✓ | 32≤120 ✓ | 64≤120 ✓ |
| VSQ virtual / `req_num` | 1 / `≤MaxFlowNum` | ✓ / 16≤64 ✓ | ✓ / 32≤64 ✓ | ✓ / 64=64 ✓ |
| PSQ physical | `VLEN/8` | 16≤64 ✓ | 32≤64 ✓ | **64=64 ✓ (zero headroom)** |
| LRQ | 1/flow | ✓ | ✓ | 64≤120 ✓ |
| MergeBuffer slots / records | 1/uop / `≤MaxFlowNum` | ✓ | ✓ | ✓ |
| RAR aligned | `VLEN/8` | 16≤96 ✓ | 32≤96 ✓ | 64≤96 ✓ |
| **RAR misaligned (2/frag)** | `2·VLEN/8` | 32≤96 ✓ | 64≤96 ✓ | **128>96 ✗** |
| **RAW aligned** | `VLEN/8` | 16≤56 ✓ | 32≤56 ✓ | **64>56 ✗** |
| **RAW misaligned (2/frag)** | `2·VLEN/8` | 32≤56 ✓ | **64>56 ✗** | **128>56 ✗** |

**3.3 One maximal instruction** (`uopNum ≤ 8`; total = `uopNum × VLEN/EEW`)

| VLEN | EEW=8 total | vs VLQ 120 | vs PSQ 64 | vs VSQ 128 |
|---|---|---|---|---|
| 128 | 128 | 128>120 | **128>64 (2×)** | 128=128 |
| 256 | 256 | 256>120 | **256>64 (4×)** | **256>128 (2×)** |
| 512 | 512 | 512>120 | **512>64 (8×)** | **512>128 (4×)** |

Loads progress (VLQ frees at completion, VLQ §3.3). Stores only progress if uops free slots
independently ⇒ D-1. Note the parity config (VLEN=128, EEW=8, `uopNum=8`) already shows 128 vs 64.
Suggested §2.6 additions: `RAWSize ≥ MaxFlowNum`; `RARSize ≥ 2·MaxFlowNum`; `PSQSize ≥ MaxFlowNum`;
plus a VLEN bound or a stated instruction-level rule (D-6).

## 4. Spec-gap flags (route to grill; do not patch around)

B-4 (MB §1.1/§2/§3.2; VectorLSQ §1.2) · B-3/D-1 (Block §0, §3.5(a) #3, VSQ §3.2, §2.6) · B-1 (Block §0,
VectorLSQ §0, StoreUnit §2/§3.5) · B-5 (MB §1.1/§2/§5, VectorLSQ §1.1) · B-6 (VectorLSQ §1.1/§1.2/§3.4,
Block §3.5, TI §3) · B-7 (VectorLSQ §3.3 #4/§5, StoreUnit §3.2 #3/§3.3 #4) · B-8 (VectorLSQ
§1.2/§3.1/§3.3, StoreUnit §1.1/§3.1, PSQ §2/§3.1) · B-9 (Block §2.2/§2.3, StoreUnit §3.5 #2) · B-10
(VectorLSQ §1.2/§2/§3.1/§3.3/§5, Block §2.2/§2.6) · B-11 (Block §2.6, RAR §3.5, RAW §3.1) · B-12 (Gate-4
table, Block §2.1) · B-13 (parent §3.2, VLQ §3.4, Block §0 I1) · B-2 (VectorLSQ §2/§3.4/§6, Block §3.5(a)
#1) · plus the unapplied H1 (PSQ §3.1/§2/§3.4/§3.5/§3.6 — vector-critical through `vec_inactive`).

Already-known and still open (listed so the grill need not re-derive): F-58 (PSQ §3.7 re-base `min` rule),
M2/F-16 (position spaces), F-9's execute-port half, F-29 (StoreUnit §1.1 vector bundle row), F-45
(`VLoadPorts+1` on a store-carrying port).

## 5. Hard decisions for the grill

**D-1 (HARD) — ROB identity of a v2 vector uop.** Options: **A** one ROB entry per uop (makes
`uop_id := rob_idx` true; fixes B-1 and B-3; costs ≤8× ROB entries per vector instruction; diverges from
XS §4.3.1); **B** one ROB entry per instruction (XS model; needs the `virtual_pos` key + a rule that lets a
partially-dispatched vector store progress — i.e. bound VLEN, or break D1-R2). **Recommend A**: the blocker
is liveness, not area — under B, a vector store whose total flow count exceeds `PSQSize` cannot dispatch
all uops and cannot retire until they execute (exactly the RAR §3.5-class spin D1-R2 removed the escape
from). VectorLSQ §0 already *asserts* A, so A is the cheaper route to a consistent set. If B is chosen,
Block §2.6 needs `PSQSize ≥ uopNum_max × MaxFlowNum` (512 at VLEN=512) or D-6.

**D-2 — Store-side flow identity at STD time.** (a) `virtual_pos` on the uop + VSQ combinational
`phys_start_of(vpos)`; (b) dispatch-time `phys_start` echo on the descriptor; (c) `rob_idx` (only under
D-1=A). **Recommend (a)**: no new uop field, respects VSQ single-writer discipline, makes `flow_map`
genuinely re-derivable, ≤1 read/cycle. (b) makes the LSQ depend on a value cached outside its structures
across an unbounded window; (c) acceptable only as a D-1=A simplification.

**D-3 — Alternative to per-flow worst-case reservation?** The mask axis is closed by Q-2 (Plan B
impossible). Two new candidates considered and **rejected**: (3a) compress inactive flows at execute time —
barred by I1 (no partial release) and it would desynchronize VSQ's snapshot chain; (3b) chain the uop's
reservation behind the previous uop's retire — saves nothing worst-case, adds serialization. **Recommend
keeping V5/R5's per-flow worst case**; the only open lever is sizing (B-11, D-6).

**D-4 — How does VStd learn which store flows are inactive?** (a) transport `vma_mask[VLEN]` on
`execute_store_data` (same operand B-6 already brings to STA); (b) define a `vec_inactive` slot as a write
sink (relax PSQ §3.2's once-per-slot assert). **Recommend (a)** — (b) weakens an assert H1 is
simultaneously strengthening.

**D-5 — Lifetime of the VectorLSQ uop record.** (a) free at loop end (current) — a hole; (b) free at
loop-end ∧ all STA acks ∧ STD arrival, table bound from B-10; (c) route a Nack'd flow through the LRQ.
**Recommend (b)**: (c) requires an LRQ entry for a *store* whose cause set and `vec_replay` payload are
load-shaped (LRQ §0/§2), dragging store re-issue into the load retry scheduler for no gain.

**D-6 (HARD) — VLEN road map vs V13's verbatim XS sizes.** (a) bound v2.0 to VLEN=128 + document the
limits; (b) make sizes functions of `MaxFlowNum` (breaks V13 parity); (c) **VLEN-tiered config table**
extending the §2.4 scaled-config pattern — XS sizes at 128 (nothing violates: 16≤56, 32≤96), derived
sizes above. **Recommend (c)**: (a) contradicts the issued A-10 ruling and silently leaves three breaking
combos; (b) discards the parity property the §7 gates depend on; (c) preserves both and gives F-10's
Gate-4 re-list a home. State the instruction-level total separately from the per-uop figure (B-12).

## 6. Validation-test implications

**New files:** `MergeBuffer/test_mask_participation.py` (B-4: masked elements block nothing; exec-context
ordering) · `VectorLSQ/test_exec_operands.py` (B-6: no dispatch-time register value reaches an address;
index sign-extension; replayed indexed flow re-reads nothing) · `StoreUnit/test_vstd_key.py` (B-1) ·
`StoreUnit/test_sta_nack_reissue.py` (B-7) · `VirtualStoreQueue/test_max_range_release.py` (B-3/D-1
liveness: uop k frees before k+1 needs the reservation) · `LoadQueueRAW|RAR/test_capacity_maxflow.py`
(B-11) · `Block/test_capacity_table.py` (the §3 tables over the `{128,256,512} × {8,16,32,64} × nf` sweep
in D-6's policy, asserting per-uop ≤ every capacity and recording instruction-level totals).

**Changed rows:** VectorLSQ `test_mode_segment.py` / `test_flow_count_table.py` (B-2, B-12) ·
`test_flow_loop.py` (marker bundles) · `test_range_alloc_contract.py` (table bound, `flow_map`
re-derivability, STD key) · `test_squash.py` (whole-range widening) · MergeBuffer
`test_old_vd_merge.py`/`test_mask.py`/`test_alloc_backpressure.py` (B-4, B-5) · StoreUnit `test_vstd.py`
(`VStoreDataPorts` pacing, `VStdEntries`, mask skip) · `test_sta_hit_effects.py`/`test_misaligned.py`
(marker bundle) · PSQ `test_write_paths.py`/`test_drain.py`/`test_commit_scan.py` (H1 two-level split +
a masked scatter at the drain head) · RAW `test_oldest_wins.py` (vector-flow vs scalar-STA pair) · TI
`test_vec_uop_stub.py` (sync signatures/timing with B-6/B-8/B-9 and `uopNum` uops per instruction) ·
Block §7 metrics (per-uop flow count, reserved vs issued, `vstd` occupancy, multi-slot drain duration,
RAR/RAW Nack rate for vector flows).

## 7. Closing statement

The committed scheme is the right shape and strictly stronger than XS's unwired path (§4.3.5: addresses as
`rs1 + imm` with stride/index ignored, `elemIdx`/`isLastElem` `DontCare`, silently wrong results).
Nothing here suggests a different architecture. What stands between the rulings and a buildable spec is
(i) twelve unapplied edits from §8.1/§8.2/§8.4, (ii) three deadlocks (B-3, B-4, B-13) and one unsound key
(B-1) the rulings never reached, and (iii) two capacity facts (B-11, B-12) for F-10 to carry. D-1 and D-6
gate everything downstream; both are cheap to rule and expensive to discover later.

---

## ≤30-line summary for the coordinator

1. **Verdict:** the multi-flow scheme is architecturally sound; it is not yet a spec.
2. **Item 1 SOUND-BUT-UNSPECIFIED** — all `flowNum` rows static; masks/vl/index/alignment never enter
   reservation arithmetic; the architect's "unknown at insertion" worry is unfounded for element modes.
   But the `SEGMENT` row `(nf+1)·(VLEN/EEW)` is still live and illegal (H2 accepted, unapplied).
3. **Item 2 BROKEN** — no vector execute call carries base/stride/index/mask; the store bundle's `vaddr`
   has no producer. New mechanism B-6 (execute-side operand set, ReadOperand reads the vector RF,
   ≤VLEN bits = one slice, LRQ carries the resolved per-flow address so replay re-reads nothing).
4. **Item 3 SOUND-BUT-UNSPECIFIED** — STA/STD interleavings fine; `vstd[u]` key unsound (B-1); marker
   bundles unapplied and self-contradictory in three places (B-8); `VStoreDataPorts` pacing + `vstd` bound
   absent (B-9).
5. **Item 4 SOUND** — per-flow RAW correct, two-port merge re-derived as sound, anchor is the load,
   AMO-vs-vector confirmed nonexistent, no `storeList` inflation.
6. **Item 5 SOUND + B-5** — whole-range mark composes; first-fault composes. **New deadlock B-4**: the mask
   never reaches the MergeBuffer, so masked loads never complete. `dest_vec_reg` has no producer; `reg_offset`
   is retired by construction, not missing.
7. **Item 6 SOUND** — 64-slot in-order drain is correct; H1's unapplied gate fix is vector-critical because
   `vec_inactive` slots would HOL-block forever.
8. **Item 7 → table above** — per-uop flows ≤ `MaxFlowNum`; **B-11** `RAWSize=56` breaks at VLEN=512 (and
   256 misaligned), RAR at 512; **B-12** §8.4's formula is instruction-level, so F-10's per-uop table would
   be 8× wrong.
9. **Item 8 SOUND-BUT-UNSPECIFIED** — `flow_map = phys_start + k` true but unwritten; STD-side `phys_start`
   origin unnamed; record lifetime broken for STA Nack re-issue (B-7).
10. **Item 9 SOUND** — `isLastElem`/`alignedType` correctly retired; the only real gap is the destination
    register (B-5), not `reg_offset`.
11. **New mechanisms:** B-1 per-uop key, B-2 segment flowNum, B-4 MB exec-context, B-5 `dest_vec_reg` +
    `reg_offset` retirement, B-6 execute operand set, B-7 Nack re-issue producer, B-8 marker bundles,
    B-9 `VStoreDataPorts`/`VStdEntries`, B-10 bounded table + `flow_map` re-derivable, B-11 RAR/RAW sizing,
    B-12 granularity label, B-13 whole-range boundary widening.
12. **Grill list:** D-1 uop→ROB identity (hard), D-2 STD-side flow identity, D-3 no viable alternative to
    per-flow reservation, D-4 mask transport to VStd, D-5 record lifetime, D-6 VLEN road map vs V13 sizes
    (hard).

---

## Addendum (2026-10-04) — independent re-verification after merging `origin/pycpu` `63cb97e9e7`

The architect challenged the "static flow count" claim (each gathered element has a different
address). A dedicated adversarial verifier re-checked it against the **updated** XS spec (§4.3
rewritten upstream) and the XS source.

**1. Claim STANDS.** For every legal RVV vector memory mode, the reserved count
`numLsElem = flowNum(vecMode, VLEN, EEW_data, NF)` is static in decode-known parameters. Tried and
failed to falsify: `vleff/.ff` (changes the *completion* condition, not the count — reservation
precedes issue); masked/`vstart`/tail (participation only); indexed `EMUL` (count follows **data**
width; index width affects only the uop count); fractional/oversized LMUL (absorbed by the decode
split); `vsetvl` (needs a pipeline flush — the `vtype`-flush invariant the spec already relies on);
misalignment (changes **occupancy** — RAR/RAW fragments — never the reservation).

**Boundary to state in the spec:** static = `numLsElem` (the atomic reserved range); runtime =
`vl`/`vstart`/mask/stride/index operands/base/alignment, which select **which** reserved flows issue
and how they are addressed.

**2. Three spec-text defects found (new; Gate 3):** B-14 `Block §3.5(a) #1` ends "capped by
`vl`-derived participation" — reads as `numLsElem` being `vl`-capped (the opposite of VectorLSQ §2;
strike it). B-15 `TestbenchInjection §3` derives `numLsElem` from `(…, vl, …)` — `vl` is a coverage
knob, not a formula term. B-16 the `UNIT_STRIDE_WHOLE` row key says "the **aligned** whole-chunk uop"
and nothing states the mode is chosen at decode by the instruction form — a latent route to a
runtime-dependent count for loads (`VLENB/8` ≠ `VLEN/EEW`); add the one-sentence invariant.

**3. Corrected framing of §1's "architecturally sound".** The *count* is static; the *scheme* is
functionally specified but **not wireable**, and XS has **nothing implemented to inherit**:
- XS spec §4.3.5 (post-merge): strided/indexed "逐元素迭代 **未完成，且不设陷阱**" — a single 16 B
  access at `rs1`, wrong results produced **silently**.
- `backend/rename/Rename.scala:367`: `u.numLsElem := 1.U` unconditionally (comment: future from decode).
- `mem/vector/VecCommon.scala:88` `GenRealFlowNum`: **zero call sites** in the tree (dead code, as is
  `GenUSWholeEmul`).
- `mem/pipeline/NewLoadUnit.scala:182`: `vaddr = rs1 + SignExt(imm)` — no stride/index arithmetic.
- LDU s3: `isLastElem / usSecondInv / is_first_ele / uop_unit_stride_fof` all `DontCare // TODO`.

**4. Consequence for the plan-set.** **B-6 (the vector execute operand set) is not "one of several
gaps" — it is THE gather/scatter blocker**, promoted to the primary Gate-1 vector deliverable:
without `base`/`stride`/`idx_operand` on the execute ports, no gather address can be computed at all.
