"""Offline (no LLM) quality measurements for lean-code.

python -I bench/offline.py <replay|latency|score> --skill-scripts DIR --repos DIR --work DIR
--repos holds the clones click, bulletproof-react, eShopOnWeb, django; --work takes raw output.
"""
import argparse, contextlib, io, json, os, re, shutil, sqlite3, statistics, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPOS = ['click', 'bulletproof-react', 'eShopOnWeb']
APPEND = {'click': ('src/click/utils.py', '\ndef parse_date_value_{i}(x):\n    return x\n'),
          'django': ('django/utils/text.py', '\ndef parse_date_value_{i}(x):\n    return x\n'),
          'bulletproof-react': ('apps/react-vite/src/utils/format.ts',
                                '\nexport function parseDateValue{i}(x: string) {{\n  return x;\n}}\n'),
          'eShopOnWeb': ('src/ApplicationCore/Extensions/JsonExtensions.cs',
                         '\nstatic class Extra{i} {{ static int ParseDateValue(int x) {{ return x; }} }}\n')}


def git(repo, *args):
    return subprocess.run(['git', '-C', repo, *args], capture_output=True, text=True, encoding='utf-8',
                          errors='replace', check=True).stdout


def drop_index(root):
    shutil.rmtree(os.path.join(root, '.lean-code'), ignore_errors=True)


def code_commits(repo, family, n):
    out = git(repo, 'log', '--no-merges', '--name-only', '--format=@%H %P')
    for block in out.split('@')[1:]:
        head, *files = [x for x in block.splitlines() if x]
        sha, *parents = head.split()
        if parents and any(family(f) for f in files) and n:
            n -= 1
            yield sha, parents[0]


def replay(a, lean):
    lean.CHECK_TOTAL = 10 ** 6                       # measure every report, not the first 25
    for repo in a.only or REPOS:
        result = []
        src = os.path.join(a.repos, repo)
        wt = os.path.join(a.work, 'wt-' + repo)
        if not os.path.isdir(wt):
            git(src, 'worktree', 'add', '-q', '--detach', wt, 'HEAD')
        for sha, parent in code_commits(src, lean.ex.family, a.commits):
            git(wt, 'checkout', '-q', '-f', '--detach', parent)
            git(wt, 'clean', '-qfdx')
            db = lean.open_db(wt)
            lean.index(db, wt)
            db.close()
            git(wt, 'checkout', '-q', '-f', '--detach', sha)
            git(wt, 'reset', '-q', '--soft', parent)
            row = {'repo': repo, 'commit': sha}
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    lean.main(['--root', wt, 'check'])
            except Exception as e:  # a crash is a finding, keep going
                row['error'] = repr(e)
            row['out'] = buf.getvalue().splitlines()
            result.append(row)
            print(repo, sha[:8], len(row['out']), row.get('error', ''), flush=True)
            with open(os.path.join(a.work, f'replay-{repo}.json'), 'w', encoding='utf-8') as f:   # usable when stopped early
                json.dump(result, f, indent=1)


def span(line):
    """(type, [(path, first, last)]) of a report line."""
    locs = [(p, int(x), int(y or x)) for p, x, y in re.findall(r'([^\s()]+):(\d+)(?:-(\d+))?', line)]
    if line.startswith('PATTERN'):
        locs = locs[:1]
    return line.split()[0], locs


def same(x, y):
    (tx, lx), (ty, ly) = span(x), span(y)
    return tx == ty and len(lx) == len(ly) and all(p == q and a <= d and c <= b
                                                  for (p, a, b), (q, c, d) in zip(lx, ly))


def score(a, lean):
    rows = [r for x in REPOS for r in json.load(open(os.path.join(a.work, f'replay-{x}.json'), encoding='utf-8'))]
    labels = json.load(open(os.path.join(HERE, 'check_labels.json'), encoding='utf-8'))
    for repo in REPOS:
        mine = [r for r in rows if r['repo'] == repo]
        print(repo, 'commits', len(mine), 'silent', sum(not r['out'] for r in mine),
              'errors', sum('error' in r for r in mine))
        for t in ('SAME', 'DUP', 'PATTERN'):
            total = sum(x.startswith(t) for r in mine for x in r['out'])
            lab = [x['label'] for x in labels if x['repo'] == repo and x['report'].startswith(t)]
            print(f"  {t} reports={total} labelled={len(lab)} fp={lab.count('FP')}")
    by = {(r['repo'], r['commit']): r['out'] for r in rows}
    for t in ('DUP', 'PATTERN'):   # labelled reports that this version still prints
        kept = [x['label'] for x in labels if x['report'].startswith(t)
                and any(same(x['report'], y) for y in by.get((x['repo'], x['commit']), []))]
        print(f"still reported: {t:8} TP={kept.count('TP')} FP={kept.count('FP')}")


def timed(skill, root, *args):
    t = time.perf_counter()
    subprocess.run([sys.executable, os.path.join(skill, 'lean.py'), '--root', root, *args],
                   capture_output=True, check=True, env={**os.environ, 'PYTHONSAFEPATH': '1'})
    return time.perf_counter() - t


def latency(a, lean):
    for repo in REPOS + ['django']:
        root = os.path.join(a.repos, repo)
        rel, text = APPEND[repo]
        path = os.path.join(root, rel)
        orig = open(path, 'rb').read()
        t = {'first_index': [], 'check_1changed': []}
        for _ in range(5):
            drop_index(root)
            t['first_index'].append(timed(a.skill_scripts, root, 'index'))
        db = os.path.join(root, '.lean-code', 'index.db')
        size = os.path.getsize(db) / 1e6
        n = sqlite3.connect(db)
        symbols = n.execute('SELECT COUNT(*) FROM symbols').fetchone()[0]
        n.close()
        try:
            for i in range(5):
                open(path, 'wb').write(orig + text.format(i=i).encode())
                t['check_1changed'].append(timed(a.skill_scripts, root, 'check', path))   # absolute: relative paths resolve against cwd, not --root
        finally:
            open(path, 'wb').write(orig)
        print(repo, ' '.join(f'{k}={statistics.median(v):.2f}s' for k, v in t.items()),
              f'db={size:.1f}MB symbols={symbols}', flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['replay', 'latency', 'score'])
    for x in ('--skill-scripts', '--repos', '--work'):
        ap.add_argument(x, required=True, type=os.path.abspath)
    ap.add_argument('--commits', type=int, default=40)
    ap.add_argument('--only', nargs='+', help='replay: these repos (run one process per repo in parallel)')
    a = ap.parse_args()
    assert same('DUP      a.py:1-9 ≈ b.py:3-8 (40 tokens, exact)', 'DUP      a.py:2-9 ≈ b.py:3-7 (80 tokens, structural)')
    os.makedirs(a.work, exist_ok=True)
    sys.path.insert(0, a.skill_scripts)
    sys.dont_write_bytecode = True
    import lean
    sys.stdout.reconfigure(encoding='utf-8')
    globals()[a.cmd](a, lean)


if __name__ == '__main__':
    main()
