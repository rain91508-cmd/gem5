# BPredUnit-CL_v2 (Branch Predictor Unit — window BTB, BB-row history, combined-FT prediction) — Block Specification

> **Implements:** [ADR-0047](../superpowers/o3_core/adr/0047-ft-window-btb-combined-ft-prediction.md) (+ V2 amendment). **Replaces:** [BPredUnit_Block_Spec.md](BPredUnit_Block_Spec.md); **no v1 back-compat required.**
> **Parent:** [Frontend_Block_Spec.md](Frontend_Block_Spec.md) · **Companion:** [BAC_CL_v2_Block_Spec.md](BAC_CL_v2_Block_Spec.md)
> Self-contained: every rule needed to implement this block is stated here.
> Sub-blocks specified in this document: **BTB_v2** (§3.6), **cPred_v2**
> (gshare/bimodal, §1.6.2), and **cPred-L2 TAGE_v2** (§1.6.2a, phase 2B).
> RAS/iPred interfaces unchanged (§1.6.3/§1.6.4) and restated here in full.

**Model files:** `o3/bpred_unit_v2_cl.py`, `o3/btb_v2_cl.py`,
`o3/gshare_v2_cl.py`, `o3/bimodal_v2_cl.py`, and `o3/tage_v2_cl.py` (phase 2B);
types `o3/interfaces/bpu_predict_ifc_v2.py`, `bpu_btb_ifc_v2.py`,
`bpu_cpred_ifc_v2.py`.

## 0. Semantics and invariants (normative)

Concepts (FT / terminal / member / leading member / ending FT / BB / BB row /
H₀ / k_cnt / ft_wbase / ft_bitmap): BAC v2 spec §0 —
identical definitions (k_cnt is *derived*, not carried); that
table is part of this spec by inclusion.

- **alloc_new_bb (ANB)** — per-tid bit; the entire row-allocation policy.
  Set by: reset seed, an ending-FT `predict_ft` (§3.1-6), or any corrective
  squash (§3.4-4). Consumed by the next `predict_ft` entry when pools cover:
  allocate {hist row + cPred ckpt} with the ckpt storing the **live GHR read
  that same cycle**, set `cur_bb_idx`, clear ANB. Pools short ⇒ `hist_full`
  reject (§1.1 protocol); formation stalls ⇒ the register cannot drift.
- **I1 (parity)** `row.ckpt.ghr == H₀(BB)` == live `_ghr` at every predict of
  the BB ⇒ one image for all lookups *and* all trainings in the BB, members
  and BTB-miss branches alike. Holds on the corrective path too: the retained
  row's BB has already finished predicting, and the redirected BB's new row is
  allocated with the corrected register (§3.4-3/§4.2), so at every *predict*
  live `_ghr` **is** that BB's H₀. **I1 is observable, not aspirational:**
  `i1_violation` (§1.5) must evaluate the equality *at each predict*; a check
  that merely verifies the checkpoint EXISTS is vacuous precisely under the
  lagged-drain schedule this invariant forbids (measured 2026-09-24: 239
  stale-`ghr` predicts fired an existence-only check at 0).
  - **Multi-cycle configuration (ADR-0049):** the equality becomes
    `row.ckpt.ghr == the image the window carried at its stage-1 accept`, and it
    is checked at **finalize**, because no row exists at stage 1 (§3.9). It
    still reproduces the lookups because the parity argument survives the move
    intact: a BB is its leading **branch-less** FTs plus exactly one
    member-bearing FT (I-A), a branch-less FT has no members so it pushes zero
    history bits in either domain, therefore the image the BB's first window
    carried equals the image the member-bearing window looked up with. §1.5's
    `i1_violation` must switch evaluation point with the configuration, or it
    fires spuriously on every provisional lookup.
- **H₀ reader rule** — the row is **retained past its BB's predict window**
  (freed at the BB-end commit, §3.3), by which time the register has advanced.
  A consumer of a *retained* row must therefore read **`row.ckpt.ghr`**, never
  the live register. This is what makes §3.4-1's corrective train reproduce
  the corrected branch's own lookup image.
- **k_cnt (derived, not carried)** — a corrective's advance input is computed
  at use from the BB row's bitmap (§2.1):
  `key = _last2byte_key(pc, inst_size)` then `ft_off = (key − row.ft_wbase) >> 1`,
  guarded to 0 when `align_down(key, FT_SIZE) ≠ row.ft_wbase`; then
  `k_cnt = popcount(row.ft_bitmap[0 : ft_off])`, 5 bits at the default cap of
  16. No `k_cnt` field exists on any port. **The derivation is on the key because
  that is the bitmap's bit position (BAC §0.2(1))**; a start-derived `ft_off` is
  one slot low for every 32-bit member, and for the member that straddles into
  this window the start's guard fires and returns 0 — the correct value, reached by
  discarding the index rather than by computing it, and correct only because such a
  branch is its BB's only member (§0.2(8)). Deriving from the key makes the
  agreement structural instead of lucky.
- **I2 (rate)** ≤1 allocation (row+ckpt) per cycle.
- **I3 (advance)** `_ghr` advances exactly once per resolved conditional in
  program order: ending FT issues k ordered 1-bit pushes at N, **committed at
  N's update pass and visible at N+1** — which is precisely the ANB alloc
  cycle of the next BB; a corrective overwrites `_next_ghr` with the exact
  re-advanced image (§3.4-2/3).
- **I4 (release)** each row frees exactly once: on a marked commit (§3.3) or
  by squash truncation for wrong-path rows. The release event is the marked
  commit whose `bb_idx` **names the row** — for a corrected branch the branch
  itself is promoted to be its BB's end (R2/BAC §5.4), so its own commit
  releases the row it inherited.
- **GHR policy** (ADR-0042, unchanged): only BTB-hit **conditionals** push
  bits. Uncond/call/return/indirect and BTB-invisible branches push nothing.

## 1. Interfaces and Signals

Conventions as v1: `CalleeIfcCL` ports are called inside the caller's tick;
state effects are buffered and applied by this block's `@update_once`
(`up_process`)/`@update_ff`; all responses are readable same-cycle.
Widths: `AddrWidth`, `ThreadIdWidth`, `BBRowIdxWidth = log2(BBRowDepth)`,
`CkIdxWidth = log2(CkDepth)`, `BranchTypeWidth = 3`, `SlotCount = 16`.

### 1.1 BAC → BPU: `predict_ft` (callee-comb; exactly one call per FT)

> **Configuration scope.** This synchronous callee-comb shape is the **one-cycle**
> configuration. The multi-cycle (L1/L2) configuration keeps the same request
> payload but replaces the single return with an asynchronous accepted bit plus
> **two** messages — the provisional response and the finalized record — because
> no response carrying an allocated `bb_idx` can exist at stage 1 (§1.8,
> ADR-0049 §6).

**Request `BPUPredictFTReq`:**

| Signal | Width | Description |
|---|---|---|
| `valid` | 1 | Always 1 on call |
| `tid` | ThreadIdWidth | Thread |
| `start_pc` | AddrWidth | FT start (may be unaligned) |
| `window_base` | AddrWidth | `align_down(start_pc, FT_SIZE)` |
| `count` | 5 | Members 0..cap; `records` beyond `count` ignored. `count=0` = branch-less FT (still allocates/returns the BB row). `cap = cfg_ft_max_branches = 16`, so `count ≤ 16` always |
| `records[16]` | `BTBWindowRecord` (§1.6.1) | BAC-filtered (`l2b` ≥ `start_pc`, BAC §0.2(5)), capped slice. **FT-relative order 0..count−1**; each record's `offset` is the **absolute** last-2-byte window slot (BAC §0.2(1)) and is what the row bitmap keys on |

**Response `BPUPredictFTResp`:**

| Signal | Width | Description |
|---|---|---|
| `valid` | 1 | Prediction produced (1) vs reject (0, with `hist_full=1`) |
| `hist_full` | 1 | ANB allocation pending and pools short — **true backpressure, side-effect-free**: nothing allocated, no lookup, no push, no BTB/RAS touch; BAC emits no FT, holds `bacPC`, retries unchanged next cycle. (v1 §1.1 rejected-predict protocol carried over verbatim, incl. its deadlock rationale.) |
| `bb_idx` | BBRowIdxWidth | Current BB row idx (post entry-allocation) — BAC stamps it on the FTQ entry |
| `taken_mask` | 16 | Per-record direction; forced 1 for always-taken classes; conds from one batch lookup at `H₀` |
| `terminal_idx` | 5 | First taken record index; `-1` = none |
| `pred_target` | AddrWidth | Terminal target (§3.1-4 mux); 0 when `terminal_idx = -1` |

`rdy()` = True (backpressure is the `hist_full` flag). Protocol: one call per
FT per cycle; call-order with `btb_window_req` (§1.2) is fixed by BAC §3.3
(window read first).

### 1.2 BAC → BTB_v2: `btb_window_req / resp` (callee-comb; routed via BPU, owned by BTB_v2)

| Signal | Width | Direction | Description |
|---|---|---|---|
| `req.start_pc`, `req.tid` | AddrWidth, ThreadId | → | Aligned window of `start_pc` is read — **the window is a key range**: the 16 last-2-byte granules at `[window_base, window_base + FT_SIZE)`, which is exactly the member set of the FT that starts here (BAC §0.2(5)) |
| `resp.window_base` | AddrWidth | ← | `align_down(start_pc, FT_SIZE)` |
| `resp.records[16]` | `BTBWindowRecord` | ← | `{valid, offset(4b), target(AddrWidth, slot-resolved), br_type(3b), is_call, is_return, is_indirect, is_uncond, inst_size(1b)}` — **`offset` is the branch's LAST-2-BYTE window slot** (BAC §0.2(1)): `l2b = window_base + 2*offset`, and the branch's start is `l2b − (sz − 2)` — a value BAC never uses and the BPU derives only to name an instruction to Fetch/Decode. The install address, this slot and Fetch's attach index are the same convention: **one slot space, no pair of addresses to keep in step.** A record whose `l2b` is the first granule of this window is a branch whose *start* was fetched by the previous FT (§0.2(6))
  — raw, unfiltered. **`inst_size` encoding (normative, one convention everywhere):** **1 bit — `0` = 2 bytes (16-bit/RVC), `1` = 4 bytes (32-bit)**. **This is the ONLY convention in the v2 model** — every key/hash/index path consumes the enum directly, and the raw-byte-size alternative is **removed**, so a size can no longer be silently reinterpreted at a boundary. Convert to bytes only where an address needs a length, through one helper. **Under BAC §0.2(2) the FT end is `l2b + 2` for both sizes, so `inst_size` has no consumer in range arithmetic**; what still reads it is the resolve leg, which arrives with a start address and needs the key. Encoding matches the field the BTB stores; the earlier `2b: bytes` declaration was unimplementable — 4 does not fit in 2 bits. |
| `resp.count` | 5 | ← | Valid records |

One MRU update per call; `rdy()` = MRU pending free (structurally always,
§3.6).

### 1.3 BAC → BPU: `update_req` (callee-comb; per marked-or-branch commit event)

| Signal | Width | Description |
|---|---|---|
| `valid`, `tid` | 1, Tw | Event |
| `bb_idx` | BBRowIdxWidth | Retiring inst's BB row |
| `train_member` | 1 | **commit train-mode only**: this retiring inst is a cpred member of its BB row. Absent ⇒ squash mode |
| `pc, inst_size` | AddrWidth, 1b | Member identification. **This is the domain edge**: commit names an instruction by its start, and the BPU's one job here is to convert it — `key = _last2byte_key(pc, inst_size)` (BAC §0.2). `ft_off` is then derived from **that key** and the row's `ft_wbase`, never from `pc`: a start-derived `ft_off` is one slot low for every 32-bit branch and silently wrong for a branch that straddles its window (§0.2(6)), where the row's base and the start's window differ by exactly one |
| `train_taken` | 1 | The member's **ACTUAL** resolved direction (NOT the predicted one) — this is the counter's training target, matching what the resolver observed |

**Member event sourcing.** BAC fires `update_req` once per retiring
instruction (commit retires 1/cycle in the CL model, `rob_retire_count = 1`),
carrying that instruction's `bb_idx` and `pc`/`inst_size`/`pred`. The BPU
decides "is this a member" from the row itself —
`row.ft_bitmap[(l2b(ev.pc, ev.inst_size) − row.ft_wbase) >> 1]` — so **no per-instruction member
flag exists and no Commit-side change is needed** to identify members. The test is on the key
because that is the bitmap's bit position; the same event's `pc` is kept for naming the
instruction outward.

**Exactly one counter update per occurrence is enforced by EVENT DISJOINTNESS,
not by a flag and not by a mode** (ADR-0048 R2). `resolve_req` (§1.7/§3.8) is
the **only** counter writer in v2: a branch resolves once, so it trains once.

- A **correct** resolution trains at §3.8 and produces no corrective.
- A **mispredicting** resolution trains at §3.8 and *additionally* produces the
  corrective (§3.4), which now writes no counter at all.

~~A mispredicting branch is not flushed from the commit stream — it retires, so
its own `update_req` arrives. The mode gate is what stops that event from
double-training.~~ **Void.** `update_req` trains nothing (§3.3), so there is no
second arm to gate. The former `cfg_cpred_train_mode` knob is deleted; the
distinction it encoded was between an arm that worked and one that could never
be constructed, which is why no test ever noticed.

### 1.4 BAC → BPU: `squash_req / squash_resp` (callee-comb; ≤1 outstanding per tid)

**Request:**

| Signal | Width | Description |
|---|---|---|
| `valid`, `tid` | 1, Tw | |
| `type` | 1 | `0` = bulk (Commit's trap/simple), `1` = corrective. (v1 type=2 placeholder: **deleted**; the bulk resteer and drain arms are deleted — BAC §1.4, §3.2 P5) |
| `bb_idx` | BBRowIdxWidth | **The squash's FLUSH POINT — never the live in-flight row.** The law is a **naming** rule: the anchor is the row stamped by the **instruction that caused the squash**, supplied by that instruction's own producer and validated by BAC's `_anchor_or_fail` before the request reaches this port (BAC §1.3/§1.4). Absent (`None`), negative, or not `is_reachable` is a **hard error**; there is no fallback to a different row. |
| | | - **type 1 (mispredict):** the mispredicting branch's own row — commit origin from the `bc_bb_idx` latch (the row latched at squash-set), decode origin from the stamped `dec_bpu_bb_idx`. **Never `bc_commit_bb_idx`:** that is the commit walk signal (BAC §3.6), the retiring instruction's row, which can sit at the list tail while the causing instruction's row is older; anchoring at it freed almost nothing and stranded every flushed row (F-73). The earlier statement naming `bc_commit_bb_idx` here is superseded. |
| | | - **type 0 (bulk: trap / front correction):** the row of the FT that **contains** the correcting branch or resume PC. Commit origin: the `bc_bb_idx` latch only — a bad latch fails outright, with no covering rung. Decode origin, in order: the stamped `dec_bpu_bb_idx` when it names a live row, else the FTQ entry covering the branch PC via `ftq_bb_idx_covering(dec_bpu_pc)` (BAC §1.3/§1.6: an 8-entry range compare, first match from the FTQ's committed head) when it names a live row, else FAIL. The covering rung is not a fallback to a different row — the covering row *is* the containing FT's row, so it satisfies this naming rule rather than excepting it — and it is the sole FTQ-read exception: never the FTQ head/oldest row (`get_oldest_bpu_anchor` has no BAC caller), never `BPU.cur_bb_idx`, never `bc_commit_bb_idx`. Senders **can** and must supply a row of their own; the drain leg is deleted (BAC §3.2 P5) and so is Fetch's third name in this list, `bac_resteer_req_bb_idx` (ADR-0052 D16 #116, BAC §1.4) — the law is unchanged with two sources (Commit and Decode only). |
| `pc, target, taken` | Addr, Addr, 1 | Corrective payload (type 1) / redirect pc (type 0 informational) |
| `br_type, is_call, is_uncond, inst_size` | 3,1,1,1b | Corrected branch class (`inst_size` 0/1 per §1.2) |
| ~~`k_cnt`~~ | — | **DELETED** — derived at use from the row bitmap (§0). No `k_cnt` field on this or any other port |

**Why the anchor is named, not derived.** The tempting definition —
`{rows strictly younger than bb_idx} == {rows whose FTs this squash flushed via
ftq_squash(tid)} − {bb_idx}` — is **unsatisfiable**, and is therefore not the
rule: FT entries pop at fetch while rows free at commit, so a wrong-path burst
leaves flushed FTs whose rows are already gone, and unflushed rows that are
younger than any of them. Two corollaries follow from the same law: the FTQ's
`get_oldest_bpu_anchor()` is **not** a permitted anchor (it names a near-tail row
whose strictly-younger set is empty), and neither is the live `cur_bb_idx`. The
anchor's **own** row survives by design (§3.4: R's BB is the mispredicting one);
it is excluded from the flush set.

**Backpressure (R9).** `rdy()=False` ⇒ the caller **retries**; a squash is never
dropped. The corrective's register write uses its own `H₀`, so a discarded
corrective cannot be reconstructed later — dropping it is forbidden.

**Response** `squash_resp{valid, bb_idx}`: computed immediately
(same-tick); `valid=0` only on pool-impossible states (bulk is O(1) and
always succeeds — v1 §1.3a timing kept). `rdy()` False while a previous
squash is unprocessed (v1 one-outstanding rule kept).

### 1.5 BPU → controller / PMU (as v1 §1.4/§1.5)
`drain_complete_req(tid) → 1` when all rows/ckpts empty;
perf pulses: `predicted_ft`, `mispred_squash`, `btb_window_hit`, plus v2:
`ft_member_hist` (folding-effectiveness histogram per §7 acceptance),
`multimember_ft` (proves the folding path is exercised),
`k_cnt_nonzero` (proves corrections actually fold leading members),
`i1_violation` / `release_accounting_mismatch` (R15: should-never-fire assert
counters — a non-zero value fails the run). `i1_violation` is evaluated AT
EACH `predict_ft` as `row.ckpt.ghr != curr_ghr` (§0 I1 verbatim; in the
multi-cycle configuration at EACH FINALIZE against the window's carried image —
see §0 I1's multi-cycle clause);
existence-only checks are explicitly NOT an implementation of it (§0's
2026-09-24 note).

### 1.6 Internal sub-block interfaces (BPU ⇄ children; not externally visible)

#### 1.6.1 BTB_v2 — §3.6 owns storage; ports:
`window_req/resp` (§1.2); `btb_update_req` per-branch install
`{key, target, tid, br_type, is_call, is_return, is_indirect, is_uncond,
inst_size}` — ≤8/cycle pending, coalesced per window; `btb_flush`
**The first field is `key`, and ADR-0051 is why it is not `pc`**: the array is
addressed by the branch's last-2-byte granule (BAC §0.2(1)), so the row is
`align_down(key)` and the slot is `(key − align_down(key)) >> 1`, both from the one
value the request carries.  A producer holding a START converts once at the edge —
the resolve leg through `last2byte_key(pc, inst_size)`, the L2 fill not at all, since
its record's slot address already IS the key.  Renaming rather than re-documenting is
deliberate: a field called `pc` holding a key is how two conventions survive under one
name, and the array's out-of-slot case used to `return 0` (a silently lost record)
where it is now an assertion.
(invalidate-all; **driven since #55 by the committed serialize-after redirect** — see the
note after the bank paragraph; ADR-0054).

**Every one of these ports belongs to a BANK, not to the array** (ADR-0050 D1, §7.1's
"1R1W per bank"). The array is `btb_num_banks` banks, each owning whole sets of §3.6's
index space; the request carries an address, and `bank = index(address) mod btb_num_banks`
(§3.6's set index, low `log2(btb_num_banks)` bits) selects which bank's port serves it. The
**requester** performs that selection, because no port guard can: a guard answers whether
the port may be used and takes no argument, so a guard shared by banks could report only
that some bank or every bank is free, and a request accepted on the first would be routed to
a busy bank and lose its effect silently. A bank therefore holds the request for a set it
does not own to be a caller bug, not a miss. `btb_flush` is the single exception — it carries
no address, so it is the whole array's operation and no bank selection applies. Buffer
depths (§7.1's `btb_install_buf_depth`, `btb_fill_buf_depth`) are per bank for the same
reason: the buffer is the bank's.

> **The flush's driver (#55, ADR-0054).** `btb_flush` is driven by the committed
> **serialize-after** redirect: Commit raises a per-thread LEVEL (`bc_serialize_after_squash`)
> while its FSM sits in `SquashAfterPending`, BAC turns that level into exactly **one** pulse at
> the `_squash` it is applying, and this port fans the pulse out to **L1 and — when armed — L2**.
> The flush is global (no tid, no address): a stale L2 window would re-install on the next probe,
> so an L1-only flush is not a flush (ADR-0049). The bank latches the flush in the redirect cycle
> and commits it at the edge, so the first post-redirect read (R+1) sees an empty array; a
> same-cycle read answers from committed state and is not protected, but no post-redirect read
> occurs in R. The trigger is every serialize-after (fence.i, CSR writes, `sfence.vma`), not only
> fence.i; narrowing it needs an explicit `is_fence_i` bit on the ROB head (not present).

#### 1.6.2 cPred_v2 (gshare_v2):

| Port | Signature | Semantics |
|---|---|---|
| `batch_lookup_req` | `{keys[16], count} → {taken_mask[16], sat_mask[16]}` | **Pure read** of counters at `(index(key_i, _ghr))`; zero SM touches; no `_next_*` writes (occupancy-unchanged is a §6 test). `sat_mask` bit i = "member i's counter is STRICTLY saturated in the direction `taken_mask` bit i predicts" — `3` for taken, `0` for not-taken, and deliberately NOT `2`/`1` (ADR-0050 D4/R4: the 2→3 step is what buys the hysteresis bit its whole function, so counting it as saturated would collapse the filter into train-on-mispredict-only). It is a wider decode of the word the direction test already reads, which is the reason it costs no access. Replaces v1 fused `lookup_req` (alloc removed). `index()` is normative — see the index rule below | **ADR-0050 R10: the read is the WINDOW, not the member list.** `batch_lookup_req` carries `window_keys[16] / window_count` alongside `keys / count`: the BTB and cPred are read in parallel, so which slots hold branches is not known when the counter read is issued — the hardware reads every 2-byte granule in the window's **key range** and the consumer selects afterwards. **The key range and the row's 16 slots are the same 16 granules** (BAC §0.2(1)/(5)) — which is what makes one read complete for every member of the FT, including a 32-bit branch whose first two bytes were fetched by the previous FT (§0.2(6)): there is no wider read and no per-member exception. `window_count = 0` means the member-counted access (what §1.6.2 described before R10 and what every pre-R10 measurement used). The window fields change **no answer**: `taken_mask` / `sat_mask` are keyed by batch position over `keys` exactly as before, so a slot the BTB did not name cannot influence a prediction. The keys are supplied by the requester because the last-2-byte rule is this section's, not the array's. **ADR-0050 D3/R1 adds a second, different qualification: what a read READS is no longer just the array.** Every counter read in this table — `batch_lookup_req`, `counter_at` and `window_at` alike — is an array read WITH A BUFFER MERGE: the bank's train buffer is consulted on the exact `(bank, index)` of the cell and, if it holds an occurrence for that cell, its composed value is what the read returns. So the claim above is about *which cells a window names*, not about *what value each cell has*: since D3 a prediction can legitimately depend on a training write that has not reached the table. A reader who took "pure read of counters" as "read of committed state" would find an answer that is not reproducible from the array alone — which is precisely why this sentence is normative and not a comment in the implementation.
| `update_hist_req` | `{taken_bit}` ×k ordered | Buffered into the existing pending array; applied in issue order by `up_process` (1 bit each, program order = records order) |
| `train_req` | `{key, taken, ckpt_idx}` | Per-event counter training; image = ckpt at `ckpt_idx` (I1). A train is a counter write and nothing else (§3.8, ADR-0048): no mode routing, no squash flag, no corrective arm. **ADR-0050 D3: a write is not a landing.** On a shared-port bank the request occupies two port-cycles — a read of the cell it updates (R9) and then the write — and read-first gives both to the prediction whenever the bank is predicting, so the occurrence is retained in that bank's buffer until it can be served. Nothing about the request changes: what changes is that satisfying it may take up to `cpred_train_buf_depth` cycles, and until then the value a reader sees is the merged one, not the array's. **What it may yield to is named, not inferred (2A.6 T7d):** on a `1RW` bank the request yields to a prediction *and* to a §3.9 fill, and on a `2R1W` bank it yields **only to a fill** — the class has two read ports, so a prediction can never starve it, but it has one write port and the repair owns that. A train that yields to a fill on the same cell does not yield at all: the two compose into the fill's single write (§7.1's counter-fill row, ADR-0050 D3.5). **The write may be withheld before the request is issued** — ADR-0050 D6 decides at the resolve from the row's `sat_bitmap`, so a table is never addressed for an event whose cells are all already saturated in the direction the resolve agrees with; the request therefore carries no filter field, because a field the table had to see would mean the table had already been read. **The key is `row.ft_wbase + 2*ft_off`** — the slot **is** the key (BAC §0.2(1)), derived by the caller (§3.3/§3.4), never carried. Where an event arrives naming an instruction by its **start** instead — the resolve and commit legs — the key is formed once there by `_last2byte_key(pc, inst_size)` and everything downstream indexes on that value. **Applying `_last2byte_key` to an address that is already a key double-rounds and is wrong for every 32-bit branch**, which is why the conversion belongs at the domain edge and nowhere else. Replaces v1's payload (`pc/uncond/bb_idx/restore_ghr/update_ghr/no_lookup/...` deleted — mode routing per §3.3) |
| `set_ghr_req` | `{g}` | **v2 new**: overwrite `_next_ghr ← g` (corrective §3.4-3; single writer besides the `update_hist` drain). **Intra-`up_process` order is normative: `update_hist` → `set_ghr` → `squash_to` → `train`** — truncation is last and touches no register state |
| `squash_to_req` | `{ckpt_idx}` | **Truncate ckpt list strictly younger ONLY — no GHR write**. The register is written solely by `set_ghr_req` (§3.4-3) and by the `update_hist` drain, so §3.4's `g'` cannot be clobbered by a same-pass truncation |
| `chkpt_alloc` | `{ghr} → idx` | ANB entry-alloc path only (§3.1 entry) |
| queries | `curr_ghr`, `chkpt_ghr_at(idx)`, `counter_at(idx)`, `checkpoint_empty/head` | Debug/fv/drain, as v1 |

**Counter-index rule (normative — one rule for every cPred implementation).**

```
key_i   = window_base + 2*offset_i                                   # BAC §0.2(1): the slot IS the key
key_i   = _last2byte_key(pc_i, inst_size_i) = (pc_i + sz_i - 1) & ~1 # only at a start-addressed edge   # ADR-0018
group_i = key_i >> cfg_inst_shift                    # 4-byte group at the default
slot_i  = (key_i >> 1) & 1                           # 2-byte slot inside that group
fold_i  = SLOT_FOLD_MASK % N  if slot_i else 0       # the slot fold; N = table size
index_i = (group_i ^ fold_i ^ ghr) % N              # gshare
index_i = (group_i ^ fold_i)       % N              # bimodal
```

**`key_i` has exactly two producers and they are not chained.** Inside a predict, every key
is the slot address — the first line. The second line runs only where an event arrives naming
an instruction by its **start** (the resolve, commit and corrective legs, BAC §0.2), and feeding
its output back through itself double-rounds and is wrong for every 32-bit branch. Everything
below `key_i` is indifferent to which producer supplied it, which is the property that makes the
index rule one rule rather than two.

The index is computed by each cPred's `_counter_index` and the key by
`last2byte_key` — **one rule for both**.  `SLOT_FOLD_MASK` and its reduction
(`slot_fold_for`) live in `interfaces/bpu_cpred_ifc_v2.py`, the contract both
implementations share, so the fold cannot drift between them; TAGE's `gindex`
(§1.6.2a) folds the same term.

The **banked form** (`cfg_num_banks = 2^b > 1`, ADR-0050 D2 / R10) splits the same
expression instead of changing it:

```
slot_i  = key_i >> 1                       # 2-byte slot index
group_i = key_i >> cfg_inst_shift          # 4-byte group index
bank_i  = (group_i ^ ((slot_i & 1) << (b - 1))) & (num_banks - 1)   # fold field
index_i = ((group_i ^ fold_i ^ ghr) % (N >> b) << b) | bank_i       # both engines
```

The bank field is **raw PC bits** — taken before the fold and before the history,
which are reduced into the WITHIN-BANK space and shifted above it, so no `ghr`
value can move a member between banks (§10's "conflicts are engineered away, not
arbitrated"). At `b = 0` the form reduces to the unbanked rule verbatim, which is
what makes a `num_banks = 1` instance bit-identical to an unbanked one, and it is
the reduction the engine pins hold rather than a prose claim.

**Why the field is a fold and not the slot XOR group (R10, superseding R6).** The
slot parity has to sit in the field's **top** bit, not its bottom one. In a low bit
it is wasted on 4-byte code, where `key[1]` is fixed at 1 by instruction size, and
half the banks become unreachable — the defect that made R6 reject the plain slot
field (`rv64ui-p-add` reported `bank_reads = [0, 25]` at 2 banks). The XOR of slot
and group is Grey code, which is a bijection over `2^b` CONSECUTIVE slots and
repeats after that; it was ruled against a read of the window's k BRANCH MEMBERS,
where it won on measurement. It is the wrong field for a read of the window's whole
16 slots, because an alignment that straddles a group boundary double-books a bank
and the window then needs more cycles than it has. The fold above is conflict-free
for a 16-slot window at every alignment once `num_banks` is 2 × the window's slots,
while still spreading 4-byte traffic over every bank.

**Both engines, one helper.** `bank_field` in `interfaces/bpu_cpred_ifc_v2.py` is
the single definition, and since ADR-0050 D3 Phase A the bimodal index uses it too:
the field needs no history (it is PC bits), and history is only what the index
applies strictly above it, so an engine with no GHR can be banked and the two
engines cannot disagree about which bank owns a PC. The bank count is therefore one
law over both implementations rather than a property of one of them.

- **The `>> cfg_inst_shift` is NOT redundant** with the `_last2byte_key`
  normalisation and **must not be dropped**. A 4B branch's key is always
  `≡ 2 (mod 4)`, so an unshifted `key % N` reaches only a quarter of the table —
  three quarters of the counters become **unaddressable**. One 32B window's
  8 branches collapse to `{2, 6, 10, …}`. The shift is the independent
  "2 branches per 4 bytes" density factor.
- **The slot fold exists because the shift has the opposite defect**: it
  makes the counter granularity a 4-byte *group*, so a 2B branch at offset 0 and
  a 2B branch at offset 2 of the same group share one counter.  The BTB never
  had this asymmetry — §3.6's records are **per 2B slot** (`pc = wbase +
  2*offset`, `offset` = 0..15), so the window could already hold both branches of
  a group as distinct members while the counter table collapsed them; the counter
  table was the last 4-byte stage.  Under a
  capacity-only view that is a minor alias; under **resolve-time training**
  (§3.8) plus the L2 stage's per-member prediction (ADR-0049 §10 vets *every*
  BTB-resident member of an FT) it is a correctness hole — the two members can
  never hold different predictions, and the younger resolve overwrites the
  stronger state the older one just built.  Measured on 500 in-group 2B pairs:
  pre-fold **500/500 collide**, post-fold **0/500**.
- **The fold is an XOR of an odd constant, not a reduction of the shift.** All
  four candidate rules measured on one setup — 4096 distinct 4B branch keys at
  N = 1024 and ghr = 0, plus 500 co-located 2B pairs (`4g`, `4g + 2`):

  | index rule | distinct indices reached | those indices are | pair collisions |
  |---|---|---|---|
  | `key % N` (shift dropped) | 256 | all `≡ 2 (mod 4)` | 0/500 |
  | `(key >> 1) % N` | 512 | all odd | 0/500 |
  | `(key >> 2) % N` — group only | 1024 | both parities | **500/500** |
  | `(key >> 2) ^ fold` — folded | 1024 | both parities | 0/500 |

  Only the last row carries both properties. The constant must be **odd**, so its
  reduction mod a power-of-2 N is never 0, which is the distinctness proof; it is
  deliberately bit-spread rather than `1` so a pair does not land in adjacent
  entries and alias once the table is banked. §6 pins the two properties as tests.
- **The v2 split into `batch_lookup_req` + `set_ghr_req` does not touch the
  index rule** — index is a function of `(key, ghr)` alone, so the "pure read"
  property and `I1` hold regardless.
- `ghr` at lookup is **`H₀`, the live register** (§3.1 step 2 carries no
  `ckpt_idx` argument — that is correct; see the H₀ reader rule in §0). At
  training it is **`row.ckpt.ghr`**, the retained row's image (§3.3/§3.4-1).
- **iPred is outside this rule.** `indirect_pred_cl.py` keeps its own
  `(pc >> cfg_inst_shift)` indexing with no fold: an FT has at most one terminal
  and indirect targets are not per-slot trainable counters.

**Branch-type encoding (normative).** `br_type` everywhere in v2 — BTB
records, `squash_req`, the BTB install port — is **the `BranchType`
enum**:

| Value | Name | Consumes a BTB target slot? |
|---|---|---|
| 0 | `NoBranch` | — (not a BTB record) |
| 1 | `Return` | **no** — target from RAS |
| 2 | `CallDirect` | **yes** |
| 3 | `CallIndirect` | **no** — target from iPred |
| 4 | `DirectCond` | **yes** |
| 5 | `DirectUncond` | **yes** |
| 6 | `IndirectCond` | **no** — target from iPred |
| 7 | `IndirectUncond` | **no** — target from iPred |

**Slot-consumer rule:** consumers = `DirectCond`, `DirectUncond`,
`CallDirect`. Returns and **all** indirects (including `CallIndirect`) ride
record metadata only. Justification: with `requiresBTBHit=true` a predicted
branch is always a BTB hit, so the `NoTarget → not-taken` override is
unreachable and a return/indirect **terminal** always has a real provider
(RAS/iPred) — it never needs a BTB target.

**Known ambiguity:** `IndirectCond(6)` vs `CallIndirect(3)` are distinguishable
by `br_type`, but the **boolean flag tuple** `(is_call, is_indirect, is_return)`
cannot separate all eight — a record built from flags alone is ambiguous. `br_type`
is authoritative; the flags are a legacy convenience (matching L1's
`_slot_type`, which prefers `br_type` and falls back to flags). This becomes
load-bearing at the RAS/iPred boundary.

~~Train-mode knob `cfg_cpred_train_mode ∈ {squash(default), commit}` retained~~
**DELETED (ADR-0048).** Counter writes happen only in `train_req`, and
`train_req` is issued only by §3.8's `resolve()`. The `squashed` field of
`CPredTrainReqV2` goes with it — once every train is a resolve train it is
constant — and so does `train_req`'s release side effect, which was gated on
`not squashed` and whose only legitimate caller (the commit arm) is gone.
Releases belong solely to §3.3's commit walk.

#### 1.6.2a cPred-L2 TAGE_v2 (phase 2B)

**Scope and selection.** `cfg_cpred_l2_type = "TAGE"` selects this engine as the
L2 direction stage; L1 remains gshare or bimodal (§1.6.2). A TAGE instance
requires the multi-cycle transport (`L2Enable = true`) and
`predict_latency = 4`; no single-cycle TAGE configuration exists (GK-2). The
design record is ADR-0049 §10/§11, ADR-0050, and the plan-set
`2026-09-26-plan-set-l1-l2-tage.md` S2/S3/S13–S17/S20/S21b. This section is
normative for phase 2B; the model selects `TAGE` only with `L2Enable = true`
and `predict_latency = 4`. The transport's finalize/checkpoint wiring is the
remaining phase-2B increment.

**1. Geometry.**

| Component | Value |
|---|---|
| Tagged tables | 8 tables, each 1024 entries = **32 banks × 32 entries**; direct-mapped; 1RW per bank |
| Entry | `{valid, tag[12], counter[2], useful[2]}` = 17 b |
| Write buffer | **4 entries per bank**; read-first; **write-to-read bypass**; one atomic event (ADR-0050 D5's L2 depth) |
| Base | 1024 × 2 b = 32 banks × 32; 1RW; 4-entry buffer; PC-indexed; separate array |
| Path | **Raw 400-bit branch-PC path `P`**, 10 b per branch, held in the `front`/`lookahead` registers; 8 × 10-bit `H_i` folds derived from `P`; `G_i = rotl10(H_i, i)`; the checkpoint carries raw `P` **and** `H_i` |
| History lengths | `L = [4, 8, 16, 32, 64, 128, 256, 400]` |
| Window read | 16 slot keys × 9 arrays = **144 reads**; 16 active banks/table, 16 idle (available to writes; a member's own bank is active — §5's port rule) |
| Pipeline | 4 stages; `predict_latency = 4` |

The path is the only TAGE history. On every branch:

```
P = ((P << 10) | (key & 0x3FF)) & ((1 << 400) - 1)
H_i = xor-fold of the 10-bit slices of the most recent L_i bits of P
      (LSB = newest; the last partial slice is zero-extended)
G_i = rotl10(H_i, i)          # i = table index 0..7
```

`H_i` and `G_i` are 10 bits each. **`P` is the state and `H_i` is a derived
image, not a substitute for it.** A fold is not closed under the 10-bit shift:
updating `H_i` after a branch needs the slices leaving each `L_i` window, and
`H_i` does not retain them. The checkpoint therefore stores both raw `P` (the
restore base, 400 b) and the eight `H_i` (the resolve's index/tag image,
80 b); `G_i` is derived. The `front` and `lookahead` registers are raw `P`.
The four- and eight-bit lengths are deliberately shorter than one 10-bit
branch key: tables 0 and 1 are near-PC-indexed tables that overlap the base by
construction, not an error in the ladder.

**2. Index and tag.**

```
group      = key >> 2
slot_bit   = (key >> 1) & 1
slot_fold  = SLOT_FOLD_MASK % 32 if slot_bit else 0
bank       = bank_field(key, 32, 2)
within_i   = (group ^ slot_fold ^ H_i) % 32
index_i    = (within_i << 5) | bank
tag_i      = (group ^ G_i) & 0xFFF          # 12-bit tag
base:  within_b = (group ^ slot_fold) % 32
       index_b  = (within_b << 5) | bank
```

The bank field is raw PC bits, as §1.6.2's contract; the path fold is applied
strictly above it (S21b). The base carries no tag and no useful bit: its table
is 1024 two-bit counters.

**3. State, snapshot and checkpoint.**

- The TAGE owns the 8 tagged tables, the base, the per-bank 4-entry buffers
  and bypasses, and the `front`/`lookahead` raw-`P` path registers.
- The **snapshot** is produced by the stage-3 select: per window slot, the
  provider and alternate `{tagged, table, index, tag, useful}`, the D6 sat bit,
  and the base `{pred, index}`. `tagged = 0` means that side is the base; the
  tagged `index/tag/useful` fields are then don't-care and the base fields are
  authoritative. The terminal slot's snapshot is the one that reaches the
  checkpoint; the other slots' final counters are the L1 fill values and ride
  the stage-3 → stage-4 pipeline registers. Their provider/alternate snapshots
  are not carried, because only the terminal's is stored.
- The **checkpoint payload** is the compact terminal map below. The L1 cPred
  owns the checkpoint list; the TAGE is a reader/writer through the generalized
  checkpoint interface; the gshare and bimodal engines use only the `ghr` field
  of the same payload.

| Field | Width | Notes |
|---|---|---|
| `path` (raw `P`) | 400 | the pre-window branch-PC path; the corrective's restore base |
| `H_i` | 80 (8 × 10) | folds of raw `P`; the resolve's index/tag image; `G_i` derived |
| `ghr` | 20 | the L1 H0 image |
| `provider` | tagged 1 + table 3 + index 10 + tag 12 + useful 2 | terminal; `tagged=0` selects the base fields |
| `alternate` | tagged 1 + table 3 + index 10 + tag 12 + useful 2 | terminal; `tagged=0` selects the base fields |
| `sat` | 1 | D6 sample |
| `base` | pred 1 + index 10 | |
| `valid` / spare | remainder | |

The checkpoint index is the row's `ckpt_idx`. The payload is written in two
parts: **raw `P`, the `H_i` image and the GHR at allocation** (from the
pre-window image; `P` is the committed `front` before that finalize's advance,
and `H_i` is the carried in-flight image), and the terminal
provider/alternate/useful/sat/base at stage 4. Stage 4 never rewrites the
path. Interior members are not stored; their provider/alternate is recomputed
at resolve from the checkpoint `H_i` and the member key (S16). The ruled S16
policy and its accepted risk are explicit: an older resolve's allocation can
replace the entry that would have been an interior member's provider; the
recompute then selects the table that currently matches (or the base) and the
training applies there. The damage is bounded to that one training event and
never changes a prediction or architectural state. Per-member provider
identity is not carried to resolve: it would have to persist from finalize to
commit, i.e. be a per-row structure (16 members × 28 b × 32 rows ≈ 14 Kib per
thread for the provider alone, ≈ 28 Kib with the alternate), not a four-stage
skid register. Provider/alternate counters, current useful bits, allocation
candidates and the base counter are read from the tables at resolve, never
from the checkpoint.

**4. Prediction — the four stages.**

| Stage | Work |
|---|---|
| **1 — accept + index** | BPU accept; L1 batch read; BTB window read; path lookahead; index formation (`bank`, `within`, `H_i`); the `window_at` request; the in-flight image (`ghr` + 80-bit `H_i`) |
| **2 — TAGE read** | The 9 arrays' 1RW read (32 banks/table; 16 active; 144 reads); the 4-entry buffer compare and write-to-read bypass; register the 144 `{tag,data}` outputs |
| **3 — select** | Compute the 12-bit tag (`G_i`) and compare 144 tags; 16 × 9 longest-match priority; provider/alternate/base; the 16 final counters; the terminal snapshot; the BPU snapshot query; register the 16 final counters + the terminal snapshot into the stage-4 slot |
| **4 — finalize** | BPU per-member vetting; L2 triple; retry; L1 fill (from the stage-3 registers); D6 sat; checkpoint write (terminal fields only); emit/FTQ |

`window_at` is issued at stage 1; the final counters and the terminal snapshot
are available at stage 3; the BPU finalize and checkpoint write are stage 4.
The one-cycle slack between stage 3 and stage 4 is the transport's
`predict_latency = 4`. The in-flight bound and skid depth are 4; `ready`
deasserts at the bound as §1.8/§3.9.

**Stage budget (NAND2-equivalent, design estimate).** Stage 1 ≈ 10-12,
stage 2 ≈ 10-14 (the SRAM read is modeled at 4-6), stage 3 ≈ 8-13, stage 4
≈ 6-9. Stage 3's 144 12-bit compares are shallow and its 9-way priority is
≈ 4 levels, so the estimated imbalance is within one stage of the others. If
a stage does not close at implementation, the only allowed remedy is to split
select and raise `predict_latency` to 5, updating the transport bound and
BAC §9 together; silently re-staging is not a legal change.

The **provider** is the longest matching tagged table; the **alternate** is the
next matching tagged table, or the base when no next match exists. If no tagged
table matches, the base is the provider. The final counter is the provider's
2-bit counter (base counter when the base is the provider). The checkpoint's
`tagged` flags encode the base case for the terminal: `tagged=0` on a side
means that side is the base and its `{pred,index}` are read from the base
fields. The useful update applies to a tagged provider; when the provider is
the base, the base counter is the provider counter and D6's provider term is
that counter. The `window_at` values feed the L1 fill value, the D6 sat term
and the L2 triple; the terminal snapshot feeds the checkpoint. Per-member
vetting remains §3.9's: the L2 TAGE answers every BTB-resident member, not only
the terminal.

The **bank/port** law is the §1.6.2 one applied per tagged table: 32 banks,
1RW, 16 active banks for the 16-slot window, 16 idle; a read of a bank returns
the array value merged with the newest matching buffered write (write-to-read
bypass); the same law applies to the base array.

**5. Training.**

The sole training event is §3.8's resolve, delivered as one
`train_req {key, taken, ckpt_idx}`. The TAGE reads the checkpoint payload and
the table state; it does not widen the train message.

- **Counters.** Provider and base are updated on every resolve: taken +1,
  not-taken -1, saturating at 0..3.
- **Useful.** On provider-vs-alternate disagreement: provider correct and
  alternate wrong → set the provider entry's useful (saturating up); provider
  wrong and alternate correct → clear it (saturating down); agreement → no
  change. `useful` is 2 bits.
- **Allocation.** On a mispredict, the candidates are the two longest-history
  tables other than the provider whose entry at the branch's index is not
  useful; `uroom` is the candidate count (0..2). Allocate in every candidate:
  `tag = tag_i`, `counter = 2` if the branch was taken else `1` (weak actual
  direction), `useful = 0`. No allocation on a correct resolve. Direct-mapped
  entries are replaced only by this rule.
- **Base.** The 1024 × 2-bit table updates on every resolve at its PC index;
  it is the provider when no tagged table matches and the alternate when no
  next tagged match exists.
- **D6.** The row's `sat_bitmap` term is the conjunction of the L1 accept read
  and the provider's counter read in the row's direction (the tagged
  provider's counter, or the base counter when the base is the provider). A
  set bit withholds **only the provider counter write**; the provider entry's
  tag and useful bit are read anyway (provider selection and the useful
  update), so on the TAGE path the filter saves a write-buffer slot, not a
  read. If an interior member's recompute selects a different provider, the
  sat bit is the predict-time provider's sample; withholding on it is part of
  the same accepted S16 risk (at most one training event), not a second rule.
  The useful update (when the provider is tagged), both allocations and the
  base counter always execute.
- **Atomic event.** The four writes — provider counter + useful (one entry),
  the two allocation entries, and the base — target the member's bank in four
  arrays. `train_req.rdy()` is true iff all four target banks' **4-entry**
  buffers have room; acceptance enqueues all four writes atomically. The event
  is counted once in `cpred_l2_train_writes`; a refused event is held by the
  caller in §3.8's single pending slot and re-offered — it is **never
  dropped** (D5), so `cpred_l2_train_skid_full` remains a should-never-fire
  and a non-zero value is a sizing or liveness defect.
  `cpred_l2_train_law_skipped` keeps its §3.8 meaning. A table read at resolve
  returns the merged value (buffer bypass); the write completes when its
  bank's port is free (read-first).
- **Resolve port budget.** A training event reads the entries it must inspect
  — worst case the eight tagged tables' entries at the branch's indices plus
  the base — because an interior member's provider identity is recomputed; the
  provider counter is one of those entries, so the RMW's read is not an
  additional access. The four writes are the atomic event. All accesses are
  per-bank 1RW and share the window read's arbitration. The 16 banks a window
  leaves idle are available to writes, but **a member's own bank is one of the
  window's 16 active banks**, so a repeated window can present a read every
  cycle. The arbiter therefore lets a buffered write take its bank after at
  most one read-first deferral; the affected window read is deferred one cycle
  (the D3 bypass serves a same-cell read, and a different-cell read is
  re-issued), so a bank serving a repeated window alternates read/write and the
  pipeline takes a bubble. If the arrival rate still exceeds that drain, the
  event is refused and held (§5), so the outcome is a stall, never a lost
  update.
- **History mutation.** A resolve mutates no history (A4). The front path's
  advance happens at finalize (§6); the resolve reads the checkpoint's `H_i`
  image to index the tables and does not shift `P`. A corrective's path
  repair is §6's restore-and-re-apply rule, the path analogue of §3.4's
  `g' = (ckpt.ghr << (k_cnt + 1)) | Z.taken`.
- **Useful aging.** There is no global useful-bit reset (S17, ruled). The
  accepted risk is that an always-right provider keeps the long tables'
  useful bits set, drives `uroom` to 0, and starves new allocations. The 2B
  plan counts `uroom = 0` on mispredicts and runs a long-run saturation test;
  an adaptive reset returns only if that measurement shows starvation.

**6. Path lifecycle.**

- **State.** `front` and `lookahead` are raw 400-bit `P` registers. `H_i` is
  derived at stage 1 for the window read and carried as the window's 80-bit
  history image; it is never the state.
- **Stage 1 (accept):** the `lookahead` `P` advances with the accepted FT's
  predicted branch keys. The in-flight record carries the 80-bit `H_i` and
  the 20-bit GHR (`tag_image`), so the window read hashes the same path that
  the prediction used. Raw `P` is not carried: the checkpoint's `P` is the
  committed `front` at that window's finalize, before the finalize advance,
  and in-order finalize makes that equal the window's pre-image for every
  window that reaches finalize (a retry kills the younger windows instead).
- **Stage 4 (finalize):** the checkpoint allocated this cycle receives the
  **pre-window raw `P`** (`front` before the advance), the carried `H_i` and
  GHR, and — as the terminal fields — the stage-3 terminal snapshot. Then
  `front` advances: `P` with the FT's final branch keys (10 b each, program
  order) and the GHR with the final direction bits. Stage 4 does not rewrite
  the checkpoint's path from the post-advance value.
- **Resolve:** no history mutation (A4). The training reads `payload.H_i` to
  index the member's tables; it never shifts `P`.
- **Corrective (`§3.4` type 1):** restore `front.P` from the anchor
  checkpoint's raw `P`, then re-apply the row's leading members' keys and
  `Z`'s own key in program order (`P = (P << 10) | key`, repeated
  `k_cnt + 1` times). This is the path analogue of `g'`; the GHR's `g'`
  carries `Z.taken`, the path carries only PCs.
- **Squash/retry:** a retry does `lookahead ← front`; a squash's path repair
  is the corrective rule above. A retry cannot use `P` from a discarded
  branch stream, and the raw `P` makes both restores exact.
- The L1 gshare/bimodal engines ignore the path fields; the generalized
  `advance_front`, `update_hist`, `set_ghr`, `squash_to` and `retry_restore`
  surfaces carry the path for the TAGE and the GHR for all engines. The
  history image is the triple `{ghr, P, H_i}`; a surface that changes one
  changes the others for the TAGE, while the GHR-only engines see their
  previous behavior.

**7. Checkpoint interface.**

The checkpoint is **outside the TAGE** and remains owned by the L1 cPred, as
today: the L1 allocates, truncates, releases and stores; the L2 gshare/bimodal
read the GHR through `cfg_chkpt_reader`; the L2 TAGE reads the same payload
through the generalized reader. The TAGE does not own a second checkpoint
list.

- **Allocation:** the ANB entry allocation carries the GHR, raw `P` and the
  `H_i` image into the checkpoint payload; the index is the row's `ckpt_idx`.
  Raw `P` is the committed `front` at this finalize, before its advance; `H_i`
  is the carried in-flight image.
- **Terminal write:** stage 4 writes the terminal `{provider, alternate,
  useful, sat, base}` into the payload. Interior members are not written.
- **Read:** the resolve reads the payload at `ckpt_idx`; the gshare/bimodal
  read `payload.ghr`; the TAGE reads `payload.H_i` for the member's index/tag
  and the terminal fields when the resolving branch is the terminal. Raw
  `payload.P` is read only by §3.4's path restore.
- **Squash/release:** the owner truncates/releases the list; the TAGE's fields
  travel with the entry. The TAGE never removes an entry from the list.
- **In-flight image:** the window's `{ghr, H_i}` (carried by the in-flight
  record) is the `tag_image` the stage-1 `window_at` is issued with. The
  16-slot snapshot is stage-3 internal; only its terminal slot reaches the
  checkpoint.

The exact store is a fixed-width payload of the compact map plus a valid bit:
**568 b + valid** (raw `P` 400 + `H_i` 80 + `ghr` 20 + terminal provider 28 +
alternate 28 + `sat` 1 + base 11), rounded to 576 b with spare; one entry per
row, per thread (`CkDepth = BBRowDepth`, default 32), so ≈ 18 Kib (≈ 2.25 KiB)
per thread when TAGE is configured. The L1's existing `ghr` store is widened to
this payload whenever the configured L2 engine is TAGE; for gshare/bimodal the
path and `H_i` fields are zeros and are not read. The width is part of the L1
checkpoint store's contract, not a TAGE-local detail: an implementer sizing the
store from the L1 alone must see that it widens.

**8. Composition and configuration.**

- **L1/L2:** the L1 remains gshare or bimodal; the L2 direction engine is
  TAGE. The L2 triple, retry, L1 fill, abstention, `L1 ⊆ L2`, D6 and the L2
  bank/slot partition are §3.9's; the TAGE's final counter is the L2 value for
  the fill and the triple. The L1 fill installs the TAGE's final counter into
  the L1 gshare/bimodal cell; the D6 sample is the provider counter's
  saturation in the row's direction.
- **Selection:** `cfg_cpred_l2_type = {gshare, bimodal, TAGE}`; TAGE requires
  `L2Enable = true` and `predict_latency = 4`, and the construct rejects any
  other latency for TAGE. There is no one-cycle TAGE path.
- **Model (phase 2B):** `TageV2CL` (`o3/tage_v2_cl.py`) implements the L2
  direction engine's `window_at`, `train_req` and `counter_at` ports, the
  stage-3 `window_result`, the path writers and the snapshot/checkpoint
  readers. The BPU owns the L2 transport and the checkpoint; the TAGE is a
  child selected by `cfg_cpred_l2_type`. Phase 2B builds one thread's path
  state, so the construct refuses `cfg_num_threads != 1` until the
  per-thread split lands. The construct selects TAGE only with
  `L2Enable = true` and `predict_latency = 4`, so no configuration can
  silently run a larger gshare in its place.
- **Ports.** The shared `train_req` shape is §1.6.2's; the TAGE-specific
  fields and purposes are:

  | Port | Shape | Purpose |
  |---|---|---|
  | `window_at` | `{keys[16], count, tag_image {ghr[20], H_i[8][10]}}, path_mode` | the stage-1 window read; path mode advances the lookahead by the FT's resident keys; each `value` is the final 2-bit counter, available at stage 3 |
  | `window_result` | `{} → {in_flight_id, slots[16], h_i}` | the stage-3 answer, consumed exactly once by stage 4; `h_i` is the pre-advance image the checkpoint stores |
  | `finalize_path` | `{keys[k]}` | stage 4 advances the raw-`P` front with the FT's final resident keys (program order) |
  | `retry_path` | `{}` | §3.9 retry: `lookahead ← front` |
  | `squash_path` | `{ckpt, leading_keys, z_key}` | §3.4's corrective raw-`P` restore; wired with 6c.3 |
  | `flush_pipeline` | `{}` | a squash/retry voids every accepted-but-unfinalized window; clear stages 1-3 and a pending accept |
  | `train_req` | `{key, taken, ckpt_idx}`, with `rdy()` | the sole training event (§3.8); atomic four-write; a false `rdy()` is held and re-offered, never dropped |
  | `counter_at` | `{key} → value` | debug/fv single-cell read; **not** the fill or triple source (those use the stage-3 values) |
  | snapshot query | `{ckpt_idx, slot} → {provider, alternate, sat, base}` | the terminal snapshot and the BPU's stage-3 query |
  | checkpoint readers | `chkpt_ghr_at(idx)`, `chkpt_path_at(idx) → {P, H_i}` | §3.4's restore and diagnostics |

  **Ordering.** The BPU's accept is captured at `predict_ft` and its `window_at`
  is issued from the BPU's own pass **after** that pass's finalize, with the
  parent edge `U(up_process) < U(TAGE.up_process)` making the stage-1 register
  enter in the accepted cycle. The shared pipeline admits a window only if a
  stage is free **now**, or that pass's finalize will consume the held result
  — the eldest in-flight window is due and the finalize is not stalled on the
  FTQ-full / entry-coverage terms. A due-but-stalled finalize therefore refuses
  the accept (a refused `window_at.rdy()` is a construction bug, not
  backpressure). A squash flushes the pipeline at the kill; a §3.9 retry both
  flushes it and drops the younger window's accept, because BAC generates
  before the retry is known.
- **Bank/port:** 32 banks/table, 1RW, 4-entry buffer, write-to-read bypass,
  16 active/16 idle banks, 144 reads/window, four stages. The base is the same
  geometry at 1024 × 2 b.

**9. Tests and acceptance.**

Unit: index/tag and bank (16-slot conflict-freeness, `H_i/G_i`, within/tag);
path (10-bit shift, folds, raw-`P` checkpoint and corrective restore with the
leading members + `Z` re-applied, `H_i` derived not advanced, front/lookahead,
no resolve shift); tables (17-bit entry, direct-mapped, 4-entry buffer,
read-first, write-to-read bypass); provider/alternate/base; useful and
counters; allocation and `uroom` (including the long-run useful-saturation
case and the `uroom = 0` counter); D6 provider-only (the TAGE case saves the
write, not the entry read); the interior-member provider-overwrite behavior
pin (S16's accepted risk); snapshot and checkpoint map (568 b + valid,
per-thread, terminal-only); atomic four-write train with refusal held and the
hot-window drain; the stage-3 values → stage-4 carriage; the four-stage
timing; `window_at` at accept, values at select, finalize at stage 4.
Composed: the TAGE-L2 with the L1 gshare/bimodal; the L2 triple,
retry, fill, abstention, `L1 ⊆ L2`; the RISC-V ELF streams; the
`-p-` 204 dark and armed sets; `cl_checker --fv-strict`; the spec-law scan.
The detailed phase-2B increments and gates are the plan under task #138; this
section is the normative target they implement.

**References.** ADR-0049 §10/§11/§12; ADR-0050 D1/D2/D3/R1/R9/R10/R11/R12;
ADR-0048 I1/I4; the plan-set `2026-09-26-plan-set-l1-l2-tage.md`
S2/S3/S13–S17/S20/S21b; the generalized checkpoint interface ruling of
2026-10-28.

#### 1.6.3 RAS (unchanged from v1 §1.6.1 — restated):
`push{tid, return_addr} → {bb_idx}`, `pop{tid} → {target, empty, bb_idx}`,
`commit{tid, bb_idx}` (release), `squash_to{tid, bb_idx}`
(restore+truncate), `checkpoint_empty/head` queries. Speculative always
(no gate; v1 §4.5 rationale).

#### 1.6.4 iPred — optional, unchanged (restated):
`lookup{tid, pc} → {hit, target, bb_idx}`, `spec_update{...}`,
`correct{tid, bb_idx, pc, taken, target}`, `commit`, `squash_to`,
`checkpoint_empty/head`.

### 1.7 BAC → BPU: `resolve_req` (callee-comb; one call per resolved branch)

**ADR-0048.** The sole training event; see §3.8 for semantics and §3.4 for what
the corrective no longer does.

| Field | W | Notes |
|---|---|---|
| `bac_resolve_valid` | 1 | a branch resolved this cycle |
| `bac_resolve_tid` | TidWidth | |
| `bac_resolve_rob_idx` + `_gen` | log2(ROBSize) + 2 | **ADR-0009 identity tag.** No seqnum: the seqnum-removal program's result is "zero seqnum reads" and seqnum is diagnostic payload |
| `bac_resolve_bb_idx` | BBIdxWidth | **MANDATORY**, same law as §1.4: names the row supplying the training image |
| `bac_resolve_pc` / `_inst_size` | AddrWidth / 1 | `inst_size` is the 0/1 enum (§1.2) |
| `bac_resolve_taken` / `_target` | 1 / AddrWidth | the **resolved** outcome |
| `bac_resolve_branch_type` / `_is_call` / `_is_uncond` | BranchTypeWidth / 1 / 1 | class gate (A2) and §3.5 conditions 3-4 |
| `bac_resolve_mispredict` | 1 | selects the corrective that follows; **not** used by training |

No `pred_taken`/`pred_target` field: the BPU holds the prediction in the row, and
a second copy on the wire re-creates the `pred == 0` sentinel ambiguity
ADR-0042/0047 exist to prevent.

**Producer chain** (R3/R4): FUPool computes the verdict → WriteBack's pre-scan
filters wrong-path completions → IEW reports *every* branch completion (today it
reports only mispredicts) in the per-source dedicated slots of the one
registered message (IEW §2.5) → **Commit assembles**, joining the ROB by direct
`rob_idx` index (never `rob_find`, which is seqnum-keyed and searches) and
classifying each resolve against the squash it chose (Commit spec §3.7.1:
live and not younger than the chosen boundary → train; younger → the counted
stale-drop; dead with no covering boundary → the §6 raise). There is no
foreign-squash suppression — with dedicated slots a resolve cannot ride a
foreign message — and the `TrapPending` gate on assembly is the one
by-design suppression that remains → Commit presents on the machine-wide
training presentation array → BAC anchor-validates at intake (§6),
filter-checks, buffers, and drains 1 per thread per cycle (§3.8's Ports
note) → BPU. The winning mispredict's training does not travel this chain
as an ordinary arrival: it rides the branch-squash slot as its companion,
end to end to BAC's squash side (Commit spec §3.7.1).

### 1.8 Multi-cycle (L1/L2) configuration — interface deltas (ADR-0049)

The same block, one stage later: stage 1 answers the window it was asked about,
finalize answers the window it commits.

**How each row below is allowed to cross the boundary (2A.6 follow-up, 2026-10-08).**
A row in this table that has a message type of its own crosses through a connected port
pair — a `CallerIfcCL` on the initiator wired `//=` to the `CalleeIfcCL` on the target —
**even when the target is the initiator's own child, and even when the initiator reads
rather than writes.** `retry` is the case that makes the second clause necessary: BAC
pulls it, but the row has a payload type and its own lifecycle law (supersede), so it is
a message and it gets a pair. A **read of committed state whose payload is data the
consumer already knows how to account for** may instead be a plain method on the owning
block, taken under a stated waiver — that is `finalized_record` and the row-anchor
queries, and it is a ruling, not a consequence of the first sentence, so do not read it
as a test you can apply to a new row. The distinction is not cosmetic: the pair is what
makes the edge enumerable from the interface files, and a half-built one (a callee port
called straight through the child object) reads as an internal method to anyone wiring or
auditing this block. The `retry` edge and the two `BAC → BPU` control calls
(`void_inflight`, `notify_ftq_full`) were shipped in that half-built form; they are
paired now.

Message shapes:

| Message | Direction | Payload | Law |
|---|---|---|---|
| `predict_req` | BAC → BPU | `{window_base, tid}` (= §1.1's request payload) | **Accepted, not answered.** Valid only while `ready` is asserted |
| **provisional response** | BPU → BAC | `{in_flight_id, window_base, terminal_idx, end_pc, pred_target}` | Advances the lookahead FT PC **only**. Carries **no `bb_idx`, no slot fields** — those require allocation |
| **finalized record** | BPU → BAC | the `FTQInsertReq` shape: `{bb_idx, start_pc, end_pc, pred_target, is_branch, window_base, slots_valid}` plus the provisional triple `{terminal_idx, end_pc, pred_target}` — and NOT `branch_taken` (ADR-0052 D16 deleted it: it was `terminal_idx >= 0` written twice, and terminal-ness is BAC's to state on the insert) | The **only** message that touches `bacPC`, `bacStatus`, the FTQ or committed history |
| **retry** | BPU → BAC | `{in_flight_id, window_base}` | BAC restores its lookahead FT PC and discards younger in-flight window records. **Crosses a connected port pair** — BAC's `bpu_retry_pending` caller rung wired to this block's `retry_pending` callee. **PULLED, not pushed**: the composition edge `U(bac.up_tick) < U(bpu.up_process)` (BAC's single `add_constraints`) fixes the order, so a level the BPU raises during its own pass is readable by BAC *ahead of generation* in the next cycle — exactly where §3.9's rewind belongs. A push would instead land after BAC's tick and could not rewind the front before that cycle's window was issued; it would also be the pair's one caller-on-the-child direction. `finalized_record` is read for the same phase-order reason but stays a plain method under the paragraph above, because its payload is data the consumer already accounts for; this row's payload and one-cycle lifecycle are its own, which is what makes it a message with a port rather than an accessor. **A committed-PC reset in the same tick supersedes it** — the squash's own restore reaches strictly further (it moves the committed front too) — and the two together are the census law `retry_total == retry_consumed + retry_superseded`, which is what makes a pulse that reached nobody a number rather than a silent gap |
| `ready` | BPU → BAC | 1 | **`predict_ft`'s guard** — there is no separate signal. Deasserted at the in-flight bound, and transitively when finalize stalls (§3.9); while it is low BAC issues neither the window read nor the predict (a held cycle that still reads the BTB has already taken its MRU promotion) |
| `btb_window_req` (L1) / L2 probe | BPU internal | same window key, **same cycle** | An L1 hit does **not** cancel the L2 probe: discarding the L2 response would break `L1 ⊆ L2` |
| `btb_update_req` | resolve / finalize | unchanged shape | **Two triggers, one priority** (§3.9); a lost write is dropped, and only an *update* may be dropped |

**Identity law (normative, configuration-independent in force).** `seqnum` is a
**diagnostic** value only — debug prints, assertions and mirrors. It is never an
identity, comparison key, selection predicate or control input. Consequently the
in-flight window record is `{in_flight_id, window_base, tag_image, saved_tos}`
where `in_flight_id` is a **BPU-local skid-slot index**, and *order* is carried by
the pipeline's FIFO structure rather than by a tag. Row identity and the resolve
tag are unchanged (`bb_idx`; `(rob_idx, window-generation)` per ADR-0048 §2).

**Arrays.** Both L1 and L2 are this block's storage: same window organization
(§3.6), `L2Entries = 16 × L1Entries`, **`L2Ways >= L1Ways`** (shipped equal; the
ratio is a construction law, because `L1 ⊆ L2` is a capacity property as well as a
write-law one — ADR-0050 R11), **1R1W per bank, read-first** (§1.6.1,
§7.1) — and the two arrays' bank counts are independent knobs, because they cut the same
index space at different depths. cPred is likewise two-stage: **cPred-L1** = gshare or bimodal as §1.6.2;
**cPred-L2** = selectable {gshare, bimodal, TAGE} and it vets **every**
BTB-resident member of the window with the bank/slot partition of §1.6.2's fold
rule extended to the TAGE `gindex` (§1.6.2a; ADR-0049 §10/§11).

## 2. Internal Data Structures

### 2.1 BB row (hist_buf entry) — fixed record; pointer-only payload

| Field | Width | Written | Read |
|---|---|---|---|
| `valid` | 1 | alloc/free | walk, gates |
| `tid` | ThreadIdWidth | alloc | list |
| `ckpt_idx` | CkIdxWidth | alloc (§3.1 entry) | §3.3 commit-mode train; §3.4-1 train Z; §3.4/§3.5 restore |
| `rasCkIdx` | CkIdxWidth | §3.1-5 (terminal; −1 = none since) | §3.4/§3.5 RAS restore/release |
| `indCkIdx` | CkIdxWidth | same, iPred | same, iPred |
| `seqnum` | SeqnumWidth | alloc (0) / fill-at-fill | debug only, no logic |
| `ft_wbase` | AddrWidth | §3.1 step 6, by the **ending FT** | §3.3 commit-mode train; §3.4-1/2 derivation |
| `ft_bitmap` | 16 bits | §3.1 step 6, by the **ending FT** (`bit_i = 1` iff some record has `offset == i`, where `offset` is the **last-2-byte** slot — BAC §0.2(1)) | §3.4-2 `k_cnt`; commit-mode member identification. **This is the canonical member-set representation for the whole v2 frontend** — the FTQ's `slots_valid` (BAC §1.1 / delta §1.1) uses the identical bit-per-slot encoding, so the two agree bit-for-bit and no conversion exists at any boundary. **One FT per row, by construction:** §0.2(8) — an FT holding any member ends its BB, so the ending FT is the only member-bearing FT of that BB and the overwrite below needs no merge |
| `sat_bitmap` | 16 bits | §3.9 finalize, as the conjunction of the ending FT's own predict-time batch read and the L2 vetting read the same stage already performs per BTB-resident member | ADR-0050 D4's training filter at §3.8: `bit_i = 1` iff **every** counter table that this member's training event will write is already saturated in the direction the row takes. Same slot key as `ft_bitmap`, same writer, same lifetime — which is what invariant I-A ("one member-bearing FT per BB") pays for: the member set is one bitmap deep, so a per-member snapshot rides it field for field and needs no structure of its own. ONE bit for the provider pair because the consumer withholds both tables' writes or neither, and ONE direction for both terms because the resolve's direction is the row's, not each table's — see ADR-0050 R5 for the case a per-table direction would latch |

**`{ft_wbase, ft_bitmap}` — the BB member bitmap (R7/R11).** Built on the BB's
**ending FT** (only an ending FT has BTB-hit cond members) and written into the
row **at the ending-FT predict cycle**, via the existing `hist_write_entry`
(SM ordering: allocs before `write_entry`s). The *next* cycle's ANB allocation
writes a **fresh entry**, so the previous BB's bitmap is untouched —
snapshot lifetime ≡ row lifetime ≡ through every member's commit. This is why
the bitmap lives in the row and not in a BPU register: a register is
overwritten by BB_{n+1}'s FTs while BB_n's pre-terminal members are still
retiring and still need training at BB_n's image.

**Bitmap invariants (normative).**

| # | Invariant | Why it holds / what it buys |
|---|---|---|
| I-A | one member-bearing FT per BB | BAC §0: "BB = its leading branch-less FTs + exactly one ending FT" ⇒ the pushed sequence is that one FT's leading 0s (+ optional terminal 1) |
| I-B | every member below a branch's `ft_off` pushed 0 | leading members are predicted-NT conds by construction; a taken cond is a **terminal**. **Load-bearing**: with the valid-only bitmap a violation is *silent* — it surfaces as a wrong counter index, not an assert. Enforced at formation, not at consumption |
| I-C | the bitmap is a **predict-time snapshot**, never re-derived | deriving it from the BTB at commit is wrong whenever the BTB is retrained between predict and commit — the bits *pushed* are what the row must describe |
| I-D | `align_down(pc, FT_SIZE) ≠ ft_wbase ⇒ k_cnt = 0` | the branch's BB has no members in its window; its pushed bits live in another row |
| I-E | row reuse is safe | `alloc` writes the entry, so a freed/re-allocated row starts empty; no stale bits survive |

**Born pointer-only otherwise; never filled with branch identity data; no
member list, no terminal fields, no ownership flags.** Release uniqueness comes
from the mark sources (§0/BAC §0), not the row: ① attach marks exactly one inst
of the ending FT (`is_exit ∧ is_branch` — and `is_branch` means "ends the BB",
so an all-NT FT is covered); ② a retiring corrective branch is marked at commit
— in-order arbitration ⇒ ≤1 marked commit per live row, and the two sources can
never coexist on a row. For a corrected branch the row it releases is the one
it **inherited** (R2), which is why no head-check is needed. v1's per-branch
ownership trio (`condOwnAlloc/rasOwnAlloc/indOwnAlloc`) is deleted: a row owns
exactly what it points to, once.

### 2.2 StorageManager lists (shared design, v1 Frontend §2.2 restated)
`data[N]/next[N]/valid[N]`, per-tid `head/tail/count`; operations used in v2:
`alloc → idx` (tail, O(1), sync idx + deferred apply), `release_head`,
`squash_to(idx)` (truncate strictly-younger, O(1) tail + background free),
`get_by_index`, `write_entry` (row ck pointers only), queries
`is_full/is_empty/head/tail/next/is_reachable`. **`is_reachable` is KEPT and
LOAD-BEARING** (R15): the BPU asserts on it **before** calling `squash_to`, so
an in-range-but-unreleased anchor fails the simulation instead of silently
no-op'ing. The SM's own tolerant no-op stays as-is (it is shared with
FTQ/LSQ/ROB etc.); the BPU simply never lets it be reached, and no fallback or
back-compat exists at the BPU boundary. **Deleted:** `insert_after`
(placeholder-only user). Checkpoint SRAMs (cPred `{valid,tid,ghr}`, RAS
`{tos,used,pushed,poped,saved_addr}`, iPred `{ghr,path_hist}`) — same list
mechanism, allocated/released in lockstep with rows (§0 I4).

### 2.3 BPU-side registers/state
`_ghr[tid]` (+ `_next_ghr`), `ANB[tid]`, `cur_bb_idx[tid]`,
per-tid walk latch `{active, target}` (v1 §3.2 M-B FSM structure, simplified
— §3.3), squash-pending slot, perf accumulators.

### 2.4 Sub-predictor activation — BB-end + corrective (R4/R12)

| Class of the branch | RAS | iPred | cPred batch member? | pushes bit? |
|---|---|---|---|---|
| DirectCond | — | — | yes (direction) | yes (1 bit) |
| DirectUncond / CallDirect | push on call | — | no (forced taken) | no |
| Return | pop | — | no | no |
| Indirect* | (call: push) | lookup | no | no |

**The applicable classes are those of the instruction that ENDS the BB**, not
only of the FT terminal: a taken terminal ends the BB, and an all-NT member set
ends the BB at its last leading member (which is a cond, so nothing to
allocate). In the composed model this is the same set — but the rule is
"BB-end instruction", and the RAS/iPred **allocation** trigger is:

1. **the ending FT's cycle, for the BB-end branch**, when that branch is a
   call/return/indirect; and
2. **independently, any corrective that needs a RAS/iPred state change**
   allocates. Such a corrective fires `_ras_correct` Case 1 with
   a *fresh* `ras_push_req`/`ras_pop_req`, each
   allocating a checkpoint — a BTB-miss `jalr` is exactly this case.

**Ordering (normative):** the corrective's fresh alloc (2) happens **after**
§3.4-5's truncation, so the new checkpoint lands immediately after the anchor.
That is correct, not a hazard: the correction re-applies the anchor's own
event, so the slot immediately following the anchor is its proper list
position. §3.4 step 6 therefore **allocates**, it does not merely re-apply.

**Cardinality/contract per row:** ≤1 `rasCkIdx` and ≤1 `indCkIdx`; **−1 = no
allocation since**;
§3.4-5 truncates at the *stored* idx only when it is a real allocation.

Branch-less FTs invoke nothing. `requiresBTBHit=true` unchanged.

### 2.5 Target provider priority (unchanged v1 §2.5): RAS > iPred > BTB
> fallthrough(pred forced 0).

## 3. Functionalities

### 3.1 `predict_ft` — one call per FT (replaces v1 §3.1) — one-cycle configuration

```
entry (ANB):
  if ANB[tid]:
    # allocation-coverage check (v1 ADR-0044 atomic pre-commit, simplified
    # by I2: the need is exactly 1 hist row + 1 cPred ck (+RAS/iPred ck if
    # this FT later ends taken — covered by the same headroom rule below);
    # evaluate on each SM's FRESH same-cycle pending view (_count_free /
    # is_full), composition ordering U(<SM>.up_process) < U(bac.up_tick):
    if not (hist.can_alloc(1) and cpred.ck_can_alloc(1)):
         return {valid=0, hist_full=1}          # side-effect-free reject
    idx = hist.alloc(tid); ck = cPred.chkpt_alloc(_ghr[tid])
    cur_bb_idx[tid] = idx; ANB[tid] = 0
if count == 0:
    return {valid=1, bb_idx=cur_bb_idx, terminal_idx=-1, pred_target=0}
1  # The KEY is DERIVED from the slot, not a record field (BAC §0.2(1), §1.2/§3.6):
   keys[i] = window_base + 2*records[i].offset
   #    The record's `offset` IS the last-2-byte slot, so the slot address is the
   #    counter key and the BTB index -- one value, no second convention to keep in
   #    step. `inst_size` is not consulted here, and the branch's start address is
   #    not formed in this block at all: §0.2(2) makes every range endpoint
   #    `key + 2`, and the only place a start reappears is Decode, which derives it
   #    from the instruction bytes. The one substitution that must never be made is
   #    applying `_last2byte_key` to a value that is already a key: it double-rounds
   #    and yields key+2 for every 32-bit branch.
2  taken_mask = cPred.batch_lookup_req(keys, count)   # pure reads at H₀ (I1)
   #    index_i = index(keys[i], H₀)  -- §1.6.2's normative rule
   force taken_mask[i]=1 for always-taken classes (§2.4)
3  terminal_idx = lowest i with taken_mask[i]
4  # terminal target mux (terminal only; providers as v1 §3.1 Phase 2):
     call → ras.push(keys[i] + 2) → row.rasCkIdx write   # return addr = key+2 (§0.2(2))
     return → ras.pop → target if !empty
     indirect&!return → ipred.lookup → target if hit
     else BTB record target;  fallthrough impossible for a taken terminal
5  pushes: for records[0..terminal] with cond class in order:
     cPred.update_hist_req(taken_mask[i])             # k ≤ cap bits, land N+1
6  if count > 0:                                     # this FT ends a BB
     # Bitmap build (R7/R11). FULL-VECTOR OVERWRITE, never an OR-merge:
     # bit_i = 1 iff some record r has r.offset == i, else 0. `row` was
     # allocated at this BB's first FT (a previous cycle) and is a distinct
     # entry from BB_{n+1}'s, so overwriting cannot disturb a prior BB.
     wb    = window_base
     bmap  = 0
     for i in 0..count-1: bmap |= 1 << records[i].offset
     hist_write_entry(cur_bb_idx, ft_wbase=wb, ft_bitmap=bmap)
     ANB[tid] = 1                                     # next predict allocs BB_{n+1}
return {valid=1, bb_idx=cur_bb_idx, taken_mask, terminal_idx, pred_target}
```
**Note on `count == 0`:** a branch-less FT still returns `cur_bb_idx` and sets
no ANB (the BB continues). The bitmap is written by the BB's **ending** FT
only; a branch-less FT is never an ending FT.

**Ordering:** capture (`entry`) reads `_ghr` before this cycle's pushes are
applied — pushes are buffered and applied by `cPred.up_process`, and the
`U(cpred.up_process) < U(bac.up_tick)` composition edge plus the
`M(update_hist) < U(up_process)` constraint make entry-read-before-push-apply
hold for the *next* BB's allocation cycle (I3). Parallelism: steps 1–2 are
one batch; RAS/iPred serialize behind terminal select (as v1 with
`requiresBTBHit=true`).

### 3.2 ANB lifecycle
```
reset: ANB=1 ──► PENDING ──predict_ft entry, pools cover──► ALLOCATED
   BB running: all FTs stamp cur_bb_idx ──ending FT predict──► ANB=1 (PENDING)
   corrective squash (§3.4-4) ──► ANB=1 (overrides any stale value)
```
Lazy-at-entry: allocations happen only when a predict actually needs a row
(a redirect followed by no FT allocates nothing — no orphans). Pools-full
pins PENDING; BAC stalls (§1.1 reject protocol).

### 3.3 `update()` — commit-time release only

_pending_update{bb_idx}` → `up_bpu_comb` steps.

```
step(tid):
  ev = pending_update[tid]
  row = hist_get(ev.bb_idx)
  # [DELETED — ADR-0048] the commit train arm: no counter write happens here.
  # Training is §3.8's resolve event. See §3.3's superseded bullets for why the
  # arm could never fire (mode gate + no producer for its payload fields).
  if row.valid and ev.bb_idx != hist.head(tid):           # names a row ≠ head
      release row + its ckpts (cpred; RAS/iPred if !=-1)     # I4, exactly once
```

**One-counter-update rule (normative, restated by ADR-0048).** There is one
counter writer — §3.8's `resolve()` — so the rule is structural, not a routing
decision. ~~`cfg_cpred_train_mode` is the single routing decision for which arm
writes counters~~:

| ~~mode~~ | §3.4-1 corrective train | §3.3 commit train | §3.8 resolve train |
|---|---|---|---|
| `squash` (was: **default**) | ~~writes counters~~ **does not** | does not | **writes counters** |
| `commit` | does not write | ~~writes counters~~ **deleted** | **writes counters** |

**No per-member "already trained" state exists, and none is needed.** Each
branch resolves once and commits once, and the mode makes the two arms mutually
exclusive, so every occurrence gets exactly one counter update. A double update
requires *both* arms to fire, which the gate above forbids.

**Release rule (2026-09-25: catch-up, retained target).** A commit carrying a
valid `bb_idx` sets the per-tid latch `L := bb_idx` and then releases head rows
**while `head != L`**, stopping at `L` because that row is the one still under
commit:

```
if L is None: L := ev.bb_idx            # first commit arms the path
else: L := ev.bb_idx
while head is live and head != L and budget:
    release the head row + the ckpts it points to   # I4, exactly once
# resumes from the retained L on later cycles
```

Rationale: a row's commits all carry its own `bb_idx` (**assertion A**), so a
commit naming a *newer* row proves every older row — the head included — is
complete. The older one-step form of this rule is retained here only as history:

- ~~**One head row per commit.** The head advances one per releasing event.~~
  **SUPERSEDED 2026-09-25.** A single release per event fell behind the
  allocation rate (measured 113 allocs vs 67+14 releases) and pinned the arena.
- **One head row per releasing EVENT is now a per-cycle BUDGET**, not a total:
  bounded by `max_releases_per_cycle` and resumed from the retained `L`.
- `L` is inert until the first commit, and belongs to the commit path ONLY —
  the squash path never reads or writes it.
- **Validity:** a live `L` must be reachable from the head (assertion); slots
  are recycled, so reachability of a stale index is not a validity test.
- **No end-of-BB discriminator participates.** The release is keyed solely on
  the disagreement above: no bit on the ROB entry, no mark on the
  commit-to-BAC interface, and no field on this request takes part. **This
  clause stands** and is now load-bearing: it presumes every commit carries a
  valid `bb_idx`.

**A live row is a pre-rename prediction, not an in-flight instruction
(2026-10-27).** A row is held from its predict allocation until the commit
latch releases it; between the FTQ/PDB hand-off and Rename it is legitimately
unnamed by the backend, and the measured holder is Rename's input FIFO. The
arena is therefore a **pre-rename lookahead window**, and `hist_full` is
expected backpressure rather than evidence of a release defect. The release
rule above is unchanged and remains commit/squash-only; no per-row holder
count or discard notification is part of this design.

- **Assertion A is a producer obligation plus a liveness check, not an identity
  check (C-06, 2026-10-31)** (should-never-fire): the producer must make every
  commit carry its row's own `bb_idx` (BAC v2 §0.1 req 4), and the consumer
  enforces non-`None` plus reachability. The reachability predicate is a
  **liveness** check; a live-but-wrong row passes it. No identity token is
  added in this package — the strong form remains the producer's duty and a
  stated residual risk.
  **Predicate — list position, not index:**

      violation  ⇔  the commit names a row NOT reachable from the hist head
                    ⇔  not is_reachable(tid, ev.bb_idx)

  - **Why list position.** The `hist` list is in **age order** (head = oldest),
    so reachability *is* age. `bb_idx` alone is only a pool slot, and a pool that
    reuses slots means **slot magnitude is never an age test** — only the walk
    from the head is.
  - **Should-never-fire:** a violation means the rule can free a row that is
    still live, so a run must fail. It must be **non-vacuous** (fires on a
    constructed violation) and **non-degenerate** (covers a horizon reaching more
    than three rows).
  - No other assertion counter is normative; `get_perf()` exposes the same
    predicate and nothing else may stand in for it.

  **The instrument must not be able to clear by itself.** With the release rule
  adopted the pools drain and the ELF halts (`exit_code == 1`), so a test that
  merely asserts the halt cannot distinguish "fixed" from "latent". The
  acceptance criterion is `assertion_a == 0` **with an explicit non-vacuity
  proof** (a constructed violation must fire it).
- **Assertion B** (the commit `bb_idx` equals the head) holds **except on the
  release cycle itself** — the cycle the disagreement is observed and the head
  is freed.
- **Wrong-path rows are NOT released here.** They are freed by the corrective's
  squash truncation (§3.4-5), which is why the squash must **release**, not
  merely truncate — and why the corrective must also call
  `cpred_squash_to_req` for the 1:1 checkpoint chain (BAC v2 §0.1 req 1).
- **The commit event trains nothing** (ADR-0048). It releases rows and
  checkpoints, and nothing else. **No commit-time GHR replay** (I1+I3: the
  retiring register is already the correct advance; v1 `_do_train` Step-3
  deleted). Members are trained by the **resolve event (§3.8)**.
- ~~**Default squash mode:** no `train_member` events; the marked commit only
  releases… Members are trained at resolve (§3.4-1) — including leading
  members, which v1 never trained.~~ **SUPERSEDED by ADR-0048.** Two errors in
  one bullet: the code never trained leading members either (§3.4-1 wrote one
  counter, for Z, and folded the rest into the *history* — history is not
  training), and "squash mode" was never a mode at all, because §3.4-1 was the
  **only** reachable writer, so a correct prediction produced no event and a
  counter could only ever move when the predictor was wrong.
- ~~**commit mode** is required for TAGE (per-member path bits live only on the
  branch event) — §9.~~ **SUPERSEDED by ADR-0048.** The path-bit premise is
  false: `gshare_v2_cl.py` reads `_state_ghr` once per FT and derives every
  member's index from that one image (§3.4's H₀ identity), so an interior
  member's training index **is** derivable — which is why ADR-0048's resolve
  event can train every member without storing per-member state on a
  pointer-only row. TAGE's actual history need (a *path* history, not a
  direction GHR) is ADR-0048's two-history correction to ADR-0021 §4.
- `cfg_cpred_train_mode` and the squash/commit mode-routing table are
  **deleted** with this section's train arm (§7).
- v1's `endBlocked`, latched-EOB boundary, and anchor-drain machinery are
  deleted with the mark-source design (§0/BAC §0).
- Walk latency: release is O(1) at the event; ≤1 release/cycle.

### 3.4 `squash(type=1)` — corrective (the one path that touches history math)

Z = mispredicting branch (BTB-miss taken, member NT→taken, or terminal
taken→NT), anchor row R = Z's stamped row:

```
1  [DELETED — ADR-0048]  ~~train Z: cPred.train_req{key_Z, taken=Z.taken,
                             squashed=1, ckpt_idx=R.ckpt_idx}~~
     # Training is the RESOLVE event's job (§3.8), which fires for every
     # resolved branch, correct included. The corrective keeps the outcome
     # fields it always carried (Z.taken, Z.pc, Z.size, target) because steps
     # 2-3 and 6-7 need them for HISTORY REPAIR and RE-APPLICATION, not
     # training — and R7 draws exactly that line.
     # The number is kept so every "§3.4-1" citation elsewhere still resolves.
     # Former rationale, now void: this was the ONLY reachable counter writer,
     # which is why "squash mode" needed no mode gate and why a correct
     # prediction could never strengthen a counter.
2  derive:   ft_off = (key(Z) - R.ft_wbase) >> 1   # key(Z)=_last2byte_key(Z.pc,Z.inst_size);
                                                  # guard: align_down(Z.pc) !=
                                                  #   R.ft_wbase  ⇒  ft_off = 0
            k_cnt  = popcount(R.ft_bitmap[0 : ft_off])       # 5 bits
            g' = (R.ckpt.ghr << (k_cnt + 1)) | Z.taken
     # k_cnt = leading members older than Z; I-B says all pushed 0, so the
     # shift folds them exactly — I3 with no per-member state and no carried
     # field. Uniform across cases: Z a leading member, an interior BTB-miss
     # branch (k_cnt = its BB's member count), or the terminal.
     # READ-FIRST (§3.8/§7): if Z's resolve arm wrote R's counter this same
     # cycle, that write is invisible HERE — g' is computed from R.ckpt.ghr,
     # the pre-FT image, which the resolve never mutates (A4).
3  cPred.set_ghr_req(g')                  # visible M+1, wipes younger pollution
4  ANB[tid] = 1                           # next predict_ft entry allocates the
                                          # redirected BB's row with ckpt = g'
5  ASSERT hist.is_reachable(R)                     # R15: no silent fallback
   hist.squash_to(R) + cPred.chkpt.squash_to(R.ckpt) + RAS/iPred squash_to
   # truncate strictly-younger rows/ckpts — includes any poisoned successor
   # row an ending FT already allocated (a false terminal taken-bit):
   # younger ⇒ truncated; ANB re-armed by step 4 regardless.
   # cPred.chkpt.squash_to truncates ONLY (no GHR write — §1.6.2): g' survives.
6  RAS correction after the restore (NORMATIVE — the rule stated in full):
     only when Z actually resolved TAKEN.  Re-apply Z's OWN event:
       Z is a call (CallDirect / CallIndirect)  -> ras_push(key(Z) + 2)
       #    key(Z) = _last2byte_key(Z.pc, Z.inst_size): the corrective names Z by
       #    its start, so the conversion happens once here at the domain edge and
       #    the return address is then the SAME expression the predict leg uses
       #    (BAC §0.2(2)) — not `pc + inst_size`, which is a second formula for one
       #    address and the place a 16-bit/32-bit disagreement would hide.
       Z is a Return                            -> ras_pop()
       otherwise                                -> nothing
     A NOT-taken Z needs no correction: step 5's bulk squash_to already
     restored the RAS to Z's own pre-prediction checkpoint, which is exactly
     the state a not-taken Z implies.
     When it fires THIS ALLOCATES a fresh RAS checkpoint (R12/§2.4).  It lands
     immediately AFTER the anchor because step 5 truncated there, and the new
     index is written back to the row's `rasCkIdx` so the row stays the single
     description of what it owns (§2.1).
     v2 states this directly rather than tabulating v1's four `rasBbIdx` cases:
     v2 has no per-branch `rasOwnAlloc` ownership flag — a row owns what it
     points to (§2.1) — so v1's Cases 2 and 4, which existed only to keep an
     INHERITED idx from being corrected twice, have no v2 counterpart.
7  iPred correct (installed target) if indirect; BTB install per §3.5.
R itself is NOT released here: it frees at Z's marked retire commit (§3.3 ②).
```
Z's ending FT may already have predicted (its terminal + post-Z members die
untrained; pre-Z members retire normally, trained at R's image with R's bitmap)
or not yet (flushed before predicting; `k_cnt = 0`) — identical flow, no
special case. **The pre-Z members are why the bitmap must be row-resident**:
they retire after BB_{n+1} has begun predicting, and a BPU register would have
been overwritten by then. `R.ckpt.ghr` and `R.ft_bitmap` are both read from the
retained row (§0 H₀ reader rule).

### 3.5 BTB training policy (NORMATIVE — the admission rule stated in full)

> **Evaluation site moved to the resolve event (ADR-0048 R6/R7).** Every
> condition below is evaluated at §3.8, not at §3.4. Conditions 1 and 3-6 keep
> their wording verbatim — only their subject ("the corrective") changes;
> condition 2 is rewritten. **The *allocation* arms of the install SET are
> unchanged by the move** — that much is checked, not assumed: they are
> conditions 2 and 3, both of which mean "resolved taken after a not-taken
> prediction", i.e. always a mispredict, i.e. they already had a corrective.
> **The move does ADD one arm**: the repair of a *stale* record behind a correct
> direction prediction (condition 5b), a case that produced no corrective at all
> and was therefore unreachable from the old site. What the move also buys is 1-2
> cycles of earlier visibility, which ADR-0021 §7's install-visibility gate
> wants, and one evaluation site for the residency predicate of §3.8.

**Install admission is CLASS-ONLY.** There is **no direction-counter gate**:
the v1 `counter_at(...) >= 2` check and its `PYO3_INSTALL_ON_FIRST_TAKEN`
knob are **removed**. There is also **no sticky admission state**: conditions 1-6
are re-evaluated at every resolve of every branch, so a not-yet-admitted branch
re-attempts on each execution (see the retry note under condition 6) and an
admitted one is trained on **every** subsequent resolve. So admission needs no
counter image and no snapshot: the two gates answered a question that
only matters *after* admission.

The complete rule, in evaluation order:

| # | Condition | Effect |
|---|---|---|
| 1 | the branch **actually resolved taken** (outer conjunct — §3.8's resolved outcome) | else no install |
| 2 | `cfg_update_btb_at_resolve` is true (composed default; **renamed from `cfg_update_btb_at_squash`**, whose name became false at R6) | the **resolve** path installs; the commit/walk path does **not** (`_do_update` installs nothing — a second path would re-claim a pool slot per commit) and the **corrective does not either** (R6: it re-applies, it does not train) |
| 3 | `is_uncond` or `is_call` | install |
| 4 | `br_type ∈ {Return, CallIndirect, IndirectCond, IndirectUncond, DirectUncond}` | install |
| 5 | otherwise a **direct conditional** | install — on its first actually-taken resolve, and again whenever the resident record is **stale** (condition 5b) |
| 5b | *within condition 5 only*: the **stored record already says this** (target, branch class and flags all match) | the whole window group is **dropped before admission** — no cell write, no way re-mark, no LRU promotion. The comparison is evaluated by the BTB, the only site that holds the record — see "Where the agreement test is evaluated" — so the resolve emits and the array keeps or repairs. A stale record is repaired instead of being suppressed |
| 6 | the BTB install port is **free this cycle** | else the install is **abandoned** (no retry, no buffer — see the note) |

Conditions 3–4 exist because those classes are taken by definition, so a
direction gate could only ever mis-reject them. Condition 5 is the deliberate
policy: a direct conditional is admitted on its first taken resolve, and a
predominantly-not-taken conditional is kept out of the BTB by **the predictor's
own behaviour**, not by admission.

**Installs flow through `btb_update_req`** (≤8/cycle pending; same-window
writes coalesce in BTB_v2 §3.6; visibility 1 cycle after accept). **The port is
POLLED** — it silently drops a request issued while its pending buffer is full
(`rdy()` false), so the caller must check `rdy()` and must not assume the install
was accepted.

**A dropped install is NOT a permanent loss — it RETRIES.** The retry follows from
the admission rule's own structure: an unadmitted taken conditional is predicted
**not-taken**, so it **mispredicts on every execution**. Each execution produces a
**resolve** (§3.8) and every resolve re-attempts the install — condition 1's *outer
conjunct* is "actually resolved taken". It is the **resolve** that installs, not
§3.4's corrective, which re-applies history and never writes the BTB. So while a
branch remains unadmitted it presents a fresh attempt on **every execution**, and
the port needs to be free on only **one** of them.

**Consequence for condition 6:** the port being busy contributes only
**latency**, never a permanent gap. The bounded, self-healing failure mode is "the
branch keeps mispredicting until a free cycle arrives", which is exactly the
behaviour a not-yet-admitted branch already has. There is no unbounded loss and
no separate retry buffer is required.

**Where the agreement test is evaluated.** Condition 5b is a property of the
**array**, not of emission: the resolve emits on every taken resolution
(condition 1), and `BTBv2CL` drops the whole window group **before admission**
when every member of it already matches. This is forced, not stylistic — the BB row is pointer-only (§2.1:
`ft_wbase` + `ft_bitmap`, never a target or a class), so a resolve could compare
only by taking a second read of an array this design declares 1R1W (§1.6.1), for a
value the predict read cycles earlier.

Two independent reasons the earlier source-side filter was wrong, both found by
implementing this: `btb_resident()` answers a question about the **row bitmap**,
not about the array, so a row can call a branch resident while the array holds
nothing (evicted, or never landed) — suppressing there lost the allocation, and a
branch the BTB does not hold is predicted not-taken, so it mispredicted forever;
and a taken terminal's offset is in `ft_bitmap` by construction, so
residency-only suppression blocked every target repair as well.

**The no-op must reach admission, not only the cell.** An install request is not
free even when its content matches: it re-marks the way live and promotes it in
the set's LRU, which changes every later victim choice. Suppressing only the cell
write was measured to cost **+1874 cycles on `rv64ua-p-lrsc`** — a hot loop branch
re-installing its own identical record every iteration was re-ordering the whole
set's replacement state. A agreeing group is therefore dropped before the way is
marked or promoted; a *repair* keeps the ordinary install behavior, promotion
included. Both directions are pinned (`test_an_agreeing_reinstall_leaves_replacement_state_untouched`,
`test_a_disagreeing_reinstall_still_promotes_its_way`).

**Residency is DERIVED, never signalled** — the same law as FT membership
(§1.3 F-3). At the corrective, against the anchor row `R`, in this order:

```
window = pc - (pc % cfg_ft_size)
window != R.ft_wbase                ->  not in the ending FT -> was a BTB miss -> INSTALL
((R.ft_bitmap >> ((key(pc, inst_size) - R.ft_wbase) >> 1)) & 1) == 0 -> miss -> INSTALL
otherwise -> resident (row-level; governs TRAINING only):
    the install is EMITTED, and the array decides:
        cell.target != actual_target  or  cell.class != resolved class
                                  ->  stale  -> WRITE (repair)
        otherwise                 ->  agrees -> no write
```

The window test comes **first** and is not optional: the membership helper
`_member_ft_off` clamps an out-of-window PC to offset 0, so reusing it would read
*a different branch's* bit 0 as a false "resident". Residency must therefore be
its own primitive with the explicit window compare.

**Why the agreement test belongs in the rule and not in an optimisation on top of
it.** Residency alone cannot see a stale record: a branch predicted taken *was*
its FT's terminal, and the terminal's offset is in `ft_bitmap` by construction
(§3.1 step 6 writes a bit for every record) — so **every** case that needs a
target or class repair presents as "resident". Decode Case 2 keeps control flow
architecturally correct meanwhile (it compares the record's target against the
decode-computed target and resteers to the true one), but the record itself would
never be fixed, leaving a DirectCond that mispredicts once per iteration until its
window is evicted. Under the L1/L2 configuration (ADR-0021) the same case stops
being a one-off accuracy loss and becomes a **recurring retry**, because the
finalize comparison fails on every pass while the stale copy is held. Condition 5b
therefore gates on *agreement*, not on residency. (A `pred_target` conjunct was
considered and rejected: the row never stores `pred_target` — it is emitted to the
FTQ only, §3.1 step 7 — and carrying it would admit the harmless case while
missing the harmful one; compare against the **resolved** outcome instead.)

**Two consequences:**

- **(a) Eviction is self-healing.** A record lost to a way re-tag no longer
  answers the next lookup, so the test above returns *miss* and the install is
  re-attempted. Cost is latency only.
- **(b) The common case uses no port.** A resident record that agrees with the
  resolved outcome emits nothing, which is the port-pressure saving the filter
  exists for: the saving comes from skipping *redundant* writes, not from
  skipping repairs.

**An install that is *not needed* is not a *dropped* install.** The retry argument
above (condition 6) is about the port; nothing there applies to the agree case,
which has no pending effect to lose — and because the decision is taken inside the
array, an agreeing install also consumes no pending slot for a second cycle.

Condition 5b's residency test is exposed on the block surface as
`BPU.btb_resident(row, pc)` (next to `btb_install_allowed`) so the arm can be
pinned directly rather than inferred from a run; the stale-record comparison reads
the same window record.

**Target-slot consumption per §3.6/A-4.**

**`inst_size` is the 0/1 enum everywhere** (§1.2): `0` = 2 bytes, `1` = 4
bytes. After BAC §0.2(2) its **only** remaining job in this block is the
start↔key conversion at a domain edge (`key = pc + sz − 2`, `pc = key − (sz − 2)`);
no range endpoint needs a byte count any more, because every FT end is `key + 2`
for both sizes. Where bytes are wanted at all, they come from one helper and every
key / hash / index path consumes the enum directly. There is no raw-byte-size
alternative anywhere in the v2 model.

### 3.6 BTB_v2 — window-organized storage (self-contained, ADR-0047 §1)

Storage:
```
ways/set/index: entries[S_n] × ways W; entry = {valid, tag, records[cfg_slots]}
  # cfg_slots = FT_SIZE / minInstSize = 16
record (per 2B slot i): {valid, slot(4b), br_type(3b),
                         is_call, is_return, is_indirect, is_uncond,
                         inst_size(1b)}   # slot i IS the key: key = base + 2i, and
  # the branch's start is `key − (sz − 2)` (BAC §0.2(1)). Nothing is stored that names
  # a position twice: `pc` was never a field, and after §0.2 neither `pc` nor `key` is
  # one — the slot is the key and the key is the address every table uses.
  # inst_size: 0 = 2B, 1 = 4B (one convention everywhere — see §1.2)
per SET shared slot pool: targets[cfg_slots + 1] (addresses); record.slot → pool
  # DECLARED cfg_slots + 1 = 17, of which 16 are USABLE: pool index 0 is a
  # reserved NULL slot (a record with slot 0 has no target) and is never handed
  # out.  Occupancy is RECOMPUTED from the live records of every way on each
  # admission pass — no reference counts exist, so eviction, overwrite and flush
  # release slots with no bookkeeping.
  # A set may host `ways` windows, i.e. up to ways * cfg_slots = 64 slot
  # consumers at 4 ways, against a 16-slot pool.  Admission therefore evicts
  # ways (invalid way first, else LRU) until free_slots >= needed; a whole-window
  # rebuild may destroy the VICTIM's dense siblings — that is INTENDED, and the
  # assert is `needed <= cfg_slots`, not `<= pool`.  It may never destroy the
  # window being written: that was the pre-#76 reading of rule 2, and it is what
  # made two arrays fed by ONE atomic install disagree about a live window.
  # documented decision, not an assumption.
```
Indexing: `win = pc >> log2(FT_SIZE)`; **`index = win % num_sets`** (indexing
an aligned base with v1's `(base>>1)%sets` collapses all windows to set 0 —
must index the window number); `tag = (win >> log2(num_sets))` masked to
`cfg_tag_bits` (enforced; v1 stored it unused).

Admission (all in `up_process`, `_next_*` writes only):
1. group pending installs by `(set, tag)`; process in pending order; one
   merged window write per group;
2. way hit → per-record overwrite/insert (siblings untouched) — **absolutely**
   (#76 ruling 2026-10-08): the window being written is never the victim of its
   own write.  If the set's pool cannot satisfy `needed`, the slots are taken from
   OTHER ways, LRU→MRU, and the write lands in the same way with its records
   intact;
3. way miss → victim = first invalid way; else LRU→MRU accumulate evictions until
   `free_slots ≥ needed` (that victim's dense siblings die with it — intended);
4. `needed` = slot-requiring records new/without slot;
   `needed ≤ 16 = S` ⇒ hard-fail is an assert, never a drop.  The same bound is
   what makes rule 2's eviction always succeed: a window's own slot-holders plus
   `needed` are bounded by its `cfg_slots` cells, which IS the usable pool, so
   freeing every *other* way necessarily covers it.
Occupancy = recomputed from live records each pass (OR of `target_slot` over
valid slot-consuming records); therefore eviction/overwrite/flush release
slots with no bookkeeping. Random branch-demotion does not exist; v1's
LRU-tail victim becomes invalid-way-preferred (deliberate way-placement
delta — cycle counts may move, recorded at merge).

MRU: pending depth 1 (exactly one `window_req` per cycle is structural in
v2); `access` = pure read + buffered MRU; install visibility next cycle
(`pending → next → state`, v1 discipline). `flush` = clear all ways.

### 3.7 Reset
`_ghr ← 0` **in both `_state_ghr` and `_next_ghr`**; `ANB ← 1`;
`cur_bb_idx ← INVALID`; hist list + all checkpoint
SRAMs cleared; cPred counters weak-not-taken/weak-taken per table convention;
RAS zeroed; BTB invalid; walk/update latches cleared. First `predict_ft`
allocates row₀ with ckpt 0 (BAC §3.5 pairing).

### 3.8 `resolve()` — the training event (ADR-0048)

**The only predictor-training site in v2.** One call per resolved branch,
correct and incorrect alike. It writes counters and may install a BTB entry; it
mutates **no history** (A4: the FT's speculative advance happened at predict;
the corrective at §3.4 repairs it).

```
resolve(ev):
  R = rows[ev.bb_idx]
  ASSERT R live and reachable-from-head      # §6 failure law; raises in BAC
  resident = (window(ev.pc) == R.ft_wbase) and bit(R.ft_bitmap, off(ev.pc))
             # ROW-level residency: a property of the anchor row's bitmap, and the
             # training predicate only. 5b's agreement test is the array's job.
  arms     = ev.taken                                        # §3.5 condition 1
  if class(ev) is conditional and (resident or arms):
        skip = resident and not ev.mispredict              # ADR-0050 D4's filter,
               and bit(R.sat_bitmap, off(ev.pc))           # applied at §3.8's D6
        if not skip:                                       # decision, not a hint
            cPred.train_req{ key  = _last2byte_key(ev.pc, ev.size),
                             taken = ev.taken,
                             ckpt_idx = R.ckpt_idx }       # I1/H0-reader, unchanged
        else:  count the EVENT as filtered and address no counter table
  if arms:
        §3.5 conditions 3-6 → btb_update_req(...)       # port-polled; the array
                                                        # applies 5b on the write
```

**A training EVENT and a training WRITE are two things (ADR-0050 D6).** The event is
always counted and always releases/installs whatever it owes; the *write* is what the
filter withholds, and it withholds it **before the table is addressed**. Deciding inside
a table would need that table's read-modify-write — the read is a port access, and it is
the access this §3.8 port budget has never charged — so a late decision saves a write
nobody contends for and buys nothing. The three conjuncts above are load-bearing:
`resident` because `off(pc)` clamps an out-of-window PC to slot 0 (the same hazard §3.5's
residency primitive exists to close), and `not ev.mispredict` because it is both the
exemption and the direction source — on a correct prediction the direction the row took
IS the resolved one, which is why neither the row nor `train_req` carries a direction
field. `R.sat_bitmap` is that same row direction (§2.1).

**Why `R.ckpt_idx` is the right image for *any* member.** `batch_lookup` reads
`_state_ghr[tid]` **once** and derives every member's index from that one image,
and I1 asserts the row's stored image equals the live register at predict. So
`row.ckpt_idx` + `_last2byte_key(pc, size)` reproduces the predict-time index of
an interior member exactly as it does the terminal's — which is what makes
"every resolved member trains" need no per-member state, and no exception to
§2.1's pointer-only-row rule.

**Conditional-class gate (A2).** An always-taken class is forced taken
"regardless of what its counter says" (§0 note 7), so a counter written for
`DirectUncond`/`CallDirect`/`Return` is unreadable: those classes install
(conditions 3-4) and never write cPred.

**The predicate in full:**

| Case | Trains cPred | Installs BTB |
|---|---|---|
| Resident member, correct NT | **yes** — pulls toward weak-NT | no (condition 1 fails) |
| Resident member, correct taken, record **agrees** | **yes** — **saturates** | request issued, **write suppressed** (5b, in the array) |
| Resident member, correct taken, record **stale** | **yes** — **saturates** | request issued, **write repairs the cell in place** |
| Resident member, correct prediction, `sat_bitmap` bit set | **event counted, write withheld** (D6): the request is never issued, so no counter table is addressed and no port is claimed | per 5b, independently — the install leg is not filtered |
| BTB-miss, resolves taken | **yes** — seeds the counter the install asserts | yes (allocate) |
| BTB-miss, resolves NT | **no** | no |
| Always-taken class | **no** | yes (conditions 3-4) |

**Ordering.** `resolve` is processed **before** §3.4's corrective within a cycle
(R5, one sequential chain — §4.6). This keeps the anchor image alive at training
and is what makes the raise in §6 report a bug rather than a race. It also means
an older branch's corrective can be seen *after* a younger branch already
trained; that pollution is accepted and counted (§6, Consequences).

**Ports: 1R1W, read-first, counted (R11/R12).** Predictions now contend with
resolves in the same cycle. A same-cycle read+write to the same counter index
gives the predict the **old value of the array** and the write does not land in
that cycle — an SRAM's behaviour, and the same convention as §3.5's "visibility
1 cycle after accept". **ADR-0050 D3 completes the sentence the previous edition
left aspirational:** the write is not merely delayed by one cycle, it is retained
in that bank's `cpred_train_buf_depth` buffer until the bank can serve it, and
while it sits there §1.6.2's reads answer from the merged value rather than from
the stale cell. Before D3 the model described a deferral it did not perform: the
census counted the oversubscription and the write landed in the same cycle anyway.
Collisions are counted, never asserted, and a FULL BUFFER refuses rather than
dropping (D5: a lost counter update has no recovery path). This budget also fixes
ADR-0021 §5's in-flight accounting. **ADR-0057 (landed 2026-11-26) splits the
presentation width from the consumption width.** Presentation at the BAC
boundary is `IssueWidth_Branch` per cycle **machine-wide**, metered by BAC's
per-thread train buffer (BAC v2 §3.2); this block's internal consumption is
unchanged — one resolve per thread per pass into the depth-1 per-thread
arrival skid — and `_do_resolve` itself is unchanged. **Resolve readiness is
per-thread** (`resolve_rdy` per tid, §3.8 callees below): one thread's
occupied arrival skid no longer blocks another thread's drain. The
pre-ADR-0057 all-threads reduction of readiness — and the
"`IssueWidth_Branch = 1`, so one resolve per cycle" sentence this paragraph
formerly carried — are superseded. The arrival
skid and the port buffer remain different facilities with different laws, the first
guarding a queue a caller can be refused into and the second a port cycle the
array cannot invent.

**BAC-facing callees (ADR-0057, landed 2026-11-26; stated here, with the
training event they serve).**

- **Train filter query** (`train_filter_query`): evaluates the ADR-0050 D6
  predicate against the **live row** the resolve names and returns
  `{counter_write_owed, install_owed, tage_work_owed}` — counter write owed
  when the event trains (conditional class ∧ (resident ∨ taken)) and the D6
  skip does not apply; install owed when taken ∧ `update_btb_at_resolve`;
  TAGE work owed when a conditional class meets a configured TAGE engine (so
  under TAGE the filter drops nothing). An unreachable or invalid anchor
  answers **all-owed** — the query never drops on uncertainty; BAC
  anchor-validates separately and raises there. It is a **pure read**. BAC
  calls it at training presentation and at companion receipt (BAC v2 §3.2);
  the drain-time re-application of the predicate inside `resolve()` above
  remains the **authoritative** application.
- **Per-thread resolve readiness** (`resolve_rdy_tid`): a pure read answering
  whether that thread's arrival skid is free (see the Ports paragraph).
- **Released-rows record** (`released_rows_tid`): this block **holds** a
  per-thread set of released history-row indices. It is written at exactly
  two release sites: commit catch-up release (the freed head index) and
  squash truncation (exactly the **strictly-younger** set — the squash's
  anchor row is **never** recorded, as its squash does not free it). BAC
  reads it through the consume-on-read pull callee `released_rows_tid`,
  which returns the set and clears it. The record is **held state**, not a
  one-cycle pulse: an unconsumed record survives arbitrary cycles, because
  BAC's tick may precede this block's pass in the release cycle, and a
  buffered training anchored to a freed-and-reallocated row is the window
  the record exists to close (BAC v2 §3.2, release invalidation).

**Not a source of resolves.** Faulting branches (`fault_detect`) never reach
here — the backend gates the whole verdict on `not bundle.fault_detect`. A trap
suppresses pending resolves at the producer (Commit — the `TrapPending`
gate, kept by design under ADR-0057). Commit is the only wrong-path
authority at assembly; BAC is the second legitimate drop site, for exactly
the two counted classes of ADR-0057 §6 (the filter verdict and the buffer
shed). WriteBack's pre-scan and squash-boundary filter already discard
wrong-path completions before an event exists.

### 3.9 Finalize and retry — multi-cycle configuration (ADR-0049 §5/§7)

**Stage 1 allocates nothing.** It reads L1/L2, batch-predicts on the lookahead
views, forms the provisional FT and records
`{in_flight_id, window_base, tag_image, saved_tos}`. It mutates lookahead state
only (§1.8's identity law).

**Finalize (strictly in order, one window per cycle).**

```
finalize(w):                       # w = oldest in-flight window
  if pools_short or ftq_full: STALL finalize; deassert ready   # no predict reject
  if (terminal_idx, end_pc, pred_target)_L2 != (…)_provisional:
        RETRY:  lookahead views ← front; kill w and every younger window
                (and BAC's younger in-flight window records, §1.8)
                REPAIR both arrays for this window:
                    L1 ← L2 window fill            # the §3.9 fill line
                    L1 ← L2 per-member counter install, at w's carried image
                re-form w from the L2 results already computed  # no 2nd lookup
        return                     # w re-enters stage 1 at the L2 shape
  allocate  BB row + per-predictor checkpoints FROM w.tag_image
            # TAGE checkpoint: also takes raw P from the pre-advance front
            # (the H_i/GHR come from w.tag_image); see §1.6.2a §7
            # the row is created at the BB's FIRST finalize (ANB set by the previous
            # BB's member-bearing FT), and a later window of the same BB — which is
            # branch-less, so it reads no counters — reuses front_cur_bb_idx
            # unchanged. Its carried image equals this one, because a branch-less
            # window pushes zero bits (§0 I1's multi-cycle clause)
  advance   front GHR with the FINAL direction bits and the TAGE path with
            the FT's final branch keys, program order
  absorb    the terminal's RAS operations into front RAS
  emit      the FTQInsertReq-shaped finalized record (§1.8)
  drop      w's in-flight record
  if L2_hit and L1_miss: L1 ← L2 fill        # capacity-driven, INDEPENDENT of the
                                             # retry decision above
```

- **A retry that repairs nothing is a re-do, not a retry.** The re-entry is BAC's
  (`§1.8`'s `retry` row), so the re-formed window comes from a fresh stage-1 read, and
  the only thing that can make that read answer differently is a repair of the array
  that was wrong. Both are therefore named: the BTB window fill, and a **cPred `L1 ← L2`
  install of the members the L2 stage just read**. Measured on `median` at shipped
  L1/L2 capacity with the counter arrays unbanked, all 495 disagreements are of the
  second kind — the two arrays hold the identical record set and the two *tables*
  disagree about a direction (`member_disagreements = 693`, zero whole-window BTB
  misses) — so the counter install, not the window fill, is what closes the loop there.
  A disagreement about a record L1 lacks is the first kind, and the window fill closes
  it. Nothing in this list is a third lookup: the installed values are the L2 stage's
  own, carried from the read it performed to form its triple.
- **A counter install is a WRITE, not a read-modify-write.** That is the whole
  difference between it and a training occurrence (§3.8, R9): it charges the bank's
  write port and no read port, so it cannot be starved by a prediction and needs no
  place in a deferral buffer. §3.9's `fill → update` priority is what orders it against
  a training write claimed on the same bank in the same cycle, and the install is the
  one that keeps the port.
- **The install is keyed by the window's own history image, never the live register.**
  §0's H0-reader rule moved from a train to a fill; it is also why the repair converges
  rather than merely differing.
- **`lookahead ← front` is exact, not approximate, and the reason is the same
  "oldest window" law below**: every elder finalized either because its provisional
  triple *matched* L2's **or because L2 abstained** (2A.7e), and both arms emit the
  triple the record already carries — so its pushed bits equal its final bits, and the
  front view already equals the image the retried window captured. Killing that window
  and every younger one is what makes the restore erase exactly the speculative pushes.
  The exactness therefore does **not** depend on L2 agreeing; it depends on finalize
  re-deriving nothing of the shape. Were the abstention arm to substitute L2's
  no-terminal triple instead of adopting stage 1's, this argument would break and the
  restore would erase too much.
- **An L2 that carries nothing for the window ABSTAINS; it does not answer
  "fall-through" (2A.7e, ruling 2026-10-08).** The compare needs two answers. When
  L2's window is empty, finalize adopts the record's own (stage-1) triple, emits it, and
  counts the arm in `l2_abstain_fallback`; **no compare runs and no retry is raised**.
  The alternative — treating an empty L2 as a negative answer — makes every such window
  a shape veto whenever stage 1 nominated anything, and because §3.9's refill runs only
  on a non-empty L2 answer, nothing in the model could clear it: measured at
  `L1 8 / L2 4` ways, 6,551 shape retries performed **zero** fills and the run did not
  halt. Progress is then structural rather than a property of the arrays: the emitted
  path is a decision, the branch it skips resolves, and a resolve installs atomically
  into **both** arrays, so L2 regains the window.
  What an abstention is NOT: a licence for the arrays to diverge. A window L1 holds and
  L2 does not is still a violation of ADR-0050 R11's write and capacity laws, and
  `l1_subset_violation` still samples and still must read 0 — the abstention arm makes
  that state survivable, which is a robustness property, not a permission.
  Measured consequence worth knowing: on `rv64uziccid-p-ziccid --l2 2` the arm covers
  3,792 of 4,786 finalizes, because most windows miss BOTH arrays and their "match" was
  an agreement between two nothings. The denominator law is therefore
  `triple_compared + l2_abstain_fallback == finalize_count + retry_total`.
- **The kill set is one law with two causes.** A squash or a front reset voids the
  in-flight set because the path died; a retry voids it because the shape was vetoed. Both pay
  the transport's `voided` census, and only a squash also discards an already-emitted
  finalized record — a retry's elders are all on the committed path (§1.8, and BAC §4.6's
  "nothing younger than the retry point had finalized"), so the skid entry survives it.

- **The triple subsumes every trigger.** I-B (a predicted-taken conditional *must*
  be the terminal) turns a direction disagreement into a shape change, so no
  per-member direction vector travels from the L2 stage; the only non-shape
  difference is a target for the same terminal.
- **The L2 triple is formed over the FT's own range.** The probe is window-granular
  (§1.8's "same window key, same cycle") while `w` is an FT, and §3.3 filters the window
  read by the FT's start PC — **on the key**, because after BAC §0.2(1) the key is what a
  slot addresses. So the records that may enter either triple are those whose key is **at
  and after** that PC: a branch keyed behind it is not a member of this FT on either
  stage. Counting one is a disagreement the model introduced, and it is not hypothetical —
  a compare that omits the filter reports a difference on every mid-window FT entry while
  both arrays hold identical records. **The equality case is a member, not an artifact**
  (§0.2(5)/(6)): a key exactly at `start_pc` is the first granule of this window, which is
  a 32-bit branch whose two leading bytes were fetched by the previous FT. Excluding it
  would drop a real member of this FT, and this is the one place where the same arithmetic
  comparison changed meaning when the placement changed.
- **`hist_full` is not a reject here.** Pools-short stalls **finalize** and
  transitively deasserts `ready`; §3.1 step 0's side-effect-free reject is a
  one-cycle mechanism and does not apply, because a window that cannot finalize
  never touches committed state — the anchor-chain hazard it was written to avoid
  cannot arise.
- **Kill set:** a commit **squash** or a **front reset** voids all in-flight windows
  (the second name here was Fetch's **resteer** until ADR-0052 D16 #116 deleted the leg —
  BAC §1.4).
  A **resolve does not** — it trains a committed-path FT and disturbs nothing
  (§3.8 unchanged).
- **No allocation rollback exists** (nothing to roll back), so **I2/I4's 1:1
  accounting keeps its strict form**: every allocation is on a committed path.
- **Anchor law moves stage, not substance** (§1.4): the row a squash or
  resolve names is one **finalize** created; `_anchor_or_fail`'s rules — name it
  or fail the run, never derive it from the flush set — are unchanged.
- **Write priority** on a shared port: older squash → younger squash → **L1
  refill → L1 update** (the middle name was the fetch resteer until #116 deleted it,
  BAC §1.4). **The four names are not four contenders for one port
  (2A.6 T7d, 2026-10-08).** The first two are **history-StorageManager** writes — a
  squash trains the path history and never addresses a BTB or counter
  cell, which is why they appear in no array's port census and why this file's
  `_anchor_or_fail` and §1.6.1's install path are the only writers L1's write port
  ever sees. Only the last two contend for an array port, and only they are
  measured (`btb_l1_fill_port_lost`, `fill_train_composed` / `fill_train_deferred`).
  Reading the row as a four-way arbitration was the error this note closes: it
  asked a sweep (#56) to order writers that cannot meet.
  Dropping an *update* is safe because the refill path
  recovers it on the next mismatch; a **fill** is never dropped, because a record
  L1 lacks is invisible to L1 forever. **L2 is authoritative**; `L1 ⊆ L2` holds by
  allocate-always-in-L2, so L1 eviction never loses a branch.
- **Retries target the oldest in-flight window only** — this is what makes
  `lookahead ← front` an exact restore rather than an argument.

## 4. Timing Information

### 4.1 Prediction Path (Critical, single-cycle BPU)

```
Cycle N:   BAC up_tick calls, in fixed order (all callee-comb, same tick):
             btb_window_req   → BTB_v2: aligned-window SRAM read;
                                MRU update buffered (depth-1)
             predict_ft       → BPU entry: ANB==1 ? allocate
                                  (row idx + ckpt idx return synchronously,
                                   state applied at this pass's update;
                                   ckpt.ghr := live _ghr read NOW)
                              → keys[_last2byte] → cPred.batch_lookup_req
                                  (≤8 pure counter reads at the SAME _ghr, I1)
                              → terminal select → target mux
                                  (RAS push/pop, iPred lookup — ck idx
                                   returned sync; row.rasCkIdx/indCkIdx
                                   via buffered write_entry)
                              → cPred.update_hist_req × k (pending array)
                              → ANB ← 1 (ending FT only)
                              → resp readable same cycle:
                                  {bb_idx, taken_mask, terminal_idx, pred_target}
           BAC → FTQInsertReq (registered)
Cycle N, later in the SAME tick (composition order, §4.6):
           <SM>.up_process drains allocs/write/MRU;
           cPred.up_process drains the k pushes into _next_ghr
Cycle N @update_ff:  _ghr ← _next_ghr  (= H₀(BB_n)<<k | bits);
                     row/ckpts become visible state
```

**Sequencing inside Cycle N:** the window read must precede `predict_ft`
(its records are the request payload); steps 1–6 of §3.1 are one
combinational chain with no intermediate latching; RAS/iPred access the
terminal only, so they serialize behind terminal select (as v1 with
`requiresBTBHit=true`). No operation in §4.1 spans two cycles except the
`_ghr`/SM effects described above.

### 4.2 ANB Allocation and H₀ Visibility (normative)

```
Cycle N+1: first FT of BB_{n+1} calls predict_ft:
           entry sees ANB=1 and pools cover → allocates row+ckpt;
           ckpt.ghr = live _ghr — exactly the value N's @update_ff committed
           above → I1 holds at every attempt;
           cur_bb_idx := row; ANB := 0; the call then proceeds normally.
           Pools short → hist_full reject (side-effect-free). No FT forms,
           so no push occurs, so _ghr is FROZEN; retry at N+2 stores the
           same, still-correct value. Allocation may be late, never wrong.
```

### 4.3 Update Path (Commit Release; Non-Critical)

```
Cycle M:   a retiring instruction whose bb_idx ≠ head → BAC P2 → update_req buffered
Cycle M, up_bpu_comb step (≤1 event/tid/cycle):
             commit mode: cPred.train_req{key, pred, ckpt=row.ckpt}
                          on disagreement: hist.release_head + ckpt releases buffered
Cycle M+1 @update_ff: row + ckpt slots free → pool headroom
             (a waiting hist_full reject succeeds at M+1 at the latest)
```

### 4.4 Squash Path

```
Cycle S:     squash_req → squash_resp computed immediately (O(1))
             type=1: set_ghr_req(g'), ANB←1 buffered   [train_req DELETED here
                     — ADR-0048 §3.4-1; training is the resolve event, §3.8,
                     which drains EARLIER in the same pass (§4.6)]
             type=0/1: hist/cPred/RAS/iPred squash_to buffered (tail update)
Cycle S, update pass: truncations applied; _next_ghr ← g'
Cycle S+1 @update_ff: _ghr = g' visible; younger slots enter background free
             (multi-cycle, non-blocking — v1 behavior)
Cycle S+1:   first post-redirect FT may call predict_ft; ANB entry-alloc
             stores g' (i.e. the redirected BB's H₀) — §4.2 pattern
```
BAC-visible redirect latencies unchanged from v1 §4.4: commit 2 cycles
(N signal → N+1 squash+FTQ flush → N+2 Running), decode 1; the fetch resteer's 2 and
its ack-pulse rule went with the leg (ADR-0052 D16 #116, BAC v2 §1.4).

### 4.5 Checkpoint Restore Latency

| Operation | Latency |
|---|---|
| `squash_to` tail update (all lists) | 1 cycle |
| sub-predictor state restore (`_ghr` ← ckpt / `set_ghr`) | 1 cycle (visible at next ff) |
| background entry free | multi-cycle, non-blocking |
| corrective add-on (train + g' compute) | same tick as S (buffered) |

### 4.6 Scheduling edges (NORMATIVE — the complete list)

**These are the BPU-internal edges in full.** There is no "inherit the rest
from v1": v1's spec has no scheduling-edge section, so nothing was ever
tabulated there to inherit. Any edge not listed here does not exist.

```
# Intra-cPred order (normative): within cPred.up_process —
#   update_hist → set_ghr → squash_to → train
# squash_to performs NO register write, so the corrective's g' (set_ghr)
# cannot be clobbered. truncation-only is the rule, not an ordering accident.
# NAMING (2026-09-24): `cpred.chkpt.up_process` below is the CHECKPOINT SM's
# pass (list alloc/free — the ADR-0044 family). cPred's REGISTER drain pass is
# `cPred.up_process` (the M-edge target two lines below). They sit on OPPOSITE
# sides of `bac.up_tick`; conflating them puts the register drain before the
# calls it must drain and makes the corrective's g' miss its own alloc cycle.
U(cpred.chkpt.up_process) < U(hist_buf.up_process) < U(ras.ckpt.up_process)
    < U(bac.up_tick)                       # ADR-0044 Part 1 family
M(btb.window_req|update|flush)  < U(btb.up_process)
M(cpred.update_hist|train|squash_to|set_ghr) < U(cPred.up_process)
U(up_bpu_comb) < U(btb.up_process)         # resolve-path BTB installs (ADR-0048)
```

**No new edge is added for `resolve_req` (ADR-0048 R5).** The resolve is a
*branch inside* `up_bpu_comb` — the single `@update_once` that also runs
predict, corrective and commit — so "resolve before corrective" is a
sequential-statement order inside one block, **not** a scheduling edge between
two. It is deliberately not a second `@update_once`: a second block would need
`U(resolve) < U(corrective)` edges across the M-edge list above, and that is
exactly the shape that produced the cyclic-ordering defects of Traps
#14/#16/#17. If the resolve ever has to become its own block, that is a plan
gap to report, not a local refactor.

The first block is what §4.1–4.2 ordering ("fresh pool view at BAC tick",
"register frozen while rejected") relies on.

**Parent-level edges — required, not optional.** `up_bpu_comb` above is the
BPU's `@update_once` (named `up_process` in the v2 model, `up_bpu_comb` in v1).
The BPU's own `M(<callee>) < U(up_process)` edges are **necessary but not
sufficient**. TWO composition edges must be added:

```
U(bac.up_tick)    < U(bpu.up_process)      # by the parent of BAC+BPU (Frontend)
U(bpu.up_process) < U(cPred.up_process)    # by the parent of cPred (the BPU)
```

**Edge 1.** Without it the same-tick behaviour is schedule-dependent — the
register the ANB entry reads (`H₀`, §4.2) can be observed pre- or post-commit
depending on the seed. Verified empirically: **removing that edge makes a
multi-seed sweep diverge (one seed's allocation trails the others by a
cycle)**; with it, the seeds agree exactly.

**Edge 2 (2026-09-24, `rv64ui-v-beq` I1 investigation).** This is what makes
§4.1's "cycle N, LATER in the SAME tick … `cPred.up_process` drains the k
pushes", §4.4's "cycle S update pass: `_next_ghr ← g'`; S+1 `_ghr = g'`
visible", and I3's "committed at N's update pass and visible at N+1" achievable
at all. The corrective's `set_ghr_req(g')` is issued *from* `bpu.up_process`;
the `M(cpred.set_ghr) < U(cPred.up_process)` edge does **not** buy the
caller-before-drain ordering (measured: both M-edges present while the
composition placed the drain first), so the explicit `U<U` edge is the only
enforcement. Without it the ANB entry-alloc at S+1 reads a `_state_ghr` one
corrective behind and the redirected BB's row stores a stale H₀. Measured
consequence of the free placement (edge absent): 239/888 correctives trained a
*different counter cell* than the one they predicted from; adding the edge:
type-1 mispredicts 888→153 and cycles 35220→15508 on `rv64ui-v-beq`, all
stale-train violations → 0. Edge 2 has no unit-level symptom either (the
221-test BPredUnitV2 suite passes under both placements), so — like edge 1 —
it is stated normatively rather than left to the caller.

### 4.7 Speculative History Update Timing

| Structure | Speculative update | Checkpointed | Restored by |
|---|---|---|---|
| cPred `_ghr` | k pushes at predict, land N+1 (§4.1) | per row ckpt (H₀) | squash_to / set_ghr |
| RAS | push/pop at predict (terminal) | per row `rasCkIdx` | squash_to + §3.4-6 re-apply |
| iPred | spec_update at predict | per row `indCkIdx` | squash_to / correct |

## 5. Major Data Flows

### 5.1 Predict (normal BB boundary) — see BAC §5.1 cycle table; BPU side:
`entry alloc(row n+1, ck=H₀) → batch lookup → terminal → RAS/iPred →
row.rasCkIdx write → pushes → ANB`.

### 5.2 Commit release
`update_req(bb_idx, ①/② mark)` → row free (hist + ckpts) once (I4).

### 5.3 Corrective
§3.4 in full; register re-advanced exactly via the derived `k_cnt` (from
`R.ft_bitmap`); ANB re-armed; younger rows (incl. poisoned successor)
truncated; the corrected branch is promoted to its BB's end (R2), so Z's own
marked retire releases the row it inherited.

### 5.4 BTB-miss branch lifecycle
No decode interaction at all (v1 type-2/Case-3 deleted): Z carries
`{bb_idx=row of its BB, pred=NT}` from attach — no `k_cnt` rides (derived at
the corrective from the row bitmap); not-taken resolve →
nothing; taken resolve → §3.4 (trains at I1 image — the bug that motivated
this session's pivot is structurally impossible: the stored image *is* Z's
lookup image).

### 5.5 Stall/backpressure
`hist_full` reject ⇄ formation hold ⇄ release/squash frees a slot ⇄ retry
succeeds — no other backpressure exists in v2 (v1's per-SM rdy tangles
collapsed into I2's single pending-check).

## 6. Control (derived) states, transitions, reset

| State | Condition | Behavior |
|---|---|---|
| Ready | ANB=0 or pools cover | accepts `predict_ft` |
| Stalled | ANB=1 ∧ pools short | `hist_full` reject; BAC holds; recovers on any release/truncate |
| Draining / Drained | rows+ckpts outstanding / all empty | as v1 §6.1–6.2 (transitional semantics identical; **Busy is deleted in this configuration** — there is no pipe to fill. The multi-cycle configuration reintroduces `Busy`/`idle` per §6.1 and ADR-0049 §8) |

### 6.1 Multi-cycle configuration — added states (ADR-0049 §8)

| State | Condition | Behavior |
|---|---|---|
| Busy | an accepted window is still in flight | `ready` stays asserted until the bound; stage 1 runs at 1 window/cycle |
| **FinalizeStall** | pools short **or** FTQ full | finalize holds; `ready` **deasserts**; stage 1 keeps filling to the bound, then stalls. **No predict reject exists in this configuration** (§3.9) |
| Retrying | one cycle | `lookahead ← front`, kill the oldest in-flight window and every younger one, re-form from the L2 results already computed. Never a squash of committed state |

- **Bound:** `in_flight ≤ predict_latency × maxFTPerCycle`, with `maxFTPerCycle = 1`
  — so the bound, the latency and the skid depth are one number.
- **Response validation** is an occupancy test on the in-flight slot (§1.8's
  identity law); responses for windows killed by a retry or a squash are dropped,
  and a global squash clears the skid and all in-flight records.
- `Busy` exists **only** here; §6's table remains the one-cycle truth.

**Failure modes (ADR-0048 §6).** Three conditions are **raises**, not states,
because every legitimate path that could produce them is filtered upstream: a
`resolve_req` (§1.7/§3.8) naming a row that is absent, the no-anchor sentinel,
or unreachable from the head — validated in **BAC**, by the same `_anchor_or_fail`
the corrective uses, so the message names the producing stage; a stale
`(rob_idx, gen)` tag at Commit's ROB join; and a `resolve_req` that arrives
*behind* the corrective for its own branch, which the ordering §1.7's producer
chain now rests on — slot co-presentation, Commit's assembly order, and BAC's
resolve-first leg order, with the winning mispredict's training riding its
squash slot — makes impossible by construction. WriteBack's pre-scan and
squash-boundary filter discard wrong-path completions **before an event
exists**; Commit is the only wrong-path authority at assembly (its
younger-than-boundary drop is counted, Commit spec §3.7.1), and BAC is the
second legitimate drop site, for exactly the two counted classes of
ADR-0057 §6 (the filter verdict and the buffer shed).

Reset/init table: §3.7. Quiescence: `drain_complete` = hist empty ∧ ckpt
lists empty ∧ no ANB pending allocated-unreleased row (all-1:1 accounted:
`alloc_total == rel_commit + rel_squash` — v1 leak assert carried as a §6
test).

**Required TDD anchors (§6.5).**

| Test | What it pins |
|---|---|
| **branch-dense microbench** — two 2B conds inside one aligned 32B window | that a **k≥2** FT is formed at all; every v2 mechanism fires only at k≥2, so without this the folding path lands untested |
| multi-member all-NT FT | `ft_bitmap` written; `ANB←1`; BB ends at the window edge |
| `k_cnt` derivation | a corrective's `g'` for Z behind k leading members equals `(H₀ << (k+1)) | taken` |
| **I-B violation** | a taken cond **must** be a terminal, so no member below an offset may have pushed 1 (assert the property at formation) |
| bitmap write isolation | BB_{n+1}'s alloc does not disturb BB_n's `ft_bitmap` (I-E), and a pre-Z member trained after BB_{n+1} began predicting still reads BB_n's image |
| reachability assert | a squash at an in-range-but-unreleased anchor **fails** rather than silently no-op'ing (R15) |
| no-drop | a `squash_req` under `rdy()=False` is retried (R9), never discarded |
| per-member train | every member of a multi-member FT is trained, **once per member, by its own resolve event** — presentation is `IssueWidth_Branch` per cycle machine-wide, metered by BAC's train buffer, and this block consumes one resolve per thread per pass (§3.8's Ports note), so the member's own resolve event remains the unit of training, never a batched vector. The member's index is §1.6.2's **normative** rule — one shared `ghr` for the whole batch, per-member differentiation coming from `group_i` and the `slot_i` fold, i.e. from the member's own PC. **`H₀ << k_i | 0^k_i` is NOT an index expression** and must not be read as one: it is §3.4-2's GHR-repair formula, which folds the older members' outcome bits into the *history register*, a different object from the *counter index*. Written **only** by the resolve event (§3.8, ADR-0048 — the train modes this row once named are deleted) |
| **index-rule pair** | two arithmetic properties of `_counter_index`, per cPred: **all-4B reachability** — N distinct 4B branches map to N distinct indices (kills any rule that drops `>> cfg_inst_shift`), and **in-group distinctness** — the two 2B slots of one 4-byte group never share an index (kills any rule that drops the `key[1]` fold). Pinned as arithmetic tests because weakening either term is *silent*: the counters still read and write, only accuracy moves |
| **composition-order sweep** (2026-09-24) | across a `PYMTL3_SCHED_PERM_SEED` sweep: `i1_violation == 0` AND seed-identical cycle/commit counts — pins the two §4.6 parent edges. Required because the block suites pass under the WRONG drain placement (unit tests are schedule-blind to edge 2; measured 2026-09-24) |
| **training-write filter** (ADR-0050 D4/D6/R5) | the row's `sat_bitmap` is a CONJUNCTION over the provider tables with BOTH terms tested against the row's own direction, and a set bit costs no access at all. Pinned as four separate claims: a filtered event leaves the table unaddressed (a `rdy()` spy must not see a request) while the event is still counted; a mispredict is exempt even on a saturated cell, and an out-of-window PC may not borrow slot 0's bit; one unsaturated table clears the shared bit and both legs then write; and **opposite** saturations (L1 at 3, L2 at 0) must clear it too — under a per-table direction they AND to 1, the write that could move the cell is withheld, and the bit that its own value set keeps it withheld (a latch, not the one lost step a stale bit costs). Mutation-checked: sampling the L2 term against L2's own direction fails the last pin |

**No-fallback posture (R15).** These are **assertions that fail the
simulation**, not tolerant paths: `alloc_total == rel_commit + rel_squash`;
every `squash_to` anchor passes `hist.is_reachable` **before** the call (§2.2);
`rdy()=False` is always retried and never dropped (§1.4). There is no
back-compatibility shim and no silent fallback anywhere in v2. The SM's own
tolerant no-op is left untouched because it is shared with FTQ/LSQ/ROB — the
BPU's pre-call assert makes it unreachable from this block.

## 7. Design Parameters

| **filter's latch immunity, and its exact scope** (2A.6 T7b B2b, 2026-10-08) | Sampling each table against its **own** direction would let one member freeze both tables' writes forever (a saturated cell cannot move, so the bit that withheld the write stays set) — that is why the bit is a conjunction against **one** direction. For a conditional cell the two ideas collapse into one: "saturated in D" and "predicts D" are the same fact (`taken ⇔ value ≥ 2`, saturation `== 3` / `== 0`), so `L1=3 / L2=0` **is** a direction disagreement, and on a member this FT can train a direction disagreement moves the terminal — which is §3.9's veto, and the veto repairs the pair at the same finalize. **A skip can therefore never fire on a pair that exists when the bit is taken.** The claim stops there and must be read no further. The bit is taken at finalize and applied at retirement, and a counter moves only at a resolve **of its own key**, so a pair can appear in that gap by exactly two routes: the same branch resolving again from another row (a repeat), or a different PC whose `(key ^ fold ^ ghr)` lands on the same cell (an alias — the thing R10's bank field and S21's fold bound). Then the withheld writes land on a state that would not have set the bit. That residue is **bounded, not eliminated**: the next finalize grades the two tables in opposite directions, vetoes, and repairs. The two arms of the fork are pinned in `test_bpu_v8d_train_filter.py`, together with the row-level check that the reachable saturation combinations are not opposite pairs. So: a per-table reading can latch a member; the merged reading cannot; and a stale snapshot cannot outlive one more finalize. |
| Parameter | Default | Description |
|---|---|---|
| `FT_SIZE` | 32 | Window; asserted equal BAC/BTB (single source) |
| `minInstSize` | 2 | slots = 16 |
| `cfg_ft_max_branches` | **16** | Slice cap = `FT_SIZE/minInstSize` (all FT slots may be NT members) = max corrective shift; no `k_cnt` field exists — the derived local is **5 bits** = `ceil(log2(cap+1))`. At this default the over-cap split is unreachable |
| `numThreads` | 1 | per-tid everything |
| `BBRowDepth` (hist) | ≥ max in-flight BBs ≈ FTQSize + ROB-span/FT…; default 32 | rows, not branches — ≥ 2× cheaper than v1's per-branch depth for the same coverage |
| `CkDepth` (cPred) | = BBRowDepth | 1:1 with rows (I2/I4) |
| `RasDepth / RashistDepth / IndHistDepth` | 32 / as v1 | unchanged |
| `btbWindows` × `ways` | 64 × 4 | = v1 coverage (512B PC tile) at window granularity |
| `cfg_tag_bits` | 16 | enforced |
| `requiresBTBHit` | true | unchanged |
| `updateBTBAtResolve` | true | composed default (§3.5). **Renamed from `updateBTBAtSquash`** — ADR-0048 R6 moved the install to the resolve event, so the old name became false on the day it moved |
| ~~`cfg_cpred_train_mode`~~ | — | **DELETED (ADR-0048).** One writer (§3.8); `commit` mode was never constructible, and the "`commit` required for TAGE" rationale is void (§3.3, ADR-0048 §4) |
| `cpred_table_ports` | `2R1W` (L1) / `1RW` (L2), **per bank** | §3.8/§7: one batch read + one train write per cycle. The **bank count is the throughput term**, not the port width: a batch read of `k` members is served as one counter per bank in the same cycle, and a second training write in the same cycle is conflict-free only when the two members fall in distinct banks (§1.6.2's bank field, the R10 fold `(group ^ (slot_parity << (b-1))) & mask` — raw PC bits, the member's own PC, which is what makes one FT's members land in different banks *by construction*). **Read-first**, collisions counted not asserted; on a `1RW` bank read-first is a REFUSAL of the train rather than a report of contention, and the `cpred_train_buf_depth` row below states what happens to what is refused. The write side is bounded per thread by this block's consumption — one resolve per thread per pass (§3.8) — not by the presentation width: presentation at the BAC boundary is `IssueWidth_Branch` per cycle machine-wide, metered by BAC's train buffer, so same-cycle writes beyond one per thread arise only across threads, where the bank count above remains the throughput term. **A filtered event claims neither the W port nor the RMW's read** (ADR-0050 D6): the omission is decided from the row's `sat_bitmap` before the bank is named, which is the only placement where it saves an access — the read the RMW performs is the access this row has never charged, and D6 is what makes that charge |
| `bpuLatency` | 1 | **fixed for the one-cycle configuration.** The multi-cycle (L1/L2) configuration replaces it with `L2Enable` + `predict_latency` and an L1 stage of 1 cycle — §7.1, ADR-0049 §12 |
| `instShiftAmt` | 2 | cPred key path only; BTB uses FT_SHIFT=5 window math instead. It sets the counter table's group granularity to 4 bytes; the slot fold above (§1.6.2) is what restores 2-byte resolution |
| `SLOT_FOLD_MASK` | 0x01000193 (odd, fixed) | §1.6.2: XORed into the counter-index group when `key[1]` is set. Not a config knob — the oddness is the property the tests pin |

### 7.1 Multi-cycle configuration parameters (ADR-0049 §12)

| Parameter | Default | Description |
|---|---|---|
| `L2Enable` | false | Selects §1.8/§3.9/§6.1; off = the one-cycle specification above stands unchanged |
| `predict_latency` | 2 | L2 response latency, **also** the in-flight bound and the skid depth. L1's stage is **1** and is not a knob. TAGE requires **4** (its four-stage read, §1.6.2a); the construct rejects TAGE at any other value |
| `L2Entries` / `L2Ways` | 16 × `L1Entries` / **4 (equal to `L1Ways`)** | L2 capacity and associativity; same window/slot organization as L1 (§3.6). `L2Ways >= L1Ways` is checked at construction: with fewer ways than the level it refills, L2 can replace a window L1 still holds, and the refill has no way to remove it (ADR-0050 R11) |
| `cPred_L2_type` | `gshare` | **{gshare, bimodal, TAGE}**. No single-cycle TAGE configuration exists (GK-2); TAGE requires `L2Enable = true` and `predict_latency = 4`; it is specified in §1.6.2a and lands with phase 2B |
| array ports | **per bank, per array, by port class**: counter arrays are `2R1W` (L1) or `1RW` (L2), the BTB is `1R1W`; **read-first** in every class | Write priority and drop rules in §3.9; a lost L1 *update* is recoverable, a lost *fill* is not. The bank that serves a request is selected by the requester from §3.6's set index (§1.6.1), never by a shared guard. **On a counter array a write IS a read-modify-write**, so a training occurrence occupies the bank's READ port as well as its write port: the read a bank must serve in a cycle is `predict reads + trains`, not `predict reads`. Read-first then has real content — it arbitrates a predict read against a *maintenance* read, and what waits is the UPDATE, never the prediction, so banking's cost lands on counter latency and its benefit on predict throughput. This is also why D6's suppression (§6.5) is a port saving and not merely a write saving: the withheld access is the RMW's read |
| refusal vocabulary | **one name per resource** (ADR-0050 D5) | A write can be refused by exactly three resources, and they do not mean the same thing. **A port** arbitrates same-cycle requesters under §3.9's priority: `btb_l1_fill_port_lost` is an L1 update that lost to a fill, `cpred_lN_train_law_skipped` is a training write refused because §3.8's one-write-per-cycle claim was already held this pass, and on the counter array the fill/train port meeting has TWO names because it has two outcomes (2A.6 T7d): `fill_train_composed` is an occurrence that folded into the fill's own write cycle (same cell, one value, nothing lost, no extra port cycle) and `fill_train_deferred` is an occurrence that waited for the write port the repair took (different cell, and on a `2R1W` bank this is the ONLY thing that can park it — see `cpred_train_buf_depth`). `collisions == composed + deferred` is asserted in the census, because the pre-T7d single column was a bank-cycle count for what are per-occurrence fates, and one number for two outcomes is what this row exists to forbid. **A queue** has no room for the arrival: `btb_dual_install_queue_full` is the atomic dual install refused because one array's bank port was not ready (counted ONCE for the pair — both legs lose together), and `cpred_lN_train_skid_full` is a training arrival the table's skid would not take. **A buffer** refuses outright: `train_buf_overflow` is an assert, never a drop (§7.1's `cpred_train_buf_depth` row). Recovery differs by array, and that difference is D5's entire content — a BTB write lost at either leg is recovered by the refill path or by §1.6.1's retry, while a counter occurrence lost at any leg is permanent, which is why the cPred legs are asserted and the BTB legs are counted. The laws the census checks are therefore per resource, not one drop column: `writes + law_skipped + skid_full == resolve_train − filtered` per table, and `refused_L1 == fill_port_lost + dual_install_queue_full` with `refused_L2 == dual_install_queue_full`. A **filtered** event (§6.5/D6) belongs to none of these: it was never issued, and sharing a name with a refusal would report a saving as a loss |
| `l2_abstain_fallback` | per run, counted at the ONE finalize exit that takes it | **The census of §3.9's abstention arm (2A.7e)**: finalizes where L2 carried no record for the window, so no compare ran and stage 1's own triple was adopted. Read it as the L2-miss rate at finalize, NOT as an error, and note it is ARMED-ONLY — the one-cycle configuration has no L2 array and no finalize stage, so it reads 0 by construction there: on `rv64uziccid-p-ziccid --l2 2` it is 3,792 of 4,786 finalizes, because most windows miss both arrays and their old "match" was two nothings agreeing — which is also why the denominator law became `triple_compared + l2_abstain_fallback == finalize_count + retry_total`. The signal that an abstention was *undeserved* is `l1_subset_violation`, which stays 0 and still means a write or capacity law was broken (ADR-0050 R11). | §3.9's finalize/retry section, ADR-0049 §9's authority amendment.
| `way_hit_evictions` (per BTB array, census-level like the port-defer columns) | per array, summed over its banks | **The cost side of §3.6 rule 2 read absolutely** (ADR-0050 R11, 2026-10-08). A way hit that needs a pool slot the set has already lent takes it from ANOTHER way, LRU→MRU, and never from the window it is writing — so each event is a whole window destroyed to keep a live window's records intact, which is exactly why it carries a name instead of being silence. The pre-R11 reading paid for the same slot by deleting the written window's other records; that loss was unbudgeted, it made the two arrays — fed by ONE atomic install precisely so they could not diverge — disagree about a live window's shape (#76), and §3.9's refill, which merges, could not remove it (#75). Failure of the eviction is arithmetic rather than policy: a window's own slot-holders plus `needed` are bounded by its `cfg_slots` cells, which IS the usable pool, so freeing every other way always covers it and the path asserts instead of dropping. Measured asymmetry is the geometry, not the traffic: on `rv64uziccid-p-ziccid --l2 2`, 121 events in L2 (8 ways per set on a one-window pool) and 0 in L1 (4 ways) | It is read off the ARRAY (`total_way_hit_evictions()`), not through `get_perf`, for the same reason `install_port_defer_cycles` is: a number that belongs to one bank's pool is a fact about that array, and routing it through the requester would add a cross-component call to buy nothing |
| counter fill (`L1 ← L2`, cPred) | a **write, not a read-modify-write**, and **the array's second write port owner** (2A.6 T7b B2b ruled 2026-10-07; the collision's two fates split by 2A.6 T7d on 2026-10-08) | §3.9's retry repairs the counter table as well as the BTB, and the repair occupies the bank's WRITE port and NO read port — which is the whole difference from a training occurrence (§3.8/R9) and the reason a fill needs no place in the deferral buffer: a value that may sit in a queue is a §3.9 fill that may not land, and a fill is the one write the spec says may never be lost. It is therefore a THIRD writer on this array with its own name (`cpred_fills` / per-bank `bank_installs`). **It is deliberately NOT in D5's training identity:** `writes + law_skipped + skid_full == resolve_train − filtered` is a statement about resolve-driven occurrences, and a fill has no resolve behind it, so folding it in would make that law depend on an event it says nothing about. **What T7d corrected is the word "collision".** B2b shipped `fill_train_collisions` as a bank-cycle count and its own comment claimed the bank "keeps the fill and loses the update" — but the fill leg ran AFTER the arbitration, so on a same-cell pair the fill's write simply overwrote the train's step, and on a different-cell pair nothing was lost at all. The count described a priority that had not run, and on a counter a lost occurrence is permanent (D5). Now the fill leg runs BEFORE the arbitration and the collision splits into the two things that actually happen: **`fill_train_composed`** — same cell, so the fill is the base and the step folds onto it, ONE value through ONE write cycle and neither writer lost — and **`fill_train_deferred`** — different cells of one bank, so the update waits for the port while the fill does not. `fill_train_collisions == composed + deferred`, asserted in the census. Measured, both beds, every number from `tools/diag/transport_census.py --elf riscv-tests/benchmarks/median.riscv --max-cycles 60000`:
`--l2 2 --cpred-banks 1 --cpred-l2-banks 1 --btb-banks 1 --btb-l2-banks 1` (L1 = 1 bank): 717 cells, 3 collisions, **composed 0 / deferred 3**, L1 `train_buf_peak` 0 → 1, cycles 47300 unmoved.
`--l2 2 --l1-sets 1 --l1-ways 1` (L1 = 16 banks, the shipped hash): 22,398 cells, 46 collisions, **composed 10 / deferred 36**, `train_buf_peak` 0 → 1, cycles 54585 unmoved.
So the compose is NOT construction-only at the shipped bank count — ten occurrences in one run had their training step folded into the repair instead of overwritten by it — and every transport column besides the fill's own read the same before and after. What neither bed shows is a *stream* consequence: no cycle moved, so no composed cell changed a prediction that mattered. That is a measurement of one program at one seed, not an argument that the fold is invisible in general. **A third column is reported and deliberately NOT arbitrated:** `fill_burst_peak` is how many cells one retry asked of ONE bank in one cycle — **3** on the 1-bank bed, **1** at the shipped 16 banks (`cpred_fills` 22,398 over 8,068 retries is ~2.8 cells per repair, and the bank field spreads them) — and ADR-0050 D1/R3 settled exactly that question for the BTB fill by ruling it one window-wide write per bank, which was never asked for this array because a cPred repair is one request per member. Two fills of one bank in one cycle is therefore two writes on one write port that the model lets both land. The law has no answer for it and this row says so rather than inventing one: at the shipped bank count the number is 1, so nothing is being misrepresented, and the case is reachable only by shrinking the bank count | is how many cells one retry asked of one bank in one cycle — 3 on the starved bed, 1 at shipped banks — and D1/R3's "one window-wide write per bank" was ruled for the BTB fill and never asked here, where a retry issues one request per member. Two fills of one bank in one cycle is therefore two writes on one write port that the model lets both land, which is a law this package reports rather than decides |
| `btb_num_banks` (L1) / `btb_l2_num_banks` (L2) | 1 / 1 | `2^n ≤ num_sets`, both levels' counts independent (ADR-0050 R2). A bank owns WHOLE sets — the target pool, the LRU row and the slot claims are set-local, so a bank that split a set would re-couple what banking separates. Throughput claim: one merged window write per bank per cycle, and one buffered MRU promotion per bank per cycle. **The committed stream does not depend on this knob** (verified byte-identical at 1 and 4 banks), while the cycle count does — more banks retire the same instructions in fewer cycles, so this is a performance parameter, not a semantic one |
| `btb_install_buf_depth` / `btb_fill_buf_depth` | 8 records / 1 window | **Per bank**, and two knobs because the entries have different widths (ADR-0050 R3): an install's entry holds one record and is droppable (§3.9), a fill's holds a whole window and is never droppable, so a fill must never wait on install traffic and the two may not share one buffer |
| `cpred_train_buf_depth` | **2 (L1) / 4 (L2)**, per bank, both levels | Training writes, one counter cell per entry (ADR-0050 R3). **The deferral law is the WRITER and the PORT CLASS, not the bank count alone (2A.6 T7d ruling 2, amending D3 ruling 1).** A `1RW` bank cannot read and write in one cycle and a train is a read-modify-write (R9), so a train whose bank is predicting is retained here and served later, costing that bank two consecutive port-cycles — the read cycle composes the value, the next served cycle writes it. A `2R1W` bank has a write port of its own and two read ports, so **it cannot be starved by a prediction** and its buffer reads empty in any run without a retry repair (`train_buf_peak == 0` is reported, not assumed) — but it has **one** write port, and §3.9's fill is a second writer of that port, so **a `2R1W` bank does defer: to a fill, never to a predict.** Measured on the direction bed (`median --l2 2 --cpred-banks 1 --cpred-l2-banks 1`, L1 = 1 bank, 2R1W): 3 occurrences parked, `peak` 0 → 1, all three drained, and because the read port is free the deferral costs ONE cycle there, not two. **Buffered updates COMPOSE, they do not overwrite**: N occurrences on one cell apply to the base in arrival order, and the merged value is what §1.6.2's reads return (§1.6.2's merge clause; ADR-0050 R1). **A fill that lands on a cell with an occurrence already queued re-bases that occurrence** (T7d): a queued phase-1 entry holds a value its own read composed from the cell as it was THEN, and letting it write would undo the repair with an event queued before it — the one case where "later statement wins" breaks the law it is supposed to express. A full buffer REFUSES, it never drops — D5 makes a lost counter update unrecoverable, so the model declines the access pattern instead of silently losing training. The refusal names the rate law: a bank needs two idle cycles per arrival, which `num_banks = 2 × window_slots` supplies as idle BANKS and only an advancing window base supplies as idle cycles for a PARTICULAR bank, so a stationary window starves at any bank count |
| `cpred_num_banks` (L1) / `cpred_l2_num_banks` (L2) | **16 / 32** | The bank field is the fold `(group ^ (slot_parity << (b-1))) & (N-1)` from the counter key (§1.6.2, ADR-0050 R10, superseding R6's Grey field) — a function of the key alone, so **no path history, slot fold or checkpoint image can move a member between banks**, which is what makes both columns of a bank sweep mean one thing. Two effects share the word "bank", and only one of them is throughput: the bank field is also the low bits of the counter index, so raising `N` spends `log2(N) − b` index bits and **re-aliasing changes predictions and therefore cycles**; the port effect changes no answer until a request can be refused — and since ADR-0050 D3 a `1RW` bank does refuse, so at L2 the port effect is a latency on counter updates (and, through §1.6.2's buffer merge, potentially an answer), while at L1's `2R1W` it remains strictly throughput-neutral. Measured consequence: at a fixed intra-cycle schedule the L2 bank sweep runs 1 → 16 banks with a cycle count flat to the unit, while the collision column falls 16280 → 44 (ADR-0050 D2/R9). The counts are sized against a WINDOW-WIDE read, not a k-member one: with the fold field a 16-slot window peaks at 2 banks' worth at 16 banks (exactly L1's two read ports) and at 1 at 32 banks, which is why L2 is 2 × the window's slots. **Read-first is now implemented as a refusal (D3), so the counts do carry a latency consequence at L2** — measured on `median` at 32 banks `1RW`: 1,174 refused port-cycles resolve to 70 occurrences retained, a queue one deep, every update landed and nothing stranded (§7.1's `cpred_train_buf_depth` row). **Repair legality (ADR-0050 R12): a §3.9 repair issues one request per member and writes ONE cell each, so N members naming the same bank in one cycle are N writes on that bank's single write port.** Whether that can happen is not a bank COUNT — it is whether the fold above is **injective over the slots the repair names**: at 32 banks no two slots of a 16-slot window alias at any alignment, at 16 banks an aligned window is injective and a straddling one (9 groups) can alias. `fill_burst_peak` is the column that says which happened (measured 1 at shipped L1, 3 at 1 bank), and no arbitration is ruled for it — coalescing per bank was rejected because this array's same-bank members are different ROWS, so a merged write would model two rows on one port |
| `maxFTPerCycle` | **1** | Asserted by BAC; the §6.1 bound is `predict_latency × 1` |
| TAGE: `TAGENumTables` / `TAGEHistLengths` / `TAGETaggedTableSize` / `TAGEBanks` / `TAGEPathBits` | **8 / [4, 8, 16, 32, 64, 128, 256, 400] / 1024 (32 banks × 32) / 32 / 400 (10 b/branch, 8×10 folded)** | Tagged tables are direct-mapped, 1RW per bank, with a 4-entry per-bank write buffer and write-to-read bypass; the base is 1024 × 2 b on the same 32-bank geometry. The checkpoint payload is 576 b (raw P 400 + H_i 80 + GHR 20 + terminal 68 + valid/spare). The bank bit is the PC's 2-byte slot field; the folded path is applied above it (§1.6.2a, ADR-0049 §10/§11). `TAGETagBits = 12`, `TAGEUsefulBits = 2`, counter 2 b |

**Arity of the guard.** `predict_ft.rdy()` takes no thread id, so it is the
*any-tid* reduction of the bound: with more than one thread, one thread filling its
ring closes the port for all of them. At `numThreads = 1` — every configuration that
exists today — the reduction is the same statement as a per-thread level, so the
fold costs nothing. A second thread makes it coarser, and that is the trade the
single-surface choice accepts; it is recorded here rather than left in a comment.

Acceptance perf axis (§6): FT/BB counts and row-occupancy vs v1 on the
**required** branch-dense microbench (§6 test table); correctness =
riscv-tests + cosim gold traces; schedule = `PYMTL3_SCHED_PERM_SEED` sweep over
§4 edges. Perf pulses `multimember_ft` and `k_cnt_nonzero` (§1.5) are the
liveness proof that the folding path actually ran.

## 8. Interface disposition map (v1 → v2, completeness audit)

| v1 port (BPU) | v2 disposition |
|---|---|
| `predict_req` | → `predict_ft` (§1.1) |
| (BAC direct) `btb.access_req` probe | → `btb_window_req` (§1.2) |
| `update_req` | §1.3 — **release only**; its optional train fields are **deleted** (ADR-0048, §3.8) |
| (new) `resolve_req` | §1.7/§3.8 — the sole counter-write and BTB-install site (ADR-0048) |
| `squash_req` / `bpu_squash_to` (BAC side) | merged `squash_req` (§1.4), type-2 deleted; `bb_idx` = **the flush point** (§1.4 row above) — **NEVER `cur_bb_idx`**; `k_cnt` field **deleted** (derived, §0) |
| `squash_resp` | §1.4 (anchor echo; placeholder idx deleted) |
| `drain_complete_req`, perf | §1.5 (+`ft_member_hist`) |
| `cpred_lookup_req` (fused) | **deleted** → `batch_lookup_req` + `chkpt_alloc` (entry path) |
| `cpred_update_hist_req` | kept, ×k per FT |
| `cpred_train_req` | kept, fields reduced (§1.6.2) |
| `cpred_squash_to_req` | kept |
| `cpred_chkpt_write_entry`, FIXC (`_state_vfx_pend`) | **deleted** (I1) |
| `cpred_chkpt_alloc_ghr` | kept as ANB alloc's `chkpt_alloc` |
| (new) `cpred_set_ghr_req` | §3.4-3; **truncation-only `squash_to`** so it cannot be clobbered (§1.6.2) |
| `hist_is_reachable` | **kept, load-bearing** (R15): the pre-`squash_to` assert (§2.2) |
| `cpred_counter_at / chkpt_ghr / curr_ghr / checkpoint_empty / head` | kept (debug/fv/drain) |
| `ras_*`, `ipred_*` | unchanged (§1.6.3/§1.6.4) |
| `hist_insert_after` | **deleted** (placeholder gone) |
| `hist_alloc / release_head / squash_to / get_by_index / head / tail / next / is_full / is_empty / write_entry / is_reachable` | kept (§2.2) |
| `btb_update_req`, `btb_flush` | kept (§1.6.1) |

## 9. Deleted vs v1, and what this document does not cover
**Supersedes ADR-0047 §5's payload wording.** The ADR still states
`stored = (H₀ << k) | member-bits-in-program-order`. **The rule is
`ckpt.ghr = H₀(BB)`** (§2.1/§3.1 entry): the advance is *computed* at the
corrective from the row bitmap (§3.4-2), never stored, so `(H₀<<k)|bits` is not a
value that exists anywhere in v2.

**Deleted:** every `k_cnt`/`ft_off` interface field (derived at use from the row
bitmap, §0); per-branch predict & fused lookup+alloc; successor prealloc
(`prealloc_target`) & warm tail reuse; predict-time ckpt repurposing
(`chkpt_write_entry`) + FIXC hand-off; type-2 placeholder + decode Case-3 +
`endBlocked` + per-branch ownership flags; commit-time GHR replay; probe path
& `addr+2` double-probe; atomic pool gate (I2 subsumes; trivial pools-cover
check remains, §3.1 entry); `bpu_predict_req_ready`/Busy (no pipe); the
`cfg_cpred_train_mode` knob and every arm it routed (§3.3/§3.8 — there is one
writer, so there is nothing to route).

**Not covered here.** Both cPred implementations specified in §1.6.2 — gshare and
bimodal — are complete and conform to the same port surface; a conditional
predictor has no training-mode configuration, and `train_req` is a counter write
and nothing else (it mutates no checkpoint list in either implementation). The
**multi-cycle L1/L2 configuration remains ADR-0049's scope** (§1.8, §3.9, §6.1,
§7.1), together with the bank/slot index partition and the
`bpu_predict_req_ready`/Busy reinstatement. The **TAGE L2 is specified in
§1.6.2a** and uses the multi-cycle transport; it is not a one-cycle
configuration. The gshare and bimodal engines remain the one-cycle
implementations; this document is silent about the TAGE's one-cycle behavior
because none exists.
