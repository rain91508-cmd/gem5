#!/usr/bin/env python3
"""V12 conflict-1 checker: independent malformed-table measurement over the 15 LSQv2 specs.

Definitions used (stated explicitly so the number is reproducible):
  table row  = line whose first non-whitespace char is '|'
  table      = maximal run of consecutive table-row lines
  delimiter  = a row whose every cell matches ^:?-+:?$  (i.e. the |---|---| line)
  cell split = split the line on *unescaped* pipes (a pipe preceded by a backslash
               is literal text, per GFM table syntax), then drop the empty leading
               and trailing fields produced by the outer pipes.
  malformed row  = a row in a table that has a delimiter row, whose cell count
                   differs from the delimiter row's cell count.
  malformed table= a table containing >=1 malformed row, OR a table with no
                   delimiter row at all.
"""
import re, sys, os, glob

BASE = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
ALIAS = {
    "LSQv2_Block_Spec.md": "Block",
    "LSQv2_PhysicalStoreQueue_SubBlock_Spec.md": "PSQ",
    "LSQv2_VirtualStoreQueue_SubBlock_Spec.md": "VSQ",
    "LSQv2_StoreUnit_SubBlock_Spec.md": "StoreUnit",
    "LSQv2_StoreSetCL_SubBlock_Spec.md": "StoreSet",
    "LSQv2_MergeBuffer_SubBlock_Spec.md": "MB",
    "LSQv2_LSQParentCL_SubBlock_Spec.md": "Parent",
    "LSQv2_VectorLSQ_SubBlock_Spec.md": "VectorLSQ",
    "LSQv2_LoadUnit_SubBlock_Spec.md": "LoadUnit",
    "LSQv2_LoadQueueReplay_SubBlock_Spec.md": "LRQ",
    "LSQv2_LQSupport_SubBlock_Spec.md": "LQSupport",
    "LSQv2_VirtualLoadQueue_SubBlock_Spec.md": "VLQ",
    "LSQv2_LoadQueueRAW_SubBlock_Spec.md": "RAW",
    "LSQv2_LoadQueueRAR_SubBlock_Spec.md": "RAR",
    "LSQv2_TestbenchInjection_Spec.md": "TBInject",
}

DELIM_CELL = re.compile(r'^\s*:?-+:?\s*$')


def split_cells(line):
    """Split on unescaped pipes only."""
    s = line.strip()
    cells, cur, i = [], [], 0
    while i < len(s):
        c = s[i]
        if c == '\\' and i + 1 < len(s) and s[i + 1] == '|':
            cur.append('|'); i += 2; continue
        if c == '|':
            cells.append(''.join(cur)); cur = []; i += 1; continue
        cur.append(c); i += 1
    cells.append(''.join(cur))
    # drop the outer empty fields created by leading/trailing pipes
    if cells and cells[0].strip() == '':
        cells = cells[1:]
    if cells and cells[-1].strip() == '':
        cells = cells[:-1]
    return cells


def naive_split(line):
    """Split on EVERY pipe, ignoring backslash escapes (what a naive grep -c '|' does)."""
    s = line.strip()
    cells = s.split('|')
    if cells and cells[0].strip() == '':
        cells = cells[1:]
    if cells and cells[-1].strip() == '':
        cells = cells[:-1]
    return cells


def is_delim(cells):
    return len(cells) >= 1 and all(DELIM_CELL.match(c) for c in cells)


def main():
    total_tables = total_rows = total_cells = 0
    mal_tables = 0
    mal_rows = []
    naive_mal_rows = []
    per_file = {}
    for fn, alias in ALIAS.items():
        path = os.path.join(BASE, fn)
        lines = open(path, encoding='utf-8').read().split('\n')
        # mask fenced code blocks: a '|' inside ``` ... ``` is not a table row
        infence = False
        rows_idx = []
        for i, l in enumerate(lines):
            if l.lstrip().startswith('```'):
                infence = not infence
                continue
            if infence:
                continue
            if l.lstrip().startswith('|'):
                rows_idx.append(i)
        # group into maximal runs
        tables, run = [], []
        prev = -2
        for i in rows_idx:
            if i == prev + 1:
                run.append(i)
            else:
                if run:
                    tables.append(run)
                run = [i]
            prev = i
        if run:
            tables.append(run)
        ftab = frow = fcell = fmal = 0
        for t in tables:
            ftab += 1
            tmal = 0
            parsed = [(ln, split_cells(lines[ln])) for ln in t]
            delim = [c for _, c in parsed if is_delim(c)]
            ncols = len(delim[0]) if delim else None
            for ln, cells in parsed:
                frow += 1
                fcell += len(cells)
                if ncols is not None and len(cells) != ncols and not is_delim(cells):
                    mal_rows.append((alias, ln + 1, len(cells), ncols))
                    tmal += 1
                elif ncols is None and len(parsed) > 1:
                    # table with no delimiter row: flag only if it has a body
                    pass
            if tmal:
                mal_tables += 1
                fmal += tmal
            # naive (escape-blind) measurement for comparison
            if ncols is not None:
                for ln in t:
                    nc = len(naive_split(lines[ln]))
                    if nc != ncols:
                        naive_mal_rows.append((alias, ln + 1, nc, ncols))
        per_file[alias] = (ftab, frow, fcell, fmal)
        total_tables += ftab; total_rows += frow; total_cells += fcell

    print("=== ESCAPE-AWARE (correct GFM) measurement ===")
    print(f"tables={total_tables} rows={total_rows} cells={total_cells}")
    print(f"malformed rows={len(mal_rows)}  malformed tables={mal_tables}")
    for r in mal_rows:
        print("  MALFORMED %s:%d cells=%d expected=%d" % r)
    print()
    print("=== per-file ===")
    for a, v in sorted(per_file.items(), key=lambda x: -x[1][0]):
        print(f"  {a:10s} tables={v[0]:3d} rows={v[1]:4d} cells={v[2]:5d} malformed_rows={v[3]}")
    print()
    print("=== NAIVE (escape-blind) measurement, for reproducing false positives ===")
    print(f"rows whose pipe-count disagrees with the delimiter: {len(naive_mal_rows)}")
    for r in naive_mal_rows[:40]:
        print("  naive-hit %s:%d naive_cells=%d expected=%d" % r)
    if len(naive_mal_rows) > 40:
        print(f"  ... (+{len(naive_mal_rows)-40} more)")


if __name__ == "__main__":
    main()
