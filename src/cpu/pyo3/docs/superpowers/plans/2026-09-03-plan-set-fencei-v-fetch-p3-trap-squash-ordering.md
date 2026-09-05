# Plan-set: rv64ui-v-fence_i livelock — Fetch P3 clobbers the trap-latency squash (stranded delayed_commit)

Date: 2026-09-03
Author: Phase-2 implementer (per pyo3-debug two-phase workflow)
Status: **FIX IMPLEMENTED + FULLY VERIFIED on `sa-fencei-v-pymtl3` (2026-09-03).
Supersedes the root-cause diagnosis of `2026-09-03-plan-set-fencei-v-icache-alloc-dispatch.md`
(that Option-B plan is VOID — its premise was disproven; see §A/§H).**

## §A Root-cause chain (line-numbered evidence)

All evidence from env-gated diagnostics on the pristine copy, det=1
(SCHEDHASH 30211f529ee8 — the same schedule that TIMEOUTs @130000 pre-fix),
cross-checked against Spike gold (`spike -l rv64ui-v-fence_i`: `sret → 0x2a14`,
demand-map `trap_instruction_page_fault epc 0x2a14` handled, test exits PASS).

1. **Legitimate demand-mapping fetch fault.** Kernel exits a trap via `sret`
   (sepc=0x2a14 `userstart`). The first instruction fetch of line 0x2a00
   correctly faults with cause 12 (page not yet mapped). The model must deliver
   that instruction page fault as a fault DynInst so the handler maps the page
   (exactly what Spike does — the fault is NOT the bug; never delivering it is).
2. **Commit delivers the sret as TWO backward-bus phases.**
   `commit_cl.py:1280/1511` (`commit_trap_flag=True` on the head trap-take path,
   incl. return-from-trap) → `:2190` (`_next_trap_pending=True`) → `:2242`
   (`_next_bc_trap_pending[tid] = _next_trap_pending[tid]` — a LEVEL mirror, held
   every cycle until `:815` clears it); the trap-latency squash is emitted the
   NEXT cycle (`:1321` "schedule trap squash", `:838` `_next_bc_squash=True` with
   `_next_bc_commit_pc=_state_trap_pc`=sepc).
3. **Phase 1 (trap_pending) → Fetch STEP3 `set_trap` (d6849).** Decisive trace:
   ```
   GAP02 d6849 tid=0 dec_squash pc=0x80028d90 skip=False   (independent kernel mispredict-correct; bystander)
   PT-DOSQUASH new_pc=0x80028d90 ... -> P6 resolves it normally next cycle
   STEP3 d6849 tid=0 set_trap (bc.trapPending=True)
   PT-SETTRAP was=False                                     (level re-asserts via bc every cycle)
   ```
4. **Phase 2 (sret trap-latency squash, GAP-01) → `do_squash(0x2a14)` (d6850)**
   sets `_pending_status=Squashing` + `_pending_delayed_commit=True`
   (`per_thread_fetch_cl.py` do_squash, §3.8 "delayedCommit=true"). Decisive:
   ```
   GAP01 d6850 tid=0 commit_squash pc=0x2a14 trapP=False misp=N sn=18278
   PT-DOSQUASH new_pc=0x2a14 old_st=Squashing old_dcomm=True
   ```
5. **P3 self-clobber (the bug).** Same-cycle `_check_signals_and_update` Priority 3
   (pre-fix `per_thread_fetch_cl.py:744-750`, unconditional) saw the still-held
   `trap_pending` — the SAME sret's phase-1 notification — and overwrote the
   phase-2 transient:
   ```
   PT-P3 c6707 pend_before=Squashing dcomm=True    -> TrapPending (transient destroyed)
   ```
   Priority 6 (`post-fix :822-841`, the only `delayed_commit` consumer, "Clear
   delayedCommit when leaving Squashing") requires `_state_status==Squashing`;
   the state committed `TrapPending` instead → P6 never fires.
6. **Strand + spin.** Next tick P3a (`:797`, its own R1 guard passes because
   `_pending_status==TrapPending≠Squashing`) exits to Running **without**
   consuming `delayed_commit`:
   ```
   PT-P3a c6708 pend=TrapPending dcomm=True -> Running; dcomm STRANDED
   PT-HB  c6709.. pc=0x2a14 st=Running dcomm=True (frozen forever)
   ```
   `_surface_faulted_line` defers the line-0x2a00 fault behind `dcomm`
   ("Faults are deferred ... if delayedCommit[tid] is set", §3.9), the deferral
   clears the fetch buffers, demand re-requests 0x2a00 every cycle and is
   answered with the same fault-12 (I-Cache entries ARE dispatched and
   answered — ~1 in-flight pair at any sample). Fetch Running fq=0, FTQ full,
   retirement stopped: the 130K-cycle det=1 TIMEOUT, matching the earlier plan's
   STALL tail ("Fetch:Running 0x…2a14 fq=0 | BAC:FTQFull ftq=8").
7. **Causality proof.** Forcing `delayed_commit=False` once at the spin (no other
   change) → det=1 `RESULT exit=1 cycles=57193 status=PASS`. The spin is broken
   exactly at the strand point.

**Why schedule-dependent:** whether phase-1 `trap_pending` is still committed-visible
when the phase-2 squash lands in `_pending_status` depends on bc-latch/backward-bus
interleaving (~0.97 sim-cycle-per-tick drift observed between GAP dispatch counter and
pt tick counter); on "good" schedules P6 consumes dcomm before P3 re-fires → PASS@~55556.
The det=0 CI flake and the det=1 100% repro are the same bug drawn from different
schedule decks — hence the fix must make P3 order-independent (a guard), not pin a schedule.

## §B Mechanism (grill-authorized: "Defer P3 while Squashing, R1-style")

Implemented in `per_thread_fetch_cl.py` `_check_signals_and_update` (copy only).
The R1 pattern it mirrors is the existing P3a guard (`:797-804`, added 2026-08-14
plan-set rv64vv) which protects the same Squashing/delayed_commit transient from the
other side ("Stay Squashing one cycle; Priority 6 fires next cycle and clears
delayed_commit"). P3 hit the same transient from the P3 side because its
trap_pending input is level-held one cycle past the squash that followed it.

```python
if s._state_trap_pending or s._pending_trap_pending:
    if not (
        s._pending_status == FetchStatus.Squashing
        and s._pending_delayed_commit
    ):
        s._pending_status = FetchStatus.TrapPending
        s._pending_trap_pending = False
        return True
    # P3 DEFERRED (R1-EXT): fall through to P3a..P8; the Squashing
    # transient resolves via P6 next cycle; trap_pending remains
    # asserted (level-held by Commit) so P3 re-fires after it.
```

Semantics preserved: the trap notification is still delivered (Deferred, not
dropped — flags are not consumed); the squash still owns the transient; P6 stays
the unique `delayed_commit` consumer; trap-latency, sret semantics, and the
I-Cache linked buffer are untouched. Net timing effect: TrapPending asserts 1-2
cycles later (bounded by the transient's own P6 resolution; P6 is gated only on
drain-stall/queue-empty, which the spin showed already satisfied).

## §C Verification (all on `sa-fencei-v-pymtl3`; PYTHONPATH=copy, PYMTL3_SEED=0, PYTHONHASHSEED=0)

Target (post-fix):
```
RESULT rv64ui-v-fence_i seed=0 hashseed=0 det=1 exit=1 cycles=59983 status=PASS wall=206.2s   (SCHEDHASH 30211f529ee8 = pre-fix TIMEOUT@130000 schedule)
```
Schedule-independence, PERM_SEED sweep 0-9 (det=0):
```
PERM_SEED=0 PASS@59983   1 PASS@56536   2 PASS@56536   3 PASS@56536   4 PASS@56536
PERM_SEED=5 PASS@59983   6 PASS@56536   7 PASS@56536   8 PASS@56536   9 PASS@56536   (10/10)
```
det=0 unseeded draws ×5: PASS @55556, 55556, 55718, 55718, 55718 (15/15 fence_i runs green;
55556 == the historical good-schedule cycle count; 56536/59983 = +1-2 recovery cycles, P6-then-P3 deferral quantum).
Regressions:
```
RESULT rv64ui-p-fence_i det=0 exit=1 cycles=2077 status=PASS
RESULT rv64ui-p-add     det=0 exit=1 cycles=2414 status=PASS
RESULT rv64ui-p-sw      det=0 exit=1 cycles=2381 status=PASS
RESULT rv64uc-v-rvc     det=0 exit=1 cycles=82294 status=PASS   (same-frontend -v-, guard in isolation)
```
Block tests (imports verified resolving to the fixed copy):
```
pymtl3/o3-block-tests/Fetch/    186 passed
pymtl3/o3-block-tests/FrontEnd/  72 passed
```
Diff hygiene: only `o3/per_thread_fetch_cl.py` differs from canonical (the §B guard +
comments); zero diagnostic residue; canonical untouched; pyisa `out/` and staged
`fu_pool_cl.py` Fix #1 not touched.

## §D Related work: ziccid plan

Distinct bug, no shared root cause. `rv64uziccid-v` is the FUPool signed/unsigned
false-mispredict storm + BPU predict-reachability (per
`2026-09-02-plan-set-ziccid-v-memcmp-bpred.md`); fence_i never enters the
mispredict path (GAP-02 `0x80028d90` here resolved normally via P6). However, BOTH
land in `per_thread_fetch_cl.py` — merge-order flag for the copy branches
(`sa-fencei-v-pymtl3` = Fix#1 + this §B guard only; `sa-ziccid-v-pymtl3` =
bpred/gshare/cpred files): whichever merges second must rebase this single P3 block.
No functional interaction expected (rvc-v on this copy passes without ziccid M1+M2).

## §E ADR-0019 draft (highest existing = 0018; proposed under `docs/superpowers/o3_core/adr/`)

**0019-p3-defer-trap-latency-squash-transient.md** — `## Status: Accepted (2026-09-03)`.
Context: Commit delivers a taken trap as a level-held `trap_pending` (cycle N) plus a
trap-latency squash (cycle N+1). Decision: Fetch Priority 3 defers (does not fire,
does not consume) while `_pending_status==Squashing` ∧ `delayed_commit` — the squash
transient owned by Priority 6 is protected from its own trap notification; mirrors
the 2026-08-14 R1 P3a guard. Consequences: TrapPending may assert ≤2 cycles later;
`delayed_commit` gains a second consumer-protection site; no new interfaces.
Trade-off: schedule-independent but slightly slower trap entry vs. merging
trap_pending+squash into one bus event (rejected: touches commit semantics).

## §F Spec cross-references (correction to the earlier plan's flags)

- `Fetch_Block_Spec.md` §6.3 **line 1206**: `| Any | bc_trap_pending[tid] |
  TrapPending | If not in wait state |` — the spec's P3 row is QUALIFIED "if not
  in wait state", and `Squashing` is a wait state (P5's wait-state list; §6.2).
  **The pre-fix unconditional P3 was the spec deviation; the guard is
  spec-*supported*.** The earlier plan's FLAG "the mechanism violates §2.11
  Priority 3" is inverted.
- §3.8 priority table ("TrapPending | Commit squash | Squashing — New squash
  overrides") + the P3a R1 comment ("Priority 6 fires next cycle and clears
  delayed_commit") describe the same transient-protection doctrine applied here
  from the P3 side.
- §3.9 fault-deferral-on-`delayedCommit` is the stranding amplifier (unchanged).
- §2.6 / ADR-0011 / ADR-0017/0018 (I-Cache linked buffer): **not implicated** —
  see §H. No §2.6 addendum needed for THIS bug.

## §G Flags

- **Trap #13/#19 (schedule nondeterminism): CONFIRMED class, different instance.**
  The flake was never buffer-dispatch order; it is backward-bus phase timing vs the
  FSM transient. Fixed structurally (guard), not by schedule constraints.
- **Diagnostic hygiene:** all env-gated instrumentation (`PYO3_ICDBG`,
  `PYO3_CAUSAL`, TB counters) reverted; copy re-verified diff-clean except §B.
- **Bystander noted, not fixed:** GAP-02 decode-squash `0x80028d90` fires one cycle
  before GAP-01; harmless here (resolved via P6). A future same-cycle
  GAP01+GAP02 collision remains guarded by fetch_cl.py:749-754 (rv64ui-p-jal fix).
- **Commit-side observation for a future grill (NOT in scope):** trap_pending is a
  LEVEL mirror (`commit_cl.py:2242`) re-asserting `set_trap` each cycle until `:815`;
  an edge-pulse notification would shrink the collision window further but was
  explicitly out of the authorized mechanism's bounds.

## §H Supersedes the I-Cache alloc/dispatch plan

`2026-09-03-plan-set-fencei-v-icache-alloc-dispatch.md` (Option B: double-buffer the
I-Cache linked buffer) diagnosed "entries allocated but never dispatched →
`has_pending()` blocks forever". Instrumentation disproved both halves: every entry
is dispatched and answered within ~1 cycle through the entire spin (cnt oscillates
0↔2; the captured `stuckAlloc=2` was an in-flight sample). Option B would not fix
this livelock (it changes no party in the §A chain) and is **superseded by this
plan** for fence_i. Its §2.6 "entries that never receive a response" punted-case
finding remains a valid independent spec gap if a future trace exhibits it.
