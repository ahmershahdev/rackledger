from datetime import timedelta
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select, text

from rackledger.db.models import Deployment, Server, now
from rackledger.service import ingest


def seed(db):
    with db.transaction(write=True) as session:
        if session.bind.dialect.name == "postgresql":
            session.execute(text("SELECT pg_advisory_xact_lock(82339170)"))
        if session.scalar(select(Server.id).where(Server.project == "demo").limit(1)):
            return
        names = ["edge-fra-01", "compute-lhr-03", "storage-hel-02", "compute-fra-04"]
        servers = [
            Server(
                id=str(uuid5(NAMESPACE_URL, f"rackledger/demo/server/{name}")),
                project="demo",
                name=name,
            )
            for name in names
        ]
        session.add_all(servers)
        session.flush()
        runs = [
            (0, "ubuntu-24.04", "succeeded", "ironic", 0),
            (1, "rocky-9.6", "failed", "ansible", 1),
            (2, "ubuntu-24.04", "succeeded", "ironic", 3),
            (3, "debian-13", "running", "shell", 5),
            (1, "rocky-9.6", "failed", "ansible", 8),
            (0, "ubuntu-24.04", "succeeded", "ironic", 12),
            (2, "ubuntu-24.04", "succeeded", "ansible", 18),
        ]
        for index, (server, image, state, source, hours) in enumerate(runs):
            row = Deployment(
                id=str(uuid5(NAMESPACE_URL, f"rackledger/demo/deployment/{index}")),
                server_id=servers[server].id,
                project="demo",
                actor="automation",
                image=image,
                source=source,
            )
            session.add(row)
            session.flush()
            row.started = now() - timedelta(hours=hours, minutes=18)

            def emit(kind, payload, suffix):
                ingest(
                    session,
                    "demo",
                    row.id,
                    {"id": f"demo-{index}-{suffix}", "kind": kind, "payload": payload},
                )

            emit("state", {"state": "running"}, "start")
            for order, name in enumerate(
                ["Prepare node", "Write image", "Configure network", "Boot validation"]
            ):
                if state == "running" and order >= 2:
                    break
                failed = state == "failed" and order == 2
                payload = {
                    "order": order,
                    "name": name,
                    "duration": 14000 + index * 2211 + order * 9000,
                    "state": "failed" if failed else "succeeded",
                }
                if failed:
                    payload["error"] = "Network provisioning timed out after 120 seconds"
                emit("step", payload, str(order))
                if failed:
                    break
            if state != "running":
                payload = {"state": state}
                if state == "failed":
                    payload["error"] = "Network provisioning timed out after 120 seconds"
                emit("state", payload, "finish")
                row.finished = row.started + timedelta(minutes=4 + index)
