"""HTTP API. Thin: parse input, check role, call services/calc/reports, shape output.
Assistants never receive profit, cost or scrap-value fields."""
from fastapi import APIRouter, FastAPI
from starlette.middleware.sessions import SessionMiddleware

from rinaaz.api import (auth, customers, dashboard, estimates, exports, jobs, payments, reference, reports, scrap,
                        settings, users)
from rinaaz.db import init_db, make_engine, make_session_factory


def create_app(database_url: str, secret_key: str, **options) -> FastAPI:
    engine = make_engine(database_url)
    init_db(engine)
    factory = make_session_factory(engine)
    app = FastAPI(title="Rinaaz", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(SessionMiddleware, secret_key=secret_key, same_site="lax", https_only=False)
    app.state.engine, app.state.session_factory, app.state.options = engine, factory, options

    api = APIRouter(prefix="/api")
    for module in (auth, reference, customers, jobs, payments, estimates, reports, scrap, dashboard, settings, users,
                   exports):
        api.include_router(module.router)
    app.include_router(api)
    return app
