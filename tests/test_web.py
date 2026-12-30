import asyncio
import json
import os
import secrets
import time
from contextlib import asynccontextmanager

import httpx
import pytest

from hub.api import Client
from hub.controller import Controller
from hub.server import create_app
from hub.settings import Settings, user_dir
from hub.vault import Vault

ORIGIN = "http://127.0.0.1:8765"
BROWSER = {"origin": ORIGIN, "x-mail-hub": "web"}


@asynccontextmanager
async def browser(demo=True, key=""):
    app = create_app(8765, demo=demo, key=key)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers=BROWSER
        ) as client:
            yield client


async def state_until(client, predicate):
    state = {}
    async with asyncio.timeout(5):
        while True:
            res = await client.get("/api/state", params={"since": state.get("version", 0)})
            assert res.status_code == 200
            state.update(res.json())
            if predicate(state):
                return state


async def test_demo_web_roundtrip(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("demo must not use Lark")

    monkeypatch.setattr("hub.controller.Client", fail)
    async with browser() as client:
        for path in ("/", "/icon.svg", "/app.js", "/style.css"):
            res = await client.get(path)
            assert res.status_code == 200 and res.content
            assert res.headers["Cache-Control"] == "no-store"
            assert "frame-ancestors 'none'" in res.headers["Content-Security-Policy"]
        state = await state_until(client, lambda s: s.get("detail", {}).get("ready"))
        assert state["demo"] and len(state["rows"]) == 520 and state["info"]["bad"] == 5
        assert all("body" not in row for row in state["rows"])

        async def command(*args):
            res = await client.post("/api/command", json=list(args))
            assert res.status_code == 202

        box = state["rows"][1]["box"]
        await command("folders", box)
        await state_until(
            client, lambda s: any(m["folders"] for m in s["members"] if m["box"] == box)
        )
        await command("view", box, "design")
        s = await state_until(client, lambda s: len(s["rows"]) == 20)
        assert s["info"]["more"] and not s["detail"]
        await command("more", "")
        s = await state_until(client, lambda s: len(s["rows"]) == 40)
        await command("read", box, s["rows"][1]["mid"])
        d = await state_until(client, lambda s: s["detail"].get("ready"))
        assert d["detail"]["body"] and d["detail"]["box"] == box
        await command("view", "", "INBOX")
        assert len((await state_until(client, lambda s: not s["info"]["box"]))["rows"]) == 520


async def test_loopback_boundaries_and_secret_free_state():
    key = secrets.token_urlsafe(24)
    async with browser(False, key) as client:
        assert (await client.get("/api/state")).status_code == 401
        client.headers["x-local-key"] = key
        s = await state_until(client, lambda s: "config" in s)
        assert s["settingsOpen"] and not s["demo"] and key not in json.dumps(s)
        for path in (
            "/.git/config",
            "/credentials.enc",
            "/hub/api.py",
            "/settings.json",
            "/metadata.db",
        ):
            assert (await client.get(path)).status_code == 404
        for h in (
            {"host": "other.invalid"},
            {"origin": "null"},
            {"sec-fetch-site": "cross-site"},
            {"x-mail-hub": ""},
        ):
            assert (await client.get("/api/state", headers=h)).status_code == 403
        assert (await client.post("/api/command", content=b'["cancel"]')).status_code == 403
        assert (
            await client.post("/api/command", json=["save", {"secret": "x" * 66000}])
        ).status_code == 413
        assert (
            await client.post("/api/command", json=["read", "one@example.org", "other"])
        ).status_code == 400


async def test_command_scope():
    async with browser() as client:
        await state_until(client, lambda s: s["info"]["ok"] > 0)
        for action in [
            ["read", "stranger@example.org", "1"],
            ["folders", "me"],
            ["view", "", "other"],
            ["view", "team01@north.example", "not-loaded"],
            ["save", {}],
            ["delete"],
            ["clear"],
            [],
            None,
        ]:
            res = await client.post(
                "/api/command",
                content=json.dumps(action),
                headers={"content-type": "application/json"},
            )
            assert res.status_code == 400


@pytest.mark.parametrize("system", ["win32", "darwin", "linux"])
def test_platform_paths(system, tmp_path):
    for kind in ("config", "cache", "data"):
        p = user_dir(kind, system)
        assert p.is_relative_to(tmp_path) and "lark-mail-hub-web" in p.parts
    assert user_dir("config", system) != user_dir("cache", system)


async def test_remember_and_refresh_without_browser_disclosure(monkeypatch, tmp_path):
    secret = secrets.token_urlsafe()
    issued = []

    def handler(request):
        if "tenant_access_token" in request.url.path:
            assert json.loads(request.content)["app_secret"] == secret
            issued.append(secrets.token_urlsafe())
            return httpx.Response(
                200, json={"code": 0, "expire": 7200, "tenant_access_token": issued[-1]}
            )
        return httpx.Response(200, json={"code": 0, "data": {}})

    def factory(app_id, secret, limiter):
        limiter.spacing = dict.fromkeys(limiter.spacing, 0)
        return Client(app_id, secret, httpx.MockTransport(handler), limiter)

    monkeypatch.setattr("hub.controller.Client", factory)
    cfg = dict(app_id="test", secret=secret, allow="", interval="0", cache=False, remember=True)
    c = Controller(False)
    await c.configure(cfg)
    await c.jobs["sync"]
    assert len(issued) == 1
    vault = Vault()
    assert vault.load("test")["token"] == issued[0] and vault.load("other") is None
    assert secret not in json.dumps(await c.changes(0))
    await c.close()
    second = Controller(False)
    await second.initial()
    await second.jobs["sync"]
    assert len(issued) == 1 and second.secret == secret
    await second.client.token.get(rejected=issued[0])
    assert len(issued) == 2 and vault.load("test")["token"] == issued[1]
    view = json.dumps(await second.changes(0))
    for private in (secret, *issued):
        assert private not in view
        assert all(
            private.encode() not in f.read_bytes() for f in tmp_path.rglob("*") if f.is_file()
        )
    if os.name == "posix":
        for file in (vault.key, vault.path):
            assert file.stat().st_mode & 0o777 == 0o600
    second.handle("forget")
    assert not vault.path.exists() and not vault.key.exists() and not Settings.load().remember
    await second.close()


def test_expired_or_corrupt_vault():
    vault = Vault()
    vault.save("example", secrets.token_hex(), secrets.token_hex(), time.time() - 10)
    assert vault.load("example")["token"] is None
    vault.path.write_bytes(b"corrupt")
    assert vault.load("example") is None
