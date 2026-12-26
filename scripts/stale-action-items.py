#!/usr/bin/env python3
"""台帳（action-items.md）の古い行を取り出す。

  python3 stale-action-items.py [--months 3] [--csv <出力.csv>] [<探す場所>...]

探す場所（既定は ~/Projects）の下の action-items.md をすべて探し、未処理の行（`- [ ]`）のうち、
git blame で最後に書き換わった日が --months か月より前のものを数える。標準出力には台帳ごとの件数を
多い順に出し、--csv を渡すと行の一覧（台帳・行番号・最終更新・行）を BOM 付き UTF-8 で書く。

行に「（確かめた 2027/2/19）」（以前の 2027-02-19 も読む）があれば、その日から --months か月は取り出さない。持ち主が見て
残すと決めた行に書き足す印で、同じ行を毎回見せないため（action-items-convention.md「古い行の確認」）。

git の管理下に無い台帳、Claude Code と Orca の作業場（.claude/worktrees・orca/workspaces）、
vendor・node_modules の下は数えない。行を閉じるかどうかは決めない（持ち主が選ぶ）。
"""
import argparse, csv, os, re, subprocess, sys
from datetime import datetime, timedelta, timezone

SKIP = {'node_modules', 'vendor', '.git', 'worktrees'}
OPEN = re.compile(r'\s*- \[ \]')
CHECKED = re.compile(r'（確かめた (\d{4})[-/](\d{1,2})[-/](\d{1,2})）')


def checked_on(text):
    m = CHECKED.search(text)
    return m and datetime(*map(int, m.groups()), tzinfo=timezone.utc)


def ledgers(roots):
    for root in roots:
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in SKIP and not x.startswith('.')]
            if 'action-items.md' in files:
                yield os.path.join(d, 'action-items.md')


def blame(path):
    """(行番号, 最終更新の日時, 行の本文) を返す。git の管理下に無ければ空。"""
    d = os.path.dirname(path)
    top = subprocess.run(['git', '-C', d, 'rev-parse', '--show-toplevel'], capture_output=True, text=True).stdout.strip()
    if not top:
        return []
    out = subprocess.run(['git', '-C', top, 'blame', '--line-porcelain', '--', os.path.relpath(path, top)],
                         capture_output=True, text=True).stdout
    rows, t, n = [], None, 0
    for line in out.splitlines():
        if line.startswith('author-time '):
            t = datetime.fromtimestamp(int(line.split()[1]), timezone.utc)
        elif line.startswith('\t'):
            n += 1
            rows.append((n, t, line[1:]))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('roots', nargs='*', default=[os.path.expanduser('~/Projects')])
    ap.add_argument('--months', type=int, default=3)
    ap.add_argument('--csv')
    a = ap.parse_args()
    now = datetime.now(timezone.utc)
    cut = now - timedelta(days=30 * a.months)
    found, summary = [], []
    for path in sorted(set(ledgers(a.roots))):
        open_n = old_n = 0
        for n, t, text in blame(path):
            if not OPEN.match(text):
                continue
            open_n += 1
            seen = checked_on(text)
            checked = seen and seen >= cut
            if t < cut and not checked:
                old_n += 1
                found.append([path, n, t.astimezone().strftime('%Y-%m-%d'), text.strip()])
        if open_n:
            summary.append((path, open_n, old_n))
    home = os.path.expanduser('~')
    short = lambda p: p.replace(home, '~', 1)
    print(f'台帳 {len(summary)} 本、未処理 {sum(s[1] for s in summary)} 行、'
          f'うち {a.months} か月以上動いていない行 {sum(s[2] for s in summary)} 行（{cut.astimezone():%Y-%m-%d} より前）')
    for path, open_n, old_n in sorted(summary, key=lambda s: -s[2]):
        if old_n:
            print(f'  {old_n:4d} / {open_n:4d}  {short(path)}')
    if a.csv:
        with open(a.csv, 'w', encoding='utf-8-sig', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['台帳', '行番号', '最終更新', '行'])
            w.writerows([[short(p), n, d, t] for p, n, d, t in sorted(found, key=lambda r: (r[2], r[0], r[1]))])


if __name__ == '__main__':
    sys.exit(main())
