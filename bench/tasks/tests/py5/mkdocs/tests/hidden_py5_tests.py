import os
import tempfile
import unittest

from mkdocs.commands import build
from mkdocs.tests.base import load_config


class HiddenTests(unittest.TestCase):
    def build(self, redirects, **cfg):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        docs, site = os.path.join(tmp.name, 'docs'), os.path.join(tmp.name, 'site')
        os.makedirs(os.path.join(docs, 'guide'))
        for p in ('index.md', 'guide/new.md'):
            with open(os.path.join(docs, p), 'w') as f:
                f.write('# Title\n')
        build.build(load_config(docs_dir=docs, site_dir=site, redirects=redirects, **cfg))
        return site

    def read(self, site, path):
        with open(os.path.join(site, path), encoding='utf-8') as f:
            return f.read()

    def test_directory_urls(self):
        site = self.build(
            {'old.md': 'guide/new.md', 'a/b/old.md': 'guide/new.md', 'ext.md': 'https://example.com/x'}
        )
        page = self.read(site, 'old/index.html')
        self.assertRegex(page, r'(?i)http-equiv=.refresh.')
        self.assertRegex(page, r'url=\s*\.\./guide/new/')
        self.assertRegex(page, r'rel=.canonical.')
        self.assertIn('<a ', page)
        self.assertRegex(self.read(site, 'a/b/old/index.html'), r'url=\s*\.\./\.\./\.\./guide/new/')
        self.assertIn('https://example.com/x', self.read(site, 'ext/index.html'))

    def test_file_urls_and_missing_target(self):
        with self.assertLogs('mkdocs', 'WARNING'):
            site = self.build({'old.md': 'guide/new.md', 'gone.md': 'nope.md'}, use_directory_urls=False)
        self.assertRegex(self.read(site, 'old.html'), r'url=\s*guide/new\.html')
        self.assertFalse(os.path.exists(os.path.join(site, 'gone.html')))
