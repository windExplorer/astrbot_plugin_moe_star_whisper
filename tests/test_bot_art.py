# -*- coding: utf-8 -*-
"""bot_art.py / bot 主题出图 / 引用星语卡片取底图原图 守卫（纯逻辑，不需要 astrbot 运行时）。
退出码即结论。"""
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bot_art  # noqa: E402
import fortune  # noqa: E402
from store import Store  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print(f"FAIL: {msg}")


def main() -> int:
    # 1) 场景池归一：中文名 / 英文 key / 去重 / 空值兜底
    check(bot_art.normalize_scene_types(["自拍", "生活照", "卡牌", "写真", "立绘", "壁纸"])
          == ["selfie", "life", "card", "portrait", "standing", "wallpaper"],
          "六类中文场景名应全部归一到内置 key")
    check(bot_art.normalize_scene_types("selfie, 自拍, wallpaper, 未知")
          == ["selfie", "wallpaper"],
          "英文 key + 中文别名应去重并忽略未知项")
    check(len(bot_art.normalize_scene_types([])) == 6, "空场景池应回落全部六类")

    # 2) 场景确定性 + 模式分派
    seed = fortune.derive_seed("2026-12-24", "12345", "salt", 97)
    pick1 = bot_art.pick_scene(seed, None, "bot")
    pick2 = bot_art.pick_scene(seed, None, "bot")
    check(pick1 == pick2 and pick1 in bot_art.SCENES, "同种子应确定性挑出同一场景")
    check(bot_art.pick_scene(seed, None, "tarot") == "tarot", "tarot 模式保持旧牌面")
    types = bot_art.normalize_scene_types(["自拍", "壁纸"])
    picks = {bot_art.pick_scene(fortune.derive_seed(f"2026-12-{d:02d}", "u", "s", 97),
                                types, "bot") for d in range(1, 20)}
    check(picks <= {"selfie", "wallpaper"}, "场景池限制应生效")
    check(len(picks) == 2, "多日流转应覆盖场景池中的两类")
    mixed = {bot_art.pick_scene(fortune.derive_seed(f"2026-12-{d:02d}", "u", "s", 97),
                                types, "mixed") for d in range(1, 30)}
    check("tarot" in mixed and (mixed - {"tarot"}), "mixed 模式应同时出现 bot 场景与旧牌面")

    # 3) 画风与尺寸
    check(bot_art.resolve_style("auto", "selfie") == "realistic", "auto 下自拍偏写实")
    check(bot_art.resolve_style("auto", "standing") == "anime", "auto 下立绘偏动漫")
    check(bot_art.resolve_style("anime", "selfie") == "anime", "强制动漫应覆盖场景倾向")
    check(bot_art.resolve_style("realistic", "card") == "realistic", "强制写实应覆盖场景倾向")
    main_src = (ROOT / "main.py").read_text(encoding="utf-8")
    check('width=int(self._cfg("card_width", 700))' in main_src
          and 'height=int(self._cfg("card_height", 1200))' in main_src
          and "scene_size" not in main_src,
          "出图宽高必须严格透传 card_width/card_height，不得按场景四舍五入或改横竖")

    # 4) 外貌锚点硬前置（LLM 无权改写）
    appearance = "银白长发，冰蓝瞳孔，黑色星纹外套"
    check(bot_art.anchor_of(appearance, "zh") == appearance, "自定义外貌锚点应原样返回")
    check("1girl" in bot_art.anchor_of("", "en"), "空锚点应回落通用单人少女锚点")
    composed = bot_art.compose_bot_prompt(appearance, "window light, holding a book", "zh", "tags")
    check(composed.startswith(appearance) and "holding a book" in composed,
          "最终提示词必须锚点在前 + 场景扩展在后")
    brief = bot_art.scene_brief("selfie", "realistic", {"grade": "大吉"}, "en", "tags", seed, 22)
    check("selfie" in brief.lower() and "night" in brief.lower(),
          "场景简报应带场景类型与真实时段光线")
    check(appearance not in brief, "场景简报不应重复外貌锚点（避免 LLM 改写外貌）")
    local = bot_art.local_bot_prompt("life", "realistic", appearance,
                                     {"grade": "大吉", "lucky_color": {"name": "浅金"}},
                                     "en", "tags", seed, 14)
    check(local.startswith(appearance) and "slice-of-life" in local,
          "本地兜底也应锚点前置 + 场景描述")
    expansion = local[len(appearance):]
    check(not any("\u4e00" <= c <= "\u9fff" for c in expansion),
          "英文兜底的扩展部分不应混入中文（外貌锚点由用户自填，不参与语言校验）")

    # 4b) 外貌锚点语言对齐与缓存键
    check(bot_art.needs_translation(appearance, "en"), "中文外貌 + 英文提示词应触发转写")
    check(not bot_art.needs_translation("silver hair, ice blue eyes", "en"),
          "已是英文标签不应重复转写")
    check(bot_art.needs_translation("silver hair, ice blue eyes", "zh"),
          "英文外貌 + 中文提示词应触发汉化")
    check(not bot_art.needs_translation(appearance, "zh"), "中文外貌 + 中文提示词无需转写")
    check(bot_art.appearance_cache_key(appearance, "en")
          == bot_art.appearance_cache_key(appearance, "en"), "同外貌同语言缓存键应稳定")
    check(bot_art.appearance_cache_key(appearance, "en")
          != bot_art.appearance_cache_key(appearance + "，戴星形发夹", "en"),
          "改动外貌后缓存键应变化")
    check("Danbooru" in bot_art.appearance_translate_prompt(appearance, "en")
          and appearance in bot_art.appearance_translate_prompt(appearance, "en"),
          "转写提示词应带原文与英文标签要求")
    check("no Chinese" in bot_art.appearance_translate_system("en"),
          "英文转写系统提示词应禁止中文输出")

    # 5) 负向提示词：不能沿用旧牌面那套「排除边框/牌名」
    check("roman numerals" not in bot_art.BOT_NEGATIVE
          and "card name" not in bot_art.BOT_NEGATIVE,
          "bot 主题负向词不应排除牌名/罗马数字（否则卡牌图被压掉）")
    check("uneven border" not in bot_art.negative_prompt_for("selfie")
          and "uneven border" in bot_art.negative_prompt_for("card"),
          "仅卡牌场景额外约束牌框对称")
    for tag in ("watermark", "deformed limbs", "extra fingers", "extra toes",
                "extra limbs", "bad anatomy"):
        check(tag in bot_art.BOT_NEGATIVE, f"bot 主题负向词缺少 {tag}")
        check(tag in fortune.DEFAULT_DRAW_NEGATIVE, f"旧牌面负向词缺少 {tag}")
    check("deformed" in bot_art.BOT_NEGATIVE, "bot 负向词应排除畸形")

    # 6) 引用消息 md5 候选提取
    class _Img:
        def __init__(self, file="", path=""):
            self.file = file
            self.path = path

    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "card.png"
        p.write_bytes(b"fake-card-bytes")
        card_md5 = bot_art.md5_of_file(str(p))
        cands = bot_art.quote_md5_candidates(
            [_Img(file="a" * 32 + ".jpg"), _Img(file="", path=str(p))],
            ["B" * 32 + ".png", str(p), "base64://" + __import__("base64").b64encode(b"fake-card-bytes").decode()],
        )
        check("a" * 32 in cands and "b" * 32 in cands and card_md5 in cands,
              "应提取 OneBot file md5 / 本地文件 md5 / base64 md5")
        check(len(cands) == len(set(cands)), "md5 候选应去重")

        # 7) Store：旧库迁移 + 新列落库 + 三级反查
        db = Path(td) / "old.db"
        con = sqlite3.connect(str(db))
        con.execute("CREATE TABLE draw_jobs (id INTEGER PRIMARY KEY AUTOINCREMENT,"
                    " user_id TEXT, date TEXT, workflow TEXT, prompt_lang TEXT,"
                    " prompt_fmt TEXT, image_prompt TEXT, llm_prompt TEXT, status TEXT,"
                    " error TEXT, duration_ms INTEGER, image_path TEXT, card_path TEXT,"
                    " created_at TEXT)")
        con.commit()
        con.close()
        store = Store(db)
        cols = {r[1] for r in store._db.execute("PRAGMA table_info(draw_jobs)").fetchall()}
        check({"scene", "card_md5", "image_md5", "group_id", "sent_ts"} <= cols,
              "旧库应自动补齐 scene/card_md5/image_md5/group_id/sent_ts 列")
        bg = Path(td) / "bg.png"
        bg.write_bytes(b"fake-bg-bytes")
        jid = store.record_draw_job(
            "10001", "2026-12-24", status="ok", image_path=str(bg),
            scene="selfie", card_md5=card_md5, image_md5=bot_art.md5_of_file(str(bg)),
            group_id="8888", sent_ts=1700000000,
        )
        check(jid > 0, "record_draw_job 应写入新字段")
        check((store.find_draw_job_by_md5(card_md5) or {}).get("id") == jid,
              "应按合成卡 md5 精确反查")
        check((store.find_draw_job_by_md5(bot_art.md5_of_file(str(bg))) or {}).get("id") == jid,
              "应按底图原图 md5 精确反查")
        check((store.find_draw_job_near(1700000005, "8888", "10001") or {}).get("id") == jid,
              "应按引用时刻 + 群 + 本人兜底定位")
        check((store.latest_draw_job("10001") or {}).get("id") == jid,
              "latest_draw_job 应返回本人最近一次成功出图")
        ck = bot_art.appearance_cache_key(appearance, "en")
        check(store.get_cache(ck) == "", "新缓存键应为空")
        store.set_cache(ck, "silver hair, ice blue eyes")
        check(store.get_cache(ck) == "silver hair, ice blue eyes", "kv_cache 应可读写")
        store.set_cache(ck, "long silver hair, ice blue eyes")
        check(store.get_cache(ck) == "long silver hair, ice blue eyes",
              "kv_cache 同键应覆盖（改外貌后新值生效）")
        store.close()

    # 8) 配置 / 前端分区 / 打包清单 / 结构守卫
    schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    for key in ("bot_appearance_prompt", "bot_appearance_prompt_en", "bot_art_style",
                "draw_scene_mode", "draw_bot_scene_types"):
        check(key in schema, f"_conf_schema.json 缺少 {key}")
    check(schema["draw_scene_mode"]["default"] == "bot", "抽签底图默认应为 Bot 主题")
    check(schema["bot_art_style"]["default"] == "auto", "画风默认应为按类型自动")
    cfg_view = (ROOT / "webui-src" / "src" / "views" / "ConfigView.vue").read_text(encoding="utf-8")
    for key in ("bot_appearance_prompt", "bot_appearance_prompt_en",
                "bot_art_style", "draw_scene_mode", "draw_bot_scene_types"):
        check(f'"{key}"' in cfg_view, f"ConfigView 分区表缺少 {key}")
    check("bot_appearance_prompt_en:" not in cfg_view.split("const DEPENDS_ON", 1)[1].split("};", 1)[0],
          "英文外貌提示词不应条件隐藏（v1.15.5 起始终可见，靠 hint 说明生效条件）")
    zip_ps1 = (ROOT / "build_zip.ps1").read_text(encoding="utf-8")
    check('"bot_art.py"' in zip_ps1, "build_zip.ps1 includeList 缺少 bot_art.py")
    main_src = (ROOT / "main.py").read_text(encoding="utf-8")
    check('@filter.command("星语原图"' in main_src, "main.py 缺少 /星语原图 指令")
    check('"/星语原图"' in main_src, "帮助图缺少 /星语原图")
    check('"bot_art"' in main_src.split("def _reload_modules(self):", 1)[1].split("def initialize", 1)[0],
          "热重载列表缺少 bot_art")
    check("async def _bot_appearance_anchor" in main_src
          and "bot_art.appearance_cache_key" in main_src
          and 'self._store.get_cache(key)' in main_src,
          "main.py 缺少外貌锚点语言对齐与缓存逻辑")

    if FAILED:
        print(f"\n{len(FAILED)} 项失败")
        return 1
    print("\nbot_art.py 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
