import json
import os
import tempfile
from pathlib import Path

from sqlalchemy.engine import make_url

from rackledger.app import create_app
from rackledger.config import load


def create_hosted_app(conf=None):
    conf = conf or load()
    if os.environ.get("VERCEL") == "1":
        authenticated = bool(json.loads(conf.tokens or "{}")) or conf.keystone
        if not os.environ.get("RACKLEDGER_DATABASE_URL") and conf.demo and not authenticated:
            database = Path(tempfile.gettempdir()) / "rackledger-public-demo.db"
            conf.set_override("database_url", "sqlite:///" + database.as_posix())
        if make_url(conf.database_url).get_backend_name() != "postgresql" and (
            authenticated or not conf.demo
        ):
            raise ValueError("Hosted authenticated workspaces require persistent PostgreSQL")
    return create_app(conf)
