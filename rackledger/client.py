import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import requests


@dataclass(frozen=True)
class Page:
    items: list[dict[str, Any]]
    next_marker: str | None


class Client:
    def __init__(self, endpoint=None, token=None, version="1.1"):
        self.endpoint = (endpoint or os.environ.get("RACKLEDGER_ENDPOINT", "")).rstrip("/")
        token = token or os.environ.get("RACKLEDGER_TOKEN")
        parsed = urlsplit(self.endpoint)
        if not parsed.hostname or parsed.scheme not in {"http", "https"}:
            raise ValueError("Set RACKLEDGER_ENDPOINT to the service URL")
        if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise ValueError("HTTPS is required for remote endpoints")
        if not token:
            raise ValueError("Set RACKLEDGER_TOKEN")
        self.session = requests.Session()
        self.session.headers.update(
            {"X-Auth-Token": token, "OpenStack-API-Version": f"rackledger {version}"}
        )

    def request(self, method, path, **kwargs):
        response = self.session.request(
            method,
            self.endpoint + "/v1/" + path.lstrip("/"),
            timeout=30,
            allow_redirects=False,
            **kwargs,
        )
        response.raise_for_status()
        if response.is_redirect:
            raise ValueError("Unexpected API redirect")
        return response.json()

    def list(self, path, **params) -> Page:
        return Page(**self.request("GET", path, params=params))

    def show(self, identifier) -> dict[str, Any]:
        return self.request("GET", f"deployments/{identifier}")

    def emit(self, identifier, event):
        return self.request("POST", f"deployments/{identifier}/events", json=event)
