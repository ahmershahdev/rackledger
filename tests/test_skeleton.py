import unittest
from importlib.metadata import version

import rackledger


class PackageTests(unittest.TestCase):
    def test_import(self):
        self.assertIsNotNone(rackledger.__doc__)
        self.assertTrue(version("rackledger"))
