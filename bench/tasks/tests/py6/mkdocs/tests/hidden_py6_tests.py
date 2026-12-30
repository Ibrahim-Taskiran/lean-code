import unittest

from mkdocs.commands.orphans import find_orphans


class HiddenTests(unittest.TestCase):
    def test_order_and_self_links(self):
        pages = ['index.md', 'b.md', 'a.md', 'c.md']
        links = [('index.md', 'a.md'), ('a.md', 'index.md'), ('b.md', 'b.md'), ('a.md', 'gone.md')]
        self.assertEqual(find_orphans(pages, links), ['b.md', 'c.md'])

    def test_self_link_plus_other_link(self):
        self.assertEqual(find_orphans(['a.md', 'b.md'], [('a.md', 'a.md'), ('b.md', 'a.md')]), ['b.md'])

    def test_empty(self):
        self.assertEqual(find_orphans([], []), [])
        self.assertEqual(find_orphans(['a.md'], []), ['a.md'])
