# -*- coding: utf-8 -*-
"""webui_api.py 测试：信封契约与错误路径（quart 缺席时 _body/_q 降级可跑）。
退出码即结论。"""
import asyncio
import base64
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import webui_api  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print(f"FAIL: {msg}")


async def main_async() -> int:
    # 信封契约（Dashboard 会剥 data 层、status=error 抛错——格式不能跑偏）
    ok = webui_api.ok({"a": 1})
    check(ok == {"status": "ok", "data": {"a": 1}}, "ok 信封形状")
    e = webui_api.err("boom")
    check(e == {"status": "error", "message": "boom"}, "err 信封形状")

    # 未初始化：store None → err（不炸）
    r = await webui_api.h_debug_state(types.SimpleNamespace(_store=None))
    check(r["status"] == "error" and "初始化" in r["message"], "state 未初始化返回 err 信封")

    # 缺 uid：store 存在但未传 uid → err
    stub = types.SimpleNamespace(_store=object())
    r = await webui_api.h_debug_state(stub)
    check(r["status"] == "error" and "uid" in r["message"], "state 缺 uid 返回 err")
    r = await webui_api.h_debug_redraw(stub)
    check(r["status"] == "error" and "uid" in r["message"], "redraw 缺 uid 返回 err")
    r = await webui_api.h_debug_rerender(stub)
    check(r["status"] == "error" and "uid" in r["message"], "rerender 缺 uid 返回 err")
    r = await webui_api.h_debug_reset(stub)
    check(r["status"] == "error" and "uid" in r["message"], "reset 缺 uid 返回 err")

    # core：无签记录 → fortune=None；有签记录 → 完整摘要
    class FakeStore:
        def __init__(self, row=None):
            self._row = row
            self.deleted = False

        def get_fortune(self, uid, date):
            return self._row

        def get_profile(self, uid):
            return {"constellation": "天秤座", "streak": 4, "max_streak": 9}

        def get_draw_jobs(self, uid, date):
            return [{"id": 1, "status": "ok", "image_path": "bg.png", "duration_ms": 800}]

        def get_balance(self, uid):
            return 42

        def get_item(self, uid, item_id):
            return {"reroll": 1, "amulet": 0, "streak_guard": 2, "candle": 3}.get(item_id, 0)

        def delete_fortune(self, uid, date):
            self.deleted = True
            return True

    cfg = lambda k, d=None: {"draw_enabled": True}.get(k, "")  # noqa: E731
    r = webui_api._debug_state_core(FakeStore(), cfg, "10086", "2026-09-27")
    check(r["status"] == "ok" and r["data"]["fortune"] is None, "core：无签记录 fortune=None")
    check(r["data"]["date"] == "2026-09-27" and r["data"]["balance"] == 42
          and r["data"]["items"]["candle"] == 3 and r["data"]["config"]["draw_enabled"] is True,
          "core：余额/背包/配置齐备")

    # card_path 权威来源是行内列，payload 同名键仅旧数据兜底（v1.8.7）
    row = {"nickname": "测试", "avatar": "", "card_path": "", "payload": {
        "grade": "吉", "score": 77, "streak": 4, "sign_text": "今天不错。",
        "lucky_color": {"name": "樱粉"}}}
    r = webui_api._debug_state_core(FakeStore(row), cfg, "10086", "2026-09-27")
    check(r["data"]["fortune"]["grade"] == "吉" and r["data"]["fortune"]["score"] == 77,
          "core：有签记录摘要完整")
    check(webui_api._fortune_summary(
        {"card_path": "a.png", "payload": {"card_path": "b.png"}})["card_path"] == "a.png",
        "摘要卡片路径以行内列为准")
    check(webui_api._fortune_summary({"payload": {"card_path": "b.png"}})["card_path"] == "b.png",
        "摘要卡片路径兼容 payload 旧数据")

    # reset core：无记录 err；有记录删卡+删行
    r = webui_api._debug_reset_core(FakeStore(), "10086", "2026-09-27")
    check(r["status"] == "error" and "还没有签记录" in r["message"], "reset core：无记录 err")

    import tempfile
    card_file = Path(tempfile.mkdtemp(prefix="moe_webui_")) / "card.png"
    card_file.write_bytes(b"x")
    row2 = {"nickname": "测试", "avatar": "", "card_path": str(card_file),
            "payload": {"grade": "吉"}}
    fs = FakeStore(row2)
    r = webui_api._debug_reset_core(fs, "10086", "2026-09-27")
    check(r["status"] == "ok" and fs.deleted and not card_file.exists(),
          "reset core：删行且卡文件被清")

    # ---- v1.9.0 控制台：聚合端点（真库真数据，验证 SQL 与形状） ----
    from store import Store as _Store

    tmp2 = Path(tempfile.mkdtemp(prefix="moe_console_"))
    st2 = _Store(tmp2 / "c.db")
    today_str = webui_api.fortune.local_today("Asia/Shanghai")
    st2.save_fortune("c1", today_str, {
        "grade": "大吉", "score": 90, "dims": {"恋爱运": 5}, "streak": 3,
        "lucky_item": "四叶草", "lucky_color": {"name": "樱粉", "hex": "#F0A0B8"},
        "constellation": "天蝎座", "sign_text": "很好。",
    }, nickname="面板甲", group_id="cg1", group_name="面板群", card_path="")
    st2.add_ledger("c1", 30, "draw", today_str)

    cfg_stub = lambda k, d=None: {"output_mode": "图卡", "timezone": "Asia/Shanghai"}.get(k, d)  # noqa: E731
    ov = webui_api._overview_core(st2, cfg_stub, "Asia/Shanghai", days=7)
    check(ov["status"] == "ok" and ov["data"]["totals"]["draws"] == 1, "overview core 聚合")
    check(ov["data"]["day"]["date"] == webui_api.fortune.local_today("Asia/Shanghai"),
          "overview core 用插件时区算今天")
    check(ov["data"]["switches"]["output_mode"] == "图卡", "overview core 带关键开关快照")

    rc = webui_api._records_core(st2, "Asia/Shanghai", page=1, size=10, days=30)
    check(rc["data"]["records"]["total"] == 1 and rc["data"]["records"]["rows"][0]["uid"] == "c1",
          "records core 返回记录行")
    check(rc["data"]["groups"][0]["group_id"] == "cg1", "records core 带群筛选项")

    stt = webui_api._stats_core(st2, "Asia/Shanghai", days=30)
    check(stt["status"] == "ok" and stt["data"]["grades"]["大吉"] == 1, "stats core 档位聚合")
    check(stt["data"]["ledger"]["income"] == 30, "stats core 星尘收支")
    check(stt["data"]["dims"]["恋爱运"] == 5.0, "stats core 六维均值")

    usr = webui_api._user_core(st2, cfg_stub, "Asia/Shanghai", "c1", 1)
    check(usr["data"]["uid"] == "c1" and usr["data"]["balance"] == 30, "user core 余额")
    check(usr["data"]["last_group_name"] == "面板群"
          and usr["data"]["fortune"]["group_name"] == "面板群",
          "user core 带最近所在群与今日签群名（v1.9.3）")
    check(usr["data"]["history"][0]["group_name"] == "面板群", "user core 历史记录带来源群")
    check(len(usr["data"]["history"]) == 1 and len(usr["data"]["calendar"]) == 1, "user core 历史与日历")
    check(usr["data"]["fortune"] is not None and usr["data"]["fortune"]["has_card"] is False,
          "user core 今日签摘要")

    # ---- v1.9.1 用户列表（头像/昵称/QQ）与群聊维度 ----
    ul = webui_api._users_core(st2, page=1, size=10)
    check(ul["status"] == "ok" and ul["data"]["users"]["total"] == 1
          and ul["data"]["users"]["rows"][0]["uid"] == "c1", "users core 列表")
    check("avatar" in ul["data"]["users"]["rows"][0] and ul["data"]["order"] == "last",
          "users core 含头像字段且默认按最近活跃")
    check(webui_api._users_core(st2, order="乱写")["data"]["order"] == "last",
          "users core 非法排序回落 last")

    st2.save_fortune("c2", today_str, {"grade": "吉", "score": 70, "streak": 1},
                     nickname="面板乙", group_id="cg2", group_name="面板群2")
    st2.save_fortune("c3", today_str, {"grade": "凶", "score": 40, "streak": 1}, nickname="面板丙")
    stt2 = webui_api._stats_core(st2, "Asia/Shanghai", days=30)
    check(len(stt2["data"]["groups_all"]) == 2,
          f"stats core 群列表 2 个，实际 {stt2['data']['groups_all']}")
    check(stt2["data"]["private"]["draws"] == 1, "stats core 私聊单独统计（不计入群榜）")
    share = stt2["data"]["group_share"]
    check(sum(s["value"] for s in share) == 2
          and {s["name"] for s in share} == {"面板群", "面板群2"},
          f"group_share 汇总等于群签数，实际 {share}")
    g_row = {g["group_name"]: g for g in stt2["data"]["groups_all"]}["面板群"]
    check("great" in g_row and "cards" in g_row and "last_date" in g_row,
          "群行带大吉/图卡/最近活跃字段")

    fake_groups = [{"group_id": f"g{i}", "group_name": f"群{i}", "draws": 10 - i} for i in range(10)]
    share2 = webui_api._group_share(fake_groups, top=8)
    check(len(share2) == 9 and share2[-1]["name"] == "其他群" and share2[-1]["value"] == 3,
          f"group_share Top8 + 其他群，实际 {share2}")
    check(webui_api._group_share([], top=8) == [], "group_share 空表返回空")
    st2.close()

    # ---- v1.9.0 配置页：类型转换与白名单（防「一次保存清空配置」） ----
    check(webui_api._coerce_by_schema(True, {"type": "bool"}) is True, "bool 直通")
    check(webui_api._coerce_by_schema("off", {"type": "bool"}) is False, "bool 文本归一")
    check(webui_api._coerce_by_schema(None, {"type": "bool"}) is webui_api._SKIP,
          "None 必须被拒绝（否则一次保存把开关清成 False）")
    check(webui_api._coerce_by_schema("x", {"type": "int"}) is webui_api._SKIP, "int 非法值拒绝")
    check(webui_api._coerce_by_schema("42", {"type": "int"}) == 42, "int 字符串可转")
    check(webui_api._coerce_by_schema(1, {"type": "int", "slider": {"min": 30, "max": 600}}) == 30,
          "int 低于 slider 下限被夹紧")
    check(webui_api._coerce_by_schema(999, {"type": "int", "slider": {"min": 30, "max": 600}}) == 600,
          "int 高于 slider 上限被夹紧")
    check(webui_api._coerce_by_schema("x", {"type": "string", "options": ["a"]}) is webui_api._SKIP,
          "枚举外取值拒绝")
    check(webui_api._coerce_by_schema("a", {"type": "string", "options": ["a"]}) == "a", "枚举内取值通过")
    check(webui_api._coerce_by_schema({"大吉": "20"}, {"type": "dict"}) == {"大吉": 20}, "dict 数值转 int")
    check(webui_api._coerce_by_schema("a,b", {"type": "list"}) == ["a", "b"], "list 逗号串拆分")
    check(webui_api._coerce_by_schema([1, " b "], {"type": "list"}) == ["1", "b"], "list 元素归一")

    schema = webui_api._load_schema()
    check(bool(schema), "能读到 _conf_schema.json")
    key_bool = next((k for k, m in schema.items() if m.get("type") == "bool"), "")
    key_int = next((k for k, m in schema.items() if m.get("type") == "int"), "")
    check(bool(key_bool) and bool(key_int), "schema 里能找到 bool/int 字段")

    class FakeCfg(dict):
        def __init__(self):
            super().__init__({key_bool: False, key_int: 10})
            self.saved = 0

        def save_config(self):
            self.saved += 1

    plugin_stub = types.SimpleNamespace(config=FakeCfg())
    res = webui_api._config_set_core(plugin_stub, {
        key_bool: True, key_int: 77, "不存在的键": 1, key_bool + "_x": None,
    })
    check(res["status"] == "ok", "config set 返回 ok")
    check(res["data"]["changed"] == [key_bool, key_int],
          f"只写入白名单内且合法的键，实际 {res['data']['changed']}")
    check(len(res["data"]["skipped"]) == 2, f"白名单外的键被跳过，实际 {res['data']['skipped']}")
    check(plugin_stub.config[key_bool] is True and plugin_stub.config[key_int] == 77, "配置写入内存")
    check(plugin_stub.config.saved == 1, "写盘恰好一次")

    bad = webui_api._config_set_core(plugin_stub, {key_bool: None})
    check(bad["status"] == "ok" and bad["data"]["changed"] == [] and plugin_stub.config.saved == 1,
          "None 不触发写盘（防清空配置）")

    cfg_view = webui_api._config_get_core(types.SimpleNamespace(config=FakeCfg()))
    check(cfg_view["status"] == "ok" and cfg_view["data"]["meta"]["field_count"] == len(schema),
          "config get 返回 schema 与字段数")
    check(set(cfg_view["data"]["values"]) == set(schema), "config get 的 values 覆盖全部 schema 键")

    # ---- v1.10.26 每日推送面板：实时状态 + 目标群 + 事件缓冲 ----
    from collections import deque

    class PushStore:
        def __init__(self):
            self._events = []

        def list_active_group_ids(self, days=7):
            return [("g1", "aiocqhttp"), ("g2", ""), ("g3", "aiocqhttp")]

        def list_groups(self, limit=100):
            return [
                {"group_id": "g1", "group_name": "测试群一号", "draws": 9},
                {"group_id": "g2", "group_name": "", "draws": 3},
            ]

        def record_push_event(self, kind, message, detail="", ts=""):
            self._events.append({"ts": ts, "kind": kind, "message": message, "detail": detail})

        def list_push_events(self, page=1, size=50, kind=""):
            """分页（最新在前）——与真 store 的 v1.11.5 签名一致。"""
            rows = [e for e in reversed(self._events) if not kind or e["kind"] == kind]
            size = max(1, min(int(size), 200))
            page = max(1, int(page))
            start = (page - 1) * size
            return {"total": len(rows), "page": page, "size": size,
                    "rows": rows[start:start + size]}

    push_store = PushStore()
    push_stub = types.SimpleNamespace(
        _store=push_store,
        _cfg=lambda k, d=None: {"daily_push_enabled": True, "daily_push_time": "08:00",
                                "timezone": "Asia/Shanghai"}.get(k, d),
        _disabled_groups=lambda: {"g3"},
        _next_push_delay=lambda: 3600.0,
        _push_log=deque(),
    )
    # 事件写入走库（v1.11.1）：_log_push 的落库路径在 main 里，这里验证读取端能
    # 从 push_log 行还原事件字段（detail JSON 解开、坏 detail 不炸）
    push_store.record_push_event("ok", "群 g1：已发送",
                                 '{"gid": "g1", "platform": "aiocqhttp"}', "10-11 08:00:00")
    push_store.record_push_event("error", "群 g2：发送异常", "{broken json", "10-11 08:01:00")
    pl = webui_api._push_log_core(push_stub)
    check(pl["status"] == "ok" and pl["data"]["enabled"] is True, "pushlog core：开关快照")
    check(pl["data"]["push_time"] == "08:00" and pl["data"]["next_at"]
          and pl["data"]["wait_seconds"] == 3600, "pushlog core：下次推送时刻已算出")
    tg = {t["group_id"]: t for t in pl["data"]["targets"]}
    check(set(tg) == {"g1", "g2"} and tg["g1"]["sendable"] is True
          and tg["g2"]["sendable"] is False,
          "pushlog core：停用群被滤掉，缺平台群 sendable=False（前端标灰）")
    check(tg["g1"]["group_name"] == "测试群一号" and tg["g2"]["group_name"] == "",
          "pushlog core：目标群带群名快照（无群名回落空串）")
    check(pl["data"]["group_names"] == {"g1": "测试群一号", "g2": ""},
          "pushlog core：群号->群名映射随事件一起下发")
    check(pl["data"]["disabled_active"] == 1, "pushlog core：停用但活跃的群单独计数")
    ev0 = pl["data"]["events"][0]
    check(ev0["kind"] == "error" and ev0["ts"] == "10-11 08:01:00",
          "pushlog core：库表事件最新在上且 ts 带出")
    # v1.11.5：事件分页（首页取小 size，完整日志在「推送记录」页翻页）
    check(pl["data"]["events_meta"]["total"] == 2, "pushlog core：事件分页元信息带 total")
    pg2 = webui_api._push_log_core(push_stub, page=2, size=1)
    check(pg2["data"]["events"][0]["kind"] == "ok"
          and pg2["data"]["events_meta"]["page"] == 2,
          "pushlog core：事件分页可翻页（第 2 页拿到更早那条）")
    only_ok = webui_api._push_log_core(push_stub, kind="ok")
    check(only_ok["data"]["events_meta"]["total"] == 1
          and only_ok["data"]["events"][0]["kind"] == "ok",
          "pushlog core：事件按类型过滤")
    check(ev0.get("gid") is None, "pushlog core：坏 detail JSON 不炸、不解出字段")
    ok_ev = next(e for e in pl["data"]["events"] if e["kind"] == "ok")
    check(ok_ev.get("gid") == "g1" and ok_ev.get("platform") == "aiocqhttp",
          "pushlog core：detail JSON 解回事件字段（前端免二次解析）")
    # 未开启推送时面板也必须可用——它要回答的正是「为什么没推」
    push_stub2 = types.SimpleNamespace(
        _store=PushStore(), _cfg=lambda k, d=None: d, _disabled_groups=lambda: set(),
        _next_push_delay=lambda: 0.0, _push_log=deque(),
    )
    pl2 = webui_api._push_log_core(push_stub2)
    check(pl2["status"] == "ok" and pl2["data"]["enabled"] is False
          and len(pl2["data"]["targets"]) == 3 and pl2["data"]["events"] == [],
          "pushlog core：未开启也返回现场状态（默认时刻/全量目标/空事件）")
    # 旧 Store 实例（无 list_push_events）+ 有内存兜底：热更过渡期事件不丢
    class OldStore(PushStore):
        def __init__(self):
            PushStore.__init__(self)
            self.list_push_events = None  # type: ignore[assignment] 模拟方法缺失

    push_stub4 = types.SimpleNamespace(
        _store=OldStore(), _cfg=lambda k, d=None: d, _disabled_groups=lambda: set(),
        _next_push_delay=lambda: 0.0,
        _push_log=deque([{"ts": "10-11 07:00:00", "kind": "init", "message": "兜底事件"}]),
    )
    pl4 = webui_api._push_log_core(push_stub4)
    check(pl4["status"] == "ok" and pl4["data"]["events"][0]["kind"] == "init",
          "pushlog core：库方法缺失时回落内存兜底缓冲")

    # 两者都缺（更老的实例）也不炸
    push_stub3 = types.SimpleNamespace(
        _store=OldStore(), _cfg=lambda k, d=None: d, _disabled_groups=lambda: set(),
        _next_push_delay=lambda: 0.0,
    )
    pl3 = webui_api._push_log_core(push_stub3)
    check(pl3["status"] == "ok" and pl3["data"]["events"] == [], "pushlog core：缺事件缓冲属性不炸")

    # ---- v1.11.2 推送记录页（真库）：留档行带群名回填与卡文件状态 ----
    tmp3 = Path(tempfile.mkdtemp(prefix="moe_pushhist_"))
    st3 = _Store(tmp3 / "ph.db")
    st3.record_push_history("pg1", today_str, f"{today_str} 08:00:00",
                            caption="🌙 萌萌星语 · 今日星象\n2026-10-11 星期日",
                            card_path="push_x.png")
    st3.record_push_history("pg2", today_str, f"{today_str} 08:00:01", caption="pg2")
    st3.save_fortune("pu1", today_str, {"grade": "吉", "score": 70, "streak": 1},
                     nickname="留档甲", group_id="pg1", group_name="留档群")
    ph = webui_api._push_history_core(st3, "Asia/Shanghai", page=1, size=10, days=7)
    check(ph["status"] == "ok" and ph["data"]["history"]["total"] == 2,
          f"pushhistory core：留档 2 条，实际 {ph['data']['history']}")
    ph_row = {r["group_id"]: r for r in ph["data"]["rows"]}["pg1"]
    check(ph_row["group_name"] == "留档群", "pushhistory core：群名按 group_names 回填")
    check(ph_row["has_card"] is False, "pushhistory core：卡文件不在盘时 has_card=False（path 不存在）")
    check(ph_row["caption"].startswith("🌙"), "pushhistory core：文案原样带出")
    check(ph["data"]["groups"] and any(g["group_id"] == "pg1" for g in ph["data"]["groups"]),
          "pushhistory core：筛选下拉带群列表")
    ph_g = webui_api._push_history_core(st3, "Asia/Shanghai", page=1, size=10,
                                        group_id="pg1", days=0)
    check(ph_g["data"]["history"]["total"] == 1
          and ph_g["data"]["rows"][0]["group_id"] == "pg1", "pushhistory core：群过滤")
    st3.close()

    # ---- v1.14.0 图卡取图：只认库内 card_path，前端不能传文件路径 ----
    tmp4 = Path(tempfile.mkdtemp(prefix="moe_card_"))
    st4 = _Store(tmp4 / "card.db")
    card_file = tmp4 / "card.png"
    raw = b"\x89PNG\r\n\x1a\n" + b"fake-card-bytes"
    card_file.write_bytes(raw)
    st4.save_fortune("cardu", today_str, {"grade": "吉", "score": 70},
                     card_path=str(card_file))
    img = webui_api._card_image_core(st4, "cardu", today_str)
    check(img["status"] == "ok" and img["data"]["mime"] == "image/png"
          and base64.b64decode(img["data"]["data"]) == raw,
          "card core：按 uid+date 回原图 base64")
    # 假 PNG 打不开缩略图时应回落原图，预览不能整块失效
    thumb = webui_api._card_image_core(st4, "cardu", today_str, thumb=True)
    check(thumb["status"] == "ok" and base64.b64decode(thumb["data"]["data"]) == raw,
          "card core：缩略图失败回落原图")
    check(webui_api._card_image_core(st4, "", today_str)["status"] == "error"
          and webui_api._card_image_core(st4, "cardu", "2026/11/23")["status"] == "error",
          "card core：非法 uid/日期被拒")
    check(webui_api._card_image_core(st4, "nobody", today_str)["status"] == "error",
          "card core：库里没这条签不返回图")
    st4.save_fortune("noc", today_str, {"grade": "吉"})
    check(webui_api._card_image_core(st4, "noc", today_str)["status"] == "error",
          "card core：没生成卡不返回图")
    st4.save_fortune("old", today_str, {"grade": "吉", "card_path": str(card_file)})
    check(webui_api._card_image_core(st4, "old", today_str)["status"] == "ok",
          "card core：兼容 payload 里的旧 card_path")
    txt_file = tmp4 / "card.txt"
    txt_file.write_bytes(raw)
    st4.save_fortune("txtu", today_str, {"grade": "吉"}, card_path=str(txt_file))
    check(webui_api._card_image_core(st4, "txtu", today_str)["status"] == "error",
          "card core：非图片后缀拒绝")
    usr2 = webui_api._user_core(st4, cfg_stub, "Asia/Shanghai", "cardu", 1)
    check(usr2["data"]["calendar"][0]["has_card"] is True,
          "user core：日历条目带 has_card=True")
    usr3 = webui_api._user_core(st4, cfg_stub, "Asia/Shanghai", "noc", 1)
    check(usr3["data"]["calendar"][0]["has_card"] is False,
          "user core：无卡日历条目 has_card=False")
    st4.close()
    # 路由守卫：前端 apiGet("card") 走桥接，漏注册就是静默 404
    api_src = (Path(__file__).resolve().parents[1] / "webui_api.py").read_text(encoding="utf-8")
    check('("/card", h_card, ["GET"])' in api_src, "card 路由已注册")

    if FAILED:
        print(f"\n{len(FAILED)} 项失败")
        return 1
    print("\nwebui_api.py 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main_async()))
