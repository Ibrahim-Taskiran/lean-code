import inspect
import unittest

from mkdocs.config import config_options
from mkdocs.structure import pages


class HiddenTests(unittest.TestCase):
    def test_messages(self):
        with self.assertRaises(Exception) as caught:
            config_options.URL().validate('www.mkdocs.org')
        self.assertIn('https://', str(caught.exception))
        self.assertIn('should include the https://', inspect.getsource(pages))
        self.assertNotIn('should include the http://', inspect.getsource(pages))
