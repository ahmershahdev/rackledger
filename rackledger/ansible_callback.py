import hashlib
import json
import os
import time
from collections import defaultdict

from rackledger.client import Client


class DeploymentRecorder:
    def __init__(self, client, deployments, run_id):
        self.client = client
        self.deployments = deployments
        self.run_id = run_id
        self.orders = defaultdict(int)
        self.started = {}
        self.events = {}

    def start(self, task_id):
        self.started[task_id] = time.monotonic()

    def record(self, host, task_id, name, state, error=None):
        deployment = self.deployments.get(host)
        if not deployment:
            return
        key = (host, task_id)
        if key in self.events:
            return self.client.emit(deployment, self.events[key])
        duration = round((time.monotonic() - self.started.get(task_id, time.monotonic())) * 1000)
        payload = {
            "order": self.orders[host],
            "name": name[:128],
            "state": state,
            "duration": max(0, duration),
        }
        if state == "failed":
            payload["error"] = (error or "Ansible task failed")[:4096]
        identifier = hashlib.sha256(f"{self.run_id}:{host}:{task_id}".encode()).hexdigest()
        event = {"id": identifier, "kind": "step", "payload": payload}
        self.events[key] = event
        self.orders[host] += 1
        return self.client.emit(deployment, event)


def configured_recorder():
    return DeploymentRecorder(
        Client(),
        json.loads(os.environ["RACKLEDGER_ANSIBLE_DEPLOYMENTS"]),
        os.environ["RACKLEDGER_ANSIBLE_RUN_ID"],
    )
