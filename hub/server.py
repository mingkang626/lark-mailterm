"""Local-only HTTP transport for the read-only mail session."""

import asyncio
import hmac
import json
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .controller import Controller

WEB = Path(__file__).resolve().parent.parent / "web"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
}
HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Resource-Policy": "same-origin",
}
MAX_BODY = 65536


def valid_command(session, body):
    """Do not accept arbitrary method names, URL paths, accounts or message IDs."""
    if not isinstance(body, list) or not body or type(body[0]) is not str:
        return False
    op, *args = body
    if op in ("test", "save"):
        if session.demo or len(args) != 1 or not isinstance(args[0], dict):
            return False
        form = args[0]
        keys = {"app_id", "secret", "allow", "interval", "target"}
        return (
            form.keys() == keys | {"cache", "remember"}
            and type(form["cache"]) is bool
            and type(form["remember"]) is bool
            and all(isinstance(form[key], str) for key in keys)
            and not any(c in form["secret"] for c in "\n\r\0")
        )
    if op in ("clear", "forget"):
        return not session.demo and not args
    if op == "cancel":
        return not args
    if not session.connected or not all(isinstance(v, str) for v in args):
        return False
    sync = session.sync
    if op in ("all", "members", "current"):
        return not args
    if op == "more":
        return not args or (len(args) == 1 and (not args[0] or args[0] in sync.allowed))
    if op == "folders":
        return len(args) == 1 and args[0] in sync.allowed
    if op == "read":
        return len(args) == 2 and args[0] in sync.allowed and tuple(args) in sync.messages
    if op == "view" and len(args) == 2:
        box, folder = args
        if not box:
            return folder == "INBOX"
        return box in sync.allowed and (
            folder == "INBOX" or any(f["id"] == folder for f in sync.folders.get(box, []))
        )
    return False


def create_app(port, *, demo=False, key=""):
    if not demo and not key:
        raise ValueError("正式模式需要本机访问密钥")
    address = f"127.0.0.1:{port}"
    origin = "http://" + address
    session = Controller(demo)

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(session.loop())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            await session.close()

    async def endpoint(request: Request):
        headers = request.headers
        path = request.url.path

        def reject(status=403):
            return Response(status_code=status, headers=HEADERS)

        if headers.getlist("host") != [address]:
            return reject()
        if "origin" in headers and headers.getlist("origin") != [origin]:
            return reject()
        if path in ASSETS and request.method == "GET":
            filename, media = ASSETS[path]
            return Response((WEB / filename).read_bytes(), media_type=media, headers=HEADERS)
        if path not in ("/api/state", "/api/command"):
            return reject(404)
        if headers.get("sec-fetch-site", "same-origin") != "same-origin":
            return reject()
        if headers.get("x-mail-hub") != "web":
            return reject()
        if not demo and not hmac.compare_digest(
            headers.get("x-local-key", "").encode(), key.encode()
        ):
            return reject(401)
        if path == "/api/state" and request.method == "GET":
            since = request.query_params.get("since", "0")
            if not since.isascii() or not since.isdecimal() or len(since) > 16:
                return reject(400)
            return JSONResponse(await session.changes(int(since)), headers=HEADERS)
        if path != "/api/command" or request.method != "POST":
            return reject(405)
        if (
            headers.get("origin") != origin
            or headers.get("content-type", "").partition(";")[0] != "application/json"
        ):
            return reject()
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_BODY:
                return reject(413)
            raw.extend(chunk)
        try:
            body = json.loads(raw.decode())
            json.dumps(body, ensure_ascii=False).encode()
        except (ValueError, UnicodeError, RecursionError):
            return reject(400)
        if not valid_command(session, body):
            return reject(400)
        try:
            session.handle(*body)
        except Exception:
            return reject(500)
        return Response(status_code=202, headers=HEADERS)

    return Starlette(
        routes=[Route("/{path:path}", endpoint, methods=["GET", "POST"])], lifespan=lifespan
    )
