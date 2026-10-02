# Review 2026-09-24 — BAC/BPU v2 implementation (commits 99fa4646bf, 67512727f3)

**Scope.** The two commits that landed the v2 frontend:

| Commit | Date | Subject |
|---|---|---|
| `99fa4646bf` | 2026-09-23 | v2 frontend — unified squash, BAC owns BPU/FTQ, v1 removed |
| `67512727f3` | 2026-09-24 | v2 BPU I1 schedule edge, per-predict I1 checker, §1.5 pulses |

**Method.** Static review (no runtime tests executed). Spec-first per
`.trae/skills/pyo3-debug/IMPORTANT.md`: the three v2 specs and ADR-0047 were
read before the code; every finding below cites file:line and spec §. Note: the
parallel-reviewer dispatch was rate-limited, so this review was produced in the
main agent context.

**Coverage.** Full read: `bac_v2_cl.py` (1084 l), `gshare_v2_cl.py` (key
regions + squash path), BAC v2 spec (full), BPU v2 spec §0/§1.4/§1.5/§3.4/§4.6,
FTQ/Fetch/Decode delta spec (full). Key-region read: `bpred_unit_v2_cl.py`
(predict_ft, squash path, constraints, I1, perf), `btb_v2_cl.py` (offset
convention + window read), `ftq_cl.py` (anchor getters). Grep-level:
v1-remnant sweep repo-wide, perf keys, dead-symbol caller checks. NOT
line-by-line: `decode_cl.py`, `commit_cl.py`, `rob_cl.py`, `frontend_cl.py`
diffs, and the block-test bodies.

**Severity code.** P0 = functional bug / clear spec violation; P1 = likely
bug, stale-or-wrong comment/spec text, internal inconsistency; P2 = cleanup,
editorial, minor optimization.

---

## Executive summary

The implementation is faithful to the amended specs on every mechanism I could
trace statically: the §4.6 scheduling edges (both composition edges present),
the per-predict I1 predicate, the §1.5 pulses, the one-anchor/one-owner squash
model with retry-never-drop, the Fix-5 dedup (gshare keeps only the counter
write), and the bb_idx-disagreement release with `end_of_bb`/`tgt_end` fully
removed. No v1 remnants are live; bimodal_v2 is a wired alternative cPred, not
dead code.

The real problems are **documentation-level, not mechanism-level**: the specs
were amended piecemeal across the 09-22/09-23/09-24 rulings and now
**contradict each other and themselves** in exactly the areas that were
contested (squash anchor sourcing, member-bitmap slot convention). The worst
case is BPU v2 §1.4, which carries **two mutually inconsistent anchor
definitions** (table cell vs blockquote), one of which names the wrong carrier
field (`bc_commit_bb_idx` instead of `bc_bb_idx`) — following the table cell
would reintroduce the F-73 defect the implementation just fixed. Code comments
in `bac_v2_cl.py` and `ftq_cl.py` still describe the pre-amendment spec state.

---

## Q1. Does the code correctly implement the specification?

### Findings

**F-1 (P1, spec text wrong / code right). Type-1 squash anchor carrier field.**
BPU v2 §1.4's **table cell** (line 149-153) says the type-1 anchor is "carried
by `bc_commit_bb_idx` (the ROB head's row latched when the squash was set)".
The **blockquote** 10 lines below (line 168-173) says `bc_bb_idx`. The code
uses `bc_bb_idx` (`bac_v2_cl.py:595-598`; `bc_commit_bb_idx` is the P2
commit-walk carrier — distinct `commit_cl.py:322-329` fields). `bc_commit_bb_idx`
is the commit head's row, which sat at/near the list tail — anchoring there is
precisely the F-73 defect. The table cell is wrong and dangerous for any future
implementer.

**F-2 (P1, stale spec section). Delta spec §1.2 contradicts the shipped anchor
design.** `FTQ_Fetch_Decode_CL_v2_Delta_Spec.md` §1.2 consequence 1 (lines
82-88) still says: `get_oldest_bpu_anchor()` "**must not be used as a squash
anchor**" and "BAC v2 §1.3 deletes that read and sources type-0 squash from
`BPU.cur_bb_idx`". The final F-73 design (2026-09-23 user ruling) is the exact
opposite: `get_oldest_bpu_anchor` **is** the type-0 anchor for resteer (P0) and
drain (P5) and the P1 type-0 fallback, and `cur_bb_idx` is never used
(`bac_v2_cl.py:262, 991, 713; ftq_cl.py:580`). BAC §1.3/A-4 and BPU §1.4 were
amended; delta §1.2 was not. Worse, `ftq_cl.py:575` cites "v2 delta §1.2 (role
note, kept)" for the NEW role — citing a section that says the opposite.

**F-3 (P1, three-way inconsistency; behavior-equivalent today, divergent at an
edge). Member-bitmap slot convention (start vs last-2-byte).**
- BAC spec §0.2-1/§0.2-4 (normative, "user ruling 2026-09-22", explicitly
  "supersedes" the start-based form): the BTB record's `offset` and the
  `ft_bitmap` bits are the **last-2-byte** slot.
- BAC spec §1.1 (`ftq_slots_valid`): "bit *i* = a BTB-resident member **starts**
  at byte offset `2i`" — the **start** slot. Self-contradiction within one
  document.
- Delta spec §1.1 (line 53) admits: "the model **still uses the branch start
  slot**, and the §0.2 migration moves install, key and this slot atomically".
- Code: start slots everywhere — BTB record offset (`btb_v2_cl.py:32,95,104`,
  `bpu_btb_ifc_v2.py:36`), BAC end-pc `wbase + 2*offset + _size_bytes`
  (`bac_v2_cl.py:826-829`, the §0.2-superseded form), bitmap bits at
  `records[i].offset` (`bpred_unit_v2_cl.py:1159`), `ft_off` from start pc
  (`bpred_unit_v2_cl.py:799`).

  Numerically the end-pc and the ADR-0018 keys agree between the two
  conventions (`_last2byte_key` is applied downstream, so keys ARE l2b). The
  **bitmap** differs for 4-byte branches (l2b slot = start slot + 1). At the
  k_cnt prefix popcount this matters when a 4-byte leading member is immediately
  adjacent to the corrective branch: the spec's l2b rule excludes it from
  `popcount(bitmap[0:ft_off])`, the code's start-slot rule includes it. The
  code's behavior matches the I-B semantics ("k_cnt = leading members older
  than Z"); the spec's formula is the one that miscounts at that edge. Needs a
  ruling: either complete §0.2's migration or amend §0.2-1/4 to the start-slot
  convention and restate the k_cnt prefix definition.

**F-4 (P2). §1.5 `ft_member_hist` is listed as a perf pulse but is not
implemented** (absent from `bpred_unit_v2_cl.py` and `perf_counters.py`).
status.md records it as "deferred pending user", but neither the spec nor the
code marks it deferred. Add a deferral marker to §1.5 or implement.

**F-5 (P2, known, self-flagged in code). §1.6.2 port surface has no `tid`.**
`gshare_v2_cl.py:127-134` documents the gap: the frozen cPred_v2 request ports
carry no tid while the ckpt SM and GHR are per-tid; the code fixes implicit-tid
= 0. Correct at `MaxThreads=1`, but this should be promoted from a code comment
into the spec (a note in §1.6.2) — see S-5.

### Verified consistent (checked, aligned)

- **§4.6 edges.** Edge 1 `U(bac.up_tick) < U(bpu.up_process)` at
  `frontend_cl.py:376`; Edge 2 `U(bpu.up_process) < U(cPred.up_process)` at
  `bpred_unit_v2_cl.py:1955` — both exactly as amended; the §4.6 NAMING note
  (checkpoint-SM pass vs register drain) matches the code's structure.
- **§3.4 corrective flow.** Train at `R.ckpt.ghr` image, `g' = (H0 << (k_cnt+1))
  | taken` (`bpred:811-820`), `set_ghr`, ANB re-arm, one-anchor truncation of
  both pools, RAS re-apply — matches the numbered spec steps.
- **Per-predict I1 checker.** `row.ckpt.ghr != curr_ghr` at every predict
  (`bpred:1042-1047`), i.e. §0's 2026-09-24 non-vacuity requirement.
- **§1.5 pulses.** `mispred_squash` counted once per *accepted* type-1 at the
  BPU's drain (`bpred:1515-1525`, with the merge/retry rationale quoted);
  `btb_window_hit` wired; `perf_counters.py` carries the v2 keys only — the
  seven v1 keys (`cpred_*`, `ras_*`, `indirect_*`) are gone, no stale zero-keys.
- **Fix-5 dedup.** `gshare_v2_cl.py:249-264`: train_req does counter-write
  bookkeeping only; squashed-arm `chkpt_squash_to` removed with the
  duplicate-truncation rationale in place. The plan gap status.md flagged as
  open on 09-23 is closed in the committed code.
- **Squash merge / R9.** Pending squash is register state; per-tick issue budget
  is an explicit local (not slot occupancy); oldest-wins merge; redirect applied
  immediately; status-hold gating on P8 — `bac_v2_cl.py:209-230, 440-501, 954-971`
  match §1.4/§3.2 including the "budget must not be derived from slot occupancy"
  clause.
- **P2-before-P1 reorder** with the withdrawn-measurement warning
  (`bac_v2_cl.py:524-560`) — documented, and the reorder rationale holds.
- **Release path.** `end_of_bb`/`tgt_end` have zero live references in o3 code
  (grep clean; only removal-notes in comments/tests); release keys on the
  `bb_idx` disagreement; assertion A via list reachability.
- **Ownership/wiring.** BAC constructs BPU then FTQ, attaches by name, no
  `cfg_bpu`/`cfg_ftq` injection, no connection crossing a composite boundary;
  `attach_sq_pair_ftq` unconditional.
- **bimodal_v2** is instantiated as the alternative cPred (`bpred:408`) — the
  two-L2-implementations-of-one-frozen-surface design (`bpu_cpred_ifc_v2.py:4`),
  not dead code.

---

## Q2. Are the code comments in the changed files aligned with the spec?

**C-1 (P1). `bac_v2_cl.py` still describes the spec as un-amended.** Multiple
comments say the §1.4 anchor text is "FLAGGED DEFECTIVE; spec edit is a
separate step" and cite rule label "R14" (lines 261-262, 393-395, 549-585,
711-712, 985-987). But BPU §1.4 and BAC §1.3/A-4 **have** been amended to the
flush-point rule, and no "R14" label exists in the spec anymore. The comments
now invert the actual state: they read as if the code deviates from the spec,
when in fact the spec was fixed to match the code. Same in
`bpred_unit_v2_cl.py:1190` ("bulk squash ... (R14)").

**C-2 (P1). Wrong field named in `bpred_unit_v2_cl.py:1201` and `:1496`.** Both
say "BAC forwards `bc_commit_bb_idx` for a corrective" — BAC forwards the
anchor derived from `bc_bb_idx` (with the R15 reachability pre-filter and FTQ-
oldest fallback). Same confusion as F-1; likely the source the spec table cell
was copied from.

**C-3 (P1). `ftq_cl.py:575` cites "v2 delta §1.2 (role note, kept)"** for the
anchor role, while delta §1.2 states the opposite (F-2). After the delta spec
is fixed, re-check this citation.

**C-4 (P2, editorial).** The anchor comments in `bac_v2_cl.py` mix normative
statements with investigation scratch ("user ruling 2026-09-23", "PART 2",
"report", "MEASURED: rv64ui-p-{sb,sh,sw} timeouts"). The measurements belong in
status.md/review docs; the comments should keep the rule + spec cite. (The
P2-before-P1 block at `:524-560` with its WITHDRAWN-MEASUREMENTS warning is the
best example of both the value and the cost of this style.)

---

## Q3. Dead code / duplicated code

**D-1 (P2). Duplicate function definition.** `_make_resteer_resp` is defined
twice, identically, inside `construct()` (`bac_v2_cl.py:290-291` and
`:293-295`). The first is dead.

**D-2 (P2). Dead register pair.** `_state_stalls_drain` / `_next_stalls_drain`
(`bac_v2_cl.py:203, 237, 1048-1049, 1067`) are initialized, reset, and copied
every commit — and **never read or meaningfully written**. P5 reads
`tick_req.bc_drain_stall[tid]` directly. Spec §2.1 lists `stalls_drain[tid]`
("drain request latch") as per-thread state, so the spec lists a structure the
implementation carries as dead state — remove both, or implement the latch.

**D-3 (P2). Unused parameter.** `_slots_bitmap(recs, n, min_inst_size)` never
uses `min_inst_size` (`bac_v2_cl.py:114-128`).

**D-4 (P2). Stale test scaffolding.** `o3-block-tests/Testbench/test_o3_core_v2.py`
retains TDD-era references to the deleted `PYO3_V1_FRONTEND` gate
(`env.pop` at :321) and v1 `FrontendCL` in docstrings (:83, :103, :204).
Harmless, but misleading.

**D-5 (P2, minor duplication).** The type-1/type-0 `BPUSquashReq` payload
constructions in P1 (`bac_v2_cl.py:606-643`) and P3a (`:680-696`) are
near-identical except for field sources; a small payload-builder helper would
remove ~30 duplicated lines and the risk of the two drifting apart (the
`_size_bytes_to_enum` conversion, notably, exists only in the P1 copy).

**Verified clean:** no live imports of any deleted v1 module (`bac_cl`,
`bpred_unit_cl`, `btb_cl`, `gshare_cl`, `bimodal_cl`, `tage_cl`, `FrontendCL`,
`update_predecode_ifc`, `updatepc_ifc`) anywhere under `src/cpu/pyo3` (grep;
only removal notes and tests asserting absence, e.g. `test_bac_v2_cl.py:487-492`
asserts `ftq_get_by_bb_idx`/`update_predecode` are gone). gshare_v2 vs
bimodal_v2 surface overlap is deliberate (frozen contract, two L2
implementations).

---

## Q4. Anything not optimized?

The code is generally disciplined for a CL model (fixed 16-iteration loops for
HW translatability, preallocated record vectors, explicit per-tick budgets,
no unbounded loops found). Minor items only:

**O-1 (P2). Per-cycle allocation in the FT path.** `_generate_fetch_target`
allocates `[None] * cfg_slot_count` per FT per cycle (`bac_v2_cl.py:793`), and
predict allocates `keys/classes` lists per call (`bpred:1063-1064`). A
per-tid preallocated scratch would remove the steady GC churn in the hottest
loop of the model. Cosmetic for correctness, relevant for simulation speed.

**O-2 (P2). Unconditional second FTQ flush at P5.** When a squash for the tid
already settled this cycle, P5 still calls `s.ftq_squash(tid)`
(`bac_v2_cl.py:714-722`). Idempotent (the flush discards whatever remains), but
it double-fires the F-73 squash-pair recorder; a guard or a comment stating the
idempotency argument would prevent future misuse.

**O-3 (P2, process, from the commit message).** `99fa4646bf` was committed with
`--no-verify` because the isort hook rewrites the inline
`import os as _pair_os` inside `StorageManagerCL.construct` and destroys the
`# VAND-PAIR-BEGIN` fence. Current file state: all **9 fence pairs intact**
(`storage_manager_cl.py:153-1613`). The hook conflict is unresolved — every
future commit touching that file will need `--no-verify` again or will corrupt
the fence. Should be decided deliberately (move the import to module top, or
exclude the file from isort).

**O-4 (pre-existing, not v2's).** status.md's open item stands: cycle counts
are source-layout tie-sensitive (15505 vs 15508 via `co_firstlineno` in the
det-sched sort) — an under-constrained scheduling pair §6's perm sweep does not
cover.

---

## Q5. Is the new spec clear and unambiguous?

Overall: the amended sections are strong when they were rewritten in one place
(§3.4's numbered corrective flow, §4.6's complete edge list with measured
evidence for both composition edges, delta §1.4's head-re-push with the hole/
trace/rule/idempotency structure, §0's observable-I1 requirement). The weak
spots are all **amendment seams** — sections written before the 09-23/09-24
rulings that were not revisited:

**S-1 (P0-as-spec-defect). BPU §1.4 contains two mutually inconsistent anchor
definitions.** The request-table cell (lines 149-160) and the blockquote
(lines 162-179) disagree on (a) the type-1 carrier field (`bc_commit_bb_idx`
vs `bc_bb_idx`) and (b) the type-0 anchor (covering-FT cascade vs FTQ-oldest).
An implementer following the table cell reintroduces F-73. Merge into ONE
normative definition matching the code cascade
(`_type0_anchor`/`_decode_type0_anchor` in `bac_v2_cl.py:372-438`).

**S-2 (P1). Delta §1.2 vs BAC §1.3/A-4 vs BPU §1.4 vs code — four-way
disagreement on the type-0 anchor** (see F-2). The delta spec predates the
ruling and was never revisited; it even asserts the opposite of what BAC §1.3
now says.

**S-3 (P1). BAC §0.2 vs §1.1 vs delta §1.1 — the bitmap slot convention**
(see F-3). §0.2 presents l2b as normative-today with a "supersedes" clause;
§1.1 and the model use start slots; delta §1.1 admits the migration is pending.
Rewrite §0.2 with an explicit NOT-YET-IMPLEMENTED banner, or complete the
migration, or rescind to start-slot.

**S-4 (P2).** §1.5 lists `ft_member_hist` without a deferred marker (F-4).

**S-5 (P2).** The implicit-tid reading of §1.6.2 lives only in code comments
(`gshare_v2_cl.py:127-134`). One sentence in §1.6.2 ("ports are implicit-tid;
single-thread at §7 defaults; multi-thread needs a spec decision") closes it.

**S-6 (P2, editorial).** Delta spec: two sections numbered §1.5 ("Insert-path
additions" line 153, "What is NOT changed" line 165); dangling "(." at line
70-71; §5 has a §5.2 but no §5.1.

**S-7 (P2).** BAC §2.1 lists `stalls_drain[tid]` as per-thread state; the model
carries it as dead registers (D-2). Align the two.

---

## Recommended next steps (ordered)

1. **Fix BPU §1.4** — merge the table cell and blockquote into one anchor
   definition with the correct field name (`bc_bb_idx`) and the code's type-0
   cascade. (S-1/F-1)
2. **Rewrite delta §1.2** consequences 1-2 to the F-73 design; fix the
   `ftq_cl.py:575` citation. (S-2/F-2/C-3)
3. **Rule the bitmap slot convention** (complete §0.2 migration vs rescind to
   start-slot), then fix §0.2/§1.1/delta §1.1 to one convention and restate
   k_cnt's prefix definition. (S-3/F-3)
4. **Comment cleanup pass** on `bac_v2_cl.py` / `bpred_unit_v2_cl.py`: drop the
   "FLAGGED DEFECTIVE / spec edit pending" notes, fix the two
   `bc_commit_bb_idx` comment sites. (C-1/C-2)
5. Mechanical: delete duplicate `_make_resteer_resp`, dead
   `stalls_drain` registers (with a §2.1 edit), unused parameter, D-4/D-5/S-6.
6. Decide `ft_member_hist` (implement or mark deferred) and the isort/fence
   conflict. (F-4/O-3)
