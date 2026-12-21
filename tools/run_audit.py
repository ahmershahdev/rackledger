"""Run the five-operator audit in disposable Docker containers."""

import argparse
import asyncio
import hashlib
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import requests
from audit_browser import browser_checks, cross_browser_checks


def free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def run(rounds):
    project_name = "rackledger-audit-" + uuid4().hex[:8]
    artifacts = Path("audit-results") / project_name
    app_port, db_port = free_port(), free_port()
    password = secrets.token_hex(32)
    tokens = {}
    accounts = []
    for index in range(5):
        project = f"audit-operator-{index + 1}"
        writer, reader = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
        accounts.append((project, writer, reader))
        for token, role in ((writer, "admin" if index == 0 else "member"), (reader, "reader")):
            tokens[hashlib.sha256(token.encode()).hexdigest()] = {
                "project": project,
                "actor": project + "-" + role,
                "roles": [role],
            }
    env = dict(
        os.environ,
        COMPOSE_PROJECT_NAME=project_name,
        RACKLEDGER_DB_PASSWORD=password,
        RACKLEDGER_SECRET_KEY=secrets.token_hex(32),
        RACKLEDGER_TOKENS=json.dumps(tokens),
        RACKLEDGER_BIND_PORT=str(app_port),
        RACKLEDGER_AUDIT_DB_PORT=str(db_port),
        RACKLEDGER_RATE_LIMIT="10000",
    )
    compose = [
        "docker",
        "compose",
        "-p",
        project_name,
        "-f",
        "compose.yaml",
        "-f",
        "compose.audit.yaml",
    ]
    endpoint = f"http://127.0.0.1:{app_port}"
    database = f"postgresql+psycopg://rackledger:{password}@127.0.0.1:{db_port}/"

    def command(args, **kwargs):
        return subprocess.run(compose + args, env=env, check=True, **kwargs)

    try:
        command(["up", "-d", "--build", "app"])
        for _ in range(90):
            try:
                if requests.get(endpoint + "/healthz", timeout=2).json() == {"status": "ok"}:
                    break
            except (requests.RequestException, ValueError):
                pass
            time.sleep(1)
        else:
            raise RuntimeError("Compose app did not become healthy")
        command(["exec", "-T", "db", "createdb", "-U", "rackledger", "migration_test"])
        uid = command(["exec", "-T", "app", "id", "-u"], capture_output=True, text=True)
        assert uid.stdout.strip() == "10001"
        status = command(
            ["exec", "-T", "app", "cat", "/proc/self/status"], capture_output=True, text=True
        )
        assert "NoNewPrivs:\t1" in status.stdout and "CapEff:\t0000000000000000" in status.stdout

        def operator(account):
            project, token, reader = account
            user_env = dict(
                env,
                AUDIT_PROJECT=project,
                AUDIT_TOKEN=token,
                AUDIT_READER=reader,
                AUDIT_ROUNDS=str(rounds),
            )
            result = subprocess.run(
                compose
                + [
                    "run",
                    "--rm",
                    "--no-deps",
                    "-T",
                    "-e",
                    "AUDIT_PROJECT",
                    "-e",
                    "AUDIT_TOKEN",
                    "-e",
                    "AUDIT_READER",
                    "-e",
                    "AUDIT_ROUNDS",
                    "user",
                ],
                env=user_env,
                check=True,
                capture_output=True,
                text=True,
                timeout=300,
            )
            return json.loads(result.stdout.strip().splitlines()[-1])

        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(operator, accounts))
        print(json.dumps({"container_workloads": results}, indent=2), flush=True)
        artifacts.mkdir(parents=True, exist_ok=True)
        (artifacts / "workloads.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
        browser_error = None
        try:
            asyncio.run(browser_checks(endpoint, accounts, artifacts, rounds))
            asyncio.run(cross_browser_checks(endpoint))
        except Exception as error:
            browser_error = error
            print(f"Browser audit failed: {error}", file=sys.stderr, flush=True)
        test_env = dict(
            os.environ,
            RACKLEDGER_API_TEST_DATABASE_URL=database + "rackledger",
            RACKLEDGER_TEST_DATABASE_URL=database + "migration_test",
            RACKLEDGER_ENDPOINT=endpoint,
            RACKLEDGER_TOKEN=accounts[0][1],
        )
        openstack = Path(sys.executable).with_name(
            "openstack.exe" if os.name == "nt" else "openstack"
        )
        output = subprocess.run(
            [
                str(openstack),
                "--os-auth-type",
                "none",
                "rackledger",
                "server",
                "list",
                "-f",
                "json",
            ],
            env=test_env,
            check=True,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert any(server["name"] == accounts[0][0] for server in json.loads(output.stdout))
        subprocess.run(
            [
                sys.executable,
                "-m",
                "coverage",
                "run",
                "--parallel-mode",
                "-m",
                "unittest",
                "discover",
            ],
            env=test_env,
            check=True,
            timeout=300,
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "coverage",
                "run",
                "--parallel-mode",
                "tools/benchmark.py",
                "--deployments",
                "10",
                "--events-per-run",
                "100",
                "--audit",
            ],
            env=dict(test_env, RACKLEDGER_BENCHMARK_DATABASE_URL=database + "rackledger"),
            check=True,
            timeout=120,
        )
        report = Path("audit-results/benchmark.md")
        shutil.copyfile(report, artifacts / "benchmark.md")
        verified = command(
            ["exec", "-T", "app", "rackledger-manage", "verify"], capture_output=True, text=True
        )
        print(f"Verified {len(verified.stdout.splitlines())} deployment chains")
        command(["exec", "-T", "app", "rackledger-manage", "archive", "--days", "90"])
        if browser_error:
            raise browser_error
        print(f"Audit reports saved to {artifacts}")
    finally:
        command(["down", "--volumes", "--remove-orphans"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=30)
    args = parser.parse_args()
    if not 30 <= args.rounds <= 100:
        parser.error("rounds must be between 30 and 100")
    run(args.rounds)
