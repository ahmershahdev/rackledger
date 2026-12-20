import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import quote, urlsplit
from uuid import UUID

import requests
from sqlalchemy import select

from rackledger.db.models import IronicHistory, Server, WebhookDelivery, now
from rackledger.service import ServiceError, get


def import_ironic(db, endpoint, token, node, project, server_id, transport=None):
    if project == "demo":
        raise ValueError("The demo project is reserved for sample records")
    parsed = urlsplit(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Ironic endpoint must use HTTPS")
    if not token or not 1 <= len(node) <= 128:
        raise ValueError("Ironic token and node are required")
    transport = transport or requests.Session()
    endpoint = endpoint.rstrip("/")
    if endpoint.endswith("/v1"):
        endpoint = endpoint[:-3]
    marker = None
    imported = 0
    while True:
        params = {"limit": 100, "detail": "true"}
        if marker:
            params["marker"] = marker
        response = transport.get(
            f"{endpoint}/v1/nodes/{quote(node, safe='')}/history",
            params=params,
            headers={"X-Auth-Token": token, "X-OpenStack-Ironic-API-Version": "1.78"},
            timeout=30,
            allow_redirects=False,
        )
        response.raise_for_status()
        if response.is_redirect:
            raise ValueError("Unexpected Ironic redirect")
        records = response.json()["history"]
        if len(records) > 100:
            raise ValueError("Ironic returned an oversized page")
        with db.transaction(write=True) as session:
            get(session, Server, project, server_id, lock=True)
            for record in records:
                identifier = str(UUID(record["uuid"]))
                message = record["event"]
                severity = record["severity"]
                stamp = datetime.fromisoformat(record["created_at"])
                if (
                    not isinstance(message, str)
                    or len(message) > 65536
                    or not isinstance(severity, str)
                    or len(severity) > 32
                    or not stamp.tzinfo
                ):
                    raise ValueError("Invalid Ironic history record")
                existing = session.get(IronicHistory, (identifier, project))
                if existing:
                    if existing.server_id != server_id or existing.node != node:
                        raise ServiceError("Ironic event belongs to another server", 409)
                    continue
                session.add(
                    IronicHistory(
                        id=identifier,
                        project=project,
                        server_id=server_id,
                        node=node,
                        severity=severity,
                        message=message,
                        created=stamp,
                    )
                )
                imported += 1
        if len(records) < 100:
            return imported
        next_marker = records[-1]["uuid"]
        if marker == next_marker:
            raise ValueError("Ironic pagination did not advance")
        marker = next_marker


def deliver_webhooks(db, project, url, secret, batch=20, transport=None):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Webhook must use HTTPS")
    if len(secret) < 32 or not 1 <= batch <= 100:
        raise ValueError("Webhook signing secret must have at least 32 characters")
    transport = transport or requests.Session()
    delivered = 0
    for _ in range(batch):
        with db.transaction(write=True) as session:
            row = session.scalar(
                select(WebhookDelivery)
                .where(
                    WebhookDelivery.project == project,
                    WebhookDelivery.delivered.is_(None),
                    WebhookDelivery.next_attempt <= now(),
                )
                .order_by(WebhookDelivery.next_attempt, WebhookDelivery.id)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if row is None:
                break
            row.attempts += 1
            body = json.dumps(row.payload, sort_keys=True, separators=(",", ":")).encode()
            timestamp = str(int(now().timestamp()))
            signature = hmac.new(
                secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256
            ).hexdigest()
            try:
                response = transport.post(
                    url,
                    data=body,
                    timeout=10,
                    allow_redirects=False,
                    headers={
                        "Content-Type": "application/json",
                        "X-RackLedger-Delivery": row.id,
                        "X-RackLedger-Timestamp": timestamp,
                        "X-RackLedger-Signature": signature,
                    },
                )
                if 200 <= response.status_code < 300:
                    row.delivered = datetime.now(timezone.utc)
                    delivered += 1
                else:
                    row.next_attempt = now() + timedelta(
                        seconds=min(3600, 2 ** min(row.attempts, 12))
                    )
            except requests.RequestException:
                row.next_attempt = now() + timedelta(seconds=min(3600, 2 ** min(row.attempts, 12)))
    return delivered
