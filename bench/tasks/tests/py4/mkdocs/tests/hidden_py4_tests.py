import os
import tempfile
import unittest

from mkdocs.commands.tags import collect_tags


class HiddenTests(unittest.TestCase):
    def test_collect_tags(self):
        pages = {
            'b.md': '---\ntags:\n  - x\n  - y\n  - x\n---\n# B\n',
            'sub/a.md': 'tags: y, z\n\n# A\n',
            'none.md': '# No tags here\n',
            'skip.txt': '---\ntags: [q]\n---\n',
        }
        with tempfile.TemporaryDirectory() as docs:
            for path, text in pages.items():
                full = os.path.join(docs, path)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, 'w', encoding='utf-8') as f:
                    f.write(text)
            tags = collect_tags(docs)
        self.assertEqual(list(tags), ['x', 'y', 'z'])
        self.assertEqual(tags, {'x': ['b.md'], 'y': ['b.md', 'sub/a.md'], 'z': ['sub/a.md']})
