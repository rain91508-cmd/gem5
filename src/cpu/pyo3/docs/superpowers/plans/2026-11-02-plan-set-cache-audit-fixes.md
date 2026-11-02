# Plan-set — cache-block audit fixes + CL checker cleanup

Date: 2026-11-02
Scope (user-ruled): `o3/icache_v2_cl.py`, `o3/itlb_cl.py`, `o3/l1dcache_cl.py`,
`o3/pl2_cache_cl.py`, `o3/cache_ctrl_cl.py`, `o3_testbench/o3_core_cachehier_tb_cl.py`,
`cl_checker/rules/*`, and the four affected spec/header documents.
Out of scope: waivers in other `o3/` blocks; RTL conversion.

Authoritative rulings (grill gate, 2026-11-02):

| # | Decision | Ruling |
|---|---|---|
| R1 | ICacheV2 flush vs in-flight fills (spec §3.8 silent) | **Flush wins**: pre-flush fills answer their (pre-fence) waiters but never install tag/valid/data |
| R2 | PL2 push-queue-full | **Backpressure the upsert** (MSHR stays PUSH_PENDING); never drop |
| R3 | Non-waivable FV findings | **Fix cl_checker** (R_FV08 honours `const_func`, R17 ListComp-aware) |
| R4 | Waiver-removal scope | **Cache blocks only**; final state = 0 waivers except one ruled R20 |
| R5 | `pending_*` clear ownership | **Shape (a)**: the consuming `@update_once` clears in the same cycle; delete `_next_*_consumed` |
| R6 | L1D `cfg_write_ports > 1` | **Construct-time assert** (multi-port is a TODO) |
| R7 | L1D rdy dependence on `next_*` / peer `rdy()` | **Add the missing same-cycle M<U constraints**, in the *mirror* direction (see P3 amendment) |
| R8 | PL2 hot paths | **Fix now** (no O(N²) per cycle, no per-request set/dict allocs) |
| R9 | ITLB `itlb_invalidate` / R20 | **Waive R20** (user-granted; the only waiver in the cache set) |
| R10 | ITLB LRU / R_FV10 | **Fix R_FV10 classification** (list-typed only; name-only match → warning) |
| R11 | L1D `resp_depth` | **Power of two** (3 → 4) |
| R12 | cachehier TB config poke | **Configure at construct**, regenerate recorded rows |
| R13 | Docs | ICache §3.8, L1D §4.3/§2.6, PL2 header/§3.6.3, ITLB notes — all in this pass |

---

## P0 — cl_checker: three rule fixes

**Root cause.** R_FV08 ignores the `# cl_check: const_func` marker that R_FV12/R_FV10 already
honour, so every construct-local array factory called from `@update_ff` is reported as impure.
R17 compares initializer and reset-assignment AST dumps textually, so two *identical*
`[_X() for _ in range(N)]` expressions mismatch. R_FV10 classifies a state variable as a
"permutation array" by name alone, with no check that it is an array.

**Mechanism.**
1. R_FV08: a call to a construct-local helper carrying `# cl_check: const_func` on the line above
   its `def` is a pure helper — same contract R_FV12 implements.
2. R17: literal comparison normalises both sides (`ast.dump(..., annotate_fields=False)` plus a
   structural-equality fallback) so identical initializer text matches.
3. R_FV10: a permutation array must have a list/tuple initializer. A name-only `*lru*`/`*mru*`
   match that is *not* initialized as a permutation becomes a **warning** ("recency-counter
   structure, not a permutation — rename or declare"); the error stays for arrays genuinely
   initialized as permutations and then written outside `*lru_update*`.

**Validation.** `python -m cl_checker.tests.run_tests` green; one new fixture per fix
(`good_fv08_const_func.py`, `good_r17_listcomp_reset.py`, `good_fv10_counter_lru.py`);
ITLB ends at 0 errors / 1 ruled R20 waiver; ICacheV2's R_FV08 and ITLB's R17 disappear.

---

## P1 — ICacheV2: four defects + layer/checker cleanup

**Defects.**
1. `_flush_req_rdy()` tests only `_pending_flush_req is None`, while the consumer also requires
   `flush_req_valid`; a `valid=0` call is accepted then never consumed → permanent lockup
   (probed: rdy low for ≥6 cycles, pending held forever).
2. The fetch port has no `icache_req_valid` check, so `valid=0` issues a real ITLB translation
   and a real memory fetch.
3. `_cfg_flush_txn_id` (all-ones) is never checked on the fetch path; such a request is routed
   into the flush branch, is never answered, and leaks its TWB slot.
4. **R1**: a fill whose `mem_req` predates a flush re-validates the line after `flush_ack`
   (probed: `valid[0][0]=True, ptag=0x50` after a flush that had cleared every tag) → pre-fence
   code is served after `fence.i`.

**Mechanism.**
- (1) `rdy` gains the `flush_req_valid` conjunct; a `valid=0` presentation leaves the slot free.
- (2) fetch accept requires `req.icache_req_valid`; the accept predicate and `rdy` stay identical
  (no accept-without-rdy).
- (3) the all-ones `txn_id` is rejected on the fetch path (`rdy=False`) and asserted at the accept
  site; the flush FSM keeps its reserved id.
- (4) add a `_state_flush_epoch` (monotonic, bumped when a flush leaves `FLUSH_IDLE`) and record
  the epoch in each MSHR entry at allocation. A fill whose recorded epoch is stale answers its
  waiters (they were accepted pre-fence) but skips the tag/valid/data install and the TWB push.
  Fill bookkeeping (MSHR free, waiter clear) is unchanged.

**Layer/checker cleanup.** `_state_resp_queue` (Python list + `append`/`pop(0)`) → fixed ring
(`_state_resp_q[cfg_resp_depth]` + head/tail/count, `range()` loops); `_next_resp_push` and
`_next_flush_inv` staging lists → fixed arrays + count; `_next_*` reset in `up_commit` (R17);
`s._cfg_*` aliases in initializers (R_FV12); construct-local factories for `_TWBEntry()` /
`ICacheFlushAck()` (R32); `range(m.num_waiters)` → `range(cfg_max_waiters)` with an inner guard
(R_FV02); **R5** — clear `_pending_fetch/_pending_mem_resp/_pending_itlb_resp/_pending_flush` in
their consuming `@update_once` blocks and delete the `_next_*_consumed` wires.

**Validation.** ICacheV2 suite (20 → ≥26 with new tests: flush with in-flight fill, `valid=0`
fetch/flush rejection, reserved `txn_id`, pending-slot-full rejection, post-reset) green at
4 perm seeds; `cl_checker` 0 errors; rv64ui-p 54 cachehier rows cycle-identical.

---

## P2 — ITLB: queues, pending clear, naming, preconditions

**Mechanism.** `_state_walkq`/`_state_respq` → fixed arrays with valid flags + head/tail/count
(R23/R24/R_FV03/R_FV07/R_FV04 all share this root cause); **R5** — `up_process_requests` clears
`_pending_req`; `s._mem_read` → `_cfg_mem_read` (R_VAR/R31); the `for t in (a, b)` tuple loop →
two statements (R23); `cfg_resp_queue_size >= 2` construct assert (removes the 6/8 usable-depth
and `<2` deadlock); `const_func` annotations on the construct factories (R_FV12); **R9** —
`# cl_check: allow=R20` on `itlb_invalidate` with the idempotent-pulse justification inline.

**Validation.** ITLB suite (14 → ≥18 with respq-full park, superpage leaf, back-to-back invalidate
pulses) green at 4 seeds; `cl_checker` 0 errors + 1 R20 waiver; ICache 63 / FrontEnd 21 unchanged.

---

## P3 — L1DCache: three hardening fixes

**Mechanism.** `assert cfg_write_ports == 1` with a message naming the unimplemented multi-port
datapath (**R6**); `cfg_resp_depth` 3 → 4 so `% depth` is a mask (**R11**); **R5** —
`pending_refill` cleared by `up_once_stage_refill` instead of `up_ff_commit`; **R7** — see the
amendment below.

**R7 amendment (2026-11-02, ruled after the lane proved the original direction infeasible).** The
plan-set's original direction (producer block before the rdy guard) closes a real combinational
loop: `recv → pending → up_once_classify → next_fifo_push_count → rdy → recv`, because the peer
block that reads `rdy` is the same block that calls `recv`, and the DUT already orders
`M(recv) < U(up_once_stage_refill)`. The realized mechanism is the **mirror** direction — the rdy
read is ordered *before* the block that produces the staged count:

- `M(<intake>.rdy) < U(up_once_classify)` for the five `_fifo_admit` guards;
- `M(s.pl2_refill_push.rdy) < M(s.evict_notify)`;
- `M(s.lsq_dcache_store_pa_req.rdy) < M(s.evict_notify)`;
- `M(s.cache_ctrl_cmd.rdy) < M(s.evict_notify)`, `M(s.cache_ctrl_cmd.rdy) < M(s.cache_ctrl_ack)`.

Contract (documented at `_fifo_admit`): `rdy()` reflects **registered** occupancy only; same-cycle
reservations are the push site's job (`_fifo_push` re-checks and returns False = caller holds and
retries, I10). No request is dropped, rdy is deterministic, and the cachehier canaries stay at
the recorded cycles.

**Validation.** L1D suite 54 green at 4 seeds (depth change may renumber response-FIFO tests —
update expected cycles, not expected behaviour); `cl_checker` 0 errors / 16 R32.

---

## P4 — PL2Cache: push backpressure, hot paths, waiver removal

**Mechanism.**
- **R2**: the push upsert is emitted only when a free push slot exists (or the line is already
  queued); otherwise the MSHR stays PUSH_PENDING and the upsert retries next cycle. A `push_full`
  predicate feeds the fill/intake accept conditions. No path drops a push.
- **R8**: `_free_*_slot`/`wb_occ`/`_free_tok_slot` set-and-dict comprehensions → fixed occupancy
  arrays maintained incrementally; `up_once_memport` single bounded pass (no 16×16 nested scan);
  `_fresh_line`→`peek_line` bounded to the touched ways/merges instead of assoc+16×8.
- **R4**: all 81 `# cl_check: allow=R23/R24` comments removed. Every `for x in s._next_*` staging
  list becomes a fixed array + count iterated by `range(cfg_*)`; every `append` becomes a slot
  write with a validity flag.

**Validation.** PL2 suite 51 → ≥56 (push-queue-full backpressure, default geometry, `cbo.zero`
install, merge-wins-over-fill) green at 4 seeds; `cl_checker` **0 errors, 0 waivers**; CacheCtrl
27 unchanged; p-suite D-side rows cycle-identical.

---

## P5 — cachehier TB

**Mechanism.** `pending_out` → `state_pending_out` (R_VAR); the post-construct config assignment
becomes construct parameters so the TB declares the configuration it builds (**R12**) — measure
the cycle delta and regenerate the recorded rows; document the `peek_line` read-through as a
TB-only observation channel whose intra-cycle freshness is order-dependent (accepted residual).

**Validation.** Testbench suite green; cross-TB rows re-recorded and justified; the two TB
`@update_once` FIFOs unchanged.

---

## Cross-fix conflicts

| File | Lanes | Resolution |
|---|---|---|
| `docs/block_spec_cl/ICache_Block_Spec.md` | P1 (§3.8) + P2 (ITLB notes) | P1 first, then P2 re-copies |
| `o3_testbench/o3_core_cachehier_tb_cl.py` | P5 only | — |
| `cl_checker/rules/*` | P0 only; P1/P2 gate on it | P0 merges before P1/P2 start |
| `o3_core_cachehier_tb_cl.py` recorded rows | P5 + any PL2/L1D cycle change | P5 merges last |

Merge order: **P0 → P3 → P4 → P1 → P2 → P5** (P5 last so its rows see the final cycle counts).

---

## Outcome / deviations recorded at merge (2026-11-02)

| Item | Deviation | Resolution |
|---|---|---|
| R7 | plan-set's producer→rdy constraint direction is a hardware combinational loop (`recv → pending → classify → staged count → rdy → recv`) | re-grilled; **mirror** ordering approved (see P3 amendment) |
| R5 | freeing the pending slot in its consumer removes a one-cycle bubble per request: cachehier rows move **−1** cycle (add 2478→2477, ld 2102→2101, sw 2421→2420, jalr 1530→1515, jal 0), never slower | accepted as the intended timing; no golden table exists in-tree, the numbers are recorded in status.md |
| P1 docs | the ICache spec §3.8 edit was applied directly to canonical by the lane (the doc lives outside the copy root) | accepted; diff reviewed (only §3.8 + reserved-txn_id) |
| P5 F4 | `cfg_l{1,2}_shift_depth` are *derived* in `LQCoreCL.construct`, so "configure at construct" needed an additive override | added `cfg_l{1,2}_shift_depth_override` (default `-1` = derive); default preserves every caller, cachehier passes 0/0 at construct |
| P5 waivers | the lane reached 0/0 on the TB by adding `allow=R_VAR`/`allow=R15` on the channel hand-off register | **rejected** — reworked to the next→state commit shape (`state_out` + `next_out_consumed`, edge clear) so the TB ends with **0 waivers** and byte-identical rows |
| P2 R_FV10 | the checker now emits 2 *warnings* for the recency counters | cleared by renaming to `_state_recency_counter` / `_state_recency_clock` |
| P4 R32 | PL2 R32 warnings fell 24 → 18 as a side effect of the hot-path rework | accepted (all remaining are benign dataclass payload constructions) |

### Post-merge verification corrections (2026-11-02)

- `rv64ua-p-lrsc`: the pre-existing non-halt is **cachehier-only**. Bare-metal PASSes at 17,282 cycles at
  perm seeds 0–3; cachehier TIMEOUTs at 20K on both the merged tree and the pre-change model (verified with
  `PYO3_PYMTL3_COPY=sa-l1d-pymtl3`). status.md corrected.
- Perf counters are not seed-invariant even though cycles and committed PC streams are (e.g. `btb_window_hit`
  22→25, `alloc_total` 64→66 for `add` at seeds 0→3). Any golden PERF table must pin `PYMTL3_SCHED_PERM_SEED`.
- `O3Control` 39/45 and `DTLBProbe` 28/29 are pre-existing at HEAD (identical fail sets on a `git archive HEAD`
  tree); the 45/29 figures in the briefs were stale.

### R32 warning zeroing (owner ruling, 2026-11-02)

The owner asked for **zero warnings**, not just zero errors. Two checker exemptions plus construct-local
payload factories:

| Change | Effect |
|---|---|
| R32 exempts builtin exception constructors (`AssertionError`, `RuntimeError`, `ValueError`, …) | 32 misread `raise X(...)` sites repo-wide stop firing; 10 of them are in the cache set |
| R32 exempts `s.cfg_*()` / `s._cfg_*()` calls (injected immutable callables, not external coupling) | the ITLB's `_cfg_mem_read()` stops firing |
| 9 factories in `l1dcache_cl.py`, 8 in `pl2_cache_cl.py`, 5 in `itlb_cl.py`, 3 in `cache_ctrl_cl.py` | every interface/internal dataclass payload is built through a construct-local `_make_*()` |

Result: **all six in-scope files report "No violations found"** (0 errors, 0 warnings, default == `--fv-strict`),
with exactly 1 waiver (ruled R20). `cl_checker` self-tests 53/53. All suites and canary cycles unchanged
(add 2477, ld 2101, sw 2420, jal 1131, icache-alias 2627).

Not in scope but observed: `R_FV08`'s own `_BUILTINS` set still lacks exception constructors, so `raise` inside an
`@update_ff` in `lq_core_cl.py` / `sq_store_cl.py` / `write_back_cl.py` is reported twice (unchanged by this work).
