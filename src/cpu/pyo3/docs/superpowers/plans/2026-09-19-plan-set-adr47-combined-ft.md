# Plan-set 2026-09-19 — ADR-0047 combined-FT frontend (3 parts)

> **PARTIALLY SUPERSEDED (2026-09-19, late session):** user pivoted to
> **from-scratch v2 BAC/BPredUnit** (no back-compat) with the
> `alloc_new_bb` BB-row allocation model (grill rulings OD-2v2, Q3, Q4 in
> the v2 block specs). The three analyzer reports (A1/A2/A3) remain valuable
> evidence; the OD table below is resolved as: OD-2/OD-3/OD-6/OD-8 → moot
> (v2); OD-1 → assumption A-4 in BPredUnit v2 spec; OD-4/OD-5 → assumptions
> A-2 / deleted-scope in v2 specs; OD-7 → replaced by the BB-row (§2.1 v2
> spec). **A rewritten v2 plan-set is required after the user reviews the
> two v2 specs.** Do not dispatch implementers on this document.

Authoritative input for the Phase-2 implementers **after** the grill gate closes
each OPEN DECISION. Mechanisms are functional specs (analyzer-derived, main
agent synthesized); implementers translate, they do not redesign.

Cross-part contract (pinned, not decidable by implementers):
- Part 1 exposes `BTBWindowReq{start_pc,tid} → BTBWindowResp{window_base,
  records[16]{valid,offset,target,br_type,is_call,is_return,is_indirect,
  is_uncond,inst_size_bytes}, count}` — **target resolved to an address in the
  resp** (A2/FL-3a), and keeps the legacy per-address API as a bridge.
- Part 2 emits per FT into the existing insert req: `{start_pc,end_pc,
  pred_target,is_branch,branch_taken,bb_idx}` (terminal/first-member only;
  interior members are not representable until part 3; k=1 lossless).
- Part 3 adds `ftq_slots[16]{valid,br_type,pred_taken,inst_size}` +
  `window_base` to FTQInsertReq/FTQEntry/head views; BAC fills terminal_slot
  at insert; FTQ only verifies (`terminal_pc+inst_size==end_pc`, env-gated).

Harness corrections (all parts — analyzer-verified):
1. `PYO3_PYMTL3_COPY` does **not** redirect block-test imports; run block
   tests **inside** the copy dir. The env var applies to
   `_run_one_test_worker.py` / tools only.
2. Two block-test dirs in one pytest session = import pollution; run
   per-directory.
3. `rv64uc-v-rvc` TIMEOUT@30k is pre-existing; must-not-worse gate.
4. Baselines measured today: BPredUnit 99, BAC 96, FTQ 82, Decode 105,
   Fetch 186, FrontEnd 72, ROB 59, Commit 65, Rename 84 — all green on
   canonical and all three copies.

---

## Part 1 — btb-window (sa-btb-window-pymtl3)

**Mechanism (per A1):**
- Window entry `{valid, tag, records[16]}`; key `align(pc,FT_SIZE)`;
  `win = pc>>FT_SHIFT`; **`index = win % num_sets`** (A1/F1 — naive
  `(base>>1)%16` collapses everything into set 0); tag masked to
  `cfg_tag_bits` (finally enforced); records sparse, one per 2B slot;
  start pc derived, inst_size stored in BYTES, wire 0/1 encoding converted at
  exactly one interface boundary (A1/F14).
- Shared target slots `_state_slot_target[set][16]`, occupancy **recomputed**
  from live records in `up_process` (no refcounts — one referrer by
  construction; eviction/flush/release automatic). Slot-consuming record set:
  **OD-1**.
- Admission: merged writes grouped by (set,tag) in pending order; way hit →
  record merge; else victim = first invalid way, else LRU→MRU accumulation
  until `free_slots ≥ needed` (may destroy sibling windows — OD-1); should-
  never-fire assert if still short (unreachable, `needed ≤ S`). Random
  demotion: **does not exist in code** (A1/F10) — the real delta is
  invalid-way-preferred victim selection; ADR §1 sentence to be corrected.
- Pending arrays: updates depth 8 (=cap; A1/F6a), MRU depth **2 deduped
  (set,way)** (A1/F5a — 85–90 % of scan cycles straddle 2 windows, measured);
  rdy() = free entry; assert-not-overwrite on full (F11).
- Bridge: legacy `access_req` = window read + record-at-equal-start select;
  hit resp carries probe pc (BUG-1 filter becomes tautology); `addr+2` ghost
  hit **dropped** (A1/F4a, measured unobservable to BAC, hazard to BPU);
  install visibility stays exactly 1 cycle (pins `:629-631` test pattern).
- New callee `window_req` wired+tested, zero production callers in part 1
  (intentional — state in merge note, F15). Constraint edges:
  `M(window_req)(.rdy) < U(up_process)`; keep all existing edges; part 2 must
  use U-form edges if calling from `up_bpu_comb` helpers (2026-09-06 lesson).
- Coupling assert: `BTBCL.cfg_ft_size == BAC.cfg_fetch_target_width` (F13).
- Test rewrite owed: `test_bpred_unit_cl.install_btb_entry` (22 white-box
  sites) → `update_req`+ticks; keep 5 direct access_req asserts; BAC mocks
  (4) unchanged as bridge proof. `o3_rtl`/`fv_cl_rtl` BTB counterparts: **OD-6**.

**OD-1** slot pool sizing + consumers: (a) `S=16`/set, dense eviction may
kill siblings; consumers = direct conds/unconds/calls **+ return/indirect in
the landed config** (iPred is OFF; BTB is their only target provider —
measured jalr=3); (b) `S=assoc×16=64`; (c) per-way partitioned 16;
ADR-strict metadata-only needs a `_complete_prediction` fallback change →
deferred into part 2's ownership. Rec: (a)+slot-occupancy test.

## Part 2 — pred-ft (sa-pred-ft-pymtl3)

**Mechanism (per A2):** new `CPredBatchLookupReq/Resp` (fixed-16 arrays,
keys pre-`_last2byte_key`ed by BPU), `BPUPredictFTReq/Resp`; gshare
`batch_lookup_req` = pure `_state_counters/_state_ghr` reads, no alloc, no
`_next_*` writes; capture = one `chkpt_alloc_ghr(tid, PAYLOAD)` + one
`hist_buf.alloc` (`condOwnAlloc=True`); legacy `predict`/`lookup_req` become
1-member adapters (also serve `_do_predict_for_predecode` + latency-2 tests —
A2/FL-4a). k ordered single-bit `update_hist_req`s through the existing
pending array; existing `M(update_hist) < U(up_process)` covers it; capture
precedes pushes by construction (`_state_ghr` is register-committed); no new
U<U edges. RAS/iPred terminal-only. ADR-0044 gate re-pointed (entry rdy →
capture rdy; docstring) — needs unchanged (1+1+1+1). BAC formation loop per
ADR §3 (window req ×1 → filter `< start_pc` → cap truncate → predict_ft →
terminal/window-edge/over-cap continuation same-window re-read); zero-member
FT: no BPU call, FTQ inherit already landed (`ftq_cl.py:890`);
`max_ft/taken=1` asserts untouched. Hist entry gains `ghrK/ghrBits` now
(A2/FL-5i; inert at k=1; part 3 consumes).

**OD-2 (payload — ADR-0047 §5 text is WRONG about the landed code):**
analyzer probe + `bpred_unit_cl.py:1690-1691` show the checkpoint is
overwritten with the **live predict-time read GHR H0** every predict
(`chkpt_write_entry` after the eager `(R<<1)|pred` alloc; SM applies allocs
before write_entries). The landed convention is "row stores its own start
GHR" (2026-09-15 lazy-successor rework), i.e. 0019's pre-FT-snapshot
semantics, NOT 0023's advanced payload. Options: **(P-A)** adopt
`stored = H0` (k-bit generalization trivial: k=0..16 all store H0; members'
train image = stored H0 = lookup image; parity by construction), amend ADR
§5 wording; **(P-B)** store `(H0<<k)|bits` literally + delete the :1691
write — re-introduces the eager form 09-15 removed, breaks
restore→index→replay, k=1 parity fails. Rec: **P-A**. (This supersedes grill
D2/D7's premise; the ruling "extend today's scheme" survives — it was today's
scheme that moved.)

**OD-3 (window-edge vs parity — A2/FL-2):** terminal-less FT ending at the
aligned edge changes FT geometry vs today's `start+32` (unaligned starts are
the norm) → k=1 bit-parity impossible with it in part 2. Options: **(A)**
part 2 keeps `start+32` legacy end; window-edge rule lands with part 3
(geometry already changes there); **(B)** adopt window edge now; acceptance
relaxes to value-stream + measured delta (ADR §12 yardstick). Rec: (A).

**OD-4 (over-cap no-taken FT end — A2/FL-11):** end = last included member's
`pc+inst_size` (fall-through), continuation re-reads same window. Rec: adopt.

**OD-5 (bimodal — A2/FL-6):** `BimodalCL` cannot be composed today (5 gshare-
only port wirings; elaboration fails; no train-mode knob). Options: (a) fix
parity now (~40 lines, wider blast radius); (b) batch at unit level only,
Open Issue recorded. Rec: (b).

## Part 3 — ftq-walk (sa-ftq-walk-pymtl3, re-copy after parts 1+2 merge)

**Mechanism (per A3):** FTQ entry + `slots[16]` + `window_base`; immutability
(write-once, reference-shared); BAC filters sub-start slots at insert; fetch
attach = direct index, `pred_pc = pred_taken ? ftq_pred_target : pc+size`;
exit/stop-and-jump tests unchanged; interior members provably not-taken ⇒
exactly one pred_taken per FT. Decode/Rename/ROB/Dispatch/FUPool/Commit:
**zero change** (proven: per-inst fields already carry the whole contract;
`branch_mispredict = actual_target != pred_target` catches both direction
errors — A3 §1). `is_branch/branch_taken` kept as derived terminal summary
(A3/F-1a). Zero-member FT keeps `pred_target=0` sentinel (A3/F-2 — ADR §6
"fallthrough" wording to be amended). 35 spec tests already authored RED in
the copy (A3 §4 table) — implementer keeps them as the TDD set.

**Verified 2026-09-19 (user probe):** BTB-miss conds have **no decode-time
row or squash** — decode Case-3 is removed and `dec_bpu_btb_miss` has no
composed producer (`decode_cl.py:1566/:1600` never pass `is_btb_miss=True`);
the type-2 `PlaceholderOnly` path (BAC :628-675, `_do_placeholder_alloc`) is
**composed-dead**, kept alive only by unit tests. Live path = inherit the
FTQ row through ROB + resolve-time type-1 promote (own new hist row + own ck
at `(live<<1)|resolved`, `endBlocked`, BTB install; `bac_cl.py:505-560`,
`bpred_unit_cl.py:2194-2256`; ADR-0016 site (c) marks it block-end at
commit). Payload asymmetry to keep in view: predict rows store H₀ (lazy,
`12501da8cb` 2026-09-15 dropped 0023's eager successor prealloc), while the
promoted row's ck is the only surviving advanced-value writer — its base term
is the live register because the 0043 carry is unlanded (OD-8). A3's two
green type-2 guard tests pin the interface, not composed liveness — keep, but
build no 0047 logic on them; dead-path cleanup tracked separately.

**OD-6 — RTL/FV counterparts** (A1/F9): `o3_rtl/btb_rtl.py` + `btb_ifc_rtl` +
`fv_cl_rtl/auto/btb_fv_config` describe per-branch BTB and go stale. (a)
leave, record deferred RTL pass; (b) regenerate now. Rec: (a).

**OD-7 (row shape — A3/F-3, hardest):** (a) **members-in-row**: one hist
entry per BB carrying `members[]` list (k in program order; `{pc,inst_size,
br_type,pred_taken,actuallyTaken,target}`) — matches ≤1-hist-row gate; ADR
§7 "consume consecutive hist entries" sentence reworded; or (b) per-member
hist entries sharing one checkpoint idx — P3 releases naturally but hist
occupancy ×k and ADR-0044 gate shape breaks. Rec: (a).
Sub-decisions folded (all rec'd): corrective identity via `pc ∈ owner/
members` gate — non-member BTB-miss keeps today's own-row promotion
(A3/F-4i; ADR §6 "BTB-miss unchanged" gets one precise amendment: the gate
rule is new); k-bit squash restore computed by BPredUnit and passed via
EXISTING `cPred_train_restore_valid/ghr` fields — gshare stays dumb
(A3/F-5b); walk = k-cycle sub-walk, one member/cycle, release on last
(A3/F-6a, ≤8 cycles commit latency); §7 sentence: counter writes exist only
in `commit` mode — default `squash` mode arm stays restore/replay/release
(A3/F-7).

**OD-8 (ADR-0043 anchor is unlanded — A2/FL-7):** grep shows
`bpu_predict_ghr/ftq_ghr` absent; 0043 says Accepted but the mechanism is not
in the tree (superseded by the 09-15 lazy-successor rework?). ADR-0047 §10
lists 0043 as "landed, not reopened". Action options: (a) amend 0047's anchor
line + ask 0043's real status (docs-only); (b) treat as spec gap needing its
own ADR. Rec: (a) now, status check inline.

## Merge order and conflicts

Strictly serial: **P1 → P2 → P3** (same-file overlaps: P2 rewrites BAC
call sites P1 preserved; P2/P3 both in `bpred_unit_cl.py` — different
functions, but P3 starts from a fresh force-copy of canonical with P1+P2
merged). Each implementer: tests-first on its copy (P3's 35 RED tests already
exist), full per-directory block regression, then `_run_one_test_worker.py`
smokes (bne/beq/jalr/rvc/dirty) both train-modes × seeds {0,1,2}; acceptance
= value-stream identity at k=1 (OD-2/3 resolve the payload/geometry that
parity pins). Main agent merges per merge-flow (fix-only, verification
sub-agent, staged checkpoints, git restore on fail).
