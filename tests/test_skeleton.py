import unittest
from importlib.metadata import version

import rackledger


class PackageTests(unittest.TestCase):
    def test_import(self):
        self.assertIsNotNone(rackledger.__doc__)
        self.assertEqual("0.1.0", version("rackledger"))
