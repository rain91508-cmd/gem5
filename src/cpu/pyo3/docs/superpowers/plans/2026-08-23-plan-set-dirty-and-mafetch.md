# Plan-set 2026-08-23 — rv64si-p-dirty (exit=9) + rv64mi-p-ma_fetch (TIMEOUT)

> **Status:** RE-GRILL REQUIRED (2026-08-23) — both problems advanced past
> their first grill; each now has ONE open mechanism decision. See
> "Grill gate — open decisions" at the bottom.
> **dirty progress:** Option B implemented in copy `sa-dirty-store-fwd-pymtl3`
> (dispatch_cl.py wires is_fence_store=True for FENCE/FENCE.TSO/SFENCE.VMA; the
> pre-existing `_is_store_barred()` gate at lsq_parent_cl.py:1675 then blocks a
> younger store's DTLB translation until the fence drain). dirty PASSES (exit=1
> @1540c, 40/40 perms) BUT REGRESSES rv64si-p-icache-alias MOU
> (exit=11 @1871c vs canonical PASS @1786c). Re-analysis: the I-fetch walker
> (`_sv39_walk_fetch`) reads the PTE straight from the TB, ungated — Option B
> delays the remap store's writeback (1485→1532) past the TESTNUM-5 I-fetch of
> VA 0, which reads the stale PTE → exit=11. SAME committed-store-invisibility
> class as dirty, on the I-side. REVISION (D2, in-spec, same mechanism refined):
> keep Option B and order the I-fetch walker's PTE read behind the same store
> drain. OPEN: the D2 implementation choice (see grill).
>
> **ma_fetch progress:** re-analysis + reconciliation complete. The ROB squash
> range IS wired, but its floor is anchored at the redirect (commit_cl.py:766-772
> sq_seqnum=rob_head_seqnum-1=1033) AND the 24 zombies are already `issued=True`
> so a floor change alone can't reach them (the IQ lazy-squash skips issued
> entries; the sole dealloc is fu_real_complete). Root: the wrong-path 2-mod-4
> stream, decoded as legal RVC while committed misa.C was 1, was issued then
> dropped in ReadOperand's in-transit buffer by ic_squash BEFORE FUPool computed
> — no FUPool bundle, so fu_real_complete never fires. An env-gated C2b
> prototype that fires fu_real_complete at the ReadOperand direct_complete site
> (completion-guarantee) is EMPIRICALLY VALIDATED: ma_fetch PASS, no
> jalr/bne/bge/add/lui/fcvt regression, IQ block tests unchanged (119-fail/13-
> pass, pre-existing identical on canonical), breakpoint pre-existing unrelated.
> OPEN: Route A (completion-guarantee) vs Route B (issued-entry invalidation —
> user's literal model) (see grill).
>
> Analyzer copies: `sa-dirty-store-fwd-pymtl3`, `sa-ma-fetch-timeout-pymtl3`
> (canonical `pymtl3/` untouched; diagnostics env-gated in copies only).

---

## Cross-fix conflict section

The two problems touch DISJOINT subsystem surfaces — no file/function overlap:

- **dirty** → LSQParentCL / CommitCL / DispatchCL / TB walker (memory-ordering
  at the core↔TB boundary).
- **ma_fetch** → IQ cluster(s) + FUPool + IEW (in-core speculative-issue
  reclamation).

They can be implemented in parallel (no merge serialization required). Both
are memory/issue-ordering. Regression overlap: `rv64mi-p-*` + `rv64si-p-*`
covers both targets, so a final combined sweep validates independently.

---

## Problem 1 — rv64si-p-dirty exit=9 (TESTNUM 4)

**Analyzer:** `sa-dirty-store-fwd-pymtl3` (root cause + plan revalidation).

### 1. Root cause

The second PTE store's DTLB translation is not ordered behind the
`sfence.vma`: `sfence.vma` is dispatched as a plain non-spec instruction and
**never allocates an SQ `is_fence_store` entry**, so the ADR-0029
store-barrier predicate `_is_store_barred()` is dead code in the integrated
pipeline. The younger store's PTE walk (reads the PTE straight out of TB
memory) is gated by nothing, runs ~15 cycles before the older PTE store's
data reaches the TB, reads the stale PTE, fails to take the expected fault →
exit=9 (TESTNUM 4).

### 2. Evidence (exact cycles)

```
[WALK1]  cyc=1271 1st PTE store translates, reads old PTE 0x200000df
[WALK2]  cyc=1273 2nd PTE store translates, reads STALE pte 0x200000df
[PROBE]  cyc=1273 TB probe pending=[]   # 1st store NOT in TB store-buffer
[FENCE]  cyc=1287 sfence.vma released (iew_has_stores=False)
[TB_ST]  cyc=1288 1st PTE store reaches TB (0x200004df) — 15 cyc AFTER 2nd walk
```

Gold trace (`spike-traces/rv64si-p-dirty.trace` L404-405): Spike traps the 2nd
store (store_page_fault @0x80000250 → handler, gp=4) → CL does not. **This
FAIL is deterministic** (fails at det=1 seed=42 AND natural hashseeds 1/2/3) —
NOT the schedule-flake the 08-14 plan assumed.

### 3. Affected blocks/functions

- **LSQParentCL** `up_process` execute_store loop (`lsq_parent_cl.py:1633-1676`):
  DTLB translation request for a store is NOT gated by `_is_store_barred()`.
- **CommitCL** fence release via `iew_has_stores` (`commit_cl.py:1283-1286`):
  gates fence's own retirement only, NOT younger stores' translation ordering.
- **DispatchCL** `up_process` (`dispatch_cl.py:948-988`): never forwards
  `is_fence_store=True` → SQ entry never becomes an ADR-0029 fence-store →
  `_is_store_barred` dead.
- **TB walker** `_dcache_fwd_probe`/`_sv39_walk`: probe only forwards stores
  already in the TB D-Cache buffer; cannot see a core-committed-but-not-yet-
  written-back store.

### 4. Proposed mechanism (revalidated vs the 08-14 3-round plan)

**Invariant to restore:** a store program-order *after* an `sfence.vma` must
not complete its page-table translation (implicit PTE read) until all stores
*before* the fence are visible to the walker — the RISC-V sfence.vma
serialization guarantee.

**Revalidation of the prior 3-round plan (2026-08-14):**
- **(a) TB-side store-forwarding probe — STALE / INSUFFICIENT alone.** Fixes
  only the "store-in-TB-store-buffer" sub-case; HERE the PTE store is still
  inside the *core's* SQ at walk time (`pending=[]`, cyc=1273) — the probe
  never sees it. Remains useful for a sub-case, does not close this bug.
- **(b) TB responder rdy-guard + trap-first — VALID, ORTHOGONAL, LANDED.**
  Addresses the elevated-TIMEOUT (trap-squash vs fetch free-run), not this FAIL.
  Already in canonical (`d4da141e78`/`43c05331c1`, ADR 0040/0039).
- **(c) DTLBProbeCL single-slot fault-priority defer — VALID, ORTHOGONAL,
  LANDED.** Fixes data-loss→livelock, not this FAIL. Already in canonical.

**CURRENT MINIMAL mechanism (HARD DECISION — see §6), either of:**

- **Option A — walker reads through the core's committed-store inventory:**
  the TB walker's PTE read must observe every store that ROB-retired
  (`commit_stores`, `canWB=True`) but is not yet written back. Enlarge the
  store-forwarding probe to read SQ entries (`canWB=True && !committed`), not
  just the TB `_dcache_store_pending`. (Mildly HW-unfriendly: wide CAM.)
- **Option B — wire the ADR-0029 fence entry end-to-end:** dispatch passes
  `is_fence_store=True` for `sfence.vma`/`fence`; `_is_store_barred()` then
  gates the younger store's DTLB translation until the fence entry completes
  *after* the SQ drain. Move the `_is_store_barred` gate to cover the DTLB
  translation request (not just data writeback). **Classic TSO store-buffer
  drain; HW-clean.**

### 5. Repro + validation

**Repro (deterministic FAIL):**
```bash
cd /home/chenpeng/gem5
PYTHONHASHSEED=1 PYMTL3_DETERMINISTIC_SCHED=1 \
  venv/bin/python3 src/cpu/pyo3/tools/sched_bisect/pyo3_run_one.py rv64si-p-dirty --max-cycles 40000
# → exit=9 cycles=1458 FAIL (TESTNUM 4)
```

**Validation:** target `rv64si-p-dirty` PASS at det=1 seed=42 + natural
hashseed 1; sweep `PYMTL3_SCHED_PERM_SEED` 0–39 + hashseeds 1..5. Regression:
`rv64si-p-icache-alias`, `rv64si-p-csr`, `rv64mi-p-csr`, `rv64ssvnapot-p-napot`,
`rv64mzicbo-p-zero`, `rv64ud-p-fcvt`, `rv64ui-p-add`, `rv64mi-p-illegal`
(ADR 0040 — must not regress). Block tests: LSQParent (fence-entry /
`_is_store_barred`), SQStore, DTLBProbe, Testbench.

### 6. Spec/ADR ref + flags

- **Ref:** Commit_Block_Spec §3.9, LSQ_Block_Spec §1.4, ADR 0029 (fence via
  LSQ entries), ADR 0039 (MMU outside core, "committed memory + store-buffer
  forwarding probe"), DTLBProbeCL_SubBlock_Spec.
- **FLAG — SPEC-GAP (report UP):** ADR 0039 states the walker reads "committed
  memory + store-buffer forwarding probe, so committed stores are visible
  without a sync." **False for a store that has ROB-retired but is still inside
  the core's SQ** — invisible to BOTH TB `mem_read` and the TB store-buffer
  probe. Spec does not define the core↔TB "committed-but-not-written-back"
  visibility boundary, nor that the fence must gate younger stores' translations.
  **Route through grill.**
- **FLAG — HARD DECISION:** Option A vs Option B (different mechanisms, same
  invariant). Recommend **Option B** (classic TSO drain, HW-clean, matches ADR
  0029 intent). Option A matches the pure MMU-outside-core read but is a wide CAM.

---

## Problem 2 — rv64mi-p-ma_fetch TIMEOUT (pre-existing P3b)

**Analyzer:** `sa-ma-fetch-timeout-pymtl3` (root cause + determinism check).

### 1. Root cause

The 24-entry Int IQ deadlocks with permanently-launched **zombie entries**
(`valid=True, issued=True`, PCs 0x276/0x27a/0x27e/... every 4 bytes from a
2-mod-4 base), speculatively fetched/decode/dispatched/issued while `misa.C`
was still 1 (before `csrci misa,4` at 0x24c committed). They are never
deallocated because **seqnum-based lazy squash cannot reach wrong-path
instructions whose seqnum lies below the faulting branch's boundary**. The
misaligned-fetch trap fires correctly and the handler runs, but the correct
ROB-head instruction (0x80000280, `li gp,8`, seq 1071) is blocked behind a
100%-full Int IQ → **hard deadlock** (trap correct; fetch fine; not a livelock).

### 2. Evidence

Deterministic: 123 instructions commit then stall, last committed PC
**0x8000027c** (seq 1054, `csrsi misa,4`). Identical 123 across det=1 and
seeds 4,9.

```
[ZOMBIE] IntIQ issued-zombies=24
  idx=0 seq=988 pc=0x80000276 issued=True ... idx=23 seq=1022 pc=0x800002ae issued=True
[INTIQ_RTC] last fu_real_complete seq=1054   # after this, NO further dealloc
[FUPOOL_IC_SQUASH] completions stop at seq=953
[IEW_UP_CONTROL] squash_seqnum(boundary)=1004 then 1033 (trap on j 0x276)
```

Gold (`spike-traces/rv64mi-p-ma_fetch.trace`): at 0x270
`trap_instruction_address_misaligned, epc 0x80000270, tval 0x80000276` →
handler → PASS (`tohost=1`). So CL **should** pass; it hangs instead.
Determinism: schedule-independent structural deadlock — NO missing M<U/U<U
constraint (not Trap #13).

### 3. Affected blocks/functions

- **int_iq_cl.py** (+ mem/float/branch/vector IQ): `_squash_method` no-op;
  `up_process` skips `issued=True` entries; dealloc only at `fu_real_complete`
  → issued entry whose `fu_real_complete` never fires = permanent leak.
- **fu_pool_cl.py**: `_ic_squash_method` marks/squashes only `b.seqnum >` / `==`
  boundary; ignores wrong-path bundles with seqnum below the fault boundary.
- **iew_cl.py**: `up_control` computes `max_sn` only from IQ entries with
  `seqnum > boundary`; never includes sub-boundary wrong-path issued set.
- **per_thread_fetch_cl.py**: IALIGN/misa.C check is correct per GRILL DECISION 3
  (Fetch_Block_Spec §2.5); when misa.C=1 the same 2-mod-4 PC decodes as legal RVC
  and dispatches — the exact race the spec itself flags.

### 4. Proposed mechanism (HARD DECISION — see §6)

**Invariant restored:** every IQ entry that is launched-from-issue but never
delivered an architectural result must be reclaimed on squash regardless of
whether its seqnum is above or below the redirect boundary.

Lazy squash ties reclaimability to `seqnum > boundary` (ADR 0033/0034), which
cannot cover wrong-path entries with seqnum ≤ boundary. Two candidate mechanisms:

- **Option 1 — boundary FLOOR:** when the trap/mispredict boundary's
  `max_seqnum` is computed, also sweep `issued` entries and apply a
  **minimum-boundary floor** so the squash range becomes
  `(committed_seqnum, max_seqnum]` rather than `(boundary, max_seqnum]`,
  capturing wrong-path-below-boundary entries. Local to IQ/FUPool, single
  schedulable sweep, verilog-friendly. **RECOMMENDED** (keeps mechanism local;
  avoids touching commit; bound single-cycle sweep of existing arrays).
- **Option 2 — FUPool completion guarantee:** FUPool flushes ALL in-flight
  bundles from the redirected path (including sub-boundary wrong-path) to
  `fu_real_complete` fast-path dealloc on the redirect. Slightly more invasive
  (FUPool-wide), no known HW blocker.

### 5. Repro + validation

**Repro (deterministic hang):**
```bash
cd /home/chenpeng/gem5
PYTHONHASHSEED=1 PYMTL3_DETERMINISTIC_SCHED=1 \
  PYO3_PYMTL3_COPY=/home/chenpeng/gem5/src/cpu/pyo3/sa-ma-fetch-timeout-pymtl3 \
  venv/bin/python3 src/cpu/pyo3/tools/diag/commit_log.py --test rv64mi-p-ma_fetch --max-cycles 60000
# → hangs at 123 commits / last committed 0x8000027c
```

**Validation:** target `rv64mi-p-ma_fetch` PASS (Spike gold → tohost=1). Full
`rv64mi-p-*` (16/17 → 17/17) + `rv64si-p-*`; regression `rv64ui-p-jalr/bge/add`;
IQ/FUPool block tests (`o3-block-tests/IQ*`, `o3-block-tests/FUPool/*`); sweep
`PYMTL3_SCHED_PERM_SEED=0..9` to confirm no schedule regression.

### 6. Spec/ADR ref + flags

- **Ref:** Fetch_Block_Spec §2.5 (GRILL DECISION 3 — the IALIGN/misa.C race the
  spec documents), FUPool_Block_Spec squash_match/squash(seqNum), IQ_Block_Spec
  lifecycle. ADR 0033 (IQ lifecycle, Draft), ADR 0034 (SRE lazy squash,
  boundary-relative — structural root), ADR 0040 (CSR SFU/trap path, Accepted —
  the trap-timing change that exposed this; confirmed correct).
- **FLAG — SPEC-GAP (report UP):** ADR 0033/0034 define lazy-squash
  reclaimability purely by `seqnum > boundary` with NO provision for
  wrong-path-issued entries whose seqnum ≤ the redirect boundary (exactly the
  misa.C IALIGN race). Specs silent; a code-only patch guessing a boundary
  floor would contradict the documented design. **Route through grill.**
- **FLAG — HARD DECISION:** Option 1 (floor-inclusive squash range) vs
  Option 2 (FUPool completion guarantee). Recommend **Option 1** (local,
  HW-clean, single sweep).
- **FLAG — HW-unfriendly:** none in either candidate.

---

## Grill gate — decisions reached + OPEN item

1. **dirty mechanism:** **Option B (wire ADR-0029 fence entry + gate store DTLB
   translation) APPROVED** → implemented → dirty PASS but REGRESSED
   rv64si-p-icache-alias (exit=11) via the ungated I-fetch walker → RE-GRILL on
   the I-side revision → **user directed a better approach: SQUASH the younger
   instructions at fence.vma retirement** (after the store drain), so the
   following re-fetch/re-translate sees the new PTE — reuses the normal
   redirect-squash instead of ordering the I-walker. This is a NEW mechanism
   (different invariant/structure vs the ordering gates). **OPEN: dispatch a
   dirty analyzer to refine + validate the fence.vma-squash mechanism** against
   both dirty AND icache-alias (and confirm whether it SUPERSEDES or augments
   the Option-B dispatch/SQ-entry change), then implement.
2. **ma_fetch mechanism:** **Route A — completion-guarantee APPROVED** (fire
   fu_real_complete at the ReadOperand direct_complete site for issued entries
   dropped by ic_squash; empirically validated, no regression). Ready for the
   ma_fetch implementer. Spec-gap resolution: add the completion rule via a
   spec/ADR amendment. (Route B issued-entry invalidation and Route C FUPool
   flush were alternatives; Route A chosen.)
