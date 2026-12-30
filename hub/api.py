import asyncio
import random

import httpx

from .auth import Token
from .limits import Limiter

BASE = "https://open.larksuite.com/open-apis"
DENIED = "访问被拒绝"
MISSING = "邮箱不存在"
FIELDS = "字段权限不足或未返回"
NETWORK = "网络异常"
ERROR = "API 异常"
AUTH = "认证失败"
SCOPE = "应用权限不足"
LIMIT = "请求限流"
GONE = "邮件不存在"


class Failure(Exception):
    def __init__(self, kind=ERROR, code=0):
        self.kind, self.code = kind, code
        super().__init__(f"{kind} ({code})" if code else kind)


def classify(key, status, code):
    if status == 429 or code == 99991400:
        return LIMIT
    if code in (1230006, 1234034):
        return GONE
    if code == 1235013 or (key == "batch" and code == 1230003 and status == 400):
        return MISSING
    if code in (99991672, 99991676, 99991673, 99991662):
        return SCOPE
    if status == 403 or code in (1230002, 1230005, 1234017, 40004, 40014, 41050):
        return DENIED
    if status == 401 or key == "auth" or code in (99991663, 99991665, 99991677):
        return AUTH
    return ERROR


class Client:
    def __init__(self, app_id, secret, transport=None, limiter=None):
        self._credentials = {"app_id": app_id, "app_secret": secret}
        self.token = Token(self._issue)
        self.limiter = limiter or Limiter()
        self.http = httpx.AsyncClient(
            transport=transport,
            trust_env=False,
            timeout=httpx.Timeout(24, connect=8),
            follow_redirects=False,
        )

    async def close(self):
        await self.http.aclose()

    async def _issue(self):
        out = await self._call(
            "auth", "/auth/v3/tenant_access_token/internal", payload=self._credentials
        )
        if (
            not out.get("tenant_access_token")
            or not isinstance(out.get("expire"), int)
            or out["expire"] <= 0
        ):
            raise Failure(AUTH)
        return out["tenant_access_token"], out["expire"]

    async def data(self, key, path, params=None, payload=None):
        token = await self.token.get()
        for attempt in range(2):
            try:
                out = await self._call(key, path, token, params, payload)
                if not isinstance(out.get("data"), dict):
                    raise Failure()
                return out["data"]
            except Failure as exc:
                if attempt or exc.kind != AUTH:
                    raise
                token = await self.token.get(rejected=token)

    async def _call(self, key, path, token=None, params=None, payload=None):
        headers = {"Content-Type": "application/json; charset=utf-8"}
        if token:
            headers["Authorization"] = "Bearer " + token
        for attempt in range(5):
            delay = 0.6 * 2**attempt + random.uniform(0, 0.4)
            async with self.limiter.pool:
                await self.limiter.wait(key)
                try:
                    response = await self.http.request(
                        "POST" if payload is not None else "GET",
                        BASE + path,
                        headers=headers,
                        params=params,
                        json=payload,
                    )
                except httpx.RequestError:
                    error = Failure(NETWORK)
                else:
                    status = response.status_code
                    try:
                        obj = response.json()
                        code = int(obj["code"])
                    except (ValueError, KeyError, TypeError):
                        code = -1
                    if status == 200 and code == 0:
                        return obj
                    kind = classify(key, status, code)
                    error = Failure(kind, code if code > 0 else status)
                    if kind == LIMIT:
                        for name in ("x-ogw-ratelimit-reset", "retry-after"):
                            try:
                                delay = max(delay, float(response.headers.get(name, "0")) + 0.1)
                            except ValueError:
                                pass
                        self.limiter.defer(key, delay)
                    elif status < 500:
                        raise error
            if attempt == 4:
                raise error
            await asyncio.sleep(delay)


def segment(value):
    from urllib.parse import quote

    if not value or value in (".", ".."):
        raise Failure()
    return quote(value, safe="")


def next_page(data, seen):
    if not data.get("has_more"):
        return ""
    token = data.get("page_token")
    if not token or token in seen:
        raise Failure("分页游标异常")
    seen.add(token)
    return token
