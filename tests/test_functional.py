import tomllib
import unittest
from pathlib import Path


class ProjectConfigurationTests(unittest.TestCase):
    def test_package_discovery(self):
        with Path("pyproject.toml").open("rb") as stream:
            metadata = tomllib.load(stream)
        self.assertIn("rackledger*", metadata["tool"]["setuptools"]["packages"]["find"]["include"])
