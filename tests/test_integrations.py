from unittest.mock import Mock

from rackledger.ansible_callback import DeploymentRecorder
from rackledger.service.integrations import deliver_webhooks, import_ironic
from tests.test_api import ApiFixture


class IntegrationTests(ApiFixture):
    def test_import_and_retry(self):
        transport = Mock()
        response = transport.get.return_value
        response.is_redirect = False
        response.json.return_value = {
            "history": [
                {
                    "uuid": "12345678-1234-1234-1234-123456789012",
                    "severity": "ERROR",
                    "event": "Deploy error",
                    "created_at": "2026-01-01T12:00:00+00:00",
                }
            ]
        }
        args = (
            self.app.extensions["db"],
            "https://ironic.example",
            "fixture",
            "node-1",
            "one",
            self.server,
        )
        self.assertEqual(1, import_ironic(*args, transport=transport))
        self.assertEqual(0, import_ironic(*args, transport=transport))
        result = self.client.get(f"/v1/servers/{self.server}/ironic-history", headers=self.headers)
        self.assertEqual("Deploy error", result.json["items"][0]["message"])

    def test_webhook_delivery_retry(self):
        self.emit("start", "running")
        self.emit("finish", "failed", error="failure 42")
        transport = Mock()
        transport.post.return_value.status_code = 204
        args = (self.app.extensions["db"], "one", "https://receiver.example", "s" * 32)
        self.assertEqual(1, deliver_webhooks(*args, transport=transport))
        self.assertEqual(0, deliver_webhooks(*args, transport=transport))
        self.assertEqual(1, transport.post.call_count)
        self.assertIn("X-RackLedger-Signature", transport.post.call_args.kwargs["headers"])

    def test_ansible_recorder(self):
        client = Mock()
        recorder = DeploymentRecorder(client, {"node": self.deployment}, "run")
        recorder.start("task")
        recorder.record("node", "task", "Write image", "succeeded")
        event = client.emit.call_args.args[1]
        self.assertEqual("step", event["kind"])
        self.assertEqual(0, event["payload"]["order"])
