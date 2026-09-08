# ADR 0014: BTB-Miss Allocates No Hist — Gem5-Decoupled-Aligned for All cPred

**Status: Accepted (2026-08-17)**

**Context:** The CL model's decode-time BTB-miss placeholder + the ADR-0013 taken-only
GHR exposed a gshare checkpoint SRAM leak (`StorageManager: no free entries, depth=64`)
on `rv64uf-v-fadd`. Root cause: `_predict` calls `cpred_lookup_req` on **every** predict,
and gshare/TAGE allocate a checkpoint for **every** lookup — including for a **BTB-miss
line**. That predict-time checkpoint has no owner (the placeholder carries `condBbIdx=-1`),
so the commit walk's head-aligned release never frees it → orphaned checkpoints → exhaustion.

**Decision:** The CL model allocates a cPred (gshare/TAGE) checkpoint **only for a BTB
hit**. For a BTB miss, the lookup returns `cond_taken=False`, `cond_bb_idx=-1`, and **no
checkpoint is consumed**.

Rationale — this is exactly gem5's **decoupled** front-end behavior (the CL model is
decoupled-only; do NOT confuse it with gem5's coupled mode, where `bpred_unit.cc` looks
up every conditional branch regardless of BTB). In the decoupled front-end,
`BAC::generateFetchTargets` only calls `predict` when `branch_found = BTBValid`
(bac.cc:644); a BTB-miss branch is never looked up, so no `BranchInfo`/history/checkpoint
is allocated. The decode-time placeholder then stores nothing (`BranchInfo` default) and
is trained via the standard squash/commit path.

**Consequences / completed coherent scheme (per the 5-question analysis):**
1. **BTB hit → allocate** a gshare/TAGE checkpoint (GHR snapshot) on the real branch;
   the taken-only GHR pushes the bit only when taken.
2. **BTB miss → no checkpoint** at predict (`cond_bb_idx=-1`); no orphan possible.
3. **Placeholder** stores nothing (`condBbIdx=-1`, no clone — ADR 0013 §6 superseded), no
   fetch-time redirect (matches gem5 decoupled).
4. **Taken placeholder**: not-taken fetch → decode/commit corrective squash (type=1) +
   resteer to target → squashed cPred train (fixes GHR, learns the taken direction via the
   §3.5.3 amendment) → commit trains tables → BTB populated.
5. **GHR restore/train**: from the branch's **own** checkpoint (`entry.ghr`); for a
   placeholder (`condBbIdx=-1`) from the **current running GHR** (== the pre-branch GHR
   under taken-only). Exactly gem5's FDP taken-only semantics.

Implementation (amended 2026-08-17 — the "no middle-list insert" guidance was
**disproven**): the earlier claim "no middle-list insert, head-aligned, fixes the leak" was
wrong — a **sparse** scheme (hist slot without a checkpoint slot) makes `_bulk_squash_to`
(skipped for `condBbIdx=-1`) leak the younger checkpoints. The verified fix is the
**both-lists mid-insert**: mid-insert BOTH the placeholder's hist entry AND a cpred
checkpoint at the SAME program position (copying the previous checkpoint's GHR as the
position-slot value) so the hist↔checkpoint lists stay **strictly 1:1 in program order**
even with a middle element. This gives `_bulk_squash_to` a valid anchor (frees younger
checkpoints), lets the commit walk release the placeholder's checkpoint in order, and
matches gem5's mid-positioned `BranchInfo` with its pre-branch snapshot. For **all cpred
predictors (gshare + TAGE)**. Uses the existing `insert_after`/`squash_to`/`release_head`
primitives with both lists kept in lockstep.

**Related:** ADR 0013 (taken-only FDP GHR), ADR 0002 (placeholder), BPredUnit §3.1/§3.2/
§3.4/§3.6, Frontend §4.3, gem5 `bac.cc`/`tage_base.cc` (decoupled reference).

**Scheme clarification (2026-08-17, user):** the target placeholder scheme's PRE-ASSUMPTIONS
are: when a placeholder is allocated, (1) its `condBbIdx` IS populated into the hist (NOT -1),
(2) its checkpoint CLONES the previous checkpoint's GHR (BHR), and (3) the placeholder is then
processed EXACTLY like a normal BTB-hit branch for both squash and commit. Under these
pre-assumptions the scheme is coherent — the placeholder is a checkpoint-owning hist entry like
any other, so `_bulk_squash_to` (condBbIdx>=0) truncates younger + the commit walk releases it.
The genuine residual issues (independent of the -1 assumption) are: the NoBranch predict-time
hist entry (which may still be checkpoint-less on a BTB miss) and placeholder REUSE rank
stability. Re-analyze under the CORRECT pre-assumptions.

**DEFINITIVE ROOT-CAUSE (2026-08-18): BTB-target corruption via bb_idx=0 collision (NOT
rename-map loss, NOT PC/CSR truncation).** The memcmp loop's `beq` (0x2138) gets its BTB
target poisoned `0x2124→0x2160` because its FTQ range [0x2124,0x2144] is a NO-BRANCH FT
(bb_idx=0 default) — every branch inside inherits `fd_inst_bb_idx=0`. A decode-time Case-2
corrective squash on `jal 0x214c` targets the SHARED bb=0 history entry (the `beq`'s),
overwriting its target to 0x2160 → BTB trains `0x2138→0x2160` → fetch emits six 0x2124 per
cycle → addi a1 (x11) lags a5 by 5 → memcmp misalignment → exit 0x41. The rename-map/ROB
checkpoint restore is CORRECT (ADR 0005, not implicated). **Fix (one of): (a) give a
no-branch-FT branch a real history slot before the corrective squash (allocate a fresh
placeholder with the branch's actual pc/target; never target the shared bb=0); (b) key the
corrective squash by branch PC (`entry["pc"] == req.bpu_squash_pc`) not bb_idx.**
**SPEC-GAP: neither ADR 0013/0014 specifies what bb_idx a decode-time corrective squash
should target in a no-branch FT (bb_idx=0) — the current code aliases every such branch to
the same history slot. Needs an ADR addendum.**
**RESOLVED (2026-08-26): ADR-0015 addendum 2026-08-26 — no-branch FT inherits the previous
FT's bb_idx (not 0). Each FT gets its own anchor row naturally by inheriting from its
predecessor, so no two FTs share bb_idx and no aliasing occurs. The bb_idx=0 default is
replaced by a live inheritance from the FTQ head.**

**ADDENDUM (2026-09-07, Problem B / mechanism M-A): a REJECTED predict never produces an
anchor-0 FT.** This ADR's rule — BAC calls `predict` only on a BTB hit (or an FT-exit
branch) — has a corollary the specs did not state: on a BTB hit whose `predict` is
**rejected** (no free `hist_buf` row / no free checkpoint SM row / BPU pipe occupied), BAC
must **stall** — emit no FTQ entry for that branch, leave `bacPC` unchanged, and retry the
same PC next cycle. It must not emit a fall-through FT carrying a placeholder anchor.
Inheriting a live anchor (ADR-0015) does not rescue that case either: the branch FT would
still be an entry whose anchor is another branch's row, so its corrective squash would
alias — precisely the failure mode this ADR already rules out for no-branch FTs — and the
squash-to-a-row-that-is-not-its-own silent no-op drops the release+train+install that would
have drained the pool, making the rejection self-sustaining (the `rv64ud-v-fmadd`
hist-pool deadlock, ~46-50 cycles/iteration). Codified in BPredUnit Block Spec §1.1
(rejected-predict protocol) / §3.1 Phase 0 / §6.1 and BAC Block Spec §3.3 / §3.4. gem5
reference: the decoupled BAC treats the BPU as a stall source — `BAC::checkStall()` blocks
on `stalls[tid].bpu`, `BAC::checkSignalsAndUpdate()` then parks the thread in `Blocked`, and
`BAC::tick()` generates targets only `if (bacStatus[tid] == Running)` (`bac.cc`), so a BPU
that cannot take a request throttles fetch instead of fabricating a target.
**GEM5-VERIFIED (2026-08-18): proposal (a) is gem5-aligned; the CL's bb_idx=0 default is a
CL-only deviation.** gem5's no-branch FT carries NO history anchor (`bpuHistory=nullptr`);
the bb_idx-analog is the PER-BRANCH `PredictorHistory` (fresh per branch, unique, never
shared index 0). `updatePreDecode` gives a discovered no-history branch its OWN fresh
`PredictorHistory` (own pc/seqNum/bpHistory), and the decode corrective squash targets THAT
entry (by seqNum), never an alias — correcting the jal can never touch the beq's target.
**Exact CL fix (gem5-faithful):** the CL's `updatePreDecode` Case 4/5 already calls
`_do_predict_for_predecode` but DISCARDS the response `bpu_predict_bb_idx`, so the branch's
own history slot is never anchored → decode squash targets the shared bb=0. **Fix: propagate
the fresh prediction's `bpu_predict_bb_idx` so Decode's corrective squash targets the
branch's OWN entry (route the no-history corrective squash through the existing Case-4
per-branch-slot discipline).** Proposal (b) (PC-key) is only a CL hardening, not the primary
gem5 mechanism.
**GUARDRAIL (2026-08-18, user-verified): only CONDITIONAL branches have a cpred `condBbIdx`
checkpoint.** `cond_bb_idx` is set only when `branch_detected` (btb_hit) via `cpred_lookup_req`
(bpred_unit_cl.py:843-845). Unconditional/indirect/return branches (`is_uncond=True`) are
pred-taken but use the hist/RAS/iPred/resteer path — they have NO cpred index. So the
proposal-(a) propagation into `dec_bpu_bb_idx` must be gated: wire the per-branch `bb_idx`
into the decode corrective squash ONLY for a conditional branch that has a cpred `condBbIdx`;
other branch types (hist-only or resteer) must NOT be forced a cpred index.
**PLAN-GAP (2026-08-18): the proposal-(a) carrier is DEAD CODE + the poisoner is DirectUncond.**
(1) `_do_predict_for_predecode`/`_update_pre_decode` are called ONLY by BAC block tests, never
by the composed CPU — the live per-branch bb_idx is established in
`BAC._generate_fetch_targets` (bac_cl.py:786/817), so propagating through the predecode path
changes nothing on the fadd path. (2) The actual overwriting decode corrective squash is on
the **`jal 0x214c` (DirectUncond)**: `[DEC_SQ] pc=0x214c bb=0 uncond=True cond=5 corr=0x2160` —
the poison overwrites the `beq`'s placeholder entry (bb=0). Per the guardrail, an unconditional
branch correctly has NO cpred index to propagate. **The real missing link: a DirectUncond branch
inside a no-branch FT also shares bb=0, and its type-1 squash overwrites a conditional branch's
placeholder. Needs fresh design direction (what bb_idx a DirectUncond corrective squash targets
in a no-branch FT).**
**USER CONJECTURE (2026-08-18) — multi-cycle program-order fetch processing of a
multi-placeholder/uncond-resteer FT:** the fetch module processes the FT's BTB-miss branches in
program order, ONE per cycle (multi-cycle). The `beq` placeholder is allocated first; the saved
indices are updated to the placeholder's new allocated ones (committed to state next cycle). Part
of the fetch bundle (the `beq` + instructions before it) passes to the next stage. Next cycle, the
fetch processes the next BTB-miss branch (the `j`), restores the `j`'s corrected target using the
correct bb_idx set from the earlier placeholder allocation → each BTB-miss branch gets its OWN
slot, no aliasing. **Verifying whether this multi-cycle scheme works (each branch a distinct
bb_idx, no type-1-squash aliasing).**

**CORRECTED ROOT-CAUSE (2026-08-17, fresh-master test):** the 3-fix scheme
(one-entry-per-branch, real clone, reuse re-anchor) was implemented + validated on a FRESH
master copy (217 block tests, si-p-dirty PASS, no regressions). **But fadd's 0x41 on clean
master is NOT the checkpoint leak** (no `no free entries` on master) — it is a **return-from-
trap PC-truncation** (`0x80002a00` → `0x00002a00` in the BAC fetch-target redirect after the
`csrwi mnstatus` illegal-instruction trap + return; `sepc`/`mepc` high bits lost → Sv39
instruction-page-fault loop). The checkpoint leak chased over many rounds was an artifact of
the accumulated taken-only/both-lists patchwork in the old copy, NOT the master failure. The
fadd/rvc 0x41 needs its own diagnosis of the `sepc/mepc → BAC redirect` value path (front-end
PC/CSR corruption), separate from the placeholder scheme.

**Plan-gap note (2026-08-17):** the both-lists mid-insert was implemented faithfully
(`condBbIdx >= 0` mid-inserted checkpoint + hist in lockstep) and passes block tests, but
(a) does NOT fully fix `rv64uf-v-fadd` — a residual commit-walk `release_head` desync:
a non-clone checkpoint holds the chkpt-list head blocking the mid-inserted clones behind
it, so `release_head` pops the wrong checkpoint and orphans the true clone owners; and
(b) REGRESSES `rv64si-p-dirty` (hang at 60000 cyc — the clone-enable's per-placeholder
release_head/chkpt_squash_to livelocks it). The mechanism is necessary-but-insufficient;
the deeper `release_head`-alignment + the si-dirty livelock need a separate design pass.
Escalated to the grill gate.
