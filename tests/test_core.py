import hashlib
import json
import unittest
from unittest.mock import patch

from rackledger.api import identity
from rackledger.app import create_app
from rackledger.config import load
from rackledger.db import Database
from rackledger.service import ServiceError, create_deployment, register, transition


class ConfigurationTests(unittest.TestCase):
    def test_environment_overrides(self):
        with patch.dict("os.environ", {"RACKLEDGER_DEMO": "false", "RACKLEDGER_PORT": "8090"}):
            self.assertFalse(load().demo)
            self.assertEqual(8090, load().port)


class DeploymentRuleTests(unittest.TestCase):
    def test_registration_and_transitions(self):
        db = Database("sqlite://")
        db.initialize()
        with db.transaction(write=True) as session:
            server = register(session, "project", {"name": "node"})
            row = create_deployment(
                session,
                "project",
                "tester",
                {"server_id": server.id, "image": "os", "source": "test"},
            )
            with self.assertRaises(ServiceError):
                transition(row, "succeeded")
            transition(row, "running")
            transition(row, "succeeded")
            self.assertIsNotNone(row.finished)
        db.engine.dispose()


class AuthenticationTests(unittest.TestCase):
    def test_valid_and_invalid_token(self):
        conf = load()
        conf.set_override("database_url", "sqlite://")
        conf.set_override("secret_key", "a" * 64)
        conf.set_override(
            "tokens",
            json.dumps(
                {
                    hashlib.sha256(b"fixture").hexdigest(): {
                        "project": "one",
                        "actor": "test",
                        "roles": ["member"],
                    }
                }
            ),
        )
        app = create_app(conf)
        with app.test_request_context(headers={"X-Auth-Token": "fixture"}):
            self.assertEqual("one", identity()["project"])
        with app.test_request_context():
            with self.assertRaises(ServiceError):
                identity()
        app.extensions["db"].engine.dispose()
