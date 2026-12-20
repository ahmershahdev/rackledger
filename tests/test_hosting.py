import json
import os
import tempfile
import unittest
from unittest.mock import patch

from rackledger.config import load
from rackledger.hosting import create_hosted_app


class HostedAppTests(unittest.TestCase):
    def test_serverless_demo_uses_disposable_sample_storage(self):
        with tempfile.TemporaryDirectory() as temporary:
            with (
                patch.dict(os.environ, {"VERCEL": "1"}, clear=True),
                patch("rackledger.hosting.tempfile.gettempdir", return_value=temporary),
            ):
                app = create_hosted_app(load())
                try:
                    self.assertEqual(200, app.test_client().get("/").status_code)
                    self.assertEqual(401, app.test_client().get("/v1/servers").status_code)
                finally:
                    app.extensions["db"].engine.dispose()

    def test_authenticated_serverless_rejects_sqlite(self):
        with patch.dict(
            os.environ, {"VERCEL": "1", "RACKLEDGER_DATABASE_URL": "sqlite://"}, clear=True
        ):
            conf = load()
            conf.set_override(
                "tokens",
                json.dumps(
                    {"a" * 64: {"project": "example", "actor": "operator", "roles": ["member"]}}
                ),
            )
            conf.set_override("secret_key", "b" * 64)
            with self.assertRaisesRegex(ValueError, "persistent PostgreSQL"):
                create_hosted_app(conf)

    def test_demo_identifiers_survive_independent_cold_starts(self):
        from sqlalchemy import select

        from rackledger.db import Database
        from rackledger.db.models import Deployment
        from rackledger.demo import seed
        from rackledger.service import verify

        records = []
        for _ in range(2):
            db = Database("sqlite://")
            db.initialize()
            seed(db)
            with db.transaction() as store:
                deployments = list(store.scalars(select(Deployment).order_by(Deployment.id)))
                self.assertTrue(all(verify(store, row) for row in deployments))
                records.append([row.id for row in deployments])
            db.engine.dispose()
        self.assertEqual(records[0], records[1])
