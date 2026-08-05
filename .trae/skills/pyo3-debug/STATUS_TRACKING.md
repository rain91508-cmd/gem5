# Project Status Tracking

This guide describes how to maintain `src/cpu/pyo3/docs/status.md` and
`src/cpu/pyo3/docs/session_log.md`. It is referenced from the main
[`SKILL.md`](SKILL.md) and is primarily for the **main agent**; it is
not normally sent to sub-agents unless they are asked to update status.

**Maintain `src/cpu/pyo3/docs/status.md` as the single source of truth
for current project state.** This file lives OUTSIDE the skill — it is
project documentation, not skill metadata.

## When to update `status.md`

The `## Current Focus` section is a live status board. Update it at
THREE points in a session:

1. **At the start of every new task** — overwrite `## Current Focus`
   with a one-paragraph summary of the task you are about to begin
   (what test/bug/feature, which block, which spec/ADR it tracks).
   - **Before overwriting:** check whether the PREVIOUS focus is
     complete. If it is NOT (e.g., bug only partially fixed, test still
     failing, feature half-implemented), move the old focus paragraph
     to the `## Open Issues / TODOs` section first, prefixed with the
     date and a `[INCOMPLETE]` marker. Do NOT silently drop an
     incomplete task — the next session needs to know it is pending.
   - If the previous focus IS complete (bug fixed, test passes,
     feature landed), move it to `src/cpu/pyo3/docs/session_log.md`
     under the `## Historical Session Entries` section (prepend, with
     date) and then overwrite `## Current Focus`.

2. **On discovery of key information** — update `## Current Focus`
   mid-session when you discover something that changes the task's
   direction, scope, or root cause. Examples:
   - A "mispredict" bug turns out to be a missing constraint (update
     focus from "branch resolution bug" to "missing M<U constraint in
     FUPool").
   - A spec gap is found that requires user direction (note the gap
     and the pending question in the focus paragraph).
   - The root cause shifts from one block to another (update the
     focus to name the actual culprit block).
   - A previously-passing test starts failing (note the regression).
   - **Under the two-phase analyze→implement workflow** (see
     [`SKILL.md`](SKILL.md) "Execution Strategy"), **phase transitions
     are key-discovery updates**: name the current phase in
     `## Current Focus` and point to the plan-set doc, so a session
     handover mid-arc resumes cleanly. Examples:
     - "Phase 1 complete — analyzer root cause for DEFECT A recorded in
       `<plan-set doc path>`; pending grill gate."
     - "Grill gate passed — plan-set authorized; Phase 2 implementers
       dispatched for problems A/B."
     - "Phase 2 merged & verified — fix in canonical; narrative moving
       to `session_log.md`."
     The `## Test Status` table still updates only on verified runs;
     phase-progress notes live in `## Current Focus` / `## Open Issues`.

3. **At the end of the session** (whether the task is done or not):
   - If the task is COMPLETE: move the focus paragraph + a summary of
     what was changed (files, root cause, fix) to `session_log.md`
     under the `## Historical Session Entries` (prepend, with date), then
     set `## Current Focus` to a one-line "Ready for next task" or
     leave it describing the just-completed work for the next session
     to overwrite.
   - If the task is INCOMPLETE: leave the current focus paragraph in
     place (it describes the in-progress work) AND add a `[INCOMPLETE]`
     entry to `## Open Issues / TODOs` with what remains.
   - Update the `Last updated:` header line with today's date and a
     brief session id.

## What goes in `session_log.md` vs `status.md`

- **`status.md` `## Current Focus`** — live, single-paragraph
  description of the CURRENT task. Overwritten at task start. Never
  accumulates history.
- **`status.md` `## Open Issues / TODOs`** — **OPEN items only.**
  Unresolved bugs, incomplete tasks (moved here from Current Focus),
  spec gaps escalated to the user. When an item is RESOLVED, it MUST
  be removed from this section and the resolution recorded in
  `session_log.md` (see "Resolving a TODO" below). Do NOT leave
  `### RESOLVED — ...` headers sitting in `status.md` — they bloat
  the file and obscure what's actually still open.
- **`session_log.md` `## Historical Session Entries`** — completed
  work archive. Prepend new entries (reverse chronological). Each
  entry: date, one-line summary, root cause, files changed, test
  results. This is the long-term history; `status.md` points here.
  Resolved TODOs land here as part of the session entry that closed
  them (with a "Resolves: <TODO title>" line).
- **`status.md` `## Test Status`** — current pass/fail/timeout
  table for the test suite. Updated after each full or partial run.

## Resolving a TODO

When a `## Open Issues / TODOs` item is fixed or otherwise closed:

1. **Remove it from `status.md` `## Open Issues / TODOs`** — delete
   the whole `### <priority> — <title>` block. Do NOT leave a
   `### RESOLVED — <title>` stub; the status board should only show
   what is still OPEN.
2. **Record the resolution in `session_log.md`** — either add a new
   session entry (if a distinct debugging/implementation session) or
   append a "Resolves: <TODO title>" line to the current session's
   entry. Include the root cause and the fix (files changed).
3. **If the resolution is non-obvious or a reusable pitfall**, also
   add it to the "Known Project Traps" section of this skill.

This keeps `status.md` concise — a reader scanning `## Open Issues
/ TODOs` sees ONLY work that still needs doing. History lives in
`session_log.md`.

## Keeping `status.md` concise

`status.md` is a status board, not a narrative. Keep it scannable:

- **`## Current Focus`** — ONE paragraph. If it grows past ~10 lines,
  move detail to `session_log.md` and leave a summary + pointer.
- **`## Test Status`** — tables only (PASS/FAIL/TIMEOUT + one-line
  notes). No prose. Long explanations go to `session_log.md` or an
  Open Issues entry.
- **`## Open Issues / TODOs`** — one short paragraph per item
  (symptom + next step). Multi-paragraph root-cause analysis belongs
  in `session_log.md`; the TODO just points at it.
- **`## Recent Changes`** — one-line pointer to `session_log.md`.
  Never accumulates entries.
- **`## Reference`** — links to session_log, skill, runners. Static.

If `status.md` grows past ~300 lines, audit each section for content
that should have moved to `session_log.md`.

## `status.md` format

```markdown
# PyO3 CL Model — Project Status

Last updated: <YYYY-MM-DD> (session: <brief id>)

## Current Focus
<one-paragraph summary of the CURRENT task — what test/bug/feature,
which block, which spec/ADR. Overwrite at task start; update on key
discovery; move to session_log.md or TODO at task end.>

## Test Status
| Test | Status | Notes |
|------|--------|-------|
| rv64ui-p-add | PASS | tohost=1 |
| rv64ui-p-addi | PASS | needs PYTHONHASHSEED=1 |
| ... | ... | ... |

## Recent Changes
Moved to session_log.md.

## Open Issues / TODOs
- [INCOMPLETE] <date>: <task moved here because it was not finished>
- <unresolved items, spec gaps escalated to user, etc.>

## Reference
- Historical session log: [session_log.md](session_log.md)
```

Keep entries concise — this is a status board, not a narrative. Append
to session_log.md rather than overwriting history.
