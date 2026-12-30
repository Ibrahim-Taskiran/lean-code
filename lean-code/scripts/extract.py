"""Extractors for lean-code: symbols (universal-ctags, regex fallback) and winnowing fingerprints."""
import hashlib
import os
import re
import shutil
import subprocess
import unicodedata
from collections import deque

# ---------------------------------------------------------------- languages

_EXTS = {
    'py': 'py pyw pyi',
    'js': 'js jsx mjs cjs ts tsx mts cts vue svelte',
    'go': 'go',
    'rs': 'rs',
    'c': 'c h cc cpp cxx hpp hh hxx ino cs java scala dart m mm',
    'kt': 'kt kts',
    'swift': 'swift',
    'rb': 'rb',
    'php': 'php',
    'lua': 'lua',
    'gd': 'gd',
    'sh': 'sh bash zsh',
}
FAMILY = {ext: fam for fam, exts in _EXTS.items() for ext in exts.split()}
NO_BRACES = {'py', 'rb', 'lua', 'gd', 'sh'}

_GENERATED = re.compile(
    r'(\.g\.cs|\.designer\.cs|\.d\.ts|\.min\.js|\.pb\.go|_pb2\.py|\.generated\.\w+)$|(^|/)(?:migrations?|generated)/', re.I)


def family(path):
    return FAMILY.get(path.rsplit('.', 1)[-1].lower()) if '.' in path else None


_GENERATED_NOTE = re.compile(r'@generated|auto-?generated|do not (?:edit|modify)', re.I)


def is_generated(path, text=''):
    return bool(_GENERATED.search(path) or _GENERATED_NOTE.search(text[:500]))


# ---------------------------------------------------------------- name tokens

_SPLIT = re.compile(r'[A-Z]+(?=[A-Z][a-z]|\d|\b)|[A-Z]?[a-z]+|[A-Z]+|\d+')
STOP = set('the and for with this that from into its are was were has have not but you your can will '
           'returns return given value values use used using src lib app pkg internal index main mod '
           'init cmd source sources scripts include'.split())


def ident_tokens(s):
    """parseDateString -> [parse, date, string]; HTTPServer -> [http, server]; user_id -> [user, id]."""
    out = []
    s = re.sub('[\u0300-\u036f]', '', unicodedata.normalize('NFKD', s.replace('ı', 'i')))  # günlük -> gunluk
    for part in re.split(r'[^A-Za-z0-9]+', s):
        out += [t.lower() for t in _SPLIT.findall(part)]
    return [t for t in out if len(t) > 1]


# ---------------------------------------------------------------- symbols: regex fallback

_JS_ID = r'[A-Za-z_$][\w$]*'
_C_MODS = (r'(?:(?:public|private|protected|internal|static|virtual|override|abstract|async|final|sealed|'
           r'extern|inline|unsafe|partial|synchronized|native|constexpr|explicit|friend)\s+)*')
_PATTERNS = {
    'py': [('function', r'^\s*(?:async\s+)?def\s+(?P<n>\w+)'),
           ('class', r'^\s*class\s+(?P<n>\w+)')],
    'js': [('function', r'^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(?P<n>' + _JS_ID + ')'),
           ('class', r'^\s*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+(?P<n>' + _JS_ID + ')'),
           ('const', r'^(?:export\s+const\s+|const\s+(?=[A-Z]))(?P<n>' + _JS_ID + ')'),   # also: const Button = forwardRef(
           ('const', r'^\s*(?:const|let|var)\s+(?P<n>' + _JS_ID + r')\s*(?::[^=]+)?=\s*(?:async\s*)?'
                     r'(?:function\b|\((?:[^)]*\)\s*(?::[^=]+)?=>|[^)]*$)|' + _JS_ID + r'\s*=>)'),
           ('method', r'^\s*(?:(?:public|private|protected|static|async|readonly|override|abstract|get|set)\s+)*'
                      r'(?P<n>' + _JS_ID + r')\s*(?:<[^>]*>)?\s*\([^)]*\)\s*(?::\s*[^{;]+)?\{\s*$')],
    'go': [('function', r'^func\s+(?:\([^)]*\)\s*)?(?P<n>\w+)'),
           ('class', r'^type\s+(?P<n>\w+)\s+(?:struct|interface)\b')],
    'rs': [('function', r'^\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?'
                        r'(?:extern\s+"[^"]*"\s+)?fn\s+(?P<n>\w+)'),
           ('class', r'^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|trait|union)\s+(?P<n>\w+)')],
    'c': [('class', r'^\s*(?:[\w\[\]()]+\s+)*?(?:class|struct|interface|enum|record)\s+(?P<n>\w+)'),
          ('method', r'^\s*' + _C_MODS + r'(?:[\w:<>\[\],.?*&]+\s+)+[*&]*(?:\w+::)*(?P<n>~?[A-Za-z_]\w*)\s*\((?!.*;\s*$)')],
    'kt': [('function', r'^\s*(?:(?:public|private|protected|internal|override|open|abstract|suspend|inline|operator|'
                        r'infix|tailrec)\s+)*fun\s+(?:<[^>]+>\s*)?(?:[\w.]+\.)?(?P<n>\w+)'),
           ('class', r'^\s*(?:\w+\s+)*?(?:class|interface|object)\s+(?P<n>\w+)')],
    'swift': [('function', r'^\s*(?:@\w+\s+)*(?:(?:public|private|fileprivate|internal|open|static|class|override|'
                           r'mutating|final)\s+)*func\s+(?P<n>\w+)'),
              ('class', r'^\s*(?:\w+\s+)*?(?:class|struct|enum|protocol)\s+(?P<n>\w+)')],
    'rb': [('method', r'^\s*def\s+(?:self\.)?(?P<n>\w+[?!=]?)'),
           ('class', r'^\s*(?:class|module)\s+(?P<n>[\w:]+)')],
    'php': [('function', r'^\s*(?:(?:public|private|protected|static|abstract|final)\s+)*function\s+&?(?P<n>\w+)'),
            ('class', r'^\s*(?:(?:abstract|final)\s+)?(?:class|interface|trait)\s+(?P<n>\w+)')],
    'lua': [('function', r'^\s*(?:local\s+)?function\s+(?P<n>[\w.:]+)'),
            ('function', r'^\s*(?:local\s+)?(?P<n>[\w.]+)\s*=\s*function\b')],
    'gd': [('function', r'^\s*(?:static\s+)?func\s+(?P<n>\w+)'),
           ('class', r'^\s*class(?:_name)?\s+(?P<n>\w+)')],
    'sh': [('function', r'^\s*function\s+(?P<n>[\w-]+)'),
           ('function', r'^\s*(?P<n>[\w-]+)\s*\(\)\s*\{?')],
}
_PATTERNS = {f: [(k, re.compile(p)) for k, p in ps] for f, ps in _PATTERNS.items()}
_NOT_NAMES = set('if for while switch catch function return new else throw await yield case goto delete '
                 'typeof sizeof using lock foreach do fixed when match elif with'.split())
_C_LEAD = re.compile(r'^\s*(return|new|else|throw|await|yield|case|goto|delete|using|lock|#|//|\*)')


def _regex_symbols(text, fam):
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if fam == 'c' and _C_LEAD.match(line):
            continue
        for kind, rx in _PATTERNS.get(fam, ()):
            m = rx.match(line)
            if not m or m.group('n') in _NOT_NAMES:
                continue
            if kind == 'method' and fam == 'c' and '=' in line[:m.start('n')]:
                continue
            out.append((i, kind, m.group('n')))
            break
    return out


# ---------------------------------------------------------------- symbols: universal-ctags

_CTAGS_KINDS = {'function', 'method', 'class', 'struct', 'interface', 'trait', 'enum', 'constructor', 'func',
                'subroutine', 'procedure', 'singletonMethod', 'module', 'record', 'object', 'generator'}
_ctags = None


def which(name):
    """shutil.which, but never a program planted in the current project (Windows searches the cwd first)."""
    p = shutil.which(name)
    return p if p and os.path.isabs(p) else None


def ctags_path():
    """Universal Ctags binary or None. Exuberant ctags is ignored (different flags)."""
    global _ctags
    if _ctags is None:
        _ctags = ''
        for name in ('ctags', 'universal-ctags', 'uctags'):
            p = which(name)
            if not p:
                continue
            try:
                v = subprocess.run([p, '--version'], capture_output=True, text=True, timeout=10).stdout
            except (OSError, subprocess.SubprocessError):
                continue
            if 'Universal Ctags' in v:
                _ctags = p
                break
    return _ctags or None


def _ctags_symbols(root, paths):
    """One ctags process for all paths. Returns {path: [(line, kind, name)]} or None on failure."""
    exe = ctags_path()
    if not exe or not paths:
        return None
    try:
        # --options=NONE: a project's own .ctags.d must not change (or redirect) the output
        r = subprocess.run([exe, '--options=NONE', '--map-TypeScript=+.tsx', '--map-TypeScript=+.mts',
                            '--map-TypeScript=+.cts', '-L', '-', '-f', '-', '--excmd=number', '--fields=+nK', '--sort=no'],
                           input='\n'.join(paths), cwd=root, capture_output=True, text=True,
                           encoding='utf-8', errors='replace', timeout=600)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return None
    out = {}
    for row in r.stdout.splitlines():
        parts = row.split('\t')
        if len(parts) < 4 or not parts[2].endswith(';"'):
            continue
        name, path = parts[0], parts[1].replace('\\', '/')
        fields = parts[3:]
        kind = next((f for f in fields if ':' not in f), '')
        if kind not in _CTAGS_KINDS and not (kind == 'member' and family(path) == 'py'):
            continue
        try:
            line = int(parts[2][:-2])
        except ValueError:
            continue
        out.setdefault(path, []).append((line, kind, name))
    return out


# ---------------------------------------------------------------- symbols: public

_DOC_ABOVE = re.compile(r'^\s*(?://+|#+|--+|\*+|/\*+)\s*(.*?)\s*(?:\*/)?$')
_DOC_BELOW = re.compile(r'^\s*[rRbBuU]?("""|\'\'\')\s*(.*?)\s*(?:\1)?$')
_SKIP_ABOVE = re.compile(r'^\s*(@|\[|$)')


def _doc(lines, i):
    """First line of the comment above (or Python docstring below) line index i."""
    j = i - 1
    while j >= 0 and _SKIP_ABOVE.match(lines[j]) and lines[j].strip():
        j -= 1
    if j >= 0:
        m = _DOC_ABOVE.match(lines[j])
        if m and m.group(1):
            # walk up to the first line of the comment block
            while j > 0 and _DOC_ABOVE.match(lines[j - 1]) and _DOC_ABOVE.match(lines[j - 1]).group(1):
                j -= 1
            return _DOC_ABOVE.match(lines[j]).group(1)[:80]
    for j in range(i + 1, min(i + 3, len(lines))):
        m = _DOC_BELOW.match(lines[j])
        if m:
            return m.group(2)[:80]
    return ''


def _signature(line, name):
    m = re.search(r'(?<![\w$])' + re.escape(name.split('.')[-1].split(':')[-1]) + r'(?![\w$])', line)
    sig = line[m.start():] if m else name
    sig = re.sub(r'\s*(?:\{|:|=>\s*\{?)\s*$', '', sig.strip())
    return sig[:100]


def symbols(root, texts):
    """texts: {relpath: text}. Returns {relpath: [(line, kind, name, signature, source, doc)]}.
    ctags first (one process); per-file regex fallback when ctags fails or finds nothing."""
    found = _ctags_symbols(root, sorted(texts)) or {}
    out = {}
    for path, text in texts.items():
        fam = family(path)
        raw, src = found.get(path), 'ctags'
        if not raw:
            raw, src = _regex_symbols(text, fam), 'regex'
        elif fam == 'js':   # ctags calls `const f = () => ...` a constant, like any other value
            raw = raw + [s for s in _regex_symbols(text, fam) if s[1] == 'const']
        lines = text.splitlines()
        syms, seen = [], set()
        for line, kind, name in raw:
            if (line, name) in seen or not 0 < line <= len(lines):
                continue
            if fam == 'c' and ('.' in name or lines[line - 1].lstrip().startswith('.')):
                continue   # ctags reports calls in C# top-level statements as methods: `builder.Services.AddX(...)`
            seen.add((line, name))
            syms.append((line, kind, name, _signature(lines[line - 1], name), src, _doc(lines, line - 1)))
        out[path] = syms
    return out


# ---------------------------------------------------------------- fingerprints (winnowing)

_STR = r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`'
_COMMENT = {
    'hash': r'#[^\n]*',
    'c': r'//[^\n]*|/\*[\s\S]*?\*/',
    'lua': r'--\[\[[\s\S]*?\]\]|--[^\n]*',
    'php': r'#[^\n]*|//[^\n]*|/\*[\s\S]*?\*/',
}
_LEX = {k: re.compile(rf'(?P<c>{c})|(?P<s>{_STR})|(?P<n>\d[\w.]*)|(?P<i>[^\W\d][\w$]*|\$[\w$]*)|(?P<o>[^\s\w])')
        for k, c in _COMMENT.items()}
_LEX_OF = {'py': 'hash', 'rb': 'hash', 'sh': 'hash', 'gd': 'hash', 'lua': 'lua', 'php': 'php'}
_BOILER = re.compile(
    r'^\s*(?:import\b|from\s+[\w.]+\s+import\b|using\s+[\w.=\s]+;|#\s*include\b|package\b|namespace\b|'
    r'use\s+[\w:{}, *\\]+(?:;|\{\s*$)|require\b|extern\s+crate\b|export\s+(?:\*|\{[^}]*\})\s+from\b|'
    r'export\s+(?:type\s+)?\{[^}]*$|'
    r'(?:const|let|var)\s+[\w{}\s,]+=\s*require\(|.*\{\s*get;.*\})')
_BOILER_OPEN = re.compile(r'^\s*(?:import|from|use|export)\b[^)}]*[({][^)}]*$')   # continues to a line starting with } or )
KEYWORDS = set('if else elif for foreach while do return break continue switch case default try catch except '
               'finally throw throws raise class struct interface enum def fn func function fun lambda new delete '
               'yield await async import from as in of is not and or true false null nil none undefined self this '
               'super static public private protected const let var val void with pass goto'.split())


def lex(text, fam):
    """[(token, line)] with comments, boilerplate lines and (brace languages) type-only blocks removed.
    Numbers -> NUM, strings -> STR; identifiers kept as-is. A file-specific barrier token replaces each removed
    boilerplate run, so that a match never spans it."""
    skip, inside = set(), False
    for i, l in enumerate(text.split('\n'), 1):
        if inside or _BOILER.match(l):
            skip.add(i)
            inside = not re.match(r'\s*[)}]', l) if inside else bool(_BOILER_OPEN.match(l))
    barrier = '\0' + hashlib.blake2b(text.encode(), digest_size=6).hexdigest()
    toks, line, last = [], 1, 0
    for m in _LEX[_LEX_OF.get(fam, 'c')].finditer(text):
        line += text.count('\n', last, m.start())
        last = m.start()
        g = m.lastgroup
        if g == 'c' or line in skip:
            if g != 'c' and toks and toks[-1][0] != barrier:
                toks.append((barrier, line))
            continue
        toks.append(('STR' if g == 's' else 'NUM' if g == 'n' else m.group(), line))
    return toks if fam in NO_BRACES else _drop_type_blocks(toks)


def _drop_type_blocks(toks):
    out, i, n = [], 0, len(toks)
    while i < n:
        t = toks[i][0]
        if t in ('interface', 'struct') or (t == 'type' and i + 2 < n and toks[i + 2][0] in ('=', 'struct', 'interface')):
            j = i + 1
            while j < n and j < i + 12 and toks[j][0] not in ('{', ';', '('):
                j += 1
            if j < n and toks[j][0] == '{':
                depth = 0
                while j < n:
                    depth += {'{': 1, '}': -1}.get(toks[j][0], 0)
                    if depth == 0:
                        break
                    j += 1
                i = j + 1
                continue
        out.append(toks[i])
        i += 1
    return out


_M = (1 << 61) - 1
_B = 1_000_003
_ids = {}


def _tid(tok):
    v = _ids.get(tok)
    if v is None:
        v = _ids[tok] = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=8).digest(), 'little') % _M
    return v


def winnow(tokens, lines, k, w):
    """Robust winnowing over k-gram rolling hashes. Returns [(hash, pos, start_line, end_line)].
    Any shared run of >= w+k-1 tokens shares at least one selected fingerprint."""
    n = len(tokens)
    if n < k:
        return []
    ids = [_tid(t) for t in tokens]
    pw = pow(_B, k - 1, _M)
    h = 0
    for v in ids[:k]:
        h = (h * _B + v) % _M
    hs = [h]
    for i in range(k, n):
        h = ((h - ids[i - k] * pw) * _B + ids[i]) % _M
        hs.append(h)
    out, dq, last = [], deque(), -1
    for i, hv in enumerate(hs):
        while dq and hs[dq[-1]] >= hv:
            dq.pop()
        dq.append(i)
        if dq[0] <= i - w:
            dq.popleft()
        if i >= w - 1 and dq[0] != last:
            last = dq[0]
            out.append((hs[last], last, lines[last], lines[last + k - 1]))
    return out


def structural(tokens):
    """Rename non-keyword identifiers to ID so renamed copies match."""
    return ['ID' if (t[:1].isalpha() or t[:1] in '_$') and t not in ('STR', 'NUM') and t.lower() not in KEYWORDS
            else t for t in tokens]


def token_streams(text, fam):
    """(exact tokens, structural tokens, line of each token)."""
    toks = lex(text, fam)
    exact = [t for t, _ in toks]
    return exact, structural(exact), [l for _, l in toks]


def fingerprints(text, fam, k, w):
    """(exact, structural) fingerprint lists."""
    exact, struct, lines = token_streams(text, fam)
    return winnow(exact, lines, k, w), winnow(struct, lines, k, w)
