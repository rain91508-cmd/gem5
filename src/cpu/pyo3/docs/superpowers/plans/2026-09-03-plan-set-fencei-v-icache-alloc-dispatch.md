# Plan-set: rv64ui-v-fence_i TIMEOUT — I-Cache linked-buffer allocate/dispatch livelock

Date: 2026-09-03
Author: main agent (per pyo3-debug two-phase workflow)
Status: **PLAN GAP (2026-09-03) — Option (B) REFUTED by implementer. Root cause REVISED.
Awaiting re-grill on the actual mechanism.**

## Implementer refutation (2026-09-03) — Option B does NOT target the real mechanism
The authorized icache double-buffer (B) does NOT fix the livelock. The implementer's trace
shows: every allocated I-Cache entry IS dispatched and answered within 1 cycle (no permanent
orphan — the analyzer's "Allocated" sample was a 2-entry in-flight churn); each response is a
CORRECT ITLB page-fault (fault=12, VA 0x2a14), verified legit vs Spike gold (Spike also takes
trap_instruction_page_fault epc 0x2a14 and recovers).

**ACTUAL freeze (revised root cause):** at c6703 (det=1) two `do_squash` set
`_pending_status=Squashing` + `delayed_commit=True`; in the SAME cycle Fetch-FSM Priority 3
(`trap_pending`) overwrote Squashing → TrapPending, and c6704 P3a moved TrapPending → Running
— NEVER passing through Priority 6 (the only consumer of `delayed_commit`). `delayed_commit`
stayed True forever → `_surface_faulted_line` deferral (`and not delayed_commit`) blocks the
instruction-page-fault DynInst from ever being emitted → the kernel handler never maps the page
→ fetch re-requests the faulted line forever (Running @0x2a14, fq=0, FTQFull). Same class as the
R1 comment ("Squashing transient consumed / delayed_commit stranded") but on the P3 side;
schedule-dependent timing of trap_pending vs commit-squash → flaky CI.

**Causality:** one force-clear of `delayed_commit` at the spin (c6708) → PASS @57193.

### CAUSAL SOURCE CONFIRMED (2026-09-03): SAME source — one commit `sret`, split across 2 bus cycles
The trap and the squash are the **two phases (trap + trap-latency squash) of ONE commit event
(a kernel `sret` return-from-trap, sepc=0x2a14)**, presented across two consecutive dispatch
cycles. Chain (tick labels lag; d6849/d6850 are the dispatch cycles):
```
GAP02 d6849 dec_squash pc=0x80028d90 (independent bystander decode-squash, resolved)
STEP3 d6849 set_trap (bc.trapPending=True)   # sret trap phase 1
GAP01 d6850 commit_squash pc=0x2a14 (misp=N)  # same sret's trap-latency squash
PT-P3  d6850 pend=Squashing dcomm=True -> P3 clobbers Squashing->TrapPending  # self-inflicted
PT-P3a d6851 pend=TrapPending -> Running, dcomm STRANDED (never passes P6)
PT-HB  d6851.. pc=0x2a14 st=Running dcomm=True (frozen; 0x2a14 insn-page-fault never surfaces)
```
The clobber is **self-inflicted**: P3 sees the still-committed `trap_pending` (level-held from
d6849, the same sret) and overwrites the SAME sret's `Squashing` transient before P6 consumes
`delayed_commit`. The 0x2a14 page fault is legitimate (Spike takes it too); it never surfaces
because of the stranded `delayed_commit`.

**FIX AXIS (user's combine instinct CONFIRMED):** treat a commit-trap and its trap-latency
squash as ONE atomic event in Fetch. Any guard strong enough to defer P3 while
`_pending_status == Squashing` covers it (the R1-precedent guard). NOT a spec hole
(Fetch_Block_Spec §2.11/§6.3 already acknowledges the class).

**GRILL (2026-09-03): Defer P3 while Squashing (R1-style) AUTHORIZED.** Fetch-FSM Priority 3
(trap_pending) must NOT overwrite `_pending_status` when it is `Squashing` with `delayed_commit`
set — defer P3 until the Squashing/delayed_commit resolves through P6 first. Minimal, follows the
R1 pattern, covers the combine reading. Implementer dispatched on `sa-fencei-v-pymtl3`.

## Grill decision (2026-09-03, user) [SUPERSEDED by the plan gap above]

## Grill decision (2026-09-03, user)
Authorize **Option (B)**: complete the double-buffering of the per-thread I-Cache linked
buffer in `per_thread_fetch_cl.py` so all in-place mutators write `_next_*` committed in
`@update_ff` — eliminating the in-place mutation (the CL-discipline violation that causes the
allocate/dispatch livelock). Implementer to translate faithfully on `sa-fencei-v-pymtl3`;
verify `rv64ui-v-fence_i` PASSes (det=1 + det=0 + seed sweep) + no frontend regressions.

## Cross-fix conflict summary
Single problem; one analyzer. No cross-fix conflict. The mechanism touches
`per_thread_fetch_cl.py` + `fetch_cl.py` + ordering constraints (`frontend_cl.py`,
`o3_core_cl.py`) — the SAME fetch/frontend area as the ongoing ziccid-v work, but the
analyzer confirms this is a **DISTINCT bug** (no scause=0xc/page-fault; fetch is Running
not faulted; cpred counts negligible — NOT the ADR-0016 leak, NOT the ziccid-v Sv39
ITLB/straddle class, NOT the staged fu_pool fix). If both proceed, note the shared-file
overlap for merge ordering.

---

## Problem: rv64ui-v-fence_i TIMEOUT @200K

### Symptom
`rv64ui-v-fence_i` (Sv39 `-v-`) TIMEOUTs. Confirmed: `exit=None cycles=200000
status=TIMEOUT` (det=0, a "bad schedule draw"; the CI `run_all_vv` det=0 path produced
the flake). **A TRUE deterministic livelock under det=1** (reproduces 100% @130000), NOT
throughput-limited — it completes in 55,556 cycles (≪200K) on good schedules.

### Root cause
The per-thread **I-Cache linked buffer is mutated in-place during the combinational
phase** (an acknowledged CL-discipline violation) by **multiple request producers**
(demand `_fetch_cache_line`, FTQ-peek `_issue_peek_icache_request`, and the
store/`fence.i` flush re-request) whose entry-allocation is not kept in step with the
per-cycle I-Cache **request-dispatch slot** by any same-cycle ordering constraint. On the
det=1 stable order, entries get **allocated but never dispatched** → they sit `Allocated`
forever → `_icache_buf_has_pending()` permanently blocks the demand re-fetch of the
just-invalidated SMC line → fetch stalls (Running, fq=0), FTQ fills, retirement stops.

### Evidence (quoted ≤10 lines)
```
-p- control :  RESULT rv64ui-p-fence_i exit=1 cycles=2183    status=PASS
-v- det=0   :  RESULT ... exit=1 cycles=55556  status=PASS   SCHEDHASH dc1813ad30dd
-v- det=0   :  (parent's run) exit=None cycles=200000 TIMEOUT — a bad schedule draw
-v- det=1   :  RESULT rv64ui-v-fence_i exit=None cycles=130000 status=TIMEOUT (reproduces 100%)
STALL tail  :  BAC:FTQFull ftq=8 | Fetch:Running 0x…2a14 fq=0 | Decode:Idle pb=0
orphan dump :  recv=93759 drop=0 alloc_fail=0 stuckAlloc=2
               states=[Free,Allocated,Allocated,Free,Free] has_pending_target=True
```
The orphan dump: **0 dropped responses, 0 free-list exhaustion** — the two stuck entries
are `Allocated` requests never issued to the I-Cache (no response will free them), and
`has_pending_target=True` shows the demand path blocked re-requesting line `…2a00` (the
`fence_i` SMC body: `sh` at 0x80002a44/48, `fence.i` at 0x80002a50).

### Affected block(s)/functions
- `per_thread_fetch_cl.py`: in-place linked buffer + producers/consumers —
  `_fetch_cache_line` (demand + fault-refetch at ~1942), `_issue_peek_icache_request`
  (FTQ-peek, ADR 0017/0018), `_icache_buf_allocate` / `_icache_buf_write_response` /
  `_icache_buf_pop_head` / `_icache_free_entry` / `_icache_buf_squash` /
  `_icache_buf_has_pending` / `_process_cache_completion`, and the `tick_req`/`ctrl_req`/
  `icache_resp`/`itlb_resp` CalleeIfcCL methods.
- `fetch_cl.py` `up_fetch` @update_once (Step 2 `ci.icacheFlush`, Step 3b response,
  Step 7 single-slot dispatch).
- Ordering constraints: `frontend_cl.py:459-489`, `o3_core_cl.py:290+` (only
  `M(icache_resp)<M(call_fetch_icache)` exists — internal to the response wrapper).

### Proposed mechanism (functional spec — the invariant to restore)
Establish a **same-cycle I-Cache request-allocate ↔ request-dispatch invariant** so the
linked-buffer state is schedule-independent: *the number of entries `_icache_buf_allocate()`
may commit in one cycle must be ≤ the number of requests the per-cycle dispatch to the
I-Cache can carry, and the allocate/dispatch/flush-squash/response-consume steps must run
in a fixed order within the cycle regardless of scheduler.* Three spec-consistent routes:
- **(A) Add the missing scheduling constraints** (Trap #13 fix pattern at `o3_core_cl.py:
  290+`): `M(callee)<U(up_fetch)` / producer↔producer `U<U` edges pinning the in-place
  mutators' order. Derive the minimal set empirically via **SCHED_BISECT** (det=1 =
  known-fail seed; sweep `PYMTL3_SCHED_PERM_SEED` → pass/fail consensus →
  `compute_candidates` → `greedy_min`).
- **(B) Finish the double-buffering** of the linked buffer so all mutators write `_next_*`
  committed in `@update_ff` — eliminates the in-place mutation (the acknowledged CL
  violation) at the root.
- **(C) Widen the request handoff** to carry every allocated request that cycle (ADR 0017's
  intent) and close the two-producer window.
Prefer (A) or (B): the hardware-faithful behavior is "every allocated request is eventually
dispatched and answered" — a timeout backstop should NOT be the primary fix.

### Repro + validation test set
- **Repro (deterministic):** `PYMTL3_DETERMINISTIC_SCHED=1 PYMTL3_SEED=0 PYTHONHASHSEED=0
  pyo3_run_one.py rv64ui-v-fence_i --max-cycles 130000` → TIMEOUT@130000. Do NOT use det=0
  for repro (flaky PASS@55556 vs TIMEOUT).
- **Validation:** det=1 + det=0×5 + `PYMTL3_SCHED_PERM_SEED` sweep 0-9 → all PASS@~55556;
  regression: `rv64ui-p-fence_i` (2183), `rv64ui-p-add/sw`, the store→fetch-coherence path,
  same-frontend `-v-` tests (ziccid-v, rvc-v); block tests Fetch/PerThreadFetch/FrontEnd/ICache.

### Spec/ADR ref + flags
- **Spec/ADR:** `Fetch_Block_Spec.md` §2.6 (Linked buffer) + the ADR-0011 flush-interaction
  note (lines 406-441); **ADR 0011** (store→fetch coherence, `fence.i`), **ADR 0017**
  (I-Cache single-slot / two-producer dispatch livelock — same family), **ADR 0018**
  (Proposed; code partly present).
- **FLAG schedule-nondeterminism (Trap #13/#19):** real deadlock, deterministic under det=1;
  det=0 is path-dependent (the CI flake source).
- **FLAG spec-gap:** §2.6/ADR-0011 do NOT specify a same-cycle ordering / allocate-vs-dispatch
  contract for the in-place linked buffer, and punt "entries that never receive a response" to
  a "background FSM / I-cache guarantees no further responses" (lines 439-440) that is
  unimplemented + unspecified. The observed Allocated-but-never-dispatched orphan is exactly
  this punted case. Needs a clarifying addendum.
- **FLAG hard-decision:** fix approach (A) constraints vs (B) finish double-buffering vs (C)
  widen request slot — a real trade-off → grill.
- **HW-friendly:** (A) is the standard constraint pattern; (B) is the CL-discipline-correct
  completion. No unbounded loops.
- **Not the usual suspects:** distinct from the rvc-v/ziccid-v Sv39 ITLB-fault class (no
  scause=0xc / page fault; fetch Running not faulted) and the ADR-0016 hist over-hold leak
  (cpred counts negligible). Pre-existing, NOT the staged fu_pool fix.
