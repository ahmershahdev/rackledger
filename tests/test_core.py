import hashlib
import json
import unittest
from unittest.mock import patch

from rackledger.api import identity
from rackledger.app import create_app
from rackledger.config import load
from rackledger.db import Database
from rackledger.policy import enforcer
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


class PolicyTests(unittest.TestCase):
    def test_role_rules(self):
        policy = enforcer(load())
        for role in ("admin", "member", "reader"):
            self.assertTrue(policy.enforce("read", {}, {"roles": [role]}))
            self.assertEqual(role != "reader", policy.enforce("write", {}, {"roles": [role]}))


class ClientTests(unittest.TestCase):
    def test_typed_page(self):
        from rackledger.client import Page

        result = Page(items=[{"id": "fixture"}], next_marker=None)
        self.assertEqual("fixture", result.items[0]["id"])
        self.assertIsNone(result.next_marker)


class CliTests(unittest.TestCase):
    def test_history_parser(self):
        from unittest.mock import Mock

        from rackledger.cli import HistoryList

        command = HistoryList(Mock(), Mock())
        self.assertEqual("node", command.get_parser("rackledger").parse_args(["node"]).server)


class PluginTests(unittest.TestCase):
    def test_api_version(self):
        from rackledger.osc import API_NAME, API_VERSIONS

        self.assertEqual("rackledger", API_NAME)
        self.assertIn("1", API_VERSIONS)


class BrowserCsrfTests(unittest.TestCase):
    def test_non_api_post_requires_signed_token(self):
        from flask_wtf.csrf import generate_csrf

        conf = load()
        conf.set_override("database_url", "sqlite://")
        app = create_app(conf)
        app.add_url_rule("/form", "form", generate_csrf, methods=["GET"])
        app.add_url_rule("/form", "submit", lambda: "accepted", methods=["POST"])
        client = app.test_client()
        self.assertEqual(403, client.post("/form").status_code)
        token = client.get("/form").get_data(as_text=True)
        self.assertEqual(
            200, client.post("/form", data={app.config["WTF_CSRF_FIELD_NAME"]: token}).status_code
        )
        app.extensions["db"].engine.dispose()
