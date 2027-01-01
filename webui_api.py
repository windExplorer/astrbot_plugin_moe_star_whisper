# -*- coding: utf-8 -*-
"""调试面板后端（AstrBot 插件 Page 的桥接 API，M7.5）。

路由前缀 ``/astrbot_plugin_moe_star_whisper``，前端经
``window.AstrBotPluginPage.apiGet/apiPost`` 调用（Dashboard 登录墙内，
沿 user_gateway 控制台同一套访问口径：仅管理员账号使用）。

返回信封遵循 AstrBot 桥接约定（Dashboard 会剥一层 data、status=error 抛错）：
  成功 → {"status": "ok", "data": ...}
  失败 → {"status": "error", "message": "..."}
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import traceback
from datetime import timedelta
from pathlib import Path

try:  # AstrBot 运行期
    from astrbot.api import logger
except Exception:  # pragma: no cover - 本地平铺调试（无 astrbot 运行时）
    import logging

    logger = logging.getLogger("moe_star_whisper")

try:  # quart 是 AstrBot 的运行期依赖
    from quart import request
except Exception:  # pragma: no cover
    request = None  # type: ignore

try:  # 与 main.py 同样的双形态导入（包内正常加载 / 平铺调试）
    from . import festival, fortune
except ImportError:  # pragma: no cover - 本地平铺调试
    import festival  # type: ignore
    import fortune  # type: ignore

ROUTE_PREFIX = "/astrbot_plugin_moe_star_whisper"
PLUGIN_NAME = "astrbot_plugin_moe_star_whisper"
SCHEMA_FILE = "_conf_schema.json"


def ok(data=None) -> dict:
    return {"status": "ok", "data": data if data is not None else {}}


def err(message: str) -> dict:
    return {"status": "error", "message": str(message)}


def _q(name: str, default=None):
    if request is None:
        return default
    try:
        return request.args.get(name, default)
    except Exception:
        return default


async def _body() -> dict:
    if request is None:
        return {}
    try:
        data = await request.get_json(silent=True)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


async def _uid_of() -> str:
    """uid：query 优先，body 兜底（GET/POST 双通道）。"""
    uid = str(_q("uid", "") or "").strip()
    if uid:
        return uid
    body = await _body()
    return str(body.get("uid", "") or "").strip()


def _today(plugin) -> str:
    return fortune.local_today(str(plugin._cfg("timezone", "Asia/Shanghai")))


def _salt(plugin) -> str:
    return str(plugin._cfg("salt", "moe-star-whisper"))


def _fortune_summary(row) -> dict:
    payload = (row or {}).get("payload") or {}
    # card_path 权威来源是 fortunes 行内的独立列；payload 里的同名键仅作旧数据兜底
    card_path = str((row or {}).get("card_path") or payload.get("card_path") or "")
    return {
        "grade": payload.get("grade_display") or payload.get("grade", "？"),
        "score": payload.get("score"),
        "streak": payload.get("streak"),
        "sign_text": payload.get("sign_text", ""),
        "signer": payload.get("lucky_item"),
        "lucky_color": (payload.get("lucky_color") or {}).get("name", ""),
        "card_path": card_path,
        "group_id": str((row or {}).get("group_id") or ""),
        "group_name": str((row or {}).get("group_name") or ""),
        "has_card": bool(card_path) and Path(card_path).exists(),
        "reroll_count": int(payload.get("reroll_count", 0) or 0),
        "llm_used": bool(payload.get("llm_used")),
        "llm_note": str(payload.get("llm_note") or ""),
    }


def _last_ok_bg(plugin, uid: str, date: str):
    """当日 draw_jobs 里最近一次成功的 AI 底图（重绘/重抽复用）。"""
    try:
        for job in reversed(plugin._store.get_draw_jobs(uid, date)):
            p = job.get("image_path") or ""
            if job.get("status") == "ok" and p and Path(p).exists():
                return p
    except Exception:
        pass
    return None


def _remove_card(plugin, row) -> None:
    card_file = str(
        (row or {}).get("card_path")
        or ((row or {}).get("payload") or {}).get("card_path")
        or ""
    )
    if card_file and Path(card_file).exists():
        try:
            Path(card_file).unlink()
        except Exception:
            pass


# ---------- 图卡取图（v1.14.0：控制台看大图） ----------
# ⚠️ 前端在 sandbox iframe 里，既读不到服务器本地路径，也没有带鉴权的静态文件 URL
# （card_path 是服务器磁盘绝对路径）。因此唯一的取图方式是走桥接 API 回传 base64。
# 安全口径：前端只传 uid + date，路径一律从 fortunes 行里的 card_path 取，
# 绝不接收前端传来的文件路径；非图片后缀 / 超大文件一律拒绝。
_CARD_MIMES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif",
}
_CARD_MAX_BYTES = 24 * 1024 * 1024


def _card_path_of(row) -> str:
    """卡路径权威来源同 _fortune_summary：行内列优先，payload 仅兼容旧数据。"""
    return str(
        (row or {}).get("card_path")
        or ((row or {}).get("payload") or {}).get("card_path")
        or ""
    )


def _card_image_core(store, uid: str, date: str, thumb: bool = False) -> dict:
    """按 uid + 日期从库里定位图卡并读成 data URL 素材（可 JPEG 缩略）。"""
    uid = str(uid or "").strip()
    date = str(date or "").strip()
    if not uid or len(uid) > 64 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
        return err("参数不合法（需要 uid 与 YYYY-MM-DD 日期）")
    try:
        row = store.get_fortune(uid, date)
    except Exception:
        return err("读取签记录失败")
    card = _card_path_of(row)
    if not card:
        return err("这条签没有生成图卡")
    path = Path(card)
    mime = _CARD_MIMES.get(path.suffix.lower())
    if mime is None or not path.is_file():
        return err("图卡文件不存在或格式不支持")
    try:
        if path.stat().st_size > _CARD_MAX_BYTES:
            return err("图卡文件过大，暂不展示")
        raw = path.read_bytes()
    except OSError:
        return err("读取图卡文件失败")
    if thumb:
        # 今日签文内嵌预览用小图，避免一张 1024x1536 PNG 占满桥接通道；
        # Pillow 缺席或图片损坏时退回原图，不让预览整块失效。
        try:
            from PIL import Image

            with Image.open(io.BytesIO(raw)) as img:
                img.thumbnail((420, 840))
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=82)
                raw = buf.getvalue()
                mime = "image/jpeg"
        except Exception:
            pass
    return ok({"mime": mime, "data": base64.b64encode(raw).decode("ascii"),
               "bytes": len(raw)})


# ---------------------------------------------------------------------- #
# handlers：签名 fn(plugin) -> dict（经 _bind 包装，异常转 err 信封）
# ---------------------------------------------------------------------- #

def _debug_state_core(store, cfg_get, uid: str, date: str) -> dict:
    """state 业务核心（参数齐备后的纯逻辑，便于脱离 quart 直测）。"""
    row = store.get_fortune(uid, date)
    profile = store.get_profile(uid) or {}
    jobs = []
    for job in store.get_draw_jobs(uid, date)[-10:]:
        jobs.append({
            "id": job.get("id"),
            "status": job.get("status"),
            "workflow": job.get("workflow") or "",
            "error": (job.get("error") or "")[:120],
            "duration_ms": job.get("duration_ms"),
            "scene": job.get("scene") or "tarot",
            "image_path": job.get("image_path") or "",
        })
    return ok({
        "uid": uid,
        "date": date,
        "fortune": _fortune_summary(row) if row else None,
        "profile": {
            "constellation": profile.get("constellation") or "",
            "birthday": profile.get("birthday") or "",
            "streak": profile.get("streak") or 0,
            "max_streak": profile.get("max_streak") or 0,
            "last_draw_date": profile.get("last_draw_date") or "",
        },
        "balance": store.get_balance(uid),
        "items": {item_id: store.get_item(uid, item_id) for item_id in
                  ("reroll", "amulet", "streak_guard", "candle")},
        "draw_jobs": jobs,
        "config": {key: cfg_get(key, "") for key in
                   ("draw_enabled", "llm_enabled", "output_mode", "card_theme",
                    "economy_enabled", "daily_push_enabled", "daily_push_time",
                    "draw_workflow", "draw_prompt_lang", "draw_prompt_format")},
    })


def _debug_reset_core(store, uid: str, date: str) -> dict:
    row = store.get_fortune(uid, date)
    if row is None:
        return err("该用户今天还没有签记录")
    _remove_card(None, row)
    store.delete_fortune(uid, date)
    return ok({"deleted": True, "uid": uid, "date": date,
               "note": "已清除；下次抽签会自动换一颗种子，得到新的运势"})


async def h_debug_state(plugin) -> dict:
    """调试面板状态：某 uid 的今日签/档案/背包/绘图任务/关键配置。"""
    if plugin._store is None:
        return err("插件未初始化完成")
    uid = await _uid_of()
    if not uid:
        return err("缺少 uid（要调试的 QQ 号）")
    plugin._store.record_debug_uid(uid)
    state = _debug_state_core(plugin._store, plugin._cfg, uid, _today(plugin))
    if state.get("status") == "ok":
        state["data"]["recent_uids"] = plugin._store.list_debug_uids()
    return state


async def h_debug_history(plugin) -> dict:
    """最近调试过的 QQ 号（面板历史标签）。"""
    if plugin._store is None:
        return err("插件未初始化完成")
    return ok({"recent_uids": plugin._store.list_debug_uids()})


async def h_debug_redraw(plugin) -> dict:
    """重抽：换种子重算运势 + LLM 签文 + 重渲染卡（复用当日成功 AI 底图）。

    说明：WebUI 触发没有聊天事件，无法新绘萌绘底图；底图复用当日
    draw_jobs 的成功记录或默认幸运色渐变。AI 底图新绘请在聊天内抽签触发。
    """
    if plugin._store is None:
        return err("插件未初始化完成")
    uid = await _uid_of()
    if not uid:
        return err("缺少 uid")
    plugin._store.record_debug_uid(uid)
    date = _today(plugin)
    existing = plugin._store.get_fortune(uid, date)
    if existing is None:
        return err("该用户今天还没有签记录，请先在聊天里 /运势 抽一支")
    payload = existing.get("payload") or {}
    result = plugin._roll_daily(
        uid, date, _salt(plugin), plugin._store.get_profile(uid) or {},
        streak=int(payload.get("streak") or 1),
    )
    # v1.12.6：重抽不发新星尘（种子序号 ≥1），好感度折算按当日流水合计如实
    # 展示——与聊天内 /星语 重抽同口径，调试时卡面才能看到真实效果；
    # 只是展示值，中枢同步按天幂等，不会重复加分
    _gain = await plugin._affinity_gain_estimate(result, uid)
    if _gain is not None:
        result["affinity_gain"] = _gain
    await plugin._try_llm_sign(result)
    bg = _last_ok_bg(plugin, uid, date)
    avatar_bytes = await plugin._fetch_avatar_bytes(uid)
    card_path = await asyncio.to_thread(
        plugin._try_render_card,
        result, uid,
        nickname=existing.get("nickname") or "", avatar_bytes=avatar_bytes,
        bg_image=bg,
    )
    plugin._store.update_fortune_payload(uid, date, result, card_path or "")
    return ok({
        "fortune": _fortune_summary({"payload": result, "nickname": existing.get("nickname"),
                                     "card_path": card_path or ""}),
        "card_path": card_path or "",
        "ai_bg_reused": bool(bg),
        "note": "重抽不含新绘 AI 底图（WebUI 无聊天事件），底图为复用或默认渐变",
    })


async def h_debug_rerender(plugin) -> dict:
    """重绘：不重抽，按已存 payload 重渲染卡面（改 card.py 样式后看效果）。"""
    if plugin._store is None:
        return err("插件未初始化完成")
    uid = await _uid_of()
    if not uid:
        return err("缺少 uid")
    plugin._store.record_debug_uid(uid)
    date = _today(plugin)
    row = plugin._store.get_fortune(uid, date)
    if row is None:
        return err("该用户今天还没有签记录")
    payload = row.get("payload") or {}
    # v1.12.6：payload 是旧版存的（或重抽前没有该字段）时补一次折算估计，
    # 让「改样式后看效果」的预览也能看到好感度行的真实排版；payload 已有
    # 该字段则原样用，重绘始终忠实于已存数据
    if "affinity_gain" not in payload:
        _gain = await plugin._affinity_gain_estimate(payload, uid)
        if _gain is not None:
            payload = dict(payload, affinity_gain=_gain)
    bg = _last_ok_bg(plugin, uid, date)
    avatar_bytes = await plugin._fetch_avatar_bytes(uid)
    card_path = await asyncio.to_thread(
        plugin._try_render_card,
        payload, uid,
        nickname=row.get("nickname") or "", avatar_bytes=avatar_bytes,
        bg_image=bg,
    )
    if not card_path:
        return err("重绘失败（渲染抛错），详情见 AstrBot 日志")
    plugin._store.update_fortune_payload(uid, date, payload, card_path)
    return ok({"fortune": _fortune_summary(row), "card_path": card_path, "ai_bg_reused": bool(bg)})


async def h_debug_reset(plugin) -> dict:
    """重置：删除某 uid 的今日签记录与卡文件（仅测试用）。

    星尘流水与档案不动：首抽星尘/档位加成保留在账上，重抽因种子序号 ≥1
    不再发新星尘（v1.3.1 起），好感度在中枢侧、幂等键按天，完全不受影响。
    """
    if plugin._store is None:
        return err("插件未初始化完成")
    uid = await _uid_of()
    if not uid:
        return err("缺少 uid")
    plugin._store.record_debug_uid(uid)
    return _debug_reset_core(plugin._store, uid, _today(plugin))


# ---------------------------------------------------------------------- #
# 控制台（v1.9.0）：总览 / 抽签记录 / 数据统计 / 用户查询 / 配置读写
#
# 口径与前缀：
#   * 路由仍挂在 ROUTE_PREFIX 下（前端 apiGet 传「不带前导斜杠、不带插件名」的
#     端点，如 "overview"、"config"，由 Dashboard 拼 /api/v1/plugins/extensions/…）。
#   * 「近 N 天」区间一律按插件配置时区推导，起始日含今天。
#   * 聚合口径写在 store.py 的「统计与面板查询」一节。
# ---------------------------------------------------------------------- #

GRADE_ORDER = ("大吉", "吉", "中吉", "小吉", "凶", "大凶")


def _plugin_dir() -> Path:
    return Path(__file__).resolve().parent


def _plugin_version() -> str:
    """metadata.yaml 的 version（唯一版本来源）；读取失败返回空串。"""
    try:
        text = (_plugin_dir() / "metadata.yaml").read_text(encoding="utf-8")
    except Exception:
        return ""
    m = re.search(r"(?m)^\s*version:\s*v?([0-9][^\s#]*)", text)
    return m.group(1).strip() if m else ""


def _load_schema() -> dict:
    """插件自己的 _conf_schema.json —— 配置页字段与类型的唯一来源。"""
    try:
        data = json.loads((_plugin_dir() / SCHEMA_FILE).read_text(encoding="utf-8"))
    except Exception:
        logger.warning(f"[{PLUGIN_NAME}] 读取 {SCHEMA_FILE} 失败，配置页不可用")
        return {}
    return data if isinstance(data, dict) else {}


def _days_from(tz_name: str, days: int) -> str:
    """近 N 天区间的起始日期（含今天）。"""
    d = fortune.now_in(tz_name)
    return (d - timedelta(days=max(0, int(days) - 1))).strftime("%Y-%m-%d")


def _tz_of(plugin) -> str:
    return str(plugin._cfg("timezone", "Asia/Shanghai"))


# ---------- 总览 ----------

def _overview_core(store, cfg_get, tz_name: str, days: int = 14) -> dict:
    """总览核心（参数齐备后的纯逻辑，便于脱离 quart 直测）。"""
    today = fortune.local_today(tz_name)
    date_from = _days_from(tz_name, days)
    return ok({
        "version": _plugin_version(),
        "today": today,
        "range_from": date_from,
        "totals": store.stats_totals(),
        "day": store.stats_day(today),
        "trend": store.stats_trend(date_from),
        "grades": store.stats_grades(date_from),
        "recent": store.list_records(page=1, size=10)["rows"],
        # 带头像/昵称的用户列表（与「用户查询」页同一份数据，取最近活跃 12 人）
        "recent_users": store.list_users(page=1, size=12, order="last")["rows"],
        "counts": store.count_all(),
        # v1.11.12：总览原来只给「ledger 有多少笔流水」，标签却写「累计星尘」，
        # 口径对不上；这里补真实的累计发放/消耗金额。
        "stardust": _safe_stardust_totals(store),
        "switches": {
            "timezone": cfg_get("timezone", ""),
            "output_mode": cfg_get("output_mode", ""),
            "economy_enabled": cfg_get("economy_enabled", False),
            "llm_enabled": cfg_get("llm_enabled", False),
            "draw_enabled": cfg_get("draw_enabled", False),
            "daily_push_enabled": cfg_get("daily_push_enabled", False),
            "daily_push_time": cfg_get("daily_push_time", ""),
            "draw_workflow": cfg_get("draw_workflow", ""),
        },
    })


async def h_overview(plugin) -> dict:
    if plugin._store is None:
        return err("插件未初始化完成")
    try:
        days = int(_q("days", 14) or 14)
    except (TypeError, ValueError):
        days = 14
    # v1.11.10：统计类 core 会连做十几次聚合查询 + 全表 payload 解析，
    # 放工作线程，避免一次面板刷新独占整个事件循环（Store 已加 RLock）。
    return await asyncio.to_thread(
        _overview_core, plugin._store, plugin._cfg, _tz_of(plugin), max(3, min(days, 180)))


async def h_affinity_status(plugin) -> dict:
    """好感度联动状态卡（v1.12.3）：中枢在不在、系数、今日送礼/档位加成次数。

    中枢未装时 installed=False，前端显示「未联动」；系数经契约 sync_info 实时读
    （口径与卡面预计值同源），旧版中枢没有该方法时 scale=None。
    """
    if plugin._store is None:
        return err("插件未初始化完成")
    api = plugin._affinity_api()
    api_version = ""
    scale = None
    if api is not None:
        api_version = str(getattr(api, "API_VERSION", "") or "")
        info_fn = getattr(api, "sync_info", None)
        if info_fn is not None:
            try:
                info = await info_fn()
                if isinstance(info, dict) and info.get("status") == "ok" and info.get("enabled"):
                    scale = float(info.get("scale") or 0.0)
            except Exception:
                scale = None
    today = fortune.local_today(_tz_of(plugin))
    counts = await asyncio.to_thread(plugin._store.day_link_counts, today)
    return ok({
        "installed": api is not None,
        "api_version": api_version,
        "scale": scale,
        "gift_today": int(counts["gift"]),
        "tier_today": int(counts["tier"]),
        "gift_enabled": bool(plugin._cfg("gift_enabled", True)),
        "tier_bonus_enabled": bool(plugin._cfg("tier_bonus_enabled", True)),
    })


# ---------- 每日推送面板（v1.10.26） ----------

def _push_log_core(plugin, page=1, size=8, kind="") -> dict:
    """「每日推送」面板核心：实时状态 + 目标群 + 推送事件（push_log 表，持久化）。

    状态是**现场重算**的（开关/时刻/下次推送/目标群直接读当前值，与推送循环同一口径：
    `_next_push_delay` 算下次时刻、`list_active_group_ids(7)` - 停用群算目标）；
    事件读自库表 push_log（环形保留最近 500 条，重启不丢，v1.11.1），**分页**：
    首页面板只要最近几条（size 小），完整日志在「推送记录」页的「事件日志」标签
    里分页翻（v1.11.5，用户反馈首页别越堆越长）。
    Store 事件方法缺失（热更过渡期的旧实例）时回落内存兜底缓冲。
    """
    try:
        page = max(1, int(page))
    except (TypeError, ValueError):
        page = 1
    try:
        size = max(1, min(int(size), 200))
    except (TypeError, ValueError):
        size = 8
    tz_name = str(plugin._cfg("timezone", "Asia/Shanghai"))
    enabled = bool(plugin._cfg("daily_push_enabled", False))
    push_time = str(plugin._cfg("daily_push_time", "08:00") or "08:00")
    next_at = ""
    wait_seconds = -1
    try:
        wait_seconds = float(plugin._next_push_delay())
        next_at = (fortune.now_in(tz_name) + timedelta(seconds=wait_seconds)).strftime(
            "%m-%d %H:%M"
        )
    except Exception:
        pass
    targets: list[dict] = []
    disabled_active = 0
    # 群号 -> 群名（来自 fortunes 的群名快照，与记录页下拉同一来源）；取不到群名不碍事
    group_names: dict = {}
    try:
        try:
            group_names = {
                str(g.get("group_id") or ""): str(g.get("group_name") or "")
                for g in plugin._store.list_groups(500)
                if g.get("group_id")
            }
        except Exception:
            group_names = {}
        disabled = plugin._disabled_groups()
        for g, p in plugin._store.list_active_group_ids(7):
            if g in disabled:
                disabled_active += 1
                continue
            targets.append({
                "group_id": g, "platform": p or "", "sendable": bool(p),
                "group_name": group_names.get(str(g), ""),
            })
    except Exception:
        pass
    # 事件读库（最新在前，分页）；detail JSON 解回事件字段（gid/targets/error 等）
    events: list[dict] = []
    events_meta = {"total": 0, "page": page, "size": size}
    try:
        data = plugin._store.list_push_events(page=page, size=size, kind=kind)
        events_meta = {"total": data["total"], "page": data["page"], "size": data["size"]}
        for row in data["rows"]:
            ev = {
                "ts": row.get("ts") or "",
                "kind": row.get("kind") or "",
                "message": row.get("message") or "",
            }
            try:
                extra = json.loads(row.get("detail") or "")
                if isinstance(extra, dict):
                    ev.update(extra)
            except Exception:
                pass
            events.append(ev)
    except Exception:
        # 热更过渡期旧 Store 实例没有新签名：回落内存兜底缓冲（只给第一页）
        rows = list(getattr(plugin, "_push_log", None) or [])[-size:]
        rows.reverse()
        events = rows
        events_meta = {"total": len(events), "page": 1, "size": size}
    return ok({
        "enabled": enabled,
        "push_time": push_time,
        "timezone": tz_name,
        "next_at": next_at,
        "wait_seconds": int(wait_seconds) if wait_seconds >= 0 else -1,
        "targets": targets,
        "disabled_active": disabled_active,
        "group_names": group_names,
        "events": events,
        "events_meta": events_meta,
    })


async def h_push_log(plugin) -> dict:
    """「每日推送」面板：开关/推送时刻/下次推送/目标群与推送事件（分页）。

    首页面板传小 size（只看最近几条）；「推送记录」页的「事件日志」标签传
    page/size 翻页（表最多留 500 条，环形清理，不会无限增长）。
    """
    if plugin._store is None:
        return err("插件未初始化完成")
    return await asyncio.to_thread(
        _push_log_core,
        plugin, page=_q("page", 1), size=_q("size", 8), kind=_q("kind", ""),
    )


def _push_history_core(store, tz_name: str, page=1, size=20, group_id="", days=0) -> dict:
    """推送留档核心（参数齐备后的纯逻辑，便于脱离 quart 直测）。"""
    try:
        page = max(1, int(page))
    except (TypeError, ValueError):
        page = 1
    try:
        size = max(1, min(int(size), 100))
    except (TypeError, ValueError):
        size = 20
    try:
        days_int = int(days or 0)
    except (TypeError, ValueError):
        days_int = 0
    date_from = _days_from(tz_name, days_int) if days_int else ""
    data = store.list_push_history(
        page=page, size=size, group_id=str(group_id or ""), date_from=date_from,
    )
    try:
        names = store.group_names() or {}
    except Exception:
        names = {}
    rows = []
    for r in data["rows"]:
        r = dict(r)
        gid = str(r.get("group_id") or "")
        r["group_name"] = names.get(gid, "")
        card = str(r.get("card_path") or "")
        r["has_card"] = bool(card) and Path(card).exists()
        rows.append(r)
    return ok({
        "history": data,
        "rows": rows,
        "groups": store.list_groups(200),
        "filters": {"days": days_int, "date_from": date_from, "group_id": str(group_id or "")},
        "today": fortune.local_today(tz_name),
    })


async def h_push_history(plugin) -> dict:
    """推送记录：每日推送的永久留档（一群一天一条，卡文件长期在盘）。"""
    if plugin._store is None:
        return err("插件未初始化完成")
    return await asyncio.to_thread(
        _push_history_core,
        plugin._store, _tz_of(plugin),
        page=_q("page", 1), size=_q("size", 20),
        group_id=_q("group_id", ""), days=_q("days", 0),
    )


# ---------- 抽签记录 ----------

def _records_core(store, tz_name: str, page=1, size=20, days=0, date_from="",
                  date_to="", grade="", group_id="", keyword="") -> dict:
    try:
        page = max(1, int(page))
    except (TypeError, ValueError):
        page = 1
    try:
        size = max(1, min(int(size), 100))
    except (TypeError, ValueError):
        size = 20
    if days and not date_from:
        date_from = _days_from(tz_name, int(days))
    data = store.list_records(
        page=page, size=size, date_from=str(date_from or ""), date_to=str(date_to or ""),
        grade=str(grade or ""), group_id=str(group_id or ""), keyword=str(keyword or ""),
    )
    return ok({
        "records": data,
        "groups": store.list_groups(200),
        "grades": list(GRADE_ORDER),
        "filters": {
            "days": int(days or 0), "date_from": date_from, "date_to": date_to,
            "grade": grade, "group_id": group_id, "keyword": keyword,
        },
        "today": fortune.local_today(tz_name),
    })


async def h_records(plugin) -> dict:
    if plugin._store is None:
        return err("插件未初始化完成")
    days = _q("days", "0") or "0"
    try:
        days_int = int(days)
    except (TypeError, ValueError):
        days_int = 0
    return await asyncio.to_thread(
        _records_core,
        plugin._store, _tz_of(plugin),
        page=_q("page", 1), size=_q("size", 20), days=days_int,
        date_from=_q("date_from", ""), date_to=_q("date_to", ""),
        grade=_q("grade", ""), group_id=_q("group_id", ""), keyword=_q("q", ""),
    )


async def h_card(plugin) -> dict:
    """图卡原图/缩略图：uid + date 定位库内记录，回 base64（sandbox iframe 取图唯一路径）。"""
    if plugin._store is None:
        return err("插件未初始化完成")
    thumb = str(_q("thumb", "") or "").strip().lower() in ("1", "true", "yes")
    return await asyncio.to_thread(
        _card_image_core, plugin._store,
        _q("uid", ""), _q("date", ""), thumb,
    )


def _users_core(store, page=1, size=24, keyword: str = "", order: str = "last") -> dict:
    """抽过签的用户列表（头像/昵称/QQ/抽签天数/最近与首次日期），支持搜索与排序。

    order: last（最近活跃，默认）/ draws（抽签最多）/ score（均分最高）
    """
    order = str(order or "last")
    if order not in ("last", "draws", "score"):
        order = "last"
    data = store.list_users(page=page, size=size, keyword=str(keyword or ""), order=order)
    return ok({"users": data, "keyword": str(keyword or ""), "order": order})


async def h_users(plugin) -> dict:
    """抽过签的用户列表（控制台「用户查询」页顶部列表）。"""
    if plugin._store is None:
        return err("插件未初始化完成")
    return await asyncio.to_thread(
        _users_core,
        plugin._store,
        page=_q("page", 1), size=_q("size", 24),
        keyword=_q("q", ""), order=_q("order", "last"),
    )


# ---------- 数据统计 ----------

def _group_share(groups: list, top: int = 8) -> list[dict]:
    """群聊抽签占比（供饼图）：Top N + 其他群。

    口径：每条 fortunes 记录即「用户当天第一次抽签所在的群」
    （主键 user_id+date + INSERT OR IGNORE，换签不改群），故不会重复计算。
    """
    rows = sorted(groups, key=lambda g: -int(g.get("draws") or 0))
    head = rows[:top]
    rest = sum(int(g.get("draws") or 0) for g in rows[top:])
    out = [{"name": g.get("group_name") or g.get("group_id"), "value": int(g.get("draws") or 0)} for g in head]
    if rest:
        out.append({"name": "其他群", "value": rest})
    return out


def _stats_core(store, tz_name: str, days: int = 30) -> dict:
    date_from = _days_from(tz_name, days)
    payload = store.stats_payload(date_from)
    groups_all = store.stats_groups(date_from, 100)
    return ok({
        "days": int(days),
        "range_from": date_from,
        "range_to": fortune.local_today(tz_name),
        "trend": store.stats_trend(date_from),
        "grades": store.stats_grades(date_from),
        "grades_all": store.stats_grades(""),
        "grade_daily": store.stats_grade_daily(date_from),
        "hours": store.stats_hours(date_from),
        "groups": groups_all[:10],
        "groups_all": groups_all,
        "group_share": _group_share(groups_all),
        "private": store.stats_private(date_from),
        "jobs": store.stats_jobs(date_from),
        "ledger": store.stats_ledger(date_from),
        "dims": payload["dims"],
        "dims_sampled": payload["sampled"],
        "lucky_items": payload["items"],
        "lucky_colors": payload["colors"],
        "constellations": payload["constellations"],
        "streaks": payload["streaks"],
    })


async def h_stats(plugin) -> dict:
    if plugin._store is None:
        return err("插件未初始化完成")
    try:
        days = int(_q("days", 30) or 30)
    except (TypeError, ValueError):
        days = 30
    return await asyncio.to_thread(
        _stats_core, plugin._store, _tz_of(plugin), max(1, min(days, 365)))


# ---------- 用户查询 ----------

def _profile_summary(profile: dict) -> dict:
    return {
        "constellation": profile.get("constellation") or "",
        "birthday": profile.get("birthday") or "",
        "streak": int(profile.get("streak") or 0),
        "max_streak": int(profile.get("max_streak") or 0),
        "last_draw_date": profile.get("last_draw_date") or "",
        "nickname": profile.get("nickname") or "",
        "seed_nonce": int(profile.get("seed_nonce") or 0),
    }


# 每日任务的三个 reason（与 main.TASK_DEFS 对应；这里不 import main 避免循环依赖）
_TASK_REASONS = ("task:calendar", "task:rank", "task:star")


def _safe_stardust_totals(store) -> dict:
    """累计发放/消耗；老版本 Store 或测试桩缺方法时返回 0，不让总览 500。"""
    try:
        agg = store.stats_ledger("")
        return {"income": int(agg.get("income") or 0),
                "spend": int(agg.get("spend") or 0)}
    except Exception:
        return {"income": 0, "spend": 0}


def _economy_view(store, uid: str, today: str) -> dict:
    """用户详情的星尘 2.0 视图：指标 / 等级 / 成就 / 今日任务。"""
    try:
        stats = store.economy_stats(uid)
        ach = fortune.achievements(stats)
        tasks = store.task_progress(uid, today, _TASK_REASONS)
        return {
            "stats": stats,
            "level": fortune.stardust_level(stats["total_earned"]),
            "achievements": ach,
            "done_achievements": sum(1 for a in ach if a["done"]),
            "tasks": tasks,
            "tasks_done": sum(1 for v in tasks.values() if v),
            "tasks_total": len(_TASK_REASONS),
        }
    except Exception:
        return {"stats": {}, "level": fortune.stardust_level(0),
                "achievements": fortune.achievements({}),
                "done_achievements": 0, "tasks": {},
                "tasks_done": 0, "tasks_total": len(_TASK_REASONS)}


def _user_core(store, cfg_get, tz_name: str, uid: str, months: int = 3) -> dict:
    today = fortune.local_today(tz_name)
    row = store.get_fortune(uid, today)
    profile = store.get_profile(uid) or {}

    months = max(1, min(int(months), 12))
    prefixes: list[str] = []
    cursor = fortune.now_in(tz_name)
    for _ in range(months):
        prefixes.append(cursor.strftime("%Y-%m"))
        cursor = cursor.replace(day=1) - timedelta(days=1)
    calendar: list[dict] = []
    for pfx in reversed(prefixes):
        for day in store.month_fortunes(uid, pfx):
            # 日历格子要能点开图卡：带上 has_card，老 Store 实例没这字段时回落空
            calendar.append({
                "date": day["date"], "grade": day["grade"], "score": day["score"],
                "has_card": bool(day.get("has_card") or day.get("card_path")),
            })

    jobs = []
    for job in store.get_draw_jobs(uid, today)[-10:]:
        jobs.append({
            "id": job.get("id"),
            "status": job.get("status"),
            "workflow": job.get("workflow") or "",
            "error": (job.get("error") or "")[:120],
            "duration_ms": job.get("duration_ms"),
            "scene": job.get("scene") or "tarot",
            "image_path": job.get("image_path") or "",
        })
    return ok({
        "uid": uid,
        "today": today,
        "nickname": row.get("nickname") if row else store.last_nickname(uid),
        "last_group_id": (row or {}).get("group_id") or "",
        "last_group_name": (row or {}).get("group_name") or "",
        "fortune": _fortune_summary(row) if row else None,
        "profile": _profile_summary(profile),
        "balance": store.get_balance(uid),
        "items": {item_id: store.get_item(uid, item_id) for item_id in
                  ("reroll", "amulet", "streak_guard", "candle")},
        "economy": _economy_view(store, uid, today),
        "draw_jobs": jobs,
        "history": store.user_history(uid, 60),
        "ledger": store.user_ledger(uid, 30),
        "calendar": calendar,
        "config": {key: cfg_get(key, "") for key in
                   ("draw_enabled", "llm_enabled", "output_mode",
                    "economy_enabled", "daily_push_enabled")},
    })


async def h_user(plugin) -> dict:
    if plugin._store is None:
        return err("插件未初始化完成")
    uid = await _uid_of()
    if not uid:
        return err("缺少 uid（要查询的 QQ 号）")
    plugin._store.record_debug_uid(uid)
    months = _q("months", "3") or "3"
    try:
        months_int = int(months)
    except (TypeError, ValueError):
        months_int = 3
    state = await asyncio.to_thread(
        _user_core, plugin._store, plugin._cfg, _tz_of(plugin), uid, months_int)
    if state.get("status") == "ok":
        state["data"]["recent_uids"] = plugin._store.list_debug_uids()
    return state


# ---------- 配置读写 ----------

# 不可信值一律丢弃的哨兵：绝不像 box v0.12.7 那样把 None 变成 False/[]（那会一次保存清空配置）
_SKIP = object()


def _config_values(plugin, schema: dict) -> dict:
    """按 schema 键取当前生效值（config 缺失时回落 schema 默认值）。"""
    cfg = getattr(plugin, "config", None)
    values = {}
    for key, meta in schema.items():
        default = meta.get("default") if isinstance(meta, dict) else None
        current = default
        if cfg is not None:
            try:
                got = cfg.get(key, None)
            except Exception:
                got = None
            if got is not None:
                current = got
        values[key] = current
    return values


def _coerce_by_schema(value, meta):
    """按 schema 的 type/options/slider 转换前端提交值；不可信时返回 _SKIP。"""
    if not isinstance(meta, dict):
        return _SKIP
    if value is None:  # ⚠️ 关键防御：None 绝不落成 False/0/""
        return _SKIP
    kind = str(meta.get("type") or "string").strip().lower()
    try:
        if kind == "bool":
            if isinstance(value, bool):
                return value
            if isinstance(value, (int, float)):
                return bool(int(value))
            text = str(value).strip().lower()
            if text in ("1", "true", "yes", "on", "开", "是"):
                return True
            if text in ("0", "false", "no", "off", "关", "否"):
                return False
            return _SKIP
        if kind == "int":
            num = int(value) if isinstance(value, (int, float)) else int(float(str(value).strip()))
            slider = meta.get("slider") if isinstance(meta.get("slider"), dict) else {}
            if slider.get("min") is not None:
                num = max(int(slider["min"]), num)
            if slider.get("max") is not None:
                num = min(int(slider["max"]), num)
            return num
        if kind == "float":
            return float(value)
        if kind in ("string", "text"):
            text = str(value)
            options = meta.get("options")
            if isinstance(options, list) and options:
                if text not in [str(o) for o in options]:
                    return _SKIP  # 枚举外的值拒绝，避免写坏下游分支
            return text
        if kind == "dict":
            if not isinstance(value, dict):
                return _SKIP
            out = {}
            for k, v in value.items():
                if v is None or str(k).strip() == "":
                    continue
                try:
                    out[str(k)] = int(v)
                except (TypeError, ValueError):
                    try:
                        out[str(k)] = float(v)
                    except (TypeError, ValueError):
                        # v1.11.10：本插件的 dict 键（grade_weights / item_prices）
                        # 全是数值，非数值以前被原样写成 str，读取端 int() 直接炸。
                        # 直接丢弃这一项，保留配置里的原值（不写脏数据）。
                        continue
            return out
        if kind == "list":
            items = value
            if isinstance(items, str):
                items = [s for s in items.replace("，", ",").split(",")]
            if not isinstance(items, (list, tuple)):
                return _SKIP
            return [str(v).strip() for v in items if str(v).strip()]
    except (TypeError, ValueError):
        return _SKIP
    return _SKIP


def _config_get_core(plugin) -> dict:
    schema = _load_schema()
    cfg = getattr(plugin, "config", None)
    return ok({
        "schema": schema,
        "values": _config_values(plugin, schema),
        "meta": {
            "plugin": PLUGIN_NAME,
            "version": _plugin_version(),
            "writable": cfg is not None and callable(getattr(cfg, "save_config", None)),
            "field_count": len(schema),
        },
    })


def _config_set_core(plugin, values: dict) -> dict:
    """白名单 + 类型转换后写入 self.config 并落盘；返回 changed/skipped。"""
    schema = _load_schema()
    if not schema:
        return err("读取插件配置 schema 失败，已拒绝写入（避免写坏配置）")
    cfg = getattr(plugin, "config", None)
    if cfg is None or not callable(getattr(cfg, "save_config", None)):
        return err("插件配置不可写（self.config 缺失）")
    changed: list[str] = []
    skipped: list[str] = []
    for key, value in values.items():
        meta = schema.get(key)
        if meta is None:  # schema 之外的键一律忽略（防越权写入）
            skipped.append(f"{key}（未在 _conf_schema.json 中定义）")
            continue
        coerced = _coerce_by_schema(value, meta)
        if coerced is _SKIP:
            skipped.append(f"{key}（类型或取值不符合 schema）")
            continue
        try:
            cfg[key] = coerced
            changed.append(str(key))
        except Exception:
            skipped.append(f"{key}（写入失败）")
    if changed:
        try:
            cfg.save_config()
        except Exception:
            logger.error(f"[{PLUGIN_NAME}] 配置写盘失败\n{traceback.format_exc()}")
            return err("配置已在内存更新但写盘失败，请查看 AstrBot 日志")
    if changed:
        logger.info(f"[{PLUGIN_NAME}] 控制台更新配置：{changed}")
    return ok({"changed": changed, "skipped": skipped})


def _calendar_core(year, month, today: str = "") -> dict:
    """节日日历（纯数据）：某年某月的每天农历/节气/节日 + 当月事件清单。

    不读库，store 未初始化也能看；年份支持 lunar.py 的 1900-2100。
    """
    try:
        year = int(year)
        month = int(month)
    except (TypeError, ValueError):
        return err("year / month 必须是整数")
    if not (1900 <= year <= 2100):
        return err("年份超出范围（支持 1900-2100）")
    if not (1 <= month <= 12):
        return err("month 必须在 1-12 之间")
    data = festival.month_calendar(year, month, today)
    events = []
    for d in data.get("days") or []:
        if d.get("festivals") or d.get("jieqi"):
            events.append({
                "date": d["date"],
                "day": d["day"],
                "jieqi": d.get("jieqi", ""),
                "festivals": d.get("festivals") or [],
                "egg": d.get("egg"),
            })
    data["events"] = events
    return ok(data)


async def h_calendar(plugin) -> dict:
    today = _today(plugin)
    default_year, default_month = today[:4], today[5:7]
    year = _q("year", default_year) or default_year
    month = _q("month", default_month) or default_month
    return _calendar_core(year, month, today)


async def h_config_get(plugin) -> dict:
    return _config_get_core(plugin)


async def h_config_set(plugin) -> dict:
    body = await _body()
    values = body.get("values")
    if not isinstance(values, dict):
        return err("缺少 values 字段（形状：{values: {配置键: 值}}）")
    if not values:
        return ok({"changed": [], "skipped": []})
    return _config_set_core(plugin, values)


def register(plugin) -> None:
    """把控制台 + 调试面板路由挂到 AstrBot（Dashboard 登录墙内，仅管理员使用）。"""
    routes = [
        # 控制台（v1.9.0）
        ("/overview", h_overview, ["GET"]),
        ("/affinity/status", h_affinity_status, ["GET"]),
        ("/pushlog", h_push_log, ["GET"]),
        ("/pushhistory", h_push_history, ["GET"]),
        ("/records", h_records, ["GET"]),
        ("/card", h_card, ["GET"]),
        ("/users", h_users, ["GET"]),
        ("/stats", h_stats, ["GET"]),
        ("/user", h_user, ["GET"]),
        ("/calendar", h_calendar, ["GET"]),
        ("/config", h_config_get, ["GET"]),
        ("/config", h_config_set, ["POST"]),
        # 调试（M7.5，控制台「调试」页沿用）
        ("/debug/state", h_debug_state, ["GET"]),
        ("/debug/history", h_debug_history, ["GET"]),
        ("/debug/redraw", h_debug_redraw, ["POST"]),
        ("/debug/rerender", h_debug_rerender, ["POST"]),
        ("/debug/reset", h_debug_reset, ["POST"]),
    ]
    for path, fn, methods in routes:
        plugin.context.register_web_api(
            f"{ROUTE_PREFIX}{path}",
            _bind(plugin, fn),
            methods,
            f"MoeStarWhisper {path}",
        )
    logger.info(f"[{PLUGIN_NAME}] 已注册 {len(routes)} 条控制台路由")


def _bind(plugin, fn):
    """把 fn(plugin) 绑定成 AstrBot 可直接调用的无参协程（异常转 err 信封）。"""

    async def handler():
        try:
            return await fn(plugin)
        except Exception as e:
            logger.exception(f"[astrbot_plugin_moe_star_whisper] {fn.__name__} 处理异常")
            return err(f"{fn.__name__} 失败: {e}")

    handler.__name__ = f"msw_{fn.__name__}"
    return handler
