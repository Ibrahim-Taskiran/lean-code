import os
import unittest
from datetime import datetime, timezone
from unittest import mock

from mkdocs import utils


class HiddenTests(unittest.TestCase):
    def assert_now(self):
        delta = datetime.now(timezone.utc) - utils.get_build_datetime()
        self.assertLess(abs(delta.total_seconds()), 60)

    def test_empty_epoch(self):
        with mock.patch.dict(os.environ, {'SOURCE_DATE_EPOCH': ''}):
            self.assert_now()

    def test_invalid_warns_and_valid_still_works(self):
        with mock.patch.dict(os.environ, {'SOURCE_DATE_EPOCH': 'abc'}):
            with self.assertLogs('mkdocs', 'WARNING'):
                self.assert_now()
        with mock.patch.dict(os.environ, {'SOURCE_DATE_EPOCH': '0'}):
            self.assertEqual(utils.get_build_datetime().year, 1970)
