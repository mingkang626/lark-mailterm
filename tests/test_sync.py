import asyncio
import json
import os

import pytest

from hub.api import DENIED, NETWORK, Failure
from hub.controller import Controller
from hub.demo import Demo
from hub.settings import Settings
from hub.sync import Sync


async def test_unsorted_multi_box_pagination_and_isolation():
    demo = Demo()
    s = Sync(demo)
    s.reconcile(await demo.discover(), [])
    await s.run(s.allowed)
    assert len(s.messages) == 520
    assert s.members[27].state == DENIED
    assert s.members[29].state == "邮箱不存在"
    rows = s.visible()
    assert all(a.date >= b.date for a, b in zip(rows, rows[1:]))
    box = rows[0].box
    await s.page(box, more=True)
    await s.page(box, "design")
    assert len(s.visible(box)) == 40
    assert len(s.visible(box, "design")) == 20
    assert len(s.visible(rows[1].box)) == 20
    await s.page(box)
    assert len(s.visible(box)) == 40
    await s.page(box, more=True)
    assert len(s.visible(box)) == 47 and not s.pages[box, "INBOX"].token
    assert s.pages[box, "design"].token == "20"


async def test_whitelist_revoke_and_cache():
    demo = Demo()
    s = Sync(demo)
    assert not s.cache.path.exists()
    s.cache.open("one")
    box = "team01@north.example"
    s.reconcile(await demo.discover(), [box])
    await s.run(s.allowed)
    assert len(s.messages) == 20
    key = s.visible()[0].key
    s.detail_key = key
    await s.read(key)
    assert s.detail and s.detail[1].encode() not in s.cache.path.read_bytes()
    if os.name == "posix":
        assert (s.cache.path.stat().st_mode & 0o777) == 0o600
        assert (s.cache.path.parent.stat().st_mode & 0o777) == 0o700
    s.cache.close()
    assert len(s.cache.open("one")) == 20
    s.reconcile([], [])
    assert not s.messages and not s.detail and not s.allowed
    assert not s.cache.db.execute("SELECT * FROM mail").fetchall()
    s.cache.clear()
    assert not s.cache.path.exists()


async def test_cancel_and_transient_failures(monkeypatch):
    demo = Demo()
    s = Sync(demo)
    s.reconcile((await demo.discover())[:1], [])
    await s.run(s.allowed)
    original = s.visible()
    task = asyncio.create_task(s.run(s.allowed, more=True))
    await asyncio.sleep(0.005)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert s.visible() == original

    async def offline(*a):
        raise Failure(NETWORK)

    monkeypatch.setattr(demo, "ids", offline)
    await s.run(s.allowed)
    assert s.visible() == original and s.network_failed

    async def denied(*a):
        raise Failure(DENIED)

    monkeypatch.setattr(demo, "ids", denied)
    await s.run(s.allowed)
    assert not s.messages and not s.allowed


def test_settings_no_secret(tmp_path):
    form = dict(
        app_id="cli_test",
        allow="A@EXAMPLE.ORG, b@example.org",
        interval="0",
        cache=False,
        secret="not-persisted",
    )
    cfg = Settings.form(form)
    cfg.save()
    assert Settings.load().allow == ["a@example.org", "b@example.org"]
    assert all(form["secret"] not in f.read_text() for f in tmp_path.rglob("*") if f.is_file())


async def test_incremental_and_unread(monkeypatch):
    demo = Demo()
    s = Sync(demo)
    s.reconcile((await demo.discover())[:1], [])
    box = next(iter(s.allowed))
    await s.page(box)
    seen = []
    old = demo.metadata

    async def changed(box, folder, token, only_unread=False):
        if only_unread:
            return ["INBOX-21"], "next"
        return ["INBOX-21", "INBOX-1"], ""

    async def record(box, folder, ids):
        seen.extend(ids)
        return await old(box, folder, ids)

    monkeypatch.setattr(demo, "ids", changed)
    monkeypatch.setattr(demo, "metadata", record)
    await s.page(box, incremental=True)
    assert seen == ["INBOX-21"]
    await s.mark_unread(box, "INBOX", 40)
    assert s.messages[box, "INBOX-1"].unread is None
    assert s.messages[box, "INBOX-21"].unread
    assert len(s.visible()) == 2


async def test_memory_only_configuration(monkeypatch, tmp_path):
    from secrets import token_hex

    c = Controller(False)

    async def skip_connection():
        pass

    monkeypatch.setattr(c, "connect", skip_connection)
    value = token_hex()
    await c.configure(dict(app_id="cli_mock", secret=value, allow="", interval="120", cache=False))
    assert c.secret == value and not hasattr(Settings.load(), "secret")
    assert all(value not in f.read_text() for f in tmp_path.rglob("*") if f.is_file())
    assert value not in json.dumps(await c.changes(0))


async def test_first_run_settings_without_network(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("unconfigured client attempted network")

    monkeypatch.setattr("hub.controller.Client", fail)
    c = Controller(False)
    await c.initial()
    c.snapshot()
    view = await c.changes(0)
    assert view["settingsOpen"] and not view["info"]["connected"]
    assert not c.sync.cache.path.exists()
    assert "secret" not in view["config"]
