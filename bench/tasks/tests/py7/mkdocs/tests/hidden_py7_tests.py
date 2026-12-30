import os
import subprocess
import tempfile
import unittest

from mkdocs.commands.build_info import build_info


def git(*args):
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', *args],
                          check=True, capture_output=True, text=True).stdout.strip()


class HiddenTests(unittest.TestCase):
    def setUp(self):
        self.old = os.getcwd()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        os.chdir(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(os.chdir, self.old)

    def test_remotes(self):
        git('init', '-q')
        git('commit', '-q', '--allow-empty', '-m', 'x')
        sha = git('rev-parse', '--short', 'HEAD')
        self.assertEqual(build_info(), {'commit': sha, 'repo': None})
        git('remote', 'add', 'origin', 'https://github.com/owner/name.git')
        for url in ('https://github.com/owner/name.git', 'https://github.com/owner/name', 'git@github.com:owner/name.git'):
            git('remote', 'set-url', 'origin', url)
            self.assertEqual(build_info(), {'commit': sha, 'repo': 'owner/name'})
        git('remote', 'set-url', 'origin', 'https://example.com/owner/name.git')
        self.assertIsNone(build_info()['repo'])

    def test_outside_git(self):
        self.assertEqual(build_info(), {'commit': None, 'repo': None})
