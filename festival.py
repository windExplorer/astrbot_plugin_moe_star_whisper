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
        "scene_zh": "画面融入新年元素：翻到新一页的日历、气球彩带与晨光，清新明亮，透着新开始的气息",
        "scene_en": "new year elements in frame: a calendar page turning, balloons and streamers, bright morning light, fresh hopeful start-of-year mood",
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
        "scene_zh": "画面点缀玫瑰、心形灯串与巧克力礼盒，暖粉色柔光，甜而不腻的浪漫氛围",
        "scene_en": "roses, heart-shaped string lights and a box of chocolates, warm soft pink lighting, sweet romantic atmosphere",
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
        "scene_zh": "画面搭配鲜花、柔和春日光线与轻盈薄纱，优雅从容地展现自信气质",
        "scene_en": "fresh flowers, soft spring light and airy fabric, elegant confident mood",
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
        "scene_zh": "画面出现嫩芽、小树苗与浇水壶，清新绿色调，户外园艺的轻快感",
        "scene_en": "green sprouts, a sapling and a watering can, fresh green palette, light gardening mood",
        "phrases": [
            _p("植树节快乐", "Happy Arbor Day"),
            _p("种下一颗小愿望", "Plant a little wish"),
            _p("今天和春天一起长大", "Grow with spring"),
            _p("给世界添一点绿", "A little more green"),
        ],
    },
    "04-01": {
        "name": "愚人节", "en": "April Fools' Day",
        "scene_zh": "画面俏皮搞怪：彩色纸屑、假面面具与小恶作剧道具，活泼欢乐的气氛",
        "scene_en": "playful prank props, colorful confetti and a masquerade mask, lively mischievous mood",
        "phrases": [
            _p("愚人节快乐", "April Fools' Day"),
            _p("骗你的，好运是真的", "Gotcha, the luck is real"),
            _p("今天可以皮一下", "A little mischief today"),
            _p("刚说的都是真的", "Just kidding... maybe"),
        ],
    },
    "04-23": {
        "name": "世界读书日", "en": "World Book Day",
        "scene_zh": "画面围绕翻开的书页、书堆与窗边书桌，纸张与墨香的安静氛围",
        "scene_en": "open books, stacked volumes and a window-side desk, quiet paper-and-ink atmosphere",
        "phrases": [
            _p("读书日快乐", "Happy Reading Day"),
            _p("今天翻一页也算赢", "One page counts"),
            _p("书里的星星掉出来了", "Stars falling from the pages"),
            _p("借你一本好心情", "Borrow a good mood"),
        ],
    },
    "05-01": {
        "name": "劳动节", "en": "Labor Day",
        "scene_zh": "画面是悠闲的假日野餐或窗边休息，阳光草坪、饮料与惬意神态",
        "scene_en": "relaxed holiday picnic or window-side rest, sunny lawn, cold drinks and cozy mood",
        "phrases": [
            _p("劳动节快乐", "Happy Labor Day"),
            _p("今天连星星都放假", "Even stars rest today"),
            _p("辛苦啦，歇一歇", "Take a break, you earned it"),
            _p("假期余额请查收", "Holiday mode on"),
        ],
    },
    "05-04": {
        "name": "青年节", "en": "Youth Day",
        "scene_zh": "画面带青春气息：单车、球场或街角奔跑的瞬间，阳光与风感十足",
        "scene_en": "youthful energy: a bicycle, sports field or running on a street corner, sunlight and wind",
        "phrases": [
            _p("青年节快乐", "Happy Youth Day"),
            _p("你还有无限可能", "Still unlimited possibilities"),
            _p("风很年轻，你也是", "Young wind, young you"),
            _p("把热爱进行到底", "Keep loving what you love"),
        ],
    },
    "05-20": {
        "name": "520", "en": "520 Day",
        "scene_zh": "画面用爱心气球、花束与暖色小灯装饰，告白般温柔的场景",
        "scene_en": "heart balloons, a bouquet and warm fairy lights, tender confession-like scene",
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
        "scene_zh": "画面充满糖果、彩色气球与游乐场元素，天真烂漫的童趣氛围",
        "scene_en": "candies, colorful balloons and playground elements, innocent playful childhood mood",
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
        "scene_zh": "画面出现书包、文具与新本子，校园走廊或教室窗边，清爽的开学气息",
        "scene_en": "school bag, stationery and a new notebook, campus hallway or classroom window, fresh back-to-school mood",
        "phrases": [
            _p("开学快乐", "Back to school"),
            _p("新本子的第一页", "First page of a new notebook"),
            _p("新学期，新故事", "New term, new story"),
            _p("文具和好心情都备好了", "Pens and good mood ready"),
        ],
    },
    "09-10": {
        "name": "教师节", "en": "Teachers' Day",
        "scene_zh": "画面带黑板、粉笔、书本与感谢卡片，教室里温柔怀旧的氛围",
        "scene_en": "blackboard, chalk, books and thank-you cards, warm nostalgic classroom mood",
        "phrases": [
            _p("教师节快乐", "Happy Teachers' Day"),
            _p("说声谢谢", "Say thank you"),
            _p("记得点亮过你的人", "Remember who lit your way"),
            _p("粉笔灰里有星星", "Chalk dust and stars"),
        ],
    },
    "10-01": {
        "name": "国庆节", "en": "National Day",
        "scene_zh": "画面点缀鲜红旗帜、节日灯笼与烟花，街景热闹喜庆，氛围明亮大气",
        "scene_en": "red flags, festive lanterns and fireworks, lively bright street celebration",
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
        "scene_zh": "画面是南瓜灯、女巫帽、糖果与小幽灵装饰，橘紫撞色的奇幻派对感",
        "scene_en": "jack-o'-lanterns, a witch hat, candies and little ghost decorations, orange-and-purple fantasy party",
        "phrases": [
            _p("万圣夜快乐", "Happy Halloween"),
            _p("糖果装满口袋", "Candy in every pocket"),
            _p("不给糖就捣蛋", "Trick or treat"),
            _p("扮成小幽灵来吓你", "Little ghost says boo"),
        ],
    },
    "11-11": {
        "name": "双十一", "en": "Double 11",
        "scene_zh": "画面出现快递盒、购物袋与小彩带，轻松搞笑的血拼日常感",
        "scene_en": "parcels, shopping bags and little ribbons, lighthearted shopping-day vibe",
        "phrases": [
            _p("双十一快乐", "Happy Double 11"),
            _p("购物车可以满，心情别透支", "Fill the cart, not your stress"),
            _p("快递在路上了", "Parcels on the way"),
            _p("理性下单，快乐加倍", "Smart shopping, double joy"),
        ],
    },
    "12-24": {
        "name": "平安夜", "en": "Christmas Eve",
        "scene_zh": "画面是圣诞树、苹果与温暖灯串，窗外飘雪，安静温馨的平安夜",
        "scene_en": "Christmas tree, apples and warm string lights, snow outside the window, peaceful cozy evening",
        "phrases": [
            _p("平安夜快乐", "Merry Christmas Eve"),
            _p("苹果和好运都给你", "Apple and luck for you"),
            _p("星星替苹果先到一步", "Stars arrive before the apples"),
            _p("今晚许愿很灵", "Wishes work tonight"),
        ],
    },
    "12-25": {
        "name": "圣诞节", "en": "Christmas",
        "scene_zh": "画面有圣诞老人、礼物盒、麋鹿与雪景，红绿金配色，欢乐圣诞气氛",
        "scene_en": "Santa, gift boxes, reindeer and snowy scenery, red-green-gold palette, joyful Christmas mood",
        "phrases": [
            _p("圣诞快乐", "Merry Christmas"),
            _p("袜子里有惊喜", "Surprise in your stocking"),
            _p("今晚抬头有惊喜", "Look up tonight for a surprise"),
            _p("麋鹿和礼物都到了", "Reindeer and gifts arrived"),
        ],
    },
    "12-31": {
        "name": "跨年夜", "en": "New Year's Eve",
        "scene_zh": "画面是跨年烟花、倒计时数字与城市夜景，金色与星蓝交织的期待感",
        "scene_en": "countdown fireworks, glowing numbers and city night skyline, gold and starry blue anticipation",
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
        "scene_zh": "画面融入除夕年俗：红灯笼、春联、丰盛年夜饭与窗外烟花，温暖热闹的守岁夜",
        "scene_en": "New Year's Eve customs: red lanterns, spring couplets, a rich reunion dinner and fireworks outside, warm festive night",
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
        "scene_zh": "画面融入春节年味：红灯笼、福字、红包与新衣，喜庆的红色金色配色，热闹的新年街景",
        "scene_en": "Spring Festival atmosphere: red lanterns, paper 'fu' decorations, red packets and new clothes, festive red-and-gold palette, lively New Year streets",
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
        "scene_zh": "画面是元宵花灯、汤圆与灯谜纸条，暖黄灯光下的团圆夜景",
        "scene_en": "Lantern Festival: glowing lanterns, tangyuan and riddle slips, warm yellow light in a reunion night scene",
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
        "scene_zh": "画面带中国龙元素、春饼与柳芽，春回大地的传统民俗感",
        "scene_en": "Chinese dragon motifs, spring pancakes and willow buds, traditional folk feel of returning spring",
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
        "scene_zh": "画面有龙舟、粽子、艾草与香囊，青翠的水边与清爽端午气息",
        "scene_en": "dragon boats, zongzi, mugwort and sachets, fresh waterside greenery and Dragon Boat Festival mood",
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
        "scene_zh": "画面是鹊桥、银河、花灯与粉色星光，浪漫的夏夜星空",
        "scene_en": "magpie bridge, milky way, floating lanterns and pink starlight, romantic summer starry night",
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
        "scene_zh": "画面是静静流淌的河灯、月色与薄雾，安静温柔又带一点神秘",
        "scene_en": "quiet floating river lanterns, moonlight and soft mist, calm gentle mysterious mood",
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
        "scene_zh": "画面是满月、月饼、桂花与玉兔灯，暖金色月光下的团圆夜色",
        "scene_en": "full moon, mooncakes, osmanthus and rabbit lanterns, warm golden moonlight reunion night",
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
        "scene_zh": "画面有秋日菊花、山径登高与茱萸，秋高气爽的温暖色调",
        "scene_en": "autumn chrysanthemums, a hilltop path and dogwood sprigs, crisp golden autumn tones",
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
        "scene_zh": "画面是一碗热腾腾的腊八粥与窗边冬日光，暖色调，年味开始预热",
        "scene_en": "a steaming bowl of Laba porridge by a winter window, warm tones, pre-New-Year coziness",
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
        "scene_zh": "画面带灶糖、窗花与扫尘后的整洁小屋，浓浓年味正开场",
        "scene_en": "stove candy, paper-cut window flowers and a freshly cleaned cozy room, New Year mood beginning",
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
        "scene_zh": "画面融入春节走亲戚的年味：手提礼盒与新衣，红灯笼沿街挂起，亲切热闹",
        "scene_en": "Spring Festival family-visit mood: carrying gift boxes in new clothes, red lanterns along the street, warm lively scene",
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
        "scene_zh": "画面是春节宅家的松弛感：红纸赤口、暖灯与软绵绵的沙发，安静又舒服",
        "scene_en": "relaxed staying-home Spring Festival: red paper charms, warm lamp and soft sofa, quiet and cozy",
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
        "scene_zh": "画面融入迎灶神的年俗：灶台烟火气、红烛与干净的厨房，暖融融的家常感",
        "scene_en": "kitchen-god welcome customs: warm stove, red candles and a tidy kitchen, cozy homey mood",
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
        "scene_zh": "画面融入破五年俗：一盘元宝饺子、财神挂饰与红色鞭炮屑，喜气洋洋",
        "scene_en": "Po Wu customs: a plate of ingot-shaped dumplings, wealth-god ornaments and red firecracker scraps, joyful mood",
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
        "scene_zh": "画面是春节送穷扫尘的场景：干净的窗、扫帚与红福字，清爽迎接新开始",
        "scene_en": "sending-away-poverty customs: clean windows, a broom and red 'fu' decorations, fresh start mood",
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
        "scene_zh": "画面是人日的团圆餐桌：七宝羹、彩色蔬菜与家人笑脸，温暖治愈",
        "scene_en": "Renri reunion table: seven-treasure soup, colorful vegetables and smiling family, warm healing mood",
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
        "scene_zh": "画面带冬日梅枝、围巾与冒热气的茶杯，清冷空气里的一点暖意",
        "scene_en": "winter plum branches, a warm scarf and a steaming teacup, a touch of warmth in crisp cold air",
        "phrases": [
            _p("小寒安康", "Minor Cold blessings"),
            _p("围巾戴好", "Scarf on tight"),
            _p("冷是冷了，心要暖", "Cold outside, warm inside"),
        ],
    },
    "大寒": {
        "en": "Major Cold",
        "scene_zh": "画面是窗花、落雪与一碗热汤，屋外严寒屋里暖的冬日氛围",
        "scene_en": "frosted window flowers, falling snow and a bowl of hot soup, cold outside and warm inside",
        "phrases": [
            _p("大寒到顶", "Major Cold peaks"),
            _p("春天就不远了", "Spring is near"),
            _p("多喝热汤", "Warm soup day"),
        ],
    },
    "立春": {
        "en": "Beginning of Spring",
        "scene_zh": "画面是初生嫩芽、春风与风筝，浅绿淡粉的春日开头",
        "scene_en": "first green sprouts, spring breeze and a kite, pale green and soft pink early spring",
        "phrases": [
            _p("立春了", "Spring begins"),
            _p("春天开始发芽", "Spring is sprouting"),
            _p("立个小目标", "Set a small goal"),
            _p("咬一口春饼", "A bite of spring"),
        ],
    },
    "雨水": {
        "en": "Rain Water",
        "scene_zh": "画面是细雨、透明雨伞与被雨洗过的新绿，湿润清新的空气",
        "scene_en": "light rain, a clear umbrella and rain-washed fresh greenery, damp fresh air",
        "phrases": [
            _p("雨水节气", "Rain Water"),
            _p("好运在慢慢攒", "Luck is gathering"),
            _p("记得带伞", "Bring an umbrella"),
            _p("听雨的声音", "Listen to the rain"),
        ],
    },
    "惊蛰": {
        "en": "Awakening of Insects",
        "scene_zh": "画面有初开的桃花、春雷云层与探头的小虫，万物复苏的动感",
        "scene_en": "early peach blossoms, spring thunderclouds and peeking little insects, everything awakening",
        "phrases": [
            _p("惊蛰到了", "Insects awaken"),
            _p("万物都醒了", "Everything wakes up"),
            _p("该动一动啦", "Time to move"),
            _p("春雷一声响", "A clap of spring thunder"),
        ],
    },
    "春分": {
        "en": "Spring Equinox",
        "scene_zh": "画面是放风筝的草地、盛开的春花与舒展天光，轻快明朗",
        "scene_en": "a kite-flying meadow, blooming spring flowers and open daylight, light and bright",
        "phrases": [
            _p("春分", "Spring Equinox"),
            _p("昼夜一样长", "Day and night in balance"),
            _p("摸鱼和正事各一半", "Half work, half play"),
            _p("出去晒晒太阳", "Go bask in the sun"),
        ],
    },
    "清明": {
        "en": "Qingming",
        "scene_zh": "画面是细雨柳枝、青团与淡雅花束，清润安静的踏青氛围",
        "scene_en": "drizzle, willow branches, green rice balls and pale flowers, quiet fresh spring outing mood",
        "phrases": [
            _p("清明", "Qingming"),
            _p("天清地明", "Clear and bright"),
            _p("散散步整理心事", "Walk and clear your mind"),
            _p("青团要趁热吃", "Eat the green rice ball warm"),
        ],
    },
    "谷雨": {
        "en": "Grain Rain",
        "scene_zh": "画面是一杯新茶、雨后的嫩叶与窗前雨景，安静回甘的春末",
        "scene_en": "a cup of new tea, rain-washed tender leaves and a rainy window, quiet late-spring aftertaste",
        "phrases": [
            _p("谷雨", "Grain Rain"),
            _p("春雨贵如油", "Spring rain is precious"),
            _p("今天宜早睡", "Sleep early today"),
            _p("茶杯里飘着春天", "Spring in a teacup"),
        ],
    },
    "立夏": {
        "en": "Beginning of Summer",
        "scene_zh": "画面是荷叶、西瓜与风铃，明亮清爽的初夏气息",
        "scene_en": "lotus leaves, watermelon and a wind chime, bright refreshing early summer",
        "phrases": [
            _p("立夏了", "Summer begins"),
            _p("夏天到啦", "Summer is here"),
            _p("把心敞开一点", "Open your heart a little"),
            _p("西瓜可以安排了", "Watermelon time"),
        ],
    },
    "小满": {
        "en": "Grain Buds",
        "scene_zh": "画面是渐渐饱满的麦穗与晴空，刚刚好的满足感",
        "scene_en": "ripening wheat spikes under a clear sky, contented just-right feeling",
        "phrases": [
            _p("小满即安", "Little fullness is enough"),
            _p("不必求满", "No need to be perfect"),
            _p("麦子开始饱满了", "Wheat is ripening"),
            _p("刚刚好就好", "Just right is fine"),
        ],
    },
    "芒种": {
        "en": "Grain in Ear",
        "scene_zh": "画面是青绿稻田、梅子与忙碌的农家小景，汗水里带甜",
        "scene_en": "green rice fields, green plums and a busy farm vignette, sweetness in the hard work",
        "phrases": [
            _p("芒种", "Grain in Ear"),
            _p("忙里偷点甜", "A little sweet in the busy"),
            _p("种下就会有收获", "Plant and you'll harvest"),
            _p("青梅熟了", "Green plums are ripe"),
        ],
    },
    "夏至": {
        "en": "Summer Solstice",
        "scene_zh": "画面是荷花池、蝉鸣树荫与最长白昼的明亮阳光，热烈清爽",
        "scene_en": "lotus pond, shaded cicada trees and the longest day's bright sunlight, lively and fresh",
        "phrases": [
            _p("夏至", "Summer Solstice"),
            _p("白昼最长的一天", "Longest day of the year"),
            _p("宜多见喜欢的人", "See someone you like"),
            _p("今天太阳不着急走", "The sun lingers today"),
        ],
    },
    "小暑": {
        "en": "Minor Heat",
        "scene_zh": "画面是莲叶、冰饮与扇子，树荫下乘凉的慵懒夏日",
        "scene_en": "lotus leaves, an iced drink and a hand fan, lazy summer shade",
        "phrases": [
            _p("小暑不急", "Minor Heat, slow down"),
            _p("心静自然凉", "Calm brings cool"),
            _p("来杯冰饮吧", "Time for a cold drink"),
            _p("蝉鸣开始了", "Cicadas sing"),
        ],
    },
    "大暑": {
        "en": "Major Heat",
        "scene_zh": "画面是海边凉风、西瓜与树荫，热浪里的一点清凉",
        "scene_en": "cool sea breeze, watermelon and tree shade, a bit of chill in the heatwave",
        "phrases": [
            _p("大暑最热", "Major Heat"),
            _p("给自己降降温", "Cool yourself down"),
            _p("热也要开心", "Stay happy in the heat"),
            _p("树荫下最舒服", "Shade is best"),
        ],
    },
    "立秋": {
        "en": "Beginning of Autumn",
        "scene_zh": "画面是第一片落叶、晚风与一杯奶茶，夏末初秋的温柔过渡",
        "scene_en": "the first fallen leaf, evening breeze and a cup of milk tea, gentle late-summer transition",
        "phrases": [
            _p("立秋了", "Autumn begins"),
            _p("秋天的第一缕风", "First autumn breeze"),
            _p("宜许个愿", "Make a wish"),
            _p("贴秋膘啦", "Autumn feast time"),
        ],
    },
    "处暑": {
        "en": "End of Heat",
        "scene_zh": "画面是傍晚凉风、渐黄的稻田与星空，暑气退散的松弛",
        "scene_en": "cool evening breeze, yellowing rice fields and starry sky, relaxed end of summer heat",
        "phrases": [
            _p("处暑", "End of Heat"),
            _p("暑气收尾", "Summer heat fades"),
            _p("坏运气一起收走", "Bad luck leaves too"),
            _p("晚风凉凉的", "Cool evening breeze"),
        ],
    },
    "白露": {
        "en": "White Dew",
        "scene_zh": "画面是草叶露珠、芦苇与清冷月光，微凉的初秋夜色",
        "scene_en": "dew on grass, reeds and cool moonlight, slightly chilly early autumn night",
        "phrases": [
            _p("白露微凉", "White Dew"),
            _p("早晚记得添外套", "Add a coat at night"),
            _p("露珠像小星星", "Dew like little stars"),
            _p("来杯热茶", "Hot tea time"),
        ],
    },
    "秋分": {
        "en": "Autumn Equinox",
        "scene_zh": "画面是枫叶、丰收果实与均衡的昼夜天光，金红色的秋日",
        "scene_en": "maple leaves, harvest fruits and balanced day-night light, golden-red autumn",
        "phrases": [
            _p("秋分", "Autumn Equinox"),
            _p("昼夜均分", "Balanced day and night"),
            _p("收支也要平衡", "Balance your life"),
            _p("秋天过了一半", "Halfway through autumn"),
        ],
    },
    "寒露": {
        "en": "Cold Dew",
        "scene_zh": "画面是菊花、热茶与秋叶，清冷空气里翻书的安静午后",
        "scene_en": "chrysanthemums, hot tea and autumn leaves, quiet afternoon reading in crisp air",
        "phrases": [
            _p("寒露", "Cold Dew"),
            _p("露水转寒", "Dew turns cold"),
            _p("宜热茶配旧书", "Hot tea and an old book"),
            _p("添件衣服", "Put on a sweater"),
        ],
    },
    "霜降": {
        "en": "Frost Descent",
        "scene_zh": "画面是霜打的枫叶、红柿子与暖灯，晚秋的暖色与凉意并存",
        "scene_en": "frosted maple leaves, red persimmons and warm lamps, late autumn warmth with a chill",
        "phrases": [
            _p("霜降了", "Frost Descent"),
            _p("霜来了", "Frost arrives"),
            _p("把心事收进被子里", "Tuck worries in a blanket"),
            _p("柿子红啦", "Persimmons are red"),
        ],
    },
    "立冬": {
        "en": "Beginning of Winter",
        "scene_zh": "画面是热气腾腾的饺子、围炉与厚围巾，暖乎乎的冬日开场",
        "scene_en": "steaming dumplings, a warm stove and a thick scarf, cozy opening of winter",
        "phrases": [
            _p("立冬已至", "Winter begins"),
            _p("宜囤一点温暖", "Stock up on warmth"),
            _p("吃饺子啦", "Dumplings today"),
            _p("冬天你好", "Hello winter"),
        ],
    },
    "小雪": {
        "en": "Minor Snow",
        "scene_zh": "画面是零星初雪、围巾与暖黄路灯，初冬安静的街角",
        "scene_en": "light first snow, a warm scarf and yellow streetlights, quiet early-winter corner",
        "phrases": [
            _p("小雪", "Minor Snow"),
            _p("初雪要许愿", "Make a wish on first snow"),
            _p("先囤一点好心情", "Stock up good mood"),
            _p("冷风里也有糖", "Sugar in the cold wind"),
        ],
    },
    "大雪": {
        "en": "Major Snow",
        "scene_zh": "画面是纷纷大雪、窗花与一杯热可可，屋里暖和的雪夜",
        "scene_en": "heavy falling snow, paper-cut window flowers and a mug of hot cocoa, warm indoor snowy night",
        "phrases": [
            _p("大雪", "Major Snow"),
            _p("宜窝在家聊天", "Cozy chat at home"),
            _p("雪落无声", "Snow falls quietly"),
            _p("喝杯热可可", "Hot cocoa time"),
        ],
    },
    "冬至": {
        "en": "Winter Solstice",
        "scene_zh": "画面是饺子或汤圆、暖灯与最长的夜色，团圆温暖的冬夜",
        "scene_en": "dumplings or tangyuan, warm lamps and the longest night, cozy reunion winter night",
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
