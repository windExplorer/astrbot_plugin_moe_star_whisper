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
        "name": "小年", "en": "Little New Year",
        "custom": "祭灶、吃糖瓜、扫尘",
        "scene_zh": "角色换上红色居家毛衣、戴糖瓜色发饰，手拿灶糖与窗花，站在贴了红色窗花的整洁小屋里",
        "scene_en": "the character wears a red cozy sweater and candy-colored hair ornaments, holding stove candy and paper-cut window flowers in a tidy little room",
        "phrases": [
            _p("小年快乐", "Happy Little New Year"),
            _p("年味开始浓了", "Festive mood thickens"),
            _p("糖瓜粘住好运气", "Sticky candy, sticky luck"),
            _p("扫尘迎新年", "Clean up for new year"),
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
}

# ------------------------------------------------------------------ #
# 二十四节气
# ------------------------------------------------------------------ #
JIEQI = {
    "小寒": {
        "en": "Minor Cold",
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
