"""Public demo HTTP surface. No private Streamlit views or filesystem routes."""

import asyncio
import base64
import sys
from contextlib import asynccontextmanager
import hmac
import json
import os
from pathlib import Path
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route
from .config import ROOT
from .public_service import PublicService, PublicError, MAX_BODY

COOKIE = "framecraft_visitor"
STATIC = {
    "app.js": ("static/public/app.js", "text/javascript"),
    "state.mjs": ("static/public/state.mjs", "text/javascript"),
    "api.mjs": ("static/public/api.mjs", "text/javascript"),
    "dom.mjs": ("static/public/dom.mjs", "text/javascript"),
    "references.mjs": ("static/public/references.mjs", "text/javascript"),
    "editor.mjs": ("static/public/editor.mjs", "text/javascript"),
    "results.mjs": ("static/public/results.mjs", "text/javascript"),
    "style.css": ("static/public/style.css", "text/css"),
    "canvas.js": ("static/selection/canvas.js", "text/javascript"),
    "canvas.html": ("static/selection/canvas.html", "text/html"),
    "canvas.css": ("static/selection/canvas.css", "text/css"),
}


def create_app(service=None, origin=None, secure=True, start_workers=True):
    service = service or PublicService()
    origin = (origin or os.environ.get("FRAMECRAFT_PUBLIC_ORIGIN", "http://127.0.0.1:8504")).rstrip(
        "/"
    )

    @asynccontextmanager
    async def lifespan(app):
        if start_workers:
            service.start()
        yield
        service.close()

    def visitor(request, mutate=False):
        session = service.session(request.cookies.get(COOKIE))
        if mutate:
            if request.headers.get("origin") != origin or not hmac.compare_digest(
                request.headers.get("x-framecraft-csrf", ""), session["csrf"]
            ):
                raise PublicError("Reload this page before trying again.", 403)
        return session

    async def body(request, limit=MAX_BODY):
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise PublicError("Send a JSON scene request.", 415)
        length = request.headers.get("content-length")
        if length:
            try:
                if int(length) < 0 or int(length) > limit:
                    raise PublicError("This upload is too large.", 413)
            except ValueError:
                raise PublicError("Invalid request length.") from None
        chunks = []
        size = 0
        try:
            async with asyncio.timeout(15):
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise PublicError("This upload is too large.", 413)
                    chunks.append(chunk)
            return json.loads(b"".join(chunks))
        except (ValueError, RecursionError):
            raise PublicError("Invalid JSON request.") from None
        except TimeoutError:
            raise PublicError("Upload timed out. Please try again.", 408) from None

    async def prepare_photo(request):
        current = visitor(request, True)
        service.begin_conversion(current["id"])
        process = None
        try:
            length = request.headers.get("content-length")
            if length:
                try:
                    if not 0 <= int(length) <= 20 * 1024 * 1024:
                        raise PublicError("Choose a photo smaller than 20 MB.", 413)
                except ValueError:
                    raise PublicError("Invalid upload length.") from None
            size = 0
            data = bytearray()
            async with asyncio.timeout(30):
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > 20 * 1024 * 1024:
                        raise PublicError("Choose a photo smaller than 20 MB.", 413)
                    data.extend(chunk)
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "local_studio.photo_prepare",
                cwd=ROOT,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            output, _ = await asyncio.wait_for(process.communicate(data), timeout=20)
            if process.returncode or not output or len(output) > 2 * 1024 * 1024:
                raise PublicError(
                    "This photo could not be opened. Use HEIC/HEIF, PNG, JPG, or WebP, up to 20 MB and 50 million pixels. RAW files and videos are not supported."
                )
            return JSONResponse({"image": base64.b64encode(output).decode()})
        except TimeoutError:
            raise PublicError("Photo preparation timed out. Try a smaller photo.", 408) from None
        finally:
            try:
                if process and process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
                    await process.wait()
            finally:
                service.conversion_slot.release()

    async def suggest_photo(request):
        visitor(request, True)
        payload = await body(request, 3 * 1024 * 1024)
        from .photo_suggest import suggest

        return JSONResponse(await suggest(service, payload))

    async def index(request):
        return FileResponse(ROOT / "static/public/index.html", media_type="text/html")

    async def static(request):
        entry = STATIC.get(request.path_params["asset"])
        if not entry:
            raise PublicError("Not found.", 404)
        return FileResponse(ROOT / entry[0], media_type=entry[1])

    async def session(request):
        if request.headers.get("sec-fetch-site") == "cross-site":
            raise PublicError("Open the demo directly.", 403)
        token = None
        try:
            current = visitor(request)
        except PublicError:
            token, current = service.new_session()
        response = JSONResponse(
            {
                "csrf": current["csrf"],
                "expires": current["expires"],
                "tasks": service.tasks(current["id"]),
            }
        )
        if token:
            response.set_cookie(
                COOKIE,
                token,
                max_age=24 * 3600,
                httponly=True,
                secure=secure,
                samesite="strict",
                path="/",
            )
        return response

    async def preview(request):
        current = visitor(request, True)
        data = await body(request)
        identifier = await run_in_threadpool(service.create_preview, current["id"], data)
        return JSONResponse({"id": identifier}, status_code=202)

    async def task(request):
        current = visitor(request)
        return JSONResponse(service.status(current["id"], request.path_params["task"]))

    async def animate(request):
        current = visitor(request, True)
        await body(request)
        identifier = await run_in_threadpool(
            service.animate, current["id"], request.path_params["task"]
        )
        return JSONResponse({"id": identifier}, status_code=202)

    async def cancel(request):
        current = visitor(request, True)
        await body(request)
        service.cancel(current["id"], request.path_params["task"])
        return JSONResponse({"ok": True})

    async def media(request):
        current = visitor(request)
        path, kind = service.media(current["id"], request.path_params["task"])
        return FileResponse(
            path,
            media_type=kind,
            content_disposition_type="inline",
            filename="framecraft-scene.mp4" if kind == "video/mp4" else "framecraft-preview.png",
        )

    async def health(request):
        return JSONResponse({"status": "ok"})

    async def public_error(request, error):
        return JSONResponse({"error": error.message}, status_code=error.status)

    app = Starlette(
        routes=[
            Route("/", index),
            Route("/assets/{asset}", static),
            Route("/health", health),
            Route("/api/session", session),
            Route("/api/preview", preview, methods=["POST"]),
            Route("/api/photos/prepare", prepare_photo, methods=["POST"]),
            Route("/api/photos/suggest", suggest_photo, methods=["POST"]),
            Route("/api/tasks/{task}", task),
            Route("/api/tasks/{task}/animate", animate, methods=["POST"]),
            Route("/api/tasks/{task}/cancel", cancel, methods=["POST"]),
            Route("/api/tasks/{task}/media", media),
        ],
        exception_handlers={PublicError: public_error},
        lifespan=lifespan,
    )

    async def security_headers(request, call_next):
        try:
            response = await call_next(request)
        except Exception:
            response = JSONResponse(
                {"error": "The demo could not complete this request. Please try again later."},
                status_code=500,
            )
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        return response

    from starlette.middleware.base import BaseHTTPMiddleware

    app.add_middleware(BaseHTTPMiddleware, dispatch=security_headers)
    app.state.service = service
    return app


def application():
    """Uvicorn factory; local model roots are never controlled by visitors."""
    data = os.environ.get("FRAMECRAFT_PUBLIC_DATA")
    return create_app(
        PublicService(data=Path(data) if data else None),
        secure=os.environ.get("FRAMECRAFT_PUBLIC_SECURE_COOKIES", "1") == "1",
    )
