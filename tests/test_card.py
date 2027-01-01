# -*- coding: utf-8 -*-
"""card.py 冒烟测试。需 pillow：
uv run --no-project --with pillow python tests/test_card.py
退出码即结论。"""
import io
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import fortune  # noqa: E402
import lexicon  # noqa: E402
import card  # noqa: E402
from PIL import Image  # noqa: E402

FAILED = []


def check(cond, msg):
    if not cond:
        FAILED.append(msg)
        print(f"FAIL: {msg}")


def main() -> int:
    lex = lexicon.load_lexicon()
    ff = card.find_font(None)
    if ff is None:
        print("SKIP: 未找到系统中文字体，跳过渲染断言（部署机按多级查找兜底）")
        return 0
    print(f"font: {ff}")

    # 3.0) v1.11.7：本群数据块的「胶囊 + 昵称完整折行」——名字要显示全，吉凶/分数独立成色块
    _parsed = card.board_from_line("昨日本群 7 人抽签 · 最吉：可可爱爱若梦酱（大吉 96）")
    check(_parsed == {"count": 7, "nickname": "可可爱爱若梦酱", "grade": "大吉", "score": 96},
          f"本群数据文字应被解析成结构化数据，实际 {_parsed}")
    check(card.board_from_line("") is None, "空文本返回 None（整块不画）")
    check(card.board_from_line("昨日本群还没有人抽签，今天来当第一个吧")
          == {"plain": "昨日本群还没有人抽签，今天来当第一个吧"},
          "解析不出结构的文案走 plain（按段落折行，绝不丢内容）")
    check(card.board_from_line("昨日本群 3 人抽签 · 最吉：小凶测（凶 12）")["score"] == 12,
          "两位数分数也要解析出来")
    # 昵称清洗（v1.11.7）：零宽字符造空白名 / 控制符打乱排版 / 空昵称
    check(card.clean_nickname("\u200b\u200b\u3164\ufeff") == "旅人",
          "全是零宽/占位字符的昵称应回落兜底名（否则卡上一片空白）")
    check(card.clean_nickname("") == "旅人" and card.clean_nickname(None) == "旅人",
          "空昵称 / None 都要有兜底名")
    check(card.clean_nickname("　　") == "旅人", "全角空格也算空白")
    check(card.clean_nickname("\u200b小\u200b明\u200b") == "小明", "零宽字符应被删除")
    check(card.clean_nickname("小\n明\r\n酱") == "小 明 酱",
          "换行/回车等控制空白折叠成单个空格（不能让昵称把卡面撑乱）")
    check(card.clean_nickname("  A \t B  ") == "A B", "连续空白折叠")
    check(card.clean_nickname("小明", "旅人") == "小明", "正常昵称原样返回")
    # 字体字形覆盖：不传 font（纯文本回落）时不动名字；传 font 时剔掉画不出的 emoji
    _f_nick = card._font(ff, 38)
    check(card.clean_nickname("\U0001f338可可爱爱\U0001f338") == "\U0001f338可可爱爱\U0001f338",
          "纯文本路径不删 emoji（文字本身支持，名字不该被改）")
    _emoji_clean = card.clean_nickname("\U0001f338可可爱爱\U0001f338", "旅人", _f_nick)
    check("\U0001f338" not in _emoji_clean and "可可爱爱" in _emoji_clean,
          f"卡面路径应剔掉该字体画不出的 emoji（豆腐块），实际 {_emoji_clean!r}")
    check(card.clean_nickname("\U0001f338\U0001f339\U0001f33a", "旅人", _f_nick) == "旅人",
          "整名都是画不出的符号时回落兜底名，不能画一串豆腐块")
    if card.font_has_glyph(_f_nick, "★"):  # 有字形的符号必须留下（不同字体覆盖不同）
        check("★" in card.clean_nickname("★小明★", "旅人", _f_nick), "有字形的符号要保留")
    # 解析回来的昵称同样要清（独立使用 card 时也是干净的名字）
    _bad = card.board_from_line("昨日本群 3 人抽签 · 最吉：\u200b\u3164（大吉 96）")
    check(_bad and _bad["count"] == 3 and card.clean_nickname(_bad["nickname"]) == "旅人",
          f"零宽昵称解析后经清洗应成兜底名，实际 {_bad}")
    check(card.board_from_line("昨日本群 3 人抽签 · 最吉：（大吉 96）")
          == {"count": 3, "nickname": "", "grade": "大吉", "score": 96},
          "昵称缺失的文案也要能解析出吉凶/分数（昵称由布局层补兜底）")
    check(card.board_from_line("昨日本群 5 人抽签 · 最吉：小\u200b明\n酱\r（大吉 96）")
          == {"count": 5, "nickname": "小明 酱", "grade": "大吉", "score": 96},
          "带零宽/换行的昵称必须先清洗再解析（否则锚定正则失配、色块消失）")

    _f38 = card._font(ff, 38)
    # 1024 宽卡：内容宽 = 1024 - 两侧 margin(48)*2 - 两侧内边距(48)*2 = 832；
    # 再减胶囊左右内边距 26*2 = 780，与 card._board_view 的口径一致
    _inner = 832 - 26 * 2
    _nick = "可可爱爱若梦酱" * 5  # 30 字：一行放不下，必折行
    _lines = card._wrap_text(_nick, _f38, _inner, max_lines=3)
    check("".join(_lines) == _nick, f"正常长昵称必须完整折行、一个字不丢，实际 {_lines}")
    check(len(_lines) > 1, f"超出一行的昵称应折成多行，实际 {_lines}")
    check(all(card.draw_len(t, _f38) <= _inner for t in _lines), "每折行都在可用宽度内")
    _capped = card._wrap_text(_nick * 5, _f38, _inner, max_lines=2)
    check(len(_capped) == 2 and _capped[-1].endswith("…"),
          f"病态长昵称按上限折行并在末行省略号，实际 {_capped}")
    # 卡片高度必须跟着昵称行数长（内容不截断，靠加高而不是裁字）
    _args = ("2026-10-12", "星期一", {"name": "新月", "text": "许愿的好时机"}, "")
    _h_short = Image.open(card.render_push_card(
        *_args, cards_root=Path(tempfile.mkdtemp(prefix="moe_b1_")),
        board_line="昨日本群 7 人抽签 · 最吉：小明（大吉 96）")).size[1]
    _h_long = Image.open(card.render_push_card(
        *_args, cards_root=Path(tempfile.mkdtemp(prefix="moe_b2_")),
        board_line="昨日本群 7 人抽签 · 最吉：" + _nick + "（大吉 96）")).size[1]
    check(_h_long > _h_short, f"昵称折行后卡应更高（不裁字），实际 {_h_short} -> {_h_long}")
    # v1.11.8：本群数据块带头像——有图/无图都预留头像位（无图用首字占位圆，版式一致）
    _av_buf = io.BytesIO()
    Image.new("RGB", (80, 80), (232, 106, 138)).save(_av_buf, "PNG")
    _board_short = "昨日本群 7 人抽签 · 最吉：小明（大吉 96）"
    _h_av = Image.open(card.render_push_card(
        *_args, cards_root=Path(tempfile.mkdtemp(prefix="moe_av1_")),
        board_line=_board_short, board_avatar=_av_buf.getvalue())).size[1]
    _h_ph = Image.open(card.render_push_card(
        *_args, cards_root=Path(tempfile.mkdtemp(prefix="moe_av2_")),
        board_line=_board_short)).size[1]
    check(_h_av == _h_ph, f"有图/无图都必须预留头像位（版式一致），实际 {_h_av} vs {_h_ph}")
    _h_plain = Image.open(card.render_push_card(
        *_args, cards_root=Path(tempfile.mkdtemp(prefix="moe_av3_")),
        board_line="昨日本群还没有人抽签，今天来当第一个吧")).size[1]
    check(_h_av > _h_plain, f"纯文字块（昨日无人）不画头像，应更矮，实际 {_h_plain} vs {_h_av}")
    check(card._board_view(card.board_from_line(_board_short), ff, 1.0, 832,
                           has_avatar=True)["avatar_d"] > 0,
          "有「最吉」时布局必须预留头像直径")
    check(card._board_view(card.board_from_line(_board_short), ff, 1.0, 832)["avatar_d"] == 0,
          "未要求头像时不留头像位（独立调用 card 不被强制加头像）")

    r = fortune.roll_fortune(
        fortune.derive_seed("2026-09-27", "utest", "card"), lex, None
    )
    r["date"] = "2026-09-27"
    r["streak"] = 3

    tmp = Path(tempfile.mkdtemp(prefix="moe_card_"))

    # 1) 默认尺寸落盘、可打开、非空白（单联内容多时画布自动加高：高≥配置值）
    p1 = card.render_card(r, tmp, nickname="测试旅人", uid="10086")
    check(Path(p1).is_file(), "卡文件应落盘")
    img = Image.open(p1)
    img.load()
    check(img.size[0] == 1024 and img.size[1] >= 1536,
          f"宽 1024、高≥1536（自动加高），实际 {img.size}")
    lo, hi = img.convert("L").getextrema()
    check(hi - lo > 30, f"卡面应有明暗层次（extrema {lo}~{hi}）")

    # 1b) 节日/节气卡面标注：圣诞、端午等日期渲染不报错且与普通日期产出不同
    r_fest = dict(r, date="2026-06-19")
    p_fest = card.render_card(r_fest, Path(tempfile.mkdtemp(prefix="moe_card_f_")),
                              width=700, height=1200,
                              nickname="测试旅人", uid="10086")
    check(Path(p_fest).is_file(), "节日日期卡面应正常渲染")
    _fest_img = Image.open(p_fest).convert("RGB")
    _plain_img = Image.open(card.render_card(
        dict(r, date="2026-03-15"), Path(tempfile.mkdtemp(prefix="moe_card_p_")),
        width=700, height=1200, nickname="测试旅人", uid="10086")).convert("RGB")
    # 右上角日期下方区域：节日卡应有胶囊标签（与普通卡像素不同）
    box = (int(_fest_img.size[0] * 0.45), int(_fest_img.size[1] * 0.03),
           int(_fest_img.size[0] * 0.92), int(_fest_img.size[1] * 0.12))
    check(_fest_img.crop(box).tobytes() != _plain_img.crop(box).tobytes(),
          "节假日卡面应比普通日期多出节日/节气标注")

    # 2) 确定性：同输入两次渲染字节一致（不同目录避免同名覆盖）
    p2 = card.render_card(dict(r), Path(tempfile.mkdtemp(prefix="moe_card_")),
                          nickname="测试旅人", uid="10086")
    check(Path(p1).read_bytes() == Path(p2).read_bytes(), "同输入渲染必须字节一致")

    # 3) 小尺寸：宽按配置，高随内容只增不减
    p3 = card.render_card(r, Path(tempfile.mkdtemp(prefix="moe_card_")),
                          width=512, height=768, nickname="小", uid="2")
    _s3 = Image.open(p3).size
    check(_s3[0] == 512 and _s3[1] >= 768, f"小尺寸宽 512、高≥768，实际 {_s3}")

    # 3.1) v1.10.23：窄面（700）表头不叠字——昵称先缩字号、再截断，必须放得下
    long_name = "这是一个非常非常长的昵称"
    f_shrunk, t_shrunk = card._shrink_to_fit(long_name, ff, 50, 160, floor=32)
    check(card.draw_len(t_shrunk, f_shrunk) <= 160,
          f"缩字号+截断后必须放得下（{card.draw_len(t_shrunk, f_shrunk):.0f} > 160）")
    check(t_shrunk != long_name and t_shrunk.endswith("…"), f"超长昵称应截断补省略号：{t_shrunk}")
    f_ok, t_ok = card._shrink_to_fit("短名", ff, 50, 400, floor=32)
    check(t_ok == "短名", "放得下时不得改动文案")
    # 窄卡整体仍然可渲染（无异常、宽度按配置）
    check(Image.open(p3).size[0] == 512, "小尺寸渲染不应因表头自适应而失败")

    # 3.2) v1.10.24：单联（没有 AI 牌面）与双联右联必须**同一套版式**——裁出双联右半
    #      与单联面板逐像素比对。以前两者是两份手写布局（边距 104u 对 22u、字号不同、
    #      单联没有塔罗金框、高度还会自动加高）→ 萌绘一出图失败就像换了个插件。
    rt = dict(r, tarot={"name_cn": "皇后", "label": "正位", "name_en": "The Empress",
                        "keywords": "丰饶·温柔·滋养", "interp": "好好犒劳自己。"},
              constellation="天秤座")
    bgp = tmp / "fake_bg.png"
    Image.new("RGB", (700, 1200), (30, 30, 50)).save(bgp)
    p_single = card.render_card(dict(rt), Path(tempfile.mkdtemp(prefix="moe_card_")),
                                width=700, height=1200, nickname="测试旅人", uid="10086")
    p_double = card.render_card(dict(rt), Path(tempfile.mkdtemp(prefix="moe_card_")),
                                width=700, height=1200, nickname="测试旅人", uid="10086",
                                bg_image=str(bgp))
    s_img = Image.open(p_single).convert("RGB")
    d_img = Image.open(p_double).convert("RGB")
    check(s_img.size == (700, 1200),
          f"单联高度应等于配置高度（1200）不再乱长，实际 {s_img.size}")
    _bw = 10  # u = 700/700 = 1 → 面板内缩 10u
    _ps = s_img.crop((_bw, _bw, 700 - _bw, 1200 - _bw))
    _pd = d_img.crop((700 + _bw, _bw, 1400 - _bw, 1200 - _bw))
    check(_ps.tobytes() == _pd.tobytes(),
          "单联与双联右联必须逐像素一致（都得走 _draw_fortune_panel）")

    # 3.5) M4：暗色主题 / 生日描边 / 星座角标 / grade_display 渲染冒烟
    r4 = dict(r)
    r4["birthday_today"] = True
    r4["grade_display"] = "大吉（？）"
    r4["constellation"] = "天秤座"
    p4 = card.render_card(r4, Path(tempfile.mkdtemp(prefix="moe_card_")),
                          theme="dark", nickname="夜旅人", uid="4")
    img4 = Image.open(p4)
    img4.load()
    check(img4.size[0] == 1024 and img4.size[1] >= 1536, f"暗色卡宽 1024、高≥1536，实际 {img4.size}")
    lo4, hi4 = img4.convert("L").getextrema()
    check(hi4 - lo4 > 30, "暗色卡应有明暗层次")

    # 3.55) v1.10.20/21：年份单独放右上角小字，大字日期保持不带年份的主视觉
    check(card.push_date_text("2026-10-08") == "10 月 8 日",
          f"大字日期不带年份，实际 {card.push_date_text('2026-10-08')}")
    check(card.push_date_text("2026-01-01") == "1 月 1 日", "个位数月/日不补零")
    check(card.push_date_text("坏日期") == "坏日期", "解析失败要原样返回，不能把日期弄丢")
    check(card.push_date_text(None) == "None", "None 也不能抛错")
    check(card.push_year_text("2026-10-08") == "2026 年",
          f"右上角年份文案错：{card.push_year_text('2026-10-08')}")
    check(card.push_year_text("坏日期") == "" and card.push_year_text(None) == "",
          "日期解析失败时年份返回空串（宁可不画，也不画出半截年份）")

    # 3.6) M5：推送卡冒烟（v1.10.15 起高度按内容算，620 只是下限）
    p5 = card.render_push_card(
        "2026-09-27", "星期日", {"name": "新月", "text": "许愿的好时机"},
        festival_line="元旦快乐！", accent_hex="#A8D8EA",
        cards_root=Path(tempfile.mkdtemp(prefix="moe_card_")),
    )
    s5 = Image.open(p5).size
    check(s5[0] == 1024 and s5[1] >= 620, f"推送卡宽 1024、高≥620，实际 {s5}")

    # 3.61) v1.10.15：黄历块 / 本群数据 / 指令引导——加块要变高、药丸色要真的画出来、
    #       file_key 要进文件名（多群共用一个名字会互相覆盖：图片是异步上传的）
    p_push = card.render_push_card(
        "2026-09-27", "星期日", {"name": "新月", "text": "许愿的好时机"},
        festival_line="元旦快乐！", accent_hex="#A8D8EA",
        cards_root=Path(tempfile.mkdtemp(prefix="moe_card_")),
        yiji={"yi": ["摸鱼", "奶茶"], "ji": ["内卷", "说大话"]},
        lucky={"color": {"name": "奶油黄", "hex": "#FBE7A1"}, "number": 7, "dir": "东南"},
        board_line="昨日本群 23 人抽签 · 最吉：小明（大吉 96）",
        hint="发送 /星语 抽今日签 ｜ /星语榜 看今日排行",
        # v1.10.17：农历 / 节气两行（超过面板宽度的内容由 _fit_text 截断）
        lunar_line="八月初七 · 丙午马年",
        jieqi_line="秋分——昼夜均分，收支也要平衡。这一句故意写得很长很长很长很长很长很长很长",
        file_key="123456",
    )
    s_push = Image.open(p_push).size
    check(s_push[0] == 1024 and s_push[1] > s5[1],
          f"加内容块后卡应变高，实际 {s5} -> {s_push}")
    check(s_push[1] >= 1100, f"带齐农历+节日+节气+宜忌+幸运+本群数据应 ≥1100，实际 {s_push}")
    # 历法块按「农历/节日/节气」逐行加高：每多一行正好 52 像素
    # （两次渲染必须用不同目录：同名文件会互相覆盖，读出来的高度就是后一张的）
    _cal_args = ("2026-09-27", "星期日", {"name": "新月", "text": "许愿的好时机"}, "元旦快乐！")
    _cal_extra = dict(yiji={"yi": ["摸鱼"], "ji": ["内卷"]}, lunar_line="八月初七 · 丙午马年")
    h_cal2 = Image.open(card.render_push_card(
        *_cal_args, cards_root=Path(tempfile.mkdtemp(prefix="moe_card_")), **_cal_extra)).size[1]
    h_cal3 = Image.open(card.render_push_card(
        *_cal_args, cards_root=Path(tempfile.mkdtemp(prefix="moe_card_")),
        jieqi_line="秋分——昼夜均分", **_cal_extra)).size[1]
    check(h_cal2 + 52 == h_cal3,
          f"多一行历法行应正好高 52 像素，实际 {h_cal2} -> {h_cal3}")
    # 历法行的文案长度上限：卡片一行放不下就会被截断（写成 30+ 字等于白写）
    longest = max(
        [(len(t), t) for t in lex["festivals"].values() for t in t]
        + [(len(t), t) for t in (lex.get("lunar_festivals") or {}).values() for t in t]
        + [(len(t), t) for t in (lex.get("jieqi") or {}).values() for t in t]
    )
    check(longest[0] <= 23, f"节日/节气文案最长 {longest[0]} 字（{longest[1]}），卡上会被截断")
    check(Path(p_push).name == "push_2026-09-27_123456.png",
          f"file_key 必须进文件名，实际 {Path(p_push).name}")
    img_push = Image.open(p_push).convert("RGB")
    counts_push = img_push.getcolors(maxcolors=1024 * 1024) or []
    for label, target in (("宜", (0x7F, 0xB9, 0x8A)), ("忌", (0xD9, 0x8A, 0x9B))):
        check(any(abs(c[1][0] - target[0]) <= 2 and abs(c[1][1] - target[1]) <= 2
                  and abs(c[1][2] - target[2]) <= 2 for c in counts_push),
              f"{label} 药丸底色必须成片出现在卡上（{target}）")
    # 幸运色色块也必须是那个颜色（奶油黄 #FBE7A1）
    check(any(abs(c[1][0] - 0xFB) <= 2 and abs(c[1][1] - 0xE7) <= 2
              and abs(c[1][2] - 0xA1) <= 2 for c in counts_push),
          "幸运色色块必须与配色一致（#FBE7A1）")
    check(s_push[1] >= 900, f"带齐四块（宜忌/幸运/数据/引导）的推送卡高应 ≥900，实际 {s_push}")

    # 3.7) M8：塔罗双联（有 AI 牌面 → 1400x1200 横图；无图 → 单联 700x1200 不留空白）
    fake_side = Path(tempfile.mkdtemp(prefix="moe_card_")) / "ai.png"
    Image.new("RGB", (700, 1200), (40, 36, 80)).save(fake_side)
    r6 = dict(r)
    r6["tarot"] = {"name_cn": "星星", "name_en": "The Star",
                   "keywords": "希望 · 疗愈 · 星光", "reversed": False, "label": "正位"}
    p6 = card.render_card(r6, Path(tempfile.mkdtemp(prefix="moe_card_")),
                          width=700, height=1200, nickname="塔罗客", uid="6",
                          bg_image=str(fake_side))
    check(Image.open(p6).size == (1400, 1200), f"塔罗双联应 1400x1200，实际 {Image.open(p6).size}")
    p7 = card.render_card(r6, Path(tempfile.mkdtemp(prefix="moe_card_")),
                          width=700, height=1200, nickname="塔罗客", uid="6",
                          bg_image=None)
    _s7 = Image.open(p7).size
    check(_s7[0] == 700 and _s7[1] >= 1200, f"无图单联宽 700、高≥1200（自动加高），实际 {_s7}")

    # 4) 长签文换行：每行不超宽（允许单字超宽的容差）
    f40 = card._font(ff, 40)
    lines = card._wrap("星" * 120, f40, 800)
    check(len(lines) > 1, "长文本应换行")
    check(all(card.draw_len(l, f40) <= 840 for l in lines), "每行宽度应受限")

    # 5) 粗体变体：msyh 环境应命中 msyhbd
    bv = card._bold_variant(ff)
    check(Path(bv).is_file(), "粗体变体必须指向存在的字体文件")

    # 6) M9 星尘展示：单联/塔罗双联带 stardust 参数渲染冒烟（不炸即过）
    p8 = card.render_card(r, Path(tempfile.mkdtemp(prefix="moe_card_")),
                          nickname="攒星人", uid="8",
                          stardust_today=23, stardust_total=456)
    _s8 = Image.open(p8).size
    check(Path(p8).is_file() and _s8[0] == 1024 and _s8[1] >= 1536,
          f"单联星尘行渲染（宽 1024、高≥1536），实际 {_s8}")
    p9 = card.render_card(r6, Path(tempfile.mkdtemp(prefix="moe_card_")),
                          width=700, height=1200, nickname="塔罗客", uid="8",
                          bg_image=str(fake_side), stardust_today=23, stardust_total=456)
    check(Image.open(p9).size == (1400, 1200), "塔罗双联星尘块渲染")

    # 7) M9 提示卡六件套：落盘 + 可打开 + 非空白
    misc = Path(tempfile.mkdtemp(prefix="moe_card_"))
    pw = card.render_wallet_card("攒星人", 456, [("换签卡", 1), ("厄运护身符", 2),
                                                 ("连签保护卡", 0), ("幸运香烛", 3)],
                                 misc, file_key="t", uid="10086", today_gain=23,
                                 date_str="2026-09-27", accent_hex="#A8D8EA")
    check(Path(pw).is_file(), "钱包卡落盘")
    ps = card.render_shop_card("攒星人", [(n, 80 + i * 10, f"道具 {n} 的说明文字，测试换行宽度是否正常",
                                           i) for i, n in
                                          enumerate(("换签卡", "厄运护身符", "连签保护卡", "幸运香烛"))],
                               misc, file_key="t", uid="10086")
    check(Path(ps).is_file(), "商店卡落盘")
    pr = card.render_rank_card("今日星语榜", [(1, "甲", "95", ""), (2, "乙", "88", ""),
                                             (3, "丙", "80", ""), (4, "丁", "70", "")],
                               misc, file_key="t", date_str="2026-09-27")
    check(Path(pr).is_file(), "榜单卡落盘")
    pr0 = card.render_rank_card("今日星语榜", [], misc, file_key="empty")
    check(Path(pr0).is_file(), "空榜单卡（空状态）落盘")
    pp = card.render_pk_card("甲", 95, "乙", 88, "甲 胜！", "今天的星星偏向了你。",
                             misc, file_key="t", winner="left", accent_hex="#F0A0B8")
    check(Path(pp).is_file(), "PK 卡落盘")
    pn = card.render_notice_card("购买成功", ["换签卡 ×1", "花费 80 星尘，余额 20", "当前持有 ×2"],
                                 misc, file_key="t", footer="使用：/星语使用 <名称>")
    check(Path(pn).is_file(), "通知卡落盘")
    # 日历：2026-09（1 号周二，30 天，跨 5 周）；含已占卜/未占卜/未来/今日
    cal_days = {"2026-09-05": ("大吉", 92), "2026-09-14": ("凶", 33), "2026-09-27": ("吉", 77)}
    pc = card.render_calendar_card(2026, 9, cal_days, misc, file_key="t",
                                   today="2026-09-27", nickname="攒星人",
                                   accent_hex="#A8D8EA", stats={"drawn": 3, "daji": 1, "avg": 67, "stardust": 456})
    check(Path(pc).is_file(), "日历卡落盘")
    pc2 = card.render_calendar_card(2026, 2, {}, misc, file_key="t2",
                                    today="", nickname="攒星人", stats={"drawn": 0, "daji": 0, "avg": 0, "stardust": None})
    check(Image.open(pc2).size[0] == 1000, "平年二月（4 周）日历渲染")
    for p in (pw, ps, pr, pr0, pp, pn, pc, pc2):
        im = Image.open(p)
        im.load()
        lo_, hi_ = im.convert("L").getextrema()
        check(hi_ - lo_ > 30, f"提示卡应有明暗层次：{Path(p).name} {lo_}~{hi_}")

    # 8) 字体风格（v1.9.7）：按文件名挑圆体、坏候选不挡路、emoji 字体必须被跳过。
    #    不依赖任何其它插件——测试用「系统字体改名」造样本。
    import shutil

    font_dir = Path(tempfile.mkdtemp(prefix="moe_font_"))
    base_font = card.find_font(None, [])
    check(bool(base_font), "应能找到系统字体用于构造测试样本")
    rounded_like = font_dir / "MyRoundedCN-Regular.ttf"
    emoji_like = font_dir / "NotoColorEmoji.ttf"
    broken_like = font_dir / "AaaRoundedBroken.ttf"  # 垃圾内容：必须探测为不可加载
    if base_font and Path(str(base_font)).is_file():
        shutil.copyfile(str(base_font), str(rounded_like))
        shutil.copyfile(str(base_font), str(emoji_like))
    broken_like.write_bytes(b"not a font file")

    named = [Path(p).name for p in card.list_fonts_by_hint([font_dir], ("rounded",))]
    check(named == ["AaaRoundedBroken.ttf", "MyRoundedCN-Regular.ttf"],
          f"list_fonts_by_hint 应列出全部名字匹配项（含读不了的、跳过 emoji），实际 {named}")
    picked = card.find_font_by_hint([font_dir], ("rounded",))
    check(picked is not None and Path(str(picked)).name == "MyRoundedCN-Regular.ttf",
          f"应按名字挑到可加载的圆体（坏候选不挡路），实际 {picked}")
    check(card._display_font_file(str(rounded_like)) == str(rounded_like),
          "圆体风格下展示字体不再替换为楷体")
    check(card.find_font_by_hint([font_dir], ("不存在的关键词",)) is None,
          "名字对不上时返回 None（不硬塞别的字体）")
    check(card.find_font_by_hint([font_dir / "no_such_dir"], ("rounded",)) is None,
          "目录不存在时返回 None")
    check(card._font_loadable(str(font_dir / "nope.ttf")) is False, "坏路径应探测为不可加载")
    check(card.find_font(str(font_dir / "nope.ttf"), []) is not None, "显式路径不存在时回落系统")
    check("sibling_font_dirs" not in dir(card), "不得再有「借用其它插件字体」的接口")

    # 8.1) 真实 woff2 圆体（模拟 data/fonts/ResourceHanRoundedCN-Medium.woff2）：
    #      仅当本机恰好存在样本时才跑——不是依赖，是拿真文件验证 FreeType 的 woff2 能力。
    samples = sorted(
        (Path(__file__).resolve().parents[2] / "astrbot_plugin_box").glob(
            "core/resource/*ounded*.woff2")
    )
    if samples:
        pub = Path(tempfile.mkdtemp(prefix="moe_pub_")) / "fonts"
        pub.mkdir(parents=True, exist_ok=True)
        target = pub / "ResourceHanRoundedCN-Medium.woff2"
        shutil.copyfile(str(samples[0]), str(target))
        picked_w2 = card.find_font_by_hint([pub], ("rounded",))
        check(picked_w2 == str(target),
              f"公共目录里的真实 woff2 圆体应被挑中，实际 {picked_w2}")
        check(card._font_loadable(str(target)),
              "本机 FreeType 应能加载 woff2（不能加载时插件会告警并回落默认字体）")

    # 8.2) resolve_font（v1.9.9）：路径 / 文件名 / 字体名三种写法都要能解析到同一个文件
    named_dir = Path(tempfile.mkdtemp(prefix="moe_res_"))
    only = named_dir / "ResourceHanRoundedCN-Medium.ttf"
    shutil.copyfile(str(base_font), str(only))
    decoy_dir = Path(tempfile.mkdtemp(prefix="moe_decoy_"))
    decoy = decoy_dir / "ResourceHanRoundedCN-Medium-Bold.ttf"  # 同样能模糊命中：测试精确优先
    shutil.copyfile(str(base_font), str(decoy))

    p_file, why_file = card.resolve_font("ResourceHanRoundedCN-Medium.ttf", [named_dir])
    check(p_file == str(only) and "文件名" in why_file,
          f"resolve_font 文件名写法应命中（{why_file}）")
    p_case, _ = card.resolve_font("resourcehanroundedcn-medium.TTF", [named_dir])
    check(p_case == str(only), "resolve_font 文件名匹配忽略大小写")
    p_name, why_name = card.resolve_font("Resource Han Rounded", [named_dir])
    check(p_name == str(only) and "字体名" in why_name,
          f"resolve_font 字体名写法应命中（{why_name}）")
    p_short, _ = card.resolve_font("resourcehanrounded", [named_dir])
    check(p_short == str(only), "resolve_font 简写字体名应模糊命中")
    p_path, why_path = card.resolve_font(str(only), [])
    check(p_path == str(only) and "路径" in why_path, f"resolve_font 绝对路径应命中（{why_path}）")
    check(card.resolve_font("", [named_dir])[0] is None, "空配置应解析为 None")
    p_pri, _ = card.resolve_font("ResourceHanRoundedCN-Medium.ttf", [decoy_dir, named_dir])
    check(p_pri == str(only), f"文件名精确匹配优先于模糊匹配（不被前一个目录抢走），实际 {p_pri}")
    p_miss, why_miss = card.resolve_font("NoSuchFont", [named_dir])
    check(p_miss is None and "没有名为" in why_miss, f"找不到需说明原因，实际 {why_miss}")
    p_bad, why_bad = card.resolve_font(str(broken_like), [])
    check(p_bad is None and "无法加载" in why_bad, f"坏字体需给出可读原因，实际 {why_bad}")

    # 8.3) 字体候选目录（v1.9.9）：AstrBot 公共 data/fonts 由插件数据目录反推两级
    dd = "/AstrBot/data/plugin_data/astrbot_plugin_moe_star_whisper"
    dirs = card.font_dirs(dd)
    check(Path(dirs[0]) == Path(dd) / "fonts",
          f"第一候选应是插件自己的 fonts/，实际 {dirs[0]}")
    check(Path(dirs[1]) == Path("/AstrBot/data/fonts"),
          f"第二候选应是 AstrBot 公共 data/fonts（反推两级），实际 {dirs[1]}")
    check(Path(dirs[2]) == Path("data/fonts"),
          f"第三候选为 cwd 兜底写法，实际 {dirs[2]}")

    # 9) sanitize_name（v1.10.2）：QQ 昵称里的换行/制表/零宽字符不能上卡
    check(card.sanitize_name("小\n明\t吧  ") == "小 明 吧",
          "换行/制表/多余空格应压成单个空格")
    check(card.sanitize_name("A\u200bB\ufeffC") == "ABC",
          "零宽字符应直接删除而不是变成空格")
    check(card.sanitize_name(None) == "" and card.sanitize_name("   ") == "",
          "空/None 应得到空串")
    check(card.sanitize_name("  星语者  ") == "星语者", "首尾空白应去掉")
    cleaned_long = card.sanitize_name("很" * 30)
    check(len(cleaned_long) == 16 and cleaned_long.endswith("…"),
          f"超长昵称应截断到 16 字并带省略号，实际长度 {len(cleaned_long)}")

    # 10) 多主题（v1.10.3）：主题不止换色——边框/装饰随主题变；榜单头像列
    for t in ("tarot", "sakura", "mint"):
        tdef = card._THEME_DEFS.get(t)
        check(bool(tdef) and tdef.get("border") and tdef.get("ink") and tdef.get("line"),
              f"主题 {t} 的定义必须完整（border/ink/line）")
    p_tarot = card.render_notice_card("主题冒烟", ["塔罗牌主题"], misc,
                                      file_key="theme_tarot", theme="tarot")
    im_t = Image.open(p_tarot)
    im_t.load()
    lo_t, hi_t = im_t.convert("L").getextrema()
    check(hi_t - lo_t > 30, f"塔罗主题卡应正常渲染，实际 {lo_t}~{hi_t}")
    p_sakura = card.render_notice_card("主题冒烟", ["樱花主题"], misc,
                                       file_key="theme_sakura", theme="sakura")
    check(Path(str(p_sakura)).is_file(), "樱花主题卡应正常渲染")
    p_mint = card.render_notice_card("主题冒烟", ["薄荷主题"], misc,
                                     file_key="theme_mint", theme="mint")
    check(Path(str(p_mint)).is_file(), "薄荷主题卡应正常渲染")

    # 榜单头像列：真头像 bytes 与 None（首字占位）都要渲染成功
    av_buf = io.BytesIO()
    Image.new("RGB", (60, 60), (200, 120, 160)).save(av_buf, "PNG")
    p_av = card.render_rank_card(
        "今日星语榜", [(1, "甲", "95", ""), (2, "乙", "88", "")], misc,
        file_key="av", subtitle="萌萌星语 · 本群成员 3 人", date_str="2026-09-28",
        avatars=[av_buf.getvalue(), None],
    )
    im_a = Image.open(p_av)
    im_a.load()
    lo_a, hi_a = im_a.convert("L").getextrema()
    check(hi_a - lo_a > 30, f"带头像榜单应正常渲染，实际 {lo_a}~{hi_a}")

    # 吉凶徽章（v1.10.10）：rows 第 5 项填档位就要真画出档位色徽章；
    # 4 元组老写法（上面 pr/p_av）继续可用且不画徽章列
    p_gr = card.render_rank_card(
        "今日星语榜",
        [(1, "甲", "95", "", "大吉"), (2, "乙", "90", "", "吉"), (3, "丙", "85", "", "中吉"),
         (4, "丁", "80", "", "小吉"), (5, "戊", "75", "", "凶"), (6, "己", "70", "", "大凶")],
        misc, file_key="grade", subtitle="萌萌星语 · 本群成员 3 人", date_str="2026-09-28",
        accent_hex="#A8D8EA",  # 蓝色强调色，避免与档位色撞车影响下面的取色断言
        grade_colors=lex.get("grade_colors"),
    )
    im_g = Image.open(p_gr).convert("RGB")
    im_g.load()
    gw, gh = im_g.size
    px = im_g.load()

    def _hits(rgb):
        return sum(1 for x in range(0, gw, 2) for y in range(0, gh, 2)
                   if px[x, y] == rgb)

    # 六档徽章都必须画**词库原色**（不许调深浅：一调「小吉」就撞「大凶」），
    # 对比度靠字色解决，所以这里只校验底色
    for grade, want in (("大吉", (232, 106, 138)), ("吉", (240, 160, 184)),
                        ("中吉", (232, 196, 106)), ("小吉", (168, 200, 232)),
                        ("凶", (155, 168, 184)), ("大凶", (122, 134, 168))):
        hit = _hits(want)
        check(hit > 200, f"「{grade}」徽章应画出词库档位色 {want}，实际采样命中 {hit}")

    # 帮助图文件名带主题：换风格即新文件，避免协议端拿旧缓存图充数
    p_help = card.render_help_card([("基础", [("/星语", "抽一支今日签")])], misc, theme="tarot")
    check(Path(str(p_help)).name == "help_tarot.png", f"帮助图文件名应带主题，实际 {p_help}")

    # 10.1) 主题明暗判定回归（v1.10.11）：tarot 本身是暗色主题（_THEME_DEFS.dark=True），
    #       但早先日历/钱包等提示卡用「主题字符串 == "dark"」自判明暗，塔罗主题走了
    #       亮色分支——日历格底混成浅米色、分数又是主题墨色（米金），米金配米金看不清。
    #       修复后明暗唯一来源是底座 ctx["dark"]；这里锁死判定 + 塔罗日历墨色文字压暗底。
    ctx_t = card._utility_card_base(900, 500, "#F6C6D3", ff, "探针", "探针", theme="tarot")
    check(ctx_t.get("dark") is True, "tarot 主题底座应判定为暗色（ctx['dark']）")
    ctx_s = card._utility_card_base(900, 500, "#F6C6D3", ff, "探针", "探针", theme="sakura")
    check(ctx_s.get("dark") is False, "sakura 主题底座应判定为亮色（ctx['dark']）")
    ctx_d = card._utility_card_base(900, 500, "#F6C6D3", ff, "探针", "探针", dark=True)
    check(ctx_d.get("dark") is True, "dark=True 底座应判定为暗色（ctx['dark']）")

    def _lum(rgb):
        return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]

    pc_t = card.render_calendar_card(
        2026, 9, {"2026-09-05": ("大吉", 92), "2026-09-14": ("凶", 33), "2026-09-27": ("吉", 77)},
        misc, file_key="tarot", today="2026-09-27", nickname="攒星人", theme="tarot")
    im_ct = Image.open(pc_t).convert("RGB")
    im_ct.load()
    w_c, h_c = im_ct.size
    px_c = im_ct.load()
    tarot_ink = tuple(card._THEME_DEFS["tarot"]["ink"])
    nbs = []  # 墨色像素右下方 7px 处的亮度（文字笔画外≈格底/面板底色）
    ink_hits = 0
    for x in range(0, w_c - 8, 2):
        for y in range(0, h_c - 8, 2):
            if px_c[x, y] == tarot_ink:
                ink_hits += 1
                nbs.append(_lum(px_c[x + 7, y + 7]))
    check(ink_hits > 100, f"塔罗日历应画出主题墨色文字（标题/分数），命中 {ink_hits}")
    if nbs:
        nbs.sort()
        med = nbs[len(nbs) // 2]
        check(med < 120,
              f"塔罗日历墨色文字必须压在暗底上（修复前格底走亮色分支，底约 192），实际中位 {med:.0f}")


    # 圆体渲染冒烟：能落盘且非空白
    p_rounded = card.render_rank_card(
        "今日星语榜", [(1, "甲", "95", ""), (2, "乙", "88", "")], misc,
        file_key="rounded", subtitle="萌萌星语 · 本群成员 3 人", date_str="2026-09-28",
        font_path=str(rounded_like), extra_font_dirs=[font_dir],
    )
    im_r = Image.open(p_rounded)
    im_r.load()
    lo_r, hi_r = im_r.convert("L").getextrema()
    check(hi_r - lo_r > 30, f"圆体风格卡应正常渲染，实际 {lo_r}~{hi_r}")

    if FAILED:
        print(f"\n{len(FAILED)} 项失败")
        return 1
    print("\ncard.py 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
