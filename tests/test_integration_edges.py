import importlib.util
import sys
import unittest
from types import ModuleType
from unittest.mock import Mock, patch
from uuid import uuid4

import requests
from sqlalchemy import select

from rackledger.db.models import WebhookDelivery, now
from rackledger.service import ServiceError
from rackledger.service.integrations import deliver_webhooks, import_ironic
from tests.test_api import ApiFixture


class IntegrationEdgeTests(ApiFixture):
    def test_ironic_validation_and_pagination(self):
        db = self.app.extensions["db"]
        transport = Mock()
        response = transport.get.return_value
        response.is_redirect = False
        response.json.return_value = {"history": []}
        args = (db, "https://fixture.example/v1", "fixture", "node", "one", self.server)
        for index, value in ((1, "http://fixture.example"), (2, ""), (3, ""), (4, "demo")):
            invalid = list(args)
            invalid[index] = value
            with self.assertRaises(ValueError):
                import_ironic(*invalid, transport=transport)
        with patch("rackledger.service.integrations.requests.Session", return_value=transport):
            self.assertEqual(0, import_ironic(*args))
        response.is_redirect = True
        with self.assertRaises(ValueError):
            import_ironic(*args, transport=transport)
        response.is_redirect = False
        record = {
            "uuid": str(uuid4()),
            "severity": "ERROR",
            "event": "Failed",
            "created_at": "2026-01-01T00:00:00+00:00",
        }
        response.json.return_value = {"history": [record] * 101}
        with self.assertRaises(ValueError):
            import_ironic(*args, transport=transport)
        for key, value in (
            ("event", 1),
            ("event", "x" * 65537),
            ("severity", 1),
            ("severity", "x" * 33),
            ("created_at", "2026-01-01T00:00:00"),
        ):
            response.json.return_value = {"history": [{**record, key: value}]}
            with self.assertRaises(ValueError):
                import_ironic(*args, transport=transport)
        records = [{**record, "uuid": str(uuid4())} for _ in range(100)]
        response.json.side_effect = [{"history": records}, {"history": []}]
        self.assertEqual(100, import_ironic(*args, transport=transport))
        self.assertEqual(records[-1]["uuid"], transport.get.call_args.kwargs["params"]["marker"])
        response.json.side_effect = [{"history": records}, {"history": records}]
        with self.assertRaisesRegex(ValueError, "did not advance"):
            import_ironic(*args, transport=transport)
        response.json.side_effect = None
        response.json.return_value = {"history": records[:1]}
        with self.assertRaises(ServiceError):
            import_ironic(*args[:3], "other-node", *args[4:], transport=transport)
        page = self.client.get(
            f"/v1/servers/{self.server}/ironic-history?limit=1", headers=self.headers
        ).json
        result = self.client.get(
            f"/v1/servers/{self.server}/ironic-history",
            headers=self.headers,
            query_string={"marker": page["next_marker"]},
        ).json
        self.assertNotEqual(page["items"][0]["id"], result["items"][0]["id"])

    def test_webhook_backoff(self):
        db = self.app.extensions["db"]
        self.emit("start", "running")
        self.emit("finish", "failed", error="failure")
        transport = Mock()
        args = (db, "one", "https://fixture.example", "s" * 32)
        for url, secret in (
            ("http://fixture.example", "s" * 32),
            ("https://fixture.example", "short"),
        ):
            with self.assertRaises(ValueError):
                deliver_webhooks(db, "one", url, secret, transport=transport)
        transport.post.return_value.status_code = 500
        self.assertEqual(0, deliver_webhooks(*args, batch=1, transport=transport))
        with db.transaction(write=True) as session:
            row = session.scalar(select(WebhookDelivery).where(WebhookDelivery.project == "one"))
            self.assertEqual(1, row.attempts)
            row.next_attempt = now()
        transport.post.side_effect = requests.Timeout()
        self.assertEqual(0, deliver_webhooks(*args, batch=1, transport=transport))
        with db.transaction(write=True) as session:
            row = session.scalar(select(WebhookDelivery).where(WebhookDelivery.project == "one"))
            self.assertEqual(2, row.attempts)
            row.next_attempt = now()
        transport.post.side_effect = None
        transport.post.return_value.status_code = 204
        with patch("rackledger.service.integrations.requests.Session", return_value=transport):
            self.assertEqual(1, deliver_webhooks(*args, batch=1))


class AnsiblePluginTests(unittest.TestCase):
    def test_callback_events(self):
        class CallbackBase:
            def __init__(self):
                self._display = Mock()

        modules = {
            name: ModuleType(name)
            for name in ("ansible", "ansible.plugins", "ansible.plugins.callback")
        }
        modules["ansible.plugins.callback"].CallbackBase = CallbackBase
        spec = importlib.util.spec_from_file_location(
            "rackledger_callback_fixture", "integrations/ansible/rackledger.py"
        )
        module = importlib.util.module_from_spec(spec)
        recorder = Mock()
        with (
            patch.dict(sys.modules, modules),
            patch("rackledger.ansible_callback.configured_recorder", return_value=recorder),
        ):
            spec.loader.exec_module(module)
            callback = module.CallbackModule()
        fixture = Mock()
        callback.v2_playbook_on_task_start(fixture._task, False)
        callback.v2_runner_on_ok(fixture)
        callback.v2_runner_on_failed(fixture)
        callback.v2_runner_on_unreachable(fixture)
        callback.v2_runner_on_skipped(fixture)
        self.assertEqual(4, recorder.record.call_count)
        recorder.record.side_effect = RuntimeError("fixture")
        callback.v2_runner_on_ok(fixture)
        callback._display.warning.assert_called_once()
