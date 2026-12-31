import unittest

from mkdocs.utils import nest_paths


class HiddenTests(unittest.TestCase):
    def test_every_word(self):
        self.assertEqual(
            nest_paths(['getting-started/a.md', 'API-docs/b.md', 'user_guide/c.md']),
            [{'Getting Started': ['getting-started/a.md']}, {'API docs': ['API-docs/b.md']}, {'User Guide': ['user_guide/c.md']}],
        )
