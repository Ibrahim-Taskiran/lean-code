"""End-to-end tests for lean.py. Run: python -m unittest discover -s tests"""
import contextlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'lean-code', 'scripts'))
import extract as ex  # noqa: E402
import lean  # noqa: E402

DATE_PY = '''
def parse_date(text, fmt="iso"):
    """Parse a date string into a date object."""
    parts = text.split("-")
    return (int(parts[0]), int(parts[1]), int(parts[2]))


def format_date(d):
    return "%04d-%02d-%02d" % d
'''

HANDLERS_TS = '''
import { Request } from "express";

export function parseDateParam(req: Request): Date | null {
  const raw = req.query["date"];
  return raw ? new Date(String(raw)) : null;
}
'''

ORDERS_TS = '''
export function totalOrders(items: Item[]): number {
  let sum = 0;
  for (const item of items) {
    if (item.active && item.price > 0 && item.quantity > 0) {
      sum += item.price * item.quantity * (1 - item.discount / 100);
    }
  }
  return Math.round(sum * 100) / 100;
}
'''
COPY_TS = ORDERS_TS.replace('totalOrders', 'sumOrders')


def run(root, *args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        lean.main(['--root', root, *args])
    return buf.getvalue()


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(textwrap.dedent(text))


def git(root, *args):
    subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=root, check=True,
                   capture_output=True)


class Base(unittest.TestCase):
    use_git = True

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='lean code ')  # space in path on purpose
        self.root = os.path.join(self.tmp, 'proj')
        os.makedirs(self.root)
        write(self.root, 'src/utils/date.py', DATE_PY)
        write(self.root, 'src/api/handlers.ts', HANDLERS_TS)
        write(self.root, 'src/api/orders.ts', ORDERS_TS)
        if self.use_git:
            git(self.root, 'init', '-q')
            git(self.root, 'add', '.')
            git(self.root, 'commit', '-qm', 'init')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestTokens(unittest.TestCase):
    def test_ident_tokens(self):
        self.assertEqual(ex.ident_tokens('parseDateString'), ['parse', 'date', 'string'])
        self.assertEqual(ex.ident_tokens('günlükRapor sayısı'), ['gunluk', 'rapor', 'sayisi'])
        self.assertEqual(ex.ident_tokens('HTTPServer'), ['http', 'server'])
        self.assertEqual(ex.ident_tokens('user_id'), ['user', 'id'])
        self.assertEqual(ex.ident_tokens('get-user-ID'), ['get', 'user', 'id'])

    def test_regex_symbols(self):
        cs = 'public class Repo {\n  public async Task<User> GetUserById(int id) {\n    return Find(id);\n  }\n}\n'
        names = [n for _, _, n in ex._regex_symbols(cs, 'c')]
        self.assertEqual(names, ['Repo', 'GetUserById'])
        js = 'const toDate = (s) => new Date(s);\nexport default function render() {}\n'
        self.assertEqual([n for _, _, n in ex._regex_symbols(js, 'js')], ['toDate', 'render'])

    def test_lex_drops_comments_imports_types(self):
        ts = 'import x from "y";\n// note\ninterface A { a: string; b: number }\nconst z = "http://q"; /* c */\n'
        self.assertEqual([t for t, _ in ex.lex(ts, 'js')], ['const', 'z', '=', 'STR', ';'])


    def test_lex_multiline_import_leaves_only_a_barrier(self):
        toks = [t for t, _ in ex.lex('a();\nimport {\n  Form,\n} from "x";\nb();\n', 'js')]
        self.assertEqual(toks[:4] + toks[5:], ['a', '(', ')', ';', 'b', '(', ')', ';'])
        self.assertTrue(toks[4].startswith('\0'))
        self.assertIn('class', [t for t, _ in ex.lex('namespace A {\n  class B { }\n}\n', 'c')])


class TestGit(Base):
    def test_find(self):
        out = run(self.root, 'find', 'parse date time timestamp')
        lines = out.splitlines()
        self.assertEqual(lines[0], '# parse date time timestamp')
        self.assertTrue(any('src/utils/date.py:2 parse_date(text, fmt="iso")' in l for l in lines), out)
        self.assertTrue(any('src/api/handlers.ts:' in l and 'parseDateParam' in l for l in lines), out)

    def test_find_multi_group_and_no_match(self):
        out = run(self.root, 'find', 'order total sum', 'zzzz qqqq')
        self.assertIn('totalOrders', out)
        self.assertIn('# zzzz qqqq\n(no match)', out)

    def test_incremental_and_delete(self):
        run(self.root, 'index')
        self.assertIn('index: 0 files updated', run(self.root, 'index'))
        os.remove(os.path.join(self.root, 'src/utils/date.py'))
        run(self.root, 'index')
        self.assertNotIn('parse_date', run(self.root, 'find', 'parse date'))

    def test_index_of_another_version_is_rebuilt(self):
        run(self.root, 'index')
        with contextlib.closing(sqlite3.connect(os.path.join(self.root, '.lean-code', 'index.db'))) as db:
            db.executescript("DROP TABLE bodies; CREATE TABLE bodies (x INT); UPDATE meta SET value='0' WHERE key='schema';")
        self.assertIn('parse_date', run(self.root, 'find', 'parse date'))

    def test_branch_switch_and_rename(self):
        run(self.root, 'index')
        git(self.root, 'checkout', '-qb', 'feature')
        git(self.root, 'mv', 'src/utils/date.py', 'src/utils/dates.py')
        git(self.root, 'commit', '-qm', 'rename')
        out = run(self.root, 'find', 'parse date')
        self.assertIn('src/utils/dates.py:2', out)
        self.assertNotIn('src/utils/date.py:', out)
        git(self.root, 'checkout', '-q', '-')
        out = run(self.root, 'find', 'parse date')
        self.assertIn('src/utils/date.py:2', out)
        self.assertNotIn('dates.py', out)

    def test_reverted_dirty_file_is_reindexed(self):
        run(self.root, 'index')
        p = os.path.join(self.root, 'src/api/orders.ts')
        with open(p, encoding='utf-8') as f:
            orig = f.read()
        write(self.root, 'src/api/orders.ts', orig.replace('totalOrders', 'grandTotal'))
        self.assertIn('grandTotal', run(self.root, 'find', 'grand total'))
        git(self.root, 'checkout', '--', 'src/api/orders.ts')
        self.assertNotIn('grandTotal', run(self.root, 'find', 'grand total'))

    def test_check_clean_is_silent(self):
        write(self.root, 'src/api/orders.ts', ORDERS_TS + '\nexport const VERSION = 2;\n')
        self.assertEqual([l for l in run(self.root, 'check').splitlines() if not l.startswith('note:')], [])

    def test_same_skips_conventions_methods_and_generated_files(self):
        body = '(self, x):\n    a = [i for i in x if i]\n    b = sorted(a)\n    return a, b, len(a), len(b)\n'
        if ex.ctags_path():   # the regex fallback cannot tell a Python method from a function
            for c in 'ab':
                write(self.root, f'src/{c}.py', f'class {c.upper()}:\n' + textwrap.indent('def load_all' + body, '    '))
        for i in range(5):
            write(self.root, f'src/h{i}.py', 'def handle_async' + body.replace('sorted', 'set'))
        write(self.root, 'src/gen.py', '# Auto-generated, do not edit' + DATE_PY)
        self.assertNotIn('SAME', run(self.root, 'check'))

    def test_find_tsx_and_arrow_functions(self):
        write(self.root, 'src/ui/spinner.tsx', 'export function other() { return 1; }\n'
              'export const Spinner = ({\n  size,\n}: Props) => {\n  return <i>{size}</i>;\n};\n')
        write(self.root, 'src/ui/card.ts', 'function helper() {}\nexport const Card = () => {\n  return 1;\n};\n')
        out = run(self.root, 'find', 'spinner', 'card')
        self.assertIn('src/ui/spinner.tsx:2 Spinner', out)
        self.assertIn('src/ui/card.ts:2 Card', out)

    def test_check_dup_exact_and_only_changed_lines(self):
        body = ORDERS_TS.replace('totalOrders', 'totalInvoices').replace('  return', '  log(sum);\n  return')
        write(self.root, 'src/api/invoices.ts', body)
        out = run(self.root, 'check', os.path.join(self.root, 'src/api/invoices.ts'))
        self.assertRegex(out, r'DUP      src/api/invoices\.ts:\d+-\d+ ≈ src/api/orders\.ts:\d+-\d+ \(\d+ tokens, exact\)')
        git(self.root, 'add', '.')
        git(self.root, 'commit', '-qm', 'dup')
        write(self.root, 'src/api/invoices.ts', body + '\nexport const X = 1;\n')
        self.assertNotIn('DUP', run(self.root, 'check'))  # old duplicate, untouched lines

    def test_same_body_under_another_name(self):
        write(self.root, 'src/new.ts', 'export const sumLines = (rows: Line[]): { n: number } => {'
              + ORDERS_TS[ORDERS_TS.index('{') + 1:].replace('items', 'rows').replace('item', 'row').replace('sum', 'acc'))
        write(self.root, 'tool.py', '''
            def to_day(value, fmt="iso"):
                bits = value.split("-")
                return (int(bits[0]), int(bits[1]), int(bits[2]))
        ''')
        out = run(self.root, 'check')
        self.assertIn('SAME     sumLines (src/new.ts:1) = totalOrders (src/api/orders.ts:2)', out)
        self.assertIn('SAME     to_day (tool.py:2) = parse_date (src/utils/date.py:2)', out)
        self.assertNotIn('DUP', out)   # one line per copy
        write(self.root, 'src/new2.ts', 'export function twice(a: number[]) {\n  const b = a.map((x) => x * 2);\n  return b.filter((x) => x > 1 && x < 9);\n}\n')
        write(self.root, 'src/new3.ts', 'export function double(c: number[]) {\n  const d = c.map((x) => x * 2);\n  return d.filter((x) => x > 1 && x < 9);\n}\n')
        self.assertEqual(run(self.root, 'check').count('twice'), 1)   # both are new: one line

    def test_same_needs_equal_literals_members_and_helpers(self):
        other = ORDERS_TS.replace('totalOrders', 'other')
        write(self.root, 'src/a.ts', other.replace('/ 100)', '/ 10)'))
        write(self.root, 'src/b.ts', other.replace('item.price', 'item.cost'))
        write(self.root, 'src/c.py', 'def run_a(x):\n    return step(x, 1) + step(x, 2) + step(x, 3)\n\n\ndef step(a, b):\n    return a\n')
        write(self.root, 'src/d.py', 'def run_b(x):\n    return step(x, 1) + step(x, 2) + step(x, 3)\n\n\ndef step(a, b):\n    return b\n')
        write(self.root, 'src/e.ts', 'export const LIMIT = 5\nexport function real(items: Item[]) {\n' + ORDERS_TS[ORDERS_TS.index('{') + 1:])
        out = run(self.root, 'check')
        self.assertEqual([l for l in out.splitlines() if l.startswith('SAME')],
                         ['SAME     real (src/e.ts:2) = totalOrders (src/api/orders.ts:2)'])

    def test_check_structural_dup(self):
        renamed = ORDERS_TS.replace('item', 'row').replace('sum', 'acc').replace('totalOrders', 'f').replace('100', 'x.n')
        long = renamed + renamed.replace('function f', 'function g')
        write(self.root, 'src/a.ts', long)
        write(self.root, 'src/b.ts', long.replace('row', 'line').replace('acc', 'total').replace('x.n', 'y.n'))
        out = run(self.root, 'check', os.path.join(self.root, 'src/b.ts'))
        self.assertIn('structural', out)

    def test_dup_skips_data_tables_and_reports_a_pair_once(self):
        row = "  'Key%d': ['a', 'b', 'c', 'd', 'e', 'f'],\n"
        table = 'export const %s = {\n' + ''.join(row % i for i in range(9)) + '};\n'
        write(self.root, 'src/t1.ts', table % 'CITIES')
        write(self.root, 'src/t2.ts', table % 'PLACES')
        self.assertEqual(run(self.root, 'check'), '')
        block = ORDERS_TS.replace('totalOrders', 'one').replace('  return', '  log(sum);\n  return')
        write(self.root, 'src/t1.ts', block)
        write(self.root, 'src/t2.ts', block.replace('one', 'two').replace('log(sum)', 'log(0)'))
        out = run(self.root, 'check')
        self.assertEqual(sum('src/t1.ts' in l and 'src/t2.ts' in l for l in out.splitlines()), 1)

    def test_pattern_for_helper_copied_to_many_files(self):
        helper = ORDERS_TS + ORDERS_TS.replace('totalOrders', 'subTotal')
        for i in range(6):
            write(self.root, f'src/m{i}.ts', f'export const ID = {i};\n' + helper)
        out = run(self.root, 'check', os.path.join(self.root, 'src/m0.ts'))
        self.assertIn('PATTERN  src/m0.ts:', out)
        self.assertNotIn('DUP', out)

    def test_install_idempotent(self):
        write(self.root, 'CLAUDE.md', '# Project\n')
        self.assertIn('rules: CLAUDE.md updated', run(self.root, 'install'))
        self.assertIn('rules: CLAUDE.md up to date', run(self.root, 'install'))
        with open(os.path.join(self.root, 'CLAUDE.md'), encoding='utf-8') as f:
            text = f.read()
        self.assertTrue(text.startswith('# Project\n'))
        self.assertEqual(text.count('lean:rules-start'), 1)
        self.assertIn('## Lean code\n- Before writing a helper', text)

    def test_rules_name_a_path_the_agent_can_run(self):
        out = run(self.root, 'rules')
        self.assertIn('/scripts/lean.py" find', out)
        self.assertNotIn('<skill_dir>', out)
        run(self.root, 'install', '--target', 'CLAUDE.md')
        with open(os.path.join(self.root, 'CLAUDE.md'), encoding='utf-8') as f:
            self.assertNotIn('lean.py', f.read())   # the skill is not in the project
        self.assertEqual(run(self.root, 'rules'), '')   # already in CLAUDE.md
        run(self.root, 'install', '--target', 'CLAUDE.md', '--link', 'claude', '--copy')
        with open(os.path.join(self.root, 'CLAUDE.md'), encoding='utf-8') as f:
            self.assertIn('".claude/skills/lean-code/scripts/lean.py" find', f.read())

    def test_install_link_copy(self):
        out = run(self.root, 'install', '--link', 'claude', '--copy')
        self.assertTrue(os.path.isfile(os.path.join(self.root, '.claude/skills/lean-code/SKILL.md')), out)

    def test_install_copy_is_refreshed_and_not_indexed(self):
        run(self.root, 'install', '--link', 'claude', '--copy')
        skill = os.path.join(self.root, '.claude/skills/lean-code/SKILL.md')
        write(self.root, '.claude/skills/lean-code/SKILL.md', 'old')
        self.assertIn('left unchanged', run(self.root, 'install', '--link', 'claude'))
        self.assertIn('copied', run(self.root, 'install', '--link', 'claude', '--copy'))
        with open(skill, encoding='utf-8') as f:
            self.assertIn('name: lean-code', f.read())
        self.assertIn('(no match)', run(self.root, 'find', 'winnow'))
        self.assertEqual(run(self.root, 'check'), '')

    def test_root_may_be_a_subdirectory(self):
        run(self.root, 'index')
        write(self.root, 'src/api/money.py', 'def format_money(x):\n    return x\n')
        sub = os.path.join(self.root, 'src')
        self.assertIn('src/api/money.py:1', run(sub, 'find', 'format money'))
        write(self.root, 'src/ui/table.ts', COPY_TS)
        self.assertIn('SAME', run(sub, 'check'))
        self.assertIn('SAME', run(self.root, 'check', 'src/ui/table.ts'))  # relative to the root, not the cwd

    def hook(self, **event):
        script = os.path.join(HERE, '..', 'lean-code', 'scripts', 'lean.py')
        p = subprocess.run([sys.executable, script, 'hook'], input=json.dumps({'cwd': self.root, **event}),
                           capture_output=True, text=True, encoding='utf-8')
        self.assertEqual((p.returncode, p.stderr), (0, ''))
        return p.stdout

    def test_hook_speaks_once_and_only_on_a_finding(self):
        self.assertEqual(self.hook(), '')
        self.assertFalse(os.path.exists(os.path.join(self.root, '.lean-code')))  # nothing changed: no index either
        write(self.root, 'src/ok.py', 'def brand_new_thing(x):\n    return x\n')
        self.assertEqual(self.hook(), '')
        write(self.root, 'src/ui/table.ts', COPY_TS)
        self.assertEqual(self.hook(stop_hook_active=True), '')
        out = json.loads(self.hook())
        self.assertEqual(out['decision'], 'block')
        self.assertIn('SAME     sumOrders', out['reason'])
        write(self.root, 'src/ui/table.ts', '\n\n' + COPY_TS)
        self.assertEqual(self.hook(), '')   # same finding on another line

    def test_hook_keeps_quiet_about_weak_findings(self):
        self.assertTrue(lean._worth_a_turn('SAME     a (x.py:1) = b (y.py:2)'))
        self.assertTrue(lean._worth_a_turn('DUP      x.py:1-9 ≈ y.py:3-11 (60 tokens, exact)'))
        self.assertFalse(lean._worth_a_turn('DUP      x.py:1-9 ≈ x.py:30-38 (60 tokens, exact)'))
        self.assertFalse(lean._worth_a_turn('DUP      x.py:1-9 ≈ y.py:3-11 (90 tokens, structural)'))
        self.assertFalse(lean._worth_a_turn('PATTERN  x.py:1-9 ≈ 7 files (90 tokens, exact)'))

    def test_check_reports_paths_it_cannot_check(self):
        self.assertIn('note: nope.py is not a file', run(self.root, 'check', 'nope.py'))
        self.assertIn('note: src is not a file', run(self.root, 'check', 'src'))

    def test_project_files_cannot_change_the_tools(self):
        write(self.root, '.ctags.d/x.ctags', '--languages=-Python\n')
        self.assertNotIn('~', run(self.root, 'find', 'parse date') if ex.ctags_path() else '')

    def test_plugin_version_matches(self):
        with open(os.path.join(HERE, '..', '.claude-plugin', 'plugin.json'), encoding='utf-8') as f:
            self.assertEqual(json.load(f)['version'], lean.VERSION)

    def test_cli_subprocess_with_spaces(self):
        script = os.path.join(HERE, '..', 'lean-code', 'scripts', 'lean.py')
        r = subprocess.run([sys.executable, script, 'find', 'parse date'], cwd=self.root, capture_output=True,
                           text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('parse_date', r.stdout)


class TestNoGit(Base):
    use_git = False

    def test_find_and_check_without_git(self):
        self.assertIn('parse_date', run(self.root, 'find', 'parse date'))
        write(self.root, 'src/ui/table.ts', COPY_TS)
        self.assertIn('SAME', run(self.root, 'check', os.path.join(self.root, 'src/ui/table.ts')))
        self.assertIn('not a git repo', run(self.root, 'check'))


if __name__ == '__main__':
    unittest.main()
