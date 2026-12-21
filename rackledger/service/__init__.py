import hashlib
import json
import re
from datetime import datetime, timezone

from sqlalchemy import case, select
from sqlalchemy.exc import IntegrityError

from rackledger.db.models import (
    ArchivedEvent,
    Deployment,
    Event,
    FailureGroup,
    Server,
    Step,
    WebhookDelivery,
    now,
)

TRANSITIONS = {
    "queued": {"running", "cancelled"},
    "running": {"succeeded", "failed", "cancelled"},
    "succeeded": set(),
    "failed": set(),
    "cancelled": set(),
}
TERMINAL = {"succeeded", "failed", "cancelled"}
INVALID_TEXT = re.compile(r"[\x00\ud800-\udfff]")


class ServiceError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def string(data, key, maximum=128):
    value = data.get(key)
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > maximum
        or INVALID_TEXT.search(value)
    ):
        raise ServiceError(f"{key} must be a nonempty string of at most {maximum} characters")
    return value.strip()


def serialize(row):
    result = {}
    for column in row.__table__.columns:
        if column.name == "project":
            continue
        value = getattr(row, column.name)
        if isinstance(value, datetime):
            value = (
                value.replace(tzinfo=value.tzinfo or timezone.utc)
                .astimezone(timezone.utc)
                .isoformat()
            )
        result[column.name] = value
    return result


def get(session, model, project, identifier, lock=False):
    query = select(model).where(model.project == project, model.id == identifier)
    if lock:
        query = query.with_for_update()
    result = session.scalar(query)
    if result is None:
        raise ServiceError("Resource not found", 404)
    return result


def register(session, project, data):
    row = Server(project=project, name=string(data, "name"))
    session.add(row)
    try:
        session.flush()
    except IntegrityError as error:
        raise ServiceError("Server name already registered", 409) from error
    return row


def create_deployment(session, project, actor, data):
    server = get(session, Server, project, string(data, "server_id", 36))
    row = Deployment(
        server_id=server.id,
        project=project,
        actor=actor,
        image=string(data, "image", 256),
        source=string(data, "source"),
    )
    session.add(row)
    session.flush()
    return row


def transition(deployment, state):
    if state not in TRANSITIONS[deployment.state]:
        raise ServiceError(f"Cannot transition from {deployment.state} to {state}", 409)
    deployment.state = state
    if state in TERMINAL:
        deployment.finished = now()


def digest(event):
    fields = [
        event.project,
        event.deployment_id,
        event.id,
        event.sequence,
        event.kind,
        event.payload,
        serialize(event)["recorded"],
        event.previous_hash,
    ]
    return hashlib.sha256(
        json.dumps(fields, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def ingest(session, project, identifier, data):
    deployment = get(session, Deployment, project, identifier, lock=True)
    event_id = string(data, "id")
    kind = string(data, "kind", 32)
    payload = data.get("payload")
    if not isinstance(payload, dict):
        raise ServiceError("payload must be an object")
    allowed = (
        {"state", "error"} if kind == "state" else {"order", "name", "state", "duration", "error"}
    )
    if not payload.keys() <= allowed or any(
        value is not None
        and (
            type(value) not in (str, int)
            or isinstance(value, str)
            and (len(value) > 4096 or INVALID_TEXT.search(value))
            or isinstance(value, int)
            and not -2147483648 <= value <= 2147483647
        )
        for value in payload.values()
    ):
        raise ServiceError("Invalid event payload fields")
    prior = session.get(Event, (event_id, project)) or session.get(
        ArchivedEvent, (event_id, project)
    )
    if prior:
        if (prior.deployment_id, prior.kind, prior.payload) != (identifier, kind, payload):
            raise ServiceError("Event id already used with different content", 409)
        return prior, False
    if deployment.state in TERMINAL:
        raise ServiceError("Deployment has finished", 409)
    if kind == "state":
        state = string(payload, "state", 20)
        transition(deployment, state)
        if state == "failed":
            record_failure(session, project, string(payload, "error", 4096))
            session.add(
                WebhookDelivery(
                    deployment_id=deployment.id,
                    project=project,
                    payload={"deployment_id": deployment.id, "state": state, "event_id": event_id},
                )
            )
    elif kind == "step":
        if deployment.state != "running":
            raise ServiceError("Steps require a running deployment", 409)
        order = payload.get("order")
        duration = payload.get("duration")
        state = string(payload, "state", 20)
        if type(order) is not int or not 0 <= order <= 1000000:
            raise ServiceError("Invalid step order")
        if type(duration) is not int or not 0 <= duration <= 2147483647:
            raise ServiceError("duration must be a nonnegative integer in milliseconds")
        if state not in {"succeeded", "failed", "skipped"}:
            raise ServiceError("Invalid step state")
        error = string(payload, "error", 4096) if state == "failed" else None
        if session.scalar(
            select(Step.id).where(Step.deployment_id == identifier, Step.order == order)
        ):
            raise ServiceError("Step order already recorded", 409)
        session.add(
            Step(
                deployment_id=identifier,
                order=order,
                name=string(payload, "name"),
                state=state,
                duration=duration,
                error=error,
            )
        )
    else:
        raise ServiceError("Unknown event kind")
    event = Event(
        id=event_id,
        project=project,
        deployment_id=identifier,
        sequence=deployment.event_count + 1,
        kind=kind,
        payload=payload,
        recorded=now(),
        previous_hash=deployment.head_hash,
    )
    event.digest = digest(event)
    deployment.event_count = event.sequence
    deployment.head_hash = event.digest
    session.add(event)
    try:
        session.flush()
    except IntegrityError as error:
        raise ServiceError("Event id or step already recorded", 409) from error
    return event, True


def fingerprint(message):
    normalized = re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27,}\b|\b0x[0-9a-f]+\b|\d+", "#", message.lower())
    return hashlib.sha256(" ".join(normalized.split()).encode()).hexdigest()


def record_failure(session, project, message):
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    insert = pg_insert if session.bind.dialect.name == "postgresql" else sqlite_insert
    stamp = now()
    statement = insert(FailureGroup).values(
        project=project,
        fingerprint=fingerprint(message),
        message=message,
        count=1,
        first_seen=stamp,
        last_seen=stamp,
    )
    session.execute(
        statement.on_conflict_do_update(
            index_elements=["project", "fingerprint"],
            set_={
                "count": FailureGroup.count + 1,
                "first_seen": case(
                    (FailureGroup.first_seen > stamp, stamp), else_=FailureGroup.first_seen
                ),
                "last_seen": case(
                    (FailureGroup.last_seen < stamp, stamp), else_=FailureGroup.last_seen
                ),
            },
        )
    )


def verify(session, deployment):
    previous = "0" * 64
    count = 0
    model = ArchivedEvent if deployment.archived else Event
    events = session.scalars(
        select(model)
        .where(model.deployment_id == deployment.id)
        .order_by(model.sequence)
        .execution_options(yield_per=500)
    )
    for event in events:
        count += 1
        if (
            event.sequence != count
            or event.previous_hash != previous
            or event.digest != digest(event)
        ):
            return False
        previous = event.digest
    return count == deployment.event_count and previous == deployment.head_hash
