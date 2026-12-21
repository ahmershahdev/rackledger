"""Exercise a single isolated operator against a local Compose stack."""

import json
import os
import statistics
import time
from uuid import uuid4

import requests


def workload(endpoint, token, reader, project, rounds):
    session = requests.Session()
    session.headers.update({"X-Auth-Token": token, "OpenStack-API-Version": "rackledger 1.1"})
    latencies = []

    def call(method, path, expected=200, **kwargs):
        start = time.perf_counter()
        response = session.request(method, endpoint + "/v1" + path, timeout=30, **kwargs)
        latencies.append((time.perf_counter() - start) * 1000)
        if response.status_code != expected:
            raise AssertionError(f"{method} {path}: {response.status_code}, expected {expected}")
        return response

    def event(deployment, key, kind, payload, expected=201):
        path = f"/deployments/{deployment}/events"
        return call("POST", path, expected, json={"id": key, "kind": kind, "payload": payload})

    prefix = uuid4().hex
    server = call("POST", "/servers", 201, json={"name": project}).json()["id"]
    call("POST", "/servers", 409, json={"name": project})
    for index in range(rounds):
        deployment = call(
            "POST",
            "/deployments",
            201,
            json={
                "server_id": server,
                "image": "ubuntu-audit",
                "source": "audit",
            },
        ).json()["id"]
        key = f"{prefix}-{index}"
        event(deployment, key + "-start", "state", {"state": "running"})
        event(deployment, key + "-start", "state", {"state": "running"}, 200)
        failed = index % 3 == 0
        event(
            deployment,
            key + "-step",
            "step",
            {
                "order": 0,
                "name": "Write image",
                "state": "succeeded",
                "duration": 100 + index,
            },
        )
        finish = (
            {"state": "failed", "error": "Synthetic timeout 42"}
            if failed
            else {
                "state": "cancelled" if index % 3 == 1 else "succeeded",
            }
        )
        if failed:
            event(
                deployment,
                key + "-failure",
                "step",
                {
                    "order": 1,
                    "name": "Boot",
                    "state": "failed",
                    "duration": 5,
                    "error": finish["error"],
                },
            )
        event(deployment, key + "-finish", "state", finish)
        event(deployment, key + "-illegal", "state", {"state": "running"}, 409)
        detail = call("GET", f"/deployments/{deployment}").json()
        assert detail["state"] == finish["state"]
        assert call("GET", f"/deployments/{deployment}/verify").json()["valid"]
        assert call("GET", f"/deployments/{deployment}/steps").json()["items"]
        first = call("GET", f"/deployments/{deployment}/events?limit=1").json()
        second = call(
            "GET",
            f"/deployments/{deployment}/events",
            params={
                "limit": 1,
                "marker": first["next_marker"],
            },
        ).json()
        assert first["items"][0]["sequence"] < second["items"][0]["sequence"]
    assert call("GET", "/servers").json()["items"][0]["name"] == project
    first = call("GET", "/deployments?limit=1").json()
    assert first["items"][0]["server_id"] == server
    assert len(call("GET", f"/servers/{server}/history?limit=100").json()["items"]) == rounds
    call("GET", f"/servers/{server}/ironic-history")
    assert call("GET", "/failures").json()["items"]
    assert (
        call("GET", "/timing", params={"step": "Write image"}).json()["current"]["count"] == rounds
    )
    assert "rackledger_events" in call("GET", "/metrics").text
    readonly = {"X-Auth-Token": reader}
    call("GET", f"/deployments/{deployment}", headers=readonly)
    call("POST", "/servers", 403, headers=readonly, json={"name": "denied"})
    call("GET", "/servers", 401, headers={"X-Auth-Token": "invalid"})
    return {
        "actor": project,
        "runs": rounds,
        "requests": len(latencies),
        "median_ms": round(statistics.median(latencies), 2),
        "p95_ms": round(statistics.quantiles(latencies, n=100)[94], 2),
        "max_ms": round(max(latencies), 2),
    }


if __name__ == "__main__":
    print(
        json.dumps(
            workload(
                os.environ["AUDIT_ENDPOINT"],
                os.environ["AUDIT_TOKEN"],
                os.environ["AUDIT_READER"],
                os.environ["AUDIT_PROJECT"],
                int(os.environ.get("AUDIT_ROUNDS", "30")),
            )
        )
    )
