#!/usr/bin/env python3
"""lean-code CLI: install | index | find | check | hook.

Output is bounded and terse on purpose: it is read by coding agents and every line costs tokens.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from itertools import islice

sys.dont_write_bytecode = True   # no __pycache__ in a project's copy of the skill
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract as ex  # noqa: E402

os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'  # Windows: do not run a git.exe planted in the project
os.environ['GIT_OPTIONAL_LOCKS'] = '0'   # a look at the changes must not get in the way of a commit

VERSION = '1.0.0'
SCHEMA = '5'
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_BYTES = 1_000_000
SKIP_DIRS = {'node_modules', '.venv', 'venv', 'build', 'dist', '.git', 'target', 'bin', 'obj', '.lean-code',
             '__pycache__', '.idea', '.vs', '.vscode', 'Library', 'Temp', '.godot', 'vendor', '.next', 'coverage', 'htmlcov',
             'playwright-report'}
FIND_PER_GROUP, FIND_TOTAL, CHECK_TOTAL = 8, 25, 25
MAX_FILES = 5000               # the guard does not index a larger project, no command walks a larger folder without git
HOOK_ROUNDS = 3                # the guard sends the agent back at most this often per turn
HOOK_ADVICE = {
    'TEST': 'The project\'s tests fail. Fix what your change broke; if it failed before, say so and finish:',
    'COPY': 'The project already has this code. If both do the same job, reuse it and delete yours; else leave it:',
    'UNUSED': 'Your change removed the last use of this. Delete it, unless code outside this repository calls it:',
    'SETUP': 'I can run the tests after each change, but no command is set. Run this once, with the command that runs all '
             'tests of this project. The user approves or declines it; if declined, finish:',
}
EMPTY_TREE = '4b825dc642cb6eb9a060e54bf8d69288fbee4904'   # git compares with it before the first commit
HOOK_LINES = 12                # per kind of finding
MASS_CHANGE = 60               # changed files; above it the guard only runs the tests, and check does not look for UNUSED
TEST_SECONDS = 120
K = W = 20
# Winnowing catches every copy of K + W - 1 = 39 tokens; the limits are higher because short copies are mostly
# framework boilerplate (measured, see bench/results/offline.md).
EXACT_MIN = 50
STRUCT_MIN = 78                # renamed copies and multi-file patterns
PATTERN_FILES = 5
NAME_SHARE = 0.2               # share of names in a copied block; data tables are mostly literals and punctuation
BODY_MIN = 20                  # tokens in a function body before SAME reports it
_TEST_PATH = re.compile(
    r'(^|/)(?:[\w.-]*[-_.])?(?:tests?|specs?|e2e|fixtures?|testdata|testutils?|mocks?)/|(^|/)__(?:tests|mocks)__/|'
    r'(^|/)[\w.-]*Tests?/|(^|/)(?:test_|conftest\.|(?:tests?|specs?)\.)|[-_.](?:test|spec|stories|e2e)\.|Tests?\.\w+$')

DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, mtime_ns INT, size INT, hash BLOB);
CREATE TABLE IF NOT EXISTS symbols (id INTEGER PRIMARY KEY, path TEXT, line INT, kind TEXT, name TEXT,
                                    signature TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS tokens (token TEXT, symbol_id INT, w INT);
CREATE TABLE IF NOT EXISTS fp (mode INT, hash INT, path TEXT, pos INT, line INT, eline INT);
CREATE TABLE IF NOT EXISTS bodies (hash INT, path TEXT, line INT, eline INT, name TEXT, kind TEXT);
CREATE INDEX IF NOT EXISTS ix_body ON bodies(hash);
CREATE INDEX IF NOT EXISTS ix_body_path ON bodies(path);
CREATE INDEX IF NOT EXISTS ix_sym_path ON symbols(path);
CREATE INDEX IF NOT EXISTS ix_tok ON tokens(token);
CREATE INDEX IF NOT EXISTS ix_tok_sym ON tokens(symbol_id);
CREATE INDEX IF NOT EXISTS ix_fp ON fp(mode, hash);
CREATE INDEX IF NOT EXISTS ix_fp_path ON fp(path);
"""


# ---------------------------------------------------------------- helpers

def git(root, *args):
    """stdout of a git command, or None if git is missing or the command fails."""
    try:
        r = subprocess.run(['git', *args], cwd=root, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.decode('utf-8', 'replace') if r.returncode == 0 else None


def find_root(start):
    top = git(start, 'rev-parse', '--show-toplevel')
    return os.path.abspath(top.strip()) if top else os.path.abspath(start)


def zsplit(out):
    return [p for p in (out or '').split('\0') if p]


def rel(root, path):
    return os.path.relpath(os.path.abspath(path), root).replace('\\', '/')


def read_text(path):
    with open(path, 'rb') as f:
        data = f.read()
    return data, (None if b'\0' in data[:8192] else data.decode('utf-8-sig', 'replace'))


def is_test(path):
    return bool(_TEST_PATH.search(path))


# ---------------------------------------------------------------- database

_open_dbs = []


def open_db(root):
    d = os.path.join(root, '.lean-code')
    if not os.path.isdir(d) and git(root, 'rev-parse') is None and next(islice(_walk(root), MAX_FILES, None), None):
        sys.exit(f'lean-code: {root} is not a git repository and has more than {MAX_FILES} files. '
                 'Go to the folder of your project, or run `git init` there.')
    os.makedirs(d, exist_ok=True)
    gi = os.path.join(d, '.gitignore')
    if not os.path.exists(gi):
        with open(gi, 'w') as f:
            f.write('*\n')
    db = sqlite3.connect(os.path.join(d, 'index.db'), timeout=5, isolation_level=None)
    _open_dbs.append(db)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA busy_timeout=5000')
    tables = [n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    if 'meta' not in tables or meta(db, 'schema') != SCHEMA:   # new, or written by another version: start over
        db.executescript('BEGIN IMMEDIATE;' + ''.join(f'DROP TABLE IF EXISTS {n};' for n in tables) + DDL
                         + f"INSERT OR REPLACE INTO meta VALUES ('schema', '{SCHEMA}'); COMMIT;")
    return db


def meta(db, key):
    row = db.execute('SELECT value FROM meta WHERE key=?', (key,)).fetchone()
    return row[0] if row else None


def set_meta(db, **kv):
    db.executemany('INSERT OR REPLACE INTO meta VALUES (?, ?)', kv.items())


# ---------------------------------------------------------------- index

def _walk(root):
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith('.')]
        for f in files:
            yield rel(root, os.path.join(d, f))


def _candidates(db, root, have_files):
    """(paths to stat, full, git_state). full=True means the list is complete (missing known paths are deleted).
    With git and a reachable previous HEAD only O(changed) paths are returned."""
    head = git(root, 'rev-parse', '-q', '--verify', 'HEAD')
    status = git(root, 'status', '--porcelain', '-z', '--untracked-files=all', '--no-renames')
    if status is None:
        return set(_walk(root)), True, None
    head = (head or '').strip()
    dirty = sorted({e[3:] for e in zsplit(status) if len(e) > 3})
    state = {'head': head, 'dirty': json.dumps(dirty)}
    old = meta(db, 'head')
    if have_files and old is not None and (old == head or git(root, 'cat-file', '-e', old + '^{commit}') is not None):
        diff = git(root, 'diff', '--name-only', '-z', '--no-renames', old, head) if old and old != head else ''
        if diff is not None:
            return set(zsplit(diff)) | set(dirty) | set(json.loads(meta(db, 'dirty') or '[]')), False, state
    listed = git(root, 'ls-files', '-z', '--cached', '--others', '--exclude-standard')
    if listed is None:
        return set(_walk(root)), True, None
    return set(zsplit(listed)), True, state


def _skipped(path):
    return 'skills/lean-code/' in path or any(p in SKIP_DIRS for p in path.split('/')[:-1])


def index(db, root):
    """Incremental update. Returns (changed_file_count, seconds)."""
    t0 = time.time()
    known = {p: (m, s, h) for p, m, s, h in db.execute('SELECT path, mtime_ns, size, hash FROM files')}
    cand, full, state = _candidates(db, root, bool(known))
    removed = (set(known) - cand) if full else set()
    changed, touched = {}, []
    for p in cand:
        if not ex.family(p) or _skipped(p):
            continue
        try:
            st = os.stat(os.path.join(root, p))
        except OSError:
            if p in known:
                removed.add(p)
            continue
        if st.st_size > MAX_BYTES or not os.path.isfile(os.path.join(root, p)):
            if p in known:
                removed.add(p)
            continue
        k = known.get(p)
        if k and k[0] == st.st_mtime_ns and k[1] == st.st_size:
            continue
        data, text = read_text(os.path.join(root, p))
        h = hashlib.blake2b(data, digest_size=16).digest()
        if k and k[2] == h:
            touched.append((st.st_mtime_ns, st.st_size, p))
        elif text is None:
            if p in known:
                removed.add(p)
        else:
            changed[p] = (st, h, text)
    syms = ex.symbols(root, {p: v[2] for p, v in changed.items()}) if changed else {}

    db.execute('BEGIN IMMEDIATE')
    try:
        for p in removed | set(changed):
            db.execute('DELETE FROM tokens WHERE symbol_id IN (SELECT id FROM symbols WHERE path=?)', (p,))
            db.execute('DELETE FROM symbols WHERE path=?', (p,))
            db.execute('DELETE FROM fp WHERE path=?', (p,))
            db.execute('DELETE FROM bodies WHERE path=?', (p,))
            db.execute('DELETE FROM files WHERE path=?', (p,))
        for p, (st, h, text) in changed.items():
            db.execute('INSERT INTO files VALUES (?,?,?,?)', (p, st.st_mtime_ns, st.st_size, h))
            path_toks = [t for t in ex.ident_tokens(p.rsplit('.', 1)[0]) if t not in ex.STOP]
            for line, kind, name, sig, src, doc in syms.get(p, ()):
                sid = db.execute('INSERT INTO symbols (path, line, kind, name, signature, source) VALUES (?,?,?,?,?,?)',
                                 (p, line, kind, name, sig, src)).lastrowid
                toks = {t: 1 for t in path_toks}
                toks.update({t: 1 for t in ex.ident_tokens(doc) if len(t) > 2 and t not in ex.STOP})
                toks.update({t: 2 for t in ex.ident_tokens(name)})
                db.executemany('INSERT INTO tokens VALUES (?,?,?)', [(t, sid, w) for t, w in toks.items()])
            if not ex.is_generated(p, text):
                if not is_test(p):
                    db.executemany('INSERT INTO bodies VALUES (?,?,?,?,?,?)',
                                   [(b[0], p, *b[1:5]) for b in ex.bodies(text, ex.family(p), syms.get(p, ()), BODY_MIN)])
                for mode, fps in enumerate(ex.fingerprints(text, ex.family(p), K, W)):
                    db.executemany('INSERT INTO fp VALUES (?,?,?,?,?,?)', [(mode, h_, p, pos, l, e) for h_, pos, l, e in fps])
        db.executemany('UPDATE files SET mtime_ns=?, size=? WHERE path=?', touched)
        if state:
            set_meta(db, **state)
        db.execute('COMMIT')
    except BaseException:
        db.execute('ROLLBACK')
        raise
    return len(changed) + len(removed), time.time() - t0


def cmd_index(a):
    root = find_root(a.root or os.getcwd())
    db = open_db(root)
    n, secs = index(db, root)
    s, f = db.execute('SELECT COUNT(*), COUNT(DISTINCT path) FROM symbols').fetchone()
    print(f'index: {n} files updated, {s} symbols in {f} files, {secs:.1f} s')


# ---------------------------------------------------------------- find

def _lookup(db, term):
    """{symbol_id: weight} for one query token; prefix match for terms of 4+ chars."""
    if len(term) >= 4:
        hi = term[:-1] + chr(ord(term[-1]) + 1)
        rows = db.execute('SELECT symbol_id, MAX(w) FROM tokens WHERE token>=? AND token<? GROUP BY symbol_id',
                          (term, hi))
    else:
        rows = db.execute('SELECT symbol_id, MAX(w) FROM tokens WHERE token=? GROUP BY symbol_id', (term,))
    return dict(rows)


def search(db, query, limit):
    terms = list(dict.fromkeys(ex.ident_tokens(query)))
    score = {}
    for t in terms:
        for sid, w in _lookup(db, t).items():
            score[sid] = score.get(sid, 0) + w
    if not score:
        return []
    top = sorted(score.items(), key=lambda x: -x[1])[:limit * 20]
    ph = ','.join('?' * len(top))
    rows = {r[0]: r[1:] for r in db.execute(f'SELECT id, path, line, signature, source, name FROM symbols WHERE id IN ({ph})',
                                            [s for s, _ in top])}
    ranked = sorted((-sc, is_test(rows[s][0]), len(rows[s][4]), rows[s][0], rows[s][1], s) for s, sc in top if s in rows)
    return [rows[r[-1]] for r in ranked[:limit]]


def cmd_find(a):
    root = find_root(a.root or os.getcwd())
    db = open_db(root)
    n, secs = index(db, root)
    if secs > 1:
        print(f'index: {n} files, {secs:.1f} s')
    budget = FIND_TOTAL
    for q in a.queries:
        print(f'# {q}')
        hits = search(db, q, min(FIND_PER_GROUP, budget)) if budget else []
        if not hits:
            print('(no match)')
        for path, line, sig, src, _ in hits:
            print(f"{'~ ' if src == 'regex' else ''}{path}:{line} {sig}")
        budget -= len(hits)


# ---------------------------------------------------------------- check

def _changed_lines(root, path, base):
    """Set of line numbers that differ from the commit base, or None meaning 'whole file'."""
    out = git(root, 'diff', '-U0', '--no-color', '--no-ext-diff', base, '--', path)
    if out is None:
        return None
    lines = set()
    for m in re.finditer(r'^@@ -\S+ \+(\d+)(?:,(\d+))? @@', out, re.M):
        s = int(m.group(1))
        lines.update(range(s, s + (int(m.group(2)) if m.group(2) is not None else 1)))
    return lines


def _mostly_new(changed, a, b):
    return changed is None or 2 * sum(a <= x <= b for x in changed) > b - a


def _same(db, path, text, new, seen):
    """New functions whose body already exists in another file. Returns (report lines, [(other path, first, last line)]).
    A shared name alone is no finding: 14 of 19 were false alarms on unseen repositories (bench/results/offline.md)."""
    out, spans = [], []
    syms = db.execute('SELECT line, kind, name FROM symbols WHERE path=?', (path,)).fetchall()
    own = {s[2] for s in syms}
    for h, line, eline, name, kind, used in ex.bodies(text, ex.family(path), syms, BODY_MIN):
        if (name, line) not in new or is_test(path):
            continue
        rows = db.execute('SELECT path, line, name, kind FROM bodies WHERE hash=? AND path != ? ORDER BY path, line', (h, path)).fetchall()
        if len({r[0] for r in rows}) >= PATTERN_FILES - 1:
            continue   # a project convention
        for p2, l2, n2, k2 in rows:
            if n2 == name and {kind, k2} & {'method', 'member'}:
                continue   # polymorphism
            theirs = {n for (n,) in db.execute('SELECT name FROM symbols WHERE path=?', (p2,))}
            if (used & own & theirs) - {name, n2}:
                continue   # the same text calls a different function in each file
            key = frozenset([(path, name), (p2, n2)])
            if key not in seen:   # both files changed: report the pair once
                seen.add(key)
                out.append(f'SAME     {name} ({path}:{line}) = {n2} ({p2}:{l2})')
            spans.append((p2, line, eline))
            break
    return out, spans


def _extend(A, B, i, j):
    """Grow a K-token seed match at A[i], B[j] in both directions. Returns (start_a, start_b, length)."""
    while i > 0 and j > 0 and A[i - 1] == B[j - 1]:
        i, j = i - 1, j - 1
    n = 0
    while i + n < len(A) and j + n < len(B) and A[i + n] == B[j + n]:
        n += 1
    return i, j, n


def _dups(db, root, path, text, changed):
    """Fingerprint hits are only seeds: each is extended token by token, so reported lengths are exact."""
    if is_test(path):
        return []
    streams = {path: ex.token_streams(text, ex.family(path))}

    def stream(p):
        if p not in streams:
            t = read_text(os.path.join(root, p))[1] or ''
            streams[p] = ex.token_streams(t, ex.family(p))
        return streams[p]

    out, regions = [], []   # (other path or '*', start, end, mode, reported) in this file's token positions
    exact, struct, la = streams[path]
    for mode, A in enumerate((exact, struct)):
        minlen, label = (EXACT_MIN, 'exact') if mode == 0 else (STRUCT_MIN, 'structural')
        fps = ex.winnow(A, la, K, W)
        occ, hashes = {}, list({f[0] for f in fps})
        for i in range(0, len(hashes), 500):
            chunk = hashes[i:i + 500]
            q = f"SELECT hash, path, pos FROM fp WHERE mode=? AND hash IN ({','.join('?' * len(chunk))})"
            for h, p2, pos2 in db.execute(q, [mode, *chunk]):
                occ.setdefault(h, []).append((p2, pos2))
        for h, pos, _, _ in fps:
            others = [o for o in occ.get(h, ()) if (o[0] != path or abs(o[1] - pos) >= K) and not is_test(o[0])]
            if not others:
                continue
            nfiles = len({o[0] for o in others} | {path})
            hot = nfiles >= PATTERN_FILES
            for p2, pos2 in others[:1] if hot else others[:3]:
                if any(r[0] in (p2, '*') and r[1] <= pos < r[2] and (r[3] == mode or r[4]) for r in regions):
                    continue
                B, lb = stream(p2)[mode], stream(p2)[2]
                if B[pos2:pos2 + K] != A[pos:pos + K]:
                    continue   # stale index row or hash collision
                i, j, n = _extend(A, B, pos, pos2)
                overlap = p2 == path and i < j + n and j < i + n   # periodic code, e.g. table rows
                ok = not overlap and n >= (STRUCT_MIN if hot else minlen) and _mostly_new(changed, la[i], la[i + n - 1]) \
                    and struct[i:i + n].count('ID') >= NAME_SHARE * n
                regions.append(('*' if hot else p2, i, i + n, mode, ok))
                if p2 == path:
                    regions.append((p2, j, j + n, mode, ok))
                if not ok:
                    continue
                if hot:
                    out.append((f'PATTERN  {path}:{la[i]}-{la[i + n - 1]} ≈ {nfiles} files ({n} tokens, {label})', la[i], '*', (path, la[i])))
                else:
                    out.append((f'DUP      {path}:{la[i]}-{la[i + n - 1]} ≈ {p2}:{lb[j]}-{lb[j + n - 1]} '
                                f'({n} tokens, {label})', la[i], p2, frozenset([(path, la[i]), (p2, lb[j])])))
    return out


def _dirty(root):
    """Changed files, or None outside git. New files only if they are code: the others mostly come from builds and test runs."""
    out = git(root, 'status', '--porcelain', '-z', '--untracked-files=all', '--no-renames')
    return None if out is None else [e[3:] for e in zsplit(out)
                                     if not _skipped(e[3:]) and (e[:2] != '??' or ex.family(e[3:]))]


def _checkable(root, paths):
    return sorted({p for p in paths if ex.family(p) and not p.startswith('../') and not _skipped(p)
                   and os.path.isfile(os.path.join(root, p))})


def duplicates(db, root, paths, base):
    """SAME and DUP / PATTERN lines for paths from _checkable. base: the commit to compare with, None outside git."""
    before = {p: {n for (n,) in db.execute('SELECT name FROM symbols WHERE path=?', (p,))} for p in paths}
    index(db, root)
    same, dup, seen = [], [], set()
    for p in paths:
        _, text = read_text(os.path.join(root, p))
        if text is None or ex.is_generated(p, text):
            continue
        old = git(root, 'show', f'{base}:{p}') if base else None
        changed = None if old is None else _changed_lines(root, p, base)
        new = set()
        for name, line in db.execute('SELECT name, line FROM symbols WHERE path=?', (p,)):
            if base:
                is_new = (changed is None or line in changed) and \
                         (old is None or not re.search(r'\b%s\b' % re.escape(name), old))
            else:
                is_new = name not in before[p]
            if is_new:
                new.add((name, line))
        lines, spans = _same(db, p, text, new, seen)
        same += lines
        for report, a, p2, key in _dups(db, root, p, text, changed):
            if key not in seen and not any(p2 == q and first <= a <= last for q, first, last in spans):
                seen.add(key)
                dup.append(report)
    return same + dup


def unused(db, root, paths, base):
    """UNUSED lines: functions that stay although the change removed their last use outside tests. Names are compared, not
    meaning, so the same name anywhere else in the project counts as a use. db has to be up to date."""
    if len(paths) > MASS_CHANGE:
        return []

    def now(p):
        full = os.path.join(root, p)
        return ex.names(read_text(full)[1] or '' if os.path.isfile(full) else '', ex.family(p))

    # names in the changed files before and in all files read so far, by is_test(); {name: changed files that defined it}
    lost, uses, seen, defined = Counter(), {False: Counter(), True: Counter()}, set(), {}
    for p in paths:
        seen.add(p)
        uses[is_test(p)].update(now(p))
        old = git(root, 'show', f'{base}:{p}')
        if old is None or len(old) > MAX_BYTES or '\0' in old[:8192]:
            continue
        for _, _, name in ex._regex_symbols(old, ex.family(p)):
            defined.setdefault(name, set()).add(p)
        if not is_test(p):
            lost.update(ex.names(old, ex.family(p)))
    lost.subtract(uses[False])
    gone, spots = [n for n, c in lost.items() if c > 0 and uses[False][n] < 2 and '$' not in n], []
    for i in range(0, len(gone), 500):
        chunk = gone[i:i + 500]
        spots += [(p, line, name) for name, p, line in db.execute(
            f"SELECT name, path, line FROM symbols WHERE name IN ({','.join('?' * len(chunk))}) GROUP BY name HAVING COUNT(*) = 1",
            chunk) if defined.get(name, set()) == {p} & set(paths) and not is_test(p) and not ex.is_generated(p)]
    # Read the files that have one of the names, a few at first: most names turn out to be in use, then the next search is
    # shorter. No `git grep -o`, which would tell all at once: it takes minutes on files with very long lines.
    for few in 20, 60, 180, 540, 0:
        if not spots:
            break
        found = git(root, 'grep', '-IlwFz', '--untracked', '--no-recurse-submodules', '--no-color',
                    *[x for *_, name in spots for x in ('-e', name)])
        files = [p for p in zsplit(found) if p not in seen]
        if found is None or (files and not few):
            return []   # the search failed (it has to find at least the definitions), or there is too much to read
        for p in sorted(files, key=is_test)[:few]:
            seen.add(p)
            uses[is_test(p)].update(now(p))
        spots = [x for x in spots if uses[False][x[2]] < 2]   # one is the definition itself
        if len(files) <= few:
            break
    return [f'UNUSED   {name} ({p}:{line})' + (', only tests use it' if uses[True][name] else '') for p, line, name in sorted(spots)]


def cmd_check(a):
    root = find_root(a.root or os.getcwd())
    dirty = _dirty(root)
    paths = dirty
    if a.files:
        # agents pass paths relative to the cwd or to the root
        paths = [rel(root, f if os.path.exists(f) else os.path.join(root, f)) for f in a.files]
        for p in paths[:]:
            if p.startswith('../') or not os.path.isfile(os.path.join(root, p)) and p not in (dirty or ()):
                print(f'note: {p} is not a file in this project, skipped')
                paths.remove(p)
    elif dirty is None:
        print('check: this folder is not a git repository. Run `git init`, or name the files: lean.py check a.py b.py')
        return 2
    if not any(ex.family(p) for p in paths):
        return 0
    db, base = open_db(root), None if dirty is None else 'HEAD'
    out = duplicates(db, root, _checkable(root, paths), base) + (unused(db, root, paths, base) if base else [])
    for line in out[:CHECK_TOTAL]:
        print(line)
    if len(out) > CHECK_TOTAL:
        print(f'... {len(out) - CHECK_TOTAL} more')
    return 0


def _worth_a_turn(report):
    """Not for repeats inside one file (3 of 4 ignored in the benchmark, bench/results/ab.md), renamed blocks, patterns."""
    places = re.findall(r'(\S+):\d+-\d+', report)
    return not report.startswith('PATTERN') and (not places or (places[0] != places[-1] and report.endswith('exact)')))


# ---------------------------------------------------------------- guard

_ANSI = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
_FAIL = re.compile(r'\b(?:\w*error|fail(?:ed|ures?)?|panicked|\w*exception)\b|\b(?:expected|received|actual|left|right)\b ?:|'
                   r'^(?:[×✕✖✗●]|E\s{2})|\bnot ok\b', re.I)
_FINE = re.compile(r'^(?:[✓√✔]|ok\b|PASS\b|--- PASS|(?:Compiling|Checking|Downloaded)\b)|\.\.\. ok$|node_modules|site-packages|'
                   r'python[\d.]*[\\/]lib[\\/]|[\\/]lib[\\/]python|\b0 (?:errors?|failed|failures?)\b(?!.*[1-9]\d* (?:error|fail))', re.I)
_PLACE = re.compile(r'[\w.\\/\[\]-]+\.\w{1,6}(?:"?, line |:line |:|\()\d+')   # file and line, as most tools print it
_USUAL_TEST = (('Cargo.toml', 'cargo test'), ('go.mod', 'go test ./...'), ('.sln', 'dotnet test'), ('.csproj', 'dotnet test'),
               ('pyproject.toml', 'python -m pytest -q'), ('pom.xml', 'mvn -q test'))


def _mark(root):
    """(file, HEAD). The file remembers what has been checked: the commit, and time and size of the files that differed from
    it. It is in the git directory, so it never shows up in the project."""
    name = 'rev-parse', '--git-path', 'lean-code-checked'
    path, *head = (git(root, *name, 'HEAD') or git(root, *name)).splitlines()
    return os.path.join(root, path), head[0] if head else EMPTY_TREE


def _stamps(root, paths):
    """{path: [time, size]}, None for a deleted file"""
    out = {}
    for p in paths:
        try:
            st = os.stat(os.path.join(root, p))
            out[p] = [st.st_mtime_ns, st.st_size]
        except OSError:
            out[p] = None
    return out


def _changed_since(root, mark, head, dirty):
    """({path: stamp} of the files that changed since the last check, commit to compare them with)"""
    try:
        with open(mark, encoding='utf-8') as f:
            last = json.load(f)
    except (OSError, ValueError):
        last = {'head': head, 'files': {}}
    base = last['head']
    if base != head:   # what the agent has committed itself is checked too, but nothing that was pulled
        me = (git(root, 'config', 'user.email') or '').strip()
        if git(root, 'merge-base', '--is-ancestor', base, head) is not None and \
                set(git(root, 'log', '--format=%ce', f'{base}..{head}').split()) <= {me}:
            names = zsplit(git(root, 'diff', '--name-only', '-z', '--no-renames', base, head))
            dirty = dirty + [p for p in names if not _skipped(p)]
        else:
            base = head
    stamps = _stamps(root, sorted(set(dirty)))
    return {p: s for p, s in stamps.items() if last['files'].get(p, 0) != s}, base


def _failures(out):
    """The lines of a test run that name a failure, plus the file:line next to them."""
    lines = [x.strip()[:200] for x in _ANSI.sub('', out).splitlines() if x.strip()]
    bad = [bool(_FAIL.search(x)) and not _FINE.search(x) for x in lines]
    keep = [x for i, x in enumerate(lines)
            if bad[i] or (_PLACE.search(x) and not _FINE.search(x) and any(bad[max(0, i - 3):i + 4]))]
    return list(dict.fromkeys(keep)) or lines[-HOOK_LINES:]


def _run(root, command):
    """(exit code, end of the output) of a shell command; the code is None if it was stopped after TEST_SECONDS."""
    env = {k: v for k, v in os.environ.items() if k.lower() != 'nodefaultcurrentdirectoryinexepath'}   # set above for git
    env.update(CI='1', NO_COLOR='1')   # CI: test runners must not wait for changes
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))   # so that `finally` also runs when the hook is stopped
    with tempfile.TemporaryFile() as f:   # not a pipe: it would stay open as long as any child process lives
        p = subprocess.Popen(command, shell=True, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=f,
                             stderr=subprocess.STDOUT, start_new_session=True)
        try:
            code = p.wait(TEST_SECONDS)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            if p.poll() is None:
                if os.name == 'nt':
                    subprocess.run(['taskkill', '/T', '/F', '/PID', str(p.pid)], capture_output=True)
                else:
                    os.killpg(p.pid, signal.SIGKILL)
                p.wait()
        f.seek(0)
        return code, f.read()[-MAX_BYTES:].decode('utf-8', 'replace')


def _usual_test(root, changed):
    """A suggestion for the agent, None without tests; it runs only after the user has approved it."""
    if not any(is_test(p) and ex.family(p) for p in [*changed, *zsplit(git(root, 'ls-files', '-z'))]):
        return None
    files = os.listdir(root)
    package = read_text(os.path.join(root, 'package.json'))[1] if 'package.json' in files else None
    if re.search(r'"scripts"\s*:\s*\{[^}]*"test"\s*:(?!.*no test specified)', package or ''):
        return 'npm test'
    return next((command for end, command in _USUAL_TEST if any(f.endswith(end) for f in files)), '<test command>')


def _test(db, root, command):
    """(words for the user, failure lines)"""
    if not command or meta(db, 'slow') == command:
        return 'tests off' + (f' (over {TEST_SECONDS} s)' if command else ''), []
    t0 = time.time()
    code, out = _run(root, command)
    if code is None:
        set_meta(db, slow=command)   # do not make the user wait again; another command starts a new try
        return f'tests stopped after {TEST_SECONDS} s and now off', []
    if code:
        return 'TESTS FAIL', _failures(out) or [f'exit code {code}']
    return f'tests passed ({time.time() - t0:.0f} s)', []


def _inspect(db, root, changed, base, command):
    """({kind: lines}, one line for the user)"""
    # shortcut: no first index of a very large repository inside a hook; `lean.py index` once enables it
    if len(changed) > MASS_CHANGE or meta(db, 'head') is None and len(zsplit(git(root, 'ls-files', '-z'))) > MAX_FILES:
        copies = dead = None
    else:
        copies = [x for x in duplicates(db, root, _checkable(root, changed), base) if _worth_a_turn(x)]
        dead = unused(db, root, changed, base)
    ran, failed = _test(db, root, command)
    stat = [x.split('\t', 2) for x in zsplit(git(root, 'diff', '--numstat', '-z', '--no-renames', base))]
    stat = {p: (plus, minus) for plus, minus, p in stat}
    code = [p for p in changed if ex.family(p)]
    size = [stat.get(p) or ((read_text(os.path.join(root, p))[1] or '').count('\n'), 0) for p in code
            if p in stat or os.path.isfile(os.path.join(root, p))]
    plus, minus = (sum(int(x[i]) for x in size if x[i] != '-') for i in (0, 1))
    line = f'lean-code: files {len(code)}, +{plus} -{minus} | {ran}'
    if copies is not None:
        line += f' | copies {len(copies)} | unused {len(dead)}'
    usual = None if command else _usual_test(root, changed)
    setup = [f'git config lean-code.test "{usual}"'] if usual else []
    return {'TEST': failed, 'COPY': copies or [], 'UNUSED': dead or [], 'SETUP': setup}, line


def _key(kind, line):
    """What makes a finding the same one next time: not its numbers and not absolute paths, e.g. of a temporary folder."""
    return kind + ' ' + re.sub(r'(?<![\w.])(?:[A-Za-z]:)?[\\/][^\s\'"]*|\d+', '#', line)


def _print_rules(root, source):
    """Unless a rules file of the project or the resumed conversation already has them."""
    files = [os.path.join(root, t) for t in ('AGENTS.md', 'CLAUDE.md')]
    if source not in ('resume', 'fork') and not any(
            os.path.isfile(f) and 'lean:rules-start' in (read_text(f)[1] or '') for f in files):
        # JSON, because PowerShell (Codex on Windows) breaks non-ASCII letters in plain text
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart',
                                                 'additionalContext': _rules(SKILL_DIR.replace(os.sep, '/'))}}))


def _check_turn(root, changed, base, again):
    """The agent hears only about new problems, the user gets one line. True if the agent has to go on.
    again: the agent has been sent back in this turn."""
    db = open_db(root)
    # a hook runs without a permission prompt: only a command that the user has approved for .git/config runs, never
    # something that came with the repository
    command = (git(root, 'config', '--local', '--get', 'lean-code.test') or '').strip()
    state = hashlib.blake2b(repr((changed, command)).encode(), digest_size=8).hexdigest()
    if state != meta(db, 'state'):
        found, line = _inspect(db, root, sorted(changed), base, command)
        keys = {_key(k, x) for k, xs in found.items() for x in xs}
        told = {x for x in json.loads(meta(db, 'told') or '[]') if x in keys or not x.startswith('TEST ')}
        new = {k: [x for x in xs if _key(k, x) not in told][:HOOK_LINES] for k, xs in found.items()}
        rounds = int(meta(db, 'rounds') or 0) + 1 if again else 0
        send = any(new.values()) and rounds < HOOK_ROUNDS
        if send:
            told |= {_key(k, x) for k, xs in new.items() for x in xs}
        set_meta(db, state=state, line=line, rounds=rounds, told=json.dumps(sorted(told)))
        if send:
            text = ['lean-code checked your change.']
            for kind, xs in new.items():
                text += [HOOK_ADVICE[kind], *xs] if xs else []
            print(json.dumps({'decision': 'block', 'reason': '\n'.join(text)}))
            return True
    print(json.dumps({'systemMessage': meta(db, 'line')}))
    set_meta(db, rounds=0)
    return False


def cmd_hook(a):
    """Hook of Claude Code and Codex. SessionStart prints the rules, Stop checks what changed since the last check."""
    event = json.load(sys.stdin.buffer)   # always UTF-8, unlike sys.stdin on Windows
    root, source = find_root(a.root or event.get('cwd') or os.getcwd()), event.get('source')
    start = event.get('hook_event_name') == 'SessionStart'
    if start:
        _print_rules(root, source)
    dirty = _dirty(root)
    if dirty is None or source == 'compact':   # no git; or in the middle of a turn, which has not been checked yet
        return 0
    mark, head = _mark(root)
    if not start:
        changed, base = _changed_since(root, mark, head, dirty)
        if any(map(ex.family, changed)) and _check_turn(root, changed, base, event.get('stop_hook_active')):
            return 0
    with open(mark, 'w', encoding='utf-8') as f:
        json.dump({'head': head, 'files': _stamps(root, dirty)}, f)
    return 0


# ---------------------------------------------------------------- install

_RULES = re.compile(r'<!-- lean:rules-start.*?-->\n(.*?)<!-- lean:rules-end -->', re.S)
LINK_DEST = {
    'claude': ('.claude/skills', '~/.claude/skills'),
    'codex': ('.agents/skills', '~/.codex/skills'),
    'antigravity': ('.agents/skills', None),
}


def _place(src, dest, copy):
    src, dest = os.path.normpath(src), os.path.normpath(dest)  # mklink rejects forward slashes
    if os.path.lexists(dest):
        if os.path.realpath(dest) == os.path.realpath(src):
            return f'{dest}: already linked'
        is_link = os.path.realpath(dest) != os.path.join(os.path.realpath(os.path.dirname(dest)), os.path.basename(dest))
        if not copy or is_link or not os.path.isfile(os.path.join(dest, 'scripts', 'lean.py')):
            return f'{dest}: exists, left unchanged (--copy refreshes an earlier copy)'
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if not copy:
        try:
            os.symlink(src, dest, target_is_directory=True)
            return f'{dest}: symlink'
        except OSError:
            if os.name == 'nt' and subprocess.run(['cmd', '/c', 'mklink', '/J', dest, src],
                                                  capture_output=True).returncode == 0:
                return f'{dest}: junction'
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns('__pycache__'), dirs_exist_ok=True)
    return f'{dest}: copied (re-run with --copy after updating the skill)'


def _rules(skill_dir):
    """The rules block of SKILL.md for an agent that finds the skill in skill_dir; None drops the search command."""
    with open(os.path.join(SKILL_DIR, 'SKILL.md'), encoding='utf-8') as f:
        lines = _RULES.search(f.read()).group(1).strip().splitlines()
    if skill_dir is None:
        lines = [x for x in lines if '<skill_dir>' not in x]
    text = '\n'.join(lines).replace('<skill_dir>', skill_dir or '')
    if os.name != 'nt':
        text = text.replace('`python ', '`python3 ')
    return f'<!-- lean:rules-start -->\n## Lean code\n{text}\n<!-- lean:rules-end -->\n'


def _installed_at(root, user):
    """Path of the skill without anything personal: a rules file is usually shared."""
    for project_dir, user_dir in LINK_DEST.values():
        place = user_dir if user else project_dir
        if place and os.path.isfile(os.path.join(root, os.path.expanduser(place), 'lean-code', 'scripts', 'lean.py')):
            return place.replace('~', '$HOME') + '/lean-code'
    return None


def cmd_install(a):
    root = a.root or find_root(os.getcwd())
    for tool in a.link or ():
        proj, user = LINK_DEST[tool]
        base = os.path.expanduser(user) if a.user else os.path.join(root, proj)
        if a.user and not user:
            print(f'{tool}: no known user-level path, use project level')
            continue
        print(_place(SKILL_DIR, os.path.join(base, 'lean-code'), a.copy))
    block = _rules(_installed_at(root, a.user))
    if a.user and not a.target:
        targets = []  # user-level install: do not touch the current project's rules files
    else:
        targets = a.target or [t for t in ('AGENTS.md', 'CLAUDE.md') if os.path.exists(os.path.join(root, t))] \
            or ['AGENTS.md', 'CLAUDE.md']
    for t in targets:
        path = os.path.join(root, t)
        old = ''
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                old = f.read()
        if _RULES.search(old):
            new = _RULES.sub(lambda _: block.rstrip('\n'), old, count=1)
        else:
            new = old + ('\n' if old and not old.endswith('\n') else '') + ('\n' if old else '') + block
        if new != old:
            with open(path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(new)
        print(f'rules: {t} {"updated" if new != old else "up to date"}')
    print(f"tools: ctags={'yes' if ex.ctags_path() else 'no (regex fallback)'}")
    return 0


# ---------------------------------------------------------------- main

def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog='lean.py', description='lean-code: find code that already exists, check your changes',
                                 epilog='example: lean.py find "parse date" "format money"')
    ap.add_argument('--root', help='project root (default: git top level or cwd)')
    ap.add_argument('--version', action='version', version=VERSION)
    sub = ap.add_subparsers(dest='cmd', metavar='command')
    p = sub.add_parser('install', help='write rules into AGENTS.md/CLAUDE.md, optionally link the skill')
    p.add_argument('--target', action='append', help='rules file (repeatable); default: existing AGENTS.md/CLAUDE.md')
    p.add_argument('--link', nargs='+', choices=sorted(LINK_DEST), help='place the skill folder for these tools')
    p.add_argument('--user', action='store_true', help='with --link: user-level skill folder')
    p.add_argument('--copy', action='store_true', help='with --link: copy instead of symlink')
    sub.add_parser('index', help='update the symbol index incrementally')
    p = sub.add_parser('find', help='search existing symbols; one argument per need')
    p.add_argument('queries', nargs='+')
    p = sub.add_parser('check', help='report copied code and functions without a use in changed files')
    p.add_argument('files', nargs='*', help='default: files changed in git')
    sub.add_parser('hook', help='for SessionStart (prints the rules) and Stop (checks the change); reads the event on stdin')
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 2
    if a.root:
        a.root = os.path.abspath(a.root)
    try:
        return {'install': cmd_install, 'index': cmd_index, 'find': cmd_find, 'check': cmd_check, 'hook': cmd_hook}[a.cmd](a) or 0
    finally:
        while _open_dbs:
            _open_dbs.pop().close()


if __name__ == '__main__':
    sys.exit(main())
