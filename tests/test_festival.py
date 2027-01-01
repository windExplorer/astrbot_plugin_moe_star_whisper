# -*- coding: utf-8 -*-
"""festival.py 节日/节气彩蛋 + 节日日历 + 配置与打包联动守卫（退出码即结论）。"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import bot_art  # noqa: E402
import festival  # noqa: E402
import fortune  # noqa: E402
import lunar  # noqa: E402
import webui_api  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print(f"FAIL: {msg}")


def main() -> int:
    # 1) 数据完整性：每条节日/节气都有画面与文字池，短语不空白
    for label, table in (("公历节日", festival.SOLAR_FESTIVALS),
                         ("农历节日", festival.LUNAR_FESTIVALS),
                         ("春节逐日", festival.SPRING_DAYS),
                         ("可变节日", festival.MOVEABLE_FESTIVALS),
                         ("节气", festival.JIEQI)):
        for key, item in table.items():
            check(bool(item.get("name") or key in festival.JIEQI),
                  f"{label}.{key} 缺少名称")
            check(bool(str(item.get("scene_zh") or "").strip())
                  and bool(str(item.get("scene_en") or "").strip()),
                  f"{label}.{key} 缺少中/英文画面描述")
            zh_scene = str(item.get("scene_zh") or "")
            en_scene = str(item.get("scene_en") or "")
            check(zh_scene.startswith("角色"),
                  f"{label}.{key} 画面描述必须以角色本人为主语（不是纯背景）")
            check(any(tok in zh_scene for tok in (
                "穿", "戴", "围", "披", "换", "裙", "衣", "衫", "袄", "袍", "外套",
                "帽", "发饰", "发卡", "发箍", "围巾", "毛衣", "衬衫", "手套", "耳罩",
                "披肩", "斗篷", "礼服", "旗袍", "唐装", "汉服", "围裙", "眼镜", "裤", "装")),
                f"{label}.{key} 画面描述缺少角色节日穿搭/配饰")
            check(("wear" in en_scene or "dressed" in en_scene or "outfit" in en_scene)
                  and "the character" in en_scene,
                  f"{label}.{key} 英文画面描述需写明角色穿着与场景")
            phrases = item.get("phrases") or []
            check(len(phrases) >= 3, f"{label}.{key} 文字池至少 3 条（避免千篇一律）")
            for ph in phrases:
                check(isinstance(ph, (list, tuple)) and len(ph) == 2
                      and str(ph[0]).strip() and str(ph[1]).strip(),
                      f"{label}.{key} 短语需为 (zh, en) 且非空")
            check(len({p[0] for p in phrases}) == len(phrases),
                  f"{label}.{key} 文字池不应有重复短语")
    check(len(festival.JIEQI) == 24, "二十四节气应齐 24 个")
    check(set(festival.JIEQI) == set(lunar.JIEQI_NAMES), "节气键必须与 lunar.JIEQI_NAMES 一致")
    for name, item in festival.JIEQI.items():
        check(bool(str(item.get("custom") or "").strip()),
              f"节气.{name} 缺少习俗说明（要能交给 LLM 发挥）")

    # 2) 关键日期：公历 / 农历 / 除夕 / 春节逐日习俗 / 节气
    egg = festival.egg_for("2026-01-01")
    check(egg and egg["name"] == "元旦" and egg["kind"] == "festival", "元旦应有节日彩蛋")
    check(any("元旦" in ph[0] for ph in egg["phrases"]), "元旦文字池应含元旦相关短句")
    egg = festival.egg_for("2026-02-16")
    check(egg and egg["name"] == "除夕" and "守岁" in egg["custom"], "除夕彩蛋应带守岁习俗")
    egg = festival.egg_for("2026-02-17")
    check(egg and egg["name"] == "春节" and "拜年" in egg["custom"], "初一彩蛋应带拜年习俗")
    egg2 = festival.egg_for("2026-02-18")
    check(egg2 and "初二" in egg2["name"] and "回娘家" in egg2["custom"],
          "初二彩蛋应换成回娘家习俗（春节不能七天同一张）")
    check(egg2 and egg2["key"] != egg["key"], "春节逐日彩蛋键应随农历日变化")
    egg = festival.egg_for("2026-02-23")
    check(egg and "初七" in egg["name"] and "七宝羹" in egg["custom"], "初七彩蛋应带人日习俗")
    egg = festival.egg_for("2026-02-24")
    check(egg and "初八" in egg["name"] and "五谷" in egg["custom"], "初八应带谷日/开工习俗")
    egg = festival.egg_for("2026-02-25")
    check(egg and "初九" in egg["name"] and "天公" in egg["custom"], "初九应带天公生习俗")
    egg = festival.egg_for("2026-02-26")
    check(egg and "初十" in egg["name"] and "石头" in egg["custom"], "初十应带石头节习俗")
    # 南北方小年必须分开（不能只写一个「小年」）
    north = festival.egg_for("2026-02-10")
    south = festival.egg_for("2026-02-11")
    check(north and north["name"] == "北方小年" and "祭灶" in north["custom"],
          "腊月廿三应为北方小年（祭灶/糖瓜）")
    check(south and south["name"] == "南方小年" and "年糕" in south["custom"],
          "腊月廿四应为南方小年（掸尘/年糕汤圆）")
    check(north["key"] != south["key"], "南北方小年应有各自独立彩蛋")
    # 补全的农历节日
    for date_str, name, token in (
        ("2026-04-19", "上巳节", "踏青"),
        ("2026-07-19", "天贶节", "晒"),
        ("2026-11-09", "寒衣节", "寒衣"),
        ("2026-11-23", "下元节", "河灯"),
    ):
        egg = festival.egg_for(date_str)
        check(egg and egg["name"] == name and token in egg["custom"],
              f"{date_str} 应为{name}且带习俗")
    # 按星期/节气推导的节日
    for date_str, name in (
        ("2026-04-04", "寒食节"),
        ("2026-05-10", "母亲节"),
        ("2026-06-21", "父亲节"),
        ("2026-11-26", "感恩节"),
    ):
        egg = festival.egg_for(date_str)
        check(egg and egg["name"] == name, f"{date_str} 应为{name}")
    check(festival.egg_for("2026-05-11") is None or festival.egg_for("2026-05-11")["name"] != "母亲节",
          "母亲节只在 5 月第二个周日")
    check(festival.egg_for("2026-04-05")["name"] == "清明",
          "清明当天仍按节气彩蛋且带习俗")
    check("扫墓" in festival.egg_for("2026-04-05")["custom"], "清明节气应带扫墓踏青习俗")
    egg = festival.egg_for("2026-06-19")
    check(egg and egg["name"] == "端午节", "2026-06-19 应为端午（农历五月初五）")
    check(any("端午安康" == ph[0] for ph in egg["phrases"]), "端午文字池应含端午安康")
    egg = festival.egg_for("2026-09-25")
    check(egg and egg["name"] == "中秋节", "2026-09-25 应为中秋（农历八月十五）")
    egg = festival.egg_for("2026-12-22")
    check(egg and egg["kind"] == "jieqi" and egg["name"] == "冬至",
          "2026-12-22 冬至应按节气出彩蛋")
    xmas = festival.egg_for("2026-12-25")
    check(xmas and "圣诞斗篷" in xmas["scene_zh"] and "雪" in xmas["scene_zh"],
          "圣诞节彩蛋必须让角色换上圣诞穿搭并置身雪景（不是只摆背景）")
    check(festival.egg_for("2026-03-15") is None, "普通日子不应有彩蛋")
    check(festival.egg_for("bad-date") is None, "非法日期应返回 None 不炸")
    check(festival.egg_for("1800-01-01") is None, "超范围年份返回 None 不炸")
    # 闰月不算农历节日（lunar.py 已把闰月 lunar_key 置空）
    check(festival.egg_for("2025-07-30") is None, "闰六月初六不应算节日")

    # 3) 文字概率：0 必不写、100 必写、同种子稳定、不同用户落点分散
    e = festival.egg_for("2026-01-01")
    seed = fortune.derive_seed("2026-01-01", "u1", "salt", 97)
    check(festival.pick_text(seed, e, 0) is None, "概率 0 永不写文字")
    got1 = festival.pick_text(seed, e, 100)
    got2 = festival.pick_text(seed, e, 100)
    check(got1 is not None and got1 == got2, "概率 100 必写且同种子稳定")
    check(got1["zh"] in [p[0] for p in e["phrases"]], "抽到的短语必须来自该节日文字池")
    picks = {
        festival.pick_text(fortune.derive_seed("2026-01-01", f"u{i}", "salt", 97), e, 100)["zh"]
        for i in range(40)
    }
    check(len(picks) >= 3, "不同用户应抽到多种文字（不千篇一律）")
    hits = sum(
        1 for i in range(200)
        if festival.pick_text(fortune.derive_seed("2026-01-01", f"h{i}", "salt", 97), e, 35)
    )
    check(10 <= hits <= 160, f"默认概率约 35%，实际 200 人命中 {hits}")
    custom = festival.pick_text(seed, e, 100, "自定义短语A, 自定义短语B")
    check(custom is not None and custom["zh"], "自定义短语应参与抽取")
    empty_egg = {"key": "custom-only", "phrases": []}
    only = festival.pick_text(seed, empty_egg, 100, "只有一句")
    check(only == {"zh": "只有一句", "en": "只有一句"},
          "无内置短语时自定义短语必须被抽到")
    seen = {
        festival.pick_text(fortune.derive_seed("2026-01-01", f"c{i}", "salt", 97),
                           e, 100, "自定义短语A")["zh"]
        for i in range(120)
    }
    check("自定义短语A" in seen and len(seen) > 2,
          "自定义短语应与内置台词一起参与轮换（不覆盖内置）")
    check(festival.pick_text(seed, None, 100) is None, "无彩蛋返回 None")

    # 4) 日历接口与数据
    cal = webui_api._calendar_core(2026, 2, "2026-02-17")
    check(cal["status"] == "ok" and len(cal["data"]["days"]) == 28, "2026-02 有 28 天")
    day17 = next(d for d in cal["data"]["days"] if d["date"] == "2026-02-17")
    check(day17["is_today"] and day17["festivals"] and day17["egg"], "今日标记/节日/彩蛋齐备")
    day18 = next(d for d in cal["data"]["days"] if d["date"] == "2026-02-18")
    check(day18["jieqi"] == "雨水" and day18["egg"] and "初二" in day18["egg"]["name"],
          "节日+节气同日：日历都显示，彩蛋以节日为主")
    check(any(ev["date"] == "2026-02-16" for ev in cal["data"]["events"]),
          "本月事件清单应包含除夕")
    d10 = next(d for d in cal["data"]["days"] if d["date"] == "2026-02-10")
    d11 = next(d for d in cal["data"]["days"] if d["date"] == "2026-02-11")
    check(d10["festivals"][0]["name"] == "北方小年"
          and d11["festivals"][0]["name"] == "南方小年",
          "日历应分别标出北方小年（廿三）与南方小年（廿四）")
    cal4 = webui_api._calendar_core(2026, 4, "2026-04-01")
    m = {d["date"]: d for d in cal4["data"]["days"]}
    check(m["2026-04-04"]["egg"]["name"] == "寒食节" and m["2026-04-05"]["jieqi"] == "清明",
          "日历应显示寒食节与清明节气")
    cal5 = webui_api._calendar_core(2026, 5, "2026-05-01")
    check(any(d["date"] == "2026-05-10" and d["egg"] and d["egg"]["name"] == "母亲节"
              for d in cal5["data"]["days"]), "日历应显示母亲节（5 月第二个周日）")
    check(webui_api._calendar_core(1800, 1)["status"] == "error", "超范围年份返回 err")
    check(webui_api._calendar_core(2026, 13)["status"] == "error", "非法月份返回 err")
    check(webui_api._calendar_core("x", 1)["status"] == "error", "非数字返回 err")
    api_src = (ROOT / "webui_api.py").read_text(encoding="utf-8")
    check('("/calendar", h_calendar, ["GET"])' in api_src, "calendar 路由已注册")
    view_src = (ROOT / "webui-src/src/views/CalendarView.vue").read_text(encoding="utf-8")
    check('apiGet<CalendarPayload>("calendar"' in view_src, "日历页必须调用 calendar 接口")
    check('"/calendar"' in (ROOT / "webui-src/src/main.ts").read_text(encoding="utf-8"),
          "前端路由表缺少 /calendar")
    check('"/calendar"' in (ROOT / "webui-src/src/App.vue").read_text(encoding="utf-8"),
          "控制台菜单缺少 /calendar")

    # 5) 提示词注入与负向词：有文字时放开 text/letters，无文字时仍排除
    egg = festival.egg_for("2026-06-19")
    seed = fortune.derive_seed("2026-06-19", "u1", "salt", 97)
    phrase = festival.pick_text(seed, egg, 100)
    brief_zh = bot_art.scene_brief("selfie", "realistic", {"grade": "吉"}, "zh", "tags",
                                   seed, 12, egg=egg, text_phrase=phrase)
    check("端午" in brief_zh and "龙舟" in brief_zh, "中文简报应带节日名称与画面元素")
    check("自由发挥" in brief_zh and "灵感元素参考" in brief_zh and "不要照抄" in brief_zh,
          "中文简报必须让 LLM 自由发挥设计节日穿搭，参考文案只作灵感")
    check(phrase["zh"] in brief_zh, "中文简报应给出要写的具体文字")
    brief_en = bot_art.scene_brief("selfie", "realistic", {"grade": "吉"}, "en", "tags",
                                   seed, 12, egg=egg, text_phrase=phrase)
    check(egg["name_en"] in brief_en and phrase["en"] in brief_en,
          "英文简报应带英文节日名与英文短语")
    check("Be creative" in brief_en and "only inspiration" in brief_en
          and "do NOT copy" in brief_en,
          "英文简报必须让 LLM 自由发挥，参考文案仅作灵感")
    no_text = bot_art.scene_brief("selfie", "realistic", {"grade": "吉"}, "en", "tags",
                                  seed, 12, egg=egg, text_phrase=None)
    check("do NOT add text" in no_text, "未抽中文字时要保留「不要写文字」规则")
    local = bot_art.local_bot_prompt("life", "realistic", "1girl", {"grade": "吉"},
                                     "zh", "tags", seed, 12, egg=egg, text_phrase=phrase)
    check("端午" in local and phrase["zh"] in local and "艾草香囊" in local,
          "本地兜底也要带节日角色穿搭彩蛋与文字")
    check("text, letters" in bot_art.negative_prompt_for("selfie"),
          "未写文字时负向词应继续排除 text/letters")
    nt = bot_art.negative_prompt_for("selfie", with_text=True)
    check("text, letters" not in nt and "watermark" in nt,
          "写文字时应移除 text/letters 负向词，但保留 watermark/signature")
    hint = bot_art.bot_system_hint("zh", "selfie", "realistic", text_allowed=True)
    check("除指令里明确给出的那一句文字外" in hint, "允许写字时系统提示词要放开指定那一句")

    # 5b) 卡面节日标签
    check(festival.label_for("2026-06-19") == "端午节", "卡面标签：节日应返回节日名")
    check(festival.label_for("2026-12-22") == "冬至", "卡面标签：节气应返回节气名")
    check(festival.label_for("2026-03-15") == "", "卡面标签：普通日子返回空串")
    card_src = (ROOT / "card.py").read_text(encoding="utf-8")
    check("festival_label" in card_src and "_festival.label_for" in card_src,
          "card.py 必须按日期在卡面标注节日/节气")
    check("fl_text = str(festival_label)" in card_src and "rounded_rectangle" in card_src,
          "运势卡头部应绘制节日/节气胶囊标签（且不加字体可能缺形的符号）")

    # 5b2) 短文字也不能写死：优先让 LLM 原创，内置池只作参考/兜底
    sys_prompt = festival.llm_text_system("zh")
    check("只写一句" in sys_prompt and "不要刻板" in sys_prompt,
          "中文文字系统提示词应要求原创一句且不刻板")
    tp = festival.llm_text_prompt(e, "zh")
    check("今天是「元旦」" in tp and "不要照抄" in tp and "原创" in tp,
          "文字提示词应给节日主题与参考风格并要求原创不照抄")
    check("Today is" in festival.llm_text_prompt(e, "en") and "do NOT copy" in festival.llm_text_prompt(e, "en"),
          "英文文字提示词同样要求原创")
    main_text = (ROOT / "main.py").read_text(encoding="utf-8")
    check("async def _festival_text_phrase" in main_text
          and "festival.llm_text_prompt(" in main_text
          and "festival.llm_text_system(" in main_text,
          "main.py 必须优先让 LLM 原创画面短文字")
    check("base = festival.diverse_text(seed, egg, chance, custom)" in main_text
          and "return base" in main_text,
          "LLM 不可用时必须回落到多样化文字生成")

    # 5b3) 几百人同天抽卡的同质化守卫：文字组合要多、画面方向要分散
    many = {
        festival.diverse_text(fortune.derive_seed("2026-01-01", f"u{i}", "salt", 97), e, 100)["zh"]
        for i in range(300)
    }
    check(len(many) >= 150, f"300 个不同用户元旦短文字应足够分散，实际只有 {len(many)} 种")
    d1 = festival.diverse_text(seed, e, 100)
    check(d1 == festival.diverse_text(seed, e, 100), "diverse_text 同种子应稳定")
    check(festival.diverse_text(seed, e, 0) is None, "diverse_text 概率 0 返回 None")
    check(d1 and d1["zh"] and d1["en"], "diverse_text 必须同时给中英文")
    dirs = {
        (d["style_zh"], d["pose_zh"], d["atmo_zh"], d["outfit_zh"])
        for d in (bot_art.festival_directions(
            fortune.derive_seed("2026-01-01", f"d{i}", "salt", 97)) for i in range(60))
    }
    check(len(dirs) >= 20, f"60 个用户的节日画面创作方向应足够分散，实际只有 {len(dirs)} 种")
    egg_x = festival.egg_for("2026-12-25")
    briefs = {
        bot_art.scene_brief("selfie", "realistic", {"grade": "吉"}, "zh", "tags",
                            fortune.derive_seed("2026-12-25", f"b{i}", "salt", 97),
                            12, egg=egg_x)
        for i in range(30)
    }
    check(len(briefs) >= 20, f"同一天 30 个用户的圣诞简报应各不相同，实际 {len(briefs)} 种")
    check(any("本次专属创作方向" in b for b in briefs), "简报必须带按用户变化的专属创作方向")
    locals_ = {
        bot_art.local_bot_prompt("selfie", "realistic", "1girl", {"grade": "吉"}, "zh", "tags",
                                 fortune.derive_seed("2026-12-25", f"l{i}", "salt", 97),
                                 12, egg=egg_x)
        for i in range(30)
    }
    check(len(locals_) >= 20, f"LLM 不可用时 30 个用户的圣诞兜底画面也应不同，实际 {len(locals_)} 种")

    # 5c) 换签（nonce 变）后节日文字也必须换：种子带 reroll_count
    main_src2 = (ROOT / "main.py").read_text(encoding="utf-8")
    check('nonce = int(result.get("reroll_count") or 0)' in main_src2
          and 'scene_seed = fortune.derive_seed(date, uid, salt, 97 + nonce)' in main_src2,
          "换签后场景与节日文字种子必须带上 reroll_count（不能固定 97）")
    e0 = festival.pick_text(fortune.derive_seed("2026-01-01", "u1", "salt", 97), e, 100)
    variants = {
        festival.pick_text(fortune.derive_seed("2026-01-01", "u1", "salt", 97 + n), e, 100)["zh"]
        for n in range(12)
    }
    check(len(variants) >= 3 and e0["zh"] in variants,
          "连抽/换签应能拿到不同的节日文字（不再是同一句）")

    # 6) 配置 / 打包 / 热重载联动
    schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
    for key in ("festival_egg_enabled", "festival_text_enabled",
                "festival_text_chance", "festival_text_custom"):
        check(key in schema, f"_conf_schema.json 缺少 {key}")
    check(schema["festival_text_enabled"]["default"] is False,
          "写文字默认应关闭（用户自行适配能画字的模型）")
    check(schema["festival_egg_enabled"]["default"] is True, "节日彩蛋默认开启")
    slider = schema["festival_text_chance"].get("slider") or {}
    check(slider.get("min") == 0 and slider.get("max") == 100, "概率滑块范围 0-100")
    cfg_view = (ROOT / "webui-src/src/views/ConfigView.vue").read_text(encoding="utf-8")
    for key in ("festival_egg_enabled", "festival_text_enabled",
                "festival_text_chance", "festival_text_custom"):
        check(f'"{key}"' in cfg_view, f"ConfigView 分区表缺少 {key}")
    main_src = (ROOT / "main.py").read_text(encoding="utf-8")
    check("festival.egg_for(date)" in main_src, "main.py 必须调用 festival.egg_for(date)")
    check("festival.diverse_text(" in main_src, "main.py 必须调用 festival.diverse_text 生成文字")
    check('"festival_text_chance"' in main_src and '"festival_text_enabled"' in main_src,
          "main.py 必须读取文字开关与概率配置")
    check("with_text=bool(text_phrase)" in main_src, "负向词开关必须跟随是否写字")
    check('"festival"' in main_src, "热重载列表必须包含 festival")
    zip_ps = (ROOT / "build_zip.ps1").read_text(encoding="utf-8")
    check('"festival.py"' in zip_ps, "build_zip.ps1 includeList 必须包含 festival.py")
    check((ROOT / "pages/console/index.html").exists(), "控制台构建产物存在")

    if FAILED:
        print(f"\n{len(FAILED)} 项失败")
        return 1
    print("\nfestival 测试全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
