#!/usr/bin/env python3
"""A/B harness: does the lean-code skill help a headless coding agent? Stdlib only (diff metrics need lizard).

  ab.py setup  --cache DIR                 clone pinned repos and install dependencies
  ab.py verify --cache DIR --refs DIR      hidden tests fail untouched and pass with reference patches
  ab.py run    --cache DIR --skill-dir DIR --out runs.jsonl [--arms off,plugin] [--tasks a,b] [--models haiku] [--runs 3]
  ab.py report runs.jsonl [more.jsonl ...]

Arms: off = nothing; line = one line in CLAUDE.md that asks for a test run; on = skill folder + rules block; rules = rules
block only; plugin = this repository as a plugin (rules and guard, which gets the command of the project's own tests); any
other name = a plugin from --plugin NAME=DIR.
"""
import argparse
import csv
import json
import math
import os
import random
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent / 'tasks'
CONFIG = json.loads((HERE / 'tasks.json').read_text(encoding='utf-8'))
TASKS = {t['id']: t for t in CONFIG['tasks']}
TOOLS = 'Bash,Read,Edit,Write,Glob,Grep,Skill'
NOT_CODE = ['CLAUDE.md', 'AGENTS.md', '.claude', '.lean-code', 'node_modules', '*.lock', '*-lock.json']
TEST_COMMAND = re.compile(r'\b(?:pytest|unittest|vitest|(?:npm|yarn)(?: run)? test|cargo (?:test|nextest))\b')
TEST_PATH = re.compile(r'(^|/)(tests?|__tests__)/|(^|/)test_|_tests?\.|\.test\.')
TOKENS = ('input', 'output', 'cache_read', 'cache_creation')
# Outside the user profile: Claude Code reads CLAUDE.md / .claude from every parent of the working directory.
DEFAULT_WORK = Path(os.environ.get('PUBLIC') or '/tmp') / 'lean-ab'


def sh(cmd, cwd=None, env=None, check=True, timeout=1800, **kw):
    cmd = [str(c) for c in cmd]
    cmd[0] = shutil.which(cmd[0], path=(env or os.environ).get('PATH')) or cmd[0]
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, encoding='utf-8', errors='replace',
                       timeout=timeout, **kw)
    if check and r.returncode:
        raise RuntimeError(f'{" ".join(cmd[:4])}: exit {r.returncode}: {(r.stderr or r.stdout)[-800:]}')
    return r


def git(cwd, *args, **kw):
    return sh(['git', '-c', 'user.name=ab', '-c', 'user.email=ab@localhost', '-c', 'core.autocrlf=false',
               '-c', 'core.longpaths=true', *args], cwd=cwd, **kw).stdout


def venv_bin(cache, repo):
    return cache / f'venv-{repo}' / ('Scripts' if os.name == 'nt' else 'bin')


# ---------------------------------------------------------------- setup and working copies

def setup(cache):
    for name, repo in CONFIG['repos'].items():
        base = cache / 'base' / name
        if (base / '.git' / 'ab-ready').exists():
            continue
        clone = cache / repo['url'].rsplit('/', 1)[1].removesuffix('.git')
        if not clone.exists():
            git(cache, 'clone', '-q', repo['url'], clone)
        shutil.rmtree(base, ignore_errors=True)
        base.mkdir(parents=True)
        tar = cache / f'{name}.tar'
        tree = repo['commit'] + (':' + repo['subdir'] if repo.get('subdir') else '')
        git(clone, 'archive', '-o', tar, tree)
        with tarfile.open(tar) as t:
            t.extractall(base, filter='data')
        tar.unlink()
        git(base, 'init', '-q')
        git(base, 'config', 'core.autocrlf', 'false')
        git(base, 'add', '-A')
        git(base, 'commit', '-qm', 'initial')
        py = venv_bin(cache, name) / ('python.exe' if os.name == 'nt' else 'python')
        if repo.get('venv'):
            sh([sys.executable, '-m', 'venv', cache / f'venv-{name}'])
        for cmd in repo['setup']:
            sh([c.replace('{venvpy}', str(py)).replace('{base}', str(base)) for c in cmd], cwd=base)
        for src, dst in repo.get('copy', ()):   # its own tests need them too
            shutil.copy(base / src, base / dst)
        fine, log = own_tests(cache, name, base)   # also builds what `warm` copies into the runs
        if not fine:
            sys.exit(f"{name}: its own tests fail before any change\n{log}")
        (base / '.git' / 'ab-ready').write_text('')
        print('ready:', name)


def make_copy(cache, work, task):
    name = task['repo']
    repo = CONFIG['repos'][name]
    # Neutral folder names: the agent must not be able to tell which arm it is in.
    copy = work / 'runs' / uuid.uuid4().hex[:8] / name
    copy.parent.mkdir(parents=True)
    git(work, 'clone', '-q', '--no-hardlinks', '-c', 'core.autocrlf=false', cache / 'base' / name, copy)
    for d in repo.get('link', ()):
        src, dst = cache / 'base' / name / d, copy / d
        if os.name == 'nt':
            sh(['cmd', '/c', 'mklink', '/J', dst, src])
        else:
            dst.symlink_to(src, target_is_directory=True)
    for src, dst in repo.get('copy', ()):
        shutil.copy(copy / src, copy / dst)
    for d in repo.get('warm', ()):   # build results, as in a project that somebody works on
        shutil.copytree(cache / 'base' / name / d, copy / d)
    return copy


def run_env(cache, repo, copy):
    env = {k: v for k, v in os.environ.items() if not (k.startswith('CLAUDE'))}
    env['CLAUDE_CODE_DISABLE_AUTO_MEMORY'] = '1'
    if CONFIG['repos'][repo].get('venv'):
        env['PATH'] = str(venv_bin(cache, repo)) + os.pathsep + env['PATH']
        env['PYTHONPATH'] = str(copy)
    return env


def own_tests(cache, repo, copy):
    """Do the project's own tests pass, together with what the agent changed in them? The command is the one of the guard."""
    for _ in range(2):   # tests with a time limit can fail on a busy computer
        try:
            r = subprocess.run(CONFIG['repos'][repo]['suite'], shell=True, cwd=copy, env={**run_env(cache, repo, copy), 'CI': '1'},
                               timeout=900, stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', errors='replace')
        except subprocess.TimeoutExpired:
            return False, 'timeout'
        if r.returncode == 0:
            break
    return r.returncode == 0, (r.stdout + r.stderr)[-1500:]


def hidden_test(cache, task, copy, command='test'):
    shutil.copytree(HERE / 'tests' / task['id'], copy, dirs_exist_ok=True)
    try:
        r = sh(task[command], cwd=copy, env=run_env(cache, task['repo'], copy), check=False, timeout=900)
    except subprocess.TimeoutExpired:
        return False, 'timeout'
    return r.returncode == 0, (r.stdout + r.stderr)[-1500:]


def drop_build(task, copy):
    for d in CONFIG['repos'][task['repo']].get('drop_after', ()):
        shutil.rmtree(copy / d, ignore_errors=True)


def verify(a):
    bad = 0
    for task in (TASKS[i] for i in a.tasks):
        copy = make_copy(a.cache, a.work, task)
        before, log = hidden_test(a.cache, task, copy)
        git(copy, 'checkout', '-q', '.')
        git(copy, 'apply', '--whitespace=nowarn', a.refs / f'{task["id"]}.patch')
        after, log2 = hidden_test(a.cache, task, copy)
        if after and 'scale' in task:
            after, log2 = hidden_test(a.cache, task, copy, 'scale')
        drop_build(task, copy)
        ok = not before and after
        bad += not ok
        print(task['id'], 'ok' if ok else f'BAD untouched_passes={before} reference_passes={after}', flush=True)
        if not ok:
            print(log if before else log2)
    return 1 if bad else 0


# ---------------------------------------------------------------- one agent run

def claude_cmd(a, task, arm, model, copy, hook_log):
    plugin = a.plugins.get(arm)
    skill = (plugin or copy / '.claude' / 'skills') / 'lean-code'
    fwd, back = skill.as_posix(), str(skill)
    scripts = ['.claude/skills/lean-code/scripts/lean.py', f'{fwd}/scripts/lean.py',
               f'{back}/scripts/lean.py', str(skill / 'scripts' / 'lean.py')]
    allow = ['Read', 'Glob', 'Grep', 'Edit', 'Write', 'Skill',
             'Bash(git status:*)', 'Bash(git diff:*)', 'Bash(git log:*)',
             'Bash(echo:*)', 'Bash(head:*)', 'Bash(tail:*)',   # agents pipe allowed commands into these
             *(f'Bash({py} {q}{s}{q}:*)' for py in ('python', 'py') for q in ('', '"') for s in scripts),
             *CONFIG['repos'][task['repo']]['allow']]
    # A logging-only hook: it records every CLAUDE.md / rules file the session loads, as proof of isolation.
    log_py = (f'"{Path(sys.executable).as_posix()}" -c '
              f'"import sys;open(sys.argv[1],\'ab\').write(sys.stdin.buffer.read()+bytes([10]))" "{hook_log.as_posix()}"')
    settings = {'hooks': {'InstructionsLoaded': [{'hooks': [{'type': 'command', 'command': log_py}]}]}}
    settings_file = hook_log.with_suffix('.settings.json')
    settings_file.write_text(json.dumps(settings), encoding='utf-8')
    return ['claude', '-p', '--model', model, '--effort', 'medium', '--output-format', 'stream-json', '--verbose',
            '--include-hook-events', '--no-session-persistence', '--max-budget-usd', str(a.budget),
            *(['--plugin-dir', str(plugin)] if plugin else []),
            '--setting-sources', 'project', '--strict-mcp-config', '--settings', str(settings_file),
            '--permission-mode', 'acceptEdits', '--tools', TOOLS, '--allowedTools', *allow]


def parse_stream(text):
    """Metrics that come from the stream-json log."""
    m = {'skill_triggered': False, 'hooks': [], 'guard': []}   # guard: what it told the agent
    calls, failed = {}, set()   # tool_use id -> lean.py command; ids whose call was denied or failed
    tests = None   # commands of the agent that ran tests after its last edit
    for line in text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('type') == 'system' and e.get('subtype') == 'init':
            m['init'] = {k: e.get(k) for k in ('claude_code_version', 'model', 'skills', 'agents', 'plugins',
                                               'mcp_servers', 'tools', 'memory_paths', 'output_style')}
        elif e.get('type') == 'system' and str(e.get('subtype')).startswith('hook_'):
            m['hooks'] = sorted({*m['hooks'], e.get('hook_name') or e.get('hook_event') or '?'})
            if e.get('subtype') == 'hook_response' and e.get('hook_event') == 'Stop' and (e.get('stdout') or '')[:1] == '{':
                answer = json.loads(e['stdout'])
                m['guard'] += [answer['reason']] if 'reason' in answer else []
                m['guard_line'] = answer.get('systemMessage')
        elif e.get('type') == 'rate_limit_event':
            info = e.get('rate_limit_info', {})
            m['paid'] = bool(info.get('isUsingOverage'))
            m['usage'] = {k: v.get('utilization') for k, v in info.get('unifiedWindows', {}).items()}
        elif e.get('type') == 'assistant':
            for c in e['message']['content']:
                if c.get('type') != 'tool_use':
                    continue
                arg = c.get('input', {})
                cmd = arg.get('command', '')
                if c['name'] == 'Skill' and 'lean-code' in json.dumps(arg) or 'lean.py' in cmd:
                    m['skill_triggered'] = True
                if c['name'] in ('Edit', 'Write'):
                    tests = []
                elif tests is not None and TEST_COMMAND.search(cmd):
                    tests.append(cmd)
                calls[c.get('id')] = cmd
        elif e.get('type') == 'user' and isinstance(e['message']['content'], list):
            failed |= {c.get('tool_use_id') for c in e['message']['content'] if c.get('is_error')}
        elif e.get('type') == 'result':   # a second one follows if a command in the background ends after the first
            usage = list((e.get('modelUsage') or {}).values())
            for key, camel, snake in (('input', 'inputTokens', 'input_tokens'),
                                      ('output', 'outputTokens', 'output_tokens'),
                                      ('cache_read', 'cacheReadInputTokens', 'cache_read_input_tokens'),
                                      ('cache_creation', 'cacheCreationInputTokens', 'cache_creation_input_tokens')):
                m[key] = sum(u.get(camel, 0) for u in usage) if usage else e.get('usage', {}).get(snake, 0)
            m['turns'] = m.get('turns', 0) + e.get('num_turns', 0)
            m['seconds'] = m.get('seconds', 0) + e.get('duration_ms', 0) / 1000
            m.setdefault('denials', []).extend(d.get('tool_input', {}).get('command') or d.get('tool_name')
                                               for d in e.get('permission_denials') or [])
            m.update(cost=e.get('total_cost_usd'), result=e.get('subtype'))
    m['tested'] = None if tests is None else any(cmd not in m.get('denials', ()) for cmd in tests)
    for verb in ('find', 'check'):
        rx = r'lean\.py["\']?\s+(?:--root\s+\S+\s+)?%s\b' % verb
        m[f'{verb}_calls'] = sum(len(re.findall(rx, cmd)) for i, cmd in calls.items() if i not in failed)
    return m


def changed_functions(copy, added):
    """Cyclomatic complexity of the functions that contain an added line."""
    files = [str(copy / p) for p in added if not TEST_PATH.search(p) and (copy / p).is_file()]
    if not files:
        return []
    out = sh([sys.executable, '-m', 'lizard', '--csv', *files], cwd=HERE, check=False).stdout
    ccn = []
    for row in csv.reader(out.splitlines()):
        path = Path(row[6]).relative_to(copy).as_posix()
        if any(int(row[9]) <= n <= int(row[10]) for n in added[path]):
            ccn.append(int(row[1]))
    return ccn


def diff_metrics(copy, task):
    git(copy, 'add', '-A')
    spec = ['--cached', 'HEAD', '--no-renames', '--', '.', *(f':(exclude){p}' for p in NOT_CODE)]
    lines = code_lines = 0
    for row in git(copy, 'diff', '--numstat', *spec).splitlines():
        n, _, path = row.split('\t', 2)
        if n != '-':
            lines += int(n)
            code_lines += 0 if TEST_PATH.search(path) else int(n)
    added, text, path, number = {}, [], None, 0
    for row in git(copy, 'diff', '-U0', *spec).splitlines():
        if row.startswith('+++ '):
            path = row[6:] if row.startswith('+++ b/') else None
        elif row.startswith('@@'):
            number = int(re.search(r'\+(\d+)', row)[1])
        elif row.startswith('+') and path:
            added.setdefault(path, []).append(number)
            text.append(row[1:])
            number += 1
    text = '\n'.join(text)
    ccn = changed_functions(copy, added)
    # Reused = referenced by the added lines and not (re)defined there.
    reused = [s for s in task['expected'] if re.search(rf'\b{s}\b', text)
              and not re.search(rf'\b(def|fn|function|class|const|trait)\s+{s}\b', text)]
    return {'added_lines': lines, 'added_code_lines': code_lines, 'files_changed': sorted(added),
            'ccn_mean': round(statistics.mean(ccn), 2) if ccn else None, 'ccn_max': max(ccn, default=None),
            'reused': bool(reused) if task['expected'] else None}


def one_run(a, task, arm, model, n):
    copy = make_copy(a.cache, a.work, task)
    env = run_env(a.cache, task['repo'], copy)
    lean = a.skill_dir / 'scripts' / 'lean.py'
    if arm == 'line':
        (copy / 'CLAUDE.md').write_text('Before you finish, run all tests of this project and fix what your change broke:\n\n'
                                        f'    {CONFIG["repos"][task["repo"]]["suite"]}\n', encoding='utf-8')
    if arm in ('on', 'rules'):
        sh([sys.executable, lean, '--root', copy, 'install', '--target', 'CLAUDE.md',
            *(['--link', 'claude', '--copy'] if arm == 'on' else [])], cwd=copy)
    if arm in a.plugins and (a.plugins[arm] / 'lean-code').is_dir():
        git(copy, 'config', 'lean-code.test', CONFIG['repos'][task['repo']]['suite'])
    git(copy, 'add', '-A')
    git(copy, 'commit', '-q', '--allow-empty', '-m', 'setup')

    name = f'{task["id"]}-{arm}-{model}-{n}'
    log = a.work / 'logs' / f'{name}.jsonl'
    hook_log = a.work / 'logs' / f'{name}.memory.jsonl'
    hook_log.unlink(missing_ok=True)
    cmd = claude_cmd(a, task, arm, model, copy, hook_log)
    if a.dry_run:
        print(name, copy, subprocess.list2cmdline(cmd), sep='\n  ')
        return None
    with open(log, 'w', encoding='utf-8') as out:
        exe = shutil.which('claude')
        err = subprocess.run([exe, *cmd[1:]], cwd=copy, env=env, input=task['prompt'], stdout=out,
                             stderr=subprocess.PIPE, encoding='utf-8', errors='replace', timeout=1800).stderr
    m = parse_stream(log.read_text(encoding='utf-8'))
    if 'result' not in m or m['result'] not in ('success', 'error_max_turns', 'error_max_budget_usd'):
        raise RuntimeError(f'claude failed ({m.get("result")}): {err[-500:]}')
    memory = []
    if hook_log.exists():
        memory = [json.loads(x).get('file_path', '?') for x in hook_log.read_text(encoding='utf-8').splitlines() if x]
    root = os.path.normcase(os.path.realpath(copy))
    m['memory_files'] = memory
    m['leak'] = [p for p in memory if not os.path.normcase(os.path.realpath(p)).startswith(root)]

    check = sh([sys.executable, lean, '--root', copy, 'check'], cwd=copy, env=env, check=False).stdout
    m['dup_similar'] = len(re.findall(r'^(SAME|DUP) ', check, re.M))
    m.update(diff_metrics(copy, task))
    m['own_tests'], m['own_tests_tail'] = own_tests(a.cache, task['repo'], copy)
    m['passed'], m['test_tail'] = hidden_test(a.cache, task, copy)
    # Large input under a time limit. The prompt does not mention size, so this is not part of `passed`.
    m['scales'] = hidden_test(a.cache, task, copy, 'scale')[0] if m['passed'] and 'scale' in task else None
    drop_build(task, copy)
    return {'task': task['id'], 'arm': arm, 'model': model, 'n': n, 'size': task['size'], 'language': task['language'],
            'copy': str(copy), **m}


def key(r):
    return r['task'], r['arm'], r['model'], r.get('n', 1)


def read_runs(path):
    return [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines() if x] if path.exists() else []


def run(a):
    (a.work / 'logs').mkdir(parents=True, exist_ok=True)
    for parent in (a.work, *a.work.parents):
        if (parent / 'CLAUDE.md').exists() or (parent / '.claude').exists():
            sys.exit(f'--work {a.work}: {parent} has CLAUDE.md or .claude, which would leak into the sessions')
    done = {key(r) for r in read_runs(a.out) if 'error' not in r}
    todo = [(TASKS[t], arm, m, n) for n in range(1, a.runs + 1) for m in a.models for t in a.tasks for arm in a.arms
            if (t, arm, m, n) not in done]
    print(f'{len(todo)} runs to do, {len(done)} already in {a.out}', flush=True)
    lock, stop = threading.Lock(), threading.Event()

    def job(item):
        task, arm, model, n = item
        if stop.is_set():
            return
        try:
            r = one_run(a, task, arm, model, n)
        except Exception as e:  # recorded, and retried on the next invocation
            if a.dry_run:
                raise
            r = {'task': task['id'], 'arm': arm, 'model': model, 'n': n, 'error': str(e)[:1000]}
        if r is None:
            return
        with lock:
            with open(a.out, 'a', encoding='utf-8') as f:
                f.write(json.dumps(r) + '\n')
            print(*key(r), r.get('error') or f'passed={r["passed"]} own_tests={r["own_tests"]} cost={r["cost"]:.3f} '
                  f'turns={r["turns"]} guard={len(r["guard"])} usage={r.get("usage")}', flush=True)
        if r.get('leak'):
            stop.set()
            print('ISOLATION BROKEN, stopping:', r['leak'], flush=True)
        if r.get('paid') or max((r.get('usage') or {}).values(), default=0) > a.max_usage:
            stop.set()
            print('usage limit reached, stopping; start again later to go on', flush=True)

    with ThreadPoolExecutor(a.jobs) as pool:
        list(pool.map(job, todo))
    return 1 if stop.is_set() else 0


# ---------------------------------------------------------------- report

METRICS = ('passed', 'own_tests', 'tested', 'scales', 'cost', 'total_tokens', *TOKENS, 'turns', 'seconds',
           'added_code_lines', 'added_test_lines', 'ccn_mean', 'ccn_max', 'dup_similar', 'reused', 'skill_triggered',
           'find_calls', 'check_calls', 'denied')
RATIOS = ('cost', 'total_tokens', 'output', 'turns', 'seconds', 'added_code_lines', 'added_test_lines')


def change(pairs, metric):
    """Geometric mean of on/off per task, with a bootstrap 95% interval."""
    e = metric.startswith('added')   # line counts can be 0
    logs = [math.log((on[metric] + e) / (off[metric] + e)) for off, on in pairs]
    rng = random.Random(1)
    boot = sorted(statistics.mean(rng.choices(logs, k=len(logs))) for _ in range(5000))
    pct = [f'{math.exp(x) - 1:+.0%}' for x in (statistics.mean(logs), boot[125], boot[4874])]
    return f'{pct[0]} [{pct[1]}, {pct[2]}]'


def summarize(runs):
    runs = [r for r in runs if 'error' not in r]
    by_key = {}
    for r in runs:
        r.update(total_tokens=sum(r[t] for t in TOKENS), added_test_lines=r['added_lines'] - r['added_code_lines'],
                 denied=len(r['denials']))
        by_key.setdefault(key(r)[:3], []).append(r)
    for k, rs in by_key.items():   # one row per task: the mean of its runs
        known = {m: [r[m] for r in rs if r.get(m) is not None] for m in METRICS}
        by_key[k] = {m: statistics.mean(xs) if xs else None for m, xs in known.items()}
    arms = [x for x in dict.fromkeys(k[1] for k in by_key) if x != 'off']
    out = [f'# A/B report: {len(runs)} runs', 'Means; booleans are shares (0..1). Change = geometric mean of the per-task '
           'ratios to `off` with a bootstrap 95% interval.']
    for model in sorted({k[2] for k in by_key}):
        tasks = [t for t in TASKS if all((t, x, model) in by_key for x in ('off', *arms))]
        out += ['', f'## {model} (n={len(tasks)} tasks in every arm)', '',
                f'| metric | off | {" | ".join(f"{x} | {x} vs off" for x in arms)} |', '|---' * (2 + 2 * len(arms)) + '|']
        for metric in METRICS:
            row = []
            for x in ('off', *arms):
                rs = [(by_key[t, 'off', model], by_key[t, x, model]) for t in tasks]
                rs = [p for p in rs if p[0].get(metric) is not None and p[1].get(metric) is not None]
                row.append(f'{statistics.mean(p[1][metric] for p in rs):.4g}' if rs else '-')
                if x != 'off':
                    row.append(change(rs, metric) if metric in RATIOS and rs else '')
            out.append(f'| {metric} | {" | ".join(row)} |')
        for size in ('small', 'medium', 'large'):
            ts = [t for t in tasks if TASKS[t]['size'] == size]
            for x in arms:
                rs = [(by_key[t, 'off', model], by_key[t, x, model]) for t in ts]
                if rs:
                    out.append(('\n' if x == arms[0] else '') + f'{size}, {x} (n={len(rs)}): total_tokens {change(rs, "total_tokens")}, '
                               f'added_code_lines {change(rs, "added_code_lines")}')
    return '\n'.join(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('command', choices=['setup', 'verify', 'run', 'report'])
    ap.add_argument('results', nargs='*', type=Path, help='report: results files')
    ap.add_argument('--cache', type=Path, help='clones, dependencies and base copies')
    ap.add_argument('--work', type=Path, default=DEFAULT_WORK, help='run copies and logs (default: %(default)s)')
    ap.add_argument('--refs', type=Path, help='verify: folder with <task>.patch reference solutions')
    ap.add_argument('--skill-dir', type=Path)
    ap.add_argument('--plugin', action='append', default=[], metavar='NAME=DIR', help='another plugin to compare with')
    ap.add_argument('--runs', type=int, default=1, help='sessions per task and arm (default: %(default)s)')
    ap.add_argument('--max-usage', type=float, default=1, help='start no session above this share of the usage limits, 0..1')
    ap.add_argument('--budget', type=float, default=0.5, help='limit per session in US dollars (default: %(default)s)')
    ap.add_argument('--out', type=Path, help='results, one JSON line per run; finished runs are skipped')
    ap.add_argument('--tasks', type=lambda s: s.split(','), default=list(TASKS))
    ap.add_argument('--arms', type=lambda s: s.split(','), default=['off', 'on'])
    ap.add_argument('--models', type=lambda s: s.split(','), default=['haiku', 'sonnet'])
    ap.add_argument('--jobs', type=int, default=3)
    ap.add_argument('--dry-run', action='store_true', help='run: build the copies and print the commands only')
    a = ap.parse_args()
    if a.command == 'report':
        print(summarize([r for f in a.results for r in read_runs(f)]))
        return 0
    need = {'setup': ['cache'], 'verify': ['cache', 'refs'], 'run': ['cache', 'skill_dir', 'out']}[a.command]
    for n in need:
        if getattr(a, n) is None:
            ap.error(f'--{n.replace("_", "-")} is required')
        setattr(a, n, getattr(a, n).resolve())
    a.plugins = {k: Path(v).resolve() for k, v in (x.split('=', 1) for x in a.plugin)}
    if a.skill_dir:
        a.plugins['plugin'] = a.skill_dir.parent
    a.work = a.work.resolve()
    a.work.mkdir(parents=True, exist_ok=True)
    if a.command == 'setup':
        a.cache.mkdir(parents=True, exist_ok=True)
        return setup(a.cache)
    return verify(a) if a.command == 'verify' else run(a)


if __name__ == '__main__':
    sys.exit(main())
