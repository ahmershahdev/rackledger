import hashlib

from flask import Blueprint, current_app, request

from rackledger.db.models import ArchivedEvent as ArchivedEvent
from rackledger.db.models import Deployment as Deployment
from rackledger.db.models import Event as Event
from rackledger.db.models import FailureGroup as FailureGroup
from rackledger.db.models import IronicHistory as IronicHistory
from rackledger.db.models import Server as Server
from rackledger.db.models import Step as Step
from rackledger.service import ServiceError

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
