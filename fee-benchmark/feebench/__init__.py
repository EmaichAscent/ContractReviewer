"""CLI Contract Review fee-benchmark app (separate from the existing ContractReviewer app and from Cam Ascent)."""
from __future__ import annotations

import logging

from flask import Flask, Response, jsonify, render_template, request
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.middleware.proxy_fix import ProxyFix

from . import access, envguard, storage
from .audit import AuditWriteError
from .config import Settings
from .formguard import FormGuard
from .db import make_engine
from .timeutil import fmt_et

MSG_SAVE_FAILED = "Could not save. Try again."
csrf = CSRFProtect()


def create_app(settings: Settings | None = None, extra_blueprints=(), **config_overrides) -> Flask:
    settings = settings or Settings.from_env()
    # Third-party PDF parsers log page content at DEBUG. Keep document text out of app logs.
    for name in ("pdfminer", "pdfminer.psparser", "pdfminer.pdfinterp", "pdfminer.pdfdocument",
                 "pdfminer.pdfpage", "pdfplumber", "PIL", "pypdf", "pypdf.generic", "pypdf._reader"):
        logging.getLogger(name).setLevel(logging.ERROR)
    app = Flask(__name__)
    app.config.update(
        SETTINGS=settings,
        SECRET_KEY=settings.secret_key,
        SESSION_COOKIE_NAME="cli_fb_form",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=settings.force_https,
        SESSION_COOKIE_SAMESITE="Lax",
        # One file may be exactly max_upload_mb; the extra megabyte is multipart overhead
        # so a file at the limit still reaches the view. The view refuses anything larger
        # with "File is larger than N MB". Each library upload is its own request.
        MAX_CONTENT_LENGTH=(settings.max_upload_mb * 1024 * 1024) + (1024 * 1024),
        # Keep the HTTPS same-origin check. Browsers send Referer for a same-site
        # form post because FormGuard sets Referrer-Policy: same-origin.
        WTF_CSRF_SSL_STRICT=True,
        WTF_CSRF_TIME_LIMIT=None,
        PREFERRED_URL_SCHEME="https" if settings.force_https else "http",
    )
    app.config.update(config_overrides)

    if settings.trusted_proxy_count > 0:
        n = settings.trusted_proxy_count
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=n, x_proto=n, x_host=n)

    engine = make_engine(settings.database_url)
    envguard.check_database(engine, settings.app_env)
    app.extensions["feebench_engine"] = engine
    app.extensions["feebench_storage"] = storage.prepare(settings.storage_dir, settings.app_env)

    _install_https(app)
    access.install(app)
    csrf.init_app(app)

    from .views import (admin_stubs, audit_views, auth_views, catalog, clients, extract_views, fees,
                        health, library, reading, users)

    for bp in (auth_views.bp, library.bp, clients.bp, users.bp, audit_views.bp, admin_stubs.bp, health.bp,
               catalog.bp, fees.bp, reading.bp, extract_views.bp, *extra_blueprints):
        app.register_blueprint(bp)

    from .processing import ProcessingWorker
    from .seedload import SeedLoader
    try:
        with engine.begin() as conn:
            SeedLoader.seed_all(conn)
    except Exception:
        app.logger.exception("seed failed")
    worker = ProcessingWorker(app)
    app.extensions["feebench_worker"] = worker
    # Decision Q1: pull fees out of files already read when 1B starts. Safe to run twice.
    if not app.config.get("TESTING") or app.config.get("EXTRACT_EXISTING_ON_START"):
        from .processing import ExtractExisting
        try:
            ExtractExisting.run(app)
        except Exception as exc:
            app.logger.error("extract existing failed error=%s", type(exc).__name__)
    original_dispose = engine.dispose

    def _dispose(*args, **kwargs):
        worker.stop()
        return original_dispose(*args, **kwargs)

    engine.dispose = _dispose
    # Tests drain the reader themselves so TRUNCATE cannot deadlock with the worker.
    if not app.config.get("TESTING") or app.config.get("START_READER"):
        worker.start()

    app.config["ROLE_TABLE"] = access.role_table(app)
    missing = access.undeclared_routes(app)
    if missing:
        raise RuntimeError("Routes without a declared role: " + ", ".join(missing))

    app.jinja_env.filters["et"] = fmt_et

    @app.context_processor
    def inject_user():
        from flask import g

        return {"me": g.get("cli_user"), "app_env": settings.app_env}

    @app.after_request
    def security_headers(resp: Response):
        # No page is ever cached, so Back after sign-out shows nothing (CLI-US-002 AC5).
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        FormGuard.apply(resp)
        # script-src 'self' is the library upload script only (drag-and-drop, one request per file,
        # then a same-origin fetch that refreshes the file list). No inline script and no third-party script.
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; form-action 'self'")
        if settings.force_https:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return resp

    @app.errorhandler(SQLAlchemyError)
    @app.errorhandler(AuditWriteError)
    def save_failed(exc):
        app.logger.exception("database/audit failure")
        if request.path.startswith("/api/"):
            return jsonify(error=MSG_SAVE_FAILED), 500
        return render_template("message.html", title="Error", message=MSG_SAVE_FAILED), 500

    @app.errorhandler(CSRFError)
    def csrf_failed(exc):
        return render_template("message.html", title="Form expired",
                               message="This form expired. Go back, reload the page and try again."), 400

    @app.errorhandler(404)
    def not_found(exc):
        if request.path.startswith("/api/"):
            return jsonify(error="Not found"), 404
        return render_template("message.html", title="Not found", message="Page not found."), 404

    @app.errorhandler(413)
    def too_large(exc):
        return render_template("message.html", title="File too large",
                               message=f"File is larger than {settings.max_upload_mb} MB"), 413

    return app


def _install_https(app: Flask) -> None:
    settings: Settings = app.config["SETTINGS"]

    @app.before_request
    def require_https():
        if not settings.force_https or request.is_secure:
            return None
        if request.path == "/healthz":
            return None  # platform health probe inside the private network; returns only {"status":"ok"}
        target = "https://" + request.host + request.full_path.rstrip("?")
        resp = Response(b"", status=301)  # no page content over http
        resp.headers["Location"] = target
        return resp
