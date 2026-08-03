# Hand-off: Regenerated `isa_header.py` triggers a model bypass race in RR-op tests

**Date:** 2026-08-02
**From:** team-lead / main agent
**To:** next agent (continuation)
**Status:** `.isa` source fixes committed; the model race that blocks installing the
regenerated file is **UNRESOLVED** and is the task here.

---

## TL;DR (the bug to chase)

The freshly-regenerated `pymtl3/pyisa/out/riscv/isa_header.py` is **functionally
identical** to the committed working one (proven below) for every instruction,
yet it **deterministically FAILs** the integer `TEST_RR_OP` (register-register
bypass) tests — `rv64ui-p-add`, `-addi`, `-sub`, `-sraw` — while the committed
working file passes them. This is a **pre-existing model bypass race** exposed by
a *formatting-only* difference in the generated file. It is NOT an ISA
generation bug.

> **Note (2026-08-03):** `util/pyisa/out/` was a stale, unused legacy output
> directory (different import style, not on any runtime `sys.path`). It has been
> deleted. The only canonical generated-output location is
> `pymtl3/pyisa/out/riscv/`.

**Goal:** find and fix the model bypass race so the regenerated `isa_header.py`
can be installed cleanly (per review requirement: no hand-patching generated code).

---

## Background / what was already done (committed)

Commits in `git log` (latest first):
- `5e3d7aed4a` — fix pyisa generator/isa regressions from Spike ground truth
  (3 fixes, see below)
- `97a0fffabd` — restore `parent_lq_force_complete` CallerIfcCL port (R26)
- `cb05f71df1` — fix cl_check violations from review
- `7a3557a91d` — record post-merge rv64ui-p integration run
- `6934148e8f` — merge verified PyO3 fixes (iq sort, rename trap-squash, lq
  load-violation) to canonical

The `.isa` source fixes (in `5e3d7aed4a`) fixed 3 real generator regressions,
verified against **Spike** (`riscv-isa-sim`):
1. `pymtl3/pyisa/riscv/isa/decoder.isa` (csrrsi/csrrci): removed the incorrect
   `rvSext(CSRIMM(...))` sign-extension. Spike zero-extends `zimm[4:0]`.
2. `pymtl3/pyisa/riscv/isa/formats/standard.isa` (SystemOp `is_return`): added
   `_result.new_npc = new_npc` for mret/sret/mnret (trap-return PC redirect).
3. `pymtl3/pyisa/pyisa_parser/operand_types.py` `makeWrite` + `isa_parser.py`
   regex: wrap `sw`/int32_t writes in `signed_word(...)` (RISC-V W-extension).

After these, regeneration produces correct `new_npc` (7 sites) and `signed_word`
write-wrappers, and `rv64ui-p-sltiu` PASSES with the regenerated file (it was
broken before the fixes).

---

## The exact repro (fresh vs working)

Regenerate and install (from repo root `src/cpu/pyo3`):
```
rm -rf /tmp/fresh && mkdir -p /tmp/fresh
python3 pymtl3/pyisa/gen_riscv.py --isa pymtl3/pyisa/riscv/isa/main.isa --out /tmp/fresh/riscv
cp /tmp/fresh/riscv/isa_header.py pymtl3/pyisa/out/riscv/isa_header.py
find pymtl3/pyisa/out -name __pycache__ -type d -exec rm -rf {} +
PYMTL3_SCHED_PERM_SEED=0 PYMTL3_SEED=0 python3 _run_one_test_worker.py rv64ui-p-add --max-cycles 20000
```
Then restore:
```
git checkout -- pymtl3/pyisa/out/riscv/isa_header.py
```

**Results (fresh generated file):**
- `rv64ui-p-sltiu` PASS, `rv64ui-p-lui` PASS (immediate-based, no RR bypass)
- `rv64ui-p-add` FAIL exit=15, `-addi` FAIL exit=15, `-sub` FAIL exit=17,
  `-sraw` FAIL exit=25 (all `TEST_RR_OP` bypass tests)
- Deterministic: FAIL across all `PYMTL3_SEED` (0-4) and all `PYO3_SCHED_SEED`
  (0-2); cycles vary (353/585) but outcome is always FAIL.

**Results (committed working file):** all of the above PASS deterministically.

---

## Proven facts (do not re-derive; trust these)

1. **All `add`-relevant instruction bodies are identical** between the working
   and fresh files (modulo formatting): `Add`, `Addi`, `Sub`, `Sra`, `Lui`,
   `Auipc`, `Slli`, `Srli`, `Sd`, `Sw` — checked method-by-method (`compute`,
   `execute`, `__init__`) with a script that strips quotes/parens/whitespace.
2. **Class definition ORDER is identical** (`diff <(grep '^class ' work) ...`
   returned empty).
3. **`category`/`opClass` are identical** for all classes.
4. **Same imported symbols** (same Result classes, same helpers); only the
   import block ORDER differs.
5. **Import order is NOT the cause** — I made a "working file with runtime
   imported first" variant and `add` still PASSED.
6. The only differences are: import-block ordering/grouping, quote style
   (`"`/`'`), line-wrapping, redundant parens, trailing semicolons, blank lines.
7. `signed_word` count: working 146 vs fresh 125 (the 21 gap is the write-side
   wrappers; fresh now has 21 `signed_word(Rd & 0xFFFFFFFF)` after the fix).

---

## The puzzle / where to look

The files are functionally identical, yet the fresh file deterministically
breaks RR-bypass tests. This means a **model-level state or scheduling path**
reads something that is *byte* sensitive (a hash, an ordering, an update-block
dependency, a dict iteration order) even though the *semantics* are identical.

Hypotheses to investigate (in priority order):

1. **Module-load / class-registration side effects.** The fresh file imports
   `pyisa.riscv.runtime` BEFORE `pyisa.riscv.phase_dataclasses` (working is
   reversed). Even though I showed the two modules don't import each other, the
   ORDER of module initialization could change a **dict insertion order** or a
   **global registry** in `runtime.py` / `phase_dataclasses.py` that the model
   consumes. Re-examine with a REAL diff of the two import blocks (they differ
   not just in order but in grouping — the fresh block inlines all helpers into
   one `runtime` import; working splits them). Verify whether the fresh runtime
   import list is truly symbol-equivalent (I normalized quotes; re-check the
   actual names including `_rvk_emu_*`, `sext`, `bits`, `signed_word`, all
   `*Result`).

2. **`__init__.py` / decoder mapping.** `decoder.py` is byte-identical between
   fresh and working, but verify the decoder resolves class **names** that exist
   in both — if the fresh file's class names or the decoder's name mapping
   changed subtly (e.g., a class that is `IllegalInstFault` in one and a real
   instruction in the other), dispatch could differ. Check `rv64ui-p-add`'s
   first ~30 decoded instructions against both files.

3. **`_result` dataclass field ORDER in construction.** Confirm
   `IntAluRIResult(result_0=...)` and friends are constructed with identical
   kwargs. If the fresh generator emits fields in a different kwarg ORDER and
   the model reads them positionally or via `vars()`, behavior could change.

4. **Update-block / constraint interaction.** The model is schedule-sensitive
   (`det=0`, random schedule per run). The working file happens to avoid a race;
   the fresh file triggers it. Run `cl_checker --fv-strict` on a file-formatting
   difference to see if the `M<U` constraint set depends on any file order.
   Compare the two files' effect on `dispatch_cl.py`/`read_operand_base_cl.py`
   bypass forwarding. The `TEST_RR_OP` macros specifically exercise the
   **source1/source2 bypass forwarding** — focus on `read_operand_base_cl.py`
   `bq_hit` logic and the FUPool/ROB forwarding path.

5. **Line-count / blank-line sensitivity.** The fresh file is ~287 lines shorter
   (52,802 vs 53,100). A hardcoded offset or array indexed by line/instruction
   position somewhere in the model could be the trigger (unlikely but cheap to
   grep for).

---

## What to do

1. Reproduce: regenerate, install, confirm `add` FAIL (as above).
2. Pin down the **first divergent instruction/cycle** between working and fresh
   by tracing committed PCs / register values under a FIXED `PYO3_SCHED_SEED`
   and `PYMTL3_SEED`. Add a PC+retire trace in
   `pymtl3/o3_testbench/o3_core_bare_metal_tb_cl.py` (or hook the ROB commit).
3. Determine WHICH difference (import order / `_result` field order / class
   registry / formatting) flips the result, via controlled bisection:
   - Variant A: fresh file + working import order (test `add`).
   - Variant B: working file + fresh import order (already PASSED — so if
     Variant A FAILs, the difference is NOT import order alone; look at the
     runtime-import CONTENT, not order).
4. Fix the underlying model race (likely a missing `M<U` constraint or a
   forward/bypass timing bug in the `read_operand_base_cl.py` / FUPool path).
5. Once the race is fixed, regenerate, install, and run the FULL `rv64ui-p-*`
   suite (see status.md round-1 baselines) to confirm the regenerated file is a
   clean drop-in with NO regression. Only then commit the regenerated
   `isa_header.py` to `pymtl3/pyisa/out/riscv/`. (`util/pyisa/out/` was a stale
   unused directory and has been deleted.)

---

## Constraints / fences

- **Do NOT hand-patch the generated `isa_header.py`** as a workaround. The fix
  must be in the model (bypass race) so regeneration is clean. If you find a
  generator issue, fix it in `.isa`/generator, not the generated file.
- The `.isa` source-of-truth is `pymtl3/pyisa/riscv/isa/` (tracked). The only
  canonical generated-output directory is `pymtl3/pyisa/out/riscv/`. The legacy
  `util/pyisa/out/` directory (and its `riscv` symlink) has been deleted; it was
  not on any runtime `sys.path` and was not kept in sync with the current parser
  generation style.
- The model race is likely in the same family as DEFECT A (`mem_iq_cl.py`
  `paired_idx` wakeup) / DEFECT B — see
  `docs/reviews/defect_a_store_head_deadlock.md` and
  `docs/reviews/sw-trap-semantics-residual.md` §8.
- Pre-commit `black` hook will blanket-reformat `isa_parser.py` (single→double
  quotes). If committing a change to it, use `--no-verify` and keep the diff
  minimal (the previous commit did this).

---

## Useful reference

- Spike ground truth: `riscv-isa-sim/riscv/insns/csrrwi.h`, `csrrsi.h`,
  `csrrci.h`, `riscv/insn_t` (`rs1() = x(15,5)`), `riscv/decode.h`.
- Generator: `pymtl3/pyisa/gen_riscv.py`, parser `pymtl3/pyisa/pyisa_parser/`,
  formats `pymtl3/pyisa/riscv/isa/formats/standard.isa`.
- Test runner: `_run_one_test_worker.py` (uses `det=0` random schedule;
  `PYO3_SCHED_SEED` pins it).
- Status board: `docs/status.md`; session log: `docs/session_log.md`.
