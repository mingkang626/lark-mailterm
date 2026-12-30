"""Single-user async mailbox session shared by the local browser tabs."""

import asyncio
import sqlite3
import time
from dataclasses import asdict

from .api import AUTH, DENIED, FIELDS, MISSING, NETWORK, SCOPE, Client, Failure
from .contacts import OK, Contacts, valid_address
from .demo import Demo
from .limits import Limiter
from .mail import Mail
from .settings import Settings
from .sync import Sync
from .vault import Vault

BAD = {DENIED, MISSING, "已冻结", "已离职", "未分配企业邮箱", "企业邮箱格式异常"}


class Controller:
    def __init__(self, demo):
        self.demo = demo
        self.version = 0
        self.fields = {}
        self.changed = asyncio.Event()
        self.cfg = Settings() if demo else Settings.load()
        self.client = None
        self.vault = Vault()
        self.sync = Sync(None, self.mark)
        self.limiter = Limiter()
        self.dirty = True
        self.jobs = {}
        self.secret = ""
        self.status = "就绪"
        self.last = "—"
        self.report = ""
        self.box = ""
        self.folder = "INBOX"
        self.test_result = []
        self.due = float("inf")
        self.pending_view = False
        self.previous = {}
        self.count_offset = 0
        self.retry = 15
        self.connected = False

    def mark(self):
        self.dirty = True

    def emit(self, **patch):
        if patch:
            self.version += 1
            for key, value in patch.items():
                self.fields[key] = (self.version, value)
            self.changed.set()

    async def changes(self, since):
        """Keep only the latest value of each region, never historical bodies."""
        if self.dirty:
            self.snapshot()
        if since == self.version:
            self.changed.clear()
            try:
                await asyncio.wait_for(self.changed.wait(), 15)
            except TimeoutError:
                pass
        if since > self.version:
            since = 0
        return dict(
            version=self.version,
            **{key: value for key, (stamp, value) in self.fields.items() if stamp > since},
        )

    def snapshot(self):
        self.dirty = False
        s = self.sync
        members = [
            dict(
                uid=m.uid,
                box=m.box,
                name=m.name,
                state=m.state,
                bad=m.state in BAD,
                unread=m.unread,
                eligible=m.box in s.allowed and m.eligible,
                folders=s.folders.get(m.box, []),
            )
            for m in s.members
        ]
        visible = s.visible(self.box, self.folder)
        rows = [
            dict(
                box=m.box,
                mid=m.mid,
                sender=m.sender,
                subject=m.subject,
                date=m.date,
                unread=m.unread,
                files=bool(m.files),
            )
            for m in visible
        ]
        detail = {}
        if s.detail_key and (selected := s.messages.get(s.detail_key)):
            message, text = s.detail or (selected, "正在读取正文…")
            detail = dict(**asdict(message), body=text, ready=bool(s.detail))
        targets = {self.box} if self.box else s.allowed
        more = any((c := s.pages.get((b, self.folder))) and c.token for b in targets)
        info = dict(
            people=len(members),
            ok=len({m.box for m in s.members if m.state in (OK, FIELDS) and m.eligible}),
            bad=sum(m["bad"] for m in members),
            last=self.last,
            count=len(s.messages),
            status=self.status,
            busy=bool(self.jobs.keys() - {"counts"}),
            cancellable=bool(self.jobs),
            more=more,
            moreBoxes=[b for b in targets if (c := s.pages.get((b, self.folder))) and c.token],
            progress=(
                f"{s.done} / {s.total}"
                if "sync" in self.jobs and s.total
                else "核对未读"
                if "counts" in self.jobs
                else ""
            ),
            box=self.box,
            folder=self.folder,
            connected=self.connected,
            report=self.report,
            test=self.test_result,
        )
        patch = dict(info=info, rows=rows, members=members, detail=detail)
        self.emit(**{k: v for k, v in patch.items() if v != self.previous.get(k)})
        self.previous = patch

    def schedule(self, offline=False):
        seconds = self.cfg.interval
        if offline:
            seconds = min(self.retry, seconds or self.retry)
            self.retry = min(300, self.retry * 2)
        else:
            self.retry = 15
        self.due = time.monotonic() + seconds if seconds else float("inf")

    def cancel(self, *names):
        for key in names or list(self.jobs):
            if task := self.jobs.pop(key, None):
                task.cancel()
        self.mark()

    def launch(self, key, action):
        self.cancel(key)

        async def guarded():
            try:
                await action()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                reason = (
                    str(exc)
                    if isinstance(exc, Failure)
                    else "操作失败，请检查本地目录权限或接口数据"
                )
                self.status = reason
                if key == "test":
                    self.test_result = [*self.test_result, "×  " + reason]
                if key == "detail" and self.sync.detail_key in self.sync.messages:
                    self.sync.detail = self.sync.messages[self.sync.detail_key], reason
                if key == "sync":
                    if isinstance(exc, Failure) and exc.kind in (DENIED, AUTH, SCOPE):
                        self.cancel("detail", "folders", "counts", "view")
                        self.sync.reconcile([], [])
                    self.schedule(isinstance(exc, Failure) and exc.kind == NETWORK)
            finally:
                if self.jobs.get(key) == asyncio.current_task():
                    self.jobs.pop(key)
                self.mark()

        self.jobs[key] = asyncio.create_task(guarded())
        self.mark()

    def updated_token(self, token, expires):
        if self.cfg.remember:
            try:
                self.vault.save(self.cfg.app_id, self.secret, token, expires)
            except (OSError, ValueError):
                self.report = "无法更新本机凭证文件，本次令牌仅在内存中可用"
                self.mark()

    async def connect(self, saved=None):
        if self.client:
            await self.client.close()
        self.sync.cache.close()
        self.box, self.folder = "", "INBOX"
        if self.demo:
            mail = Demo()
        else:
            self.client = Client(self.cfg.app_id, self.secret, limiter=self.limiter)
            if saved:
                self.client.token.restore(saved.get("token"), saved.get("expires", 0))
            self.client.token.on_refresh = self.updated_token
            mail = Mail(self.client)
        self.sync = Sync(mail, self.mark)
        self.connected = True
        if self.cfg.cache:
            try:
                self.sync.restore(self.sync.cache.open(self.cfg.app_id), self.cfg.allow)
                self.snapshot()
            except (OSError, sqlite3.Error, ValueError, TypeError):
                self.sync.cache.close()
                self.report += " · 缓存读取失败，本次使用内存"
        self.emit(settingsOpen=False)
        self.launch("sync", self.refresh)

    async def initial(self):
        self.emit(config=asdict(self.cfg), demo=self.demo, settingsOpen=not self.demo)
        if self.demo:
            await self.connect()
            return
        if not self.cfg.cache and self.sync.cache.path.exists():
            self.sync.cache.clear()
        if self.cfg.remember:
            saved = self.vault.load(self.cfg.app_id)
            if saved:
                self.secret = saved["secret"]
                self.report = "已从本机载入凭证"
                await self.connect(saved)
                return
            self.report = "已保存的凭证不可用，请重新填写"
        self.status = "请配置应用凭证"

    async def configure(self, form, test=False):
        try:
            cfg = Settings.form(form)
        except ValueError as exc:
            raise Failure(str(exc)) from None
        secret = form["secret"].strip() or (self.secret if cfg.app_id == self.cfg.app_id else "")
        if not secret:
            raise Failure("请输入 App Secret")
        if test:
            await self.test(cfg, secret, form["target"].strip().lower())
            return
        self.status = "正在保存设置"
        if cfg.remember:
            try:
                self.vault.save(cfg.app_id, secret)
            except (ValueError, OSError):
                raise Failure("本机凭证保存失败，请检查目录权限或使用仅本次连接") from None
            self.report = "已记住本机凭证，下次自动连接"
        else:
            self.vault.forget()
            self.report = "凭证仅保留在本机服务内存中"
        if not cfg.cache or cfg.app_id != self.cfg.app_id or cfg.allow != self.cfg.allow:
            self.sync.cache.clear()
        cfg.save()
        self.secret, self.cfg = secret, cfg
        self.emit(config=asdict(cfg))
        await self.connect()

    async def test(self, cfg, secret, target):
        api = Client(cfg.app_id, secret, limiter=self.limiter)

        def passed(msg):
            self.test_result = [*self.test_result, "✓  " + msg]
            self.mark()

        try:
            self.status = "正在测试连接"
            await api.token.get()
            passed("应用身份认证")
            contacts = Contacts(api)
            scope = await contacts.scopes()
            passed("通讯录授权范围")
            users = await contacts.discover(scope)
            allowed = {m.box for m in users if m.eligible}
            if not allowed:
                raise Failure("无可验证的企业邮箱，请检查授权范围和字段权限")
            passed(f"已发现 {len(users)} 位成员，{len(allowed)} 个可测试地址")
            if (
                not valid_address(target)
                or target not in allowed
                or (cfg.allow and target not in cfg.allow)
            ):
                raise Failure("测试邮箱须在有效授权成员及白名单范围内")
            mail = Mail(api)
            folders = await mail.folders(target)
            passed(f"已读取 {len(folders)} 个文件夹")
            ids, _ = await mail.ids(target)
            items = await mail.metadata(target, "INBOX", ids)
            if not ids:
                self.test_result = [*self.test_result, "○  收件箱为空，未验证元数据字段"]
            elif len(items) != len(ids) or any(m.limited for m in items):
                raise Failure(FIELDS)
            else:
                passed(f"已验证 {len(items)} 封邮件的元数据")
            self.status = "连接测试结束"
        except Failure as exc:
            if (
                cfg.app_id == self.cfg.app_id
                and target in self.sync.allowed
                and exc.kind in (DENIED, MISSING)
            ):
                self.sync.state(target, exc.kind)
            raise
        finally:
            await api.close()

    async def refresh(self, action="all", filter_box=""):
        s = self.sync
        box, folder = self.box, self.folder
        if action == "more" and filter_box and not box:
            box = filter_box
        s.total = 0
        note = ""
        if action in ("all", "auto", "members"):
            self.status = "正在发现授权成员"
            if self.demo:
                users = await s.mail.discover()
            else:
                contacts = Contacts(self.client)
                users = await contacts.discover()
                note = " · ".join(sorted(contacts.notes))
            # Revoke old jobs before they can publish a result for a removed member.
            self.cancel("folders", "counts", "view")
            if s.detail_key and not any(m.eligible and m.box == s.detail_key[0] for m in users):
                self.cancel("detail")
            s.reconcile(users, self.cfg.allow)
            if self.box and self.box not in s.allowed:
                self.box, self.folder = "", "INBOX"
                self.mark()
            if action == "members":
                self.status = note or "成员列表已更新"
                return
            box, folder = "", "INBOX"
        self.status = "正在加载历史邮件" if action == "more" else "正在同步"
        await s.run([box] if box else s.allowed, folder, action == "more", action == "auto")
        errors = s.failures.copy()
        failed = s.network_failed
        if action in ("auto", "all") and self.box and self.folder != "INBOX":
            await s.run([self.box], self.folder)
            failed |= s.network_failed
            errors.update(s.failures)
        if not failed and (not errors or any(m.state == OK for m in s.members)):
            self.last = time.strftime("%H:%M:%S")
        if not self.demo and errors:
            note = " · ".join(filter(None, [note, "部分请求失败", *sorted(errors)[:2]]))
        self.status = "网络异常，稍后重试" if failed else note or "同步结束"
        if action in ("all", "auto") or failed:
            self.schedule(failed)
        if action in ("all", "auto") and not failed:
            self.launch("counts", self.counts)
        if self.demo and not self.box and not s.detail_key and action == "all":
            rows = s.visible()
            if rows:
                self.handle("read", *rows[0].key)

    async def counts(self):
        # Low-priority system folder counts. Missing folder scope is distinct
        # from an explicit denial of access to messages.
        s = self.sync
        boxes = sorted(s.allowed)
        start = self.count_offset % max(len(boxes), 1)
        for box in boxes[start:] + boxes[:start]:
            self.count_offset = (self.count_offset + 1) % len(boxes)
            if box not in s.allowed:
                continue
            try:
                folders = await s.mail.folders(box, system_only=True)
                count = next((f["unread"] for f in folders if f["id"] == "INBOX"), None)
                if not self.demo:
                    await s.mark_unread(box, "INBOX", count)
            except Failure as exc:
                if exc.kind == SCOPE:
                    return
                if exc.kind in (DENIED, MISSING):
                    s.state(box, exc.kind)
                continue
            if box in s.allowed:
                for m in s.members:
                    if m.box == box:
                        m.unread = count
                self.mark()

    async def open_folder(self, box, folder):
        s = self.sync
        try:
            await s.page(box, folder)
        except Failure as exc:
            s.state(box, exc.kind)
            if exc.kind == NETWORK:
                self.schedule(True)
            raise

    def handle(self, command, *args):
        s = self.sync
        if command == "cancel":
            self.cancel()
            self.pending_view = False
            self.schedule()
            self.status = "已取消"
            if not s.detail:
                s.detail_key = None
        elif command in ("save", "test") and not self.demo:
            self.cancel()
            self.pending_view = False
            self.test_result = []
            self.launch(command, lambda: self.configure(args[0], command == "test"))
        elif command == "forget" and not self.demo:
            self.cfg.remember = False
            self.vault.forget()
            self.cfg.save()
            self.emit(config=asdict(self.cfg))
            self.status = self.report = "已移除已保存的凭证，本次连接仍可用"
        elif command == "clear" and not self.demo:
            self.cancel()
            s.cache.clear()
            if self.cfg.cache:
                s.cache.open(self.cfg.app_id)
            self.status = "本地缓存已清除"
        elif self.connected:
            if command in ("all", "current", "members", "more"):
                self.cancel("counts")
                self.launch("sync", lambda: self.refresh(command, args[0] if args else ""))
            elif command == "folders" and args[0] in s.allowed:
                self.launch("folders", lambda: s.get_folders(args[0]))
            elif command == "view":
                self.cancel("detail", "view")
                s.detail = s.detail_key = None
                self.box, self.folder = args
                self.pending_view = False
                if self.box in s.allowed and (self.box, self.folder) not in s.pages:
                    if self.folder == "INBOX" and "sync" in self.jobs:
                        self.pending_view = True
                    else:
                        self.launch("view", lambda: self.open_folder(*args))
            elif command == "read" and tuple(args) in s.messages:
                if args[0] not in s.allowed:
                    self.status = "等待重新验证邮箱权限"
                    self.mark()
                    return
                s.detail = None
                s.detail_key = tuple(args)
                self.launch("detail", lambda: s.read(tuple(args)))
        self.mark()

    async def loop(self):
        self.launch("init", self.initial)
        while True:
            if self.connected and not self.jobs.keys() - {"counts", "detail", "folders"}:
                if self.pending_view:
                    self.pending_view = False
                    if (
                        self.box in self.sync.allowed
                        and (self.box, self.folder) not in self.sync.pages
                    ):
                        self.launch("view", lambda: self.open_folder(self.box, self.folder))
                elif time.monotonic() >= self.due:
                    self.cancel("counts")
                    self.launch("sync", lambda: self.refresh("auto"))
            if self.dirty:
                self.snapshot()
            await asyncio.sleep(0.065)

    async def close(self):
        tasks = list(self.jobs.values())
        self.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self.client:
            await self.client.close()
        self.sync.cache.close()
        self.fields.clear()
        self.secret = ""
