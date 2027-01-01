# -*- coding: utf-8 -*-
"""Bot 主题出图：以可配置的 bot 外貌提示词为硬锚点，围绕 bot 扩展多种画面类型。

与 fortune.py 的「塔罗牌面提示词」并列，互不污染：
- fortune.py 负责「今日牌面意象」这条旧链路（mode=tarot）；
- 本模块负责「bot 本人出镜」的自拍 / 生活照 / 卡牌 / 写真 / 立绘 / 壁纸（mode=bot / mixed）。

设计要点：
1. 外貌锚点由 config 的 bot_appearance_prompt 提供，**绝不读取 AstrBot 人格人设**；
2. 锚点不交给 LLM 改写，最终提示词里硬拼在最前面，保证跨图角色一致；
3. LLM 只负责围绕 bot 扩展「姿态 / 服装 / 场景 / 镜头 / 光影 / 氛围」，
   并按当日运势（吉凶、幸运色、月相）与真实时段做贴合；
4. 场景、变体、尺寸都由 (日期, 用户, 盐) 派生，同一天补出图得到同一类画面。
"""
import base64
import hashlib
import re
from pathlib import Path


def _cjk_count(text: str) -> int:
    return sum(1 for c in str(text or "") if "\u4e00" <= c <= "\u9fff")


def needs_translation(appearance: str, lang: str) -> bool:
    """判断配置的外貌锚点是否需要按目标提示词语言转换。"""
    text = str(appearance or "").strip()
    if not text:
        return False
    cn = _cjk_count(text)
    if lang == "en":
        return cn > 0
    en = sum(1 for c in text if c.isascii() and c.isalpha())
    return cn == 0 and en >= 8


def appearance_cache_key(appearance: str, lang: str) -> str:
    """翻译缓存键：原文 + 目标语言的 sha256，改外貌即自动失效。"""
    raw = f"{lang}|{appearance}".encode("utf-8")
    return "bot_appearance:" + hashlib.sha256(raw).hexdigest()[:32]


def appearance_translate_system(lang: str) -> str:
    if lang == "en":
        return ("You translate a character appearance description into English "
                "image-generation tags. Preserve every detail exactly: hair color, "
                "eye color, hairstyle, body type, outfit, accessories and markings. "
                "Never invent or drop features. Output ONLY the translated tags, "
                "no Chinese, no explanation.")
    return ("你把一个角色的英文外貌标签改写成中文画面外貌描述，供文生图使用。"
            "逐项保留发色、瞳色、发型、体型、服饰、配饰与特征，不新增、不省略；"
            "只输出中文描述本身，不要解释。")


def appearance_translate_prompt(appearance: str, lang: str) -> str:
    text = str(appearance or "").strip()
    if lang == "en":
        return ("把下面的角色外貌描写改写成一行英文 Danbooru 风格标签，供文生图使用。"
                "必须逐项保留发色、瞳色、发型、体型、服饰、配饰与特征，"
                "不新增、不省略、不改写设定；只输出逗号分隔的英文小写标签，"
                "不要中文、不要句子、不要解释：\n" + text)
    return ("把下面的英文角色外貌标签改写成一段中文画面外貌描述，供文生图使用。"
            "必须逐项保留发色、瞳色、发型、体型、服饰、配饰与特征，"
            "不新增、不省略、不改写设定；只输出中文描述本身，不要解释：\n" + text)

_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_MD5_MAX_BYTES = 24 * 1024 * 1024


# ---------- 场景定义 ----------
# style: "anime" / "realistic" ——「画风=按类型自动」时的默认倾向
# zh / en: 场景构图与镜头要求；bot 本人的外貌由锚点单独注入，不写在此处
SCENES = {
    "selfie": {
        "name": "自拍照",
        "style": "realistic",
        "zh": ("第一人称手持自拍视角，bot 本人举着手机对着镜头或镜子，"
               "半身近景，轻微广角透视，自然放松的微笑或俏皮神情，"
               "随手的生活化穿搭，真实手机自拍质感"),
        "en": ("first-person selfie, the same bot character holding a phone toward "
               "the camera or a mirror, upper body close-up, slight wide-angle lens, "
               "relaxed natural smile or playful expression, casual everyday outfit, "
               "candid phone camera look"),
    },
    "life": {
        "name": "生活照",
        "style": "realistic",
        "zh": ("bot 本人的日常随手抓拍，中景，在窗边咖啡馆、街角或书桌前做一件小事"
               "（看书、喝饮品、逗猫、整理花束），自然姿态不摆拍，温暖的生活气息"),
        "en": ("candid slice-of-life photo of the same bot character, medium shot, "
               "doing something small by a cafe window or desk, natural unposed "
               "gesture, warm everyday atmosphere"),
    },
    "card": {
        "name": "卡牌图",
        "style": "anime",
        "zh": ("以 bot 本人为主角的星语牌面插画，华丽对称的星月牌框完整可见且不被裁切，"
               "画面铺满画布无白边，身着与今日幸运色呼应的服饰，手持星芒道具，"
               "神秘学纹样环绕，竖版居中构图"),
        "en": ("mystical fortune card illustration starring the same bot character, "
               "ornate symmetrical star-and-moon card frame fully visible and not "
               "cropped, illustration fills the entire canvas edge to edge with no "
               "blank white margins, outfit echoing today's lucky color, holding a "
               "starlight charm, centered portrait composition"),
    },
    "portrait": {
        "name": "写真",
        "style": "realistic",
        "zh": ("bot 本人的精致写真，半身至七分身人像，专业布光，浅景深虚化背景，"
               "细腻皮肤与发丝质感，优雅或清新的情绪表达，杂志画报级构图"),
        "en": ("polished portrait photoshoot of the same bot character, waist-up to "
               "three-quarter portrait, professional lighting, shallow depth of field "
               "with softly blurred background, fine skin and hair detail, elegant or "
               "fresh mood, editorial composition"),
    },
    "standing": {
        "name": "立绘",
        "style": "anime",
        "zh": ("bot 本人的全身角色立绘，站立姿态完整从头到脚入画，"
               "清晰展示服装与配饰全貌，干净简洁的背景，赛璐璐上色与精细线稿，"
               "角色设定图质感"),
        "en": ("full-body character standing illustration of the same bot character, "
               "complete head-to-toe pose, full outfit and accessories clearly shown, "
               "clean simple background, cel shading with crisp linework, character "
               "design sheet quality"),
    },
    "wallpaper": {
        "name": "壁纸",
        "style": "anime",
        "zh": ("以 bot 本人为视觉中心的壁纸画面，人物位于画面一侧或中央偏下，"
               "留出通透的背景空间（星空、花海、窗景或云海），氛围空灵舒展，"
               "无边框无文字，适合作为桌面背景"),
        "en": ("wallpaper artwork with the same bot character as the visual focus, "
               "placed to one side or lower center, generous open background space "
               "(starry sky, flower field, window view or sea of clouds), airy "
               "expansive mood, no frame, no text, suitable as desktop wallpaper"),
    },
}

# 允许用户在配置里写中文名或英文 key
SCENE_ALIASES = {
    "自拍": "selfie", "自拍照": "selfie", "selfie": "selfie",
    "生活": "life", "生活照": "life", "日常": "life", "life": "life",
    "卡牌": "card", "卡牌图": "card", "卡面": "card", "card": "card",
    "写真": "portrait", "portrait": "portrait", "照片": "portrait",
    "立绘": "standing", "standing": "standing", "全身": "standing",
    "壁纸": "wallpaper", "wallpaper": "wallpaper",
}
DEFAULT_SCENE_TYPES = ["自拍", "生活照", "卡牌", "写真", "立绘", "壁纸"]

STYLE_ZH = {
    "anime": "动漫风格，赛璐璐上色，精致线稿，画质精美",
    "realistic": "写实摄影质感，自然光影，真实皮肤与发丝细节，画质细腻",
}
STYLE_EN = {
    "anime": "anime style, cel shading, crisp linework, masterpiece, best quality",
    "realistic": "photorealistic, natural lighting, realistic skin and hair detail, "
                 "masterpiece, best quality",
}

# 按时段收窄光线描写，避免「深夜自拍却顶着正午烈日」
TIME_LIGHT = (
    ((5, 9), ("清晨柔和天光", "soft early morning daylight")),
    ((9, 16), ("明亮自然的日间光线", "bright natural daytime light")),
    ((16, 19), ("黄昏暖金色光线", "warm golden hour light")),
    ((19, 23), ("室内暖灯与窗外夜色", "warm indoor lamp light with night outside")),
    ((23, 24), ("安静的夜灯氛围", "quiet night lamp ambience")),
    ((0, 5), ("安静的夜灯氛围", "quiet night lamp ambience")),
)
VARIATIONS = (
    ("窗边的绿植与柔和光影", "potted plants by a window with soft shadows"),
    ("略带胶片颗粒的温柔色调", "gentle film-grain color tone"),
    ("清爽干净的浅色系布景", "clean airy pastel setting"),
    ("静谧的星光与微光点缀", "quiet starlight and subtle glimmer"),
)


def _norm_list(raw) -> list:
    if isinstance(raw, (list, tuple)):
        return [str(x).strip() for x in raw if str(x).strip()]
    return [x.strip() for x in str(raw or "").replace("，", ",").split(",") if x.strip()]


def normalize_scene_types(raw) -> list:
    """把配置里的场景池归一成已知场景 key，至少保留一个兜底类型。"""
    out = []
    for item in _norm_list(raw):
        key = SCENE_ALIASES.get(item.lower().strip(), SCENE_ALIASES.get(item.strip(), ""))
        if key and key in SCENES and key not in out:
            out.append(key)
    return out or ["selfie", "life", "card", "portrait", "standing", "wallpaper"]


def pick_scene(seed: bytes, types=None, mode: str = "bot") -> str:
    """按种子确定性挑场景；mode=tarot 保持旧牌面，mixed 约一半概率走旧牌面。"""
    valid = normalize_scene_types(types)
    mode = str(mode or "bot").lower()
    if mode == "tarot":
        return "tarot"
    n = int.from_bytes(hashlib.sha256(seed + b"|scene").digest()[:8], "big")
    if mode == "mixed" and n % 2 == 0:
        return "tarot"
    return valid[n % len(valid)]


def resolve_style(style_cfg: str, scene: str) -> str:
    """'auto' 按场景倾向，否则 anime / realistic。"""
    s = str(style_cfg or "auto").lower().strip()
    if s in ("anime", "realistic"):
        return s
    info = SCENES.get(scene) or {}
    return info.get("style", "anime")


def anchor_of(appearance: str, lang: str = "en") -> str:
    """外貌锚点（原样返回，绝不改写）。留空时回落通用单人少女锚点。"""
    text = str(appearance or "").strip()
    if text:
        return text[:600]
    return ("一位固定的动漫少女，发色瞳色与服饰特征始终一致，画面中只有她一个人"
            if lang == "zh" else
            "1girl, solo, one consistent anime girl, fixed hairstyle, eye color and "
            "outfit features across all images")


def _light_of(hour: int, lang: str) -> str:
    for (lo, hi), zh_en in TIME_LIGHT:
        if lo <= hour < hi:
            return zh_en[0] if lang == "zh" else zh_en[1]
    return TIME_LIGHT[0][1][0] if lang == "zh" else TIME_LIGHT[0][1][1]


def _mood_of(result: dict, lang: str) -> str:
    grade = str((result or {}).get("grade") or "")
    moods_zh = {
        "大吉": "雀跃明亮、笑意盈盈", "吉": "温柔含笑、心情轻快",
        "中吉": "平静从容、淡淡欢喜", "小吉": "羞涩可爱、元气满满",
        "凶": "略带忧郁、安静沉思", "大凶": "委屈嘟嘴、需要安慰",
    }
    moods_en = {
        "大吉": "radiant smile, joyful sparkle", "吉": "gentle smile, warm cheer",
        "中吉": "calm and serene expression", "小吉": "shy cute smile",
        "凶": "quiet melancholy, thoughtful", "大凶": "tearful pout, needing comfort",
    }
    return (moods_zh if lang == "zh" else moods_en).get(
        grade, "温柔自然" if lang == "zh" else "gentle natural expression")


# 词库里的幸运色都是中文诗意名（樱粉/雾灰蓝/落日橘…）；英文提示词需映射成英文色系，
# 否则 fortune.lang_matches 会判语言不合规、且英文底模读不懂中文色名
COLOR_EN_HINTS = (
    ("粉", "soft pink"), ("红", "soft crimson"), ("蓝", "sky blue"),
    ("绿", "mint green"), ("黄", "cream yellow"), ("紫", "lavender"),
    ("橙", "peach orange"), ("橘", "warm orange"), ("银", "pearl silver"),
    ("金", "soft gold"), ("白", "pearl white"), ("灰", "misty grey"),
    ("棕", "warm beige"), ("沙", "warm sand"),
)


def _color_of(result: dict, lang: str) -> str:
    color = str(((result or {}).get("lucky_color") or {}).get("name") or "").strip()
    if not color:
        return ""
    if lang == "zh":
        return f"幸运色{color}点缀"
    en = next((phrase for ch, phrase in COLOR_EN_HINTS if ch in color), "pastel")
    return f"accented with lucky color {en}"


# ---------- 节日彩蛋的「每人不同」变化轴 ----------
# 同一天几百个人抽到同一个节日时，不能所有人一套穿搭/一个构图。这里给每个用户
# 按种子确定性地选一组创作方向（风格 / 姿态构图 / 氛围 / 穿搭廓形），连同节日主题
# 一起交给 LLM 自由发挥；LLM 不可用时本地兜底也带上这组方向，保证画面不扎堆。
FESTIVAL_STYLES = (
    ("日常清新生图", "fresh candid daily-photo look, natural light, light makeup"),
    ("精致华丽大片", "glamorous festive editorial look, refined styling, rich detail"),
    ("俏皮搞怪", "playful quirky look, exaggerated cute expression, fun props"),
    ("温柔居家感", "cozy soft home vibe, gentle warm tones, relaxed pose"),
    ("户外活力", "outdoor energetic vibe, movement and fresh air"),
    ("复古胶片", "retro film photography look, grain and warm muted colors"),
    ("梦幻童话", "dreamy fairytale look, soft glow and whimsical details"),
    ("国风新中式", "modern Chinese aesthetic, elegant cut and traditional motifs"),
)
FESTIVAL_POSES = (
    ("半身近景看镜头", "waist-up close shot looking at camera"),
    ("侧身回眸", "side pose glancing back over the shoulder"),
    ("坐姿抱着节日道具", "seated pose hugging a festive prop"),
    ("举手欢呼的笑颜", "cheerful pose with raised hands"),
    ("低头整理发饰或配饰", "looking down adjusting hair ornament or accessory"),
    ("行走中的抓拍", "candid walking shot in motion"),
    ("与节日道具互动特写", "close-up interacting with a festive prop"),
    ("全身站姿微仰拍", "full-body standing shot with slight low angle"),
)
FESTIVAL_ATMOS = (
    ("清晨柔光", "soft early morning light"),
    ("午后暖阳", "warm afternoon sunlight"),
    ("黄昏金色光线", "golden hour dusk light"),
    ("烟花夜色", "night scene with fireworks glow"),
    ("暖色灯串室内", "warm indoor string-light glow"),
    ("飘雪天气", "gently falling snow"),
    ("星空微光", "starry night shimmer"),
    ("雨后清新", "fresh after-rain air with light reflections"),
)
FESTIVAL_OUTFIT_FORMS = (
    ("甜美洋装版（节日元素做进连衣裙/短裙与蝴蝶结发饰）",
     "sweet dress version: festive motifs on a dress or skirt with ribbon hair accessories"),
    ("休闲日常版（卫衣/针织/牛仔外套等日常单品 + 节日配饰）",
     "casual everyday version: hoodie, knit or denim jacket plus festive accessories"),
    ("华丽盛装版（礼服/斗篷/缎面材质 + 精致头饰）",
     "glamorous formal version: dress or cape in satin fabric with delicate headwear"),
    ("温柔居家版（毛绒开衫/居家针织 + 舒适室内布景）",
     "cozy home version: fluffy cardigan or loungewear knit in a comfortable indoor setting"),
    ("国风改良版（汉元素/旗袍/唐装剪裁 + 节日纹样）",
     "modern Chinese version: hanfu-inspired, qipao or tang cut with festive patterns"),
    ("运动活力版（运动外套/短裙或短裤 + 球鞋与轻快配色）",
     "sporty version: track jacket, skirt or shorts with sneakers and lively colors"),
    ("复古学院版（学院制服/格纹裙/贝雷帽 + 节日徽章）",
     "retro preppy version: school uniform, plaid skirt or beret with festive pins"),
    ("童话幻想版（毛绒斗篷/精灵配饰 + 可爱小动物或幻想道具）",
     "fairytale version: fluffy cape, elf accessories and a cute animal or fantasy prop"),
)


def festival_directions(seed: bytes) -> dict:
    """按种子确定性给出节日画面的四轴变化方向（同一天不同用户各不相同）。"""
    d = hashlib.sha256(bytes(seed or b"") + b"|festival-directions").digest()

    def pick(pool, offset):
        idx = int.from_bytes(d[offset:offset + 2], "big") % len(pool)
        return pool[idx]

    style = pick(FESTIVAL_STYLES, 0)
    pose = pick(FESTIVAL_POSES, 2)
    atmo = pick(FESTIVAL_ATMOS, 4)
    outfit = pick(FESTIVAL_OUTFIT_FORMS, 6)
    return {
        "style_zh": style[0], "style_en": style[1],
        "pose_zh": pose[0], "pose_en": pose[1],
        "atmo_zh": atmo[0], "atmo_en": atmo[1],
        "outfit_zh": outfit[0], "outfit_en": outfit[1],
    }


def _festival_line(egg: dict, lang: str, text_phrase: dict = None,
                   scene: str = "", seed: bytes = None) -> str:
    """把节日彩蛋折成一行简报（无彩蛋返回空串）。"""
    if not egg:
        return ""
    zh = lang == "zh"
    name = egg.get("name") or ""
    scene_txt = str((egg.get("scene_zh") if zh else egg.get("scene_en")) or "").strip()
    custom = str(egg.get("custom") or "").strip()
    dirs = festival_directions(seed) if seed is not None else None
    if zh:
        line = f"节日彩蛋：今天是「{name}」"
        if custom:
            line += f"（习俗：{custom}）"
        line += ("。请围绕这个节日自由发挥：为角色本人设计贴合主题的穿搭、配饰与发型，"
                 "并安排呼应的场景与氛围，不要只加背景道具；角色不能还穿日常衣服")
        if dirs:
            line += (f"。本次专属创作方向（同一天其他用户会拿到别的组合，请勿套用常见模板）："
                     f"画面风格={dirs['style_zh']}；姿态构图={dirs['pose_zh']}；"
                     f"氛围={dirs['atmo_zh']}；穿搭廓形={dirs['outfit_zh']}")
        if scene_txt:
            line += (f"。下面只是灵感元素参考，不要照抄原句、更不要给所有用户同一套造型，"
                     f"请按本次专属方向和今日运势重新设计：{scene_txt}")
        return line
    en_name = egg.get("name_en") or name
    line = f"Festival theme: today is {en_name}"
    if custom:
        line += f" (custom: {custom})"
    line += (". Be creative: design a festive outfit, accessories and hairstyle that fit "
             "the theme for the character herself, and stage the matching scene and "
             "atmosphere; never just add background props while keeping daily clothes")
    if dirs:
        line += (". Per-user creative direction (other users get different combos today; "
                 f"do not reuse a generic template): style={dirs['style_en']}; "
                 f"pose/composition={dirs['pose_en']}; atmosphere={dirs['atmo_en']}; "
                 f"outfit silhouette={dirs['outfit_en']}")
    if scene_txt:
        line += (". The following is only inspiration for elements, do NOT copy it verbatim "
                 "and NEVER give every user the same look; redesign it for this user with "
                 "the direction above and today's fortune: " + scene_txt)
    return line


def _text_line(text_phrase: dict, lang: str, scene: str = "") -> str:
    """画面文字指令：没有短语返回空串。"""
    if not text_phrase:
        return ""
    phrase = str(text_phrase.get("en" if lang != "zh" else "zh") or "").strip()
    if not phrase:
        phrase = str(text_phrase.get("zh") or text_phrase.get("en") or "").strip()
    if not phrase:
        return ""
    if lang == "zh":
        return (f"画面中自然出现一处清晰可读的文字「{phrase}」，写在横幅、招牌、卡片或"
                f"节日装饰上，字体工整美观、只写这一句，不要多写其它文字、水印或签名")
    return (f"render one clearly legible text \u201c{phrase}\u201d naturally in the scene on a "
            f"banner, sign, card or festive decoration, neat readable lettering, only this one "
            f"phrase, no other text, no watermark, no signature")


def scene_brief(scene: str, style: str, result: dict, lang: str, fmt: str,
                seed: bytes, hour: int = None, egg: dict = None,
                text_phrase: dict = None) -> str:
    """给 LLM 的「围绕 bot 扩展」简报（只写场景，不重复外貌锚点）。"""
    info = SCENES.get(scene) or SCENES["selfie"]
    zh = lang == "zh"
    scene_line = info["zh"] if zh else info["en"]
    style_line = STYLE_ZH.get(style, STYLE_ZH["anime"]) if zh else STYLE_EN.get(style, STYLE_EN["anime"])
    n = int.from_bytes(hashlib.sha256(seed + b"|variation").digest()[:8], "big")
    var = VARIATIONS[n % len(VARIATIONS)][0 if zh else 1]
    light = _light_of(int(hour if hour is not None else 12), lang)
    mood = _mood_of(result, lang)
    color = _color_of(result, lang)
    fest_line = _festival_line(egg, lang, text_phrase, scene, seed=seed)
    text_line = _text_line(text_phrase, lang, scene)
    if zh:
        mood_line = f"今日情绪：{mood}"
        light_line = f"光线：{light}（必须与画面时段一致）"
        color_line = f"，{color}" if color else ""
        if text_line:
            rule = ("只输出画面扩展描述（姿态、服装、场景、镜头、光影、氛围），"
                    "不要重复描写角色外貌，不要出现第二个人，也不要出现男性")
            tail = f"。\n{rule}。\n{text_line}。"
        else:
            rule = ("只输出画面扩展描述（姿态、服装、场景、镜头、光影、氛围），"
                    "不要重复描写角色外貌、不要写任何文字、水印、边框或画框，"
                    "不要出现第二个人，也不要出现男性")
            tail = f"。\n{rule}。"
        fest_block = f"{fest_line}。\n" if fest_line else ""
        return (f"画面类型：{info['name']}。{scene_line}。\n"
                f"{style_line}；{light_line}；{mood_line}{color_line}；细节：{var}。\n"
                f"{fest_block}"
                + ("用中文短语式描述，逗号分隔。" if fmt != "natural"
                   else "用一段自然流畅的中文描述。")
                + tail)
    mood_line = f"mood: {mood}"
    light_line = f"lighting: {light} (must match the time of day)"
    color_line = f", {color}" if color else ""
    if text_line:
        rule = ("Output ONLY the scene expansion (pose, outfit, location, camera, lighting, "
                "atmosphere). Do NOT repeat the character's appearance, no second person, no males.")
        tail = f" {rule} {text_line}."
    else:
        rule = ("Output ONLY the scene expansion (pose, outfit, location, camera, lighting, "
                "atmosphere). Do NOT repeat the character's appearance, do NOT add text, "
                "watermarks, frames or borders, no second person, no males.")
        tail = f" {rule}"
    fest_block = f" {fest_line}." if fest_line else ""
    if fmt == "natural":
        return (f"Scene type: {info['name']} ({scene}). {scene_line}. "
                f"{style_line}; {light_line}; {mood_line}{color_line}; detail: {var}.{fest_block}"
                f"{tail} Write ONE English sentence, no Chinese.")
    return (f"Scene type: {info['name']} ({scene}). {scene_line}, {style_line}, "
            f"{light_line}, {mood_line}{color_line}, {var}.{fest_block}{tail} "
            f"Comma-separated lowercase Danbooru-style tags, no sentences, no Chinese.")


def bot_system_hint(lang: str, scene: str, style: str, text_allowed: bool = False) -> str:
    """bot 主题生图提示词的系统提示词：角色锁 + 只写场景扩展。"""
    if lang == "zh":
        text_rule = ("除指令里明确给出的那一句文字外，不要新增任何文字；仍禁止水印与签名。"
                     if text_allowed else
                     "除「卡牌图」外不要加任何边框、画框或文字；禁止水印与签名。")
        return ("你为一位固定角色（bot 本人）撰写绘图提示词的「场景扩展」部分。"
                "外貌由外部硬锚点保证，你只写姿态、服装、场景、镜头、光影与氛围，"
                "不得改写或新增角色的发色、瞳色、发型与五官，不得画成另一个人；"
                "画面里只有这一位角色，禁止出现男性或第二个人；"
                "节日彩蛋只给主题和灵感参考，你要自行发挥设计角色的节日穿搭、配饰与场景，"
                "不要照抄参考文案，也不要只加背景道具而让角色穿日常衣服；"
                "同一天会有很多用户抽到同一节日，必须严格按本次专属创作方向做出区别，"
                "不要给所有人套用同一套常见造型；"
                + text_rule + "只输出提示词本身，不要任何解释。")
    text_rule = ("Except for the single specified phrase, add no other text; still no watermark "
                 "or signature. " if text_allowed else
                 "Except for card scenes, no frame, no border, no text, no watermark, "
                 "no signature. ")
    return ("You write the SCENE EXPANSION part of an image prompt for one fixed "
            "character (the bot herself). Her appearance is pinned by an external "
            "hard anchor: never rewrite or invent her hair, eyes, face or features, "
            "never turn her into another character. Only describe pose, outfit, "
            "location, camera, lighting and atmosphere. Only one girl in frame, "
            "no males, no second person. For a festival theme, use the theme and "
            "inspiration freely: invent the character's festive outfit, accessories and "
            "scene yourself, do not copy the reference wording, and never just add "
            "background props while keeping daily clothes. Many users share the same "
            "festival today: follow the per-user creative direction strictly and avoid "
            "giving everyone the same common look. "
            + text_rule + "Output ONLY the prompt itself.")


def compose_bot_prompt(appearance: str, expansion: str, lang: str, fmt: str) -> str:
    """硬锚点原样在前 + LLM/本地场景扩展；锚点不参与 LLM 改写。"""
    anchor = anchor_of(appearance, lang)
    extra = str(expansion or "").strip()[:400]
    if not extra:
        return anchor
    sep = "，" if lang == "zh" else ", "
    return anchor + sep + extra


def local_bot_prompt(scene: str, style: str, appearance: str, result: dict,
                     lang: str, fmt: str, seed: bytes, hour: int = None,
                     egg: dict = None, text_phrase: dict = None) -> str:
    """LLM 不可用/语言不合规时的本地兜底：锚点 + 场景 + 运势氛围 + 光线。"""
    info = SCENES.get(scene) or SCENES["selfie"]
    zh = lang == "zh"
    style_line = STYLE_ZH.get(style, STYLE_ZH["anime"]) if zh else STYLE_EN.get(style, STYLE_EN["anime"])
    n = int.from_bytes(hashlib.sha256(seed + b"|variation").digest()[:8], "big")
    var = VARIATIONS[n % len(VARIATIONS)][0 if zh else 1]
    light = _light_of(int(hour if hour is not None else 12), lang)
    mood = _mood_of(result, lang)
    color = _color_of(result, lang)
    fest_line = _festival_line(egg, lang, text_phrase, scene, seed=seed)
    dirs = festival_directions(seed) if egg else None
    text_line = _text_line(text_phrase, lang, scene)
    if zh:
        parts = [info["zh"], style_line, f"光线：{light}", mood, var]
        if color:
            parts.append(color)
        if egg:
            fz = str(egg.get("scene_zh") or "").strip()
            if fz:
                parts.append(f"节日主题「{egg.get('name') or ''}」：{fz}")
            if dirs:
                parts.append(
                    f"专属方向：{dirs['style_zh']}、{dirs['pose_zh']}、{dirs['atmo_zh']}、"
                    f"穿搭{dirs['outfit_zh']}")
        parts.append("画面中只有这一位角色")
        if text_line:
            parts.append(text_line)
        body = "；".join(parts)
        return compose_bot_prompt(appearance, body if fmt == "natural" else body.replace("；", "、"), lang, fmt)
    parts = [info["en"], style_line, light, mood, var, "one girl only, no males"]
    if color:
        parts.append(color)
    if fest_line and egg:
        scene_txt = str(egg.get("scene_en") or "").strip()
        if scene_txt:
            parts.append(f"{egg.get('name_en') or egg.get('name') or ''} theme: {scene_txt}")
        if dirs:
            parts.append(
                f"per-user direction: {dirs['style_en']}, {dirs['pose_en']}, "
                f"{dirs['atmo_en']}, {dirs['outfit_en']}")
    if text_line:
        parts.append(text_line)
    return compose_bot_prompt(appearance, ", ".join(parts), lang, fmt)


# ---------- Bot 主题专用负向提示词 ----------
# 不能沿用 fortune.DEFAULT_DRAW_NEGATIVE：那套词专门排除「边框/白边/牌名」，
# 会把「卡牌图」要的华丽对称牌框一起压掉；这里只排除低质、男性与多人。
BOT_NEGATIVE = (
    "1boy, male, man, boy, masculine, male focus, "
    "2girls, multiple girls, extra people, group, "
    "text, letters, watermark, signature, logo, "
    "white border, blank margins, cropped, cut off, out of frame, "
    "bad anatomy, bad hands, deformed, deformed limbs, malformed limbs, "
    "extra limbs, missing limbs, extra fingers, fused fingers, missing fingers, "
    "extra toes, fused toes, missing toes, mutated, low quality, blurry"
)
BOT_CARD_NEGATIVE = (
    BOT_NEGATIVE + ", uneven border, missing corners, cropped border, off-center card"
)


_TEXT_NEG_FRAGMENTS = ("text, letters, ", "text, letters,")


def negative_prompt_for(scene: str, with_text: bool = False) -> str:
    """按场景给内置负向提示词（卡牌场景额外排除不对称/裁边框）。

    with_text=True 时移除「text / letters」两项：节日彩蛋要求画面写一句文字，
    继续排除文字会把模型要画的字一起压掉；水印/签名/logo 仍保留排除。
    """
    base = BOT_CARD_NEGATIVE if scene == "card" else BOT_NEGATIVE
    if with_text:
        for frag in _TEXT_NEG_FRAGMENTS:
            base = base.replace(frag, "")
    return base


# ---------- 引用星语卡片 → 底图原图定位辅助 ----------

def md5_of_bytes(data: bytes) -> str:
    return hashlib.md5(data or b"").hexdigest()


def md5_of_file(path: str) -> str:
    """读本地图片算 md5；文件不存在或过大时返回空串。"""
    try:
        p = Path(path)
        if not p.is_file() or p.stat().st_size > _MD5_MAX_BYTES:
            return ""
        h = hashlib.md5()
        with p.open("rb") as f:
            while True:
                chunk = f.read(256 * 1024)
                if not chunk:
                    break
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def _as_hex_md5(ref: str) -> str:
    """OneBot 的 Image.file 常是 '<32位md5>.png'，取纯 hex 部分。"""
    s = str(ref or "").strip().lower()
    if "." in s:
        s = s.rsplit(".", 1)[0]
    return s if _HEX32.match(s) else ""


def quote_md5_candidates(reply_chain=None, resolved_refs=None) -> list:
    """从 Reply.chain 与 AstrBot 引用解析器结果里提取去重的 md5 候选。"""
    out = []
    seen = set()

    def add(x: str) -> None:
        x = str(x or "").strip().lower()
        if x and x not in seen:
            seen.add(x)
            out.append(x)

    for comp in (reply_chain or []):
        file_val = getattr(comp, "file", "") or ""
        if isinstance(file_val, str) and (file_val.startswith("file://") or file_val.startswith("/")):
            add(md5_of_file(file_val[7:] if file_val.startswith("file://") else file_val))
        else:
            add(_as_hex_md5(file_val))
        path_val = getattr(comp, "path", "") or ""
        if path_val:
            add(md5_of_file(path_val))

    for ref in (resolved_refs or []):
        s = str(ref or "").strip()
        if not s:
            continue
        if s.startswith("base64://"):
            try:
                add(md5_of_bytes(base64.b64decode(s[9:], validate=False)))
            except Exception:
                pass
        elif s.startswith("http://") or s.startswith("https://"):
            continue  # 网络图由主程序异步下载后另行比对
        elif s.startswith("file://") or s.startswith("/") or "\\" in s:
            add(md5_of_file(s[7:] if s.startswith("file://") else s))
        else:
            add(_as_hex_md5(s))
    return out
