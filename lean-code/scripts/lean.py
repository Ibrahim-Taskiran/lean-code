#!/usr/bin/env python3
"""lean-code CLI: install | index | find | check | impact.

Output is bounded and terse on purpose: it is read by coding agents and every line costs tokens.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract as ex  # noqa: E402

os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'  # Windows: do not run a git.exe planted in the project

VERSION = '0.2.0'
SCHEMA = '3'
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_BYTES = 1_000_000
SKIP_DIRS = {'node_modules', '.venv', 'venv', 'build', 'dist', '.git', 'target', 'bin', 'obj', '.lean-code',
             '__pycache__', '.idea', '.vs', '.vscode', 'Library', 'Temp', '.godot', 'vendor', '.next', 'coverage'}
FIND_PER_GROUP, FIND_TOTAL, CHECK_TOTAL = 8, 25, 25
K = W = 20
# Winnowing catches every copy of K + W - 1 = 39 tokens; the limits are higher because short copies are mostly
# framework boilerplate (measured, see bench/results/offline.md).
EXACT_MIN = 50
STRUCT_MIN = 78                # renamed copies and multi-file patterns
PATTERN_FILES = 5
TYPE_KINDS = {'class', 'struct', 'interface', 'trait', 'enum', 'record', 'object', 'module'}
SIMILAR_RATIO = 0.65           # 2 of 3 name words
COMMON_NAMES = set('main init run start stop setup teardown update render constructor tostring equals hashcode '
                   'dispose close open get set reset clear build create handle execute apply call new default '
                   'configure awake ready process physicsprocess onenable ondisable ondestroy fixedupdate '
                   'lateupdate enter exit test'.split())
_TEST_PATH = re.compile(r'(^|/)(tests?|spec|specs|__tests__)/|(^|/)test_|_test\.|\.(?:test|spec|stories)\.|Tests?\.\w+$')

DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, mtime_ns INT, size INT, hash BLOB);
CREATE TABLE IF NOT EXISTS symbols (id INTEGER PRIMARY KEY, path TEXT, line INT, kind TEXT, name TEXT,
                                    signature TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS tokens (token TEXT, symbol_id INT, w INT);
CREATE TABLE IF NOT EXISTS fp (mode INT, hash INT, path TEXT, pos INT, line INT, eline INT);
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


def is_git(root):
    return git(root, 'rev-parse', '--is-inside-work-tree') is not None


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
    os.makedirs(d, exist_ok=True)
    gi = os.path.join(d, '.gitignore')
    if not os.path.exists(gi):
        with open(gi, 'w') as f:
            f.write('*\n')
    db = sqlite3.connect(os.path.join(d, 'index.db'), timeout=5, isolation_level=None)
    _open_dbs.append(db)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA busy_timeout=5000')
    db.executescript(DDL)
    if meta(db, 'schema') != SCHEMA:
        db.executescript('DELETE FROM files; DELETE FROM symbols; DELETE FROM tokens; DELETE FROM fp; DELETE FROM meta;')
        set_meta(db, schema=SCHEMA)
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

def _lookup(db, term, name_only=False):
    """{symbol_id: weight} for one query token; prefix match for terms of 4+ chars."""
    wcond = ' AND w=2' if name_only else ''
    if len(term) >= 4:
        hi = term[:-1] + chr(ord(term[-1]) + 1)
        rows = db.execute(f'SELECT symbol_id, MAX(w) FROM tokens WHERE token>=? AND token<?{wcond} GROUP BY symbol_id',
                          (term, hi))
    else:
        rows = db.execute(f'SELECT symbol_id, MAX(w) FROM tokens WHERE token=?{wcond} GROUP BY symbol_id', (term,))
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

def _changed_lines(root, path):
    """Set of changed line numbers vs HEAD, or None meaning 'whole file' (untracked / no git / no HEAD)."""
    if git(root, 'cat-file', '-e', f'HEAD:{path}') is None:
        return None
    out = git(root, 'diff', '-U0', '--no-color', '--no-ext-diff', 'HEAD', '--', path)
    if out is None:
        return None
    lines = set()
    for m in re.finditer(r'^@@ -\S+ \+(\d+)(?:,(\d+))? @@', out, re.M):
        s = int(m.group(1))
        lines.update(range(s, s + (int(m.group(2)) if m.group(2) is not None else 1)))
    return lines


def _hits(changed, a, b):
    return changed is None or any(a <= x <= b for x in changed)


def _same_job(a, b, is_type):
    """Do two names (token lists) suggest the same job? The leading verb must agree (create_x / delete_x do not);
    for types also the head noun (XRequest / XResponse do not)."""
    sa, sb = set(a), set(b)
    shared = len(sa & sb)
    return shared >= 2 and shared / max(len(sa), len(sb)) >= SIMILAR_RATIO and \
        (sa == sb or a[0] == b[0] and (not is_type or a[-1] == b[-1]))


def _similar(db, path, new_syms, seen):
    out = []
    for name, line, kind in new_syms:
        nt = ex.ident_tokens(name)
        joined = ''.join(nt)
        if not nt or name.startswith('__') or is_test(path) or joined in COMMON_NAMES:
            continue
        cands = {}
        for t in set(nt):
            cands.update(_lookup(db, t, name_only=True))
        if not cands:
            continue
        ph = ','.join('?' * len(cands))
        nfiles = db.execute('SELECT COUNT(DISTINCT path) FROM symbols WHERE name=?', (name,)).fetchone()[0]
        if nfiles >= PATTERN_FILES:
            continue   # a framework convention (HandleAsync, AddRoute); real copies still show up as DUP / PATTERN
        scored = []
        for p2, l2, n2 in db.execute(f'SELECT path, line, name FROM symbols WHERE id IN ({ph}) AND path != ?',
                                     [*cands, path]):
            if is_test(p2) or ex.is_generated(p2):
                continue
            t2 = ex.ident_tokens(n2)
            same = ''.join(t2) == joined
            if (same and len(joined) >= 5) or _same_job(nt, t2, kind in TYPE_KINDS):
                scored.append((not same, -len(set(nt) & set(t2)), p2, l2, n2))
        for _, _, p2, l2, n2 in sorted(scored)[:2]:
            key = frozenset([(path, name), (p2, n2)])
            if key not in seen:
                seen.add(key)
                out.append(f'SIMILAR  {name} ({path}:{line}) ≈ {n2} ({p2}:{l2})')
    return out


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
                ok = not overlap and n >= (STRUCT_MIN if hot else minlen) and _hits(changed, la[i], la[i + n - 1])
                regions.append(('*' if hot else p2, i, i + n, mode, ok))
                if p2 == path:
                    regions.append((p2, j, j + n, mode, ok))
                if not ok:
                    continue
                if hot:
                    out.append(f'PATTERN  {path}:{la[i]}-{la[i + n - 1]} ≈ {nfiles} files ({n} tokens, {label})')
                else:
                    out.append(f'DUP      {path}:{la[i]}-{la[i + n - 1]} ≈ {p2}:{lb[j]}-{lb[j + n - 1]} '
                               f'({n} tokens, {label})')
    return out


def _lizard(db, root, paths, changed_by_path):
    if importlib.util.find_spec('lizard'):
        cmd = [sys.executable, '-m', 'lizard']
    elif ex.which('lizard'):
        cmd = [ex.which('lizard')]
    else:
        if meta(db, 'noted_lizard') is None:
            set_meta(db, noted_lizard='1')
            return ['note: lizard not found, CCN skipped (pip install lizard)']
        return []
    try:
        # not cwd=root: `python -m` would import the project's own lizard.py, token.py, ...
        r = subprocess.run([*cmd, '-C', '10', '-L', '60', '-a', '5', '-w', *(os.path.join(root, p) for p in paths)], cwd=SKILL_DIR,
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
    except (OSError, subprocess.SubprocessError):
        return ['note: lizard failed, CCN skipped']
    out = []
    rx = re.compile(r'^(.*?):(\d+): warning: (\S+) has (\d+) NLOC, (\d+) CCN, \d+ token, (\d+) PARAM, (\d+) length')
    for m in map(rx.match, r.stdout.splitlines()):
        if not m:
            continue
        p, line, name, ccn, params, length = rel(root, m[1]), int(m[2]), m[3], int(m[5]), int(m[6]), int(m[7])
        if not _hits(changed_by_path.get(p), line, line + length - 1):
            continue
        bad = [f'ccn={ccn} (limit 10)'] * (ccn > 10) + [f'len={length} (limit 60)'] * (length > 60) + \
              [f'params={params} (limit 5)'] * (params > 5)
        out.append(f"CCN      {p}:{line} {name} {' '.join(bad)}")
    return out


def cmd_check(a):
    root = find_root(a.root or os.getcwd())
    db = open_db(root)
    in_git = is_git(root)
    if a.files:
        # agents pass paths relative to the cwd or to the root
        paths = [rel(root, f if os.path.exists(f) else os.path.join(root, f)) for f in a.files]
        for p in paths:
            if p.startswith('../') or not os.path.isfile(os.path.join(root, p)):
                print(f'note: {p} is not a file in this project, skipped')
    elif in_git:
        paths = [e[3:] for e in zsplit(git(root, 'status', '--porcelain', '-z', '--untracked-files=all', '--no-renames'))]
    else:
        print('check: pass the changed files (not a git repo)')
        return 2
    paths = sorted({p for p in paths if ex.family(p) and not p.startswith('../') and not _skipped(p)
                    and os.path.isfile(os.path.join(root, p))})
    if not paths:
        return 0
    before = {p: {n for (n,) in db.execute('SELECT name FROM symbols WHERE path=?', (p,))} for p in paths}
    index(db, root)
    sim, dup, changed_by_path, seen = [], [], {}, set()
    for p in paths:
        _, text = read_text(os.path.join(root, p))
        if text is None or ex.is_generated(p, text):
            continue
        changed = _changed_lines(root, p) if in_git else None
        changed_by_path[p] = changed
        base = git(root, 'show', f'HEAD:{p}') if in_git and changed is not None else None
        new = []
        for name, line, kind in db.execute('SELECT name, line, kind FROM symbols WHERE path=? ORDER BY line', (p,)):
            if in_git:
                is_new = (changed is None or line in changed) and \
                         (base is None or not re.search(r'\b%s\b' % re.escape(name), base))
            else:
                is_new = name not in before[p]
            if is_new:
                new.append((name, line, kind))
        sim += _similar(db, p, new, seen)
        dup += _dups(db, root, p, text, changed)
    out = sim + dup + _lizard(db, root, paths, changed_by_path)
    for line in out[:CHECK_TOTAL]:
        print(line)
    if len(out) > CHECK_TOTAL:
        print(f'... {len(out) - CHECK_TOTAL} more')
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


def cmd_install(a):
    root = a.root or find_root(os.getcwd())
    with open(os.path.join(SKILL_DIR, 'SKILL.md'), encoding='utf-8') as f:
        m = _RULES.search(f.read())
    if not m:
        print('install: rules markers not found in SKILL.md')
        return 1
    block = f'<!-- lean:rules-start -->\n## Lean code\n{m.group(1).strip()}\n<!-- lean:rules-end -->\n'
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
    for tool in a.link or ():
        proj, user = LINK_DEST[tool]
        base = os.path.expanduser(user) if a.user else os.path.join(root, proj)
        if a.user and not user:
            print(f'{tool}: no known user-level path, use project level')
            continue
        print(_place(SKILL_DIR, os.path.join(base, 'lean-code'), a.copy))
    ts = importlib.util.find_spec('tree_sitter') is not None
    lz = importlib.util.find_spec('lizard') is not None or ex.which('lizard') is not None
    print(f"tools: ctags={'yes' if ex.ctags_path() else 'no'} lizard={'yes' if lz else 'no'} "
          f"tree-sitter={'yes' if ts else 'no'}")
    return 0


# ---------------------------------------------------------------- main

def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass
    ap = argparse.ArgumentParser(prog='lean.py', description='lean-code: reuse-first, duplicate-aware coding helper')
    ap.add_argument('--root', help='project root (default: git top level or cwd)')
    ap.add_argument('--version', action='version', version=VERSION)
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('install', help='write rules into AGENTS.md/CLAUDE.md, optionally link the skill')
    p.add_argument('--target', action='append', help='rules file (repeatable); default: existing AGENTS.md/CLAUDE.md')
    p.add_argument('--link', nargs='+', choices=sorted(LINK_DEST), help='place the skill folder for these tools')
    p.add_argument('--user', action='store_true', help='with --link: user-level skill folder')
    p.add_argument('--copy', action='store_true', help='with --link: copy instead of symlink')
    sub.add_parser('index', help='update the symbol index incrementally')
    p = sub.add_parser('find', help='search existing symbols; one argument per need')
    p.add_argument('queries', nargs='+')
    p = sub.add_parser('check', help='report SIMILAR / DUP / PATTERN / CCN for changed files')
    p.add_argument('files', nargs='*', help='default: files changed in git')
    sub.add_parser('impact', help='(planned for v0.3)')
    a = ap.parse_args(argv)
    if a.root:
        a.root = os.path.abspath(a.root)
    if a.cmd == 'impact':
        print('impact: planned for v0.3 (tree-sitter call graph)')
        return 2
    try:
        return {'install': cmd_install, 'index': cmd_index, 'find': cmd_find, 'check': cmd_check}[a.cmd](a) or 0
    finally:
        while _open_dbs:
            _open_dbs.pop().close()


if __name__ == '__main__':
    sys.exit(main())
