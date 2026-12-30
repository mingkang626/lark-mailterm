import asyncio
import time

from .api import DENIED, MISSING, Failure
from .contacts import Member
from .mail import Message

NAMES = "林澈 陈雨桐 江远 许安然 周航 沈知夏 苏明月 顾言 温晴 陈墨 李沐 严川 宋嘉 夏宁 王悦 张弛 吴悠 梁静 郑希 孙乐 林晓 陆清 高杨 秦越 方菲 罗凯 金辰 夏禾 周南 叶笙 何星".split()
TOPICS = [
    (
        "设计协作组",
        "春季产品发布会 · 视觉稿与评审安排",
        "视觉提案已更新到第三版，主色和字体沿用了上周确定的方案。\n\n本次评审主要确认三项内容：\n\n  01    主舞台与签到区的视觉衔接\n  02    移动端邀请函的小屏适配\n  03    会后资料包的交付时间\n\n周四下午三点在云杉会议室碰面。请大家提前看一下附件里的预览稿，有想法可以带到会上讨论。",
    ),
    (
        "徐嘉宁",
        "本周项目周报与下一阶段计划",
        "本周完成了工作台的首轮访谈。接下来会整理大家的反馈，并在周五分享后续计划。",
    ),
    (
        "数据分析组",
        "十二月运营简报已更新",
        "新版简报增加了分地区视图。统计口径和上月保持一致，方便进行环比分析。",
    ),
    (
        "杜若",
        "关于明天上午的跨团队交流",
        "时间调整至明天上午十点，地点仍为三楼的远山会议室。期待见面。",
    ),
    (
        "行政服务台",
        "园区通行与访客登记指南",
        "新访客可从北门进入，前台会协助办理登记手续。请提前准备好预约信息。",
    ),
    (
        "许言",
        "客户体验调研 · 访谈纪要",
        "本次访谈重点关注首次使用体验。共收集到十六条建议，已按主题分组整理。",
    ),
    (
        "研发团队",
        "新版本验收清单与发布窗口",
        "回归测试已经完成。请各模块负责人在周三前核对验收清单。",
    ),
    ("林蔚", "读书会邀请 | 城市与自然", "这次我们会聊聊城市里的公共空间。欢迎带一本喜欢的书参加。"),
]


class Demo:
    def __init__(self):
        self.start = int(time.time() * 1000) - 60000

    async def discover(self):
        result = []
        for i, name in enumerate(NAMES):
            raw = dict(
                name=name,
                open_id=f"demo-{i}",
                enterprise_email=f"team{i + 1:02}@north.example",
                status={"is_frozen": i == 26, "is_resigned": i == 28},
            )
            if i == 30:
                raw["enterprise_email"] = ""
            result.append(Member.parse(raw))
        return result

    @staticmethod
    def unread_count(box):
        return (int(box[4:6]) * 7) % 11 + 1

    async def folders(self, box, system_only=False):
        await asyncio.sleep(0.002 if system_only else 0.03)
        return [
            dict(
                id=fid, name=name, kind=kind, unread=self.unread_count(box) if fid == "INBOX" else 0
            )
            for fid, name, kind in [
                ("INBOX", "收件箱", 1),
                ("SENT", "已发送", 1),
                ("ARCHIVE", "归档", 1),
                ("design", "设计协作", 2),
            ]
            if not system_only or kind == 1
        ]

    async def ids(self, box, folder, token):
        await asyncio.sleep(0.04)
        if box.startswith("team28"):
            raise Failure(DENIED)
        if box.startswith("team30"):
            raise Failure(MISSING)
        start = int(token or 0)
        return [f"{folder}-{i}" for i in range(start, min(start + 20, 47))], str(
            start + 20
        ) if start < 40 else ""

    def message(self, box, mid):
        folder, n = mid.rsplit("-", 1)
        i = int(box[4:6]) - 1
        j = i + int(n) * 31
        who, topic, text = TOPICS[j % len(TOPICS)]
        msg = Message(
            box,
            mid,
            folder,
            self.start - j * 431000,
            topic,
            f"{who} <studio{j % 8}@north.example>",
            f"{NAMES[i]} <{box}>",
            "项目组 <project@north.example>" if j % 3 == 0 else "",
            files=[dict(name="发布会视觉提案 v3.pdf" if j == 0 else "项目资料.pdf", size=1284000)]
            if j % 5 == 0
            else [],
            unread=folder == "INBOX" and int(n) < self.unread_count(box),
        )
        return msg, f"{NAMES[i]}，你好！\n\n{text}\n\n祝好，\n{who}"

    async def metadata(self, box, folder, ids):
        return [self.message(box, mid)[0] for mid in reversed(ids)]

    async def detail(self, box, mid):
        await asyncio.sleep(0.08)
        return self.message(box, mid)
