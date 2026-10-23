# ADR 0053: The @update_ff Commit Order Is Not Pinned, and Cycle Counts Are Not Evidence

**Status: ACCEPTED (user ruling 2026-10-23).** Measurement in `tools/diag/ff_order_sweep.py`,
record in `docs/status.md` (#118) and in ADR-0052's D16 step-2/#116 record.

## Context

The #116 gate — deleting the Fetch→BAC resteer leg, which enumerates as dead code — produced a
matched-pair anomaly. Thirteen committed streams were byte-identical, `204/204` `-p-` rows passed
in both configurations, and yet six dark rows moved cycles: `rv64mi-p-illegal` 4545→4541,
`rv64ua-p-lrsc` 18240→17301, three `fcmp` variants, `rv64ui-p-fence_i` 1956→1952. Each moved with
its recorded `perm=` **and** its recorded `order=` identical to canonical, which is what made it
look like a real behavioural delta. The wrong inference drawn at the time was "reproducible per
tree, therefore caused by the edit"; the trees did reproduce their own numbers, 2/2 and later 8/8
draws — and that reproducibility is exactly what the mechanism predicts, not evidence about the
edit.

The mechanism is a gap in pymtl3's scheduling, and it is asymmetric. The **intra-cycle** block set
is pinned: `SimpleSchedulePass.schedule_intra_cycle`, under `PYMTL3_DETERMINISTIC_SCHED`, sorts the
ready set by `(host_repr, block __name__, src_loc)` instead of `random.shuffle`, and
`tools/diag/key_probe.py` established that key is already collision-free on this core (97 blocks,
0 ties). The **clock-edge** list is not. Three lines below that code, `schedule_ff` is::

    top._sched.schedule_ff = list( top.get_all_update_ff().copy() )

and `get_all_update_ff()` returns a Python set of function objects, so the commit order of
`@update_ff` blocks is `id()`-derived. Nothing permutes it, nothing sorts it, and
`order_signature` hashes `_sched.update_schedule`, which by construction excludes ff blocks. So a
run that names `perm=` and `order=` **does not name its commit order**, and the order is a function
of object addresses — stable for a fixed source tree, free to move when the source changes or when
a driver prints forty-odd extra lines before building the model. The counterexample to "the edit
caused it" is that last case: the same tree, the same command, a different driver, and
`rv64mi-p-illegal` moved 4541→4545.

What the order actually controls was then measured, on canonical, over the 46 `@update_ff` blocks
of the composed core — each moved to the end of the commit list in turn, plus a full reversal
(~140 runs, five ELFs):

| ELF | 46 single-block moves | full reversal | committed stream |
|---|---|---|---|
| `rv64ui-p-add` | 46/46 @ 2456 | 2456 | identical (473 lines) |
| `rv64mi-p-illegal` | 46/46 @ 4544 | **4548** | identical (350) |
| `rv64ud-p-move` | 46/46 @ 2699 | 2699 | identical (1037) |
| `memcpy` | — | **37793 → 37795** | identical (42858) |
| `median` | — | 47935 | identical (18288) |

## Decision

**Do not pin `schedule_ff`.** No sort, no hash, no fork patch. The user's rule is that commit order
*must not affect results*, and adding a sort would make an order dependence permanent and invisible
instead of making it detectable: the baseline that a real fix needs is not "whatever order we
chose", it is "any order, same architecture".

**Committed streams are the cross-tree oracle; cycle counts are not.** A stream that moves is
evidence about a change. A cycle delta between two trees is not, and the instrument above is the
way to see whether the quantity you are quoting is even reproducible in the sense you mean. The
measured sensitivity is small — 2 to 4 cycles, and only under a wholesale reorder, never under a
single-block placement — which is precisely why it went misattributed for a package: it sits inside
the band this project had already agreed to call noise.

**An observed order sensitivity is a model defect, not a harness feature.** Every `@update_ff`
fires on the same clock edge, so if cycles depend on the list order, some block's body observes
another component's state before that component's edge has committed it — which `pymtl3-modeling`
forbids outright ("cross-component same-cycle read-after-write is unsafe"; the remedy is a
constraint on the *methods*, never on the blocks). That residual is open as task #122 at a
magnitude that makes it fidelity work: the sweep found no stream that moved and no placement, among
46, that moved a cycle count.

## Considered options

- **Mirror the existing sort onto `schedule_ff`, and hash it.** Rejected by the ruling above: it
  converts a real property of the machine into a property of the scheduler, and it would have made
  #116's six rows look *fixed* rather than unexplained.
- **Audit the dependence first and leave the harness alone until it is clean.** Rejected as a
  sequencing error, not on merit: the audit needs a stable baseline to compare against, and the
  measurement showed the streams are already order-invariant, so the baseline can be the committed
  stream rather than a cycle count.
- **Sort by source line, or by `repr(host)`.** Both rejected on the record. `repr(Component)` is
  Python's default object repr, which carries a memory address — so an address-keyed pin is stable
  only while the allocation history is. That is not hypothetical: it is how the vendored fork's
  *intra-cycle* pin is keyed today, and it is why that pin is reported as a caveat rather than as a
  guarantee. A path key (`host._dsl.full_name`, what `sched_order.py` and the sweep use) is the one
  that actually identifies the state.

## Consequences

- Recorded cycle figures in this project's history are re-read, not deleted: ADR-0052's "+2 = the
  price of ordered delivery" (D9.1), the ±4 "attribution band" introduced at D9.3c, and task #42's
  conclusion "ff order varies but cycles do not" — the last of which is false, and the correction is
  in the task. Nothing in those records is withdrawn unless the *stream* claim that carried it also
  fails, because every one of them was gated on streams as well.
- `perm=` + `order=` stops being a run identifier. Anything that needs to reproduce a schedule must
  name the commit order explicitly, and the instrument above is how to get it.
- Gates that compare trees adopt the standing form: streams byte-identical (normalised by dropping
  `seq=`), counters as available, and a cycle delta quoted only as a measurement of that run.
- Two orderings now have distinct names, because conflating them caused this: **intra-cycle order**
  (pinned, `@update_once`), **commit order** (unpinned by decision, `@update_ff`). They are recorded
  in `docs/superpowers/o3_core/CONTEXT.md`.
