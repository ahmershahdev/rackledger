from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from rackledger.db.models import ArchivedEvent as ArchivedEvent
from rackledger.db.models import (
    Deployment,
    Server,
    now,
)
from rackledger.db.models import Event as Event
from rackledger.db.models import FailureGroup as FailureGroup
from rackledger.db.models import Step as Step
from rackledger.db.models import WebhookDelivery as WebhookDelivery

TRANSITIONS = {
    "queued": {"running", "cancelled"},
    "running": {"succeeded", "failed", "cancelled"},
    "succeeded": set(),
    "failed": set(),
    "cancelled": set(),
}
TERMINAL = {"succeeded", "failed", "cancelled"}


class ServiceError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def string(data, key, maximum=128):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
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
