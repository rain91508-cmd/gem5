# Analysis C — Feasibility of AMO / LR-SC / aq-rl-FENCE ordering in LSQ v2

**Date:** 2026-10-03
**Analyzer:** Analyzer C (pyo3-debug two-phase spec-refinement workflow, Phase 1 — analysis only)
**Problem (one):** does the v1 AMO/ordering architecture remain feasible in the v2 architecture?

**Inputs read.** The v2 spec set (Block + StoreUnit/LoadUnit/PSQ/VSQ/LRQ/RAW/RAR/ParentCL/TestbenchInjection); `docs/reviews/response_2026-10-03-lsq-v2-spec-set-reviews.md` (authoritative rulings F-7/F-8/F-12/F-36/F-58, Q-1, Q-5′, Q-6, Q-13/INV-RECOVER); v1 specs (`LSQ_Block_Spec` §1.13/§3.9/§3.12, `SQStoreCL`, `LQCoreCL`, `LSQParentCL`); v1 ADRs 0020/0024/0027/0029/0035/0041 (status lines checked: 0041 `Implemented (2026-09-26, c30271d5f5)`, 0024 `Accepted`, 0035 `Accepted`); v1 code (`sq_store_cl.py`, `lq_core_cl.py`, `lsq_parent_cl.py`, `dispatch_cl.py`, `commit_cl.py`); XS `AtomicsUnit.scala` (614 lines) + `xiangshan-lsq-spec.md` §12/§14/§6.4.

**Premise correction that shapes everything below.** The briefing described v1's model as "AMO = LQ+SQ pair executed inside the LSQ … `non_spec` stall until Commit's `nonSpecInstReady`". That is **not** v1's AMO mechanism. In v1, `non_spec` is set only for **SC and fence-store** — `lsq_parent_cl.py:893`: `"non_spec": is_sc or is_fence_store`. The AMO **LQ half is an ordinary speculative, out-of-order load** (constrained only by StoreSet `pending_producers`); its **SQ half is an ordinary commit-gated store whose data is overwritten with `f(old, rs2)` when the LQ half's D-Cache response arrives** (`lq_core_cl.py:1590-1591` → `sq_store_cl.py:1395-1426` → gate at `sq_store_cl.py:2590-2594`). v1's AMO atomicity comes from (i) the write happening after commit, and (ii) the read being ordered against older stores by the **forwarding CAM** (which covers every un-acked store, including committed-but-undrained ones), with the **violation scan** as repair. Getting this right matters: it means the portable v1 contract is *forwarding + repair*, not *drain-then-execute* — and it means what v2 must re-home is the LQ half, not a non-spec gate.

---

## 1. Executive verdict

**Feasible, with named amendments.** No structural redesign. v2 already carries the whole v1 ordering skeleton — barrier placeholders (PSQ §3.6), `sc_released`'s release≠commit (PSQ §3.5), `nonSpecInstReady` (parent §3.3), aq-class drain ordering (`C_ST`, LRQ §3.2), post-commit drain (I4) — and the AMO ordering contract reduces to mechanisms v2 already has (`C_ST` + `sq_drain_ptr`). What is missing: (a) **AMO pair transport** (which store slot belongs to an AMO), (b) a **drain gate** for the atomic read, (c) the **RMW hook** (the v2 home of `set_amo_data`), (d) the **SC verdict**, which v2's StoreUnit §5 wrongly states as "`reservation_valid` only" when v1 code checks three terms, and (e) a **commit-scan / `allValid` ordering** hazard that lets an AMO's store half retire but never drain.

**Largest single risk (named): the AMO's SQ half can retire but never become `committed`, after which the in-order drain HOL-blocks the whole thread forever.** Mechanism: v2's commit scan sets `ctrl.committed` only for slots in the range delivered by `set_can_wb_range`, and VSQ §3.2 #3 fires that range **only when the retire frontier advances**. The AMO's PSQ slot reaches `allValid` only after the AtomicsUnit round-trip, which is triggered by the LQ half's completion — i.e. after that AMO could already have retired (the LQ half's `lsq_execute_resp` is exactly what completes the instruction to WriteBack). The slot therefore sits at the PSQ head in `addrValid ∧ dataValid ∧ ¬committed`, blocking every subsequent drain. PSQ §3.4's own sentence — "they are re-examined every cycle against the current retire frontier" — claims otherwise, but the mechanism it points to (`set_can_wb_range`) fires once per frontier advance; the two sentences contradict each other. This is a **hang**, not a wrong value, and any workload whose AMO commit window is narrower than the AtomicsUnit latency can trigger it. The fix is one sentence (§2.1).

**Per-checklist verdicts (detail in §2):**

| # | Item | Verdict |
|---|---|---|
| 1 | AMO RMW execution point + ordering contract | **Feasible with 2 amendments** (atomic drain gate; commit-scan re-examine). NOT the briefing's expected "wait for empty PSQ" — in v2 forwarding already covers undrained stores. |
| 2 | AMO LQ half in the stateless pipeline | **Feasible with 3 amendments** (pair transport; RMW hook; `translate_req` command class). v2's own `is_amo_half` is a declared no-op (LoadUnit §3.9) — the hole is real. |
| 3 | LR/SC skeleton | **Feasible with 3 amendments** + **1 factual defect**: StoreUnit §5's "verdict = `reservation_valid` only (v1 rule)" contradicts v1 code and v1 spec. |
| 4 | aq/rl + FENCE ordering | **Feasible; v1's finer model is re-expressed and should be kept** (do not adopt XS's blanket NoSpec+BlockBack). Two amendments: publish `sq_drain_ptr` (F-7), record the aq-disable timing delta. |
| 5 | AtomicsUnit boundary | **Recommend option (a)** — LSQ-internal, recorded in StoreUnit; delete the bypass row. (§3) |
| 6 | Fault/edge cases | **Gaps**: NC/MMIO atomics → access fault (unspecified); atomic misalignment (v1 latent, v2 *actively wrong* because it splits). |
| 7 | Snoop/release interaction | **No new hole.** Benign by construction (RAR preserves the older load's result, which is exactly the AMO's RMW input). One thing to record. |

---

## 2. The seven checklist sections

### 2.1 Item 1 — where the AMO RMW executes in v2, and its ordering contract

**v1 mechanism (spec + code).** `LSQ_Block_Spec §3.9` states the shape: an AMO allocates two entries (`insert_load(is_atomic=True)` + `insert_store(is_atomic=True)`), the LQ entry "reads the old value via the ordinary load path", the SQ entry "writes the new value via the ordinary store path". Code:

- `sq_store_cl.py:1395-1426` — `set_amo_data(sq_idx, old_val)` computes `new = f(old, entry["store_data"] /* = rs2 */, entry["amo_op"], entry["size"])` (`_amo_compute_new`, `sq_store_cl.py:50`) and caches it in `pending_amo_data_new_val`.
- `lq_core_cl.py:1590-1591` — triggered by the LQ half's **D-Cache response** completion (three sites, `:1590/:1672/:1753`; the third is the non-split path — i.e. every completion path).
- `sq_store_cl.py:2590-2594` — the write engine holds an AMO while `!amo_data_ready` and retries.
- The read is ordered against older stores by the **forwarding CAM**, which scans `[sq_head, tail)` and holds **issued-but-unacked** entries, so committed-but-undrained stores are covered. The only self-exclusion is the paired slot: `sq_store_cl.py:1001` `if load_is_atomic and idx == load_sq_idx: continue`.

**So v1's answer to "does an AMO read stale memory?" is: if an older store covers it, it does not read memory — it forwards; if it did read memory while an older store was untranslated, the violation scan clears and re-executes it.** v1 never needs "wait for SQ empty". This is *not* a latent bug masked by the TB.

**v2 current state.** StoreUnit §3.3 #3: "**AMO (`is_atomic`):** bypass `rs2_data` + `amo_op` to the AtomicsUnit …; the AMO result data returns through the same port tagged with the SQ half's `sq_phys_idx`". Block §1 out-of-scope table: "AtomicsUnit bypass path | v1 AMO = LQ+SQ pair (ADR 0024 D3) kept." Block §6.3 (the LR/SC flow) does not mention the AMO RMW at all. So the RMW's *trigger*, *old-value source* and *ordering contract* are all unstated in v2.

**Is v2 stale by construction?** No — PSQ §3.3's forward window is `in_window = slot ∈ [deq_ptr, min(Q.sq_snap, phys_enq_ptr))`, i.e. it covers exactly the committed-but-undrained range (`deq_ptr` is the drain pointer, so everything below it has already reached TB memory). v2 agrees with v1 here. **The briefing's "AMO issues while older stores' bytes are still in the PSQ ⇒ stale read" does not hold for v2**, *provided* the AMO's own slot is excluded. And that exclusion itself is the hole.

**The real hole (1a) — no self-skip and no pair transport.** v1's self-skip needs the paired store slot ID, carried on the LQ entry as `sq_idx` (`lq_core_cl.py:201`, set by dispatch at `dispatch_cl.py:1012-1063` — "the SQ allocates first, so the paired LQ can carry `sq_idx`"). In v2:

- PSQ §2's `ctrl[]` table has **no `is_atomic`/`is_amo` field at all** (grep: `is_atomic|atomic|amo` = 0 hits in the PSQ spec).
- PSQ §3.3's candidate filter — `allocated ∧ addrValid ∧ ¬vec_inactive ∧ sc_state≠failed ∧ ¬is_cbo(clean/flush/inval) ∧ in_window ∧ overlap` — has **no self-skip term**.
- `is_amo_half` appears only twice in the whole v2 set: on LoadUnit §1.1's `execute_load` payload, and in LoadUnit §3.9's "an ordinary pass, **no special-casing here**". It is a declared no-op.
- The frozen `insert_load` (Block §3.1) carries `is_atomic`, `is_acquire`, **and `sq_idx`** — but no v2 internal payload carries the pairing; LoadUnit §1.1's payload drops `sq_idx`.

Consequence: today an AMO's LQ half can treat **its own** store half as the youngest PSQ candidate. If the STA has already run, `addrValid` is set and the state is `¬dataValid` (the AtomicsUnit result has not arrived) ⇒ `data_invalid` ⇒ LoadUnit raises `C_FF` with `block_ref` naming exactly that slot ⇒ the load waits for data that only arrives *after* it completes itself ⇒ **self-deadlock**. If the result has already arrived, the load hits `hit` and forwards the **new** value as the *old* value ⇒ **silently wrong architectural state**. Both are fatal, and no current test can detect either.

There is one *accidental, non-mechanistic* protection fragment: if the LQ half is dispatched before the SQ half, `sq_snap` is taken at or before the AMO's own slot and `min(sq_snap, phys_enq_ptr)` excludes it. v1 deliberately dispatches the **store** first (`dispatch_cl.py:1012-1018` comment), which under v2's window rule puts the AMO's own slot *inside* the window. Do not rely on this; it depends on allocation order and is invisible.

**Proposed mechanism (1a fix — preferred: make the exclusion structural, not a self-skip).**

> **Invariant AMO-DRAIN (new).** An access marked `is_amo_half` (equivalently, any uop whose paired half performs an RMW) must not issue its D-Cache PA read until every **older** store of its thread has left the PSQ.
>
> - **Owner:** LoadUnit s2's ordering gate (LoadUnit §3.3). No new port: reuse the **existing `C_ST` cause** — mark the AMO's load uop with `aq_class` at dispatch (derivable from the frozen `is_atomic` argument alongside `is_acquire`), so the existing row `aq_class ∧ ¬is_not_before(sq_drain_ptr, sq_snap) → C_ST` fires. The replay/wake machinery is LRQ §3.2's `C_ST` row, unchanged.
> - **Signal:** `sq_drain_ptr` (LRQ §1.2). **That signal currently has no producer** — this is finding F-7 (confirmed: `sq_drain_ptr` / `rob_head` / `tlb_walk_done` / `st_data_ready_vec` all appear 0 times in `LSQv2_LSQParentCL_SubBlock_Spec.md`). Per F-7's proposed fix: parent §1.4's status-publication table names PSQ `drain_status.deq_ptr` (PSQ §1.2) as the producer. **F-7 therefore upgrades from editorial to a Gate-1 blocker**, because under AMO-DRAIN `sq_drain_ptr` carries correctness.
> - **Why this removes the self-skip:** when the gate finally passes, `deq_ptr ≥ sq_snap`, so the forward window `[deq_ptr, min(sq_snap, phys_enq_ptr))` is **empty by construction** ⇒ the AMO's forward query returns `miss` ⇒ it reads the D-Cache, which provably holds every older store's bytes (they drained before the gate opened). No candidate can be selected, so **forwarding needs no `is_atomic` field, no self-skip term, and no pair transport** — the pairing is needed only for the RMW hook (§2.2).
> - **Timing:** same as the existing `C_ST` — the pass takes one `C_ST` replay, the LRQ re-issues it when `sq_drain_ptr` advances, LoadUnit s0 priority 2. No new latency contract.
> - **No deadlock:** the AMO's own store half is *younger*, so it cannot block its own read (`sq_snap` is the dispatch frontier; `deq_ptr ≥ sq_snap` refers only to older stores). LRQ §3.6's liveness argument already covers this cause verbatim ("`C_ST/C_SMF` is realised by the post-commit drain (Commit retires stores independently of any younger load's replay state)").
> - **Additional benefits:** (i) the AMO never RAW-registers (RAW §3.1 #1's condition `is_before(st_addr_ready_ptr, sq_snap)` is false once the drain frontier passes `sq_snap`), so the RMW input can never be invalidated afterwards; (ii) `C_FF`/`C_SMF` cannot fire (the window is empty); (iii) the only remaining pre-gate replay causes are `C_TM`/`C_RAR`, both of which fire *before* any PA read is consumed. Hence §2.2's single RMW hook is reliable in a replay-based pipeline — this, not ordering, is the strongest argument for the gate.

**Proposed mechanism (1b fix — the commit-scan / `allValid` hazard).** PSQ §3.4's scan is described as range-based ("for slots in `[phys_lo, phys_hi)` (the VSQ retire range)"), while the same paragraph claims a non-`allValid` slot "is re-examined every cycle against the current retire frontier". VSQ §3.2 #3 fires `set_can_wb_range` **only when the frontier advances**, so the re-examination does not exist. Fix (one sentence, and it makes the existing sentence true):

> **PSQ §3.4:** the commit scan **traverses `[deq_ptr, retired_ptr)` every cycle** (a read-only walk against PSQ's own `deq_ptr` and VSQ's `retired_ptr`, the latter already required by F-36), setting `committed` on every `addrValid ∧ dataValid` slot in that range — not merely on the range `set_can_wb_range` delivered. `retired_ptr` never moves backward (VSQ §2), so this is monotone and idempotent.

Alternative (narrower, needs a completion-contract statement): define an AMO instruction's ROB-side completion to include the AtomicsUnit result write — i.e. the AMO's SQ half must be `allValid` before that AMO can retire. That couples the ROB completion contract to an LSQ-internal latency and needs a FUPool/WriteBack boundary statement; **prefer the PSQ-side traversal**, which is local and also closes the generic class "any store whose `allValid` lands after its retire range" (M8's "STD is always delivered" obligation belongs to the same class).

---

### 2.2 Item 2 — the AMO LQ half in v2's stateless pipeline

**v1 mechanism.** The LQ half is an ordinary load: `is_atomic` only skips *its own* forwarding (`SQStoreCL §3.3` "atomic store → return partial"; code `sq_store_cl.py:1001`); on completion it fires `set_amo_data` (`lq_core_cl.py:1590-1591`); `set_reservation`/`is_lr` are separate. The insert-time mark (`is_atomic`) is in `LSQ_Block_Spec §2.1`.

**v2 current state.** LoadUnit §3.9: "**AMO load half** (`is_amo_half`): an ordinary pass, no special-casing here; the LQ+SQ pairing (ADR 0024 D3) is dispatch/StoreUnit machinery." LoadUnit §1.1 carries `is_amo_half` on `execute_load`; LoadUnit §1.3's combinational reads and §1.2's outputs have **no AMO-related interface** (`set_reservation` is for LR only). Block §3.5(a)'s `VecLSQUop` and the scalar payloads carry no pairing field.

**Where does the old value come from?** Nowhere specified. StoreUnit §1.2's output row is "AMO data bypass | AtomicsUnit (plan-set R9) | `(sq_idx, rs2_data, amo_op)`" — a **one-way input port**: it has no old-value parameter, and its only return is "the AMO result data returns through the same port" (StoreUnit §3.3 #3, i.e. the PSQ `write_data` return). So the AtomicsUnit cannot obtain the old value from anything v2 wires. In v1 it came from the LQ half's own result, inside the LSQ. v2 has no equivalent internal path.

**What completes the LQ half?** LoadUnit §3.4 row 6 (ordinary `lsq_execute_resp` + `fu_real_complete` + `sb_setReg`, `mark_committed`). Architecturally correct, no change needed.

**Does v2's LoadUnit know `is_amo_half`?** It receives the bit, but §3.9 declares it inert and §3.3's gate reads only `strictly_ordered`/`aq_class`/`ss_dep`. So today the AMO's read is fully speculative and out-of-order with no ordering gate — which is *exactly v1's* situation, so it is **not** a divergence; the divergence is that v2 lacks v1's self-skip and repair hook.

**Proposed mechanism (2a — RMW hook, the v2 home of `set_amo_data`).**

> Add an **internal** interface (Block §3.6 — free, no ADR): LoadUnit §1.2 gains `amo_old_value(sq_phys_idx, data, size)`, fired at the completing `is_amo_half` pass's **s3 row 6** (the same fire point and once-per-completion discipline as LR's `set_reservation`). StoreUnit gains a small `amo_rec[sq_phys_idx] = {rs2, amo_op, size, old, fired}`, written at STD accept (where `rs2_data`+`amo_op` already arrive, StoreUnit §3.3 #3) and completed by that call; StoreUnit then issues PSQ `write_data(sq_phys_idx, new)` — the slot's **only** data write. Pair transport: the AMO's `sq_phys_idx` reaches LoadUnit via the Q-5′ dispatch-latched pending table (keyed by `lq_idx`, which already owns the `{pc, sq_snap, ss_dep}` verdict) — **not** via VLQ/VSQ entries, and **not** via a frozen-port change. Dispatch obligation (the mirror of the external LSQv2 set's Block §3.5(a) hand-off contract): allocate the AMO's **SQ half first** and stamp its `phys_start` into the LQ half's pending record (v1's rule, `dispatch_cl.py:1012-1018`).

**Proposed mechanism (2b — the double-write landmine).** PSQ §3.2 asserts "any other second `write_data` to a slot is a hard error (StoreUnit §3 guarantees once per flow)". For an AMO, if STD accept writes `rs2` into the slot *and* the AtomicsUnit result writes the new value, the AMO **trips this assert by construction**. StoreUnit §3.3 #3 does not state that STD accept emits no `write_data`. Fix (one sentence, plus a test):

> **StoreUnit §3.3 #3:** STD accept for an `is_atomic` slot **does not** call PSQ `write_data`; the AMO's only data write is the post-RMW `write_data` from `amo_rec`'s completion. (So for an AMO slot, `dataValid` is set when the RMW lands — which is precisely what PSQ §3.4's commit scan must tolerate; see 1b.) Make this normative and assert it in `test_amo.py`.

**Proposed mechanism (2c — translation command class).** v1/XS: `AtomicsUnit.scala:503` sets `io.dtlb.req.bits.cmd := Mux(isLr, TlbCmd.atom_read, TlbCmd.atom_write)` — AMO/SC translate with **store** (write) permission unless it is an LR. v2's `translate_req(tag, vaddr, tid, is_load, force_virt)` (Block §3.1) has only `is_load`, so the AMO's LQ half translates as a **load**: a store-only page (PTE W=0, or MXR/SUM-dependent) would pass translation and then perform a write, and the trap class (load page fault vs store page fault) would be wrong. v1 ADR 0039's F2 note is exactly this failure class ("the store page fault was previously silently dropped"). Fix: the DTLBProbeCL addendum (E2's owner, M13) adds an atomic command class; LoadUnit's `translate_req` carries `is_amo_half`; the `is_load` field becomes a 3-valued command (`ld`/`st`/`atom_w`). Flag as a **new gap** (no v2 spec mentions it).

---

### 2.3 Item 3 — the LR/SC skeleton in v2

**v1 mechanism (spec + code).**
- Reservation registers: per-tid `state_reservation_valid/addr/pc` in `sq_store_cl.py:394-396`; set by LR at completion (`lq_core_cl.py:1578-1584`, `set_reservation(phys_addr, tid, pc)`); cleared on SC resolution, on an AMO's **issued** writeback (`sq_store_cl.py:2842-2843`), and on snoop (`lq_core_cl.py:2218`). Squash clears younger reservations (`LSQ_Block_Spec §3.8`).
- **SC verdict — three terms, not one** (`sq_store_cl.py:2650-2655`): `reservation_valid ∧ (reservation_addr & ~0x3F == sc.phys_addr & ~0x3F) ∧ reservation_pc < sc.pc`. The third is the WAR/age guard (the reservation must have been set by an LR **older** than the SC).
- Translation + violation scan run speculatively while `non_spec` holds execution (`LSQ_Block_Spec §1.13`; code: the scan fires on TLB response in `up_process_insert`, and `up_once_store_translated` gates only the FSM step `translated → executed`, `sq_store_cl.py:2098-2130`).
- `non_spec_release` is the sole setter of `sc_released`, rob_idx-keyed (`sq_store_cl.py:1876-1930`).
- The write engine holds an SC until `eff_addr_valid ∧ data_valid` (**Fix B**, `sq_store_cl.py:2595-2603`), and the SC-failure path sets `pending_store_complete` so the SQ head does not wedge (**Fix A**, `sq_store_cl.py:2656-2680`).

**v2 current state and mapping.**

| v1 rule | v2 home | Verdict |
|---|---|---|
| Reservation registers (ADR 0002 partition) | StoreUnit §0 "live here"; §2 `rsv.{valid,addr,rob_idx}` | ✔ mapped (+`rob_idx` for squash age) |
| LR = ordinary load; `set_reservation` at completion | LoadUnit §3.9 + §3.4 row 6 | ✔ mapped |
| SC speculative translate + scan | StoreUnit §3.2 #1 ("record `sc_rec` … the RAW query runs speculatively even while `non_spec` holds execution; the non-speculative gate is only on the drain side") | ✔ mapped |
| Release ≠ commit; `sc_released` sole setter | PSQ §3.5 + §1.1 `non_spec_release`; parent §3.3 | ✔ mapped |
| SC-failure completion (1-cycle event) | StoreUnit §3.4 #2b (`lsq_execute_resp` rd=0/1 + `fu_real_complete` + `sb_setReg`) | ✔ mapped |
| SC failure must pop the head (Fix A) | PSQ §3.5 "an `sc_state=failed` SC performs a no-op pop" | ✔ mapped, **conditional on H1's fix** (`sc_failed` slots must be `pop_eligible`; H1's accepted fix lists it) |
| SC never forwards | **Deliberately changed to V2-F1** | ✔ resolved |
| Snoop clears reservation | **Retired** (RAR §7, single-hart TB rationale) | ✔ resolved, not a new hole |
| **SC verdict = 3 terms** | StoreUnit §5: "**SC verdict = `reservation_valid` only** (v1 rule; no address compare …)" | ✘ **factual defect** |

**Defect 3a (factual).** StoreUnit §5 misstates the v1 rule and in doing so drops the cache-line comparison and the LR age (WAR) guard that v1 needs to pass `rv64ua-p*`. This is the same class as the v1 lrsc fixes recorded in code (Fix A/B, `reservation_pc < entry["pc"]`): without the line check, an SC can succeed on a reservation for a *different* line that merely happens to be active; without the age check, an SC can succeed on a reservation set by a *younger* LR. Block §7's acceptance target (lrsc violations 1007/963 → near 0) is exactly the metric that degrades. Both inputs are already available in v2's structures: `rsv.addr` (set by `set_reservation(tid, paddr, size)`, LoadUnit §1.2) and `rsv.rob_idx` (already needed for the squash rule, StoreUnit §3.4 #3), versus the SC's own `paddr`/`rob_idx` (from `sc_rec`, `sc_rec[sq_phys_idx] = (paddr, pc, rob_idx, …)`, StoreUnit §2).

> **Fix.** StoreUnit §3.4 #2 / §5: the verdict is
> `rsv.valid ∧ same_line(rsv.addr, sc_rec.paddr) ∧ is_after(sc_rec.rob_idx, rsv.rob_idx)`
> (line granularity 64 B, matching v1's `& ~0x3F` mask and the granularity v1 code uses to clear reservations). Record the deletion of the "only" claim in §5 as the retirement of a simplification ("single hart simplified it") — not as a faithful v1 statement.

**Gap 3b — `sc_eval` is an ungated, unlatch single-shot.** Parent §3.3 routes `nonSpecInstReady`'s SC branch to StoreUnit `sc_eval(tid, rob_idx)`, which (StoreUnit §3.4 #2) computes the verdict from `sc_rec[sq_phys_idx]` and writes the PSQ resolution. But `sc_eval` fires on **ROB-head release**, while `sc_rec` is written at **STA s1** — STA issues from the IQ on its own schedule. Two failures:

1. **No paddr yet** → the verdict reads `sc_rec`'s "invalid" fields. v1 hit exactly this and deferred resolution (Fix B: hold the write-engine walk until `eff_addr_valid ∧ data_valid`). v2's `sc_eval` has no equivalent guard (`sc_rec[sq_phys_idx]` is reset to `invalid`, StoreUnit §2).
2. **Lost release** → `nonSpecInstReady` is a 1-cycle call; if `sc_eval` cannot evaluate, the release is gone. `sc_released` (set by the same parent-routed PSQ branch, PSQ §3.5) is **sticky**, but `sc_state` stays `pending`; the drain gate `sc_released ∧ sc_state≠pending` (PSQ §3.5) then can never be satisfied and the slot blocks the in-order drain **forever**.

> **Fix.** Make `sc_eval` an **armed intent, not an edge**: the parent's SC branch release sets `sc_rec.armed = True`; StoreUnit evaluates it in its own `@update_once` each cycle, gated by `sc_rec.valid ∧ PSQ.slot_ctrl(sq).addrValid` (i.e. STA s1 has landed and `sc_rec` is complete), and clears `armed` when it performs the resolution write. This is v1's Fix-B gate re-homed, and it is the same "poll committed state" pattern the rest of v2 uses (LRQ §1.2's design principle).

**Gap 3c — the reservation squash-clear has no caller.** StoreUnit §3.4 #3 defines the rule ("clear `rsv` when `rsv.rob_idx` is younger than the flush point"), but the parent's in-order squash fan-out (parent §3.2) lists VLQ, VSQ, PSQ, RAR/RAW, LRQ, MergeBuffer, VectorLSQ, StoreSetCL — **LoadUnit and StoreUnit are missing** (this is F-12's StoreUnit half; F-12 reported both missing children). Fix: add the fan-out rows (LoadUnit: stateless per-pass + the committed-redirect register read by the row-1 kill filter; StoreUnit: the `rsv` clear with the rob_idx boundary), and name the publisher of the committed-redirect register (F-12's `rob_head`/redirect-register half).

**The SC's RAW query at STA — is it covered by RAW §4's matched-delay argument?** **Yes, and here is the argument.** v2's RAW is registration-based: a younger load registers at s2 only if `is_before(st_addr_ready_ptr, sq_snap)` (RAW §3.1 #1). The SC's STA s1 fires `store_addr_writeback`, and every already-registered load the SC could violate is caught by the P0→P3 pipeline with its matched-delay pair (`num_w_delay = 2` + 3 stages, RAW §4) — an SC is just a store with the `is_sc → sc_state=pending` and `whole_line=False` keys. A younger load arriving *after* that SC's writeback does not register (the frontier covers the SC) and is instead ordered by forwarding: PSQ §3.3 treats a `sc_state=pending` slot as `¬dataValid` ⇒ `data_invalid` ⇒ `C_FF` (wait for resolution); after resolution, either a successful SC forwards (V2-F1) or `sc_state=failed` is excluded from forwarding and drains as a no-op pop, after which that load's `C_SMF`/re-execution reads the D-Cache. This is *stronger and cleaner* than v1's "SC never forwards, always stall+replay". **No gap.** The only condition is that the SC's `write_addr` must set `addrValid` before any younger load's s3 forward evaluation — PSQ §3.1/§4 already guarantee this.

---

### 2.4 Item 4 — aq/rl + FENCE ordering in v2

**v1 mechanism.** ADR 0041 (`Implemented 2026-09-26, c30271d5f5`) + its §6 as-implemented record: a FENCE allocates **one SQ barrier placeholder** (`barrier=True`, no LQ entry); an ordinary `aq` load obtains a placeholder at **the same dispatch position** and hands its `sq_idx` to the LQ entry (`dispatch_cl.py:1085-1110`); an `rl` store uses its own entry (`barrier=True`; `dispatch_cl.py:1044-1052`); an **aq AMO** anchors on its own store half. Younger **loads** are held by the Rev-6b positional gate (an ACTIVE placeholder counts as the youngest unscanned older store, so a younger load keeps RAW-registering as if an older untranslated store existed); younger **stores** are held by program order + commit gating. Disable events: FENCE → its own commit (skip-writeback path); `aq` load → **its own execute** (`lsq_parent_cl.py:1490-1498`, `parent_sq_disable_barrier`). The st/ld edge needs no flag.

**v2 current state.** PSQ §3.6 re-expresses the hold precisely: "born `addrValid=False`, `barrier=True` → the addr-ready frontier **holds** (a younger load keeps RAW-registering as if an older untranslated store existed …); `non_spec_release(rob_idx)` … sets `barrier_processed` → the slot becomes frontier-transparent". The drain side is PSQ §3.5's barrier no-op pop with the deadlock argument ("in-order drain guarantees all older stores are already drained"). VSQ §0 makes a barrier "one virtual entry, `req_num = 1`", retired/canceled like an ordinary entry; the commit scan marks it `committed` (conditional on H1's accepted fix, which adds `barrier ∧ barrier_processed` to `pop_eligible`). Commit's release gate is parent §3.4's `bc_iew_has_stores_to_wb` = `stores_to_wb > 0` (committed-not-drained, PSQ §1.2) ✔. **So the barrier-placeholder concept composes with the VSQ retire walk and the PSQ drain, and the fence-at-head-implies-all-older-drained argument holds by construction** (a barrier pops only at the head, so every older slot has already popped = drained/no-op-popped).

Two amendments:

- **(4a) `sq_drain_ptr` producer — F-7 confirmed, and upgraded.** `C_ST` (all older stores drained) and `C_SMF` (the blocking store drained) both consume `sq_drain_ptr` (LRQ §1.2 lists it; LRQ §3.2 uses it), and the parent publishes neither it nor `rob_head`, `tlb_walk_done`, `st_data_ready_vec` (verified 0 occurrences each). Under AMO-DRAIN, `sq_drain_ptr` is correctness-bearing for AMO (as it already is for `C_SMF`, whose wake decides whether a load re-executes or reads TB memory), so F-7 moves from Gate 5 to **Gate 1**. The natural producer is PSQ `drain_status.deq_ptr` (PSQ §1.2), published in a new parent §1.4 status table with its space (monotone extended, ADR 0042 half-range) and timing (committed-state — read the previous cycle's edge).
- **(4b) The aq-disable timing delta must be recorded.** v1 disables an ordinary aq load's placeholder at the **aq load's execute**; v2's only disable is `non_spec_release(rob_idx)` at the **ROB head** (PSQ §3.6 + parent §3.3). v2's version is more conservative and still deadlock-free (the aq load is older than the loads it holds, so it reaches the head first), but it is a behaviour delta: a younger load held by an aq barrier is released later, which changes stall counts and hence Q-8's ±10% window. Also, v2 never states that an aq load's placeholder **shares the aq load's `rob_idx`** — which is precisely what makes the `nonSpecInstReady` routing work. State it (this is v1's dispatch rule, `dispatch_cl.py:1085-1110`), or state that the aq LQ half carries the placeholder's `sq_phys_idx` (the frozen `insert_load` `sq_idx` field) and LoadUnit releases it at s3 — which would restore v1's timing. Both are defensible; the choice must be explicit.

**Is v1's finer-grained model still feasible, or should v2 adopt XS's blanket NoSpec+BlockBack?** **Keep v1's finer-grained model.** Trade-off table:

| | v1 model, re-expressed in v2 | XS blanket NoSpec+BlockBack |
|---|---|---|
| Ordering strength | aq → `C_ST` (all older stores drained) + barrier hold on younger; rl → the store's own commit gate; FENCE → placeholder + drain | Strongest: an atomic waits for the **whole ROB to drain** on entry (`blockedByWaitForward`, XS §14.1) and refuses **all** new ROB enqueues until it retires (`hasBlockBackward`) |
| Semantics | per-instruction marks preserved (`insert_load.is_acquire`, `insert_store.is_release`); aq/rl distinguishable | aq/rl bits **ignored at decode** (XS §14.2) — every atomic is treated as `aq.rl` |
| Cycle cost | bounded by progress independent of younger ops (LRQ §3.6 liveness) | full pipeline drain + refetch per atomic/fence |
| Feasibility in v2 | already specified (PSQ §3.6, `C_ST`, parent §3.3) — only 4a/4b to add | requires modelling `hasBlockBackward`/`blockedByWaitForward` in ROB + Dispatch, **and** freezing the LSQ's aq/rl marks as dead; would move cycle counts far outside the Q-8 ±10% window vs v1 |
| Risk | more moving parts (but all already tested: the rv64ua + fence suites) | one mechanism, but it deletes the aq/rl information the frozen ports carry and cannot be tuned per class |

**Conclusion: keep the finer-grained model.** It is already in the v2 spec, it preserves the meaning of the frozen `is_acquire`/`is_release`/`barrier` fields, and it is the only option that keeps the v1↔v2 cycle comparison meaningful. Record XS's blanket rule in the v2 spec set as an explicitly rejected alternative (reason: per-atomic drain cost), or an XS-informed reader will ask why v2 does not do it.

---

### 2.5 Item 6 — faults and edge cases

| Case | v1 | v2 current | Verdict/fix |
|---|---|---|---|
| **NC/MMIO AMO → access fault, not executed** | **Not modelled** (v1 had no memoryType; `LSQ_Block_Spec §3.5` sends whatever the TB accepts, and the TB is "the bus") | **Unspecified.** Block §5 supplies the predicate (`isCacheable = ¬bit0 ∧ ¬bit1`, only `b000`) and says NC/MMIO loads take the ordinary pipeline + probe skip (I11), with "no bus side effects modelled" | **New gap.** XS `AtomicsUnit.scala:304-321`: `exception_pa_mmio_nc = pmp.mmio ∨ Pbmt.isIO(pbmt) ∨ Pbmt.isNC(pbmt)` ⇒ access fault, with the misaligned bit suppressed in favour of the access fault. v2's equivalent predicate is `¬isCacheable(memory_type)`. Home: LoadUnit §3.4 gains a row **before** the ordering gate — `is_amo_half ∧ ¬isCacheable → complete-with-exception(store/load access fault)` (ADR 0039 `FaultInfo`) for the load half, and StoreUnit §3.2 #4 does the same for the store half (`write_addr(has_exception=True)`, no RAW/LFST). The pair then traps as a unit (the trap blocks retirement; VSQ cancel frees the SQ half). Also applies to **LR/SC** (XS treats all atomics alike) — note this means an SC on NC cannot "fail", it faults. |
| **Misaligned AMO → address-misaligned exception** | **Latent hole** (no alignment check anywhere: `lq_core_cl.py` splits only on *page* boundaries; the only `align` string in `sq_store_cl.py` is the forwarding shift) | **Actively wrong**: LoadUnit §3.1 #1's alignment three-way **splits** a misaligned AMO into two fragment passes and completes the RMW from both halves; StoreUnit §3.6 does the same in-entry. `smblockctl`/Zicclsm (XS §13) explicitly does **not** require misaligned AMO | **New gap, and a regression vs v1.** Fix: the s0 alignment three-way gains an `is_amo_half`/`is_atomic` term: instead of `split`, complete with `FaultInfo(addr_misaligned)` (LoadUnit: at s1/s3 row 2; StoreUnit: `write_addr(has_exception=True)` + the fault response). Alignment requirement by size: 2/4/8 B for H/W/D (`AtomicsUnit.scala:261-267`). |
| **AMO page fault at speculative translation** | The store-side F2 analogue: a faulting store completes with the fault bundle so the ROB can trap (`LSQ_Block_Spec §1.4` ADR 0039 F2; `SQStoreCL §3.2` fault path) and drains as a no-op pop | LoadUnit §3.4 row 2 gives the fault to the LQ half; StoreUnit §3.2 #4 gives the store half `has_exception=True` + no-op pop (PSQ §3.5), and PSQ §3.4 marks `committed` **regardless of `has_exception`** | **Follows v1, with two conditions:** (i) the pair traps from the **load** half's fault (it does, and the trap + VSQ cancel stop the store half ever committing/draining — so its no-op pop path is reachable only for a *non-trap* exception class v2 does not have); (ii) the translation command class must be atomic/store-like, else the fault class is wrong (§2.2, 2c). |
| **SC-failure completion** | 1-cycle `WritebackEvent` carrying rd=1 (`LSQ_Block_Spec §3.9`) | StoreUnit §3.4 #2b "`lsq_execute_resp` (rd = 0 success / 1 fail)" — but Block §3.1 says the bundle has "store/AMO/SC variants", while §3.4 #2b expresses it as an rd value | **Minor inconsistency.** Settle which bundle variant carries the SC failure (Block §3.1's list vs StoreUnit §3.4 #2b), and whether the AMO old value uses `create_load` with `is_sc=False`. One line, but the §6 test obligations and the WriteBack consumer both key on it. |
| **LR on NC/device** | LR = ordinary load; RAR §3.1 #2 exempts NC/device loads from release tracking (born `released`) | I11: ordinary pipeline + probe skip + replay; nothing about atomics | Fold into the NC-AMO fix above (same predicate, same home). |

---

### 2.6 Item 7 — snoop/release interaction

**v1.** `snoop_inv` → LQ scan → clear `completed` + re-issue D-Cache with the existing PA + TSO-forced squash + **clear the LL reservation on an `is_lr` match** (`lq_core_cl.py:2214-2224`). In v2 the last part is deliberately retired: RAR §7 "**v1 snoop-side LL/SC reservation clear — retired**, with the v1 snoop path (single-hart TB rationale …)". Settled — record it, don't relitigate.

**v2.** `snoop_inv(addr, is_resp)` keeps its surface; the only consumer is RAR `release(pa)` → sets `released` on a hash-key match (Block §3.2, RAR §3.2); the repair is `violation_signal(kind='rar_flush_after')` — **flushAfter starts at the older load's own PC, preserving the older load's result** (I14).

**Does an in-flight AMO (at the ROB head, waiting on the drain gate) interact with snoop?** Three sub-cases, all benign:

1. **AMO as the RAR *querier*** (an older load asking "did a younger load register and release my line?"): a hit fires `flushAfter(AMO)`, which preserves AMO's own result and squashes everything strictly younger. AMO's SQ half is at its own position so it is not squashed, and it keeps the RMW computed from AMO's own read. Sound — because RAR's repair semantics are *exactly* "the older load's value is architecturally correct", which is precisely the property AMO's RMW input needs. **No new hole.** (Corollary worth stating: under RAR, an AMO cannot be repaired by re-reading + recomputing; nor does it need to be.)
2. **AMO as the *nuked* party** (RAW): under AMO-DRAIN the AMO never RAW-registers (once the drain frontier covers its `sq_snap`, RAW §3.1 #1 is false), so this cannot occur.
3. **Snoop during the drain wait**: nothing in the drain path reads or responds to `snoop_inv`; the `release` mark touches only RAR entries. Single hart + TB ⇒ no coherence action on the PSQ. ✔ No-op as expected.

**One thing to record:** `flushAfter`'s squash preserves the anchored load, but the AMO's PSQ slot is *not* in the squashed range, so the slot's data (the RMW result) survives the AMO's `flushAfter` — which is correct, and correct *only* because the RMW input was read after the release. If v2 later adds a release source that can fire *before* the AMO's read (a real snoop producer, Block §3.7(iii)), the invariant "AMO's read is later than every release that could flush it" must be re-checked. Flag as a future-consequence note, not a v2 gap.

---

## 3. AtomicsUnit boundary decision

**The constraint that decides it.** An AMO's `rd` (old value) must be written to the register file **before** the instruction retires, so the read is necessarily **pre-commit**; the write is **post-commit** (I4). No design that performs the RMW as a single indivisible access can satisfy both, which is why v1's LQ-half-read / SQ-half-write split exists, and why v1's own §3.9 records "multi-core atomicity is a known limitation (… LSQ TSO ordering gives single-core correctness)". This constraint directly rules out option (c) below.

| Option | Correctness vs PSQ drain | Frozen ports | LQ-half completion | Fault handling | CL simplicity |
|---|---|---|---|---|---|
| **(a) LSQ-internal** (v1's shape: compute the RMW in StoreUnit from the LQ half's old value) | Needs AMO-DRAIN (§2.1) + the commit-scan re-examine; provably sound thereafter (empty forward window, single RMW) | **No external change**; adds one *internal* interface (Block §3.6 — free) | Unchanged (LoadUnit §3.4 row 6) + one internal call | v1's fault paths already exist (ADR 0039 F2/F3); only the command class and the NC/misalign rows are new | Highest: v1's `_amo_compute_new` (`sq_store_cl.py:50-90`) transfers as-is; reuses the 2 fields the frozen ports already carry (`is_atomic`, `amo_op`) plus one pending-table entry |
| **(b) Separate AtomicsUnit sub-block (XS-style, with its own drain-wait)** | Its drain-wait duplicates AMO-DRAIN; it must also drain the PSQ before its own access, so the wait exists anyway — it is displaced, not removed | Needs its own D-Cache + DTLB ports (XS `AtomicWordIO` + `TlbRequestIO`, `AtomicsUnit.scala:50-51`) — i.e. **new external ports** and a new requester on the PA channel | Must either consume the LQ half's result (then it is not autonomous) or duplicate the load path (translation, fault, RAW) | Duplicates translation/fault/NC handling; introduces a second place that must classify `memoryType` | Low. Once (a)'s gate is in place, a large new surface for zero correctness gain; only XS fidelity. Rejected |
| **(c) TB-responder RMW** | N/A (the responder has no notion of drain) | **Changes two frozen signatures**: `StoreToDCacheReq` needs `{amo_op, rs2}`, and `StoreDCacheResp(idx, is_frag1, fault)` has **no data field** to return the old value (`LSQ_Block_Spec §1.5`) → an F-1-class frozen-port change needing an ADR + plan-set §7 | The old value would arrive on the *store* channel, so the LQ half would have to be abandoned — breaking ADR 0024 D3 and the frozen `insert_load.is_atomic` semantics | The fault would have to be re-homed from the store channel to the load half (the exact old bug class of v1 ADR 0039 F2) | Looks simplest, is not: the read-before-retire constraint means the RMW must run at the LQ half's read anyway, so (c) is (a) plus two frozen-port changes and the responder promoted to oracle (against F-50/Q-9's spirit). Rejected |

**Recommendation: (a), degrading AMO's "AtomicsUnit" to a StoreUnit record.**
Concretely: delete StoreUnit §1.2's "AMO data bypass → AtomicsUnit" row (or re-label it as the internal `amo_rec` accept) and Block §1's "AtomicsUnit bypass path out of scope" row; add the `amo_rec` state (StoreUnit §2) + the `amo_old_value` internal call (LoadUnit §1.2, fired at s3 row 6) + §2.2 2b's `write_data` discipline; keep the frozen `execute_store_data` interface entirely unchanged (§2.2 2b says STD accept writes no slot for an `is_atomic` slot — no signature change). Then rewrite StoreUnit §6's `test_amo.py` obligation, which currently pins the bypass+return shape this recommendation deletes.

---

## 4. Spec-gap flags and hard decisions for the grill

### 4.1 Spec-gap flags (new; not in the 2026-10-03 response's F-1…F-62 list)

| ID | Gap | Evidence | Proposed home |
|---|---|---|---|
| **C-1** | **AMO self-skip / pair transport missing.** No `is_atomic` in the PSQ ctrl; no self-skip term in PSQ §3.3; `is_amo_half` is a declared no-op (LoadUnit §3.9); the paired `sq_phys_idx` never reaches the load side. Fatal both ways (self-deadlock `C_FF`, or forwarding the *new* value as the *old* value). | PSQ §2/§3.3; LoadUnit §1.1/§3.9; Block §3.1 (`insert_load` has `sq_idx`, the payload drops it) | Forwarding half solved by **AMO-DRAIN** (§2.1); pairing still needed for the RMW hook → LoadUnit pending table (Q-5′) + one Block §3.6 sentence |
| **C-2** | **AMO RMW hook unowned** — no trigger, no old-value path, no v2 equivalent of `set_amo_data` (`set_amo_data`/`amo_data_ready` = 0 occurrences in all v2 specs). | StoreUnit §1.2/§3.3 #3; LoadUnit §1.2/§3.9 | New internal interface (Block §3.6) + `amo_rec` (StoreUnit §2) |
| **C-3** | **AMO STD accept conflicts with the PSQ double-write hard assert** — if STD writes `rs2` into the slot, the AtomicsUnit result write trips PSQ §3.2's "any other second `write_data` … is a hard error". | PSQ §3.2; StoreUnit §3.3 #3 | One normative sentence in StoreUnit §3.3 #3 + a test |
| **C-4** | **The commit scan is range-based, so an AMO's `allValid` may land after its retire range ⇒ retired but never `committed` ⇒ in-order drain HOL deadlock.** PSQ §3.4's own "re-examined every cycle" sentence contradicts the mechanism it points to. | PSQ §3.4; VSQ §3.2 #3 | PSQ §3.4: traverse `[deq_ptr, retired_ptr)` every cycle |
| **C-5** | **`sq_drain_ptr` (and `rob_head`, `tlb_walk_done`, `st_data_ready_vec`) have no producer** — F-7 confirmed; under AMO-DRAIN `sq_drain_ptr` becomes correctness-bearing. | 0 occurrences in the parent spec | Parent §1.4 status table; producer = PSQ `drain_status.deq_ptr` |
| **C-6** | **SC verdict under-specified/wrong**: "verdict = `reservation_valid` only" drops the line compare + LR age guard that both v1 code and v1 spec have. | StoreUnit §3.4 #2/§5 vs `sq_store_cl.py:2650-2655` and `LSQ_Block_Spec §3.9` ("`reservation_valid`/`reservation_addr`") | StoreUnit §3.4 #2/§5 |
| **C-7** | **`sc_eval` is an ungated, unlatch single-shot** — it can fire before `sc_rec`/`addrValid` exist, and a lost release permanently wedges the drain gate (v1's Fix B + Fix A were both introduced for this). | StoreUnit §3.4 #2/§2; parent §3.3; PSQ §3.5 gate | StoreUnit §3.4 #2: armed intent, polled under `sc_rec.valid ∧ addrValid` |
| **C-8** | **NC/MMIO atomic → access fault unspecified** (and "no side effects modelled" I11 does not cover *architectural* faults). XS: `¬cacheable ⇒ access fault, not executed`. | Block §5; StoreUnit §5; no spec mentions it | LoadUnit §3.4 (new row) + StoreUnit §3.2 #4 |
| **C-9** | **Atomic misalignment: v1 latent, v2 actively wrong** (v2 *splits* a misaligned AMO into two fragments instead of raising address-misaligned). | LoadUnit §3.1 #1/§3.6; StoreUnit §3.6; XS §13 (`smblockctl`/Zicclsm excludes AMO) | s0 alignment three-way gains an atomic term → `FaultInfo(addr_misaligned)` |
| **C-10** | **Atomic translation command class** — v2's `translate_req(…, is_load, …)` has no atom_write, so AMO/SC translate with load permission and report the load-page-fault class. | Block §3.1; `AtomicsUnit.scala:503`; v1 ADR 0039 F2's old bug | DTLBProbeCL addendum (M13's owner) + LoadUnit §1.2 |
| **C-11** | **Reservation squash-clear has no caller** (F-12's StoreUnit half): the parent's in-order fan-out omits LoadUnit/StoreUnit. | Parent §3.2 vs StoreUnit §3.4 #3 | Parent §3.2 + §1.4 |
| **C-12** | **aq placeholder association unstated**: nothing says an ordinary aq load's placeholder shares its `rob_idx` (which is what makes the `nonSpecInstReady` disable work), nor what the `insert_load` `is_acquire`/`sq_idx` fields must carry. | Block §3.1 vs PSQ §3.6; v1 `dispatch_cl.py:1085-1110` | Parent §3.1 + PSQ §3.6 (one sentence each) |

**Not gaps (checked, recorded):** SC speculative translate + violation scan (StoreUnit §3.2 #1 ✔); SC-failure completion + head-pop requirement (StoreUnit §3.4 #2b / PSQ §3.5 ✔, given H1); `sc_released` sole setter and release≠commit (PSQ §1.1/§3.5 ✔); the barrier placeholder's frontier hold re-expression and its drain deadlock argument (PSQ §3.6/§3.5 ✔); V2-F1 SC forwarding and `sc_failed` never forwarding (PSQ §3.3 ✔); snoop-side reservation clear (deliberately retired, RAR §7 ✔); the aq/rl *port* surface (Block §3.1 keeps `is_acquire`/`is_release`/`barrier` ✔).

### 4.2 Hard decisions for the grill

| # | Question | Options | Recommendation | Reason |
|---|---|---|---|---|
| **G-1** | **Atomic read ordering: gate or repair?** | (i) AMO-DRAIN: the AMO's read waits for `sq_drain_ptr ≥ sq_snap` (a dispatch-side `aq_class` mark, an existing `C_ST`, an existing LRQ wake); (ii) keep the AMO speculative and add a *recompute* path (the LQ half's replay must retrigger the RMW, which conflicts with PSQ §3.2's double-write hard assert, so it also needs a rewritable-slot exemption); (iii) an LSQ-side "wait for PSQ empty" (a new signal, a new cause) | **(i)** | (i) uses **only** existing mechanisms; it makes the forward window provably empty (so C-1's forwarding half needs no fix at all); it keeps the RMW **single-shot** (no post-gate replay cause can fire), which is exactly why (ii) is unnecessary; and it is faithful to XS (Sbuffer drained before an atomic, XS §12/§14.2). Its cost is one drain wait per AMO — the same cost XS pays. **Q-1's "stricter is desirable" principle applies directly.** |
| **G-2** | **AMO drain-gate scope**: AMO only, AMO+LR+SC, or all `¬isCacheable`? | (a) AMO only; (b) AMO+LR+SC (all atomics, faithful to XS); (c) AMO plus everything classified NC/MMIO | **(b)**, explicitly rejecting (c) | AMO **needs** it (sticky RMW input). LR/SC merely *benefit* (their stale reads are repairable by RAW + the commit-gated write), but XS applies it to all atomics and the cost is one drain per atomic — a rare instruction class. (c) is already rejected by LoadUnit §0/I11 ("`C_SO`/`C_ST` … never gate memoryType-classified accesses") and should stay rejected: NC/device ordering is a *fault* question (C-8), not a drain question. |
| **G-3** | **AtomicsUnit boundary** | (a) LSQ-internal / (b) separate block / (c) TB responder | **(a)** (§3) | The rd-before-retire constraint means the RMW read happens pre-commit no matter what; (b) duplicates a load path for free; (c) changes two frozen signatures and promotes the responder to oracle. |
| **G-4** | **Commit-scan re-examine** | (a) traverse `[deq_ptr, retired_ptr)` every cycle; (b) define an AMO's ROB completion to include the AtomicsUnit write | **(a)** | (a) is confined to PSQ, makes PSQ §3.4's existing sentence true, and closes the generic class (any store whose `allValid` lands after its retire range) rather than special-casing AMO. (b) couples an LSQ-internal latency into the FUPool/WriteBack/ROB completion contract. |
| **G-5** | **XS's blanket NoSpec+BlockBack for every atomic/fence?** | (i) keep v1's per-instruction aq/rl marks + barrier placeholders; (ii) adopt XS's "all atomics = aq.rl, ROB-empty + BlockBack" and freeze the aq/rl marks as dead | **(i)** | (i) is already specified in v2 and is the only option that keeps the aq/rl information the frozen ports carry meaningful, and the only one that keeps cycle counts inside Q-8's ±10% window. (ii) needs new ROB/Dispatch machinery (`blockedByWaitForward`/`hasBlockBackward`) plus a per-atomic drain+refetch. Record (ii) as a **rejected alternative with its cost**, so an XS-informed reader sees the choice was made. |
| **G-6** | **aq-disable timing** | (i) v1 disables at the aq load's execute; (ii) v2 disables at `nonSpecInstReady` (ROB head) | **(ii)**, with the delta recorded | (ii) is what the v2 spec already says, is strictly more conservative, and is deadlock-free. But the performance delta (younger loads held longer) and the `rob_idx`-sharing assumption (C-12) must be written down, or the next reader will treat the delta as a bug. |
| **G-7** | **Promote F-7/C-5 to Gate 1?** | (i) yes; (ii) leave it in Gate 5 as an editorial fix | **(i)** | Under AMO-DRAIN (G-1), `sq_drain_ptr` decides both whether an atomic may read memory and whether a `C_SMF` load re-executes or reads TB memory. An unpublished frontier is not editorial. |
| **G-8** | **`sq_snap` becomes correctness-bearing for atomics — is INV-RECOVER/Q-13 sufficient?** | (i) the proposed INV-RECOVER suffices; (ii) `sq_snap` needs its own atomic-case statement | **(i) + one sentence** | Q-13's inventory already lists `sq_snap` ("used only by *surviving* loads; surviving ⇒ valid window"), and its alias-safety argument rests on per-thread dispatch order — covering AMO. Add: "the frontier a surviving AMO compares against (`sq_drain_ptr`) never moves backward, so VSQ snapshot restore can never invalidate that comparison" (F-58's min-rule spirit applied to the drain frontier). |

---

## 5. Validation-test implications (§6 obligation changes)

**New obligations.**

1. `LSQv2_LoadUnit/test_lr_amo.py` (extended) — **AMO drain gate**: an `is_amo_half` pass must accept `C_ST` and issue **zero** `dcache_load_pa_req` while `sq_drain_ptr < sq_snap`; after the drain advances it must issue exactly one PA read; assert the s2 forward query has an **empty window** (`miss`) even with an older store occupying the PSQ (ordering test).
2. **New directed test — AMO ordering after an undrained store** (`LSQv2_StoreUnit/test_amo.py` + `LSQv2_PhysicalStoreQueue/test_forwarding.py`): an older store committed but **not** drained + an AMO to an overlapping address. Assert: (a) the AMO does not forward, does not deadlock on `data_invalid` at its own slot, and completes with the post-store value in `rd`; (b) the PSQ slot receives exactly **one** `write_data` (the RMW result — the C-3 assert); (c) when the older store is *not* committed at the AMO's dispatch position, the pair is still ordered correctly.
3. **New directed test — the C-4 hang**: an AMO whose AtomicsUnit result lands **after** its retire position, with the AMO's slot at the PSQ head and younger stores behind it. Assert the younger stores eventually drain (the failure mode without the fix is a timeout at the barrier/next commit — the test must bound cycles and fail explicitly).
4. `LSQv2_StoreUnit/test_sc.py` — add: the verdict **fails** for a same-valid reservation on a *different* cache line (C-6 item 2); the verdict **fails** when the reservation was set by a younger LR (C-6 item 3); `sc_eval` armed while STA has not run ⇒ resolution only after `addrValid`, and the release is **not** lost (C-7).
5. `LSQv2_LoadUnit/test_decision_table.py` (extended) — new rows: `is_amo_half ∧ ¬isCacheable` → access fault, **no** PA request, no RMW trigger (C-8); misaligned AMO → `addr_misaligned`, **no** fragment split (C-9, and assert no second translate/PA pair); the translate command class is `atom_write` for non-LR atomics (C-10).
6. `LSQv2_StoreUnit/test_amo.py` — rewrite: the §3.3 #3 bypass row this test pins is deleted by G-3. New shape: STD accept latches `amo_rec` and sends **zero** `write_data`; `amo_old_value` from LoadUnit s3 row 6 computes the new value; then exactly one `write_data`; a *squashed* AMO (a redirect between the LQ completion and the RMW) writes nothing and leaves no `amo_rec` residue.

**Changed obligations.**

7. `LSQv2_PhysicalStoreQueue/test_commit_scan.py` — the target changes from "ranges are marked" to "the scan is a per-cycle traversal of `[deq_ptr, retired_ptr)`": a slot that becomes `allValid` **after** its retire range was delivered must still be marked `committed` (pins C-4).
8. `LSQv2_PhysicalStoreQueue/test_drain.py` — add an AMO slot to the head-of-line class (it must drain **normally**, i.e. H1's fix needs no fifth class; if G-3(a) is adopted this is the assertion that shows it).
9. `LSQv2_LoadQueueReplay/test_cause_wake_matrix.py` / `test_priority.py` — add the AMO `C_ST` case with a **non-zero** `sq_snap` (existing `C_ST` cases exercise aq-class loads; AMO's frontier arithmetic is the same but the `sq_snap` source is the AMO pair).
10. `LSQv2_LSQParent/test_squash_fanout.py` — add the StoreUnit `rsv`-clear row and the LoadUnit/StoreUnit rows the fan-out currently omits (C-11/F-12).
11. `LSQv2_LSQParent/test_status_aggregation.py` — add `sq_drain_ptr` (+ `rob_head`, `tlb_walk_done`, `st_data_ready_vec`) to the published-status obligations (C-5/F-7), including their space and timing (committed-state reads).
12. **Parity suite (Block §7) unchanged, but re-justified:** `rv64ua-p-lrsc`, `rv64ua-v-lrsc`, `rv64ua-vv-lrsc` are the acceptance gate for C-6 (the dropped SC-verdict terms) and the only tests that catch it; the AMO drain gate shows up in the same three benchmarks as a cycle-count change (AMOs serialized after the drain), which is exactly what Q-8's ±10% window must be read against.

---

## 6. Provenance table for the load-bearing claims

| Claim | Where verified |
|---|---|
| v1's AMO is **not** `non_spec` (only SC / fence-store are) | `lsq_parent_cl.py:893`, `sq_store_cl.py:301/785`, no `non_spec` identifier in `lq_core_cl.py` |
| v1's RMW is computed in the SQ entry at the LQ half's D-Cache completion | `lq_core_cl.py:1590-1591`; `sq_store_cl.py:1395-1426`, `:2590-2594` |
| v1's self-skip is by paired-slot identity | `sq_store_cl.py:1001`; pairing stamped at `dispatch_cl.py:1012-1063` |
| v1's SC verdict has three terms | `sq_store_cl.py:2650-2655`; `LSQ_Block_Spec §3.9` |
| v1 disables an aq load's placeholder at its execute | `lsq_parent_cl.py:1490-1498`; ADR 0041 §6.2 |
| v2 has no `is_atomic` in the PSQ | PSQ spec grep = 0 |
| v2's `is_amo_half` is a declared no-op | LoadUnit §1.1 (payload) + §3.9 |
| v2's commit scan is range-based | PSQ §3.4 + VSQ §3.2 #3 |
| The four status signals are orphans | each 0 occurrences in `LSQv2_LSQParentCL_SubBlock_Spec.md` (F-7 reconfirmed) |
| The parent squash fan-out omits LoadUnit/StoreUnit | parent §3.2's 8 rows |
| XS drains before an atomic and ignores aq/rl | `xiangshan-lsq-spec.md` §12 ("drain the Sbuffer and wait for it to be empty"), §14.2 ("aq/rl bits are ignored entirely at decode") |
| XS's NC/MMIO atomic → access fault, misalign suppressed | `AtomicsUnit.scala:304-321` |
| XS translates non-LR atomics with a write command | `AtomicsUnit.scala:503` |

---

## Summary (≤30 lines)

**Verdict: feasible under the named amendments. Largest risk: the AMO's SQ half can retire but never become `committed` ⇒ the in-order drain HOL-blocks the whole thread (C-4).**

Premise correction: v1's AMO is **not** `non_spec` (`lsq_parent_cl.py:893` — `is_sc or is_fence_store`); its LQ half is speculative, and its ordering = forwarding + violation repair.

1. **Where the RMW executes / the contract** — unstated in v2; and it is NOT "wait for PSQ empty" (PSQ forwarding already covers undrained committed stores). Needs: the **AMO-DRAIN** gate (reuse `aq_class` → existing `C_ST` + `sq_drain_ptr`) ⇒ empty forward window ⇒ no self-skip needed, single RMW; plus the C-4 fix.
2. **LQ half** — v2's own `is_amo_half` is a declared no-op. Needs: the `amo_old_value` RMW hook (internal interface) + `amo_rec` + pair transport via the Q-5′ pending table + no STD `write_data` (C-3) + the `atom_write` command class in `translate_req` (C-10).
3. **LR/SC** — the rest maps cleanly; **defect: StoreUnit §5's "verdict = `reservation_valid` only" drops v1's cache-line + LR-age terms (C-6)**; `sc_eval` is an ungated single-shot that can permanently wedge the drain gate (C-7); the reservation squash-clear has no caller (C-11).
4. **aq/rl + FENCE** — barrier placeholders compose with the VSQ retire walk + PSQ drain; the deadlock argument holds. Fixes: publish `sq_drain_ptr` (F-7 → **Gate 1**); record the aq-disable timing. **Keep v1's fine-grained model; reject XS's blanket NoSpec+BlockBack** (table in §2.4).
5. **AtomicsUnit boundary → option (a)**: LSQ-internal, recorded in StoreUnit; delete the bypass row. The rd-before-retire constraint rules out (c) (two frozen signatures); (b) duplicates a load path for free.
6. **Faults** — new gaps: NC/MMIO atomics → access fault (C-8); misaligned atomics (v1 latent, v2 actively wrong — it splits) (C-9); the atomic translation command class (C-10).
7. **Snoop** — no new hole; RAR's `flushAfter` preserves the AMO's own RMW input, which is exactly right. Record the future PL2 release-source caveat.

**Hard decisions for the grill:** G-1 gate over repair (yes); G-2 gate AMO+LR+SC (yes); G-3 option (a) (yes); G-4 per-cycle commit traversal (yes); G-5 keep v1's marks (yes); G-6 keep the ROB-head aq disable but record the delta (yes); G-7 promote F-7 to Gate 1 (yes); G-8 INV-RECOVER sufficient (yes).

**Spec-gap flags (new):** C-1 pair/self-skip, C-2 RMW hook, C-3 double-write assert, C-4 retired-but-uncommitted hang, C-5 `sq_drain_ptr` producer, C-6 SC verdict, C-7 `sc_eval` gating, C-8 NC/MMIO fault, C-9 misalignment, C-10 translate command class, C-11 squash fan-out rows, C-12 aq placeholder association.

**Test implications:** 3 new directed tests (AMO ordering after an undrained store; the C-4 hang; the AMO drain gate), `test_amo.py` rewritten (the bypass row it pins is deleted by G-3), plus edits to `test_sc.py`, `test_commit_scan.py`, `test_drain.py`, `test_cause_wake_matrix.py`, `test_squash_fanout.py`, `test_status_aggregation.py`, `test_decision_table.py`; the `rv64ua-p/v/vv-lrsc` parity suite becomes C-6's acceptance gate.
