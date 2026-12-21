import sys
from importlib.metadata import version

from cliff.app import App
from cliff.commandmanager import CommandManager
from cliff.lister import Lister
from cliff.show import ShowOne

from rackledger.client import Client


class ListCommand(Lister):
    columns = ()
    path = ""

    def get_parser(self, prog_name):
        parser = super().get_parser(prog_name)
        parser.add_argument("--limit", type=int, default=25)
        parser.add_argument("--marker")
        return parser

    def take_action(self, parsed_args):
        result = Client().list(self.path, limit=parsed_args.limit, marker=parsed_args.marker)
        if result.next_marker:
            self.app.stderr.write(f"Next marker: {result.next_marker}\n")
        return self.columns, [[row.get(key) for key in self.columns] for row in result.items]


class ServerList(ListCommand):
    """List registered servers."""

    path = "servers"
    columns = ("id", "name", "created")


class DeploymentList(ListCommand):
    """List deployment records."""

    path = "deployments"
    columns = ("id", "server_id", "image", "state", "source", "started")


class HistoryList(DeploymentList):
    """List deployment history for a server."""

    def get_parser(self, prog_name):
        parser = super().get_parser(prog_name)
        parser.add_argument("server")
        return parser

    def take_action(self, parsed_args):
        self.path = f"servers/{parsed_args.server}/history"
        return super().take_action(parsed_args)


class HistoryShow(ShowOne):
    """Show one deployment's metadata."""

    def get_parser(self, prog_name):
        parser = super().get_parser(prog_name)
        parser.add_argument("deployment")
        return parser

    def take_action(self, parsed_args):
        result = Client().show(parsed_args.deployment)
        return tuple(result), tuple(result.values())


class ServerCreate(ShowOne):
    """Register a server."""

    def get_parser(self, prog_name):
        parser = super().get_parser(prog_name)
        parser.add_argument("name")
        return parser

    def take_action(self, parsed_args):
        result = Client().request("POST", "servers", json={"name": parsed_args.name})
        return tuple(result), tuple(result.values())


class DeploymentCreate(ShowOne):
    """Start a queued deployment record."""

    def get_parser(self, prog_name):
        parser = super().get_parser(prog_name)
        parser.add_argument("server")
        parser.add_argument("--image", required=True)
        parser.add_argument("--source", required=True)
        return parser

    def take_action(self, parsed_args):
        result = Client().request(
            "POST",
            "deployments",
            json={
                "server_id": parsed_args.server,
                "image": parsed_args.image,
                "source": parsed_args.source,
            },
        )
        return tuple(result), tuple(result.values())


class HistoryVerify(ShowOne):
    """Verify the recorded event chain."""

    def get_parser(self, prog_name):
        parser = super().get_parser(prog_name)
        parser.add_argument("deployment")
        return parser

    def take_action(self, parsed_args):
        result = Client().request("GET", f"deployments/{parsed_args.deployment}/verify")
        return tuple(result), tuple(result.values())


def main():
    manager = CommandManager("rackledger.commands")
    for name, command in {
        "server list": ServerList,
        "server create": ServerCreate,
        "deployment list": DeploymentList,
        "deployment create": DeploymentCreate,
        "deployment show": HistoryShow,
        "history list": HistoryList,
        "history show": HistoryShow,
        "history verify": HistoryVerify,
    }.items():
        manager.add_command(name, command)
    return App(
        description="RackLedger deployment history", version=version("rackledger"), command_manager=manager
    ).run(sys.argv[1:])
