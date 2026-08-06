# CL Modeling Checklist

Use this checklist before declaring a CL model complete and ready for RTL conversion. Each item must pass before proceeding.

Items marked with `[x] (R{rule})` are automatically checked by the CL static checker (`cl_checker`).

---

## 1. State Update Discipline

- [x] (R14) **Each state variable is updated in exactly one `@update_ff` block**
  - Different state variables can be in different `@update_ff` blocks
  - The same state variable must not be updated in multiple `@update_ff` or `@update` blocks
  - No state mutation outside `@update_ff` (e.g., in methods called by other components)
  - If a method needs to modify state, buffer it through a pending variable (modeled as a wire) and process in `@update_ff`

- [ ] **Pending buffer pattern for cross-component state modification**
  - **Who can process pending variables:**
    - `@update_ff` — for **persistent state updates** (registers, SRAM, queues) when it is the last consumer of `pending_op_*` arrays. Clears `pending_*` after applying.
    - `@update_once` — for **transitory forwarding** (same-cycle read → forward → clear). Requires explicit constraint `M(method) < U(update_once)` to ensure the method stores before the update block reads.
  - **The last consumer clears `pending_*`** — whoever reads it last is responsible for clearing it. This is NOT tied to a specific layer number.
  - **`@update_ff` MUST NOT clear `pending_*` that Layer 4 consumes** — in CL mode `@update_ff` runs BEFORE `@update_once`, so clearing would destroy pending ops before Layer 4 can process them.
  - [x] (R19) CalleeIfcCL methods only buffer requests to pending variables (e.g., `_pa_*`, `_ps_*`)
  - Processing order examples: cancel → commit → squash (for `@update_ff`); or read pending → compute `_next_*` → clear pending (for `@update_once`)
  - [x] (R20) **`rdy()` guard must check pending buffer availability** — otherwise unprocessed data is silently overwritten:
    ```python
    # ✅ Correct: rdy checks pending slot is free
    @non_blocking(lambda s: s.pending_var is None)
    def recv(s, msg):
        s.pending_var = msg

    # ❌ Wrong: no guard — second call overwrites first
    @non_blocking(lambda s: True)
    def recv(s, msg):
        s.pending_var = msg
    ```
  - **Clear consumed entries immediately** — set `s.pending_var = None` (or equivalent) in the processing block after the data is consumed, so the `rdy()` guard can accept new data next cycle

- [ ] **CL 5-layer decomposition followed**
  - [x] (R19) CalleeIfcCL methods (Layer 1) only write to `pending_*` variables, only read `state_*` variables
  - [x] (R20) `rdy()` guard checks `pending_*` availability before accepting new requests
  - `@update_once` processing blocks (Layers 2-4):
    - Layer 2 (input processing): reads `pending_*` → writes `next_*`
    - Layer 3 (intermediate): reads `next_*` from other blocks → writes `next_*`
    - Layer 4 (caller): reads `pending_*` or `next_*`, makes external CalleeIfcCL calls
  - `s.add_constraints(M(callee_method) < U(update_once_block))` for each producer/consumer pair
  - `@update_ff` (Layer 5):
    - [x] (R17) Resets all `state_*` variables on `s.reset`
    - Commits `next_*` → `state_*` on normal cycles
    - Commits `pending_op_*` → `state_*` when it is the last consumer (clears after apply)
    - **MUST NOT clear `pending_*` consumed by Layer 4** — `@update_ff` runs before `@update_once`
    - [x] (R16, R18) No interface calls inside @update_ff
    - No complex processing — only state assignment
  - Layer ordering maintained by constraints: `M(callee) < U(input) < U(caller)` — @update_ff ordering is guaranteed by the scheduler (separate phase)

- [ ] **Constraint discipline — constraints express SAME-CYCLE data dependencies only**
  - `@update_once` blocks are **combinational logic within one cycle**: they read `pending_*`/`next_*` written earlier in the same tick and produce outputs consumed in the same tick. Constraints (`M<U`, `U<U`) declare the ordering of this combinational data flow — which write must be observed by which read *in the same cycle*.
  - **Cross-cycle handoff is `@update_ff`'s job, NOT constraints.** `@update_ff` commits `next_*`/`pending_*` → `state_*` at the clock edge, providing the 1-cycle register that carries data to the next cycle. A constraint cannot and must not be used to force "process N-1's data before arming N's data" across cycles — that is exactly what the `@update_ff` register boundary does for free.
  - **Anti-pattern — U<U parent-child ordering to force cross-cycle serialization.** Do NOT write `U(child.up_process) < U(parent.up_process)` (or the reverse) to make a child process last-cycle's data before the parent writes this cycle's data. This misuses a same-cycle combinational constraint to express a cross-cycle relationship. It forces the wrong order within a cycle and, worse, can create a combinational cycle (it pairs with the legitimate `M(callee) < U(child)` that propagates to `U(parent) < U(child)`).
  - **The fix, not a constraint, for cross-cycle ordering:**
    - To order a `CalleeIfcCL` write against the `@update_once` block that consumes it: `M(callee) < U(block)` — a legitimate **same-cycle** (M→U) dependency.
    - To order two phases of one block's work within a cycle: split the block and add `U(phase1) < U(phase2)`.
    - To carry data across a cycle: rely on `@update_ff` (the register). Do NOT add a constraint for it.
  - **Hardware mental model:** `pending_*`/`next_*` are combinational wires (visible same-cycle); `state_*` are registers (committed at the edge). Constraints order wires; registers separate cycles. Using a constraint to span cycles is modeling a combinational loop where hardware has a register — an architectural mismatch that the scheduler will reject (`UpblkCyclicError`) or, if it slips through, will produce wrong same-cycle ordering.

- [ ] **`@update_ff` execution order between components is undefined**
  - Cannot rely on child `@update_ff` running before parent `@update_ff`
  - Cannot rely on parent `@update_ff` running before child `@update_ff`
  - Cross-component data dependencies must go through combinational interfaces (CalleeIfcCL), not `@update_ff` ordering

- [ ] **No multi-phase dependencies within `@update_ff`**
  - Phase 2 cannot read state modified by Phase 1 in the same cycle
  - If needed, restructure to combinational chaining in `@update` or use explicit FSM

- [ ] **PyMTL3 Component Does not directly define tick function**
  - if a tick function exist, it should be broken into sequential and combinational parts. And use update_once/update/update_ff blocks to implement the related logic. And it should not be considered as a interface function, as tick is supposed to be called by framework, not other components.

## 2. Algorithmic Complexity

- [ ] **No O(N) operations on the common-case path**
  - Every pop/insert/push should be O(1)
  - Full-array scans, compaction, repacking on every transaction should be flagged to user
  - Exception: if the CL file contains a comment explicitly confirming the parallel scan is desired (e.g., `# Parallel scan: OK for small N`), accept it

- [x] (R23, R05, R21, R22) **Iteration is bounded and explicit**
  - [x] (R23) All loops use `for i in range(N)` with compile-time constant N
  - [x] (R05, R21) No `while` loops with variable termination
  - [x] (R22) No recursive algorithms

- [ ] **Iteration order is intentional**
  - If iterating tail→head (youngest→oldest), document why
  - If order doesn't matter, state explicitly

## 3. Data Structures

- [x] (R24) **Fixed-size arrays only**
  - No dynamically growing/shrinking Python lists or dicts
  - Pre-allocate to maximum size; use valid flags for occupancy

- [ ] **Array sizes are power of 2 where used with modulo indexing**
  - `% N` requires hardware divider if N is not power of 2
  - Before assuming N should be power of 2, check code comments or ask user for confirmation
  - Alternative: use comparator-based wrap (`if idx == N-1: idx = 0 else: idx += 1`)

- [ ] **Signal-indexed array access is intentional**
  - `array[signal]` where index is a runtime value is handled by RTL conversion (MUX tree or SRAM)
  - No action needed in CL; RTL designer will choose appropriate implementation

## 4. Interfaces

- [x] (R26) **Cross-component calls use `CalleeIfcCL`/`CallerIfcCL`**
  - No direct method calls between components
  - [x] (R27) All interfaces have proper `rdy()` methods

- [x] (R37) **Callback or function pointer patterns are intentional**
  - `for_all_entries(tid, func)` is valid in CL; RTL conversion will inline per-caller or add iterator interface. No action needed in CL.
  - if callback is used in interface function, the callback function may access or change state in both caller and callee component. it's not allowed, and need to break the callback functionality into caller and callee component.

- [ ] **Handshake-only interfaces (`Type=None`) are truly data-less**
  - If data is passed implicitly, make it explicit in the interface type

## 5. Data Types

- [x] (R28) **All message and internal data structure types use `@dataclass`**
  - No plain dicts or tuples passed across interfaces
  - Optional fields use explicit `Optional[T]` with `None` default
  - If class is defined using `__slots__`, convert it to `@dataclass`

- [ ] **Bit widths are explicit or derivable**
  - Every `int` field should have a documented range
  - Every `bool` is a single bit
  - Enums have explicit integer values

## 6. Reset and Initialization

- [x] (R17) **All state has explicit reset value**
  - Every variable in `@update_ff` is assigned in the `if s.reset:` branch
  - No implicit Python defaults (e.g., `s.count = 0` is explicit; `[]` is not)

- [ ] **Reset behavior matches hardware semantics**
  - Synchronous reset only (PyMTL3 `@update_ff` reset)
  - No asynchronous reset assumptions

## 7. Timing and Cycle Accuracy

- [ ] **CL cycle timing matches intended RTL timing**
  - `@update_ff` boundaries are intentional pipeline stages
  - One-cycle delays (SRAM bubbles) are explicitly modeled
  - No hidden combinational paths that will become multi-cycle in RTL

- [ ] **Simultaneous operations are well-defined**
  - If two methods can be called in the same cycle, define their interaction
  - Priority order is explicit (e.g., squash > pop > insert)

## 8. Dead Code and Redundancy

- [x] (R29) **All interfaces are used**
  - No unused `CallerIfcCL` or `CalleeIfcCL` ports
  - If an interface exists for future use, document it

- [ ] **All method parameters are used**
  - Unused parameters (e.g., `tid` in `is_full(tid)`) are removed

- [ ] **All state fields are modified after initialization**
  - Fields that are never modified after reset can be constants, not state

- [ ] **Debug-only code is isolated from state logic**
  - `print`, `line_trace`, and trace-only checks belong in `line_trace()` methods,
    not in `@update_once` or `@update_ff` dispatch logic
  - Debug assertions (`assert`) are acceptable in method bodies; they are
    compiled out in optimized Python and have no RTL equivalent

## 9. Documentation

- [ ] **Module has header comment with:**
  - Purpose and responsibility
  - Interface contract (what each method does, rdy conditions)
  - State invariants

- [ ] **Complex algorithms have inline comments**
  - Why, not just what
  - References to spec sections

---

## Sign-off

Before declaring CL model complete:

1. [x] Run `python -m cl_checker <path>` — all violations reviewed and resolved
2. [ ] Run `pytest` — all tests pass
3. [ ] Run with `linetrace=True` — waveforms match expected behavior
4. [ ] Review this checklist — all items checked
5. [ ] **Trigger RTL-designer skill for conversion review**

---

## Additional Checker Rules (Beyond Checklist)

The CL static checker also enforces rules not explicitly listed above:

| Rule | Description | Severity |
|------|-------------|----------|
| [x] (R14a) | Each pending var updated in exactly one callee method | error |
| [x] (R14b) | Each next var updated in exactly one @update_once | error |
| [x] (R18) | Interface calls only in allowed locations | error |
| [x] (R30) | Sub-component interfaces must be exposed at parent level | error |
| [x] (R31) | Config variables must have cfg_ prefix | warning |
| [x] (R32) | No external function/method calls not defined in construct | warning |
| [x] (R33) | String literals should use Enum instead | warning |
| [x] (R34) | CalleeIfcCL methods must be defined inside construct() | warning |
| [x] (R_VAR) | Variables must have pending_/next_/state_ prefix | error |
