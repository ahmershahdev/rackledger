import hashlib
from datetime import datetime, timezone

from flask import Blueprint, Response, current_app, g, jsonify, request
from sqlalchemy import func, select, tuple_

from rackledger.db.models import (
    ArchivedEvent,
    Deployment,
    Event,
    FailureGroup,
    IronicHistory,
    Server,
    Step,
)
from rackledger.service import (
    ServiceError,
    create_deployment,
    get,
    ingest,
    register,
    serialize,
    verify,
)
from rackledger.service.analytics import timing

api = Blueprint("api", __name__, url_prefix="/v1")


def identity():
    settings = current_app.config
    token = request.headers.get("X-Auth-Token", "")
    authorization = request.headers.get("Authorization", "")
    if not token and authorization.startswith("Bearer "):
        token = authorization[7:]
    if token and len(token) <= 4096:
        entry = settings["TOKENS"].get(hashlib.sha256(token.encode()).hexdigest())
        if entry:
            return entry
    if settings["KEYSTONE"] and request.environ.get("HTTP_X_IDENTITY_STATUS") == "Confirmed":
        project = request.environ.get("HTTP_X_PROJECT_ID")
        actor = request.environ.get("HTTP_X_USER_ID")
        roles = request.environ.get("HTTP_X_ROLES", "").split(",")
        if project and actor and project != "demo":
            return {"project": project, "actor": actor, "roles": roles}
    raise ServiceError("A valid authentication token is required", 401)


def authorized(rule="read"):
    entry = identity()
    if not current_app.extensions["policy"].enforce(rule, {}, entry):
        raise ServiceError("Permission denied", 403)
    return entry


def body():
    if not request.is_json:
        raise ServiceError("Content-Type must be application/json", 415)
    data = request.get_json()
    if not isinstance(data, dict):
        raise ServiceError("Request must be a JSON object")
    return data


def page(session, query, model, ordering=None):
    try:
        limit = int(request.args.get("limit", "25"))
    except ValueError as error:
        raise ServiceError("Invalid limit") from error
    if not 1 <= limit <= 100:
        raise ServiceError("limit must be between 1 and 100")
    columns = ordering or (model.id,)
    marker = request.args.get("marker")
    if marker:
        if len(marker) > 200:
            raise ServiceError("Invalid marker")
        if len(columns) == 2:
            try:
                stamp, identifier = marker.split("|", 1)
                parsed = datetime.fromisoformat(stamp)
                if parsed.tzinfo is None or len(identifier) != 36:
                    raise ValueError("Invalid marker")
                parsed = parsed.astimezone(timezone.utc)
                query = query.where(tuple_(*columns) < (parsed, identifier))
            except (ValueError, OverflowError) as error:
                raise ServiceError("Invalid marker") from error
        elif model in (Step, Event, ArchivedEvent):
            try:
                number = int(marker)
                if not 0 <= number <= 2147483647:
                    raise ValueError("Invalid marker")
                query = query.where(columns[0] > number)
            except ValueError as error:
                raise ServiceError("Invalid marker") from error
        else:
            query = query.where(columns[0] > marker)
    query = (
        query.order_by(*(col.desc() for col in columns))
        if len(columns) == 2
        else query.order_by(*columns)
    )
    rows = list(session.scalars(query.limit(limit + 1)))
    next_marker = None
    if len(rows) > limit:
        rows.pop()
        values = serialize(rows[-1])
        next_marker = "|".join(str(values[column.key]) for column in columns)
    return {"items": [serialize(row) for row in rows], "next_marker": next_marker}


def db():
    return current_app.extensions["db"]


def deployment_output(row):
    data = serialize(row)
    if g.version == "1.0":
        data.pop("head_hash")
        data.pop("event_count")
    return data


@api.get("/")
def discovery():
    """GET /v1/ — discover supported microversions."""
    return jsonify(
        version={"id": "v1", "status": "CURRENT", "min_version": "1.0", "max_version": "1.1"}
    )


@api.route("/servers", methods=["GET", "POST"])
def servers():
    """GET or POST /v1/servers — list or register project servers."""
    entry = authorized("write" if request.method == "POST" else "read")
    with db().transaction(write=request.method == "POST") as session:
        if request.method == "POST":
            return jsonify(serialize(register(session, entry["project"], body()))), 201
        return jsonify(
            page(session, select(Server).where(Server.project == entry["project"]), Server)
        )


@api.route("/deployments", methods=["GET", "POST"])
def deployments():
    """GET or POST /v1/deployments — list or create deployment records."""
    entry = authorized("write" if request.method == "POST" else "read")
    with db().transaction(write=request.method == "POST") as session:
        if request.method == "POST":
            row = create_deployment(session, entry["project"], entry["actor"], body())
            return jsonify(deployment_output(row)), 201
        return jsonify(history_response(session, entry["project"]))


def history_response(session, project, server=None):
    query = select(Deployment).where(Deployment.project == project)
    if server:
        query = query.where(Deployment.server_id == server)
    for key in ("state", "source", "image", "actor"):
        value = request.args.get(key)
        if value:
            if len(value) > 256:
                raise ServiceError("Invalid filter")
            query = query.where(getattr(Deployment, key) == value)
    result = page(session, query, Deployment, (Deployment.started, Deployment.id))
    if g.version == "1.0":
        for row in result["items"]:
            row.pop("head_hash")
            row.pop("event_count")
    return result


@api.get("/servers/<identifier>/history")
def history(identifier):
    """GET /v1/servers/{id}/history — filtered keyset-paginated history."""
    entry = authorized()
    with db().transaction() as session:
        get(session, Server, entry["project"], identifier)
        return jsonify(history_response(session, entry["project"], identifier))


@api.get("/servers/<identifier>/ironic-history")
def ironic_history(identifier):
    """GET /v1/servers/{id}/ironic-history — imported node events."""
    entry = authorized()
    with db().transaction() as session:
        get(session, Server, entry["project"], identifier)
        return jsonify(
            page(
                session,
                select(IronicHistory).where(
                    IronicHistory.project == entry["project"], IronicHistory.server_id == identifier
                ),
                IronicHistory,
                (IronicHistory.created, IronicHistory.id),
            )
        )


@api.get("/deployments/<identifier>")
def deployment(identifier):
    """GET /v1/deployments/{id} — return a project deployment."""
    entry = authorized()
    with db().transaction() as session:
        row = get(session, Deployment, entry["project"], identifier)
        return jsonify(deployment_output(row))


@api.route("/deployments/<identifier>/events", methods=["GET", "POST"])
def events(identifier):
    """GET or POST /v1/deployments/{id}/events — list or ingest events."""
    entry = authorized("write" if request.method == "POST" else "read")
    with db().transaction(write=request.method == "POST") as session:
        if request.method == "POST":
            row, inserted = ingest(session, entry["project"], identifier, body())
            return jsonify(serialize(row)), 201 if inserted else 200
        row = get(session, Deployment, entry["project"], identifier, lock=True)
        model = ArchivedEvent if row.archived else Event
        query = select(model).where(model.deployment_id == identifier)
        return jsonify(page(session, query, model, (model.sequence,)))


@api.get("/deployments/<identifier>/steps")
def steps(identifier):
    """GET /v1/deployments/{id}/steps — list execution steps."""
    entry = authorized()
    with db().transaction() as session:
        get(session, Deployment, entry["project"], identifier)
        return jsonify(
            page(session, select(Step).where(Step.deployment_id == identifier), Step, (Step.order,))
        )


@api.get("/deployments/<identifier>/verify")
def verification(identifier):
    """GET /v1/deployments/{id}/verify — check every event and the head hash."""
    entry = authorized()
    with db().transaction() as session:
        row = get(session, Deployment, entry["project"], identifier, lock=True)
        return jsonify(valid=verify(session, row))


@api.get("/failures")
def failures():
    """GET /v1/failures — list recurring failure groups."""
    entry = authorized()
    with db().transaction() as session:
        return jsonify(
            page(
                session,
                select(FailureGroup).where(FailureGroup.project == entry["project"]),
                FailureGroup,
                (FailureGroup.fingerprint,),
            )
        )


@api.get("/timing")
def step_timing():
    """GET /v1/timing — median and p95 step timings across two periods."""
    entry = authorized()
    name = request.args.get("step", "")
    try:
        days = int(request.args.get("days", "7"))
    except ValueError as error:
        raise ServiceError("Invalid days") from error
    if not name or len(name) > 128 or not 1 <= days <= 90:
        raise ServiceError("Specify a step name and days between 1 and 90")
    with db().transaction() as session:
        return jsonify(timing(session, entry["project"], name, days))


@api.get("/metrics")
def metrics():
    """GET /v1/metrics — project-scoped Prometheus exposition."""
    from prometheus_client import CollectorRegistry, Gauge, generate_latest

    entry = authorized()
    registry = CollectorRegistry()
    deployments_gauge = Gauge(
        "rackledger_deployments", "Deployment count by state", ["state"], registry=registry
    )
    events_gauge = Gauge("rackledger_events", "Recorded event count", registry=registry)
    with db().transaction() as session:
        for state, count in session.execute(
            select(Deployment.state, func.count())
            .where(Deployment.project == entry["project"])
            .group_by(Deployment.state)
        ):
            deployments_gauge.labels(state=state).set(count)
        events_gauge.set(
            session.scalar(
                select(func.coalesce(func.sum(Deployment.event_count), 0)).where(
                    Deployment.project == entry["project"]
                )
            )
        )
    return Response(generate_latest(registry), mimetype="text/plain; version=0.0.4")
