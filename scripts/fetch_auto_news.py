#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pick For You (骰揀) — Daily Automated HK Dining Editorial & Compliant Headline Digest (v3)

Copyright-safe Hybrid Architecture (Scheme 1 + Scheme 2):
1. ZERO third-party media image hotlinking (never scrapes og:image from external news sites).
   All covers come exclusively from Pick For You's own original studio food photography library
   in assets/news-covers/*.jpg.
2. ZERO copied editorial body text (never scrapes og:description paragraphs from publishers).
   External news items act strictly as a clean Hong Kong Dining Headline Digest linking directly
   to the original publisher for full details and attribution.
3. Original Pick For You Editorial Guides: automatically compiles data-driven Hong Kong MTR
   district dining picks from Pick For You's 13,880+ FEHD licensed restaurant database
   (restaurants-data.js) plus weekly HK Gov FEHD newly licensed restaurant openings
   (scripts/weekly_new_openings.json).

Zero external dependencies (Python 3 stdlib only).
Outputs: auto-news.js in the repository root.
"""

import concurrent.futures
import datetime
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_JS_PATH = os.path.join(REPO_DIR, "auto-news.js")
RESTAURANTS_JS_PATH = os.path.join(REPO_DIR, "restaurants-data.js")
WEEKLY_OPENINGS_PATH = os.path.join(REPO_DIR, "scripts", "weekly_new_openings.json")
COVERS_DIR = os.path.join(REPO_DIR, "assets", "news-covers")

HK_TZ = datetime.timezone(datetime.timedelta(hours=8))
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# 100% Pick For You original editorial photography library (stored locally in repo)
LOCAL_COVERS = {
    "seafood_buffet": "assets/news-covers/seafood_buffet.jpg",
    "afternoon_tea": "assets/news-covers/afternoon_tea.jpg",
    "hotpot": "assets/news-covers/hotpot.jpg",
    "yakiniku": "assets/news-covers/yakiniku.jpg",
    "sushi": "assets/news-covers/sushi.jpg",
    "ramen": "assets/news-covers/ramen.jpg",
    "roast_goose": "assets/news-covers/roast_goose.jpg",
    "dim_sum": "assets/news-covers/dim_sum.jpg",
    "hk_cafe": "assets/news-covers/hk_cafe.jpg",
    "hk_noodles": "assets/news-covers/hk_noodles.jpg",
    "burger_fastfood": "assets/news-covers/burger_fastfood.jpg",
    "western_bistro": "assets/news-covers/western_bistro.jpg",
    "southeast_asian": "assets/news-covers/southeast_asian.jpg",
    "dessert_parfait": "assets/news-covers/dessert_parfait.jpg",
}

FALLBACK_COVER_ORDER = [
    "western_bistro",
    "dim_sum",
    "hk_cafe",
    "roast_goose",
    "ramen",
    "seafood_buffet",
    "southeast_asian",
    "hk_noodles",
    "sushi",
    "hotpot",
    "yakiniku",
    "afternoon_tea",
    "burger_fastfood",
    "dessert_parfait",
]

RSS_QUERIES = [
    ("new_item", "香港 新餐廳 OR 新店開業 OR 過江龍 美食 when:14d"),
    ("promo", "香港 餐廳 優惠 OR 自助餐優惠 OR 餐飲優惠 OR 買一送一 美食 when:14d"),
    ("limited", "香港 期間限定 OR 新登場 OR 新品 餐廳 OR 麥當勞 OR 壽司郎 OR 譚仔 OR 大家樂 OR KFC when:14d"),
    ("new_item", "香港 搵食 OR 美食推介 OR 餐廳推介 OR 開張 餐廳 when:14d"),
]

POSITIVE_FOOD_KEYWORDS = [
    "餐廳", "美食", "食店", "自助餐", "buffet", "過江龍", "搵食", "甜品", "芭菲",
    "咖啡", "cafe", "拉麵", "壽司", "燒肉", "火鍋", "放題", "點心", "茶餐廳", "冰室",
    "米線", "漢堡", "麥當勞", "壽司郎", "譚仔", "大家樂", "大快活", "kfc", "薩莉亞",
    "牛角", "牛繁", "太興", "飲茶", "午市", "晚市", "下午茶", "餐飲", "美食街", "小食",
    "海鮮", "牛扒", "生蠔", "麵包", "烘焙", "薄餅", "pizza",
    "冬日限定", "聯乘", "試業", "開業", "開張", "新登場", "食評", "宵夜", "大排檔",
    "燒鵝", "雲吞麵", "車仔麵", "酒樓", "酒家", "居酒屋", "omakase",
]

NEGATIVE_KEYWORDS = [
    "食物中毒", "食安中心", "停售", "回收", "檢控", "罰款", "拘捕", "判監", "傷亡",
    "火警", "火災", "斬人", "襲擊", "清盤", "欠薪", "倒閉", "執笠", "結業潮", "全線結業",
    "惹風波", "發聲明", "認錯", "道歉", "鬧爆", "公審", "被轟", "投訴", "餵狗", "老鼠", "曱甴", "衛生惡劣",
    "股市", "股價", "業績", "財報", "港股", "a股", "新盤", "樓市", "二手成交", "租務成交",
    "百佳", "惠康", "優品360", "759阿信屋", "超市優惠", "日用品", "藥房", "護膚",
    "機票", "酒店staycation", "演唱會", "展覽", "電影", "音樂節", "clockenflap",
    "一日遊", "遠足", "行山", "景點", "禮物", "活動規劃", "門票", "陣容時間表",
    "深圳", "北上", "廣州", "珠海", "澳門", "台北", "高雄", "台灣旅遊",
    "東京", "大阪", "京都", "福岡", "北海道", "首爾", "釜山", "曼谷", "新加坡旅遊",
]

PREFERRED_SOURCES = {
    "U Food": 10,
    "UHK 港生活": 9,
    "新假期": 9,
    "香港01": 9,
    "假期日常": 8,
    "Time Out Hong Kong": 8,
    "新Monday": 8,
    "星島頭條": 7,
    "Yahoo": 7,
    "AM730": 6,
    "am730": 6,
    "香港文匯報": 6,
    "橙新聞": 5,
    "香港經濟日報HKET": 4,
    "明報新聞網": 4,
}

KNOWN_BRANDS = [
    "麥當勞", "壽司郎", "譚仔三哥", "譚仔雲南米線", "譚仔", "Yakiniku Like",
    "大家樂", "大快活", "KFC", "肯德基", "吉野家", "Sukiya", "薩莉亞",
    "牛角", "牛繁", "溫野菜", "牛涮鍋", "牛大人", "一鼎", "甘牌燒鵝",
    "太興", "敏華冰廳", "牛奶冰室", "美心MX", "一粥麵", "元氣壽司", "爭鮮",
    "海港城", "Stage IGC", "AIRSIDE", "圍方", "啟德零售館", "朗豪坊", "時代廣場", "K11",
    "Shake Shack", "Five Guys", "MOS Burger", "Pizza Hut", "必勝客",
    "海底撈", "太二", "農耕記", "Bakehouse", "Hashtag B",
    "萬怡酒店", "嘉里酒店", "W酒店", "半島酒店", "文華東方", "柏寧酒店",
    "四季酒店", "朗廷酒店", "逸東酒店", "港島香格里拉", "九龍香格里拉", "百樂酒店",
]

HK_DISTRICTS = [
    "銅鑼灣", "尖沙咀", "旺角", "中環", "灣仔", "金鐘", "上環", "西環", "堅尼地城",
    "北角", "太古", "鰂魚涌", "筲箕灣", "柴灣", "香港仔", "黃竹坑", "鴨脷洲",
    "佐敦", "油麻地", "太子", "深水埗", "長沙灣", "荔枝角", "美孚", "奧運", "大角咀",
    "紅磡", "黃埔", "何文田", "土瓜灣", "九龍城", "啟德", "九龍塘", "樂富", "黃大仙",
    "鑽石山", "彩虹", "九龍灣", "牛頭角", "觀塘", "藍田", "油塘", "西九龍", "九龍站",
    "荃灣", "葵芳", "葵興", "葵涌", "大窩口", "青衣", "沙田", "大圍", "火炭", "馬鞍山",
    "大埔", "粉嶺", "上水", "屯門", "元朗", "天水圍", "將軍澳", "坑口", "寶琳", "康城",
    "調景嶺", "東涌", "機場", "港島", "九龍", "新界",
]

# Original Pick For You Editorial Guide templates (100% powered by our own 13,880-restaurant FEHD DB)
ORIGINAL_EDITORIAL_THEMES = [
    {
        "slug": "mk_ramen_jp",
        "station": "旺角",
        "cuisine": "日本料理",
        "type": "new_item",
        "typeLabel": "新推餐點",
        "badgeColor": "bg-amber-400 text-black",
        "cover": "ramen",
        "highlightTag": "旺角站周邊",
        "title": "旺角搵食名單｜5 間日本料理與拉麵實址整理",
        "lead": "旺角橫街有唔少日式拉麵同小店，整理 5 間近港鐵站嘅持牌日本料理，地址同人均消費一目了然。",
    },
    {
        "slug": "cwb_hk_cafe",
        "station": "銅鑼灣",
        "cuisine": "港式茶記/冰室",
        "type": "promo",
        "typeLabel": "著數優惠",
        "badgeColor": "bg-emerald-400 text-black",
        "cover": "hk_cafe",
        "highlightTag": "人均約 $62",
        "title": "銅鑼灣平食推介｜5 間港式茶餐廳與冰室名單",
        "lead": "喺銅鑼灣返工放飯想搵實惠茶記，以下 5 間近站冰室人均約 $60 左右，快手又飽肚。",
    },
    {
        "slug": "tst_hotpot_bbq",
        "station": "尖沙咀",
        "cuisine": "火鍋/燒肉",
        "type": "limited",
        "typeLabel": "期間限定",
        "badgeColor": "bg-rose-500 text-white",
        "cover": "hotpot",
        "highlightTag": "晚市聚餐",
        "title": "尖沙咀約飯清單｜5 間火鍋與炭火燒肉實址",
        "lead": "放工約朋友喺尖沙咀打邊爐或食燒肉，整理 5 間港鐵站步行可達嘅火鍋及燒肉店。",
    },
    {
        "slug": "tw_mixian_noodles",
        "station": "荃灣",
        "cuisine": "米線/粉麵",
        "type": "promo",
        "typeLabel": "著數優惠",
        "badgeColor": "bg-emerald-400 text-black",
        "cover": "hk_noodles",
        "highlightTag": "人均約 $58",
        "title": "荃灣粉麵地圖｜5 間米線與地道麵店實址",
        "lead": "路德圍同千色匯一帶向來多粉麵小店，整理 5 間近荃灣站嘅米線及粉麵食肆，一人快食都方便。",
    },
    {
        "slug": "central_dimsum",
        "station": "中環",
        "cuisine": "中菜/點心",
        "type": "new_item",
        "typeLabel": "新推餐點",
        "badgeColor": "bg-amber-400 text-black",
        "cover": "dim_sum",
        "highlightTag": "中環粵菜",
        "title": "中環飲茶聚餐｜5 間粵菜點心與燒味實址名單",
        "lead": "無論週末飲茶定平日約飯，整理中環站周邊 5 間持牌粵菜點心與燒臘店供參考。",
    },
    {
        "slug": "ssp_hk_noodles",
        "station": "深水埗",
        "cuisine": "米線/粉麵",
        "type": "promo",
        "typeLabel": "著數優惠",
        "badgeColor": "bg-emerald-400 text-black",
        "cover": "roast_goose",
        "highlightTag": "街坊平食",
        "title": "深水埗街坊食店｜5 間地道粉麵與老店名單",
        "lead": "整理 5 間近深水埗站嘅實名粉麵食肆，人均約 $60，行街經過隨時食到。",
    },
    {
        "slug": "kt_western_cafe",
        "station": "觀塘",
        "cuisine": "西餐/Cafe",
        "type": "new_item",
        "typeLabel": "新推餐點",
        "badgeColor": "bg-amber-400 text-black",
        "cover": "western_bistro",
        "highlightTag": "觀塘西餐",
        "title": "觀塘放飯參考｜5 間工廈西餐與 Cafe 實址",
        "lead": "整理 5 間近觀塘站同工廈區嘅西餐及咖啡室，想食意粉或者坐低歎杯咖啡可以參考。",
    },
    {
        "slug": "kc_sea_food",
        "station": "九龍城",
        "cuisine": "東南亞菜",
        "type": "limited",
        "typeLabel": "期間限定",
        "badgeColor": "bg-rose-500 text-white",
        "cover": "southeast_asian",
        "highlightTag": "九龍城泰菜",
        "title": "九龍城泰菜清單｜5 間東南亞與南洋餐廳實址",
        "lead": "想食冬蔭功、炒金邊粉或者海南雞飯，整理 5 間宋皇臺及九龍城一帶嘅東南亞食店。",
    },
    {
        "slug": "st_sushi_jp",
        "station": "沙田",
        "cuisine": "日本料理",
        "type": "limited",
        "typeLabel": "期間限定",
        "badgeColor": "bg-rose-500 text-white",
        "cover": "sushi",
        "highlightTag": "沙田站周邊",
        "title": "沙田搵食名單｜5 間壽司與日式定食餐廳整理",
        "lead": "週末喺新城市廣場一帶唔知食咩，整理 5 間沙田站周邊嘅壽司、拉麵與日式定食餐廳。",
    },
    {
        "slug": "wc_yakiniku",
        "station": "灣仔",
        "cuisine": "火鍋/燒肉",
        "type": "limited",
        "typeLabel": "期間限定",
        "badgeColor": "bg-rose-500 text-white",
        "cover": "yakiniku",
        "highlightTag": "灣仔晚市",
        "title": "灣仔放工聚餐｜5 間日式燒肉與打邊爐實址",
        "lead": "整理 5 間近灣仔站嘅燒肉同火鍋食肆，放工約同事或朋友食飯可以參考。",
    },
    {
        "slug": "yl_dimsum_cn",
        "station": "元朗",
        "cuisine": "中菜/點心",
        "type": "new_item",
        "typeLabel": "新推餐點",
        "badgeColor": "bg-amber-400 text-black",
        "cover": "roast_goose",
        "highlightTag": "元朗粵菜",
        "title": "元朗搵食名單｜5 間粵菜小炒與點心實址",
        "lead": "整理 5 間元朗站周邊嘅粵菜館同點心店，週末入元朗食飯可以直接睇地址。",
    },
    {
        "slug": "tko_western",
        "station": "將軍澳",
        "cuisine": "西餐/Cafe",
        "type": "new_item",
        "typeLabel": "新推餐點",
        "badgeColor": "bg-amber-400 text-black",
        "cover": "western_bistro",
        "highlightTag": "將軍澳南",
        "title": "將軍澳海濱搵食｜5 間西餐與 Cafe 實址名單",
        "lead": "將軍澳南一帶越嚟越多西餐同海傍 Cafe，整理 5 間近站餐廳，週末食 Brunch 或約會都啱。",
    },
]


def clean_text(text):
    s = html.unescape(str(text or ""))
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = s.replace("'", "’").replace('"', "”")
    return s


def strip_source_suffix(raw_title, source_name):
    t = clean_text(raw_title)
    if source_name:
        sn = clean_text(source_name)
        for sep in [" - ", " | ", "｜", "丨"]:
            suffix = sep + sn
            if t.endswith(suffix):
                t = t[: -len(suffix)].strip()
                break
    m = re.match(r"^(.*)\s+-\s+[^\-]{2,26}$", t)
    if m and len(m.group(1)) >= 10:
        t = m.group(1).strip()
    t = re.sub(r"\s*\(\d{2}:\d{2}\)\s*-\s*\d{8}.*$", "", t).strip()
    return t


def parse_pub_date(pub_str):
    try:
        dt = email.utils.parsedate_to_datetime(pub_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(HK_TZ)
    except Exception:
        return datetime.datetime.now(HK_TZ)


def is_relevant_hk_food(title):
    low = title.lower()
    if not re.search(r"[\u4e00-\u9fff]{4,}", title):
        return False
    for neg in NEGATIVE_KEYWORDS:
        if neg in low:
            return False
    for pos in POSITIVE_FOOD_KEYWORDS:
        if pos in low:
            return True
    return False


def classify_article(title, query_hint):
    low = title.lower()
    if any(k in low for k in ["買1送1", "買一送一", "折", "優惠", "早鳥", "半價", "免費派", "派$", "低至$", "任食", "生日優惠", "著數", "買1桶"]):
        return "promo", "著數優惠", "bg-emerald-400 text-black"
    if any(k in low for k in ["期間限定", "冬日限定", "聯乘", "限定", "新登場", "第二浪", "第2彈", "驚喜", "聖誕限定"]):
        return "limited", "期間限定", "bg-rose-500 text-white"
    if any(k in low for k in ["新餐廳", "新店", "試業", "開業", "開張", "過江龍", "登陸", "進駐", "美食街", "新品", "新推", "推介", "必食", "美食逾"]):
        return "new_item", "新推餐點", "bg-amber-400 text-black"
    if query_hint == "promo":
        return "promo", "著數優惠", "bg-emerald-400 text-black"
    if query_hint == "limited":
        return "limited", "期間限定", "bg-rose-500 text-white"
    return "new_item", "新推餐點", "bg-amber-400 text-black"


def detect_brand(title, news_type):
    low = title.lower()
    for b in KNOWN_BRANDS:
        if b.lower() in low:
            return b
    m_quote = re.search(r"「([^」]{2,12})」", title)
    if m_quote:
        cand = m_quote.group(1).strip()
        if not any(x in cand for x in ["免費", "優惠", "限定", "打卡", "推介"]):
            return cand
    if "自助餐" in title or "buffet" in low:
        return "酒店自助餐"
    if "過江龍" in title:
        return "過江龍新店"
    if "親子餐廳" in title:
        return "親子餐廳"
    if "生日優惠" in title:
        return "本月生日著數"
    if news_type == "promo":
        return "香港餐飲優惠"
    if news_type == "limited":
        return "期間限定情報"
    return "香港新店情報"


def detect_district(title):
    for d in HK_DISTRICTS:
        if d in title:
            return d
    return "全港各區"


def extract_highlight_tag(title, source_name, news_type):
    m_price = re.search(r"(低至\s*\$\d+起?|\$\d+起|\d+\.?\d*折|買[1一]送[1一]|免費[^\s｜|，,。！]{1,8})", title)
    if m_price:
        return m_price.group(1)
    if news_type == "promo":
        return f"著數快訊 • {source_name}" if source_name else "餐飲優惠"
    if news_type == "limited":
        return f"限定登場 • {source_name}" if source_name else "期間限定"
    return f"頭條導航 • {source_name}" if source_name else "飲食頭條"


def char_bigrams(text):
    clean = re.sub(r"[^\u4e00-\u9fffa-zA-Z0-9]", "", text.lower())
    if len(clean) < 2:
        return set([clean]) if clean else set()
    return {clean[i : i + 2] for i in range(len(clean) - 1)}


def is_similar_headline(title_a, title_b):
    ba, bb = char_bigrams(title_a), char_bigrams(title_b)
    if not ba or not bb:
        return False
    inter = len(ba & bb)
    union = len(ba | bb)
    min_sz = min(len(ba), len(bb))
    return (inter / union) >= 0.25 or (min_sz > 0 and (inter / min_sz) >= 0.38)


def pick_original_cover(title, news_type, used_counts):
    """Selects a 100% original Pick For You studio photo from assets/news-covers/*.jpg matching the food topic."""
    t = title.lower()
    candidates = []

    if re.search(r"(下午茶|high tea|scone|英式茶)", t):
        candidates = ["afternoon_tea", "dessert_parfait"]
    elif re.search(r"(芭菲|梳乎厘|甜品|雪糕|新地|美祿|kitkat|麻糬|朱古力|開心果|蛋糕|批)", t):
        candidates = ["dessert_parfait", "afternoon_tea"]
    elif re.search(r"(自助餐|buffet|生蠔|龍蝦|長腳蟹|海鮮|聖誕大餐)", t):
        candidates = ["seafood_buffet", "afternoon_tea"]
    elif re.search(r"(火鍋|火煱|打邊爐|邊爐|雞煲|羊腩煲|麻辣燙|涮涮鍋|溫野菜|牛大人|海底撈|一鼎)", t):
        candidates = ["hotpot", "yakiniku"]
    elif re.search(r"(燒肉|焼肉|韓燒|燒烤|串燒|牛角|牛繁|yakiniku|炭火)", t):
        candidates = ["yakiniku", "hotpot"]
    elif re.search(r"(壽司|刺身|omakase|壽司郎|元氣|爭鮮|千両|水產|魚生)", t):
        candidates = ["sushi", "ramen"]
    elif re.search(r"(拉麵|烏冬|沾麵|麵屋|一蘭|丸龜|日本料理|居酒屋|和食)", t):
        candidates = ["ramen", "sushi"]
    elif re.search(r"(燒鵝|燒味|燒臘|叉燒|太興|甘牌|一樂|鏞記|大家樂|焗飯)", t):
        candidates = ["roast_goose", "dim_sum"]
    elif re.search(r"(點心|飲茶|酒樓|酒家|茶居|添好運|一點心|中菜|粵菜|大排檔|小炒|煲仔飯)", t):
        candidates = ["dim_sum", "roast_goose"]
    elif re.search(r"(冰室|茶餐廳|茶記|菠蘿油|奶茶|炒蛋|澳牛|敏華|大快活|紅茶|兩餸飯)", t):
        candidates = ["hk_cafe", "roast_goose"]
    elif re.search(r"(米線|粉麵|雲吞|車仔麵|牛腩|譚仔|南記|酸辣粉|牛肉餅)", t):
        candidates = ["hk_noodles", "hk_cafe"]
    elif re.search(r"(麥當勞|漢堡|炸雞|kfc|肯德基|薯條|薄餅|pizza|shake shack|five guys|mos burger|豬柳蛋)", t):
        candidates = ["burger_fastfood", "western_bistro"]
    elif re.search(r"(泰國|泰式|越南|越式|河粉|海南雞|星馬|新加坡|馬來|咖喱|印度|韓國|韓式|fusion|九龍城)", t):
        candidates = ["southeast_asian", "western_bistro"]
    elif re.search(r"(西餐|意粉|牛扒|cafe|咖啡|bistro|brunch|早午餐|bagel|烘焙|海景)", t):
        candidates = ["western_bistro", "afternoon_tea"]

    if candidates:
        # Pick the primary match unless already overused vs secondary match
        primary = candidates[0]
        if len(candidates) > 1 and used_counts.get(primary, 0) >= 2 and used_counts.get(candidates[1], 0) < used_counts.get(primary, 0):
            chosen = candidates[1]
        else:
            chosen = primary
    else:
        chosen = min(FALLBACK_COVER_ORDER, key=lambda k: (used_counts.get(k, 0), FALLBACK_COVER_ORDER.index(k)))

    used_counts[chosen] = used_counts.get(chosen, 0) + 1
    return LOCAL_COVERS[chosen]


def decode_google_news_url(gn_url):
    """Decodes public Google News redirect URL so users go directly to the original publisher."""
    if "news.google.com/" not in gn_url:
        return gn_url
    try:
        req = urllib.request.Request(gn_url, headers={"User-Agent": UA})
        page = urllib.request.urlopen(req, timeout=8).read().decode("utf-8", errors="ignore")
        m_ts = re.search(r'data-n-a-ts="(\d+)"', page)
        m_sg = re.search(r'data-n-a-sg="([^"]+)"', page)
        m_id = re.search(r"articles/([^?]+)", gn_url)
        if not (m_ts and m_sg and m_id):
            return gn_url
        payload = [
            "garturlreq",
            [
                [
                    "zh-HK", "HK", ["FINANCE_TOP_INDICES", "WEB_TEST_1_0_0"],
                    None, None, 1, 1, "HK:zh-Hant", None, 180, None, None,
                    None, None, None, 0, None, None, [1608992183, 723341000]
                ],
                "zh-HK", "HK", 1, [2, 3, 4, 8], 1, 0, "655000234", 0, 0, None, 0
            ],
            m_id.group(1),
            int(m_ts.group(1)),
            m_sg.group(1),
        ]
        body = urllib.parse.urlencode(
            {"f.req": json.dumps([[["Fbv4je", json.dumps(payload), None, "generic"]]])}
        ).encode("utf-8")
        req2 = urllib.request.Request(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute",
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                "User-Agent": UA,
            },
        )
        res = urllib.request.urlopen(req2, timeout=8).read().decode("utf-8", errors="ignore")
        m_real = re.search(r'\\"(https?://[^\\"]+)\\"', res)
        if not m_real:
            return gn_url
        return m_real.group(1).replace("\\u003d", "=").replace("\\u0026", "&")
    except Exception:
        return gn_url


def resolve_publisher_link(cand):
    """Resolves clean outbound publisher link ONLY. Never scrapes third-party images or body text."""
    real_url = decode_google_news_url(cand["link"])
    out = dict(cand)
    out["real_url"] = real_url or cand["link"]
    return out


def fetch_rss_items(query_str):
    url = (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(query_str)
        + "&hl=zh-HK&gl=HK&ceid=HK:zh-Hant"
    )
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept-Language": "zh-HK,zh-TW;q=0.9,en;q=0.5"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read()
    root = ET.fromstring(raw)
    out = []
    for it in root.findall(".//item"):
        src_el = it.find("source")
        source_name = clean_text(src_el.text) if src_el is not None else ""
        raw_title = it.findtext("title", "")
        link = (it.findtext("link", "") or "").strip()
        pub_str = it.findtext("pubDate", "")
        if not raw_title or not link:
            continue
        out.append({
            "raw_title": raw_title,
            "source_name": source_name,
            "link": link,
            "pub_dt": parse_pub_date(pub_str),
        })
    return out


def load_own_restaurants_db():
    """Loads Pick For You's own 13,880+ licensed HK restaurant database from restaurants-data.js."""
    if not os.path.exists(RESTAURANTS_JS_PATH):
        return []
    try:
        with open(RESTAURANTS_JS_PATH, "r", encoding="utf-8") as f:
            txt = f.read()
        m_s = re.search(r"const S=(\[.*?\]);", txt, re.S)
        m_c = re.search(r"const C=(\[.*?\]);", txt, re.S)
        m_r = re.search(r"const R=(\[\[.*?\]\]);", txt, re.S)
        if not (m_s and m_c and m_r):
            return []
        stations = json.loads(m_s.group(1))
        cuisines = json.loads(m_c.group(1))
        rows = json.loads(m_r.group(1))
        out = []
        for x in rows:
            out.append({
                "station": stations[x[0]],
                "name": x[1],
                "mall": x[2],
                "cuisine": cuisines[x[3]],
                "address": x[4],
                "phone": x[5],
                "dist": x[6],
                "avgPrice": x[7],
            })
        return out
    except Exception as e:
        print(f"[WARN] Failed loading restaurants-data.js for original guides: {e}", file=sys.stderr)
        return []


def build_weekly_fehd_opening_article(used_counts):
    """Builds 100% original weekly roundup from HK Gov FEHD open data whenever newly licensed shops arrive."""
    if not os.path.exists(WEEKLY_OPENINGS_PATH):
        return None
    try:
        with open(WEEKLY_OPENINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return None

    shops = data.get("new_restaurants") or []
    updated_date = data.get("updated_date") or ""
    if not shops or not updated_date:
        return None

    try:
        dt = datetime.datetime.strptime(updated_date, "%Y-%m-%d").replace(tzinfo=HK_TZ)
        if (datetime.datetime.now(HK_TZ) - dt).days > 14:
            return None
    except Exception:
        return None

    total_new = int(data.get("total_new") or len(shops))
    top_districts = data.get("top_districts") or []
    dist_summary = "、".join(top_districts[:3]) if top_districts else "全港各區"
    title = f"本週香港新增 {total_new} 間持牌食肆｜{dist_summary}等地區新店名單"
    sample_lines = [
        f"{s['station']} · {s['name']}（{s['cuisine']} · {s['mall']}）"
        for s in shops[:10]
    ]
    desc = (
        f"根據食環署（FEHD）最新持牌食肆公開名錄，本週新增 {total_new} 間食店並已同步入名單。"
    )
    update_label = f"{dt.month}月{dt.day}日"
    aid = "auto_news_fehd_" + updated_date.replace("-", "")
    used_counts["roast_goose"] = used_counts.get("roast_goose", 0) + 1
    return {
        "id": aid,
        "type": "new_item",
        "typeLabel": "新推餐點",
        "badgeColor": "bg-amber-400 text-black",
        "brand": "新店速報",
        "district": top_districts[0] if top_districts else "全港各區",
        "highlightTag": f"新增 {total_new} 間新店",
        "updateTime": update_label,
        "title": title,
        "desc": desc,
        "fullDetails": sample_lines,
        "imageUrl": LOCAL_COVERS["roast_goose"],
        "sourceName": "食環署 FEHD 公開數據",
        "sourceUrl": "",
        "isOriginalEditorial": True,
        "ctaStation": top_districts[0] if top_districts else "全港隨機",
        "ctaCuisine": "全部菜式",
        "publishedAt": int(dt.timestamp() * 1000),
        "updatedAt": int(dt.timestamp() * 1000),
        "_isAutoNews": True,
    }


def build_original_district_guides(all_rests, now_hk, used_counts, count=6):
    """Generates rotating 100% original Pick For You MTR district dining guides from our own DB."""
    if not all_rests:
        return []

    day_seed = now_hk.timetuple().tm_yday + now_hk.year * 37
    total_themes = len(ORIGINAL_EDITORIAL_THEMES)
    # Pick `count` balanced themes rotating smoothly every 2 days
    offset = (day_seed // 2) % total_themes
    ordered_themes = ORIGINAL_EDITORIAL_THEMES[offset:] + ORIGINAL_EDITORIAL_THEMES[:offset]

    selected_themes = []
    # Ensure balanced representation across all 3 filter tabs
    for wanted_type in ("new_item", "promo", "limited"):
        for th in ordered_themes:
            if th["type"] == wanted_type and th not in selected_themes:
                selected_themes.append(th)
                if sum(1 for x in selected_themes if x["type"] == wanted_type) >= 2:
                    break
    for th in ordered_themes:
        if len(selected_themes) >= count:
            break
        if th not in selected_themes:
            selected_themes.append(th)

    guides = []
    for idx, th in enumerate(selected_themes[:count]):
        st = th["station"]
        cui = th["cuisine"]
        # Handle 九龍城 -> 宋皇臺 / 土瓜灣 nearby mapping if 九龍城 isn't an MTR station name
        station_aliases = {"九龍城": ["宋皇臺", "啟德", "土瓜灣"]}
        target_stations = station_aliases.get(st, [st])

        pool = [
            r for r in all_rests
            if r["station"] in target_stations and r["cuisine"] == cui and len(r["name"]) >= 2
        ]
        if len(pool) < 5:
            pool = [r for r in all_rests if r["station"] in target_stations and len(r["name"]) >= 2]
        if not pool:
            continue

        # Deterministically select 5 crisp, varied restaurants (prefer shorter clean names & closer walk dist)
        scored = []
        for r in pool:
            h = int(hashlib.md5(f"{day_seed // 3}_{th['slug']}_{r['name']}".encode("utf-8")).hexdigest()[:8], 16)
            prefer_short = 0 if len(r["name"]) <= 12 else 1
            scored.append((prefer_short, r["dist"] > 650, h, r))
        scored.sort(key=lambda x: (x[0], x[1], x[2]))

        picks = []
        seen_names = set()
        for _, _, _, r in scored:
            base = re.sub(r"[（(].*$", "", r["name"]).strip()
            if base in seen_names:
                continue
            seen_names.add(base)
            picks.append(r)
            if len(picks) >= 5:
                break

        if not picks:
            continue

        # Stagger original guide publish timestamps cleanly across today & yesterday so they interleave naturally
        guide_dt = (now_hk - datetime.timedelta(hours=idx * 9 + 1)).replace(minute=0, second=0, microsecond=0)
        if guide_dt.date() == now_hk.date():
            update_time = f"今日 {guide_dt.strftime('%H:%M')}"
        else:
            update_time = f"{guide_dt.month}月{guide_dt.day}日"

        details = [
            f"{r['name']}（{r['mall']} · 人均約 ${r['avgPrice']}）— {r['address']}"
            for r in picks
        ]
        details.append(f"名單源自香港食環署持牌食肆公開資料，可按下方直接抽 {target_stations[0]}站 {cui}。")

        cover_key = th["cover"]
        used_counts[cover_key] = used_counts.get(cover_key, 0) + 1

        guides.append({
            "id": f"auto_news_pfy_{th['slug']}",
            "type": th["type"],
            "typeLabel": th["typeLabel"],
            "badgeColor": th["badgeColor"],
            "brand": "地區搵食",
            "district": st,
            "highlightTag": th["highlightTag"],
            "updateTime": update_time,
            "title": th["title"],
            "desc": th["lead"],
            "fullDetails": details,
            "imageUrl": LOCAL_COVERS[cover_key],
            "sourceName": "骰揀整理",
            "sourceUrl": "",
            "isOriginalEditorial": True,
            "ctaStation": target_stations[0],
            "ctaCuisine": cui,
            "publishedAt": int(guide_dt.timestamp() * 1000),
            "updatedAt": int(guide_dt.timestamp() * 1000),
            "_isAutoNews": True,
        })

    return guides


def verify_local_covers_exist():
    missing = [p for p in LOCAL_COVERS.values() if not os.path.exists(os.path.join(REPO_DIR, p))]
    if missing:
        raise FileNotFoundError(f"Missing local editorial cover assets: {missing}")


def main():
    verify_local_covers_exist()
    now_hk = datetime.datetime.now(HK_TZ)
    used_counts = {}

    # 1. Build 100% Original Pick For You Content (Scheme 2)
    all_rests = load_own_restaurants_db()
    original_articles = []
    fehd_article = build_weekly_fehd_opening_article(used_counts)
    if fehd_article:
        original_articles.append(fehd_article)
    original_guides = build_original_district_guides(
        all_rests, now_hk, used_counts, count=(5 if fehd_article else 6)
    )
    original_articles.extend(original_guides)

    # 2. Build Compliant HK Dining Headline Digest (Scheme 1 — ZERO external images, ZERO copied body text)
    candidates = []
    for hint_type, q in RSS_QUERIES:
        try:
            items = fetch_rss_items(q)
            for it in items:
                title = strip_source_suffix(it["raw_title"], it["source_name"])
                if len(title) < 10 or len(title) > 95:
                    continue
                if not is_relevant_hk_food(title):
                    continue
                age_days = (now_hk - it["pub_dt"]).total_seconds() / 86400.0
                if age_days > 16 or age_days < -1:
                    continue

                news_type, type_label, badge_color = classify_article(title, hint_type)
                source_score = PREFERRED_SOURCES.get(it["source_name"], 3)
                rank_score = source_score * 2.0 - max(0.0, age_days) * 1.3
                candidates.append({
                    "title": title,
                    "source_name": it["source_name"] or "香港飲食媒體",
                    "link": it["link"],
                    "pub_dt": it["pub_dt"],
                    "news_type": news_type,
                    "type_label": type_label,
                    "badge_color": badge_color,
                    "rank_score": rank_score,
                })
        except Exception as e:
            print(f"[WARN] RSS fetch failed for query ({hint_type}): {e}", file=sys.stderr)

    digest_articles = []
    if candidates:
        candidates.sort(key=lambda x: (x["rank_score"], x["pub_dt"].timestamp()), reverse=True)

        deduped = []
        for cand in candidates:
            if any(is_similar_headline(cand["title"], kept["title"]) for kept in deduped):
                continue
            deduped.append(cand)

        # Balance 12 external digest headlines across 3 tabs (4 each)
        buckets = {"new_item": [], "promo": [], "limited": []}
        for cand in deduped:
            t = cand["news_type"]
            if len(buckets[t]) < 4:
                buckets[t].append(cand)

        selected = buckets["new_item"] + buckets["promo"] + buckets["limited"]
        if len(selected) < 12:
            chosen_titles = {x["title"] for x in selected}
            for cand in deduped:
                if cand["title"] not in chosen_titles:
                    selected.append(cand)
                    chosen_titles.add(cand["title"])
                    if len(selected) >= 12:
                        break

        print(f"Resolving clean publisher attribution links for {len(selected)} headlines (zero image/text scraping)...")
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            resolved = list(ex.map(resolve_publisher_link, selected))

        resolved.sort(key=lambda x: x["pub_dt"].timestamp(), reverse=True)

        for c in resolved:
            brand = detect_brand(c["title"], c["news_type"])
            district = detect_district(c["title"])
            highlight = extract_highlight_tag(c["title"], c["source_name"], c["news_type"])
            pub_dt = min(c["pub_dt"], now_hk)  # clamp future/scheduled RSS times
            if pub_dt.date() == now_hk.date():
                update_time = f"今日 {pub_dt.strftime('%H:%M')}"
            else:
                update_time = f"{pub_dt.month}月{pub_dt.day}日"

            cover_path = pick_original_cover(c["title"], c["news_type"], used_counts)
            hid = hashlib.md5(c["title"].encode("utf-8")).hexdigest()[:12]

            # Compliant, natural 1-line digest metadata (ZERO copied publisher text!)
            if c["source_name"] not in highlight:
                desc = f"{district} · {highlight}（來源：{c['source_name']}，點擊前往原文閱讀）。"
            else:
                desc = f"{district}餐飲消息（來源：{c['source_name']}，點擊前往原文閱讀詳情及實拍）。"
            full_details = [
                f"報導媒體：{c['source_name']}（{pub_dt.strftime('%Y年%m月%d日 %H:%M')}）",
                f"地區及主題：{district} · {highlight}",
                "封面為示意相片，完整內容、條款及餐廳實拍請參閱原文連結。",
            ]
            digest_articles.append({
                "id": f"auto_news_{hid}",
                "type": c["news_type"],
                "typeLabel": c["type_label"],
                "badgeColor": c["badge_color"],
                "brand": brand,
                "district": district,
                "highlightTag": highlight,
                "updateTime": update_time,
                "title": c["title"],
                "desc": desc,
                "fullDetails": full_details,
                "imageUrl": cover_path,
                "sourceName": c["source_name"],
                "sourceUrl": c["real_url"],
                "isOriginalEditorial": False,
                "isDigestLink": True,
                "publishedAt": int(pub_dt.timestamp() * 1000),
                "updatedAt": int(pub_dt.timestamp() * 1000),
                "_isAutoNews": True,
            })

    articles = original_articles + digest_articles
    if not articles:
        print("[WARN] No articles generated; preserving existing auto-news.js", file=sys.stderr)
        sys.exit(0)

    # Strict chronological sort (newest published first)
    articles.sort(key=lambda x: x["publishedAt"], reverse=True)

    # Hourly runs: if the article list is identical to the existing file,
    # skip writing entirely so the timestamp alone cannot create a spam
    # commit every hour. The workflow already no-ops on an empty diff.
    articles_json = json.dumps(articles, ensure_ascii=False, separators=(',', ':'))
    try:
        with open(OUT_JS_PATH, encoding="utf-8") as f:
            existing = f.read()
        marker = "window.PFY_AUTO_NEWS = "
        start = existing.index(marker) + len(marker)
        existing_articles = existing[start:].rstrip().rstrip(";")
        if existing_articles == articles_json:
            print("News unchanged; preserving existing auto-news.js (no commit).")
            return
    except (OSError, ValueError):
        pass

    stamp_str = now_hk.strftime("%Y-%m-%d %H:%M")
    js_content = (
        "// Pick For You (骰揀) 每日飲食情報（自家原創專題＋全港飲食頭條導航｜100% 自家原創攝影封面・零外媒盜圖・零搬字過紙）\n"
        f"// 最後更新時間：{stamp_str} (香港時間) | 收錄：{len(articles)} 篇（原創 {len(original_articles)} 篇 ＋ 頭條導航 {len(digest_articles)} 篇）\n"
        f"window.PFY_AUTO_NEWS_UPDATED_AT = {json.dumps(stamp_str, ensure_ascii=False)};\n"
        f"window.PFY_AUTO_NEWS = {articles_json};\n"
    )

    with open(OUT_JS_PATH, "w", encoding="utf-8") as f:
        f.write(js_content)

    counts = {k: sum(1 for a in articles if a["type"] == k) for k in ("new_item", "promo", "limited")}
    print(
        f"Generated {OUT_JS_PATH}: {len(articles)} articles "
        f"(original={len(original_articles)}, digest={len(digest_articles)}, cats={counts}), "
        f"size={len(js_content)//1024} KB"
    )


if __name__ == "__main__":
    main()
