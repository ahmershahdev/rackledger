import json
import re
import secrets

from flask import Flask, jsonify
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import HTTPException

from rackledger.api import api
from rackledger.config import load
from rackledger.db import Database
from rackledger.policy import enforcer
from rackledger.service import ServiceError


def create_app(conf=None, *, initialize=False):
    conf = conf or load()
    app = Flask(__name__)
    tokens = json.loads(conf.tokens or "{}")
    if not isinstance(tokens, dict):
        raise ValueError("tokens must be a JSON object")
    for token, entry in tokens.items():
        if (
            not re.fullmatch("[a-f0-9]{64}", token)
            or not isinstance(entry, dict)
            or not isinstance(entry.get("project"), str)
            or not 1 <= len(entry["project"]) <= 128
            or entry["project"] == "demo"
            or not isinstance(entry.get("actor"), str)
            or not 1 <= len(entry["actor"]) <= 128
            or not isinstance(entry.get("roles"), list)
            or not entry["roles"]
            or not all(isinstance(role, str) for role in entry["roles"])
            or not set(entry["roles"]) <= {"admin", "member", "reader"}
        ):
            raise ValueError("Invalid token configuration")
    if tokens and (len(conf.secret_key) < 32):
        raise ValueError("Configure a secret key of at least 32 characters")
    app.config.update(
        TOKENS=tokens, KEYSTONE=conf.keystone, SECRET_KEY=conf.secret_key or secrets.token_hex(32)
    )
    db = Database(conf.database_url)
    app.extensions["db"] = db
    app.extensions["policy"] = enforcer(conf)
    if initialize or db.engine.dialect.name == "sqlite":
        db.initialize()
    app.register_blueprint(api)
    csrf = CSRFProtect()
    csrf.init_app(app)
    # The API relies on explicit token headers, so ambient browser credentials cannot authorize mutations.
    csrf.exempt(api)  # NOSONAR

    @app.errorhandler(ServiceError)
    @app.errorhandler(HTTPException)
    def errors(error):
        status = error.status if isinstance(error, ServiceError) else error.code
        description = str(error) if isinstance(error, ServiceError) else error.description
        return jsonify(error=description), status

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        return errors(ServiceError("Invalid CSRF token", 403))

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    if conf.keystone:
        from keystonemiddleware.auth_token import AuthProtocol

        app.wsgi_app = AuthProtocol(
            app.wsgi_app,
            {
                "delay_auth_decision": True,
                "service_token_roles_required": True,
                "oslo_config_config": conf,
            },
        )
    return app


def main():
    import sys

    from waitress import serve

    conf = load(sys.argv[1:])
    proxy = {}
    if conf.trusted_proxy:
        proxy = {
            "trusted_proxy": conf.trusted_proxy,
            "trusted_proxy_count": conf.trusted_proxy_count,
            "trusted_proxy_headers": {"x-forwarded-for", "x-forwarded-proto"},
        }
    serve(create_app(conf), host="0.0.0.0", port=conf.port, **proxy)
