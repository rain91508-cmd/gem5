#!/usr/bin/env python3
"""Aggregate the pyo3 CI per-test result files into one report.

Every runner writes one line per test, plus an optional `# suite=` header:

    rv64ui-p-add                   PASS (12s) cyc=1234
    rv64uc-p-rvc                   FAIL (10s): RESULT ... exit=1343 cycles=1319
    rv64uc-v-rvc                   TIMEOUT (1035s)
    hypervisor-p-2-stage_translation MISSING

Point this at a directory of such files (one per job/shard) and it merges them
into a single markdown report -- for the job step summary and the pyo3-ci-report
release asset -- and a TSV of every result for machine consumption.

Usage:
    make_ci_report.py RESULTS_DIR [--out-md R.md] [--out-tsv R.tsv]
                                  [--github-annotations]
"""

import argparse
import datetime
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
    r"(?P<status>TIMEOUT-ERR|TIMEOUT|PASS|FAIL|ERROR|MISSING)\b"
    r"(?P<rest>.*)$"
)
HEADER = re.compile(r"^#\s*(?P<key>suite|shard|tests)\s*=\s*(?P<val>.*?)\s*$")
STATUSES = ("PASS", "FAIL", "TIMEOUT", "TIMEOUT-ERR", "ERROR", "MISSING")


def grab(pattern, text):
    m = re.search(pattern, text)
    return m.group(1) if m else ""


def parse_file(path):
    """Return (metadata, [row dict]) for one runner result file."""
    meta = {"suite": os.path.basename(path), "shard": "none"}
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
            rows.append(
                {
                    "test": m.group("name"),
                    "status": m.group("status"),
                    "suite": meta["suite"],
                    "shard": meta["shard"],
                    "wall_s": grab(r"\((\d+)s\)", rest),
                    "cycles": grab(r"cyc=(\d+)", rest)
                    or grab(r"cycles=(\d+)", rest),
                    "exit": grab(r"exit=(-?\d+)", rest),
                    "detail": clean_isa_detail(rest),
                }
            )
    return meta, rows


ISA_BOILERPLATE = re.compile(
    r"^\s*(?:\(\d+s\)\s*:?)?\s*RESULT\s+\S+"
    r"(?:\s+seed=\S+\s+hashseed=\S+\s+det=\S+)?\s*"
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
    meta = {"suite": stem, "shard": "none"}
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
                "wall_s": wall,
                "cycles": "",
                "exit": "",
                "detail": detail.strip().replace("\n", " ")[:400],
            }
        )
    return meta, rows


def counts(rows):
    c = {s: 0 for s in STATUSES}
    for r in rows:
        c[r["status"]] = c.get(r["status"], 0) + 1
    c["TOTAL"] = len(rows)
    c["NOTPASS"] = len(rows) - c["PASS"]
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
            ["Generated", meta["generated"]],
        ],
    )
    L += ["", "## Suites", ""]

    suites = {}
    for r in rows:
        suites.setdefault((r["suite"], r["shard"]), []).append(r)
    body = []
    for (suite, shard), rs in sorted(suites.items()):
        c = counts(rs)
        body.append(
            [
                suite,
                shard,
                c["PASS"],
                c["FAIL"],
                c["TIMEOUT"],
                c["ERROR"],
                c["MISSING"],
                c["TOTAL"],
                "PASS" if c["NOTPASS"] == 0 else "FAIL",
            ]
        )
    body.append(
        [
            "**all**",
            "",
            total["PASS"],
            total["FAIL"],
            total["TIMEOUT"],
            total["ERROR"],
            total["MISSING"],
            total["TOTAL"],
            "PASS" if ok else "FAIL",
        ]
    )
    L += md_table(
        [
            "Suite",
            "Shard",
            "PASS",
            "FAIL",
            "TIMEOUT",
            "ERROR",
            "MISSING",
            "Total",
            "Status",
        ],
        body,
    )

    bad = [r for r in rows if r["status"] != "PASS"]
    L += ["", "## Failures", ""]
    if not bad:
        L.append("None.")
    else:
        L += md_table(
            ["Test", "Suite", "Status", "exit", "cycles", "wall", "detail"],
            [
                [
                    f"`{r['test']}`",
                    r["suite"],
                    r["status"],
                    r["exit"] or "-",
                    r["cycles"] or "-",
                    f"{r['wall_s']}s" if r["wall_s"] else "-",
                    (
                        (r["detail"][:120] + "...")
                        if len(r["detail"]) > 120
                        else (r["detail"] or "-")
                    ),
                ]
                for r in sorted(bad, key=lambda r: (r["suite"], r["test"]))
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
                ["Test", "Suite", "Status", "cycles", "wall"],
                [
                    [
                        r["test"],
                        r["suite"],
                        r["status"],
                        r["cycles"] or "-",
                        r["wall_s"] or "-",
                    ]
                    for r in sorted(
                        rows, key=lambda r: (r["suite"], r["test"])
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
    cols = [
        "test",
        "status",
        "suite",
        "shard",
        "exit",
        "cycles",
        "wall_s",
        "detail",
    ]
    return (
        "\n".join(
            ["\t".join(cols)]
            + [
                "\t".join(str(r[c]).replace("\t", " ") for c in cols)
                for r in sorted(rows, key=lambda r: (r["suite"], r["test"]))
            ]
        )
        + "\n"
    )


def main():
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("results_dir")
    ap.add_argument("--out-md", default="pyo3-ci-report.md")
    ap.add_argument("--out-tsv", default="pyo3-ci-results.tsv")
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
        help="emit ::error:: workflow commands for each non-PASS test",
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

    rows, metas = [], []
    for p in paths:
        parse = parse_junit if p.endswith((".xml", ".junit")) else parse_file
        try:
            meta, rs = parse(p)
        except ET.ParseError as exc:
            print(
                f"::warning::could not parse {p} as junit xml: {exc}",
                file=sys.stderr,
            )
            continue
        metas.append(meta)
        rows += rs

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
    meta = {
        "run_link": (
            f"[{repo}#{run_id}]({server}/{repo}/actions/runs/{run_id})"
            if repo != "-"
            else run_id
        ),
        "commit": f"`{os.environ.get('GITHUB_SHA', '-')[:10]}` "
        f"({os.environ.get('GITHUB_REF_NAME', '-')})",
        "actor": os.environ.get("GITHUB_ACTOR", "-"),
        "generated": datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y-%m-%d %H:%M UTC"
        ),
    }

    with open(args.out_md, "w") as fh:
        fh.write(build_markdown(rows, meta, appendix=True))
    if args.out_md_brief:
        with open(args.out_md_brief, "w") as fh:
            fh.write(build_markdown(rows, meta, appendix=False))
    with open(args.out_tsv, "w") as fh:
        fh.write(build_tsv(rows))

    total = counts(rows)
    print(
        f"report: {args.out_md}  ({len(rows)} tests from {len(paths)} file(s))"
    )
    print(
        f"PASS: {total['PASS']}  FAIL: {total['FAIL']}  "
        f"TIMEOUT: {total['TIMEOUT']}+{total['TIMEOUT-ERR']}  "
        f"ERROR: {total['ERROR']}  MISSING: {total['MISSING']}  "
        f"(total={total['TOTAL']})"
    )

    if args.github_annotations:
        bad = sorted(
            (r for r in rows if r["status"] != "PASS"),
            key=lambda r: (r["suite"], r["test"]),
        )
        for r in bad[: args.max_annotations]:
            bits = [
                f"exit={r['exit']}" if r["exit"] else "",
                f"cycles={r['cycles']}" if r["cycles"] else "",
                f"wall={r['wall_s']}s" if r["wall_s"] else "",
            ]
            print(
                f"::error title=pyo3 {r['status']} ({r['suite']}),"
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
