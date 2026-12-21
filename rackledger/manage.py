import argparse
import hashlib
import os
import secrets

from sqlalchemy import select

from rackledger.config import load
from rackledger.db import Database
from rackledger.db.models import Deployment
from rackledger.demo import seed
from rackledger.service import verify


def main():
    parser = argparse.ArgumentParser(description="RackLedger administration")
    parser.add_argument("--config-file")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed")
    commands.add_parser("init")
    commands.add_parser("token")
    check = commands.add_parser("verify")
    check.add_argument("--deployment")
    archive_cmd = commands.add_parser("archive")
    archive_cmd.add_argument("--days", type=int, required=True)
    archive_cmd.add_argument("--batch", type=int, default=100)
    importer = commands.add_parser("import-ironic")
    importer.add_argument("--endpoint", required=True)
    importer.add_argument("--node", required=True)
    importer.add_argument("--project", required=True)
    importer.add_argument("--server", required=True)
    webhook = commands.add_parser("deliver-webhooks")
    webhook.add_argument("--project", required=True)
    args = parser.parse_args()
    if args.command == "token":
        token = secrets.token_urlsafe(48)
        print(f"Token: {token}\nSHA-256: {hashlib.sha256(token.encode()).hexdigest()}")
        return 0
    conf = load(["--config-file", args.config_file] if args.config_file else [])
    db = Database(conf.database_url)
    if args.command == "init":
        db.initialize()
    elif args.command == "seed":
        seed(db)
    elif args.command == "archive":
        from rackledger.service.retention import archive

        print(f"Archived {archive(db, args.days, args.batch)} deployment chains")
    elif args.command == "import-ironic":
        from rackledger.service.integrations import import_ironic

        print(
            f"Imported {import_ironic(db, args.endpoint, os.environ.get('IRONIC_TOKEN'), args.node, args.project, args.server)} records"
        )
    elif args.command == "deliver-webhooks":
        from rackledger.service.integrations import deliver_webhooks

        print(
            f"Delivered {deliver_webhooks(db, args.project, os.environ['RACKLEDGER_WEBHOOK_URL'], os.environ['RACKLEDGER_WEBHOOK_SECRET'])} webhooks"
        )
    else:
        failed = 0
        marker = ""
        found = False
        while True:
            with db.transaction() as session:
                query = (
                    select(Deployment.id)
                    .where(Deployment.id > marker)
                    .order_by(Deployment.id)
                    .limit(100)
                )
                if args.deployment:
                    query = query.where(Deployment.id == args.deployment)
                identifiers = list(session.scalars(query))
            if not identifiers:
                break
            for identifier in identifiers:
                with db.transaction() as session:
                    deployment = session.scalar(
                        select(Deployment).where(Deployment.id == identifier).with_for_update()
                    )
                    valid = verify(session, deployment)
                    print(f"{deployment.id}: {'valid' if valid else 'INVALID'}")
                    failed += not valid
                    found = True
            marker = identifiers[-1]
        if args.deployment and not found:
            print("Deployment not found")
            return 1
        return int(bool(failed))
    return 0
