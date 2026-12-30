import unittest

from mkdocs.structure.files import Files
from mkdocs.structure.nav import get_navigation
from mkdocs.tests.base import load_config


class HiddenTests(unittest.TestCase):
    def test_untitled_links_get_titles(self):
        nav = [
            'https://example.com/guides/getting-started',
            'https://example.com/api_reference/',
            {'Home page': 'https://example.com/x-y'},
        ]
        items = get_navigation(Files([]), load_config(nav=nav)).items
        self.assertEqual([i.title for i in items], ['Getting started', 'Api reference', 'Home page'])
        self.assertEqual(items[0].url, nav[0])
