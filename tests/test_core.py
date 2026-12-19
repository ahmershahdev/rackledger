import unittest
from unittest.mock import patch

from rackledger.config import load


class ConfigurationTests(unittest.TestCase):
    def test_environment_overrides(self):
        with patch.dict("os.environ", {"RACKLEDGER_DEMO": "false", "RACKLEDGER_PORT": "8090"}):
            self.assertFalse(load().demo)
            self.assertEqual(8090, load().port)
