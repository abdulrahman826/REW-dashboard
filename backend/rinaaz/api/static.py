"""Serves the built frontend (SPA fallback, immutable hashed assets) and adds the security headers to every response."""
import mimetypes
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

for _ext, _type in ((".js", "text/javascript"), (".mjs", "text/javascript"), (".css", "text/css"),
                    (".svg", "image/svg+xml"), (".woff2", "font/woff2"), (".map", "application/json")):
    mimetypes.add_type(_type, _ext)       # Windows reads these from the registry, where they are often wrong

SECURITY_HEADERS = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin"}
IMMUTABLE = "public, max-age=31536000, immutable"
NOT_BUILT = ("<!doctype html><meta charset=utf-8><title>Rinaaz</title>"
             "<p>Frontend not built - run the build (<code>npm run build</code> in <code>frontend/</code>) "
             "and reload.</p>")


def add_headers(response: Response, path: str) -> Response:
    for k, v in SECURITY_HEADERS.items():
        response.headers[k] = v
    if path == "/api" or path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")     # downloads keep the header they set
    return response


def _inside(root: Path, rel: str) -> Path | None:
    """`rel` under `root`, or None when it is not an existing regular file strictly inside it."""
    if not rel or any(c in rel for c in ("\\", ":", "\0")):      # backslash and drive/stream colons mean something on Windows
        return None
    try:
        root = root.resolve()
        target = (root / rel).resolve()
    except (OSError, ValueError):
        return None
    return target if target != root and target.is_relative_to(root) and target.is_file() else None


def install(app: FastAPI, dist) -> None:
    """Handle every request no route matched: it is the router's `default`, so routes added later still win."""
    dist = Path(dist) if dist else None        # looked at per request, so a build made later is picked up
    not_found = app.router.default

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        return add_headers(await call_next(request), request.url.path)

    def respond(request: Request) -> Response:
        rel = request.url.path.lstrip("/")
        if rel == "api" or rel.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        if request.method not in ("GET", "HEAD"):
            return JSONResponse({"detail": "Method Not Allowed"}, status_code=405, headers={"Allow": "GET, HEAD"})
        if rel.startswith("assets/"):
            found = _inside(dist / "assets", rel[len("assets/"):]) if dist else None
            if found is None:
                return JSONResponse({"detail": "Not Found"}, status_code=404)
            return FileResponse(found, headers={"Cache-Control": IMMUTABLE})
        page = _inside(dist, "index.html") if dist else None
        if page is not None:
            return FileResponse(page, headers={"Cache-Control": "no-cache"})
        if rel == "":
            return HTMLResponse(NOT_BUILT, status_code=503, headers={"Cache-Control": "no-store"})
        return JSONResponse({"detail": "Not Found"}, status_code=404)

    async def fallback(scope, receive, send):
        if scope["type"] != "http":
            return await not_found(scope, receive, send)
        await respond(Request(scope, receive))(scope, receive, send)

    app.router.default = fallback
