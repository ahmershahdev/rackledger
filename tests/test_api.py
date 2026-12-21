import hashlib
import json
import os
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from rackledger.app import create_app
from rackledger.config import load
from rackledger.db.models import Deployment, Event, now
from rackledger.service.retention import archive


class ApiFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        conf = load()
        database_url = os.environ.get("RACKLEDGER_API_TEST_DATABASE_URL")
        if database_url:
            schema = "test_" + uuid4().hex
            engine = create_engine(database_url)
            with engine.begin() as connection:
                connection.execute(CreateSchema(schema))

            def cleanup_schema():
                with engine.begin() as connection:
                    connection.execute(DropSchema(schema, cascade=True))
                engine.dispose()

            self.addCleanup(cleanup_schema)
            url = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
            conf.set_override("database_url", url.render_as_string(hide_password=False))
        else:
            conf.set_override("database_url", "sqlite:///" + str(Path(self.temp.name) / "test.db"))
        conf.set_override("secret_key", "a" * 64)
        conf.set_override("secure_cookies", False)
        conf.set_override("rate_limit", 1000)
        conf.set_override(
            "tokens",
            json.dumps(
                {
                    hashlib.sha256(token.encode()).hexdigest(): {
                        "project": project,
                        "actor": "test",
                        "roles": [role],
                    }
                    for token, project, role in [
                        ("member", "one", "member"),
                        ("admin", "one", "admin"),
                        ("reader", "one", "reader"),
                        ("other", "two", "member"),
                    ]
                }
            ),
        )
        self.app = create_app(conf, initialize=True)
        self.addCleanup(self.app.extensions["db"].engine.dispose)
        self.client = self.app.test_client()
        self.headers = {"X-Auth-Token": "member"}
        self.server = self.client.post(
            "/v1/servers", headers=self.headers, json={"name": "node-1"}
        ).json["id"]
        self.deployment = self.client.post(
            "/v1/deployments",
            headers=self.headers,
            json={"server_id": self.server, "image": "image", "source": "test"},
        ).json["id"]
        self.path = "/v1/deployments/" + self.deployment

    def emit(self, event_id, state, **extra):
        return self.client.post(
            self.path + "/events",
            headers=self.headers,
            json={"id": event_id, "kind": "state", "payload": {"state": state, **extra}},
        )


class ApiTests(ApiFixture):
    def test_project_isolation(self):
        other = {"X-Auth-Token": "other"}
        self.assertEqual(404, self.client.get(self.path, headers=other).status_code)
        self.assertEqual([], self.client.get("/v1/servers", headers=other).json["items"])
        self.assertEqual(
            403,
            self.client.post(
                "/v1/servers", headers={"X-Auth-Token": "reader"}, json={"name": "no"}
            ).status_code,
        )

    def test_state_and_idempotence(self):
        self.assertEqual(409, self.emit("bad", "succeeded").status_code)
        self.assertEqual(201, self.emit("start", "running").status_code)
        self.assertEqual(200, self.emit("start", "running").status_code)
        self.assertEqual(409, self.emit("start", "failed").status_code)
        self.assertEqual(201, self.emit("finish", "failed", error="timeout 123").status_code)
        self.assertEqual(200, self.emit("finish", "failed", error="timeout 123").status_code)
        self.assertEqual(409, self.emit("again", "running").status_code)

    def test_concurrent_duplicate(self):
        def post(_):
            with self.app.test_client() as client:
                return client.post(
                    self.path + "/events",
                    headers=self.headers,
                    json={"id": "same", "kind": "state", "payload": {"state": "running"}},
                ).status_code

        with ThreadPoolExecutor(max_workers=4) as executor:
            codes = list(executor.map(post, range(4)))
        self.assertEqual([200, 200, 200, 201], sorted(codes))

    def test_pagination(self):
        for name in ("node-2", "node-3"):
            self.client.post("/v1/servers", headers=self.headers, json={"name": name})
        first = self.client.get("/v1/servers?limit=1", headers=self.headers).json
        second = self.client.get(
            "/v1/servers",
            query_string={"limit": 1, "marker": first["next_marker"]},
            headers=self.headers,
        ).json
        self.assertNotEqual(first["items"][0]["id"], second["items"][0]["id"])
        self.assertEqual(
            400, self.client.get("/v1/servers?limit=101", headers=self.headers).status_code
        )

    def test_server_history_filter(self):
        response = self.client.get(
            f"/v1/servers/{self.server}/history",
            headers=self.headers,
            query_string={"state": "queued"},
        )
        self.assertEqual(self.deployment, response.json["items"][0]["id"])
        self.assertEqual(
            [],
            self.client.get(
                f"/v1/servers/{self.server}/history",
                headers=self.headers,
                query_string={"state": "failed"},
            ).json["items"],
        )

    def test_microversion_discovery(self):
        response = self.client.get("/v1/")
        self.assertEqual(200, response.status_code)
        self.assertEqual("1.1", response.headers["OpenStack-API-Maximum-Version"])
        self.assertEqual(
            406,
            self.client.get(
                "/v1/", headers={"OpenStack-API-Version": "rackledger 9.9"}
            ).status_code,
        )

    def test_versions_roles_isolation(self):
        old = self.client.get(self.path, headers=self.headers)
        self.assertNotIn("head_hash", old.json)
        newer = self.client.get(
            self.path, headers={**self.headers, "OpenStack-API-Version": "rackledger 1.1"}
        )
        self.assertIn("head_hash", newer.json)
        self.assertEqual("1.1", newer.headers["OpenStack-API-Maximum-Version"])
        self.assertEqual(
            406,
            self.client.get(
                self.path, headers={**self.headers, "OpenStack-API-Version": "rackledger 9.9"}
            ).status_code,
        )
        self.assertEqual(401, self.client.get(self.path).status_code)
        self.assertEqual(
            404, self.client.get(self.path, headers={"X-Auth-Token": "other"}).status_code
        )
        self.assertEqual(
            403,
            self.client.post(
                "/v1/servers", headers={"X-Auth-Token": "reader"}, json={"name": "denied"}
            ).status_code,
        )
        self.assertEqual(
            200, self.client.get(self.path, headers={"X-Auth-Token": "reader"}).status_code
        )

    def test_failure_fingerprint_grouping(self):
        self.emit("start", "running")
        self.emit("finish", "failed", error="timeout 123")
        rows = self.client.get("/v1/failures", headers=self.headers).json["items"]
        self.assertEqual(1, len(rows))
        self.assertEqual(1, rows[0]["count"])
        self.assertIsNotNone(rows[0]["first_seen"])

    def test_step_timing(self):
        self.emit("start", "running")
        for order, duration in enumerate([100, 200, 300, 400]):
            response = self.client.post(
                self.path + "/events",
                headers=self.headers,
                json={
                    "id": f"step-{order}",
                    "kind": "step",
                    "payload": {
                        "order": order,
                        "name": "Write",
                        "state": "succeeded",
                        "duration": duration,
                    },
                },
            )
            self.assertEqual(201, response.status_code)
        data = self.client.get("/v1/timing?step=Write", headers=self.headers).json
        self.assertEqual(250, data["current"]["median_ms"])
        self.assertEqual(400, data["current"]["p95_ms"])

    def test_tamper(self):
        self.emit("start", "running")
        with self.app.extensions["db"].transaction(write=True) as store:
            event = store.scalar(select(Event).where(Event.id == "start"))
            event.payload = {"state": "failed"}
        self.assertFalse(self.client.get(self.path + "/verify", headers=self.headers).json["valid"])

    def test_verified_chain(self):
        self.emit("start", "running")
        self.assertTrue(self.client.get(self.path + "/verify", headers=self.headers).json["valid"])

    def test_archiving_preserves_integrity_and_idempotency(self):
        self.emit("start", "running")
        self.emit("finish", "succeeded")
        db = self.app.extensions["db"]
        with db.transaction(write=True) as store:
            row = store.get(Deployment, self.deployment)
            row.finished = now() - timedelta(days=3)
        self.assertEqual(1, archive(db, 1))
        self.assertEqual(0, archive(db, 1))
        self.assertEqual(200, self.emit("finish", "succeeded").status_code)
        self.assertTrue(self.client.get(self.path + "/verify", headers=self.headers).json["valid"])
        self.assertEqual(
            2, len(self.client.get(self.path + "/events", headers=self.headers).json["items"])
        )

    def test_project_metrics(self):
        self.emit("start", "running")
        self.assertIn(
            b"rackledger_events 1.0", self.client.get("/v1/metrics", headers=self.headers).data
        )

    def test_demo_seed_isolated(self):
        with self.app.extensions["db"].transaction() as store:
            from sqlalchemy import func, select

            from rackledger.db.models import Deployment

            self.assertEqual(
                7,
                store.scalar(
                    select(func.count()).select_from(Deployment).where(Deployment.project == "demo")
                ),
            )

    def test_web_security(self):
        first = self.client.get("/")
        self.assertEqual(200, first.status_code)
        self.assertIn(b"Deployment overview", first.data)
        self.assertIn("'strict-dynamic'", first.headers["Content-Security-Policy"])
        self.assertNotEqual(
            first.headers["Content-Security-Policy"],
            self.client.get("/").headers["Content-Security-Policy"],
        )
        self.assertEqual("no-store, no-transform", first.headers["Cache-Control"])
        css = re.search(rb'href="(/static/app\.css\?v=[a-f0-9]+)"', first.data)
        self.assertIsNotNone(css)
        with self.client.get(css.group(1).decode()) as response:
            self.assertEqual(
                "public, max-age=31536000, immutable", response.headers["Cache-Control"]
            )
        with self.client.get("/static/app.css?v=stale") as response:
            self.assertEqual(
                "public, max-age=0, must-revalidate", response.headers["Cache-Control"]
            )
        oversized = self.client.post(
            "/v1/servers", headers=self.headers, json={"name": "x" * 70000}
        )
        self.assertEqual(413, oversized.status_code)
        self.assertEqual(403, self.client.post("/login", data={"token": "member"}).status_code)
        login = self.client.get("/login")
        csrf = re.search(rb'name="csrf" value="([^"]+)"', login.data).group(1).decode()
        self.assertEqual(
            302, self.client.post("/login", data={"token": "member", "csrf": csrf}).status_code
        )
        overview = self.client.get("/")
        self.assertIn(b"node-1", overview.data)
        self.assertNotIn(b"edge-fra-01", overview.data)
        for path in ("/about", "/robots.txt", "/sitemap.xml", "/llms.txt", "/llms-full.txt"):
            with self.client.get(path) as response:
                self.assertEqual(200, response.status_code)

    def test_endpoint_policy_matrix_and_injection(self):
        scoped = [
            self.path,
            self.path + "/events",
            self.path + "/steps",
            self.path + "/verify",
            f"/v1/servers/{self.server}/history",
            f"/v1/servers/{self.server}/ironic-history",
        ]
        public_list = [
            "/v1/servers",
            "/v1/deployments",
            "/v1/failures",
            "/v1/metrics",
            "/v1/timing?step=Image",
        ]
        for path in scoped + public_list:
            for role in ("admin", "member", "reader"):
                self.assertEqual(
                    200, self.client.get(path, headers={"X-Auth-Token": role}).status_code
                )
            self.assertEqual(401, self.client.get(path).status_code)
            expected = 404 if path in scoped else 200
            self.assertEqual(
                expected, self.client.get(path, headers={"X-Auth-Token": "other"}).status_code
            )
        for path, data in [
            ("/v1/servers", {"name": "reader-only"}),
            ("/v1/deployments", {"server_id": self.server, "image": "x", "source": "test"}),
            (
                self.path + "/events",
                {"id": "denied", "kind": "state", "payload": {"state": "running"}},
            ),
        ]:
            self.assertEqual(
                403,
                self.client.post(path, headers={"X-Auth-Token": "reader"}, json=data).status_code,
            )
        name = "'; DROP TABLE servers; --"
        self.assertEqual(
            201,
            self.client.post("/v1/servers", headers=self.headers, json={"name": name}).status_code,
        )
        items = self.client.get("/v1/servers", headers=self.headers).json["items"]
        self.assertIn(name, [item["name"] for item in items])
        self.assertEqual(2, len(items))

    def test_login_rate_limit(self):
        with patch("rackledger.app.time.time", return_value=1800000000):
            for _ in range(15):
                self.client.get("/login")
            limited = self.client.get("/login")
        self.assertEqual(429, limited.status_code)
        self.assertIn("Retry-After", limited.headers)
