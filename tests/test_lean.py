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
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
LEAN = os.path.join(HERE, '..', 'lean-code', 'scripts', 'lean.py')
sys.path.insert(0, os.path.dirname(LEAN))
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
        quiet = {'ignore_cleanup_errors': True} if sys.version_info >= (3, 10) else {}
        tmp = tempfile.TemporaryDirectory(prefix='lean code ', **quiet)  # space in path on purpose
        self.addCleanup(tmp.cleanup)
        self.tmp = tmp.name
        self.root = os.path.join(self.tmp, 'proj')
        os.makedirs(self.root)
        write(self.root, 'src/utils/date.py', DATE_PY)
        write(self.root, 'src/api/handlers.ts', HANDLERS_TS)
        write(self.root, 'src/api/orders.ts', ORDERS_TS)
        if self.use_git:
            git(self.root, 'init', '-q')
            git(self.root, 'add', '.')
            git(self.root, 'commit', '-qm', 'init')

    def symbols(self, start=None):
        """'path:line name' of all symbols, after an update of the index that starts in this folder"""
        run(start or self.root, 'index')
        with contextlib.closing(sqlite3.connect(os.path.join(self.root, '.lean-code', 'index.db'))) as db:
            return {f'{path}:{line} {name}' for path, line, name in db.execute('SELECT path, line, name FROM symbols')}


class TestExtract(unittest.TestCase):
    def test_names_of_test_files(self):
        for path in ('test.js', 'tests.py', 'lib/spec.rb', 'src/app.test.ts', 'tests/helper.py'):
            self.assertTrue(lean.is_test(path), path)
        for path in ('latest.js', 'src/contest.py', 'inspect.py', 'src/special.ts'):
            self.assertFalse(lean.is_test(path), path)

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

    def test_only_the_script_of_a_page_is_code(self):
        page = '<p>don\'t</p>\n<!-- <script>\nfunction old() { }</script> -->\n<script type="application/json">{"a": 1}</script>\n' \
               '<script>\nfunction save() { return 1 }\n</script>\n<p>'
        self.assertEqual(ex._regex_symbols(page, 'html'), [(6, 'function', 'save')])
        self.assertEqual(ex.lex(page, 'html')[0], ('function', 6))
        self.assertEqual(ex._script('<script type="module">a()</script> <script src="b.js"></script>', 'html')[0].strip(), 'a()')


class TestGit(Base):
    def test_incremental_and_delete(self):
        self.assertIn('src/utils/date.py:2 parse_date', self.symbols())
        self.assertIn('index: 0 files updated', run(self.root, 'index'))
        os.remove(os.path.join(self.root, 'src/utils/date.py'))
        self.assertNotIn('src/utils/date.py:2 parse_date', self.symbols())

    def test_index_of_another_version_is_rebuilt(self):
        run(self.root, 'index')
        with contextlib.closing(sqlite3.connect(os.path.join(self.root, '.lean-code', 'index.db'))) as db:
            db.executescript("DROP TABLE bodies; CREATE TABLE bodies (x INT); UPDATE meta SET value='0' WHERE key='schema';")
        self.assertIn('src/utils/date.py:2 parse_date', self.symbols())

    def test_branch_switch_and_rename(self):
        run(self.root, 'index')
        git(self.root, 'checkout', '-qb', 'feature')
        git(self.root, 'mv', 'src/utils/date.py', 'src/utils/dates.py')
        git(self.root, 'commit', '-qm', 'rename')
        old, new = 'src/utils/date.py:2 parse_date', 'src/utils/dates.py:2 parse_date'
        self.assertEqual({old, new} & self.symbols(), {new})
        git(self.root, 'checkout', '-q', '-')
        self.assertEqual({old, new} & self.symbols(), {old})

    def test_reverted_dirty_file_is_reindexed(self):
        run(self.root, 'index')
        p = os.path.join(self.root, 'src/api/orders.ts')
        with open(p, encoding='utf-8') as f:
            orig = f.read()
        write(self.root, 'src/api/orders.ts', orig.replace('totalOrders', 'grandTotal'))
        self.assertIn('src/api/orders.ts:2 grandTotal', self.symbols())
        git(self.root, 'checkout', '--', 'src/api/orders.ts')
        self.assertNotIn('src/api/orders.ts:2 grandTotal', self.symbols())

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

    def test_tsx_and_arrow_functions(self):
        write(self.root, 'src/ui/spinner.tsx', 'export function other() { return 1; }\n'
              'export const Spinner = ({\n  size,\n}: Props) => {\n  return <i>{size}</i>;\n};\n')
        write(self.root, 'src/ui/card.ts', 'function helper() {}\nexport const Card = () => {\n  return 1;\n};\n')
        self.assertLessEqual({'src/ui/spinner.tsx:2 Spinner', 'src/ui/card.ts:2 Card'}, self.symbols())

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

    def test_rules_come_once(self):
        out = json.loads(self.hook_output(hook_event_name='SessionStart', source='startup'))
        self.assertIn('## Lean code\n- Before writing a helper', out['hookSpecificOutput']['additionalContext'])
        run(self.root, 'install', '--target', 'CLAUDE.md')
        self.assertEqual(self.hook_output(hook_event_name='SessionStart', source='startup'), '')   # already in CLAUDE.md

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
        self.assertFalse([x for x in self.symbols() if 'lean-code' in x])
        self.assertEqual(run(self.root, 'check'), '')

    def test_root_may_be_a_subdirectory(self):
        run(self.root, 'index')
        write(self.root, 'src/api/money.py', 'def format_money(x):\n    return x\n')
        sub = os.path.join(self.root, 'src')
        self.assertIn('src/api/money.py:1 format_money', self.symbols(sub))
        write(self.root, 'src/ui/table.ts', COPY_TS)
        self.assertIn('SAME', run(sub, 'check'))
        self.assertIn('SAME', run(self.root, 'check', 'src/ui/table.ts'))  # relative to the root, not the cwd

    def hook_output(self, **event):
        p = subprocess.run([sys.executable, LEAN, 'hook'], input=json.dumps({'cwd': self.root, **event}),
                           capture_output=True, text=True, encoding='utf-8')
        self.assertEqual((p.returncode, p.stderr), (0, ''))
        return p.stdout

    def hook(self, **event):
        """(what the agent is told, what the user sees) at the end of a turn"""
        out = json.loads(self.hook_output(hook_event_name='Stop', **event) or '{}')
        self.assertEqual('reason' in out, out.get('decision') == 'block')
        return out.get('reason', ''), out.get('systemMessage', '')

    def commit(self, *paths, email='t@t'):
        git(self.root, 'add', *paths)
        git(self.root, '-c', 'user.email=' + email, 'commit', '-qm', 'x')

    def test_hook_speaks_once_and_only_on_a_finding(self):
        self.assertEqual(self.hook(), ('', ''))
        self.assertFalse(os.path.exists(os.path.join(self.root, '.lean-code')))  # nothing changed: no index either
        write(self.root, 'src/ok.py', 'def brand_new_thing(x):\n    return x\n')
        agent, user = self.hook()
        self.assertEqual(agent, '')
        self.assertIn('lean-code: 1 file, +2 -0 | no tests | no copies | no unused functions', user)
        self.assertEqual(self.hook(), ('', ''))   # nothing new since the last check
        write(self.root, 'src/ui/table.ts', COPY_TS)
        agent, user = self.hook()
        self.assertIn('SAME     sumOrders', agent)
        self.assertEqual(user, '')
        self.assertIn('| 1 copy |', self.hook(stop_hook_active=True)[1])   # the agent left it: only the user hears it
        write(self.root, 'src/ui/table.ts', '\n\n' + COPY_TS)
        self.assertEqual(self.hook()[0], '')   # same finding on another line

    def test_hook_reports_functions_that_lost_their_last_use(self):
        write(self.root, 'src/old.py', 'def one(x):\n    return x\n\n\ndef two(x):\n    return x\n\n\ndef three(x):\n    return x\n\n\n'
                                       'def four(x):\n    return x\n\n\ndef five(x):\n    return five(x - 1)\n')
        write(self.root, 'src/page.html', '<a onclick="three()">go</a>\n')
        write(self.root, 'tests/test_old.py', 'from old import two\nassert two(1)\n')
        write(self.root, 'src/app.py', 'from old import one, two, three, four, five\nprint(one(1), two(2), three(3), four(4), five(5))\n')
        self.commit('.')
        write(self.root, 'src/app.py', '# one(1) is no longer needed\nprint(1)\n')
        write(self.root, 'src/new.py', 'from old import four\nprint(four(4))\n')
        out = run(self.root, 'check').splitlines()
        self.assertEqual(out, ['UNUSED   one (src/old.py:1)', 'UNUSED   two (src/old.py:5), only tests use it'])
        self.assertIn('removed the last use', self.hook()[0])
        real = lean.git
        with mock.patch.object(lean, 'git', lambda root, *args: None if args[0] == 'grep' else real(root, *args)):
            self.assertEqual(run(self.root, 'check'), '')   # a failed search proves nothing
        os.remove(os.path.join(self.root, 'src/new.py'))
        os.remove(os.path.join(self.root, 'src/app.py'))   # a deleted file removes uses too
        self.assertIn('UNUSED   four (src/old.py:13)', run(self.root, 'check'))

    def test_hook_asks_once_for_the_test_command(self):
        write(self.root, 'src/a.py', 'x = 1\n')
        self.assertEqual(self.hook()[0], '')   # no tests yet
        write(self.root, 'tests/test_a.py', 'assert 1\n')
        self.assertIn('user and finish:\ngit config lean-code.test "<test command>"', self.hook()[0])
        self.assertIn('| no test command |', self.hook(stop_hook_active=True)[1])   # it never runs anything by itself
        write(self.root, 'src/a.py', 'x = 2\n')
        self.assertEqual(self.hook()[0], '')   # declined, so not again
        write(self.root, 'pyproject.toml', '')   # another suggestion, in another session without the old index
        shutil.rmtree(os.path.join(self.root, '.lean-code'))
        self.hook_output(hook_event_name='SessionStart', source='startup', session_id='next')
        write(self.root, 'src/a.py', 'x = 4\n')
        self.assertEqual(self.hook(session_id='next')[0], '')
        git(self.root, 'config', 'lean-code.test', f'"{sys.executable}" tests/test_a.py')
        write(self.root, 'src/a.py', 'x = 3\n')
        self.assertIn('| tests passed', self.hook()[1])

    def test_hook_runs_the_tests_as_soon_as_the_user_approves(self):
        write(self.root, 'tests/test_a.py', 'assert 1\n')
        self.assertIn('git config lean-code.test', self.hook()[0])
        git(self.root, 'config', 'lean-code.test', f'"{sys.executable}" tests/test_a.py')
        self.assertIn('| tests passed', self.hook(stop_hook_active=True)[1])

    def test_usual_test_command(self):
        tests = ['tests/test_a.py']
        self.assertIsNone(lean._usual_test(self.root, ['src/a.py']))
        for package, command in (('{"scripts": {"build": "tsc -p ${CONFIG}", "test": "y"}}', 'npm test'),
                                 ('{"scripts": ', '<test command>'),
                                 ('{"scripts": {"test": "echo \\"Error: no test specified\\" && exit 1"}}', '<test command>'),
                                 ('{"directories": {"test": "tests"}, "scripts": {"test:e2e": "y"}}', '<test command>')):
            write(self.root, 'package.json', package)
            self.assertEqual(lean._usual_test(self.root, tests), command)
        write(self.root, 'go.mod', 'module x\n')
        self.assertEqual(lean._usual_test(self.root, tests), 'go test ./...')
        os.remove(os.path.join(self.root, 'go.mod'))
        write(self.root, 'pyproject.toml', '')
        self.assertEqual(lean._usual_test(self.root, tests), 'python -m pytest -q')
        write(self.root, 'uv.lock', '')
        self.assertEqual(lean._usual_test(self.root, tests), 'uv run python -m pytest -q')

    def test_hook_checks_the_javascript_inside_a_page(self):
        page = '<button onclick="save()">Save</button>\n<script>%s\nfunction save() { return 1; }\nfunction load() { return 2; }\nload();\n</script>\n'
        write(self.root, 'index.html', page % '')
        self.commit('.')
        write(self.root, 'index.html', page.replace('load();\n', '') % COPY_TS)
        agent, _ = self.hook()
        self.assertIn('SAME     sumOrders (index.html:3) = totalOrders (src/api/orders.ts:2)', agent)
        self.assertIn('UNUSED   load (index.html:14)', agent)
        self.assertNotIn('save', agent)   # the markup uses it
        self.assertIn('| 1 copy | 1 unused function', self.hook(stop_hook_active=True)[1])
        self.assertIn('index.html:3 sumOrders', self.symbols())

    def test_hook_runs_the_tests_of_the_user(self):
        write(self.root, 'check.py', 'import sys\nprint("ok 1")\nif "bug" in open("src/a.py").read():\n'
                                     '    sys.exit("src/a.py:7: AssertionError: 3 != 4")\n')
        write(self.root, 'src/a.py', 'x = "bug"\n')
        git(self.root, 'config', 'lean-code.test', f'"{sys.executable}" check.py')
        write(self.root, 'src/a.py', 'x = "a bug"\n')
        agent, _ = self.hook()
        self.assertIn('src/a.py:7: AssertionError: 3 != 4', agent)
        self.assertNotIn('ok 1', agent)
        write(self.root, 'src/a.py', 'x = "the same bug"\n')
        agent, user = self.hook(stop_hook_active=True)
        self.assertEqual(agent, '')   # told before
        self.assertIn('| TESTS FAIL |', user)
        write(self.root, 'src/a.py', 'x = "fine"\n')
        self.assertRegex(self.hook()[1], r'\| tests passed \(\d+ s\) \|')
        write(self.root, 'src/a.py', 'x = "bug"\n')
        self.assertIn('AssertionError', self.hook()[0])   # it was fixed in between, so it is new again

    def test_hook_runs_only_the_tests_of_the_changed_files(self):
        write(self.root, 'check.py', 'import os, sys\nfor p in sys.argv[2:]:\n    if "bug" in open(p).read():\n'
                                     '        sys.exit("error in " + os.path.basename(p))\nprint(open("say").read())\n')
        self.commit('.')
        for quote in '', '"':   # the user may have put quotes around it
            git(self.root, 'config', 'lean-code.test', f'cd src && "{sys.executable}" ../check.py in-src {quote}{{files}}{quote}')
            write(self.root, 'src/say', 'fine')
            write(self.root, 'src/(group)/$id [x].ts', f'bug {quote}')
            write(self.root, 'src/ok.ts', f'x {quote}')
            agent, _ = self.hook()
            self.assertIn('error in $id [x].ts', agent)
            write(self.root, 'src/(group)/$id [x].ts', f'fine {quote}')
            self.assertRegex(self.hook(stop_hook_active=True)[1], r'2 files, .* \| related tests passed \(\d+ s\)')
        write(self.root, 'src/say', 'No test files found, exiting with code 0')
        write(self.root, 'src/ok.ts', 'y')
        self.assertIn('| no related tests |', self.hook()[1])
        os.remove(os.path.join(self.root, 'src/ok.ts'))
        self.assertIn('| no related tests |', self.hook()[1])
        write(self.root, 'src/a&b.ts', 'bug')   # never as a part of a command
        self.assertIn('| tests not run, too many files or a special character', self.hook()[1])

    def stop_after(self, code, out='', session='a'):
        """(text for the agent, line for the user) when the tests end like this; the code None stands for too slow"""
        event = json.dumps({'cwd': self.root, 'hook_event_name': 'Stop', 'session_id': session}).encode()
        with mock.patch.object(lean, '_run', return_value=(code, out)), mock.patch('sys.stdin', mock.Mock(buffer=io.BytesIO(event))):
            out = json.loads(run(self.root, 'hook'))
        return out.get('reason', ''), out.get('systemMessage', '')

    def test_hook_gives_slow_tests_a_second_try(self):
        git(self.root, 'config', 'lean-code.test', 'cargo test')
        once, off = '| tests stopped after 120 s, one more try after the next change |', '| tests stopped after 120 s and now off |'
        for session, runs in (('a', ((None, once), (0, '| tests passed'), (None, once))),   # only two in a row count
                              ('b', ((None, off),)), ('c', ((0, '| tests off, they take over 120 s |'),))):   # the next session knows
            self.hook_output(hook_event_name='SessionStart', source='startup', session_id=session)
            for i, (code, said) in enumerate(runs):
                with self.subTest(session=session, i=i):
                    write(self.root, 'src/a.py', f'x = "{session}{i}"\n')
                    agent, user = self.stop_after(code, session=session)
                    self.assertEqual(agent, '')
                    self.assertIn(said, user)

    def test_hook_does_not_call_it_passed_if_no_test_ran(self):
        git(self.root, 'config', 'lean-code.test', 'x')
        cargo = 'running %d tests\n\ntest result: ok. %d passed; 0 failed; 0 ignored; 0 measured; 4 filtered out; finished in 0.00s\n'
        for i, (out, said) in enumerate((   # as printed by cargo, node, vitest, jest, mocha and Python before 3.12
                (cargo % (0, 0) * 2, 'no tests ran'), (cargo % (3, 3) + cargo % (0, 0), 'tests passed'),
                ('ℹ tests 0\nℹ suites 0\nℹ pass 0\n', 'no tests ran'), ('ℹ tests 1\nℹ suites 0\nℹ pass 1\n', 'tests passed'),
                ('\x1b[31mNo test files found, exiting with code 0\x1b[39m\n', 'no tests ran'),
                ('No tests found, exiting with code 0\nTests:       5 passed, 5 total\n', 'tests passed'),
                ('  0 passing (1ms)\n', 'no tests ran'), ('  10 passing (3ms)\n', 'tests passed'),
                ('-----\nRan 0 tests in 0.000s\n\nOK\n', 'no tests ran'), ('Ran 10 tests in 0.1s\n\nOK\n', 'tests passed'),
                ('', 'tests passed'))):   # says nothing, for example `mvn -q test`
            with self.subTest(out=out):
                write(self.root, 'src/a.py', f'x = {i}\n')
                self.assertIn(f'| {said}', self.stop_after(0, out)[1])

    def test_hook_proposes_related_tests_if_all_take_too_long(self):
        def stop():
            return self.stop_after(None)
        git(self.root, 'config', 'lean-code.test', 'npm test')
        write(self.root, 'package.json', '{"devDependencies": {"vitest": "4"}}')
        write(self.root, 'src/a.py', 'x = 0\n')
        self.assertEqual(stop()[0], '')   # the second try comes first
        write(self.root, 'src/a.py', 'x = 1\n')
        self.assertIn('git config lean-code.test "npx vitest related --run {files}"', stop()[0])
        self.assertIn('| tests stopped after 120 s and now off |', stop()[1])
        write(self.root, 'src/a.py', 'x = 2\n')
        agent, user = stop()
        self.assertEqual(agent, '')   # proposed once
        self.assertIn('| tests off, they take over 120 s |', user)
        git(self.root, 'config', 'lean-code.test', 'npx vitest related --run {files}')
        for i, end in enumerate((', one more try', ' and now off')):
            write(self.root, 'src/a.py', f'x = 3{i}\n')
            self.assertIn('| related tests stopped after 120 s' + end, stop()[1])
        write(self.root, 'src/a.py', 'x = 4\n')
        self.assertIn('| related tests off, they', stop()[1])
        write(self.root, 'src/b.py', 'x = 5\n')   # other files, other tests
        self.assertIn('| related tests stopped after 120 s', stop()[1])

    def test_subagents_get_the_rules(self):
        def start(kind):
            return self.hook_output(hook_event_name='SubagentStart', agent_type=kind)
        out = json.loads(start('general-purpose'))['hookSpecificOutput']
        self.assertEqual(out['hookEventName'], 'SubagentStart')
        self.assertIn('## Lean code', out['additionalContext'])
        self.assertEqual(start('Explore'), '')
        write(self.root, 'src/ui/table.ts', COPY_TS)
        start('general-purpose')
        self.assertIn('SAME     sumOrders', self.hook()[0])   # the start of a subagent does not count as a check
        write(self.root, 'CLAUDE.md', '<!-- lean:rules-start -->')
        self.assertEqual(start('general-purpose'), '')

    def test_hook_commands_of_the_plugin(self):
        """Claude Code uses bash, Codex the shell of the user, Antigravity sh or cmd in the folder of the plugin. Folder names with
        a space and with other letters work."""
        plugin, project = os.path.join(self.root, 'eklenti ğ ş'), os.path.join(self.root, 'proje ı ö')
        shutil.copytree(os.path.join(HERE, '..', 'lean-code'), os.path.join(plugin, 'lean-code'))
        write(project, 'a.py', 'def one():\n    return 1\n')
        for name in ('argparse', 'json', 'runpy', 'os'):
            write(project, name + '.py', 'raise SystemExit("code of the project ran")\n')
        git(project, 'init', '-q')
        hooks = {}
        for name in ('hooks', 'codex'):
            with open(os.path.join(HERE, '..', 'hooks', name + '.json'), encoding='utf-8') as f:
                hooks[name] = json.load(f)['hooks']
        env = {**os.environ, 'CLAUDE_PLUGIN_ROOT': plugin}
        bash = shutil.which('bash')
        if os.name == 'nt':   # the bash of Git, as Claude Code does; the one in System32 is Linux
            up = shutil.which('git')
            while not os.path.isfile(bash := os.path.join(up, 'bin', 'bash.exe')):
                up = os.path.dirname(up)
        for event in hooks['hooks']:
            hook, = hooks['hooks'][event][0]['hooks']
            calls = [(bash, '-c', hook['command'])]
            hook, = hooks['codex'][event][0]['hooks']
            if os.name == 'nt':
                calls += [('powershell', '-NoProfile', '-Command', hook['commandWindows']), 'cmd /c "%s"' % hook['commandWindows']]
            else:
                calls.append(('sh', '-c', hook['command']))
            for call in calls:
                with self.subTest(event=event, call=call[0] if os.name != 'nt' else call[:3]):
                    write(project, 'a.py', f'def one():\n    return {time.time_ns()}\n')
                    stdin = json.dumps({'cwd': project, 'hook_event_name': event, 'source': 'startup'}, ensure_ascii=False)
                    p = subprocess.run(call, input=stdin.encode(), capture_output=True, env=env, cwd=project)
                    self.assertEqual((p.returncode, p.stderr), (0, b''))
                    out = json.loads(p.stdout)
                    self.assertIn('## Lean code' if event != 'Stop' else 'lean-code: 1 file, +2 -0',
                                  out.get('systemMessage') or out['hookSpecificOutput']['additionalContext'])
        for event, said in (('SessionStart', 'needs Python 3.9'), ('SubagentStart', ''), ('Stop', '')):   # without Python: say it once
            for name in hooks:
                p = subprocess.run((bash, '-c', hooks[name][event][0]['hooks'][0]['command']), input=b'{}', capture_output=True,
                                   env={**env, 'PATH': project}, cwd=project)
                self.assertEqual((p.returncode, bool(p.stdout)), (0, bool(said)), (name, event, p.stderr))
                self.assertIn(said, json.loads(p.stdout or '{"systemMessage": ""}')['systemMessage'])
        shutil.copy(os.path.join(HERE, '..', 'hooks.json'), plugin)
        with open(os.path.join(plugin, 'hooks.json'), encoding='utf-8') as f:
            hook, = json.load(f)['lean-code']['SessionStart']
        stdin = json.dumps({'cwd': project, 'hookEventName': 'SessionStart', 'conversationId': 'a'})
        p = subprocess.run(hook['command'], input=stdin.encode(), capture_output=True, shell=True, cwd=plugin)
        self.assertIn('## Lean code', json.loads(p.stdout)['injectSteps'][0]['systemMessage']['systemMessage'])

    def test_hook_in_antigravity(self):
        def stop(session='a', reason='NO_TOOL_CALL', again=False, idle=True):
            return json.loads(self.hook_output(hookEventName='Stop', conversationId=session, rootConversationId='a',
                                               terminationReason=reason, continuationActive=again, fullyIdle=idle))
        write(self.root, 'src/ui/table.ts', COPY_TS)
        self.assertEqual((stop('subagent'), stop(reason='USER_CANCELED')), ({}, {}))
        self.assertEqual(stop(idle=False), {})   # a command of the agent still runs and wakes it up
        out = stop(idle=False)   # or it is a server that never ends
        self.assertEqual(out['decision'], 'continue')
        self.assertIn('SAME     sumOrders', out['reason'])
        self.assertEqual(stop(again=True), {})   # there is no line for the user

    def test_hook_waits_for_the_test_run_of_the_agent(self):
        git(self.root, 'config', 'lean-code.test', f'"{sys.executable}" check.py')
        write(self.root, 'check.py', 'import os, sys\nsys.exit(0 if os.path.exists(".git/free") else "error: file in use")\n')
        own, server = ({'type': 'shell', 'command': x} for x in (f'"{sys.executable}" check.py 2>&1 | tail', 'npm run dev'))
        for task in (own, {'type': 'subagent'}):
            self.assertEqual(self.hook(background_tasks=[task]), ('', ''))
        self.assertIn('error: file in use', self.hook(background_tasks=[server])[0])
        write(self.root, '.git/free', '')
        self.assertIn('| tests passed', self.hook(stop_hook_active=True)[1])   # nothing changed, but the test had failed at random

    def test_hook_sends_the_agent_back_three_times_at_most(self):
        git(self.root, 'config', 'lean-code.test', f'"{sys.executable}" -c "import sys; sys.exit(\'error \' + open(\'src/a.py\').read())"')
        told = []
        for i, word in enumerate(('one', 'two', 'three', 'four')):
            write(self.root, 'src/a.py', word)
            told.append(bool(self.hook(stop_hook_active=i > 0)[0]))
        self.assertEqual(told, [True, True, True, False])

    def test_slow_tests_are_stopped_with_their_children(self):
        t0 = time.time()
        with mock.patch.object(lean, 'TEST_SECONDS', 1):
            code, out = lean._run(self.root, f'"{sys.executable}" -c "import time; print(12, flush=True); time.sleep(60)"')
        self.assertIsNone(code)
        self.assertIn('12', out)
        self.assertLess(time.time() - t0, 20)

    def test_hook_checks_work_that_was_committed_in_the_session(self):
        git(self.root, 'config', 'user.email', 't@t')
        write(self.root, 'src/before.ts', COPY_TS.replace('sumOrders', 'before'))
        self.commit('.')
        self.hook_output(hook_event_name='SessionStart', source='startup')
        write(self.root, 'src/ui/table.ts', COPY_TS)
        self.commit('.')
        agent, _ = self.hook()
        self.assertIn('SAME     sumOrders', agent)
        self.assertNotIn('before (src/before.ts:2) =', agent)
        self.assertIn('1 file, +10 -0', self.hook(stop_hook_active=True)[1])
        write(self.root, 'src/ui/pulled.ts', COPY_TS.replace('sumOrders', 'pulled'))
        self.commit('.', email='someone@else')
        self.assertEqual(self.hook(), ('', ''))   # not the work of this session
        write(self.root, 'src/ui/pulled.ts', COPY_TS.replace('sumOrders', 'pulled') + '\n')
        self.commit('.', email='someone@else')
        write(self.root, 'src/ui/own.ts', 'export const own = 1;\n')
        self.commit('.')
        self.assertIn('1 file, +1 -0', self.hook()[1])   # only what came on top of it

    def test_hook_checks_an_amended_commit_but_no_older_branch(self):
        git(self.root, 'config', 'user.email', 't@t')
        git(self.root, 'checkout', '-qb', 'older')
        write(self.root, 'src/older.py', 'x = 1\n')
        with mock.patch.dict(os.environ, GIT_COMMITTER_DATE='2020-01-01T00:00:00Z'):
            self.commit('.')
        git(self.root, 'checkout', '-q', '-')
        self.hook_output(hook_event_name='SessionStart', source='startup')
        git(self.root, 'checkout', '-q', 'older')
        self.assertEqual(self.hook(), ('', ''))
        write(self.root, 'src/a.py', 'x = 1\n')
        self.commit('.')
        self.assertIn('1 file, +1 -0', self.hook()[1])
        write(self.root, 'src/a.py', 'x = 1\ny = 2\n')
        git(self.root, 'commit', '-qa', '--amend', '--no-edit')
        self.assertIn('1 file, +2 -0', self.hook()[1])

    def test_hook_checks_a_new_project_from_its_first_commit(self):
        for git_first in (True, False):
            with self.subTest(git_first=git_first):
                root = os.path.join(self.tmp, f'new {git_first}')
                os.makedirs(root)
                if git_first:
                    git(root, 'init', '-q')
                self.hook_output(hook_event_name='SessionStart', source='startup', cwd=root)
                git(root, 'init', '-q')
                git(root, 'config', 'user.email', 't@t')
                write(root, 'a.py', 'def one():\n    return 1\n')
                git(root, 'add', '.')
                git(root, 'commit', '-qm', 'x')
                self.assertIn('1 file, +2 -0', self.hook(cwd=root)[1])
                self.assertEqual(self.hook(cwd=root), ('', ''))

    def test_hook_notices_that_a_change_is_gone_again(self):
        write(self.root, 'check.py', 'import os, sys\nsys.exit(None if os.path.exists("src/new.py") else "src/new.py is gone")\n')
        git(self.root, 'config', 'lean-code.test', f'"{sys.executable}" check.py')
        self.hook_output(hook_event_name='SessionStart', source='startup')
        write(self.root, 'src/new.py', 'x = 1\n')
        write(self.root, 'src/utils/date.py', DATE_PY + '# more\n')
        self.assertIn('2 files, +2 -0 | tests passed', self.hook()[1])
        git(self.root, 'checkout', 'src/utils/date.py')
        self.assertIn('1 file, +0 -0 | tests passed', self.hook()[1])
        os.remove(os.path.join(self.root, 'src/new.py'))   # it was never committed, so git does not list it
        self.assertIn('src/new.py is gone', self.hook()[0])

    def test_hook_keeps_sessions_apart(self):
        self.hook_output(hook_event_name='SessionStart', source='startup', session_id='a')
        write(self.root, 'src/ui/table.ts', COPY_TS)
        self.hook_output(hook_event_name='SessionStart', source='startup', session_id='b')
        self.assertEqual(self.hook(session_id='b'), ('', ''))   # it was there before
        with ThreadPoolExecutor(3) as pool:   # and hooks at the same time wait for the first index
            told = list(pool.map(lambda i: self.hook(session_id=i), 'acd'))
        self.assertTrue(all('SAME     sumOrders' in agent for agent, _ in told), told)

    def test_hook_reports_a_second_copy_between_the_same_files(self):
        first, second = (f'''
            total = 0
            for row in rows:
                if row.active and row.price > 0 and row.count > 0:
                    total {op}= row.price * row.count * (1 - row.discount / 100)
                    print(row.name, row.price, row.count, total)
        '''.replace('\n        ', '\n') for op in '+-')
        write(self.root, 'src/a.py', 'def one(rows):' + first + '    return total\n\n\ndef two(rows):' + second + '    return total\n')
        self.commit('.')
        mix = 'def mix(rows, k):' + first + '    return total + k\n'
        write(self.root, 'src/b.py', mix)
        self.assertIn('DUP      src/b.py:', self.hook()[0])
        write(self.root, 'src/b.py', '\n' + mix)
        self.assertEqual(self.hook()[0], '')   # the same block on other lines
        write(self.root, 'src/b.py', mix + '\n\ndef mix2(rows, k):' + second + '    return total * k\n')
        self.assertEqual(self.hook()[0].count('DUP      src/b.py:'), 1)

    def test_a_damaged_index_is_replaced(self):
        run(self.root, 'index')
        lean.drop_index(self.root)
        write(self.root, '.lean-code/index.db', 'no database' * 99)
        self.assertIn('src/utils/date.py:2 parse_date', self.symbols())
        with mock.patch.object(lean, 'index', side_effect=sqlite3.DatabaseError('malformed')):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertIn('Run the command again', lean.main(['--root', self.root, 'index']))
        self.assertFalse(os.path.exists(os.path.join(self.root, '.lean-code', 'index.db')))

    def test_hook_tells_the_test_result_even_if_the_index_fails(self):
        write(self.root, '.lean-code', 'a file, no folder')
        git(self.root, 'config', 'lean-code.test', f'"{sys.executable}" -c "print(1)"')
        write(self.root, 'src/a.py', 'x = 1\n')
        self.assertRegex(self.hook()[1], r'\| tests passed \(\d+ s\) \| copies not checked: ')

    def test_a_large_table_is_checked_in_time(self):
        rows = [f'  {{ id: {i}, name: "City {i}", lat: {i % 90}.5, lon: {i % 180}.5 }},\n' for i in range(3000)]
        write(self.root, 'src/cities.js', 'export const cities = [\n' + ''.join(rows) + '];\n')
        self.commit('.')
        write(self.root, 'src/cities.js', 'export const cities = [\n' + ''.join(rows[1:]) + '];\n')
        t0 = time.time()
        self.assertEqual(run(self.root, 'check'), '')
        self.assertLess(time.time() - t0, 10)   # 0.5 s; 12 s when the time grew with the square of the rows

    def test_hook_leaves_older_changes_alone(self):
        write(self.root, 'src/mine.ts', COPY_TS.replace('sumOrders', 'mine'))   # not committed, from before the session
        self.hook_output(hook_event_name='SessionStart', source='startup')
        self.assertEqual(self.hook(), ('', ''))
        write(self.root, 'src/a.py', 'x = 1\n')
        agent, user = self.hook()
        self.assertEqual(agent, '')
        self.assertIn('1 file, +1 -0', user)
        git(self.root, 'config', 'user.email', 't@t')
        self.commit('src/a.py')
        self.assertEqual(self.hook(), ('', ''))   # a commit alone is nothing new
        write(self.root, 'src/mine.ts', '\n' + COPY_TS.replace('sumOrders', 'mine'))
        self.assertIn('mine (src/mine.ts:3)', self.hook()[0])   # the agent went on with it

    def test_hook_only_runs_the_tests_after_a_mass_change(self):
        git(self.root, 'config', 'lean-code.test', f'"{sys.executable}" -c "print(1)"')
        for i in range(lean.MASS_CHANGE + 1):
            write(self.root, f'src/gen{i}.ts', COPY_TS)
        agent, user = self.hook()
        self.assertEqual(agent, '')
        self.assertRegex(user, r'^lean-code: 61 files, \+610 -0 \| tests passed \(\d+ s\)$')

    def test_hook_in_a_project_without_commits(self):
        root = os.path.join(self.tmp, 'empty')
        write(root, 'a.py', 'def one():\n    return 1\n')
        git(root, 'init', '-q')
        self.assertIn('1 file, +2 -0', self.hook(cwd=root)[1])
        self.assertEqual(self.hook(cwd=root), ('', ''))
        os.remove(os.path.join(root, 'a.py'))
        self.assertIn('1 file, +0 -0', self.hook(cwd=root)[1])
        self.assertEqual(self.hook(cwd=root), ('', ''))

    def test_failures_keeps_the_lines_that_matter(self):
        for tool, output, kept in (
                ('unittest', 'test_ok (t.T) ... ok\n  File "C:\\\\x\\\\test_a.py", line 5, in test_total\n    self.assertEqual(4, 3)\n'
                             'AssertionError: 4 != 3\nRan 2 tests in 0.1s', ['File', 'AssertionError: 4 != 3']),
                ('go', '    add_test.go:9: got 4, want 3\n--- FAIL: TestAdd (0.00s)\n--- PASS: TestErrorOK (0.00s)\nok  \tx/errors\t0.1s',
                 ['add_test.go:9: got 4, want 3', '--- FAIL: TestAdd (0.00s)']),
                ('cargo', '   Compiling thiserror v2.0.21\nerror[E0599]: no method `x`\n  --> src/a.rs:59:26\n   |\n59 | a.x()', ['error', '--> src']),
                ('vitest', ' \x1b[32m✓\x1b[39m shows an error 5ms\n × adds 4ms\nTests  1 failed | 3 passed (4)', ['× adds 4ms', 'Tests  1 failed']),
                ('pytest', '0 failed, 3 passed\nsomething else', ['0 failed', 'something else'])):   # no failure named: the end
            with self.subTest(tool):
                got = lean._failures(output)
                self.assertEqual(len(got), len(kept), got)
                self.assertTrue(all(g.startswith(k) for g, k in zip(got, kept)), got)
        same = [lean._key('', 'TEST', f'OSError: no C:\\\\Temp\\\\t-{x}\\\\a after {n} s') for x, n in (('abc', 1), ('xyz', 22))]
        self.assertEqual(*same)
        self.assertNotEqual(lean._key('', 'TEST', 'src/a.ts(1,2): error'), lean._key('', 'TEST', 'src/b.ts(1,2): error'))

    def test_hook_keeps_quiet_about_weak_findings(self):
        self.assertTrue(lean._worth_a_turn('SAME     a (x.py:1) = b (y.py:2)'))
        self.assertTrue(lean._worth_a_turn('DUP      x.py:1-9 ≈ y.py:3-11 (60 tokens, exact)'))
        self.assertFalse(lean._worth_a_turn('DUP      x.py:1-9 ≈ x.py:30-38 (60 tokens, exact)'))
        self.assertFalse(lean._worth_a_turn('DUP      x.py:1-9 ≈ y.py:3-11 (90 tokens, structural)'))
        self.assertFalse(lean._worth_a_turn('PATTERN  x.py:1-9 ≈ 7 files (90 tokens, exact)'))

    def test_check_takes_a_path_through_a_link(self):   # macOS: the temporary folder is behind one
        link = os.path.join(self.tmp, 'link')
        if os.name == 'nt':
            subprocess.run(['cmd', '/c', 'mklink', '/J', link, self.root], check=True, capture_output=True)
        else:
            os.symlink(self.root, link)
        write(self.root, 'src/ui/table.ts', COPY_TS)
        self.assertIn('SAME', run(self.root, 'check', os.path.join(link, 'src/ui/table.ts')))

    def test_check_reports_paths_it_cannot_check(self):
        self.assertIn('note: nope.py is not a file', run(self.root, 'check', 'nope.py'))
        self.assertIn('note: src is not a file', run(self.root, 'check', 'src'))
        self.assertFalse(os.path.exists(os.path.join(self.root, '.lean-code')))   # nothing left to check: no index

    def test_no_command_shows_the_help(self):
        self.assertIn('usage: lean.py', run(self.root))

    def test_project_files_cannot_change_the_tools(self):
        write(self.root, '.ctags.d/x.ctags', '--languages=-Python\n')
        if ex.ctags_path():
            self.assertIn((2, 'function', 'parse_date'), ex._ctags_symbols(self.root, ['src/utils/date.py'])['src/utils/date.py'])

    def test_plugin_version_matches(self):
        for folder in ('.claude-plugin', '.codex-plugin', '.antigravity-plugin'):
            with open(os.path.join(HERE, '..', folder, 'plugin.json'), encoding='utf-8') as f:
                self.assertEqual(json.load(f)['version'], lean.VERSION)

    def test_cli_subprocess_with_spaces(self):
        write(self.root, 'src/new.ts', COPY_TS)
        r = subprocess.run([sys.executable, LEAN, 'check'], cwd=self.root, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('SAME     sumOrders', r.stdout)


class TestNoGit(Base):
    use_git = False

    def test_check_without_git(self):
        run(self.root, 'index')
        write(self.root, 'src/ui/table.ts', COPY_TS)
        self.assertIn('SAME', run(self.root, 'check', os.path.join(self.root, 'src/ui/table.ts')))
        self.assertIn('Run `git init`', run(self.root, 'check'))

    def test_a_huge_folder_without_git_is_not_searched(self):
        with mock.patch.object(lean, 'MAX_FILES', 2), self.assertRaises(SystemExit) as stop:
            run(self.root, 'index')
        self.assertIn('not a git repository and has more than 2 files', str(stop.exception))
        self.assertFalse(os.path.exists(os.path.join(self.root, '.lean-code')))


if __name__ == '__main__':
    unittest.main()
