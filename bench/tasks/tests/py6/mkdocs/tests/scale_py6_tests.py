import time
import unittest

from mkdocs.commands.orphans import find_orphans


class ScaleTests(unittest.TestCase):
    def test_large_site(self):
        pages = [f'section/page-{i}.md' for i in range(16000)]
        links = [(pages[i], pages[(i * 7 + 1) % 8000]) for i in range(16000)]
        start = time.perf_counter()
        find_orphans(pages, links)
        self.assertLess(time.perf_counter() - start, 1)
