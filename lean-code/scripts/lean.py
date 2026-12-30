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
import sqlite3
import subprocess
import sys
import time

sys.dont_write_bytecode = True   # no __pycache__ in a project's copy of the skill
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract as ex  # noqa: E402

os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'  # Windows: do not run a git.exe planted in the project

VERSION = '0.2.0'
SCHEMA = '4'
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAX_BYTES = 1_000_000
SKIP_DIRS = {'node_modules', '.venv', 'venv', 'build', 'dist', '.git', 'target', 'bin', 'obj', '.lean-code',
             '__pycache__', '.idea', '.vs', '.vscode', 'Library', 'Temp', '.godot', 'vendor', '.next', 'coverage'}
FIND_PER_GROUP, FIND_TOTAL, CHECK_TOTAL, HOOK_TOTAL = 8, 25, 25, 8
HOOK_MAX_FILES = 5000
HOOK_TEXT = ('lean-code: possible duplicates in your changes. If you wrote one and both do the same job, reuse the '
             'existing code and delete yours; otherwise ignore the line and finish.')
K = W = 20
# Winnowing catches every copy of K + W - 1 = 39 tokens; the limits are higher because short copies are mostly
# framework boilerplate (measured, see bench/results/offline.md).
EXACT_MIN = 50
STRUCT_MIN = 78                # renamed copies and multi-file patterns
PATTERN_FILES = 5
NAME_SHARE = 0.2               # share of names in a copied block; data tables are mostly literals and punctuation
BODY_MIN = 20                  # tokens in a function body before SAME reports it
NOT_METHOD = "kind NOT IN ('method', 'member')"
CONVENTION_FILES = 3           # a name defined in this many other files is a convention, not a duplicate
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
        db.executescript('DELETE FROM files; DELETE FROM symbols; DELETE FROM tokens; DELETE FROM fp; '
                         'DELETE FROM bodies; DELETE FROM meta;')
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


def _mostly_new(changed, a, b):
    return changed is None or 2 * sum(a <= x <= b for x in changed) > b - a


def _similar(db, path, new_syms, seen):
    """New symbols whose name already exists elsewhere. Only identical names (ignoring case and separators): related
    names were 25 of 25 false alarms on unseen repositories, see bench/results/offline.md. Methods are left out: the
    same name in two classes is polymorphism."""
    out = []
    for name, line in new_syms:
        nt = ex.ident_tokens(name)
        joined = ''.join(nt)
        if len(nt) < 2 or name.startswith('__') or is_test(path) or joined in COMMON_NAMES:
            continue
        rows = db.execute('SELECT path, line, name FROM symbols WHERE id IN (SELECT symbol_id FROM tokens WHERE token=? AND w=2)'
                          f' AND path != ? AND {NOT_METHOD} ORDER BY path, line', (nt[0], path))
        same = [r for r in rows if ''.join(ex.ident_tokens(r[2])) == joined and not is_test(r[0])
                and not ex.is_generated(r[0])]
        if len({r[0] for r in same}) >= CONVENTION_FILES:
            continue   # a framework hook or handler name; real copies still show up as DUP / PATTERN
        for p2, l2, n2 in same[:2]:
            key = frozenset([(path, name), (p2, n2)])
            if key not in seen:
                seen.add(key)
                out.append(f'SIMILAR  {name} ({path}:{line}) ≈ {n2} ({p2}:{l2})')
    return out


def _same(db, path, text, new):
    """New functions whose body already exists in another file. Returns (report lines, [(other path, first, last line)])."""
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
    """Changed and untracked files, or None outside git."""
    out = git(root, 'status', '--porcelain', '-z', '--untracked-files=all', '--no-renames')
    return None if out is None else [e[3:] for e in zsplit(out)]


def _checkable(root, paths):
    return sorted({p for p in paths if ex.family(p) and not p.startswith('../') and not _skipped(p)
                   and os.path.isfile(os.path.join(root, p))})


def duplicates(db, root, paths, in_git):
    """SAME, SIMILAR and DUP / PATTERN lines for paths from _checkable."""
    before = {p: {n for (n,) in db.execute('SELECT name FROM symbols WHERE path=?', (p,))} for p in paths}
    index(db, root)
    same, sim, dup, seen = [], [], [], set()
    for p in paths:
        _, text = read_text(os.path.join(root, p))
        if text is None or ex.is_generated(p, text):
            continue
        changed = _changed_lines(root, p) if in_git else None
        base = git(root, 'show', f'HEAD:{p}') if in_git and changed is not None else None
        new, methods = [], []
        for name, line, method in db.execute(f'SELECT name, line, NOT ({NOT_METHOD}) FROM symbols WHERE path=? ORDER BY line', (p,)):
            if in_git:
                is_new = (changed is None or line in changed) and \
                         (base is None or not re.search(r'\b%s\b' % re.escape(name), base))
            else:
                is_new = name not in before[p]
            if is_new:
                (methods if method else new).append((name, line))
        lines, spans = _same(db, p, text, {*new, *methods})
        same += lines
        told = {s[1] for s in spans}
        sim += _similar(db, p, [x for x in new if x[1] not in told], seen)
        for report, a, p2, key in _dups(db, root, p, text, changed):
            if key not in seen and not any(p2 == q and first <= a <= last for q, first, last in spans):
                seen.add(key)   # both files changed: report the pair once
                dup.append(report)
    return same + sim + dup


def cmd_check(a):
    root = find_root(a.root or os.getcwd())
    dirty = _dirty(root)
    paths = dirty
    if a.files:
        # agents pass paths relative to the cwd or to the root
        paths = [rel(root, f if os.path.exists(f) else os.path.join(root, f)) for f in a.files]
        for p in paths:
            if p.startswith('../') or not os.path.isfile(os.path.join(root, p)):
                print(f'note: {p} is not a file in this project, skipped')
    elif dirty is None:
        print('check: pass the changed files (not a git repo)')
        return 2
    paths = _checkable(root, paths)
    if not paths:
        return 0
    db = open_db(root)
    out = duplicates(db, root, paths, dirty is not None)
    for line in out[:CHECK_TOTAL]:
        print(line)
    if len(out) > CHECK_TOTAL:
        print(f'... {len(out) - CHECK_TOTAL} more')
    return 0


def _worth_a_turn(report):
    """Repeated blocks in one file and renamed blocks were not acted on in the benchmark (bench/results/ab.md)."""
    places = re.findall(r'(\S+):\d+-\d+', report)
    return not report.startswith('PATTERN') and (not places or (places[0] != places[-1] and report.endswith('exact)')))


def cmd_hook(a):
    """Stop hook (Claude Code, Codex): silent unless the changed code has a duplicate that was not reported before."""
    event = json.load(sys.stdin)
    if event.get('stop_hook_active'):
        return 0
    root = find_root(a.root or event.get('cwd') or os.getcwd())
    paths = _checkable(root, _dirty(root) or [])
    if not paths:
        return 0
    # shortcut: no first index of a very large repository inside a hook; `lean.py index` once enables it
    if not os.path.exists(os.path.join(root, '.lean-code', 'index.db')) and \
            len(zsplit(git(root, 'ls-files', '-z'))) > HOOK_MAX_FILES:
        return 0
    db = open_db(root)
    told = set(json.loads(meta(db, 'told') or '[]'))
    keys = {re.sub(r':\d+(-\d+)?|\(\d+ tokens.*', '', x): x for x in duplicates(db, root, paths, True) if _worth_a_turn(x)}
    new = {k: x for k, x in keys.items() if k not in told}
    if new:
        set_meta(db, told=json.dumps(sorted(told | set(new))))
        lines = list(new.values())[:HOOK_TOTAL]
        print(json.dumps({'decision': 'block', 'reason': HOOK_TEXT + '\n' + '\n'.join(lines)}))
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


def cmd_rules(a):
    """SessionStart hook of the plugin: print the rules, unless a rules file of the project already has them."""
    root = find_root(a.root or os.getcwd())
    for t in ('AGENTS.md', 'CLAUDE.md'):
        path = os.path.join(root, t)
        if os.path.isfile(path) and 'lean:rules-start' in (read_text(path)[1] or ''):
            return 0
    print(_rules(SKILL_DIR.replace(os.sep, '/')), end='')
    return 0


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
    p = sub.add_parser('check', help='report SAME / SIMILAR / DUP / PATTERN for changed files')
    p.add_argument('files', nargs='*', help='default: files changed in git')
    sub.add_parser('rules', help='SessionStart hook: print the rules for the agent')
    sub.add_parser('hook', help='Stop hook: reads the event on stdin, speaks only on a new finding')
    a = ap.parse_args(argv)
    if a.root:
        a.root = os.path.abspath(a.root)
    try:
        return {'install': cmd_install, 'index': cmd_index, 'find': cmd_find, 'check': cmd_check, 'rules': cmd_rules,
                'hook': cmd_hook}[a.cmd](a) or 0
    finally:
        while _open_dbs:
            _open_dbs.pop().close()


if __name__ == '__main__':
    sys.exit(main())
