"""HTTP API. Thin: parse input, check role, call services/calc/reports, shape output.
Assistants never receive profit, cost or scrap-value fields."""
import logging
import time

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.sessions import SessionMiddleware

from rinaaz import logging_setup
from rinaaz.autobackup import AutoBackup
from rinaaz.api import errors
from rinaaz.api import (audit, auth, backups, customers, dashboard, estimates, exports, expenses, jobs, payments, reference,
                        reports, scrap, settings, static, suppliers, users, workers, inventory, jobmaterial, finance, attachments, system)
from rinaaz.api.deps import UNREADABLE
from rinaaz.config import ConfigError, sqlite_path
from rinaaz.db import init_db, make_engine, make_session_factory
from rinaaz.throttle import LoginThrottle

log = logging.getLogger("rinaaz.http")


def create_app(database_url: str, secret_key: str, session_hours: int = 12, clock=time.time,
               throttle: LoginThrottle | None = None, log_dir=None, **options) -> FastAPI:
    """`clock` (epoch seconds) times sessions; `throttle` guards logins; `log_dir` turns on the rotating file log."""
    if log_dir is not None:
        logging_setup.setup(log_dir)
    engine = make_engine(database_url)
    init_db(engine)
    factory = make_session_factory(engine)
    app = FastAPI(title="Rinaaz", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=secret_key, same_site="lax", https_only=bool(options.get("https")),
                       max_age=session_hours * 3600)
    app.state.engine, app.state.session_factory = engine, factory
    try:
        db_path = sqlite_path(database_url)
    except ConfigError:         # e.g. an in-memory database: nothing to back up
        db_path = None
    app.state.options = {"db_path": db_path, **options, "session_hours": session_hours}
    app.state.session_hours, app.state.clock = session_hours, clock
    # a backup after the day's changes (production wiring only: tests keep the backup folder under their own control)
    app.state.auto_backup = AutoBackup(app.state.options) if options.get("auto_backup") else None

    @app.middleware("http")
    async def backup_after_changes(request: Request, call_next):
        response = await call_next(request)
        auto = request.app.state.auto_backup
        if auto is not None and request.method in ("POST", "PUT", "PATCH", "DELETE") and response.status_code < 400 \
                and request.url.path.startswith("/api/") and not request.url.path.startswith(("/api/backups", "/api/login", "/api/logout")):
            auto.after_write()
        return response
    app.state.throttle = throttle if throttle is not None else LoginThrottle()
    # wrong logins of one address whatever the name: stops guessing across names (and flooding out the counts above)
    app.state.address_throttle = LoginThrottle(limit=30, clock=app.state.throttle.clock)

    app.add_exception_handler(RequestValidationError, errors.validation_error)

    @app.exception_handler(OverflowError)           # an id, offset or date the database cannot hold, e.g. in a filter
    @app.exception_handler(UnicodeEncodeError)      # half of a surrogate pair
    async def unusable_input(request: Request, exc: Exception):
        detail = UNREADABLE if isinstance(exc, UnicodeEncodeError) else "number or date out of range"
        return JSONResponse({"detail": detail}, status_code=422)

    @app.exception_handler(Exception)
    async def server_error(request: Request, exc: Exception):
        log.error("500 %s on %s %s", type(exc).__name__, request.method, request.url.path)   # no message, no body
        return static.add_headers(JSONResponse({"detail": "internal error"}, status_code=500), request.url.path)

    api = APIRouter(prefix="/api")
    for module in (auth, reference, customers, jobs, payments, estimates, reports, scrap, dashboard, settings, users,
                   exports, audit, backups, suppliers, expenses, workers, inventory, jobmaterial, finance, attachments, system):
        api.include_router(module.router)
    app.include_router(api)
    static.install(app, options.get("frontend_dist"))
    return app


def create_app_from_config(cfg) -> FastAPI:
    """Production wiring: `cfg` is a rinaaz.config.Config. Raises ConfigError for a non-sqlite RINAAZ_DB."""
    return create_app(cfg.db_url, cfg.secret, session_hours=cfg.session_hours, log_dir=cfg.log_dir,
                      db_path=sqlite_path(cfg.db_url), backup_dir=cfg.backup_dir, backup_copy_dir=cfg.backup_copy_dir,
                      frontend_dist=cfg.frontend_dist, https=cfg.https, auto_backup=True)
