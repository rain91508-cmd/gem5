> **Read this file first.** Both main agents and sub-agents must read
> these rules before debugging or modifying any PyO3 CL model code.

# Important Rules and References for PyO3 CL Debugging

This file contains the non-negotiable methodology, the reference links,
and the STOP conditions. It is referenced from
[`SKILL.md`](SKILL.md); do not skip it.

## Iron Rule: Spec First, Code Second (and when to STOP)

**NEVER base your understanding solely on reading the `.py` CL code.**
The CL code is an *implementation* of a written spec. When the code and
the spec disagree, the spec is the source of truth — the code has a bug.

The previous session burned hours implementing
`bundle.branch_mispredict = extracted.branch_taken` by reading only the
FUPool code. The Decode Block Spec §3.3 Case 2 uses
`inst.readPredTarg` (BPU predicted target), NOT `fd_inst_pred_pc` (PC+4).
The spec would have revealed this in 2 minutes.

### Mandatory cross-reference order

Before proposing ANY fix to a pyo3 block, read in this order:

1. **CL Block Spec** for the block you're touching
   (`src/cpu/pyo3/docs/block_spec_cl/<Block>_Block_Spec.md`)
2. **Grilling ADRs and CONTEXT.md** for that block's review session
   (`src/cpu/pyo3/docs/superpowers/<area>/adr/*.md` + `CONTEXT.md`).
   **ADRs can be superseded or overturned** — always check the `## Status:`
   line at the top of each ADR before trusting it. Read ALL ADRs on a
   given topic (not just the first), prefer the highest-numbered, and
   treat any ADR marked `Superseded by ADR XXXX` or `Deferred` as
   historical context only. See "ADR supersession" below.
3. **Project memory** for previously-hit pitfalls
   (`c:\Users\chenpeng\.trae-cn\memory\projects\-z-home-cp-gem5\project_memory.md`)
4. **Only then** the `.py` implementation
   (`src/cpu/pyo3/pymtl3/o3/<block>_cl.py`)

The ADR/CONTEXT files record *why* the spec says what it says. Skipping
them means re-litigating decisions already made in grilling.

### ADR supersession

ADRs are numbered chronologically per area. Later ADRs can overturn or
supersede earlier ones. Known status markers (check the top of each file):

- `## Status: Implemented` — live, trusted
- `## Status: Superseded by ADR XXXX` — **overturned**, read the newer one
- `## Status: Deferred` — not yet applied, do NOT assume it's in the code
- `> **Status:** Implemented (date)` — live
- `**Status:** Accepted` — design agreed, may not be implemented yet

**Example trap:** `cl_model_checklist_review/adr/0001-pop-on-reserve-cancel-on-squash.md`
is `Superseded by ADR 0004`. Following ADR 0001's "pop-on-reserve" approach
would violate CL discipline — ADR 0004's "pending-buffer-all" pattern is
the correct one. Reading only ADR 0001 would lead you to reintroduce a
known-bad pattern.

**When multiple ADRs touch the same topic:** read them in numerical order
(low→high) to follow the reasoning evolution, but IMPLEMENT per the
highest-numbered non-superseded ADR. If two ADRs seem to conflict and
neither is marked superseded, check the block's review reports
(`docs/reviews/`) for the resolution.

### STOP when a spec gap / design change is needed

While debugging, you may discover that the **block spec itself does not
consider the situation** you've found, or that the current spec's
functionality **cannot handle it** without a design change. Examples:

- The spec assumes single-thread, but the bug is a cross-thread
  interaction with no defined behavior.
- The spec's squash model has no concept of "trap squash vs mispredict
  squash" but the bug requires distinguishing them.
- The spec says component A owns state X, but the bug proves ownership
  must move to component B (an architectural change).
- The spec's interface has no field for the value you need to propagate.

**When this happens: STOP coding immediately.** Do NOT patch the code
around the spec gap — that creates an implementation that disagrees with
the documented design and will mislead the next debugger.

Instead:
1. Clearly state the spec gap in your own words (what situation, what
   the spec says or omits, why a code-only patch is insufficient).
2. **If you are a sub-agent (analyzer or implementer):** STOP, and
   report the spec gap UP to the main agent as a flagged finding (see
   the analyzer report's "Spec/ADR ref + flags" field in
   [`SKILL.md`](SKILL.md)). Do NOT patch around it and do NOT ask the
   user directly.
3. **The main agent** routes the spec gap through the grill gate (see
   [`SKILL.md`](SKILL.md) "Spec gaps") — grills the user for design
   direction via the `grill-with-docs` skill, one decision at a time.
   The "STOP coding immediately" above still holds — it is a coder-level
   instruction (do not patch around the gap); the grill gate is the
   *routing* of the resolution, not a separate ad-hoc STOP channel. No
   implementation proceeds until the grill sets the direction. If the
   resolution meets the ADR threshold (hard-to-reverse + surprising +
   real-trade-off), produce a model ADR under
   `docs/superpowers/<area>/adr/`.
4. Resume implementation only once the grill has set the design
   direction. If a spec/ADR change is directed, make that change FIRST,
   then implement to match.

### Block → spec/ADR map

| Block | Spec | ADR/CONTEXT dir |
|-------|------|-----------------|
| Fetch, BAC, FTQ, Decode, Frontend | `block_spec_cl/` | `superpowers/o3_core/` |
| Rename, Commit, ROB, RenameMap | `block_spec_cl/` | `superpowers/o3_control/` |
| Dispatch, IQ, FUPool, LSQ, WriteBack, Scoreboard, PhysRegFile | `block_spec_cl/` | `superpowers/o3_execute/` |
| O3CoreCL composition | `top_spec/` | `superpowers/o3_core/CONTEXT.md` |
| Testbench | — | `superpowers/o3_testbench/` |
| pyisa compute() adaptation | — | `superpowers/pyisa_Execute_Adaptation/` |

## References

- CL Block Specs: `src/cpu/pyo3/docs/block_spec_cl/`
- ADRs: `src/cpu/pyo3/docs/superpowers/<area>/adr/`
- CONTEXT glossaries: `src/cpu/pyo3/docs/superpowers/<area>/CONTEXT.md`
- Review reports: `src/cpu/pyo3/docs/reviews/`
- Project status: `src/cpu/pyo3/docs/status.md` (update after every session)
- Spike trace generation: `src/cpu/pyo3/docs/superpowers/o3_testbench/spike-trace-generation.md`
- Gold traces: `src/cpu/pyo3/spike-traces/<test-name>.trace`
- Spike install: `src/cpu/pyo3/spike-install/bin/spike`
- Project memory: `c:\Users\chenpeng\.trae-cn\memory\projects\-z-home-cp-gem5\project_memory.md`
- Built ELF binaries: `src/cpu/pyo3/riscv-tests/isa/rv64ui-p-*`
- Test runner: `src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/test_riscv_tests_isa.py`
- Testbench conftest: `src/cpu/pyo3/pymtl3/o3-block-tests/Testbench/conftest.py`
