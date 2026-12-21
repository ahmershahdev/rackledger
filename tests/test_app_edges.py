import hashlib
import importlib
import json
import os
import sys
import unittest
from unittest.mock import Mock, patch

from rackledger.app import create_app, deployment_slug, main
from rackledger.config import load


class AppEdgeTests(unittest.TestCase):
    def config(self):
        conf = load()
        conf.set_override("database_url", "sqlite://")
        conf.set_override("demo", False)
        conf.set_override("tokens", "{}")
        return conf

    def app(self, conf):
        app = create_app(conf)
        self.addCleanup(app.extensions["db"].engine.dispose)
        return app

    def test_validation(self):
        conf = self.config()
        for value in (
            [],
            {"wrong": {}},
            {"a" * 64: {"project": "demo", "actor": "a", "roles": ["reader"]}},
        ):
            conf.set_override("tokens", json.dumps(value))
            with self.assertRaises(ValueError):
                create_app(conf)
        conf.set_override(
            "tokens",
            json.dumps(
                {
                    "a" * 64: {"project": "project", "actor": "a", "roles": ["reader"]},
                }
            ),
        )
        conf.set_override("secret_key", "short")
        with self.assertRaisesRegex(ValueError, "secret key"):
            create_app(conf)
        conf.set_override("tokens", "{}")
        for url in ("http://example.org", "https://example.org/path", "https://user@example.org"):
            conf.set_override("public_url", url)
            with self.assertRaisesRegex(ValueError, "HTTPS origin"):
                create_app(conf)

    def test_no_demo_and_general_rate_limit(self):
        conf = self.config()
        conf.set_override("rate_limit", 2)
        client = self.app(conf).test_client()
        with patch("rackledger.app.time.time", return_value=1800000000):
            self.assertEqual(302, client.get("/").status_code)
            self.assertEqual(503, client.get("/login").status_code)
            self.assertEqual(200, client.get("/about").status_code)
            self.assertEqual(429, client.get("/about").status_code)
        self.assertEqual(200, client.get("/offline").status_code)
        self.assertEqual(400, client.get("/invalid%00").status_code)
        self.assertEqual(200, client.get("/static/mark.svg").status_code)
        with client.get("/static/social.png") as image:
            self.assertEqual(200, image.status_code)
        self.assertEqual(
            "max-age=31536000", client.get("/offline").headers["Strict-Transport-Security"]
        )
        self.assertEqual("deployment", deployment_slug("服务器"))

    def test_private_detail_redirects_to_login(self):
        client = self.app(self.config()).test_client()
        self.assertEqual("/login", client.get("/deployments/missing").location)

    def test_no_tokens_demo_redirect(self):
        conf = self.config()
        conf.set_override("demo", True)
        client = self.app(conf).test_client()
        self.assertEqual(302, client.get("/login").status_code)

    def test_keystone_identity_requires_middleware(self):
        identity = {
            "X-Identity-Status": "Confirmed",
            "X-Project-Id": "p",
            "X-User-Id": "a",
            "X-Roles": "reader",
        }
        conf = self.config()
        app = self.app(conf)
        self.assertEqual(401, app.test_client().get("/v1/servers", headers=identity).status_code)
        conf.set_override("keystone", True)
        with patch(
            "keystonemiddleware.auth_token.AuthProtocol", side_effect=lambda wsgi, _: wsgi
        ) as middleware:
            app = self.app(conf)
        middleware.assert_called_once()
        client = app.test_client()
        self.assertEqual(200, client.get("/v1/servers", headers=identity).status_code)
        self.assertEqual(
            401, client.get("/v1/servers", headers={**identity, "X-Project-Id": "demo"}).status_code
        )
        self.assertEqual(
            401, client.get("/v1/servers", headers={**identity, "X-User-Id": ""}).status_code
        )
        self.assertEqual(401, client.get("/v1/servers").status_code)

    def test_waitress_entry_point(self):
        for proxy in ("", "127.0.0.1"):
            conf = self.config()
            conf.set_override("trusted_proxy", proxy)
            application = Mock()
            with (
                patch("rackledger.app.load", return_value=conf),
                patch(
                    "rackledger.app.create_app",
                    return_value=application,
                ),
                patch("waitress.serve") as serve,
            ):
                main()
            self.assertEqual(application, serve.call_args.args[0])
            self.assertEqual(65536, serve.call_args.kwargs["max_request_body_size"])
            self.assertEqual(bool(proxy), "trusted_proxy" in serve.call_args.kwargs)

    def test_wsgi_entry_point(self):
        with patch.dict(
            os.environ,
            {"RACKLEDGER_DATABASE_URL": "sqlite://", "RACKLEDGER_DEMO": "false"},
            clear=True,
        ):
            module = importlib.import_module("wsgi")
        self.addCleanup(sys.modules.pop, "wsgi", None)
        self.addCleanup(module.app.extensions["db"].engine.dispose)
        self.assertEqual(200, module.app.test_client().get("/healthz").status_code)

    def test_dashboard_filters_empty_and_signed_in(self):
        conf = self.config()
        conf.set_override("secret_key", "s" * 32)
        conf.set_override(
            "tokens",
            json.dumps(
                {
                    hashlib.sha256(b"fixture").hexdigest(): {
                        "project": "empty",
                        "actor": "operator",
                        "roles": ["reader"],
                    },
                }
            ),
        )
        client = self.app(conf).test_client()
        with client.session_transaction() as session:
            session["identity"] = hashlib.sha256(b"fixture").hexdigest()
        self.assertIn(b"No deployments match your filters.", client.get("/?q=anything").data)
        self.assertEqual(404, client.get("/deployments/missing").status_code)
