import asyncio
import base64
import json
from secrets import token_hex

import httpx
import pytest

from hub.api import DENIED, ERROR, FIELDS, MISSING, NETWORK, Client, Failure, classify
from hub.auth import Token
from hub.contacts import Contacts, Member
from hub.mail import Mail, Message, body, decode


def api(handler):
    client = Client("test", token_hex(), httpx.MockTransport(handler))
    client.limiter.spacing = dict.fromkeys(client.limiter.spacing, 0)
    return client


def ok(**data):
    return httpx.Response(200, json={"code": 0, "data": data})


def issue():
    return httpx.Response(200, json=dict(code=0, expire=7200, tenant_access_token=token_hex()))


async def test_token_concurrency_and_expiry():
    clock = [0]
    calls = []

    async def get():
        await asyncio.sleep(0)
        calls.append(token_hex())
        return calls[-1], 100

    token = Token(get, lambda: clock[0])

    async def burst(old=None):
        return set(await asyncio.gather(*(token.get(old) for _ in range(20))))

    assert len(await burst()) == 1
    clock[0] = 70
    assert await burst() == {calls[0]}
    clock[0] = 90
    await burst()
    assert len(calls) == 2
    await burst(calls[1])
    assert len(calls) == 3


async def test_auth_and_unauthorized_refresh():
    calls = []

    def handler(req):
        calls.append(req.url.path)
        assert req.url.host == "open.larksuite.com"
        if "auth" in req.url.path:
            assert req.method == "POST" and "authorization" not in req.headers
            assert set(json.loads(req.content)) == {"app_id", "app_secret"}
            return issue()
        assert req.headers["authorization"].startswith("Bearer ")
        return httpx.Response(401, json={"code": 99991663}) if len(calls) == 2 else ok()

    client = api(handler)
    await Contacts(client).scopes()
    assert (
        calls
        == ["/open-apis/auth/v3/tenant_access_token/internal", "/open-apis/contact/v3/scopes"] * 2
    )


@pytest.mark.parametrize("partial", [True, False])
async def test_scoped_recursive_discovery(partial):
    visits = []

    def handler(req):
        p = req.url.path
        q = req.url.params
        token = q.get("page_token")
        if "auth" in p:
            return issue()
        assert q["user_id_type"] == "open_id"
        if p.endswith("/scopes"):
            if token:
                return ok(user_ids=["solo", "dup"])
            return ok(department_ids=["a"], has_more=True, page_token="scope")
        if p.endswith("find_by_department"):
            dep = q["department_id"]
            visits.append(dep)
            if dep == "0" and partial:
                return httpx.Response(403, json={"code": 40004})
            uid = "second" if token else dep
            return ok(
                items=[
                    {"open_id": uid, "enterprise_email": uid + "@org.example"},
                    {"open_id": "dup", "department_ids": [dep]},
                ],
                has_more=dep == "a" and not token,
                page_token="more",
            )
        if p.endswith("children"):
            dep = p.split("/")[-2]
            tree = {"0": ["a"], "a": ["c"] if token else ["b"], "b": ["d"], "d": ["a"]}
            return ok(
                items=[{"open_department_id": d} for d in tree.get(dep, [])],
                has_more=dep == "a" and not token,
                page_token="next",
            )
        assert p.endswith("users/batch") and q.get_list("user_ids") == ["solo"]
        return ok(items=[{"open_id": "solo", "email": "personal@example.org"}])

    result = await Contacts(api(handler)).discover()
    ids = {m.uid: m for m in result}
    assert set(ids) == {"a", "b", "c", "d", "second", "solo", "dup"} | (set() if partial else {"0"})
    assert len(result) == len(ids)
    assert visits.count("a") == 2
    assert ids["solo"].box == "" and ids["solo"].state == FIELDS
    assert "d" in ids["dup"].departments


async def test_malformed_paging_stops():
    client = api(
        lambda req: issue() if "auth" in req.url.path else ok(has_more=True, page_token="same")
    )
    with pytest.raises(Failure, match="游标"):
        await Contacts(client).scopes()


def test_member_status():
    def parse(**kwargs):
        return Member.parse({"open_id": "x", **kwargs})

    assert not parse(status={"is_frozen": True}).eligible
    assert parse(status={"is_exited": True}).state == "已离职"
    assert parse(enterprise_email="").state == "未分配企业邮箱"
    assert parse(email="x@example.org").state == FIELDS


async def test_mail_encoding_paging_and_metadata_only():
    sizes = []
    kinds = []
    reads = []
    box = "foo+test@example.org"

    def handler(r):
        if "auth" in r.url.path:
            return issue()
        assert b"/foo%2Btest%40example.org/" in r.url.raw_path
        p = r.url.path
        q = r.url.params
        if p.endswith("folders"):
            kinds.append(q["folder_type"])
            return ok(items=[{"id": kinds[-1], "name": "abc", "unread_message_count": 3}])
        if p.endswith("messages"):
            assert q["folder_id"] == "INBOX" and q["page_size"] == "20"
            if "page_token" in q:
                assert q["page_token"] == "a+/="
                return ok(items=["2"])
            return ok(items=["1"], page_token="a+/=", has_more=True)
        if p.endswith("batch_get"):
            obj = json.loads(r.content)
            assert r.method == "POST" and obj["format"] == "metadata"
            ids = obj["message_ids"]
            sizes.append(len(ids))
            return ok(
                messages=[
                    dict(
                        message_id=i,
                        subject=i,
                        internal_date="1700000000001",
                        head_from={"mail_address": "a@example.org"},
                    )
                    for i in reversed(ids)
                ]
            )
        assert r.method == "GET" and q["format"] == "full"
        reads.append(p)
        return ok(
            message={
                "message_id": "1",
                "body_plain_text": "5L2g5aW9",
                "attachments": [{"filename": "x", "body": "discard"}],
            }
        )

    mail = Mail(api(handler))
    assert len(await mail.folders(box)) == 2 and kinds == ["1", "2"]
    ids, token = await mail.ids(box)
    assert ids == ["1"] and await mail.ids(box, token=token) == (["2"], "")
    ids = list(map(str, range(47)))
    messages = await mail.metadata(box, "INBOX", ids)
    assert sizes == [20, 20, 7] and [m.mid for m in messages] == ids
    assert not reads
    assert messages[0].date == 1700000000001
    m, text = await mail.detail(box, "1")
    assert text == "你好" and "body" not in m.files[0]
    with pytest.raises(Failure):
        await mail.ids("me")


def test_text_security_and_missing_fields():
    def encode(s):
        return base64.urlsafe_b64encode(s.encode()).decode().rstrip("=")

    assert decode(encode("欢迎，🌍！")) == "欢迎，🌍！"
    html = '<style>css</style><script>run()</script><p>一&amp;二</p><img src="https://invalid.invalid/pixel">'
    assert body({"body_html": encode(html)}) == "一&二"
    assert body({"body_plain_text": encode("<img>"), "body_html": encode(html)}) == "<img>"
    assert "权限" in body({})
    with pytest.raises(Failure):
        decode("!!")
    assert Message.parse("a", {"message_id": "x", "head_from": None, "to": None}).limited


@pytest.mark.parametrize(
    "key,status,code,expected",
    [
        ("list", 403, 1230002, DENIED),
        ("batch", 400, 1230003, MISSING),
        ("list", 500, 1230003, ERROR),
        ("detail", 404, 1235013, MISSING),
        ("detail", 403, 1234017, DENIED),
    ],
)
def test_contextual_errors(key, status, code, expected):
    assert classify(key, status, code) == expected


async def test_rate_network_backoff(monkeypatch):
    sleeps = []

    async def sleep(n):
        sleeps.append(n)

    monkeypatch.setattr(asyncio, "sleep", sleep)

    def handler(req):
        if "auth" in req.url.path:
            return issue()
        if not sleeps:
            return httpx.Response(
                429, headers={"x-ogw-ratelimit-reset": "7"}, json={"code": 99991400}
            )
        if len(sleeps) == 1:
            raise httpx.ConnectError("offline")
        return ok(items=["a"])

    client = api(handler)
    monkeypatch.setattr(client.limiter, "defer", lambda *a: None)
    assert await Mail(client).ids("x@y") == (["a"], "")
    assert sleeps[0] >= 7 and len(sleeps) == 2


async def test_network_error_does_not_leak(monkeypatch):
    async def sleep(n):
        pass

    monkeypatch.setattr(asyncio, "sleep", sleep)
    sensitive = token_hex()

    def fail(r):
        raise httpx.ReadTimeout(sensitive)

    with pytest.raises(Failure) as err:
        await api(fail).token.get()
    assert err.value.kind == NETWORK and sensitive not in str(err.value)


async def test_partial_group_access_and_batch_isolation():
    def handler(req):
        path = req.url.path
        q = req.url.params
        if "auth" in path:
            return issue()
        if path.endswith("/scopes"):
            return ok(group_ids=["team"], user_ids=["lost"])
        if path.endswith("/simplelist"):
            return ok(
                memberlist=[dict(member_id="valid" if q["member_type"] == "user" else "division")]
            )
        if path.endswith("find_by_department"):
            if q["department_id"] == "0":
                return httpx.Response(403, json={"code": 40004})
            assert q["department_id_type"] == "department_id"
            return ok(items=[{"open_id": "employee", "enterprise_email": "staff@org.example"}])
        if path.endswith("/children"):
            return ok()
        if "lost" in q.get_list("user_ids"):
            return httpx.Response(400, json={"code": 41050})
        return ok(items=[{"open_id": "valid", "enterprise_email": "valid@org.example"}])

    users = await Contacts(api(handler)).discover()
    assert {x.uid for x in users if x.eligible} == {"valid", "employee"}


async def test_five_steps_and_whitelist(monkeypatch, tmp_path):
    from hub.controller import Controller
    from hub.settings import Settings

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    paths = []

    def handler(req):
        path = req.url.path
        paths.append(path)
        if "auth" in path:
            return issue()
        if path.endswith("find_by_department"):
            return ok(items=[{"open_id": "x", "enterprise_email": "one@example.org"}])
        if path.endswith("messages"):
            return ok(items=["x"])
        if path.endswith("batch_get"):
            return ok(messages=[dict(message_id="x", subject="test", head_from={"name": "X"})])
        return ok()

    monkeypatch.setattr("hub.controller.Client", lambda *a, **k: api(handler))
    c = Controller(False)
    cfg = Settings(app_id="test")
    await c.test(cfg, token_hex(), "one@example.org")
    assert len(c.test_result) == 5
    assert [p.rsplit("/", 1)[1] for p in paths] == [
        "internal",
        "scopes",
        "find_by_department",
        "children",
        "folders",
        "folders",
        "messages",
        "batch_get",
    ]
    paths.clear()
    cfg.allow = ["other@example.org"]
    with pytest.raises(Failure):
        await c.test(cfg, token_hex(), "one@example.org")
    assert not any("/mail/" in path for path in paths)
