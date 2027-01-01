#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Pick For You (骰揀) — Weekly Automated Hong Kong MTR Restaurant Database Updater
Fetches all active licensed HK restaurants from HK Gov CSDI/FEHD WFS + repo-curated snapshot,
rebuilds restaurants-data.js and pickforyou_hk_restaurants_full.csv, and records newly licensed
restaurants in scripts/weekly_new_openings.json so fetch_auto_news.py can surface new openings.

Zero external dependencies (Python 3 stdlib only).
"""

import csv
import datetime
import json
import math
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEEKLY_OPENINGS_PATH = os.path.join(REPO_DIR, "scripts", "weekly_new_openings.json")
CLOSED_LIST_PATH = os.path.join(REPO_DIR, "scripts", "closed_restaurants.json")
SIGNATURE_DISHES_PATH = os.path.join(REPO_DIR, "scripts", "signature_dishes.json")
OPENING_HOURS_PATH = os.path.join(REPO_DIR, "scripts", "opening_hours.json")
OLD_SHOPS_PATH = os.path.join(REPO_DIR, "scripts", "old_shops.json")

CSDI_WFS_BASE = (
    "https://portal.csdi.gov.hk/server/services/common/"
    "fehd_rcd_1630036390312_58893/MapServer/WFSServer"
)
CURATED_SHEET_PATH = os.path.join(REPO_DIR, "scripts", "curated_sheet_restaurants.json")
HK_TZ = datetime.timezone(datetime.timedelta(hours=8))

ALL_CUISINES = [
    "港式茶記/冰室",
    "米線/粉麵",
    "日本料理",
    "台灣菜/小食",
    "西餐/Cafe",
    "火鍋/燒肉",
    "中菜/點心",
    "東南亞菜",
    "酒吧",
    "甜品糖水",
    "特色食肆",
]

OCCASION_LIST = ["一人快食", "拍拖約會", "朋友吹水", "家庭聚餐"]
MEAL_PERIOD_LIST = ["breakfast", "lunch", "dinner", "supper"]
MEAL_PERIOD_LABELS = {
    "breakfast": "早餐",
    "lunch": "午餐",
    "dinner": "晚餐",
    "supper": "宵夜",
}

KNOWN_HK_MALLS = [
    "海港城", "屯門時代廣場", "時代廣場", "希慎廣場", "朗豪坊", "新城市廣場", "太古城中心", "太古廣場",
    "國際金融中心商場", "置地廣場", "又一城", "圓方", "K11 MUSEA", "K11 Art Mall", "K11",
    "The ONE", "美麗華廣場", "iSQUARE", "國際廣場", "MOKO新世紀廣場", "新世紀廣場", "MOKO", "奧海城",
    "德福廣場", "APM", "apm", "MegaBox", "淘大商場", "荷里活廣場", "黃埔天地", "黃埔花園",
    "荃灣廣場", "如心廣場", "荃新天地", "綠楊坊", "荃灣千色匯", "海之戀商場", "愉景新城", "南豐中心", "悅來坊", "麗城薈", "荃豐中心",
    "新都會廣場", "葵涌廣場", "葵芳廣場", "life@KCC", "青衣城", "長發廣場", "翠怡商場", "V city", "屯門市廣場", "H.A.N.D.S",
    "形點", "YOHO Mall", "元朗廣場", "千色匯", "T Town", "銀座商場",
    "大埔超級城", "新達廣場", "上水廣場", "連城廣場", "沙田中心", "好運中心", "京瑞廣場", "置富第一城",
    "馬鞍山廣場", "新港城中心", "MOSTown", "圍方", "The Wai",
    "PopCorn", "東港城", "連理街", "都會駅", "彩明商場", "將軍澳中心", "將軍澳廣場", "新都城中心", "MCP", "The LOHAS",
    "東薈城", "逸東商場", "D2 Place ONE", "D2 Place TWO", "D2 Place", "V Walk", "西九龍中心",
    "AIRSIDE", "Mikiki", "啟德零售館", "晴朗商場", "麗晶商場", "樂富廣場", "黃大仙中心", "慈雲山中心",
    "世貿中心", "皇室堡", "利園", "Fashion Walk", "合和中心", "利東街", "太安樓", "港運城",
    "北角匯", "康怡廣場", "杏花新城", "THE SOUTHSIDE", "海怡廣場", "香港仔中心", "PMQ", "元創方",
    "中環街市", "大館", "蘇豪", "蘭桂坊", "科學園", "東廣場", "寧晉中心", "鱷魚恤中心", "駱駝漆大廈",
]

CAPPED_CHAINS = [
    ("mcdonalds", "麥當勞", ["麥當勞", "mcdonald"]),
    ("cafedecoral", "大家樂", ["大家樂", "cafe de coral"]),
    ("fairwood", "大快活", ["大快活", "fairwood"]),
    ("maximsmx", "美心MX", ["美心mx", "美心 mx", "maxim's mx", "maxims mx"]),
    ("kfc", "肯德基", ["肯德基", "kfc", "kentucky fried"]),
    ("yoshinoya", "吉野家", ["吉野家", "yoshinoya"]),
    ("pizzahut", "必勝客", ["必勝客", "pizza hut"]),
    ("phd", "PHD 薄餅博士", ["薄餅博士", "phd "]),
    ("jollibee", "快樂蜂", ["快樂蜂", "jollibee"]),
    ("mosburger", "MOS Burger", ["mos burger", "mos cafe", "mos café", "摩斯漢堡", "摩斯"]),
    ("saizeriya", "薩莉亞意式餐廳", ["薩莉亞", "saizeriya"]),
    ("tamjai", "譚仔雲南米線", ["譚仔雲南米線"]),
    ("tamjaisamgor", "譚仔三哥米線", ["譚仔三哥"]),
    ("sushitakeout", "爭鮮迴轉壽司", ["爭鮮", "sushi express"]),
    ("genkisushi", "元氣壽司", ["元氣壽司", "元気寿司", "genki sushi"]),
    ("supercongee", "一粥麵", ["一粥麵", "super super"]),
    ("taihing", "太興", ["太興", "tai hing"]),
    ("cafe100", "百份百餐廳", ["百份百", "cafe 100%"]),
    ("italiantomato", "意樂餐廳", ["意樂餐廳", "意樂", "cafe de italia"]),
    ("milkcafe", "牛奶冰室", ["牛奶冰室"]),
    ("menwah", "敏華冰廳", ["敏華冰廳"]),
    ("bafang", "八方雲集", ["八方雲集"]),
    ("yuanji", "袁記雲餃", ["袁記雲餃"]),
    ("pret", "Pret A Manger", ["pret a manger"]),
    ("subway", "Subway", ["subway", "賽百味"]),
    ("sukiya", "Sukiya すき家", ["sukiya", "すき家", "食其家"]),
    ("barpacific", "太平洋酒吧", ["太平洋酒吧", "bar pacific"]),
]

EXCLUDE_KEYWORDS = [
    "starbucks", "星巴克", "pacific coffee", "太平洋咖啡", "瑞幸咖啡", "luckin coffee",
    "庫迪咖啡", "cotti coffee", "flash coffee", "% arabica", "fuel espresso",
    "霸王茶姬", "茶大椰", "吃茶三千", "天仁茗茶", "貢茶", "喜茶", "奈雪", "蜜雪冰城", "茶百道",
    "賞茶", "迷客夏", "歇腳亭", "老虎堂", "珍煮丹", "一芳", "鹿角巷", "林香檸", "茶救星球", "檸季",
    "古茗", "滬上阿姨", "書亦燒仙草", "coco都可", "丸茶手作", "春陽茶事", "茶理史", "木衛二",
    "不要對我尖叫", "茶話弄", "茉酸奶", "koi the", "koi thé", "黑瀧堂",
    "手搖", "手打檸檬", "檸檬茶", "linlee", "珍珠奶茶", "鮮果茶", "水果茶", "茶飲", "涼茶", "恭和堂", "仁和堂", "龜苓膏",
    "鴻福堂", "海天堂", "果汁", "茶湯會", "清玉", "sharetea", "comebuy", "tea wg", "boba",
    "美心西餅", "東海堂", "聖安娜", "奇華", "山崎麵包", "a-1 bakery", "a1 bakery",
    "大班麵包", "榮華餅家", "chateraise", "蛋撻王", "曲奇", "餅店", "西餅", "餅家", "蛋糕專門店", "北海道牛乳蛋糕",
    "85℃", "85c", "85度c", "bookazine", "mrs. fields", "零食物語", "雞蛋糕",
    "7-eleven", "7-11", "circle k", "ok便利店", "惠康", "wellcome", "百佳", "parknshop",
    "city'super", "一田超市", "aeon style", "don don donki", "超級市場", "supermarket",
    "醫院", "hospital", "員工餐廳", "職員餐廳", "員工飯堂", "學生飯堂", "staff canteen",
    "會所1號", "俱樂部一號", "club one", "clubone", "會員俱樂部", "members' club", "members club",
    "大禮堂", "婚宴專門店", "ballroom", "function room", "banquet", "executive lounge", "meeting lounge", "urban lounge", "club lounge",
    "catering", "貴賓室", "公眾運動場", "室內體育館", "體育館", "沙田馬場", "跑馬地馬場", "racecourse",
    "soho house", "馬會", "jockey club", "遊艇會", "yacht club", "高爾夫球會", "golf club",
    "鄉村俱樂部", "country club", "足球會", "木球會", "西洋波會", "警官俱樂部", "紀律部隊",
    "護老", "安老", "幼稚園", "小學", "中學", "國際學校", "懲教", "飯堂",
    "一號客運大樓", "二號客運大樓", "離境大堂", "禁區", "blueprint", "museum", "美術館",
    "桌球", "snooker", "娛樂城", "metime music", "studio 9", "studio 31", "studio 39",
    "卡拉ok", "karaoke", "neway", "redmr", "red mr",
    "麻雀", "夜總會", "night club", "nightclub", "戲院", "cinema", "百老匯戲院",
]

INVALID_NAME_TOKENS = {
    "", "none", "null", "(沒有記錄)", "(没有記錄)", "(no record found)", "沒有記錄", "没有記錄", "no record found",
    "general restaurant", "light refreshment restaurant", "普通食肆", "小食食肆", "restaurant", "food shop", "cafe",
}

DISTRICT_PREFIXES = [
    "中環", "上環", "西環", "西營盤", "堅尼地城", "金鐘", "灣仔", "銅鑼灣", "天后", "炮台山",
    "北角", "鰂魚涌", "太古", "西灣河", "筲箕灣", "柴灣", "香港仔", "黃竹坑", "鴨脷洲",
    "尖沙咀", "尖東", "佐敦", "油麻地", "旺角", "太子", "大角咀", "深水埗", "長沙灣", "荔枝角",
    "美孚", "紅磡", "黃埔", "土瓜灣", "何文田", "九龍城", "新蒲崗", "九龍塘", "石硤尾", "樂富",
    "黃大仙", "慈雲山", "鑽石山", "彩虹", "九龍灣", "牛頭角", "觀塘", "秀茂坪", "藍田", "油塘",
    "荃灣", "葵涌", "葵芳", "葵興", "青衣", "屯門", "元朗", "天水圍", "沙田", "大圍", "火炭",
    "馬鞍山", "大埔", "太和", "粉嶺", "上水", "北區", "西貢", "將軍澳", "東涌", "香港", "九龍", "新界",
]

# Official FEHD SEARCH01_TC district -> walkable same-side-of-water MTR stations.
# Prevents cross-water / cross-island jumps (Rambler Channel, Aberdeen Channel, Victoria Harbour, Tolo Harbour)
# and blocks corrupted CSDI GPS pins from landing in completely unrelated districts.
DISTRICT_ALLOWED_STATIONS = {
    "中西區": ["堅尼地城", "香港大學", "西營盤", "上環", "中環", "香港", "金鐘"],
    "灣仔區": ["金鐘", "灣仔", "會展", "銅鑼灣", "天后", "炮台山"],
    "東區": ["天后", "炮台山", "北角", "鰂魚涌", "太古", "西灣河", "筲箕灣", "杏花邨", "柴灣"],
    "南區": ["海洋公園", "黃竹坑", "利東", "海怡半島"],
    "油尖區": ["尖沙咀", "尖東", "柯士甸", "九龍", "佐敦", "油麻地", "紅磡", "奧運", "旺角"],
    "旺角區": ["旺角", "旺角東", "太子", "油麻地", "奧運", "深水埗", "南昌"],
    "深水埗區": ["深水埗", "長沙灣", "荔枝角", "美孚", "南昌", "石硤尾", "太子", "九龍塘"],
    "九龍城區": ["黃埔", "何文田", "紅磡", "土瓜灣", "宋皇臺", "啟德", "九龍塘", "樂富", "旺角東", "油麻地"],
    "黃大仙區": ["樂富", "黃大仙", "鑽石山", "彩虹", "啟德", "宋皇臺"],
    "觀塘區": ["彩虹", "九龍灣", "牛頭角", "觀塘", "藍田", "油塘", "啟德"],
    "荃灣區": ["荃灣", "荃灣西", "大窩口"],
    "葵青區": ["大窩口", "葵興", "葵芳", "荔景", "美孚", "青衣"],
    "屯門區": ["屯門", "兆康"],
    "元朗區": ["天水圍", "朗屏", "元朗", "錦上路"],
    "沙田區": ["顯徑", "大圍", "車公廟", "沙田圍", "沙田", "火炭", "第一城", "石門", "大水坑", "恆安", "馬鞍山", "烏溪沙", "大學"],
    "大埔區": ["大埔墟", "太和", "大學"],
    "北區": ["粉嶺", "上水"],
    "西貢區": ["調景嶺", "將軍澳", "坑口", "寶琳", "康城"],
    "離島區": ["東涌"],
}

HK_ISLAND_STATIONS = {
    "堅尼地城", "香港大學", "西營盤", "上環", "中環", "香港", "金鐘", "灣仔", "會展",
    "銅鑼灣", "天后", "炮台山", "北角", "鰂魚涌", "太古", "西灣河", "筲箕灣", "杏花邨",
    "柴灣", "海洋公園", "黃竹坑", "利東", "海怡半島",
}

TSING_YI_ADDR_RE = re.compile(
    r"青衣|長康|長發|長安|長亨|長宏|青敬|青綠|青怡|翠怡|盈翠|涌美|美景|牙鷹洲|担杆山|"
    r"藍澄灣|曉峰園|宏福花園|海悅花園|青泰苑|青宏苑|青俊苑|偉景花園|灝景灣|楓樹窩|寮肚路|長輝路|清心街"
)
AP_LEI_CHAU_ADDR_RE = re.compile(
    r"鴨[\u4e00-\u9fff\ue000-\uf8ff]洲|海怡|利東邨|利東商場|漁安|悅海|深灣軒|洪聖街|平瀾街|惠風街|山明街|新市街|利樂街|利南道|ap\s*lei\s*chau",
    re.I,
)
TOLO_EAST_ADDR_RE = re.compile(r"馬鞍山|烏溪沙|西沙路|鞍祿街|鞍駿街|鞍誠街|恆安|耀安|頌安|錦泰|大水坑|富安|利安")
TOLO_WEST_ADDR_RE = re.compile(r"火炭|科學園|白石角|中文大學|馬料水|穗禾|銀禧|駿景|樂景街|山尾街|坳背灣")

# Verified per-restaurant station overrides, keyed by (normalized name, address substring).
# Add only cases verified with >=200m advantage over the assigned station. Empty by design.
STATION_OVERRIDES = {}

# Verified display-name corrections, keyed by (source name, address substring).
# FEHD licence names can differ from the restaurant's actual trading name.
NAME_OVERRIDES = {
    ("焚燒鳥居酒屋", "彌敦道560號譽發廣場22樓"): "焚 YAKEDO",
}


# Verified address corrections, keyed by FEHD licence address substring.
# FEHD Chinese address can lag a relocation while the English address is current.
ADDRESS_OVERRIDES = {
    # 元氣壽司 (MOKO店): FEHD TC says 4/F 416-417, EN + HKTB say Shop 505A, Level 5.
    "MOKO新世紀廣場4樓416-417號舖": "MOKO新世紀廣場5樓505A號舖",
}


def apply_address_override(address):
    addr = str(address or "")
    for old_part, new_part in ADDRESS_OVERRIDES.items():
        if old_part in addr:
            return addr.replace(old_part, new_part)
    return addr


def apply_name_override(name, address):
    for (source_name, address_part), display_name in NAME_OVERRIDES.items():
        if name == source_name and address_part in str(address or ""):
            return display_name
    return name

# Unambiguous MTR-connected landmark malls/parks: corrects corrupted CSDI GPS pins inside the same district.
# Tuple: (keyword_regex, expected_district_or_None, target_station, fallback_walk_m)
MTR_LANDMARK_STATION_OVERRIDES = [
    (re.compile(r"\bAIRSIDE\b|啟德協調道\s*2\s*號", re.I), "九龍城區", "啟德", 180),
    (re.compile(r"連理街|東港城", re.I), "西貢區", "坑口", 150),
    (re.compile(r"都會駅", re.I), "西貢區", "調景嶺", 120),
    (re.compile(r"THE\s*LOHAS|康城路\s*1\s*號", re.I), "西貢區", "康城", 180),
    (re.compile(r"屯門時代廣場|屯門市廣場|V\s*city", re.I), "屯門區", "屯門", 320),
    (re.compile(r"時代廣場", re.I), "屯門區", "屯門", 360),
    (re.compile(r"青衣城", re.I), "葵青區", "青衣", 150),
    (re.compile(r"海怡廣場", re.I), "南區", "海怡半島", 150),
    (re.compile(r"東薈城", re.I), "離島區", "東涌", 180),
    (re.compile(r"THE\s*SOUTHSIDE", re.I), "南區", "黃竹坑", 150),
    (re.compile(r"海洋公園", re.I), "南區", "海洋公園", 280),
]

EXTENDED_RADIUS_STATIONS = {"大學", "錦上路", "海洋公園", "東涌", "車公廟", "荔景", "大水坑"}


def http_get_json(url, timeout=35, retries=3):
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "PickForYouHK-Updater/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = e
            time.sleep(2 * (attempt + 1))
    raise last_err


def fetch_all_csdi_fehd_features():
    all_feats = []
    last_oid = 0
    while True:
        params = {
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": "csdi:FEHD_RL",
            "outputFormat": "GEOJSON",
            "count": "10000",
        }
        if last_oid > 0:
            params["filter"] = (
                f"<Filter><PropertyIsGreaterThan>"
                f"<PropertyName>OBJECTID</PropertyName><Literal>{last_oid}</Literal>"
                f"</PropertyIsGreaterThan></Filter>"
            )
        url = CSDI_WFS_BASE + "?" + urllib.parse.urlencode(params)
        data = http_get_json(url, timeout=60, retries=3)
        feats = data.get("features") or []
        if not feats:
            break
        all_feats.extend(feats)
        max_oid = max(int(f.get("properties", {}).get("OBJECTID") or 0) for f in feats)
        print(f"  Fetched {len(feats)} features (max OBJECTID={max_oid}, total={len(all_feats)})")
        if len(feats) < 10000 or max_oid <= last_oid:
            break
        last_oid = max_oid
    return all_feats


def load_curated_sheet_restaurants(mtr_stations):
    """Curated rows snapshotted into the repo (scripts/curated_sheet_restaurants.json).

    The founder Google Sheet is Restricted, so the unauthenticated weekly
    updater cannot read it (401) and must not depend on it. This fixed
    snapshot is the source of truth for those curated rows; edit it in the
    repo to add/remove curated restaurants. The Sheet itself stays private.
    """
    try:
        with open(CURATED_SHEET_PATH, "r", encoding="utf-8") as f:
            doc = json.load(f)
    except Exception as e:
        print(f"[ERROR] Could not load curated snapshot {CURATED_SHEET_PATH} ({e}). Aborting.", file=sys.stderr)
        sys.exit(1)
    rows = doc.get("restaurants") if isinstance(doc, dict) else doc
    curated = []
    for r in rows or []:
        st = str(r.get("station") or "").replace("站", "").strip()
        name = str(r.get("name") or "").strip()
        addr = str(r.get("address") or "").strip()
        if st not in mtr_stations or not name or not addr:
            continue
        cui = r.get("cuisine") if r.get("cuisine") in ALL_CUISINES else classify_cuisine_price_occasions(name, name, "", "普通食肆", r.get("cuisine") or "")[0]
        _, price, occs = classify_cuisine_price_occasions(name, name, "", "普通食肆", cui)
        rec = {
            "name": name,
            "station": st,
            "mall": str(r.get("mall") or extract_mall_or_street(addr, st))[:18],
            "cuisine": cui,
            "address": addr,
            "addressEn": str(r.get("addressEn") or ""),
            "phone": str(r.get("phone") or ""),
            "dist": max(50, min(1500, int(r.get("dist") or 300))),
            "avgPrice": int(r.get("avgPrice") or price),
            "occasions": occs,
            "meals": classify_meal_periods(name, name, "", cui, str(r.get("mall") or ""), "普通食肆"),
        }
        if r.get("promoBadge"):
            rec["promoBadge"] = str(r["promoBadge"])
        curated.append(rec)
    return curated

def load_station_coords():
    with open(os.path.join(REPO_DIR, "index.html"), "r", encoding="utf-8") as f:
        html_txt = f.read()
    m = re.search(r"const stationCoords\s*=\s*\{(.*?)\};", html_txt, re.S)
    coords = {}
    for name, lat, lng in re.findall(r'"([^"]+)"\s*:\s*\{\s*lat:\s*([\d.]+)\s*,\s*lng:\s*([\d.]+)\s*\}', m.group(1)):
        coords[name] = (float(lat), float(lng))

    m_lines = re.search(r"const mtrLines\s*=\s*\{(.*?)\};", html_txt, re.S)
    mtr_stations = []
    for arr_str in re.findall(r"\[(.*?)\]", m_lines.group(1), re.S):
        for st in re.findall(r'"([^"]+)"', arr_str):
            if st not in mtr_stations:
                mtr_stations.append(st)
    return coords, mtr_stations, html_txt


def load_existing_restaurant_keys(mtr_stations):
    js_path = os.path.join(REPO_DIR, "restaurants-data.js")
    if not os.path.exists(js_path):
        return set()
    try:
        with open(js_path, "r", encoding="utf-8") as f:
            txt = f.read()
        m_s = re.search(r"const S=(\[.*?\]);", txt, re.S)
        m_r = re.search(r"const R=(\[\[.*?\]\]);", txt, re.S)
        if not m_s or not m_r:
            return set()
        stations = json.loads(m_s.group(1))
        rows = json.loads(m_r.group(1))
        keys = set()
        for row in rows:
            st = stations[row[0]]
            nk = norm_name_key(row[1])
            if st and nk:
                keys.add((st, nk))
        return keys
    except Exception:
        return set()


def load_existing_pool_count():
    """Row count of the currently committed restaurants-data.js pool (0 if unreadable)."""
    js_path = os.path.join(REPO_DIR, "restaurants-data.js")
    if not os.path.exists(js_path):
        return 0
    try:
        with open(js_path, "r", encoding="utf-8") as f:
            txt = f.read()
        m_r = re.search(r"const R=(\[\[.*?\]\]);", txt, re.S)
        if not m_r:
            return 0
        return len(json.loads(m_r.group(1)))
    except Exception:
        return 0


# Abort if the rebuilt pool shrinks more than this fraction vs the committed
# pool. Protects against a silently-degraded source (e.g. the founder Sheet
# returning 401 because it is Restricted) dropping hundreds of restaurants
# in one weekly run. Genuine week-to-week churn is far below 2%.
POOL_SHRINK_MAX_FRACTION = 0.02


def pool_shrink_guard(new_count, existing_count):
    """Return an error message if the shrink is unacceptable, else None."""
    if existing_count <= 0:
        return None
    floor = existing_count * (1 - POOL_SHRINK_MAX_FRACTION)
    if new_count < floor:
        drop = existing_count - new_count
        pct = drop / existing_count * 100
        return (
            f"[ERROR] Pool-shrink guard: rebuilt pool {new_count} is {drop} "
            f"({pct:.1f}%) below the committed pool {existing_count}, more than "
            f"the {POOL_SHRINK_MAX_FRACTION * 100:.0f}% limit (floor {floor:.0f}). "
            "Aborting without overwriting restaurants-data.js / CSV / weekly "
            "openings. Likely cause: a data source silently failed. "
            "Fix the source, or if the shrink is genuine, "
            "raise POOL_SHRINK_MAX_FRACTION deliberately."
        )
    return None


def haversine_m(lat1, lon1, lat2, lon2):
    R = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def norm_name_key(name):
    s = re.sub(r"\s+", "", str(name or "").lower())
    s = re.sub(r"[（(][^）)]*[）)]", "", s)
    s = re.sub(r"[·・‧•\-\—_.,'\"’‘&/／|｜]", "", s)
    s = re.sub(r"(有限公司|companylimited|limited|ltd|restaurant|餐廳|冰室|冰廳|茶餐廳)$", "", s)
    return s


def clean_shop_name(tc_raw, en_raw):
    tc = re.sub(r"\s+", " ", str(tc_raw or "")).strip()
    en = re.sub(r"\s+", " ", str(en_raw or "")).strip()
    tc = re.sub(r"^(?:[\(（]?(?:沒有記錄|没有記錄|no\s*record(?:\s*found)?)[\)）]?\s*[/|｜\-:：]\s*)+", "", tc, flags=re.I).strip()
    en = re.sub(r"^(?:[\(（]?(?:沒有記錄|没有記錄|no\s*record(?:\s*found)?)[\)）]?\s*[/|｜\-:：]\s*)+", "", en, flags=re.I).strip()
    if tc.lower() in INVALID_NAME_TOKENS:
        tc = ""
    if en.lower() in INVALID_NAME_TOKENS:
        en = ""
    if not tc and not en:
        return ""
    chosen = tc if tc else en
    chosen = re.sub(r"\s*(有限公司|Company Limited|Co\.,?\s*Ltd\.?|Limited|Ltd\.?)$", "", chosen, flags=re.I).strip()
    if chosen == en and chosen.isupper() and len(chosen) > 4 and " " in chosen:
        chosen = chosen.title()
    return chosen


DESSERT_TONG_SUI_RE = re.compile(
    r"(甜品|糖水|豆腐花|豆花|仙草|芋圓|凍圓|冰點|雪糕|雪花冰|刨冰|綿綿冰|楊枝甘露|芝麻糊|"
    r"鮮芋仙|滿記|聰嫂|松記糖水|發記甜品|佳佳甜品|地茂館|甜姨姨|研香|阿玉豆腐花|亞玉豆腐花|石磨樂豆|"
    r"仁信|義順牛奶|許留山|龍糖坊|大糖|呂宋芒|小甜谷|糖百府|翠苑甜品|源記甜品|公和荳品|合成糖水|"
    r"gelato|ice\s*cream|frozen\s*yogurt|froyo|parfait|souffl[eé]|crepe|crêpe|churro|"
    r"venchi|haagen|häagen|lady\s*m|godiva|the\s*matcha\s*tokyo|辻利茶|shari\s*shari|nana'?s\s*green\s*tea|"
    r"\bdessert\b|sweets\s*house|tiramisu|cheesecake)",
    re.I,
)

BAR_VENUE_RE = re.compile(
    r"(酒吧|清吧|精釀|啤酒屋|啤酒店|威士忌吧|紅酒吧|雞尾酒|酒廊|"
    r"太平洋酒吧|bar\s*pacific|99\s*bottles|taproom|tavern|speakeasy|cocktail|whisky|whiskey|"
    r"brewery|brewhouse|alehouse|wine\s*bar|gastropub|\bpub\b|\bbar\b|\blounge\b)",
    re.I,
)

BAR_NON_PUB_RESTAURANT_RE = re.compile(
    r"(restaurant|grill|bistro|kitchen|cafe|café|steak|burger|pizza|sushi|ramen|noodle|salad|coffee|tea|bakery|"
    r"hotpot|yakiniku|izakaya|dim\s*sum|tapas\s*bar|oyster\s*bar|canteen|diner|eatery|"
    r"餐廳|扒房|小廚|食堂|冰室|茶餐廳|火鍋|燒肉|麵|壽司|拉麵|居酒屋|點心|麻辣|海鮮|潮東廊|巴東|牛奶)",
    re.I,
)


def is_dessert_tong_sui_venue(name, tc_raw="", en_raw="", raw_cuisine_hint=""):
    name_str = str(name or "").strip()
    t = f"{name_str} {tc_raw} {en_raw} {raw_cuisine_hint}"
    if str(raw_cuisine_hint or "").strip() == "甜品糖水":
        return True
    if not DESSERT_TONG_SUI_RE.search(t):
        return False
    # Keep full Chinese dim-sum/banquet restaurants or tea houses out unless explicitly named 甜品/糖水
    if re.search(r"(酒樓|酒家|皇宮|fulum|茶餐廳|冰室|冰廳|火鍋|燒肉|壽司|拉麵|米線|燒味)", name_str, re.I):
        if not re.search(r"(甜品|糖水|義順牛奶)", name_str):
            return False
    return True


def is_bar_venue(name, tc_raw="", en_raw="", raw_cuisine_hint=""):
    name_str = str(name or "").strip()
    t = f"{name_str} {tc_raw} {en_raw} {raw_cuisine_hint}"
    if str(raw_cuisine_hint or "").strip() == "酒吧":
        return True
    if re.search(r"(夜總會|night\s*club|nightclub|club\s*lounge|executive\s*lounge|meeting\s*lounge|urban\s*lounge)", t, re.I):
        return False
    # Dedicated Chinese/English bar signals
    if re.search(r"(酒吧|清吧|威士忌吧|紅酒吧|太平洋酒吧|bar\s*pacific|99\s*bottles|taproom|tavern|speakeasy|cocktail\s*bar|wine\s*bar|gastropub|\bpub\b)", name_str, re.I):
        if not re.search(r"(餐廳|restaurant|grill|bistro|kitchen|海鮮|麻辣)", name_str, re.I):
            return True
    if (BAR_VENUE_RE.search(name_str) or name_str.endswith("吧") or re.search(r"酒館$", name_str)) and not BAR_NON_PUB_RESTAURANT_RE.search(name_str):
        return True
    return False


def should_exclude_premise(name, tc_raw, en_raw, addr_tc, lic_code):
    if lic_code == "MR":
        return True
    combined = f"{name} {tc_raw} {en_raw} {addr_tc}".lower()
    if "船號" in combined or "渡輪碼頭" in combined:
        return True

    if "振興肉丸" in combined and not re.search(r"(麵|粉|餐|食)", name):
        return True

    is_bakehouse = "bakehouse" in combined
    for kw in EXCLUDE_KEYWORDS:
        if kw in combined:
            if is_bakehouse and kw in ("餅", "bakery"):
                continue
            return True

    is_dessert = is_dessert_tong_sui_venue(name, tc_raw, en_raw)
    is_bar = is_bar_venue(name, tc_raw, en_raw)

    if not is_bakehouse and not is_dessert and re.search(r"(麵包|烘焙|bakery|patisserie|cake shop|餅屋|糕點)", combined):
        if not re.search(r"(cafe|coffee|kitchen|bistro|餐廳|冰室|茶餐廳|食堂)", combined):
            return True

    if re.search(r"(酒店|香格里拉|帝樂文娜公館|文華東方|四季酒店|半島酒店|麗思卡爾頓|萬麗海景)$", name) and "龍華酒店" not in name:
        return True

    if re.search(r"(投資|實業|貿易|發展|集團|控股|國際|企業)$", name) and not re.search(
        r"(飲食|餐飲|美食|酒家|酒樓|餐廳|小廚|冰室|火鍋|燒肉|麵|茶|咖啡|甜品|糖水|酒吧)", name
    ):
        return True

    # Block private clubs while allowing genuine public bars/pubs/lounges into the 酒吧 category
    if re.search(r"\bclub\b", combined) and not is_bar and not re.search(
        r"(grill|bistro|kitchen|restaurant|cafe|扒房|餐廳|小廚|食堂|火鍋|燒肉|boils|sandwich)", combined
    ):
        return True

    return False


def match_capped_chain(name, tc_raw, en_raw):
    combined = f"{name} {tc_raw} {en_raw}".lower()
    for key, clean_label, patterns in CAPPED_CHAINS:
        for pat in patterns:
            if pat in combined:
                return key, clean_label
    return None, None


def clean_hk_address(addr_tc, station):
    s = str(addr_tc or "").strip()
    if not s:
        return f"{station}港鐵站附近"
    # Normalize HKSCS PUA glyph variants so mobile fonts never render tofu boxes
    s = re.sub(r"鴨[\u4e00-\u9fff\ue000-\uf8ff]洲", "鴨脷洲", s)
    s = s.replace("\ue16e", "慤").replace("\ue061", "滙").replace("\ue517", "鰂")
    # Strip land-registry lot / DD survey codes
    s = re.sub(r"[（(]\s*(?:LOT|DD)\b[^）)]*[）)]", " ", s, flags=re.I)
    s = re.sub(r"\bDD\s*\d+\s*LOT\s*[A-Z0-9\-\s]*", " ", s, flags=re.I)
    s = re.sub(r"\bLOT\s*(?:NO\.?\s*)?[\dA-Z\-]+(?:\s+IN\s+D\.?D\.?\s*\d+)?", " ", s, flags=re.I)
    s = re.sub(r"第\s*\d+\s*號?約", " ", s)
    s = re.sub(r"(?:新九龍|荃灣|沙田|屯門|元朗|大埔|西貢|香港|九龍)?(?:內地段|市地段|丈量約份|地段)\s*第?\s*[\dA-Za-z\-]*號?(?:的?餘段|\s*[A-Z0-9]{1,3}\s*(?:段|分段|小分段|餘段))*", " ", s)
    s = re.sub(r"第\s*[\dA-Za-z\-]+\s*號地段(?:的?餘段)?", " ", s)
    s = re.sub(r"(?:第\s*\d+\s*小?分段|[A-Z]{0,3}\d*\s*(?:分段|餘段)|\b(?:SO|SS\d|IRP|RP)\b|短期[組租]約)", " ", s, flags=re.I)
    s = re.sub(r"及(?:店舖|店鋪|鋪|舖|與)?(?:前|側|外|與鋪側)?(?:之)?(?:部份)?(?:露天座位|露天茶座|行人通道)(?:地方)?", "", s)
    s = re.sub(r"與露天座位", "", s)
    s = re.sub(r"[（(](大?部[份分]|小部[份分]|主要部[份分]|[A-Z]小?部[份分])[）)]", "", s)
    s = re.sub(r"(?<=[樓層地下舖鋪室])(小?部[份分])", "", s)
    # Strip leading territory prefix without truncating 香港仔/香港大學/九龍灣/九龍城/九龍塘
    s = re.sub(r"^(?:香港(?!仔|大學)|九龍(?!灣|城|塘|角|站)|新界)\s*", "", s).strip()
    s = re.sub(r"^([\u4e00-\u9fff]{2,3})\s+\1\s*", r"\1", s)
    s = re.sub(r"\s*,\s*(?=[,，\s]|$)", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" ,，、。.")
    return s if len(s) >= 4 else f"{station}港鐵站附近"


def clean_en_address(addr_en):
    """Official FEHD ADDRESS_EN is ALL CAPS; prettify for display without
    changing content. Returns '' when absent or not really English."""
    s = re.sub(r"\s+", " ", str(addr_en or "")).strip(" ,")
    if not s or not re.search(r"[A-Za-z]{3,}", s):
        return ""
    # Drop land-registry lot / DD survey codes, mirroring clean_hk_address
    s = re.sub(r"\bDD\s*\d+\s*LOT\s*[A-Z0-9\-\s]*", " ", s, flags=re.I)
    s = re.sub(r"\bLOT\s*(?:NO\.?\s*)?[\dA-Z\-]+(?:\s+IN\s+D\.?D\.?\s*\d+)?", " ", s, flags=re.I)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r",\s*,+", ",", s)
    s = re.sub(r"\s+", " ", s).strip(" ,")
    if not s:
        return ""
    # Title-case word by word, preserving floor/shop tokens and acronyms
    keep_upper = {"G/F", "B/F", "M/F", "UG/F", "LG/F", "HK", "MTR", "K11", "APM", "IFC", "ICC", "DD"}
    out = []
    for tok in s.split(" "):
        core = tok.strip(",().")
        if core.upper() in keep_upper or re.fullmatch(r"\d+(?:ST|ND|RD|TH)?/F", core, re.I) or re.fullmatch(r"[A-Z]", core):
            out.append(tok.upper() if core.upper() in keep_upper else tok)
        elif re.search(r"[A-Za-z]", tok) and tok.upper() == tok:
            out.append(tok.title())
        else:
            out.append(tok)
    s = " ".join(out)
    s = re.sub(r"\bHong Kong\b", "Hong Kong", s)
    s = s.replace("G/f", "G/F").replace("B/f", "B/F").replace("M/f", "M/F")
    return s.strip(" ,")


def extract_mall_or_street(clean_addr, station):
    if "海濱花園" in clean_addr and station in ("荃灣西", "荃灣"):
        return "海濱花園"
    for mall in KNOWN_HK_MALLS:
        if mall.lower() in clean_addr.lower():
            if mall == "時代廣場" and station in ("屯門", "兆康"):
                return "屯門時代廣場"
            return "APM" if mall == "apm" else mall

    for m_bldg in re.finditer(r"([\u4e00-\u9fff]{2,10}(?:購物商場|商場|廣場|中心|商業中心|商業大廈|工業大廈|熟食中心|千色匯|新天地|美食坊))", clean_addr):
        val = m_bldg.group(1)
        val = re.sub(r"^.*[街道路邨苑號期區市座層段]", "", val)
        for d in sorted(DISTRICT_PREFIXES, key=len, reverse=True):
            if val.startswith(d) and len(val) >= len(d) + 3 and val not in (f"{d}廣場", f"{d}商場", f"{d}中心", f"{d}商業中心"):
                val = val[len(d):]
                break
        if 3 <= len(val) <= 12 and not val.startswith(("號", "期", "區", "市", "之", "及", "與")):
            return val

    for m_st in re.finditer(r"([\u4e00-\u9fff]{2,8}(?:街|道|路|里|坊|徑|臺|圍))", clean_addr):
        st_name = m_st.group(1)
        if any(bad in st_name for bad in ("行人通道", "露天", "地段", "內地段", "市地段")):
            continue
        st_name = re.sub(r"^.*[號期區市座層樓鋪舖段]", "", st_name)
        for d in sorted(DISTRICT_PREFIXES, key=len, reverse=True):
            if st_name.startswith(d) and len(st_name) >= len(d) + 2:
                st_name = st_name[len(d):]
                break
        if 2 <= len(st_name) <= 8 and not st_name.startswith(("號", "期", "區", "市", "之", "及", "與")):
            return st_name

    return f"{station}街區"


NON_MTR_OUTLYING_ADDR_RE = re.compile(
    r"西貢海傍街|西貢市場街|萬年街|宜春街|親民街|福民路|普通道|西貢大街|沙下|"
    r"迪士尼樂園|國泰城|逸泰居|愉景灣|昂坪|大澳|梅窩|長洲|南丫島|坪洲"
)


def resolve_mtr_station(lat, lng, addr_tc, district_tc, coords, mtr_stations, name_tc=""):
    """Assign a licensed restaurant to its nearest geographically reachable MTR station.

    Respects Hong Kong water/island barriers (Rambler Channel, Aberdeen Channel, Victoria Harbour,
    Tolo Harbour, Lantau) and official FEHD 18-district boundaries so straight-line Haversine
    distance never jumps across water or assigns corrupted CSDI GPS pins to wrong districts.
    """
    addr = str(addr_tc or "")
    dist = str(district_tc or "").strip()

    # Block non-MTR outlying areas / restricted campuses / inside-theme-park Disneyland
    if NON_MTR_OUTLYING_ADDR_RE.search(addr):
        return None, None

    # 1. Unambiguous MTR-connected landmark mall overrides (repairs corrupted CSDI GPS pins)
    for pat, expected_dist, target_st, fallback_d in MTR_LANDMARK_STATION_OVERRIDES:
        if target_st not in coords:
            continue
        if expected_dist and dist and dist != expected_dist:
            continue
        if pat.search(addr):
            d_real = haversine_m(lat, lng, *coords[target_st])
            eff_d = d_real if d_real <= 1200 else float(fallback_d)
            return target_st, eff_d

    # 1b. Verified per-restaurant overrides (empty until a case is verified)
    for (ov_name, ov_addr), ov_station in STATION_OVERRIDES.items():
        if ov_station in coords and ov_name in str(name_tc or "") and ov_addr in addr:
            return ov_station, haversine_m(lat, lng, *coords[ov_station])

    # 2. Compute geographically reachable station pool for this district / island
    is_tsing_yi = bool(TSING_YI_ADDR_RE.search(addr))
    is_alc = bool(AP_LEI_CHAU_ADDR_RE.search(addr))

    if dist == "葵青區":
        allowed = ["青衣"] if is_tsing_yi else ["大窩口", "葵興", "葵芳", "荔景", "美孚"]
    elif dist == "荃灣區":
        allowed = ["荃灣", "荃灣西", "大窩口"]
    elif dist == "南區":
        allowed = ["利東", "海怡半島"] if is_alc else ["黃竹坑", "海洋公園"]
    elif dist == "沙田區":
        if TOLO_EAST_ADDR_RE.search(addr):
            allowed = ["大水坑", "恆安", "馬鞍山", "烏溪沙"]
        elif TOLO_WEST_ADDR_RE.search(addr):
            allowed = ["沙田", "火炭", "大學"]
        else:
            allowed = DISTRICT_ALLOWED_STATIONS["沙田區"]
    elif dist in DISTRICT_ALLOWED_STATIONS:
        allowed = DISTRICT_ALLOWED_STATIONS[dist]
    else:
        # Fallback when SEARCH01_TC is absent: enforce island & Victoria Harbour guards from address
        if is_tsing_yi:
            allowed = ["青衣"]
        elif is_alc:
            allowed = ["利東", "海怡半島"]
        elif addr.startswith("香港"):
            allowed = [s for s in mtr_stations if s in HK_ISLAND_STATIONS and s not in ("利東", "海怡半島")]
        elif addr.startswith(("九龍", "新界")):
            allowed = [s for s in mtr_stations if s not in HK_ISLAND_STATIONS and s != "青衣"]
        else:
            allowed = [s for s in mtr_stations if s not in ("青衣", "利東", "海怡半島")]

    best_st = None
    best_d = 1e9
    for st in allowed:
        if st not in coords:
            continue
        slat, slng = coords[st]
        d = haversine_m(lat, lng, slat, slng)
        if d < best_d:
            best_d = d
            best_st = st

    if not best_st:
        return None, None

    max_r = 1850 if best_st in EXTENDED_RADIUS_STATIONS else 1050
    if best_d > max_r:
        return None, None

    return best_st, best_d


def has_chinese_chars(s):
    return bool(re.search(r"[\u4e00-\u9fff]", str(s or "")))


def is_excluded_raw_cuisine(raw_cui):
    c = str(raw_cui or "").strip().lower()
    if not c:
        return False
    return bool(re.search(
        r"(麵包/西餅|傳統餅店|飲品/手搖|飲品/台式|飲品/果汁|甜品/麵包|湯水/健康食品)",
        c,
    ))


NON_DATE_VENUE_RE = re.compile(
    r"(美心|maxim|大家樂|cafe\s*de\s*coral|大快活|fairwood|麥當勞|mcdonald|肯德基|\bkfc\b|"
    r"吉野家|yoshinoya|sukiya|すき家|食其家|松屋|matsuya|mos\s*(burger|caf[eé])|摩斯|"
    r"jollibee|快樂蜂|subway|賽百味|\bpret\b|薩莉亞|saizeriya|必勝客|pizza\s*hut|薄餅博士|\bphd\b|"
    r"爭鮮|元氣壽司|元気寿司|genki\s*sushi|壽司郎|sushiro|藏壽司|丸龜|味千|一蘭|"
    r"譚仔|南記|永年|一粥麵|太興|意樂|百份百|八方雲集|袁記|遇見小麵|"
    r"胡椒廚房|pepper\s*lunch|yakiniku\s*like|焼肉ライク|一人一鍋|一人鍋|一人燒肉|大戶屋|和民|麻辣燙|張亮|楊國福|"
    r"牛奶冰室|敏華|紅茶冰室|^紅茶$|華嫂|華星|金華|金鳳|澳牛|牛奶公司|翠華|銀龍|金記|四寶食堂|榮式|勝香園|蘭芳園|嘉樂|"
    r"大排檔|熟食中心|街市|美食廣場|food\s*court|food\s*republic|food\s*opera|大食代|"
    r"茶餐廳|冰室|冰廳|茶記|茶檔|茶室|餐室|茶座|快餐|外賣|小食|兩餸飯|飯餸|碟頭飯|"
    r"燒味|燒臘|燒鵝|車仔麵|雲吞|粉麵|米線|米綫|牛肉粉|越式粉|湯粉|牛腩|牛雜|魚蛋|粥|腸粉|餃|鍋貼|生煎|煲仔飯|滷肉飯|便當|飯糰|飯堂|食堂|士多|"
    r"麵家|麵館|麵店|麵屋|麺屋|麵匠|麺匠|麵檔|拉麵|\bramen\b|烏冬|\budon\b|沾麵|"
    r"包點|麵包|西餅|餅店|三文治|多士|漢堡包|burger\s*king|five\s*guys|shake\s*shack|texas\s*burger|kabo\s*burger|嘉寶|"
    r"canadian\s*pizza|薄餅叔叔|利華超級三文治|oliver'?s\s*super|toast\s*box|土司工坊|bakehouse|"
    r"bhc\s*chicken|puradak|chicken\s*factory|n\+\s*burger|沙嗲王|船麵|\bdeli\b|\bsandwich\b|\bexpress\b|\bespresso\b|"
    r"酒樓|酒家|茶樓|茶居|點心|點出色|翠園|稻香|廚房佬|婆婆廚房|素食|齋|華御結)",
    re.I,
)


def load_closed_restaurants():
    exact = set()
    keywords = []
    if not os.path.exists(CLOSED_LIST_PATH):
        return exact, keywords
    try:
        with open(CLOSED_LIST_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        for item in data.get("closed_exact") or []:
            st = str(item.get("station") or "*").replace("站", "").strip() or "*"
            nk = norm_name_key(item.get("name") or "")
            if nk:
                exact.add((st, nk))
        for kw in data.get("closed_name_keywords") or []:
            s = str(kw or "").strip().lower()
            if s:
                keywords.append(s)
    except Exception as e:
        print(f"[WARN] Could not parse {CLOSED_LIST_PATH}: {e}", file=sys.stderr)
    return exact, keywords


def write_signature_dishes_js():
    """由 scripts/signature_dishes.json（已核實招牌菜）+ closed_restaurants.json
    （已確認結業／明確非餐廳）生成 signature-dishes.js 俾網站載入。
    未核實餐廳唔會出現，網站留空唔顯示，唔估菜式。"""
    dishes_map = {}
    if os.path.exists(SIGNATURE_DISHES_PATH):
        try:
            with open(SIGNATURE_DISHES_PATH, "r", encoding="utf-8") as f:
                sig = json.load(f)
            for item in sig.get("dishes") or []:
                st = str(item.get("station") or "").strip()
                nm = str(item.get("name") or "").strip()
                ds = [str(d).strip() for d in (item.get("dishes") or []) if str(d).strip()][:2]
                if st and nm and ds:
                    dishes_map[f"{st}|{nm}"] = ds
        except Exception as e:
            print(f"[WARN] Could not parse {SIGNATURE_DISHES_PATH}: {e}", file=sys.stderr)
    excluded = []
    if os.path.exists(CLOSED_LIST_PATH):
        try:
            with open(CLOSED_LIST_PATH, "r", encoding="utf-8") as f:
                closed = json.load(f)
            for item in closed.get("closed_exact") or []:
                st = str(item.get("station") or "").strip()
                nm = str(item.get("name") or "").strip()
                if st and nm:
                    excluded.append({"station": st, "name": nm})
        except Exception as e:
            print(f"[WARN] Could not parse {CLOSED_LIST_PATH}: {e}", file=sys.stderr)
    excluded.sort(key=lambda x: (x["station"], x["name"]))
    out_path = os.path.join(REPO_DIR, "signature-dishes.js")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("// Pick For You (骰揀) 已核實招牌菜 + 已確認結業/非餐廳排除名單\n")
        f.write(f"// 招牌菜 {len(dishes_map)} 間（逐間搜尋核實）；未核實餐廳唔喺呢度，網站留空。\n")
        f.write("// 由 scripts/update_hk_restaurants.py 根據 scripts/signature_dishes.json + scripts/closed_restaurants.json 生成，唔好手改。\n")
        f.write("window.PFY_SIGNATURE_DISHES=" + json.dumps(dishes_map, ensure_ascii=False, separators=(",", ":")) + ";\n")
        f.write("window.PFY_EXCLUDED_RESTAURANTS=" + json.dumps(excluded, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"Wrote {out_path} ({len(dishes_map)} signature-dish entries, {len(excluded)} excluded)")


def write_opening_hours_js():
    """由 scripts/opening_hours.json（逐間核實營業時間，high/medium）
    生成 opening-hours.js。未核實/低信心餐廳唔會出現，網站標示未核實、唔過濾。"""
    hours_map = {}
    if os.path.exists(OPENING_HOURS_PATH):
        try:
            with open(OPENING_HOURS_PATH, "r", encoding="utf-8") as f:
                hours_map = json.load(f)
        except Exception as e:
            print(f"[WARN] Could not parse {OPENING_HOURS_PATH}: {e}", file=sys.stderr)
    out_path = os.path.join(REPO_DIR, "opening-hours.js")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("// Pick For You (骰揀) 已核實營業時間（逐間查核 high/medium）\n")
        f.write(f"// {len(hours_map)} 間；未核實/低信心唔喺呢度，網站標示未核實、抽籤唔過濾。\n")
        f.write("// 由 scripts/update_hk_restaurants.py 根據 scripts/opening_hours.json 生成，唔好手改。\n")
        f.write("window.PFY_OPENING_HOURS=" + json.dumps(hours_map, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"Wrote {out_path} ({len(hours_map)} opening-hours entries)")



def write_old_shops_js():
    """由 scripts/old_shops.json（20年以上老店，逐品牌核實開業年份）
    生成 old-shops.js。只收池內3間分店或以下品牌（2026-12-19 Pick 定），抽籤以品牌為單位均等。"""
    brands = []
    if os.path.exists(OLD_SHOPS_PATH):
        try:
            with open(OLD_SHOPS_PATH, "r", encoding="utf-8") as f:
                brands = json.load(f)
        except Exception as e:
            print(f"[WARN] Could not parse {OLD_SHOPS_PATH}: {e}", file=sys.stderr)
    out_path = os.path.join(REPO_DIR, "old-shops.js")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("// Pick For You 老店分類（20年以上，逐品牌核實開業年份，2026-12-17；2026-12-19 起只收池內3間分店或以下品牌）\n")
        f.write("// 抽籤以品牌為單位均等，分店多唔會提高抽中機率。\n")
        f.write("// 由 scripts/update_hk_restaurants.py 根據 scripts/old_shops.json 生成，唔好手改。\n")
        f.write("window.PFY_OLD_SHOPS=" + json.dumps(brands, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"Wrote {out_path} ({len(brands)} old-shop brands)")


def is_closed_restaurant(station, name, tc_raw, en_raw, closed_exact, closed_keywords):
    nk = norm_name_key(name)
    if nk and ((station, nk) in closed_exact or ("*", nk) in closed_exact):
        return True
    combined = f"{name} {tc_raw} {en_raw}".lower()
    for kw in closed_keywords:
        if kw in combined:
            return True
    return False


def is_non_date_venue(name, tc_raw, en_raw, cui, lic_type_tc, price):
    if lic_type_tc == "小食食肆":
        return True
    if price < 120:
        return True
    name_clean = str(name or "").strip()
    combined = f"{name_clean} {tc_raw} {en_raw}".lower()
    if NON_DATE_VENUE_RE.search(combined):
        return True
    if re.search(r"咖啡室", name_clean) and not re.search(r"(酒店|hotel|君怡|海灣|港灣道)", combined, re.I):
        return True
    # Pure numeric / ultra-short cryptic English codes (e.g., "666", "168", "SO") should not appear as couple dates
    if not has_chinese_chars(name_clean):
        alpha_only = re.sub(r"[^a-z]", "", name_clean.lower())
        if len(alpha_only) < 3:
            return True
    return False


def classify_cuisine_price_occasions(name, tc_raw, en_raw, lic_type_tc, raw_cuisine_hint=""):
    t = f"{name} {tc_raw} {en_raw} {raw_cuisine_hint}".lower()
    name_low = str(name or "").strip().lower()
    is_light = (lic_type_tc == "小食食肆")

    # Detect explicit HK Cha Chaan Teng / Bing Sutt / HK Fast Food (must run BEFORE Western/Cafe!)
    is_hk_cct_or_fast = bool(re.search(
        r"(大家樂|cafe\s*de\s*coral|大快活|fairwood|美心\s*mx|maxim'?s\s*mx|美心快餐|美心香港地|"
        r"美心[•·・\s]*港廚|maxim'?s\s*hk\s*kitchen|美心\s*food|^美心(?:\s*\(|$)|"
        r"茶餐廳|冰室|冰廳|茶記|茶檔|茶室|餐室|茶座|茶冰廳|牛奶公司|澳牛|"
        r"華嫂|敏華|紅茶冰室|^紅茶$|華星冰室|嘉樂冰廳|金華冰廳|金鳳|蘭芳園|勝香園|翠華|銀龍|金記冰室|四寶食堂|榮式|新釗記|"
        r"港式快餐|快餐/港式|兩餸飯|飯餸|碟頭飯|菠蘿油|常餐|cha\s*chaan\s*teng|bing\s*sutt)",
        t,
    )) or (
        "咖啡室" in name_low and not re.search(r"(酒店|hotel|君怡|海灣|港灣道)", t)
    )

    if raw_cuisine_hint in ALL_CUISINES and not (is_hk_cct_or_fast and raw_cuisine_hint == "西餐/Cafe"):
        cui = raw_cuisine_hint
    else:
        if is_dessert_tong_sui_venue(name, tc_raw, en_raw, raw_cuisine_hint):
            cui = "甜品糖水"
        elif is_bar_venue(name, tc_raw, en_raw, raw_cuisine_hint):
            cui = "酒吧"
        elif re.search(r"(sukiya|すき家|食其家|吉野家|yoshinoya|松屋|matsuya)", t):
            cui = "日本料理"
        elif re.search(r"(mos\s*(burger|caf[eé])|摩斯漢堡|摩斯)", t):
            cui = "西餐/Cafe"
        elif re.search(
            r"(火鍋|火煱|打邊爐|雞煲|烤魚|羊腩煲|涮涮鍋|しゃぶ|shabu|sukiyaki|壽喜燒|麻辣燙|hotpot|hot pot|"
            r"燒肉|焼肉|yakiniku|韓燒|韓國菜/燒|korean bbq|bbq|barbecue|串燒|串屋|燒烤|skewer|烤肉|炭火|"
            r"牛角|牛大人|牛氣|牛陣|牛繁|但馬屋|溫野菜|海底撈|湊湊|滾得棧|大滾友|炑八|新麻蒲|燒烤堂|"
            r"心燒|醉燒|夜燒|好燒式|喜膳燒|御將燒|歡樂今燒)", t,
        ):
            cui = "火鍋/燒肉"
        elif re.search(
            r"(日本|日式|壽司|寿司|刺身|拉麵|沾麵|麵屋|麺屋|麵匠|麺匠|一生懸麵|烏冬|蕎麥麵|蕎麥|居酒屋|燒鳥|焼鳥|串揚|天婦羅|吉列|豚勝|豬扒專門|"
            r"丼|鰻|廚師發辦|鐵板燒|鉄板燒|和食|和風|瀛|割烹|水產|築地|北海道|東京|大阪|京都|九州|沖繩|銀座|博多|札幌|關西|神戶|橫濱|上野|八幡|濱松|屋台|"
            r"杉玉|加賀|野郎|一汁一菜|醍醐|丸京|豚豚|武士|千之壽|渡邊|山本屋|京林屋|天下茶屋|紅葉茶屋|八天堂茶屋|三葉屋|南蠻亭|牛舌專門|胡椒廚房|pepper lunch|放題料理|"
            r"sushi|sashimi|ramen|tsukemen|udon|soba|izakaya|yakitori|kushikatsu|tempura|tonkatsu|donburi|"
            r"omakase|teppanyaki|japanese|kappo|kaiseki|shokunin|ukiyo|sake|katsu|gyudon|"
            r"鳥貴族|壽司郎|元氣|千両|丸龜|味千|一蘭|金色不如帰|大戶屋|和民|豚王|一幻|藏壽司)", t,
        ) and not re.search(r"餃子", name_low):
            cui = "日本料理"
        elif re.search(
            r"(台灣|台式|台味|台食|台沐|灶咖|滷肉|魯肉|牛肉麵|鹽酥雞|便當|池上|度小月|春水堂|茶木|阿元來了|山見|台蔡|那個|kiki麵|段純貞|八方雲集|"
            r"九份|十分|基隆|士林|逢甲|台北|台南|高雄|肉燥|蚵仔|蛋餅|雞排|蔥抓餅|手抓餅|車輪餅|"
            r"taiwan|taiwanese|lurou|formosa)", t,
        ):
            cui = "台灣菜/小食"
        elif re.search(
            r"(泰國|泰式|泰菜|泰味|泰迷你|越南|越式|越菜|越味|星馬|星洲|新加坡|馬來西亞|南洋|娘惹|印尼|巴厘|印度|尼泊爾|"
            r"韓國|韓式|韓菜|韓味|韓食|韓樂|韓珍|韓板|韓江|韓雅|首爾|釜山|東大門|東南亞|"
            r"海南雞|雞飯|肉骨茶|冬蔭功|冬蔭|金邊粉|河粉|火車頭|喇沙|叻沙|咖喱|咖哩|沙嗲|香葉|"
            r"thai|viet|pho|banh mi|laksa|hainanese|bak kut teh|malay|singapore|indonesian|indian|curry|"
            r"nepalese|halal|kebab|turkish|middle east|korean|seoul|kimchi|bibimbap|bingo & cook|"
            r"bangkok|saigon|hanoi|bali|大叻|米泰|亞參|金寶)", t,
        ):
            cui = "東南亞菜"
        elif re.search(
            r"(米線|米綫|粉麵|雲吞|餛飩|竹昇麵|車仔麵|牛腩|湯腩|清湯腩|牛雜|魚蛋|魚旦|魚丸|牛丸大王|墨魚丸|"
            r"牛肉粉|羊肉粉|雞肉粉|肉粉|過橋|酸辣粉|螺螄粉|刀削麵|擔擔麵|撈麵|拌麵|"
            r"小麵|自家麵|尚麵|樂麵|家麵|麵家|麵館|麵店|麵食|麵皇|麵坊|麵瑝|狗仔粉|粥|腸粉|餃|鍋貼|生煎|河粉專門|"
            r"mixian|noodle|wonton|dumpling|congee|譚仔|南記|永年|麥奀|麥文記|靠得住|魚米|雲桂香|五谷漁粉|和府撈麵|袁記雲餃|文輝|維記|遇見小麵)", t,
        ) and "翡翠拉麵小籠包" not in t:
            cui = "米線/粉麵"
        elif (has_chinese_chars(name) or raw_cuisine_hint) and re.search(
            r"(中菜|粵菜|潮州|潮洲|潮汕|滷水|鹵水|滷味|鹵味|客家|順德|上海|滬|京川|四川|川菜|川味|川辣|川婆婆|川滿居|川之源|川魂|川亭|川粵|川聚|"
            r"湖南|湘|蜀|渝|酸菜魚|水煮魚|東北|北京|雲南小館|云南小館|"
            r"點心|飲茶|茶居|茶樓|酒家|酒樓|海鮮|河鮮|辣蟹|避風塘|燒鵝|燒臘|燒味|燒豬|叉燒|油雞|乳鴿|豬肚雞|煲仔飯|湯飯|魚湯|靚雞|"
            r"大排檔|小炒|小廚|小菜|私房菜|小館|會館|公館|飯店|菜館|餐館|土菜|農耕記|素食|齋|茶點|包點|點居|鼎點|喜點|"
            r"軒|閣|樓|宴|皇宮|皇朝|漁港|漁村|翠苑|雅苑|龍園|香園|家菜|豆漿大王|湯加|"
            r"添好運|一點心|利苑|翠園|稻香|美心皇宮|海港|莆田|上海姥姥|翡翠拉麵小籠包|十二味|太興|楚撚記|福臨門|銷晶館|鋿晶館)", f"{name} {raw_cuisine_hint}",
        ) and not re.search(r"(西式|西餐|cafe|咖啡|自助餐)", raw_cuisine_hint, re.I):
            cui = "中菜/點心"
        elif is_hk_cct_or_fast or re.search(
            r"(港式|紅茶|百份百|意樂|cafe\s*100%|cafe\s*de\s*italia|快餐|菠蘿包|奶茶)", t,
        ) and not re.search(r"(西式|西餐|意粉|漢堡|薄餅|pizza|burger|mcdonald|麥當勞|kfc|肯德基|jollibee|mos\s*burger|subway|pret)", t):
            cui = "港式茶記/冰室"
        elif (
            re.search(
                r"(西餐|西式|快餐/西式|扒房|牛扒|石燒牛扒|意粉|卡邦尼|薄餅|披薩|漢堡|咖啡|星巴克|starbucks|pacific coffee|"
                r"法國|法式|意大利|意式|西班牙|墨西哥|德國|英國|美式|歐陸|多國菜|自助餐|酒店餐廳|全日早餐|生蠔|意蠔|蠔屋|酒館|餐酒|"
                r"bistro|brasserie|trattoria|osteria|ristorante|pizzeria|steak|grill|chophouse|"
                r"pizza|pasta|burger|sandwich|panini|bagel|italian|french|spanish|tapas|mexican|taco|burrito|poke|"
                r"western|roastery|oyster|eatery|bakehouse|pici|outback|ruby tuesday|shake shack|five guys|"
                r"薩莉亞|必勝客|麥當勞|肯德基|kfc|jollibee|pret|牧羊少年|意樂|百份百|habitu|habitū)",
                t,
            )
            or (
                re.search(r"(cafe|café|coffee|kitchen|lounge|diner|deli|courtyard|cuts|table|terrace)", t)
                and (
                    not has_chinese_chars(name)
                    or not re.search(r"(餐廳|小食|食堂|小廚|美食|廚房|飯店|酒家|麻辣|點心|點出|棧|軒|閣|樓|館|記)$", name_low)
                )
            )
        ):
            cui = "西餐/Cafe"
        elif re.search(r"(dim sum|cantonese|chinese|seafood|roast goose|siu mei|chiu chow|shanghai|sichuan|peking|vegetarian)", t):
            cui = "中菜/點心"
        elif (
            not has_chinese_chars(name)
            and len(re.sub(r"[^a-z]", "", name_low)) >= 4
            and not re.search(r"\b(kee|hing|fook|wing|wah|cheung|wong|chan|leung|loong|kam|yuen|chuen|shun|kwong|ming|tung|yat)\b", t)
        ):
            cui = "西餐/Cafe"
        else:
            cui = "特色食肆"

    # Pricing calibration
    if re.search(r"(le café louis vuitton|louis vuitton café|lv café)", t):
        price = 350  # 人均估算：店方未公布餐牌售價
    elif re.search(r"(omakase|廚師發辦|鐵板燒|鉄板燒|teppanyaki|fine dining|steakhouse|cristal room|福臨門|利苑|天龍軒|鮑魚)", t):
        price = 550
    elif re.search(r"(自助餐|buffet|酒店餐廳)", t):
        price = 420
    elif cui == "火鍋/燒肉":
        if "麻辣燙" in t:
            price = 75
        elif "yakiniku like" in t or "焼肉ライク" in t:
            price = 110
        else:
            price = 260
    elif cui == "日本料理":
        if re.search(r"(吉野家|yoshinoya|sukiya|すき家|食其家|松屋|matsuya|爭鮮|丸龜|飯糰|快餐|小食)", t) or is_light:
            price = 68
        elif re.search(r"(拉麵|麵屋|麺屋|麵匠|麺匠|一生懸麵|ramen|烏冬|udon|丼|donburi|味千|吉列|胡椒廚房|pepper lunch|食堂)", t):
            price = 90
        elif re.search(r"(壽司郎|sushiro|元氣|genki|藏壽司|大戶屋|和民)", t):
            price = 140
        else:
            price = 220
    elif cui == "西餐/Cafe":
        if re.search(
            r"(麥當勞|mcdonald|肯德基|kfc|mos\s*(burger|caf[eé])|摩斯|jollibee|快樂蜂|薩莉亞|saizeriya|"
            r"\bpret\b|subway|賽百味|快餐/西式|意樂|百份百|利華超級三文治|oliver'?s\s*super|toast\s*box|土司工坊|"
            r"bakehouse|三文治|sandwich|\bdeli\b|\bexpress\b|嘉寶|kabo\s*burger)",
            t,
        ):
            price = 58
        elif re.search(r"(必勝客|pizza\s*hut|薄餅博士|\bphd\b|five\s*guys|shake\s*shack|burger\s*king|texas\s*burger|canadian\s*pizza)", t):
            price = 110
        elif is_light:
            price = 75
        elif re.search(r"(cafe|café|coffee|咖啡|beans|poke|牧羊少年|habitu|habitū)", t):
            price = 135
        else:
            price = 210
    elif cui == "中菜/點心":
        if re.search(r"(美心皇宮|海鮮酒家|酒樓|酒家|私房菜|北京樓|翠園|稻香|辣蟹|軒|閣|宴|公館|會館)", t):
            price = 230
        elif re.search(r"(燒臘|燒味|燒鵝|燒豬|叉燒|點心|添好運|一點心|煲仔飯|湯飯|生煎|茶居|包點|豆漿大王|湯加)", t) or is_light:
            price = 78
        else:
            price = 145
    elif cui == "東南亞菜":
        price = 78 if is_light else 135
    elif cui == "台灣菜/小食":
        price = 62 if (is_light or "八方雲集" in t) else 95
    elif cui == "米線/粉麵":
        price = 58
    elif cui == "港式茶記/冰室":
        price = 62
    elif cui == "酒吧":
        if re.search(r"(太平洋酒吧|bar\s*pacific|taproom|\bpub\b|啤酒)", t):
            price = 150
        elif re.search(r"(whisky|whiskey|威士忌|cocktail|雞尾酒|speakeasy|wine|hotel|酒店|rooftop|sky\s*lounge)", t):
            price = 250
        else:
            price = 185
    elif cui == "甜品糖水":
        if re.search(r"(venchi|haagen|häagen|lady\s*m|godiva|gelato|parfait|souffl|matcha|辻利|shari\s*shari|nana'?s)", t):
            price = 85
        else:
            price = 55
    else:
        price = 65 if is_light else 85

    occs = []
    if cui == "酒吧":
        occs.append("朋友吹水")
        if price >= 180 and not re.search(r"(太平洋酒吧|bar\s*pacific|dart|飛鏢)", t):
            occs.append("拍拖約會")
    elif cui == "甜品糖水":
        occs.extend(["一人快食", "朋友吹水"])
        if not re.search(r"(街市|熟食|小食亭|檔)", t):
            occs.append("拍拖約會")
        if re.search(r"(糖水|甜品|滿記|聰嫂|松記|發記|佳佳|地茂館|合成|研香|義順|鮮芋仙|豆花)", t):
            occs.append("家庭聚餐")
    else:
        if price <= 115 or cui in ("港式茶記/冰室", "米線/粉麵", "台灣菜/小食", "特色食肆") or is_light:
            occs.append("一人快食")

        # Strict couple-date qualification: sit-down full restaurant + non-casual venue + appropriate dining style
        if not is_non_date_venue(name, tc_raw, en_raw, cui, lic_type_tc, price):
            if (
                (cui == "西餐/Cafe" and price >= 125)
                or (cui == "日本料理" and price >= 160)
                or (cui == "火鍋/燒肉" and price >= 200)
                or (
                    cui == "東南亞菜"
                    and price >= 135
                    and not re.search(r"(海南雞|雞飯|河粉|粉麵|烤雞|炸雞|小食|快餐)", t)
                )
                or price >= 400
            ):
                occs.append("拍拖約會")

        if cui in ("火鍋/燒肉", "西餐/Cafe", "日本料理", "東南亞菜", "特色食肆") or re.search(r"(大排檔|小炒|小廚|串燒|居酒屋|冰室|冰廳)", t):
            occs.append("朋友吹水")
        if cui in ("中菜/點心", "火鍋/燒肉", "東南亞菜") and price >= 120:
            occs.append("家庭聚餐")
        elif re.search(r"(必勝客|pizza\s*hut|壽司郎|sushiro|元氣|genki|藏壽司|大戶屋|和民|薩莉亞)", t):
            occs.append("家庭聚餐")
    if not occs:
        occs = ["一人快食", "朋友吹水"]

    return cui, price, occs


STRICT_BREAKFAST_BRANDS_RE = re.compile(
    r"(大家樂|cafe\s*de\s*coral|大快活|fairwood|美心\s*mx|maxim'?s\s*mx|美心快餐|美心香港地|"
    r"美心[•·・\s]*港廚|maxim'?s\s*hk\s*kitchen|美心\s*food|^美心(?:\s*\(|$)|"
    r"太興|一粥麵|敏華|牛奶冰室|紅茶冰室|^紅茶$|翠華|銀龍|金記|意樂|百份百|四寶食堂|"
    r"華星冰室|華嫂|澳牛|澳洲牛奶公司|金華冰廳|金鳳|蘭芳園|勝香園|維記咖啡粉麵|合益泰|新釗記|"
    r"麥當勞|mcdonald|肯德基|\bkfc\b|快樂蜂|jollibee|吉野家|yoshinoya|sukiya|すき家|食其家|松屋|matsuya|"
    r"\bpret\b|subway|賽百味|bakehouse|toast\s*box|土司工坊|利華超級三文治|oliver'?s\s*super|"
    r"美心皇宮|稻香|翠園|海港酒家|添好運|一點心|靠得住|妹記生滾粥品|豆漿大王|十字冰室|龍城冰室|simplylife)",
    re.I,
)

NO_BREAKFAST_RE = re.compile(
    r"(火鍋|火煱|打邊爐|燒肉|焼肉|yakiniku|韓燒|串燒|燒烤|炭火|烤魚|雞煲|羊腩煲|麻辣燙|壽喜燒|shabu|sukiyaki|bbq|barbecue|"
    r"omakase|廚師發辦|鐵板燒|鉄板燒|teppanyaki|居酒屋|izakaya|燒鳥|焼鳥|刺身|壽司|sushi|拉麵|ramen|沾麵|麵屋|麺屋|麵匠|麺匠|"
    r"大排檔|打冷|辣蟹|避風塘|煲仔飯|小炒|私房菜|"
    r"扒房|牛扒|steak|grill|bistro|brasserie|trattoria|osteria|ristorante|pizzeria|tapas|oyster|生蠔|酒館|餐酒|wine|\bbar\b|\bpub\b|lounge|"
    r"自助餐|buffet|outback|pici|la\s*vache|homeland|odelice|ôdelice|peko\s*peko|薩莉亞|saizeriya|必勝客|pizza\s*hut|薄餅|披薩|pizza|"
    r"five\s*guys|shake\s*shack|漢堡|burger|譚仔|南記|永年|九記牛腩|麥文記|麥奀|酸辣粉|螺螄粉|米線|米綫|牛肉麵|滷肉飯|"
    r"台式|台灣|泰國|泰式|越南|越式|韓國|韓式|印度|咖喱|咖哩|海南雞|肉骨茶|冬蔭|喇沙|叻沙|"
    r"壽司郎|元氣|爭鮮|藏壽司|丸龜|味千|一蘭|大戶屋|和民|胡椒廚房|川菜|四川|酸菜魚|水煮魚|湘菜|上海|小籠包|"
    r"利苑|福臨門|天龍軒|榮式|嘉樂冰廳|牧羊少年|habitu|habitū|mos\s*(burger|caf[eé])|喰屋|caan\s*coffee|"
    r"兩餸飯|飯餸|碟頭飯|燒鵝|燒臘|燒味|叉燒|油雞|八方雲集|袁記|遇見小麵|車仔麵|牛腩|牛雜|神燈海鮮酒家|蘇媽|馬來西亞|星馬)",
    re.I,
)

BREAKFAST_TYPE_RE = re.compile(
    r"(茶餐廳|冰室|冰廳|茶記|茶檔|茶室|餐室|茶座|茶冰廳|咖啡室|粥|腸粉|包點|點心|茶樓|茶居|酒樓|酒家|"
    r"早茶|早餐|多士|三文治|\bsandwich\b|\bbagel\b|\bbakery\b|\bbrunch\b|\bcoffee\b|咖啡)",
    re.I,
)

DINNER_ONLY_RE = re.compile(
    r"(楚撚記|妹記大排檔|愛文生|四季煲仔飯|興記煲仔飯|橋底辣蟹|避風塘|打冷|大滾友|滾得棧|羊腩煲|"
    r"夜燒|宵夜|深夜|串燒|燒鳥|焼鳥|yakitori|skewer|燒烤堂|心燒|醉燒|好燒式|御將燒|歡樂今燒|"
    r"居酒屋|izakaya|lounge|wine|tapas|\bbar\b|\bpub\b|私房菜|大排檔)",
    re.I,
)

DAYTIME_ONLY_RE = re.compile(
    r"(勝香園|蘭芳園|老闆娘雲南米線|妹記生滾粥品|合益泰|bakehouse|\bpret\b|toast\s*box|土司工坊|"
    r"利華超級三文治|oliver'?s\s*super|早茶|早餐|包點|三文治|\bsandwich\b|\bbagel\b|多士|茶檔|roastery|espresso)",
    re.I,
)

SUPPER_VENUE_RE = re.compile(
    r"(海底撈|麥當勞|mcdonald|sukiya|すき家|食其家|松屋|matsuya|一蘭|串燒|燒烤堂|心燒|醉燒|夜燒|宵夜|深夜|"
    r"居酒屋|izakaya|大排檔|楚撚記|打冷|橋底辣蟹|避風塘|雞煲|火鍋|火煱|打邊爐|煲仔飯|翠華|銀龍|紅茶冰室|新釗記|24小時)",
    re.I,
)


def classify_meal_periods(name, tc_raw, en_raw, cui, mall="", lic_type_tc="普通食肆"):
    n = str(name or "").strip()
    t = f"{n} {tc_raw} {en_raw}".lower()
    mall_str = str(mall or "")

    # Dedicated bars operate evening / late-night; dessert & tong sui shops operate afternoon / evening / supper
    if cui == "酒吧":
        return ["dinner", "supper"]
    if cui == "甜品糖水":
        in_mall_des = bool(re.search(r"(商場|廣場|中心|城|坊|匯|mall|plaza|city|walk|place|k11|apm|airside|popcorn|moko)", mall_str, re.I))
        if in_mall_des or re.search(r"(venchi|haagen|häagen|lady\s*m|godiva|義順|鮮芋仙|滿記|gelato|matcha|辻利)", t):
            return ["lunch", "dinner", "supper"]
        return ["dinner", "supper"]

    meals = []

    # 1. Breakfast (07:00 - 11:00): strictly verified early-opening HK chains, cha chaan teng, dim sum, congee, morning coffee/bakery
    is_breakfast = False
    if STRICT_BREAKFAST_BRANDS_RE.search(n):
        is_breakfast = True
    elif not NO_BREAKFAST_RE.search(t):
        if cui == "港式茶記/冰室":
            is_breakfast = True
        elif BREAKFAST_TYPE_RE.search(n):
            is_breakfast = True
    if is_breakfast:
        meals.append("breakfast")

    # 2. Lunch (11:30 - 14:30): open daytime/all-day shops; exclude street dai pai dong / claypot night stalls / izakaya / skewer bars
    in_mall = bool(re.search(r"(商場|廣場|中心|城|坊|匯|mall|plaza|city|walk|place|k11|apm|airside|popcorn|moko)", mall_str, re.I))
    strict_dinner_only = bool(re.search(r"(四季煲仔飯|興記煲仔飯|楚撚記|妹記大排檔|愛文生|橋底辣蟹|燒烤堂)", n))
    is_dinner_only = strict_dinner_only or (bool(DINNER_ONLY_RE.search(n)) and not in_mall)
    if not is_dinner_only:
        meals.append("lunch")

    # 3. Dinner (18:00 - 22:00): exclude daytime-only icons, bakery/sandwich counters, and indie daytime coffee shops
    is_daytime_only = bool(DAYTIME_ONLY_RE.search(n))
    if not is_daytime_only and cui == "西餐/Cafe" and re.search(r"(coffee|咖啡|cafe|café)", n, re.I):
        if not re.search(r"(restaurant|bistro|kitchen|eatery|pasta|steak|grill|pizza|bar|牧羊少年|habitu|habitū|delice|peko|homeland|酒店|hotel|港灣道|海灣)", t, re.I):
            is_daytime_only = True
    if not is_daytime_only:
        meals.append("dinner")

    # 4. Supper (21:30+): late-night HK dining
    if SUPPER_VENUE_RE.search(n):
        meals.append("supper")

    if not meals:
        meals = ["lunch"]
    return meals


def parse_curated_sources(mtr_stations, html_txt):
    curated = load_curated_sheet_restaurants(mtr_stations)

    # Dynamically parse built-in curated restaurantsDB seed list from index.html
    m_cur = re.search(r"const restaurantsDB\s*=\s*\[(.*?)\];", html_txt, re.S)
    if m_cur:
        for nm, st, mall, raw_cui, addr, phone, dist_s in re.findall(
            r'name:\s*"([^"]+)",\s*station:\s*"([^"]+)",\s*mall:\s*"([^"]+)",\s*cuisine:\s*"([^"]+)",\s*address:\s*"([^"]+)",\s*phone:\s*"([^"]*)",\s*dist:\s*(\d+)',
            m_cur.group(1),
        ):
            if st not in mtr_stations:
                continue
            cui, price, occs = classify_cuisine_price_occasions(nm, nm, "", "普通食肆", raw_cui)
            meals = classify_meal_periods(nm, nm, "", cui, mall, "普通食肆")
            curated.append({
                "name": nm,
                "station": st,
                "mall": mall,
                "cuisine": cui,
                "address": addr,
                "phone": "" if "待核實" in phone else phone,
                "dist": int(dist_s),
                "avgPrice": price,
                "occasions": occs,
                "meals": meals,
            })
    return curated



# Verified high-price overrides (Pick 2027-01-01): OpenRice lists these
# 26 at $801+ while the pool estimate was <=$220. Mirrors
# PFY_PRICE_OVERRIDES in index.html; third item optionally pins a station.
PRICE_OVERRIDES = [
    (r"^螢雪$", 850, None),
    (r"^甬府$", 850, None),
    (r"^櫓杏$", 850, None),
    (r"^東煮友喜$", 850, None),
    (r"^雅谷餐廳$", 850, None),
    (r"^富臨飯店", 850, None),
    (r"^bochord$", 850, None),
    (r"epure", 850, None),
    (r"^arbor$", 850, None),
    (r"^zuma$", 850, None),
    (r"^hansik goo$", 850, None),
    (r"^whey$", 850, None),
    (r"^beefbar$", 850, None),
    (r"^feuille$", 850, None),
    (r"^l'envol$", 850, None),
    (r"^tosca di angelo$", 850, None),
    (r"^belon$", 850, None),
    (r"^estro$", 850, None),
    (r"^plaisance", 850, None),
    (r"^chesa /", 850, None),
    (r"^carna$", 850, None),
    (r"^louise$", 850, None),
    (r"^bo innovation$", 850, None),
    (r"^ebauche$", 850, None),
    (r"^鮨逸$", 850, None),
    (r"^瀧宴日本料理$", 850, "銅鑼灣"),
]


def apply_price_overrides(records):
    changed = 0
    for r in records:
        for pattern, price, station in PRICE_OVERRIDES:
            if re.search(pattern, r.get("name", ""), re.I) and (station is None or r.get("station") == station):
                if int(r["avgPrice"]) != price:
                    r["avgPrice"] = price
                    changed += 1
                break
    return changed


def unify_brand_prices(records):
    """Same brand, same estimated price (Pick 2027-01-01).

    Branches of one brand previously got different avgPrice estimates
    because classification depended on branch-level signals (e.g.
    山東小城 旺角 $85 vs 大角咀 $65). Brands with >=3 branches group by
    normalised name only, so one branch misclassified into another
    cuisine (e.g. a 譚仔 branch as hotpot $260) no longer splits the
    brand price; 2-branch brands still require same cuisine, avoiding
    forced averaging of same-name different shops. Every branch is set
    to the group's median estimate. Different brands keep their price.
    """
    def brand_name(r):
        name = re.sub(r"[（(].*?[)）]", "", r.get("name", ""))
        return re.sub(r"[\s\-·・'’.,，。/\\]+", "", name).lower()
    counts = defaultdict(int)
    for r in records:
        counts[brand_name(r)] += 1
    groups = defaultdict(list)
    for r in records:
        name = brand_name(r)
        key = name if counts[name] >= 3 else (name, r.get("cuisine", ""))
        groups[key].append(r)
    changed = 0
    for rows in groups.values():
        if len(rows) < 2:
            continue
        prices = sorted(int(r["avgPrice"]) for r in rows)
        median = prices[len(prices) // 2] if len(prices) % 2 else round((prices[len(prices)//2 - 1] + prices[len(prices)//2]) / 2)
        for r in rows:
            if int(r["avgPrice"]) != median:
                r["avgPrice"] = median
                changed += 1
    return changed


def main():
    print("Loading MTR stations from index.html...")
    coords, mtr_stations, html_txt = load_station_coords()
    existing_keys = load_existing_restaurant_keys(mtr_stations)
    closed_exact, closed_keywords = load_closed_restaurants()
    today_hk_str = datetime.datetime.now(HK_TZ).strftime("%Y-%m-%d")
    print(f"Existing restaurants-data.js keys: {len(existing_keys)} | Closed rules: {len(closed_exact)} exact, {len(closed_keywords)} keywords")

    print("Loading repo-curated snapshot + seed restaurants...")
    curated = parse_curated_sources(mtr_stations, html_txt)
    print(f"Curated snapshot + seed rows loaded: {len(curated)}")

    print("Fetching HK Gov CSDI/FEHD licensed restaurants...")
    feats = fetch_all_csdi_fehd_features()
    if len(feats) < 10000:
        print(f"[ERROR] CSDI returned only {len(feats)} features (< 10000 safety floor). Aborting to protect live DB.", file=sys.stderr)
        sys.exit(1)


    # Curated/Sheet rows carry no English address; fill from the official
    # FEHD ADDRESS_EN of the matching licence (same normalised name, and
    # address prefix agreement when several licences share the name).
    en_by_name = {}
    for feat in feats:
        p = feat.get("properties") or {}
        en_addr = clean_en_address(p.get("ADDRESS_EN"))
        if not en_addr:
            continue
        for raw_nm in (p.get("NSEARCH03_TC"), p.get("NSEARCH03_EN")):
            nk2 = norm_name_key(raw_nm or "")
            if nk2:
                en_by_name.setdefault(nk2, []).append((str(p.get("ADDRESS_TC") or ""), en_addr))
    for r in curated:
        if r.get("addressEn"):
            continue
        cands = en_by_name.get(norm_name_key(r["name"])) or []
        if not cands:
            continue
        r_prefix = re.sub(r"\s+", "", r["address"])[:6]
        matched = [e for tc, e in cands if r_prefix and r_prefix in re.sub(r"\s+", "", tc)]
        if matched:
            r["addressEn"] = matched[0]
        elif len(cands) == 1:
            r["addressEn"] = cands[0][1]

    seen_keys = set()
    global_nearby_keys = set()
    station_chain_counts = defaultdict(Counter)
    final_list = []
    closed_skipped = 0
    expired_skipped = 0

    for r in curated:
        if is_closed_restaurant(r["station"], r["name"], r["name"], "", closed_exact, closed_keywords):
            closed_skipped += 1
            continue
        nk = norm_name_key(r["name"])
        if not nk:
            continue
        key = (r["station"], nk)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        addr_prefix = re.sub(r"\s+", "", r["address"])[:8]
        global_nearby_keys.add((nk, addr_prefix))
        ck, _ = match_capped_chain(r["name"], r["name"], "")
        if ck:
            station_chain_counts[r["station"]][ck] += 1
        final_list.append(r)

    candidates = []
    barrier_skipped = 0
    for feat in feats:
        p = feat.get("properties") or {}
        tc_raw = (p.get("NSEARCH03_TC") or "").strip()
        en_raw = (p.get("NSEARCH03_EN") or "").strip()
        addr_tc = (p.get("ADDRESS_TC") or "").strip()
        addr_en = clean_en_address(p.get("ADDRESS_EN"))
        district_tc = (p.get("SEARCH01_TC") or "").strip()
        lic_code = (p.get("NSEARCH02_TC") or "").strip()
        lic_type_tc = (p.get("NAME_TC") or "普通食肆").strip()
        exp_raw = (p.get("NSEARCH05_TC") or p.get("NSEARCH05_EN") or "").strip()

        if re.match(r"^\d{4}-\d{2}-\d{2}$", exp_raw) and exp_raw < today_hk_str:
            expired_skipped += 1
            continue

        addr_tc = apply_address_override(addr_tc)
        name = apply_name_override(clean_shop_name(tc_raw, en_raw), addr_tc)
        if not name or len(name) < 2:
            continue
        if should_exclude_premise(name, tc_raw, en_raw, addr_tc, lic_code):
            continue

        try:
            lat = float(p.get("LATITUDE") or feat["geometry"]["coordinates"][1])
            lng = float(p.get("LONGITUDE") or feat["geometry"]["coordinates"][0])
        except Exception:
            continue

        best_st, best_d = resolve_mtr_station(lat, lng, addr_tc, district_tc, coords, mtr_stations, name_tc=name)
        if not best_st:
            barrier_skipped += 1
            continue

        if is_closed_restaurant(best_st, name, tc_raw, en_raw, closed_exact, closed_keywords):
            closed_skipped += 1
            continue

        walk_dist = max(50, int(round((best_d * 1.15) / 10.0) * 10))
        candidates.append((best_d, walk_dist, best_st, name, tc_raw, en_raw, addr_tc, lic_type_tc, addr_en))

    candidates.sort(key=lambda x: x[0])
    print(f"Filtered out: {expired_skipped} expired licenses, {closed_skipped} closed_restaurants matches, {barrier_skipped} out-of-range/cross-barrier")

    newly_opened = []
    for _, walk_dist, st, name, tc_raw, en_raw, addr_tc, lic_type_tc, addr_en in candidates:
        ck, clean_chain_label = match_capped_chain(name, tc_raw, en_raw)
        if ck:
            if station_chain_counts[st][ck] >= 1:
                continue
            name = clean_chain_label

        nk = norm_name_key(name)
        if not nk:
            continue

        clean_addr = clean_hk_address(addr_tc, st)
        addr_prefix = re.sub(r"\s+", "", clean_addr)[:8]
        if (nk, addr_prefix) in global_nearby_keys or (st, nk) in seen_keys:
            continue

        seen_keys.add((st, nk))
        global_nearby_keys.add((nk, addr_prefix))
        if ck:
            station_chain_counts[st][ck] += 1

        mall = extract_mall_or_street(clean_addr, st)
        cui, price, occs = classify_cuisine_price_occasions(name, tc_raw, en_raw, lic_type_tc)
        meals = classify_meal_periods(name, tc_raw, en_raw, cui, mall, lic_type_tc)
        rec = {
            "name": name,
            "station": st,
            "mall": mall,
            "cuisine": cui,
            "address": clean_addr,
            "addressEn": addr_en,
            "phone": "",
            "dist": walk_dist,
            "avgPrice": price,
            "occasions": occs,
            "meals": meals,
        }
        final_list.append(rec)

        if existing_keys and (st, nk) not in existing_keys and not ck:
            newly_opened.append(rec)

    unified = unify_brand_prices(final_list)
    print(f"Brand price unification: {unified} branch prices aligned to brand median")
    overridden = apply_price_overrides(final_list)
    print(f"Verified high-price overrides: {overridden} branch prices set to $850")

    if len(final_list) < 10000:
        print(f"[ERROR] Filtered restaurant count {len(final_list)} < 10000 safety floor. Aborting.", file=sys.stderr)
        sys.exit(1)

    # Pool-shrink guard: never silently lose >2% of the committed pool in
    # one run (e.g. restricted Sheet 401 dropping ~449 curated rows).
    # Runs before ANY file writes below, so aborting leaves the live
    # restaurants-data.js, CSV and weekly-openings snapshot untouched.
    existing_pool_count = load_existing_pool_count()
    shrink_error = pool_shrink_guard(len(final_list), existing_pool_count)
    if shrink_error:
        print(shrink_error, file=sys.stderr)
        sys.exit(1)
    print(f"Pool-shrink guard OK: rebuilt {len(final_list)} vs committed {existing_pool_count}")

    st_counter = Counter(r["station"] for r in final_list)
    b_cnt = sum(1 for r in final_list if "breakfast" in r.get("meals", []))
    l_cnt = sum(1 for r in final_list if "lunch" in r.get("meals", []))
    d_cnt = sum(1 for r in final_list if "dinner" in r.get("meals", []))
    s_cnt = sum(1 for r in final_list if "supper" in r.get("meals", []))
    print(f"Total restaurants built: {len(final_list)} across {len(st_counter)} / {len(mtr_stations)} stations")
    en_cnt = sum(1 for r in final_list if r.get("addressEn"))
    print(f"English address (FEHD ADDRESS_EN) coverage: {en_cnt} / {len(final_list)} ({en_cnt / max(1, len(final_list)) * 100:.1f}%)")
    print(f"Meal period pools -> Breakfast: {b_cnt} | Lunch: {l_cnt} | Dinner: {d_cnt} | Supper: {s_cnt}")
    print(f"Newly licensed shops detected vs previous DB: {len(newly_opened)}")

    # Record weekly new openings roundup when genuine new shops arrive (1..500)
    if 1 <= len(newly_opened) <= 500:
        now_hk = datetime.datetime.now(HK_TZ)
        new_dist_counts = Counter(r["station"] for r in newly_opened)
        summary = {
            "updated_date": now_hk.strftime("%Y-%m-%d"),
            "total_new": len(newly_opened),
            "shown_count": min(30, len(newly_opened)),
            "top_districts": [st for st, _ in new_dist_counts.most_common(5)],
            "new_restaurants": [
                {
                    "name": r["name"],
                    "station": r["station"],
                    "cuisine": r["cuisine"],
                    "mall": r["mall"],
                    "address": r["address"],
                }
                for r in newly_opened[:30]
            ],
        }
        with open(WEEKLY_OPENINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
        print(f"Saved weekly new openings snapshot to {WEEKLY_OPENINGS_PATH}")

    # 1. Write compact JS bundle: restaurants-data.js
    st_index_map = {s: i for i, s in enumerate(mtr_stations)}
    cui_index_map = {c: i for i, c in enumerate(ALL_CUISINES)}

    compact_rows = []
    for r in final_list:
        flags_mask = 0
        for bit_i, occ_label in enumerate(OCCASION_LIST):
            if occ_label in r.get("occasions", []):
                flags_mask |= (1 << bit_i)
        for bit_j, meal_key in enumerate(MEAL_PERIOD_LIST):
            if meal_key in r.get("meals", []):
                flags_mask |= (1 << (bit_j + 4))
        row = [
            st_index_map[r["station"]],
            r["name"],
            r["mall"],
            cui_index_map[r["cuisine"]],
            r["address"],
            r.get("phone", ""),
            r["dist"],
            r["avgPrice"],
            flags_mask,
        ]
        row.append(r.get("promoBadge", ""))
        row.append(r.get("addressEn", ""))
        compact_rows.append(row)

    now_stamp = datetime.datetime.now(HK_TZ).strftime("%Y-%m-%d")
    js_out_path = os.path.join(REPO_DIR, "restaurants-data.js")
    js_header = (
        "// Pick For You (骰揀) 全港港鐵站持牌真實餐廳高速數據庫 (食環署 FEHD/CSDI 官方開放數據 + 精選名單合併)\n"
        f"// 收錄總數：{len(final_list)} 間 | 覆蓋港鐵站：{len(st_counter)} 站 | 更新日期：{now_stamp}\n"
        "(function(){\n"
        f"const S={json.dumps(mtr_stations, ensure_ascii=False)};\n"
        f"const C={json.dumps(ALL_CUISINES, ensure_ascii=False)};\n"
        f"const O={json.dumps(OCCASION_LIST, ensure_ascii=False)};\n"
        f"const M={json.dumps(MEAL_PERIOD_LIST, ensure_ascii=False)};\n"
        "const R="
    )
    js_footer = (
        ";\n"
        "window.PFY_FULL_HK_RESTAURANTS=R.map(function(x){\n"
        "  var occ=[];for(var i=0;i<4;i++){if(x[8]&(1<<i))occ.push(O[i]);}\n"
        "  var ml=[];for(var j=0;j<4;j++){if(x[8]&(1<<(j+4)))ml.push(M[j]);}\n"
        "  var o={name:x[1],station:S[x[0]],mall:x[2],cuisine:C[x[3]],address:x[4],phone:x[5],dist:x[6],avgPrice:x[7],occasions:occ,meals:ml};\n"
        "  if(x[9])o.promoBadge=x[9];\n"
        "  if(x[10])o.addressEn=x[10];\n"
        "  return o;\n"
        "});\n"
        "})();\n"
    )
    with open(js_out_path, "w", encoding="utf-8") as f:
        f.write(js_header)
        f.write(json.dumps(compact_rows, ensure_ascii=False, separators=(",", ":")))
        f.write(js_footer)

    # 2. Write Excel / Google Sheets ready UTF-8 BOM CSV backup
    csv_out_path = os.path.join(REPO_DIR, "pickforyou_hk_restaurants_full.csv")
    with open(csv_out_path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "station (港鐵站)",
            "name (餐廳名稱)",
            "combined_info (兼容現有Google Sheet格式)",
            "cuisine (菜式類別)",
            "mall (商場/街區)",
            "address (詳細地址)",
            "address_en (英文地址)",
            "phone (電話)",
            "dist (步行距離m)",
            "avgPrice (預計人均$)",
            "occasions (適合場景)",
            "meals (營業時段)",
            "promoBadge (獨家著數)",
        ])
        for r in final_list:
            occ_str = ",".join(r.get("occasions", []))
            meals_str = ",".join(MEAL_PERIOD_LABELS.get(m, m) for m in r.get("meals", []))
            phone_disp = r.get("phone", "")
            combined_col = f"{r['address']} | {r['cuisine']} | {r['mall']} | {phone_disp or '待核實'} | {r['dist']}m"
            if r.get("promoBadge"):
                combined_col += f" | 🎟️ {r['promoBadge']}"
            writer.writerow([
                r["station"],
                r["name"],
                combined_col,
                r["cuisine"],
                r["mall"],
                r["address"],
                r.get("addressEn", ""),
                phone_disp,
                r["dist"],
                r["avgPrice"],
                occ_str,
                meals_str,
                r.get("promoBadge", ""),
            ])

    print(f"Wrote {js_out_path} ({os.path.getsize(js_out_path)//1024} KB) and {csv_out_path} ({os.path.getsize(csv_out_path)//1024} KB)")

    # 3. Regenerate signature-dishes.js from verified signature dishes + exclusion list
    write_signature_dishes_js()
    write_opening_hours_js()
    write_old_shops_js()


if __name__ == "__main__":
    main()
