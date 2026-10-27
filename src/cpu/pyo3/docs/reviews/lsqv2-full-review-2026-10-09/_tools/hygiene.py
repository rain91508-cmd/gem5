#!/usr/bin/env python3
"""Mechanical hygiene checker for the 15 LSQv2 specs (read-only).

Checks, per file:
  T  markdown table integrity (header/sep/row column counts, orphan separators)
  C  cell corruption: unbalanced inline backticks, doubled backticks (``), empty cells
  W  whitespace/EOL hygiene: CRLF, trailing whitespace, tabs, final newline
  L  list-marker style mixing within one contiguous list
  O  oversized cells (>1500 chars)
"""
import os, re, sys, json

ROOT = "/home/chenpeng/gem5_workspace2/src/cpu/pyo3/docs/block_spec_cl"
FILES = sorted(f for f in os.listdir(ROOT) if f.startswith("LSQv2_") and f.endswith(".md"))

FENCE = re.compile(r'^\s*(?:```|~~~)')


def split_row(line):
    """Split a markdown table row into cells, ignoring `|` inside code spans/parens."""
    s = line.strip()
    if s.startswith('|'):
        s = s[1:]
    if s.endswith('|') and not s.endswith('\\|'):
        s = s[:-1]
    cells, buf, depth_bt, depth_par = [], [], 0, 0
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == '`':
            n = 0
            while i + n < len(s) and s[i + n] == '`':
                n += 1
            depth_bt = n if depth_bt == 0 else 0
            buf.append('`' * n)
            i += n
            continue
        if depth_bt == 0:
            if ch in '([':
                depth_par += 1
            elif ch in ')]':
                depth_par = max(0, depth_par - 1)
            elif ch == '|' and depth_par == 0:
                cells.append(''.join(buf).strip())
                buf = []
                i += 1
                continue
        buf.append(ch)
        i += 1
    cells.append(''.join(buf).strip())
    return cells


def is_sep(cells):
    return cells and all(re.fullmatch(r':?-{2,}:?', c) or c == '' for c in cells)


def backtick_balance(cell):
    n = cell.count('`')
    if n % 2:
        return 'odd-count'
    if '``' in cell:
        return 'double-backtick'
    return None


report = {}
for f in FILES:
    path = os.path.join(ROOT, f)
    raw = open(path, 'rb').read()
    text = raw.decode('utf-8')
    lines = text.split('\n')
    d = dict(
        crlf=raw.count(b'\r\n'),
        cr=raw.count(b'\r'),
        trailing_ws=sum(1 for l in lines if l.rstrip() != l and l.strip() != ''),
        trailing_ws_any=sum(1 for l in lines if l != l.rstrip()),
        tabs=sum(1 for l in lines if '\t' in l),
        final_nl=text.endswith('\n'),
        blank_run=max((len(m.group(0)) for m in re.finditer(r'\n{3,}', text)), default=0),
    )

    # ---- locate fenced regions so tables inside code blocks are excluded
    infence, fences = False, set()
    for i, l in enumerate(lines, 1):
        if FENCE.match(l):
            infence = not infence
            fences.add(i)
            continue
        if infence:
            fences.add(i)

    # ---- tables: maximal runs of >=2 lines starting with '|'
    tables, i = [], 0
    while i < len(lines):
        ln = i + 1
        if ln in fences:
            i += 1
            continue
        if lines[i].lstrip().startswith('|'):
            j = i
            while j < len(lines) and lines[j].lstrip().startswith('|') and (j + 1) not in fences:
                j += 1
            block = lines[i:j]
            if len(block) >= 2:
                tables.append((i + 1, j, block))
            i = j
        else:
            i += 1

    tbad, cells_len, big = [], [], []
    for start, end, block in tables:
        rows = [split_row(r) for r in block]
        ncols = len(rows[0])
        # separator present?
        has_sep = len(rows) > 1 and is_sep(rows[1])
        if not has_sep:
            tbad.append(dict(kind='missing-header-separator', line=start,
                             decl=ncols, detail=block[0][:80]))
        for k, r in enumerate(rows):
            if is_sep(r):
                continue
            if len(r) != ncols:
                tbad.append(dict(kind='column-count-mismatch', line=start + k,
                                 decl=ncols, got=len(r),
                                 detail=block[k][:110]))
        # corruption within cells + max cell length
        for k, (rl, r) in enumerate(zip(block, rows)):
            for c in r:
                cells_len.append(len(c))
                if len(c) > 1500:
                    big.append(dict(line=start + k, length=len(c), head=c[:70]))
                b = backtick_balance(c)
                if b:
                    tbad.append(dict(kind='backtick-' + b, line=start + k,
                                     detail=c[:90]))

    d.update(n_tables=len(tables), n_table_lines=sum(len(b) for _, _, b in tables),
             table_bad=tbad, n_table_bad=len(tbad),
             max_cell=max(cells_len) if cells_len else 0,
             n_cells=len(cells_len),
             cells_gt_1500=big,
             cells_gt_5000=sum(1 for c in cells_len if c > 5000))

    # ---- list-marker mixing inside one contiguous list
    mixed = []
    k = 0
    while k < len(lines):
        m = re.match(r'^(\s*)([-*+]|\d+[.)])\s', lines[k])
        if m and (k + 1) not in fences:
            j = k
            markers = []
            while j < len(lines):
                mm = re.match(r'^(\s*)([-*+]|\d+[.)])\s', lines[j])
                if not mm:
                    if lines[j].strip() == '' or lines[j].startswith(('  ', '\t', '>')):
                        j += 1
                        continue
                    break
                if mm.group(1) == m.group(1):
                    markers.append(mm.group(2))
                j += 1
            kinds = set(re.sub(r'\d+', '#', x) for x in markers)
            if len(kinds) > 1:
                mixed.append(dict(line=k + 1, indent=len(m.group(1)),
                                  styles=sorted(kinds), n=len(markers)))
            k = j
        else:
            k += 1
    d['mixed_lists'] = mixed
    report[f] = d

json.dump(report, open('/tmp/hygiene.json', 'w'), indent=1)
hdr = f"{'FILE':26s}{'tbl':>4}{'tblines':>8}{'badrows':>8}{'cells':>7}{'maxcell':>9}{'>1500':>7}{'>5k':>5}{'trws':>6}{'crlf':>5}{'tabs':>5}{'mixL':>5}"
print(hdr)
print('-' * len(hdr))
for f in FILES:
    d = report[f]
    print(f"{f.replace('LSQv2_','').replace('_SubBlock_Spec.md',''):26s}{d['n_tables']:>4}{d['n_table_lines']:>8}"
          f"{d['n_table_bad']:>8}{d['n_cells']:>7}{d['max_cell']:>9}{len(d['cells_gt_1500']):>7}"
          f"{d['cells_gt_5000']:>5}{d['trailing_ws_any']:>6}{d['crlf']:>5}{d['tabs']:>5}{len(d['mixed_lists']):>5}")
print()
print('=== BAD TABLE ROWS / CORRUPT CELLS ===')
for f in FILES:
    for b in report[f]['table_bad']:
        print(f"{f.replace('LSQv2_',''):40s} {b['kind']:26s} :{b['line']:<5} decl={b.get('decl','')} got={b.get('got','')}  {b['detail'][:90]}")
print()
print('=== CELLS > 1500 CHARS ===')
for f in FILES:
    for b in report[f]['cells_gt_1500']:
        print(f"{f.replace('LSQv2_',''):40s} :{b['line']:<6} len={b['length']}  {b['head'][:60]}")
