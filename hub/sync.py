import asyncio
import time
from collections import defaultdict
from dataclasses import dataclass, field

from .api import AUTH, DENIED, ERROR, FIELDS, GONE, MISSING, NETWORK, SCOPE, Failure
from .contacts import OK, SKIP
from .storage import Cache


@dataclass
class Cursor:
    depth: int = 0
    token: str = ""
    used: set = field(default_factory=set)
    verified: float = 0


class Sync:
    def __init__(self, mail, changed=lambda: None, cache=None):
        self.mail = mail
        self.changed = changed
        self.cache = cache or Cache()
        self.members = []
        self.allowed = set()
        self.messages = {}
        self.pages = defaultdict(Cursor)
        self.folders = {}
        self.locks = defaultdict(asyncio.Lock)
        self.done = self.total = 0
        self.network_failed = False
        self.failures = set()
        self.detail = None
        self.detail_key = None

    def restore(self, messages, allow):
        for m in messages:
            if not allow or m.box in allow:
                self.messages[m.key] = m
            else:
                self.cache.drop(m.box)

    def reconcile(self, members, allow):
        old = {m.box: m for m in self.members if m.eligible}
        self.members = members
        for m in members:
            if m.eligible and allow and m.box not in allow:
                m.eligible, m.state = False, SKIP
            if m.eligible and (prev := old.get(m.box)) and prev.uid == m.uid:
                m.state, m.unread = prev.state, prev.unread
        allowed = {m.box for m in members if m.eligible}
        for m in members:
            if m.box in old and old[m.box].uid != m.uid:
                self.purge(m.box)
        for box in (self.allowed | {k[0] for k in self.messages} | set(self.folders)) - allowed:
            self.purge(box)
        self.allowed = allowed
        self.changed()

    def purge(self, box):
        self.allowed.discard(box)
        if self.detail_key and self.detail_key[0] == box:
            self.detail = self.detail_key = None
        for mapping in (self.messages, self.pages):
            for key in [k for k in mapping if k[0] == box]:
                del mapping[key]
        self.folders.pop(box, None)
        self.cache.drop(box)

    def state(self, box, state):
        for m in self.members:
            if m.box == box and m.eligible:
                m.state = state
                if state in (DENIED, MISSING, SCOPE, AUTH):
                    m.unread = None
        if state in (DENIED, MISSING, SCOPE, AUTH):
            self.purge(box)
        if state == NETWORK:
            self.network_failed = True
        self.changed()

    def visible(self, box="", folder="INBOX"):
        return sorted(
            (m for m in self.messages.values() if m.folder == folder and (not box or box == m.box)),
            key=lambda m: (m.date, m.box, m.mid),
            reverse=True,
        )

    def persist(self, box, folder):
        if self.cache.db:
            self.cache.replace(box, folder, self.visible(box, folder))

    async def get_folders(self, box):
        async with self.locks[box]:
            if box not in self.allowed:
                return
            try:
                folders = await self.mail.folders(box)
                self.folders[box] = folders
                unread = next((f["unread"] for f in folders if f["id"] == "INBOX"), None)
                for m in self.members:
                    if m.box == box:
                        m.unread = unread
                self.changed()
            except Failure as exc:
                self.state(box, exc.kind)
                raise

    async def mark_unread(self, box, folder, count):
        """Join IDs locally. An incomplete unread listing cannot establish read status."""
        async with self.locks[box]:
            cursor = self.pages.get((box, folder))
            if box not in self.allowed or not cursor or count is None:
                return
            token = ""
            seen = set()
            unread = set()
            if count:
                for _ in range(cursor.depth):
                    seen.add(token)
                    ids, token = await self.mail.ids(box, folder, token, only_unread=True)
                    unread.update(ids)
                    if not token:
                        break
                    if token in seen:
                        raise Failure("未读分页游标重复")
            if box in self.allowed:
                for m in self.visible(box, folder):
                    m.unread = True if m.mid in unread else None if token else False
                self.changed()

    async def read(self, key):
        box, mid = key
        async with self.locks[box]:
            if box not in self.allowed or key not in self.messages:
                return
            try:
                message, text = await self.mail.detail(box, mid)
                if self.detail_key == key and box in self.allowed:
                    self.detail = message, text
            except Failure as exc:
                if exc.kind == GONE:
                    old = self.messages.pop(key)
                    self.persist(box, old.folder)
                    self.detail_key = None
                elif exc.kind in (DENIED, MISSING, SCOPE, AUTH):
                    self.state(box, exc.kind)
                raise
            finally:
                self.changed()

    async def page(self, box, folder="INBOX", more=False, incremental=False):
        async with self.locks[box]:
            if box not in self.allowed:
                return
            cursor = self.pages[box, folder]
            if more and cursor.depth and not cursor.token:
                return
            # A refresh re-walks the loaded prefix from page one, atomically
            # replacing it only after all its pages succeeded.
            depth = cursor.depth if more else 0
            token = cursor.token if more else ""
            used = set(cursor.used) if more else set()
            # Periodically revalidate known records as field scopes can change.
            now = time.monotonic()
            reuse = (incremental or more) and cursor.verified and now - cursor.verified < 600
            fresh = {}
            partial = False
            for _ in range(1 if more else max(cursor.depth, 1)):
                used.add(token)
                ids, token = await self.mail.ids(box, folder, token)
                if token and token in used:
                    raise Failure("分页游标重复")
                needed = []
                for mid in ids:
                    saved = self.messages.get((box, mid))
                    if reuse and saved and saved.folder == folder and not saved.limited:
                        fresh[saved.key] = saved
                    else:
                        needed.append(mid)
                messages = await self.mail.metadata(box, folder, needed) if needed else []
                partial |= len(messages) != len(needed)
                for msg in messages:
                    fresh[msg.key] = msg
                depth += 1
                if not token:
                    break
            if box not in self.allowed:
                return
            if not more:
                for k in [
                    k for k, m in self.messages.items() if k[0] == box and m.folder == folder
                ]:
                    del self.messages[k]
            self.messages.update(fresh)
            if self.detail_key not in self.messages or (
                self.detail_key in fresh and fresh[self.detail_key].limited
            ):
                self.detail_key = self.detail = None
            self.pages[box, folder] = Cursor(
                depth, token, used, cursor.verified if reuse or more else now
            )
            self.persist(box, folder)
            self.state(box, FIELDS if partial or any(m.limited for m in fresh.values()) else OK)

    async def run(self, boxes, folder="INBOX", more=False, incremental=False):
        targets = sorted(set(boxes) & self.allowed)
        if more:
            targets = [
                b for b in targets if (b, folder) in self.pages and self.pages[b, folder].token
            ]
        queue = iter(targets)
        self.failures.clear()
        self.done, self.total = 0, len(targets)
        self.network_failed = False
        self.changed()

        async def worker():
            for box in queue:
                try:
                    await self.page(box, folder, more, incremental)
                except Failure as exc:
                    self.failures.add(str(exc))
                    self.state(box, exc.kind)
                except Exception:
                    self.failures.add(ERROR)
                    self.state(box, ERROR)
                finally:
                    self.done += 1
                    self.changed()

        async with asyncio.TaskGroup() as group:
            for _ in range(min(self.total, 6)):
                group.create_task(worker())
