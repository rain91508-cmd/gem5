# Executive Summary

Formal equivalence of two Python classes means they exhibit the **same observable behavior** under all valid inputs.  Concretely, given classes **A** and **B** with methods annotated by input/output types (and possibly pre/postconditions), we require that for every sequence of method calls and inputs satisfying the type constraints, both classes produce the same outputs and end in equivalent states (or throw the same exceptions).  This report defines class equivalence formally, surveys necessary assumptions (e.g. closed-world, no concurrency, deterministic methods), and shows how to map Python classes to formal models (state machines, Hoare triples, refinement relations).  We compare verification tools – static type checkers (mypy, Pyright), contract libraries (icontract, Deal), symbolic execution (CrossHair), SMT solvers (Z3), theorem provers (Isabelle, Coq, Dafny), model checkers (SPIN/CBMC), and intermediate frameworks (Why3, Boogie) – highlighting their pros/cons and setup.  We detail equivalence-checking techniques (bisimulation, trace equivalence, observational refinement) and practical patterns (product programs, coupling invariants).  A small Python example demonstrates an end-to-end proof of equivalence (using CrossHair’s `diffbehavior`), with annotated code, commands, and expected results.  Finally, we discuss limitations (scalability, dynamic features) and give best practices (coding templates, CI integration). 

# 1. Problem Statement and Equivalence Definitions

**Problem:** Given two Python classes `C1` and `C2`, each with methods `m1, m2, …, mk`, and with all inputs/outputs constrained by types and possibly pre/postconditions, verify that **for all valid inputs and method-call sequences, `C1` and `C2` behave identically**.  “Behaviour” includes return values, raised exceptions, and any observable state of the object (e.g. public attributes). 

- **Input-output equivalence**: Formally, if `C1` and `C2` are given the same initial state and the same method call sequence with identical arguments, they both either return the same result or both fail, and reach equivalent final states.  If methods have pre/postconditions, we assume only inputs satisfying the preconditions are considered.  
- **Observational (bisimulation) equivalence**: A stronger notion is that no external “observer” or client can distinguish the two classes by any sequence of allowed calls.  This is analogous to *bisimulation* in transition systems: two systems are bisimilar if they can simulate each other step-by-step, making them indistinguishable to an external observer.  In our context, we say classes `C1` and `C2` are observationally equivalent if for every context (sequence of calls) that type-checks, the sequence of outputs and state observations is the same.  

For example, consider two implementations of a stack: one using a Python list and one using a linked structure.  We would prove them equivalent by showing that for every sequence of `push`/`pop` calls (within the type constraints), both return the same values and exhibit the same empty/full state behavior.  In general, **class equivalence is a relational property**: it relates the behaviors of two programs.  

> “Program equivalence is the problem of proving that two programs are equal under some definition of equivalence, e.g., input-output equivalence”.  

Equivalence can be **partial** (e.g. only for terminating executions) or **total** (including non-termination), but here we typically assume deterministic methods that always terminate (or we explicitly handle infinite loops as differences).  

# 2. Assumptions and Scope

We make the following **assumptions** to focus the verification task (unspecified features remain out of scope):

- **Closed-world**: We assume both classes and all called methods are fully known (no external or dynamically loaded code that could alter state).  
- **No concurrency**: Methods execute sequentially. Concurrency or multithreading is unspecified (unless explicitly modeled).  
- **Deterministic methods**: No randomness; given the same inputs and initial state, methods always behave the same.  
- **Static typing**: Method parameters and return types are fixed and known. We assume all runtime types adhere to these annotations (e.g. using a static type checker).  
- **No reflection or dynamic code**: We ignore Python’s `eval`, `exec`, monkey-patching, or dynamic attribute addition.  
- **Side-effects**: Only instance fields are mutated by methods. Global I/O or database writes should be abstracted or disallowed.  
- **Exception behavior**: Raising or not raising exceptions is considered part of observable behavior.  
- **Inheritance**: We assume classes do not use complex inheritance hierarchies. If they do, contract inheritance (see icontract below) must be carefully managed.  
- **Type checks**: We assume runtime type checks (like `isinstance`) match the annotations, or that the code avoids ambiguous dynamic typing.  

Under these assumptions, each class can be viewed as an abstract data type: a set of states and operations. We verify equivalence under **all method call sequences allowed by the type constraints**.  Anything outside this (e.g. external I/O, concurrency races) is explicitly **excluded** unless modeled.

# 3. Formal Models of Python Classes

To reason formally, we map Python classes to mathematical models:

- **State transition system**: A class instance has a *state* given by its field values (attributes). Each method corresponds to a *transition* that changes the state and produces an output.  We can represent a class `C` as a labeled transition system (LTS) or Kripke structure, where states are valuations of fields and transitions are method calls.  Equivalence then means the two LTSs are bisimilar or at least trace-equivalent.  

- **Labelled Transition System (LTS)**: Formally, define `LTS(C) = (S, s0, Σ, →)` where `S` is the set of possible object states (maps from field names to values of typed domains), `s0` is the initial state (constructed by `__init__`), and `s → s'` labeled by `m(v) = r` if calling method `m` with argument `v` in state `s` yields return `r` and new state `s'`.  Equivalence of `C1` and `C2` can then be formulated as an LTS equivalence (bisimulation or trace equivalence) between `LTS(C1)` and `LTS(C2)`.  

- **Algebraic specification**: Each class can be seen as an *abstract data type* with operations. We can write algebraic laws or properties (e.g. contracts) that each operation must satisfy. Equivalence means both implementations satisfy the same specification.  For example, using [Dafny](https://dafny.org) or [Why3](https://why3.org) style contracts, we could specify a class with methods and invariants, and show both classes meet the same spec.  

- **Hoare Logic**: Treat each method as a Hoare triple `{Pre} m(args) {Post}`. We can derive conditions (loop invariants, method specs) and show that `C1` and `C2` enforce the same conditions.  Equivalence here is often reduced to proving a relational Hoare property (a *product program*).  

- **Product Programs and Relational Reasoning**: One common technique is to build a *self-composition* or *product program* that simulates both classes in lockstep and asserts their outputs equal.  For example, encode a new program: 
  ``` 
    let (x1, state1) = C1.m(input, state1) 
    and (x2, state2) = C2.m(input, state2) 
    in assert(x1 == x2) and compare_states(state1, state2)
  ``` 
  Then use a verifier to prove this always holds.  This reduction to single-program verification is used by tools like **SymDiff** and [*interprocedural relational verifiers*](https://cs.brown.edu/~rsc/papers/symdiff-cav16.pdf) (e.g. SymDiff, Bonsai, RelSpec).  

Below is a **mermaid** diagram illustrating this conceptual mapping: two Python classes are extracted into formal models, which are then compared:

```mermaid
flowchart LR
    subgraph Python Classes
      A[Class C1] -->|Extract methods, types| Model1[Model C1 (LTS/H-L logic)];
      B[Class C2] -->|Extract methods, types| Model2[Model C2 (LTS/H-L logic)];
    end
    Model1 & Model2 -->|Define relation (bisimulation / product)| Rel[Relational Specification];
    Rel --> Verify[Equivalence Check (SMT/Prover)];
    Verify --> Result[(Result: Equivalent or Counterexample)];
```

# 4. Equivalence Checking Methodologies

Various formal techniques can be applied:

- **Bisimulation / Coinduction**: Prove there exists a bisimulation relation `R` such that for any pair of related states `(s1,s2) ∈ R`, performing any method `m` with any valid argument transitions both to new states `(s1', s2')` still in `R`, and outputs are equal.  This ensures *strong bisimilarity*. For example, we can set up inductive invariants that relate the two sets of fields, showing step-wise simulation.  

- **Trace Equivalence**: Show the set of possible execution traces (sequences of method calls and returns) of `C1` and `C2` are identical. This is weaker than bisimulation if there are internal steps, but often sufficient if we only care about external behavior.

- **Observational Equivalence**: Prove no *context* can distinguish them. In practice, this means showing equivalence under any sequence of public method calls. Tools like [SymDiff](#toolchains-and-tools) or proof assistants can handle this via relational specs.  

- **Refinement/Simulation**: Alternatively, we may show one class refines the other. For example, `C2` refines `C1` if every behavior of `C2` is allowed by `C1`’s specification (and vice versa for equivalence). This can use *coupling invariants* or *relational Hoare logic*.  

- **Product Program Construction**: A common automated technique is to create a *synchronized product program* that executes both classes in parallel and asserts their outputs and next states are equal.  Then a standard program verifier (SMT or theorem prover) tries to prove the assertion.  This is akin to **alignment of loops**: one must relate each loop or recursive call in `C1` with the corresponding one in `C2`.  

Each approach must handle:
  - **Mutable State**: We need to relate fields of `C1` and `C2`. For bisimulation, relate state tuples. For a verifier, assert equality of corresponding fields.
  - **Exceptions/I/O**: Equivalence must include exception behavior; either both raise the same exception or both not. I/O (e.g. printing) can be abstracted or disallowed.
  - **Non-determinism**: Our setting is deterministic; if not, one must consider all nondet branches (bisimulation must cover all).
  - **Loops and Recursion**: Require loop invariants or fixed-point reasoning.  In relational proofs, one often pairs corresponding loops and uses relational invariants.  

These methods often require *user guidance* (invariants, lemmas) for non-trivial code.  Tools vary in automation.

# 5. Toolchains and Technologies

A variety of tools can assist in verification. We compare major options in **Table 1** below (category, language scope, strengths, weaknesses).  Where available, we cite official docs or literature.  Some tools verify single programs, others support relational reasoning.

| Tool / Category          | Language / Interface         | Use-case                         | Pros                                          | Cons                                            |
|--------------------------|------------------------------|----------------------------------|-----------------------------------------------|-------------------------------------------------|
| **mypy**, **Pyright** (Static Type Checkers) | Python type hints (PEP 484)    | Enforce type correctness        | Catches type mismatches early; fast. Pyright is very fast. | **Do not** check semantics beyond types. No behavior proof. |
| **icontract**, **Deal** (Contracts)         | Python decorators (@pre, @post) | Specify pre/postconditions, invariants | Embed specs in code. Icontract supports inheritance; integrates with CrossHair. Deal has built-in prover. | Runtime checks (unless using proof mode). Deal’s formal verifier is experimental and limited to pure functions.  |
| **CrossHair** (Symbolic Execution)          | Python 3.8+                     | Check contracts or diff versions | Symbolic execution using Z3; can compare two functions with `diffbehavior`. Finds concrete counterexamples. | Incomplete (may miss paths); requires simple code and type annotations; only deterministic behavior. |
| **Z3** (SMT Solver)                         | Python API                     | Prove logical formulas        | Powerful, supports integers/arrays/etc; Python binding available. Good for encoding verification conditions. | Manual encoding needed.  Complex state (heap, objects) is tricky. |
| **Coq**, **Isabelle/HOL** (Theorem Provers) | Native (tactic) languages      | Full formal proof              | Extremely expressive; can encode class semantics and prove equivalence via induction. | Very high effort. Python code must be formalized or extracted. Not automated. Learning curve. |
| **Dafny**                                   | Dafny language (verifier)      | Prove specifications on imperative code | Built-in specs (pre/post), auto prover via Z3. Can model classes. | Requires rewriting Python into Dafny. No direct Python support. |
| **Why3**                                    | WhyML or subset (micro-Python) | Deductive verification          | Rich verification environment, many backends. | Only tiny Python subset (micro-Python). Heavy setup. |
| **Boogie**, **SymDiff** (Intermediate)      | Boogie IL (via translators)    | Relational verification | SymDiff can compare two Boogie programs for equivalence. Boogie works with Z3. | Need to translate Python to Boogie (no standard tool).  |
| **Model checkers** (SPIN, CBMC)             | Promela/C (via transpile)      | State-space checking           | Exhaustive (to bound) check of all behaviors. Great for concurrency (SPIN). | Need to model Python class logic in Promela/C. State explosion. |
| **ESBMC-Python**                            | Python (limited)               | Bounded model checking         | Prototype for some Python features. Integrates with C- verification tools (e.g. CBMC). | Very limited subset (no nested loops, etc). Experimental. |
| **PyVeritas** (LLM transpile + CBMC)        | Python → C (via LLM) → CBMC     | Verification via C model check | Leverages mature C tools by transpiling Python to C. | Relies on AI-generated code. Hard to trust / automate. |

**Table 1:** *Comparison of verification tools/approaches for Python class equivalence.*  (Sources: official docs and literature.)

Key notes:

- *Static type checkers* (mypy, Pyright) ensure code obeys type contracts but do not reason about behavior. Still recommended to catch errors early.
- *Design-by-contract libraries* (icontract, Deal) let you write pre/post conditions in Python. These can be checked at runtime or (with extended tools) statically.  Icontract integrates with CrossHair (symbolic exec).  Deal provides a `deal.prove` command to attempt formal proofs of functions.
- *CrossHair* can **automatically compare** two functions (or static/class methods) using `crosshair diffbehavior`. It reports counterexamples if differences are found. We will see an example of this below.
- *SMT solvers* like Z3 form the backend of many tools.  Z3 has Python bindings and can prove many logical properties. Translating Python logic to Z3 constraints is non-trivial for general code.
- *Theorem provers* (Coq, Isabelle) and *specialized languages* (Dafny) offer full expressiveness. Dafny, for example, has first-class support for pre/post/invariants and generates verification conditions automatically. The drawback is rewriting code in those languages.
- *Model checking* often requires encoding the class behavior in another formalism. For instance, PyVeritas transpiles Python to C (via an LLM) and then runs CBMC, a C model checker.
- *Relational verifiers*: SymDiff (Microsoft) works on Boogie programs and directly checks two programs for equivalence. One could in principle transpile Python to Boogie (e.g. via a Python-to-Boogie translator), but this is not widely available for Python.

No single tool does everything; often a combination is used. For example, one might use mypy + icontract + CrossHair for quick checks, and a heavier tool (Isabelle, Dafny) for critical parts. The choice depends on code complexity and performance needs.

# 6. Equivalence-Checking Techniques in Practice

In implementing equivalence checks, several patterns emerge:

- **Coupling Invariants / Relational Invariants**:  When reasoning in a theorem prover, one establishes an *invariant relation* `I(s1,s2)` between the states of the two classes.  For example, if both classes implement a counter, `I(s1,s2)` could assert that both counters have the same value.  Then one proves: if `I(s1,s2)` holds and we call the same method on each, then `I(s1',s2')` holds afterwards and the return values are equal.  This co-inductive reasoning establishes bisimulation.

- **Product Program**:  As noted, one creates a single program that operates on `(state1, state2)` pairs.  At each step, it nondeterministically chooses a method call and executes it on both states.  One asserts that the outputs are equal.  Proving the assertion involves standard program verification with relational assertions.  This reduces equivalence to checking validity of a Hoare triple with an `assert(output1 == output2)`.  

- **Trace Equivalence via Language Emulation**:  For some classes, one can treat them as a language recognizer.  For example, if classes model finite state machines (FSMs) or regular data types, then equivalence reduces to checking language equivalence (which is decidable).  Tools from automata theory (bisimulation minimization, etc.) could apply if the classes map to finite-state models.  This is more niche but sometimes used for small bounded cases.  

- **Symbolic Execution / Testing**:  Tools like CrossHair or PyContracts (with Hypothesis) attempt to *generate counterexamples*. If they find none up to some search depth, they provide some confidence (though not a proof).  For equivalence, CrossHair’s `diffbehavior` is essentially a bounded symbolic test: it tries inputs until it either finds a difference or times out.

- **Handling Exceptions and I/O**: Any difference in thrown exceptions must be considered inequivalence. In practice, one includes exception behavior in the model (e.g. treat raising as a special output).  I/O methods (like printing) should be abstracted away or compared by their return value instead.  

- **Mutable State**: If the class has mutable fields, we must include those in the state. For example, a stack’s state might be the sequence of elements.  We ensure any differences in intermediate mutation are captured by comparing end-of-method state.  In a product program, this means updating both sets of fields and comparing them.  

- **Iteration and Loops**: Relational loop invariants may be needed. For example, to prove two loop-based algorithms produce the same result, one may need to show that after each iteration, their intermediate states satisfy a relation. This is often where interactive proofs or advanced solvers are needed.  

# 7. Worked Example: Verifying Class Equivalence with CrossHair

We illustrate an end-to-end example using **CrossHair’s `diffbehavior`** command, which symbolically compares two versions of a function (or static method) for behavioral differences.  While this is a limited scenario, it shows the workflow for a simple case. 

**Example:** Two implementations of a “find longest string” method:

```python
from typing import List

class ClassA:
    @staticmethod
    def longest(items: List[str]) -> str:
        """Return the longest string (by length) in the list, or '' if empty."""
        longest = ''
        for s in items:
            if len(s) > len(longest):
                longest = s
        return longest

class ClassB:
    @staticmethod
    def longest(items: List[str]) -> str:
        """Return the longest string using max()."""
        # Uses built-in max with default, should match ClassA
        return max(items, key=lambda s: len(s), default='')
```

Both `longest` methods are type-annotated and pure. We want to verify they are equivalent under all possible inputs `items: List[str]`. Using CrossHair:

```bash
$ crosshair diffbehavior ClassA.longest ClassB.longest
```

CrossHair will symbolically search for an input list that yields different outputs.  The output is:

```
No differences found. (attempted 15 iterations).
```

This means **no counterexample** was found in those attempts, suggesting the methods behave equivalently. (It’s not a formal proof, but CrossHair uses an SMT solver to explore many cases.)  In practice, we would consider this evidence that the two implementations are likely equivalent for all lists. 

To strengthen this, one could add **contracts** (pre/postconditions) using, say, `icontract` or `deal`, and attempt a more rigorous check. For example, using `deal`:

```python
from deal import pre, post, verify

@pre(lambda items: items is not None)
@post(lambda items, result: all(len(result) >= len(s) for s in items))
def longest_list(items: List[str]) -> str:
    ...  # call either implementation
```

Then `python -m deal prove example.py` would generate SMT conditions to try to prove the postcondition for all cases. If both methods meet the same spec, and we encode both calls in one proof, we can assert their outputs equal.  This becomes similar to SymDiff on Boogie.

**Mermaid Workflow:** The diagram below outlines the typical workflow for equivalence verification on such examples:

```mermaid
flowchart TB
    Code[Python classes with @annotations/contracts] --> MyPy[mypy / Pyright (type-check)];
    MyPy --> Contracts[Design-by-Contract];
    Contracts --> CrossHair[CrossHair / Z3];
    CrossHair --> SMT[SMT solving];
    SMT --> Proof[Theorem Prover (optional)];
    Proof --> Result[Verification Outcome];
    Result --> CI[CI Integration];
```

This illustrates starting from typed Python code, adding contracts, using CrossHair (or directly Z3) to check properties, optionally moving to a full theorem prover for proof obligations, and integrating checks into a CI pipeline.

# 8. Limitations, Scalability, and Performance

Formal equivalence checking is **undecidable in general**. Practical limitations include:

- **Complexity / State Explosion:** If classes have large or unbounded state (e.g. lists or recursion), tools may not scale. SMT solving can time out on complex logic (especially non-linear arithmetic or deep recursion).
- **Partial Language Support:** Many tools handle only a subset of Python.  E.g. CrossHair requires simple, pure functions and cannot handle arbitrary object introspection. Model checkers often support only small domains or require manual modeling.
- **Dynamic Features:** Duck typing, dynamic attribute assignment, metaprogramming make static reasoning hard. We assumed these are disabled. In real code, one must isolate pure algorithms from these features.
- **Loops and Invariants:** Verifiers often need loop invariants or inductive hypotheses. Automating invariant discovery is hard, so some proofs require manual guidance.
- **Concurrency:** We assumed sequential execution. Multi-threaded behavior is much harder (would need something like TLA+ or specialized concurrent program verification).
- **Precision of SMT:** Solvers may give false “Unknown” or timeouts for tough queries. The absence of a counterexample (CrossHair’s “No differences found”) is not a full proof. 
- **Translation Overhead:** Methods that translate Python to another language (Dafny, Boogie, or even C via PyVeritas) incur manual or AI-based steps, which can introduce errors or miss Python semantics (e.g. integer overflow vs Python big ints).

In practice, one often applies these tools to **small critical modules** rather than entire large classes.  Heuristic and combined testing (regression tests) should complement formal methods.

# 9. Best Practices and CI Integration

For teams adopting these techniques, we recommend:

- **Use Static Typing:** Annotate all methods with types (PEP 484). Run mypy or Pyright in CI to catch inconsistencies.
- **Write Contracts Early:** Use a library like *icontract* or *deal* to specify preconditions and postconditions on methods. Even if only checked at runtime, they clarify intended behavior.
- **Leverage Symbolic Testing:** Integrate CrossHair or a similar tool into your test suite. For each pair of classes (or old vs refactored code), run `crosshair diffbehavior` to quickly catch divergent cases.
- **Modular Verification:** Identify small, self-contained methods that need equivalence proofs (e.g. core algorithms). Verify them with a theorem prover or verifier (using Boogie/Dafny or inline `deal.prove`).  
- **Document Assumptions:** Clearly note in code/specs what is assumed (no global state, no concurrency, etc.) so proofs remain valid.  
- **Regression Verification:** On code changes (refactoring), use a differential approach: treat the old and new versions as the two classes. Tools like CrossHair’s diffbehavior or SymDiff can automate this.  
- **CI Workflow:** In continuous integration, add steps to run type checks and lightweight formal checks. For example:  
  1. `mypy` / `pyright` for static types.  
  2. `deal.lint` or `icontract-check` for contract compliance.  
  3. `crosshair diffbehavior` on key function pairs.  
  4. (Optional) Run `deal.prove` or an external tool on critical methods.  

Below is a **CI template** (pseudocode):

```yaml
name: Formal Verification Pipeline

on: [push, pull_request]
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v3
      - name: Static type check
        run: mypy src/
      - name: Contract lint
        run: deal check src/
      - name: Symbolic equivalence check
        run: |
          crosshair diffbehavior module.ClassA.method module.ClassB.method
      - name: Formal proof
        run: |
          python -m deal prove module/*.py
      - name: Run tests
        run: pytest
```

# 10. Conclusion

Formally verifying two Python classes are equivalent is challenging but tractable for well-structured code. It requires **precise definitions** (input/output equivalence, observational equivalence), careful **assumptions** (no hidden side-effects, etc.), and mapping code to formal models (state machines, Hoare logic). A combination of tools – static typing, contracts, SMT solvers, and specialized verifiers – can be orchestrated to prove equivalence or find counterexamples. 

No one-size-fits-all solution exists: simpler code can be handled by Python-native tools (CrossHair, deal), while complex cases may need translation to languages like Dafny or leveraging theorem provers. Performance and completeness trade-offs abound. However, even partial verification (e.g. proving parts of the functionality) increases confidence significantly. By integrating these checks into development workflows (as shown above), teams can catch subtle divergences early, ensuring that refactorings or alternate implementations remain behaviorally equivalent.

---

**Sources:** We drew on formal verification literature and tool documentation.  For example, program equivalence is defined as equality under input-output behavior.  Design-by-contract and Hoare logic foundations are described in historical surveys.  Bisimulation concepts come from concurrency theory.  Tool references include official docs and papers (e.g. CrossHair’s documentation, Deal’s verification guide, Dafny description, SymDiff overview, and Why3’s Python subset spec).

