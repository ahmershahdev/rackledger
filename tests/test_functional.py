import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect


class ProjectConfigurationTests(unittest.TestCase):
    def test_package_discovery(self):
        with Path("pyproject.toml").open("rb") as stream:
            metadata = tomllib.load(stream)
        self.assertIn("rackledger*", metadata["tool"]["setuptools"]["packages"]["find"]["include"])


class MigrationTests(unittest.TestCase):
    def test_migration_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            url = os.environ.get(
                "RACKLEDGER_TEST_DATABASE_URL", "sqlite:///" + str(Path(directory) / "migration.db")
            )
            engine = create_engine(url)
            with patch.dict(os.environ, {"RACKLEDGER_DATABASE_URL": url}):
                configuration = Config("alembic.ini")
                command.upgrade(configuration, "head")
                self.assertIn("events", inspect(engine).get_table_names())
                command.downgrade(configuration, "base")
                self.assertNotIn("events", inspect(engine).get_table_names())
            engine.dispose()
