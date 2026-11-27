#!/usr/bin/env python3
"""Aggregate the pyo3 CI per-test result files into one report.

Every runner writes one line per test, plus an optional `# suite=` header:

    rv64ui-p-add                   PASS (12s) cyc=1234 perm=998271341
    rv64uc-p-rvc                   FAIL (10s): RESULT ... exit=1343 cycles=1319 perm=...
    rv64uc-v-rvc                   TIMEOUT (1035s) perm=...
    rv64uc-v-rvc                   TIMEOUT-ERR (1800s) perm=...   # WALL-kill, not a cycle-cap deadlock
    hypervisor-p-2-stage_translation MISSING
    rv64uziccid-p-ziccid           XFAIL-NOTRUN (0s) tb=cachehier  # Q15: reported, never run

Point this at a directory of such files (one per job/shard) and it merges them
into a single markdown report -- for the job step summary and the pyo3-ci-report
release asset -- and a TSV of every result for machine consumption.

Usage:
    make_ci_report.py RESULTS_DIR [--out-md R.md] [--out-tsv R.tsv]
                                  [--out-perf-tsv P.tsv]
                                  [--github-annotations]
"""

import argparse
import datetime
import fnmatch
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

# `%-30s` pads short names but leaves long ones flush, so the separator is one
# or more spaces; test names are ELF basenames and never contain whitespace.
# pytest --junit-xml: one testcase per test, the suite name from the filename.
JUNIT_STATUS = {"failure": "FAIL", "error": "ERROR", "skipped": "PASS"}

LINE = re.compile(
    r"^(?P<name>\S+)\s+"
    r"(?P<status>TIMEOUT-ERR|TIMEOUT|PASS|FAIL|ERROR|MISSING|XFAIL-NOTRUN)\b"
    r"(?P<rest>.*)$"
)
HEADER = re.compile(
    r"^#\s*(?P<key>suite|shard|tests|base_seed|gem5_sha|gem5_ref|tb)\s*=\s*(?P<val>.*?)\s*$"
)
STATUSES = ("PASS", "FAIL", "TIMEOUT", "TIMEOUT-ERR", "ERROR", "MISSING", "XFAIL-NOTRUN")
# Q15 xfail(NOTRUN) rows (plan-set 2026-11-11 P6 / ruling Q7) are NEUTRAL in
# the gate arithmetic: counted as NEITHER pass NOR failure -- they leave the
# 'bad' set and NOTPASS untouched (status.md "cachehier 202/204" footing).
NEUTRAL_STATUSES = ("PASS", "XFAIL-NOTRUN")


def grab(pattern, text):
    m = re.search(pattern, text)
    return m.group(1) if m else ""


# The runner re-emits the worker's `PERF k=v,...` group line as a `perf=` tail
# token on a PASS/FAIL result line: e.g. `... status=PASS perf=predicted_ft=5197,mispred_squash=153`
# (v2 frontend keys; pre-2026-09-24 rows carry the v1 `cpred_*`/`ras_*` keys).
PERF_KEYVAL = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(-?\d+)")


def perf_to_map(text):
    """Return {counter_key: int} from a trailing `perf=` token, else None."""
    m = re.search(r"\bperf=([^\s]+)", text)
    if not m:
        return None
    vals = {}
    for key, val in PERF_KEYVAL.findall(m.group(1)):
        vals[key] = int(val)
    return vals or None


def parse_file(path):
    """Return (metadata, [row dict]) for one runner result file."""
    meta = {"suite": os.path.basename(path), "shard": "none", "tb": "default"}
    rows = []
    with open(path, errors="replace") as fh:
        for raw in fh:
            line = raw.rstrip("\n")
            h = HEADER.match(line)
            if h:
                meta[h.group("key")] = h.group("val")
                continue
            m = LINE.match(line)
            if not m:
                continue
            rest = m.group("rest")
            perf = perf_to_map(rest)
            # The TB a row ran on: its own trailing `tb=` token (runner rows
            # and raw worker RESULTs carry one for the non-default TB), else
            # the file's `# tb=` header. An unlabelled row IS a default-TB
            # row, so a cachehier sweep never mixes silently into the
            # default-TB baseline.
            tb = grab(r"\btb=(\S+)", rest) or meta["tb"]
            # Drop the trailing `perf=`/`perm=`/`tb=` tokens so they never
            # leak into detail. \bperm= (not bare perm=) so the model's
            # `itlb_resp_perm=` signal token is not stripped/matched.
            rest_clean = re.sub(r"\s*\b(?:perf|perm|tb)=\S+", "", rest)
            rows.append(
                {
                    "test": m.group("name"),
                    "status": m.group("status"),
                    "suite": meta["suite"],
                    "shard": meta["shard"],
                    "tb": tb,
                    "wall_s": grab(r"\((\d+)s\)", rest),
                    "cycles": grab(r"cyc=(\d+)", rest)
                    or grab(r"cycles=(\d+)", rest),
                    "exit": grab(r"exit=(-?\d+)", rest),
                    "perm": grab(r"\bperm=(\d+)", rest),
                    "detail": clean_isa_detail(rest_clean),
                    "perf": perf,
                }
            )
    return meta, rows


ISA_BOILERPLATE = re.compile(
    r"^\s*(?:\(\d+s\)\s*:?)?\s*RESULT\s+\S+"
    r"(?:\s+(?:seed|hashseed|det|perm)=\S+)*\s*"
)


def clean_isa_detail(rest):
    """Keep only the informative tail of a runner FAIL/ERROR line.

    The raw form is `(12s): RESULT <name> seed=0 hashseed=0 det=0 exit=5
    cycles=1318 status=FAIL`; the name, timing and exit/cycles already have
    their own columns, so what is left -- the `status=`/exception text -- is
    the only part worth rendering.
    """
    m = ISA_BOILERPLATE.match(rest)
    tail = rest[m.end() :].strip() if m else rest.strip()
    # A TIMEOUT line is just ` (1035s)` -- the wall column already says that.
    return "" if re.fullmatch(r"\(\d+s\)", tail) else tail


def parse_junit(path):
    """Return (metadata, [row dict]) for a pytest --junit-xml file."""
    stem = os.path.basename(path)
    for suffix in (".xml", ".junit"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    meta = {"suite": stem, "shard": "none", "tb": "default"}
    rows = []
    tree = ET.parse(path)
    for case in tree.iter("testcase"):
        name = case.get("name") or "<unknown>"
        cls = case.get("classname") or ""
        status, detail = "PASS", ""
        for child in case:
            if child.tag in JUNIT_STATUS:
                status = JUNIT_STATUS[child.tag]
                detail = " ".join(
                    filter(
                        None,
                        [child.get("message"), (child.text or "").strip()],
                    )
                )
                break
        wall = case.get("time") or ""
        try:
            wall = str(int(float(wall)))
        except ValueError:
            wall = ""
        rows.append(
            {
                "test": f"{cls}::{name}" if cls else name,
                "status": status,
                "suite": meta["suite"],
                "shard": meta["shard"],
                "tb": meta["tb"],
                "wall_s": wall,
                "cycles": "",
                "exit": "",
                "perm": "",
                "detail": detail.strip().replace("\n", " ")[:400],
                "perf": None,
            }
        )
    return meta, rows


def counts(rows):
    c = {s: 0 for s in STATUSES}
    for r in rows:
        c[r["status"]] = c.get(r["status"], 0) + 1
    c["TOTAL"] = len(rows)
    # xfail(NOTRUN) is neither pass nor failure (Q15): keep it out of NOTPASS
    # so a suite whose only non-passes are xfail rows still gates green.
    c["NOTPASS"] = len(rows) - sum(c.get(s, 0) for s in NEUTRAL_STATUSES)
    return c


def md_table(header, body):
    out = [
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---" for _ in header) + "|",
    ]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in body]
    return out


def build_markdown(rows, meta, appendix=True):
    total = counts(rows)
    ok = total["NOTPASS"] == 0
    L = ["# pyo3 CI report", ""]

    L += md_table(
        ["", ""],
        [
            [
                "**Result**",
                (
                    "**PASS**"
                    if ok
                    else f"**FAIL** -- {total['NOTPASS']} of {total['TOTAL']} tests not passing"
                ),
            ],
            ["Run", meta["run_link"]],
            ["Commit", meta["commit"]],
            ["Triggered by", meta["actor"]],
            ["Base seed", meta["base_seed"]],
            [
                "Testbench",
                ", ".join(sorted({r["tb"] for r in rows})) or "default",
            ],
            ["Generated", meta["generated"]],
        ],
    )
    L += ["", "## Suites", ""]

    # Group by (suite, shard, tb): a cachehier sweep must never share a row
    # with a default-TB baseline.
    suites = {}
    for r in rows:
        suites.setdefault((r["suite"], r["shard"], r["tb"]), []).append(r)
    body = []
    for (suite, shard, tb), rs in sorted(suites.items()):
        c = counts(rs)
        body.append(
            [
                suite,
                shard,
                tb,
                c["PASS"],
                c["FAIL"],
                f"{c['TIMEOUT']}+{c['TIMEOUT-ERR']}",
                c["ERROR"],
                c["MISSING"],
                c["XFAIL-NOTRUN"],
                c["TOTAL"],
                "PASS" if c["NOTPASS"] == 0 else "FAIL",
            ]
        )
    body.append(
        [
            "**all**",
            "",
            "",
            total["PASS"],
            total["FAIL"],
            f"{total['TIMEOUT']}+{total['TIMEOUT-ERR']}",
            total["ERROR"],
            total["MISSING"],
            total["XFAIL-NOTRUN"],
            total["TOTAL"],
            "PASS" if ok else "FAIL",
        ]
    )
    L += md_table(
        [
            "Suite",
            "Shard",
            "TB",
            "PASS",
            "FAIL",
            "TIMEOUT",
            "ERROR",
            "MISSING",
            "XFAIL-NOTRUN",
            "Total",
            "Status",
        ],
        body,
    )

    # The 'bad' count: xfail(NOTRUN) rows are excluded alongside PASS (Q15 --
    # they are expected non-runs, not failures).
    bad = [r for r in rows if r["status"] not in NEUTRAL_STATUSES]
    L += ["", "## Failures", ""]
    if not bad:
        L.append("None.")
    else:
        L += md_table(
            [
                "Test",
                "Suite",
                "TB",
                "Status",
                "exit",
                "cycles",
                "wall",
                "perm",
                "detail",
            ],
            [
                [
                    f"`{r['test']}`",
                    r["suite"],
                    r["tb"],
                    r["status"],
                    r["exit"] or "-",
                    r["cycles"] or "-",
                    f"{r['wall_s']}s" if r["wall_s"] else "-",
                    r["perm"] or "-",
                    (
                        (r["detail"][:120] + "...")
                        if len(r["detail"]) > 120
                        else (r["detail"] or "-")
                    ),
                ]
                for r in sorted(
                    bad, key=lambda r: (r["suite"], r["test"], r["tb"])
                )
            ],
        )

    if appendix:
        L += [
            "",
            f"## All {total['TOTAL']} results",
            "",
            "<details>",
            f"<summary>Full per-test table</summary>",
            "",
            *md_table(
                ["Test", "Suite", "TB", "Status", "cycles", "wall"],
                [
                    [
                        r["test"],
                        r["suite"],
                        r["tb"],
                        r["status"],
                        r["cycles"] or "-",
                        r["wall_s"] or "-",
                    ]
                    for r in sorted(
                        rows, key=lambda r: (r["suite"], r["test"], r["tb"])
                    )
                ],
            ),
            "",
            "</details>",
            "",
        ]
    else:
        L += [
            "",
            f"_Full {total['TOTAL']}-test table: see the "
            "`pyo3-ci-report.md` asset._",
            "",
        ]
    return "\n".join(L)


def build_tsv(rows):
    # `tb` is appended at the END so the positional columns (the CI gate reads
    # column 2 = status) keep their pre-change indices.
    cols = [
        "test",
        "status",
        "suite",
        "shard",
        "exit",
        "cycles",
        "wall_s",
        "perm",
        "detail",
        "tb",
    ]
    return (
        "\n".join(
            ["\t".join(cols)]
            + [
                "\t".join(
                    ("" if r[c] is None else str(r[c])).replace("\t", " ")
                    for c in cols
                )
                for r in sorted(rows, key=lambda r: (r["suite"], r["test"]))
            ]
        )
        + "\n"
    )


def perf_names(rows):
    """Ordered union of perf-counter keys across all rows that carry perf."""
    names = []
    for r in rows:
        if r.get("perf"):
            for k in r["perf"]:
                if k not in names:
                    names.append(k)
    return names


def perf_rows(rows):
    """The rows that actually carried perf data (non-empty perf dict)."""
    return [r for r in rows if r.get("perf")]


def build_perf_tsv(rows):
    """Write a dedicated perf TSV: one counter per column, only O3-core rows.

    The main result TSV keeps its fixed columns; this is a separate,
    registry-driven table (new counters appear as new columns automatically).
    """
    names = perf_names(rows)
    base = ["test", "suite", "shard", "tb", "cycles"]
    cols = base + names
    body = []
    for r in sorted(
        perf_rows(rows), key=lambda r: (r["suite"], r["test"], r["tb"])
    ):
        p = r["perf"] or {}
        cells = [
            r["test"],
            r["suite"],
            r["shard"],
            r["tb"],
            r["cycles"] or "",
        ] + [(str(p[k]) if k in p else "") for k in names]
        body.append("\t".join(c.replace("\t", " ") for c in cells))
    return ("\n".join(["\t".join(cols)] + body) + "\n") if body else ""


def build_markdown_perf(rows):
    """Render a 'Performance counters' section for the detailed MD report.

    One counter per column, only the O3-core rows that carried perf data.
    """
    names = perf_names(rows)
    pr = perf_rows(rows)
    if not names or not pr:
        return ""
    header = ["Test", "Suite", "Shard", "TB", "cycles"] + list(names)
    L = ["", "## Performance counters", ""]
    L += md_table(
        header,
        [
            [
                f"`{r['test']}`",
                r["suite"],
                r["shard"],
                r["tb"],
                r["cycles"] or "-",
            ]
            + [
                (
                    str((r["perf"] or {}).get(k))
                    if k in (r["perf"] or {})
                    else "-"
                )
                for k in names
            ]
            for r in sorted(
                pr, key=lambda r: (r["suite"], r["test"], r["tb"])
            )
        ],
    )
    L += [""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("results_dir")
    ap.add_argument("--out-md", default="pyo3-ci-report.md")
    ap.add_argument("--out-tsv", default="pyo3-ci-results.tsv")
    ap.add_argument(
        "--out-perf-tsv",
        default="pyo3-perf-counters.tsv",
        help="write a dedicated TSV of the O3 core-test perf counters, one "
        "counter per column (only rows that carried perf data)",
    )
    ap.add_argument(
        "--out-md-brief",
        default="",
        help="also write a copy without the full per-test table, for "
        "the release body (GitHub caps a release body at "
        "125000 characters)",
    )
    ap.add_argument(
        "--github-annotations",
        action="store_true",
        help="emit ::error:: workflow commands for each failing test "
        "(PASS and XFAIL-NOTRUN rows are not annotated)",
    )
    ap.add_argument(
        "--warn-suites",
        default="cosim-",
        help="comma list of suite name prefixes/globs whose non-PASS rows "
        "annotate as ::warning:: instead of ::error:: (report-only suites, "
        "e.g. the cosim lens per D22); empty string = annotate everything "
        "as errors (legacy behavior)",
    )
    ap.add_argument(
        "--max-annotations",
        type=int,
        default=50,
        help="cap ::error:: lines; GitHub only surfaces a handful "
        "per step and a mass failure would flood the list",
    )
    args = ap.parse_args()

    paths = sorted(
        os.path.join(dp, f)
        for dp, _, fs in os.walk(args.results_dir)
        for f in fs
        if not f.startswith(".") and not f.endswith(".md")
    )
    if not paths:
        print(
            f"::error::no result files found under {args.results_dir}",
            file=sys.stderr,
        )
        return 2

    # The arch runner's per-test intermediates (results/rows/row-*.txt,
    # written by run_all_arch_tests.sh) are NOT standalone suite files:
    # persist_results() copies every one of those lines verbatim into the
    # combined suite file (results/arch-test-<shard>.txt, carrying its
    # `# suite=arch-test-p` header), and the CI artifacts upload the whole
    # results/ tree. Parsing the row-*.txt files as suites therefore counted
    # every arch test twice -- and the duplicate carried the filename as its
    # suite (`row-<test>.txt`, from parse_file's default), which does not
    # match the gate's report-only /^arch-test-/ suite exclusion, so
    # report-only arch failures leaked into the gating count.
    #
    # Fix: parse the real suite files first, then drop a row-*.txt row only
    # when the same test is already present under an arch-test-* suite (the
    # combined file is authoritative -- persist_results() cats the row lines
    # into it verbatim). A row-*.txt row with no combined-file counterpart is
    # KEPT (under its filename suite): if a combined file is ever lost from
    # an artifact, its tests stay visible and counted once instead of
    # silently vanishing (or, for a rows-only tree, emptying the report).
    # No other runner emits row-*.txt files (checked run_*.sh: only
    # run_all_arch_tests.sh does; block tests are JUnit XML, the -p-/-v-/
    # cosim runners persist one combined file each), and a hypothetical
    # non-arch row-*.txt row is kept unless its test is an arch-test row.
    def _is_row_intermediate(path):
        base = os.path.basename(path)
        return base.startswith("row-") and base.endswith(".txt")

    core_paths = [p for p in paths if not _is_row_intermediate(p)]
    row_paths = [p for p in paths if _is_row_intermediate(p)]

    rows, metas = [], []

    def _parse_into(path, keep):
        parse = parse_junit if path.endswith((".xml", ".junit")) else parse_file
        try:
            meta, rs = parse(path)
        except ET.ParseError as exc:
            print(
                f"::warning::could not parse {path} as junit xml: {exc}",
                file=sys.stderr,
            )
            return
        rs = [r for r in rs if keep(r)]
        metas.append(meta)
        rows.extend(rs)

    for p in core_paths:
        _parse_into(p, lambda r: True)
    arch_tests = {r["test"] for r in rows if r["suite"].startswith("arch-test-")}
    for p in row_paths:
        _parse_into(p, lambda r: r["test"] not in arch_tests)

    if not rows:
        print(
            f"::error::no test result lines parsed from {len(paths)} file(s) "
            f"under {args.results_dir}",
            file=sys.stderr,
        )
        for p in paths:
            print(f"  {p}", file=sys.stderr)
        return 2

    run_id = os.environ.get("GITHUB_RUN_ID", "-")
    repo = os.environ.get("GITHUB_REPOSITORY", "-")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    # base_seed: from the per-file `# base_seed=` headers (union across suites),
    # falling back to the report job's own env when no header was present.
    _file_bases = sorted({m["base_seed"] for m in metas if m.get("base_seed")})
    # The tested gem5 commit: prefer the `# gem5_sha=` headers the runners emit
    # from inside the gem5 checkout (this is authoritative -- it is the tree the
    # results were produced against). Fall back to PYO3_GEM5_SHA (an explicit,
    # non-reserved env the workflow can set for result files that carry no
    # header, e.g. pytest JUnit XML), and only then to the runner's own
    # GITHUB_SHA -- which on the report job is the pyo3-ci repo's commit, NOT
    # the tested gem5 commit. GITHUB_SHA is a reserved env var: GitHub re-asserts
    # its own value after a step `env:` block, so overriding it via env is a
    # no-op and the header is the only reliable channel.
    _file_hashes = sorted({m["gem5_sha"] for m in metas if m.get("gem5_sha")})
    _file_refs = sorted({m["gem5_ref"] for m in metas if m.get("gem5_ref")})
    sha = (
        (_file_hashes[0] if len(_file_hashes) == 1 else ",".join(_file_hashes))
        or os.environ.get("PYO3_GEM5_SHA")
        or os.environ.get("GITHUB_SHA", "-")
    )
    ref = (
        (_file_refs[0] if len(_file_refs) == 1 else ",".join(_file_refs))
        or os.environ.get("PYO3_GEM5_REF")
        or os.environ.get("GITHUB_REF_NAME", "-")
    )
    meta = {
        "run_link": (
            f"[{repo}#{run_id}]({server}/{repo}/actions/runs/{run_id})"
            if repo != "-"
            else run_id
        ),
        "commit": f"`{sha[:10]}` ({ref})",
        "actor": os.environ.get("GITHUB_ACTOR", "-"),
        "base_seed": ", ".join(_file_bases)
        or os.environ.get("PYO3_BASE_SEED")
        or "-",
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%d %H:%M UTC"
        ),
    }

    with open(args.out_md, "w") as fh:
        fh.write(build_markdown(rows, meta, appendix=True))
        fh.write(build_markdown_perf(rows))
    if args.out_md_brief:
        with open(args.out_md_brief, "w") as fh:
            fh.write(build_markdown(rows, meta, appendix=False))
    with open(args.out_tsv, "w") as fh:
        fh.write(build_tsv(rows))
    if args.out_perf_tsv:
        with open(args.out_perf_tsv, "w") as fh:
            fh.write(build_perf_tsv(rows))

    total = counts(rows)
    print(
        f"report: {args.out_md}  ({len(rows)} tests from {len(paths)} file(s))"
    )
    if args.out_perf_tsv and perf_rows(rows):
        print(
            f"perf TSV: {args.out_perf_tsv}  "
            f"({len(perf_rows(rows))} O3 rows x "
            f"{len(perf_names(rows))} counters)"
        )
    print(
        f"PASS: {total['PASS']}  FAIL: {total['FAIL']}  "
        f"TIMEOUT: {total['TIMEOUT']}+{total['TIMEOUT-ERR']}  "
        f"ERROR: {total['ERROR']}  MISSING: {total['MISSING']}  "
        f"XFAIL-NOTRUN: {total['XFAIL-NOTRUN']}  "
        f"(total={total['TOTAL']})"
    )

    if args.github_annotations:
        warn_suites = [
            s.strip()
            for s in (getattr(args, "warn_suites", "") or "").split(",")
            if s.strip()
        ]

        def _is_warn(row):
            return any(
                row["suite"].startswith(p) or fnmatch.fnmatch(row["suite"], p)
                for p in warn_suites
            )

        # Annotate the 'bad' set only: xfail(NOTRUN) rows are NEUTRAL (Q15) --
        # neither error-annotated nor counted as pass.
        bad = sorted(
            (r for r in rows if r["status"] not in NEUTRAL_STATUSES),
            key=lambda r: (r["suite"], r["test"]),
        )
        for r in bad[: args.max_annotations]:
            bits = [
                f"exit={r['exit']}" if r["exit"] else "",
                f"cycles={r['cycles']}" if r["cycles"] else "",
                f"wall={r['wall_s']}s" if r["wall_s"] else "",
                f"perm={r['perm']}" if r["perm"] else "",
            ]
            # Report-only suites (e.g. cosim-*, D22) annotate as warnings:
            # findings must be visible on the run page without reading as
            # errors for a suite that never gates.
            cmd = "::warning" if _is_warn(r) else "::error"
            print(
                f"{cmd} title=pyo3 {r['status']} ({r['suite']}),"
                f"{r['shard']}::{r['test']} {' '.join(b for b in bits if b)}"
            )
        if len(bad) > args.max_annotations:
            print(
                f"::error title=pyo3 more failures suppressed::"
                f"{len(bad) - args.max_annotations} further non-passing tests "
                f"are listed in the report (showing first "
                f"{args.max_annotations})"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
