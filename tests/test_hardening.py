import gzip
import os
import re
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

import brotli
from sqlalchemy import select

from rackledger.app import create_app
from rackledger.config import load
from rackledger.db.models import Deployment, now
from rackledger.service import digest
from rackledger.service.retention import archive
from tests.test_api import ApiFixture


class HardeningTests(ApiFixture):
    @unittest.skipUnless(os.environ.get("RACKLEDGER_API_TEST_DATABASE_URL"), "PostgreSQL required")
    def test_cross_deployment_event_id_race(self):
        second = self.client.post(
            "/v1/deployments",
            headers=self.headers,
            json={
                "server_id": self.server,
                "image": "image",
                "source": "test",
            },
        ).json["id"]
        barrier = threading.Barrier(2, timeout=10)

        def synchronized_digest(event):
            result = digest(event)
            barrier.wait()
            return result

        def post(deployment):
            with self.app.test_client() as client:
                return client.post(
                    f"/v1/deployments/{deployment}/events",
                    headers=self.headers,
                    json={"id": "shared", "kind": "state", "payload": {"state": "running"}},
                ).status_code

        with patch("rackledger.service.digest", side_effect=synchronized_digest):
            with ThreadPoolExecutor(max_workers=2) as executor:
                statuses = list(executor.map(post, (self.deployment, second)))
        self.assertEqual([201, 409], sorted(statuses))
        for deployment in (self.deployment, second):
            self.assertTrue(
                self.client.get(f"/v1/deployments/{deployment}/verify", headers=self.headers).json[
                    "valid"
                ]
            )
        conf = load()
        conf.set_override(
            "database_url",
            self.app.extensions["db"].engine.url.render_as_string(hide_password=False),
        )
        conf.set_override("demo", False)
        conf.set_override("tokens", "{}")
        other = create_app(conf)
        self.addCleanup(other.extensions["db"].engine.dispose)
        self.assertEqual(200, other.test_client().get("/healthz").status_code)

    def test_invalid_api_inputs(self):
        for data in ([], None, "text"):
            response = self.client.post("/v1/servers", headers=self.headers, json=data)
            self.assertIn(response.status_code, (400, 415))
        self.assertEqual(
            415, self.client.post("/v1/servers", headers=self.headers, data="x").status_code
        )
        for name in ("", "a" * 129, "null\x00", "\ud800", 3):
            with self.subTest(name=repr(name)):
                self.assertEqual(
                    400,
                    self.client.post(
                        "/v1/servers",
                        headers=self.headers,
                        json={"name": name},
                    ).status_code,
                )
        self.assertEqual(
            409,
            self.client.post(
                "/v1/servers",
                headers=self.headers,
                json={"name": "node-1"},
            ).status_code,
        )
        for query in (
            "limit=abc",
            "limit=0",
            "marker=" + "a" * 201,
            "marker=%00",
            "q=" + "a" * 4097,
        ):
            self.assertEqual(
                400, self.client.get("/v1/servers?" + query, headers=self.headers).status_code
            )
        for marker in ("bad", "2026-01-01T00:00:00|bad", "0001-01-01T00:00:00+01:00|" + "a" * 36):
            self.assertEqual(
                400,
                self.client.get(
                    "/v1/deployments",
                    headers=self.headers,
                    query_string={"marker": marker},
                ).status_code,
            )
        for marker in ("bad", "-1", "2147483648"):
            self.assertEqual(
                400,
                self.client.get(
                    self.path + "/events",
                    headers=self.headers,
                    query_string={"marker": marker},
                ).status_code,
            )
        self.assertEqual(
            400,
            self.client.get("/v1/deployments?image=" + "a" * 257, headers=self.headers).status_code,
        )
        for query in ("step=Write&days=bad", "step=Write&days=0", "days=1"):
            self.assertEqual(
                400, self.client.get("/v1/timing?" + query, headers=self.headers).status_code
            )
        for header in ("rackledger", "rackledger 01.0", "rackledger 1.01"):
            self.assertEqual(
                400,
                self.client.get(
                    "/v1/",
                    headers={"OpenStack-API-Version": header},
                ).status_code,
            )
        response = self.client.get(
            "/v1/", headers={"OpenStack-API-Version": "other 2.0, rackledger latest"}
        )
        self.assertEqual("rackledger 1.1", response.headers["OpenStack-API-Version"])
        self.assertEqual(
            200, self.client.get(self.path, headers={"Authorization": "Bearer member"}).status_code
        )
        self.assertEqual(
            401, self.client.get(self.path, headers={"X-Auth-Token": "x" * 4097}).status_code
        )
        self.assertEqual(
            401, self.client.get(self.path, headers={"X-Auth-Token": "invalid"}).status_code
        )
        latest = self.client.get(
            "/v1/deployments",
            headers={**self.headers, "OpenStack-API-Version": "rackledger latest"},
        ).json
        self.assertIn("head_hash", latest["items"][0])

    def test_invalid_events_do_not_change_chain(self):
        def step(payload, kind="step", key="step"):
            return self.client.post(
                self.path + "/events",
                headers=self.headers,
                json={"id": key, "kind": kind, "payload": payload},
            )

        valid = {"order": 0, "name": "Write", "state": "succeeded", "duration": 100}
        self.assertEqual(409, step(valid).status_code)
        self.assertEqual(201, self.emit("start", "running").status_code)
        for payload in (
            [],
            {"unexpected": True},
            {**valid, "name": "\ud800"},
            {**valid, "error": "a" * 4097},
            {**valid, "duration": 2**31},
            {**valid, "order": -1},
            {**valid, "order": None},
            {**valid, "duration": -1},
            {**valid, "duration": None},
            {**valid, "state": "running"},
            {**valid, "state": "failed"},
        ):
            self.assertEqual(400, step(payload).status_code, repr(payload)[:100])
        self.assertEqual(400, step({}, kind="unknown").status_code)
        self.assertEqual(201, step(valid).status_code)
        self.assertEqual(409, step(valid, key="duplicate").status_code)
        self.assertEqual(400, self.emit("invalid-finish", "failed").status_code)
        self.assertEqual(201, self.emit("finish", "failed", error="timeout").status_code)
        result = self.client.get(self.path + "/events?limit=1", headers=self.headers).json
        self.assertEqual("1", result["next_marker"])
        self.assertEqual(
            2,
            self.client.get(
                self.path + "/events?marker=1",
                headers=self.headers,
            ).json["items"][0]["sequence"],
        )
        self.assertTrue(self.client.get(self.path + "/verify", headers=self.headers).json["valid"])

    def test_history_timing_and_archive_errors(self):
        self.emit("start", "running")
        self.client.post(
            self.path + "/events",
            headers=self.headers,
            json={
                "id": "step",
                "kind": "step",
                "payload": {
                    "order": 0,
                    "name": "Write",
                    "state": "succeeded",
                    "duration": 50,
                },
            },
        )
        self.emit("finish", "succeeded")
        db = self.app.extensions["db"]
        with db.transaction(write=True) as store:
            row = store.get(Deployment, self.deployment)
            row.started = now() - timedelta(days=8)
            row.finished = row.started
        second = self.client.post(
            "/v1/deployments",
            headers=self.headers,
            json={
                "server_id": self.server,
                "image": "image",
                "source": "test",
            },
        ).json["id"]
        for key, kind, payload in (
            ("start2", "state", {"state": "running"}),
            ("step2", "step", {"order": 0, "name": "Write", "state": "succeeded", "duration": 100}),
        ):
            self.assertEqual(
                201,
                self.client.post(
                    f"/v1/deployments/{second}/events",
                    headers=self.headers,
                    json={"id": key, "kind": kind, "payload": payload},
                ).status_code,
            )
        result = self.client.get("/v1/timing?step=Write", headers=self.headers).json
        self.assertEqual(50, result["median_change_ms"])
        first = self.client.get("/v1/deployments?limit=1", headers=self.headers).json
        second_page = self.client.get(
            "/v1/deployments",
            headers=self.headers,
            query_string={
                "marker": first["next_marker"],
                "limit": 1,
            },
        ).json
        self.assertEqual(self.deployment, second_page["items"][0]["id"])
        with self.assertRaises(ValueError):
            archive(db, 0)
        with patch("rackledger.service.retention.verify", side_effect=[True, False]):
            with self.assertRaisesRegex(Exception, "Archived chain failed"):
                archive(db, 1)
        with db.transaction() as store:
            self.assertFalse(
                store.scalar(select(Deployment.archived).where(Deployment.id == self.deployment))
            )
        with patch("rackledger.service.retention.verify", return_value=False):
            with self.assertRaisesRegex(Exception, "Cannot archive invalid chain"):
                archive(db, 1)
        self.assertEqual(1, archive(db, 1))

    def test_web_headers_cache_and_slug(self):
        response = self.client.get("/")
        nonce = re.search(r"'nonce-([^']+)'", response.headers["Content-Security-Policy"]).group(1)
        self.assertIn(f'nonce="{nonce}"'.encode(), response.data)
        self.assertNotEqual(
            response.headers["Content-Security-Policy"],
            self.client.get("/").headers["Content-Security-Policy"],
        )
        self.assertEqual("index, follow", response.headers["X-Robots-Tag"])
        self.assertEqual(
            "noindex, nofollow", self.client.get("/?state=failed").headers["X-Robots-Tag"]
        )
        stylesheet = (
            re.search(rb'href="(/static/app\.css\?v=[a-f0-9]+)"', response.data).group(1).decode()
        )
        with self.client.get(stylesheet) as identity:
            plain = identity.data
            identity_tag = identity.headers["ETag"]
        for encoding, decompress in (("gzip", gzip.decompress), ("br", brotli.decompress)):
            with self.client.get(stylesheet, headers={"Accept-Encoding": encoding}) as compressed:
                self.assertEqual(encoding, compressed.headers["Content-Encoding"])
                self.assertIn("Accept-Encoding", compressed.headers["Vary"])
                self.assertEqual(plain, decompress(compressed.data))
                self.assertNotEqual(identity_tag, compressed.headers["ETag"])
                self.assertEqual(
                    304,
                    self.client.get(
                        stylesheet,
                        headers={
                            "Accept-Encoding": encoding,
                            "If-None-Match": compressed.headers["ETag"],
                        },
                    ).status_code,
                )
        self.assertEqual(404, self.client.get("/static/not-present").status_code)
        offline = self.client.get("/offline")
        self.assertEqual("noindex, nofollow", offline.headers["X-Robots-Tag"])
        self.assertNotIn(b"node-1", offline.data)
        worker = self.client.get("/service-worker.js")
        self.assertEqual("application/javascript", worker.mimetype)
        self.assertEqual("no-store, no-transform", worker.headers["Cache-Control"])
        self.assertIn(b"rackledger-offline-", worker.data)
        self.assertEqual(404, self.client.get("/missing").status_code)
        login = self.client.get("/login")
        csrf = re.search(rb'name="csrf" value="([^"]+)"', login.data).group(1).decode()
        self.assertEqual(
            401, self.client.post("/login", data={"token": "invalid", "csrf": csrf}).status_code
        )
        self.assertEqual(
            302, self.client.post("/login", data={"token": "member", "csrf": csrf}).status_code
        )
        url = "/deployments/" + self.deployment
        legacy = self.client.get(url + "?limit=1&slug=other")
        self.assertEqual(302, legacy.status_code)
        self.assertIn(url + "/node-1?", legacy.location)
        self.assertEqual(200, self.client.get(legacy.location).status_code)
        self.assertEqual(
            "noindex, nofollow", self.client.get(url + "/node-1").headers["X-Robots-Tag"]
        )
        self.assertEqual(404, self.client.get("/deployments/missing/slug").status_code)
        self.assertEqual(403, self.client.post("/logout").status_code)
        logout = self.client.get("/")
        csrf = re.search(rb'name="csrf" value="([^"]+)"', logout.data).group(1).decode()
        self.assertEqual(302, self.client.post("/logout", data={"csrf": csrf}).status_code)
        self.assertEqual(404, self.client.get(url).status_code)
