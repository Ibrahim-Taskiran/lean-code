import os
import tempfile
import unittest

from mkdocs.commands.gen_nav import generate_nav


class HiddenTests(unittest.TestCase):
    def test_generate_nav(self):
        paths = [
            'index.md', 'about.md', 'img.png',
            'getting-started/install.md', 'getting-started/index.md',
            'user_guide/deep-topic/a.md',
        ]
        with tempfile.TemporaryDirectory() as docs:
            for p in paths:
                full = os.path.join(docs, p)
                os.makedirs(os.path.dirname(full), exist_ok=True)
                open(full, 'w').close()
            nav = generate_nav(docs)
        self.assertEqual(
            nav,
            [
                'index.md',
                'about.md',
                {'Getting started': ['getting-started/index.md', 'getting-started/install.md']},
                {'User guide': [{'Deep topic': ['user_guide/deep-topic/a.md']}]},
            ],
        )
