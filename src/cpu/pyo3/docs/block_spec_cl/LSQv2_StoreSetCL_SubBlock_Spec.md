# LSQv2_StoreSetCL — MDP predictor (strict mode + `clear_lfst` fix) — SubBlock_Spec

> **Parent spec:** [LSQv2_Block_Spec.md](LSQv2_Block_Spec.md) §2 (sizes), §6.3 (LR/SC walk — V2-F1..F4), §7 (acceptance gates)
> **Wiring parent:** [LSQv2_LSQParentCL_SubBlock_Spec.md](LSQv2_LSQParentCL_SubBlock_Spec.md) §1.2 rows W1/W4/W7/W9/W13(order 8)/W14
> **Consumes:** dispatch router (`check_inst` + `alloc_store`, W1), StoreUnit STA s1 (`updateLFST`, W4), RAW (per-PRESENTED-payload `violation` training, W7), parent squash fan-out (W13, order 8)
> **Produces:** `mdp_wakeup` → LRQ `C_MA` waiters (W14)
> **Behavioral reference:** XS `mem/mdp/StoreSet.scala` (XS spec §11.1 — MDP **default enabled**, SSIT/LFST unconditionally instantiated)
> **v1 reference:** `StoreSetCL_SubBlock_Spec.md` (this file replaces it wholesale at cutover); `MemDepUnit_Block_Spec.md` §2.1–2.4 (the predictor logic's gem5 origin)
> **Implementation:** `pymtl3/o3/lsq_v2/store_set_cl.py`
> **ADRs carried:** ADR 0017 (direct LSQ→predictor training), ADR 0020 (LSQ owns re-execution), ADR 0024 D1 (combinational `check_inst` at insert), ADR 0035 addendum (`clear_lfst` gating), V2-F3/V2-F4, [ADR 0043](../superpowers/o3_execute/adr/0043-lsqv2-gather-scatter-cflow-psq-orb-nsq.md) §9/§11 (CSR-gated vector-store LFST entries — per-uop; training per PRESENTED payload)

The StoreSetCL owns the StoreSet memory-dependence predictor (MDP): the SSIT (PC → SSID, with the v2 **strict** bit) and the LFST (SSID → last **fetched** store) plus the in-flight `storeList`. It is **queried combinationally at dispatch** (`check_inst`, ADR 0024 D1), **updated at store dispatch** (`alloc_store` — the LFST update point moves here from v1's execute time), **trained by RAW on every presented payload** (`violation`, ADR 0017 — per PRESENTED payload, Q31/ADR 0043 §11), **notified at the store address edge** (`updateLFST` from StoreUnit STA s1, which emits the `mdp_wakeup` event to LRQ), and **squash-cleaned unconditionally** (`clear_lfst`, V2-F3). **Vector stores (ADR 0043 §9):** they DO get LFST entries — **CSR-gated** by a custom register; when enabled, entries are **per-uop** (never per-cflow — the SSIT is PC-indexed and per-cflow entries would thrash the 64-entry LFST); vector-load SSIT query/training stays at **instruction PC**; the LFST path is **performance-only for vectors** — correctness is backstopped by the per-cflow RAW query. One sentence: **predict which older store a load must wait for, say it at dispatch, wake the waiter when that store's address lands, and never let a squashed store leave a stale LFST entry behind.**

## 0. Inherited Frozen Decisions (no re-litigation)

- **ADR 0024 D1:** `check_inst(pc)` is a **combinational read** during `insert_load`/`insert_store` (parent §1.2 W1) — same-cycle return; the prediction rides the load uop as `ss_dep{valid, sq_idx, strict}` (LoadUnit §1.1).
- **Key migration (V-keys, Block §2):** v1's seqnum-keyed tables are re-keyed to **`sq_idx`/`rob_idx`**. The squash payload is the sq_idx flush boundary with wrap-aware `is_after` comparison (parent W13 row 8 keeps the v1 name `squashed_num`; the v2 payload is the boundary sq_idx). **Key-space gloss (g-P2, H5/H6):** `sq_idx` here is **the VSQ id** (`sq_phys_idx` ≡ the VSQ id, Block §0; the PSQ/ORB entry ids are `ps_idx`/`orb_idx` — never this space). The three spellings in the set (`sq_idx` in this file and in `ss_dep`, `vsq_id` in StoreUnit §1.2/§3.2 and the parent's W4, `uop_id` = `(vsq_id, uop_idx)` per Block §0) all denote the same per-uop store-side identity; **`updateLFST` is written `vsq_id` at §1.1/§3.3 to match StoreUnit**, and `ss_dep.sq_idx`/`producer_sq_idx` keep their LoadUnit-facing names (LoadUnit §1.1 is their consumer). A **per-uop** key is mandatory under D-1=B (all sibling uops share `rob_idx`).
- **LFST update point = store DISPATCH ("last fetched store", XS §11.1 alignment):** `alloc_store` writes `LFST[ssid] ← sq_idx` at dispatch. v1 wrote LFST at store execute (`issue_store`) — a load dispatched between its producer store's dispatch and execute read a stale/invalid LFST and waited on the wrong (or no) store. The execute-time write is retired (§7).
- **W-row pins:** W1 (`check_inst` + `alloc_store` at insert), W4 (`updateLFST(vsq_id, ssid, storeSetHit)` ← StoreUnit STA s1 — **per-uop, keyed on the uop's VSQ id**: one call per store uop, never per cflow, ADR 0043 §9; the parent's W4 payload and StoreUnit §1.2/§3.2 carry the same key), W7 (`violation(store_pc, load_pc)` — **once per PRESENTED payload**, Q31/ADR 0043 §11: the parent's class-pending arbiter presents each payload exactly once; RAW nuke arbitration does not re-train; a covered-and-dropped same-class retry does not double-train), W14 (`mdp_wakeup` → LRQ), W13 order 8 (`squash`).
- **ADR 0043 §9 (vector LFST entries, CSR-gated — Q16):** vector stores get LFST entries when the custom CSR enables them — **per-uop** (NOT per-cflow; the SSIT is PC-indexed and per-cflow entries would thrash the 64-entry LFST); **vector-load SSIT query/training stays at instruction PC**; the LFST path is performance-only for vectors — the per-cflow RAW query (RAW spec, I16-guarded) is the correctness backstop (Q-1's ruling generalizes). The CSR is a config parameter (Block §2.3; **existence ruled by §9, name/address/default NOT ruled** — [g-9]).
- **V2-F2 alignment:** `updateLFST` arrives **at the `write_addr` edge** (StoreUnit §0, V2-F2) — never at executed/ROB-release. The `mdp_wakeup` event rides that same edge.
- **V2-F3 (`clear_lfst` gating fix, ADR 0035 addendum):** squash-time LFST clearing is **unconditional** — it must never be gated on the store's execution state. v1's three trigger sites were gated on `fsm=="idle"` and **never fired** (a store has almost always left `idle` by the time any squash-relevant state is observed); the acceptance counter `clear_lfst_fires` is **0 in v1** and must be **> 0** here (Block §7 metrics).
- **V2-F4 (strict mode, XS §11.1):** the SSIT entry carries a `strict` bit; a strict load waits for **ALL** older stores' addresses (frontier covers its own dispatch `sq_snap`) — "wait even when the predicted dependency is not certain" (spec-set card 15). Set only by re-violation (§3.2); decayed by `strictResetPeriod` (§3.5).
- **I5/I6:** ≤ 1 call per interface per cycle; det=1. Sizes: `SSITEntries=1024` (direct-mapped), `LFSTEntries=64` (SSID width 6), `storeList` = `SQSize`-class (one slot per in-flight store), `DependentBroadcastWidth` bounds one `mdp_wakeup` payload (Block §2).
- **The 2026-08-31 zero-net-effect evidence is the acceptance baseline** (`docs/reviews/review_2026-08-31-lrsc-storeset-effectiveness.md`): StoreSet ON/OFF byte-identical cycles/violations on the lrsc suite; 1007 trainings (99.5% valid); `set_dependent` 3899/3899 — the predictor was correct but inert. Root causes and their fixes: (a) un-stall endpoint → V2-F2 (StoreUnit); (b) `is_sc` never forwarded → V2-F1 (PSQ); (c) `clear_lfst` never fired → **V2-F3 (this spec §3.4)**; (d) no strict mode → **V2-F4 (this spec §3.5)**. Acceptance: lrsc violations **1007/963 → near 0**, cycles strictly down, prediction ON beats OFF in byte-exact A/B (Block §7).

## 1. Interfaces

Widths per Block §2 (`SQIdxW`, `ROBIdxW`, `SSID` = 6 bits). All CalleeIfcCL inputs except `check_inst` buffer into `pending_*` (Layer 1) and apply in this block's `@update_once`; state commits at `@update_ff` (Layer 5).

### 1.0 Contract (normative)

| Port | Kind | Timing | Why |
|------|------|--------|-----|
| `check_inst` | combinational read (Layer 2–4) | same cycle as `insert_*` | the `ss_dep` echo must be on the load uop **before** it reaches the issue stage (ADR 0024 D1); SSIT+LFST are small direct-mapped tables that close in one cycle |
| `alloc_store` / `violation` / `updateLFST` / `squash` | CalleeIfcCL | buffered, applied same pass, FF commit | not on the dispatch critical path |
| `mdp_wakeup` | CallerIfcCL event | same pass as the triggering `updateLFST` application | event wake (XS `wakeupToLRQ` analog); spurious-benign — LRQ's frontier poll (LRQ §3.2) is the normative backstop |

### 1.1 CalleeIfcCL

| Method | Args | Returns / effect | Description |
|--------|------|------------------|-------------|
| `check_inst` | `(tid, pc)` | `(ssit_hit, ssid, strict, lfst_valid, producer_sq_idx)` | **Combinational** SSIT+LFST lookup at `insert_load` AND `insert_store` (W1). For a **load**, the parent composes the uop echo: `ss_dep.valid = ssit_hit ∧ (lfst_valid ∨ strict)` — a strict load waits even with no live predicted producer (V2-F4); `ss_dep.sq_idx = producer_sq_idx`; `ss_dep.strict = strict` (LoadUnit §1.1/§3.3). For a **store**, the `ssit_hit`/`ssid` half seeds `alloc_store` and the uop's `ssid` field (echoed to StoreUnit for the W4 call). **Vector (ADR 0043 §9):** a **vector load** uop queries at the **instruction PC** (uops of one instruction share the PC — one SSIT slot, the per-uop gate is LoadUnit's MDP/ordering gate, Block §6.4 step 3); a **vector store** uop's `alloc_store` effect is CSR-gated (below). |
| `alloc_store` | `(tid, pc, sq_idx, rob_idx, is_vector_uop?)` | — | Store dispatch (W1). `sq_idx` = **the uop's VSQ id** (the key-space gloss above; the parent's W1 passes the insert's returned `sq_idx`). SSIT lookup by `pc`; **on hit:** `LFST[ssid] ← {valid, sq_idx, rob_idx}` (this store is now the last *fetched* store of the set) + `storeList` insert `{vsq_id, ssid, rob_idx, addr_ready=False}` (`vsq_id` ≡ this `sq_idx`). **On miss:** untracked (no LFST/storeList effect) — §3.1. **Vector stores (ADR 0043 §9):** the LFST/storeList effect fires **only when the vector-LFST CSR enables it** (a config parameter, Block §2.3 [g-9]); when enabled, the entry is **per-uop** — each store uop's `alloc_store` writes the LFST with ITS OWN `sq_idx` (the VSQ id), so a later vector-load `check_inst` predicts the youngest uop of the set and the per-uop gate (Block §6.4 step 3) holds the load's whole cflow generation on that producer; **never per-cflow** (per-cflow entries would thrash the 64-entry LFST — the SSIT is PC-indexed and cflow count is runtime data). CSR off ⇒ vector stores are invisible to the predictor (untracked, like a scalar SSIT miss) and the per-cflow RAW query alone orders them — correct, only slower. |
| `violation` | `(store_pc, load_pc)` | — | Train on a RAW nuke (W7; ADR 0017 direct training, no IEW hop). **Once per PRESENTED payload** (Q31/ADR 0043 §11 — the parent's class-pending arbiter presents each payload exactly once; the RAW merge and the covered-window drop happen before this call). §3.2. |
| `updateLFST` | `(vsq_id, ssid, storeSetHit)` | — | StoreUnit STA s1, at the `write_addr` edge (W4, V2-F2). **`vsq_id` is the per-uop VSQ id — the same key StoreUnit §1.2/§3.2 fires and the parent's W4 row carries** (g-P2: the former `sq_idx` spelling is the same space, now written `vsq_id` so the three files agree). One call per store uop (never per cflow). Marks the `storeList` entry `addr_ready` and emits `mdp_wakeup` (§3.3). **Does not write the LFST table** (the v1 LFST-write role moved to `alloc_store`; the port NAME is the open F-32 misnomer, §5/§8). |
| `squash` | `(squashed_sq_idx, tid)` | — | Parent squash fan-out order 8 (W13). `storeList` walk + **unconditional** `clear_lfst` (§3.4, V2-F3). |

### 1.2 CallerIfcCL outputs

| Signal | Consumer | Payload | When |
|--------|----------|---------|------|
| `mdp_wakeup` | LRQ (W14) | `(tid, sq_idxs ≤ DependentBroadcastWidth)` | At every applied `updateLFST` (§3.3). Event wake for `C_MA` waiters on the named store positions — the v1 *dependents broadcast* successor (the v1 bit-vector/`pending_producers` consumer model is retired, §7). May be spurious or name untracked stores — LRQ re-validates against the PSQ frontiers (LRQ §1.2 principle). |

### 1.3 Combinational reads

`check_inst` is the only combinational surface. Everything else is buffered CalleeIfcCL; `mdp_wakeup` is the only CallerIfcCL output (v1's "no CallerIfcCL outputs" is retired — §7).

## 2. Internal State

| Variable | Shape | Reset | Written when | Function |
|----------|-------|-------|--------------|----------|
| `state_ssit[1024]` | FF array `{valid, ssid[6], strict}` | all invalid | `violation` train (§3.2); threshold clear (§3.2 #5); strict reset (§3.5) | **SSIT** — PC → StoreSet ID, direct-mapped, idx = `xor_fold_hash(pc) & 1023` (XS §11.1). `strict` = V2-F4 bit. |
| `state_lfst[64]` | FF array `{valid, sq_idx, rob_idx}` | all invalid | `alloc_store` (§3.1); `clear_lfst` invalidate (§3.4); threshold clear | **LFST** — SSID → last **fetched** store. `producer_sq_idx` source for `check_inst`; the stored id is a **VSQ id** (g-P2 gloss at §0) and per-uop (§1.1 `alloc_store`). |
| `state_storeList[SQSize]` | FF CAM `{valid, vsq_id, ssid, rob_idx, addr_ready}` | all invalid | `alloc_store` insert; `updateLFST` sets `addr_ready` (keyed by `vsq_id`); `squash` invalidates | In-flight **tracked** stores (dispatch had an SSIT hit). Squash/clear_lfst walk key. **`vsq_id`** = the per-uop VSQ id (g-P2/H5 — the former `sq_idx` field name; never a PSQ slot). |
| `state_clearCounter` | FF int | 0 | +1 per `alloc_store`; 0 on SSIT clear | gem5 MDU clear counter; at `StoreSetClearThreshold` → SSIT all-invalid (§3.2 #5). |
| `state_strictCounter` | FF int | 0 | +1 per `alloc_store`; 0 on strict reset | At `strictResetPeriod` → clear all SSIT `strict` bits (§3.5). |
| `pending_*` (per §1.1 port) | Layer-1 regs | empty | interface calls | Standard callee buffering. |

**Invariants (normative, observable):**

1. **LFST liveness:** `state_lfst[s].valid ⇒ state_storeList` contains a live entry with `vsq_id == state_lfst[s].sq_idx`. `clear_lfst` (§3.4) is the maintainer — this is exactly what V2-F3 restores.
2. **storeList uniqueness:** at most one live entry per `vsq_id` (per-uop: two sibling uops of one vector instruction are two VSQ ids, so they hold two entries — the per-uop rule of ADR 0043 §9; `rob_idx` alone would collide them, H4/D-1=B).
3. **strict is a SET property:** `SSIT.strict` survives LFST invalidation, `clear_lfst`, and squash; it is cleared only by SSIT clear (threshold), strict reset (§3.5), or SSIT slot overwrite by an unrelated PC.
4. **Dispatch read-before-write:** a store's own `check_inst` at cycle N reads FF-committed state (it sees the *previous* last-fetched store, never itself); its `alloc_store` is LFST-visible from N+1 (§4).

## 3. Functionalities

### 3.1 Dispatch prediction — `check_inst` + `alloc_store` (W1)

1. `ssit_idx = xor_fold_hash(pc) & (SSITEntries-1)`; read `state_ssit[ssit_idx]` (FF state, combinational).
2. On miss → `(False, 0, False, False, 0)`. On hit → read `state_lfst[ssid]`; return `(True, ssid, strict, lfst.valid, lfst.sq_idx)`.
3. The parent composes the load's `ss_dep` (§1.1): `valid = ssit_hit ∧ (lfst_valid ∨ strict)`. Non-strict loads wait only when the LFST names a live producer; strict loads wait regardless (V2-F4).
4. `alloc_store` (store dispatch): same SSIT lookup; on hit write `LFST[ssid] ← {valid, vsq_id, rob_idx}` and insert the `storeList` entry (`vsq_id` = the dispatched uop's VSQ id, `addr_ready=False`); on miss do nothing — untrained stores are invisible to the predictor until their first violation trains them (§3.2).
5. Same-cycle ordering: `check_inst` reads FF-committed state only (Layer 2–4 over Layer 5 state); `alloc_store` commits at `@update_ff`. A load dispatched one cycle after its producer store sees it; a load dispatched the **same** cycle does not (matches the XS rename-stage registered read — §5).

> XS §11.1 mapping: XS reads SSIT at Decode and LFST at Rename; v2 keeps the v1/gem5 dispatch-time combinational check (ADR 0024 D1) — observably equivalent under in-order dispatch (§5 records the deviation). The v1 return `(valid, producer_seqnum)` is widened so the SSID/strict halves feed `alloc_store`, the uop `ssid` echo, and V2-F4 (§7).

### 3.2 Violation training — `violation(store_pc, load_pc)` (W7, ADR 0017)

Called by RAW **once per PRESENTED payload** (W7; the RAW nuke merge and the parent's covered-window drop happen before this call — a dropped retry never reaches here, a held RAR loser is a different class and never trains RAW):

1. Hash both PCs to SSIT indices.
2. **SSID link:** both SSIT slots ← one shared SSID — the store's if it already had one, else the load's, else a freshly allocated one (allocation policy is implementation-defined — lowest-free/round-robin; the only contract is linkage).
3. **strict set rule (V2-F4):** if the **load's** SSIT slot was already valid (a trained prediction existed yet a violation still occurred — the prediction was present but insufficient), set `strict=1` on the load's slot. A **first** violation on an untrained PC never sets strict.
4. If the violating store is not in `storeList` (untracked at dispatch), its slot is now trained via rule 2 for future instances; no retroactive `storeList` insert (the store already executed).
5. `state_clearCounter += 1` per `alloc_store` (not here — the v1 text was internally inconsistent; §7); when it reaches `StoreSetClearThreshold`, clear the whole SSIT (all invalid, strict bits included) and reset the counter. This bounds stale-set lifetime.

> Training is the only producer of `strict`. The violation path deliberately does **not** touch the LFST — the producer relationship for future dynamic instances is re-established by the next `alloc_store` of either PC.

### 3.3 `updateLFST(vsq_id, ssid, storeSetHit)` + `mdp_wakeup` (W4/W14)

Called by StoreUnit STA s1 **at the `write_addr` edge** (V2-F2 — the cycle the address becomes PSQ-visible), **once per store uop**, keyed on the uop's **`vsq_id`** (g-P2 alignment — StoreUnit §1.2/§3.2 and the parent's W4 row carry the same key; the older `sq_idx` spelling denoted the same VSQ-id space):

1. `storeList` CAM lookup by `vsq_id`; on hit set `addr_ready=True` (the false→true edge happens exactly once per store uop).
2. Emit `mdp_wakeup(tid, [vsq_id …])` in the same pass — payloads from multiple STA instances completing in one cycle are batched up to `DependentBroadcastWidth` per `tid` (Block §2).
3. `storeSetHit=False` (untracked at dispatch): no `storeList` entry exists; **the wakeup is still emitted** — harmless (spurious-benign, LRQ re-validates); the rule "every `updateLFST` emits" keeps the edge single-sourced.
4. The LFST table is **not** modified here (§0 update-point migration; v1's execute-time LFST write is retired — §7).

### 3.4 `squash` + `clear_lfst` (W13 order 8; V2-F3, ADR 0035 addendum)

1. Walk `state_storeList`: invalidate every entry with `is_after(entry.vsq_id, squashed_sq_idx)` (wrap-aware; same `tid`).
2. **`clear_lfst` (normative, unconditional):** for each invalidated entry, if `state_lfst[entry.ssid].valid ∧ state_lfst[entry.ssid].sq_idx == entry.vsq_id` → `state_lfst[entry.ssid] ← invalid`. **No gate of any kind** — not on `addr_ready`, not on any FSM/execution state. v1's three trigger sites were gated on `fsm=="idle"` and **never fired** (ADR 0035 addendum); this walk restores invariant §2 #1.
3. The observable counter `clear_lfst_fires` (one per LFST invalidation) must read **> 0** in the lrsc suite — v1 records zero (Block §7 metrics).
4. SSIT is **not** touched by squash — predictions are about PCs, not dynamic instances; a flushed store's set may still be the right prediction after re-fetch.

### 3.5 Strict mode (V2-F4)

- **Semantics:** a strict load waits for **ALL** older stores' addresses — the **`st_addr_ready_frontier`** must cover its own dispatch `sq_snap` (LoadUnit §3.3 strict gate; LRQ `C_MA`-strict uses `block_ref = sq_snap` and drops the `st_data_ready_vec` disjunct, LRQ §3.2). **[M12/F3-2 FIX:** the former names `st_addr_ready_ptr` (the superseded **position-pointer** spelling) and **`st_addr_ready_vec`**: `_ptr` → **`st_addr_ready_frontier`** (a **VSQ-id prefix pointer**, I17, published by the parent's publication table, LSQParentCL §3.4), and **`st_addr_ready_vec` is DELETED — it is a phantom**: the port exists in no spec (the only retired `_vec` is the unrelated `st_data_ready_vec`, retired by Q38). This was the single occurrence in the set; a reader grepping it now finds nothing.**]** This is the XS `loadWaitStrict` behavior: "wait even when the predicted dependency is not certain" (spec-set card 15).
- **Set:** only by §3.2 rule 3 (re-violation on a trained load).
- **Decay:** `state_strictCounter += 1` per `alloc_store`; at `strictResetPeriod` (**assumed 8192**, §5) clear **all** SSIT `strict` bits and reset the counter — strictness must not survive a program-phase change forever.
- **Survival:** strict survives LFST invalidation / `clear_lfst` / squash (§2 invariant #3); it dies with SSIT clear (§3.2 #5), strict reset, or SSIT slot overwrite.

### 3.6 The zero-net-effect evidence → acceptance target

The 2026-08-31 review (`docs/reviews/review_2026-08-31-lrsc-storeset-effectiveness.md`) proved the v1 predictor **correct but inert**: ON/OFF byte-identical cycles and violations; 1007 trainings (99.5% valid); `set_dependent` 3899/3899. The four root causes map to fixes owned across the set: (a) un-stall endpoint → V2-F2 (StoreUnit §0); (b) `is_sc` never forwarded → V2-F1 (PSQ §3.2/§3.3); (c) `clear_lfst` never fired → §3.4 here; (d) no strict mode → §3.5 here. **Acceptance (Block §7):** `rv64ua-p-lrsc`/`rv64ua-v-lrsc`/`rv64ua-vv-lrsc` violations **1007/963 → near 0**, cycles strictly down, `clear_lfst_fires > 0`, and prediction ON must beat OFF in byte-exact det=1 A/B — the predictor must now *earn* its area.

## 4. Timing

| Operation | Latency |
|-----------|---------|
| `check_inst` | Combinational — same cycle as `insert_*` (ADR 0024 D1); reads FF-committed state |
| `alloc_store` | Buffered; commits at `@update_ff` — LFST/`storeList` visible from the next cycle (a load dispatched one cycle after its producer store sees it; same-cycle does not — §3.1 #5) |
| `violation` | Buffered; SSIT/strict effects commit at `@update_ff` |
| `updateLFST` | Applied same pass; `addr_ready` commits at `@update_ff`; `mdp_wakeup` emitted in the same pass (the LRQ entry it names becomes reissue-eligible the cycle the PSQ frontier covers it — the frontier poll is the backstop for any skew). One call per store uop, keyed `vsq_id` (never per cflow) |
| `squash` | 1 call; the `storeList` walk is a parallel CAM compare on `vsq_id`; invalidations + `clear_lfst` commit at `@update_ff` |

## 5. Simplifications and Explicitly Out of Scope

- **Stage mapping deviation (recorded):** XS reads SSIT at Decode / LFST at Rename; v2 keeps the v1/gem5 dispatch-time combinational check (ADR 0024 D1) — the decode/rename pipeline stages do not exist here; observably equivalent under in-order dispatch.
- **`strictResetPeriod = 8192` is an ASSUMED constant** (XS `StoreSet.scala` carries the knob; the v3 doc gives no value) — parameterized for tuning; recorded here per the bare-constant rule.
- **PC hash** = XOR fold, direct-mapped SSIT (XS §11.1); no advanced hashing, no banking/ways.
- **No per-thread SSIT partitioning** — `tid` is carried but not used for indexing (gem5 MDU default, v1 rule kept).
- **CSR/config surface:** XS's `LVPRED_DISABLE`/`STORESET_WAIT_STORE`/`STORESET_NO_FAST_WAKEUP` and the `EnableMdp` runtime record collapse into the `StoreSetEnable`/`LFSTEnable` params (Block §2); no CSR side effects modeled — **except the ADR 0043 §9 vector-LFST CSR**, a custom register gating whether vector stores get LFST entries (a config parameter row, Block §2.3). **Existence-only, per ADR §9 (response-doc §3.1 correction):** ADR 0043 §9 rules that such a register **exists** and that vector-store LFST entries are gated by it; it does **not** rule the register's name, address, or default. Block §2.3 records **"default TBD at parameterization"** and `[g-9]` carries the name/address — so this spec's "the ADR rules the register's existence and default-TBD" wording is **the correct reading of §9** (a default value is *not* ruled; the earlier phrasing "ADR rules … default-TBD" is kept only as the label of the TBD, not as an ADR-ruled default). **Do not invent a name, address or default.** The vector-LFST gate is the ONE CSR-modeled control in v2.
- **`mdp_wakeup` may be spurious** (emitted for untracked stores, or racing a squash) — LRQ re-validates; the frontier poll is the normative backstop (LRQ §1.2).
- **SSID allocation policy** (lowest-free / round-robin) is implementation-defined; the contract is linkage only.
- **`updateLFST` naming (F-32, still open):** the port does NOT write the LFST (§3.3 #4 — the write role moved to `alloc_store`); XS's same-named port does. The response-doc fix (rename to `mark_store_addr_ready`, record the XS name in §7) was **never ruled in by an ADR** — **[GAP F-32: flagged for the architect; not renamed here]** (a rename without a ruling would break the W4 pin shared with StoreUnit/parent).
- **Vector MDP scope (ADR 0043 §9):** per-cflow LFST entries are **rejected** (LFST thrash — the SSIT is PC-indexed, cflow count is runtime data); vector-load SSIT query/training at instruction PC; the LFST path is performance-only for vectors (the per-cflow RAW query backstops correctness — Q-1 generalizes). No vector-specific strict mode beyond the ordinary §3.5 (a vector load's PC trains strict like any PC).
- **Out of scope:** LWT (XS §11.2 — not instantiated even in XS), way prediction (§11.3), store-store dependence prediction, multi-bank SSIT, path/branch-history keyed MDP variants.

## 6. Test Obligations (TDD) — `pymtl3/o3-block-tests/LSQv2_StoreSetCL/`

| File | Obligation |
|------|-----------|
| `test_dispatch_prediction.py` | `check_inst` combinational same-cycle return; `ss_dep` composition `valid = ssit_hit ∧ (lfst_valid ∨ strict)`; `alloc_store` LFST-visible from next cycle; a store's own `check_inst` sees the **previous** last-fetched store (read-before-write, §2 #4) |
| `test_vector_lfst_csr.py` | **NEW**: CSR on ⇒ vector store uop's `alloc_store` writes the LFST with its OWN `sq_idx` (per-uop; N uops ⇒ N successive last-fetched updates, youngest uop wins the LFST slot); a later vector-load `check_inst` (instruction PC) returns the youngest uop's `sq_idx`; **never a per-cflow entry** (a 4-cflow uop produces ONE LFST update); CSR off ⇒ zero LFST/storeList effect for vector stores (scalar unaffected); the per-uop gate holds the load's whole cflow generation (integration with LoadUnit §3.3) |
| `test_violation_training.py` | fresh pair → shared SSID in both slots; store-SSID-wins merge; **first violation never sets strict; second violation on a trained load sets strict** (§3.2 #3); training does not touch LFST; **per-PRESENTED-payload discipline**: two RAW detections whose windows overlap present one payload ⇒ one training call (with the parent arbiter, Q31) |
| `test_clear_lfst_fires.py` | squash younger than a dispatched producer clears its LFST entry **unconditionally** — including when the squashed store is already `addr_ready` (the case v1's `fsm=="idle"` gate excluded); `clear_lfst_fires > 0`; invariant §2 #1 holds after every squash; a squashed **vector** store uop's LFST entry clears identically (CSR on) |
| `test_strict_mode.py` | strict load waits `sq_snap` coverage against the **`st_addr_ready_frontier`** (a VSQ-id prefix pointer — the former `st_addr_ready_ptr` name is retired, M12/F3-2; **no `st_addr_ready_vec` exists to consult**); `strictResetPeriod` clears strict bits; strict survives squash/`clear_lfst`; strict dies on SSIT threshold clear |
| `test_updateLFST_wakeup.py` | exactly one `addr_ready` edge + one `mdp_wakeup` per store **uop**; the call key is the uop's `vsq_id` (g-P2 — never a PSQ/ORB entry id, never `rob_idx` alone); a multi-cflow store uop produces **one** call (per-uop, not per-cflow); payload ≤ `DependentBroadcastWidth`; wakeup for `storeSetHit=False` still emitted; a `C_MA` waiter in LRQ wakes (integration, LRQ §3.2) |
| `test_thresholds.py` | `clearCounter` per `alloc_store` → SSIT clear at `StoreSetClearThreshold`; `strictCounter` → strict clear at `strictResetPeriod` |
| `test_v1_suite_migration.py` | the existing v1 StoreSet block suite migrated to the v2 file with the re-keyed ports (`sq_idx`/`rob_idx`) and the widened `check_inst` return |

## 7. v1 Delta (what this retires)

- **Ports re-keyed:** seqnum → `(sq_idx, rob_idx)` throughout; `squash(squashed_num, tid)` payload is now the sq_idx flush boundary with wrap-aware `is_after` (parent W13 row 8 keeps the v1 argument name). **`updateLFST`'s first argument is written `vsq_id`** at §1.1/§3.3 (g-P2 — the same VSQ-id space the older `sq_idx` spelling denoted; the key is now identical in this file, StoreUnit §1.2/§3.2 and the parent's W4 row), and every `state_storeList`/`state_lfst` field that names the store key is `vsq_id`.
- **`check_inst` return widened:** `(valid, producer_seqnum)` → `(ssit_hit, ssid, strict, lfst_valid, producer_sq_idx)` — the new halves feed `alloc_store`, the uop `ssid` echo (W4), and V2-F4.
- **`issue_store(seqnum, ssid)` split and re-pointed:** `alloc_store` (dispatch — the LFST update point **moves from execute to dispatch**, "last fetched store", XS §11.1; closes the stale-LFST window between producer dispatch and execute) + `updateLFST` (STA s1 — no longer writes LFST; marks `addr_ready`, emits `mdp_wakeup`).
- **NEW CallerIfcCL output `mdp_wakeup` (W14):** v1 §1.5 ("no CallerIfcCL outputs") is retired. The v1 **dependents bit-vector / `pending_producers`** consumer model is retired → `ss_dep` + `C_MA` + LRQ poll/event wake (LoadUnit §3.3, LRQ §3.2).
- **`clear_lfst` unconditional (V2-F3):** v1's three `fsm=="idle"`-gated trigger sites never fired (ADR 0035 addendum) → §3.4's squash walk; `clear_lfst_fires` must be > 0.
- **SSIT gains `strict` (V2-F4)** + the `strictResetPeriod` decay machinery (§3.5).
- **`clearCounter` rule unified:** increments per `alloc_store` (gem5 MDU semantics) — v1's spec text was internally inconsistent (state table "stores issued" vs §3.2 "on violation").
- **Gate 2 (ADR 0043 §9/§11):** vector-store LFST entries added (CSR-gated, per-uop — `alloc_store` gains the `is_vector_uop` gate); vector-load `check_inst` at instruction PC stated; training re-worded to per-PRESENTED-payload (Q31); the F-32 rename flagged, not applied.
- **Gate-A/B/C fix pass (this wave):** **M12/F3-2** — §3.5's `st_addr_ready_ptr` → **`st_addr_ready_frontier`** (a VSQ-id prefix pointer) and the phantom **`st_addr_ready_vec` is deleted** (it exists in no spec); **g-P2** — `updateLFST`/`storeList`/`LFST` keys written **`vsq_id`** (per-uop; the same space as StoreUnit §1.2/§3.2 and mirroring the `uop_id` convention of Block §0), with the key-space gloss at §0; **ADR §9 CSR scope confirmed as existence-only** (§5: name/address/default are [g-9] + Block §2.3's "default TBD at parameterization" — no value invented).
- The v1 spec file (`StoreSetCL_SubBlock_Spec.md`) is **deleted at cutover** (spec-set §6; Block §8).

## 8. Open Items

- **[g-9]** The vector-LFST CSR's name/address (**and default** — ADR 0043 §9 rules **existence only**; Block §2.3 records "default TBD at parameterization"). Set at parameterization; no value invented.
- **[F-32]** The `updateLFST` misnomer (port does not write the LFST) — the response-doc rename to `mark_store_addr_ready` was never ADR-ruled; flagged for the architect (renaming touches the W4 pin shared with StoreUnit/parent). **Unchanged this wave** — but the port's **key** is now aligned to `vsq_id` (g-P2), so only the NAME remains open.
- **[g-P2 — closed except the name]** `updateLFST`'s key drift (`sq_idx` here vs. per-uop `vsq_id` in StoreUnit/the parent's W4) is **fixed this wave**: all three files write `vsq_id`, per-uop (ADR 0043 §9). The residual is only the F-32 port-NAME question above. **Not a gap any more — recorded so the archived flag is not re-opened.**
