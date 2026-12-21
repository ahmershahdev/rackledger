import hashlib
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from importlib.metadata import version
from unittest.mock import Mock, patch

import requests

from rackledger import cli, emitter, manage, osc
from rackledger.ansible_callback import configured_recorder
from rackledger.client import Client, Page
from rackledger.db import Database
from rackledger.db.models import Event
from tests.test_api import ApiFixture


class CommandTests(ApiFixture):
    def test_cli_version_matches_distribution(self):
        with patch("rackledger.cli.App") as app:
            cli.main()
        self.assertEqual(app.call_args.kwargs["version"], version("rackledger"))

    def test_management_commands(self):
        db = self.app.extensions["db"]

        def invoke(*args):
            output = io.StringIO()
            with patch.object(sys, "argv", ["rackledger-manage", *args]), redirect_stdout(output):
                result = manage.main()
            return result, output.getvalue()

        with patch("rackledger.manage.Database", return_value=db):
            self.assertEqual(0, invoke("init")[0])
            self.assertEqual(0, invoke("seed")[0])
            _, output = invoke("token")
            token, digest = [line.split(": ", 1)[1] for line in output.splitlines()]
            self.assertEqual(hashlib.sha256(token.encode()).hexdigest(), digest)
            self.assertEqual(0, invoke("verify")[0])
            self.assertEqual(0, invoke("verify", "--deployment", self.deployment)[0])
            self.assertEqual(1, invoke("verify", "--deployment", "missing")[0])
            self.assertEqual(0, invoke("archive", "--days", "90")[0])
            with patch.dict(
                os.environ,
                {
                    "IRONIC_TOKEN": "fixture",
                    "RACKLEDGER_WEBHOOK_URL": "https://fixture.example",
                    "RACKLEDGER_WEBHOOK_SECRET": "s" * 32,
                },
            ):
                with patch(
                    "rackledger.service.integrations.import_ironic", return_value=1
                ) as importer:
                    self.assertEqual(
                        0,
                        invoke(
                            "import-ironic",
                            "--endpoint",
                            "https://fixture.example",
                            "--node",
                            "node",
                            "--project",
                            "one",
                            "--server",
                            self.server,
                        )[0],
                    )
                    importer.assert_called_once()
                with patch(
                    "rackledger.service.integrations.deliver_webhooks", return_value=1
                ) as webhook:
                    self.assertEqual(0, invoke("deliver-webhooks", "--project", "one")[0])
                    webhook.assert_called_once()
            self.emit("start", "running")
            with db.transaction(write=True) as session:
                session.get(Event, ("start", "one")).digest = "a" * 64
            self.assertEqual(1, invoke("verify", "--deployment", self.deployment)[0])

    def test_cli_actions_and_formats(self):
        client = Mock()
        client.list.return_value = Page([{"id": "one", "name": "node"}], "marker")
        client.show.return_value = {"id": "one", "state": "queued"}
        client.request.return_value = {"id": "one", "valid": True}
        commands = [
            ["server", "list"],
            ["server", "create", "node"],
            ["deployment", "list"],
            ["deployment", "create", "node", "--image", "os", "--source", "test"],
            ["deployment", "show", "one"],
            ["history", "list", "node"],
            ["history", "show", "one"],
            ["history", "verify", "one"],
        ]
        for command in commands:
            with (
                patch("rackledger.cli.Client", return_value=client),
                patch.object(sys, "argv", ["rackledger", *command, "-f", "json"]),
                patch("sys.stdout", new_callable=io.StringIO),
                patch("sys.stderr", new_callable=io.StringIO),
            ):
                self.assertEqual(0, cli.main())
                self.assertTrue(json.loads(sys.stdout.getvalue()))
        client.list.return_value = Page([], None)
        command = cli.ServerList(Mock(), Mock())
        parser = command.get_parser("rackledger")
        with patch("rackledger.cli.Client", return_value=client):
            self.assertEqual([], command.take_action(parser.parse_args([]))[1])

    def test_emitter_and_plugin(self):
        client = Mock()
        client.emit.return_value = {"id": "one"}
        args = ["rackledger-emit", self.deployment, "event", "state", '{"state":"running"}']
        with (
            patch.object(sys, "argv", args),
            patch("rackledger.emitter.Client", return_value=client),
            redirect_stdout(io.StringIO()),
        ):
            emitter.main()
        client.emit.assert_called_once_with(
            self.deployment,
            {
                "id": "event",
                "kind": "state",
                "payload": {"state": "running"},
            },
        )
        from argparse import ArgumentParser

        parser = osc.build_option_parser(ArgumentParser())
        self.assertEqual("1", parser.parse_args([]).os_rackledger_api_version)
        with patch("rackledger.client.Client", return_value=client):
            self.assertIs(client, osc.make_client(None))
        with (
            patch("rackledger.ansible_callback.Client", return_value=client),
            patch.dict(
                os.environ,
                {
                    "RACKLEDGER_ANSIBLE_DEPLOYMENTS": json.dumps({"node": self.deployment}),
                    "RACKLEDGER_ANSIBLE_RUN_ID": "run",
                },
            ),
        ):
            recorder = configured_recorder()
            self.assertIsNone(recorder.record("unknown", "task", "Write", "skipped"))
            recorder.record("node", "task", "Write", "failed")
            recorder.record("node", "task", "Write", "failed")
            self.assertEqual(client.emit.call_args_list[-1], client.emit.call_args_list[-2])


class ClientBoundaryTests(unittest.TestCase):
    def test_transport_and_configuration(self):
        with patch.dict(os.environ, {}, clear=True):
            for endpoint in ("", "ftp://localhost", "http://remote.example"):
                with self.assertRaises(ValueError):
                    Client(endpoint, "fixture")
            with self.assertRaises(ValueError):
                Client("https://remote.example")
        with patch.dict(
            os.environ,
            {"RACKLEDGER_ENDPOINT": "http://localhost:8000/", "RACKLEDGER_TOKEN": "fixture"},
        ):
            client = Client()
        response = Mock()
        response.json.return_value = {"items": [], "next_marker": None}
        response.is_redirect = False
        with patch.object(client.session, "request", return_value=response) as request:
            self.assertEqual(Page([], None), client.list("servers"))
            client.show("one")
            client.emit("one", {"id": "event"})
            self.assertFalse(request.call_args.kwargs["allow_redirects"])
            response.is_redirect = True
            with self.assertRaises(ValueError):
                client.request("GET", "servers")
            response.raise_for_status.side_effect = requests.HTTPError("failure")
            with self.assertRaises(requests.HTTPError):
                client.request("GET", "servers")
        self.assertEqual(
            "https://remote.example", Client("https://remote.example", "fixture").endpoint
        )
        with self.assertRaises(ValueError):
            Database("mysql://")
        from rackledger.config import list_opts

        self.assertIn("database_url", [option.name for option in list_opts()[0][1]])
