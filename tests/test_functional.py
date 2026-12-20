import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from rackledger.client import Client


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


class ComposeCliTests(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get("RACKLEDGER_ENDPOINT") and os.environ.get("RACKLEDGER_TOKEN"),
        "Compose CLI endpoint and token are not configured",
    )
    def test_real_cli(self):
        client = Client()
        command = [
            sys.executable,
            "-c",
            "from rackledger.cli import main; raise SystemExit(main())",
        ]

        def call(*args):
            return json.loads(
                subprocess.run(
                    command + list(args) + ["-f", "json"],
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=30,
                ).stdout
            )

        server = call("server", "create", "cli-" + uuid4().hex)
        deployment = call(
            "deployment", "create", server["id"], "--image", "ubuntu-test", "--source", "functional"
        )
        client.emit(
            deployment["id"], {"id": uuid4().hex, "kind": "state", "payload": {"state": "running"}}
        )
        client.emit(
            deployment["id"],
            {"id": uuid4().hex, "kind": "state", "payload": {"state": "succeeded"}},
        )
        self.assertEqual(deployment["id"], call("history", "list", server["id"])[0]["id"])
        self.assertEqual("succeeded", call("history", "show", deployment["id"])["state"])
        self.assertTrue(call("history", "verify", deployment["id"])["valid"])
