"""Reproducible PostgreSQL history and event pagination benchmark."""

import argparse
import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from psycopg.types.json import Json
from sqlalchemy import create_engine, insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from rackledger.db.models import Base, Deployment, Server


def run(database_url, deployments, events_per_run, output):
    schema = "benchmark_" + uuid4().hex
    root = create_engine(database_url)
    with root.begin() as connection:
        connection.execute(CreateSchema(schema))
    url = make_url(database_url).update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    try:
        Base.metadata.create_all(engine)
        project = "benchmark"
        stamp = datetime.now(timezone.utc)
        servers = [
            {"id": str(uuid4()), "project": project, "name": f"node-{i:04d}", "created": stamp}
            for i in range(100)
        ]
        runs = [
            {
                "id": str(uuid4()),
                "project": project,
                "server_id": servers[i % 100]["id"],
                "image": "benchmark",
                "actor": "fixture",
                "source": "benchmark",
                "state": "succeeded",
                "started": stamp - timedelta(seconds=i),
                "finished": stamp,
                "event_count": events_per_run,
                "head_hash": "0" * 64,
                "archived": False,
            }
            for i in range(deployments)
        ]
        started = time.perf_counter()
        with engine.begin() as connection:
            connection.execute(insert(Server), servers)
            connection.execute(insert(Deployment), runs)
            raw = connection.connection.driver_connection
            with raw.cursor() as cursor:
                with cursor.copy(
                    "COPY events (id, project, deployment_id, sequence, kind, "
                    "payload, recorded, previous_hash, digest) FROM STDIN"
                ) as copy:
                    for index, run in enumerate(runs):
                        previous = "0" * 64
                        for sequence in range(1, events_per_run + 1):
                            identifier = f"{index}:{sequence}"
                            if sequence == 1:
                                kind, payload = "state", {"state": "running"}
                            elif sequence == events_per_run:
                                kind, payload = "state", {"state": "succeeded"}
                            else:
                                kind, payload = (
                                    "step",
                                    {
                                        "order": sequence - 2,
                                        "name": "Write image",
                                        "state": "succeeded",
                                        "duration": 100 + sequence,
                                    },
                                )
                            fields = [
                                project,
                                run["id"],
                                identifier,
                                sequence,
                                kind,
                                payload,
                                stamp.isoformat(),
                                previous,
                            ]
                            value = hashlib.sha256(
                                json.dumps(
                                    fields,
                                    sort_keys=True,
                                    ensure_ascii=False,
                                    separators=(",", ":"),
                                ).encode()
                            ).hexdigest()
                            copy.write_row(
                                (
                                    identifier,
                                    project,
                                    run["id"],
                                    sequence,
                                    kind,
                                    Json(payload),
                                    stamp,
                                    previous,
                                    value,
                                )
                            )
                            previous = value
                        run["head_hash"] = previous
                with cursor.copy(
                    'COPY steps (id, deployment_id, "order", name, state, duration) FROM STDIN'
                ) as copy:
                    for run in runs:
                        for sequence in range(2, events_per_run):
                            copy.write_row(
                                (
                                    str(uuid4()),
                                    run["id"],
                                    sequence - 2,
                                    "Write image",
                                    "succeeded",
                                    100 + sequence,
                                )
                            )
                cursor.executemany(
                    "UPDATE deployments SET head_hash=%s WHERE id=%s",
                    [(run["head_hash"], run["id"]) for run in runs],
                )
            connection.execute(text("ANALYZE"))
        elapsed = time.perf_counter() - started
        statements = [
            (
                "Project history",
                "SELECT * FROM deployments WHERE project=:project "
                "AND (started,id)<(:stamp,:marker) ORDER BY started DESC,id DESC LIMIT 25",
                {"project": project, "stamp": stamp, "marker": runs[0]["id"]},
            ),
            (
                "Server history",
                "SELECT * FROM deployments WHERE server_id=:server AND project=:project "
                "ORDER BY started DESC,id DESC LIMIT 25",
                {"project": project, "server": servers[0]["id"]},
            ),
            (
                "Event page",
                "SELECT * FROM events WHERE deployment_id=:deployment "
                "AND sequence>50 ORDER BY sequence LIMIT 25",
                {"deployment": runs[0]["id"]},
            ),
            (
                "Step page",
                'SELECT * FROM steps WHERE deployment_id=:deployment AND "order">50 '
                'ORDER BY "order" LIMIT 25',
                {"deployment": runs[0]["id"]},
            ),
        ]
        report = [
            "# PostgreSQL pagination benchmark",
            "",
            f"Seeded {deployments * events_per_run:,} hash-linked events across "
            f"{deployments:,} deployments in {elapsed:.2f} seconds.",
            "Fixture creation uses PostgreSQL COPY. Queries use the API's keyset predicates.",
            "",
        ]
        with engine.connect() as connection:
            version = connection.scalar(text("SELECT version()"))
            report.extend([version, ""])
            for name, query, parameters in statements:
                plan = connection.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + query), parameters)
                report.extend([f"## {name}", "", "```text", *(row[0] for row in plan), "```", ""])
        output.write_text("\n".join(report), encoding="utf-8")
    finally:
        engine.dispose()
        with root.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        root.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--deployments", type=int, default=1000)
    parser.add_argument("--events-per-run", type=int, default=1000)
    parser.add_argument("--audit", action="store_true", help="Write the disposable audit report")
    args = parser.parse_args()
    if args.deployments < 1 or args.events_per_run < 2:
        parser.error("At least one deployment and two events per run are required")
    root = Path(__file__).resolve().parents[1]
    output = root / "docs" / "performance.md"
    if args.audit:
        output = root / "audit-results" / "benchmark.md"
        output.parent.mkdir(exist_ok=True)
    run(
        os.environ["RACKLEDGER_BENCHMARK_DATABASE_URL"],
        args.deployments,
        args.events_per_run,
        output,
    )


if __name__ == "__main__":
    main()
