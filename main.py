# -*- coding: utf-8 -*-
"""萌萌星语：每日运势签插件入口。"""
import asyncio
import importlib
import json
import re
import sys
import time
import traceback
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

from astrbot.api.event import filter, AstrMessageEvent
from astrbot.api.star import Context, Star, StarTools, register
from astrbot.api import logger
from astrbot.api.message_components import At, Image, Plain, Reply
from astrbot.core.config.astrbot_config import AstrBotConfig
from astrbot.core.message.message_event_result import MessageChain
import aiohttp

from . import bot_art, festival, fortune, lexicon, lunar, store

PLUGIN_NAME = "astrbot_plugin_moe_star_whisper"

try:  # M2 起提供图卡；缺失/失败时回退纯文本
    from . import card  # v1.9.8：字体解析（find_font_by_hint）也要用模块本体
    from .card import (
        render_card, render_push_card, render_help_card,
        render_wallet_card, render_shop_card, render_rank_card,
        render_pk_card, render_notice_card, render_calendar_card,
        clean_nickname,
    )
except Exception:  # pragma: no cover
    card = None
    clean_nickname = None
    render_card = None
    render_push_card = None
    render_help_card = None
    render_wallet_card = None
    render_shop_card = None
    render_rank_card = None
    render_pk_card = None
    render_notice_card = None
    render_calendar_card = None

_STREAK_BADGES = {
    3: "三星连签达成，运势开始聚拢 ✨",
    7: "七日连签达成，星星记住你了 🌙",
    14: "半月连签达成，毅力惊人 🌟",
    30: "三十日连签达成，星语者的挚友 🎇",
}

# 道具经济（M7/D8）：id -> (名称, 效果一句话)；星尘不可转账不可兑换
ITEM_DEFS = {
    "reroll": ("换签卡", "当日重抽一次，新结果覆盖旧结果（运势与底图完整重做）"),
    "amulet": ("厄运护身符", "佩戴后当日抽签保底小吉（抽签前使用）"),
    "streak_guard": ("连签保护卡", "断签 3 天内 /星语补签 补回昨天"),
    "candle": ("幸运香烛", "当日幸运指数 +8（抽签前使用）"),
}
DEFAULT_PRICES = {"reroll": 80, "amulet": 50, "streak_guard": 30, "candle": 20}

# v1.11.12 星尘 2.0：服务型消费——付了星尘立刻出结果、不进背包，所以刻意不进
# ITEM_DEFS（那张表被钱包/背包/WebUI 的 4 个固定 id 引用，加进去要连锁改一大圈）。
FUN_DEFS = {
    "delight": ("小确幸签", "抽一条只属于今天的小确幸，看看生活藏了什么糖", 30),
    "bless": ("星语祝福卡", "挑一句祝福送给 @ 的人（或自己），不转移星尘", 40),
    "gift": ("星尘礼盒", "随机开出星尘返利、一张道具或一条趣味签", 60),
}
FUN_ALIASES = {
    "delight": "delight", "小确幸": "delight", "小确幸签": "delight", "确幸": "delight",
    "bless": "bless", "祝福": "bless", "祝福卡": "bless", "星语祝福卡": "bless",
    "gift": "gift", "礼盒": "gift", "星尘礼盒": "gift", "盲盒": "gift",
}
DEFAULT_FUN_PRICES = {k: v[2] for k, v in FUN_DEFS.items()}
# 每日任务：(流水 reason, 展示名)；reason 同时充当「今天做过没有」的幂等闸
TASK_DEFS = (
    ("task:calendar", "看一次运势日历"),
    ("task:rank", "看一次星语榜"),
    ("task:star", "看一次今日星象"),
)

# v1.12.0 好感度联动 · 送礼：花星尘给角色送心意，直接加好感度中枢的分数。
# (id -> (名称, 默认价, 好感度))；v1.12.1 按用户反馈再压小：单次最多 +3，
# 叠加每日上限 gift_daily_limit（默认 2 次）把总敞口控制在每天 +6 以内。
GIFT_DEFS = {
    "candy": ("星光糖", 10, 1),
    "bouquet": ("星尘花束", 30, 2),
    "letter": ("星语贺卡", 60, 3),
}
GIFT_ALIASES = {
    "candy": "candy", "星光糖": "candy", "糖果": "candy",
    "bouquet": "bouquet", "花束": "bouquet", "星尘花束": "bouquet",
    "letter": "letter", "贺卡": "letter", "星语贺卡": "letter",
}
# v1.12.0 好感度联动 · 档位加成：好感度档位越高，每日首签星尘 +N（key=中枢档位键）。
TIER_BONUS = {
    "known": 1,     # 眼熟 100+
    "familiar": 2,  # 熟悉 300+
    "close": 3,     # 亲近 600+
    "intimate": 4,  # 亲密 1000+
    "bonded": 6,    # 羁绊 2000+
}
AFFINITY_PLUGIN = "astrbot_plugin_moe_affinity"
AFFINITY_API_VERSION = "affinity.v1"

# 每日推送 / /星语星象 卡底部的指令引导（v1.10.15 起；抽成常量避免两处各写一份）
PUSH_HINT = "发送 /星语 抽今日签 ｜ /星语榜 看今日排行"

# v1.11.10：卡图保留天数（只清渲染产物，不动 fortunes 行；push/ 留档永不清理）
_CARD_KEEP_DAYS = 90
# 内存字典上限（_push_tries / _redraw_gate 共用，键都含日期，跨天自然失效）
_CACHE_MAX = 500
# card 模块热重载后要重新绑定的模块级函数（模块级 from-import 绑的是旧函数对象）
_CARD_EXPORTS = (
    "render_card", "render_push_card", "render_help_card",
    "render_wallet_card", "render_shop_card", "render_rank_card",
    "render_pk_card", "render_notice_card", "render_calendar_card",
    "clean_nickname",
)

# v1.15.3：免斜杠指令映射（(处理方法, 是否仅管理员, 全部指令名与别名)）。
# AstrBot 的 @filter.command 受全局 wake_prefix 制约、插件改不了；@filter.regex
# 不受其制约，故用一条 regex 入口在开启 command_no_prefix 时分派到同一批方法。
# 必须与所有 @filter.command 装饰器严格一一对应（tests/test_main_structure.py 守卫）。
NO_PREFIX_COMMANDS = (
    ("fortune_cmd", False, ("星语", "运势", "今日运势", "占卜")),
    ("original_image_cmd", False, ("星语原图", "运势原图", "星语底图", "底图原图")),
    ("rank_cmd", False, ("星语榜", "运势榜")),
    ("pk_cmd", False, ("星语PK", "星语pk", "运势PK", "运势pk")),
    ("switch_cmd", True, ("星语开关", "运势开关")),
    ("bind_cmd", False, ("星语绑定", "运势绑定", "绑定生日")),
    ("constellation_cmd", False, ("星座", "查询星座", "星语星座")),
    ("calendar_cmd", False, ("星语日历", "运势日历", "运势月历")),
    ("push_cmd", False, ("星语星象", "今日星象", "星象", "运势星象")),
    ("wallet_cmd", False, ("星尘", "运势背包")),
    ("shop_cmd", False, ("星语商店", "运势商店")),
    ("buy_cmd", False, ("星语购买", "运势购买")),
    ("use_cmd", False, ("星语使用", "运势使用")),
    ("makeup_cmd", False, ("星语补签", "运势补签")),
    ("grant_cmd", True, ("星语发放", "运势发放")),
    ("fun_cmd", False, ("星语玩", "运势玩", "星语小玩")),
    ("gift_cmd", False, ("星语送礼", "运势送礼", "送礼")),
    ("task_cmd", False, ("星语任务", "运势任务", "星语成就")),
    ("stardust_rank_cmd", False, ("星语星尘榜", "运势星尘榜", "星尘榜")),
    ("help_cmd", False, ("星语帮助", "运势帮助")),
)
NO_PREFIX_MAP = {
    name: (method, admin)
    for method, admin, names in NO_PREFIX_COMMANDS
    for name in names
}


def _plugin_version() -> str:
    """@register 的版本也取自 metadata.yaml（v1.11.10：唯一版本来源）。

    以前手写在装饰器里，v1.10.0 同步过一次后就再没跟上（到 v1.11.9 仍显示
    1.10.0），排障时插件管理页与控制台版本号对不上。读取失败回落 0.0.0，
    AstrBot 装载期本来也会用 metadata.yaml 覆盖 version。
    """
    try:
        text = (Path(__file__).resolve().parent / "metadata.yaml").read_text(encoding="utf-8")
        m = re.search(r"(?m)^\s*version:\s*v?([0-9][^\s#]*)", text)
        return m.group(1).strip() if m else "0.0.0"
    except Exception:
        return "0.0.0"


def _clean_nickname(raw, fallback: str = "旅人") -> str:
    """昵称清洗（v1.11.7）：具体实现在 `card.clean_nickname`（纯 Pillow 模块、可独立测）。

    这里做一层「card 不可用」的兜底（无 PIL 时 card 导入失败）——文本这条路
    也绝不能出现空白名字或换行。
    """
    if clean_nickname is not None:
        try:
            return clean_nickname(raw, fallback)
        except Exception:
            pass
    text = str(raw if raw is not None else "").strip()
    return text or fallback
_ITEM_ALIASES = {
    "reroll": "reroll", "换签卡": "reroll", "换签": "reroll", "改运卡": "reroll",
    "amulet": "amulet", "厄运护身符": "amulet", "护身符": "amulet", "护身": "amulet",
    "streak_guard": "streak_guard", "连签保护卡": "streak_guard",
    "保护卡": "streak_guard", "补签卡": "streak_guard",
    "candle": "candle", "幸运香烛": "candle", "香烛": "candle",
}


@register(PLUGIN_NAME, "windExplorer", "萌萌星语：每日运势签", _plugin_version())
class StarWhisperPlugin(Star):
    # 「字体选择」不是「自定义」却还留着「自定义字体」时，只提示一次（v1.10.0）
    _font_conflict_noted = False

    def __init__(self, context: Context, config: AstrBotConfig = None):
        # ⚠️ 必须接受 config kwarg：star_manager 注入 AstrBotConfig 时若构造函数
        # 不接受该参数会 TypeError 被静默降级（只传 context），self.config 缺失
        # 导致 _cfg 全部回落默认值——所有配置开关在真机上"永远不生效"。
        super().__init__(context)
        self.config = config
        self._store = None
        self._push_task = None
        # 推送事件内存兜底（v1.11.1 起主路径落库 push_log 表，此处仅库不可用时暂存）
        self._push_log: deque = deque(maxlen=300)
        # 本群今日推送尝试次数 {"<日期>:<群号>": n}（v1.11.5）：内存即可，
        # 跨天靠键里的日期自然失效；「今天推成功没有」以 push_history 表为准
        self._push_tries: dict = {}
        # 「无推送目标」事件当天只留痕一次（循环每 30 分钟会再进来，不能刷屏）
        self._push_empty_noted = ""
        self._member_cache: dict = {}  # group_id -> (monotonic_ts, {成员 id})，榜单用（v1.9.4）
        self._avatar_cache: dict = {}  # uid -> (monotonic_ts, bytes|None)，榜单头像用（v1.10.3）
        # v1.11.10：同一 (uid,date) 只允许一条首签流程在飞——否则 _roll_daily 的
        # 星尘/连签/种子序号副作用会重复执行（详见 fortune_cmd 注释）
        self._draw_inflight: set = set()
        # 签到联动后台任务（v1.13.0）：仅在老婆插件缺席时由本插件兜底响应
        self._link_tasks: set = set()
        # 客观历法（与群无关）按 (日期, 盐值) 缓存，多群推送只算一次
        self._push_base_cache: dict = {}
        # 补出图节流；与 _push_tries 同款上限，避免跨天无界增长
        self._redraw_gate: dict = {}
        # 字体路径按配置缓存（每次渲染都 glob + 试加载字体目录太浪费）
        self._font_path_cache: dict = {}
        self._reload_modules()

    # ---------- 生命周期 ----------

    def _reload_modules(self):
        """热重载自研子模块（依赖序），避免热更后跑旧代码（PRD §7.7）。

        v1.9.0 起把 webui_api 也纳入：控制台接口（总览/统计/配置读写）都在里面，
        不重载的话热更上来的实例会一直跑旧接口（新增路由静默 404）。
        """
        pkg = __package__
        # v1.11.10：card 也要重载（卡面样式改动此前热更后一直是旧代码）
        for name in ("lexicon", "lunar", "festival", "card", "bot_art", "fortune", "store", "webui_api"):
            mod = sys.modules.get(f"{pkg}.{name}")
            if mod is not None:
                try:
                    importlib.reload(mod)
                    logger.info(f"[{PLUGIN_NAME}] 已热重载模块 {name}")
                except Exception:
                    logger.error(
                        f"[{PLUGIN_NAME}] 热重载 {name} 失败\n{traceback.format_exc()}"
                    )
        # 光 reload 模块还不够：main 顶部 `from .card import render_card` 绑定的是
        # reload 前的函数对象，不重新绑定就仍跑旧实现（与 v1.9.8 的 NameError 同源）。
        if card is not None:
            try:
                mod = sys.modules.get(f"{pkg}.card")
                if mod is not None:
                    for fname in _CARD_EXPORTS:
                        if hasattr(mod, fname):
                            globals()[fname] = getattr(mod, fname)
            except Exception:
                logger.error(
                    f"[{PLUGIN_NAME}] 重新绑定 card 导出失败\n{traceback.format_exc()}"
                )

    async def initialize(self):
        try:
            lexicon.load_lexicon(force_reload=True)
            data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
            self._store = store.Store(data_dir / "star_whisper.db")
            self._start_push_loop()
            try:  # WebUI 调试面板（Dashboard 登录墙内，仅管理员使用）
                from . import webui_api
                webui_api.register(self)
            except Exception:
                logger.error(
                    f"[{PLUGIN_NAME}] WebUI 调试面板注册失败\n{traceback.format_exc()}"
                )
            # v1.11.10：启动期清一次过期卡图（遍历 + 删文件放线程池，不阻塞启动）
            try:
                removed = await asyncio.to_thread(self._prune_cards, data_dir)
                if removed:
                    logger.info(
                        f"[{PLUGIN_NAME}] 已清理 {removed} 张过期卡图"
                        f"（超过 {_CARD_KEEP_DAYS} 天，仅删渲染产物）"
                    )
            except Exception:
                logger.warning(
                    f"[{PLUGIN_NAME}] 卡图清理失败（不影响出签）\n{traceback.format_exc()}"
                )
            logger.info(f"[{PLUGIN_NAME}] 初始化完成，数据目录：{data_dir}")
        except Exception:
            logger.error(f"[{PLUGIN_NAME}] 初始化失败\n{traceback.format_exc()}")
            raise

    @staticmethod
    def _prune_cards(data_dir: Path) -> int:
        """清理 `cards/` 下超过保留天数的 PNG（v1.11.10）。

        只删**渲染产物**，不动 fortunes / push_history 行；`push/` 目录是每日推送的
        永久留档，不在遍历范围内。删掉后 WebUI 的 `has_card` 会如实变成 false，
        用户重新抽签（或调试页重绘）即可再生成。
        """
        root = data_dir / "cards"
        if not root.is_dir():
            return 0
        cutoff = time.time() - _CARD_KEEP_DAYS * 86400
        removed = 0
        for p in root.rglob("*.png"):
            try:
                if p.stat().st_mtime < cutoff:
                    p.unlink()
                    removed += 1
            except Exception:
                pass
        return removed

    async def terminate(self):
        for link_task in list(getattr(self, "_link_tasks", ())):
            link_task.cancel()
        self._link_tasks.clear()
        task = self._push_task
        if task is not None:
            task.cancel()
            self._push_task = None
            # 只 cancel 不 await：旧任务可能仍在 _do_daily_push 里，等 store 关闭后
            # 再写库就会抛异常（v1.11.10）。
            try:
                await asyncio.gather(task, return_exceptions=True)
            except Exception:
                pass
        if self._store is not None:
            self._store.close()
            self._store = None

    # ---------- 工具 ----------

    def _cfg(self, key: str, default):
        try:
            value = self.config.get(key, None)
        except Exception:
            return default
        if value is None or value == "":
            return default
        return value

    def _grade_weights(self) -> dict:
        raw = self._cfg("grade_weights", None)
        if isinstance(raw, dict) and raw:
            merged = {}
            for g, w in fortune.DEFAULT_GRADE_WEIGHTS.items():
                try:
                    # v1.11.10：grade_weights 是自由键值 dict，控制台写进非数字值时
                    # 旧代码 int() 直接抛 ValueError，而首签路径没有兜底 → 用户
                    # 收不到任何回复。坏值逐项回落默认权重，不让一份脏配置毁掉抽签。
                    merged[g] = max(0, int(raw.get(g, w)))
                except (TypeError, ValueError):
                    merged[g] = w
                    logger.warning(
                        f"[{PLUGIN_NAME}] grade_weights.{g} 不是数字，已回落到 {w}"
                    )
            if sum(merged.values()) > 0:
                return merged
        return dict(fortune.DEFAULT_GRADE_WEIGHTS)

    def _disabled_groups(self) -> set:
        """停用群集合；兼容 list（schema v1.3.0 起）与旧版逗号分隔字符串。"""
        raw = self._cfg("disabled_groups", "")
        if isinstance(raw, (list, tuple)):
            return {str(g).strip() for g in raw if str(g).strip()}
        return {g.strip() for g in str(raw or "").replace("，", ",").split(",") if g.strip()}

    def _set_group_disabled(self, group_id: str, disabled: bool) -> None:
        """群开关落回配置（disabled_groups 逗号串，与 string schema 一致），持久化并在配置页可见。"""
        groups = self._disabled_groups()
        if disabled:
            groups.add(group_id)
        else:
            groups.discard(group_id)
        self.config["disabled_groups"] = ",".join(sorted(groups))
        self.config.save_config()

    @staticmethod
    def _sender_avatar(event: AstrMessageEvent, uid: str) -> str:
        """头像 URL 快照（D10）：q4 headimg_dl 官方接口（box 同款，已验证可用）。"""
        if StarWhisperPlugin._sender_platform(event):
            return f"https://q4.qlogo.cn/headimg_dl?dst_uin={uid}&spec=640"
        return ""

    @staticmethod
    def _sender_platform(event: AstrMessageEvent) -> str:
        """平台**实例 id**（v1.11.4 改）——`StarTools.send_message` 的匹配键。

        以前存的是事件自带的适配器**类型**名（如 aiocqhttp），而发送时
        `send_message` 用会话串首段匹配 `platform.meta().id`（AstrBot 配置里的
        平台**实例 id**，用户常自定义）——两者一旦对不上，推送全部
        「未匹配到平台适配器」。实例 id 与 `unified_msg_origin` 首段一致、全局
        唯一，是唯一可靠的值。
        """
        try:
            pid = str(event.get_platform_id() or "").strip()
            if pid:
                return pid
        except Exception:
            pass
        try:  # 兜底：unified_msg_origin 首段就是平台实例 id
            return str(getattr(event, "unified_msg_origin", "") or "").split(":", 1)[0]
        except Exception:
            return ""

    def _resolve_platform_id(self, stored: str) -> str:
        """把 fortunes.platform 解析成平台**实例 id**（推送发送前的兜底）。

        新记录（v1.11.4 起）存的就是实例 id，直接命中；旧记录存的是适配器
        类型名（如 aiocqhttp），这里按类型名找**唯一**的同类型平台实例顶上
        （并记 info 日志）。同类型多个实例（多机器人）时不猜——无法确定这个
        群在哪个机器人上，发错群比不发更糟，交由调用方如实记录 no_platform。
        """
        stored = str(stored or "")
        if not stored:
            return ""
        try:
            insts = list(self.context.platform_manager.platform_insts)
        except Exception:
            return stored
        try:  # 新数据：本身就是实例 id
            for inst in insts:
                if inst.meta().id == stored:
                    return stored
        except Exception:
            return stored
        try:  # 旧数据：类型名 → 同类型实例唯一时用它的 id
            same = [inst.meta().id for inst in insts if inst.meta().name == stored]
        except Exception:
            same = []
        if len(same) == 1:
            logger.info(
                f"[{PLUGIN_NAME}] 平台 {stored} 是适配器类型名（旧数据），"
                f"已解析为平台实例 id：{same[0]}"
            )
            return same[0]
        return stored

    async def _group_name_of(self, event: AstrMessageEvent) -> str:
        """群名快照（v1.9.3）：优先取事件自带的群名（OneBot/NapCat 下发的 group_name），
        取不到时调平台 API 兜底（`event.get_group()` 在 aiocqhttp 下会走 OneBot
        `get_group_info`）。私聊或彻底取不到返回空串——展示层按 `group_name or group_id` 兜底。
        取群名失败绝不影响抽签，只记日志。
        """
        if event.is_private_chat():
            return ""
        try:
            group = getattr(event.message_obj, "group", None)
            name = str(getattr(group, "group_name", "") or "").strip()
            if name:
                return name
        except Exception:
            pass
        try:
            group = await event.get_group()
            return str(getattr(group, "group_name", "") or "").strip()
        except Exception:
            logger.warning(
                f"[{PLUGIN_NAME}] 取群名失败，本次只记录群号\n{traceback.format_exc()}"
            )
            return ""

    # 群成员缓存的 TTL（秒）：榜单是高频指令，不宜每次都打平台 API（v1.9.4）
    _MEMBER_TTL = 600
    _MEMBER_CACHE_MAX = 200
    # 头像缓存的 TTL（秒）：榜单一次要拉 10 个头像，10 分钟内不重复下载（v1.10.3）
    _AVATAR_TTL = 600
    _AVATAR_CACHE_MAX = 300

    async def _group_member_ids(self, event: AstrMessageEvent, gid: str) -> set | None:
        """本群成员 id 集合（带 TTL 缓存）；取不到返回 None。

        用途（v1.9.4 榜单口径）：用户今天可能在别的群抽签，但只要他人在本群，
        就应该出现在本群的星语榜里——所以榜是按「群成员」筛，而不是按「在本群抽签」筛。
        取群成员走 `event.get_group()`（aiocqhttp 下会调 OneBot `get_group_info` +
        `get_group_member_list`）；平台不支持或调用失败时返回 None，调用方回落旧口径。
        """
        gid = str(gid or "")
        if not gid:
            return None
        now = time.monotonic()
        cached = self._member_cache.get(gid)
        if cached and (now - cached[0]) < self._MEMBER_TTL:
            return cached[1]
        ids: set = set()
        try:
            group = await event.get_group()
            for member in (getattr(group, "members", None) or []):
                uid = str(getattr(member, "user_id", "") or "").strip()
                if uid:
                    ids.add(uid)
        except Exception:
            logger.warning(
                f"[{PLUGIN_NAME}] 取群成员失败，星语榜回落「本群抽签」口径\n{traceback.format_exc()}"
            )
            return None
        if not ids:
            logger.info(f"[{PLUGIN_NAME}] 群 {gid} 成员列表为空，星语榜回落「本群抽签」口径")
            return None
        if len(self._member_cache) >= self._MEMBER_CACHE_MAX:
            self._member_cache.clear()
        self._member_cache[gid] = (now, ids)
        return ids

    @staticmethod
    async def _send_plain(event: AstrMessageEvent, text: str) -> None:
        """直发纯文本，**绕开结果链装饰**——不会被自动 @ 发送者。

        背景（AstrBot 4.28.1 `core/pipeline/result_decorate/stage.py`）：当
        `platform_settings.reply_with_mention` 打开时，框架会给「只含 Plain/Image
        的结果链」在最前面插一个 `At(发送者)`；而 `event.send()` 不进结果链，
        所以拿它发「占卜中」这类过程提示最合适。结果消息仍走 `yield`，保持 @。
        """
        try:
            await event.send(MessageChain([Plain(str(text))]))
        except Exception:
            logger.warning(
                f"[{PLUGIN_NAME}] 过程提示直发失败（忽略）\n{traceback.format_exc()}"
            )

    async def _announce_drawing(self, event: AstrMessageEvent) -> None:
        """「先绘后卡」的过程提示（v1.10.13）。

        只在**要真去出底图**时提示：萌绘单张实测 20-25s，不给提示用户会以为卡住。
        与出图同一个开关（`draw_enabled`），关掉绘图就没有这句——纯本地渲染是瞬间的。
        直发（`_send_plain`），不进结果链，避免被框架自动 @。
        """
        if event.get_extra(self.CHECKIN_LINK_SILENT):
            return  # 签到联动默认静默（v1.13.1），见 linked_fortune()
        if bool(self._cfg("draw_enabled", False)):
            await self._send_plain(event, "🔮 占卜中，星盘铺开……请稍候")

    @staticmethod
    async def _send_chain(event: AstrMessageEvent, comps: list) -> None:
        """直发一条结果链，**绕开结果链装饰**——不会被自动 @。

        与 `_send_plain` 同一道理（AstrBot 4.28.1 `core/pipeline/result_decorate/stage.py`）：
        `reply_with_mention` 打开时，框架会给「只含 Plain/Image 的结果链」在最前面插一个
        `At(发送者)`——判断是 `can_decorate = all(isinstance(item, (Plain, Image)))`，
        所以纯图片回复也会被 @。而 `event.send()` 走平台直发、不写回 `event._result`，
        装饰阶段（和 RespondStage）都拿不到链，因此完全不 @。
        `/星语星象` 发的是「群公告」性质的内容，@ 发送者没有意义，所以走这条路（v1.10.22）。
        """
        try:
            await event.send(MessageChain(list(comps)))
        except Exception:
            logger.warning(
                f"[{PLUGIN_NAME}] 结果直发失败（忽略）\n{traceback.format_exc()}"
            )

    async def _fetch_avatar_bytes(self, uid: str) -> bytes | None:
        """服务端下载头像 bytes（aiohttp，box 同款接口）；失败返回 None。

        v1.10.3 起带 TTL 缓存：榜单一次要拉 10 个头像，10 分钟内的重复请求
        直接用缓存（失败的也记 None，避免每条指令都重试打挂的接口）。
        """
        uid = str(uid or "")
        if not uid:
            return None
        now = time.monotonic()
        cached = self._avatar_cache.get(uid)
        if cached and (now - cached[0]) < self._AVATAR_TTL:
            return cached[1]
        data = await self._download_avatar_bytes(uid)
        if len(self._avatar_cache) >= self._AVATAR_CACHE_MAX:
            self._avatar_cache.clear()
        self._avatar_cache[uid] = (now, data)
        return data

    async def _download_avatar_bytes(self, uid: str) -> bytes | None:
        """实际下载头像（无缓存版，供 _fetch_avatar_bytes 调用）。"""
        url = f"https://q4.qlogo.cn/headimg_dl?dst_uin={uid}&spec=640"
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    url, timeout=aiohttp.ClientTimeout(total=8)
                ) as resp:
                    resp.raise_for_status()
                    data = await resp.read()
                    if data and len(data) > 100:
                        return data
                    logger.warning(f"[{PLUGIN_NAME}] 头像响应过小（{len(data or '')}B），视为失败")
        except Exception as e:
            logger.warning(f"[{PLUGIN_NAME}] 头像下载失败：{type(e).__name__}: {e}")
        return None

    def _font_dirs(self, data_dir: Path) -> list:
        """卡片字体候选目录（逻辑见 card.font_dirs，v1.9.9 起抽到 card 层便于测试）。"""
        return card.font_dirs(data_dir) if card is not None else []

    def _find_rounded_font(self, data_dir: Path) -> str | None:
        """在候选目录里按文件名挑圆体（v1.9.8）；挑不到时按原因分别给日志。"""
        dirs = self._font_dirs(data_dir)
        picked = card.find_font_by_hint(dirs, ("rounded",))
        if picked:
            logger.info(f"[{PLUGIN_NAME}] 卡面使用圆体：{picked}")
            return picked
        named = card.list_fonts_by_hint(dirs, ("rounded",))
        if named:
            logger.warning(
                f"[{PLUGIN_NAME}] 找到圆体候选但本机读不了：{named}"
                "（woff2 需要 FreeType 带 brotli 支持，建议改用 ttf/otf/ttc）——本次回落默认字体"
            )
        else:
            logger.info(
                f"[{PLUGIN_NAME}] 圆体风格未找到圆体字体（文件名需含 rounded）；已找 "
                f"{[str(d) for d in dirs]}，本次回落默认字体；"
                "把圆体放进 AstrBot 的 data/fonts/ 即可"
            )
        return None

    def _card_font_path(self, data_dir: Path) -> str | None:
        """本次渲染实际使用的字体路径（v1.10.0）。

        「字体选择」(card_font_style) 是唯一的字体开关，三选一，不再有两个并列配置：

          auto（默认）→ 正文黑体 + 展示楷体（返回 None，交给 card.find_font 走系统字体）
          rounded     → 圆体：在候选目录里挑文件名含 rounded 的字体
          custom      → 自定义：读「自定义字体」(card_font_path)，支持字体名/文件名/路径；
                        留空或解析不到 → 告警并回落默认字体（不会偷偷换成圆体）

        只有自定义才读 card_font_path；其余取值下它被忽略（首次记一条 info 说明）。
        任何一步失败都只记日志、不抛错，绝不影响出卡。
        """
        # v1.11.10：解析要 glob 字体目录 + 逐个试加载，一次多群推送会重复几十次。
        # 按 (风格, 自定义值, 数据目录) 缓存 60 秒：改配置立即生效（key 变了），
        # 往字体目录里丢新文件最多 1 分钟后也会被看到。
        key = (str(self._cfg("card_font_style", "auto")).strip().lower(),
               str(self._cfg("card_font_path", "") or "").strip(), str(data_dir))
        now = time.monotonic()
        hit = self._font_path_cache.get(key)
        if hit is not None and now - hit[0] < 60:
            return hit[1]
        value = self._resolve_font_path(data_dir, key[0], key[1])
        if len(self._font_path_cache) > _CACHE_MAX:
            self._font_path_cache.clear()
        self._font_path_cache[key] = (now, value)
        return value

    def _resolve_font_path(self, data_dir: Path, style: str, spec: str) -> str | None:
        """`_card_font_path` 的实际解析逻辑（缓存未命中时才跑）。"""
        if card is None:  # 图卡模块不可用（PIL 缺失等），调用方本就不会走到这里
            return None
        if style != "custom":
            if spec and not self._font_conflict_noted:
                self._font_conflict_noted = True
                logger.info(
                    f"[{PLUGIN_NAME}] 「字体选择」不是「自定义」，已忽略「自定义字体」配置：{spec}"
                )
            return self._find_rounded_font(data_dir) if style == "rounded" else None

        if not spec:
            logger.warning(
                f"[{PLUGIN_NAME}] 「字体选择」为「自定义」但未填「自定义字体」——本次使用默认字体"
            )
            return None
        resolved, why = card.resolve_font(spec, self._font_dirs(data_dir))
        if resolved:
            logger.info(f"[{PLUGIN_NAME}] 自定义字体：{resolved}（{why}）")
            return resolved
        logger.warning(
            f"[{PLUGIN_NAME}] 自定义字体未解析到可用字体：{spec} —— {why}；本次使用默认字体"
        )
        return None

    def _try_render_card(self, result: dict, uid: str, nickname: str = "",
                         avatar_bytes: bytes | None = None, bg_image=None):
        """渲染卡图，失败返回 None（调用方回退纯文本，绝不吞错不回，PRD §7.3）。"""
        if render_card is None:
            logger.error(f"[{PLUGIN_NAME}] card 模块不可用（Pillow/渲染模块加载失败？），无法渲染图卡")
            return None
        try:
            data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
            # 星尘展示（M9）：当日获得（v1.12.2 起 = 抽签 + 档位加成）+ 累计余额；经济关/无库时不画
            sd_today = sd_total = None
            if self._store is not None and self._economy_on():
                try:
                    draw_date = str(result.get("date") or "")
                    if draw_date:
                        sd_today = self._store.day_stardust_reasons(uid, draw_date)
                    sd_total = self._store.get_balance(uid)
                except Exception:
                    sd_today = sd_total = None
            return render_card(
                result,
                data_dir / "cards" / uid,
                font_path=self._card_font_path(data_dir),
                extra_font_dirs=self._font_dirs(data_dir),
                width=int(self._cfg("card_width", 1024)),
                height=int(self._cfg("card_height", 1536)),
                signer=str(self._cfg("fortune_signer", "星语者")),
                nickname=nickname,
                avatar_data=avatar_bytes,
                uid=uid,
                bg_image=bg_image,
                theme=str(self._cfg("card_theme", "auto")),
                tarot_label_on_image=bool(self._cfg("tarot_label_on_image", False)),
                stardust_today=sd_today,
                stardust_total=sd_total,
                affinity_gain=result.get("affinity_gain"),
            )
        except Exception:
            logger.error(
                f"[{PLUGIN_NAME}] 卡片渲染失败，回退纯文本\n{traceback.format_exc()}"
            )
            return None

    async def _retry_render_card(self, existing: dict, uid: str, date: str) -> str | None:
        """当日签缺卡时的补渲染（v1.10.1）：运势不重算、萌绘不重调。

        - 底图：复用当日 draw_jobs 里已落盘的 AI 牌面（取最新且文件还在的那张），
          没有则回落幸运色渐变——观感与首签一致或接近；
        - 头像：用入库的 avatar URL 快照再拉一次，失败不影响渲染；
        - 成功后把新卡路径写回 card_path 列（之后当天直接回发同一张图，
          不会每次请求都重试渲染）。
        返回卡路径；不满足条件或仍渲染失败返回 None（调用方回退纯文本）。
        """
        if render_card is None or self._store is None:
            return None
        payload = existing.get("payload") or {}
        if not payload:
            return None
        # 卡面节日/节气标注按 payload.date 推导；旧数据缺 date 时用入参补齐
        payload = dict(payload)
        payload.setdefault("date", date)
        bg_path = None
        try:
            for job in reversed(self._store.get_draw_jobs(uid, date)):
                p = str(job.get("image_path") or "")
                if p and Path(p).exists():
                    bg_path = p
                    break
        except Exception:
            bg_path = None
        avatar_bytes = None
        if existing.get("avatar"):
            avatar_bytes = await self._fetch_avatar_bytes(uid)
        nickname = str(existing.get("nickname") or "旅行者")
        card = await self._render_card_async(payload, uid, nickname, avatar_bytes, bg_image=bg_path)
        if card:
            try:
                self._store.set_card_path(uid, date, card)
            except Exception:
                logger.warning(
                    f"[{PLUGIN_NAME}] 补渲染成功但回写 card_path 失败\n{traceback.format_exc()}"
                )
        return card

    def _ai_art_of_day(self, uid: str, date: str) -> str:
        """当日已落盘的 AI 牌面路径（最新且文件还在的那张），没有返回空串。

        v1.10.25：`/星语` 当日重复触发时用它判断「今天到底画出过图没有」——
        有过就不再重画（一日一签的幂等），一次都没成过才允许补一次。
        """
        if self._store is None:
            return ""
        try:
            for job in reversed(self._store.get_draw_jobs(uid, date)):
                p = str(job.get("image_path") or "")
                if p and Path(p).exists():
                    return p
        except Exception:
            pass
        return ""

    async def _try_redraw_today(self, event: AstrMessageEvent, existing: dict,
                                payload: dict, uid: str, date: str, salt: str) -> str | None:
        """当日**出图失败过**时，重复抽签再试一次出图（v1.10.25）。

        只补「画」这一件事：运势不重掷（payload 原样复用）、星尘不重发、连签不动，
        成功就把当日的单联卡换成双联（同一天的卡文件名相同，直接覆盖）并回写 card_path；
        失败返回 None，调用方照旧回原卡。

        与首签共用 `_announce_drawing` + `_try_draw_background`，不另写一套出图流程
        （v1.10.13 的教训：流程抄两份，早晚漏一半）。
        """
        await self._announce_drawing(event)
        bg_path, job = await self._try_draw_background(event, payload, uid, date, salt)
        if job is None:
            return None
        card_path = ""
        if bg_path:
            avatar_bytes = await self._fetch_avatar_bytes(uid)
            card_path = await self._render_card_async(
                payload, uid,
                nickname=str(existing.get("nickname") or ""),
                avatar_bytes=avatar_bytes, bg_image=bg_path,
            )
        self._record_draw_job(uid, date, job, card_path)
        if card_path:
            try:
                self._store.set_card_path(uid, date, card_path)
            except Exception:
                logger.warning(
                    f"[{PLUGIN_NAME}] 补出图成功但回写 card_path 失败\n{traceback.format_exc()}"
                )
            return card_path
        return None

    # ---------- 提示卡（M9）：星尘/商店/榜单/PK/通知/日历 ----------

    def _utility_cards_on(self) -> bool:
        """提示卡跟随出签方式：纯文本模式下所有提示一并回到文字。"""
        return str(self._cfg("output_mode", "图卡")) != "纯文本"

    def _rank_size(self) -> int:
        """榜单展示人数（v1.10.10）：配置「榜单人数」`rank_size`，夹取 3-50 防手滑。

        上限 50 不是拍脑袋：榜单一次要给每行拉一个 QQ 头像（`_fetch_avatar_bytes`），
        50 个并发下载 + 卡面高度已经够呛，再大对群聊也没意义。
        """
        try:
            size = int(self._cfg("rank_size", 10))
        except (TypeError, ValueError):
            size = 10
        return max(3, min(50, size))

    def _accent_hex(self, uid: str, date: str) -> str:
        """提示卡主题色：优先用当日签的幸运色，没抽签则用默认粉。"""
        row = self._store.get_fortune(uid, date) if self._store is not None else None
        color = ((row or {}).get("payload") or {}).get("lucky_color") or {}
        hexv = str(color.get("hex") or "")
        return hexv if hexv.startswith("#") else "#F6C6D3"

    def _try_utility_card(self, render_fn, *args, **kwargs):
        """渲染提示卡，失败返回 None（调用方回退纯文本）。字体/落款/主题统一注入。"""
        if render_fn is None:
            return None
        try:
            data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
            kwargs.setdefault("cards_root", data_dir / "cards" / "_misc")
            kwargs.setdefault("font_path", self._card_font_path(data_dir))
            kwargs.setdefault("extra_font_dirs", self._font_dirs(data_dir))
            kwargs.setdefault("signer", str(self._cfg("fortune_signer", "星语者")))
            kwargs.setdefault("theme", str(self._cfg("card_theme", "auto")))
            return render_fn(*args, **kwargs)
        except Exception:
            logger.error(
                f"[{PLUGIN_NAME}] 提示卡渲染失败，回退纯文本\n{traceback.format_exc()}"
            )
            return None

    # ---------- 离循环渲染（v1.11.10） ----------
    #
    # Pillow 绘制 + PNG 编码是纯 CPU，一张 1400×1200 卡要几十到几百毫秒；多群推送
    # 时是逐群串行渲染，以前整段时间事件循环被独占（消息 / LLM / 心跳全被挡）。
    # 保持同步方法不动（WebUI 的同步 core 仍直接调用），只在 async 指令入口套一层
    # to_thread。前置条件：store.Store 的公开方法已用 RLock 串行化、card 的两个
    # 全局字体缓存已加锁，否则工作线程与主线程会抢同一条 sqlite 连接 / 缓存。

    async def _render_card_async(self, *args, **kwargs):
        return await asyncio.to_thread(self._try_render_card, *args, **kwargs)

    async def _utility_card_async(self, *args, **kwargs):
        return await asyncio.to_thread(self._try_utility_card, *args, **kwargs)

    # ---------- 萌绘底图联动（F23/D6/D11，契约见 PRD §7.6） ----------

    async def _llm_prompt_text(self, prompt: str, system_prompt: str,
                               lang: str, event: AstrMessageEvent | None,
                               max_len: int = 400) -> str:
        """调用当前 LLM 写一句生图提示词并校验语言，失败返回空串。"""
        try:
            umo = getattr(event, "unified_msg_origin", None) if event is not None else None
            provider = self.context.get_using_provider(umo)
            if provider is None:
                return ""
            resp = await asyncio.wait_for(
                provider.text_chat(prompt=prompt, system_prompt=system_prompt),
                timeout=20,
            )
            text = str(getattr(resp, "completion_text", "") or "").strip()
            if not text and getattr(resp, "result_chain", None) is not None:
                text = "".join(
                    str(getattr(s, "text", "") or "") for s in resp.result_chain.chain
                ).strip()
            text = text.strip('`" \n')[:max_len]
            if text and fortune.lang_matches(text, lang):
                return text
            if text:
                logger.warning(
                    f"[{PLUGIN_NAME}] 封面图提示词语言不符合配置（{lang}），回退本地模板"
                )
        except Exception:
            logger.error(
                f"[{PLUGIN_NAME}] 封面图提示词 LLM 生成失败，改用本地模板\n{traceback.format_exc()}"
            )
        return ""

    async def _bot_appearance_anchor(self, lang: str,
                                     event: AstrMessageEvent | None = None) -> str:
        """把配置的外貌锚点对齐到提示词语言（英文模式可手填英文锚点，或自动翻译并缓存）。

        翻译结果按「原文 + 目标语言」的 hash 落 kv_cache：
        * 同一份外貌每次出图用完全相同的英文标签，角色不会越画越跑偏；
        * 改了外貌原文即换新 key，自动重新转换，无需手动清缓存；
        * LLM 不可用/语言校验不过时回退原锚点并告警，不阻断出图。
        """
        raw = str(self._cfg("bot_appearance_prompt", "") or "").strip()
        if not raw:
            return bot_art.anchor_of("", lang)
        if lang == "en":
            override = str(self._cfg("bot_appearance_prompt_en", "") or "").strip()
            if override:
                return override[:600]
        if not bot_art.needs_translation(raw, lang):
            return raw[:600]
        key = bot_art.appearance_cache_key(raw, lang)
        try:
            cached = self._store.get_cache(key) if self._store is not None else ""
            if cached:
                return cached
        except Exception:
            cached = ""
        translated = await self._llm_prompt_text(
            bot_art.appearance_translate_prompt(raw, lang),
            bot_art.appearance_translate_system(lang),
            lang, event, max_len=600,
        )
        if not translated:
            logger.warning(
                f"[{PLUGIN_NAME}] 外貌锚点转写为 {lang} 失败，暂用原文（可在配置里手填对应语言的外貌）"
            )
            return raw[:600]
        translated = translated[:600]
        try:
            if self._store is not None:
                self._store.set_cache(key, translated)
        except Exception:
            logger.warning(f"[{PLUGIN_NAME}] 外貌锚点翻译缓存写入失败\n{traceback.format_exc()}")
        return translated

    async def _festival_text_phrase(self, event: AstrMessageEvent | None,
                                    egg: dict | None, seed: bytes):
        """节日画面短文字：按概率命中后优先让 LLM 原创一句，失败回落内置文字池。

        是否出现文字由 festival.diverse_text(seed, egg, chance, custom) 判定（确定性）；
        命中后把内置短语当风格参考交给 LLM 写一句新的（不照抄），LLM 不可用/语言
        不合规/返回空时直接用 diverse_text 的组合短句（内置池 + 多段组合，变化多）。
        """
        if not egg or not bool(self._cfg("festival_text_enabled", False)):
            return None
        chance = int(self._cfg("festival_text_chance", 35))
        custom = self._cfg("festival_text_custom", "")
        base = festival.diverse_text(seed, egg, chance, custom)
        if base is None:
            return None
        lang = str(self._cfg("draw_prompt_lang", "en"))
        line = await self._llm_prompt_text(
            festival.llm_text_prompt(egg, lang, custom),
            festival.llm_text_system(lang),
            lang, event, max_len=32,
        )
        if line:
            line = line.strip().replace("\n", " ")[:24]
            return {"zh": line, "en": line}
        return base

    async def _try_build_bot_prompt(self, scene: str, result: dict, seed: bytes,
                                    event: AstrMessageEvent | None = None,
                                    egg: dict | None = None,
                                    text_phrase: dict | None = None):
        """Bot 主题生图提示词：外貌锚点硬前置 + LLM 只扩展场景（失败走本地兜底）。"""
        lang = str(self._cfg("draw_prompt_lang", "en"))
        fmt = str(self._cfg("draw_prompt_format", "tags"))
        style = bot_art.resolve_style(self._cfg("bot_art_style", "auto"), scene)
        appearance = await self._bot_appearance_anchor(lang, event)
        hour = fortune.now_in(str(self._cfg("timezone", "Asia/Shanghai"))).hour
        brief = bot_art.scene_brief(scene, style, result, lang, fmt, seed, hour,
                                    egg=egg, text_phrase=text_phrase)
        expansion = await self._llm_prompt_text(
            brief,
            bot_art.bot_system_hint(lang, scene, style, text_allowed=bool(text_phrase)),
            lang, event,
        )
        if expansion:
            return bot_art.compose_bot_prompt(appearance, expansion, lang, fmt), brief
        return bot_art.local_bot_prompt(scene, style, appearance, result, lang, fmt,
                                        seed, hour, egg=egg, text_phrase=text_phrase), brief

    async def _try_build_image_prompt(self, result: dict, event: AstrMessageEvent | None = None,
                                      scene: str = "tarot", seed: bytes = b"",
                                      egg: dict | None = None,
                                      text_phrase: dict | None = None):
        """生图提示词：按场景分派 Bot 主题 / 旧塔罗牌面，LLM → 本地兜底（PRD §7.6-4）。"""
        if scene in bot_art.SCENES:
            return await self._try_build_bot_prompt(
                scene, result, seed or b"bot", event, egg=egg, text_phrase=text_phrase)
        lang = str(self._cfg("draw_prompt_lang", "en"))
        fmt = str(self._cfg("draw_prompt_format", "tags"))
        template = str(
            self._cfg("draw_llm_prompt", "") or fortune.builtin_draw_prompt(lang, fmt)
        )
        # v1.11.9：把今日牌的牌面意象与画面规则一起塞进 {facts}（自定义模板同样受益）。
        # 以前只给牌名与关键词，LLM 不知道倒吊人要倒挂，22 张牌画出来都是站着的少女。
        visual_lang = lang if bool(self._cfg("tarot_visual_in_prompt", True)) else ""
        prompt = template.replace(
            "{facts}", fortune.llm_facts(result, visual_lang=visual_lang)
        )
        text = await self._llm_prompt_text(
            prompt, fortune.draw_system_hint(lang), lang, event
        )
        if text:
            return text, template
        return fortune.local_draw_prompt(result, lang, fmt), template

    async def _try_draw_background(self, event: AstrMessageEvent, result: dict,
                                   uid: str, date: str, salt: str):
        """萌绘 comfyui_draw 出底图。返回 (bg_path|None, job|None)。

        契约（萌绘 docs/cross-plugin-draw-guide.md §3，萌绘 v7.7.58+）：
        get_llm_tool_manager().get_func("comfyui_draw") → handler(event, ...)；
        external=True 请萌绘「返回图片路径、由我方发图」（同时默认静默）；
        source 只填本插件标识（萌绘写日志 / 审计用，不再兼任行为开关）；
        seed/width/height 透传（D11：底图一人一天一张、尺寸与卡布一致）；
        超时/异常静默降级到幸运色默认底图，绝不阻塞出卡。

        历史：v1.10.11 及以前借的是伙伴插件的口令（萌绘侧常量
        SOURCE_COMPANION_PLUGIN，只在精确匹配时才返回路径）。本插件不属于那个
        插件，借名字会让萌绘日志里的「来源」张冠李戴；萌绘 v7.7.58 起新增
        external 显式开关，这里改为「自己的标识 + external=True」。
        """
        if not bool(self._cfg("draw_enabled", False)):
            return None, None
        # 场景种子与出图种子分开：同一签补出图/重绘时场景不变，但换签（nonce 变）会换场景。
        # v1.16.5：以前固定用 nonce=97（没带 reroll_count），换签两次场景与节日文字都
        # 一模一样，用户连抽两次会看到同一句「新年的第一颗糖」。now nonce=0 仍与旧口径
        # 完全一致（97+0=97），换签（nonce>0）才变化；同一签补出图/重绘 payload 不变故稳定。
        nonce = int(result.get("reroll_count") or 0)
        scene_seed = fortune.derive_seed(date, uid, salt, 97 + nonce)
        scene = bot_art.pick_scene(
            scene_seed,
            self._cfg("draw_bot_scene_types", bot_art.DEFAULT_SCENE_TYPES),
            self._cfg("draw_scene_mode", "bot"),
        )
        job = {
            "workflow": str(self._cfg("draw_workflow", "") or ""),
            "prompt_lang": str(self._cfg("draw_prompt_lang", "en")),
            "prompt_fmt": str(self._cfg("draw_prompt_format", "tags")),
            "image_prompt": "",
            "llm_prompt": "",
            "status": "error",
            "error": "",
            "duration_ms": 0,
            "image_path": "",
            "scene": scene,
            "card_md5": "",
            "image_md5": "",
            "group_id": "" if event.is_private_chat() else str(event.get_group_id() or ""),
            "sent_ts": int(time.time()),
        }
        try:
            manager = self.context.get_llm_tool_manager()
            tool = manager.get_func("comfyui_draw") if manager is not None else None
            handler = (getattr(tool, "handler", None) or tool) if tool is not None else None
        except Exception:
            handler = None
        if handler is None:
            # ⚠️ 状态值 skipped_no_anima 是历史落库枚举（draw_jobs 里已有旧记录），
            # 只把界面文案改成「萌绘未安装」，不要改这个值，否则新旧数据要双份映射
            job["status"] = "skipped_no_anima"
            logger.warning(
                f"[{PLUGIN_NAME}] 未获取到萌绘出图工具 comfyui_draw"
                "（萌绘未安装/未启用/加载失败/版本过旧？），跳过 AI 底图，仅用渐变底图"
            )
            return None, job

        # 节日 / 二十四节气彩蛋：只有 Bot 主题场景生效；是否出现文字按概率确定性
        # 判定（festival_text_chance，0 永不写、100 必写），命中后优先让 LLM 原创一句，
        # 失败回落内置文字池；同一签补出图/重绘种子不变，换签（nonce）会换。
        egg = festival.egg_for(date) if bool(self._cfg("festival_egg_enabled", True)) else None
        text_phrase = None
        try:
            if scene in bot_art.SCENES and egg:
                text_phrase = await self._festival_text_phrase(event, egg, scene_seed)
            else:
                egg = None
            image_prompt, llm_prompt = await self._try_build_image_prompt(
                result, event, scene=scene, seed=scene_seed, egg=egg, text_phrase=text_phrase
            )
        except Exception:
            # 提示词构建失败不能拖垮整张运势卡：记日志并回落本地兜底，再不行用纯外貌锚点
            logger.error(
                f"[{PLUGIN_NAME}] 生图提示词构建失败，改用本地兜底提示词\n"
                f"{traceback.format_exc()}"
            )
            fb_lang = str(self._cfg("draw_prompt_lang", "en"))
            try:
                image_prompt = bot_art.local_bot_prompt(
                    scene, bot_art.resolve_style(self._cfg("bot_art_style", "auto"), scene),
                    "", result, fb_lang, "tags", scene_seed,
                )
            except Exception:
                image_prompt = bot_art.anchor_of("", fb_lang)
            llm_prompt = "local-fallback"
        job["image_prompt"] = image_prompt
        job["llm_prompt"] = llm_prompt
        logger.info(
            f"[{PLUGIN_NAME}] 开始生图 uid={uid} date={date} scene={scene} "
            f"egg={egg.get('name') if egg else '-'} text={'yes' if text_phrase else 'no'} "
            f"prompt_len={len(image_prompt)}"
        )
        seed_int = int.from_bytes(
            fortune.derive_seed(date, uid, salt, 0)[:8], "big"
        ) % (2 ** 31)
        kwargs = dict(
            prompt=image_prompt,
            # 自己的标识（萌绘日志/审计用）+ 显式声明「路径给我、图我发」
            source="萌萌星语",
            external=True,
            seed=seed_int,
            # 严格透传配置的卡面宽高（含 Bot 主题各场景），不做 16 对齐或横竖改写
            width=int(self._cfg("card_width", 700)),
            height=int(self._cfg("card_height", 1200)),
        )
        if job["workflow"]:
            kwargs["workflow"] = job["workflow"]
        # v1.8.6：配置留空时用内置负向提示词兜底（排除男性角色），填写则整体覆盖；
        # v1.10.7：「启用负面提示词」关闭时完全不传（含内置兜底），全权交给用户工作流
        if bool(self._cfg("draw_negative_enabled", True)):
            builtin = (bot_art.negative_prompt_for(scene, with_text=bool(text_phrase))
                       if scene in bot_art.SCENES
                       else fortune.DEFAULT_DRAW_NEGATIVE)
            negative = str(self._cfg("draw_negative_prompt", "") or "") or builtin
            if negative:
                kwargs["negative_prompt"] = negative
        # 萌绘 v7.7.46+：静默生图（不发过程消息）与提示词透传（跳过其 LLM 处理/翻译）
        if bool(self._cfg("draw_silent", True)):
            kwargs["silent"] = True
        if bool(self._cfg("draw_raw_prompt", True)):
            kwargs["raw_prompt"] = True

        t0 = time.monotonic()
        try:
            raw = await asyncio.wait_for(
                handler(event, **kwargs),
                timeout=int(self._cfg("draw_timeout", 120)),
            )
            job["duration_ms"] = int((time.monotonic() - t0) * 1000)
            paths = fortune.parse_draw_response(raw)
            if paths and Path(paths[0]).exists():
                job["status"] = "ok"
                job["image_path"] = paths[0]
                job["image_md5"] = bot_art.md5_of_file(paths[0])
                logger.info(
                    f"[{PLUGIN_NAME}] 萌绘出图成功 uid={uid} date={date} "
                    f"scene={scene} 用时 {job['duration_ms']}ms 路径={paths[0]}"
                )
                return paths[0], job
            job["error"] = f"响应中无有效图片路径: {str(raw)[:200]}"
            # v1.10.23：出图失败要**打日志**。以前只写进 draw_jobs（控制台看得到），
            # 日志里一条都没有——用户来问「图怎么没了」时得先去翻控制台。
            logger.warning(
                f"[{PLUGIN_NAME}] 萌绘未返回图片路径，已回落幸运色底图：{job['error']}"
            )
            return None, job
        except asyncio.TimeoutError:
            job["duration_ms"] = int((time.monotonic() - t0) * 1000)
            job["status"] = "timeout"
            logger.warning(
                f"[{PLUGIN_NAME}] 萌绘出图超时（{job['duration_ms']}ms，"
                f"draw_timeout={int(self._cfg('draw_timeout', 120))}s，uid={uid} date={date} "
                f"scene={scene}），已回落幸运色底图"
            )
            return None, job
        except Exception as e:
            job["duration_ms"] = int((time.monotonic() - t0) * 1000)
            job["status"] = "error"
            job["error"] = f"{type(e).__name__}: {str(e)[:180]}"
            logger.warning(
                f"[{PLUGIN_NAME}] 萌绘出图异常，已回落幸运色底图：{job['error']}\n"
                f"{traceback.format_exc()}"
            )
            return None, job

    def _record_draw_job(self, uid: str, date: str, job: dict, card_path: str) -> None:
        """落库绘图任务，并补齐合成卡 md5 / 发送时刻，供「引用卡片取底图原图」反查。"""
        job["card_path"] = card_path or ""
        job["card_md5"] = bot_art.md5_of_file(card_path) if card_path else ""
        job["sent_ts"] = int(time.time())
        try:
            self._store.record_draw_job(uid, date, **job)
        except Exception:
            logger.error(f"[{PLUGIN_NAME}] draw_jobs 落库失败\n{traceback.format_exc()}")

    def _roll_daily(self, uid: str, date: str, salt: str, profile: dict,
                    nonce=None, streak=None) -> dict:
        """确定性掷出当日签（M7 重构）：生日特权 / 佩戴道具 / 彩蛋 / 首抽星尘。

        nonce 缺省时按档案中的当日种子序号自增（seed_date/seed_nonce 持久在
        profiles，不随签记录删除而丢失）——换签卡、调试重置后的重抽都会得到新签；
        streak 传值时沿用（补签/换签场景），缺省时按首签推进（当日幂等）。
        """
        if nonce is None:
            nonce = 0
            if str(profile.get("seed_date") or "") == date:
                nonce = int(profile.get("seed_nonce") or 0) + 1
        weights = self._grade_weights()
        birthday_today = str(profile.get("birthday") or "") == date[5:]
        if birthday_today:
            weights = {"大吉": 100}  # 生日特权（F14）
        wearing_amulet = self._store.has_ledger(uid, date, "use:amulet")
        if wearing_amulet:
            weights = fortune.amulet_weights(weights)
        lex = lexicon.load_lexicon()
        seed = fortune.derive_seed(date, uid, salt, nonce)
        result = fortune.roll_fortune(seed, lex, weights)
        result["date"] = date
        result["reroll_count"] = nonce
        # 今日牌（M8 / v1.11.11）：按配置在四档牌池里选——默认 mixed
        # = 78 张塔罗 + 36 张星语神谕卡；也可只抽塔罗 / 只抽神谕卡 / 仅大阿卡纳。
        # 两套牌形状一致，正逆位各自带关键词、解读与画面意象。
        result["tarot"] = fortune.tarot_of(
            seed, scope=str(self._cfg("tarot_deck_scope", "mixed"))
        )
        if streak is None:
            streak = self._store.bump_streak(uid, date, fortune.prev_date(date))
        result["streak"] = streak
        # 种子序号持久到档案：重置删记录后，下次抽签依然自动换种子
        self._store.upsert_profile(uid, seed_date=date, seed_nonce=nonce)
        if profile.get("constellation"):
            result["constellation"] = profile["constellation"]
        if birthday_today:
            result["birthday_today"] = True
        result["boosts"]["amulet"] = wearing_amulet
        if self._store.has_ledger(uid, date, "use:candle"):
            fortune.apply_candle(result)
        # 特殊日期彩蛋（F14），写进 payload 保证回放一致
        mmdd = date[5:]
        if mmdd == "04-01":
            result["grade_display"] = f"{result['grade']}（？）"
            if result["grade"] == "大吉":
                result["sign_text"] += "（真的是大吉，星星发誓——今天可是愚人节。）"
            else:
                result["sign_text"] += "（愚人节快乐，以上运势真假自辨。）"
        else:
            extras = []
            fest = lex.get("festivals") or {}
            if mmdd in fest:
                extras.append(fortune.pick_text(seed, "festival", fest[mmdd]))
            if datetime.strptime(date, "%Y-%m-%d").weekday() == 4:
                extras.append(fortune.pick_text(seed, "friday", lex["friday"]))
            if extras:
                result["sign_text"] = result["sign_text"] + "".join(extras)
        if nonce == 0 and self._economy_on():
            reward = fortune.stardust_reward(
                result["grade"], streak, int(self._cfg("draw_reward_base", 10))
            )
            # v1.11.12：周日双倍星尘日（固定星期天，可预期，不随机）
            if fortune.is_double_day(date):
                reward *= 2
                result["double_day"] = True
            self._store.add_ledger(uid, reward, "draw", date)
            result["stardust"] = reward
            result["stardust_total"] = self._store.get_balance(uid)
        return result

    def _economy_on(self) -> bool:
        return bool(self._cfg("economy_enabled", True))

    def _price_of(self, item_id: str) -> int:
        raw = self._cfg("item_prices", None)
        if isinstance(raw, dict) and raw.get(item_id) is not None:
            try:
                return max(0, int(raw[item_id]))
            except Exception:
                pass
        return DEFAULT_PRICES[item_id]

    # ---------- 星尘 2.0 辅助（v1.11.12） ----------

    def _task_reward(self) -> int:
        """每日任务奖励（配置写坏也不炸，最低 0）。"""
        try:
            return max(0, int(self._cfg("task_reward", 8)))
        except (TypeError, ValueError):
            return 8

    def _award_task(self, uid: str, date: str, reason: str) -> int:
        """每日任务完成即发奖，**静默**（不额外发消息，避免污染原指令的输出形态）。

        复用护身符那套 `has_ledger(uid, date, reason)` 幂等闸：同一天同一任务
        只会有一条正向流水，Indices 里已有 (user_id, ref_date, reason) 索引。
        """
        if not uid or self._store is None or not self._economy_on():
            return 0
        try:
            if self._store.has_ledger(uid, date, reason):
                return 0
            reward = self._task_reward()
            if reward <= 0:
                return 0
            self._store.add_ledger(uid, reward, reason, date)
            return reward
        except Exception:
            logger.warning(
                f"[{PLUGIN_NAME}] 每日任务发奖失败（{reason}）\n{traceback.format_exc()}"
            )
            return 0

    # ---------- 好感度联动（v1.12.0） ----------

    def _affinity_api(self):
        """取好感度中枢契约（affinity.v1）。

        中枢未安装 / 未启用 / 版本不匹配 / 旧版本没有 gift_to_user、best_tier
        方法时一律返回 None，调用方安全降级（送礼拒绝、档位不加成），绝不炸主流程。
        """
        try:
            star = self.context.get_registered_star(AFFINITY_PLUGIN)
            if star is None or not getattr(star, "activated", False):
                return None
            api = getattr(star.star_cls, "api", None)
            if api is None or str(getattr(api, "API_VERSION", "") or "") != AFFINITY_API_VERSION:
                return None
            if not hasattr(api, "gift_to_user") or not hasattr(api, "best_tier"):
                return None  # 旧版中枢：契约里有 v1 但没有这两个方法
            return api
        except Exception:
            return None

    def _gift_def(self, gift_id: str) -> tuple[str, int, int]:
        """(名称, 价格, 好感度)；价格可被 gift_prices 配置覆盖。"""
        name, price, delta = GIFT_DEFS[gift_id]
        raw = self._cfg("gift_prices", None)
        if isinstance(raw, dict) and raw.get(gift_id) is not None:
            try:
                price = max(0, int(raw[gift_id]))
            except (TypeError, ValueError):
                pass
        return name, price, delta

    def _gift_daily_limit(self) -> int:
        try:
            return max(0, int(self._cfg("gift_daily_limit", 2)))
        except (TypeError, ValueError):
            return 2

    def _gift_used_today(self, uid: str, date: str) -> int:
        """今日已送次数（扣款流水 send:<id> 计数；退款与礼盒返利流水不计入）。"""
        return self._store.day_reason_count(uid, date, "send:")

    async def _affinity_gain_estimate(self, result: dict, uid: str = "") -> float | None:
        """抽签将折算进好感度档案的**预计**分值（卡面/文本展示用）。

        口径对齐的关键：系数经契约 ``sync_info`` 从中枢**实时读取**——唯一来源
        仍是中枢的 ``stardust_sync.scale`` 配置，星语只显示不存储，两边数字天然
        同源，不存在各配一份的漂移。中枢未装 / 同步关闭 / 旧版无 sync_info →
        返回 None（卡上就不画这一行）。显示值是「预计」：实际落库以中枢同步时刻
        的配置为准，幂等键保证当天只落一次；权威数字永远在 /好感度。

        v1.12.5：折算基数从「本次抽签新发的星尘」放宽为「当日抽签流水合计
        （reason='draw' 正项）」——中枢同步读的就是这份合计，两者口径完全一致；
        调试重置/换签卡后的重抽不发新星尘（种子序号 ≥1），也能如实显示折算值，
        不再出现「卡面好感度行凭空消失」。
        """
        api = self._affinity_api()
        if api is None:
            return None
        info_fn = getattr(api, "sync_info", None)
        if info_fn is None:
            return None  # 旧版中枢：没有这个契约方法
        try:
            info = await info_fn()
        except Exception:
            return None
        if not isinstance(info, dict) or info.get("status") != "ok" or not info.get("enabled"):
            return None
        stardust = result.get("stardust")
        if not stardust and uid and self._store is not None:
            try:
                stardust = self._store.day_stardust_reasons(
                    uid, str(result.get("date") or ""), reasons=("draw",))
            except Exception:
                stardust = 0
        if not stardust:
            return None
        try:
            scale = float(info.get("scale") or 0.0)
        except (TypeError, ValueError):
            return None
        if scale <= 0:
            return None
        gain = round(float(stardust) * scale, 1)
        return gain if gain > 0 else None

    async def _award_tier(self, uid: str, date: str) -> int:
        """好感度档位星尘加成（每日首签发一次，has_ledger 幂等闸）。

        中枢不可用 / 没有记录 / 陌生档 → 0，静默；最高分跨角色取（best_tier）。
        """
        if not uid or self._store is None or not self._economy_on():
            return 0
        if not bool(self._cfg("tier_bonus_enabled", True)):
            return 0
        try:
            if self._store.has_ledger(uid, date, "tier"):
                return 0
            api = self._affinity_api()
            if api is None:
                return 0
            info = await api.best_tier(uid)
            if not isinstance(info, dict) or info.get("status") != "ok":
                return 0
            bonus = int(TIER_BONUS.get(str(info.get("stage") or ""), 0))
            if bonus <= 0:
                return 0
            self._store.add_ledger(uid, bonus, "tier", date)
            return bonus
        except Exception:
            logger.warning(f"[{PLUGIN_NAME}] 好感度档位加成失败\n{traceback.format_exc()}")
            return 0

    def _today_special(self, date: str) -> str:
        """今日半价的玩法 key（按日期+盐值派生，同一天所有人一致）。"""
        return fortune.daily_special(
            date, str(self._cfg("salt", "moe-star-whisper")), FUN_DEFS.keys()
        )

    def _fun_price(self, fun_id: str, date: str = "") -> int:
        """服务型玩法售价：可被 fun_prices 配置覆盖；命中今日特价则半价。"""
        price = DEFAULT_FUN_PRICES.get(fun_id, 0)
        raw = self._cfg("fun_prices", None)
        if isinstance(raw, dict) and raw.get(fun_id) is not None:
            try:
                price = max(0, int(raw[fun_id]))
            except (TypeError, ValueError):
                pass
        if date and self._today_special(date) == fun_id:
            price = max(1, price // 2)
        return price

    def _wallet_extras(self, uid: str, date: str) -> list[str]:
        """钱包卡下方的等级 / 任务 / 成就进度（让余额不只是个数字）。"""
        if self._store is None:
            return []
        try:
            stats = self._store.economy_stats(uid)
            lv = fortune.stardust_level(stats["total_earned"])
            ach = fortune.achievements(stats)
            progress = self._store.task_progress(uid, date, [r for r, _ in TASK_DEFS])
            lines = [
                f"Lv.{lv['level']} {lv['title']} · 累计获得 {stats['total_earned']}"
                + (f" · 距下一级 {lv['to_next']}" if lv["next"] else " · 已达最高等级"),
                f"今日任务 {sum(progress.values())}/{len(TASK_DEFS)}"
                f" · 成就徽章 {sum(1 for a in ach if a['done'])}/{len(ach)}",
            ]
            if fortune.is_double_day(date):
                lines.append("✨ 今天是周日双倍星尘日")
            return lines
        except Exception:
            logger.warning(
                f"[{PLUGIN_NAME}] 钱包卡成长信息读取失败\n{traceback.format_exc()}"
            )
            return []

    def _shop_extras(self, uid: str, date: str) -> list[str]:
        """商店卡下方：今日特价 + 3 个服务型玩法入口与价格。"""
        special = self._today_special(date)
        lines = [
            f"今日特价：{FUN_DEFS[special][0]} {self._fun_price(special, date)} 星尘（半价）",
        ]
        lines += [
            f"· /星语玩 {v[0]} {self._fun_price(k, date)}★"
            for k, v in FUN_DEFS.items()
        ]
        gifts = " · ".join(
            f"{self._gift_def(g)[0]} {self._gift_def(g)[1]}★" for g in GIFT_DEFS
        )
        lines.append(f"心意好礼：/星语送礼 {gifts}（加好感度，每日限 3 次）")
        lines.append(
            f"每项每天限一次 · 当前余额 {self._store.get_balance(uid) if self._store else 0}"
        )
        return lines

    async def _try_llm_sign(self, result: dict, event: AstrMessageEvent | None = None) -> None:
        """LLM 星语（F16，可选增强默认关）：当日首次抽签改写签文；失败静默回退本地模板。

        event 缺省（WebUI 触发）时用全局默认提供商。
        """
        try:
            if not bool(self._cfg("llm_enabled", False)):
                result["llm_note"] = "LLM 星语未开启"
                return
            umo = getattr(event, "unified_msg_origin", None) if event is not None else None
            provider = self.context.get_using_provider(umo)
            if provider is None:
                result["llm_note"] = "当前会话未绑定可用 LLM（提供商为空）"
                return
            persona = str(
                self._cfg("llm_prompt_persona", "") or fortune.DEFAULT_LLM_PERSONA
            )
            prompt = (
                "今日运势事实清单（仅供你判断运势走向；吉凶、四件套、宜忌等"
                "已展示在卡面上，签文里不要复述）：\n" + fortune.llm_facts(result)
                + "\n请据此写今日签文。"
            )
            resp = await asyncio.wait_for(
                provider.text_chat(prompt=prompt, system_prompt=persona),
                timeout=20,
            )
            text = str(getattr(resp, "completion_text", "") or "").strip()
            if not text and getattr(resp, "result_chain", None) is not None:
                parts = []
                for seg in resp.result_chain.chain:
                    t = getattr(seg, "text", None)
                    if t:
                        parts.append(str(t))
                text = "".join(parts).strip()
            if not text:
                result["llm_note"] = "LLM 返回为空"
                return
            result["sign_text"] = text[:160]
            result["llm_used"] = True
        except asyncio.TimeoutError:
            result["llm_note"] = "LLM 星语超时（20s），已用内置签文"
            logger.warning(f"[{PLUGIN_NAME}] LLM 星语超时，回退本地签文")
        except Exception as e:
            result["llm_note"] = f"LLM 星语失败：{str(e)[:100]}"
            logger.error(
                f"[{PLUGIN_NAME}] LLM 星语失败，回退本地签文\n{traceback.format_exc()}"
            )

    # ---------- 每日群推送（F17，插件自管定时循环，PRD §7.5） ----------

    # 每群每天最多尝试发送次数；达到后放弃到明天（v1.11.5，防失败死循环刷事件）
    _PUSH_MAX_TRIES = 3
    # 有群没推成功时的重试间隔（秒）：平台掉线恢复后当天能自愈
    _PUSH_RETRY_WAIT = 1800

    def _log_push(self, kind: str, message: str = "", **fields) -> None:
        """记录一条推送事件：**落库持久化**（v1.11.1），WebUI「每日推送」面板读取。

        事件存进插件库的 push_log 表（环形保留最近 500 条，重启不丢——v1.10.26 的
        纯内存方案被用户否了，重启后查不到"昨天到底推没推"）。附加字段序列化成
        detail JSON（gid/targets/platform/error 等），读取方再解回来。
        库不可用（初始化前/写入失败/热更过渡期旧 Store 实例没有该方法）时回落
        内存缓冲兜底，宁可少留也不丢事件。任何失败都静默——留痕绝不弄挂推送本身。
        """
        try:
            ts = fortune.now_in(
                str(self._cfg("timezone", "Asia/Shanghai"))
            ).strftime("%m-%d %H:%M:%S")
        except Exception:
            ts = datetime.now().strftime("%m-%d %H:%M:%S")
        if self._store is not None:
            try:
                self._store.record_push_event(
                    str(kind), str(message or ""),
                    json.dumps(fields, ensure_ascii=False) if fields else "", ts=ts,
                )
                return
            except Exception:
                pass
        try:  # 内存兜底（仅库不可用时；正常路径事件全在 push_log 表）
            entry = {"ts": ts, "kind": str(kind), "message": str(message or "")}
            entry.update({k: v for k, v in fields.items() if v is not None})
            self._push_log.append(entry)
        except Exception:
            pass

    def _start_push_loop(self):
        self._log_push("init", "推送循环已启动（开关/时刻/目标群见下方实时状态）")
        self._push_task = asyncio.create_task(self._push_loop())

    def _push_target_dt(self):
        """今天（按配置时区）的推送时刻；配置非法时回落 08:00。

        与 `_next_push_delay` 的分工：这个返回「今天的那个时刻」本身（不含
        顺延逻辑），循环拿它做到点判断；`_next_push_delay` 只给 WebUI 面板
        展示「距下次还有多久」。
        """
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        now = fortune.now_in(tz_name)
        raw = str(self._cfg("daily_push_time", "08:00") or "08:00")
        try:
            hh, mm = raw.split(":")[:2]
            hour, minute = int(hh), int(mm)
            return now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        except Exception:
            # 时刻写错（如 "99:00"）时不能抛——旧实现在 replace 里抛 ValueError，
            # 循环只能捕获后每 300 秒重试一次，永远推不了（v1.11.3）
            logger.warning(
                f"[{PLUGIN_NAME}] 推送时刻配置无法解析：{raw!r}，本次按 08:00 处理"
            )
            return now.replace(hour=8, minute=0, second=0, microsecond=0)

    def _next_push_delay(self) -> float:
        """距下次推送时刻的秒数（时刻已过则顺延到明天）——WebUI 面板展示用。"""
        now = fortune.now_in(str(self._cfg("timezone", "Asia/Shanghai")))
        target = self._push_target_dt()
        if target <= now:
            target += timedelta(days=1)
        return (target - now).total_seconds()

    async def _push_loop(self):
        """每日推送定时循环。

        **v1.11.3 修复「永不到点」死代码**（推送从上线起一次都没真正触发过）：
        旧逻辑先取 `_next_push_delay()`、**返回正值就睡**——该函数在
        目标时刻已过时会把目标顺延到明天、返回值恒为正，于是循环睡到点
        那一刻醒来时，目标又被推成明天，`_do_daily_push` 永远执行不到，
        表现就是「推送从来没发生过」（事件留痕里只有 init，没有 cycle/ok）。

        v1.11.3：每轮现场算「今天的目标时刻」`target`，`now >= target` 即触发。

        **v1.11.5 去掉「一天只试一次」的内存闸**（用户报「到点没推、也没记录」）：
        v1.11.3 用一个内存变量记「今天试过了」——只要当天**尝试过一次**，
        之后整天不再推（哪怕那次全失败、哪怕改了推送时刻或修了平台问题），
        而且不产生任何事件，表现就是「到点没推、日志里也没记录」。
        现在改为**按群+日期去重 + 失败自动重试**：`_do_daily_push()` 只推
        「今天还没成功过的群」，返回「是否还有群待重试」；有待重试就等
        `_PUSH_RETRY_WAIT` 再来一轮（每群每天最多 `_PUSH_MAX_TRIES` 次），
        全部到位才睡到明天。核对「今天到底推没推」始终以 push_history 留档表
        为准（重启也不丢，也不会因为重启而重发已成功的群）。
        """
        while True:
            try:
                if not bool(self._cfg("daily_push_enabled", False)):
                    self._push_tries.clear()
                    await asyncio.sleep(60)
                    continue
                now = fortune.now_in(str(self._cfg("timezone", "Asia/Shanghai")))
                target = self._push_target_dt()
                if now >= target:
                    pending = await self._do_daily_push()
                    if pending:
                        # 还有群没推成功（平台掉线等）：下一轮只补这些群
                        await asyncio.sleep(min(self._PUSH_RETRY_WAIT, 1800))
                    else:
                        # 今天全部到位：睡到明天的目标时刻（分片睡，改配置能及时生效）
                        wait = (target + timedelta(days=1) - now).total_seconds()
                        await asyncio.sleep(min(max(wait, 1.0), 1800))
                    continue
                wait = (target - now).total_seconds()
                await asyncio.sleep(min(max(wait, 1.0), 1800))
            except asyncio.CancelledError:
                raise
            except Exception:
                self._log_push(
                    "loop_error", "推送循环异常（300 秒后自动重试）",
                    error=traceback.format_exc()[-400:],
                )
                logger.error(f"[{PLUGIN_NAME}] 推送循环异常\n{traceback.format_exc()}")
                await asyncio.sleep(300)

    def _push_board_line(self, gid: str, prev: str, rows=None) -> str:
        """昨日本群抽签摘要（每日推送的「本群数据」块）。

        推送跑在定时循环里、没有聊天事件，拿不到群成员列表，所以只能用
        `list_group_day` 的「本群抽签」口径（= 昨天首签就在本群的记录）——这是
        没有事件时的最优口径，卡片上也只写「昨日本群 N 人抽签」，不含糊其辞。
        查询失败只记日志并返回空串：推送少一行，不能整条不发。
        """
        if self._store is None:
            return ""
        if rows is None:  # v1.11.10：调用方可传入已取回的 rows，避免同一张表查两次
            try:
                rows = self._store.list_group_day(gid, prev, limit=200)
            except Exception:
                logger.warning(
                    f"[{PLUGIN_NAME}] 推送取昨日榜单失败（{gid}），本群跳过数据行\n{traceback.format_exc()}"
                )
                return ""
        if not rows:
            return "昨日本群还没有人抽签，今天来当第一个吧"
        top = rows[0]
        # v1.11.7：昵称清洗（零宽字符造空白名 / 控制符打乱卡面 / 空昵称）——
        # 清洗只此一处，卡片与纯文本两条路都拿到干净的名字
        nick = _clean_nickname(top.get("nickname"), "旅人")
        return (f"昨日本群 {len(rows)} 人抽签 · 最吉：{nick}"
                f"（{str(top.get('grade') or '？')} {int(top.get('score') or 0)}）")

    def _push_public(self, gid: str = "") -> dict:
        """每日推送与 `/星语星象` 共用的内容（v1.10.16 抽出，v1.10.22 起按群分两份种子）。

        两组内容的性质不一样，所以**用两个种子**：

        - **客观历法**（日期/星期/月相/农历/节气/节日）——同一天人人都一样，不看群：
          由 `seed_day` 派生。月相尤其不能按群变：两个群看到不同「月相」就露馅了
          （天上就一个月亮）；
        - **本群的运势黄历**（今日宜忌、幸运色/数字/方位，以及卡片主色）——本来就是这个
          「群」当天的一份，由 `seed_gid`（`daily-push:<群号>`）派生：**每个群各不相同**，
          卡面配色也跟着不同，一眼能看出不是同一张图糊过来的。

        不传 `gid`（私聊预览、或调用方没有群）时两组都用 `seed_day`，与旧版逐字一致。
        词库池异常（自定义词库缺 yi/ji/directions）时降级成只有月相的旧卡片。
        """
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        salt = str(self._cfg("salt", "moe-star-whisper"))
        lex = lexicon.load_lexicon()

        # v1.11.10：客观历法（月相/农历/节气/节日/星期）与群无关，一天只算一次。
        # 以前每群都调一次 _push_public → load_lexicon + lunar.describe + now_in，
        # N 个群白算 N 遍；缓存键含日期与盐值，跨天/改盐自动失效，只留一份。
        base_key = (today, salt)
        base = self._push_base_cache.get(base_key)
        if base is None:
            seed_day = fortune.derive_seed(today, "daily-push", salt)
            fest = (lex.get("festivals") or {}).get(today[5:])
            phase = fortune.pick_text(seed_day, "push_phase", lex["phases"])
            # v1.10.17：历法块——农历（含干支生肖）、节气、节日（公历 + 农历都要查）。
            # lunar.describe 超范围/解析失败返回 {}，整块降级成「不画这几行」。
            almanac = lunar.describe(today)
            _lunar_line = ""
            if almanac.get("lunar_text"):
                _lunar_line = f"{almanac['lunar_text']} · {almanac.get('ganzhi_text', '')}".strip(" ·")
            fest_lines = []
            if fest:
                # 节日/节气是客观历法 → 走 seed_day：同一天各群文案一致
                fest_lines.append(fortune.pick_text(seed_day, "push_fest", fest))
            lunar_fest = (lex.get("lunar_festivals") or {}).get(almanac.get("lunar_key") or "")
            if lunar_fest:
                fest_lines.append(fortune.pick_text(seed_day, "push_lunar_fest", lunar_fest))
            # 公历与农历节日可能撞同一天（国庆撞中秋），两个都发，用全角空格隔开
            _fest_line = "　".join(t for t in fest_lines if t)
            jieqi = str(almanac.get("jieqi") or "")
            _jieqi_line = ""
            if jieqi:
                copy = (lex.get("jieqi") or {}).get(jieqi) or []
                note = fortune.pick_text(seed_day, f"push_jieqi:{jieqi}", copy) if copy else ""
                _jieqi_line = f"{jieqi}——{note}" if note else jieqi
            base = {
                "seed_day": seed_day,
                "prev": fortune.prev_date(today),
                "weekday_name": "星期" + "一二三四五六日"[fortune.now_in(tz_name).weekday()],
                "phase": phase,
                "fest_line": _fest_line,
                "lunar_line": _lunar_line,
                "jieqi_line": _jieqi_line,
            }
            self._push_base_cache.clear()
            self._push_base_cache[base_key] = base

        # 以下才是按群的部分：宜忌 / 幸运 / 主色（每群各不相同）
        seed_day = base["seed_day"]
        seed = (fortune.derive_seed(today, f"daily-push:{gid}", salt)
                if str(gid or "").strip() else seed_day)
        accent = fortune.pick_text(seed, "push_color", lex["lucky_colors"])
        yiji = lucky = None
        try:
            yiji = {
                "yi": fortune.pick_two(seed, "push_yi", lex["yi"]),
                "ji": fortune.pick_two(seed, "push_ji", lex["ji"]),
            }
            lucky = {
                "color": accent,
                "number": fortune.pick_number(seed, "push_number"),
                "dir": fortune.pick_text(seed, "push_dir", lex["directions"]),
            }
        except Exception:
            logger.warning(
                f"[{PLUGIN_NAME}] 推送黄历块生成失败，本次只发月相\n{traceback.format_exc()}"
            )
        return {
            "today": today,
            "prev": base["prev"],
            "weekday_name": base["weekday_name"],
            "phase": base["phase"],
            "accent": accent,
            "fest_line": base["fest_line"],
            "lunar_line": base["lunar_line"],
            "jieqi_line": base["jieqi_line"],
            "yiji": yiji,
            "lucky": lucky,
        }

    @staticmethod
    def _push_caption(public: dict) -> str:
        """推送/星象指令的文字部分：标题两行 + 节日 + 指令引导。

        内容都在卡上，文字只保留标题，避免同一条消息里说两遍（卡渲染失败时才由
        `_push_text_fallback` 把内容补回来）。
        """
        text = (
            "🌙 萌萌星语 · 今日星象\n"
            f"{public['today']} {public['weekday_name']} ｜ "
            f"月相：{public['phase'].get('name', '？')}——{public['phase'].get('text', '')}"
        )
        if public["fest_line"]:
            text += f"\n{public['fest_line']}"
        return f"{text}\n{PUSH_HINT}"

    @staticmethod
    def _push_text_fallback(public: dict, board_line: str) -> str:
        """卡渲染失败时补进文字的内容（信息不丢，只是不好看）。

        节日已在 `_push_caption` 的文字里，这里只补卡上独有的那几行。
        """
        extra = ""
        for label, text in (("农历", public.get("lunar_line")),
                            ("节气", public.get("jieqi_line"))):
            if text:
                extra += f"\n{label}：{text}"
        yiji, lucky = public.get("yiji"), public.get("lucky")
        if board_line:
            extra += f"\n{board_line}"
        if yiji:
            extra += "\n宜：" + "、".join(yiji["yi"]) + " ｜ 忌：" + "、".join(yiji["ji"])
        if lucky:
            extra += (f"\n今日幸运：{(lucky.get('color') or {}).get('name')}"
                      f" · 数字 {lucky.get('number')} · 方位 {lucky.get('dir')}")
        return extra

    def _push_card(self, public: dict, board_line: str, file_key: str,
                   board_avatar: bytes | None = None) -> str | None:
        """渲染「今日星象」卡（推送与指令共用）；失败返回 None，由调用方回落文字。

        `file_key` 必须区分群（推送传群号）：图片是异步上传的，多群共用一个文件名
        会互相覆盖，把 A 群的卡发给 B 群。
        `board_avatar`（v1.11.8）是「昨日本群最吉那位」的头像 bytes；为 None 时
        卡面画首字占位圆（版式不塌）。
        """
        if render_push_card is None:
            return None
        try:
            data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
            return render_push_card(
                public["today"], public["weekday_name"], public["phase"],
                public["fest_line"],
                accent_hex=public["accent"].get("hex", "#F6C6D3"),
                cards_root=data_dir / "push",
                font_path=self._card_font_path(data_dir),
                extra_font_dirs=self._font_dirs(data_dir),
                signer=str(self._cfg("fortune_signer", "星语者")),
                yiji=public["yiji"], lucky=public["lucky"],
                board_line=board_line, board_avatar=board_avatar,
                hint=PUSH_HINT, file_key=file_key,
                lunar_line=public.get("lunar_line", ""),
                jieqi_line=public.get("jieqi_line", ""),
            )
        except Exception:
            logger.error(
                f"[{PLUGIN_NAME}] 推送卡渲染失败（{file_key}），回退纯文本\n{traceback.format_exc()}"
            )
            return None

    async def _push_board_avatar(self, gid: str, prev: str, rows=None):
        """本群数据块的「最吉」头像（v1.11.8）；取不到返回 None（卡面画首字占位圆）。

        走主插件统一的头像缓存下载（`_fetch_avatar_bytes`，10 分钟 TTL）——推送与
        星语榜用同一个接口，不会两套逻辑。任何一步失败都静默返回 None。
        """
        if rows is None:  # v1.11.10：复用 _push_board_line 已取回的 rows
            if self._store is None:
                return None
            try:
                rows = self._store.list_group_day(gid, prev, limit=1)
            except Exception:
                return None
        if not rows:
            return None
        uid = str(rows[0].get("user_id") or "").strip()
        if not uid:
            return None
        try:
            return await self._fetch_avatar_bytes(uid)
        except Exception:
            return None

    async def _push_message(self, public: dict, board_line: str, file_key: str,
                            with_card: bool = True, board_avatar: bytes | None = None):
        """(文字, 卡路径|None)：卡在就发卡（文字只留标题 + 引导），卡没了把内容补进文字。

        `with_card=False`（v1.10.19，「出签方式 = 仅文字」）连渲染都跳过，直接走文字，
        省一次绘图；此时文字会自动带上本群数据/宜忌/幸运/农历/节气（内容不丢）。
        """
        # v1.11.10：渲染（Pillow + PNG 编码）离事件循环，文字组装很轻留在原地
        card = (await asyncio.to_thread(self._push_card, public, board_line, file_key,
                                       board_avatar=board_avatar)
                if with_card else None)
        caption = self._push_caption(public)
        if card is None:
            caption += self._push_text_fallback(public, board_line)
        return caption, card

    async def _do_daily_push(self) -> bool:
        """向「今天还没成功推送」的群推一轮；返回「是否还有群待重试」。

        v1.11.5 起按**群+日期**去重（`pushed_group_ids`）+ 失败自动重试：某个群
        没推成功（平台掉线、发送异常）时，下一轮只补它，已成功的群绝不重发；
        每群每天最多试 `_PUSH_MAX_TRIES` 次（防死循环刷事件），用尽即放弃到明天。
        """
        if self._store is None:
            return False
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        # v1.10.19：推送也跟随「出签方式」——「仅文字」不发卡、「萌系图卡」只发卡（不带那段标题文字）
        mode = str(self._cfg("output_mode", "图卡"))
        want_card = mode != "纯文本"
        disabled = self._disabled_groups()
        targets = [g for g in self._store.list_active_group_ids(7) if g[0] not in disabled]
        if not targets:
            # v1.10.26：目标为空从「静默跳过」改为留痕——推送没发生也要能看到为什么。
            # v1.11.5：只在当天首次留痕（循环每 30 分钟还会再进来，不能刷屏）
            if self._push_empty_noted != today:
                self._push_empty_noted = today
                self._log_push(
                    "empty",
                    "近 7 天有抽签记录且未停用的群为 0，本次无推送目标"
                    "（推送只发给近 7 天有人抽过签的群）",
                )
            return False
        try:
            done = set(self._store.pushed_group_ids(today))
        except Exception:
            # v1.11.10：查询失败绝不能当成「一个群都没推过」——那等于向所有群
            # 重发一轮。留档表是「今天推没推」的唯一依据，读不到就放弃本轮，
            # 等下一轮重试（最多 _PUSH_MAX_TRIES 次），绝不 fail-open。
            self._log_push(
                "error", "读取今日推送留档失败，本轮放弃推送（下一轮重试）",
                error=traceback.format_exc()[-400:],
            )
            logger.warning(
                f"[{PLUGIN_NAME}] pushed_group_ids 失败，本轮不推送\n{traceback.format_exc()}"
            )
            return False
        if len(self._push_tries) > _CACHE_MAX:  # 键含日期，跨天自然失效
            self._push_tries.clear()
        pending = []
        for gid, platform in targets:
            if gid in done:
                continue  # 今天这个群已推成功过：绝不重发
            if self._push_tries.get(f"{today}:{gid}", 0) >= self._PUSH_MAX_TRIES:
                continue  # 今天的尝试次数用尽，明天再说
            pending.append((gid, platform))
        if not pending:
            return False
        self._log_push(
            "cycle",
            f"开始推送（本轮 {len(pending)} 个群；今天已成功 {len(done)} 个）",
            targets=[g for g, _p in pending],
        )
        for gid, platform in pending:
            key = f"{today}:{gid}"
            self._push_tries[key] = self._push_tries.get(key, 0) + 1
            tries = self._push_tries[key]
            if not platform:
                # v1.10.26：缺平台信息从静默 continue 改为留痕
                # v1.11.5：这种群永远发不了，直接标记放弃、不参与重试
                self._push_tries[key] = self._PUSH_MAX_TRIES
                self._log_push(
                    "skip", f"群 {gid} 的记录里没有平台信息，无法定位会话，已跳过", gid=gid,
                )
                continue  # 没有平台信息无法定位会话
            # v1.11.4：旧记录存的是适配器类型名，发送前解析成平台实例 id
            #（send_message 只认 meta().id；解析不出的保持原值，让下面如实记录）
            platform = self._resolve_platform_id(platform)
            # v1.10.22：内容按群生成（宜忌/幸运/主色每群不同），所以放在循环里
            public = self._push_public(gid)
            # v1.11.10：昨日榜单只查一次，数据行与头像共用同一份 rows（以前同一个
            # (gid, prev) 查了两遍，limit=200 与 limit=1 各一次）
            try:
                board_rows = self._store.list_group_day(gid, public["prev"], limit=200)
            except Exception:
                board_rows = None  # 让两个方法各自走原有容错路径
            board_line = self._push_board_line(gid, public["prev"], board_rows)  # 本群数据：各群不同
            # v1.11.8：本群数据块带头像（昨天最吉那位；取不到图时卡面画首字占位圆）
            board_avatar = await self._push_board_avatar(gid, public["prev"], board_rows)
            caption, card = await self._push_message(
                public, board_line, gid, with_card=want_card, board_avatar=board_avatar)
            session = f"{platform}:GroupMessage:{gid}"
            chain = MessageChain(chain=[])
            if mode != "图卡" or card is None:
                # 卡发不出去（或用户选了要文字）时才带那段标题文字，否则「只发图」更干净
                chain.chain.append(Plain(caption))
            if card:
                chain.chain.append(Image.fromFileSystem(card))
            try:
                ok = await StarTools.send_message(session, chain)
                if ok:
                    self._log_push(
                        "ok", f"群 {gid}：已发送",
                        gid=gid, platform=platform, with_card=bool(card),
                    )
                    logger.info(f"[{PLUGIN_NAME}] 推送 {gid}: ok")
                    # v1.11.2：推送成功即按（群, 日期）**永久留档**——WebUI「推送记录」可查。
                    # 它同时是「今天这个群推过没有」的唯一依据（重启也不会重发已成功的群）。
                    # 只记每日推送，/星语星象（手动指令）不留档；卡文件 push_<日期>_<群号>.png
                    # 天然按群按日不覆盖，card_path 长期有效。
                    try:
                        self._store.record_push_history(
                            gid, public["today"],
                            fortune.now_in(tz_name).strftime("%Y-%m-%d %H:%M:%S"),
                            caption=caption, card_path=card or "",
                        )
                    except Exception:
                        # v1.11.10：消息已经发出去了，但去重依据没落库。旧代码这里只打
                        # 日志、却已把重试计数清掉，下一轮会把该群重新算成「没推过」→
                        # 当天重推最多 3 次。现在直接置满次数并计入 done，本轮起不再发。
                        logger.warning(
                            f"[{PLUGIN_NAME}] 推送留档失败（{gid}），本群今日不再重发"
                            f"\n{traceback.format_exc()}"
                        )
                        self._push_tries[key] = self._PUSH_MAX_TRIES
                        done.add(gid)
                        continue
                    self._push_tries.pop(key, None)  # 留档也成功：清掉本群今日的重试计数
                    done.add(gid)
                else:
                    self._log_push(
                        "no_platform",
                        f"群 {gid}：发送失败：未匹配到平台适配器"
                        f"（第 {tries}/{self._PUSH_MAX_TRIES} 次，稍后自动重试）",
                        gid=gid, platform=platform,
                    )
                    logger.warning(
                        f"[{PLUGIN_NAME}] 推送 {gid}: no platform matched"
                        f"（第 {tries}/{self._PUSH_MAX_TRIES} 次）"
                    )
            except Exception:
                self._log_push(
                    "error",
                    f"群 {gid}：发送异常（第 {tries}/{self._PUSH_MAX_TRIES} 次，稍后自动重试）",
                    gid=gid, error=traceback.format_exc()[-400:],
                )
                logger.error(f"[{PLUGIN_NAME}] 推送 {gid} 失败\n{traceback.format_exc()}")
        # 本轮结束：还有没有「今天没成功 + 次数没用尽」的群？（决定循环是重试还是等明天）
        # v1.11.10：done 是本轮内存集合（发送成功即 add），不再重复查一次库。
        left = [
            g for g, _p in targets
            if g not in done
            and self._push_tries.get(f"{today}:{g}", 0) < self._PUSH_MAX_TRIES
        ]
        if left:
            self._log_push(
                "retry",
                f"{len(left)} 个群本轮未成功，{max(1, self._PUSH_RETRY_WAIT // 60)} 分钟后自动重试",
                targets=left,
            )
            return True
        return False

    def _format_result(self, payload: dict, repeat: bool = False) -> str:
        dims = payload.get("dims") or {}
        dim_line = "  ".join(
            f"{k} {'★' * v}{'☆' * (5 - v)}" for k, v in dims.items()
        )
        color = payload.get("lucky_color") or {}
        phase = payload.get("phase") or {}
        lines = [
            "🌙 萌萌星语",
            f"—— 星语签 · {payload.get('grade_display') or payload.get('grade', '?')} ——",
            payload.get("sign_text", ""),
            "",
            dim_line,
            f"幸运指数：{payload.get('score', '?')}",
            f"幸运物：{payload.get('lucky_item', '？')}",
            "幸运色：{} ｜ 幸运数字：{} ｜ 幸运方位：{}".format(
                color.get("name", "？"),
                payload.get("lucky_number", "？"),
                payload.get("lucky_dir", "？"),
            ),
            f"宜：{'、'.join(payload.get('yi') or [])}",
            f"忌：{'、'.join(payload.get('ji') or [])}",
            f"月相：{phase.get('name', '？')}——{phase.get('text', '')}",
        ]
        streak = payload.get("streak") or 0
        if streak >= 2:
            lines.append(f"连续抽签 {streak} 天 ✨")
            badge = _STREAK_BADGES.get(streak)
            if badge:
                lines.append(badge)
        stardust = payload.get("stardust")
        if stardust:
            total = payload.get("stardust_total")
            tail = f"累计 {total}，" if total is not None else ""
            lines.append(f"星尘 +{stardust}（{tail}/星尘 查看背包）")
        if payload.get("tier_bonus"):
            lines.append(f"💖 好感度档位加成 +{payload['tier_bonus']} 星尘")
        if payload.get("affinity_gain") is not None:
            lines.append(f"💞 好感度 +{payload['affinity_gain']}（抽签折算 · /好感度 查看）")
        if payload.get("double_day"):
            lines.append("✨ 周日双倍星尘日，今天的收获翻倍～")
        lines.append("—— 星语者")
        if repeat:
            lines.insert(0, "（今天已经抽过啦，这是你今天的星语签～）")
        return "\n".join(lines)

    # ---------- 签到联动（v1.13.0） ----------
    #
    # 常态下由「萌萌今日老婆」当编排者：它抢在 get_px 之前建后台任务，先抽老婆，
    # 抽完再调本插件的 linked_fortune()。所以本插件的入口只是**兜底**——老婆插件
    # 没装/被禁用/没开联动时，才由星语自己响应「签到」。
    # 两边都不 stop_event、不 yield，get_px 的 /签到 照常出卡，两套出图并行。

    # 与今日老婆插件保持同口径：裸词与 /签到 都认（v1.13.x）
    CHECKIN_LINK_RE = r"^/?签到$"
    CHECKIN_LINK_EXTRA = "_moe_checkin_link"
    CHECKIN_LINK_SILENT = "_moe_checkin_link_silent"

    def checkin_link_ready(self) -> bool:
        """给别的插件看：本插件是否接受「签到」联动。"""
        try:
            return bool(self._cfg("checkin_link_enabled", False))
        except Exception:
            return False

    @filter.regex(CHECKIN_LINK_RE, priority=10)
    async def checkin_link_entry(self, event: AstrMessageEvent):
        """兜底入口：老婆插件已接管时直接让位，否则自己起后台任务。"""
        if not self.checkin_link_ready():
            return
        if event.get_extra(self.CHECKIN_LINK_EXTRA):
            return  # 今日老婆接管了，它会在抽完后调用 linked_fortune()
        if self._store is None:
            return
        event.set_extra(self.CHECKIN_LINK_EXTRA, True)
        event.should_call_llm(False)
        task = asyncio.create_task(self._run_checkin_link(event))
        self._link_tasks.add(task)
        task.add_done_callback(self._link_tasks.discard)

    async def _run_checkin_link(self, event: AstrMessageEvent):
        try:
            async for res in self.linked_fortune(event):
                await self._send_linked_result(event, res)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.error(f"[{PLUGIN_NAME}] 签到联动失败\n{traceback.format_exc()}")

    async def linked_fortune(self, event: AstrMessageEvent):
        """给签到联动用的公开入口：当天已抽 / 正在抽 / 群被停用时静默跳过。

        与 ``fortune_cmd`` 的区别只有一条：**不发旧卡**。用户手发 /星语 仍走
        原指令的重发逻辑，这里只负责「当天首签」的那一次。
        """
        if not self.checkin_link_ready():
            return
        if self._store is None:
            return
        uid = str(event.get_sender_id() or "").strip()
        if not uid:
            return
        if not event.is_private_chat():
            gid = str(event.get_group_id() or "")
            if gid and gid in self._disabled_groups():
                return
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        date = fortune.local_today(tz_name)
        if bool(self._cfg("checkin_link_only_first", True)):
            if self._store.get_fortune(uid, date) is not None:
                return  # 今天已经抽过：不重发、不重抽
            if f"{uid}:{date}" in self._draw_inflight:
                return  # 手发 /星语 正在铺星盘：让那次自己发
        # v1.13.1：签到联动默认不出「占卜中」过程提示（用户：一条签到已经知道在抽了，
        # 签到卡又先出，这句纯属噪音）；手动 /星语 不受影响，照旧提示。
        silent = not bool(self._cfg("checkin_link_announce", False))
        if silent:
            event.set_extra(self.CHECKIN_LINK_SILENT, True)
        try:
            async for res in self.fortune_cmd(event):
                yield res
        finally:
            if silent:
                event.set_extra(self.CHECKIN_LINK_SILENT, False)

    async def _send_linked_result(self, event: AstrMessageEvent, res) -> None:
        """联动结果走 context 主动发送，避开与 get_px respond 共用 event 的路径。"""
        chain = getattr(res, "chain", None)
        if not chain:
            return
        try:
            await self.context.send_message(
                event.unified_msg_origin, MessageChain(chain=list(chain))
            )
        except Exception:
            logger.error(
                f"[{PLUGIN_NAME}] 签到联动发送失败\n{traceback.format_exc()}"
            )

    # ---------- 指令 ----------

    @filter.command("星语", alias={"运势", "今日运势", "占卜"})
    async def fortune_cmd(self, event: AstrMessageEvent):
        """抽当日专属星语签（一人一天一支，跨群/私聊一致）"""
        if self._store is None:
            yield event.plain_result("星语者还没整理好星盘（插件未初始化完成），稍后再试～")
            return
        uid = str(event.get_sender_id() or "").strip()
        if not uid:
            yield event.plain_result("星语者没看清你是谁，稍后再试一次～")
            return
        if not event.is_private_chat():
            gid = str(event.get_group_id() or "")
            if gid and gid in self._disabled_groups():
                yield event.plain_result("本群已停用星语签，管理员可用 /星语开关 on 开启～")
                return
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        date = fortune.local_today(tz_name)
        salt = str(self._cfg("salt", "moe-star-whisper"))

        # 一日一签（D5）：已有签直接回发（卡文件优先，其次文本），不重算不重掷
        existing = self._store.get_fortune(uid, date)
        if existing is not None:
            payload = existing.get("payload") or {}
            # ⚠️ card_path 是 fortunes 表的独立列，payload JSON 里没有该键
            # （v1.8.7 前的 bug：只读 payload → 当日第二次抽签必然退回纯文本）
            card_path = str(existing.get("card_path") or payload.get("card_path") or "")
            mode = str(self._cfg("output_mode", "图卡"))
            if card_path and Path(card_path).exists():
                # v1.10.25：当日**画图失败**过的话，重复抽签允许再画一次——绘图服务器
                # 可能是临时的（宕机/失联），恢复了就当天的卡补成双联。运势、星尘、
                # 连签都不动；同一人同一天 60 秒内只试一次，免得服务器一直挂着时
                # 每次抽签都干等一轮超时。
                if (mode != "纯文本" and bool(self._cfg("draw_enabled", False))
                        and not self._ai_art_of_day(uid, date)):
                    gate = getattr(self, "_redraw_gate", None)
                    if gate is None:
                        gate = {}
                        self._redraw_gate = gate
                    now = time.monotonic()
                    key = f"{uid}:{date}"
                    if now - float(gate.get(key) or 0.0) >= 60:
                        # v1.11.10：与 _push_tries 同款上限，键含日期，跨天不淘汰
                        # 以前会无界增长（每个抽过签的用户都留一条）
                        if len(gate) > _CACHE_MAX:
                            gate.clear()
                        gate[key] = now
                        redrawn = await self._try_redraw_today(
                            event, existing, payload, uid, date, salt)
                        if redrawn:
                            card_path = redrawn
                # 图与文合并成一条结果链：框架的自动 @ 只跟一条结果走，
                # 分两次 yield 会在群里 @ 两次（v1.9.3 修）
                comps: list = [Image.fromFileSystem(card_path)]
                if mode == "图卡+文本":
                    comps.append(Plain("\n" + self._format_result(payload, repeat=True)))
                yield event.chain_result(comps)
                return
            # v1.10.1：首签渲染失败（card_path 列为空）或卡文件丢失时补渲染一次——
            # 运势不重算、不重调萌绘（底图复用当日 draw_jobs 里已落盘的 AI 图）；
            # 成功则回发并落列，当天再请求就直接回发同一张图，不会反复重试
            retried = None
            if mode != "纯文本":
                retried = await self._retry_render_card(existing, uid, date)
            if retried:
                comps: list = [Image.fromFileSystem(retried)]
                if str(self._cfg("output_mode", "图卡")) == "图卡+文本":
                    comps.append(Plain("\n" + self._format_result(payload, repeat=True)))
                yield event.chain_result(comps)
            else:
                yield event.plain_result(self._format_result(payload, repeat=True))
            return

        # v1.11.10：首签并发闸。_roll_daily 的副作用（星尘流水 / 连签 / 种子序号）
        # 全都发生在 LLM、头像、群名、萌绘那一串 await 之前，而 save_fortune 的
        # INSERT OR IGNORE 在最后——同一用户并发两条 /星语 时，两边都读到「今天没签」，
        # 于是各发一笔星尘、各调一次萌绘、seed_nonce 互相覆盖，输的一方只回读不回滚。
        # 检查与登记之间没有 await，单事件循环下是原子的；后来者直接给一句提示，
        # 不必干等 20~120 秒的绘图，也不会重复任何副作用。
        inflight = f"{uid}:{date}"
        if inflight in self._draw_inflight:
            yield event.plain_result("星盘正在铺开，稍等一下再看看～")
            return
        self._draw_inflight.add(inflight)
        comps: list = []
        try:
            # 首次抽签（生日特权/佩戴道具/彩蛋/星尘奖励统一在 _roll_daily）
            profile = self._store.get_profile(uid) or {}
            result = self._roll_daily(uid, date, salt, profile)
            # v1.12.0 好感度联动：档位星尘加成（幂等，中枢不在/无记录时静默跳过）
            tier_bonus = await self._award_tier(uid, date)
            if tier_bonus > 0:
                result["tier_bonus"] = tier_bonus
                result["stardust_total"] = self._store.get_balance(uid)
            # v1.12.2 卡面展示：抽签预计折算的好感度（系数经契约读中枢，两边同源）；
            # v1.12.5 基数 = 当日抽签流水合计，重置/换签后的重抽也能显示
            affinity_gain = await self._affinity_gain_estimate(result, uid)
            if affinity_gain is not None:
                result["affinity_gain"] = affinity_gain

            await self._try_llm_sign(result, event)

            nickname = event.get_sender_name() or "旅行者"
            avatar_url = self._sender_avatar(event, uid)  # URL 快照入库（D10）
            avatar_bytes = await self._fetch_avatar_bytes(uid) if avatar_url else None
            group_id = "" if event.is_private_chat() else str(event.get_group_id() or "")
            group_name = await self._group_name_of(event) if group_id else ""  # 群名快照入库（v1.9.3）

            mode = str(self._cfg("output_mode", "图卡"))
            card_path = None
            bg_fail_hint = ""
            if mode != "纯文本":
                # D11 先绘后卡：萌绘底图（可选）→ 合卡 → 发送；失败静默回退幸运色渐变
                await self._announce_drawing(event)
                bg_path, job = await self._try_draw_background(event, result, uid, date, salt)
                card_path = await self._render_card_async(result, uid, nickname, avatar_bytes, bg_image=bg_path)
                if job is not None:
                    self._record_draw_job(uid, date, job, card_path)
                    if job.get("status") in ("timeout", "error", "skipped_no_anima"):
                        bg_fail_hint = str(self._cfg("draw_fail_hint", "") or "")

            saved = self._store.save_fortune(
                uid, date, result,
                nickname=nickname, avatar=avatar_url, group_id=group_id, group_name=group_name,
                card_path=card_path or "",
                platform=self._sender_platform(event),
            )
            if not saved:  # 极端并发（WebUI 重抽等不走本闸的路径）：读回已存的那份
                existing = self._store.get_fortune(uid, date)
                payload = (existing or {}).get("payload") or result
                card_path = str(
                    (existing or {}).get("card_path") or payload.get("card_path") or card_path or ""
                )
                comps = ([Image.fromFileSystem(card_path)]
                         if card_path and Path(card_path).exists()
                         else [Plain(self._format_result(payload))])
            else:
                # 结果合并成一条链：图 + 文本 + 失败提示一起发，群里只 @ 一次（v1.9.3）
                if card_path:
                    comps.append(Image.fromFileSystem(card_path))
                    if mode == "图卡+文本":
                        comps.append(Plain("\n" + self._format_result(result)))
                else:
                    comps.append(Plain(self._format_result(result)))
                if bg_fail_hint:
                    comps.append(Plain("\n" + bg_fail_hint))
        finally:
            self._draw_inflight.discard(inflight)
        # yield 必须放在闸外：async generator 的 finally 要等消费者继续迭代才执行，
        # 若把结果 yield 写在 try 里，in-flight 标记会滞留到下一次请求之后。
        yield event.chain_result(comps)

    async def _md5_of_url(self, url: str) -> str:
        """拉取引用消息里的网络图片算 md5（限 24MB / 6s），失败返回空串。"""
        try:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=6)
            ) as sess:
                async with sess.get(url) as resp:
                    if resp.status != 200:
                        return ""
                    data = await resp.content.read(24 * 1024 * 1024 + 1)
                    if len(data) > 24 * 1024 * 1024:
                        return ""
                    return bot_art.md5_of_bytes(data)
        except Exception:
            return ""

    @filter.command("星语原图", alias={"运势原图", "星语底图", "底图原图"})
    async def original_image_cmd(self, event: AstrMessageEvent):
        """引用星语卡片，单独取回它的 AI 底图原图（不含卡面文字与排版）"""
        if self._store is None:
            yield event.plain_result("星语者还没整理好星盘（插件未初始化完成），稍后再试～")
            return
        uid = str(event.get_sender_id() or "").strip()
        gid = "" if event.is_private_chat() else str(event.get_group_id() or "")
        reply = next((m for m in (event.get_messages() or []) if isinstance(m, Reply)), None)
        job = None
        if reply is not None:
            candidates = bot_art.quote_md5_candidates(getattr(reply, "chain", None) or [])
            resolved = []
            try:  # AstrBot 内置引用解析：平台没回填 Reply.chain 时靠 get_msg 补
                from astrbot.core.utils.quoted_message_parser import extract_quoted_message_images
                resolved = await extract_quoted_message_images(event, reply) or []
            except Exception:
                pass
            candidates.extend(bot_art.quote_md5_candidates([], resolved))
            for ref in resolved:
                if isinstance(ref, str) and ref.startswith(("http://", "https://")):
                    d = await self._md5_of_url(ref)
                    if d:
                        candidates.append(d)
            for md5 in candidates:
                job = self._store.find_draw_job_by_md5(md5)
                if job:
                    break
            if job is None:  # 无 md5 命中时按引用时刻 + 群 + 本人兜底
                job = self._store.find_draw_job_near(
                    getattr(reply, "time", 0) or 0, gid, uid
                )
        if job is None:  # 最后兜底：本人最近一次成功出图
            job = self._store.latest_draw_job(user_id=uid)
        path = str((job or {}).get("image_path") or "")
        if not path or not Path(path).exists():
            yield event.plain_result(
                "没找到对应的 AI 底图原图。请开启「AI 封面图」后，引用 bot 发的星语卡片再发 /星语原图～"
            )
            return
        yield event.image_result(path)

    @filter.command("星语榜", alias={"运势榜"})
    async def rank_cmd(self, event: AstrMessageEvent):
        """群内幸运指数排行（/星语榜 日|周，默认日；榜单卡）

        口径（v1.9.4）：**本群成员**——用户今天可能在别的群抽的签，只要他人在本群
        就该上榜，所以按群成员筛而不是按「在本群抽签」筛；群成员列表取不到时回落
        到「本群抽签」口径，并在标题里如实标注，绝不假装。
        人数（v1.10.10）：由配置「榜单人数」`rank_size` 决定（3-50，默认 10），
        日榜周榜共用；每行还带一个吉凶徽章——日榜是当天那一签，周榜是区间内
        **最近一签**（`last_grade`），两榜语义统一为「他最近一签的吉凶」。
        """
        if self._store is None:
            yield event.plain_result("星语者还没整理好星盘，稍后再试～")
            return
        if event.is_private_chat():
            yield event.plain_result("排行榜只在群聊里有意义，来群里玩吧～")
            return
        gid = str(event.get_group_id() or "")
        arg = str(event.message_str or "").replace(" ", "")
        span = "周" if ("周" in arg or "week" in arg.lower()) else "日"
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        self._award_task(str(event.get_sender_id() or ""), today, "task:rank")
        members = await self._group_member_ids(event, gid)
        limit = self._rank_size()  # v1.10.10：人数可配（rank_size），两榜共用

        if span == "周":
            d = datetime.strptime(today, "%Y-%m-%d").date()
            monday = (d - timedelta(days=d.weekday())).strftime("%Y-%m-%d")
            if members is not None:
                src = self._store.list_range_avg_all(monday, 300)
                candidates = [r for r in src if str(r.get("user_id") or "") in members]
                scope = f"本群成员 {len(members)} 人"
            else:
                # 显式给一个大 limit：store 的默认值是 10，会把榜单悄悄截到 10 行，
                # 那样「参与 N 人」也就永远数不对（v1.10.14 修了这个隐形上限）
                candidates = self._store.list_group_range_avg(gid, monday, limit=200)
                scope = "本群抽签"
            title = f"本周星语榜（{monday[5:]} 起）"
            rows = [
                (i, r.get("nickname") or "旅人", f"{r['avg_score']:.0f}",
                 f"均分 · {r['days']} 天", str(r.get("last_grade") or ""))
                for i, r in enumerate(candidates[:limit], 1)
            ]
        else:
            if members is not None:
                src = self._store.list_day(today)
                candidates = [r for r in src if str(r.get("user_id") or "") in members]
                scope = f"本群成员 {len(members)} 人"
            else:
                candidates = self._store.list_group_day(gid, today, limit=200)
                scope = "本群抽签"
            title = "今日星语榜"
            rows = [
                (i, r.get("nickname") or "旅人", str(r["score"]), "",
                 str(r.get("grade") or ""))
                for i, r in enumerate(candidates[:limit], 1)
            ]
        rows_src = candidates[:limit]
        # v1.10.14：把「筛出多少人 / 取前几名」写到卡上（页脚）与文本里。
        # 「配置了 20 却只看到 10 个人」这类疑问，一半是配置没生效、一半是当天
        # 就只筛出这么多人（口径=本群成员/本群抽签），以前两者从输出上无法区分。
        eligible = len(candidates)
        note = f"参与 {eligible} 人 · 榜单取前 {limit} 名"
        empty_text = ("本群成员都还没抽签，快来当第一个！"
                      if members is not None else "本群还没有人抽签，快来当第一个！")
        card_path = None
        if self._utility_cards_on():
            # 头像列（v1.10.3）：并发拉取上榜成员的 QQ 头像（带 TTL 缓存），
            # 单个失败不影响整榜（渲染回落「名字首字」占位圆）
            uids = [str(r.get("user_id") or "") for r in rows_src]
            avatars = list(await asyncio.gather(
                *(self._fetch_avatar_bytes(u) for u in uids)
            )) if uids else []
            card_path = await self._utility_card_async(
                render_rank_card, title=title, rows=rows, date_str=today,
                subtitle=f"萌萌星语 · {scope}",
                empty_text=empty_text,
                avatars=avatars,
                grade_colors=lexicon.load_lexicon().get("grade_colors") or {},
                footer=note,
                # file_key 带口径标记：同一天换了口径不会复用旧卡（v1.9.4）；
                # v1.10.10 再带上人数——改了 rank_size 后文件名跟着变，QQ 不会拿旧图缓存糊弄；
                # v1.10.14 再带参与人数——白天陆续有人抽签时，榜单不会停在早上那张旧卡上
                file_key=(f"{span}_{gid}_{today}_"
                          f"{'mem' if members is not None else 'grp'}_{limit}_{eligible}"),
            )
        if card_path:
            yield event.image_result(card_path)
            return
        lines = ["🌙 萌萌星语", f"—— {title}（{scope}）——"]
        if rows:
            for i, r in enumerate(rows, 1):
                name, main_text = r[1], r[2]
                tail = " · ".join(x for x in (r[3], r[4] if len(r) > 4 else "") if x)
                lines.append(
                    f"{i}. {name} · {main_text}" + (f"（{tail}）" if tail else "")
                )
        else:
            lines.append(empty_text)
        lines.append(f"（{note}）")
        yield event.plain_result("\n".join(lines))

    @filter.command("星语PK", alias={"星语pk", "运势PK", "运势pk"})
    async def pk_cmd(self, event: AstrMessageEvent):
        """与被 @ 的人比一比今日幸运指数（双方需已抽签）"""
        if self._store is None:
            yield event.plain_result("星语者还没整理好星盘，稍后再试～")
            return
        if event.is_private_chat():
            yield event.plain_result("PK 只在群聊里有意义，来群里玩吧～")
            return
        uid = str(event.get_sender_id() or "").strip()
        target = None
        for seg in event.get_messages():
            if isinstance(seg, At):
                q = str(getattr(seg, "qq", "") or "")
                if q and q != "all":
                    target = q
                    break
        if not target:
            yield event.plain_result("要和谁比？请 @ 一个群里的人～")
            return
        if target == uid:
            yield event.plain_result("和自己 PK？星星表示这局你赢麻了，也输麻了。")
            return
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        salt = str(self._cfg("salt", "moe-star-whisper"))
        mine = self._store.get_fortune(uid, today)
        theirs = self._store.get_fortune(target, today)
        if mine is None:
            yield event.plain_result("你今天还没抽签，先 /星语 一下吧～")
            return
        if theirs is None:
            yield event.plain_result("对方今天还没抽签，让 TA 先来一支吧～")
            return
        m_name = mine.get("nickname") or "你"
        t_name = theirs.get("nickname") or "对方"
        m_score, t_score = int(mine["score"]), int(theirs["score"])
        pk = lexicon.load_lexicon()["pk"]
        seed = fortune.derive_seed(f"{today}|pk", "|".join(sorted([uid, target])), salt)
        if m_score > t_score:
            line = fortune.pick_text(seed, "pk", pk["win"])
            verdict = f"{m_name} 胜！"
            winner = "left"
        elif m_score < t_score:
            line = fortune.pick_text(seed, "pk", pk["lose"])
            verdict = f"{t_name} 胜！"
            winner = "right"
        else:
            line = fortune.pick_text(seed, "pk", pk["tie"])
            verdict = "平局！"
            winner = "tie"

        def _hex_of(row):
            return str(((row or {}).get("payload") or {}).get("lucky_color") or {}).get("hex") or ""

        card_path = None
        if self._utility_cards_on():
            # 主题色用胜者（平局用发起人）的当日幸运色
            accent = _hex_of(mine if winner != "right" else theirs) or "#F6C6D3"
            card_path = await self._utility_card_async(
                render_pk_card,
                m_name, m_score, t_name, t_score, verdict, line,
                winner=winner, accent_hex=accent, file_key=f"{uid}_{today}",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        yield event.plain_result(
            "—— 星语 PK ——\n"
            f"{m_name} {m_score} vs {t_name} {t_score}\n"
            f"{verdict}{line}"
        )

    @filter.command("星语开关", alias={"运势开关"})
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def switch_cmd(self, event: AstrMessageEvent):
        """群内启停星语签（/星语开关 on|off，仅 AstrBot 管理员）"""
        if event.is_private_chat():
            yield event.plain_result("群开关请在群聊里使用～")
            return
        gid = str(event.get_group_id() or "")
        arg = str(event.message_str or "").replace(" ", "")
        for w in ("运势开关", "星语开关", "/"):
            arg = arg.replace(w, "")
        if arg.lower() in ("on", "开", "开启", "打开"):
            try:
                self._set_group_disabled(gid, False)
                yield event.plain_result("已开启本群星语签 ✨")
            except Exception:
                yield event.plain_result("开启失败：配置保存出错，请看日志～")
        elif arg.lower() in ("off", "关", "关闭"):
            try:
                self._set_group_disabled(gid, True)
                yield event.plain_result("已停用本群星语签（/星语开关 on 可重新开启）")
            except Exception:
                yield event.plain_result("停用失败：配置保存出错，请看日志～")
        else:
            state = "停用" if gid in self._disabled_groups() else "开启"
            yield event.plain_result(f"本群星语签当前：{state}（/星语开关 on|off）")

    @filter.command("星语绑定", alias={"运势绑定", "绑定生日"})
    async def bind_cmd(self, event: AstrMessageEvent):
        """绑定生日（MM-DD，不存年份）以解锁星座与生日彩蛋"""
        if self._store is None:
            yield event.plain_result("星语者还没整理好星盘，稍后再试～")
            return
        uid = str(event.get_sender_id() or "").strip()
        raw = str(event.message_str or "").replace(" ", "")
        for w in ("星语绑定", "运势绑定", "绑定生日", "/"):
            raw = raw.replace(w, "")
        m = re.search(r"(\d{1,2})[月./\-](\d{1,2})", raw)
        if not m:
            yield event.plain_result("格式：/星语绑定 08-15（月-日，不用年份）")
            return
        mo, dy = int(m.group(1)), int(m.group(2))
        try:
            datetime(2000, mo, dy)  # 2000 为闰年，2/29 允许
        except ValueError:
            yield event.plain_result(f"{mo} 月 {dy} 日？星星翻遍日历也没找到这一天。")
            return
        mmdd = f"{mo:02d}-{dy:02d}"
        cons = fortune.constellation_of(mmdd)
        self._store.upsert_profile(uid, birthday=mmdd, constellation=cons)
        extra = "（2 月 29 日的稀有生日！只在闰年的今天生效哦）" if (mo, dy) == (2, 29) else ""
        card_path = None
        if self._utility_cards_on():
            card_path = await self._utility_card_async(
                render_notice_card,
                title="生日绑定成功",
                lines=[
                    f"生日：{mmdd} · {cons}",
                    extra,
                    "生日当天会收到必中大吉的生日签",
                ],
                subtitle="萌萌星语 · 星座档案", accent_hex=self._accent_hex(uid, fortune.local_today(str(self._cfg("timezone", "Asia/Shanghai")))),
                file_key=f"{uid}_bind",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        yield event.plain_result(
            f"绑定成功：{mmdd} · {cons}{extra}\n生日当天你会收到必中大吉的生日签 🎂"
        )

    @filter.command("星座", alias={"查询星座", "星语星座"})
    async def constellation_cmd(self, event: AstrMessageEvent):
        """查看自己或被 @ 的人的星座与今日吉凶（不展示生日）"""
        if self._store is None:
            yield event.plain_result("星语者还没整理好星盘，稍后再试～")
            return
        uid = str(event.get_sender_id() or "").strip()
        target = None
        for seg in event.get_messages():
            if isinstance(seg, At):
                q = str(getattr(seg, "qq", "") or "")
                if q and q != "all":
                    target = q
                    break
        target_id = target or uid
        prof = self._store.get_profile(target_id) or {}
        if not prof.get("constellation"):
            name = "你" if target_id == uid else "TA"
            yield event.plain_result(f"{name}还没绑定生日，/星语绑定 MM-DD 即可解锁～")
            return
        today = fortune.local_today(str(self._cfg("timezone", "Asia/Shanghai")))
        line = f"星座：{prof['constellation']}"
        row = self._store.get_fortune(target_id, today)
        today_line = (
            f"今日：{row['grade']}（{row['score']}）" if row is not None else "今日：还没抽签（/星语 抽一支）"
        )
        if (prof.get("birthday") or "") == today[5:]:
            today_line += " ｜ 🎂 今天是生日！"
        card_path = None
        if self._utility_cards_on():
            lines = [f"星座：{prof['constellation']}", today_line]
            if (prof.get("birthday") or "") == today[5:]:
                lines.append("今天是生日！生日签已就位")
            card_path = await self._utility_card_async(
                render_notice_card,
                title="星座查询",
                lines=lines,
                subtitle="萌萌星语 · 星座档案",
                accent_hex=self._accent_hex(target_id, today),
                file_key=f"{target_id}_const",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        yield event.plain_result(line + " ｜ " + today_line)

    # ---------- 运势日历（M9） ----------

    @filter.command("星语日历", alias={"运势日历", "运势月历"})
    async def calendar_cmd(self, event: AstrMessageEvent):
        """当月运势日历：每日吉凶与分数，未占卜的日子以小点标记"""
        if self._store is None:
            yield event.plain_result("星语者还没整理好星盘，稍后再试～")
            return
        uid = str(event.get_sender_id() or "").strip()
        if not uid:
            yield event.plain_result("星语者没看清你是谁，稍后再试一次～")
            return
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        arg = str(event.message_str or "").replace(" ", "")
        for w in ("运势日历", "星语日历", "运势月历", "/"):
            arg = arg.replace(w, "")
        year, month = int(today[:4]), int(today[5:7])
        m = re.search(r"(\d{4})[-./年](\d{1,2})", arg)
        if m:
            year, month = int(m.group(1)), int(m.group(2))
        else:
            m2 = re.search(r"(\d{1,2})", arg)
            if m2:
                month = int(m2.group(1))
        if not (1 <= month <= 12) or not (2000 <= year <= 2100):
            yield event.plain_result(
                "格式：/星语日历 [月份]——/星语日历、/星语日历 8、/星语日历 2026-08"
            )
            return
        self._award_task(uid, today, "task:calendar")  # 每日任务：静默发奖
        month_prefix = f"{year:04d}-{month:02d}"
        rows = self._store.month_fortunes(uid, month_prefix)
        days = {r["date"]: (r["grade"], int(r["score"])) for r in rows}
        nickname = self._store.last_nickname(uid) or "旅行者"
        stats = {
            "drawn": len(rows),
            "daji": sum(1 for g, _s in days.values() if g == "大吉"),
            "avg": round(sum(s for _g, s in days.values()) / len(rows)) if rows else 0,
            "stardust": self._store.get_balance(uid) if self._economy_on() else None,
        }
        card_path = None
        if self._utility_cards_on():
            card_path = await self._utility_card_async(
                render_calendar_card,
                year, month, days,
                file_key=f"{uid}_{month_prefix}",
                today=today, nickname=nickname,
                accent_hex=self._accent_hex(uid, today),
                grade_colors=lexicon.load_lexicon().get("grade_colors") or {},
                stats=stats,
            )
        if card_path:
            yield event.image_result(card_path)
            return
        lines = [f"🌙 萌萌星语 · {year} 年 {month} 月运势日历"]
        for r in rows:
            lines.append(f"{r['date'][8:]} 日：{r['grade']}（{r['score']}）")
        if not rows:
            lines.append("本月还没有占卜记录，/星语 抽一支吧～")
        if stats["stardust"] is not None:
            lines.append(f"累计星尘 {stats['stardust']}")
        yield event.plain_result("\n".join(lines))

    # ---------- 今日星象（v1.10.16：把每日推送搬到指令上） ----------

    @filter.command("星语星象", alias={"今日星象", "星象", "运势星象"})
    async def push_cmd(self, event: AstrMessageEvent):
        """发一张今日星象卡（与每日推送同一份内容，可随时看）

        两个用处：①群里想再看一眼今天的星象，不用等明天 08:00；②不用真开推送、
        也不用等到点，就能看到推送长什么样（换词库/改盐值后尤其有用）。

        与 `_do_daily_push` 共用 `_push_public` / `_push_message`，所以指令发出来的
        东西与推送那一群**逐字一致**（`_push_public(gid)` 按群派生，见其说明：历法部分
        各群一致，宜忌/幸运/主色是「本群」那一份）。停用群（`/星语开关 off`）与推送
        口径一致地拒发。

        输出跟随配置「出签方式」（v1.10.19）：默认「萌系图卡」**只发卡**（不附带那段
        标题文字，「指令引导」本来就画在卡上）；「图卡加文字」图 + 文；「仅文字」不发卡，
        本群数据/宜忌/幸运/农历/节气全部回落到文字里。

        **不走 yield、用 `_send_chain` 直发**（v1.10.22）：这是群公告性质的内容，@ 发送者
        没有意义；而框架在 `reply_with_mention` 打开时会自动给「只含 Plain/Image 的结果链」
        加一个 `At(发送者)`（纯图片也算），直发才能绕开。
        """
        if self._store is None:
            yield event.plain_result("星语者还没整理好星盘，稍后再试～")
            return
        gid = "" if event.is_private_chat() else str(event.get_group_id() or "")
        if gid and gid in self._disabled_groups():
            yield event.plain_result("本群已停用星语签，管理员可用 /星语开关 on 开启～")
            return
        self._award_task(str(event.get_sender_id() or ""),
                         fortune.local_today(str(self._cfg("timezone", "Asia/Shanghai"))),
                         "task:star")
        public = self._push_public(gid)
        board_line = self._push_board_line(gid, public["prev"]) if gid else ""
        # v1.11.8：群里带头像（私聊没有群可算，自然是 None → 不画头像）
        board_avatar = await self._push_board_avatar(gid, public["prev"]) if gid else None
        # v1.10.19：跟随「出签方式」——默认「萌系图卡」只发卡（不再把标题那段文字一起发），
        # 「图卡加文字」才图 + 文，「仅文字」连卡都不渲染、全走文字。
        mode = str(self._cfg("output_mode", "图卡"))
        caption, card = await self._push_message(
            public, board_line, gid or "private", with_card=mode != "纯文本",
            board_avatar=board_avatar)
        comps: list = []
        if card:
            comps.append(Image.fromFileSystem(card))
            if mode == "图卡+文本":
                comps.append(Plain("\n" + caption))
        else:
            comps.append(Plain(caption))
        # 直发（不进结果链）→ 群里不会 @ 发送者；也避免了两条消息分两次 @ 的老问题
        await self._send_chain(event, comps)

    # ---------- 道具经济指令（M7/D8） ----------

    @filter.command("星尘", alias={"运势背包"})
    async def wallet_cmd(self, event: AstrMessageEvent):
        """查星尘余额与道具背包（星尘钱包卡）"""
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        uid = str(event.get_sender_id() or "").strip()
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        balance = self._store.get_balance(uid)
        items = [
            (name, self._store.get_item(uid, item_id))
            for item_id, (name, _desc) in ITEM_DEFS.items()
        ]
        card_path = None
        if self._utility_cards_on():
            card_path = await self._utility_card_async(
                render_wallet_card,
                nickname=event.get_sender_name() or "旅行者",
                balance=balance, items=items,
                today_gain=max(0, self._store.day_income(uid, today)),
                extras=self._wallet_extras(uid, today),
                uid=uid, avatar_data=await self._fetch_avatar_bytes(uid),
                date_str=today, accent_hex=self._accent_hex(uid, today),
                file_key=f"{uid}_{today}",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        lines = [f"✨ 星尘余额：{balance}", "—— 背包 ——"]
        for item_id, (name, _desc) in ITEM_DEFS.items():
            count = self._store.get_item(uid, item_id)
            lines.append(f"{name} ×{count}")
        lines += self._wallet_extras(uid, today)
        lines.append("用 /星语商店 看看有什么好东西～")
        yield event.plain_result("\n".join(lines))

    @filter.command("星语商店", alias={"运势商店"})
    async def shop_cmd(self, event: AstrMessageEvent):
        """道具与价格一览（商店卡）"""
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        uid = str(event.get_sender_id() or "").strip()
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        entries = [
            (name, self._price_of(item_id), desc, self._store.get_item(uid, item_id))
            for item_id, (name, desc) in ITEM_DEFS.items()
        ]
        card_path = None
        if self._utility_cards_on():
            card_path = await self._utility_card_async(
                render_shop_card,
                nickname=event.get_sender_name() or "旅行者",
                entries=entries, extras=self._shop_extras(uid, today), uid=uid,
                avatar_data=await self._fetch_avatar_bytes(uid),
                accent_hex=self._accent_hex(uid, today),
                file_key=f"{uid}_{today}",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        lines = ["🛒 萌萌星语 · 道具商店", ""]
        for name, price, desc, held in entries:
            lines.append(f"【{name}】{price} 星尘\n　{desc}\n　持有 ×{held}")
        lines.append("")
        lines += self._shop_extras(uid, today)
        lines.append("\n购买：/星语购买 <名称> [数量]")
        yield event.plain_result("\n".join(lines))

    @filter.command("星语购买", alias={"运势购买"})
    async def buy_cmd(self, event: AstrMessageEvent):
        """购买道具：/星语购买 <名称> [数量]"""
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        uid = str(event.get_sender_id() or "").strip()
        raw = str(event.message_str or "").replace(" ", "")
        for w in ("运势购买", "星语购买", "/"):
            raw = raw.replace(w, "")
        m_num = re.search(r"(\d+)", raw)
        count = 1
        if m_num:
            count = max(1, min(10, int(m_num.group(1))))
            raw = raw[:m_num.start()] + raw[m_num.end():]
        item_id = _ITEM_ALIASES.get(raw.strip())
        if item_id is None:
            yield event.plain_result("要买什么？/星语商店 看看货架～")
            return
        cap = max(1, int(self._cfg("item_hold_cap", 3)))
        held = self._store.get_item(uid, item_id)
        if held + count > cap:
            yield event.plain_result(
                f"持有已达上限（{cap}）——现在 ×{held}，最多再买 {max(0, cap - held)} 张。"
            )
            return
        price = self._price_of(item_id) * count
        balance = self._store.get_balance(uid)
        if balance < price:
            yield event.plain_result(
                f"星尘不够啦：需要 {price}，你还差 {price - balance}。明天记得来抽签攒星尘～"
            )
            return
        self._store.add_ledger(uid, -price, f"buy:{item_id}")
        new_count = self._store.add_item(uid, item_id, count)
        name = ITEM_DEFS[item_id][0]
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        card_path = None
        if self._utility_cards_on():
            card_path = await self._utility_card_async(
                render_notice_card,
                title="购买成功",
                lines=[
                    f"{name} ×{count}",
                    f"花费 {price} 星尘，余额 {balance - price}",
                    f"当前持有 ×{new_count}",
                ],
                subtitle="萌萌星语 · 道具经济", accent_hex=self._accent_hex(uid, today),
                file_key=f"{uid}_{today}_buy",
                footer="使用：/星语使用 <名称>",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        yield event.plain_result(
            f"购买成功：{name} ×{count}（-{price} 星尘）\n当前持有 ×{new_count}，余额 {balance - price}。"
        )

    @filter.command("星语使用", alias={"运势使用"})
    async def use_cmd(self, event: AstrMessageEvent):
        """使用道具：/星语使用 <换签卡|厄运护身符|幸运香烛>"""
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        uid = str(event.get_sender_id() or "").strip()
        raw = str(event.message_str or "").replace(" ", "")
        for w in ("运势使用", "星语使用", "/"):
            raw = raw.replace(w, "")
        item_id = _ITEM_ALIASES.get(raw.strip())
        if item_id is None:
            yield event.plain_result("要使用哪个道具？背包见 /星尘")
            return
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        date = fortune.local_today(tz_name)
        salt = str(self._cfg("salt", "moe-star-whisper"))

        if item_id == "reroll":
            existing = self._store.get_fortune(uid, date)
            if existing is None:
                yield event.plain_result("今天还没抽签，不用换——先 /星语 抽一支吧～")
                return
            payload = existing.get("payload") or {}
            used = int(payload.get("reroll_count", 0) or 0)
            if used >= 1:
                yield event.plain_result("今天已经换过一次签了，命运不接受讨价还价～")
                return
            if self._store.get_item(uid, "reroll") < 1:
                yield event.plain_result("背包里没有换签卡（/星语商店 有售）。")
                return
            self._store.add_item(uid, "reroll", -1)
            new_result = self._roll_daily(
                uid, date, salt, self._store.get_profile(uid) or {},
                streak=int(payload.get("streak") or 1),
            )
            # v1.12.5：换签不发新星尘（种子序号 ≥1），好感度折算按当日流水合计
            # 显示——与中枢同步口径一致，换签卡不再凭空丢掉好感度行
            _gain = await self._affinity_gain_estimate(new_result, uid)
            if _gain is not None:
                new_result["affinity_gain"] = _gain
            # v1.10.13：换签与首签走**同一条「先绘后卡」流程**，包括那句过程提示。
            # 以前这里直接调 _try_draw_background，既不提示「占卜中」（用户对着
            # 萌绘的 20-25s 干等，还以为卡住了），也不看输出方式——「纯文本」模式
            # 下照样生成底图并回图；萌绘失败时的 draw_fail_hint 同样被丢掉。
            mode = str(self._cfg("output_mode", "图卡"))
            card_path = None
            bg_fail_hint = ""
            if mode != "纯文本":
                await self._announce_drawing(event)
                bg_path, job = await self._try_draw_background(event, new_result, uid, date, salt)
                avatar_bytes = await self._fetch_avatar_bytes(uid)
                card_path = await self._render_card_async(
                    new_result, uid,
                    nickname=existing.get("nickname") or "", avatar_bytes=avatar_bytes,
                    bg_image=bg_path,
                )
                if job is not None:
                    self._record_draw_job(uid, date, job, card_path)
                    if job.get("status") in ("timeout", "error", "skipped_no_anima"):
                        bg_fail_hint = str(self._cfg("draw_fail_hint", "") or "")
            self._store.update_fortune_payload(uid, date, new_result, card_path or "")
            # 图 + 文合并成一条链（与首签一致）：群里只 @ 一次
            comps: list = []
            if card_path:
                comps.append(Image.fromFileSystem(card_path))
                if mode == "图卡+文本":
                    comps.append(Plain("\n" + self._format_result(new_result)))
            else:
                comps.append(Plain(self._format_result(new_result)))
            if bg_fail_hint:
                comps.append(Plain("\n" + bg_fail_hint))
            yield event.chain_result(comps)
            return

        if item_id in ("amulet", "candle"):
            if self._store.get_fortune(uid, date) is not None:
                yield event.plain_result("今天的签已经出来了，这个道具明天再用吧～")
                return
            if self._store.has_ledger(uid, date, f"use:{item_id}"):
                yield event.plain_result("今天已经佩戴过了，不用重复使用～")
                return
            if self._store.get_item(uid, item_id) < 1:
                yield event.plain_result(f"背包里没有{ITEM_DEFS[item_id][0]}（/星语商店 有售）。")
                return
            self._store.add_item(uid, item_id, -1)
            self._store.add_ledger(uid, 0, f"use:{item_id}", date)
            card_path = None
            if self._utility_cards_on():
                card_path = await self._utility_card_async(
                    render_notice_card,
                    title="道具已使用",
                    lines=[
                        ITEM_DEFS[item_id][0],
                        "佩戴成功，今天抽签时生效 ✨" if item_id == "amulet"
                        else "已点燃，今天抽签时幸运指数 +8",
                        "抽签：/星语",
                    ],
                    subtitle="萌萌星语 · 道具经济", accent_hex=self._accent_hex(uid, date),
                    file_key=f"{uid}_{date}_use",
                )
            if card_path:
                yield event.image_result(card_path)
                return
            yield event.plain_result(f"已使用{ITEM_DEFS[item_id][0]}：今天抽签时生效 ✨")
            return

        yield event.plain_result("这个道具不需要手动使用（见 /星语商店 说明）。")

    @filter.command("星语补签", alias={"运势补签"})
    async def makeup_cmd(self, event: AstrMessageEvent):
        """断签 3 天内消耗连签保护卡补回昨天的签"""
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        uid = str(event.get_sender_id() or "").strip()
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        salt = str(self._cfg("salt", "moe-star-whisper"))
        prev = fortune.prev_date(today)
        profile = self._store.get_profile(uid) or {}
        last = str(profile.get("last_draw_date") or "")
        if not last:
            yield event.plain_result("还没抽过签就谈不上补签——先 /星语 抽第一支吧～")
            return
        if last == today:
            yield event.plain_result("今天已经抽过啦，不用补签～")
            return
        if self._store.get_fortune(uid, prev) is not None:
            yield event.plain_result("昨天的签还在，没有缺口可补。")
            return
        if self._store.get_fortune(uid, today) is not None:
            yield event.plain_result("今天已经抽过，补签窗口关闭（明天断签再来）。")
            return
        gap_days = (datetime.strptime(today, "%Y-%m-%d") - datetime.strptime(last, "%Y-%m-%d")).days
        if gap_days > 3:
            yield event.plain_result("断签超过 3 天，连不上啦——从今天重新开始连签吧。")
            return
        if self._store.get_item(uid, "streak_guard") < 1:
            yield event.plain_result("背包里没有连签保护卡（/星语商店 有售）。")
            return
        self._store.add_item(uid, "streak_guard", -1)
        result = self._roll_daily(uid, prev, salt, profile)
        nickname = profile.get("nickname") or self._store.last_nickname(uid) or "旅行者"
        card_path = None
        if str(self._cfg("output_mode", "图卡")) != "纯文本":
            card_path = await self._render_card_async(result, uid, nickname=nickname)
        self._store.save_fortune(
            uid, prev, result, nickname=nickname,
            avatar=profile.get("avatar") or "", platform=self._sender_platform(event),
            card_path=card_path or "",
        )
        if card_path:
            yield event.image_result(card_path)
        yield event.plain_result(
            f"补签成功（{prev}）✨ 连签恢复到 {result['streak']} 天"
        )

    @filter.command("星语发放", alias={"运势发放"})
    @filter.permission_type(filter.PermissionType.ADMIN)
    async def grant_cmd(self, event: AstrMessageEvent):
        """手动调整星尘：/星语发放 @用户 <±n>（必走流水）"""
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        target = None
        for seg in event.get_messages():
            if isinstance(seg, At):
                q = str(getattr(seg, "qq", "") or "")
                if q and q != "all":
                    target = q
                    break
        if not target:
            yield event.plain_result("请 @ 要发放（或扣除）星尘的用户。")
            return
        raw = str(event.message_str or "")
        m = re.search(r"([+-]?\d+)", raw)
        if not m:
            yield event.plain_result("格式：/星语发放 @用户 <±n>")
            return
        delta = int(m.group(1))
        if delta == 0:
            yield event.plain_result("0 颗星尘？星星当你是空气。")
            return
        self._store.add_ledger(target, delta, "admin")
        yield event.plain_result(
            f"已{'发放' if delta > 0 else '扣除'} {abs(delta)} 颗星尘，当前余额 {self._store.get_balance(target)}。"
        )

    # ---------- 星尘 2.0 指令（v1.11.12） ----------

    @filter.command("星语玩", alias={"运势玩", "星语小玩"})
    async def fun_cmd(self, event: AstrMessageEvent):
        """花星尘玩抽签之外的小项目：小确幸签 / 祝福卡 / 星尘礼盒（每项每天一次）。

        这些是**即时服务**，不进背包、不进 ITEM_DEFS：扣款走 ledger 的 `fun:<id>`
        （负 delta 可审计），同一天同一项的扣款记录本身就是幂等闸。
        """
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        uid = str(event.get_sender_id() or "").strip()
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        salt = str(self._cfg("salt", "moe-star-whisper"))
        raw = str(event.message_str or "").replace(" ", "")
        for w in ("运势玩", "星语小玩", "星语玩", "/"):
            raw = raw.replace(w, "")
        fun_id = FUN_ALIASES.get(raw.strip())
        if fun_id is None:
            opts = " / ".join(v[0] for v in FUN_DEFS.values())
            yield event.plain_result(f"玩什么？可选：{opts}（/星语商店 看今日价格）")
            return
        reason = f"fun:{fun_id}"
        if self._store.has_ledger(uid, today, reason):
            yield event.plain_result("今天已经玩过这个啦，明天再来～（/星语商店 看看别的）")
            return
        price = self._fun_price(fun_id, today)
        balance = self._store.get_balance(uid)
        if balance < price:
            yield event.plain_result(
                f"星尘不够啦：需要 {price}，你还差 {price - balance}。明天来抽签攒一点～"
            )
            return
        # 先扣款再出结果：中途异常也不会白玩（流水已留痕）
        self._store.add_ledger(uid, -price, reason, today)
        name = FUN_DEFS[fun_id][0]
        seed = fortune.derive_seed(today, uid, salt, 900 + list(FUN_DEFS).index(fun_id))
        lines = [f"{name} · -{price} 星尘"]
        if fun_id == "delight":
            lines.append(fortune.pick_text(seed, "delight", list(fortune.DELIGHT_LINES)))
        elif fun_id == "bless":
            target = ""
            for seg in event.get_messages():
                if isinstance(seg, At):
                    q = str(getattr(seg, "qq", "") or "")
                    if q and q != "all":
                        target = q
                        break
            wish = fortune.pick_text(seed, "bless", list(fortune.BLESS_LINES))
            lines.append(f"送给 {'@' + target if target else '今天的自己'}：{wish}")
            lines.append("（只是一句话，星尘不转账）")
        else:  # gift
            kind = fortune.pick_from(seed, "gift_kind", ("back", "item", "delight"))
            if kind == "back":
                amount = fortune.pick_from(seed, "gift_amount", (20, 30, 40, 50, 60, 80))
                self._store.add_ledger(uid, amount, "gift:back", today)
                lines.append(f"开出了 {amount} 颗星尘返利 ✨")
            elif kind == "item":
                item_id = fortune.pick_from(seed, "gift_item", tuple(ITEM_DEFS))
                self._store.add_item(uid, item_id, 1)
                lines.append(f"开出一张 {ITEM_DEFS[item_id][0]}，已放进背包")
            else:
                lines.append(fortune.pick_text(seed, "gift_line", list(fortune.DELIGHT_LINES)))
                lines.append("（礼盒里藏着一句小确幸）")
        lines.append(f"余额 {self._store.get_balance(uid)} · /星尘 看背包")
        card_path = None
        if self._utility_cards_on():
            card_path = await self._utility_card_async(
                render_notice_card,
                title="星尘小玩法",
                lines=lines,
                subtitle="萌萌星语 · 星尘 2.0",
                accent_hex=self._accent_hex(uid, today),
                file_key=f"{uid}_{today}_{fun_id}",
                footer="每天每项可玩一次 · /星语商店 看今日特价",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        yield event.plain_result("\n".join(lines))

    @filter.command("星语送礼", alias={"运势送礼", "送礼"})
    async def gift_cmd(self, event: AstrMessageEvent):
        """花星尘送心意（好感度联动）：/星语送礼 [星光糖|星尘花束|星语贺卡]

        即时服务，不进背包：扣款走 ledger 的 `send:<id>`（负 delta 可审计；前缀刻意
        不用 gift:，那是星尘礼盒返利流水 `gift:back` 的地盘），
        送出后由好感度中枢把小额好感写进「该用户有记录的每个角色」（签到同款
        展开口径）。每日限 gift_daily_limit 次（默认 3），单次分值刻意压小。
        中枢不可用 / 没聊过天（无角色记录）时**不扣星尘**。
        """
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        if not bool(self._cfg("gift_enabled", True)):
            yield event.plain_result("送礼功能未开放～")
            return
        uid = str(event.get_sender_id() or "").strip()
        tz_name = str(self._cfg("timezone", "Asia/Shanghai"))
        today = fortune.local_today(tz_name)
        api = self._affinity_api()
        if api is None:
            yield event.plain_result(
                "送礼需要「萌萌好感度」插件（v0.13.0+）在线，TA 现在收不到心意～"
            )
            return
        raw = str(event.message_str or "").replace(" ", "")
        for w in ("运势送礼", "星语送礼", "/"):
            raw = raw.replace(w, "")
        gift_id = GIFT_ALIASES.get(raw.strip())
        if gift_id is None:
            lines = ["💝 可送的心意："]
            for gid, (name, price, delta) in GIFT_DEFS.items():
                _, p, d = self._gift_def(gid)
                lines.append(f"· /星语送礼 {name}：{p} 星尘，好感度 +{d}")
            used = self._gift_used_today(uid, today)
            lines.append(f"今日已送 {used}/{self._gift_daily_limit()} 次")
            yield event.plain_result("\n".join(lines))
            return
        name, price, delta = self._gift_def(gift_id)
        limit = self._gift_daily_limit()
        used = self._gift_used_today(uid, today)
        if limit <= 0 or used >= limit:
            yield event.plain_result(
                f"今天已经送过 {used} 次心意啦，感情不在多，明天再来～"
            )
            return
        balance = self._store.get_balance(uid)
        if balance < price:
            yield event.plain_result(
                f"星尘不够啦：{name} 需要 {price}，你还差 {price - balance}。"
            )
            return
        # 先扣款再送：送出失败（理论上只在竞态下发生）会全额退款，流水可审计。
        # 扣款前缀用 send: 而不是 gift:——`gift:back` 已被星尘礼盒的返利流水占用
        # （v1.11.12），前缀计数会把「开礼盒」误算进送礼次数。
        self._store.add_ledger(uid, -price, f"send:{gift_id}", today)
        try:
            result = await api.gift_to_user(
                uid,
                delta=float(delta),
                client_ref=f"gift:{today}:{used + 1}",
                evidence=json.dumps(
                    {
                        "from": PLUGIN_NAME,
                        "gift": gift_id,
                        "name": name,
                        "price": price,
                        "date": today,
                    },
                    ensure_ascii=False,
                ),
                display_name=str(event.get_sender_name() or ""),
            )
        except Exception:
            self._store.add_ledger(uid, price, f"refund:send:{gift_id}", today)
            logger.warning(f"[{PLUGIN_NAME}] 送礼调用中枢失败（已退款）\n{traceback.format_exc()}")
            yield event.plain_result("心意没能送达（中枢开小差了），星尘已原路退回～")
            return
        if not isinstance(result, dict) or result.get("status") != "ok":
            self._store.add_ledger(uid, price, f"refund:send:{gift_id}", today)
            if isinstance(result, dict) and result.get("status") == "no_role":
                yield event.plain_result(
                    "TA 还不认识你呢——先和 TA 聊聊天，下次再送吧（星尘已退回）～"
                )
            else:
                yield event.plain_result("心意没能送达，星尘已原路退回～")
            return
        lines = [
            f"{name} 已送出 · -{price} 星尘",
            f"好感度 +{delta}（心意已记进好感度档案）",
            f"今日已送 {used + 1}/{limit} 次 · 余额 {self._store.get_balance(uid)}",
        ]
        card_path = None
        if self._utility_cards_on():
            card_path = await self._utility_card_async(
                render_notice_card,
                title="心意送达",
                lines=lines,
                subtitle="萌萌星语 · 好感度联动",
                accent_hex=self._accent_hex(uid, today),
                file_key=f"{uid}_{today}_gift",
                footer="/星语送礼 看看还能送什么",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        yield event.plain_result("\n".join(lines))

    @filter.command("星语任务", alias={"运势任务", "星语成就"})
    async def task_cmd(self, event: AstrMessageEvent):
        """今日任务进度 + 等级称号 + 成就徽章（攒星尘的长期目标）。"""
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        uid = str(event.get_sender_id() or "").strip()
        today = fortune.local_today(str(self._cfg("timezone", "Asia/Shanghai")))
        stats = self._store.economy_stats(uid)
        lv = fortune.stardust_level(stats["total_earned"])
        ach = fortune.achievements(stats)
        progress = self._store.task_progress(uid, today, [r for r, _ in TASK_DEFS])
        reward = self._task_reward()
        lines = [
            f"Lv.{lv['level']} {lv['title']} · 累计获得 {stats['total_earned']}",
            f"距下一级还差 {lv['to_next']} 星尘" if lv["next"] else "已达最高等级 ✨",
            f"—— 今日任务（每项 +{reward}）——",
        ]
        for reason, desc in TASK_DEFS:
            lines.append(("✅ " if progress.get(reason) else "· ") + desc)
        lines.append(f"—— 成就徽章（{sum(1 for a in ach if a['done'])}/{len(ach)}）——")
        for a in ach:
            lines.append(("✅ " if a["done"] else "· ")
                         + f"{a['name']} {a['cur']}/{a['need']}")
        lines.append(f"当前余额 {stats['balance']} · /星语玩 把星尘花出去")
        card_path = None
        if self._utility_cards_on():
            card_path = await self._utility_card_async(
                render_notice_card,
                title="今日任务与成就",
                lines=lines,
                subtitle="萌萌星语 · 星尘 2.0",
                accent_hex=self._accent_hex(uid, today),
                file_key=f"{uid}_{today}_tasks",
                footer="等级按累计获得计算，花钱不会掉级",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        yield event.plain_result("\n".join(lines))

    @filter.command("星语星尘榜", alias={"运势星尘榜", "星尘榜"})
    async def stardust_rank_cmd(self, event: AstrMessageEvent):
        """星尘排行榜：日 / 周 / 总（只统计自然获得，管理员发放不进日周榜）。"""
        if self._store is None or not self._economy_on():
            yield event.plain_result("道具经济未开放～")
            return
        uid = str(event.get_sender_id() or "").strip()
        today = fortune.local_today(str(self._cfg("timezone", "Asia/Shanghai")))
        arg = str(event.message_str or "").replace(" ", "")
        if "周" in arg or "week" in arg.lower():
            span, key = "周", "week"
        elif "总" in arg or "all" in arg.lower():
            span, key = "总", "all"
        else:
            span, key = "日", "day"
        week_from = (
            datetime.strptime(today, "%Y-%m-%d") - timedelta(days=6)
        ).strftime("%Y-%m-%d")
        rows = self._store.stardust_ranking(key, self._rank_size(), today, week_from)
        lines = [f"{i}. {r['nickname']} · {r['total']} 星尘"
                 for i, r in enumerate(rows, 1)]
        if not lines:
            lines = ["还没有人攒到星尘，先来 /星语 抽一支吧～"]
        lines.append("（只统计自然获得：抽签 / 任务 / 礼盒）")
        card_path = None
        if self._utility_cards_on():
            card_path = await self._utility_card_async(
                render_notice_card,
                title=f"{span}星尘榜",
                lines=lines,
                subtitle="萌萌星语 · 星尘 2.0",
                accent_hex=self._accent_hex(uid, today),
                file_key=f"{today}_{key}_stardust",
                footer="/星语星尘榜 日 | 周 | 总",
            )
        if card_path:
            yield event.image_result(card_path)
            return
        yield event.plain_result("\n".join(lines))

    @filter.command("星语帮助", alias={"运势帮助"})
    async def help_cmd(self, event: AstrMessageEvent):
        """查看萌萌星语的全部指令（帮助图）"""
        data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
        font_path = self._cfg("card_font_path", "") or None
        extra_dirs = [data_dir / "fonts", Path("data/fonts")]
        signer = str(self._cfg("fortune_signer", "星语者"))
        groups = [
            ("占卜", [
                ("/星语", "抽当日专属星语签（别名 /运势 /今日运势 /占卜）"),
                ("/星语星象", "今日星象卡：农历/节气/节日 · 月相 · 本群宜忌/幸运/昨日摘要"
                              "（与每日推送同一份，不发 @）"),
                ("/星语日历 [月份]", "当月运势日历：每日吉凶与分数"),
                ("/星语原图", "引用星语卡片，单独取回 AI 底图原图"),
                ("/星语帮助", "查看本帮助图"),
            ]),
            ("群内排行", [
                ("/星语榜 [日|周]", "群成员幸运指数排行（人数可调，每行带吉凶徽章）"),
                ("/星语PK @某人", "当日幸运指数对决"),
                ("/星语开关 on|off", "群级启停（管理员）"),
            ]),
            ("星座", [
                ("/星语绑定 <MM-DD>", "绑定生日，解锁星座与生日彩蛋"),
                ("/星座 [@某人]", "查看星座与今日吉凶"),
            ]),
            ("道具经济", [
                ("/星尘", "星尘余额、背包与等级进度"),
                ("/星语商店", "道具与价格（含每日半价玩法）"),
                ("/星语购买 <名称> [数量]", "购买道具"),
                ("/星语使用 <名称>", "使用换签卡/护身符/香烛"),
                ("/星语补签", "断签 3 天内补回昨天"),
                ("/星语玩 <名称>", "星尘小玩法：小确幸签/祝福卡/礼盒（每天每项一次）"),
                ("/星语送礼 <名称>", "花星尘送心意，加好感度（星光糖/星尘花束/星语贺卡，每日限 3 次）"),
                ("/星语任务", "今日任务、星尘等级称号与成就徽章"),
                ("/星语星尘榜 [日|周|总]", "星尘获得排行"),
                ("/星语发放 @用户 <±n>", "手动调整星尘（管理员）"),
            ]),
        ]
        if render_help_card is not None:
            try:
                path = render_help_card(
                    groups, data_dir / "help",
                    font_path=font_path, extra_font_dirs=extra_dirs, signer=signer,
                    theme=str(self._cfg("card_theme", "auto")),
                )
                yield event.image_result(path)
                return
            except Exception:
                logger.error(f"[{PLUGIN_NAME}] 帮助图渲染失败，回退文本\n{traceback.format_exc()}")
        lines = ["🌙 萌萌星语 · 指令帮助"]
        for title, rows in groups:
            lines.append(f"—— {title} ——")
            lines += [f"{cmd}　{desc}" for cmd, desc in rows]
        yield event.plain_result("\n".join(lines))

    @filter.regex(r"^[^\s/]+", priority=5)
    async def no_prefix_cmd(self, event: AstrMessageEvent):
        """群内免斜杠指令入口（command_no_prefix 开启时生效，分派到原指令方法）。"""
        if not bool(self._cfg("command_no_prefix", False)):
            return
        # 已由 AstrBot 的 CommandFilter 接管的情况（/ 前缀、@bot、私聊免前缀）不重复触发
        if event.is_at_or_wake_command:
            return
        text = str(event.get_message_str() or "").strip()
        head = text.split(None, 1)[0] if text else ""
        entry = NO_PREFIX_MAP.get(head)
        if entry is None:
            return
        method, admin_only = entry
        if admin_only and not event.is_admin():
            return
        handler = getattr(self, method, None)
        if handler is None:
            return
        # 各指令方法自行从 event.message_str 剥离命令词取参数，这里保持原文不动
        async for item in handler(event):
            yield item
