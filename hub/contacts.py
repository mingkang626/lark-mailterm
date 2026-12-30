from collections import deque
from dataclasses import dataclass, field

from .api import DENIED, FIELDS, SCOPE, Failure, next_page, segment

TYPES = {"department_id_type": "open_department_id", "user_id_type": "open_id"}
PENDING = "待验证"
OK = "正常"
SKIP = "白名单外"


@dataclass
class Member:
    uid: str
    name: str
    box: str = ""
    state: str = PENDING
    departments: list = field(default_factory=list)
    status: dict = field(default_factory=dict)
    eligible: bool = True
    unread: int | None = None

    @classmethod
    def parse(cls, raw):
        uid = raw.get("open_id")
        if not uid:
            raise Failure(FIELDS)
        box = (raw.get("enterprise_email") or "").strip().lower()
        status = raw.get("status") or {}
        state = PENDING
        if status.get("is_resigned") or status.get("is_exited"):
            state = "已离职"
        elif status.get("is_frozen"):
            state = "已冻结"
        elif "enterprise_email" not in raw:
            state = FIELDS
        elif not box:
            state = "未分配企业邮箱"
        elif not valid_address(box):
            state = "企业邮箱格式异常"
        return cls(
            uid,
            raw.get("name") or uid,
            box,
            state,
            raw.get("department_ids") or [],
            status,
            state == PENDING,
        )


def valid_address(value):
    parts = value.split("@")
    return len(parts) == 2 and all(parts) and not any(c.isspace() for c in value)


class Contacts:
    def __init__(self, api):
        self.api = api
        self.notes = set()

    async def pages(self, key, path, **params):
        seen = set()
        while True:
            page = await self.api.data(key, "/contact/v3/" + path, {"page_size": 50, **params})
            yield page
            if not (token := next_page(page, seen)):
                break
            params["page_token"] = token

    async def scopes(self):
        deps, ids, groups = set(), set(), set()
        async for page in self.pages("scopes", "scopes", **TYPES):
            deps.update(page.get("department_ids") or [])
            ids.update(page.get("user_ids") or [])
            groups.update(page.get("group_ids") or [])
        return deps, ids, groups

    async def discover(self, scope=None):
        deps, ids, groups = scope if scope is not None else await self.scopes()
        users = {}

        def add(raw):
            m = Member.parse(raw)
            if prev := users.get(m.uid):
                m.departments = sorted(set(prev.departments + m.departments))
                if not prev.eligible and m.eligible and prev.state != FIELDS:
                    m.state, m.eligible = prev.state, False
            users[m.uid] = m

        async def direct(dept, types):
            async for page in self.pages(
                "users", "users/find_by_department", department_id=dept, **types
            ):
                for raw in page.get("items") or []:
                    add(raw)

        # Scopes returns first-level departments rather than an all-staff flag.
        # Lark checks all-staff permission on a root direct-members request.
        queue = deque((d, "open_department_id") for d in sorted(deps))
        try:
            await direct("0", TYPES)
        except Failure as exc:
            if exc.kind != DENIED:
                raise
            for group in groups:
                for kind, id_type in (("user", "open_id"), ("department", "department_id")):
                    try:
                        async for page in self.pages(
                            "group",
                            f"group/{segment(group)}/member/simplelist",
                            member_type=kind,
                            member_id_type=id_type,
                        ):
                            for member in page.get("memberlist") or []:
                                if kind == "user":
                                    ids.add(member["member_id"])
                                else:
                                    queue.append((member["member_id"], id_type))
                    except Failure as group_error:
                        if group_error.kind not in (DENIED, SCOPE):
                            raise
                        self.notes.add("用户组需 contact:group:readonly 及数据授权")
                        break
        else:
            queue.appendleft(("0", "open_department_id"))

        visited = set()
        while queue:
            dep, id_type = queue.popleft()
            if (dep, id_type) in visited:
                continue
            visited.add((dep, id_type))
            types = {**TYPES, "department_id_type": id_type}
            try:
                if dep != "0":
                    await direct(dep, types)
                async for page in self.pages(
                    "children", f"departments/{segment(dep)}/children", fetch_child=False, **types
                ):
                    for sub in page.get("items") or []:
                        if child := sub.get("open_department_id"):
                            queue.append((child, "open_department_id"))
                        else:
                            self.notes.add("子部门标识缺失")
            except Failure as exc:
                if exc.kind != DENIED:
                    raise
                self.notes.add("部分部门无权限")

        async def individual(batch):
            try:
                result = await self.api.data(
                    "members", "/contact/v3/users/batch", {**TYPES, "user_ids": batch}
                )
                for raw in result.get("items") or []:
                    add(raw)
            except Failure as exc:
                if exc.kind != DENIED:
                    raise
                if len(batch) > 1:
                    half = len(batch) // 2
                    await individual(batch[:half])
                    await individual(batch[half:])
                    return
            for uid in batch:
                if uid not in users:
                    users[uid] = Member(uid, uid, state=FIELDS, eligible=False)

        remaining = sorted(ids - users.keys())
        for i in range(0, len(remaining), 20):
            await individual(remaining[i : i + 20])
        return list(users.values())
