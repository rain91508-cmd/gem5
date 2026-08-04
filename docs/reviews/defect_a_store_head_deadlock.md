# DEFECT A — Store ROB-Head Deadlock (rv64ui-p-st_ld / sb / ld_st TIMEOUT)

**Author:** sh-debug2 (routed from team-lead; originally characterized by lb-debug2)
**Date:** 2026-08-02
**Status:** Pre-existing, independent of both merged patches (ablated). Localized to the mem_iq issue/dispatch path of the STD uop. **No code written** (sq_store_cl.py / lsq_parent_cl.py are fenced; this is a localization + ablation handoff).

---

## 0. TL;DR

Three store-heavy tests (`rv64ui-p-st_ld`, `rv64ui-p-sb`, `rv64ui-p-ld_st`) TIMEOUT at 20000 cycles. The ROB head is a **store** that parks in `waiting_data` forever because its **STD uop is never issued** — `lsq_parent_cl.py:execute_store_data` is never called, so `data_valid` is never set and the SQ entry's `data` stays `0x0`. The fault is **not** in `sq_store_cl.py` / `lsq_parent_cl.py` (the data-delivery victim); it is in the **mem_iq issue/dispatch path of the STD uop**, which by design should be always-ready yet never reaches issue.

**Decisive:** the bug reproduces on `sa-shbase-pymtl3` (rename fix ONLY, no iq age-sort). Therefore it is **pre-existing** and **neither lb-debug2's iq sort nor sw-debug2's rename fix causes it**. Both merged patches are cleared of blame for DEFECT A.

---

## 1. Symptom

- Tests: `rv64ui-p-st_ld`, `rv64ui-p-sb`, `rv64ui-p-ld_st`.
- TIMEOUT at `--max-cycles 20000` on `sa-comb-pymtl3` (lb iq sort + sw rename fix), PERM_SEED=0, PYTHONHASHSEED=0, PYMTL3_DETERMINISTIC_SCHED=1.
- Deadlock signature (tail of every log): `REN_UB_STALL` + `DSP_IQ_FULL cluster=2 free=0 slot_cost=1` + `FETCH_DRAIN`. ~100 commits in 20000 cycles → ROB-head block: the head instruction never completes, rename backs up behind it, fetch stops.
- Distinct from DEFECT B (sd failure): DEFECT A hangs far earlier and is a store-head block, not an sd-specific path.

## 2. Mechanism (from lb-debug2's saved logs; /tmp/rv64ui-p-{st_ld,sb,ld_st}_s0.log)

- **st_ld**: last commit seq=632, stuck head seq=633, cls=Sb. seq=633 reaches `fsm='waiting_data'` with `pa=0x80002002`, `data=0x0`. Terminal state — never advances to executed/completed. The data operand WAS available: `[EXE_DBG]` for seq=633 shows `src1=0xffffffffffffffcc` (STD value existed at execute time).
- **sb**: last commit seq=539, stuck head seq=540, cls=Sb. `fsm=idle` only — never even leaves idle. Same cluster, unproven identity (may be one step earlier in the FSM). Treat as same root, not confirmed same bug.
- `VIOLATION` line for store_seq=633 shows `found=False` — the STA half fired (PA computed, violation scan ran) but the data half never arrived.

## 3. Root-Cause Localization (sh-debug2 analysis — read-only; CORRECTED per team-lead)

> **CORRECTION (2026-08-02):** An earlier draft claimed `mem_iq_cl.py:146` means "STD's `all_srcs_ready` stays True by design, so up_process MUST issue it." That was a misreading — line 146 is the *tail of a failure-mode conditional*: "Without this propagation, STD's `pending_src_count` stays 0 and `all_srcs_ready` stays False forever — store hangs." The default is `all_srcs_ready: False` (`mem_iq_cl.py:123`). The corrected analysis below supersedes that claim. The original "all_srcs_ready True by design" assertion and the refutation of lb-debug2's "missed wakeup" hypothesis are **both withdrawn**.

The store decomposes into **STA + STD** (two separate mem_iq entries; dispatch costs 2 slots, `dispatch_cl.py:749-750`).

- `dispatch_cl.py:827-828` calls `lsq_insert_store` to get `sq_idx`; both STA and STD are dispatched into `_iq_parent.mem_iq` (line 745, `_slot_cost=2`). So **the STD uop IS dispatched** — but dispatch only registers the STA as the consumer (it returns only STA's `local_idx`); the STD is *not* woken by a normal register-wakeup path.
- **STD is NOT always-ready.** By default `all_srcs_ready=False` (`mem_iq_cl.py:123`). STD becomes ready **only** when the paired STA propagates a wakeup to it. This is the STA/STD pairing mechanism (ADR 0020 narrowed + ADR 0033 §4 fix, `mem_iq_cl.py:138-148`):
  - The pair is linked at `mem_iq_cl.py:1182/1185` (set by the `@update_ff` once both STA and STD are initialized for the same store req).
  - `paired_idx` is **reset to -1** at init (`mem_iq_cl.py:351`), meaning an entry starts *unpaired*.
  - Propagation fires on the STA→STD path at `mem_iq_cl.py:1243` (increment_src_count), `1342` (decrement / wb_wakeup), `1428` (wb_nack). The STD's `pending_src_count` is incremented/decremented through `paired_idx`; when it reaches 0 and sources are satisfied, `all_srcs_ready` becomes True.
- `mem_iq_cl.py:up_process` (L838-948) issues the oldest `all_srcs_ready` entry each cycle (`cfg_issue_width=1`). An STD whose `all_srcs_ready` is still False is **correctly not issued** — it is waiting on the STA's propagation.

**Symptom, restated:** lb-debug2's trace shows `execute_store_data` is never called and `data_valid` is never set for the stuck store. Under the pairing model this is the *expected* symptom when the STA→STD wakeup never arrives: the STD stays `all_srcs_ready=False` forever and is never issued, so the SQ entry keeps its init `data=0x0` even though the value existed in the pipeline (EXE_DBG `src1=0xffffffffffffffcc`). The `data=0x0` vs `src1` mismatch is *not* a contradiction — the STD that would deliver it never issues.

**PRIME SUSPECT — paired_idx establishment/propagation (not an issue-path omission):**
1. Whether the STA/STD pair is linked at all (L1182/1185) for this store, or `paired_idx` stays `-1`.
2. Whether a squash or realloc resets `paired_idx` to `-1` (`mem_iq_cl.py:351`) while the pair is still live, orphaning the STD.
3. Whether the propagation at L1243/1342/1428 actually fires for this uop (valid-check on the paired entry, etc.).

This is still in `mem_iq_cl.py`, so the ownership call ("not the fenced sq_store_cl.py / lsq_parent_cl.py") survives — but the mechanism is **pairing/wakeup propagation**, not an issue-path omission. The fix lives in `mem_iq_cl.py` (paired_idx link + propagation), not in the LSQ files.

**lb-debug2's "missed wakeup" hypothesis (b) is RESTORED to the table.** It was previously refuted on the false premise that "STD has no source deps to wake." STD *does* have a wakeup path — the propagated one from its paired STA. A missed/mis-paired STA→STD wakeup is now the LEADING hypothesis, consistent with the documented failure mode at `mem_iq_cl.py:145-147`.

## 4. Ablation — DEFECT A is PRE-EXISTING (the decisive evidence)

Ran the same three tests on `sa-shbase-pymtl3` (rename fix ONLY; **no** lb iq age-sort — `iq_cl.py` has no insertion sort at L904, unlike sa-comb/sa-lb):

```
rv64ui-p-st_ld  sa-shbase  -> TIMEOUT (20000 cycles)
rv64ui-p-sb     sa-shbase  -> TIMEOUT (20000 cycles)
rv64ui-p-ld_st  sa-shbase  -> TIMEOUT (20000 cycles)
```

Identical deadlock signature (`REN_UB_STALL` + `DSP_IQ_FULL cluster=2 free=0 slot_cost=1`). **Conclusion: DEFECT A reproduces without either merged patch. It is pre-existing in the baseline.** This clears:
- lb-debug2's iq age-sort (absent in sa-shbase, bug still fires),
- sw-debug2's rename fix (present in sa-shbase, not the trigger).

The merged patches are not the cause and not a fix.

## 5. Caveats (on the record)

- **Single seed (PERM_SEED=0).** Given how schedule-sensitive DEFECT B (sd) turned out (seed 0 FAIL, seeds 1-3 TIMEOUT), do not assume seed-0 behaviour generalises. Multi-seed confirmation is still needed before declaring the boundary.
- The base log has no `CMT_COMMIT`/`VIOLATION`/`FWD_SCAN` tags (those are lb-debug2's `BGE_DEBUG` instrumentation, present only in sa-comb-pymtl3), so the exact stuck-head seq on the base was not re-extracted; the deadlock signature + timing (~100 commits) match lb-debug2's characterization closely enough to treat as the same hang.
- `free_list_cl.py:363/436` `traceback.print_stack()` output in the logs is pre-existing debug instrumentation, identical in canonical, confirmed not an exception — separate cleanup ticket (team-lead agreed).

## 6. Files & Ownership

- **Fenced (not edited by me or lb-debug2):** `sq_store_cl.py`, `lsq_parent_cl.py` — these are the downstream victim, not the root cause.
- **Root-cause location:** `mem_iq_cl.py` (`up_process` issue selection / entry validity) and/or `dispatch_cl.py` (STA+STD insertion into mem_iq). **Next owner should investigate why an always-ready STD entry is not issued.**
- **Ablation baseline used:** `sa-shbase-pymtl3` (rename-only). `sa-comb-pymtl3` (rename + iq sort) is where lb-debug2 first saw it.
- **No code written.** Documentation handoff only.

## 7. Citation Index

| Claim | Location |
|-------|----------|
| STD `all_srcs_ready` defaults False; pair-propagation failure hangs store | `mem_iq_cl.py:123,138-148` (L145-147 is a FAILURE-MODE clause, not a guarantee) |
| paired_idx linked at dispatch @update_ff | `mem_iq_cl.py:1182/1185` |
| paired_idx reset to -1 at init | `mem_iq_cl.py:351` |
| STA→STD propagation (increment/decrement/wb_nack) | `mem_iq_cl.py:1243,1342,1428` |
| up_process issue selection (issues only all_srcs_ready) | `mem_iq_cl.py:838-948` (L940) |
| Dispatch inserts STA+STD, cost 2, into mem_iq; only STA registered as consumer | `dispatch_cl.py:745,749-750,827-828` |
| lsq_insert_store constraint vs up_process | `dispatch_cl.py:1154-1155` |
| STD routed to LSQ execute_store_data | `read_operand_mem_cl.py` (execute_store_data CallerIfcCL) |
| waiting_data->executed gated on data_valid | `lsq_parent_cl.py:1062-1095` (data_valid never set) |
| Ablation baseline (no iq sort) | `sa-shbase-pymtl3` (iq_cl.py:904 absent) |
