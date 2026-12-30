import base64
import binascii
from dataclasses import dataclass, field
from html.parser import HTMLParser

from .api import FIELDS, GONE, Failure, next_page, segment
from .contacts import valid_address


def decode(value):
    if not value:
        return ""
    try:
        data = "".join(value.split())
        return base64.b64decode(
            data + "=" * (-len(data) % 4), altchars=b"-_", validate=True
        ).decode("utf-8", "replace")
    except (binascii.Error, ValueError):
        raise Failure("邮件编码无效") from None


class TextOnly(HTMLParser):
    hidden = {"script", "style", "head", "iframe", "object", "svg", "template"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.hidden:
            self.depth += 1
        elif not self.depth and tag in ("div", "br", "p", "li", "tr", "h1", "h2", "blockquote"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.hidden:
            self.depth = max(self.depth - 1, 0)

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)


def body(raw):
    plain = decode(raw.get("body_plain_text"))
    if plain.strip():
        return plain
    if raw.get("body_html"):
        parser = TextOnly()
        parser.feed(decode(raw["body_html"]))
        parser.close()
        return "".join(parser.parts).strip() or "（无可显示的文字）"
    if not ({"body_plain_text", "body_html"} & raw.keys()):
        return "未返回正文，请检查正文读取权限。"
    return "（正文为空）"


def address(item):
    item = item or {}
    name, addr = item.get("name") or "", item.get("mail_address") or ""
    return f"{name} <{addr}>" if name and addr else name or addr


@dataclass
class Message:
    box: str
    mid: str
    folder: str
    date: int
    subject: str = ""
    sender: str = ""
    to: str = ""
    cc: str = ""
    labels: list = field(default_factory=list)
    files: list = field(default_factory=list)
    unread: bool | None = None
    limited: bool = False

    @property
    def key(self):
        return self.box, self.mid

    @classmethod
    def parse(cls, box, raw, folder="INBOX"):
        if not raw.get("message_id"):
            raise Failure(FIELDS)
        try:
            date = int(raw.get("internal_date") or 0)
        except (ValueError, TypeError):
            date = 0
        files = [
            {
                "name": a.get("filename") or "未命名附件",
                "size": a.get("size"),
                "id": a.get("id"),
                "inline": a.get("is_inline"),
                "type": a.get("attachment_type"),
            }
            for a in raw.get("attachments") or []
            if a
        ]

        def recipients(key):
            return "、".join(address(a) for a in raw.get(key) or [])

        return cls(
            box,
            raw["message_id"],
            raw.get("folder_id") or folder,
            date,
            raw.get("subject") or ("（无主题）" if "subject" in raw else "（未返回主题）"),
            address(raw.get("head_from")),
            recipients("to"),
            recipients("cc"),
            raw.get("label_ids") or [],
            files,
            raw.get("is_unread"),
            "subject" not in raw or "head_from" not in raw,
        )


def path(box):
    if not valid_address(box):
        raise Failure("需要完整企业邮箱")
    return "/mail/v1/user_mailboxes/" + segment(box)


class Mail:
    def __init__(self, api):
        self.api = api

    async def folders(self, box, system_only=False):
        result = {}
        for kind in (1,) if system_only else (1, 2):
            data = await self.api.data("folders", path(box) + "/folders", {"folder_type": kind})
            for f in data.get("items") or []:
                fid = f["id"]
                result[fid] = dict(
                    id=fid,
                    name=f.get("name") or fid,
                    kind=kind,
                    parent=f.get("parent_folder_id"),
                    unread=f.get("unread_message_count"),
                )
        return list(result.values())

    async def ids(self, box, folder="INBOX", token="", *, only_unread=False):
        params = {"folder_id": folder, "page_size": 20}
        if only_unread:
            params["only_unread"] = True
        if token:
            params["page_token"] = token
        page = await self.api.data("list", path(box) + "/messages", params)
        return list(dict.fromkeys(page.get("items") or [])), next_page(page, {token})

    async def metadata(self, box, folder, ids):
        result = {}
        for start in range(0, len(ids), 20):
            batch = ids[start : start + 20]
            try:
                data = await self.api.data(
                    "batch",
                    path(box) + "/messages/batch_get",
                    payload={"format": "metadata", "message_ids": batch},
                )
            except Failure as exc:
                if exc.kind != GONE:
                    raise
                # One message may have moved since listing. Isolate it.
                if len(batch) > 1:
                    half = len(batch) // 2
                    for chunk in (batch[:half], batch[half:]):
                        for item in await self.metadata(box, folder, chunk):
                            result[item.mid] = item
                continue
            for raw in data.get("messages") or []:
                if raw.get("message_id") in batch:
                    m = Message.parse(box, raw, folder)
                    result[m.mid] = m
        return [result[i] for i in ids if i in result]

    async def detail(self, box, mid):
        data = await self.api.data(
            "detail", path(box) + "/messages/" + segment(mid), {"format": "full"}
        )
        raw = data["message"]
        if raw.get("message_id") != mid:
            raise Failure("邮件标识不匹配")
        return Message.parse(box, raw), body(raw)
