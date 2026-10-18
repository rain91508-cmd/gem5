# _TEMPLATE_ — PyO3 CL Block Specification

> **HOW TO USE (delete this header block, all `<!-- guidance -->` comments, and both
> Appendices when instantiating):**
>
> 1. Copy this file to `docs/block_spec_cl/{BlockName}_Block_Spec.md` (**Variant A:
>    full block**, e.g. Fetch/Commit/BAC/IQ) or
>    `docs/block_spec_cl/{Name}CL_SubBlock_Spec.md` (**Variant B: sub-block**,
>    e.g. StoreSetCL/DTLBProbeCL/SQStoreCL — see Appendix A for the delta).
> 2. Fill every `{placeholder}`. Keep the section numbering; if a section is truly
>    empty write `N/A: {reason}` instead of deleting it silently.
> 3. Normative writing requirements (from `docs/flow/block_spec.md`):
>    (a) complete enough for a **full functional implementation from this document
>    alone**; (b) document **every interface and its timing**; (c) traceable to the
>    **gem5 C++** of the same block; (d) **hardware-implementation friendly**;
>    (e) internally consistent **and** consistent with the top spec and sibling
>    specs; (f) concise — no legacy interfaces, no change-history narrative.
> 4. v2-generation specs (replacing a v1 spec) additionally carry **§0 Concepts and
>    Invariants**, an **Assumed decisions** section, and a **Delta vs v1** section —
>    keep all three; a v2 spec must be **self-contained** ("every rule needed to
>    implement this block is stated here").
> 5. Language: English, present tense, normative mood ("X reads / buffers /
>    commits" — not "X would").

---

# {BlockName} Block — Block Specification

> **Parent spec:** [{Parent}_Block_Spec.md]({Parent}_Block_Spec.md)
> **Top spec:** [HW_Friendly_O3_Architecture_Spec.md](../top_spec/HW_Friendly_O3_Architecture_Spec.md)
> **Sibling specs:** [{Sibling}_Block_Spec.md]({Sibling}_Block_Spec.md), ...
> **gem5 reference:** `src/cpu/o3/{file}.hh`, `src/cpu/o3/{file}.cc`
> **Implementation:** `pymtl3/o3/{block}_cl.py` (Next-State Pattern, 5-layer CL)
> **ADRs:** [ADR {nnnn} — {title}](../superpowers/{area}/adr/{nnnn}-{slug}.md), ...
<!-- guidance: keep links relative to docs/block_spec_cl/. Cite the exact gem5 C++
     files this spec is derived from — the spec must stay reconcilable against them.
     List only ADRs that changed this block's behavior, not every ADR ever written. -->

{One paragraph: what this block owns, its pipeline position, who calls it and whom
it calls, and the single most important behavioral contract. Self-contained — a
reader must not need to open the parent spec to know what this block is and does.}
<!-- guidance: v2-style specs put "Self-contained: every rule needed to implement
     this block is stated here." plus sub-block inventory (what is specified inside
     this doc vs cross-referenced) into this preamble. -->

> **Architectural context ({source ADR / ruling}):**
>
> - **{Ruling 1 — restated here in full, normative.}** {Consequence for this block.}
> - **{Ruling 2.}** {Consequence.}
<!-- guidance: include ONLY when the block inherits cross-cutting rulings (e.g.
     pyisa scope boundary, squash protocol, GHR policy). Restate the ruling; do not
     just link it. -->

## 0. Concepts and Invariants (normative)
<!-- guidance: REQUIRED for v2-generation specs; optional but recommended for a new
     block with named concepts. Two parts:
     (1) a concept table defining every named term the spec uses (entry types,
     phases, derived quantities); shared concepts may be inherited by explicit
     reference ("{Other} spec §0 — part of this spec by inclusion");
     (2) invariants with stable IDs (I1, I2, ...) that any implementation and any
     verification probe must preserve. Each invariant must be OBSERVABLE — state
     how to check it at runtime (probe/assertion/field equality), not aspirationally.
     Record user rulings inline with the ruling date, e.g. "(normative; user ruling
     2026-09-22)". -->

| Concept | Definition |
|---------|------------|
| {Name (ABBR)} | {Definition; where it lives; how it is derived; width.} |

- **I1 ({name})** — {Statement. The mechanism that maintains it. How it is
  checked at runtime: {probe / assertion / field equality}.}
- **I2 ({name})** — {Statement + mechanism + check.}
- **{Policy name}** ({ADR ref}): {one-line policy statement.}

## 1. Interfaces and Signals

Notation:

- `N_{x} = {formula in parameters, e.g. commitWidth × MaxDestRegs}`
- `{W} = {formula}`
<!-- guidance: open with EVERY derived width formula used in the tables below, so
     the tables stay width-symbolic. Then the global timing classification: -->

All combinational signals are resolved within one CL cycle (`@update_once` or
direct wire). Registered signals are latched at the cycle boundary (`@update_ff`).

### 1.1 {Source} → {Block}: `{port_or_method}` ({CalleeIfcCL | CallerIfcCL | Combinational read | Method}, {Registered, 1-cycle | Combinational})

{1–3 sentences: what crosses, when it is produced and consumed, and the
handshake/ordering contract (who may deassert, what a stall means).}

| Signal / Field | Width | Description |
|--------|-------|-------------|
| `{name}` | {width expr} | {Semantics; producer; consumer; encoding; sentinel values ("`-1` = not supplied; a missing id is a hard error"); edge cases.} |
| `{name}` | {width expr} | {...} |

> **Latency rationale:** {Why this interface is combinational vs registered —
> what must complete within the cycle, and what breaks if it slips one cycle.}
<!-- guidance: EVERY interface subsection carries a latency rationale. Heading
     grammar: `### 1.x {Source} → {Sink}: \`{name}\` ({transport}, {timing})`.
     Use letter suffixes (1.3a) for a closely-coupled response port of 1.3, and
     `####` depth for sub-block interfaces (e.g. 1.6.1 BTB). -->

### 1.2 {Block} → {Sink}: `{port}` ({CalleeIfcCL | CallerIfcCL}, {timing})

{Same table shape. For CallerIfcCL outputs state the calling site: "called from
`@update_once` (Layer 2–4) only — never from `@update_ff`."}

> **Latency rationale:** {...}

### 1.3 {Peer} ↔ {Block}: `{port}` ({Combinational read | Backward control bus})

{Combinational read = same-cycle status/query of sibling committed state; state
what version of the peer's state is visible (committed `state_*`, not the peer's
`pending_*`). Backward-bus inputs are registered `bc_*` broadcasts read in
`checkSignalsAndUpdate()` (`@update_once`).}

> **Latency rationale:** {...}

<!-- guidance: finish §1 with a completeness sweep — every wire/method that exists
     on the block boundary appears exactly once in §1. If an interface exists only
     for completeness (no consumer), say so explicitly: "(completeness; unused in
     this configuration)". -->

## 2. Internal Data Structures

| Variable | Type | Description |
|----------|------|-------------|
| `state_{name}[{idx}]` | SRAM | {Purpose; indexed by what hash/counter; entry fields; who reads; who writes (§ refs).} |
| `state_{name}[{idx}]` | CAM | {Key; payload; search pattern.} |
| `state_{name}` | FF / int | {Single register or small counter; width; wrap policy.} |
| `pending_{name}` | wire | {Layer-1 buffer or Layer-2–4 next-state staging; consumed and cleared by `@update_ff`.} |

### 2.x {Entry format} (e.g. `{Name} Entry Structure`)

| Field | Width | Description |
|-------|-------|-------------|
| `{field}` | {width} | {Semantics; who sets; who consumes; lifetime.} |

> **SRAM sizing:** {depth} = `{param}` ({power-of-two constraint, indexed by what});
> widths: {field} = `{formula}`. {Banking / multi-ported note when relevant.}
>
> **State mutation discipline:** all `state_*` variables are mutated **only** in
> `@update_ff` (Layer 5). CalleeIfcCL methods buffer into `pending_*` (Layer 1);
> `@update_once` (Layers 2–4) computes next state into `pending_*` and may call
> CallerIfcCL outputs; no interface calls are permitted inside `@update_ff`.
<!-- guidance: name every structurally shared or aliasing-prone state and state the
     invariant that keeps the two iterators/counters distinct (the classic bug
     class: "conflating X and Y would cause committed entries to be skipped"). -->

## 3. Functionalities

### 3.1 `{method}({args})` — {Purpose}

1. {Step — exact algorithm, guards, and widths.}
2. {Step.}
3. {Step; return values specified for every path.}

> {Who calls this, at which pipeline event, and the cross-reference to the caller's
> spec §. Note any ADR that fixed this behavior: `<!-- ADR nnnn -->`.}
<!-- guidance: one subsection per public method / per @update block. Order them by
     pipeline event (insert → execute → commit → squash), not alphabetically.
     For anything not a single-cycle atomic step, show the CL decomposition inline: -->

### 3.x `{up_once_name}` / `{up_ff_name}` — {Multi-cycle or split-phase behavior}

```text
# Layer 1 — CalleeIfcCL method (buffers only)
{what is buffered into pending_*; what is returned same-cycle}

# Layer 2-4 — @update_once (combinational; reads committed state_*)
{iteration/scan performed; CallerIfcCL calls issued; per-cycle width limit;
  resume points for multi-cycle walks (which FSM state the entry rests in)}

# Layer 5 — @update_ff (only site that mutates state_*)
{what commits at the edge; which pending_* are consumed and cleared}
```
<!-- guidance: for every multi-cycle walk state the per-cycle width limit, the
     walk predicate, and the resume mechanism (saved entry state / transient FSM
     state). "Transient state — the entry leaves it within one @update_once
     cycle" is the pattern to spell out. -->

### 3.y Squash handling — {squash flavors handled}

{Each squash flavor (corrective / bulk / drain / placeholder) in one sub-list:
trigger, boundary computation, what is invalidated vs retained, bandwidth
(entries/cycle), and the interfaces fired. Reference the FSM §6.}

## 4. Timing

### 4.1 CL Layer Mapping

| Concern | Layer / site |
|---------|--------------|
| {Routing / pure computation} | Combinational (`@update_once`, Layers 2–4) |
| {Interface request intake} | Layer 1 — CalleeIfcCL method, buffered |
| {State commit} | Layer 5 — `@update_ff`; runs **before** `@update_once` within a sim_tick |
| {CallerIfcCL calls to peers} | Layer 2–4 only |

### 4.2 Operation Latency

| Operation | Latency | Notes |
|-----------|---------|-------|
| `{op}` | Combinational (same cycle) | {Why it must close in-cycle.} |
| `{op}` | 1 cycle (buffered → `@update_ff`) | {Standard CalleeIfcCL discipline.} |
| `{op}` | {n} cycles | {Walk width / resume points.} |

### 4.3 Per-Cycle Phase Ordering (within `tick()`)

{Numbered order of what happens inside one CL cycle: which reads see which
writes, where the registered-input snapshot is taken, which bypasses exist.}
<!-- guidance: same-cycle hazard rules belong here (e.g. "a squash-recovery write
     is visible to same-cycle reads via bypass"), plus the arbitration priority
     when multiple writers hit one register. -->

### 4.4 Critical Paths

{The 1–3 critical paths with their budget and the structural reason they close.}

## 5. Major Data Flows

### 5.1 {Normal operation scenario, e.g. "Dispatch → Insert → Execute → Wakeup"}

1. {Step — block A does X (§ ref), cycle N.}
2. {Step — block B observes Y, cycle N or N+1.}
3. ...

### 5.2 {Exception scenario, e.g. "Squash recovery"}

{Same shape. Cover every exception flow claimed in §3 — if §3 has a squash path,
§5 has its end-to-end walk.}
<!-- guidance: flows are cross-block narratives with cycle annotations and § refs
     into both specs. A reader replays the machine from §5 alone. -->

## 6. Control FSM — States, Transitions, and Actions

### 6.1 {Scope, e.g. "Per-Thread Status FSM"}

#### State Definitions

| State | Meaning |
|-------|---------|
| `{State}` | {Invariant held while in this state.} |

#### Complete Transition Table

| Current state | Event / condition | Next state | Actions |
|---------------|-------------------|------------|---------|
| `{S}` | {cond} | `{S'}` | {outputs, `pending_*` writes, counters} |

#### Transition Priority (Same-Cycle Arbitration)

1. {Highest-priority event — evaluated first.}
2. {...}
<!-- guidance: the priority list is mandatory whenever two events can fire in the
     same cycle; state what happens to the loser (deferred / dropped / NACK). -->

### 6.2 Reset and Initialization

{Every state structure's reset value; what is seeded vs zeroed; behavior of the
first cycle after reset.}

## 7. Design Parameters

| Parameter | Default / Typical | Description |
|-----------|-------------------|-------------|
| `{Param}` | {value or formula} | {What it sizes; constraints tying it to other blocks' parameters.} |

**Storage size:** {total bits/bytes for a typical config; banking / implementation
strategy guidance when non-trivial.}

### 7.x Validation Constraints

- {Invariant the configuration must satisfy, e.g. port-count equations, width
  inequalities, "X ≥ Y or the atomicity check is unsound".}
<!-- guidance: validation constraints are machine-checkable statements about the
     parameter set, not behavior. They are what a config sweep asserts. -->

## 8. CL Modeling Conventions

| Concern | Convention |
|---------|-----------|
| {Routing / pure datapath decisions} | Combinational (`@update_once`) — {returns a Status enum so the caller controls pop + FSM transitions, etc.} |
| {Buffers, queues, FSM} | State (`@update_ff`) — `@update_once` buffers decisions into `pending_*`; `@update_ff` commits and clears |
| {Self-generated control to peers} | Combinational (`@update_once`), point-to-point — {guard conditions stated} |
| {Backward-bus inputs} | Registered — read in `checkSignalsAndUpdate()` (`@update_once`) |
| Callee interface ({port}) | `CalleeIfcCL` — buffers into `pending_*` (Layer 1); `@update_ff` (Layer 5) commits |
| `@update_ff` ordering | Runs BEFORE `@update_once` in a sim_tick; no interface calls inside `@update_ff` |
| {Squash} | {Walk vs bulk-clear; bandwidth; what is NOT squashed.} |

> **Scope statement:** {e.g. "No datapath in {Block}: {Block} makes no CallerIfcCL
> calls to {peers}; all coordination flows through {the control block} or the
> backward bus."}
<!-- guidance: the last row-set plus the scope statement prevent the classic
     integration bug of a hidden caller/callee edge. Adapt rows; keep the table
     one-line-per-concern. -->

## 9. Cross-References and Status

<!-- guidance: keep ONLY the subsections below that carry content; delete the rest. -->

### 9.1 Consistency with Top-Level / Sibling Specs

- {Each reconciliation point: "matches {spec} §{n}"; if a deliberate deviation
  exists, state it as "**Deviation from gem5** ({reason}): {what and why}".}

### 9.2 Assumed Decisions (grill-reversible, localized)
<!-- guidance: v2-style sections — list every decision taken without a user ruling
     that is local to this block and reversible without interface change, each with
     the alternative rejected and why. -->

### 9.3 Delta vs v1 (interface-disposition summary)
<!-- guidance: v2 specs only — a table of every v1 interface → v2 disposition
     (unchanged / renamed / split / deleted), so reviewers of the old spec can
     audit the migration in one place. -->

### 9.4 Simplifications (TODO)

- {Known simplification; inherited-from reference if relocated; trigger for
  removing it.}

---

# Appendix A — Variant B: sub-block spec delta (delete when instantiating)

A sub-block spec (StoreSetCL / DTLBProbeCL / SQStoreCL / LQCoreCL /
LSQParentCL style) is the lean form of the same discipline. Compared to
Variant A:

1. **Preamble** gains a **Parent spec** line citing the exact parent §s that
   reference this sub-block, plus a **Reference (logic relocated from)** line
   when the logic moved from another block.
2. **Keep** §1 Interfaces, §2 Internal State, §3 Functionalities, §4 Timing.
   Section titles: `Interfaces` / `Internal State` (not "Data Structures").
3. **§1 must end** with an explicit `CallerIfcCL Outputs` subsection — for a
   purely reactive sub-block: "has **no CallerIfcCL outputs** — it is purely
   reactive (queried by others via CalleeIfcCL)."
4. **§2 closes** with the state-mutation-discipline callout (same text as
   Variant A §2).
5. **§5 is Simplifications (TODO)** — replaces Design Parameters when the
   sub-block inherits all parameters from its parent; otherwise keep a slim §7.
6. **No §5 Data Flows / §6 FSM** unless the sub-block owns an FSM; internal
   entry FSMs (e.g. SQ Entry FSM) live inside §2.
7. Interface numbering may use letter suffixes heavily (1.1a, 3.1a) for
   variants of a port added by a later ADR — keep the original subsection
   intact and add the delta as a suffixed sibling.
8. **§6 Test Obligations / §8 Open Items:** Variant B specs carry a §6 Test
   Obligations (TDD) section and a §8 Open Items section, with §7 (v1 Delta)
   between them — the §5/§6 Data-Flows/FSM sections of Variant A are dropped,
   so these numbers are the Variant B section numbers, not Variant A's.

# Appendix B — Convention reference (delete when instantiating)

## B.1 CL 5-layer decomposition (normative)

| Layer | Site | Allowed | Forbidden |
|-------|------|---------|-----------|
| 1 | `CalleeIfcCL` method | Buffer request into `pending_*`; same-cycle combinational reads to form the response | Mutate `state_*` |
| 2–4 | `@update_once` | Read committed `state_*`; call `CallerIfcCL` outputs; compute next state into `pending_*`; multi-cycle scans with explicit resume points | Commit state |
| 5 | `@update_ff` | The **only** site that mutates `state_*`; consumes and clears `pending_*` | **Any interface call** |

Ordering: within one sim_tick, `@update_ff` runs **before** `@update_once`.
Registered interface outputs therefore present this-cycle inputs at the next
cycle's `@update_once`.

## B.2 Transport taxonomy (use in every §1 heading)

| Transport | Meaning | Timing |
|-----------|---------|--------|
| `CalleeIfcCL` | Peer calls us; request buffered (Layer 1) | Response readable same-cycle only if combinational |
| `CallerIfcCL` | We call a peer | From `@update_once` only |
| Combinational read | Same-cycle status/query of peer committed state | 0-cycle |
| Registered, 1-cycle | Pipeline-register crossing, latched at `@update_ff` | 1 cycle |
| Backward control bus | Registered `bc_*` broadcast | 1 cycle |
| Method | Pure query on our own state (e.g. `has_stale(tid)`) | 0-cycle |

## B.3 Naming and callout conventions

- `state_*` = committed registers; `pending_*` = staging; `bc_*` = backward-bus;
  `ic_*` = control-plane broadcasts; `up_ff_*` / `up_once_*` = upblock names.
- ADR annotations: `> **ADR nnnn — {claim}:** {restated point}` as blockquote;
  inline `<!-- ADR nnnn -->` markers at the exact normative line.
- Supersession: `**SUPERSEDED** (ADR nnnn; was: {old rule})` — keep the old text
  struck by the marker, do not silently rewrite history inside a section.
- User rulings carry their date: `(normative; user ruling YYYY-MM-DD)`.
- Every interface subsection: `> **Latency rationale:** ...` callout.
- Widths are symbolic (`SeqNumWidth`, `log2(FTQSize+1)`) — formulas live in the
  §1 Notation block and §7 parameter table, never inline in field tables.

# Appendix C — Quality checklist (gate before review; delete when instantiating)

1. [ ] A full functional implementation is possible from this document alone (no
      code reading required).
2. [ ] Every boundary wire/method appears exactly once in §1, with transport,
      timing, field table, and latency rationale.
3. [ ] Every `state_*` appears in §2 with type, indexing, sizing, and mutation
      discipline; every multi-writer register has an arbitration rule.
4. [ ] Every §3 function states caller, trigger event, per-cycle width limits,
      and resume points for multi-cycle walks.
5. [ ] Every squash/reset path covers every structure in §2 (nothing survives
      unaccounted).
6. [ ] Same-cycle hazard rules (what reads which version of what) are explicit
      in §4.3.
7. [ ] §5 replays every scenario claimed in §3, cross-block, with cycle numbers.
8. [ ] FSM: complete transition table + same-cycle priority + reset values.
9. [ ] §7 has validation constraints (machine-checkable parameter relations).
10. [ ] Traceable to gem5 C++ (files cited in preamble); deliberate deviations
     are labeled "Deviation from gem5 ({reason})".
11. [ ] Consistent with top spec and sibling specs; conflicts resolved, not
     duplicated; cross-references use exact § numbers.
12. [ ] No legacy interfaces, no change-history narrative; ADR citations carry
     the normative point, not just a link.
13. [ ] HW-friendly: no unbounded loops, no polling, all widths/ports explicit,
     banking feasible for the largest parameterization.
14. [ ] v2 specs: §0 invariants are observable (each has a runtime check), the
     spec is self-contained, and §9.3 dispositions every v1 interface.
