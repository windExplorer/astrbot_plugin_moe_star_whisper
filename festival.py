# -*- coding: utf-8 -*-
"""节日 / 二十四节气彩蛋数据与日历查询（不依赖任何第三方库）。

给两条链路共用：
1. **AI 底图节日彩蛋**（main.py / bot_art.py）：当天是节日或节气时，往 Bot 主题
   出图提示词里注入对应的画面元素；可选让画面自然出现一句短文字（概率由配置控制）。
2. **WebUI 节日日历**（webui_api.py / CalendarView.vue）：按月输出每天的农历、
   节气、公历/农历节日与彩蛋说明。

历法换算全部复用 `lunar.py`（1900-2100 农历表 + 寿星公式节气），本模块只管
「哪天是什么节、画面什么主题、可以写什么字」这类文案数据。

文案口径：
- 文字短语刻意口语化、生活化，不全是「XX快乐 / 万事如意」这类套话，
  同一个节日也有多条可轮换，按种子确定性抽取；
- 春节按农历日给出每天不同的习俗（除夕守岁、初一拜年、初二回娘家……），
  画面主题与文字池都随日期变化；
- 节日与节气同一天时，彩蛋以节日为主（节气仍在日历里单独显示）。
"""
from __future__ import annotations

import calendar as _calendar
import hashlib
from datetime import datetime

try:  # 包内正常加载
    from . import lunar
except ImportError:  # pragma: no cover - 本地平铺调试
    import lunar  # type: ignore

KIND_SOLAR = "solar"
KIND_LUNAR = "lunar"
KIND_JIEQI = "jieqi"

KIND_LABELS = {
    KIND_SOLAR: "公历节日",
    KIND_LUNAR: "农历节日",
    KIND_JIEQI: "二十四节气",
}


def _p(zh: str, en: str) -> tuple[str, str]:
    return (zh, en)


# ------------------------------------------------------------------ #
# 公历节日（固定 MM-DD）
# ------------------------------------------------------------------ #
SOLAR_FESTIVALS = {
    "01-01": {
        "name": "元旦", "en": "New Year's Day",
        "scene_zh": "角色换上新年红白针织外套、系流苏围巾并戴贝雷帽，手拿写着新年数字的小日历，置身晨光气球与彩带装点的清新场景",
        "scene_en": "the character wears a red-and-white New Year knit coat, fringed scarf and beret, holding a small calendar with the new year number, in a bright morning scene with balloons and streamers",
        "phrases": [
            _p("元旦快乐", "Happy New Year"),
            _p("新的一年，先开心", "New year, new joy"),
            _p("把昨天翻篇啦", "Fresh start today"),
            _p("新年的第一颗糖", "First candy of the year"),
            _p("今年也要闪闪发光", "Shine bright this year"),
            _p("新年第一天，宜许愿", "Day one, make a wish"),
        ],
    },
    "02-14": {
        "name": "情人节", "en": "Valentine's Day",
        "scene_zh": "角色换上粉色心形针织毛衣与蕾丝短裙、戴爱心发夹，手捧玫瑰花束，置身巧克力礼盒与暖粉灯串环绕的浪漫场景",
        "scene_en": "the character wears a pink heart-knit sweater, lace skirt and heart hairclip, holding a rose bouquet, surrounded by chocolates and warm pink string lights",
        "phrases": [
            _p("情人节快乐", "Happy Valentine's Day"),
            _p("今天的心动是玫瑰味的", "Rose-scented heartbeat"),
            _p("把糖分给喜欢的人", "Share sweetness with someone you like"),
            _p("巧克力和你都很甜", "You and chocolate, both sweet"),
            _p("爱意不必大声", "Quiet love is still love"),
        ],
    },
    "03-08": {
        "name": "妇女节", "en": "Women's Day",
        "scene_zh": "角色换上优雅碎花连衣裙、披轻薄披肩并戴珍珠耳饰，手捧鲜花，站在柔和春日光线与花瓣飘落的花园里",
        "scene_en": "the character wears an elegant floral dress, light shawl and pearl earrings, holding flowers in a soft spring garden with drifting petals",
        "phrases": [
            _p("妇女节快乐", "Happy Women's Day"),
            _p("今天把温柔留给自己", "Be gentle to yourself today"),
            _p("你本身就很好看", "You are lovely as you are"),
            _p("鲜花和掌声都给你", "Flowers and applause for you"),
            _p("做自己的光", "Be your own light"),
        ],
    },
    "03-12": {
        "name": "植树节", "en": "Arbor Day",
        "scene_zh": "角色换上浅绿园艺围裙与棉麻衬衫、戴草帽和帆布手套，手持小铲与水壶，蹲在嫩芽树苗旁的春日草地",
        "scene_en": "the character wears a light green gardening apron, cotton-linen shirt, straw hat and canvas gloves, holding a trowel and watering can beside saplings on a spring lawn",
        "phrases": [
            _p("植树节快乐", "Happy Arbor Day"),
            _p("种下一颗小愿望", "Plant a little wish"),
            _p("今天和春天一起长大", "Grow with spring"),
            _p("给世界添一点绿", "A little more green"),
        ],
    },
    "03-14": {
        "name": "白色情人节", "en": "White Valentine's Day",
        "scene_zh": "角色换上白色系针织衫与浅色百褶裙、戴珍珠发夹，手捧白色巧克力与棉花糖，站在纯白花艺与柔和日光里",
        "scene_en": "the character wears a white knit top, pale pleated skirt and pearl hairpins, holding white chocolates and marshmallows among white flowers in soft daylight",
        "phrases": [
            _p("白色情人节快乐", "Happy White Valentine's Day"),
            _p("这份回礼请收下", "Please accept this return gift"),
            _p("白色巧克力也很甜", "White chocolate is sweet too"),
            _p("喜欢要好好说出口", "Say your feelings out loud"),
        ],
    },
    "04-01": {
        "name": "愚人节", "en": "April Fools' Day",
        "scene_zh": "角色戴俏皮小丑鼻与彩色纸屑发饰、穿明亮撞色卫衣，手持恶作剧礼盒，站在彩带纸屑飞舞的欢乐街角",
        "scene_en": "the character wears a playful clown nose, confetti hair accessories and a bright color-block hoodie, holding a prank gift box on a confetti-filled street corner",
        "phrases": [
            _p("愚人节快乐", "April Fools' Day"),
            _p("骗你的，好运是真的", "Gotcha, the luck is real"),
            _p("今天可以皮一下", "A little mischief today"),
            _p("刚说的都是真的", "Just kidding... maybe"),
        ],
    },
    "04-22": {
        "name": "世界地球日", "en": "Earth Day",
        "scene_zh": "角色换上清爽棉麻衫与浅绿长裙、戴树叶发饰，手捧一盆小绿植，站在阳光草地与蓝天白云之间",
        "scene_en": "the character wears a fresh cotton-linen top, pale green long skirt and leaf hair ornaments, holding a small potted plant on a sunny meadow under blue sky and white clouds",
        "phrases": [
            _p("世界地球日快乐", "Happy Earth Day"),
            _p("今天也要爱护地球呀", "Be kind to the earth today"),
            _p("种一棵树，许一个愿", "Plant a tree, make a wish"),
            _p("绿色是最好的配色", "Green is the best color"),
        ],
    },
    "04-23": {
        "name": "世界读书日", "en": "World Book Day",
        "scene_zh": "角色换上学院风衬衫与针织背心、戴细框眼镜，怀抱翻开的书，坐在窗边书桌与书堆之间，阳光洒在书页上",
        "scene_en": "the character wears a preppy shirt and knit vest with thin-frame glasses, holding an open book at a window-side desk stacked with books, sunlight on the pages",
        "phrases": [
            _p("读书日快乐", "Happy Reading Day"),
            _p("今天翻一页也算赢", "One page counts"),
            _p("书里的星星掉出来了", "Stars falling from the pages"),
            _p("借你一本好心情", "Borrow a good mood"),
        ],
    },
    "05-01": {
        "name": "劳动节", "en": "Labor Day",
        "scene_zh": "角色换上清爽条纹短袖与亚麻长裙、戴草编遮阳帽，手提野餐篮，坐在阳光草坪的野餐垫上",
        "scene_en": "the character wears a fresh striped short-sleeve top, linen skirt and straw sun hat, carrying a picnic basket on a sunny lawn picnic blanket",
        "phrases": [
            _p("劳动节快乐", "Happy Labor Day"),
            _p("今天连星星都放假", "Even stars rest today"),
            _p("辛苦啦，歇一歇", "Take a break, you earned it"),
            _p("假期余额请查收", "Holiday mode on"),
        ],
    },
    "05-04": {
        "name": "青年节", "en": "Youth Day",
        "scene_zh": "角色换上运动卫衣与短裙、扎高马尾并戴棒球帽，跨上单车或抱球站在阳光球场边，青春感十足",
        "scene_en": "the character wears a sporty sweatshirt, short skirt, high ponytail and baseball cap, with a bicycle or ball by a sunny sports field, full of youthful energy",
        "phrases": [
            _p("青年节快乐", "Happy Youth Day"),
            _p("你还有无限可能", "Still unlimited possibilities"),
            _p("风很年轻，你也是", "Young wind, young you"),
            _p("把热爱进行到底", "Keep loving what you love"),
        ],
    },
    "05-20": {
        "name": "520", "en": "520 Day",
        "scene_zh": "角色换上温柔奶油色针织开衫与百褶裙、戴心形项链，怀抱花束站在爱心气球与暖色小灯装饰的街角",
        "scene_en": "the character wears a soft cream knit cardigan, pleated skirt and heart necklace, holding a bouquet among heart balloons and warm fairy lights",
        "phrases": [
            _p("520，要开心呀", "520, be happy"),
            _p("记得给自己说句好话", "Say something kind to yourself"),
            _p("喜欢就大大方方", "Love openly"),
            _p("今天宜表白", "Good day to confess"),
            _p("那句喜欢，先说给自己听", "Say 'I like you' to yourself first"),
        ],
    },
    "06-01": {
        "name": "儿童节", "en": "Children's Day",
        "scene_zh": "角色换上背带裤与泡泡袖上衣、戴糖果色发卡，手拿棒棒糖和彩色气球，站在童趣十足的游乐场前",
        "scene_en": "the character wears overalls, puff-sleeve top and candy-colored hairclips, holding a lollipop and colorful balloons in front of a playful playground",
        "phrases": [
            _p("儿童节快乐", "Happy Children's Day"),
            _p("今天允许幼稚一点", "A little childish today"),
            _p("糖给你，烦恼没收", "Candy for you, worries gone"),
            _p("大人的事明天再说", "Adult stuff can wait"),
            _p("今天也是小朋友", "Still a kid today"),
        ],
    },
    "09-01": {
        "name": "开学季", "en": "Back to School",
        "scene_zh": "角色换上校服外套与百褶裙（或衬衫领带）、背着双肩书包，抱着新本子站在校园走廊与教室窗边",
        "scene_en": "the character wears a school blazer and pleated skirt (or shirt and tie), a backpack and new notebooks, in a campus hallway by a classroom window",
        "phrases": [
            _p("开学快乐", "Back to school"),
            _p("新本子的第一页", "First page of a new notebook"),
            _p("新学期，新故事", "New term, new story"),
            _p("文具和好心情都备好了", "Pens and good mood ready"),
        ],
    },
    "09-10": {
        "name": "教师节", "en": "Teachers' Day",
        "scene_zh": "角色换上温柔衬衫与及膝裙、戴细框眼镜，手捧感谢贺卡与一束花，站在黑板粉笔与书堆的教室里",
        "scene_en": "the character wears a gentle blouse, knee-length skirt and thin glasses, holding a thank-you card and flowers in a classroom with chalkboard and books",
        "phrases": [
            _p("教师节快乐", "Happy Teachers' Day"),
            _p("说声谢谢", "Say thank you"),
            _p("记得点亮过你的人", "Remember who lit your way"),
            _p("粉笔灰里有星星", "Chalk dust and stars"),
        ],
    },
    "10-01": {
        "name": "国庆节", "en": "National Day",
        "scene_zh": "角色换上红色中式立领外套或红白连衣裙、戴节日发饰，手持小国旗，站在灯笼与烟花映照的热闹街景中",
        "scene_en": "the character wears a red Chinese-style stand-collar jacket or red-and-white dress with festive hair accessories, holding a small flag on a lively street with lanterns and fireworks",
        "phrases": [
            _p("国庆快乐", "Happy National Day"),
            _p("假期比星轨还长", "Holiday longer than a star trail"),
            _p("为祖国比个心", "A heart for home"),
            _p("长假开始啦", "Long holiday starts"),
            _p("今天宜到处走走", "A good day to wander"),
        ],
    },
    "10-31": {
        "name": "万圣夜", "en": "Halloween",
        "scene_zh": "角色戴上尖顶女巫帽与蝙蝠发饰、穿上橘黑配色的万圣斗篷短裙，提南瓜灯糖果篮，置身幽灵与南瓜灯装饰的奇幻街角",
        "scene_en": "the character wears a pointed witch hat, bat hairpins and an orange-black Halloween cape dress, carrying a pumpkin candy bucket among ghosts and jack-o'-lanterns",
        "phrases": [
            _p("万圣夜快乐", "Happy Halloween"),
            _p("糖果装满口袋", "Candy in every pocket"),
            _p("不给糖就捣蛋", "Trick or treat"),
            _p("扮成小幽灵来吓你", "Little ghost says boo"),
        ],
    },
    "11-11": {
        "name": "双十一", "en": "Double 11",
        "scene_zh": "角色换上休闲卫衣与短裙、戴毛绒发箍，怀抱快递盒与购物袋，站在堆满包裹的居家客厅里",
        "scene_en": "the character wears a casual hoodie, short skirt and fluffy headband, hugging parcel boxes and shopping bags in a living room full of packages",
        "phrases": [
            _p("双十一快乐", "Happy Double 11"),
            _p("购物车可以满，心情别透支", "Fill the cart, not your stress"),
            _p("快递在路上了", "Parcels on the way"),
            _p("理性下单，快乐加倍", "Smart shopping, double joy"),
        ],
    },
    "12-24": {
        "name": "平安夜", "en": "Christmas Eve",
        "scene_zh": "角色换上红白圣诞毛衣与格纹短裙、戴毛绒鹿角发箍，手持红苹果，站在圣诞树与暖灯串旁，窗外飘雪",
        "scene_en": "the character wears a red-and-white Christmas sweater, plaid skirt and fluffy antler headband, holding a red apple beside a Christmas tree and warm string lights with snow outside",
        "phrases": [
            _p("平安夜快乐", "Merry Christmas Eve"),
            _p("苹果和好运都给你", "Apple and luck for you"),
            _p("星星替苹果先到一步", "Stars arrive before the apples"),
            _p("今晚许愿很灵", "Wishes work tonight"),
        ],
    },
    "12-25": {
        "name": "圣诞节", "en": "Christmas",
        "scene_zh": "角色换上红色圣诞斗篷或圣诞短裙套装、戴鹿角发箍与白绒边手套，站在圣诞树与礼物盒之间，雪花与暖黄灯串环绕",
        "scene_en": "the character wears a red Christmas cape or Santa-style dress set, antler headband and white fluffy gloves, among a Christmas tree, gift boxes, falling snow and warm golden lights",
        "phrases": [
            _p("圣诞快乐", "Merry Christmas"),
            _p("袜子里有惊喜", "Surprise in your stocking"),
            _p("今晚抬头有惊喜", "Look up tonight for a surprise"),
            _p("麋鹿和礼物都到了", "Reindeer and gifts arrived"),
        ],
    },
    "12-31": {
        "name": "跨年夜", "en": "New Year's Eve",
        "scene_zh": "角色换上闪亮亮片小礼服或星蓝大衣、戴星形发饰，手持倒计时荧光棒，站在烟花与城市夜景前迎新年",
        "scene_en": "the character wears a sparkling sequin party dress or starry blue coat with star hairpins, holding a glow stick before fireworks and a city night skyline",
        "phrases": [
            _p("跨年快乐", "Happy New Year's Eve"),
            _p("旧账清零，新页留给你", "New page, fresh start"),
            _p("一起倒数吧", "Let's count down"),
            _p("明年也请多指教", "See you next year"),
            _p("把今年收进星星里", "Tuck this year into the stars"),
        ],
    },
}

# ------------------------------------------------------------------ #
# 农历节日（键为 lunar.describe() 的 lunar_key；闰月已由 lunar.py 过滤成空串）
# ------------------------------------------------------------------ #
LUNAR_FESTIVALS = {
    "chuxi": {
        "name": "除夕", "en": "Chinese New Year's Eve",
        "custom": "守岁、贴春联、吃年夜饭、放烟花",
        "scene_zh": "角色换上红色中式新年唐装或红裙、戴绒球发饰，手捧饺子或红包，置身红灯笼、春联、年夜饭与窗外烟花的守岁夜",
        "scene_en": "the character wears a red Chinese New Year tang jacket or red dress with fluffy hair ornaments, holding dumplings or a red packet, amid red lanterns, couplets, reunion dinner and fireworks outside",
        "phrases": [
            _p("除夕快乐", "Happy New Year's Eve"),
            _p("旧的一年到此为止", "Old year ends here"),
            _p("守岁等烟花", "Stay up for fireworks"),
            _p("年夜饭要多吃一碗", "One more bowl for reunion"),
            _p("把不开心留在今年", "Leave worries in this year"),
        ],
    },
    "1-1": {
        "name": "春节", "en": "Spring Festival",
        "custom": "大年初一拜年、穿新衣、收红包、放鞭炮",
        "scene_zh": "角色换上红色新年唐装或红白毛呢短裙、戴红发结，手持红包，站在红灯笼、福字与鞭炮屑装点的喜庆街景里",
        "scene_en": "the character wears a red Lunar New Year tang suit or red-and-white wool skirt with red hair bows, holding red packets amid red lanterns, 'fu' characters and firecracker scraps",
        "phrases": [
            _p("春节快乐", "Happy Spring Festival"),
            _p("新年快乐，万事如意", "Happy New Year, all the best"),
            _p("新年的好运像烟花一样往上冲", "Luck rising like fireworks"),
            _p("拜年啦，红包拿来", "New Year visit, red packet please"),
            _p("今年也要顺顺利利", "Smooth sailing this year"),
            _p("年味正浓", "Festive mood everywhere"),
        ],
    },
    "1-15": {
        "name": "元宵节", "en": "Lantern Festival",
        "custom": "赏花灯、猜灯谜、吃汤圆",
        "scene_zh": "角色换上暖色改良旗袍或红色针织裙、戴花灯发饰，手提兔子花灯，置身花灯、汤圆与灯谜纸条的元宵夜市",
        "scene_en": "the character wears a warm-toned modern qipao or red knit dress with lantern hair ornaments, carrying a rabbit lantern in a Lantern Festival night market with tangyuan and riddles",
        "phrases": [
            _p("元宵节快乐", "Happy Lantern Festival"),
            _p("汤圆吃两个，好事成双", "Two tangyuan, double luck"),
            _p("花灯下见", "Meet under the lanterns"),
            _p("月圆人团圆", "Full moon, full hearts"),
        ],
    },
    "2-2": {
        "name": "龙头节", "en": "Dragon Head Raising Day",
        "custom": "剃龙头、吃春饼、引龙回",
        "scene_zh": "角色换上新春中式小褂或浅绿春装、戴龙角发饰，手拿春饼，站在柳芽与舞龙装饰的春日街口",
        "scene_en": "the character wears a fresh Chinese-style jacket or light green spring outfit with dragon-horn hair accessories, holding a spring pancake by willows and dragon-dance decorations",
        "phrases": [
            _p("二月二龙抬头", "Dragon raises its head"),
            _p("剪掉旧的烦恼", "Trim away old worries"),
            _p("今天宜抬头挺胸", "Head up high today"),
            _p("春回大地啦", "Spring returns"),
        ],
    },
    "5-5": {
        "name": "端午节", "en": "Dragon Boat Festival",
        "custom": "赛龙舟、吃粽子、挂艾草、佩香囊",
        "scene_zh": "角色换上青绿色汉元素裙装或清爽夏装、佩艾草香囊与五彩绳，手拿粽子，站在龙舟、艾草与荷叶水边",
        "scene_en": "the character wears a teal Chinese-style dress or fresh summer outfit with mugwort sachet and colorful string bracelet, holding zongzi by a waterside dragon boat and mugwort",
        "phrases": [
            _p("端午安康", "Dragon Boat Festival blessings"),
            _p("粽子咸甜都好", "Sweet or savory zongzi, both good"),
            _p("艾草香里过端午", "Mugwort scent of Duanwu"),
            _p("龙舟划起来", "Row the dragon boat"),
            _p("粽有好事发生", "Good things will happen"),
        ],
    },
    "7-7": {
        "name": "七夕", "en": "Qixi Festival",
        "custom": "拜织女、观星、乞巧",
        "scene_zh": "角色换上粉色仙女风长裙或汉服、戴星星发饰与流苏耳坠，手提花灯，站在鹊桥灯影与银河星空下",
        "scene_en": "the character wears a pink fairy-style long dress or hanfu with star hairpins and tassel earrings, carrying a lantern beneath a magpie-bridge glow and milky way",
        "phrases": [
            _p("七夕快乐", "Happy Qixi"),
            _p("被星星照着的人", "Watched over by the stars"),
            _p("鹊桥今晚营业", "Magpie bridge open tonight"),
            _p("今晚的星星有点甜", "Stars taste sweet tonight"),
            _p("愿有情人终成眷属", "May lovers be together"),
        ],
    },
    "7-15": {
        "name": "中元夜", "en": "Ghost Festival",
        "custom": "放河灯、祭祖追思",
        "scene_zh": "角色换上素雅浅色长裙或青灰汉服、戴素银发簪，手提一盏河灯，站在月色薄雾与静静流淌的河边",
        "scene_en": "the character wears a plain light-colored long dress or blue-grey hanfu with a silver hairpin, holding a river lantern by moonlight and misty water",
        "phrases": [
            _p("中元夜", "Ghost Festival night"),
            _p("给想念的人留一盏灯", "A lantern for those we miss"),
            _p("夜色温柔", "Gentle night"),
            _p("点一盏河灯", "Light a river lantern"),
        ],
    },
    "8-15": {
        "name": "中秋节", "en": "Mid-Autumn Festival",
        "custom": "赏月、吃月饼、挂灯笼、赏桂花",
        "scene_zh": "角色换上暖金或月白色改良汉服/旗袍、戴玉兔与桂花发饰，手提兔子灯并捧月饼，置身满月、桂花与灯笼下的团圆夜",
        "scene_en": "the character wears warm gold or moon-white modern hanfu/qipao with jade-rabbit and osmanthus hair ornaments, carrying a rabbit lantern and mooncake under a full moon and lanterns",
        "phrases": [
            _p("中秋快乐", "Happy Mid-Autumn"),
            _p("月亮很圆，运气也圆", "Full moon, full luck"),
            _p("月饼分你一半", "Half a mooncake for you"),
            _p("桂花香里团圆", "Reunion in osmanthus scent"),
            _p("今晚一起看月亮", "Let's watch the moon tonight"),
        ],
    },
    "9-9": {
        "name": "重阳节", "en": "Double Ninth Festival",
        "custom": "登高、赏菊、插茱萸",
        "scene_zh": "角色换上秋日针织开衫与长裙、戴菊花发饰，手持茱萸枝，站在菊花丛与登高山径的秋色里",
        "scene_en": "the character wears an autumn knit cardigan, long skirt and chrysanthemum hairpiece, holding a dogwood sprig among chrysanthemums on a golden autumn hillside path",
        "phrases": [
            _p("重阳安康", "Chongyang blessings"),
            _p("登高望远", "Climb high, look far"),
            _p("记得给家里打个电话", "Call home today"),
            _p("秋高气爽宜散步", "Crisp autumn walk"),
        ],
    },
    "12-8": {
        "name": "腊八节", "en": "Laba Festival",
        "custom": "熬腊八粥、泡腊八蒜",
        "scene_zh": "角色换上厚实毛衣与围裙、戴毛茸茸耳罩，手捧一碗热腾腾的腊八粥，坐在冬日窗边暖光里",
        "scene_en": "the character wears a thick sweater, apron and fluffy earmuffs, holding a steaming bowl of Laba porridge by a warm winter window",
        "phrases": [
            _p("腊八快乐", "Happy Laba Festival"),
            _p("一碗热粥暖到心里", "A warm bowl of porridge"),
            _p("年味开始预热了", "New year warmth begins"),
            _p("腊八粥要甜一点", "Make the porridge sweeter"),
        ],
    },
    "12-23": {
        "name": "北方小年", "en": "Northern Little New Year",
        "custom": "祭灶、吃糖瓜、扫尘、剪窗花",
        "scene_zh": "角色换上红色居家毛衣、戴糖瓜色发饰，手拿灶糖与窗花，站在贴了红色窗花的整洁小屋里",
        "scene_en": "the character wears a red cozy sweater and candy-colored hair ornaments, holding stove candy and paper-cut window flowers in a tidy little room",
        "phrases": [
            _p("北方小年快乐", "Happy Northern Little New Year"),
            _p("年味开始浓了", "Festive mood thickens"),
            _p("糖瓜粘住好运气", "Sticky candy, sticky luck"),
            _p("扫尘迎新年", "Clean up for new year"),
            _p("灶王爷上天言好事", "Sweet words to the kitchen god"),
        ],
    },
    "12-24": {
        "name": "南方小年", "en": "Southern Little New Year",
        "custom": "掸尘、祭灶、吃年糕或汤圆",
        "scene_zh": "角色换上浅色中式棉袄或暖色居家开衫、扎低马尾，手捧年糕与汤圆，站在掸尘插花后的南方小屋窗前",
        "scene_en": "the character wears a light Chinese padded jacket or warm loungewear cardigan with a low ponytail, holding rice cakes and tangyuan by a bright southern-style window with fresh flowers",
        "phrases": [
            _p("南方小年快乐", "Happy Southern Little New Year"),
            _p("年糕年糕，年年高", "Rice cake, year after year higher"),
            _p("汤圆甜，年味近", "Sweet tangyuan, New Year near"),
            _p("掸尘扫屋迎新年", "Dust off the house for New Year"),
            _p("小年一过就是年", "After Little New Year, it's festival time"),
        ],
    },
    "3-3": {
        "name": "上巳节", "en": "Shangsi Festival",
        "custom": "踏青、临水祓禊、吃荠菜花煮蛋",
        "scene_zh": "角色换上浅色汉元素春装或轻盈长裙、戴柳枝发饰，手拿荠菜花束，站在春水边与初绿草地上",
        "scene_en": "the character wears a light Chinese-style spring outfit or flowing long skirt with willow-branch hair ornaments, holding shepherd's purse flowers by a spring stream and fresh grass",
        "phrases": [
            _p("上巳节快乐", "Happy Shangsi Festival"),
            _p("三月三，踏青去", "Third day of the third moon, go outing"),
            _p("春水初生，春林初盛", "Spring waters rise, spring woods bloom"),
            _p("把烦恼顺水带走", "Let worries flow away with the stream"),
            _p("柳枝拂面，春意正好", "Willow brushes by, spring at its best"),
        ],
    },
    "6-6": {
        "name": "天贶节", "en": "Tiankuang Festival",
        "custom": "晒衣晒书、吃馄饨、回娘家看姑姑",
        "scene_zh": "角色换上清爽夏装与围裙、戴草编发带，手捧一叠晒好的书与被单，站在阳光院子与晾衣绳之间",
        "scene_en": "the character wears a fresh summer outfit, apron and woven headband, holding sun-dried books and bedsheets in a sunny yard with a clothesline",
        "phrases": [
            _p("六月六，晒红绿", "Sixth day of the sixth moon, dry the colors"),
            _p("晒晒书，晒晒好心情", "Sun the books, sun the good mood"),
            _p("天贶节安康", "Blessings for Tiankuang Festival"),
            _p("书页里有阳光味", "Sunshine scent in the pages"),
        ],
    },
    "10-1": {
        "name": "寒衣节", "en": "Winter Clothing Festival",
        "custom": "送寒衣、祭祖、吃面条",
        "scene_zh": "角色换上素雅秋色针织衫与长外套、围一条薄围巾，手捧整齐叠好的冬衣，站在微凉秋风与飘落黄叶的庭院里",
        "scene_en": "the character wears a plain autumn knit top, long coat and thin scarf, holding neatly folded winter clothes in a cool autumn courtyard with falling yellow leaves",
        "phrases": [
            _p("寒衣节安康", "Winter Clothing Festival blessings"),
            _p("天凉记得添衣裳", "It's getting cold, add a layer"),
            _p("寄一份牵挂给远方", "Send a thought to those far away"),
            _p("秋风起，思故人", "Autumn wind stirs thoughts of loved ones"),
        ],
    },
    "10-15": {
        "name": "下元节", "en": "Xiayuan Festival",
        "custom": "祭水官、吃糍粑与豆沙包、放河灯",
        "scene_zh": "角色换上月白色或浅蓝汉元素长裙、戴素银发饰，手捧糍粑与一盏河灯，站在月色水边与薄雾中",
        "scene_en": "the character wears a moon-white or pale blue Chinese-style long dress with simple silver hair ornaments, holding ciba rice cakes and a river lantern by moonlit water and mist",
        "phrases": [
            _p("下元节安康", "Xiayuan Festival blessings"),
            _p("十月十五，月圆人安", "Tenth moon fifteenth, full moon, peaceful hearts"),
            _p("放一盏河灯许个愿", "Float a lantern, make a wish"),
            _p("糍粑甜甜，烦恼不见", "Sweet ciba, no more worries"),
        ],
    },
}

# 春节逐日习俗：正月初一（1-1）复用 LUNAR_FESTIVALS["1-1"]，这里补上每天的
# 「习俗 + 画面补充 + 文字池」，初二到初七各自独立，避免整个春节七天都是同一张图。
SPRING_DAYS = {
    "1-2": {
        "name": "春节·正月初二", "en": "Spring Festival Day 2",
        "custom": "回娘家、走亲戚、带礼盒拜年",
        "scene_zh": "角色换上走亲戚的红色呢外套与格纹裙、戴贝雷帽，手提新年礼盒，走在挂着红灯笼的春节街巷",
        "scene_en": "the character wears a red wool coat, plaid skirt and beret for family visits, carrying New Year gift boxes on a Spring Festival street with red lanterns",
        "phrases": [
            _p("回娘家啦", "Visiting family"),
            _p("带着好心情出门", "Out with a good mood"),
            _p("亲戚问什么都笑着答", "Smile through the questions"),
            _p("新年的第二天，继续开心", "Day two, still happy"),
        ],
    },
    "1-3": {
        "name": "春节·正月初三", "en": "Spring Festival Day 3",
        "custom": "贴赤口、少出门、睡个懒觉",
        "scene_zh": "角色换上宽松居家卫衣与棉质长裤、戴毛绒发箍，抱着抱枕和红纸赤口，窝在暖灯下的沙发里",
        "scene_en": "the character wears a loose loungewear hoodie, cotton pants and fluffy headband, hugging a cushion and red paper charm on a warm lamp-lit sofa",
        "phrases": [
            _p("初三睡到自然醒", "Sleep in on day three"),
            _p("贴张赤口，少说两句", "Hush the gossip"),
            _p("今天宜宅家", "Stay in today"),
            _p("躺平也是年俗", "Lounging is tradition too"),
        ],
    },
    "1-4": {
        "name": "春节·正月初四", "en": "Spring Festival Day 4",
        "custom": "迎灶神、接好运、打扫屋子",
        "scene_zh": "角色换上中式红色家居服与围裙、戴小花发卡，手捧热茶站在灶台烟火气与红烛映照的厨房里",
        "scene_en": "the character wears red Chinese-style loungewear and an apron with small flower hairpins, holding hot tea in a warm kitchen with stove steam and red candles",
        "phrases": [
            _p("迎灶神，接好运", "Welcome the kitchen god"),
            _p("灶火旺旺", "Warm hearth, warm luck"),
            _p("初四啦，年味还在", "Day four, still festive"),
            _p("今天宜大扫除", "Clean up today"),
        ],
    },
    "1-5": {
        "name": "春节·正月初五", "en": "Spring Festival Day 5",
        "custom": "破五迎财神、吃饺子、放鞭炮",
        "scene_zh": "角色换上喜庆红色毛衣与短裙、戴元宝发饰，手端一盘元宝饺子，站在财神挂饰与鞭炮屑装点的门口",
        "scene_en": "the character wears a festive red sweater and short skirt with ingot-shaped hair ornaments, holding a plate of ingot dumplings by wealth-god decorations and firecracker scraps",
        "phrases": [
            _p("破五啦", "Day five, break the quiet"),
            _p("迎财神，吃饺子", "Welcome wealth, eat dumplings"),
            _p("把旧年的闷气放出去", "Let old gloom out"),
            _p("财神爷到你家", "Fortune arrives at your door"),
            _p("破五快乐", "Happy Po Wu"),
        ],
    },
    "1-6": {
        "name": "春节·正月初六", "en": "Spring Festival Day 6",
        "custom": "送穷、大扫除、开门做生意",
        "scene_zh": "角色换上轻便居家服与围裙、扎丸子头，手拿扫帚与红福字，站在收拾干净的明亮窗边",
        "scene_en": "the character wears light loungewear, an apron and a bun hairstyle, holding a broom and red 'fu' character by a clean bright window",
        "phrases": [
            _p("初六送穷", "Send poverty away on day six"),
            _p("大扫除走起", "Time to tidy up"),
            _p("把穷气扫出门", "Sweep bad luck out"),
            _p("今晚早点睡", "Early night tonight"),
        ],
    },
    "1-7": {
        "name": "春节·正月初七", "en": "Spring Festival Day 7",
        "custom": "人日吃七宝羹、登高祈福",
        "scene_zh": "角色换上温柔色系针织衫与长裙、戴花朵发饰，手捧一碗七宝羹，坐在摆满彩色蔬菜的团圆餐桌旁",
        "scene_en": "the character wears a soft-toned knit sweater and long skirt with flower hairpins, holding a bowl of seven-treasure soup at a reunion table with colorful vegetables",
        "phrases": [
            _p("人日快乐", "Happy Renri"),
            _p("人人过生日", "Everyone's birthday"),
            _p("七宝羹要喝一碗", "A bowl of seven-treasure soup"),
            _p("今天你最大", "You're the star today"),
            _p("人日安康", "Blessings for everyone"),
        ],
    },
    "1-8": {
        "name": "春节·正月初八", "en": "Spring Festival Day 8",
        "custom": "谷日尝五谷、顺星祭星、开工大吉",
        "scene_zh": "角色换上利落通勤外套或新中式上衣、戴星形发饰，手捧一小袋五谷，站在贴有开工福字的明亮窗前",
        "scene_en": "the character wears a crisp commute jacket or modern Chinese-style top with star hair ornaments, holding a small pouch of five grains by a bright window with work-start blessings",
        "phrases": [
            _p("初八开工大吉", "Good start on day eight"),
            _p("谷日五谷丰登", "Grain day, abundant harvest"),
            _p("顺星顺意顺顺利利", "Stars aligned, everything goes smoothly"),
            _p("新的一年，加油干", "New year, let's do our best"),
        ],
    },
    "1-9": {
        "name": "春节·正月初九", "en": "Spring Festival Day 9",
        "custom": "天公生祭玉皇、拜天祈福",
        "scene_zh": "角色换上红色新中式长裙或唐装外套、戴金色发饰，手捧清香与供果，站在红烛与天灯映照的传统厅堂前",
        "scene_en": "the character wears a red modern Chinese-style long dress or tang jacket with gold hair ornaments, holding incense and fruit offerings before a traditional hall lit by red candles and sky lanterns",
        "phrases": [
            _p("初九天公生", "Ninth day, Jade Emperor's birthday"),
            _p("天公保佑，平安顺遂", "Heaven bless, peace and smooth days"),
            _p("初九拜天，福气满满", "Day nine worship, full of blessings"),
            _p("笑口常开，好运常来", "Keep smiling, luck keeps coming"),
        ],
    },
    "1-10": {
        "name": "春节·正月初十", "en": "Spring Festival Day 10",
        "custom": "石头节祭石神、吃馍饼、老鼠嫁女",
        "scene_zh": "角色换上棉麻居家服与围裙、扎丸子头，手端一盘热馍饼，站在院里石磨与红灯笼旁晒太阳",
        "scene_en": "the character wears cotton-linen loungewear, an apron and a bun hairstyle, holding a plate of warm flatbread by a stone mill and red lanterns in a sunny yard",
        "phrases": [
            _p("初十石头节", "Day ten, Stone Festival"),
            _p("十全十美，事事顺心", "Perfect ten, everything goes well"),
            _p("吃块馍饼，日子圆圆满满", "A bite of flatbread, a full life"),
            _p("鼠嫁女，早点睡", "Mouse wedding night, sleep early"),
        ],
    },
}

# ------------------------------------------------------------------ #
# 按星期 / 节气推导的节日（每年公历日期不固定）
# ------------------------------------------------------------------ #
MOVEABLE_FESTIVALS = {
    "mothers_day": {
        "name": "母亲节", "en": "Mother's Day",
        "custom": "送康乃馨、说声我爱你",
        "scene_zh": "角色换上温柔针织开衫与碎花长裙、戴康乃馨发饰，手捧粉色康乃馨花束，站在温暖日光与手写贺卡的家居场景里",
        "scene_en": "the character wears a gentle knit cardigan, floral long skirt and carnation hairpiece, holding a pink carnation bouquet in a warm sunlit home setting with a handwritten card",
        "phrases": [
            _p("母亲节快乐", "Happy Mother's Day"),
            _p("妈妈辛苦了", "Mom, you worked hard"),
            _p("今天记得说声我爱你", "Say I love you today"),
            _p("康乃馨送给最重要的人", "Carnations for the most important person"),
        ],
    },
    "fathers_day": {
        "name": "父亲节", "en": "Father's Day",
        "custom": "送礼物、陪家人吃顿饭",
        "scene_zh": "角色换上利落衬衫与休闲裤、戴简约手表，手提礼物盒与领带包装，站在阳光客厅与手写卡片旁",
        "scene_en": "the character wears a crisp shirt, casual trousers and a simple watch, holding a gift box and wrapped tie beside a handwritten card in a sunlit living room",
        "phrases": [
            _p("父亲节快乐", "Happy Father's Day"),
            _p("老爸辛苦了", "Dad, you worked hard"),
            _p("今天陪爸爸吃顿饭", "Have a meal with Dad today"),
            _p("礼物不贵，心意很满", "Small gift, full heart"),
        ],
    },
    "thanksgiving": {
        "name": "感恩节", "en": "Thanksgiving",
        "custom": "吃烤火鸡、写感谢卡、与家人团聚",
        "scene_zh": "角色换上暖橘色毛衣与格纹裙、戴枫叶发饰，手捧感谢卡片，站在摆满南瓜与蜡烛的暖色餐桌旁",
        "scene_en": "the character wears a warm orange sweater, plaid skirt and maple-leaf hair ornaments, holding a thank-you card by a warm dinner table with pumpkins and candles",
        "phrases": [
            _p("感恩节快乐", "Happy Thanksgiving"),
            _p("谢谢一路陪伴", "Thank you for being here"),
            _p("把谢谢说出口", "Say thank you out loud"),
            _p("今天适合抱一抱", "A good day for a hug"),
        ],
    },
    "hanshi": {
        "name": "寒食节", "en": "Cold Food Festival",
        "custom": "禁火吃冷食、吃青团、踏青插柳",
        "scene_zh": "角色换上素雅浅色春装与薄披肩、戴柳枝发饰，手捧青团与冷食小篮，站在细雨柳色与青草小径间",
        "scene_en": "the character wears a plain light spring outfit, thin shawl and willow-branch hair ornaments, holding green rice balls and a basket of cold food among drizzly willows and a grassy path",
        "phrases": [
            _p("寒食节安康", "Cold Food Festival blessings"),
            _p("青团要趁热吃（今天吃冷的也很好）", "Green rice balls taste good warm or cold"),
            _p("柳色青青，春意正好", "Green willows, lovely spring"),
            _p("禁火一日，尝一口春天", "A day without fire, a taste of spring"),
        ],
    },
}


def _nth_weekday(year: int, month: int, weekday: int, nth: int) -> int:
    """某月第 nth 个「星期 weekday」（Monday=0）的日号。"""
    first_wd, days_in_month = _calendar.monthrange(year, month)
    first = 1 + (weekday - first_wd) % 7
    day = first + (nth - 1) * 7
    return day if day <= days_in_month else 0


def _moveable_entries(d) -> list:
    """按日期推导的可变节日（母亲节/父亲节/感恩节/寒食节）。"""
    out = []
    if d.month == 5 and d.day == _nth_weekday(d.year, 5, 6, 2):
        out.append(("mothers_day", MOVEABLE_FESTIVALS["mothers_day"]))
    if d.month == 6 and d.day == _nth_weekday(d.year, 6, 6, 3):
        out.append(("fathers_day", MOVEABLE_FESTIVALS["fathers_day"]))
    if d.month == 11 and d.day == _nth_weekday(d.year, 11, 3, 4):
        out.append(("thanksgiving", MOVEABLE_FESTIVALS["thanksgiving"]))
    # 寒食节 = 清明前一日（清明是 4 月那个节气，索引 6）
    if d.month == 4:
        qingming_day = lunar._jieqi_day(d.year, 6)
        if qingming_day > 1 and d.day == qingming_day - 1:
            out.append(("hanshi", MOVEABLE_FESTIVALS["hanshi"]))
    return out


# ------------------------------------------------------------------ #
# 二十四节气
# ------------------------------------------------------------------ #
JIEQI = {
    "小寒": {
        "en": "Minor Cold",
        "custom": "腌腊味、喝腊八粥、进补暖身",
        "scene_zh": "角色换上厚实米白毛衣、围格纹围巾并戴毛线手套，手捧热茶站在冬日梅枝与清冷空气里",
        "scene_en": "the character wears a thick cream sweater, plaid scarf and knit gloves, holding hot tea beside winter plum branches in crisp cold air",
        "phrases": [
            _p("小寒安康", "Minor Cold blessings"),
            _p("围巾戴好", "Scarf on tight"),
            _p("冷是冷了，心要暖", "Cold outside, warm inside"),
        ],
    },
    "大寒": {
        "en": "Major Cold",
        "custom": "尾牙祭、吃糯米饭、除旧迎新",
        "scene_zh": "角色换上长款羽绒服、戴毛绒耳罩与围巾，手捧一碗热汤，站在落雪窗花与温暖室内交界处",
        "scene_en": "the character wears a long down coat, fluffy earmuffs and scarf, holding a bowl of hot soup by a snowy frosted window with warm indoor light",
        "phrases": [
            _p("大寒到顶", "Major Cold peaks"),
            _p("春天就不远了", "Spring is near"),
            _p("多喝热汤", "Warm soup day"),
        ],
    },
    "立春": {
        "en": "Beginning of Spring",
        "custom": "咬春吃春饼、打春牛、贴宜春",
        "scene_zh": "角色换上浅绿针织开衫与碎花长裙、戴嫩芽发饰，手拿风筝线轴站在初生嫩芽与春风里",
        "scene_en": "the character wears a light green knit cardigan, floral long skirt and sprout hairpins, holding a kite spool among first sprouts in the spring breeze",
        "phrases": [
            _p("立春了", "Spring begins"),
            _p("春天开始发芽", "Spring is sprouting"),
            _p("立个小目标", "Set a small goal"),
            _p("咬一口春饼", "A bite of spring"),
        ],
    },
    "雨水": {
        "en": "Rain Water",
        "custom": "回娘家送罐罐肉、占稻色",
        "scene_zh": "角色换上薄款风衣与浅色连衣裙、戴透明雨帽，撑透明雨伞站在细雨与新绿之间",
        "scene_en": "the character wears a light trench coat, pale dress and clear rain hood, holding a transparent umbrella in drizzle and fresh greenery",
        "phrases": [
            _p("雨水节气", "Rain Water"),
            _p("好运在慢慢攒", "Luck is gathering"),
            _p("记得带伞", "Bring an umbrella"),
            _p("听雨的声音", "Listen to the rain"),
        ],
    },
    "惊蛰": {
        "en": "Awakening of Insects",
        "custom": "吃梨、打小人、祭白虎",
        "scene_zh": "角色换上轻便春装外套与长裤、戴桃花发饰，手持小风车站在初开桃花与春雷云层下",
        "scene_en": "the character wears a light spring jacket and trousers with peach blossom hair ornaments, holding a pinwheel under early peach blossoms and spring thunderclouds",
        "phrases": [
            _p("惊蛰到了", "Insects awaken"),
            _p("万物都醒了", "Everything wakes up"),
            _p("该动一动啦", "Time to move"),
            _p("春雷一声响", "A clap of spring thunder"),
        ],
    },
    "春分": {
        "en": "Spring Equinox",
        "custom": "立蛋、吃春菜、放风筝",
        "scene_zh": "角色换上春日衬衫与背带长裙、戴草帽，手拿风筝，站在盛开春花与草地上",
        "scene_en": "the character wears a spring shirt, pinafore long dress and straw hat, holding a kite in a blooming meadow",
        "phrases": [
            _p("春分", "Spring Equinox"),
            _p("昼夜一样长", "Day and night in balance"),
            _p("摸鱼和正事各一半", "Half work, half play"),
            _p("出去晒晒太阳", "Go bask in the sun"),
        ],
    },
    "清明": {
        "en": "Qingming",
        "custom": "扫墓祭祖、踏青、吃青团",
        "scene_zh": "角色换上素雅浅色连衣裙、斜挎小包，手持淡雅花束与青团，走在细雨柳枝的小路上",
        "scene_en": "the character wears a plain light-colored dress and crossbody bag, holding pale flowers and green rice balls on a drizzly willow path",
        "phrases": [
            _p("清明", "Qingming"),
            _p("天清地明", "Clear and bright"),
            _p("散散步整理心事", "Walk and clear your mind"),
            _p("青团要趁热吃", "Eat the green rice ball warm"),
        ],
    },
    "谷雨": {
        "en": "Grain Rain",
        "custom": "喝谷雨茶、赏牡丹、走谷雨",
        "scene_zh": "角色换上棉麻衬衫与长裙、戴细雨珠发饰，手持一杯新茶，坐在雨后窗前",
        "scene_en": "the character wears a cotton-linen shirt and long skirt with raindrop hair ornaments, holding a cup of new tea by a rain-washed window",
        "phrases": [
            _p("谷雨", "Grain Rain"),
            _p("春雨贵如油", "Spring rain is precious"),
            _p("今天宜早睡", "Sleep early today"),
            _p("茶杯里飘着春天", "Spring in a teacup"),
        ],
    },
    "立夏": {
        "en": "Beginning of Summer",
        "custom": "称体重、吃立夏蛋、尝三新",
        "scene_zh": "角色换上清爽短袖衬衫与轻纱长裙、戴风铃发饰，手捧西瓜站在荷叶与夏日阳光下",
        "scene_en": "the character wears a fresh short-sleeve shirt, sheer long skirt and wind-chime hair ornaments, holding watermelon among lotus leaves in summer sun",
        "phrases": [
            _p("立夏了", "Summer begins"),
            _p("夏天到啦", "Summer is here"),
            _p("把心敞开一点", "Open your heart a little"),
            _p("西瓜可以安排了", "Watermelon time"),
        ],
    },
    "小满": {
        "en": "Grain Buds",
        "custom": "祭车神、吃苦菜、抢水",
        "scene_zh": "角色换上浅绿棉麻连衣裙、戴麦穗发饰，手拿麦穗，站在渐渐饱满的麦田与晴空下",
        "scene_en": "the character wears a pale green cotton-linen dress and wheat-ear hair ornaments, holding wheat stalks in a ripening wheat field under clear sky",
        "phrases": [
            _p("小满即安", "Little fullness is enough"),
            _p("不必求满", "No need to be perfect"),
            _p("麦子开始饱满了", "Wheat is ripening"),
            _p("刚刚好就好", "Just right is fine"),
        ],
    },
    "芒种": {
        "en": "Grain in Ear",
        "custom": "送花神、煮青梅、安苗",
        "scene_zh": "角色换上轻便农家围裙与短袖衫、戴草帽，手捧青梅篮站在青绿稻田旁",
        "scene_en": "the character wears a light farm apron, short-sleeve shirt and straw hat, carrying a basket of green plums beside a green rice field",
        "phrases": [
            _p("芒种", "Grain in Ear"),
            _p("忙里偷点甜", "A little sweet in the busy"),
            _p("种下就会有收获", "Plant and you'll harvest"),
            _p("青梅熟了", "Green plums are ripe"),
        ],
    },
    "夏至": {
        "en": "Summer Solstice",
        "custom": "吃夏至面、祭神祀祖、消夏避伏",
        "scene_zh": "角色换上清凉吊带连衣裙与薄纱罩衫、戴荷花发饰，手拿扇子站在荷花池树荫下",
        "scene_en": "the character wears a cool sundress, sheer cover-up and lotus hair ornaments, holding a fan by a lotus pond in tree shade",
        "phrases": [
            _p("夏至", "Summer Solstice"),
            _p("白昼最长的一天", "Longest day of the year"),
            _p("宜多见喜欢的人", "See someone you like"),
            _p("今天太阳不着急走", "The sun lingers today"),
        ],
    },
    "小暑": {
        "en": "Minor Heat",
        "custom": "食新尝新米、吃藕、晒书画",
        "scene_zh": "角色换上棉质短袖与短裤或中裙、戴莲叶发饰，手拿冰饮坐在树荫竹椅上",
        "scene_en": "the character wears a cotton short-sleeve top, shorts or midi skirt and lotus-leaf hair ornaments, holding an iced drink in a shaded chair",
        "phrases": [
            _p("小暑不急", "Minor Heat, slow down"),
            _p("心静自然凉", "Calm brings cool"),
            _p("来杯冰饮吧", "Time for a cold drink"),
            _p("蝉鸣开始了", "Cicadas sing"),
        ],
    },
    "大暑": {
        "en": "Major Heat",
        "custom": "送大暑船、吃仙草、饮伏茶",
        "scene_zh": "角色换上清凉夏装与薄纱披肩、戴太阳镜，手捧西瓜或冰饮站在海边树荫下",
        "scene_en": "the character wears a cool summer outfit, sheer shawl and sunglasses, holding watermelon or an iced drink by the sea and tree shade",
        "phrases": [
            _p("大暑最热", "Major Heat"),
            _p("给自己降降温", "Cool yourself down"),
            _p("热也要开心", "Stay happy in the heat"),
            _p("树荫下最舒服", "Shade is best"),
        ],
    },
    "立秋": {
        "en": "Beginning of Autumn",
        "custom": "贴秋膘、啃秋瓜、喝秋茶",
        "scene_zh": "角色换上皮薄开衫与长裙、戴落叶发饰，手捧一杯奶茶站在初秋晚风与第一片落叶下",
        "scene_en": "the character wears a thin cardigan, long skirt and falling-leaf hair ornaments, holding a cup of milk tea in the first autumn breeze with a fallen leaf",
        "phrases": [
            _p("立秋了", "Autumn begins"),
            _p("秋天的第一缕风", "First autumn breeze"),
            _p("宜许个愿", "Make a wish"),
            _p("贴秋膘啦", "Autumn feast time"),
        ],
    },
    "处暑": {
        "en": "End of Heat",
        "custom": "吃鸭子、放河灯、开渔节",
        "scene_zh": "角色换上轻薄长袖衬衫与宽松长裤、戴草编发带，站在傍晚凉风与渐黄稻田的星空下",
        "scene_en": "the character wears a thin long-sleeve shirt, loose trousers and woven headband, under an evening breeze and starry sky over yellowing rice fields",
        "phrases": [
            _p("处暑", "End of Heat"),
            _p("暑气收尾", "Summer heat fades"),
            _p("坏运气一起收走", "Bad luck leaves too"),
            _p("晚风凉凉的", "Cool evening breeze"),
        ],
    },
    "白露": {
        "en": "White Dew",
        "custom": "收清露、吃龙眼、酿白露米酒",
        "scene_zh": "角色换上针织开衫与长裙、围薄围巾，手捧热茶站在草叶露珠与清冷月光下",
        "scene_en": "the character wears a knit cardigan, long skirt and thin scarf, holding hot tea beside dewy grass and cool moonlight",
        "phrases": [
            _p("白露微凉", "White Dew"),
            _p("早晚记得添外套", "Add a coat at night"),
            _p("露珠像小星星", "Dew like little stars"),
            _p("来杯热茶", "Hot tea time"),
        ],
    },
    "秋分": {
        "en": "Autumn Equinox",
        "custom": "祭月、竖蛋、吃秋菜",
        "scene_zh": "角色换上秋日毛衣与格纹半裙、戴枫叶发饰，手拿丰收果实站在金红枫叶与暖光里",
        "scene_en": "the character wears an autumn sweater, plaid skirt and maple-leaf hair ornaments, holding harvest fruits among golden-red maple leaves in warm light",
        "phrases": [
            _p("秋分", "Autumn Equinox"),
            _p("昼夜均分", "Balanced day and night"),
            _p("收支也要平衡", "Balance your life"),
            _p("秋天过了一半", "Halfway through autumn"),
        ],
    },
    "寒露": {
        "en": "Cold Dew",
        "custom": "赏菊、登高、吃芝麻",
        "scene_zh": "角色换上厚针织开衫与长裙、围围巾，手持热茶与旧书站在菊花秋叶的安静午后",
        "scene_en": "the character wears a thick knit cardigan, long skirt and scarf, holding hot tea and an old book in a quiet afternoon of chrysanthemums and autumn leaves",
        "phrases": [
            _p("寒露", "Cold Dew"),
            _p("露水转寒", "Dew turns cold"),
            _p("宜热茶配旧书", "Hot tea and an old book"),
            _p("添件衣服", "Put on a sweater"),
        ],
    },
    "霜降": {
        "en": "Frost Descent",
        "custom": "吃柿子、赏红叶、进补",
        "scene_zh": "角色换上暖色呢外套与长裙、戴毛绒发饰，手捧红柿子站在霜叶与暖灯点缀的晚秋庭院",
        "scene_en": "the character wears a warm wool coat, long skirt and fluffy hair ornaments, holding red persimmons in a late-autumn courtyard with frosted leaves and warm lamps",
        "phrases": [
            _p("霜降了", "Frost Descent"),
            _p("霜来了", "Frost arrives"),
            _p("把心事收进被子里", "Tuck worries in a blanket"),
            _p("柿子红啦", "Persimmons are red"),
        ],
    },
    "立冬": {
        "en": "Beginning of Winter",
        "custom": "吃饺子、补冬、酿黄酒",
        "scene_zh": "角色换上厚羽绒服或毛呢大衣、围厚围巾戴手套，手捧一盘热饺子站在暖乎乎的冬日屋内",
        "scene_en": "the character wears a thick down or wool coat, heavy scarf and gloves, holding a plate of steaming dumplings in a cozy winter room",
        "phrases": [
            _p("立冬已至", "Winter begins"),
            _p("宜囤一点温暖", "Stock up on warmth"),
            _p("吃饺子啦", "Dumplings today"),
            _p("冬天你好", "Hello winter"),
        ],
    },
    "小雪": {
        "en": "Minor Snow",
        "custom": "腌腊肉、吃糍粑、晒鱼干",
        "scene_zh": "角色换上浅色毛呢外套与格纹裙、戴围巾和毛线帽，站在零星初雪与暖黄路灯的街角",
        "scene_en": "the character wears a pale wool coat, plaid skirt, scarf and knit hat, at a corner of first light snow and warm yellow streetlights",
        "phrases": [
            _p("小雪", "Minor Snow"),
            _p("初雪要许愿", "Make a wish on first snow"),
            _p("先囤一点好心情", "Stock up good mood"),
            _p("冷风里也有糖", "Sugar in the cold wind"),
        ],
    },
    "大雪": {
        "en": "Major Snow",
        "custom": "腌肉、赏雪、进补",
        "scene_zh": "角色换上厚实羽绒服与毛绒围巾、戴耳罩手套，手捧热可可站在大雪纷飞的窗边雪夜",
        "scene_en": "the character wears a thick down coat, fluffy scarf, earmuffs and gloves, holding hot cocoa by a window on a heavy snowy night",
        "phrases": [
            _p("大雪", "Major Snow"),
            _p("宜窝在家聊天", "Cozy chat at home"),
            _p("雪落无声", "Snow falls quietly"),
            _p("喝杯热可可", "Hot cocoa time"),
        ],
    },
    "冬至": {
        "en": "Winter Solstice",
        "custom": "吃饺子或汤圆、数九、祭祖",
        "scene_zh": "角色换上红色或暖色毛衣与长裙、戴毛绒发饰，手端饺子或汤圆站在暖灯与最长夜色里",
        "scene_en": "the character wears a red or warm-toned sweater, long skirt and fluffy hair ornaments, holding dumplings or tangyuan in warm lamp light on the longest night",
        "phrases": [
            _p("冬至快乐", "Winter Solstice"),
            _p("夜最长的一天", "Longest night"),
            _p("宜饺子或汤圆", "Dumplings or tangyuan"),
            _p("数九开始啦", "Winter countdown begins"),
        ],
    },
}


# ------------------------------------------------------------------ #
# 日期查询
# ------------------------------------------------------------------ #

def _parse(date_str: str):
    try:
        return datetime.strptime(str(date_str), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _lunar_entry_for(alm: dict):
    """按农历 info 找节日条目（含春节逐日）；返回 (entry, kind) 或 (None, '')。"""
    key = str(alm.get("lunar_key") or "")
    if not key:
        return None, ""
    if key == "chuxi":
        e = dict(LUNAR_FESTIVALS["chuxi"])
        e["key"] = "chuxi"
        e["kind"] = KIND_LUNAR
        return e, key
    if key in SPRING_DAYS:
        e = dict(SPRING_DAYS[key])
        e["key"] = key
        e["kind"] = KIND_LUNAR
        return e, key
    if key in LUNAR_FESTIVALS:
        e = dict(LUNAR_FESTIVALS[key])
        e["key"] = key
        e["kind"] = KIND_LUNAR
        return e, key
    return None, key


def _jieqi_entry(name: str) -> dict:
    e = dict(JIEQI[name])
    e["name"] = name
    e["key"] = name
    e["kind"] = KIND_JIEQI
    e.setdefault("custom", "")
    return e


def day_festivals(date_str: str) -> list:
    """当天的节日条目列表（不含节气）；无节日返回空列表。"""
    d = _parse(date_str)
    if d is None or not (1900 <= d.year <= 2100):
        return []
    out = []
    mmdd = d.strftime("%m-%d")
    if mmdd in SOLAR_FESTIVALS:
        e = dict(SOLAR_FESTIVALS[mmdd])
        e["key"] = mmdd
        e["kind"] = KIND_SOLAR
        e.setdefault("custom", "")
        out.append(e)
    alm = lunar.describe(date_str) or {}
    if alm:
        le, key = _lunar_entry_for(alm)
        if le is not None:
            out.append(le)
        elif key in LUNAR_FESTIVALS:
            e = dict(LUNAR_FESTIVALS[key])
            e["key"] = key
            e["kind"] = KIND_LUNAR
            out.append(e)
    for key, item in _moveable_entries(d):
        e = dict(item)
        e["key"] = key
        e["kind"] = KIND_SOLAR
        e.setdefault("custom", "")
        out.append(e)
    return out


def egg_for(date_str: str):
    """取当天的出图彩蛋（节日优先，无节日时取节气）；没有则返回 None。

    返回 dict：
      key / name / name_en / kind / custom
      scene_zh / scene_en    画面元素描述（拼进提示词）
      phrases                [(zh, en), ...] 可写进画面的短文字池
      lunar_text / ganzhi_text / jieqi / lunar_key
    """
    d = _parse(date_str)
    if d is None or not (1900 <= d.year <= 2100):
        return None
    alm = lunar.describe(date_str) or {}
    fest = day_festivals(date_str)
    jq_name = lunar.jieqi_of(d.year, d.month, d.day)
    chosen = fest
    kind = "festival"
    if not chosen and jq_name in JIEQI:
        chosen = [_jieqi_entry(jq_name)]
        kind = "jieqi"
    if not chosen:
        return None
    names = [e["name"] for e in chosen]
    names_en = [e.get("en", e["name"]) for e in chosen]
    customs = [e["custom"] for e in chosen if e.get("custom")]
    phrases = []
    for e in chosen:
        for ph in e.get("phrases") or []:
            if ph not in phrases:
                phrases.append(ph)
    return {
        "key": "+".join(str(e.get("key") or e["name"]) for e in chosen),
        "name": " · ".join(names),
        "name_en": " & ".join(names_en),
        "kind": kind,
        "custom": "；".join(customs),
        "scene_zh": "；".join(e["scene_zh"] for e in chosen),
        "scene_en": "; ".join(e["scene_en"] for e in chosen),
        "phrases": phrases,
        "lunar_text": str(alm.get("lunar_text") or ""),
        "ganzhi_text": str(alm.get("ganzhi_text") or ""),
        "lunar_key": str(alm.get("lunar_key") or ""),
        "jieqi": jq_name,
    }


def _norm_extra(extra) -> list:
    """自定义短语归一成 [(zh, zh)]：支持列表或逗号分隔字符串。"""
    items = []
    if isinstance(extra, (list, tuple)):
        items = [str(x).strip() for x in extra]
    else:
        items = [x.strip() for x in str(extra or "").replace("，", ",").split(",")]
    return [(x, x) for x in items if x]


def label_for(date_str: str) -> str:
    """卡面标注用的当日节日/节气短标签（无则空串）。节日优先，其次节气。"""
    egg = egg_for(date_str)
    if not egg:
        return ""
    return str(egg.get("name") or "").strip()


def pick_text(seed: bytes, egg: dict, chance: int = 35, extra_phrases=None):
    """按种子确定性决定「本次要不要写文字、写哪一句」。

    - `chance` 0-100：命中概率；0 永远不写、100 必写；
    - 同一 (日期, 用户, 盐) 的种子结果稳定，不同用户/不同节日会落到不同短语；
    - 命中返回 {"zh": ..., "en": ...}，否则 None。
    """
    if not egg:
        return None
    try:
        chance = max(0, min(100, int(chance)))
    except (TypeError, ValueError):
        chance = 0
    if chance <= 0:
        return None
    pool = list(egg.get("phrases") or []) + _norm_extra(extra_phrases)
    if not pool:
        return None
    raw = bytes(seed or b"") + b"|festival-text|" + str(egg.get("key") or "").encode("utf-8")
    digest = hashlib.sha256(raw).digest()
    if int.from_bytes(digest[:2], "big") % 100 >= chance:
        return None
    idx = int.from_bytes(digest[2:6], "big") % len(pool)
    zh, en = pool[idx]
    return {"zh": str(zh), "en": str(en or zh)}


_DIV_LEADS_ZH = ("今天", "此刻", "节日里", "今年", "这一天", "今夜的星光下",
                 "手边的甜", "节日气氛里", "窗外", "新的一页")
_DIV_THINGS_ZH = ("好运", "快乐", "甜味", "星光", "好心情", "小惊喜", "温柔",
                  "糖分", "闪光的小事", "暖意", "期待", "福气")
_DIV_ENDS_ZH = ("请签收", "正在派送", "已经到账", "要大口吃掉", "别让它跑掉",
                "分你一半", "刚刚好", "在路上", "悄悄靠近", "都归你",
                "不请自来", "正合适")
_DIV_ACTS_ZH = ("宜开心", "宜许愿", "宜多吃一口甜", "适合慢慢过", "记得对自己好一点",
                "要把快乐装满", "把好运揣进口袋", "先笑一个再说", "把烦恼留在门外",
                "别忘了犒劳自己", "适合发会儿呆", "要多晒晒太阳", "宜收集小确幸",
                "适合把心事放下", "要把温柔留给自己", "宜早睡早起")
_DIV_LEADS_EN = ("Today", "Right now", "This festive day", "This year", "On a day like this",
                 "Under tonight's stars", "With a little sweetness", "In the festive air",
                 "By the window", "On a brand new page")
_DIV_THINGS_EN = ("good luck", "a little joy", "something sweet", "starlight",
                  "a good mood", "a tiny surprise", "a bit of warmth", "a sweet treat",
                  "a small sparkle", "quiet comfort", "something to look forward to",
                  "a pinch of fortune")
_DIV_ENDS_EN = ("is on its way", "has just arrived", "is all yours", "is served warm",
                "is waiting for you", "is yours to keep", "is getting closer",
                "is quietly coming", "fits just right", "is here to stay",
                "showed up uninvited", "is ready to open")
_DIV_ACTS_EN = ("be happy", "make a wish", "treat yourself", "take it slow",
                "smile first", "keep the joy", "let worries stay outside",
                "enjoy something sweet", "give yourself a break", "take a little break",
                "collect small joys", "put your worries down", "be gentle to yourself",
                "go to bed early")


def diverse_text(seed: bytes, egg: dict, chance: int = 35, extra_phrases=None):
    """比 pick_text 变化多得多的短文字生成（几百人同天抽卡也基本不会撞句）。

    - 先按 `chance` 做与 pick_text 同源的确定性命中判定（0 永不写、100 必写）；
    - 命中后在内置文字池、自定义短语与「多段组合模板」（前缀×意象×结尾 /
      节日名×行动，中英文各自生成）之间按种子选取，可组合出数百到上千句；
    - 返回 {"zh": ..., "en": ...} 或 None。LLM 可用时仍优先让 LLM 原创（见 main）。
    """
    if not egg:
        return None
    try:
        chance = max(0, min(100, int(chance)))
    except (TypeError, ValueError):
        chance = 0
    if chance <= 0:
        return None
    raw = bytes(seed or b"") + b"|festival-text|" + str(egg.get("key") or "").encode("utf-8")
    digest = hashlib.sha256(raw).digest()
    if int.from_bytes(digest[:2], "big") % 100 >= chance:
        return None
    pool = list(egg.get("phrases") or []) + _norm_extra(extra_phrases)
    short_zh = str(egg.get("name") or "").split("·")[0].strip() or "今天"
    short_en = str(egg.get("name_en") or egg.get("name") or "").split("&")[0].strip()         or "Today"

    def pick(items, offset):
        return items[int.from_bytes(digest[offset:offset + 2], "big") % len(items)]

    # 约一成落到现成短语池（保留节日专属说法），其余走组合模板以拉开差异
    mode = digest[8] % 10
    if mode == 0 and pool:
        zh, en = pool[int.from_bytes(digest[2:6], "big") % len(pool)]
        return {"zh": str(zh), "en": str(en or zh)}
    if mode <= 5:
        lead = pick(_DIV_LEADS_ZH, 9)
        thing = pick(_DIV_THINGS_ZH, 11)
        end = pick(_DIV_ENDS_ZH, 13)
        en_lead = pick(_DIV_LEADS_EN, 15)
        en_thing = pick(_DIV_THINGS_EN, 17)
        en_end = pick(_DIV_ENDS_EN, 19)
        return {
            "zh": f"{lead}，{thing}{end}",
            "en": f"{en_lead}: {en_thing} {en_end}",
        }
    if mode <= 7:
        act = pick(_DIV_ACTS_ZH, 9)
        en_act = pick(_DIV_ACTS_EN, 11)
        return {
            "zh": f"{short_zh}这天，{act}",
            "en": f"{short_en} mood: {en_act}",
        }
    thing = pick(_DIV_THINGS_ZH, 9)
    end = pick(_DIV_ENDS_ZH, 11)
    en_thing = pick(_DIV_THINGS_EN, 13)
    en_end = pick(_DIV_ENDS_EN, 15)
    return {
        "zh": f"{thing}给你留着呢，{end}",
        "en": f"{en_thing.capitalize()} {en_end}",
    }


def llm_text_system(lang: str) -> str:
    """让 LLM 原创画面短文字的系统提示词。"""
    if lang == "zh":
        return ("你擅长写节日图片上的短文字。只写一句，4 到 12 个字，"
                "贴合节日主题与习俗，口语、俏皮、自然，不要刻板的四字祝福堆砌，"
                "不要引号、不要书名号、不要解释、不要换行，不要出现 emoji。"
                "只输出这一句文字本身。")
    return ("You write ONE short phrase for a festive illustration. "
            "4 to 10 English words, fitting the festival theme, playful and natural, "
            "not a stiff greeting-card cliche. No quotes, no explanation, no line breaks, "
            "no emoji. Output ONLY the phrase itself.")


def llm_text_prompt(egg: dict, lang: str = "zh", extra_phrases=None) -> str:
    """让 LLM 原创一句画面短文字的提示词（内置文字池只作风格参考，要求不要照抄）。"""
    name = egg.get("name") or ""
    custom = str(egg.get("custom") or "").strip()
    examples = [zh for zh, _en in (egg.get("phrases") or [])[:4]]
    if lang == "zh":
        lines = [f"今天是「{name}」。"]
        if custom:
            lines.append(f"今天的习俗：{custom}。")
        if examples:
            lines.append("以下是参考风格，不要照抄、要写一句新的：" + " / ".join(examples) + "。")
        lines.append("同一天会有很多用户抽到这个节日，请原创一句不像常见祝福语、"
                     "带一点新意和个人感的短文字，只输出这一句。")
        return "\n".join(lines)
    en_examples = [en for _zh, en in (egg.get("phrases") or [])[:4]]
    lines = [f"Today is {egg.get('name_en') or name}."]
    if custom:
        lines.append(f"Customs: {custom}.")
    if en_examples:
        lines.append("Reference styles, do NOT copy, write a new one: "
                     + " / ".join(en_examples) + ".")
    lines.append("Many users share this festival today; write something fresh and "
                 "personal, not a common greeting. Output only the phrase.")
    return "\n".join(lines)


def day_info(date_str: str, today: str = "") -> dict:
    """日历格子数据：农历 / 干支 / 节气 / 节日列表 / 彩蛋摘要。"""
    d = _parse(date_str)
    if d is None:
        return {}
    alm = lunar.describe(date_str) or {}
    egg = egg_for(date_str)
    festivals = []
    for e in day_festivals(date_str):
        festivals.append({
            "name": e["name"],
            "kind": e.get("kind") or KIND_LUNAR,
            "kind_label": KIND_LABELS.get(e.get("kind") or "", ""),
            "custom": e.get("custom", ""),
        })
    return {
        "date": date_str,
        "day": d.day,
        "weekday": d.weekday(),
        "is_today": bool(today) and date_str == today,
        "lunar_text": str(alm.get("lunar_text") or ""),
        "ganzhi_text": str(alm.get("ganzhi_text") or ""),
        "lunar_key": str(alm.get("lunar_key") or ""),
        "jieqi": str(alm.get("jieqi") or ""),
        "festivals": festivals,
        "egg": ({
            "name": egg["name"],
            "name_en": egg["name_en"],
            "kind": egg["kind"],
            "custom": egg["custom"],
            "scene_zh": egg["scene_zh"],
            "phrases": [zh for zh, _en in egg.get("phrases") or []],
        } if egg else None),
    }


def month_calendar(year: int, month: int, today: str = "") -> dict:
    """某年某月的日历数据（周一起始，42 格或按实际周数补齐空位由前端排）。"""
    year = int(year)
    month = int(month)
    first_weekday, days_in_month = _calendar.monthrange(year, month)
    days = []
    for day in range(1, days_in_month + 1):
        ds = f"{year:04d}-{month:02d}-{day:02d}"
        days.append(day_info(ds, today))
    return {
        "year": year,
        "month": month,
        "today": today,
        "first_weekday": first_weekday,  # Monday=0
        "days": days,
    }
