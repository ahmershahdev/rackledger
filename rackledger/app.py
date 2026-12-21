import gzip
import hashlib
import json
import re
import secrets
import time
import unicodedata
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import brotli
from flask import (
    Flask,
    Response,
    abort,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFError, CSRFProtect
from markupsafe import escape
from sqlalchemy import delete, func, select
from werkzeug.exceptions import HTTPException

from rackledger.api import api, page
from rackledger.config import load
from rackledger.db import Database
from rackledger.db.models import Deployment, FailureGroup, RateBucket, Server, Step
from rackledger.demo import seed
from rackledger.policy import enforcer
from rackledger.service import INVALID_TEXT, ServiceError, get, verify


def rate_check(db, limit):
    from sqlalchemy.dialects.postgresql import insert as pg_insert
    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

    window = int(time.time() // 60)
    category = "login" if request.endpoint == "login" else "general"
    key = hashlib.sha256(f"{request.remote_addr or 'unknown'}:{category}".encode()).hexdigest()
    with db.transaction(write=True) as store:
        insert = pg_insert if store.bind.dialect.name == "postgresql" else sqlite_insert
        statement = insert(RateBucket).values(key=key, window=window, count=1)
        count = store.scalar(
            statement.on_conflict_do_update(
                index_elements=["key", "window"], set_={"count": RateBucket.count + 1}
            ).returning(RateBucket.count)
        )
        if count == 1:
            store.execute(delete(RateBucket).where(RateBucket.window < window - 2))
    return count <= limit


def deployment_slug(name):
    normalized = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return (
        re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")[:80].rstrip("-") or "deployment"
    )


def create_app(conf=None, *, initialize=False):
    conf = conf or load()
    app = Flask(__name__, static_folder=None)
    static_directory = Path(app.root_path, "static")
    asset_versions = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()[:16]
        for path in static_directory.iterdir()
        if path.is_file()
    }
    compressed_assets = {}
    for filename in asset_versions:
        path = static_directory / filename
        if path.suffix in {".css", ".js", ".svg", ".txt"}:
            data = path.read_bytes()
            compressed_assets[filename] = {
                "identity": data,
                "br": brotli.compress(data, quality=5),
                "gzip": gzip.compress(data, mtime=0),
            }
    templates = Path(app.root_path, "templates")
    offline_revision = hashlib.sha256(
        json.dumps(asset_versions, sort_keys=True).encode()
        + (templates / "offline.html").read_bytes()
        + (templates / "service-worker.js").read_bytes()
    ).hexdigest()[:16]

    @app.get("/static/<path:filename>", endpoint="static")
    def static_file(filename):
        if filename not in asset_versions:
            abort(404)
        if filename not in compressed_assets:
            return send_from_directory(static_directory, filename)
        variants = compressed_assets[filename]
        encoding = request.accept_encodings.best_match(("br", "gzip", "identity"), "identity")
        data = variants[encoding]
        response = send_file(
            BytesIO(data),
            download_name=filename,
            conditional=True,
            etag=hashlib.sha256(data).hexdigest(),
        )
        response.vary.add("Accept-Encoding")
        if encoding != "identity":
            response.headers["Content-Encoding"] = encoding
        return response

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
    public_url = conf.public_url.rstrip("/")
    origin = urlsplit(public_url)
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username
        or origin.password
        or origin.path
        or origin.query
        or origin.fragment
    ):
        raise ValueError("public_url must be an HTTPS origin")
    app.config.update(
        SECRET_KEY=conf.secret_key or secrets.token_hex(32),
        SESSION_COOKIE_HTTPONLY=True,
        WTF_CSRF_FIELD_NAME="csrf",
        WTF_CSRF_SSL_STRICT=False,
        SESSION_COOKIE_SECURE=conf.secure_cookies,
        SESSION_COOKIE_SAMESITE="Strict",
        MAX_CONTENT_LENGTH=65536,
        MAX_FORM_MEMORY_SIZE=65536,
        MAX_FORM_PARTS=20,
        TOKENS=tokens,
        KEYSTONE=conf.keystone,
        PUBLIC_URL=public_url,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    )
    db = Database(conf.database_url)
    app.extensions["db"] = db
    app.extensions["policy"] = enforcer(conf)
    if initialize or db.engine.dialect.name == "sqlite":
        db.initialize()
    if conf.demo:
        seed(db)
    app.register_blueprint(api)

    @app.before_request
    def security():
        g.nonce = secrets.token_urlsafe(24)
        g.version = "1.0"
        if request.content_length and request.content_length > app.config["MAX_CONTENT_LENGTH"]:
            abort(413)
        if len(request.query_string) > 4096 or INVALID_TEXT.search(request.path):
            raise ServiceError("Invalid request URL")
        if any(INVALID_TEXT.search(value) for _, value in request.args.items(multi=True)):
            raise ServiceError("Invalid request parameter")
        if request.endpoint not in {"static", "offline", "service_worker"} and not rate_check(
            db, min(conf.rate_limit, 15) if request.endpoint == "login" else conf.rate_limit
        ):
            raise ServiceError("Too many requests. Try again in a minute.", 429)
        if request.path.startswith("/v1"):
            header = request.headers.get("OpenStack-API-Version", "")
            versions = [part.strip().split() for part in header.split(",") if part.strip()]
            for parts in versions:
                if parts[0] == "rackledger":
                    if len(parts) != 2 or not re.fullmatch(
                        r"latest|[1-9][0-9]*\.(?:0|[1-9][0-9]*)", parts[1]
                    ):
                        raise ServiceError("Malformed microversion")
                    g.version = "1.1" if parts[1] == "latest" else parts[1]
                    if g.version not in {"1.0", "1.1"}:
                        g.version = "1.0"
                        raise ServiceError("Supported microversions are 1.0 through 1.1", 406)
        elif request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            allowed_origins = {request.host_url.rstrip("/"), public_url}
            request_origin = request.headers.get("Origin")
            if request_origin and request_origin not in allowed_origins:
                raise ServiceError("Invalid request origin", 403)
            if request.is_secure:
                try:
                    referrer = urlsplit(request.referrer or "")
                except ValueError as error:
                    raise ServiceError("Invalid request origin", 403) from error
                reference_origin = f"{referrer.scheme}://{referrer.netloc}"
                if reference_origin not in allowed_origins:
                    raise ServiceError("Invalid request origin", 403)

    @app.after_request
    def headers(response):
        nonce = getattr(g, "nonce", secrets.token_urlsafe(24))
        response.headers["Content-Security-Policy"] = (
            f"default-src 'none'; script-src 'nonce-{nonce}' 'strict-dynamic'; "
            "style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; worker-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if conf.secure_cookies:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        if request.path.startswith("/v1"):
            response.headers["OpenStack-API-Version"] = f"rackledger {getattr(g, 'version', '1.0')}"
            response.headers["OpenStack-API-Minimum-Version"] = "1.0"
            response.headers["OpenStack-API-Maximum-Version"] = "1.1"
            response.vary.add("OpenStack-API-Version")
        if request.endpoint == "static" and response.status_code < 400:
            version = asset_versions.get(request.view_args.get("filename"))
            if version and request.args.get("v") == version:
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                response.headers["Cache-Control"] = "public, max-age=0, must-revalidate"
        else:
            response.headers["Cache-Control"] = "no-store, no-transform"
        if response.status_code == 429:
            response.headers["Retry-After"] = str(60 - int(time.time() % 60))
        if response.mimetype == "text/html":
            public = (
                request.endpoint in {"dashboard", "about"}
                and response.status_code == 200
                and not request.query_string
                and not session.get("identity")
                and (request.endpoint == "about" or conf.demo)
            )
            response.headers["X-Robots-Tag"] = "index, follow" if public else "noindex, nofollow"
        return response

    @app.errorhandler(ServiceError)
    @app.errorhandler(HTTPException)
    def errors(error):
        status = error.status if isinstance(error, ServiceError) else error.code
        description = str(error) if isinstance(error, ServiceError) else error.description
        if request.path.startswith("/v1"):
            result = {"error": description}
            if status == 406:
                result.update(min_version="1.0", max_version="1.1")
            return jsonify(result), status
        return render_template("error.html", status=status, message=description), status

    def current_project():
        entry = tokens.get(session.get("identity"))
        if entry:
            return entry["project"]
        return "demo" if conf.demo else None

    @app.context_processor
    def context():
        def asset(filename):
            return url_for("static", filename=filename, v=asset_versions[filename])

        return {
            "nonce": getattr(g, "nonce", ""),
            "public_url": public_url,
            "signed_in": session.get("identity") in tokens,
            "demo_enabled": conf.demo,
            "workspace_access": bool(tokens),
            "asset": asset,
            "deployment_slug": deployment_slug,
        }

    @app.get("/")
    def dashboard():
        project = current_project()
        if project is None:
            return redirect(url_for("login"))
        with db.transaction() as store:
            totals = dict(
                store.execute(
                    select(Deployment.state, func.count())
                    .where(Deployment.project == project)
                    .group_by(Deployment.state)
                ).all()
            )
            total = sum(totals.values())
            server_count = store.scalar(
                select(func.count()).select_from(Server).where(Server.project == project)
            )
            query = select(Deployment).where(Deployment.project == project)
            state = request.args.get("state", "")
            search = request.args.get("q", "").strip()[:128]
            if state in {"queued", "running", "succeeded", "failed", "cancelled"}:
                query = query.where(Deployment.state == state)
            if search:
                query = query.join(Server, Server.id == Deployment.server_id).where(
                    Server.name.icontains(search, autoescape=True)
                    | Deployment.image.icontains(search, autoescape=True)
                )
            results = page(store, query, Deployment, (Deployment.started, Deployment.id))
            ids = {row["server_id"] for row in results["items"]}
            names = dict(
                store.execute(
                    select(Server.id, Server.name).where(
                        Server.project == project, Server.id.in_(ids)
                    )
                ).all()
            )
            groups = list(
                store.scalars(
                    select(FailureGroup)
                    .where(FailureGroup.project == project)
                    .order_by(FailureGroup.count.desc())
                    .limit(5)
                )
            )
            return render_template(
                "dashboard.html",
                rows=results["items"],
                names=names,
                next_marker=results["next_marker"],
                totals=totals,
                total=total,
                servers=server_count,
                groups=groups,
                state=state,
                search=search,
                project=project,
            )

    @app.get("/deployments/<identifier>")
    @app.get("/deployments/<identifier>/<slug>")
    def detail(identifier, slug=None):
        project = current_project()
        if project is None:
            return redirect(url_for("login"))
        with db.transaction() as store:
            row = get(store, Deployment, project, identifier, lock=True)
            server = get(store, Server, project, row.server_id)
            canonical_slug = deployment_slug(server.name)
            if slug != canonical_slug:
                target = url_for("detail", identifier=identifier, slug=canonical_slug)
                query = urlencode(list(request.args.items(multi=True)))
                return redirect(target + ("?" + query if query else ""))
            steps = page(
                store, select(Step).where(Step.deployment_id == identifier), Step, (Step.order,)
            )
            valid = verify(store, row)
            return render_template(
                "detail.html",
                row=row,
                server=server,
                steps=steps["items"],
                next_marker=steps["next_marker"],
                valid=valid,
            )

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if not tokens:
            if conf.demo:
                return redirect(url_for("dashboard"))
            raise ServiceError("Workspace token sign-in is not configured", 503)
        if request.method == "POST":
            token = request.form.get("token", "")
            digest = hashlib.sha256(token.encode()).hexdigest() if len(token) <= 4096 else ""
            if digest not in tokens:
                return render_template("login.html", error="Invalid access token"), 401
            session.clear()
            session["identity"] = digest
            session.permanent = True
            return redirect(url_for("dashboard"))
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("dashboard"))

    @app.get("/about")
    def about():
        return render_template("about.html")

    @app.get("/offline")
    def offline():
        return render_template("offline.html")

    @app.get("/service-worker.js")
    def service_worker():
        response = Response(
            render_template("service-worker.js", revision=offline_revision),
            mimetype="application/javascript",
        )
        response.headers["Service-Worker-Allowed"] = "/"
        return response

    @app.get("/robots.txt")
    def robots():
        return Response(
            f"User-agent: *\nAllow: /\nDisallow: /v1/\nDisallow: /login\n"
            f"Disallow: /deployments/\nDisallow: /offline\nSitemap: {public_url}/sitemap.xml\n",
            mimetype="text/plain",
        )

    @app.get("/sitemap.xml")
    def sitemap():
        urls = [public_url + "/", public_url + "/about"]
        content = "".join(f"<url><loc>{escape(url)}</loc></url>" for url in urls)
        return Response(
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + content + "</urlset>",
            mimetype="application/xml",
        )

    @app.get("/llms.txt")
    @app.get("/llms-full.txt")
    def llms():
        return static_file(request.path[1:])

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        return errors(ServiceError("Invalid CSRF token", 403))

    @app.get("/healthz")
    def health():
        return jsonify(status="ok")

    csrf = CSRFProtect()
    csrf.init_app(app)
    # API authorization uses explicit request headers and never ambient session cookies.
    csrf.exempt(api)  # NOSONAR

    if conf.keystone:
        from keystonemiddleware.auth_token import AuthProtocol

        app.wsgi_app = AuthProtocol(
            app.wsgi_app,
            {
                "delay_auth_decision": True,
                "service_token_roles_required": True,  # nosec B105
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
    serve(
        create_app(conf),
        host=conf.host,
        port=conf.port,
        max_request_header_size=32768,
        max_request_body_size=65536,
        channel_timeout=30,
        **proxy,
    )
