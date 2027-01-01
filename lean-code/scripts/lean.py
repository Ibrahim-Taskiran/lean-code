#!/usr/bin/env python3
"""lean-code CLI: install | index | check | hook.

Output is bounded and terse on purpose: it is read by coding agents and every line costs tokens.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from functools import lru_cache
from itertools import islice

sys.dont_write_bytecode = True   # no __pycache__ in a project's copy of the skill
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract as ex  # noqa: E402

os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'  # Windows: do not run a git.exe planted in the project
os.environ['GIT_OPTIONAL_LOCKS'] = '0'   # a look at the changes must not get in the way of a commit

VERSION = '1.1.1'
SCHEMA = '6'
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_BYTES = 1_000_000
SKIP_DIRS = {'node_modules', '.venv', 'venv', 'build', 'dist', '.git', 'target', 'bin', 'obj', '.lean-code',
             '__pycache__', '.idea', '.vs', '.vscode', 'Library', 'Temp', '.godot', 'vendor', '.next', 'coverage', 'htmlcov',
             'playwright-report'}
CHECK_TOTAL = 25
MAX_FILES = 5000               # the guard does not index a larger project, no command walks a larger folder without git
HOOK_ROUNDS = 3                # the guard sends the agent back at most this often per turn
HOOK_ADVICE = {
    'TEST': 'The project\'s tests fail. Fix what your change broke; if it failed before, say so and finish:',
    'COPY': 'The project already has this code. If both do the same job, reuse it and delete yours; else leave it:',
    'UNUSED': 'Your change removed the last use of this. Delete it, unless code outside this repository calls it:',
    'SETUP': 'I can run the tests after each change, but no command is set. Run this once, with the command that runs all '
             'tests of this project. The user approves or declines it. If it does not work, show it to the user and finish:',
    'SLOW': 'The tests take too long, so I leave them off. This command runs only those that belong to the changed files. '
            'Run it once, with the options that the tests of this project need. The user approves or declines it. If it does '
            'not work, show it to the user and finish:',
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
CREATE TABLE IF NOT EXISTS symbols (path TEXT, line INT, kind TEXT, name TEXT);
CREATE TABLE IF NOT EXISTS fp (mode INT, hash INT, path TEXT, pos INT, line INT, eline INT);
CREATE TABLE IF NOT EXISTS bodies (hash INT, path TEXT, line INT, eline INT, name TEXT, kind TEXT);
CREATE INDEX IF NOT EXISTS ix_body ON bodies(hash);
CREATE INDEX IF NOT EXISTS ix_body_path ON bodies(path);
CREATE INDEX IF NOT EXISTS ix_sym_path ON symbols(path);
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


@lru_cache(maxsize=None)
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
    stop = time.time() + 20
    while True:
        db = sqlite3.connect(os.path.join(d, 'index.db'), timeout=20, isolation_level=None)
        _open_dbs.append(db)
        try:
            db.execute('PRAGMA journal_mode=WAL')
            tables = [n for (n,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
            if 'meta' not in tables or meta(db, 'schema') != SCHEMA:   # new, or written by another version: start over
                db.executescript('BEGIN IMMEDIATE;' + ''.join(f'DROP TABLE IF EXISTS {n};' for n in tables) + DDL
                                 + f"INSERT OR REPLACE INTO meta VALUES ('schema', '{SCHEMA}'); COMMIT;")
            return db
        except sqlite3.DatabaseError as e:
            if _damaged(e):
                drop_index(root)
            elif 'locked' in str(e) and time.time() < stop:
                time.sleep(0.25)   # another process creates the index right now
            else:
                raise


def _damaged(e):
    return isinstance(e, sqlite3.DatabaseError) and not isinstance(e, sqlite3.OperationalError)


def drop_index(root):
    """The index is only a cache: the next open_db starts a new one."""
    while _open_dbs:
        _open_dbs.pop().close()
    for end in ('', '-wal', '-shm'):
        path = os.path.join(root, '.lean-code', 'index.db' + end)
        if os.path.exists(path):
            os.remove(path)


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
            db.execute('DELETE FROM symbols WHERE path=?', (p,))
            db.execute('DELETE FROM fp WHERE path=?', (p,))
            db.execute('DELETE FROM bodies WHERE path=?', (p,))
            db.execute('DELETE FROM files WHERE path=?', (p,))
        for p, (st, h, text) in changed.items():
            db.execute('INSERT INTO files VALUES (?,?,?,?)', (p, st.st_mtime_ns, st.st_size, h))
            db.executemany('INSERT INTO symbols VALUES (?,?,?,?)', [(p, *s) for s in syms.get(p, ())])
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

    out, done = [], []   # done: (other path or '*', start, end) of reported blocks, in this file's token positions
    exact, struct, la = streams[path]
    for mode, A in enumerate((exact, struct)):
        minlen, label = (EXACT_MIN, 'exact') if mode == 0 else (STRUCT_MIN, 'structural')
        fps = ex.winnow(A, la, K, W)
        # {hash: places}, at most 4 per file: a data table repeats the same hash in every row. {hash: {file: number}}
        occ, count, hashes = {}, {}, list({f[0] for f in fps})
        for i in range(0, len(hashes), 500):
            chunk = hashes[i:i + 500]
            q = f"SELECT hash, path, pos FROM fp WHERE mode=? AND hash IN ({','.join('?' * len(chunk))})"
            for h, p2, pos2 in db.execute(q, [mode, *chunk]):
                if not is_test(p2):
                    n = count.setdefault(h, Counter())
                    n[p2] += 1
                    if n[p2] <= 4:
                        occ.setdefault(h, []).append((p2, pos2))
        live = done[:]   # what needs no second look, without the blocks that end before pos
        for h, pos, _, _ in fps:
            others = [o for o in occ.get(h, ()) if o[0] != path or abs(o[1] - pos) >= K]
            if not others:
                continue
            live = [r for r in live if r[2] > pos]
            nfiles = len(count[h]) + (path not in count[h])
            hot = nfiles >= PATTERN_FILES
            for p2, pos2 in others[:1] if hot else others[:3]:
                if any(r[0] in (p2, '*') and r[1] <= pos for r in live):
                    continue
                B, lb = stream(p2)[mode], stream(p2)[2]
                if B[pos2:pos2 + K] != A[pos:pos + K]:
                    continue   # stale index row or hash collision
                i, j, n = _extend(A, B, pos, pos2)
                overlap = p2 == path and i < j + n and j < i + n   # periodic code, e.g. table rows
                ok = not overlap and n >= (STRUCT_MIN if hot else minlen) and _mostly_new(changed, la[i], la[i + n - 1]) \
                    and struct[i:i + n].count('ID') >= NAME_SHARE * n
                found = [('*' if hot else p2, i, i + n)] + [(p2, j, j + n)] * (p2 == path)
                live += found
                if not ok:
                    continue
                done += found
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
        # agents pass paths relative to the cwd or to the root, and git names the root without symbolic links
        paths = [rel(os.path.realpath(root), os.path.realpath(f if os.path.exists(f) else os.path.join(root, f))) for f in a.files]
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
               ('uv.lock', 'uv run python -m pytest -q'), ('pyproject.toml', 'python -m pytest -q'), ('pom.xml', 'mvn -q test'))
_RELATED_TESTS = (('"vitest"', 'npx vitest related --run {files}'), ('"jest"', 'npx jest --findRelatedTests --passWithNoTests {files}'))
# what test runners print when they succeed without a test, and what they print about tests that ran
_NO_TESTS = re.compile(r'^(?:\S )?\s*(?:No tests? (?:files )?found|running 0 tests|Ran 0 tests|tests 0$|0 passing)', re.M)
_TESTS_RAN = re.compile(r'\b[1-9]\d* (?:tests?|passed|passing)\b|\btests [1-9]')
_SHELL = re.compile(r'[\x00-\x1f"\'`%&|;<>!^*?]|\$\(')   # a file name with one of these could run as a command
_NO_RULES = {'Explore', 'Plan', 'claude-code-guide', 'fork'}   # subagents that write no code or know the conversation


def _memory(root, session, start):
    """(file, HEAD, what the guard remembers). One file per session, in the git directory, so it never shows up in the project
    and does not depend on the index. head, files, time: what has been checked and when, as a commit and as time and size of
    the files that differed from it. told, late, slow, state, line, rounds: see _check_turn and _test."""
    name = 'rev-parse', '--git-path', 'lean-code'
    folder, *head = (git(root, *name, 'HEAD') or git(root, *name)).splitlines()
    folder, head = os.path.join(root, folder), head[0] if head else EMPTY_TREE
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, re.sub(r'\W', '', str(session))[:60] + '.json')
    if start:   # a new session knows what the last one has said
        old = sorted((e.stat().st_mtime, e.path) for e in os.scandir(folder))
        last = _load(old[-1][1]) if old else {}
        for _, p in old[:-20]:
            os.remove(p)
        return path, head, {k: last[k] for k in ('told', 'late', 'slow') if k in last}
    # No SessionStart here: `git init` came later, or the plugin is new. A project that was born today is new work.
    times = (git(root, 'log', '-100', '--format=%ct') or '').split()
    young = len(times) < 100 and times and time.time() - int(times[-1]) < 86400
    return path, head, _load(path) or {'head': EMPTY_TREE if young else head, 'files': {}}


def _load(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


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


def _changed_since(root, last, head, dirty):
    """({path: stamp} of the files that changed since the last check, commit to compare them with)"""
    base, paths = head, set(dirty) | set(last['files'])   # also a new file that is gone and a change that was taken back
    if last['head'] != head:   # go back over the agent's own commits, up to one that was checked, was pulled or is older
        me = (git(root, 'config', 'user.email') or '').strip()
        for x in (git(root, 'log', '--first-parent', '-1000', '--format=%H %ct %ce', head) or '').splitlines():
            base, seconds, email = x.split(' ', 2)
            if base == last['head'] or email != me or int(seconds) < last.get('time', 0):
                break
        else:
            base = EMPTY_TREE
        authors = git(root, 'log', '--format=%ce', head if base == EMPTY_TREE else f'{base}..{head}') or ''
        if set(authors.splitlines()) <= {me}:
            paths |= {p for p in zsplit(git(root, 'diff', '--name-only', '-z', '--no-renames', base, head)) if not _skipped(p)}
        else:
            base = head   # the work of others was merged in between
    return {p: s for p, s in _stamps(root, sorted(paths)).items() if last['files'].get(p, 0) != s}, base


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
    try:
        script = json.loads(read_text(os.path.join(root, 'package.json'))[1])['scripts']['test']
    except (OSError, ValueError, KeyError, TypeError):
        script = 'no test specified'
    if 'no test specified' not in script:
        return 'npm test'
    return next((command for end, command in _USUAL_TEST if any(f.endswith(end) for f in files)), '<test command>')


def _related_test(root):
    """A command for the tests that belong to the changed files, None if the test runner cannot find them."""
    try:
        text = read_text(os.path.join(root, 'package.json'))[1] or ''
    except OSError:
        return None
    return next((command for name, command in _RELATED_TESTS if name in text), None)


def _test(root, command, changed, memory):
    """(words for the user, failure lines or None if the tests take too long)"""
    tests = 'tests'
    if '{files}' in command:
        tests, paths = 'related tests', [p for p in changed if os.path.isfile(os.path.join(root, p))]
        if not paths:
            return 'no related tests', []
        # absolute, because the command can change the folder
        names = [os.path.join(root, p).replace('\\', '/') for p in paths]
        names = ' '.join(f'"{x}"' if os.name == 'nt' else shlex.quote(x) for x in names)
        command = re.sub(r'(["\']?)\{files\}\1', lambda _: names, command)
        if any(map(_SHELL.search, paths)) or len(command) > 8000:   # cmd.exe takes 8191 characters
            return 'tests not run, too many files or a special character in a file name', []
    if memory.get('slow') == command:
        return f'{tests} off, they take over {TEST_SECONDS} s', None
    t0 = time.time()
    code, out = _run(root, command)
    if code is None:
        if memory.get('late') != command:   # it may have had to build everything first; the next run goes on from there
            memory['late'] = command
            return f'{tests} stopped after {TEST_SECONDS} s, one more try after the next change', []
        memory['slow'] = command   # do not make the user wait again; another command or other files start a new try
        return f'{tests} stopped after {TEST_SECONDS} s and now off', None
    memory.pop('late', None)
    if code:
        return 'TESTS FAIL', _failures(out) or [f'exit code {code}']
    out = _ANSI.sub('', out)
    if _NO_TESTS.search(out) and not _TESTS_RAN.search(out):
        return 'no tests ran' if tests == 'tests' else 'no related tests', []
    return f'{tests} passed ({time.time() - t0:.0f} s)', []


def _count(found, one, many):
    return f'{len(found) or "no"} {one if len(found) == 1 else many}'


def _inspect(root, changed, base, config, memory):
    """({kind: lines}, one line for the user)"""
    command, usual, failed = config.get('lean-code.test'), None, []
    if command:   # before the rest, so that no trouble with the index hides the result
        ran, failed = _test(root, command, changed, memory)
    else:
        usual = _usual_test(root, changed)
        ran = 'no test command' if usual else 'no tests'
    stat = [x.split('\t', 2) for x in zsplit(git(root, 'diff', '--numstat', '-z', '--no-renames', base))]
    stat = {p: (plus, minus) for plus, minus, p in stat}
    old = set(zsplit(git(root, 'ls-tree', '-rz', '--name-only', base)))   # in the commit, and without a difference: +0 -0
    code = [p for p in changed if ex.family(p)]
    size = [stat.get(p) or (0 if p in old else (read_text(os.path.join(root, p))[1] or '').count('\n'), 0) for p in code
            if p in stat or os.path.isfile(os.path.join(root, p))]
    plus, minus = (sum(int(x[i]) for x in size if x[i] != '-') for i in (0, 1))
    line = f'lean-code: {_count(code, "file", "files")}, +{plus} -{minus} | {ran}'
    ask = usual and 'lean-code.asked' not in config
    related = _related_test(root) if failed is None and '{files}' not in command else None
    found = {'TEST': failed or [], 'COPY': [], 'UNUSED': [], 'SETUP': [f'git config lean-code.test "{usual}"'] if ask else [],
             'SLOW': [f'git config lean-code.test "{related}"'] if related else []}
    try:
        db = open_db(root)
        # shortcut: no first index of a very large repository inside a hook; `lean.py index` once enables it
        if len(changed) <= MASS_CHANGE and (meta(db, 'head') is not None or len(zsplit(git(root, 'ls-files', '-z'))) <= MAX_FILES):
            found['COPY'] = [x for x in duplicates(db, root, _checkable(root, changed), base) if _worth_a_turn(x)]
            found['UNUSED'] = unused(db, root, changed, base)
            line += f' | {_count(found["COPY"], "copy", "copies")} | {_count(found["UNUSED"], "unused function", "unused functions")}'
    except (OSError, sqlite3.Error) as e:
        if _damaged(e):
            drop_index(root)
        line += f' | copies not checked: {e}'
    return found, line


def _key(root, kind, line):
    """What makes a finding the same one next time: not line numbers, times, addresses or absolute paths, e.g. of a temporary
    folder. For a copied block also its text, because two files can share more than one."""
    block = re.match(r'DUP\s+(.+?):(\d+)-(\d+) ≈ ', line)
    line = re.sub(r'(?<![\w.])(?:[A-Za-z]:)?[\\/][^\s\'"]*', '#', line)
    line = re.sub(r'(?<!\w)(?:0x[0-9a-f]+|\d[\d.,:]*(?:ms|s|m)?)(?!\w)', '#', line)
    if block:
        text = read_text(os.path.join(root, block[1]))[1].split('\n')[int(block[2]):int(block[3]) - 1]   # without the lines at its ends
        line += ' ' + hashlib.blake2b(''.join(''.join(text).split()).encode(), digest_size=8).hexdigest()
    return f'{kind} {line}'


def _session_rules(root, event, source=None):
    """Output with the rules, unless a rules file of the project or the resumed conversation already has them."""
    files = [os.path.join(root, t) for t in ('AGENTS.md', 'CLAUDE.md')]
    if source in ('resume', 'fork') or any(os.path.isfile(f) and 'lean:rules-start' in (read_text(f)[1] or '') for f in files):
        return None
    return {'hookSpecificOutput': {'hookEventName': event, 'additionalContext': _rules()}}


def _check_turn(root, changed, base, memory, again):
    """(output of the hook, True if the agent has to go on). The agent hears only about new problems, the user gets one line.
    again: the agent has been sent back in this turn."""
    # a hook runs without a permission prompt: only a command that the user has approved for .git/config runs, never
    # something that came with the repository
    config = dict(x.split('\n', 1) for x in zsplit(git(root, 'config', '--local', '-z', '--get-regexp', r'^lean-code\.')) if '\n' in x)
    state = hashlib.blake2b(repr((changed, config.get('lean-code.test'))).encode(), digest_size=8).hexdigest()
    if state != memory.get('state') or 'TESTS FAIL' in memory['line']:   # a test can fail at random: look again before saying so
        found, line = _inspect(root, sorted(changed), base, config, memory)
        keys = {_key(root, k, x) for k, xs in found.items() for x in xs}
        told = {x for x in memory.get('told', ()) if x in keys or not x.startswith('TEST ')}
        new = {k: [x for x in xs if _key(root, k, x) not in told][:HOOK_LINES] for k, xs in found.items()}
        rounds = memory.get('rounds', 0) + 1 if again else 0
        send = any(new.values()) and rounds < HOOK_ROUNDS
        if send:
            told |= {_key(root, k, x) for k, xs in new.items() for x in xs}
            if new['SETUP']:   # once per project, whatever the answer is
                git(root, 'config', 'lean-code.asked', 'true')
        memory.update(state=state, line=line, rounds=rounds, told=sorted(told))
        if send:
            text = ['lean-code checked your change.']
            for kind, xs in new.items():
                text += [HOOK_ADVICE[kind], *xs] if xs else []
            return {'decision': 'block', 'reason': '\n'.join(text)}, True
    memory['rounds'] = 0
    return {'systemMessage': memory['line']}, False


def _comes_back(root, event, memory):
    """True if the agent only waits for its own test run or a subagent: it wakes up later, and two test runs at the same time
    disturb each other. Antigravity does not say what still runs. A command that never ends holds up only every second check."""
    tasks = event.get('background_tasks') or ()
    test = (git(root, 'config', '--local', 'lean-code.test') or '').split('{files}')[0].strip()
    busy = event.get('fullyIdle') is False or any(test and test in t.get('command', '') for t in tasks)
    memory['waited'] = busy and not memory.get('waited')
    return memory['waited'] or any(t.get('type') == 'subagent' for t in tasks)


def _guard(root, event, start):
    """Output of the hook or None. Remembers what has been checked."""
    dirty = _dirty(root)
    if dirty is None or event.get('source') == 'compact':   # no git; or in the middle of a turn, which has not been checked yet
        return None
    path, head, memory = _memory(root, event.get('session_id'), start)
    out, go_on = None, not start and _comes_back(root, event, memory)
    if not start and not go_on:
        changed, base = _changed_since(root, memory, head, dirty)
        if any(map(ex.family, changed)):
            out, go_on = _check_turn(root, changed, base, memory, event.get('stop_hook_active'))
    if not go_on:
        memory.update(head=head, files=_stamps(root, dirty), time=int(time.time()))
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(memory, f)
    return out


def _for_antigravity(out):
    """The output in the form of Antigravity. It has none for a line that only the user sees."""
    if 'hookSpecificOutput' in out:
        return {'injectSteps': [{'systemMessage': {'systemMessage': out['hookSpecificOutput']['additionalContext']}}]}
    return {'decision': 'continue', 'reason': out['reason']} if 'reason' in out else {}


def cmd_hook(a):
    """Hook of Claude Code, Codex and Antigravity. SessionStart and SubagentStart print the rules, Stop checks what changed since
    the last check."""
    event = json.load(sys.stdin.buffer)   # always UTF-8, unlike sys.stdin on Windows
    antigravity, check = 'hookEventName' in event, True
    if antigravity:
        # A subagent ends inside the turn of its parent, which is checked as a whole. Nobody waits after an error or a cancel.
        check = event['conversationId'] == event.get('rootConversationId', event['conversationId']) \
            and event.get('terminationReason', 'NO_TOOL_CALL') == 'NO_TOOL_CALL'
        event.update(hook_event_name=event['hookEventName'], session_id=event['conversationId'],
                     stop_hook_active=event.get('continuationActive'))
    root, name = find_root(a.root or event.get('cwd') or os.getcwd()), event.get('hook_event_name')
    if name == 'SubagentStart':   # its work is checked at the end of the turn, together with the rest
        out, check = None if event.get('agent_type') in _NO_RULES else _session_rules(root, name), False
    else:
        out = _session_rules(root, name, event.get('source')) if name == 'SessionStart' else None
    try:
        out = check and _guard(root, event, name == 'SessionStart') or out
    except Exception as e:   # trouble in the guard must not get in the way of the work, but the user has to know
        out = out or {'systemMessage': f'lean-code: this change was not checked. {type(e).__name__}: {e}'}
    if antigravity:
        out = _for_antigravity(out or {})
    if out is not None:
        print(json.dumps(out))   # JSON, because PowerShell (Codex on Windows) breaks non-ASCII letters in plain text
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


def _rules():
    """The rules block of SKILL.md."""
    with open(os.path.join(SKILL_DIR, 'SKILL.md'), encoding='utf-8') as f:
        return f'<!-- lean:rules-start -->\n## Lean code\n{_RULES.search(f.read()).group(1)}<!-- lean:rules-end -->\n'


def cmd_install(a):
    root = a.root or find_root(os.getcwd())
    for tool in a.link or ():
        proj, user = LINK_DEST[tool]
        base = os.path.expanduser(user) if a.user else os.path.join(root, proj)
        if a.user and not user:
            print(f'{tool}: no known user-level path, use project level')
            continue
        print(_place(SKILL_DIR, os.path.join(base, 'lean-code'), a.copy))
    block = _rules()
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
    ap = argparse.ArgumentParser(prog='lean.py', description='lean-code: check your changes for copied and unused code')
    ap.add_argument('--root', help='project root (default: git top level or cwd)')
    ap.add_argument('--version', action='version', version=VERSION)
    sub = ap.add_subparsers(dest='cmd', metavar='command')
    p = sub.add_parser('install', help='write rules into AGENTS.md/CLAUDE.md, optionally link the skill')
    p.add_argument('--target', action='append', help='rules file (repeatable); default: existing AGENTS.md/CLAUDE.md')
    p.add_argument('--link', nargs='+', choices=sorted(LINK_DEST), help='place the skill folder for these tools')
    p.add_argument('--user', action='store_true', help='with --link: user-level skill folder')
    p.add_argument('--copy', action='store_true', help='with --link: copy instead of symlink')
    sub.add_parser('index', help='update the symbol index incrementally')
    p = sub.add_parser('check', help='report copied code and functions without a use in changed files')
    p.add_argument('files', nargs='*', help='default: files changed in git')
    sub.add_parser('hook', help='for SessionStart and SubagentStart (prints the rules) and Stop (checks the change); '
                                'reads the event on stdin')
    a = ap.parse_args(argv)
    if not a.cmd:
        ap.print_help()
        return 2
    if a.root:
        a.root = os.path.abspath(a.root)
    try:
        return {'install': cmd_install, 'index': cmd_index, 'check': cmd_check, 'hook': cmd_hook}[a.cmd](a) or 0
    except (OSError, sqlite3.Error) as e:   # sys.exit prints one line instead of a traceback
        if not _damaged(e):
            return f'lean-code: {e}'
        drop_index(find_root(a.root or os.getcwd()))
        return f'lean-code: the index was damaged ({e}) and has been deleted. Run the command again.'
    finally:
        while _open_dbs:
            _open_dbs.pop().close()


if __name__ == '__main__':
    sys.exit(main())
